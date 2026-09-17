import threading
import time
import os
import json
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional
from mymulme.db import DB
from mymulme.image_utils import compute_dhash, hamming_distance
from mymulme.config import THUMB_DIR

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
