"""Optional, provenance-aware upload metadata and authorized participant uploads."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field, ConfigDict, field_validator


class UploadLocation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    accuracy: float = Field(ge=0, allow_inf_nan=False)
    captured_at: datetime
    consent: Literal[True]

    @field_validator("consent", mode="before")
    @classmethod
    def explicit_consent(cls, value):
        if value is not True:
            raise ValueError("Location requires explicit boolean consent")
        return value


class PhotoMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_name: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=10000)
    tags: list[str] = Field(default_factory=list, max_length=30)
    captured_at: datetime | None = None
    location: UploadLocation | None = None

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, tags):
        cleaned = list(dict.fromkeys(tag.strip() for tag in tags if tag.strip()))
        if any(len(tag) > 100 for tag in cleaned):
            raise ValueError("Tags must be at most 100 characters")
        return cleaned

    @field_validator("event_name")
    @classmethod
    def clean_event(cls, value):
        return value.strip()


def ensure_metadata(db):
    with db._lock:
        db.conn.execute("""CREATE TABLE IF NOT EXISTS photo_metadata (
            photo_id INTEGER PRIMARY KEY REFERENCES photos(id) ON DELETE CASCADE,
            event_name TEXT NOT NULL DEFAULT '', captured_at TEXT, date_source TEXT NOT NULL,
            uploaded_at TEXT NOT NULL, location_json TEXT, content_sha256 TEXT
        )""")
        db.conn.execute("CREATE INDEX IF NOT EXISTS idx_photo_metadata_event ON photo_metadata(event_name)")
        db.conn.execute("CREATE INDEX IF NOT EXISTS idx_photo_metadata_sha ON photo_metadata(content_sha256)")


def save_upload_metadata(db, photo_id, metadata, *, exif_date=None, content_sha256=None):
    ensure_metadata(db)
    captured = metadata.captured_at.isoformat() if metadata.captured_at else exif_date
    source = "user" if metadata.captured_at else "exif" if exif_date else "upload"
    uploaded = datetime.now(timezone.utc).isoformat()
    location = metadata.location.model_dump_json() if metadata.location else None
    with db._lock:
        if "captured_at" not in metadata.model_fields_set and exif_date is None:
            existing = db.conn.execute(
                "SELECT captured_at, date_source FROM photo_metadata WHERE photo_id=?", (photo_id,)
            ).fetchone()
            if existing:
                captured, source = existing["captured_at"], existing["date_source"]
        elif "captured_at" in metadata.model_fields_set and metadata.captured_at is None:
            captured, source = None, "upload"
        db.conn.execute("""INSERT INTO photo_metadata
            (photo_id,event_name,captured_at,date_source,uploaded_at,location_json,content_sha256)
            VALUES (?,?,?,?,?,?,?) ON CONFLICT(photo_id) DO UPDATE SET
            event_name=excluded.event_name,captured_at=excluded.captured_at,
            date_source=excluded.date_source,location_json=excluded.location_json,
            content_sha256=coalesce(excluded.content_sha256, photo_metadata.content_sha256)""",
            (photo_id, metadata.event_name, captured, source, uploaded, location, content_sha256))
        db.set_notes(photo_id, metadata.notes)
        db.replace_tags(photo_id, metadata.tags)
        if content_sha256:
            match = db.conn.execute(
                """SELECT p.duplicate_group_id, p.id FROM photo_metadata m
                   JOIN photos p ON p.id = m.photo_id
                   WHERE m.content_sha256 = ? AND m.photo_id != ? AND p.duplicate_group_id IS NOT NULL LIMIT 1""",
                (content_sha256, photo_id)
            ).fetchone()
            if match and match[0]:
                db.conn.execute("UPDATE photos SET duplicate_group_id = ? WHERE id = ?", (match[0], photo_id))
            else:
                other = db.conn.execute(
                    """SELECT p.id FROM photo_metadata m
                       JOIN photos p ON p.id = m.photo_id
                       WHERE m.content_sha256 = ? AND m.photo_id != ? LIMIT 1""",
                    (content_sha256, photo_id)
                ).fetchone()
                if other:
                    group_id = f"sha_{content_sha256[:16]}"
                    db.conn.execute("UPDATE photos SET duplicate_group_id = ? WHERE id IN (?, ?)",
                                    (group_id, photo_id, other[0]))


def metadata_for(db, photo_id, *, include_location=False):
    ensure_metadata(db)
    with db._lock:
        row = db.conn.execute("SELECT * FROM photo_metadata WHERE photo_id=?", (photo_id,)).fetchone()
    if not row:
        return {"event_name": "", "date_source": "upload", "captured_at": None}
    value = dict(row)
    location = value.pop("location_json", None)
    value.pop("content_sha256", None)
    if include_location:
        value["location"] = json.loads(location) if location else None
    return value


def create_metadata_router():
    from . import web_backend as wb
    router = APIRouter()
    # Resolve the auth dependency after web_backend has initialized. Tests can
    # override this dependency through FastAPI's normal dependency machinery.
    global _portal_user_dep
    def _portal_user_dep(user=Depends(wb.get_current_user)):
        from .production_portal import _portal_user
        return _portal_user(user)

    @router.post("/api/v1/me/uploads")
    async def upload(file: UploadFile = File(...), metadata: str = Form("{}"),
                     user=Depends(_portal_user_dep)):
        from .production_portal import _media_token
        result = await wb.user_upload_photo(file=file, user=user, metadata=metadata)
        result.pop("thumb_url", None)
        result["thumbnail"] = f"/api/v1/media/{_media_token(user['id'], result['photo_id'], 'thumb')}"
        return result

    @router.get("/api/v1/me/uploads")
    async def uploads(user=Depends(_portal_user_dep), offset: int = Query(0, ge=0),
                      page_size: int = Query(60, ge=1, le=200)):
        from .production_portal import _media_token
        db = wb.get_db()
        ids = db.get_user_photo_ids(user["id"])
        photos = []
        for pid in ids[offset:offset + page_size]:
            row = db.photo(pid)
            if row is None:
                continue
            photos.append({"id": pid, "filename": row["filename"],
                "notes": row["notes"], "tags": db.tags_for(pid),
                **metadata_for(db, pid, include_location=True),
                "thumbnail": f"/api/v1/media/{_media_token(user['id'], pid, 'thumb')}",
                "view": f"/api/v1/media/{_media_token(user['id'], pid, 'view')}"})
        return {"photos": photos, "total": len(ids),
                "next_offset": offset + page_size if offset + page_size < len(ids) else None}

    @router.get("/api/photos/{photo_id}/metadata", dependencies=[Depends(wb.require_admin)])
    async def get_metadata(photo_id: int):
        db = wb.get_db()
        if db.photo(photo_id) is None:
            raise HTTPException(404, "Photo not found")
        return metadata_for(db, photo_id, include_location=True)

    @router.put("/api/photos/{photo_id}/metadata", dependencies=[Depends(wb.require_admin)])
    async def update_metadata(photo_id: int, metadata: PhotoMetadata):
        db = wb.get_db()
        if db.photo(photo_id) is None:
            raise HTTPException(404, "Photo not found")
        save_upload_metadata(db, photo_id, metadata)
        return metadata_for(db, photo_id, include_location=True)

    return router
