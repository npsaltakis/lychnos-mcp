"""Download the object recognition model: ``python -m app.integrations.vision_setup``."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import httpx

from app.core.config import get_settings

URL = "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.onnx"
SHA256 = "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063"


def download(target: Path, client: httpx.Client) -> None:
    """Save the model only if it is exactly the file we expect."""
    response = client.get(URL)
    response.raise_for_status()
    if hashlib.sha256(response.content).hexdigest() != SHA256:
        raise ValueError("The downloaded model does not match the expected checksum")
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    partial.write_bytes(response.content)
    partial.replace(target)


def main() -> int:
    target = get_settings().vision_model_path
    if target.is_file():
        print(f"The model is already there: {target}")
        return 0
    print("Downloading the YOLOX-s model (36 MB)...")
    with httpx.Client(follow_redirects=True, timeout=120) as client:
        download(target, client)
    print(f"Saved to {target}. Object recognition is ready; no restart needed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
