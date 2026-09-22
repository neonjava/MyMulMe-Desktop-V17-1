"""Read-only production database integrity smoke tests.

Guarantees:
- Never writes, modifies, reindexes, or deletes from data/mymulme.db.
- Verifies that verified historical totals remain intact.
"""
from __future__ import annotations

import sqlite3
import pytest
from mymulme.config import DB_PATH


def test_production_database_integrity_and_totals():
    if not DB_PATH.exists():
        pytest.skip("Production database is not installed")
    # The application DB constructor runs migrations, even for a read-only test.
    with sqlite3.connect(DB_PATH.resolve().as_uri() + "?mode=ro", uri=True) as db:
        stats = {
            "photos": db.execute("SELECT COUNT(*) FROM photos").fetchone()[0],
            "semantic_indexed": db.execute("SELECT COUNT(*) FROM photos WHERE indexed_semantic=1").fetchone()[0],
            "face_indexed": db.execute("SELECT COUNT(*) FROM photos WHERE indexed_face=1").fetchone()[0],
            "semantic_vectors": db.execute("SELECT COUNT(*) FROM photos WHERE semantic IS NOT NULL").fetchone()[0],
            "faces": db.execute("SELECT COUNT(*) FROM faces").fetchone()[0],
            "tags": db.execute("SELECT COUNT(*) FROM tags").fetchone()[0],
        }

    # Verify existing totals
    assert stats["photos"] == 24027, f"Expected 24027 photos, found {stats['photos']}"
    assert stats["semantic_indexed"] == 24027, f"Expected 24027 semantic indexed, found {stats['semantic_indexed']}"
    assert stats["face_indexed"] == 24027, f"Expected 24027 face indexed, found {stats['face_indexed']}"
    assert stats["semantic_vectors"] == 24027, f"Expected 24027 semantic vectors, found {stats['semantic_vectors']}"
    assert stats["faces"] == 209159, f"Expected 209159 faces, found {stats['faces']}"
    assert stats["tags"] >= 8, f"Expected 8 tags, found {stats['tags']}"
