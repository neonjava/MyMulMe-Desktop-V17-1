"""Fast dependency and hardware verification; does not download model weights."""
from __future__ import annotations

import importlib
import platform
import sys


REQUIRED = {
    "PyQt6": None,
    "PIL": "Pillow",
    "numpy": None,
    "cv2": "opencv-python",
    "torch": None,
    "torchvision": None,
    "transformers": None,
    "accelerate": None,
    "einops": None,
    "timm": None,
    "faiss": "faiss-cpu",
    "insightface": None,
    "onnxruntime": None,
    "psutil": None,
}


def main() -> int:
    if sys.version_info[:2] < (3, 10):
        print(f"ERROR: Python 3.10+ is required; found {sys.version.split()[0]}.")
        return 2
    if sys.version_info[:2] != (3, 11):
        print(f"NOTE: Official Windows releases target Python 3.11; running on Python {sys.version.split()[0]}.")
    failed = []
    for module, package in REQUIRED.items():
        try:
            imported = importlib.import_module(module)
            version = getattr(imported, "__version__", "present")
            print(f"OK  {module}: {version}")
        except Exception as exc:
            failed.append((package or module, str(exc)))
            print(f"FAIL {module}: {exc}")
    if failed:
        print("\nMissing or broken components:")
        for package, error in failed:
            print(f"  - {package}: {error}")
        return 1

    import onnxruntime as ort
    import torch
    print(f"\nSystem: {platform.platform()}")
    print(f"PyTorch CUDA available: {torch.cuda.is_available()}")
    if torch.cuda.is_available():
        print(f"GPU: {torch.cuda.get_device_name(0)}")
    print(f"ONNX Runtime providers: {', '.join(ort.get_available_providers())}")
    print("Dependency verification passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
