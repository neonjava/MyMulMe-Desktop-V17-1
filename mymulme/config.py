"""Stable application and model configuration."""
from __future__ import annotations

from pathlib import Path

APP_NAME = "MyMulMe Desktop"
APP_VERSION = "17.1.0"

# Pin both the weights repository and the external trust_remote_code repository.
# These commits were resolved from the respective official main branches on
# 2026-09-14. Changing either value requires rerunning the model smoke tests.
JINA_MODEL_ID = "jinaai/jina-clip-v2"
JINA_MODEL_REVISION = "e10d47f5691d0454a0fb5d13f46f2199b74cb436"
JINA_CODE_REVISION = "39e6a55ae971b59bea6e44675d237c99762e7ee2"
JINA_DIMENSION = 1024
JINA_BATCH_SIZE = 1
# Jina CLIP v2 can terminate inside the Windows CUDA/native layer on 4-GB
# cards before Python can catch an out-of-memory exception. Keep CUDA for
# cards with adequate headroom and select CPU proactively below this limit.
JINA_MIN_CUDA_VRAM_GIB = 6.0

INSIGHTFACE_MODEL = "buffalo_l"
INSIGHTFACE_DET_SIZE = (640, 640)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "mymulme.db"
THUMB_DIR = DATA_DIR / "thumbs"
LOG_DIR = DATA_DIR / "logs"
LOG_PATH = LOG_DIR / "mymulme.log"
