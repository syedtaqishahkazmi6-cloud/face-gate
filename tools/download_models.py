#!/usr/bin/env python3
"""
tools/download_models.py — Download SFace ONNX models for OpenCV backend.

These are the models for the SFace fallback (99.60% LFW accuracy).
DeepFace FaceNet512 downloads its own weights automatically on first use.

Usage:
  python tools/download_models.py
"""
import urllib.request
from pathlib import Path
import sys

MODELS = [
    (
        "face_detection_yunet_2023mar.onnx",
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    ),
    (
        "face_recognition_sface_2021dec.onnx",
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
    ),
]

ROOT = Path(__file__).resolve().parent.parent
models_dir = ROOT / "models"
models_dir.mkdir(exist_ok=True)


def download(filename, url):
    dest = models_dir / filename
    if dest.exists():
        print(f"  ✓ Already exists: {filename}")
        return
    print(f"  Downloading {filename} …", end="", flush=True)
    try:
        urllib.request.urlretrieve(url, dest)
        print(f" done ({dest.stat().st_size // 1024} KB)")
    except Exception as e:
        print(f" FAILED: {e}")
        sys.exit(1)


if __name__ == "__main__":
    print("Downloading SFace ONNX models…")
    for name, url in MODELS:
        download(name, url)
    print("\nModels ready. Set RECOGNITION_BACKEND=sface in .env to use them.")
    print("Or use RECOGNITION_BACKEND=deepface (recommended, downloads automatically).")
