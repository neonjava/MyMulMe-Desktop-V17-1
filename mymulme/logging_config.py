"""Application logging and friendly exception messages."""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
import sys
from typing import Tuple

from .config import LOG_DIR, LOG_PATH


def configure_logging() -> logging.Logger:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("mymulme")
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        handler = RotatingFileHandler(
            LOG_PATH, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter(
            "%(asctime)s | %(levelname)s | %(threadName)s | %(name)s | %(message)s"
        ))
        logger.addHandler(handler)
    return logger


LOGGER = configure_logging()


def friendly_exception(exc: BaseException) -> Tuple[str, str]:
    text = str(exc)
    lowered = text.lower()
    if isinstance(exc, ModuleNotFoundError):
        missing = getattr(exc, "name", None) or text
        return (
            "Required component is missing",
            f"The Python component '{missing}' is not installed. Run install.ps1, then retry.",
        )
    if "out of memory" in lowered or "cuda error" in lowered:
        return (
            "GPU memory is insufficient",
            "The operation could not fit in GPU memory. MyMulMe will use CPU on the next retry. "
            "Close GPU-heavy applications or enable Force CPU.",
        )
    if "no face detected" in lowered:
        return "No face detected", "Choose a clear, front-facing reference photograph and retry."
    if "could not open image" in lowered or "cannot identify image" in lowered:
        return "Image could not be opened", "The image may be missing, moved, or damaged."
    if "connection" in lowered or "huggingface" in lowered or "download" in lowered:
        return (
            "Model download failed",
            "The AI model could not be downloaded. Check the internet connection and retry. "
            "The detailed error was written to the application log.",
        )
    return (
        "Operation failed",
        "MyMulMe could not complete this operation. No stored metadata was removed. "
        "See the diagnostics log for technical details.",
    )


def install_exception_hook() -> None:
    def hook(exc_type, exc, tb):
        LOGGER.critical("Unhandled application exception", exc_info=(exc_type, exc, tb))
        sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = hook
