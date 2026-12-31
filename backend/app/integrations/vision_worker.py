"""Finds everyday objects in one photo. Runs as its own short-lived process.

    python -m app.integrations.vision_worker <model.onnx>  < photo  > result.json

The backend starts it per photo, so the model's memory is freed right after, and a crash or a hang
cannot reach the lights. It yields to everything else: low priority and only a few threads.
The model is YOLOX (Apache 2.0) trained on the 80 COCO classes.
"""

from __future__ import annotations

import io
import json
import os
import sys
import warnings
from typing import Any

import numpy as np

THREADS = 2
MIN_SCORE = 0.4
MAX_OVERLAP = 0.45
MAX_OBJECTS = 50
MAX_PIXELS = 60_000_000
EXIT_BAD_IMAGE = 3

LABELS = (
    "person,bicycle,car,motorcycle,airplane,bus,train,truck,boat,traffic light,fire hydrant,stop sign,"
    "parking meter,bench,bird,cat,dog,horse,sheep,cow,elephant,bear,zebra,giraffe,backpack,umbrella,"
    "handbag,tie,suitcase,frisbee,skis,snowboard,sports ball,kite,baseball bat,baseball glove,"
    "skateboard,surfboard,tennis racket,bottle,wine glass,cup,fork,knife,spoon,bowl,banana,apple,"
    "sandwich,orange,broccoli,carrot,hot dog,pizza,donut,cake,chair,couch,potted plant,bed,"
    "dining table,toilet,tv,laptop,mouse,remote,keyboard,cell phone,microwave,oven,toaster,sink,"
    "refrigerator,book,clock,vase,scissors,teddy bear,hair drier,toothbrush"
).split(",")


class BadImage(Exception):
    pass


def load_photo(data: bytes, size: int) -> tuple[np.ndarray, int, int]:
    """The photo upright and scaled to fit ``size``, with the scaled width and height."""
    from PIL import Image, ImageOps

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)  # MAX_PIXELS decides
            image = Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP"))
        if image.width * image.height > MAX_PIXELS:
            raise BadImage("too many pixels")
        image.draft("RGB", (size * 2, size * 2))  # big JPEGs: decode at a lower size
        image = ImageOps.exif_transpose(image).convert("RGB")
    except BadImage:
        raise
    except Exception as exc:
        raise BadImage(str(exc)) from exc
    ratio = min(size / image.width, size / image.height)
    width, height = max(1, round(image.width * ratio)), max(1, round(image.height * ratio))
    canvas = np.full((size, size, 3), 114, np.float32)
    canvas[:height, :width] = np.asarray(image.resize((width, height)))[:, :, ::-1]  # the model wants BGR
    return canvas.transpose(2, 0, 1)[None], width, height


def decode(output: np.ndarray, size: int, width: int, height: int) -> list[dict[str, Any]]:
    """Raw YOLOX output (one row per grid cell) to objects, boxes as fractions of the photo."""
    grids, strides = [], []
    for stride in (8, 16, 32):
        n = size // stride
        ys, xs = np.mgrid[:n, :n]
        grids.append(np.stack((xs, ys), 2).reshape(-1, 2))
        strides.append(np.full((n * n, 1), stride))
    stride_of = np.concatenate(strides)
    scores = output[:, 4:5] * output[:, 5:]
    classes = scores.argmax(1)
    best = scores.max(1)
    keep = best >= MIN_SCORE
    centre = ((output[:, :2] + np.concatenate(grids)) * stride_of)[keep]
    half = (np.exp(output[:, 2:4][keep]) * stride_of[keep]) / 2
    limit = np.array([width, height, width, height], np.float32)
    boxes = np.clip(np.concatenate((centre - half, centre + half), 1), 0, limit)
    classes, best = classes[keep], best[keep]

    found: list[dict[str, Any]] = []
    order = best.argsort()[::-1]
    while order.size and len(found) < MAX_OBJECTS:
        i, rest = order[0], order[1:]
        x1, y1, x2, y2 = boxes[i] / limit
        found.append(
            {
                "label": LABELS[classes[i]],
                "score": round(float(best[i]), 3),
                "box": [round(float(v), 4) for v in (x1, y1, x2 - x1, y2 - y1)],
            }
        )
        same = (classes[rest] == classes[i]) & (_overlap(boxes[i], boxes[rest]) > MAX_OVERLAP)
        order = rest[~same]
    return found


def _overlap(box: np.ndarray, others: np.ndarray) -> np.ndarray:
    """Intersection over union of one box with many."""
    sides = np.minimum(box[2:], others[:, 2:]) - np.maximum(box[:2], others[:, :2])
    shared = np.clip(sides, 0, None).prod(1)
    union = (box[2:] - box[:2]).prod() + (others[:, 2:] - others[:, :2]).prod(1) - shared
    return shared / np.maximum(union, 1e-6)


def detect(model: str, data: bytes) -> list[dict[str, Any]]:
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = THREADS
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    session = ort.InferenceSession(model, options, providers=["CPUExecutionProvider"])
    source = session.get_inputs()[0]
    size = int(source.shape[2])
    pixels, width, height = load_photo(data, size)
    return decode(session.run(None, {source.name: pixels})[0][0], size, width, height)


def main() -> int:
    if hasattr(os, "nice"):
        os.nice(10)
    try:
        objects = detect(sys.argv[1], sys.stdin.buffer.read())
    except BadImage as exc:
        print(exc, file=sys.stderr)
        return EXIT_BAD_IMAGE
    print(json.dumps(objects))
    return 0


if __name__ == "__main__":
    sys.exit(main())
