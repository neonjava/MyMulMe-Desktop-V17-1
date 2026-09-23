import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from .config import PRIVATE_GALLERY_THRESHOLD


SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS photos(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT UNIQUE NOT NULL,
    filename TEXT NOT NULL,
    folder TEXT NOT NULL,
    width INTEGER,
    height INTEGER,
    mtime REAL,
    mtime_ns INTEGER,
    file_size INTEGER,
    phash TEXT,
    duplicate_group_id TEXT,
    notes TEXT DEFAULT '',
    semantic BLOB,
    semantic_dim INTEGER,
    semantic_mtime_ns INTEGER,
    semantic_size INTEGER,
    indexed_semantic INTEGER DEFAULT 0,
    indexed_face INTEGER DEFAULT 0,
    face_mtime_ns INTEGER,
    face_size INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS tags(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE COLLATE NOCASE NOT NULL
);
CREATE TABLE IF NOT EXISTS photo_metadata (
    photo_id INTEGER PRIMARY KEY REFERENCES photos(id) ON DELETE CASCADE,
    event_name TEXT NOT NULL DEFAULT '', captured_at TEXT, date_source TEXT NOT NULL,
    uploaded_at TEXT NOT NULL, location_json TEXT, content_sha256 TEXT
);
CREATE TABLE IF NOT EXISTS photo_tags(
    photo_id INTEGER NOT NULL,
    tag_id INTEGER NOT NULL,
    PRIMARY KEY(photo_id, tag_id),
    FOREIGN KEY(photo_id) REFERENCES photos(id) ON DELETE CASCADE,
    FOREIGN KEY(tag_id) REFERENCES tags(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS faces(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    photo_id INTEGER NOT NULL,
    face_no INTEGER NOT NULL,
    bbox TEXT,
    embedding BLOB NOT NULL,
    dim INTEGER NOT NULL,
    attributes TEXT,
    det_score REAL,
    FOREIGN KEY(photo_id) REFERENCES photos(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_faces_photo ON faces(photo_id);

CREATE TABLE IF NOT EXISTS _db_state (
    key TEXT PRIMARY KEY,
    version INTEGER NOT NULL
);
INSERT OR IGNORE INTO _db_state (key, version) VALUES ('semantic', 1);
INSERT OR IGNORE INTO _db_state (key, version) VALUES ('face', 1);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE COLLATE NOCASE NOT NULL,
    password_hash TEXT NOT NULL,
    salt TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user',
    full_name TEXT DEFAULT '',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    expires_at REAL NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON user_sessions(user_id);

CREATE TABLE IF NOT EXISTS admin_mfa (
    user_id INTEGER PRIMARY KEY,
    totp_secret TEXT NOT NULL,
    created_at REAL NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    photo_id INTEGER NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY(photo_id) REFERENCES photos(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_user_photos_user ON user_photos(user_id);
CREATE INDEX IF NOT EXISTS idx_user_photos_photo ON user_photos(photo_id);

CREATE TABLE IF NOT EXISTS biometric_profiles (
    user_id INTEGER PRIMARY KEY,
    encrypted_template BLOB NOT NULL,
    template_nonce BLOB NOT NULL,
    embedding_dim INTEGER NOT NULL,
    model_version TEXT NOT NULL,
    liveness_version TEXT NOT NULL,
    quality_score REAL NOT NULL,
    consent_version TEXT NOT NULL,
    consented_at REAL NOT NULL,
    approved_at REAL,
    approved_by INTEGER,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY(approved_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS registration_profiles (
    user_id INTEGER PRIMARY KEY,
    email TEXT UNIQUE COLLATE NOCASE NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    email_verified INTEGER NOT NULL DEFAULT 0,
    rejection_reason TEXT DEFAULT '',
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS security_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    actor_user_id INTEGER,
    subject_user_id INTEGER,
    outcome TEXT NOT NULL,
    detail TEXT DEFAULT '',
    created_at REAL NOT NULL,
    FOREIGN KEY(actor_user_id) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY(subject_user_id) REFERENCES users(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_security_audit_created ON security_audit(created_at DESC);

CREATE TABLE IF NOT EXISTS one_time_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    purpose TEXT NOT NULL,
    expires_at REAL NOT NULL,
    consumed_at REAL,
    created_at REAL NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_photo_matches (
    user_id INTEGER NOT NULL,
    photo_id INTEGER NOT NULL,
    rank_score REAL NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY(user_id, photo_id),
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY(photo_id) REFERENCES photos(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_user_matches_rank ON user_photo_matches(user_id, rank_score DESC);

CREATE TABLE IF NOT EXISTS scene_analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    photo_id INTEGER NOT NULL UNIQUE,
    model_id TEXT NOT NULL,
    model_version TEXT NOT NULL,
    source_signature TEXT NOT NULL,
    source_quality TEXT NOT NULL,
    status TEXT NOT NULL,
    error_text TEXT,
    image_width INTEGER,
    image_height INTEGER,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    FOREIGN KEY(photo_id) REFERENCES photos(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_scene_analyses_photo ON scene_analyses(photo_id);

CREATE TABLE IF NOT EXISTS scene_objects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER NOT NULL,
    photo_id INTEGER NOT NULL,
    class_id INTEGER NOT NULL,
    label TEXT NOT NULL,
    confidence REAL NOT NULL,
    bbox_json TEXT NOT NULL,
    polygon_json TEXT NOT NULL,
    area_ratio REAL NOT NULL,
    FOREIGN KEY(analysis_id) REFERENCES scene_analyses(id) ON DELETE CASCADE,
    FOREIGN KEY(photo_id) REFERENCES photos(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_scene_objects_analysis ON scene_objects(analysis_id);
CREATE INDEX IF NOT EXISTS idx_scene_objects_photo ON scene_objects(photo_id);
"""

MIGRATION_COLUMNS = {
    "mtime_ns": "INTEGER",
    "file_size": "INTEGER",
    "semantic_mtime_ns": "INTEGER",
    "semantic_size": "INTEGER",
    "face_mtime_ns": "INTEGER",
    "face_size": "INTEGER",
    "phash": "TEXT",
    "duplicate_group_id": "TEXT",
}


class DB:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._semantic_version = 1
        self._face_version = 1
        self.conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self._migrate()

    @property
    def semantic_version(self) -> int:
        with self._lock:
            try:
                row = self.conn.execute("SELECT version FROM _db_state WHERE key = 'semantic'").fetchone()
                if row:
                    return int(row["version"])
            except Exception:
                pass
            return self._semantic_version

    @property
    def face_version(self) -> int:
        with self._lock:
            try:
                row = self.conn.execute("SELECT version FROM _db_state WHERE key = 'face'").fetchone()
                if row:
                    return int(row["version"])
            except Exception:
                pass
            return self._face_version

    def _bump_version(self, key: str):
        with self._lock:
            if key == "semantic":
                self._semantic_version += 1
            elif key == "face":
                self._face_version += 1
            self.conn.execute(
                """INSERT INTO _db_state (key, version) VALUES (?, 1)
                   ON CONFLICT(key) DO UPDATE SET version = version + 1""",
                (key,),
            )

    def _migrate(self):
        existing = {r["name"] for r in self.conn.execute("PRAGMA table_info(photos)")}
        for name, definition in MIGRATION_COLUMNS.items():
            if name not in existing:
                self.conn.execute(f"ALTER TABLE photos ADD COLUMN {name} {definition}")
        
        # Add attributes to faces
        existing_faces = {r["name"] for r in self.conn.execute("PRAGMA table_info(faces)")}
        if "attributes" not in existing_faces:
            self.conn.execute("ALTER TABLE faces ADD COLUMN attributes TEXT")
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS _db_state (
                key TEXT PRIMARY KEY,
                version INTEGER NOT NULL
            )"""
        )
        self.conn.execute("INSERT OR IGNORE INTO _db_state (key, version) VALUES ('semantic', 1)")
        self.conn.execute("INSERT OR IGNORE INTO _db_state (key, version) VALUES ('face', 1)")

        # Add additive scene analysis tables
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS scene_analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                photo_id INTEGER NOT NULL UNIQUE,
                model_id TEXT NOT NULL,
                model_version TEXT NOT NULL,
                source_signature TEXT NOT NULL,
                source_quality TEXT NOT NULL,
                status TEXT NOT NULL,
                error_text TEXT,
                image_width INTEGER,
                image_height INTEGER,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                FOREIGN KEY(photo_id) REFERENCES photos(id) ON DELETE CASCADE
            )"""
        )
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_scene_analyses_photo ON scene_analyses(photo_id)")
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS scene_objects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                analysis_id INTEGER NOT NULL,
                photo_id INTEGER NOT NULL,
                class_id INTEGER NOT NULL,
                label TEXT NOT NULL,
                confidence REAL NOT NULL,
                bbox_json TEXT NOT NULL,
                polygon_json TEXT NOT NULL,
                area_ratio REAL NOT NULL,
                FOREIGN KEY(analysis_id) REFERENCES scene_analyses(id) ON DELETE CASCADE,
                FOREIGN KEY(photo_id) REFERENCES photos(id) ON DELETE CASCADE
            )"""
        )
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_scene_objects_analysis ON scene_objects(analysis_id)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_scene_objects_photo ON scene_objects(photo_id)")

    @staticmethod
    def _file_state(path: str | Path):
        stat = Path(path).stat()
        return stat.st_mtime, stat.st_mtime_ns, stat.st_size

    def _invalidate_content_indexes(self, photo_id: int):
        self._bump_version("semantic")
        self._bump_version("face")
        self.conn.execute(
            """UPDATE photos SET semantic=NULL, semantic_dim=NULL,
               semantic_mtime_ns=NULL, semantic_size=NULL,
               indexed_semantic=0, indexed_face=0,
               face_mtime_ns=NULL, face_size=NULL WHERE id=?""",
            (photo_id,),
        )
        self.conn.execute("DELETE FROM faces WHERE photo_id=?", (photo_id,))
        self.conn.execute("DELETE FROM scene_objects WHERE photo_id=?", (photo_id,))
        self.conn.execute("DELETE FROM scene_analyses WHERE photo_id=?", (photo_id,))

    def add_photo(
        self, path: str, width=None, height=None, mtime=None,
        mtime_ns=None, file_size=None, commit=True,
    ) -> int:
        p = Path(path)
        if mtime is None or mtime_ns is None or file_size is None:
            actual_mtime, actual_ns, actual_size = self._file_state(p)
            mtime = actual_mtime if mtime is None else mtime
            mtime_ns = actual_ns if mtime_ns is None else mtime_ns
            file_size = actual_size if file_size is None else file_size
        with self._lock:
            row = self.conn.execute("SELECT * FROM photos WHERE path=?", (str(p),)).fetchone()
            if row is None:
                cur = self.conn.execute(
                    """INSERT INTO photos(
                       path,filename,folder,width,height,mtime,mtime_ns,file_size
                       ) VALUES(?,?,?,?,?,?,?,?)""",
                    (str(p), p.name, str(p.parent), width, height, mtime, mtime_ns, file_size),
                )
                photo_id = int(cur.lastrowid)
            else:
                photo_id = int(row["id"])
                if row["mtime_ns"] is None:
                    same_content = (
                        row["mtime"] is not None
                        and abs(float(row["mtime"]) - float(mtime)) < 0.001
                    )
                else:
                    same_content = (
                        int(row["mtime_ns"]) == int(mtime_ns)
                        and int(row["file_size"] or -1) == int(file_size)
                    )
                if not same_content:
                    self._invalidate_content_indexes(photo_id)
                self.conn.execute(
                    """UPDATE photos SET filename=?,folder=?,width=?,height=?,
                       mtime=?,mtime_ns=?,file_size=? WHERE id=?""",
                    (p.name, str(p.parent), width, height, mtime, mtime_ns, file_size, photo_id),
                )
            if commit:
                self.conn.commit()
            return photo_id

    def commit(self):
        with self._lock:
            self.conn.commit()

    def refresh_file_state(self, photo_id: int) -> bool:
        with self._lock:
            row = self.photo(photo_id)
            if row is None:
                raise RuntimeError(f"Photo record {photo_id} does not exist.")
            try:
                mtime, mtime_ns, file_size = self._file_state(row["path"])
            except (FileNotFoundError, OSError):
                # Drive is unmounted or file is temporarily inaccessible;
                # preserve database state and do not invalidate existing embeddings.
                return False
            changed = (
                row["mtime_ns"] is None
                or int(row["mtime_ns"]) != int(mtime_ns)
                or int(row["file_size"] or -1) != int(file_size)
            )
            if changed:
                self._invalidate_content_indexes(photo_id)
                self.conn.execute(
                    "UPDATE photos SET mtime=?,mtime_ns=?,file_size=? WHERE id=?",
                    (mtime, mtime_ns, file_size, photo_id),
                )
                self.conn.commit()
            return changed

    def needs_index(self, photo_id: int, kind: str) -> bool:
        self.refresh_file_state(photo_id)
        row = self.photo(photo_id)
        if kind == "semantic":
            return not bool(row["indexed_semantic"]) or row["semantic"] is None
        if kind == "face":
            return not bool(row["indexed_face"])
        raise ValueError(f"Unknown index kind: {kind}")

    def list_photos(self, ids: Optional[Iterable[int]] = None):
        with self._lock:
            if ids is None:
                return self.conn.execute("SELECT * FROM photos ORDER BY id DESC").fetchall()
            ids = list(ids)
            if not ids:
                return []
            q = ",".join("?" for _ in ids)
            rows = self.conn.execute(f"SELECT * FROM photos WHERE id IN ({q})", ids).fetchall()
            pos = {x: i for i, x in enumerate(ids)}
            return sorted(rows, key=lambda r: pos.get(r["id"], 10**9))

    def photo(self, photo_id: int):
        with self._lock:
            return self.conn.execute("SELECT * FROM photos WHERE id=?", (photo_id,)).fetchone()

    def set_notes(self, photo_id: int, notes: str):
        with self._lock:
            self.conn.execute("UPDATE photos SET notes=? WHERE id=?", (notes, photo_id))
            self.conn.commit()

    def add_tags(self, photo_ids: Iterable[int], tags: Iterable[str]):
        clean = sorted({t.strip() for t in tags if t.strip()})
        ids = list(photo_ids)
        with self._lock:
            cur = self.conn.cursor()
            for tag in clean:
                cur.execute("INSERT OR IGNORE INTO tags(name) VALUES(?)", (tag,))
                tid = cur.execute(
                    "SELECT id FROM tags WHERE name=? COLLATE NOCASE", (tag,)
                ).fetchone()[0]
                cur.executemany(
                    "INSERT OR IGNORE INTO photo_tags(photo_id,tag_id) VALUES(?,?)",
                    [(pid, tid) for pid in ids],
                )
            self.conn.commit()

    def replace_tags(self, photo_id: int, tags: Iterable[str]):
        clean = sorted({t.strip() for t in tags if t.strip()})
        with self._lock:
            cur = self.conn.cursor()
            cur.execute("DELETE FROM photo_tags WHERE photo_id=?", (photo_id,))
            for tag in clean:
                cur.execute("INSERT OR IGNORE INTO tags(name) VALUES(?)", (tag,))
                tid = cur.execute(
                    "SELECT id FROM tags WHERE name=? COLLATE NOCASE", (tag,)
                ).fetchone()[0]
                cur.execute(
                    "INSERT OR IGNORE INTO photo_tags(photo_id,tag_id) VALUES(?,?)",
                    (photo_id, tid),
                )
            self.conn.commit()

    def remove_tag(self, photo_ids: Iterable[int], tag: str):
        with self._lock:
            row = self.conn.execute(
                "SELECT id FROM tags WHERE name=? COLLATE NOCASE", (tag.strip(),)
            ).fetchone()
            if not row:
                return
            self.conn.executemany(
                "DELETE FROM photo_tags WHERE photo_id=? AND tag_id=?",
                [(pid, row[0]) for pid in photo_ids],
            )
            self.conn.commit()

    def tags_for(self, photo_id: int):
        with self._lock:
            rows = self.conn.execute(
                """SELECT t.name FROM tags t JOIN photo_tags pt ON pt.tag_id=t.id
                   WHERE pt.photo_id=? ORDER BY t.name COLLATE NOCASE""",
                (photo_id,),
            ).fetchall()
            return [r[0] for r in rows]

    def all_tags(self):
        with self._lock:
            return [
                r[0] for r in self.conn.execute(
                    "SELECT name FROM tags ORDER BY name COLLATE NOCASE"
                )
            ]

    def tag_search(self, query: str):
        like = f"%{query}%"
        with self._lock:
            return self.conn.execute(
                """SELECT DISTINCT p.* FROM photos p
                   LEFT JOIN photo_tags pt ON pt.photo_id=p.id
                   LEFT JOIN tags t ON t.id=pt.tag_id
                   WHERE p.notes LIKE ? OR p.filename LIKE ? OR t.name LIKE ?
                   ORDER BY p.id DESC""",
                (like, like, like),
            ).fetchall()

    def save_semantic(self, photo_id: int, vector):
        import numpy as np

        row = self.photo(photo_id)
        if row is None:
            raise RuntimeError(f"Photo record {photo_id} does not exist.")
        v = np.asarray(vector, dtype=np.float32).reshape(-1)
        with self._lock:
            self._bump_version("semantic")
            self.conn.execute(
                """UPDATE photos SET semantic=?,semantic_dim=?,indexed_semantic=1,
                   semantic_mtime_ns=?,semantic_size=? WHERE id=?""",
                (v.tobytes(), len(v), row["mtime_ns"], row["file_size"], photo_id),
            )
            self.conn.commit()

    def semantic_rows(self):
        with self._lock:
            return self.conn.execute(
                """SELECT id,semantic,semantic_dim FROM photos
                   WHERE indexed_semantic=1 AND semantic IS NOT NULL"""
            ).fetchall()

    def replace_faces(self, photo_id: int, faces):
        import json
        import numpy as np

        row = self.photo(photo_id)
        if row is None:
            raise RuntimeError(f"Photo record {photo_id} does not exist.")
        with self._lock:
            self._bump_version("face")
            cur = self.conn.cursor()
            cur.execute("DELETE FROM faces WHERE photo_id=?", (photo_id,))
            for index, face in enumerate(faces):
                emb = np.asarray(face["embedding"], dtype=np.float32).reshape(-1)
                cur.execute(
                    """INSERT INTO faces(
                       photo_id,face_no,bbox,embedding,dim,det_score,attributes
                       ) VALUES(?,?,?,?,?,?,?)""",
                    (
                        photo_id, index, json.dumps(face.get("bbox")), emb.tobytes(),
                        len(emb), float(face.get("det_score", 0)),
                        json.dumps(face.get("attributes", {}))
                    ),
                )
            cur.execute(
                """UPDATE photos SET indexed_face=1,face_mtime_ns=?,face_size=?
                   WHERE id=?""",
                (row["mtime_ns"], row["file_size"], photo_id),
            )
            self.conn.commit()

    def face_rows(self):
        with self._lock:
            return self.conn.execute(
                """SELECT id,photo_id,embedding,dim,det_score,bbox,attributes
                   FROM faces ORDER BY id"""
            ).fetchall()

    def faces_for(self, photo_id: int):
        with self._lock:
            return self.conn.execute(
                """SELECT id, face_no, bbox, embedding, dim, det_score, attributes FROM faces
                   WHERE photo_id=? ORDER BY face_no""",
                (photo_id,),
            ).fetchall()

    def all_folders(self):
        with self._lock:
            return [
                r[0]
                for r in self.conn.execute(
                    "SELECT DISTINCT folder FROM photos ORDER BY folder"
                )
            ]

    def tag_counts(self):
        with self._lock:
            return self.conn.execute(
                """SELECT t.name, COUNT(pt.photo_id) as count
                   FROM tags t LEFT JOIN photo_tags pt ON pt.tag_id=t.id
                   GROUP BY t.id ORDER BY t.name COLLATE NOCASE"""
            ).fetchall()

    def list_photos_paginated(
        self,
        page: int = 1,
        page_size: int = 50,
        folder: Optional[str] = None,
        tag: Optional[str] = None,
        has_notes: Optional[bool] = None,
        search: Optional[str] = None,
        event_name: Optional[str] = None,
        sort: str = "date_desc",
    ):
        """Paginated photo listing with optional filtering."""
        with self._lock:
            conditions = []
            params = []
            join_tags = False

            if folder:
                conditions.append("p.folder = ?")
                params.append(folder)

            if event_name is not None:
                conditions.append("COALESCE(m.event_name, '') = ? COLLATE NOCASE")
                params.append(event_name)

            if tag:
                join_tags = True
                conditions.append("t.name = ? COLLATE NOCASE")
                params.append(tag)

            if has_notes is True:
                conditions.append("p.notes != '' AND p.notes IS NOT NULL")
            elif has_notes is False:
                conditions.append("(p.notes = '' OR p.notes IS NULL)")

            if search:
                like = f"%{search}%"
                conditions.append("(p.filename LIKE ? OR p.notes LIKE ? OR m.event_name LIKE ?)")
                params.extend([like, like, like])

            where_clause = ("WHERE " + " AND ".join(conditions)) if conditions else ""

            ordering = {
                "date_desc": "julianday(COALESCE(m.captured_at,m.uploaded_at,p.created_at)) DESC, p.id DESC",
                "date_asc": "julianday(COALESCE(m.captured_at,m.uploaded_at,p.created_at)) ASC, p.id ASC",
                "uploaded_desc": "julianday(COALESCE(m.uploaded_at,p.created_at)) DESC, p.id DESC",
            }.get(sort)
            if ordering is None:
                raise ValueError("Unsupported photo sort")
            metadata_join = "LEFT JOIN photo_metadata m ON m.photo_id=p.id"
            fields = "p.*, COALESCE(m.event_name,'') AS event_name, m.captured_at, COALESCE(m.uploaded_at,p.created_at) AS uploaded_at, COALESCE(m.date_source,'upload') AS date_source"

            if join_tags:
                count_sql = f"""SELECT COUNT(DISTINCT p.id) FROM photos p
                               {metadata_join}
                               JOIN photo_tags pt ON pt.photo_id=p.id
                               JOIN tags t ON t.id=pt.tag_id
                               {where_clause}"""
                query_sql = f"""SELECT DISTINCT {fields} FROM photos p
                               {metadata_join}
                               JOIN photo_tags pt ON pt.photo_id=p.id
                               JOIN tags t ON t.id=pt.tag_id
                               {where_clause} ORDER BY {ordering} LIMIT ? OFFSET ?"""
            else:
                count_sql = f"SELECT COUNT(*) FROM photos p {metadata_join} {where_clause}"
                query_sql = f"SELECT {fields} FROM photos p {metadata_join} {where_clause} ORDER BY {ordering} LIMIT ? OFFSET ?"

            total = self.conn.execute(count_sql, params).fetchone()[0]
            offset = max(0, (page - 1) * page_size)
            rows = self.conn.execute(query_sql, params + [page_size, offset]).fetchall()
            return rows, total

    def stats(self):
        with self._lock:
            return self.conn.execute(
                """SELECT COUNT(*) photos,
                   COALESCE(SUM(indexed_semantic),0) semantic_indexed,
                   COALESCE(SUM(indexed_face),0) face_indexed,
                   COUNT(semantic) semantic_vectors,
                   (SELECT COUNT(*) FROM faces) faces,
                   (SELECT COUNT(*) FROM tags) tags
                   FROM photos"""
            ).fetchone()

    def close(self):
        with self._lock:
            self.conn.commit()
            self.conn.close()

    # --- User Management & Authentication ---
    @staticmethod
    def _hash_password(password: str, salt: Optional[str] = None) -> Tuple[str, str]:
        """Hash new passwords with Argon2id; retain PBKDF2 verification compatibility."""
        if salt is None:
            try:
                from argon2 import PasswordHasher
                return PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2).hash(password), "argon2id"
            except ImportError:
                pass
        if salt is None:
            salt = secrets.token_hex(16)
        pw_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            100000,
        ).hex()
        return pw_hash, salt

    def ensure_default_admin(self, default_username: str = "admin", default_password: str = "admin123") -> Dict[str, Any]:
        """Ensure an admin account exists on startup. Creates one if table is empty."""
        with self._lock:
            row = self.conn.execute("SELECT * FROM users WHERE role = 'admin' LIMIT 1").fetchone()
            if row:
                return dict(row)
            pw_hash, salt = self._hash_password(default_password)
            self.conn.execute(
                """INSERT INTO users (username, password_hash, salt, role, full_name)
                   VALUES (?, ?, ?, 'admin', 'Administrator')""",
                (default_username, pw_hash, salt),
            )
            created = self.conn.execute("SELECT * FROM users WHERE username = ?", (default_username,)).fetchone()
            return dict(created)

    def create_user(self, username: str, password: str, role: str = "user", full_name: str = "") -> Optional[Dict[str, Any]]:
        """Create a new user with hashed password."""
        clean_user = username.strip()
        if not clean_user or not password:
            return None
        clean_role = "admin" if role == "admin" else "user"
        pw_hash, salt = self._hash_password(password)
        with self._lock:
            try:
                self.conn.execute(
                    """INSERT INTO users (username, password_hash, salt, role, full_name)
                       VALUES (?, ?, ?, ?, ?)""",
                    (clean_user, pw_hash, salt, clean_role, full_name.strip()),
                )
                row = self.conn.execute("SELECT id, username, role, full_name, created_at FROM users WHERE username = ?", (clean_user,)).fetchone()
                return dict(row) if row else None
            except sqlite3.IntegrityError:
                return None

    def authenticate_user(self, username: str, password: str) -> Optional[Dict[str, Any]]:
        """Verify username and password, returning user dict if valid."""
        clean_user = username.strip()
        with self._lock:
            row = self.conn.execute("SELECT * FROM users WHERE username = ?", (clean_user,)).fetchone()
            if not row:
                return None
            valid = False
            if str(row["password_hash"]).startswith("$argon2"):
                try:
                    from argon2 import PasswordHasher
                    from argon2.exceptions import VerifyMismatchError
                    try:
                        valid = PasswordHasher().verify(row["password_hash"], password)
                    except VerifyMismatchError:
                        valid = False
                except ImportError:
                    valid = False
            else:
                expected_hash, _ = self._hash_password(password, row["salt"])
                valid = hmac.compare_digest(row["password_hash"], expected_hash)
            if valid:
                return {
                    "id": row["id"],
                    "username": row["username"],
                    "role": row["role"],
                    "full_name": row["full_name"],
                    "created_at": row["created_at"],
                }
            return None

    def remove_known_default_admin(self) -> bool:
        """Remove the historical admin/admin123 credential if it is still present."""
        with self._lock:
            row = self.conn.execute("SELECT * FROM users WHERE username='admin' AND role='admin'").fetchone()
            if not row or str(row["password_hash"]).startswith("$argon2"):
                return False
            expected, _ = self._hash_password("admin123", row["salt"])
            if not hmac.compare_digest(row["password_hash"], expected):
                return False
            self.conn.execute("DELETE FROM users WHERE id=?", (row["id"],))
            return True

    def create_session(self, user_id: int, duration_seconds: int = 86400 * 7) -> str:
        """Create an active session while persisting only a SHA-256 token digest."""
        token = secrets.token_urlsafe(32)
        stored_token = "sha256:" + hashlib.sha256(token.encode()).hexdigest()
        expires_at = time.time() + duration_seconds
        with self._lock:
            self.conn.execute(
                "INSERT INTO user_sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
                (stored_token, user_id, expires_at),
            )
            return token

    def get_user_by_session(self, token: str) -> Optional[Dict[str, Any]]:
        """Resolve a session token to a user dict if token is active and valid."""
        now = time.time()
        stored_token = "sha256:" + hashlib.sha256(token.encode()).hexdigest()
        with self._lock:
            row = self.conn.execute(
                """SELECT u.id, u.username, u.role, u.full_name, u.created_at
                   FROM user_sessions s
                   JOIN users u ON u.id = s.user_id
                   WHERE s.token IN (?, ?) AND s.expires_at > ?""",
                (stored_token, token, now),
            ).fetchone()
            return dict(row) if row else None

    def invalidate_session(self, token: str) -> bool:
        """Log out / terminate session."""
        stored_token = "sha256:" + hashlib.sha256(token.encode()).hexdigest()
        with self._lock:
            cur = self.conn.execute("DELETE FROM user_sessions WHERE token IN (?, ?)", (stored_token, token))
            return cur.rowcount > 0

    def list_users(self) -> List[Dict[str, Any]]:
        """List all registered users (admin utility)."""
        with self._lock:
            rows = self.conn.execute(
                """SELECT u.id, u.username, u.role, u.full_name, u.created_at,
                          (SELECT COUNT(*) FROM user_photos WHERE user_id = u.id) as photo_count
                   FROM users u ORDER BY u.id ASC"""
            ).fetchall()
            return [dict(r) for r in rows]

    def set_admin_totp(self, user_id: int, secret: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO admin_mfa(user_id,totp_secret,created_at) VALUES(?,?,?)",
                (user_id, secret, time.time()),
            )

    def admin_totp_secret(self, user_id: int) -> Optional[str]:
        with self._lock:
            row = self.conn.execute("SELECT totp_secret FROM admin_mfa WHERE user_id=?", (user_id,)).fetchone()
            return str(row["totp_secret"]) if row else None

    def link_user_photo(self, user_id: int, photo_id: int) -> bool:
        """Associate an uploaded photo with a specific user."""
        with self._lock:
            try:
                self.conn.execute(
                    "INSERT OR IGNORE INTO user_photos (user_id, photo_id) VALUES (?, ?)",
                    (user_id, photo_id),
                )
                return True
            except Exception:
                return False

    def get_user_photo_ids(self, user_id: int) -> List[int]:
        """Return all photo IDs owned by a user."""
        with self._lock:
            rows = self.conn.execute(
                "SELECT photo_id FROM user_photos WHERE user_id = ? ORDER BY id DESC",
                (user_id,),
            ).fetchall()
            return [r["photo_id"] for r in rows]

    def user_owns_photo(self, user_id: int, photo_id: int) -> bool:
        with self._lock:
            return self.conn.execute(
                "SELECT 1 FROM user_photos WHERE user_id=? AND photo_id=?",
                (user_id, photo_id),
            ).fetchone() is not None

    # --- Production identity portal ---
    def create_pending_identity(self, email: str, full_name: str) -> Optional[Dict[str, Any]]:
        """Create a pending face-login identity without a reusable user password."""
        clean_email = email.strip().lower()
        clean_name = full_name.strip()
        if "@" not in clean_email or not clean_name:
            return None
        username = f"face_{uuid.uuid4().hex}"
        password_hash, salt = self._hash_password(secrets.token_urlsafe(48))
        with self._lock:
            try:
                cur = self.conn.execute(
                    """INSERT INTO users (username, password_hash, salt, role, full_name)
                       VALUES (?, ?, ?, 'user', ?)""",
                    (username, password_hash, salt, clean_name),
                )
                user_id = int(cur.lastrowid)
                self.conn.execute(
                    """INSERT INTO registration_profiles(user_id, email, status, email_verified)
                       VALUES (?, ?, 'pending', 0)""",
                    (user_id, clean_email),
                )
                return {"id": user_id, "email": clean_email, "full_name": clean_name, "status": "pending"}
            except sqlite3.IntegrityError:
                return None

    def save_biometric_profile(
        self, user_id: int, encrypted_template: bytes, nonce: bytes, embedding_dim: int,
        quality_score: float, model_version: str = "buffalo_l",
        liveness_version: str = "active-v1", consent_version: str = "2026-09",
    ) -> None:
        now = time.time()
        with self._lock:
            self.conn.execute(
                """INSERT INTO biometric_profiles(
                       user_id, encrypted_template, template_nonce, embedding_dim,
                       model_version, liveness_version, quality_score, consent_version,
                       consented_at, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(user_id) DO UPDATE SET
                       encrypted_template=excluded.encrypted_template,
                       template_nonce=excluded.template_nonce,
                       embedding_dim=excluded.embedding_dim,
                       model_version=excluded.model_version,
                       liveness_version=excluded.liveness_version,
                       quality_score=excluded.quality_score,
                       consent_version=excluded.consent_version,
                       consented_at=excluded.consented_at,
                       approved_at=NULL, approved_by=NULL, updated_at=excluded.updated_at""",
                (user_id, encrypted_template, nonce, embedding_dim, model_version,
                 liveness_version, quality_score, consent_version, now, now, now),
            )

    def biometric_profiles(self, approved_only: bool = True) -> List[Dict[str, Any]]:
        where = "WHERE r.status='approved'" if approved_only else ""
        with self._lock:
            rows = self.conn.execute(
                f"""SELECT b.*, r.status, r.email, u.full_name
                    FROM biometric_profiles b
                    JOIN registration_profiles r ON r.user_id=b.user_id
                    JOIN users u ON u.id=b.user_id {where}"""
            ).fetchall()
            return [dict(row) for row in rows]

    def pending_identities(self) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self.conn.execute(
                """SELECT u.id, u.full_name, r.email, r.status, r.email_verified,
                          r.rejection_reason, u.created_at, b.quality_score,
                          b.model_version, b.liveness_version,
                          (SELECT COUNT(*) FROM user_photo_matches m WHERE m.user_id=u.id) photo_count
                   FROM users u JOIN registration_profiles r ON r.user_id=u.id
                   LEFT JOIN biometric_profiles b ON b.user_id=u.id
                   ORDER BY CASE r.status WHEN 'pending' THEN 0 ELSE 1 END, u.id DESC"""
            ).fetchall()
            return [dict(row) for row in rows]

    def set_identity_status(self, user_id: int, new_status: str, admin_id: int, reason: str = "") -> bool:
        if new_status not in {"approved", "rejected", "suspended"}:
            return False
        now = time.time()
        with self._lock:
            cur = self.conn.execute(
                "UPDATE registration_profiles SET status=?, rejection_reason=? WHERE user_id=?",
                (new_status, reason[:500], user_id),
            )
            if cur.rowcount and new_status == "approved":
                self.conn.execute(
                    "UPDATE biometric_profiles SET approved_at=?, approved_by=?, updated_at=? WHERE user_id=?",
                    (now, admin_id, now, user_id),
                )
            return cur.rowcount > 0

    def identity_status(self, user_id: int) -> Optional[str]:
        with self._lock:
            row = self.conn.execute(
                "SELECT status FROM registration_profiles WHERE user_id=?", (user_id,)
            ).fetchone()
            return str(row["status"]) if row else None

    def identity_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self.conn.execute(
                """SELECT u.id, u.full_name, r.email, r.status FROM users u
                   JOIN registration_profiles r ON r.user_id=u.id WHERE r.email=?""",
                (email.strip().lower(),),
            ).fetchone()
            return dict(row) if row else None

    def mark_identity_pending(self, user_id: int) -> None:
        with self._lock:
            self.conn.execute(
                "UPDATE registration_profiles SET status='pending', rejection_reason='' WHERE user_id=?",
                (user_id,),
            )

    def replace_user_matches(self, user_id: int, matches: List[Tuple[int, float]]) -> None:
        now = time.time()
        with self._lock:
            self.conn.execute("DELETE FROM user_photo_matches WHERE user_id=?", (user_id,))
            self.conn.executemany(
                "INSERT INTO user_photo_matches(user_id, photo_id, rank_score, created_at) VALUES (?, ?, ?, ?)",
                [(user_id, int(photo_id), float(score), now) for photo_id, score in matches],
            )

    def portal_photo_ids(self, user_id: int, limit: int = 500, offset: int = 0) -> List[int]:
        with self._lock:
            rows = self.conn.execute(
                """SELECT photo_id FROM user_photo_matches WHERE user_id=? AND rank_score>=?
                   ORDER BY rank_score DESC, photo_id ASC LIMIT ? OFFSET ?""",
                (user_id, PRIVATE_GALLERY_THRESHOLD, limit, offset),
            ).fetchall()
            return [int(row["photo_id"]) for row in rows]

    def portal_photo_count(self, user_id: int) -> int:
        with self._lock:
            return int(self.conn.execute(
                "SELECT COUNT(*) FROM user_photo_matches WHERE user_id=? AND rank_score>=?",
                (user_id, PRIVATE_GALLERY_THRESHOLD),
            ).fetchone()[0])

    def portal_has_photo(self, user_id: int, photo_id: int) -> bool:
        with self._lock:
            return self.conn.execute(
                "SELECT 1 FROM user_photo_matches WHERE user_id=? AND photo_id=? AND rank_score>=?",
                (user_id, photo_id, PRIVATE_GALLERY_THRESHOLD),
            ).fetchone() is not None

    def audit_security(self, event_type: str, outcome: str, actor_user_id: Optional[int] = None,
                       subject_user_id: Optional[int] = None, detail: str = "") -> None:
        with self._lock:
            self.conn.execute(
                """INSERT INTO security_audit(event_type, actor_user_id, subject_user_id,
                   outcome, detail, created_at) VALUES (?, ?, ?, ?, ?, ?)""",
                (event_type, actor_user_id, subject_user_id, outcome, detail[:1000], time.time()),
            )

    def security_events(self, limit: int = 200) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM security_audit ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(row) for row in rows]

    def create_one_time_token(self, user_id: int, purpose: str, ttl: int = 900) -> str:
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        now = time.time()
        with self._lock:
            self.conn.execute(
                "INSERT INTO one_time_tokens(token_hash,user_id,purpose,expires_at,created_at) VALUES(?,?,?,?,?)",
                (token_hash, user_id, purpose, now + ttl, now),
            )
        return token

    def consume_one_time_token(self, token: str, purpose: str) -> Optional[int]:
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        now = time.time()
        with self._lock:
            row = self.conn.execute(
                """SELECT user_id FROM one_time_tokens WHERE token_hash=? AND purpose=?
                   AND consumed_at IS NULL AND expires_at>?""",
                (token_hash, purpose, now),
            ).fetchone()
            if not row:
                return None
            self.conn.execute("UPDATE one_time_tokens SET consumed_at=? WHERE token_hash=?", (now, token_hash))
            if purpose == "verify_email":
                self.conn.execute("UPDATE registration_profiles SET email_verified=1 WHERE user_id=?", (row["user_id"],))
            return int(row["user_id"])

    # --- Scene Analysis & Segmentation ---
    def get_scene_analysis(self, photo_id: int) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM scene_analyses WHERE photo_id = ?", (photo_id,)
            ).fetchone()
            return dict(row) if row else None

    def get_scene_objects(self, photo_id: int) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM scene_objects WHERE photo_id = ? ORDER BY id ASC", (photo_id,)
            ).fetchall()
            return [dict(r) for r in rows]

    def get_scene_object(self, object_id: int, photo_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
        with self._lock:
            if photo_id is not None:
                row = self.conn.execute(
                    "SELECT * FROM scene_objects WHERE id = ? AND photo_id = ?", (object_id, photo_id)
                ).fetchone()
            else:
                row = self.conn.execute(
                    "SELECT * FROM scene_objects WHERE id = ?", (object_id,)
                ).fetchone()
            return dict(row) if row else None

    def set_scene_analysis_status(
        self,
        photo_id: int,
        status: str,
        error_text: Optional[str] = None,
        model_id: str = "",
        model_version: str = "",
        source_signature: str = "",
        source_quality: str = "",
        image_width: int = 0,
        image_height: int = 0,
    ):
        now = time.time()
        with self._lock:
            existing = self.conn.execute(
                "SELECT id FROM scene_analyses WHERE photo_id = ?", (photo_id,)
            ).fetchone()
            if existing:
                self.conn.execute(
                    """UPDATE scene_analyses SET
                       status = ?, error_text = ?, updated_at = ?
                       WHERE photo_id = ?""",
                    (status, error_text, now, photo_id),
                )
            else:
                self.conn.execute(
                    """INSERT INTO scene_analyses (
                       photo_id, model_id, model_version, source_signature,
                       source_quality, status, error_text, image_width,
                       image_height, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        photo_id, model_id, model_version, source_signature,
                        source_quality, status, error_text, image_width,
                        image_height, now, now,
                    ),
                )
            self.conn.commit()

    def save_scene_analysis(
        self,
        photo_id: int,
        model_id: str,
        model_version: str,
        source_signature: str,
        source_quality: str,
        status: str,
        error_text: Optional[str],
        image_width: int,
        image_height: int,
        objects: List[Dict[str, Any]],
    ) -> int:
        import json
        now = time.time()
        with self._lock:
            existing = self.conn.execute(
                "SELECT id FROM scene_analyses WHERE photo_id = ?", (photo_id,)
            ).fetchone()
            if existing:
                analysis_id = int(existing["id"])
                self.conn.execute(
                    """UPDATE scene_analyses SET
                       model_id = ?, model_version = ?, source_signature = ?,
                       source_quality = ?, status = ?, error_text = ?,
                       image_width = ?, image_height = ?, updated_at = ?
                       WHERE id = ?""",
                    (
                        model_id, model_version, source_signature, source_quality,
                        status, error_text, image_width, image_height, now, analysis_id,
                    ),
                )
                self.conn.execute("DELETE FROM scene_objects WHERE photo_id = ?", (photo_id,))
            else:
                cur = self.conn.execute(
                    """INSERT INTO scene_analyses (
                       photo_id, model_id, model_version, source_signature,
                       source_quality, status, error_text, image_width,
                       image_height, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        photo_id, model_id, model_version, source_signature,
                        source_quality, status, error_text, image_width,
                        image_height, now, now,
                    ),
                )
                analysis_id = int(cur.lastrowid)

            for obj in objects:
                bbox_json = obj["bbox_json"] if isinstance(obj["bbox_json"], str) else json.dumps(obj["bbox_json"])
                poly_json = obj["polygon_json"] if isinstance(obj["polygon_json"], str) else json.dumps(obj["polygon_json"])
                self.conn.execute(
                    """INSERT INTO scene_objects (
                       analysis_id, photo_id, class_id, label, confidence,
                       bbox_json, polygon_json, area_ratio
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        analysis_id,
                        photo_id,
                        int(obj["class_id"]),
                        str(obj["label"]),
                        float(obj["confidence"]),
                        bbox_json,
                        poly_json,
                        float(obj["area_ratio"]),
                    ),
                )
            self.conn.commit()
            return analysis_id
