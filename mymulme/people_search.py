"""Administrator-only, uncapped person retrieval with explicit face evidence."""
from __future__ import annotations

import asyncio
import json
import secrets
import threading
import time
import uuid
from io import BytesIO
import numpy as np
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from PIL import Image
from pydantic import BaseModel, Field


class PeopleSearchRequest(BaseModel):
    face_ids: list[int] = Field(default_factory=list, max_length=8)
    person_ids: list[int] = Field(default_factory=list, max_length=8)
    reference_token: str | None = Field(default=None, max_length=100)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=60, ge=1, le=200)
    query: str = Field(default="", max_length=1000)
    ocr_query: str = Field(default="", max_length=500)
    expression: str | None = Field(default=None, max_length=50)


class PersonCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    face_id: int = Field(gt=0)


class FaceCorrection(BaseModel):
    face_id: int = Field(gt=0)
    accepted: bool


class PersonRegionRequest(BaseModel):
    photo_id: int = Field(gt=0)
    face_id: int = Field(gt=0)
    query: str = Field(min_length=1, max_length=500)
    expression: str | None = Field(default=None, max_length=50)


REFERENCE_TTL = 15 * 60
_references = {}
_references_lock = threading.RLock()
_expression_lock = threading.RLock()
_expression_job = {"active": False, "total": 0, "processed": 0, "indexed": 0,
                   "skipped": 0, "error": None, "cancel": False}


def _reference_for(token: str, owner: int):
    with _references_lock:
        now = time.monotonic()
        for key, record in list(_references.items()):
            if record["expires"] <= now:
                del _references[key]
        record = _references.get(token)
        if record is None or record["owner"] != owner:
            raise HTTPException(410, "Uploaded reference expired; upload it again")
        return record["embedding"]


def ensure_people_schema(db):
    """Additive runtime initialization; never runs just by importing this module."""
    with db._lock:
        db.conn.executescript("""
        CREATE TABLE IF NOT EXISTS search_people (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS search_person_faces (
            person_id INTEGER NOT NULL REFERENCES search_people(id) ON DELETE CASCADE,
            face_id INTEGER NOT NULL, photo_id INTEGER NOT NULL,
            bbox TEXT, embedding BLOB NOT NULL, dim INTEGER NOT NULL,
            accepted INTEGER NOT NULL, updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(person_id, face_id)
        );
        """)


def save_correction(db, person_id, face_id, accepted):
    ensure_people_schema(db)
    with db._lock:
        if not db.conn.execute("SELECT id FROM search_people WHERE id=?", (person_id,)).fetchone():
            raise HTTPException(404, "Person not found")
        row = db.conn.execute("SELECT * FROM faces WHERE id=?", (face_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Face no longer exists; select it again")
        db.conn.execute("""INSERT INTO search_person_faces
            (person_id,face_id,photo_id,bbox,embedding,dim,accepted) VALUES (?,?,?,?,?,?,?)
            ON CONFLICT(person_id,face_id) DO UPDATE SET accepted=excluded.accepted,
            photo_id=excluded.photo_id,bbox=excluded.bbox,embedding=excluded.embedding,dim=excluded.dim,
            updated_at=CURRENT_TIMESTAMP""", (person_id, face_id, row["photo_id"], row["bbox"],
                row["embedding"], row["dim"], int(accepted)))


def correction_is_current(saved, current):
    return current is not None and all(saved[key] == current[key]
        for key in ("photo_id", "bbox", "embedding", "dim"))


def create_people_router():
    from . import web_backend as wb
    router = APIRouter(prefix="/api/people", dependencies=[Depends(wb.require_admin)])

    @router.post("/upload-reference")
    async def upload_reference(file: UploadFile = File(...), admin=Depends(wb.require_admin)):
        if not file.content_type or not file.content_type.startswith("image/"):
            raise HTTPException(415, "Upload an image file")
        content = await file.read(20 * 1024 * 1024 + 1)
        if not content or len(content) > 20 * 1024 * 1024:
            raise HTTPException(413, "Reference image must be between 1 byte and 20 MB")
        try:
            with Image.open(BytesIO(content)) as image:
                image.verify()
            with Image.open(BytesIO(content)) as image:
                if image.width * image.height > 50_000_000:
                    raise HTTPException(413, "Reference image exceeds 50 megapixels")
        except HTTPException:
            raise
        except (OSError, ValueError) as exc:
            raise HTTPException(422, "Reference is not a valid image") from exc

        def extract():
            path = wb.UPLOAD_DIR / f"person_reference_{uuid.uuid4().hex}.tmp"
            try:
                path.write_bytes(content)
                return np.asarray(wb.COORDINATOR.best_face_embedding(str(path)), dtype=np.float32)
            finally:
                path.unlink(missing_ok=True)
        try:
            vector = await asyncio.to_thread(extract)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if vector.ndim != 1 or not np.isfinite(vector).all() or np.linalg.norm(vector) == 0:
            raise HTTPException(422, "No usable face embedding in the uploaded image")
        token = secrets.token_urlsafe(32)
        with _references_lock:
            now = time.monotonic()
            for key, record in list(_references.items()):
                if record["expires"] <= now:
                    del _references[key]
            if len(_references) >= 32:
                oldest = min(_references, key=lambda key: _references[key]["expires"])
                del _references[oldest]
            _references[token] = {"owner": int(admin["id"]), "embedding": vector,
                                  "expires": now + REFERENCE_TTL}
        return {"reference_token": token, "expires_in_seconds": REFERENCE_TTL}

    @router.get("")
    def list_people():
        db = wb.get_db()
        ensure_people_schema(db)
        with db._lock:
            return {"people": [dict(r) for r in db.conn.execute("""SELECT p.*,
                (SELECT COUNT(*) FROM search_person_faces r LEFT JOIN faces f ON f.id=r.face_id
                 WHERE r.person_id=p.id AND (f.id IS NULL OR f.photo_id!=r.photo_id
                    OR f.bbox IS NOT r.bbox OR f.embedding!=r.embedding OR f.dim!=r.dim)) AS stale_corrections
                FROM search_people p ORDER BY name,id""")]}

    @router.post("")
    def create_person(request: PersonCreate):
        db = wb.get_db()
        ensure_people_schema(db)
        if not request.name.strip():
            raise HTTPException(422, "A name is required")
        with db._lock:
            if not db.conn.execute("SELECT id FROM faces WHERE id=?", (request.face_id,)).fetchone():
                raise HTTPException(404, "Face not found")
            person_id = db.conn.execute("INSERT INTO search_people(name) VALUES (?)", (request.name.strip(),)).lastrowid
            save_correction(db, person_id, request.face_id, True)
        return {"id": person_id, "name": request.name.strip()}

    @router.post("/{person_id}/corrections")
    def correct_person(person_id: int, request: FaceCorrection):
        save_correction(wb.get_db(), person_id, request.face_id, request.accepted)
        return {"saved": True}

    @router.post("/search")
    async def search_people(request: PeopleSearchRequest, admin=Depends(wb.require_admin)):
        if (not 1 <= len(request.face_ids) + len(request.person_ids) + bool(request.reference_token) <= 8
                or len(set(request.face_ids)) != len(request.face_ids)
                or len(set(request.person_ids)) != len(request.person_ids)
                or any(i <= 0 for i in request.face_ids + request.person_ids)):
            raise HTTPException(422, "Select distinct positive face IDs")

        def run():
            db = wb.get_db()
            references = []
            decisions = []
            if request.reference_token:
                references.append([_reference_for(request.reference_token, int(admin["id"]))])
                decisions.append({})
            ensure_people_schema(db)
            with db._lock:
                for face_id in request.face_ids:
                    row = db.conn.execute("SELECT embedding, dim FROM faces WHERE id=?", (face_id,)).fetchone()
                    if row is None:
                        raise HTTPException(404, "A selected face no longer exists; select it again")
                    references.append([np.frombuffer(row["embedding"], dtype=np.float32, count=row["dim"])])
                    decisions.append({})
                for person_id in request.person_ids:
                    rows = db.conn.execute("SELECT * FROM search_person_faces WHERE person_id=?", (person_id,)).fetchall()
                    accepted = [r for r in rows if r["accepted"]]
                    if not accepted:
                        raise HTTPException(422, "Saved person needs at least one confirmed reference")
                    references.append([np.frombuffer(r["embedding"], dtype=np.float32, count=r["dim"]) for r in accepted])
                    # Face IDs are never silently remapped following re-indexing.
                    # Archived embeddings preserve references; stale rejections need review.
                    current = {r["id"]: r for r in db.conn.execute("SELECT * FROM faces WHERE id IN (" +
                        ",".join("?" for _ in rows) + ")", [r["face_id"] for r in rows])} if rows else {}
                    decisions.append({r["face_id"]: bool(r["accepted"]) for r in rows
                                      if correction_is_current(r, current.get(r["face_id"]))})
            query = request.query.strip()
            query_vec = wb.COORDINATOR.encode_text(query) if query else None
            photo_filter = None
            if request.ocr_query.strip():
                from .scene_evidence import evidence_service
                service = evidence_service(db)
                if not service.available:
                    raise HTTPException(503, "Local OCR is unavailable; install Tesseract to index visible text")
                photo_filter = lambda ids: [r["photo_id"] for r in service.search(request.ocr_query, ids)]
            try:
                result = wb.get_searcher().people_search(references, page=request.page,
                    page_size=request.page_size, query_vec=query_vec,
                    semantic_min=0.10 if query else None,
                    decisions=decisions, photo_filter=photo_filter,
                    expression=request.expression)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            items = []
            for item in result["results"]:
                photo = db.photo(item["id"])
                if photo is None:
                    continue
                item.update(filename=photo["filename"], folder=photo["folder"],
                    width=photo["width"], height=photo["height"],
                    notes=photo["notes"] or "", tags=db.tags_for(item["id"]),
                    thumb_url=f'/api/photos/{item["id"]}/thumbnail')
                items.append(item)
            result.update(results=items, count=len(items), index_version=db.face_version,
                thresholds_calibrated=False, semantic_scope="whole_photo_filter" if query else None,
                expression_scope="matched_face_model_estimate" if request.expression else None,
                ocr_scope="indexed_visible_text_only" if photo_filter else None,
                source={"face_ids": request.face_ids, "person_ids": request.person_ids,
                        "uploaded_reference": bool(request.reference_token)}, mode="all_people")
            return result

        return await asyncio.to_thread(run)

    @router.post("/index-expressions")
    async def index_matching_expressions(request: PeopleSearchRequest, admin=Depends(wb.require_admin)):
        """Explicit, cancellable indexing of every face candidate for chosen people."""
        with _expression_lock:
            if _expression_job["active"]:
                raise HTTPException(409, "Expression indexing is already running")
        db = wb.get_db()
        references = []
        if request.reference_token:
            references.append([_reference_for(request.reference_token, int(admin["id"]))])
        ensure_people_schema(db)
        with db._lock:
            for face_id in request.face_ids:
                row = db.conn.execute("SELECT embedding,dim FROM faces WHERE id=?", (face_id,)).fetchone()
                if row is None:
                    raise HTTPException(404, "Selected face no longer exists")
                references.append([np.frombuffer(row["embedding"], dtype=np.float32, count=row["dim"]).copy()])
            for person_id in request.person_ids:
                rows = db.conn.execute("SELECT embedding,dim FROM search_person_faces WHERE person_id=? AND accepted=1", (person_id,)).fetchall()
                if not rows:
                    raise HTTPException(422, "Saved person needs a confirmed reference")
                references.append([np.frombuffer(row["embedding"], dtype=np.float32, count=row["dim"]).copy() for row in rows])
        if not references or len(references) > 8:
            raise HTTPException(422, "Choose between one and eight people")

        def worker():
            from .expression_index import index_face_expression
            try:
                searcher = wb.get_searcher()
                first = searcher.people_search(references, page_size=200)
                photo_ids = [item["id"] for item in first["results"]]
                for page in range(2, first["pages"] + 1):
                    result = searcher.people_search(references, page=page, page_size=200)
                    photo_ids.extend(item["id"] for item in result["results"])
                # A photo can contain the selected person more than once. Index all
                # its faces so expression filtering can evaluate each assignment.
                ids = []
                with db._lock:
                    for start in range(0, len(photo_ids), 500):
                        batch = photo_ids[start:start + 500]
                        placeholders = ",".join("?" for _ in batch)
                        ids.extend(row["id"] for row in db.conn.execute(
                            f"SELECT id FROM faces WHERE photo_id IN ({placeholders}) ORDER BY id", batch))
                with _expression_lock:
                    _expression_job["total"] = len(ids)
                for face_id in ids:
                    with _expression_lock:
                        if _expression_job["cancel"]:
                            break
                    outcome = index_face_expression(db, face_id, wb.COORDINATOR)
                    with _expression_lock:
                        _expression_job["processed"] += 1
                        _expression_job["indexed" if outcome in {"indexed", "already_indexed"} else "skipped"] += 1
            except Exception as exc:
                with _expression_lock:
                    _expression_job["error"] = str(exc)
            finally:
                with _expression_lock:
                    _expression_job["active"] = False

        with _expression_lock:
            _expression_job.update(active=True, total=0, processed=0, indexed=0,
                                   skipped=0, error=None, cancel=False)
        threading.Thread(target=worker, daemon=True, name="PersonExpressionIndex").start()
        return {"status": "started"}

    @router.get("/index-expressions/progress")
    def expression_progress():
        with _expression_lock:
            return dict(_expression_job)

    @router.post("/index-expressions/cancel")
    def cancel_expression_index():
        with _expression_lock:
            _expression_job["cancel"] = True
        return {"status": "stopping"}

    @router.post("/region-evidence")
    async def region_evidence(request: PersonRegionRequest):
        """Inspect one selected face in one photo; never claim an action is verified."""
        def run():
            from .grounding import ground_person_query
            from .storage import resolve_photo_path
            db = wb.get_db()
            with db._lock:
                photo = db.photo(request.photo_id)
                face = db.conn.execute(
                    "SELECT bbox FROM faces WHERE id=? AND photo_id=?",
                    (request.face_id, request.photo_id),
                ).fetchone()
                objects = db.get_scene_objects(request.photo_id)
                analysis = db.get_scene_analysis(request.photo_id)
            if photo is None or face is None:
                raise HTTPException(404, "Selected face was not found in this photo")
            source = resolve_photo_path(photo["path"])
            if not source.is_file():
                raise HTTPException(503, "Original photo is unavailable; reconnect its drive")
            width, height = int(photo["width"] or 0), int(photo["height"] or 0)
            boxes = []
            if (analysis and analysis["status"] == "complete" and width > 0 and height > 0):
                for obj in objects:
                    if str(obj["label"]).casefold() != "person":
                        continue
                    box = json.loads(obj["bbox_json"])
                    if len(box) == 4:
                        boxes.append([box[0] * width, box[1] * height,
                                      box[2] * width, box[3] * height])
            try:
                result = ground_person_query(source, face_id=request.face_id,
                    face_box=json.loads(face["bbox"]), query=request.query,
                    expression=request.expression, person_boxes=boxes,
                    coordinator=wb.COORDINATOR)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            result.update(photo_id=request.photo_id, calibrated=False,
                interpretation="Similarity is ranking evidence, not proof of an action or identity")
            return result
        return await asyncio.to_thread(run)

    return router
