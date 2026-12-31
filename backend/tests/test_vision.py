"""Object recognition: the service around the worker process, and the decoding of the model output."""

from __future__ import annotations

import asyncio
import hashlib
import io
import sys

import httpx
import pytest

from app.core.errors import ConflictError
from app.integrations import vision_setup
from app.services import vision_service
from app.services.vision_service import BadPhotoError, VisionFailedError, VisionService, VisionUnavailableError
from tests.conftest import AUTH

FOUND = '[{"label": "cat", "score": 0.9, "box": [0.1, 0.2, 0.3, 0.4]}]'


def _service(tmp_path, monkeypatch, code: str, **kwargs) -> VisionService:
    """A service whose worker is a small script instead of the real model."""
    monkeypatch.setattr(vision_service, "PACKAGES", ())
    model = tmp_path / "model.onnx"
    model.write_bytes(b"model")
    return VisionService(model, command=(sys.executable, "-c", code), **kwargs)


async def test_passes_the_photo_to_the_worker(tmp_path, monkeypatch):
    code = f"import sys; assert sys.stdin.buffer.read() == b'photo'; print('''{FOUND}''')"
    result = await _service(tmp_path, monkeypatch, code).detect(b"photo")
    assert result.objects[0].label == "cat"
    assert result.objects[0].box == (0.1, 0.2, 0.3, 0.4)


async def test_worker_problems_become_clear_errors(tmp_path, monkeypatch):
    with pytest.raises(BadPhotoError):
        await _service(tmp_path, monkeypatch, "raise SystemExit(3)").detect(b"x")
    with pytest.raises(VisionFailedError):
        await _service(tmp_path, monkeypatch, "raise SystemExit(1)").detect(b"x")
    with pytest.raises(VisionFailedError, match="too long"):
        await _service(tmp_path, monkeypatch, "import time; time.sleep(20)", timeout_s=0.5).detect(b"x")


async def test_one_photo_at_a_time(tmp_path, monkeypatch):
    service = _service(tmp_path, monkeypatch, "import time; time.sleep(1); print('[]')")
    first = asyncio.create_task(service.detect(b"x"))
    await asyncio.sleep(0.1)
    with pytest.raises(ConflictError):
        await service.detect(b"x")
    assert (await first).objects == []


async def test_unavailable_without_the_model(tmp_path):
    service = VisionService(tmp_path / "missing.onnx")
    assert service.status().available is False
    with pytest.raises(VisionUnavailableError):
        await service.detect(b"x")


def test_endpoints(client, monkeypatch):
    assert client.get("/api/vision").status_code == 401
    assert client.post("/api/vision/detect", content=b"x").status_code == 401
    assert client.get("/api/vision", headers=AUTH).json() == {"available": False}
    assert client.post("/api/vision/detect", content=b"x", headers=AUTH).json()["error"]["code"] == "vision_unavailable"
    monkeypatch.setattr("app.api.routes.MAX_BYTES", 10)
    assert client.post("/api/vision/detect", content=b"x" * 11, headers=AUTH).status_code == 413


def test_setup_checks_the_download(tmp_path, monkeypatch):
    target = tmp_path / "models" / "m.onnx"
    client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, content=b"model")))
    with pytest.raises(ValueError):
        vision_setup.download(target, client)
    assert not target.exists()
    monkeypatch.setattr(vision_setup, "SHA256", hashlib.sha256(b"model").hexdigest())
    vision_setup.download(target, client)
    assert target.read_bytes() == b"model"


def _row(np, x, y, w, h, label, score):
    """The model row for a box at grid cell 0 of the 32-pixel grid (size 64: 64 + 16 + 4 rows)."""
    row = np.zeros(85, np.float32)
    row[:4] = x / 32, y / 32, np.log(w / 32), np.log(h / 32)
    row[4], row[5 + label] = 1, score
    return row


def test_decode_scales_boxes_and_drops_duplicates():
    np = pytest.importorskip("numpy")
    from app.integrations.vision_worker import LABELS, decode

    assert len(LABELS) == 80
    output = np.zeros((84, 85), np.float32)
    output[80] = _row(np, 32, 16, 32, 16, 15, 0.9)  # cat
    output[81] = _row(np, 0, 16, 32, 16, 15, 0.8)  # next cell, same place: a duplicate
    output[82] = _row(np, 32, -16, 32, 16, 16, 0.7)  # same place, but a dog
    output[83] = _row(np, 0, 0, 32, 16, 0, 0.2)  # not sure enough
    found = decode(output, 64, 64, 32)  # a photo twice as wide as it is tall
    assert [(f["label"], f["score"]) for f in found] == [("cat", 0.9), ("dog", 0.7)]
    assert found[0]["box"] == pytest.approx([0.25, 0.25, 0.5, 0.5], abs=1e-3)


def test_photos_are_turned_upright_and_junk_is_refused():
    pytest.importorskip("numpy")
    image_module = pytest.importorskip("PIL.Image")
    from app.integrations.vision_worker import BadImage, load_photo

    exif = image_module.Exif()
    exif[0x0112] = 6  # taken with the phone held upright
    file = io.BytesIO()
    image_module.new("RGB", (400, 200)).save(file, "JPEG", exif=exif)
    pixels, width, height = load_photo(file.getvalue(), 64)
    assert pixels.shape == (1, 3, 64, 64) and (width, height) == (32, 64)
    with pytest.raises(BadImage):
        load_photo(b"not a photo", 64)
