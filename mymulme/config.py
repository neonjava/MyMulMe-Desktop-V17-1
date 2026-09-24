"""Stable application and model configuration."""
from __future__ import annotations

from pathlib import Path
import os

# Auto-detect external or environment model cache
EXTERNAL_DRIVE_ROOT = Path("/run/media/neonjava/neonjava")
EXTERNAL_PHOTO_DIR = EXTERNAL_DRIVE_ROOT / "MyMulMe"
EXTERNAL_CACHE = EXTERNAL_DRIVE_ROOT / ".mymulme-model-cache"


def find_external_photo_dir() -> Path:
    """Locate the configured volume's photo folder without changing global paths."""
    configured = os.environ.get("MYMULME_PHOTO_DIR")
    if configured:
        return Path(configured).expanduser()
    from .storage import mounted_photo_dir
    mounted = mounted_photo_dir()
    if mounted is not None:
        return mounted
    return EXTERNAL_PHOTO_DIR


def is_external_drive_mounted() -> bool:
    """Check if the external drive with original photos is currently mounted."""
    try:
        configured = os.environ.get("MYMULME_PHOTO_DIR")
        from .storage import mounted_photo_dir
        photo_dir = Path(configured).expanduser() if configured else mounted_photo_dir()
        return photo_dir is not None and photo_dir.is_dir()
    except (OSError, PermissionError):
        return False


def mount_external_drive() -> tuple[bool, str]:
    """Attempt to mount the external photo drive via udisksctl. Returns (success, message)."""
    if is_external_drive_mounted():
        return True, f"Photos are available at {find_external_photo_dir()}"

    import shutil
    import subprocess

    udisksctl = shutil.which("udisksctl")
    from .storage import configured_device
    candidates = [str(configured_device())]
    last_err = ""
    if udisksctl:
        for dev in candidates:
            if Path(dev).exists():
                try:
                    res = subprocess.run([udisksctl, "mount", "--no-user-interaction", "-b", dev],
                                         capture_output=True, text=True, timeout=10)
                    if res.returncode == 0 or "AlreadyMounted" in res.stderr:
                        if is_external_drive_mounted():
                            return True, f"Photos are available at {find_external_photo_dir()}"
                    if res.stderr:
                        last_err = res.stderr.strip()
                except Exception as e:
                    last_err = str(e)

    if is_external_drive_mounted():
        return True, f"Photos are available at {find_external_photo_dir()}"

    return False, last_err or "Drive could not be mounted. Please ensure the USB drive is connected."

def resolve_model_cache_dir() -> Path:
    """Resolve the effective model cache directory across env vars, external drive, and local disk."""
    env_cache = os.environ.get("MYMULME_MODEL_CACHE")
    if env_cache and Path(env_cache).exists():
        return Path(env_cache)
    if EXTERNAL_CACHE.exists():
        return EXTERNAL_CACHE
    local_cache = Path.home() / ".cache" / "huggingface"
    return local_cache

MODEL_CACHE_DIR = resolve_model_cache_dir()
if (MODEL_CACHE_DIR / "huggingface").exists():
    os.environ.setdefault("HF_HOME", str(MODEL_CACHE_DIR / "huggingface"))
elif EXTERNAL_CACHE.exists():
    os.environ.setdefault("HF_HOME", str(EXTERNAL_CACHE / "huggingface"))
# The emotion checkpoint's Xet transfer can stall on the removable-drive cache;
# regular HTTP supports resumable downloads there and still honors HF_HOME.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

def resolve_insightface_root() -> Path:
    """Resolve valid root directory for InsightFace models across env, external drive, and local disk."""
    env_root = os.environ.get("INSIGHTFACE_HOME")
    if env_root and Path(env_root).exists():
        return Path(env_root)
    if EXTERNAL_CACHE.exists() and (EXTERNAL_CACHE / "insightface").exists():
        return EXTERNAL_CACHE / "insightface"
    default_root = Path.home() / ".insightface"
    try:
        if default_root.exists() and default_root.is_dir():
            return default_root
    except (OSError, PermissionError):
        pass
    local_cache = Path.home() / ".cache" / "insightface"
    local_cache.mkdir(parents=True, exist_ok=True)
    return local_cache

INSIGHTFACE_ROOT = resolve_insightface_root()

APP_NAME = "MyMulMe Desktop"
APP_VERSION = "17.1.0"
PRIVATE_GALLERY_THRESHOLD = max(0.65, float(os.environ.get("MYMULME_GALLERY_THRESHOLD", "0.65")))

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
UPLOAD_DIR = DATA_DIR / "uploads"
LOG_DIR = DATA_DIR / "logs"
LOG_PATH = LOG_DIR / "mymulme.log"

WEB_STATIC_DIR = Path(__file__).resolve().parent / "web_static"
WEB_HOST = os.environ.get("MYMULME_HOST", "127.0.0.1")
WEB_PORT = int(os.environ.get("MYMULME_PORT", "8000"))


# Expression model
EXPRESSION_MODEL_ID = "dima806/facial_emotions_image_detection"
EXPRESSION_MODEL_REVISION = "747cf16692eea925b54b7b543cf436848128b68d"

# Mask R-CNN Instance Segmentation Model (Scene Explorer)
MASKRCNN_MODEL_ID = "torchvision/maskrcnn_resnet50_fpn_v2"
MASKRCNN_WEIGHTS = "MaskRCNN_ResNet50_FPN_V2_Weights.DEFAULT"
MASKRCNN_WEIGHTS_VERSION = "COCO_V1.1"
MASKRCNN_WEIGHTS_URL = "https://download.pytorch.org/models/maskrcnn_resnet50_fpn_v2_coco-73cbd019.pth"
MASKRCNN_CONF_THRESHOLD = 0.55
MASKRCNN_MAX_OBJECTS = 30
MASKRCNN_INPUT_MAX_SIZE = 1280
