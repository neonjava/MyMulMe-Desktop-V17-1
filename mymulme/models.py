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
    MASKRCNN_CONF_THRESHOLD,
    MASKRCNN_INPUT_MAX_SIZE,
    MASKRCNN_MAX_OBJECTS,
    MASKRCNN_MODEL_ID,
    MASKRCNN_WEIGHTS,
    MASKRCNN_WEIGHTS_VERSION,
    MASKRCNN_WEIGHTS_URL,
)
from .logging_config import LOGGER


def l2norm(v):
    v = np.asarray(v, dtype=np.float32).reshape(-1)
    n = np.linalg.norm(v)
    return v if n == 0 else v / n


def _is_cuda_memory_error(exc: BaseException) -> bool:
    message = str(exc).lower()
    return "out of memory" in message or "cuda error" in message or "cublas" in message


def _is_invalid_embedding_error(exc: BaseException) -> bool:
    return "non-finite embedding" in str(exc).lower()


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
            if self.device != "cuda" or not (
                _is_cuda_memory_error(exc) or _is_invalid_embedding_error(exc)
            ):
                raise
            LOGGER.warning("Jina CUDA inference produced an unusable result; retrying on CPU", exc_info=True)
            self.unload()
            self.force_cpu = True
            self.fell_back_to_cpu = True
            self.load()
            return operation()

    def encode_pil_image(self, img: Image.Image):
        def encode():
            self.load()
            image = img.convert("RGB")
            vector = self.model.encode_image(
                [image],
                batch_size=JINA_BATCH_SIZE,
                show_progress_bar=False,
                truncate_dim=self.truncate_dim,
                device=self.device,
            )
            result = l2norm(np.asarray(vector)[0])
            if not np.all(np.isfinite(result)):
                raise RuntimeError("Jina produced a non-finite embedding on CUDA")
            return result

        return self._with_cpu_retry(encode)

    def encode_image(self, path_or_image):
        if isinstance(path_or_image, Image.Image):
            return self.encode_pil_image(path_or_image)

        def encode():
            self.load()
            with Image.open(path_or_image) as im:
                image = im.convert("RGB")
                vector = self.model.encode_image(
                    [image],
                    batch_size=JINA_BATCH_SIZE,
                    show_progress_bar=False,
                    truncate_dim=self.truncate_dim,
                    device=self.device,
                )
            result = l2norm(np.asarray(vector)[0])
            if not np.all(np.isfinite(result)):
                raise RuntimeError("Jina produced a non-finite embedding on CUDA")
            return result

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
            item = {
                "embedding": l2norm(embedding),
                "bbox": [float(x) for x in face.bbox.tolist()],
                "det_score": float(getattr(face, "det_score", 0.0)),
            }
            keypoints = getattr(face, "kps", None)
            if keypoints is not None:
                item["kps"] = [[float(v) for v in point] for point in keypoints.tolist()]
            result.append(item)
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


class ObjectSegmentationService:
    """Lazy Mask R-CNN instance segmentation service with GPU mutual exclusion and CPU fallback."""

    MODEL_ID = MASKRCNN_MODEL_ID
    WEIGHTS_VERSION = MASKRCNN_WEIGHTS_VERSION

    def __init__(
        self,
        force_cpu: bool = False,
        conf_threshold: float = MASKRCNN_CONF_THRESHOLD,
        max_objects: int = MASKRCNN_MAX_OBJECTS,
    ):
        self.force_cpu = force_cpu
        self.conf_threshold = conf_threshold
        self.max_objects = max_objects
        self.model: Any = None
        self.device = "cpu"
        self.dtype_name = "float32"
        self.fell_back_to_cpu = False
        self.categories: list[str] = []

    @property
    def loaded(self) -> bool:
        return self.model is not None

    @property
    def runtime_description(self) -> str:
        state = "loaded" if self.model is not None else "not loaded"
        fallback = ", automatic CPU fallback" if self.fell_back_to_cpu else ""
        return f"{state}; {self.device}; {self.dtype_name}{fallback}"

    def load(self) -> None:
        if self.model is not None:
            if self.force_cpu and self.device == "cuda":
                self.unload()
            else:
                return

        import torch
        from torchvision.models.detection import maskrcnn_resnet50_fpn_v2, MaskRCNN_ResNet50_FPN_V2_Weights

        device = "cuda" if (not self.force_cpu and torch.cuda.is_available()) else "cpu"
        weights = MaskRCNN_ResNet50_FPN_V2_Weights.DEFAULT
        self.categories = list(weights.meta.get("categories", []))

        LOGGER.info("Loading Mask R-CNN %s weights=%s device=%s", self.MODEL_ID, self.WEIGHTS_VERSION, device)
        try:
            model = maskrcnn_resnet50_fpn_v2(weights=weights)
            model.eval()
            model.to(device)
            self.model = model
            self.device = device
            self.dtype_name = "float16" if device == "cuda" else "float32"
        except Exception as exc:
            if device == "cuda":
                LOGGER.warning("Mask R-CNN CUDA load failed; retrying on CPU: %s", exc)
                self.unload()
                self.fell_back_to_cpu = True
                self.device = "cpu"
                model = maskrcnn_resnet50_fpn_v2(weights=weights)
                model.eval()
                model.to("cpu")
                self.model = model
                self.dtype_name = "float32"
            else:
                raise

    def unload(self) -> None:
        self.model = None
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass

    def _prepare_image(self, img: Image.Image) -> tuple[Image.Image, int, int, int, int, float]:
        orig_w, orig_h = img.size
        max_dim = max(orig_w, orig_h)
        if max_dim > MASKRCNN_INPUT_MAX_SIZE:
            scale = MASKRCNN_INPUT_MAX_SIZE / float(max_dim)
            new_w = max(1, int(round(orig_w * scale)))
            new_h = max(1, int(round(orig_h * scale)))
            resized_img = img.resize((new_w, new_h), Image.Resampling.BILINEAR)
        else:
            new_w, new_h = orig_w, orig_h
            scale = 1.0
            resized_img = img
        return resized_img, orig_w, orig_h, new_w, new_h, scale

    def _run_inference(self, tensor):
        import torch
        if self.device == "cuda":
            with torch.inference_mode():
                with torch.autocast(device_type="cuda", dtype=torch.float16):
                    return self.model(tensor)
        else:
            with torch.inference_mode():
                return self.model(tensor)

    def segment_image(self, img: Image.Image) -> tuple[int, int, list[dict]]:
        """Run Mask R-CNN segmentation on a PIL Image and return (orig_w, orig_h, objects)."""
        import cv2
        import torchvision.transforms.functional as TF

        self.load()
        resized_img, orig_w, orig_h, new_w, new_h, _ = self._prepare_image(img.convert("RGB"))
        tensor = [TF.to_tensor(resized_img).to(self.device)]

        try:
            outputs = self._run_inference(tensor)
        except Exception as exc:
            if self.device == "cuda" and _is_cuda_memory_error(exc):
                LOGGER.warning("Mask R-CNN CUDA inference failed; retrying on CPU", exc_info=True)
                self.unload()
                self.force_cpu = True
                self.fell_back_to_cpu = True
                self.load()
                tensor = [TF.to_tensor(resized_img).to("cpu")]
                outputs = self._run_inference(tensor)
            else:
                raise

        output = outputs[0]
        boxes = output["boxes"].detach().cpu().numpy()
        labels = output["labels"].detach().cpu().numpy()
        scores = output["scores"].detach().cpu().numpy()
        masks = output["masks"].detach().cpu().numpy()

        # Filter by confidence threshold
        mask_indices = [i for i, s in enumerate(scores) if s >= self.conf_threshold]
        # Sort by confidence descending
        mask_indices.sort(key=lambda i: scores[i], reverse=True)
        # Keep maximum objects
        mask_indices = mask_indices[:self.max_objects]

        objects = []
        for idx in mask_indices:
            cid = int(labels[idx])
            cat_name = self.categories[cid] if 0 <= cid < len(self.categories) else f"class_{cid}"
            conf = float(scores[idx])
            box = boxes[idx]
            # Normalized bbox [x1, y1, x2, y2] in 0..1
            nx1 = max(0.0, min(1.0, float(box[0]) / new_w))
            ny1 = max(0.0, min(1.0, float(box[1]) / new_h))
            nx2 = max(0.0, min(1.0, float(box[2]) / new_w))
            ny2 = max(0.0, min(1.0, float(box[3]) / new_h))
            norm_bbox = [round(nx1, 5), round(ny1, 5), round(nx2, 5), round(ny2, 5)]

            # Mask binary array
            # A slightly firmer foreground threshold avoids the soft halo that
            # Mask R-CNN produces around people and furniture boundaries.
            bin_mask = (masks[idx, 0] > 0.60).astype(np.uint8)
            mask_pixels = int(np.count_nonzero(bin_mask))
            area_ratio = round(float(mask_pixels) / float(new_w * new_h), 5)
            if area_ratio == 0:
                area_ratio = round((nx2 - nx1) * (ny2 - ny1), 5)

            # Contours and polygon approximation
            contours, _ = cv2.findContours(bin_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if contours:
                largest = max(contours, key=cv2.contourArea)
                peri = cv2.arcLength(largest, True)
                # Preserve clothing, arms and leg contours.  The previous 0.5%
                # simplification visibly cut corners on people at display size.
                approx = cv2.approxPolyDP(largest, 0.001 * peri, True)
                if len(approx) >= 3:
                    poly = [[round(float(pt[0][0]) / new_w, 5), round(float(pt[0][1]) / new_h, 5)] for pt in approx]
                else:
                    poly = [[norm_bbox[0], norm_bbox[1]], [norm_bbox[2], norm_bbox[1]], [norm_bbox[2], norm_bbox[3]], [norm_bbox[0], norm_bbox[3]]]
            else:
                poly = [[norm_bbox[0], norm_bbox[1]], [norm_bbox[2], norm_bbox[1]], [norm_bbox[2], norm_bbox[3]], [norm_bbox[0], norm_bbox[3]]]

            objects.append({
                "class_id": cid,
                "label": cat_name,
                "confidence": round(conf, 4),
                "bbox_json": norm_bbox,
                "polygon_json": poly,
                "area_ratio": area_ratio,
            })

        return orig_w, orig_h, objects


def associate_faces_with_objects(
    face_rows: list[dict | Any],
    orig_w: int,
    orig_h: int,
    objects: list[dict],
) -> list[dict]:
    """Associate each detected face with a detected person mask using face-center containment and overlap."""
    import json
    import cv2

    face_overlays = []
    person_objects = [obj for obj in objects if obj.get("label") == "person"]

    for face in face_rows:
        fid = int(face["id"])
        fno = int(face["face_no"])
        det_score = float(face["det_score"] or 0.0)
        raw_bbox = json.loads(face["bbox"]) if isinstance(face["bbox"], str) else (face["bbox"] or [])

        if orig_w > 0 and orig_h > 0 and len(raw_bbox) == 4:
            nx1 = max(0.0, min(1.0, float(raw_bbox[0]) / orig_w))
            ny1 = max(0.0, min(1.0, float(raw_bbox[1]) / orig_h))
            nx2 = max(0.0, min(1.0, float(raw_bbox[2]) / orig_w))
            ny2 = max(0.0, min(1.0, float(raw_bbox[3]) / orig_h))
        else:
            nx1, ny1, nx2, ny2 = 0.0, 0.0, 0.0, 0.0

        norm_face_bbox = [round(nx1, 5), round(ny1, 5), round(nx2, 5), round(ny2, 5)]
        fcx = (nx1 + nx2) / 2.0
        fcy = (ny1 + ny2) / 2.0
        face_area = max(1e-6, (nx2 - nx1) * (ny2 - ny1))

        best_person_id = None
        best_score = -1.0

        for p_obj in person_objects:
            p_bbox = p_obj["bbox_json"] if isinstance(p_obj["bbox_json"], list) else json.loads(p_obj["bbox_json"])
            p_poly = p_obj["polygon_json"] if isinstance(p_obj["polygon_json"], list) else json.loads(p_obj["polygon_json"])

            # 1. Face-center containment
            center_contained = False
            if len(p_poly) >= 3:
                poly_pts = np.array(p_poly, dtype=np.float32)
                dist = cv2.pointPolygonTest(poly_pts, (fcx, fcy), False)
                if dist >= 0:
                    center_contained = True
            if not center_contained:
                if p_bbox[0] <= fcx <= p_bbox[2] and p_bbox[1] <= fcy <= p_bbox[3]:
                    center_contained = True

            # 2. Overlap (intersection / face_area)
            ix1 = max(nx1, p_bbox[0])
            iy1 = max(ny1, p_bbox[1])
            ix2 = min(nx2, p_bbox[2])
            iy2 = min(ny2, p_bbox[3])
            inter_area = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
            overlap = inter_area / face_area

            # Score combining containment and overlap
            score = (2.0 if center_contained else 0.0) + overlap
            if (center_contained or overlap > 0.2) and score > best_score:
                best_score = score
                best_person_id = p_obj.get("id") or p_obj.get("object_id")

        face_overlays.append({
            "face_id": fid,
            "face_no": fno,
            "bbox": norm_face_bbox,
            "confidence": round(det_score, 4),
            "linked_person_object_id": best_person_id,
        })

    return face_overlays
