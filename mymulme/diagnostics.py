"""Non-destructive runtime diagnostics."""
from __future__ import annotations

import os
import platform
import sys
from typing import Dict

from .config import (
    APP_VERSION, DB_PATH, INSIGHTFACE_MODEL, JINA_CODE_REVISION,
    JINA_MODEL_ID, JINA_MODEL_REVISION, EXPRESSION_MODEL_ID, EXPRESSION_MODEL_REVISION,
    MASKRCNN_MODEL_ID, MASKRCNN_WEIGHTS, MASKRCNN_WEIGHTS_VERSION, MASKRCNN_WEIGHTS_URL,
)


def _gib(value: int | float) -> str:
    return f"{float(value) / (1024 ** 3):.1f} GB"


def collect_diagnostics(db, jina=None, face=None, seg=None) -> Dict[str, str]:
    result: Dict[str, str] = {
        "Application": f"MyMulMe Desktop V{APP_VERSION}",
        "Operating system": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "Python": sys.version.split()[0],
        "CPU": platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER", "Unknown"),
        "Database": str(DB_PATH.resolve()),
        "Jina model": JINA_MODEL_ID,
        "Jina weights revision": JINA_MODEL_REVISION,
        "Jina code revision": JINA_CODE_REVISION,
        "Expression model": EXPRESSION_MODEL_ID,
        "Expression revision": EXPRESSION_MODEL_REVISION,
        "Jina runtime": getattr(jina, "runtime_description", "not loaded") if jina else "not loaded",
        "InsightFace model": INSIGHTFACE_MODEL,
        "InsightFace provider": getattr(face, "provider", None) or "not loaded",
        "Mask R-CNN model": MASKRCNN_MODEL_ID,
        "Mask R-CNN weights": f"{MASKRCNN_WEIGHTS} ({MASKRCNN_WEIGHTS_VERSION})",
        "Mask R-CNN weights URL": MASKRCNN_WEIGHTS_URL,
        "Mask R-CNN runtime": getattr(seg, "runtime_description", "not loaded") if seg else "not loaded",
    }
    try:
        import psutil
        vm = psutil.virtual_memory()
        result["RAM"] = f"{_gib(vm.total)} total, {_gib(vm.available)} available"
    except Exception as exc:
        result["RAM"] = f"Unavailable ({exc})"
    try:
        import torch
        result["PyTorch"] = torch.__version__
        result["CUDA available"] = "Yes" if torch.cuda.is_available() else "No"
        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            result["GPU"] = f"{props.name} ({_gib(props.total_memory)} VRAM)"
            result["PyTorch CUDA"] = str(torch.version.cuda or "Unknown")
        else:
            result["GPU"] = "No CUDA GPU detected by PyTorch"
    except Exception as exc:
        result["PyTorch"] = f"Unavailable ({exc})"
        result["CUDA available"] = "No"
        result["GPU"] = "Unavailable"
    try:
        import onnxruntime as ort
        providers = ort.get_available_providers()
        result["ONNX Runtime providers"] = ", ".join(providers)
        result["CUDA provider"] = "CUDAExecutionProvider" if "CUDAExecutionProvider" in providers else "CPUExecutionProvider"
    except Exception as exc:
        result["ONNX Runtime providers"] = f"Unavailable ({exc})"
        result["CUDA provider"] = "Unavailable"
    stats = db.stats()
    result["Indexed images"] = str(stats["photos"] or 0)
    result["Face-indexed images"] = str(stats["face_indexed"] or 0)
    result["Detected faces"] = str(stats["faces"] or 0)
    result["Semantic vectors"] = str(stats["semantic_vectors"] or 0)
    return result
