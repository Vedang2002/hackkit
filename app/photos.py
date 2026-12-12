"""Photo preparation: normalise the upload, make the copies we need, and measure quality in Python.

Models describe what a photo shows; sharpness, brightness and glare are numbers, so code computes them.
"""
import base64
import io

import numpy as np
from PIL import Image, ImageOps

import os

# Longest side of the copy the model reads. At 1024 px the print on a fuse or a meter label is too small to read;
# 1536 px reads it (measured on the demo's open fuse box: "35A" on each fuse, the meter reading).
MODEL_SIDE = int(os.getenv("PHOTO_MODEL_SIDE", "1536"))
THUMB_SIDE, KEEP_SIDE = 420, 2200
# Generic image heuristics (not tied to any checklist). Tuned on the provided example photos.
DARK_MEAN, BLOWN_FRAC, DARK_FRAC, BLUR_VAR = 45.0, 0.12, 0.55, 60.0


def _jpeg(im: Image.Image, side: int, quality: int) -> bytes:
    im = im.copy()
    im.thumbnail((side, side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def prepare(raw: bytes) -> dict:
    """Returns {keep, model, thumb: JPEG bytes, w, h, metrics, dhash}. Raises on a file that is not an image."""
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    g = np.asarray(ImageOps.grayscale(im).resize((512, max(1, round(512 * im.height / im.width)))), dtype=np.float32)
    lap = -4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:]
    metrics = {"sharpness": round(float(lap.var()), 1), "brightness": round(float(g.mean()), 1),
               "dark_fraction": round(float((g < 30).mean()), 3), "blown_fraction": round(float((g > 245).mean()), 3)}
    issues = []
    if metrics["sharpness"] < BLUR_VAR:
        issues.append("blurry")
    if metrics["brightness"] < DARK_MEAN or metrics["dark_fraction"] > DARK_FRAC:
        issues.append("too dark")
    if metrics["blown_fraction"] > BLOWN_FRAC:
        issues.append("overexposed or glare")
    metrics["measured_issues"] = issues
    small = np.asarray(ImageOps.grayscale(im).resize((9, 8)), dtype=np.int16)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    dhash = f"{int(''.join('1' if b else '0' for b in bits), 2):016x}"
    return {"keep": _jpeg(im, KEEP_SIDE, 90), "model": _jpeg(im, MODEL_SIDE, 80), "thumb": _jpeg(im, THUMB_SIDE, 78),
            "w": im.width, "h": im.height, "metrics": metrics, "dhash": dhash}


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")
