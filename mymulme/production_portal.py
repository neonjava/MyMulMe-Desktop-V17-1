"""Privacy-first pilot portal for face enrollment, login, and photo delivery.

The module deliberately keeps identity APIs separate from the administrator photo
catalog. Raw capture bytes exist only for the duration of one request.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import secrets
import smtplib
import tempfile
import threading
import time
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Optional

import numpy as np
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from PIL import Image, ImageChops, ImageStat

from .config import DATA_DIR, PRIVATE_GALLERY_THRESHOLD
from .logging_config import LOGGER
from .model_coordinator import COORDINATOR
from .models import l2norm

router = APIRouter(prefix="/api/v1")
_challenge_lock = threading.RLock()
_challenges: dict[str, dict[str, Any]] = {}
_attempts: dict[str, list[float]] = {}
CHALLENGE_TTL = 300
CONSENT_VERSION = "2026-09"
FACE_MATCH_THRESHOLD = float(os.environ.get("MYMULME_FACE_LOGIN_THRESHOLD", "0.46"))
FACE_MATCH_MARGIN = float(os.environ.get("MYMULME_FACE_LOGIN_MARGIN", "0.05"))


def _wb():
    from . import web_backend
    return web_backend


def _db():
    return _wb().get_db()


def _key(name: str, env_name: str) -> bytes:
    encoded = os.environ.get(env_name)
    if encoded:
        try:
            value = base64.urlsafe_b64decode(encoded)
            if len(value) == 32:
                return value
        except Exception:
            pass
        raise RuntimeError(f"{env_name} must be a URL-safe base64 encoded 32-byte key")
    path = DATA_DIR / name
    if path.exists():
        return path.read_bytes()
    value = secrets.token_bytes(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return value


def _encryption_key() -> bytes:
    return _key("identity-encryption.key", "MYMULME_IDENTITY_KEY")


def _media_key() -> bytes:
    return _key("media-signing.key", "MYMULME_MEDIA_KEY")


def _encrypt_embedding(vector: np.ndarray, user_id: int) -> tuple[bytes, bytes]:
    nonce = secrets.token_bytes(12)
    raw = np.asarray(vector, dtype=np.float32).tobytes()
    encrypted = AESGCM(_encryption_key()).encrypt(nonce, raw, str(user_id).encode())
    return encrypted, nonce


def _decrypt_embedding(profile: dict[str, Any]) -> np.ndarray:
    raw = AESGCM(_encryption_key()).decrypt(
        bytes(profile["template_nonce"]), bytes(profile["encrypted_template"]),
        str(profile["user_id"]).encode(),
    )
    return l2norm(np.frombuffer(raw, dtype=np.float32).copy())


def _new_challenge(purpose: str, user_id: Optional[int] = None) -> dict[str, Any]:
    challenge_id = secrets.token_urlsafe(24)
    record = {
        "id": challenge_id, "purpose": purpose, "user_id": user_id,
        "created_at": time.time(), "used": False,
    }
    with _challenge_lock:
        now = time.time()
        for key, old in list(_challenges.items()):
            if old["created_at"] < now - CHALLENGE_TTL:
                _challenges.pop(key, None)
        _challenges[challenge_id] = record
    return record


def _consume_challenge(challenge_id: str, purpose: str) -> dict[str, Any]:
    with _challenge_lock:
        item = _challenges.get(challenge_id)
        if not item or item["purpose"] != purpose or item["used"]:
            raise HTTPException(400, "Invalid or already-used camera challenge.")
        if item["created_at"] < time.time() - CHALLENGE_TTL:
            raise HTTPException(400, "Camera challenge expired. Start again.")
        if item.get("verified_poses") != ["forward", "right", "left"]:
            raise HTTPException(400, "Complete the automatic forward, right, and left camera checks.")
        item["used"] = True
        return dict(item)


def _rate_limit(request: Request, bucket: str, maximum: int = 5, window: int = 300) -> None:
    host = request.client.host if request.client else "unknown"
    key = f"{bucket}:{host}"
    now = time.time()
    with _challenge_lock:
        recent = [stamp for stamp in _attempts.get(key, []) if stamp > now - window]
        if len(recent) >= maximum:
            raise HTTPException(429, "Too many attempts. Wait before trying again.")
        recent.append(now)
        _attempts[key] = recent


async def _read_capture(upload: UploadFile, maximum: int = 8 * 1024 * 1024) -> bytes:
    data = await upload.read(maximum + 1)
    if not data or len(data) > maximum:
        raise HTTPException(413, "Each camera frame must be between 1 byte and 8 MB.")
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
    except Exception:
        raise HTTPException(400, "Camera capture is not a valid image.")
    return data


def _detect(data: bytes, label: str) -> tuple[np.ndarray, float, tuple[int, int], Image.Image]:
    image = Image.open(io.BytesIO(data)).convert("RGB")
    with tempfile.NamedTemporaryFile(suffix=".jpg") as tmp:
        image.save(tmp.name, "JPEG", quality=92)
        faces = COORDINATOR.detect_faces(tmp.name)
    if len(faces) != 1:
        raise HTTPException(422, f"{label}: exactly one face must be visible.")
    face = faces[0]
    x1, y1, x2, y2 = [float(v) for v in face["bbox"]]
    area = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    ratio = area / max(1.0, image.width * image.height)
    if float(face.get("det_score", 0)) < 0.65 or ratio < 0.035:
        raise HTTPException(422, f"{label}: move closer and use brighter, even lighting.")
    return l2norm(np.asarray(face["embedding"], dtype=np.float32)), ratio, image.size, image


def _pixel_change(first: Image.Image, second: Image.Image) -> float:
    a = first.resize((160, 120)).convert("L")
    b = second.resize((160, 120)).convert("L")
    return float(ImageStat.Stat(ImageChops.difference(a, b)).mean[0])


def _verify_sequence(frames: list[bytes]) -> tuple[np.ndarray, float]:
    if len(frames) != 3:
        raise HTTPException(400, "The forward, right, and left face captures are required.")
    detected = [_detect(data, f"Step {index + 1}") for index, data in enumerate(frames)]
    vectors = [item[0] for item in detected]
    similarities = [float(np.dot(vectors[0], vector)) for vector in vectors[1:]]
    if min(similarities) < 0.38:
        raise HTTPException(422, "The same person must remain in view for the whole challenge.")
    changes = [_pixel_change(detected[0][3], item[3]) for item in detected[1:]]
    if not all(change >= 2.0 for change in changes):
        raise HTTPException(422, "The right and left head turns were not detected clearly.")
    quality = min(1.0, min(item[1] for item in detected) * 5.0)
    template = l2norm(np.mean(np.stack(vectors), axis=0))
    return template, quality


def _send_verification(email: str, token: str, request: Request, purpose: str = "verify") -> bool:
    public_base = os.environ.get("MYMULME_PUBLIC_URL", str(request.base_url).rstrip("/"))
    link = f"{public_base}/portal?{purpose}={token}"
    host = os.environ.get("MYMULME_SMTP_HOST")
    if not host:
        LOGGER.warning("Email is not configured. Local verification link for %s: %s", email, link)
        return False
    message = EmailMessage()
    message["Subject"] = "Verify your MyMulMe registration"
    message["From"] = os.environ.get("MYMULME_EMAIL_FROM", "noreply@mymulme.local")
    message["To"] = email
    message.set_content(f"Open this one-time link within 15 minutes:\n\n{link}\n")
    port = int(os.environ.get("MYMULME_SMTP_PORT", "587"))
    with smtplib.SMTP(host, port, timeout=15) as smtp:
        smtp.starttls()
        username = os.environ.get("MYMULME_SMTP_USER")
        if username:
            smtp.login(username, os.environ.get("MYMULME_SMTP_PASSWORD", ""))
        smtp.send_message(message)
    return True


class RegistrationStart(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=254)
    consent: bool

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        clean = value.strip().lower()
        if clean.count("@") != 1 or "." not in clean.rsplit("@", 1)[1]:
            raise ValueError("Enter a valid email address")
        return clean


class AdminDecision(BaseModel):
    reason: str = Field(default="", max_length=500)


class RecoveryStart(BaseModel):
    email: str = Field(min_length=5, max_length=254)


def _pose_yaw(face: dict[str, Any]) -> Optional[float]:
    """Estimate horizontal head turn from InsightFace eye and nose keypoints."""
    points = face.get("kps") or []
    if len(points) < 3:
        return None
    left_eye, right_eye, nose = points[0], points[1], points[2]
    eye_distance = abs(float(right_eye[0]) - float(left_eye[0]))
    if eye_distance < 2:
        return None
    eye_midpoint = (float(left_eye[0]) + float(right_eye[0])) / 2.0
    return (float(nose[0]) - eye_midpoint) / eye_distance


@router.post("/camera/pose")
async def verify_camera_pose(
    challenge_id: str = Form(...), step: str = Form(...), frame: UploadFile = File(...),
):
    if step not in {"forward", "right", "left"}:
        raise HTTPException(400, "Unknown camera pose.")
    with _challenge_lock:
        challenge = _challenges.get(challenge_id)
        if not challenge or challenge.get("used") or challenge["created_at"] < time.time() - CHALLENGE_TTL:
            raise HTTPException(400, "Camera challenge expired. Start again.")
        verified = challenge.setdefault("verified_poses", [])
        expected = ["forward", "right", "left"][len(verified)] if len(verified) < 3 else None
        if step != expected:
            raise HTTPException(409, "Complete camera poses in order.")
    data = await _read_capture(frame)
    image = Image.open(io.BytesIO(data)).convert("RGB")
    with tempfile.NamedTemporaryFile(suffix=".jpg") as tmp:
        image.save(tmp.name, "JPEG", quality=90)
        faces = await _wb().asyncio.to_thread(COORDINATOR.detect_faces, tmp.name)
    if len(faces) != 1:
        return {"verified": False, "message": "Keep one face clearly visible"}
    face = faces[0]
    x1, y1, x2, y2 = [float(v) for v in face["bbox"]]
    face_ratio = max(0.0, x2 - x1) * max(0.0, y2 - y1) / max(1.0, image.width * image.height)
    if float(face.get("det_score", 0)) < 0.65 or face_ratio < 0.035:
        return {"verified": False, "message": "Move closer and face a brighter light"}
    yaw = _pose_yaw(face)
    if yaw is None:
        return {"verified": False, "message": "Hold your full face inside the camera"}
    with _challenge_lock:
        challenge = _challenges[challenge_id]
        if step == "forward":
            if abs(yaw) > 0.20:
                return {"verified": False, "message": "Look straight at the camera"}
            challenge["forward_yaw"] = yaw
        elif step == "right":
            delta = yaw - float(challenge.get("forward_yaw", 0.0))
            if abs(delta) < 0.16:
                return {"verified": False, "message": "Turn your head farther to the right"}
            challenge["first_turn_sign"] = 1 if delta > 0 else -1
        else:
            delta = yaw - float(challenge.get("forward_yaw", 0.0))
            if abs(delta) < 0.16 or (1 if delta > 0 else -1) == challenge.get("first_turn_sign"):
                return {"verified": False, "message": "Turn your head to the opposite side"}
        challenge["verified_poses"].append(step)
        done = len(challenge["verified_poses"]) == 3
    return {"verified": True, "done": done, "next_step": None if done else ["forward", "right", "left"][len(challenge["verified_poses"])]}


@router.get("/public/config")
async def public_config():
    return {
        "registration_enabled": True,
        "camera_required": True,
        "consent_version": CONSENT_VERSION,
        "liveness_assurance": "three-pose-face-check",
    }


@router.post("/registration/start")
async def registration_start(payload: RegistrationStart, request: Request):
    _rate_limit(request, "registration", maximum=4, window=3600)
    if not payload.consent:
        raise HTTPException(400, "Biometric processing consent is required.")
    user = _db().create_pending_identity(payload.email, payload.full_name)
    if not user:
        existing = _db().identity_by_email(payload.email)
        enrolled_ids = {int(profile["user_id"]) for profile in _db().biometric_profiles(False)}
        if not existing or existing["status"] != "pending" or int(existing["id"]) in enrolled_ids:
            raise HTTPException(409, "This email is already registered.")
        # Resume an interrupted, email-bound registration that never produced
        # a biometric template. A fresh one-time link is still required.
        user = existing
    token = _db().create_one_time_token(user["id"], "verify_email", 900)
    sent = _send_verification(user["email"], token, request)
    _db().audit_security("registration_started", "success", subject_user_id=user["id"])
    response: dict[str, Any] = {"status": "verification_sent" if sent else "verification_pending"}
    if not sent and (request.client is None or request.client.host in {"127.0.0.1", "localhost", "testclient"}):
        response["local_verification_token"] = token
    return response


@router.post("/registration/verify")
async def registration_verify(token: str = Form(...)):
    user_id = _db().consume_one_time_token(token, "verify_email")
    if user_id is None:
        raise HTTPException(400, "Verification link is invalid or expired.")
    challenge = _new_challenge("enroll", user_id)
    return {"challenge_id": challenge["id"], "steps": ["forward", "right", "left"], "expires_in": CHALLENGE_TTL}


@router.post("/registration/complete")
async def registration_complete(
    challenge_id: str = Form(...), forward: UploadFile = File(...),
    right: UploadFile = File(...), left: UploadFile = File(...),
):
    challenge = _consume_challenge(challenge_id, "enroll")
    frames = [await _read_capture(item) for item in (forward, right, left)]
    template, quality = await _wb().asyncio.to_thread(_verify_sequence, frames)
    user_id = int(challenge["user_id"])
    encrypted, nonce = _encrypt_embedding(template, user_id)
    _db().save_biometric_profile(user_id, encrypted, nonce, len(template), quality, consent_version=CONSENT_VERSION)
    _db().audit_security("face_enrolled", "pending_approval", subject_user_id=user_id)
    return {"status": "pending_approval"}


@router.post("/auth/face/start")
async def face_login_start(request: Request):
    _rate_limit(request, "face-login", maximum=8, window=300)
    if not _db().biometric_profiles(approved_only=True):
        raise HTTPException(409, "No approved face profile is available yet. Complete registration and wait for administrator approval.")
    challenge = _new_challenge("login")
    return {"challenge_id": challenge["id"], "steps": ["forward", "right", "left"], "expires_in": CHALLENGE_TTL}


@router.post("/auth/recovery/start")
async def recovery_start(payload: RecoveryStart, request: Request):
    _rate_limit(request, "recovery", maximum=4, window=3600)
    identity = _db().identity_by_email(payload.email)
    if identity:
        token = _db().create_one_time_token(int(identity["id"]), "recover_face", 900)
        _send_verification(str(identity["email"]), token, request, purpose="recover")
        _db().audit_security("recovery_started", "success", subject_user_id=int(identity["id"]))
    # Always return the same response to prevent account enumeration.
    result: dict[str, Any] = {"status": "verification_sent"}
    if identity and not os.environ.get("MYMULME_SMTP_HOST") and (request.client is None or request.client.host in {"127.0.0.1", "localhost", "testclient"}):
        result["local_verification_token"] = token
    return result


@router.post("/auth/recovery/verify")
async def recovery_verify(token: str = Form(...)):
    user_id = _db().consume_one_time_token(token, "recover_face")
    if user_id is None:
        raise HTTPException(400, "Recovery link is invalid or expired.")
    challenge = _new_challenge("recover", user_id)
    return {"challenge_id": challenge["id"], "steps": ["forward", "right", "left"], "expires_in": CHALLENGE_TTL}


@router.post("/auth/recovery/complete")
async def recovery_complete(
    challenge_id: str = Form(...), forward: UploadFile = File(...),
    right: UploadFile = File(...), left: UploadFile = File(...),
):
    challenge = _consume_challenge(challenge_id, "recover")
    frames = [await _read_capture(item) for item in (forward, right, left)]
    template, quality = await _wb().asyncio.to_thread(_verify_sequence, frames)
    user_id = int(challenge["user_id"])
    encrypted, nonce = _encrypt_embedding(template, user_id)
    _db().save_biometric_profile(user_id, encrypted, nonce, len(template), quality, consent_version=CONSENT_VERSION)
    _db().mark_identity_pending(user_id)
    _db().audit_security("face_reenrolled", "pending_approval", subject_user_id=user_id)
    return {"status": "pending_approval"}


@router.post("/auth/face/complete")
async def face_login_complete(
    response: Response, request: Request, challenge_id: str = Form(...),
    forward: UploadFile = File(...), right: UploadFile = File(...), left: UploadFile = File(...),
):
    _consume_challenge(challenge_id, "login")
    frames = [await _read_capture(item) for item in (forward, right, left)]
    candidate, _ = await _wb().asyncio.to_thread(_verify_sequence, frames)
    scored = []
    for profile in _db().biometric_profiles(approved_only=True):
        try:
            scored.append((float(np.dot(candidate, _decrypt_embedding(profile))), profile))
        except Exception:
            LOGGER.exception("Could not decrypt biometric profile %s", profile.get("user_id"))
    scored.sort(key=lambda item: item[0], reverse=True)
    best = scored[0] if scored else None
    second_score = scored[1][0] if len(scored) > 1 else -1.0
    if not best or best[0] < FACE_MATCH_THRESHOLD or best[0] - second_score < FACE_MATCH_MARGIN:
        _db().audit_security("face_login", "no_confident_match")
        raise HTTPException(401, "Face not recognized with sufficient confidence.")
    user_id = int(best[1]["user_id"])
    token = _db().create_session(user_id, duration_seconds=3600)
    response.set_cookie("mymulme_session", token, max_age=3600, httponly=True, secure=request.url.scheme == "https", samesite="lax")
    _db().audit_security("face_login", "success", subject_user_id=user_id)
    return {"status": "authenticated", "redirect": "/portal#gallery"}


def _portal_user(user: Optional[dict[str, Any]] = Depends(_wb().get_current_user)) -> dict[str, Any]:
    if not user or user.get("role") != "user" or _db().identity_status(int(user["id"])) != "approved":
        raise HTTPException(401, "Approved face login required.")
    return user


def _admin(user: dict[str, Any] = Depends(_wb().require_admin)) -> dict[str, Any]:
    return user


def _media_token(user_id: int, photo_id: int, kind: str, ttl: int = 3600) -> str:
    payload = f"{user_id}:{photo_id}:{kind}:{int(time.time()) + ttl}"
    sig = hmac.new(_media_key(), payload.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{payload}:{sig}".encode()).decode().rstrip("=")


def _verify_media_token(token: str, user_id: int) -> tuple[int, str]:
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)).decode()
        uid, pid, kind, expiry, signature = raw.split(":", 4)
        payload = f"{uid}:{pid}:{kind}:{expiry}"
        valid = hmac.compare_digest(signature, hmac.new(_media_key(), payload.encode(), hashlib.sha256).hexdigest())
        if not valid or int(uid) != user_id or int(expiry) < time.time() or kind not in {"thumb", "view"}:
            raise ValueError
        return int(pid), kind
    except Exception:
        raise HTTPException(403, "Media link is invalid or expired.")


@router.get("/me/photos")
async def my_photos(user: dict[str, Any] = Depends(_portal_user),
                    offset: int = Query(0, ge=0), page_size: int = Query(60, ge=1, le=200)):
    total = _db().portal_photo_count(int(user["id"]))
    return {"photos": [
        {"thumbnail": f"/api/v1/media/{_media_token(user['id'], pid, 'thumb')}",
         "view": f"/api/v1/media/{_media_token(user['id'], pid, 'view')}"}
        for pid in _db().portal_photo_ids(int(user["id"]), limit=page_size, offset=offset)
    ], "total": total, "next_offset": offset + page_size if offset + page_size < total else None}


@router.get("/media/{token}")
async def protected_media(token: str, user: dict[str, Any] = Depends(_portal_user)):
    photo_id, kind = _verify_media_token(token, int(user["id"]))
    if not (_db().portal_has_photo(int(user["id"]), photo_id)
            or _db().user_owns_photo(int(user["id"]), photo_id)):
        raise HTTPException(403, "This photo is not in your gallery.")
    row = _db().photo(photo_id)
    if not row:
        raise HTTPException(404, "Photo unavailable.")
    from .storage import resolve_photo_path
    path = resolve_photo_path(row["path"])
    if kind == "thumb":
        cached = _wb().THUMB_DIR / f"{photo_id}.jpg"
        if cached.is_file():
            path = cached
        elif path.is_file():
            thumb = _wb().make_thumbnail_file(str(path), photo_id)
            if thumb:
                path = thumb
    elif not path.is_file():
        cached = _wb().THUMB_DIR / f"{photo_id}.jpg"
        if cached.is_file():
            path = cached
    if not path.is_file():
        raise HTTPException(404, "Photo unavailable.")
    return FileResponse(path, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/admin/registrations")
async def registrations(admin: dict[str, Any] = Depends(_admin)):
    return {"registrations": _db().pending_identities()}


def _build_matches(user_id: int) -> int:
    profiles = [p for p in _db().biometric_profiles(False) if int(p["user_id"]) == user_id]
    if not profiles:
        return 0
    vector = _decrypt_embedding(profiles[0])
    # Approval must examine every catalog photo; a fixed top-K silently hid
    # eligible photos from the participant gallery and its media authorization.
    photo_count = int(_db().conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0])
    hits = _wb().get_searcher().face_search(vector, k=photo_count)
    threshold = PRIVATE_GALLERY_THRESHOLD
    best: dict[int, float] = {}
    for photo_id, score in hits:
        if float(score) >= threshold:
            best[int(photo_id)] = max(best.get(int(photo_id), -1.0), float(score))
    ordered = sorted(best.items(), key=lambda item: item[1], reverse=True)
    _db().replace_user_matches(user_id, ordered)
    return len(ordered)


@router.post("/admin/registrations/{user_id}/approve")
async def approve_registration(user_id: int, admin: dict[str, Any] = Depends(_admin)):
    if not any(int(profile["user_id"]) == user_id for profile in _db().biometric_profiles(False)):
        raise HTTPException(409, "This registration has not completed face enrollment.")
    if not _db().set_identity_status(user_id, "approved", int(admin["id"])):
        raise HTTPException(404, "Registration not found.")
    count = await _wb().asyncio.to_thread(_build_matches, user_id)
    _db().audit_security("registration_approved", "success", int(admin["id"]), user_id, f"{count} photos")
    return {"status": "approved", "photo_count": count}


@router.post("/admin/registrations/{user_id}/reject")
async def reject_registration(user_id: int, decision: AdminDecision, admin: dict[str, Any] = Depends(_admin)):
    if not _db().set_identity_status(user_id, "rejected", int(admin["id"]), decision.reason):
        raise HTTPException(404, "Registration not found.")
    _db().audit_security("registration_rejected", "success", int(admin["id"]), user_id, decision.reason)
    return {"status": "rejected"}


@router.get("/admin/audit")
async def audit_log(admin: dict[str, Any] = Depends(_admin)):
    return {"events": _db().security_events()}
