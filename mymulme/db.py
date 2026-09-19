import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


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
    ):
        """Paginated photo listing with optional filtering."""
        with self._lock:
            conditions = []
            params = []
            join_tags = False

            if folder:
                conditions.append("p.folder = ?")
                params.append(folder)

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
                conditions.append("(p.filename LIKE ? OR p.notes LIKE ?)")
                params.extend([like, like])

            where_clause = ("WHERE " + " AND ".join(conditions)) if conditions else ""

            if join_tags:
                count_sql = f"""SELECT COUNT(DISTINCT p.id) FROM photos p
                               JOIN photo_tags pt ON pt.photo_id=p.id
                               JOIN tags t ON t.id=pt.tag_id
                               {where_clause}"""
                query_sql = f"""SELECT DISTINCT p.* FROM photos p
                               JOIN photo_tags pt ON pt.photo_id=p.id
                               JOIN tags t ON t.id=pt.tag_id
                               {where_clause} ORDER BY p.id DESC LIMIT ? OFFSET ?"""
            else:
                count_sql = f"SELECT COUNT(*) FROM photos p {where_clause}"
                query_sql = f"SELECT p.* FROM photos p {where_clause} ORDER BY p.id DESC LIMIT ? OFFSET ?"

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
        """Hash password using PBKDF2-HMAC-SHA256 with 100,000 iterations and random salt."""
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
            expected_hash, _ = self._hash_password(password, row["salt"])
            if hmac.compare_digest(row["password_hash"], expected_hash):
                return {
                    "id": row["id"],
                    "username": row["username"],
                    "role": row["role"],
                    "full_name": row["full_name"],
                    "created_at": row["created_at"],
                }
            return None

    def create_session(self, user_id: int, duration_seconds: int = 86400 * 7) -> str:
        """Create an active session token for user."""
        token = secrets.token_urlsafe(32)
        expires_at = time.time() + duration_seconds
        with self._lock:
            self.conn.execute(
                "INSERT INTO user_sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
                (token, user_id, expires_at),
            )
            return token

    def get_user_by_session(self, token: str) -> Optional[Dict[str, Any]]:
        """Resolve a session token to a user dict if token is active and valid."""
        now = time.time()
        with self._lock:
            row = self.conn.execute(
                """SELECT u.id, u.username, u.role, u.full_name, u.created_at
                   FROM user_sessions s
                   JOIN users u ON u.id = s.user_id
                   WHERE s.token = ? AND s.expires_at > ?""",
                (token, now),
            ).fetchone()
            return dict(row) if row else None

    def invalidate_session(self, token: str) -> bool:
        """Log out / terminate session."""
        with self._lock:
            cur = self.conn.execute("DELETE FROM user_sessions WHERE token = ?", (token,))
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

