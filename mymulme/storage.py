"""Resolve the configured photo volume without guessing a disk device."""
from pathlib import Path
import os
import re


def configured_device() -> Path:
    uuid = os.environ.get("MYMULME_DRIVE_UUID", "B02F-454F")
    if not re.fullmatch(r"[A-Za-z0-9-]+", uuid):
        raise ValueError("MYMULME_DRIVE_UUID must be a filesystem UUID")
    return Path("/dev/disk/by-uuid") / uuid


def mounted_photo_dir() -> Path | None:
    device = configured_device()
    if not device.exists():
        return None
    target = device.resolve()
    try:
        lines = Path("/proc/self/mounts").read_text().splitlines()
    except OSError:
        return None
    for line in lines:
        fields = line.split()
        if len(fields) < 2:
            continue
        unescape = lambda text: re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), text)
        source, mountpoint = map(unescape, fields[:2])
        if Path(source).resolve() == target:
            return Path(mountpoint) / "MyMulMe"
    return None


def resolve_photo_path(original: str | Path) -> Path:
    """Rebase only the known catalog root after its volume moves mount points."""
    from . import config
    path = Path(original)
    if path.is_file():
        return path
    roots = [config.EXTERNAL_PHOTO_DIR, Path("/run/media/neonjava/neonjava/MyMulMe")]
    current = config.find_external_photo_dir()
    for root in roots:
        try:
            relative = path.relative_to(root)
        except ValueError:
            continue
        candidate = (current / relative).resolve()
        if candidate.is_relative_to(current.resolve()) and candidate.is_file():
            return candidate
    return path


def drive_status() -> dict:
    from . import config
    path = config.find_external_photo_dir()
    available = config.is_external_drive_mounted()
    device = configured_device()
    return {"mounted": available, "path": str(path),
            "cache_path": str(path.parent / ".mymulme-model-cache"),
            "connected": device.exists(), "can_mount": device.exists() and not available,
            "message": f"Photos available at {path}" if available else
                "Photo folder unavailable. Check the configured drive and reconnect."}
