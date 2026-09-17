"""Read-only production database integrity smoke tests.

Guarantees:
- Never writes, modifies, reindexes, or deletes from data/mymulme.db.
- Verifies that verified historical totals remain intact.
"""
from __future__ import annotations

import pytest
from mymulme.config import DB_PATH
from mymulme.db import DB


def test_production_database_integrity_and_totals():
    assert DB_PATH.exists(), f"Production database {DB_PATH} not found"
    db = DB(DB_PATH)
    stats = db.stats()

    # Verify existing totals
    assert stats["photos"] == 24027, f"Expected 24027 photos, found {stats['photos']}"
    assert stats["semantic_indexed"] == 24027, f"Expected 24027 semantic indexed, found {stats['semantic_indexed']}"
    assert stats["face_indexed"] == 24027, f"Expected 24027 face indexed, found {stats['face_indexed']}"
    assert stats["semantic_vectors"] == 24027, f"Expected 24027 semantic vectors, found {stats['semantic_vectors']}"
    assert stats["faces"] == 209159, f"Expected 209159 faces, found {stats['faces']}"
    assert stats["tags"] >= 8, f"Expected 8 tags, found {stats['tags']}"

    db.close()
