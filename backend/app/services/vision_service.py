"""Object recognition in uploaded photos, entirely on this computer.

Optional: it needs the ``vision`` packages and the model file (``python -m
app.integrations.vision_setup``). Photos are never stored; they only pass through memory.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import logging
import subprocess
import sys
import time
from pathlib import Path

from pydantic import BaseModel

from app.core.errors import AppError, ConflictError

log = logging.getLogger(__name__)

TIMEOUT_S = 45.0
MAX_BYTES = 15 * 1024 * 1024
PACKAGES = ("numpy", "PIL", "onnxruntime")
WORKER = (sys.executable, "-m", "app.integrations.vision_worker")
EXIT_BAD_IMAGE = 3  # same as in the worker, which is not imported here because it needs numpy
BACKEND_DIR = Path(__file__).resolve().parents[2]


class VisionUnavailableError(AppError):
    status_code = 503
    code = "vision_unavailable"


class VisionFailedError(AppError):
    status_code = 502
    code = "vision_failed"


class PhotoTooLargeError(AppError):
    status_code = 413
    code = "photo_too_large"


class BadPhotoError(AppError):
    status_code = 422
    code = "bad_photo"


class VisionStatus(BaseModel):
    available: bool


class FoundObject(BaseModel):
    label: str  # English COCO name; the dashboard translates it
    score: float
    box: tuple[float, float, float, float]  # x, y, width, height as fractions of the photo


class VisionResult(BaseModel):
    objects: list[FoundObject]
    seconds: float


class VisionService:
    def __init__(
        self, model: Path, *, command: tuple[str, ...] = WORKER, timeout_s: float = TIMEOUT_S
    ) -> None:
        self._model = model
        self._command = command
        self._timeout_s = timeout_s
        self._lock = asyncio.Lock()

    def status(self) -> VisionStatus:
        return VisionStatus(
            available=self._model.is_file() and all(importlib.util.find_spec(p) for p in PACKAGES)
        )

    async def detect(self, photo: bytes) -> VisionResult:
        if not self.status().available:
            raise VisionUnavailableError("Object recognition is not installed")
        if self._lock.locked():  # one at a time, so the board always has room for the lights
            raise ConflictError("Another photo is being analysed")
        async with self._lock:
            started = time.monotonic()
            done = await asyncio.to_thread(self._run, photo)
            seconds = round(time.monotonic() - started, 1)
        if done.returncode == EXIT_BAD_IMAGE:
            raise BadPhotoError("The file is not a photo that can be read")
        if done.returncode != 0:
            log.error(
                "object recognition failed",
                extra={"ctx": {"code": done.returncode, "error": done.stderr.decode(errors="replace")[-500:]}},
            )
            raise VisionFailedError("Object recognition failed")
        return VisionResult(objects=json.loads(done.stdout), seconds=seconds)

    def _run(self, photo: bytes) -> subprocess.CompletedProcess[bytes]:
        try:
            return subprocess.run(
                [*self._command, str(self._model)],
                input=photo,
                capture_output=True,
                timeout=self._timeout_s,
                cwd=BACKEND_DIR,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired as exc:
            raise VisionFailedError("Object recognition took too long") from exc
