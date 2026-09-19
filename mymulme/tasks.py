import threading
import time
import os
import json
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional
from PIL import Image
from mymulme.db import DB
from mymulme.image_utils import compute_dhash, hamming_distance
from mymulme.config import (
    THUMB_DIR,
    MASKRCNN_MODEL_ID,
    MASKRCNN_WEIGHTS,
    MASKRCNN_WEIGHTS_VERSION,
)
from mymulme.models import associate_faces_with_objects

LOGGER = logging.getLogger(__name__)

class HashBackfillJob:
    def __init__(self):
        self.lock = threading.RLock()
        self.cancel_event = threading.Event()
        self.thread: Optional[threading.Thread] = None
        self.active: bool = False
        self.stage: str = "idle"
        self.total_photos = 0
        self.processed = 0
        self.errors = []

    def to_dict(self):
        with self.lock:
            return {
                "active": self.active,
                "stage": self.stage,
                "total_photos": self.total_photos,
                "processed": self.processed,
                "errors": self.errors[-10:] if self.errors else []
            }

    def start(self):
        with self.lock:
            if self.active:
                return False
            self.active = True
            self.stage = "starting"
            self.cancel_event.clear()
            self.total_photos = 0
            self.processed = 0
            self.errors = []
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()
            return True

    def cancel(self):
        with self.lock:
            self.cancel_event.set()

    def _run(self):
        try:
            db = get_db()
            self._do_backfill(db)
        except Exception as e:
            with self.lock:
                self.stage = "error"
                self.errors.append(str(e))
        finally:
            with self.lock:
                self.active = False
                if self.stage not in ("error", "completed", "cancelled"):
                    self.stage = "completed"

    def _do_backfill(self, db: Database):
        with self.lock:
            self.stage = "fetching_photos"
        
        # Get all photos
        # We need to compute hashes and group them
        # "Hash backfill must use cached thumbnails when source drive is offline, be resumable, nonblocking, observable, and persist stable groups"
        photos = db.conn.execute("SELECT id, path, folder, mtime, phash, duplicate_group_id FROM photos ORDER BY mtime ASC").fetchall()
        
        with self.lock:
            self.total_photos = len(photos)
            self.stage = "hashing_and_grouping"

        # Update hashes if missing
        for i, row in enumerate(photos):
            if self.cancel_event.is_set():
                with self.lock:
                    self.stage = "cancelled"
                return
            
            pid = row["id"]
            phash = row["phash"]
            if not phash:
                path = row["path"]
                target_path = path if os.path.exists(path) else str(THUMB_DIR / f"{pid}.jpg")
                if os.path.exists(target_path):
                    phash = compute_dhash(target_path)
                    if phash:
                        db.conn.execute("UPDATE photos SET phash=? WHERE id=?", (phash, pid))
                        db.conn.commit()
            
            with self.lock:
                self.processed = i + 1

        # Now compute groups
        # Burst grouping: exact duplicates (Hamming == 0), OR near duplicates (Hamming <= 4 AND same mtime/folder), 
        # OR burst sequences (mtime diff < 3s, Hamming <= 10).
        # We need to order photos by mtime, which we did. We can group them in a single pass or clustering.
        # Let's re-fetch photos with updated hashes.
        photos = db.conn.execute("SELECT id, path, folder, mtime, phash, duplicate_group_id FROM photos ORDER BY mtime ASC").fetchall()
        
        groups = {} # group_id -> list of photos
        
        # We'll iterate and group
        # Wait, if a photo already has a group, should we preserve it? 
        # "persist stable groups."
        
        current_burst_group = None
        last_photo = None
        
        for row in photos:
            if self.cancel_event.is_set():
                with self.lock:
                    self.stage = "cancelled"
                return
                
            pid = row["id"]
            phash = row["phash"]
            mtime = row["mtime"] or 0
            folder = row["folder"]
            group_id = row["duplicate_group_id"]
            
            # Find matching group
            matched_group = None
            
            # We compare with previous photo for burst/near duplicate
            if last_photo:
                last_pid, last_phash, last_mtime, last_folder, last_group_id = last_photo
                
                is_match = False
                if phash and last_phash:
                    hd = hamming_distance(phash, last_phash)
                    # Exact dup
                    if hd == 0:
                        is_match = True
                    # Near dup
                    elif hd <= 4 and (mtime == last_mtime or folder == last_folder):
                        is_match = True
                    # Burst
                    elif hd <= 10 and abs(mtime - last_mtime) < 3.0:
                        is_match = True
                
                if is_match:
                    matched_group = last_group_id
            
            # Semantic similarity? "perceptual similarity, and semantic similarity" is mentioned in item 7.
            # But the prompt specifically says: "For the actual grouping algorithm in item 7: group photos if they are exact duplicates (phash Hamming == 0), OR if they are near duplicates (Hamming <= 4 AND same mtime/folder), OR if they are burst sequences (mtime difference < 3 seconds, Hamming <= 10)."
            # I'll strictly use the provided criteria.
            
            if matched_group:
                new_group = matched_group
            else:
                new_group = group_id or f"group_{pid}"
                
            if new_group != group_id:
                db.conn.execute("UPDATE photos SET duplicate_group_id=? WHERE id=?", (new_group, pid))
                db.conn.commit()
                
            last_photo = (pid, phash, mtime, folder, new_group)

        with self.lock:
            self.stage = "completed"

BACKFILL_JOB = HashBackfillJob()


class SceneAnalysisJob:
    def __init__(self, photo_id: int):
        self.photo_id = photo_id
        self.status = "queued"
        self.error_text: Optional[str] = None
        self.source_quality: str = "original"
        self.done_event = threading.Event()
        self.result: Optional[dict] = None

    def wait(self, timeout: Optional[float] = None) -> bool:
        return self.done_event.wait(timeout=timeout)


class SceneAnalysisManager:
    """Coordinates on-demand scene analyses with job deduplication, GPU single-worker locking, and caching."""

    def __init__(self):
        self._lock = threading.RLock()
        self._gpu_lock = threading.Lock()
        self._in_flight: Dict[int, SceneAnalysisJob] = {}

    def get_analysis_payload(self, photo_id: int, db: DB) -> dict:
        """Return the current analysis state or complete payload for photo_id."""
        with self._lock:
            if photo_id in self._in_flight:
                job = self._in_flight[photo_id]
                return {
                    "photo_id": photo_id,
                    "status": job.status,
                    "job_state": job.status,
                    "cached": False,
                    "source_quality": job.source_quality,
                    "model_metadata": {
                        "model_id": MASKRCNN_MODEL_ID,
                        "model_version": MASKRCNN_WEIGHTS_VERSION,
                    },
                }

        photo_row = db.photo(photo_id)
        if not photo_row:
            return {
                "photo_id": photo_id,
                "status": "error",
                "job_state": "error",
                "cached": False,
                "error_text": "Photo not found.",
            }

        rec = db.get_scene_analysis(photo_id)
        if not rec:
            return {
                "photo_id": photo_id,
                "status": "idle",
                "job_state": "idle",
                "cached": False,
            }

        status = rec["status"]
        if status == "error":
            return {
                "photo_id": photo_id,
                "status": "error",
                "job_state": "error",
                "cached": False,
                "error_text": rec["error_text"] or "Previous analysis failed.",
            }

        if status in ("queued", "analyzing"):
            return {
                "photo_id": photo_id,
                "status": status,
                "job_state": status,
                "cached": False,
                "source_quality": rec["source_quality"],
                "model_metadata": {
                    "model_id": rec["model_id"],
                    "model_version": rec["model_version"],
                },
            }

        if status == "complete":
            # Verify cache validity: photo mtime_ns / file_size and model_version
            cur_sig = f"{photo_row['mtime_ns']}:{photo_row['file_size']}"
            if rec["source_signature"] != cur_sig or rec["model_version"] != MASKRCNN_WEIGHTS_VERSION:
                # Stale cache
                return {
                    "photo_id": photo_id,
                    "status": "idle",
                    "job_state": "idle",
                    "cached": False,
                }

            objects = db.get_scene_objects(photo_id)
            faces = db.faces_for(photo_id)
            img_w = rec["image_width"] or photo_row["width"] or 1
            img_h = rec["image_height"] or photo_row["height"] or 1

            object_overlays = []
            for obj in objects:
                bbox = json.loads(obj["bbox_json"]) if isinstance(obj["bbox_json"], str) else obj["bbox_json"]
                poly = json.loads(obj["polygon_json"]) if isinstance(obj["polygon_json"], str) else obj["polygon_json"]
                object_overlays.append({
                    "object_id": int(obj["id"]),
                    "class_id": int(obj["class_id"]),
                    "label": str(obj["label"]),
                    "confidence": float(obj["confidence"]),
                    "bbox": bbox,
                    "polygon": poly,
                    "area_ratio": float(obj["area_ratio"]),
                })

            face_overlays = associate_faces_with_objects(faces, img_w, img_h, objects)

            return {
                "photo_id": photo_id,
                "status": "complete",
                "job_state": "complete",
                "cached": True,
                "source_quality": rec["source_quality"],
                "model_metadata": {
                    "model_id": rec["model_id"],
                    "model_version": rec["model_version"],
                },
                "image_width": img_w,
                "image_height": img_h,
                "face_overlays": face_overlays,
                "object_overlays": object_overlays,
            }

        return {
            "photo_id": photo_id,
            "status": "idle",
            "job_state": "idle",
            "cached": False,
        }

    def start_analysis(self, photo_id: int, db: DB, coordinator, wait: bool = False, force: bool = False) -> tuple[dict, bool]:
        """Start an on-demand analysis or return valid cache."""
        if not force:
            payload = self.get_analysis_payload(photo_id, db)
            if payload["status"] == "complete" and payload.get("cached"):
                return payload, True

        with self._lock:
            if photo_id in self._in_flight:
                job = self._in_flight[photo_id]
            else:
                photo_row = db.photo(photo_id)
                if not photo_row:
                    raise ValueError(f"Photo {photo_id} does not exist.")

                job = SceneAnalysisJob(photo_id)
                self._in_flight[photo_id] = job
                db.set_scene_analysis_status(
                    photo_id=photo_id,
                    status="queued",
                    model_id=MASKRCNN_MODEL_ID,
                    model_version=MASKRCNN_WEIGHTS_VERSION,
                    source_signature=f"{photo_row['mtime_ns']}:{photo_row['file_size']}",
                )

                t = threading.Thread(
                    target=self._execute_analysis,
                    args=(job, db, coordinator),
                    daemon=True,
                    name=f"SceneAnalysis-{photo_id}",
                )
                t.start()

        if wait:
            job.wait(timeout=60)
            return self.get_analysis_payload(photo_id, db), False

        return {
            "photo_id": photo_id,
            "status": job.status,
            "job_state": job.status,
            "cached": False,
            "source_quality": job.source_quality,
            "model_metadata": {
                "model_id": MASKRCNN_MODEL_ID,
                "model_version": MASKRCNN_WEIGHTS_VERSION,
            },
        }, False

    def _execute_analysis(self, job: SceneAnalysisJob, db: DB, coordinator):
        photo_id = job.photo_id
        try:
            # GPU Mutual exclusion: only one object GPU analysis runs at a time
            with self._gpu_lock:
                job.status = "analyzing"
                db.set_scene_analysis_status(photo_id=photo_id, status="analyzing")

                photo_row = db.photo(photo_id)
                if not photo_row:
                    raise RuntimeError("Photo record not found in database.")

                # Resolve image source: original preferred, thumbnail fallback
                orig_path = Path(photo_row["path"])
                thumb_path = THUMB_DIR / f"{photo_id}.jpg"

                source_quality = "original"
                img = None
                if orig_path.exists() and orig_path.is_file():
                    try:
                        img = Image.open(orig_path)
                        img.load()
                        source_quality = "original"
                    except Exception as e:
                        LOGGER.warning("Could not open original photo %s: %s", orig_path, e)
                        img = None

                if img is None:
                    if thumb_path.exists() and thumb_path.is_file():
                        img = Image.open(thumb_path)
                        img.load()
                        source_quality = "thumbnail"
                    else:
                        raise RuntimeError("Neither original photo nor cached thumbnail could be accessed.")

                job.source_quality = source_quality
                orig_w, orig_h = img.size

                # Segment image using coordinator
                detected_w, detected_h, objects = coordinator.segment_image(img)

                # Save analysis to database
                sig = f"{photo_row['mtime_ns']}:{photo_row['file_size']}"
                analysis_id = db.save_scene_analysis(
                    photo_id=photo_id,
                    model_id=MASKRCNN_MODEL_ID,
                    model_version=MASKRCNN_WEIGHTS_VERSION,
                    source_signature=sig,
                    source_quality=source_quality,
                    status="complete",
                    error_text=None,
                    image_width=orig_w,
                    image_height=orig_h,
                    objects=objects,
                )
                job.status = "complete"

        except Exception as exc:
            LOGGER.error("Scene analysis failed for photo %s", photo_id, exc_info=exc)
            job.status = "error"
            safe_msg = f"Analysis failed: {str(exc)[:120]}"
            job.error_text = safe_msg
            db.set_scene_analysis_status(photo_id=photo_id, status="error", error_text=safe_msg)
        finally:
            job.done_event.set()
            with self._lock:
                self._in_flight.pop(photo_id, None)


SCENE_MANAGER = SceneAnalysisManager()
