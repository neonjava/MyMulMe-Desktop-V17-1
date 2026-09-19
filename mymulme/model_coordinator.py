"""Coordinated model lifecycle management ensuring GPU mutual exclusion and thread safety."""
from __future__ import annotations

import gc
import threading
from contextlib import contextmanager
from typing import Any, Generator, Optional

import numpy as np

from .logging_config import LOGGER
from .models import InsightFaceService, JinaService, ExpressionService, ObjectSegmentationService


class ModelCoordinator:
    """Thread-safe model coordinator ensuring mutual exclusion between large vision/language models.
    
    Guarantees:
    1. Jina CLIP v2, InsightFace, Expression, and Mask R-CNN never reside in GPU memory simultaneously.
    2. Model inference and loading are atomic with respect to other threads.
    3. Thread-safe switching between semantic, face, expression, and segmentation models.
    """

    def __init__(
        self,
        force_cpu: bool = False,
        jina_cls=JinaService,
        face_cls=InsightFaceService,
        expr_cls=ExpressionService,
        seg_cls=ObjectSegmentationService,
    ):
        self._lock = threading.RLock()
        self.force_cpu = force_cpu
        self._jina_cls = jina_cls
        self._face_cls = face_cls
        self._expr_cls = expr_cls
        self._seg_cls = seg_cls
        self._jina: Optional[Any] = None
        self._face: Optional[Any] = None
        self._expr: Optional[Any] = None
        self._seg: Optional[Any] = None

    @property
    def is_jina_loaded(self) -> bool:
        with self._lock:
            return self._jina is not None and getattr(self._jina, "loaded", True)

    @property
    def is_face_loaded(self) -> bool:
        with self._lock:
            return self._face is not None and getattr(self._face, "loaded", True)

    @property
    def is_expression_loaded(self) -> bool:
        with self._lock:
            return self._expr is not None

    @property
    def is_segmentation_loaded(self) -> bool:
        with self._lock:
            return self._seg is not None and (
                getattr(self._seg, "model", None) is not None or getattr(self._seg, "loaded", False)
            )

    def status(self) -> dict:
        """Inspect current coordinator and active model state."""
        with self._lock:
            active = "none"
            if self.is_jina_loaded:
                active = "jina"
            elif self.is_face_loaded:
                active = "face"
            elif self.is_expression_loaded:
                active = "expression"
            elif self.is_segmentation_loaded:
                active = "segmentation"
            return {
                "active_model": active,
                "jina_loaded": self.is_jina_loaded,
                "face_loaded": self.is_face_loaded,
                "expression_loaded": self.is_expression_loaded,
                "segmentation_loaded": self.is_segmentation_loaded,
            }

    @contextmanager
    def jina_context(self) -> Generator[Any, None, None]:
        """Acquire Jina CLIP service with mutual exclusion from conflicting models."""
        with self._lock:
            if self._face is not None:
                LOGGER.info("Coordinated unload of InsightFace prior to Jina execution")
                try:
                    self._face.unload()
                except Exception as e:
                    LOGGER.warning("Error unloading face service: %s", e)
                self._face = None
            if self._expr is not None:
                try:
                    self._expr.unload()
                except Exception as e:
                    LOGGER.warning("Error unloading expression service: %s", e)
                self._expr = None
            if self._seg is not None:
                LOGGER.info("Coordinated unload of Mask R-CNN prior to Jina execution")
                try:
                    self._seg.unload()
                except Exception as e:
                    LOGGER.warning("Error unloading segmentation service: %s", e)
                self._seg = None
            gc.collect()

            if self._jina is None:
                service = self._jina_cls(force_cpu=self.force_cpu)
                try:
                    service.load()
                    self._jina = service
                except Exception:
                    self._jina = None
                    gc.collect()
                    raise

            try:
                yield self._jina
            finally:
                pass

    @contextmanager
    def face_context(self) -> Generator[Any, None, None]:
        """Acquire InsightFace service with mutual exclusion from conflicting models."""
        with self._lock:
            if self._jina is not None:
                LOGGER.info("Coordinated unload of Jina CLIP prior to InsightFace execution")
                try:
                    self._jina.unload()
                except Exception as e:
                    LOGGER.warning("Error unloading jina service: %s", e)
                self._jina = None
            if self._expr is not None:
                try:
                    self._expr.unload()
                except Exception as e:
                    LOGGER.warning("Error unloading expression service: %s", e)
                self._expr = None
            if self._seg is not None:
                LOGGER.info("Coordinated unload of Mask R-CNN prior to InsightFace execution")
                try:
                    self._seg.unload()
                except Exception as e:
                    LOGGER.warning("Error unloading segmentation service: %s", e)
                self._seg = None
            gc.collect()

            if self._face is None:
                service = self._face_cls(force_cpu=self.force_cpu)
                try:
                    service.load()
                    self._face = service
                except Exception:
                    self._face = None
                    gc.collect()
                    raise

            try:
                yield self._face
            finally:
                pass

    @contextmanager
    def expression_context(self) -> Generator[Any, None, None]:
        """Acquire Expression service with mutual exclusion from conflicting models."""
        with self._lock:
            if self._jina is not None:
                self._jina.unload()
                self._jina = None
            if self._face is not None:
                self._face.unload()
                self._face = None
            if self._seg is not None:
                self._seg.unload()
                self._seg = None
            gc.collect()

            if self._expr is None:
                service = self._expr_cls(force_cpu=self.force_cpu)
                service.load()
                self._expr = service

            try:
                yield self._expr
            finally:
                pass

    @contextmanager
    def segmentation_context(self) -> Generator[Any, None, None]:
        """Acquire Mask R-CNN segmentation service with mutual exclusion from conflicting models."""
        with self._lock:
            if self._jina is not None:
                LOGGER.info("Coordinated unload of Jina CLIP prior to Segmentation execution")
                try:
                    self._jina.unload()
                except Exception as e:
                    LOGGER.warning("Error unloading jina service: %s", e)
                self._jina = None
            if self._face is not None:
                LOGGER.info("Coordinated unload of InsightFace prior to Segmentation execution")
                try:
                    self._face.unload()
                except Exception as e:
                    LOGGER.warning("Error unloading face service: %s", e)
                self._face = None
            if self._expr is not None:
                try:
                    self._expr.unload()
                except Exception as e:
                    LOGGER.warning("Error unloading expression service: %s", e)
                self._expr = None
            gc.collect()

            if self._seg is None:
                service = self._seg_cls(force_cpu=self.force_cpu)
                try:
                    service.load()
                    self._seg = service
                except Exception:
                    self._seg = None
                    gc.collect()
                    raise

            try:
                yield self._seg
            finally:
                pass

    def detect_expressions(self, image) -> dict:
        with self.expression_context() as expr:
            return expr.predict(image)

    def encode_text(self, text: str) -> np.ndarray:
        with self.jina_context() as jina:
            return jina.encode_text(text)

    def encode_image(self, path: str) -> np.ndarray:
        with self.jina_context() as jina:
            return jina.encode_image(path)

    def encode_pil_image(self, img) -> np.ndarray:
        with self.jina_context() as jina:
            return jina.encode_pil_image(img)

    def detect_faces(self, path: str) -> list[dict]:
        with self.face_context() as face:
            return face.detect(path)

    detect = detect_faces

    def best_face_embedding(self, path: str) -> np.ndarray:
        with self.face_context() as face:
            return face.best_face_embedding(path)

    def segment_image(self, img) -> tuple[int, int, list[dict]]:
        with self.segmentation_context() as seg:
            return seg.segment_image(img)

    def unload_all(self):
        with self._lock:
            if self._jina is not None:
                self._jina.unload()
                self._jina = None
            if self._face is not None:
                self._face.unload()
                self._face = None
            if self._expr is not None:
                self._expr.unload()
                self._expr = None
            if self._seg is not None:
                self._seg.unload()
                self._seg = None
            gc.collect()


# Global singleton instance
COORDINATOR = ModelCoordinator()
