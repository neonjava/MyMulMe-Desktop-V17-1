"""Rehearse database migration and restore against temporary copies only."""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import tempfile
from pathlib import Path

from mymulme.db import DB


def readonly(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)


def signature(path):
    with readonly(path) as db:
        return {
            "photos": db.execute("SELECT COUNT(*) FROM photos").fetchone()[0],
            "faces": db.execute("SELECT COUNT(*) FROM faces").fetchone()[0],
            "semantic_vectors": db.execute("SELECT COUNT(*) FROM photos WHERE semantic IS NOT NULL").fetchone()[0],
            "integrity": db.execute("PRAGMA integrity_check").fetchone()[0],
        }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=Path("data/mymulme.db"))
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("database not found")
    with tempfile.TemporaryDirectory(prefix="mymulme-migration-") as temporary:
        folder = Path(temporary)
        snapshot = folder / "snapshot.db"
        migrated = folder / "migrated.db"
        restored = folder / "restored.db"
        with readonly(args.db) as source, sqlite3.connect(snapshot) as target:
            source.backup(target, pages=500)
        before = signature(snapshot)
        shutil.copyfile(snapshot, migrated)
        database = DB(migrated)
        try:
            after = database.stats()
            assert after["photos"] == before["photos"]
            assert after["faces"] == before["faces"]
            with database._lock:
                table = database.conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='photo_metadata'").fetchone()
                assert table is not None
        finally:
            database.close()
        migrated_signature = signature(migrated)
        assert migrated_signature == before
        shutil.copyfile(snapshot, restored)
        restored_signature = signature(restored)
        assert restored_signature == before
        print(json.dumps({"snapshot": before, "migrated": migrated_signature,
                          "restored": restored_signature, "production_modified": False}))


if __name__ == "__main__":
    main()
