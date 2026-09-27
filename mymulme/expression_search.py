"""Face-bound expression evidence for hybrid person search."""
from __future__ import annotations

import json
import math
import re

import numpy as np
from PIL import Image, ImageOps

from .config import EXPRESSION_MODEL_ID, EXPRESSION_MODEL_REVISION


EXPRESSION_WORDS = {
    "laugh": "laughing", "laughs": "laughing", "laughed": "laughing",
    "laughing": "laughing", "laughter": "laughing",
    "smile": "smiling", "smiles": "smiling", "smiled": "smiling", "smiling": "smiling",
}


def parse_expression_query(query: str) -> tuple[str | None, str]:
    """Take an explicit expression request out of a scene prompt."""
    words = re.findall(r"\b[\w']+\b", query.casefold())
    matches = [EXPRESSION_WORDS[word] for word in words if word in EXPRESSION_WORDS]
    if not matches:
        return None, query.strip()
    if len(set(matches)) != 1:
        return None, query.strip()
    expression = matches[0]
    remainder = re.sub(r"\b(?:laugh|laughs|laughed|laughing|laughter|smile|smiles|smiled|smiling)\b", " ", query, flags=re.I)
    remainder = re.sub(r"\s+", " ", remainder).strip(" ,.;")
    if remainder.casefold() in {"a person", "person", "the person", "someone", "a photo of", "photo of"}:
        remainder = ""
    return expression, remainder


def _face_crop(photo_path, box):
    try:
        with Image.open(photo_path) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
        x1, y1, x2, y2 = [float(value) for value in box]
        if not all(math.isfinite(value) for value in (x1, y1, x2, y2)):
            return None
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(image.width, x2), min(image.height, y2)
        if x2 - x1 < 16 or y2 - y1 < 16:
            return None
        return image.crop((x1, y1, x2, y2))
    except (OSError, ValueError, TypeError):
        return None


def filter_expression_candidates(candidates, db, coordinator, expression: str):
    """Keep only candidates with evidence on the identity-matched face.

    The emotion classifier distinguishes happy from other emotions. For laughter,
    mouth landmarks additionally distinguish an open-mouth laugh from a
    closed-mouth smile. Scores are ranking evidence, not proof.
    """
    if expression not in {"laughing", "smiling"}:
        raise ValueError("Unsupported expression")
    strong = []
    with coordinator.expression_context() as model:
        for candidate in candidates:
            face = candidate.get("matched_face") or {}
            photo = db.photo(candidate["photo_id"])
            if not photo or not face.get("id"):
                continue
            try:
                box = json.loads(face.get("bbox") or "[]")
            except (TypeError, ValueError):
                continue
            crop = _face_crop(photo["path"], box)
            if crop is None:
                continue
            try:
                attrs = json.loads(face.get("attributes") or "{}")
            except (TypeError, ValueError):
                attrs = {}
            probabilities = attrs.get("expressions") if (
                attrs.get("expression_model") == EXPRESSION_MODEL_ID
                and attrs.get("expression_version") == EXPRESSION_MODEL_REVISION
            ) else None
            if not probabilities:
                probabilities = model.predict(crop)
                attrs.update(expressions=probabilities, expression_model=EXPRESSION_MODEL_ID,
                             expression_version=EXPRESSION_MODEL_REVISION)
                with db._lock:
                    db.conn.execute("UPDATE faces SET attributes=? WHERE id=?", (json.dumps(attrs), face["id"]))
            happy = float(probabilities.get("happy", 0))
            other = max((float(value) for key, value in probabilities.items() if key != "happy"), default=0)
            if not math.isfinite(happy) or happy < 0.72 or happy <= other:
                continue
            candidate["expression_score"] = happy
            strong.append(candidate)

    if expression == "smiling":
        for candidate in strong:
            candidate["expression_label"] = "likely smiling"
        return sorted(strong, key=lambda item: -item["expression_score"])
    if not strong:
        return sorted(strong, key=lambda item: -item["expression_score"])

    selected = []
    with coordinator.face_context() as model:
        landmark_model = model.app.models.get("landmark_3d_68")
        if landmark_model is None:
            raise RuntimeError("The local face landmark model is unavailable")
        from insightface.app.common import Face
        for candidate in strong:
            try:
                with Image.open(db.photo(candidate["photo_id"])["path"]) as source:
                    image = ImageOps.exif_transpose(source).convert("RGB")
                box = json.loads(candidate["matched_face"]["bbox"])
            except (OSError, ValueError, TypeError):
                continue
            face = Face(bbox=np.asarray(box, dtype=np.float32))
            points = np.asarray(landmark_model.get(np.asarray(image)[:, :, ::-1].copy(), face))
            if points.shape != (68, 3) or not np.isfinite(points).all():
                continue
            mouth_width = float(np.linalg.norm(points[54, :2] - points[48, :2]))
            mouth_open = float(np.linalg.norm(points[62, :2] - points[66, :2]))
            ratio = mouth_open / mouth_width if mouth_width >= 4 else 0.0
            pose = getattr(face, "pose", None)
            if pose is not None and abs(float(pose[1])) > 35:
                continue
            if ratio < 0.16:
                continue
            candidate["mouth_open_ratio"] = ratio
            candidate["expression_label"] = "likely laughing"
            candidate["final_score"] += 0.2 * candidate["expression_score"] + min(ratio, .5)
            selected.append(candidate)
    return sorted(selected, key=lambda item: -item["final_score"])
