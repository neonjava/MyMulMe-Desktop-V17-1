"""FastAPI web application backend for MyMulMe with async safety and model coordination."""
from __future__ import annotations

import asyncio
import base64
from contextlib import asynccontextmanager
import io
import json
import hashlib
import hmac
import logging
import math
import os
import shutil
import threading
import time
import uuid
import sys
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from fastapi import Cookie, Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from .config import (
    APP_NAME,
    APP_VERSION,
    DATA_DIR,
    DB_PATH,
    EXTERNAL_CACHE,
    EXTERNAL_PHOTO_DIR,
    INSIGHTFACE_ROOT,
    LOG_PATH,
    MODEL_CACHE_DIR,
    THUMB_DIR,
    UPLOAD_DIR,
    WEB_HOST,
    WEB_PORT,
    WEB_STATIC_DIR,
    is_external_drive_mounted,
    MASKRCNN_MODEL_ID,
    MASKRCNN_WEIGHTS,
    MASKRCNN_WEIGHTS_VERSION,
)
from .db import DB
from .diagnostics import collect_diagnostics
from .logging_config import LOGGER
from .model_coordinator import COORDINATOR
from .models import l2norm
from .search import SearchEngine
from .tasks import SCENE_MANAGER
from .storage import drive_status, resolve_photo_path

# Ensure required runtime directories exist
THUMB_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
WEB_STATIC_DIR.mkdir(parents=True, exist_ok=True)
RUN_DIR = DATA_DIR / "run"
RUN_DIR.mkdir(parents=True, exist_ok=True)

@asynccontextmanager
async def lifespan(app: FastAPI):
    import sys
    if get_db().remove_known_default_admin():
        LOGGER.warning("Removed insecure historical admin/admin123 account. Run tools/bootstrap_admin.py.")
    if "pytest" not in sys.modules and os.environ.get("MYMULME_PREWARM", "1") != "0":
        def _warmup_worker():
            try:
                LOGGER.info("Starting background neural model pre-warm...")
                COORDINATOR.encode_text("warmup")
                LOGGER.info("Background model pre-warm completed. Jina CLIP v2 is hot in memory.")
            except Exception as e:
                LOGGER.info("Background pre-warm skipped or deferred: %s", e)
        t = threading.Thread(target=_warmup_worker, daemon=True, name="ModelPreWarm")
        t.start()
    if "pytest" not in sys.modules and os.environ.get("MYMULME_AUTO_BACKFILL", "0") == "1":
        start_backfill()
    yield


app = FastAPI(
    title="MyMulMe Web",
    description="Local multi-modal photo search engine with light macOS aesthetic",
    version=APP_VERSION,
    lifespan=lifespan,
)

@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    LOGGER.error("Request failed: %s", request.url.path, exc_info=exc)
    if isinstance(exc, ImportError):
        detail = f"Model dependency unavailable: {exc}. Start with ./run.sh web using the project environment."
    else:
        detail = "Search or operation failed. See data/logs/mymulme.log for details."
    return JSONResponse(status_code=500, content={"detail": detail})


# Strict local CORS policy allowing loopback addresses while protecting against untrusted external sites
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1|testserver)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def validate_local_origin(request: Request, call_next):
    """Prevent CSRF/cross-origin mutations from untrusted external sites."""
    if request.method in ("POST", "PUT", "DELETE", "PATCH"):
        origin = request.headers.get("origin")
        if origin:
            try:
                from urllib.parse import urlparse
                parsed = urlparse(origin)
                allowed_hosts = {"127.0.0.1", "localhost", "testserver"}
                public_url = os.environ.get("MYMULME_PUBLIC_URL", "")
                if public_url:
                    allowed_hosts.add(urlparse(public_url).hostname)
                is_local = parsed.hostname in allowed_hosts
            except Exception:
                is_local = False
            if not is_local:
                LOGGER.warning("Blocked cross-origin mutation request from: %s", origin)
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail": f"Cross-origin requests from {origin} are forbidden."},
                )
    # The original desktop API is an administrator surface. In production it
    # must never become a public photo/search API through the HTTPS tunnel.
    production_mode = os.environ.get("MYMULME_PRODUCTION", "1") == "1" and "pytest" not in sys.modules
    path = request.url.path
    public_legacy = {"/api/auth/login", "/api/auth/logout", "/api/auth/me"}
    if production_mode and path.startswith("/api/") and not path.startswith("/api/v1/") and path not in public_legacy:
        token = request.cookies.get("mymulme_session", "")
        auth = request.headers.get("authorization", "")
        if auth.startswith("Bearer "):
            token = auth[7:].strip()
        legacy_user = get_db().get_user_by_session(token) if token else None
        if not legacy_user or legacy_user.get("role") != "admin":
            return JSONResponse(status_code=403, content={"detail": "Administrator access required."})
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'",
    )
    return response



# Global instances
_db_instance: Optional[DB] = None
_search_engine: Optional[SearchEngine] = None
_db_lock = threading.RLock()


def get_db() -> DB:
    global _db_instance
    with _db_lock:
        if _db_instance is None:
            _db_instance = DB(DB_PATH)
        return _db_instance


def get_searcher() -> SearchEngine:
    global _search_engine
    with _db_lock:
        if _search_engine is None:
            _search_engine = SearchEngine(get_db())
        return _search_engine


# --- Authentication & Authorization Dependencies ---
async def get_current_user(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    mymulme_session: Optional[str] = Cookie(default=None),
) -> Optional[Dict[str, Any]]:
    """Extract user from Authorization Bearer header or cookie. Returns None if unauthenticated."""
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:].strip()
    elif mymulme_session:
        token = mymulme_session.strip()

    if not token:
        return None

    db = get_db()
    return db.get_user_by_session(token)


async def require_user(user: Optional[Dict[str, Any]] = Depends(get_current_user)) -> Dict[str, Any]:
    """Require valid authenticated user."""
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


async def require_admin(user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    """Require administrator role."""
    if user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required for this action.",
        )
    return user


# --- Robust Indexing Coordinator ---
class IndexingJob:
    """State machine and telemetry tracker for disk scanning and model indexing."""

    def __init__(self):
        self.lock = threading.RLock()
        self.cancel_event = threading.Event()
        self.thread: Optional[threading.Thread] = None
        self.active: bool = False
        self.kind: str = "both"
        self.folder: str = ""
        self.stage: str = "idle"  # idle, scanning, semantic, face, completed, completed_with_errors, cancelled, error
        self.total_scanned: int = 0
        self.total_photos: int = 0
        self.semantic_pending: int = 0
        self.semantic_successful: int = 0
        self.semantic_skipped: int = 0
        self.semantic_failed: int = 0
        self.face_pending: int = 0
        self.face_successful: int = 0
        self.face_skipped: int = 0
        self.face_failed: int = 0
        self.phash_pending: int = 0
        self.phash_processed: int = 0
        self.expr_pending: int = 0
        self.expr_processed: int = 0
        self.backfill_active: bool = False
        self.current_step: int = 0
        self.total_steps: int = 0
        self.speed_ips: float = 0.0
        self.time_per_image: float = 0.0
        self.start_time: float = 0.0
        self.elapsed: float = 0.0
        self.eta: float = 0.0
        self.errors: List[str] = []
        self.node_states: List[int] = [0] * 48  # 0=pending, 1=active, 2=completed, 3=skipped, 4=error

    def reset_for_start(self, folder: str, kind: str):
        with self.lock:
            self.active = True
            self.kind = kind
            self.folder = folder
            self.stage = "starting"
            self.total_scanned = 0
            self.total_photos = 0
            self.semantic_pending = 0
            self.semantic_successful = 0
            self.semantic_skipped = 0
            self.semantic_failed = 0
            self.face_pending = 0
            self.face_successful = 0
            self.face_skipped = 0
            self.face_failed = 0
            self.current_step = 0
            self.total_steps = 0
            self.speed_ips = 0.0
            self.time_per_image = 0.0
            self.start_time = time.time()
            self.elapsed = 0.0
            self.eta = 0.0
            self.errors = []
            self.cancel_event.clear()
            self.node_states = [0] * 48

    def update_telemetry(self, current_step: int, total_steps: int, t0: float):
        with self.lock:
            self.current_step = current_step
            self.total_steps = max(total_steps, 1)
            now = time.time()
            self.elapsed = max(0.001, now - t0)
            if self.current_step > 0:
                self.speed_ips = round(self.current_step / self.elapsed, 2)
                self.time_per_image = round(self.elapsed / self.current_step, 3)
                remaining_steps = max(0, self.total_steps - self.current_step)
                self.eta = round(remaining_steps * self.time_per_image, 1)
            # Update 48-node distributed map
            ratio = min(1.0, self.current_step / self.total_steps)
            completed_nodes = min(48, int(ratio * 48))
            for i in range(48):
                if i < completed_nodes:
                    self.node_states[i] = 2  # completed
                elif i == completed_nodes and self.active:
                    self.node_states[i] = 1  # active
                else:
                    self.node_states[i] = 0  # pending

    def to_dict(self) -> Dict[str, Any]:
        with self.lock:
            elapsed = time.time() - self.start_time if self.active and self.start_time > 0 else self.elapsed
            return {
                "active": self.active,
                "kind": self.kind,
                "folder": self.folder,
                "stage": self.stage,
                "total_scanned": self.total_scanned,
                "total_photos": self.total_photos,
                "current_step": self.current_step,
                "total_steps": self.total_steps,
                "semantic": {
                    "pending": self.semantic_pending,
                    "successful": self.semantic_successful,
                    "skipped": self.semantic_skipped,
                    "failed": self.semantic_failed,
                },
"face": {
                    "pending": self.face_pending,
                    "successful": self.face_successful,
                    "skipped": self.face_skipped,
                    "failed": self.face_failed,
                },
                "expression": {
                    "pending": self.expr_pending,
                    "processed": self.expr_processed,
                },
                "phash": {
                    "pending": self.phash_pending,
                    "processed": self.phash_processed,
                },
                "speed_ips": self.speed_ips,
                "time_per_image": self.time_per_image,
                "elapsed": round(elapsed, 1),
                "eta": self.eta,
                "errors": list(self.errors[-20:]),  # return up to 20 recent errors
                "node_states": list(self.node_states),
            }


INDEX_JOB = IndexingJob()


# --- Pydantic Schemas with Strict Bounds ---
class TagUpdate(BaseModel):
    tags: List[str] = Field(..., max_length=100)


class BulkTagRequest(BaseModel):
    photo_ids: List[int] = Field(..., min_length=1, max_length=5000)
    tags: List[str] = Field(..., min_length=1, max_length=50)


class BulkRemoveTagRequest(BaseModel):
    photo_ids: List[int] = Field(..., min_length=1, max_length=5000)
    tag: str = Field(..., min_length=1, max_length=100)


class NotesUpdate(BaseModel):
    notes: str = Field(..., max_length=10000)


class SemanticSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    k: int = Field(default=50, ge=1, le=200)


class FaceSearchRequest(BaseModel):
    photo_id: Optional[int] = None
    face_id: Optional[int] = None
    k: int = Field(default=50, ge=1, le=200)


class HybridSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    photo_id: Optional[int] = None
    face_id: Optional[int] = None
    beta: float = Field(default=1.0, ge=0.0, le=50.0)
    k: int = Field(default=50, ge=1, le=200)


class StartIndexRequest(BaseModel):
    folder: str = Field(..., min_length=1)
    kind: str = Field(default="both", pattern="^(semantic|face|both)$")


class UserLoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=50)
    password: str = Field(..., min_length=1, max_length=100)
    otp: Optional[str] = Field(default=None, min_length=6, max_length=8)


class UserRegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_-]+$")
    password: str = Field(..., min_length=4, max_length=100)
    full_name: str = Field(default="", max_length=100)


class SubjectSearchRequest(BaseModel):
    photo_id: int = Field(..., ge=1)
    subject_type: str = Field(..., pattern="^(face|object)$")
    subject_id: int = Field(..., ge=1)
    k: int = Field(default=50, ge=1, le=200)


# --- Utilities ---
MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB limit
MAX_PIXELS = 50_000_000  # 50 Megapixels max decompression bomb safety
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def make_thumbnail_file(source_path: str, photo_id: int) -> Optional[Path]:
    thumb_path = THUMB_DIR / f"{photo_id}.jpg"
    if thumb_path.exists():
        return thumb_path
    try:
        p = resolve_photo_path(source_path)
        if not p.exists():
            return None
        with Image.open(p) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((360, 270), Image.Resampling.LANCZOS)
            im.save(thumb_path, format="JPEG", quality=85)
        return thumb_path
    except Exception as exc:
        LOGGER.warning("Could not create thumbnail for photo %s: %s", photo_id, exc)
        return None


def svg_placeholder_thumbnail(filename: str, width: int = 360, height: int = 270) -> Response:
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
        <defs>
            <linearGradient id="g" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stop-color="#f0f2f5"/>
                <stop offset="100%" stop-color="#e4e7eb"/>
            </linearGradient>
        </defs>
        <rect width="100%" height="100%" fill="url(#g)" rx="8"/>
        <g fill="none" stroke="#9aa0a6" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" transform="translate({width/2 - 24}, {height/2 - 32})">
            <rect x="3" y="3" width="42" height="42" rx="4"/>
            <circle cx="15" cy="15" r="4"/>
            <path d="m41 33-11-11-18 18"/>
        </g>
        <text x="50%" y="{height/2 + 28}" text-anchor="middle" font-family="-apple-system,sans-serif" font-size="12" fill="#5f6368" font-weight="500">
            {filename[:28] + ('...' if len(filename) > 28 else '')}
        </text>
        <text x="50%" y="{height/2 + 46}" text-anchor="middle" font-family="-apple-system,sans-serif" font-size="10" fill="#ea8600" font-weight="600">
            Drive Unmounted
        </text>
    </svg>"""
    return Response(content=svg, media_type="image/svg+xml")


# --- Authentication Endpoints ---
def _valid_totp(secret: str, code: str, at_time: Optional[int] = None) -> bool:
    """Validate an RFC 6238 SHA-1 TOTP across adjacent time windows."""
    try:
        key = base64.b32decode(secret.upper() + "=" * (-len(secret) % 8))
        counter = int(at_time or time.time()) // 30
        for offset in (-1, 0, 1):
            digest = hmac.new(key, struct.pack(">Q", counter + offset), hashlib.sha1).digest()
            pos = digest[-1] & 0x0F
            value = (struct.unpack(">I", digest[pos:pos + 4])[0] & 0x7FFFFFFF) % 1_000_000
            if hmac.compare_digest(f"{value:06d}", code.strip()):
                return True
    except Exception:
        return False
    return False

@app.post("/api/auth/login")
async def auth_login(req: UserLoginRequest, response: Response):
    """Log in user and return session token with cookie."""
    db = get_db()
    user = db.authenticate_user(req.username, req.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    totp_secret = db.admin_totp_secret(int(user["id"])) if user.get("role") == "admin" else None
    if totp_secret and (not req.otp or not _valid_totp(totp_secret, req.otp)):
        raise HTTPException(status_code=401, detail="A valid administrator authenticator code is required.")
    if os.environ.get("MYMULME_PRODUCTION", "1") == "1" and "pytest" not in sys.modules and user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Use live face verification for participant access.")
    token = db.create_session(user["id"])
    response.set_cookie(
        key="mymulme_session",
        value=token,
        httponly=True,
        secure=os.environ.get("MYMULME_PUBLIC_URL", "").startswith("https://"),
        samesite="lax",
        max_age=86400 * 7,
    )
    payload = {
        "success": True,
        "user": user,
    }
    if "pytest" in sys.modules or os.environ.get("MYMULME_EXPOSE_BEARER_TOKEN") == "1":
        payload["token"] = token
    return payload


@app.post("/api/auth/logout")
async def auth_logout(
    response: Response,
    user: Optional[Dict[str, Any]] = Depends(get_current_user),
    authorization: Optional[str] = Header(default=None),
    mymulme_session: Optional[str] = Cookie(default=None),
):
    """Terminate current user session."""
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:].strip()
    elif mymulme_session:
        token = mymulme_session.strip()

    if token:
        db = get_db()
        db.invalidate_session(token)

    response.delete_cookie(key="mymulme_session")
    return {"success": True, "message": "Logged out successfully."}


@app.get("/api/auth/me")
async def auth_me(user: Optional[Dict[str, Any]] = Depends(get_current_user)):
    """Return currently authenticated user profile or guest state."""
    if not user:
        return {"authenticated": False, "user": None}
    return {"authenticated": True, "user": user}


@app.post("/api/auth/register")
async def auth_register(req: UserRegisterRequest):
    """Register a new standard user."""
    db = get_db()
    user = db.create_user(
        username=req.username,
        password=req.password,
        role="user",
        full_name=req.full_name,
    )
    if not user:
        raise HTTPException(status_code=400, detail="Username already exists or is invalid.")
    return {"success": True, "user": user}


@app.get("/api/admin/users")
async def admin_list_users(admin: Dict[str, Any] = Depends(require_admin)):
    """List all registered users (Admin only)."""
    db = get_db()
    return {"users": db.list_users()}


# --- API Endpoints ---
@app.get("/api/status")
async def get_status():
    """Retrieve system diagnostics, hardware status, and database statistics."""
    def _collect():
        db = get_db()
        diag = collect_diagnostics(
            db,
            jina=getattr(COORDINATOR, "_jina", None),
            face=getattr(COORDINATOR, "_face", None),
            seg=getattr(COORDINATOR, "_seg", None),
        )
        drive_mounted = is_external_drive_mounted()
        stats = db.stats()
        return {
            "app_name": APP_NAME,
            "app_version": APP_VERSION,
            "external_drive": drive_status(),
            "model_cache": {
                "resolved_path": str(MODEL_CACHE_DIR),
                "jina_cached": (Path.home() / ".cache" / "huggingface" / "hub" / "models--jinaai--jina-clip-v2").exists(),
                "insightface_cached": (INSIGHTFACE_ROOT / "models" / "buffalo_l").exists() or EXTERNAL_CACHE.exists(),
            },
            "database": {
                "path": str(DB_PATH),
                "total_photos": stats["photos"],
                "semantic_indexed": stats["semantic_indexed"],
                "face_indexed": stats["face_indexed"],
                "semantic_vectors": stats["semantic_vectors"],
                "detected_faces": stats["faces"],
                "tags": stats["tags"],
            },
            "diagnostics": diag,
        }
    return await asyncio.to_thread(_collect)


@app.post("/api/drive/mount")
async def mount_drive_endpoint(admin: Dict[str, Any] = Depends(require_admin)):
    """Attempt to mount the external photo drive and return updated mount status."""
    def _mount():
        from .config import mount_external_drive
        success, message = mount_external_drive()
        return {**drive_status(), "success": success, "message": message}
    return await asyncio.to_thread(_mount)


@app.get("/api/drive/status")
async def drive_status_endpoint(admin: Dict[str, Any] = Depends(require_admin)):
    """Return current external photo drive mount status."""
    return await asyncio.to_thread(drive_status)


@app.get("/api/photos")
async def list_photos(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    folder: Optional[str] = None,
    tag: Optional[str] = None,
    has_notes: Optional[bool] = None,
    search: Optional[str] = None,
    event_name: Optional[str] = None,
    sort: str = Query(default="date_desc", pattern="^(date_desc|date_asc|uploaded_desc)$"),
):
    """Retrieve paginated photos with metadata."""
    def _fetch():
        db = get_db()
        rows, total = db.list_photos_paginated(
            page=page,
            page_size=page_size,
            folder=folder,
            tag=tag,
            has_notes=has_notes,
            search=search,
            event_name=event_name,
            sort=sort,
        )
        items = []
        for r in rows:
            pid = int(r["id"])
            tags = db.tags_for(pid)
            items.append({
                "id": pid,
                "filename": r["filename"],
                "folder": r["folder"],
                "path": r["path"],
                "width": r["width"],
                "height": r["height"],
                "file_size": r["file_size"],
                "notes": r["notes"] or "",
                "event_name": r["event_name"],
                "captured_at": r["captured_at"],
                "uploaded_at": r["uploaded_at"],
                "date_source": r["date_source"],
                "indexed_semantic": bool(r["indexed_semantic"]),
                "indexed_face": bool(r["indexed_face"]),
                "tags": tags,
                "thumb_url": f"/api/photos/{pid}/thumbnail",
                "file_url": f"/api/photos/{pid}/file",
            })
        total_pages = math.ceil(total / page_size) if total > 0 else 1
        return {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": total_pages,
            "items": items,
            "drive_mounted": is_external_drive_mounted(),
        }
    return await asyncio.to_thread(_fetch)


@app.get("/api/photos/{photo_id}")
async def get_photo_detail(photo_id: int):
    """Retrieve complete metadata and detected faces for a single photo."""
    def _fetch():
        db = get_db()
        r = db.photo(photo_id)
        if r is None:
            raise HTTPException(status_code=404, detail="Photo not found")
        tags = db.tags_for(photo_id)
        face_rows = db.faces_for(photo_id)
        faces = []
        for f in face_rows:
            bbox = json.loads(f["bbox"]) if f["bbox"] else None
            faces.append({
                "face_id": int(f["id"]),
                "face_no": int(f["face_no"]),
                "bbox": bbox,
                "det_score": float(f["det_score"] or 0.0),
                "dim": int(f["dim"]),
            })
        file_exists = False
        try:
            file_exists = Path(r["path"]).exists()
        except Exception:
            file_exists = False
        return {
            "id": int(r["id"]),
            "filename": r["filename"],
            "folder": r["folder"],
            "path": r["path"],
            "width": r["width"],
            "height": r["height"],
            "file_size": r["file_size"],
            "notes": r["notes"] or "",
            "indexed_semantic": bool(r["indexed_semantic"]),
            "indexed_face": bool(r["indexed_face"]),
            "tags": tags,
            "faces": faces,
            "file_exists": file_exists,
            "drive_mounted": is_external_drive_mounted(),
            "thumb_url": f"/api/photos/{photo_id}/thumbnail",
            "file_url": f"/api/photos/{photo_id}/file",
        }
    return await asyncio.to_thread(_fetch)


@app.get("/api/photos/{photo_id}/thumbnail")
async def get_thumbnail(photo_id: int):
    """Serve cached JPEG thumbnail or placeholder."""
    thumb_path = THUMB_DIR / f"{photo_id}.jpg"
    if thumb_path.exists():
        return FileResponse(
            thumb_path,
            media_type="image/jpeg",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    def _generate_or_fallback():
        db = get_db()
        row = db.photo(photo_id)
        if row is None:
            return None, None
        created = make_thumbnail_file(row["path"], photo_id)
        return created, row["filename"]

    created, filename = await asyncio.to_thread(_generate_or_fallback)
    if filename is None:
        raise HTTPException(status_code=404, detail="Photo record not found")
    if created and created.exists():
        return FileResponse(
            created,
            media_type="image/jpeg",
            headers={"Cache-Control": "public, max-age=86400"},
        )
    return svg_placeholder_thumbnail(filename)


@app.get("/api/photos/{photo_id}/file")
async def get_photo_file(photo_id: int):
    """Serve full original photo file if accessible; fallback to thumbnail if unmounted."""
    def _resolve_file():
        db = get_db()
        row = db.photo(photo_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Photo record not found")
        file_path = resolve_photo_path(row["path"])
        try:
            if file_path.exists() and file_path.is_file():
                media_type = "image/jpeg"
                if file_path.suffix.lower() == ".png":
                    media_type = "image/png"
                elif file_path.suffix.lower() == ".webp":
                    media_type = "image/webp"
                return True, file_path, media_type, row["path"], row["filename"]
        except Exception:
            pass
        return False, None, None, row["path"], row["filename"]

    exists, file_path, media_type, orig_path, filename = await asyncio.to_thread(_resolve_file)
    if exists and file_path:
        return FileResponse(file_path, media_type=media_type)

    thumb_path = THUMB_DIR / f"{photo_id}.jpg"
    if thumb_path.exists():
        return FileResponse(
            thumb_path,
            media_type="image/jpeg",
            headers={"X-External-Drive-Mounted": "false", "X-Original-Path": orig_path},
        )
    return svg_placeholder_thumbnail(filename)


@app.post("/api/search/semantic")
async def search_semantic(req: SemanticSearchRequest):
    """Semantic vector search across library using text prompt."""
    query = req.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    def _search():
        vec = COORDINATOR.encode_text(query)
        db = get_db()
        searcher = get_searcher()
        hits = searcher.semantic_search(vec, k=req.k * 3)
        from mymulme.search import deduplicate_results
        hits, _ = deduplicate_results(hits, db)
        hits = hits[:req.k]
        results = []
        for pid, score in hits:
            r = db.photo(pid)
            if r:
                results.append({
                    "id": pid,
                    "score": round(float(score), 4),
                    "filename": r["filename"],
                    "folder": r["folder"],
                    "width": r["width"],
                    "height": r["height"],
                    "notes": r["notes"] or "",
                    "tags": db.tags_for(pid),
                    "thumb_url": f"/api/photos/{pid}/thumbnail",
                })
        return {"query": query, "count": len(results), "results": results}

    return await asyncio.to_thread(_search)


@app.post("/api/search/face")
async def search_face_json(req: FaceSearchRequest):
    """Face search using a face vector from an existing photo in the database."""
    if req.face_id is None and req.photo_id is None:
        raise HTTPException(status_code=400, detail="Must provide either photo_id or face_id")

    def _search():
        db = get_db()
        face_vec = None
        source_info = {}
        if req.face_id is not None:
            frow = db.conn.execute("SELECT photo_id, embedding, dim FROM faces WHERE id=?", (req.face_id,)).fetchone()
            if frow:
                face_vec = np.frombuffer(frow["embedding"], dtype=np.float32, count=frow["dim"])
                source_info = {"face_id": req.face_id, "photo_id": frow["photo_id"]}
        elif req.photo_id is not None:
            frow = db.conn.execute("SELECT id, embedding, dim FROM faces WHERE photo_id=? ORDER BY det_score DESC LIMIT 1", (req.photo_id,)).fetchone()
            if frow:
                face_vec = np.frombuffer(frow["embedding"], dtype=np.float32, count=frow["dim"])
                source_info = {"face_id": frow["id"], "photo_id": req.photo_id}

        if face_vec is None:
            raise HTTPException(status_code=404, detail="No face embedding found for the specified photo_id or face_id")

        searcher = get_searcher()
        hits = searcher.face_search(face_vec, k=req.k * 3)
        from mymulme.search import deduplicate_results
        hits, _ = deduplicate_results(hits, db)
        hits = hits[:req.k]
        results = []
        for pid, score in hits:
            r = db.photo(pid)
            if r:
                results.append({
                    "id": pid,
                    "score": round(float(score), 4),
                    "filename": r["filename"],
                    "folder": r["folder"],
                    "notes": r["notes"] or "",
                    "tags": db.tags_for(pid),
                    "thumb_url": f"/api/photos/{pid}/thumbnail",
                })
        return {"source": source_info, "count": len(results), "results": results}

    return await asyncio.to_thread(_search)


@app.post("/api/photos/{photo_id}/scene-analysis")
async def trigger_scene_analysis(
    photo_id: int,
    wait: bool = Query(default=False),
    force: bool = Query(default=False),
):
    """Start on-demand scene analysis or return valid cache."""
    def _run():
        db = get_db()
        photo = db.photo(photo_id)
        if not photo:
            raise HTTPException(status_code=404, detail="Photo not found.")

        payload, is_cached = SCENE_MANAGER.start_analysis(photo_id, db, COORDINATOR, wait=wait, force=force)
        res = {
            "photo_id": photo_id,
            "status": payload.get("status", "queued"),
            "job_state": payload.get("job_state", payload.get("status", "queued")),
            "cached": is_cached,
            "source_quality": payload.get("source_quality", "original"),
            "model_metadata": payload.get("model_metadata", {
                "model_id": MASKRCNN_MODEL_ID,
                "model_version": MASKRCNN_WEIGHTS_VERSION,
            }),
        }
        if payload.get("status") == "complete":
            for k in ("image_width", "image_height", "face_overlays", "object_overlays"):
                if k in payload:
                    res[k] = payload[k]
        elif payload.get("status") == "error":
            res["error_text"] = payload.get("error_text", "Analysis failed.")
        return res

    return await asyncio.to_thread(_run)


@app.get("/api/photos/{photo_id}/scene-analysis")
async def get_scene_analysis_status(photo_id: int):
    """Retrieve scene analysis status (idle/queued/analyzing/complete/error) and complete overlay payload."""
    def _fetch():
        db = get_db()
        photo = db.photo(photo_id)
        if not photo:
            raise HTTPException(status_code=404, detail="Photo not found.")

        payload = SCENE_MANAGER.get_analysis_payload(photo_id, db)
        return payload

    return await asyncio.to_thread(_fetch)


@app.post("/api/search/subject")
async def search_subject(req: SubjectSearchRequest):
    """Search library photos by selected face or object subject."""
    def _search():
        db = get_db()
        photo = db.photo(req.photo_id)
        if not photo:
            raise HTTPException(status_code=404, detail="Photo not found.")

        searcher = get_searcher()
        from mymulme.search import deduplicate_results

        if req.subject_type == "face":
            # Reuses stored InsightFace embedding and visibility-aware face search
            face_row = db.conn.execute(
                "SELECT id, photo_id, face_no, bbox, embedding, dim, det_score FROM faces WHERE id=? AND photo_id=?",
                (req.subject_id, req.photo_id),
            ).fetchone()
            if not face_row:
                raise HTTPException(status_code=404, detail="Face not found for this photo.")

            face_vec = np.frombuffer(face_row["embedding"], dtype=np.float32, count=face_row["dim"])
            cand_k = max(req.k * 3, 100)
            multi_hits = searcher.multi_search(
                face_vec=face_vec,
                k=cand_k,
                weights={"face": 1.0, "semantic": 0.0, "expression": 0.0, "color": 0.0},
            )

            formatted_hits = [(h["photo_id"], h["final_score"]) for h in multi_hits]
            deduped_hits, _ = deduplicate_results(formatted_hits, db)
            deduped_hits = deduped_hits[:req.k]

            results = []
            for pid, score in deduped_hits:
                r = db.photo(pid)
                if r:
                    results.append({
                        "id": pid,
                        "score": round(float(score), 4),
                        "filename": r["filename"],
                        "folder": r["folder"],
                        "width": r["width"],
                        "height": r["height"],
                        "notes": r["notes"] or "",
                        "tags": db.tags_for(pid),
                        "thumb_url": f"/api/photos/{pid}/thumbnail",
                    })

            raw_bbox = json.loads(face_row["bbox"]) if face_row["bbox"] else []
            subject_meta = {
                "photo_id": req.photo_id,
                "subject_type": "face",
                "subject_id": req.subject_id,
                "face_no": int(face_row["face_no"]),
                "confidence": float(face_row["det_score"] or 0.0),
                "bbox": raw_bbox,
            }
            return {
                "subject": subject_meta,
                "count": len(results),
                "results": results,
            }

        elif req.subject_type == "object":
            # Crop the selected object from original or cached thumbnail,
            # obtain Jina image embedding, combine with detected label text embedding,
            # search existing semantic photo vectors, then apply duplicate suppression.
            obj = db.get_scene_object(req.subject_id, photo_id=req.photo_id)
            if not obj:
                raise HTTPException(status_code=404, detail="Object not found for this photo.")

            bbox = json.loads(obj["bbox_json"]) if isinstance(obj["bbox_json"], str) else obj["bbox_json"]
            label = str(obj["label"])
            conf = float(obj["confidence"])

            # Resolve image source
            orig_path = Path(photo["path"])
            thumb_path = THUMB_DIR / f"{req.photo_id}.jpg"
            img = None
            if orig_path.exists() and orig_path.is_file():
                try:
                    img = Image.open(orig_path)
                    img.load()
                except Exception:
                    img = None
            if img is None:
                if thumb_path.exists() and thumb_path.is_file():
                    img = Image.open(thumb_path)
                    img.load()
                else:
                    raise HTTPException(status_code=404, detail="Source image unavailable for crop.")

            img_w, img_h = img.size
            cx1 = max(0, min(img_w - 1, int(round(bbox[0] * img_w))))
            cy1 = max(0, min(img_h - 1, int(round(bbox[1] * img_h))))
            cx2 = max(cx1 + 1, min(img_w, int(round(bbox[2] * img_w))))
            cy2 = max(cy1 + 1, min(img_h, int(round(bbox[3] * img_h))))

            cropped = img.crop((cx1, cy1, cx2, cy2))

            label_vec = np.asarray(COORDINATOR.encode_text(label), dtype=np.float32)
            try:
                img_vec = np.asarray(COORDINATOR.encode_pil_image(cropped), dtype=np.float32)
                if not np.all(np.isfinite(img_vec)):
                    raise ValueError("object crop produced a non-finite embedding")
                combined_vec = l2norm(0.6 * img_vec + 0.4 * label_vec)
            except Exception as exc:
                # Some very small or low-detail crops produce NaNs in Jina CLIP v2.
                # The COCO label remains a useful, deterministic retrieval query and
                # keeps subject search operational instead of returning no results.
                LOGGER.warning("Object crop embedding unavailable; using label-only search: %s", exc)
                combined_vec = l2norm(label_vec)

            hits = searcher.semantic_search(combined_vec, k=req.k * 3)
            deduped_hits, _ = deduplicate_results(hits, db)
            deduped_hits = deduped_hits[:req.k]

            results = []
            for pid, score in deduped_hits:
                r = db.photo(pid)
                if r:
                    results.append({
                        "id": pid,
                        "score": round(float(score), 4),
                        "filename": r["filename"],
                        "folder": r["folder"],
                        "width": r["width"],
                        "height": r["height"],
                        "notes": r["notes"] or "",
                        "tags": db.tags_for(pid),
                        "thumb_url": f"/api/photos/{pid}/thumbnail",
                    })

            subject_meta = {
                "photo_id": req.photo_id,
                "subject_type": "object",
                "subject_id": req.subject_id,
                "label": label,
                "confidence": conf,
                "bbox": bbox,
            }
            return {
                "subject": subject_meta,
                "count": len(results),
                "results": results,
            }

    return await asyncio.to_thread(_search)


@app.post("/api/faces/detect-preview")
async def detect_faces_preview(file: UploadFile = File(...)):
    """Quick face pre-validation for uploaded reference photos."""
    chunks = []
    total_bytes = 0
    chunk_size = 64 * 1024
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total_bytes += len(chunk)
        if total_bytes > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="File too large (max 20 MB).")
        chunks.append(chunk)

    contents = b"".join(chunks)
    if len(contents) == 0:
        raise HTTPException(status_code=400, detail="Empty upload file.")

    temp_name = f"preview_{uuid.uuid4().hex}.tmp"
    temp_path = UPLOAD_DIR / temp_name

    def _detect():
        try:
            with Image.open(io.BytesIO(contents)) as im:
                im.verify()
            temp_path.write_bytes(contents)
            faces = COORDINATOR.detect_faces(str(temp_path))
            return {
                "faces_detected": len(faces),
                "has_face": len(faces) > 0,
                "scores": [round(float(f.get("det_score", 0)), 3) for f in faces[:3]]
            }
        except Exception as e:
            return {"faces_detected": 0, "has_face": False, "error": str(e)}
        finally:
            if temp_path.exists():
                try:
                    temp_path.unlink()
                except Exception:
                    pass

    return await asyncio.to_thread(_detect)


@app.post("/api/search/face-upload")
async def search_face_upload(
    file: UploadFile = File(...),
    k: int = Form(50),
):
    """Face search using an uploaded reference image with strict validation."""
    if k < 1 or k > 200:
        raise HTTPException(status_code=400, detail="Parameter k must be between 1 and 200")

    # Read bytes incrementally up to MAX_UPLOAD_BYTES without buffering oversized files
    chunks = []
    total_bytes = 0
    chunk_size = 64 * 1024  # 64 KB
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total_bytes += len(chunk)
        if total_bytes > MAX_UPLOAD_BYTES:
            try:
                await file.close()
            except Exception:
                pass
            raise HTTPException(
                status_code=413,
                detail=f"File too large. Maximum upload size is {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
            )
        chunks.append(chunk)

    contents = b"".join(chunks)
    if len(contents) == 0:
        raise HTTPException(status_code=400, detail="Empty upload file.")

    # Random generated temporary file path independent of user-supplied filename
    temp_name = f"upload_{uuid.uuid4().hex}.tmp"
    temp_path = UPLOAD_DIR / temp_name

    def _process_upload():
        try:
            # Verify actual image content with Pillow
            try:
                with Image.open(io.BytesIO(contents)) as im:
                    im.verify()
                    if im.width * im.height > MAX_PIXELS:
                        raise HTTPException(status_code=400, detail="Image pixel resolution exceeds 50 Megapixel safety limit.")
            except HTTPException:
                raise
            except Exception as e:
                raise HTTPException(status_code=400, detail=f"Invalid image format: {str(e)}")

            # Write sanitized file
            temp_path.write_bytes(contents)

            # Model inference under coordinator lock
            try:
                face_vec = COORDINATOR.best_face_embedding(str(temp_path))
            except Exception as exc:
                err_msg = str(exc)
                if "No face detected" in err_msg:
                    raise HTTPException(
                        status_code=422,
                        detail="No human face detected in the uploaded photo. InsightFace requires an image with a visible face (portrait, group photo, or selfie).",
                    )
                raise HTTPException(status_code=422, detail=f"Face extraction failed: {err_msg}")

            db = get_db()
            searcher = get_searcher()
            hits = searcher.face_search(face_vec, k=k)

            results = []
            for pid, score in hits:
                r = db.photo(pid)
                if r:
                    results.append({
                        "id": pid,
                        "score": round(float(score), 4),
                        "filename": r["filename"],
                        "folder": r["folder"],
                        "notes": r["notes"] or "",
                        "tags": db.tags_for(pid),
                        "thumb_url": f"/api/photos/{pid}/thumbnail",
                    })

            return {"count": len(results), "results": results}
        finally:
            temp_path.unlink(missing_ok=True)

    return await asyncio.to_thread(_process_upload)


@app.post("/api/search/hybrid")
async def search_hybrid(req: HybridSearchRequest):
    """Combined text + face search using restored contract: S_final = S_semantic + beta * S_face."""
    query = req.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Query text cannot be empty")
    if req.face_id is None and req.photo_id is None:
        raise HTTPException(status_code=400, detail="Must specify either face_id or photo_id for face identity reference")

    def _search():
        db = get_db()
        face_vec = None
        if req.face_id is not None:
            frow = db.conn.execute("SELECT embedding, dim FROM faces WHERE id=?", (req.face_id,)).fetchone()
            if frow:
                face_vec = np.frombuffer(frow["embedding"], dtype=np.float32, count=frow["dim"])
        elif req.photo_id is not None:
            frow = db.conn.execute("SELECT embedding, dim FROM faces WHERE photo_id=? ORDER BY det_score DESC LIMIT 1", (req.photo_id,)).fetchone()
            if frow:
                face_vec = np.frombuffer(frow["embedding"], dtype=np.float32, count=frow["dim"])

        if face_vec is None:
            raise HTTPException(status_code=404, detail="Valid face embedding could not be resolved for hybrid search")

        query_vec = COORDINATOR.encode_text(query)
        searcher = get_searcher()
        hits = searcher.hybrid(query_vec, face_vec, k=req.k * 3, beta=req.beta)
        from mymulme.search import deduplicate_results
        hits, _ = deduplicate_results(hits, db)
        hits = hits[:req.k]

        results = []
        for pid, total, ss, fs in hits:
            r = db.photo(pid)
            if r:
                results.append({
                    "id": pid,
                    "total_score": round(float(total), 4),
                    "semantic_score": round(float(ss), 4),
                    "face_score": round(float(fs), 4),
                    "filename": r["filename"],
                    "folder": r["folder"],
                    "notes": r["notes"] or "",
                    "tags": db.tags_for(pid),
                    "thumb_url": f"/api/photos/{pid}/thumbnail",
                })
        return {
            "query": query,
            "beta": req.beta,
            "formula": "S_final = S_semantic + beta * S_face",
            "count": len(results),
            "results": results,
        }

    return await asyncio.to_thread(_search)


@app.post("/api/search/hybrid-upload")
async def search_hybrid_upload(
    file: UploadFile = File(...),
    query: str = Form(...),
    beta: float = Form(10.0),
    k: int = Form(100),
):
    """Hybrid multi-modal search combining a semantic text query and an uploaded targeted face image."""
    query = query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Semantic query text cannot be empty")
    if k < 1 or k > 200:
        raise HTTPException(status_code=400, detail="Parameter k must be between 1 and 200")
    if beta < 0.0 or beta > 50.0:
        raise HTTPException(status_code=400, detail="Parameter beta must be between 0.0 and 50.0")

    # Read bytes incrementally up to MAX_UPLOAD_BYTES without buffering oversized files
    chunks = []
    total_bytes = 0
    chunk_size = 64 * 1024  # 64 KB
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total_bytes += len(chunk)
        if total_bytes > MAX_UPLOAD_BYTES:
            try:
                await file.close()
            except Exception:
                pass
            raise HTTPException(
                status_code=413,
                detail=f"File too large. Maximum upload size is {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
            )
        chunks.append(chunk)

    contents = b"".join(chunks)
    if len(contents) == 0:
        raise HTTPException(status_code=400, detail="Empty upload file.")

    temp_name = f"hybrid_upload_{uuid.uuid4().hex}.tmp"
    temp_path = UPLOAD_DIR / temp_name

    def _process_hybrid_upload():
        try:
            # Verify actual image content with Pillow
            try:
                with Image.open(io.BytesIO(contents)) as im:
                    im.verify()
                    if im.width * im.height > MAX_PIXELS:
                        raise HTTPException(status_code=400, detail="Image pixel resolution exceeds 50 Megapixel safety limit.")
            except HTTPException:
                raise
            except Exception as e:
                raise HTTPException(status_code=400, detail=f"Invalid image format: {str(e)}")

            # Write sanitized file
            temp_path.write_bytes(contents)

            # 1. Extract target face embedding under coordinator lock
            try:
                face_vec = COORDINATOR.best_face_embedding(str(temp_path))
            except Exception as exc:
                err_msg = str(exc)
                if "No face detected" in err_msg:
                    raise HTTPException(
                        status_code=422,
                        detail="No human face detected in the uploaded photo. Hybrid Search combines a semantic text prompt with a target face identity. Please upload a photo with a visible face, or use Semantic Search.",
                    )
                raise HTTPException(status_code=422, detail=f"Target face extraction failed: {err_msg}")

            # 2. Encode semantic query
            query_vec = COORDINATOR.encode_text(query)

            db = get_db()
            searcher = get_searcher()
            hits = searcher.hybrid(query_vec, face_vec, k=k * 3, beta=beta)
            from mymulme.search import deduplicate_results
            hits, _ = deduplicate_results(hits, db)
            hits = hits[:k]

            results = []
            for pid, total, ss, fs in hits:
                r = db.photo(pid)
                if r:
                    results.append({
                        "id": pid,
                        "total_score": round(float(total), 4),
                        "semantic_score": round(float(ss), 4),
                        "face_score": round(float(fs), 4),
                        "filename": r["filename"],
                        "folder": r["folder"],
                        "notes": r["notes"] or "",
                        "tags": db.tags_for(pid),
                        "thumb_url": f"/api/photos/{pid}/thumbnail",
                    })

            return {
                "query": query,
                "beta": beta,
                "target_source": "upload",
                "formula": "S_final = S_semantic + beta * S_face",
                "count": len(results),
                "results": results,
            }
        finally:
            temp_path.unlink(missing_ok=True)

    return await asyncio.to_thread(_process_hybrid_upload)


@app.get("/api/tags")
async def get_all_tags():
    """List all tags and their photo counts."""
    def _fetch():
        db = get_db()
        rows = db.tag_counts()
        return [{"name": r["name"], "count": r["count"]} for r in rows]
    return await asyncio.to_thread(_fetch)


@app.get("/api/folders")
async def get_all_folders():
    """List all distinct photo folders in the database."""
    def _fetch():
        db = get_db()
        return db.all_folders()
    return await asyncio.to_thread(_fetch)


@app.post("/api/photos/{photo_id}/tags")
async def set_photo_tags(photo_id: int, req: TagUpdate):
    """Replace all tags for a single photo."""
    def _update():
        db = get_db()
        if not db.photo(photo_id):
            raise HTTPException(status_code=404, detail="Photo not found")
        db.replace_tags(photo_id, req.tags)
        return {"id": photo_id, "tags": db.tags_for(photo_id)}
    return await asyncio.to_thread(_update)


@app.post("/api/photos/{photo_id}/notes")
async def set_photo_notes(photo_id: int, req: NotesUpdate):
    """Update user notes for a photo."""
    def _update():
        db = get_db()
        if not db.photo(photo_id):
            raise HTTPException(status_code=404, detail="Photo not found")
        db.set_notes(photo_id, req.notes)
        return {"id": photo_id, "notes": req.notes}
    return await asyncio.to_thread(_update)


@app.post("/api/photos/bulk-tags")
async def bulk_add_tags(req: BulkTagRequest):
    """Add one or more tags to multiple photos."""
    def _update():
        db = get_db()
        db.add_tags(req.photo_ids, req.tags)
        return {"updated_count": len(req.photo_ids), "tags": req.tags}
    return await asyncio.to_thread(_update)


@app.post("/api/photos/bulk-remove-tag")
async def bulk_remove_tag(req: BulkRemoveTagRequest):
    """Remove a specific tag from multiple photos."""
    def _update():
        db = get_db()
        db.remove_tag(req.photo_ids, req.tag)
        return {"updated_count": len(req.photo_ids), "removed_tag": req.tag}
    return await asyncio.to_thread(_update)


# --- User Portal Endpoints (My Photos & Face Matching) ---
@app.post("/api/user/photos/upload")
async def user_upload_photo(
    file: UploadFile = File(...),
    user: Dict[str, Any] = Depends(require_user),
    metadata: str = Form("{}"),
):
    """Upload a personal photo, store in data/uploads/users/<user_id>, generate thumb, index, and record ownership."""
    from .photo_metadata import PhotoMetadata, save_upload_metadata
    from pydantic import ValidationError
    try:
        upload_metadata = PhotoMetadata.model_validate_json(metadata)
    except ValidationError:
        raise HTTPException(422, "Invalid upload metadata")
    chunks = []
    total_bytes = 0
    chunk_size = 64 * 1024
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total_bytes += len(chunk)
        if total_bytes > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail=f"File too large. Max size {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
        chunks.append(chunk)

    contents = b"".join(chunks)
    if not contents:
        raise HTTPException(status_code=400, detail="Empty upload file.")

    ext = Path(file.filename or "upload.jpg").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        ext = ".jpg"

    user_dir = UPLOAD_DIR / "users" / str(user["id"])
    user_dir.mkdir(parents=True, exist_ok=True)
    saved_name = f"{uuid.uuid4().hex}{ext}"
    saved_path = user_dir / saved_name

    def _process_user_photo():
        exif_date = None
        try:
            with Image.open(io.BytesIO(contents)) as im:
                from datetime import datetime
                raw_date = im.getexif().get(306)
                try:
                    raw_date = im.getexif().get_ifd(34665).get(36867) or raw_date
                except (KeyError, TypeError, AttributeError):
                    pass
                if raw_date:
                    try:
                        exif_date = datetime.strptime(str(raw_date), "%Y:%m:%d %H:%M:%S").isoformat()
                    except ValueError:
                        pass
                w, h = im.size
                if w * h > MAX_PIXELS:
                    raise HTTPException(status_code=400, detail="Image exceeds 50 Megapixel safety limit.")
                if im.getexif().get(274, 1) in (5, 6, 7, 8):
                    w, h = h, w
                im.verify()
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid image format: {str(e)}")

        saved_path.write_bytes(contents)
        db = get_db()
        photo_id = db.add_photo(
            path=str(saved_path),
            width=w,
            height=h,
            file_size=len(contents),
        )
        save_upload_metadata(db, photo_id, upload_metadata, exif_date=exif_date,
                             content_sha256=hashlib.sha256(contents).hexdigest())
        with db._lock:
            db.conn.execute("UPDATE photos SET filename=? WHERE id=?", (Path(file.filename or saved_name).name, photo_id))
        db.link_user_photo(user["id"], photo_id)

        # Generate thumbnail
        thumb_path = THUMB_DIR / f"{photo_id}.jpg"
        try:
            with Image.open(saved_path) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((360, 270), Image.Resampling.LANCZOS)
                thumb_path.parent.mkdir(parents=True, exist_ok=True)
                im.save(thumb_path, "JPEG", quality=85)
        except Exception as e:
            LOGGER.warning("Could not create thumbnail for uploaded photo %d: %s", photo_id, e)

        # Index face and semantic vectors for instant searchability
        try:
            detected = COORDINATOR.detect_faces(str(saved_path))
            db.replace_faces(photo_id, detected)
        except Exception as e:
            LOGGER.warning("Could not extract face vectors for uploaded photo %d: %s", photo_id, e)

        try:
            sem_vec = COORDINATOR.encode_image(str(saved_path))
            db.save_semantic(photo_id, sem_vec)
        except Exception as e:
            LOGGER.warning("Could not extract semantic vector for uploaded photo %d: %s", photo_id, e)

        searcher = get_searcher()
        searcher.invalidate_cache()

        return {
            "success": True,
            "photo_id": photo_id,
            "filename": file.filename or saved_name,
            "width": w,
            "height": h,
            "thumb_url": f"/api/photos/{photo_id}/thumbnail",
        }

    return await asyncio.to_thread(_process_user_photo)


@app.get("/api/user/photos")
async def get_user_photos(user: Dict[str, Any] = Depends(require_user)):
    """Retrieve all photos uploaded by or associated with the logged-in user."""
    def _fetch():
        db = get_db()
        pids = db.get_user_photo_ids(user["id"])
        results = []
        for pid in pids:
            r = db.photo(pid)
            if r:
                results.append({
                    "id": pid,
                    "filename": r["filename"],
                    "folder": r["folder"],
                    "width": r["width"],
                    "height": r["height"],
                    "notes": r["notes"] or "",
                    "tags": db.tags_for(pid),
                    "thumb_url": f"/api/photos/{pid}/thumbnail",
                    "file_url": f"/api/photos/{pid}/file",
                })
        return {"count": len(results), "photos": results}
    return await asyncio.to_thread(_fetch)


@app.post("/api/user/find-my-photos")
async def find_my_photos(
    file: UploadFile = File(...),
    k: int = Form(100),
    user: Dict[str, Any] = Depends(require_user),
):
    """User uploads their selfie/portrait to match and retrieve all photos across the library where their face appears."""
    chunks = []
    total_bytes = 0
    chunk_size = 64 * 1024
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total_bytes += len(chunk)
        if total_bytes > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="File too large (max 20 MB).")
        chunks.append(chunk)

    contents = b"".join(chunks)
    if not contents:
        raise HTTPException(status_code=400, detail="Empty upload file.")

    temp_name = f"user_match_{uuid.uuid4().hex}.tmp"
    temp_path = UPLOAD_DIR / temp_name

    def _match():
        try:
            with Image.open(io.BytesIO(contents)) as im:
                im.verify()
            temp_path.write_bytes(contents)

            faces = COORDINATOR.detect_faces(str(temp_path))
            if not faces:
                raise HTTPException(
                    status_code=422,
                    detail="No face detected in the reference photo. Please upload a clear front-facing portrait or selfie.",
                )

            primary_face = max(faces, key=lambda f: f.get("det_score", 0))
            face_vec = primary_face["embedding"]

            searcher = get_searcher()
            db = get_db()
            hits = searcher.face_search(face_vec, k=min(k, 200))

            results = []
            for pid, score in hits:
                r = db.photo(pid)
                if r:
                    results.append({
                        "id": pid,
                        "score": round(float(score), 4),
                        "similarity_pct": f"{int(round(float(score) * 100))}%",
                        "filename": r["filename"],
                        "folder": r["folder"],
                        "notes": r["notes"] or "",
                        "tags": db.tags_for(pid),
                        "thumb_url": f"/api/photos/{pid}/thumbnail",
                        "file_url": f"/api/photos/{pid}/file",
                    })

            return {
                "matched_count": len(results),
                "reference_detection_confidence": round(float(primary_face.get("det_score", 1.0)), 3),
                "results": results,
            }
        finally:
            temp_path.unlink(missing_ok=True)

    return await asyncio.to_thread(_match)


# --- Indexing Worker ---

def _run_backfill_worker():
    import time
    from mymulme.image_utils import compute_dhash
    db = get_db()
    job = INDEX_JOB
    with job.lock:
        if job.backfill_active:
            return
        job.backfill_active = True
        
    try:
        photos = db.conn.execute("SELECT id, path, phash FROM photos").fetchall()
        
        with job.lock:
            job.phash_pending = sum(1 for p in photos if not p['phash'])
            job.expr_pending = db.conn.execute("SELECT count(*) FROM faces WHERE attributes IS NULL OR attributes NOT LIKE '%expressions%'").fetchone()[0]
        
        # 1. Backfill hashes
        for p in photos:
            if p['phash']:
                continue
            pid = p['id']
            path = p['path']
            # try thumb first
            thumb_path = THUMB_DIR / f"thumb_{pid}.jpg"
            target_path = str(thumb_path) if thumb_path.exists() else path
            
            try:
                h = compute_dhash(target_path)
                if h:
                    db.conn.execute("UPDATE photos SET phash=? WHERE id=?", (h, pid))
                    db.conn.commit()
            except Exception:
                pass
                
            with job.lock:
                job.phash_processed += 1
                job.phash_pending = max(0, job.phash_pending - 1)
        
        # 2. Backfill expressions
        faces = db.conn.execute("SELECT id, photo_id, bbox, attributes FROM faces WHERE attributes IS NULL OR attributes NOT LIKE '%expressions%'").fetchall()
        for f in faces:
            fid = f['id']
            pid = f['photo_id']
            bbox_str = f['bbox']
            
            row = db.photo(pid)
            if not row: continue
            
            path = row['path']
            
            # Since expressions need the original image or at least a good crop,
            # we try to read the original image. If offline, we can't extract high quality crops easily
            # from thumbnails if the thumbnail is small. We'll try original first, then thumbnail with scaled bbox.
            import os
            import json
            import cv2
            
            target_path = path if os.path.exists(path) else str(THUMB_DIR / f"thumb_{pid}.jpg")
            if not os.path.exists(target_path):
                with job.lock:
                    job.expr_processed += 1
                    job.expr_pending = max(0, job.expr_pending - 1)
                continue
                
            try:
                img = cv2.imread(target_path)
                if img is not None:
                    # scale bbox if using thumbnail
                    if target_path != path:
                        # simple assumption: thumbnail was generated with cv2.resize or similar keeping aspect ratio?
                        # It's better to just skip if original is missing to avoid bad crops,
                        # but instructions say "It must work when external drive is offline using cached thumbnails".
                        # Let's see if we can just crop
                        h, w = img.shape[:2]
                        orig_w, orig_h = row['width'] or w, row['height'] or h
                        scale_x = w / float(orig_w)
                        scale_y = h / float(orig_h)
                        bbox = json.loads(bbox_str)
                        if len(bbox) == 4:
                            x1, y1, x2, y2 = bbox
                            x1, x2 = int(x1 * scale_x), int(x2 * scale_x)
                            y1, y2 = int(y1 * scale_y), int(y2 * scale_y)
                            crop = img[max(0, y1):min(h, y2), max(0, x1):min(w, x2)]
                            if crop.size > 0:
                                crop_rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
                                from PIL import Image
                                pil_crop = Image.fromarray(crop_rgb)
                                probs = COORDINATOR.detect_expressions(pil_crop)
                                
                                attrs = json.loads(f['attributes'] or "{}")
                                attrs["expressions"] = probs
                                from mymulme.config import EXPRESSION_MODEL_ID, EXPRESSION_MODEL_REVISION
                                attrs["expression_model"] = EXPRESSION_MODEL_ID
                                attrs["expression_version"] = EXPRESSION_MODEL_REVISION
                                db.conn.execute("UPDATE faces SET attributes=? WHERE id=?", (json.dumps(attrs), fid))
                                db.conn.commit()
            except Exception:
                pass
                
            with job.lock:
                job.expr_processed += 1
                job.expr_pending = max(0, job.expr_pending - 1)
                
    finally:
        with job.lock:
            job.backfill_active = False

def start_backfill():
    import threading
    t = threading.Thread(target=_run_backfill_worker, daemon=True, name="BackfillWorker")
    t.start()


def _run_indexing_worker(folder_str: str, kind: str):
    """Background thread worker for folder scanning and model indexing."""
    db = get_db()
    searcher = get_searcher()
    job = INDEX_JOB
    t0 = time.time()

    try:
        folder = Path(folder_str)
        if not folder.exists() or not folder.is_dir():
            with job.lock:
                job.stage = "error"
                job.errors.append(f"Folder does not exist or is not a directory: {folder_str}")
                job.active = False
            return

        with job.lock:
            job.stage = "scanning"

        # Step 1: Scan files
        img_exts = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
        scanned_paths = []
        for root, _, files in os.walk(folder):
            if job.cancel_event.is_set():
                break
            for f in sorted(files):
                if Path(f).suffix.lower() in img_exts:
                    scanned_paths.append(os.path.join(root, f))

        if job.cancel_event.is_set():
            with job.lock:
                job.stage = "cancelled"
                job.active = False
            return

        with job.lock:
            job.total_scanned = len(scanned_paths)
            job.total_photos = len(scanned_paths)

        if not scanned_paths:
            with job.lock:
                job.stage = "completed"
                job.active = False
            return

        # Step 2: Register in database
        photo_ids = []
        for p in scanned_paths:
            if job.cancel_event.is_set():
                break
            try:
                with Image.open(p) as im:
                    w, h = im.size
            except Exception:
                w, h = None, None
            pid = db.add_photo(p, width=w, height=h, commit=False)
            photo_ids.append(pid)
        db.commit()

        # Determine steps and filter pending work BEFORE loading models
        do_semantic = kind in ("semantic", "both")
        do_face = kind in ("face", "both")

        semantic_to_process = [pid for pid in photo_ids if db.needs_index(pid, "semantic")] if do_semantic else []
        semantic_skipped_count = len(photo_ids) - len(semantic_to_process) if do_semantic else 0

        face_to_process = [pid for pid in photo_ids if db.needs_index(pid, "face")] if do_face else []
        face_skipped_count = len(photo_ids) - len(face_to_process) if do_face else 0

        total_steps = len(photo_ids) * (int(do_semantic) + int(do_face))

        with job.lock:
            job.total_steps = max(total_steps, 1)
            job.semantic_pending = len(semantic_to_process)
            job.semantic_skipped = semantic_skipped_count
            job.face_pending = len(face_to_process)
            job.face_skipped = face_skipped_count

        step_counter = semantic_skipped_count + face_skipped_count
        job.update_telemetry(step_counter, total_steps, t0)

        # Step 3: Semantic indexing (only if work remains and not cancelled)
        if do_semantic and semantic_to_process and not job.cancel_event.is_set():
            with job.lock:
                job.stage = "semantic"

            for pid in semantic_to_process:
                if job.cancel_event.is_set():
                    break
                row = db.photo(pid)
                if row:
                    try:
                        # Cooperative per-image acquisition allows concurrent searches without waiting for entire stage
                        with COORDINATOR.jina_context() as jina:
                            if job.cancel_event.is_set():
                                break
                            vec = jina.encode_image(row["path"])
                        db.save_semantic(pid, vec)
                        with job.lock:
                            job.semantic_successful += 1
                    except Exception as e:
                        LOGGER.warning("Semantic index failed on photo %s: %s", pid, e)
                        with job.lock:
                            job.semantic_failed += 1
                            job.errors.append(f"Semantic failed on photo #{pid}: {str(e)}")

                step_counter += 1
                with job.lock:
                    job.semantic_pending = max(0, job.semantic_pending - 1)
                job.update_telemetry(step_counter, total_steps, t0)

        # Step 4: Face indexing (only if work remains and not cancelled)
        if do_face and face_to_process and not job.cancel_event.is_set():
            with job.lock:
                job.stage = "face"

            for pid in face_to_process:
                if job.cancel_event.is_set():
                    break
                row = db.photo(pid)
                if row:
                    try:
                        with COORDINATOR.face_context() as face:
                            if job.cancel_event.is_set():
                                break
                            detected = face.detect(row["path"])
                        db.replace_faces(pid, detected)
                        with job.lock:
                            job.face_successful += 1
                    except Exception as e:
                        LOGGER.warning("Face index failed on photo %s: %s", pid, e)
                        with job.lock:
                            job.face_failed += 1
                            job.errors.append(f"Face failed on photo #{pid}: {str(e)}")

                step_counter += 1
                with job.lock:
                    job.face_pending = max(0, job.face_pending - 1)
                job.update_telemetry(step_counter, total_steps, t0)

        # Invalidate search cache so fresh vectors are immediately queryable
        searcher.invalidate_cache()

        with job.lock:
            total_failed = job.semantic_failed + job.face_failed
            total_success = job.semantic_successful + job.face_successful
            if job.cancel_event.is_set():
                job.stage = "cancelled"
            elif total_failed > 0 and total_success == 0:
                job.stage = "error"
            elif total_failed > 0:
                job.stage = "completed_with_errors"
            else:
                job.stage = "completed"
                for i in range(48):
                    job.node_states[i] = 2
            job.active = False

    except Exception as exc:
        LOGGER.exception("Fatal indexing worker exception: %s", exc)
        with job.lock:
            job.stage = "error"
            job.errors.append(f"Fatal worker exception: {str(exc)}")
            job.active = False
    finally:
        COORDINATOR.unload_all()


@app.post("/api/indexing/start")
def start_indexing(req: StartIndexRequest, admin: Dict[str, Any] = Depends(require_admin)):
    """Start an explicit background folder scanning and indexing job (Admin only)."""
    job = INDEX_JOB
    with job.lock:
        if job.active:
            raise HTTPException(status_code=409, detail="An indexing job is already active")
        job.reset_for_start(req.folder, req.kind)
        job.thread = threading.Thread(
            target=_run_indexing_worker,
            args=(req.folder, req.kind),
            daemon=True,
        )
        job.thread.start()

    return {"status": "started", "job": job.to_dict()}


@app.post("/api/indexing/cancel")
def cancel_indexing(admin: Dict[str, Any] = Depends(require_admin)):
    """Request cancellation of the currently active indexing job (Admin only)."""
    job = INDEX_JOB
    with job.lock:
        if not job.active:
            return {"status": "not_active"}
        job.cancel_event.set()
    return {"status": "cancellation_requested"}


@app.get("/api/indexing/progress")
def get_indexing_progress():
    """Poll real-time indexing progress and 48-node status map."""
    return INDEX_JOB.to_dict()


# Production identity and private-gallery routes are registered only after the
# shared authentication dependencies above exist, avoiding circular imports.
from .production_portal import router as production_router
app.include_router(production_router)
from .photo_metadata import create_metadata_router
app.include_router(create_metadata_router())
from .people_search import create_people_router
app.include_router(create_people_router())
from .scene_evidence import create_scene_evidence_router
app.include_router(create_scene_evidence_router())

# Mount static files
app.mount("/static", StaticFiles(directory=str(WEB_STATIC_DIR)), name="static")


@app.get("/", response_class=HTMLResponse)
def root_index():
    index_file = WEB_STATIC_DIR / "portal.html"
    if index_file.exists():
        return FileResponse(index_file)
    return HTMLResponse("<h2>MyMulMe Web App is Initializing...</h2>")


@app.get("/portal", response_class=HTMLResponse)
def portal_index():
    return FileResponse(WEB_STATIC_DIR / "portal.html")


@app.get("/admin", response_class=HTMLResponse)
def admin_index():
    return FileResponse(WEB_STATIC_DIR / "index.html")


@app.get("/admin/identities", response_class=HTMLResponse)
def admin_identities():
    return FileResponse(WEB_STATIC_DIR / "admin_identities.html")

@app.post("/api/search/multi")
async def multi_search(
    query: Optional[str] = Form(None),
    face_photo_id: Optional[int] = Form(None),
    face_id: Optional[int] = Form(None),
    expression: Optional[str] = Form(None),
    color: Optional[str] = Form(None),
    k: int = Form(50),
    weights: Optional[str] = Form(None),
    face_upload: Optional[UploadFile] = File(None)
):
    try:
        searcher = get_searcher()
        db = get_db()
        face_vec = None
        

        if not (1 <= k <= 1000):
            raise HTTPException(status_code=422, detail="k must be between 1 and 1000")
            
        w_dict = None
        if weights:
            try:
                w_dict = json.loads(weights)
                if not isinstance(w_dict, dict): raise ValueError
            except Exception:
                raise HTTPException(status_code=422, detail="weights must be valid JSON object")
                
        if face_upload:
            if not face_upload.content_type.startswith("image/"):
                raise HTTPException(status_code=415, detail="Unsupported media type")
            
            temp_path = UPLOAD_DIR / f"multi_{uuid.uuid4().hex}.jpg"
            size = 0
            with open(temp_path, "wb") as f:
                while chunk := await face_upload.read(8192):
                    size += len(chunk)
                    if size > 20 * 1024 * 1024:
                        temp_path.unlink()
                        raise HTTPException(status_code=413, detail="Upload too large")
                    f.write(chunk)
            try:
                face_vec = COORDINATOR.best_face_embedding(str(temp_path))
            finally:
                if temp_path.exists():
                    temp_path.unlink()
        elif face_id:
            faces = db.faces_for(photo_id=None) # We need a way to get face by ID
            # Let's write raw query or use db.py
            cur = db.conn.cursor()
            row = cur.execute("SELECT * FROM faces WHERE id = ?", (face_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=400, detail="Face ID not found")
            face_vec = np.frombuffer(row["embedding"], dtype=np.float32, count=row["dim"])
        elif face_photo_id:
            faces = db.faces_for(face_photo_id)
            if not faces:
                raise HTTPException(status_code=400, detail="No faces found in specified photo")
            faces = [dict(f) for f in faces]
            faces.sort(key=lambda x: float(x.get("det_score", 0)), reverse=True)
            face_vec = np.frombuffer(faces[0]["embedding"], dtype=np.float32, count=faces[0]["dim"])
            
        query_vec = None
        if query and query.strip():
            query_vec = COORDINATOR.encode_text(query.strip())
            
        res = searcher.multi_search(
            face_vec=face_vec,
            query_vec=query_vec,
            expression=expression,
            color_target=color,
            k=k * 3, # fetch more for duplicate grouping
            weights=w_dict
        )
        
        # Color scoring
        if color:
            from mymulme.image_utils import compute_color_score
            for r in res:
                pid = r["photo_id"]
                row = db.photo(pid)
                if not row: continue
                color_score = compute_color_score(row["path"], color)
                w_color = (w_dict.get("color", 0.2) if w_dict else 0.2)
                r["color_score"] = color_score
                r["final_score"] += w_color * color_score
            res.sort(key=lambda x: x["final_score"], reverse=True)
            
        # Deduplication and grouping logic
        from mymulme.search import deduplicate_results
        final_results, suppressed = deduplicate_results(res, db)
        if len(final_results) > k:
            final_results = final_results[:k]

                
        # Format response
        output = []
        for r in final_results:
            pid = r["photo_id"]
            row = db.photo(pid)
            item = {
                "photo_id": pid,
                "path": str(row["path"]),
                "width": row["width"],
                "height": row["height"],
                "mtime": row["mtime"],
                "file_size": row["file_size"],
                "notes": row["notes"],
                "duplicate_group_id": r.get("duplicate_group_id", dict(row).get("duplicate_group_id")),
                "score": r.get("final_score", 0),
                "matched_face": r.get("matched_face"),
                "explain": {
                    "identity": r.get("identity_score", 0),
                    "visibility": r.get("visibility_score", 0),
                    "semantic": r.get("semantic_score", 0),
                    "expression": r.get("expression_score", 0),
                    "color": r.get("color_score", 0)
                },
                "tags": db.tags_for(pid),
                "thumb_url": f"/api/photos/{pid}/thumbnail",
                "file_url": f"/api/photos/{pid}/file"
            }
            output.append(item)
            
        return {
            "results": output,
            "suppressed_duplicate_count": suppressed,
            "total_candidates_considered": len(res),
            "metadata": {
                "total_photos": db.conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0],
                "semantic_indexed": db.conn.execute("SELECT COUNT(*) FROM photos WHERE indexed_semantic=1").fetchone()[0],
                "faces_indexed": db.conn.execute("SELECT COUNT(*) FROM photos WHERE indexed_face=1").fetchone()[0]
            }
        }
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/admin/backfill-hashes")
def start_hash_backfill_route(admin: Dict[str, Any] = Depends(require_admin)):
    """Start the background hash backfill and deduplication grouping job."""
    from mymulme.tasks import BACKFILL_JOB
    started = BACKFILL_JOB.start()
    if not started:
        raise HTTPException(status_code=409, detail="Backfill job already active")
    return {"status": "started"}

@app.get("/api/admin/backfill-hashes/progress")
def backfill_progress(admin: Dict[str, Any] = Depends(require_admin)):
    """Observe backfill job progress."""
    from mymulme.tasks import BACKFILL_JOB
    return BACKFILL_JOB.to_dict()

@app.post("/api/admin/backfill-hashes/cancel")
def cancel_backfill(admin: Dict[str, Any] = Depends(require_admin)):
    """Cancel the backfill job."""
    from mymulme.tasks import BACKFILL_JOB
    BACKFILL_JOB.cancel()
    return {"status": "cancelled"}
