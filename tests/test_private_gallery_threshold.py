"""Older low-scoring gallery rows must not remain visible after tightening policy."""
from mymulme.config import PRIVATE_GALLERY_THRESHOLD
from mymulme.db import DB


def test_existing_weak_matches_are_not_delivered(tmp_path):
    db = DB(tmp_path / "gallery.db")
    try:
        user = db.create_user("viewer", "long-safe-password", role="user")
        weak = db.add_photo(str(tmp_path / "weak.jpg"), mtime=1, mtime_ns=1, file_size=1)
        strong = db.add_photo(str(tmp_path / "strong.jpg"), mtime=1, mtime_ns=1, file_size=1)
        db.replace_user_matches(user["id"], [(weak, PRIVATE_GALLERY_THRESHOLD - .01),
                                              (strong, PRIVATE_GALLERY_THRESHOLD + .01)])
        assert db.portal_photo_ids(user["id"]) == [strong]
        assert db.portal_photo_count(user["id"]) == 1
        assert not db.portal_has_photo(user["id"], weak)
        assert db.portal_has_photo(user["id"], strong)
    finally:
        db.close()
