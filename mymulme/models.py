from __future__ import annotations

import gc
import logging
from typing import Any

import numpy as np
from PIL import Image

from .config import (
    INSIGHTFACE_DET_SIZE,
    INSIGHTFACE_MODEL,
    INSIGHTFACE_ROOT,
    JINA_BATCH_SIZE,
    JINA_CODE_REVISION,
    JINA_MIN_CUDA_VRAM_GIB,
    JINA_MODEL_ID,
    JINA_MODEL_REVISION,
)
from .logging_config import LOGGER


def l2norm(v):
    v = np.asarray(v, dtype=np.float32).reshape(-1)
    n = np.linalg.norm(v)
    return v if n == 0 else v / n


def _is_cuda_memory_error(exc: BaseException) -> bool:
    message = str(exc).lower()
    return "out of memory" in message or "cuda error" in message or "cublas" in message


class JinaService:
    """Lazy, revision-pinned Jina CLIP v2 service with automatic CPU fallback."""

    MODEL_ID = JINA_MODEL_ID
    MODEL_REVISION = JINA_MODEL_REVISION
    CODE_REVISION = JINA_CODE_REVISION

    def __init__(self, force_cpu: bool = False, truncate_dim: int | None = None):
        self.force_cpu = force_cpu
        self.truncate_dim = truncate_dim
        self.model: Any = None
        self.device = "cpu"
        self.dtype_name = "float32"
        self.fell_back_to_cpu = False
        self.device_policy = "not evaluated"

    @property
    def runtime_description(self) -> str:
        state = "loaded" if self.model is not None else "not loaded"
        fallback = ", automatic fallback" if self.fell_back_to_cpu else ""
        return f"{state}; {self.device}; {self.dtype_name}; {self.device_policy}{fallback}"

    def _cuda_has_safe_vram(self, torch_module) -> bool:
        if not torch_module.cuda.is_available():
            self.device_policy = "CUDA unavailable; CPU selected"
            return False
        try:
            total = int(torch_module.cuda.get_device_properties(0).total_memory)
            total_gib = total / (1024 ** 3)
        except Exception:
            LOGGER.warning("Could not determine CUDA VRAM; selecting safe CPU mode", exc_info=True)
            self.device_policy = "VRAM unknown; safe CPU selected"
            return False
        if total_gib < JINA_MIN_CUDA_VRAM_GIB:
            self.device_policy = (
                f"{total_gib:.1f}-GB GPU below {JINA_MIN_CUDA_VRAM_GIB:.0f}-GB "
                "Jina safety limit; CPU selected"
            )
            LOGGER.info("Jina %s", self.device_policy)
            return False
        self.device_policy = f"{total_gib:.1f}-GB GPU; CUDA FP16 selected"
        return True

    def _load_on(self, device: str) -> None:
        import torch
        from transformers import AutoModel
        try:
            import transformers.models.clip.modeling_clip as mclip
            if not hasattr(mclip, "clip_loss"):
                mclip.clip_loss = getattr(mclip, "image_text_contrastive_loss")
        except Exception:
            pass


        dtype = torch.float16 if device == "cuda" else torch.float32
        LOGGER.info(
            "Loading %s weights=%s code=%s device=%s dtype=%s",
            self.MODEL_ID, self.MODEL_REVISION, self.CODE_REVISION, device, dtype,
        )
        # The current Transformers dtype API is used. Optional optimized attention
        # is disabled for predictable operation on a GTX 1650-class 4 GB GPU.
        class _DtypeDeprecationFilter(logging.Filter):
            def filter(self, record):
                return "`torch_dtype` is deprecated!" not in record.getMessage()

        warning_filter = _DtypeDeprecationFilter()
        filtered_loggers = [
            logging.getLogger("transformers.configuration_utils"),
            logging.getLogger("transformers.modeling_utils"),
            logging.getLogger("transformers.pipelines"),
        ]
        for model_logger in filtered_loggers:
            model_logger.addFilter(warning_filter)
        try:
            # Some pinned upstream configuration metadata still contains the
            # legacy key even though MyMulMe uses dtype. Hide only that known,
            # harmless compatibility warning from the user console.
            self.model = AutoModel.from_pretrained(
                self.MODEL_ID,
                revision=self.MODEL_REVISION,
                code_revision=self.CODE_REVISION,
                trust_remote_code=True,
                dtype=dtype,
                low_cpu_mem_usage=True,
                use_text_flash_attn=False,
                use_vision_xformers=False,
            )
        finally:
            for model_logger in filtered_loggers:
                model_logger.removeFilter(warning_filter)
        self.model.eval()
        self.model.to(device)
        self.device = device
        self.dtype_name = "float16" if device == "cuda" else "float32"

    def load(self) -> None:
        if self.model is not None:
            if self.force_cpu and self.device == "cuda":
                self.unload()
            else:
                return
        import torch

        if self.force_cpu:
            self.device_policy = "Force CPU selected"
            use_cuda = False
        else:
            use_cuda = self._cuda_has_safe_vram(torch)
        if use_cuda:
            try:
                self._load_on("cuda")
                return
            except Exception as exc:
                if not _is_cuda_memory_error(exc):
                    raise
                LOGGER.warning("Jina CUDA load failed; retrying on CPU", exc_info=True)
                self.unload()
                self.fell_back_to_cpu = True
        self._load_on("cpu")

    def _with_cpu_retry(self, operation):
        try:
            return operation()
        except Exception as exc:
            if self.device != "cuda" or not _is_cuda_memory_error(exc):
                raise
            LOGGER.warning("Jina CUDA inference failed; retrying on CPU", exc_info=True)
            self.unload()
            self.force_cpu = True
            self.fell_back_to_cpu = True
            self.load()
            return operation()

    def encode_image(self, path: str):
        def encode():
            self.load()
            with Image.open(path) as im:
                image = im.convert("RGB")
                vector = self.model.encode_image(
                    [image],
                    batch_size=JINA_BATCH_SIZE,
                    show_progress_bar=False,
                    truncate_dim=self.truncate_dim,
                    device=self.device,
                )
            return l2norm(np.asarray(vector)[0])

        return self._with_cpu_retry(encode)

    def encode_text(self, text: str):
        def encode():
            self.load()
            import re
            
            # Decompose multi-condition queries
            parts = [p.strip() for p in re.split(r'\b(?:and|with)\b|,', text, flags=re.IGNORECASE) if p.strip()]
            if not parts:
                parts = [text]
                
            vectors = self.model.encode_text(
                parts,
                task="retrieval.query",
                batch_size=JINA_BATCH_SIZE,
                show_progress_bar=False,
                truncate_dim=self.truncate_dim,
                device=self.device,
            )
            vecs = np.asarray(vectors)
            mean_vec = np.mean(vecs, axis=0)
            return l2norm(mean_vec)

        return self._with_cpu_retry(encode)

    def unload(self) -> None:
        self.model = None
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass


class InsightFaceService:
    """Lazy InsightFace service; uses CUDA when available and otherwise CPU."""

    def __init__(self, force_cpu: bool = False, model_name: str = INSIGHTFACE_MODEL):
        self.force_cpu = force_cpu
        self.model_name = model_name
        self.app: Any = None
        self.provider: str | None = None
        self.fell_back_to_cpu = False

    def _providers(self):
        providers = ["CPUExecutionProvider"]
        if not self.force_cpu:
            try:
                # Importing Torch first makes its bundled CUDA/cuDNN DLLs visible
                # to ONNX Runtime on Windows without a separate CUDA Toolkit.
                try:
                    import torch
                    torch.cuda.is_available()
                except Exception:
                    LOGGER.info("PyTorch CUDA runtime could not be preloaded", exc_info=True)
                import onnxruntime as ort
                if hasattr(ort, "preload_dlls"):
                    try:
                        ort.preload_dlls()
                    except Exception:
                        LOGGER.info("ONNX Runtime DLL preloading was unavailable", exc_info=True)
                if "CUDAExecutionProvider" in ort.get_available_providers():
                    providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
            except Exception:
                LOGGER.info("Could not query ONNX Runtime providers", exc_info=True)
        return providers

    def _load_with(self, providers) -> None:
        from insightface.app import FaceAnalysis

        self.app = FaceAnalysis(name=self.model_name, root=str(INSIGHTFACE_ROOT), providers=providers)
        ctx = 0 if providers[0] == "CUDAExecutionProvider" else -1
        self.app.prepare(ctx_id=ctx, det_size=INSIGHTFACE_DET_SIZE)
        self.provider = providers[0]
        LOGGER.info("Loaded InsightFace %s with %s (root=%s)", self.model_name, self.provider, INSIGHTFACE_ROOT)

    def load(self) -> None:
        if self.app is not None:
            return
        providers = self._providers()
        try:
            self._load_with(providers)
        except Exception:
            if providers[0] != "CUDAExecutionProvider":
                raise
            LOGGER.warning("InsightFace CUDA provider failed; retrying on CPU", exc_info=True)
            self.unload()
            self.fell_back_to_cpu = True
            self._load_with(["CPUExecutionProvider"])

    def detect(self, path: str):
        self.load()
        import cv2

        img = cv2.imread(str(path))
        if img is None:
            raise RuntimeError(f"Could not open image: {path}")
        try:
            detected = self.app.get(img)
        except Exception:
            if self.provider != "CUDAExecutionProvider":
                raise
            LOGGER.warning("InsightFace CUDA inference failed; retrying on CPU", exc_info=True)
            self.unload()
            self.force_cpu = True
            self.fell_back_to_cpu = True
            self.load()
            detected = self.app.get(img)
        result = []
        for face in detected:
            embedding = getattr(face, "normed_embedding", None)
            if embedding is None:
                embedding = l2norm(face.embedding)
            result.append({
                "embedding": l2norm(embedding),
                "bbox": [float(x) for x in face.bbox.tolist()],
                "det_score": float(getattr(face, "det_score", 0.0)),
            })
        return result

    def best_face_embedding(self, path: str):
        faces = self.detect(path)
        if not faces:
            raise RuntimeError("No face detected in reference image.")
        faces.sort(key=lambda item: item.get("det_score", 0), reverse=True)
        return faces[0]["embedding"]

    def unload(self) -> None:
        self.app = None
        gc.collect()

class ExpressionService:
    def __init__(self, force_cpu: bool = False):
        self.force_cpu = force_cpu
        self.model = None
        self.processor = None
        self.device = "cpu"

    def load(self):
        if self.model is not None:
            return
        from transformers import AutoImageProcessor, AutoModelForImageClassification
        import torch
        from .config import EXPRESSION_MODEL_ID, EXPRESSION_MODEL_REVISION
        
        self.device = "cpu"
        if not self.force_cpu and torch.cuda.is_available():
            self.device = "cuda"
            
        self.processor = AutoImageProcessor.from_pretrained(
            EXPRESSION_MODEL_ID, revision=EXPRESSION_MODEL_REVISION
        )
        self.model = AutoModelForImageClassification.from_pretrained(
            EXPRESSION_MODEL_ID, revision=EXPRESSION_MODEL_REVISION,
            use_safetensors=True
        ).to(self.device)
        self.model.eval()

    def unload(self):
        self.model = None
        self.processor = None
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass

    def predict(self, image) -> dict:
        self.load()
        import torch
        inputs = self.processor(image, return_tensors="pt").to(self.device)
        with torch.no_grad():
            outputs = self.model(**inputs)
        probs = torch.nn.functional.softmax(outputs.logits, dim=-1)
        probs_dict = {}
        for i, label in self.model.config.id2label.items():
            prob = probs[0][i].item()
            # Map smiling/smile to happy
            if label.lower() in ("smiling", "smile"):
                label = "happy"
            probs_dict[label.lower()] = float(prob)
        return probs_dict
