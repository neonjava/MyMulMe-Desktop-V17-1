"""Local OCR evidence with a bounded, resumable single-worker queue.

OCR is evidence of visible text, never verification of a person's action or logo.
"""
from __future__ import annotations

import csv
import io
import json
import shutil
import subprocess
import threading
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field


def extract_ocr(path):
    executable = shutil.which("tesseract")
    if not executable:
        raise RuntimeError("Local Tesseract OCR is unavailable")
    from PIL import Image, ImageOps
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        original_size = image.size
        image.thumbnail((3000, 3000))
        data = io.BytesIO()
        image.save(data, format="PNG")
        scale_x, scale_y = original_size[0] / image.width, original_size[1] / image.height
    completed = subprocess.run([executable, "stdin", "stdout", "tsv"], input=data.getvalue(),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90, check=True)
    words = []
    for row in csv.DictReader(io.StringIO(completed.stdout.decode("utf-8", errors="replace")), delimiter="\t"):
        text = row.get("text", "").strip()
        confidence = float(row.get("conf", -1))
        if not text or confidence < 30:
            continue
        x, y, width, height = (int(row[k]) for k in ("left", "top", "width", "height"))
        words.append({"text": text, "confidence": confidence / 100,
            "bbox": [x * scale_x, y * scale_y, (x + width) * scale_x, (y + height) * scale_y]})
    return {"text": " ".join(word["text"] for word in words), "words": words,
        "width": original_size[0], "height": original_size[1], "coordinate_space": "exif_oriented_original",
        "person_action_verified": False, "logo_verified": False}


class SceneEvidenceService:
    def __init__(self, db, *, extractor=extract_ocr, capacity=100, autostart=True):
        self.db, self.extractor, self.capacity = db, extractor, capacity
        executable = shutil.which("tesseract")
        self.available = bool(executable) if extractor is extract_ocr else True
        self.version = "tesseract-unavailable"
        if executable:
            self.version = subprocess.check_output([executable, "--version"], timeout=5).decode().splitlines()[0] + ":ocr-v1"
        self._wake = threading.Event()
        self._stop = threading.Event()
        with db._lock:
            db.conn.executescript("""
            CREATE TABLE IF NOT EXISTS scene_evidence_jobs (
                id INTEGER PRIMARY KEY, photo_id INTEGER NOT NULL, state TEXT NOT NULL,
                priority INTEGER NOT NULL, attempts INTEGER DEFAULT 0, version TEXT NOT NULL,
                source_stamp TEXT NOT NULL, error TEXT, evidence TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS scene_evidence_queue ON scene_evidence_jobs(state,priority,id);
            """)
            db.conn.execute("UPDATE scene_evidence_jobs SET state=CASE WHEN attempts<3 THEN 'queued' ELSE 'failed' END WHERE state='running'")
        self.thread = None
        if autostart:
            self.thread = threading.Thread(target=self._worker, name="local-ocr", daemon=True)
            self.thread.start()
            self._wake.set()

    def close(self):
        self._stop.set()
        self._wake.set()
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join(timeout=95)

    def enqueue(self, photo_id, *, interactive=True):
        photo = self.db.photo(photo_id)
        if photo is None:
            raise HTTPException(404, "Photo not found")
        path = Path(photo["path"])
        if not path.is_file():
            raise HTTPException(409, "Original photo is unavailable; reconnect its drive")
        stat = path.stat()
        stamp = f"{stat.st_mtime_ns}:{stat.st_size}"
        with self.db._lock:
            existing = self.db.conn.execute("""SELECT * FROM scene_evidence_jobs WHERE photo_id=?
                AND version=? AND source_stamp=? AND state IN ('queued','running','completed') ORDER BY id DESC LIMIT 1""",
                (photo_id, self.version, stamp)).fetchone()
            if existing:
                if interactive and existing["state"] == "queued":
                    self.db.conn.execute("UPDATE scene_evidence_jobs SET priority=0 WHERE id=?", (existing["id"],))
                return self.get(existing["id"])
            pending = self.db.conn.execute("SELECT COUNT(*) FROM scene_evidence_jobs WHERE state IN ('queued','running')").fetchone()[0]
            if pending >= self.capacity:
                raise HTTPException(429, "OCR queue is full; retry later")
            state = "queued" if self.available else "unavailable"
            cursor = self.db.conn.execute("""INSERT INTO scene_evidence_jobs
                (photo_id,state,priority,version,source_stamp) VALUES (?,?,?,?,?)""",
                (photo_id, state, 0 if interactive else 1, self.version, stamp))
            job_id = cursor.lastrowid
        self._wake.set()
        return self.get(job_id)

    def get(self, job_id):
        with self.db._lock:
            row = self.db.conn.execute("SELECT * FROM scene_evidence_jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "OCR job not found")
        result = dict(row)
        result["evidence"] = json.loads(result["evidence"]) if result["evidence"] else None
        result["progress"] = 1 if result["state"] == "completed" else 0
        return result

    def cancel(self, job_id):
        self.get(job_id)
        with self.db._lock:
            self.db.conn.execute("UPDATE scene_evidence_jobs SET state='cancelled',updated_at=CURRENT_TIMESTAMP WHERE id=? AND state IN ('queued','running')", (job_id,))
        return self.get(job_id)

    def process_next(self):
        with self.db._lock:
            row = self.db.conn.execute("SELECT * FROM scene_evidence_jobs WHERE state='queued' ORDER BY priority,id LIMIT 1").fetchone()
            if row is None:
                return False
            job = dict(row)
            self.db.conn.execute("UPDATE scene_evidence_jobs SET state='running',attempts=attempts+1 WHERE id=?", (job["id"],))
        try:
            photo = self.db.photo(job["photo_id"])
            if photo is None:
                raise RuntimeError("Photo removed")
            path = Path(photo["path"])
            stat = path.stat()
            if f"{stat.st_mtime_ns}:{stat.st_size}" != job["source_stamp"]:
                raise RuntimeError("Photo changed; enqueue updated original")
            evidence = self.extractor(path)
            stat = path.stat()
            if f"{stat.st_mtime_ns}:{stat.st_size}" != job["source_stamp"]:
                raise RuntimeError("Photo changed during OCR; enqueue updated original")
            with self.db._lock:
                self.db.conn.execute("""UPDATE scene_evidence_jobs SET state='completed',evidence=?,error=NULL,
                    updated_at=CURRENT_TIMESTAMP WHERE id=? AND state='running'""", (json.dumps(evidence), job["id"]))
        except Exception as exc:
            with self.db._lock:
                self.db.conn.execute("""UPDATE scene_evidence_jobs SET state=CASE WHEN attempts<3 THEN 'queued' ELSE 'failed' END,
                    error=?,updated_at=CURRENT_TIMESTAMP WHERE id=? AND state='running'""", (type(exc).__name__ + ": " + str(exc)[:300], job["id"]))
        return True

    def _worker(self):
        while not self._stop.is_set():
            if not self.process_next():
                self._wake.wait(1)
                self._wake.clear()

    def search(self, query, candidate_ids):
        """Only inspect IDs authorized by the caller; never expand the candidate set."""
        terms = query.casefold().split()
        if not terms:
            return []
        results = []
        with self.db._lock:
            for photo_id in sorted(set(candidate_ids)):
                row = self.db.conn.execute("""SELECT * FROM scene_evidence_jobs WHERE photo_id=?
                    AND state='completed' AND version=? ORDER BY id DESC LIMIT 1""", (photo_id, self.version)).fetchone()
                if row is None:
                    continue
                photo = self.db.photo(photo_id)
                if photo is None:
                    continue
                try:
                    stat = Path(photo["path"]).stat()
                except OSError:
                    continue
                if f"{stat.st_mtime_ns}:{stat.st_size}" != row["source_stamp"]:
                    continue
                evidence = json.loads(row["evidence"])
                if all(term in evidence["text"].casefold() for term in terms):
                    results.append({"photo_id": photo_id, "evidence": evidence, "version": row["version"]})
        return results


class EvidenceJobRequest(BaseModel):
    photo_id: int = Field(gt=0)
    interactive: bool = True


class EvidenceSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    candidate_ids: list[int] = Field(max_length=5000)


class EvidenceBatchRequest(BaseModel):
    face_ids: list[int] = Field(min_length=1, max_length=8)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=25, ge=1, le=25)


class EvidenceBatchJobs(BaseModel):
    job_ids: list[int] = Field(max_length=25)


_service_lock = threading.Lock()
_service = None


def evidence_service(db):
    global _service
    with _service_lock:
        if _service is None or _service.db is not db:
            if _service is not None:
                _service.close()
            _service = SceneEvidenceService(db)
        return _service


def create_scene_evidence_router():
    from . import web_backend as wb
    router = APIRouter(prefix="/api/scene-evidence", dependencies=[Depends(wb.require_admin)])
    def get_service():
        return evidence_service(wb.get_db())
    @router.post("/jobs")
    def enqueue(request: EvidenceJobRequest):
        return get_service().enqueue(request.photo_id, interactive=request.interactive)
    @router.post("/batch")
    def enqueue_batch(request: EvidenceBatchRequest):
        # The caller supplies identities, never an unchecked list of photos. Reuse
        # the exact person matcher so batches follow the same authorization and
        # distinct-face rules as the search UI.
        if len(set(request.face_ids)) != len(request.face_ids) or any(i <= 0 for i in request.face_ids):
            raise HTTPException(422, "Select distinct positive face IDs")
        import numpy as np
        db = wb.get_db()
        service = get_service()
        if not service.available:
            raise HTTPException(503, "Local OCR is unavailable; install Tesseract")
        with db._lock:
            references = []
            for face_id in request.face_ids:
                row = db.conn.execute("SELECT embedding,dim FROM faces WHERE id=?", (face_id,)).fetchone()
                if row is None:
                    raise HTTPException(404, "A selected face no longer exists; select it again")
                references.append([np.frombuffer(row["embedding"], dtype=np.float32, count=row["dim"])])
        result = wb.get_searcher().people_search(references, page=request.offset // 200 + 1,
            page_size=200)
        candidates = result["results"][request.offset % 200:request.offset % 200 + request.limit]
        jobs = []
        skipped = []
        for item in candidates:
            try:
                jobs.append(service.enqueue(item["id"], interactive=False))
            except HTTPException as exc:
                if exc.status_code == 429:
                    break
                if exc.status_code in (404, 409):
                    skipped.append(item["id"])
                else:
                    raise
        processed = len(jobs) + len(skipped)
        next_offset = request.offset + processed
        return {"jobs": jobs, "skipped_photo_ids": skipped, "total": result["total"],
                "next_offset": next_offset, "complete": next_offset >= result["total"],
                "queue_full": processed < len(candidates), "scope": "selected_people"}
    @router.post("/batch/status")
    def batch_status(request: EvidenceBatchJobs):
        service = get_service()
        return {"jobs": [service.get(job_id) for job_id in request.job_ids]}
    @router.post("/batch/cancel")
    def batch_cancel(request: EvidenceBatchJobs):
        service = get_service()
        return {"jobs": [service.cancel(job_id) for job_id in request.job_ids]}
    @router.get("/jobs/{job_id}")
    def status(job_id: int):
        return get_service().get(job_id)
    @router.post("/jobs/{job_id}/cancel")
    def cancel(job_id: int):
        return get_service().cancel(job_id)
    @router.post("/search")
    def search(request: EvidenceSearchRequest):
        return {"results": get_service().search(request.query, request.candidate_ids),
                "scope": "visible_text", "person_action_verified": False}
    return router
