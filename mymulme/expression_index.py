"""Index facial expressions on the exact detected face crop.

An unavailable original may use its cached thumbnail, with the stored face box
scaled into thumbnail coordinates. Missing media is never marked as indexed.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image, ImageOps

from .config import EXPRESSION_MODEL_ID, EXPRESSION_MODEL_REVISION, THUMB_DIR
from .storage import resolve_photo_path


def index_face_expression(db, face_id: int, coordinator) -> str:
    with db._lock:
        face = db.conn.execute("SELECT photo_id,bbox,attributes FROM faces WHERE id=?", (face_id,)).fetchone()
        if face is None:
            return "missing_face"
        photo = db.photo(face["photo_id"])
        if photo is None:
            return "missing_photo"
        attributes = json.loads(face["attributes"] or "{}")
        if (attributes.get("expression_model") == EXPRESSION_MODEL_ID
                and attributes.get("expression_version") == EXPRESSION_MODEL_REVISION
                and isinstance(attributes.get("expressions"), dict)):
            return "already_indexed"
        bbox = json.loads(face["bbox"] or "[]")
        source = resolve_photo_path(photo["path"])
        if not source.is_file():
            source = Path(THUMB_DIR) / f'{face["photo_id"]}.jpg'
        if not source.is_file():
            return "missing_media"
    with Image.open(source) as raw:
        image = ImageOps.exif_transpose(raw).convert("RGB")
    if len(bbox) != 4:
        return "invalid_box"
    if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in bbox):
        return "invalid_box"
    width, height = image.size
    base_width, base_height = int(photo["width"] or 0), int(photo["height"] or 0)
    if source.name == f'{face["photo_id"]}.jpg' and source.parent == Path(THUMB_DIR):
        if base_width <= 0 or base_height <= 0:
            return "invalid_dimensions"
        sx, sy = width / base_width, height / base_height
    else:
        sx = sy = 1.0
    x1, y1, x2, y2 = [float(value) for value in bbox]
    box = (max(0, int(x1 * sx)), max(0, int(y1 * sy)),
           min(width, int(x2 * sx)), min(height, int(y2 * sy)))
    if box[2] - box[0] < 12 or box[3] - box[1] < 12:
        return "small_face"
    probabilities = coordinator.detect_expressions(image.crop(box))
    if not probabilities or not isinstance(probabilities, dict):
        return "model_empty"
    attributes["expressions"] = probabilities
    attributes["expression_model"] = EXPRESSION_MODEL_ID
    attributes["expression_version"] = EXPRESSION_MODEL_REVISION
    with db._lock:
        current = db.conn.execute("SELECT photo_id,bbox FROM faces WHERE id=?", (face_id,)).fetchone()
        if current is None or current["photo_id"] != face["photo_id"] or current["bbox"] != face["bbox"]:
            return "stale_face"
        db.conn.execute("UPDATE faces SET attributes=? WHERE id=?", (json.dumps(attributes), face_id))
        db._bump_version("face")
        db.conn.commit()
    return "indexed"
