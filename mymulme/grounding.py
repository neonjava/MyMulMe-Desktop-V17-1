"""Conservative, local evidence for queries about a selected person.

These scores are ranking evidence, not verified actions or logo recognition.
All boxes use EXIF-oriented image pixel coordinates. Inference goes through the
shared model coordinator so it cannot race another GPU model.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps


def _box(box, width, height):
    if box is None or len(box) != 4:
        raise ValueError("A four-coordinate bounding box is required")
    values = [float(value) for value in box]
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Bounding box coordinates must be finite")
    x1, y1, x2, y2 = values
    x1, x2 = max(0, x1), min(width, x2)
    y1, y2 = max(0, y1), min(height, y2)
    if x2 <= x1 or y2 <= y1:
        raise ValueError("Bounding box is outside the image or has no area")
    return (x1, y1, x2, y2)


def selected_person_region(image_size, face_box, person_boxes=()):
    """Choose a segmentation box only when it unambiguously contains the face.

    Otherwise return a restrained face-and-upper-body crop. The fallback can
    include another person, so callers must expose it as weaker evidence.
    """
    width, height = image_size
    face = _box(face_box, width, height)
    cx, cy = (face[0] + face[2]) / 2, (face[1] + face[3]) / 2
    containing = []
    for candidate in person_boxes:
        try:
            person = _box(candidate, width, height)
        except ValueError:
            continue
        if person[0] <= cx <= person[2] and person[1] <= cy <= person[3]:
            containing.append(person)
    if len(containing) == 1:
        return {"bbox": containing[0], "source": "person_segmentation", "ambiguous": False}
    face_width, face_height = face[2] - face[0], face[3] - face[1]
    fallback = _box((cx - 1.5 * face_width, face[1] - 0.35 * face_height,
                     cx + 1.5 * face_width, face[3] + 3.0 * face_height), width, height)
    return {"bbox": fallback, "source": "face_expansion", "ambiguous": True}


def ground_person_query(path, *, face_id, face_box, query, coordinator,
                        person_boxes=(), expression=None):
    """Return region-bound ranking evidence for one identified face.

    The caller must perform identity matching and authorization first. No
    threshold is applied here because model scores require local calibration.
    """
    if not query or not query.strip():
        raise ValueError("A scene query is required")
    with Image.open(Path(path)) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    region = selected_person_region(image.size, face_box, person_boxes)
    crop = image.crop(region["bbox"])
    with coordinator.jina_context() as model:
        image_vector = np.asarray(model.encode_pil_image(crop), dtype=np.float32)
        text_vector = np.asarray(model.encode_text(query.strip()), dtype=np.float32)
    if image_vector.shape != text_vector.shape or not np.all(np.isfinite(image_vector)) or not np.all(np.isfinite(text_vector)):
        raise RuntimeError("Scene model returned incompatible or non-finite embeddings")
    result = {
        "face_id": int(face_id), "query": query.strip(),
        "bbox": list(region["bbox"]), "coordinate_space": "exif_oriented_original",
        "region_source": region["source"], "ambiguous_region": region["ambiguous"],
        "scene_similarity": float(np.dot(image_vector, text_vector)),
        "evidence_type": "person_region_similarity", "action_verified": False,
        "logo_verified": False, "model": "jina-clip-v2",
    }
    if expression:
        # Expression is measured on the selected face, never on another face
        # elsewhere in the image.
        face_crop = image.crop(_box(face_box, *image.size))
        with coordinator.expression_context() as model:
            probabilities = model.predict(face_crop)
        label = expression.casefold().strip()
        if label in {"smile", "smiling", "laugh", "laughing"}:
            label = "happy"
        result["expression"] = {"label": label,
                                "score": probabilities.get(label),
                                "source": "selected_face_crop"}
    return result
