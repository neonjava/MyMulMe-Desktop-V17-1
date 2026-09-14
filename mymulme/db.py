from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Iterable, Optional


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
    det_score REAL,
    FOREIGN KEY(photo_id) REFERENCES photos(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_faces_photo ON faces(photo_id);
"""

MIGRATION_COLUMNS = {
    "mtime_ns": "INTEGER",
    "file_size": "INTEGER",
    "semantic_mtime_ns": "INTEGER",
    "semantic_size": "INTEGER",
    "face_mtime_ns": "INTEGER",
    "face_size": "INTEGER",
}


class DB:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.commit()

    def _migrate(self):
        existing = {r["name"] for r in self.conn.execute("PRAGMA table_info(photos)")}
        for name, definition in MIGRATION_COLUMNS.items():
            if name not in existing:
                self.conn.execute(f"ALTER TABLE photos ADD COLUMN {name} {definition}")

    @staticmethod
    def _file_state(path: str | Path):
        stat = Path(path).stat()
        return stat.st_mtime, stat.st_mtime_ns, stat.st_size

    def _invalidate_content_indexes(self, photo_id: int):
        self.conn.execute(
            """UPDATE photos SET semantic=NULL, semantic_dim=NULL,
               semantic_mtime_ns=NULL, semantic_size=NULL,
               indexed_semantic=0, indexed_face=0,
               face_mtime_ns=NULL, face_size=NULL WHERE id=?""",
            (photo_id,),
        )
        self.conn.execute("DELETE FROM faces WHERE photo_id=?", (photo_id,))

    def add_photo(
        self, path: str, width=None, height=None, mtime=None,
        mtime_ns=None, file_size=None,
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
            self.conn.commit()
            return photo_id

    def refresh_file_state(self, photo_id: int) -> bool:
        with self._lock:
            row = self.photo(photo_id)
            if row is None:
                raise RuntimeError(f"Photo record {photo_id} does not exist.")
            mtime, mtime_ns, file_size = self._file_state(row["path"])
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
        v = np.asarray(vector, dtype=np.float32).reshape(-1)
        with self._lock:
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
        with self._lock:
            cur = self.conn.cursor()
            cur.execute("DELETE FROM faces WHERE photo_id=?", (photo_id,))
            for index, face in enumerate(faces):
                emb = np.asarray(face["embedding"], dtype=np.float32).reshape(-1)
                cur.execute(
                    """INSERT INTO faces(
                       photo_id,face_no,bbox,embedding,dim,det_score
                       ) VALUES(?,?,?,?,?,?)""",
                    (
                        photo_id, index, json.dumps(face.get("bbox")), emb.tobytes(),
                        len(emb), float(face.get("det_score", 0)),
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
                """SELECT id,photo_id,embedding,dim,det_score,bbox
                   FROM faces ORDER BY id"""
            ).fetchall()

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
