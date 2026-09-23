"""Read-only, reproducible face search audit from real indexed photos.

Create a contact sheet and JSON manifest for manual ground truth. The scoring
command reports only annotated-set precision/recall, never a library-wide claim.
"""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps


def connection(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def ranked_faces(db, face_id):
    reference = db.execute("SELECT embedding,dim FROM faces WHERE id=?", (face_id,)).fetchone()
    if reference is None:
        raise ValueError("Reference face does not exist")
    query = np.frombuffer(reference["embedding"], np.float32, reference["dim"])
    query = query / np.linalg.norm(query)
    best = {}
    for row in db.execute("""SELECT f.id,f.photo_id,f.bbox,f.embedding,f.dim,p.path
                             FROM faces f JOIN photos p ON p.id=f.photo_id"""):
        if row["dim"] != len(query):
            continue
        vector = np.frombuffer(row["embedding"], np.float32, row["dim"])
        norm = np.linalg.norm(vector)
        if norm <= 0 or not np.isfinite(norm):
            continue
        score = float((vector @ query) / norm)
        previous = best.get(row["photo_id"])
        if previous is None or score > previous["score"]:
            best[row["photo_id"]] = {"face_id": row["id"], "photo_id": row["photo_id"],
                "bbox": json.loads(row["bbox"] or "[]"), "path": row["path"], "score": score}
    return sorted(best.values(), key=lambda item: -item["score"])


def sample_bins(items, per_bin):
    bins = [(0.80, 1.01), (0.65, 0.80), (0.55, 0.65), (0.42, 0.55), (0.30, 0.42)]
    result = []
    for low, high in bins:
        candidates = [item for item in items if low <= item["score"] < high]
        if not candidates:
            continue
        steps = np.linspace(0, len(candidates) - 1, min(per_bin, len(candidates))).astype(int)
        result.extend(candidates[index] for index in steps)
    return result


def draw_sheet(items, path):
    columns, tile_w, tile_h = 6, 160, 185
    sheet = Image.new("RGB", (columns * tile_w, math.ceil(len(items) / columns) * tile_h), "white")
    draw = ImageDraw.Draw(sheet)
    for position, item in enumerate(items):
        x, y = (position % columns) * tile_w, (position // columns) * tile_h
        try:
            with Image.open(item["path"]) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
                box = item["bbox"]
                cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
                size = max(box[2] - box[0], box[3] - box[1]) * 1.8
                crop = image.crop((int(cx-size), int(cy-size), int(cx+size), int(cy+size)))
                crop.thumbnail((tile_w, tile_h - 34))
                sheet.paste(crop, (x + (tile_w-crop.width)//2, y))
        except (OSError, ValueError, IndexError):
            draw.text((x+5, y+5), "Unavailable", fill="red")
        draw.text((x+5, y+tile_h-31), f"{position:02d} face={item['face_id']}", fill="black")
        draw.text((x+5, y+tile_h-16), f"score={item['score']:.3f}", fill="black")
    sheet.save(path)


def measures(labels, threshold):
    predicted = [row for row in labels if row["score"] >= threshold]
    positives = [row for row in labels if row["same_person"]]
    true = sum(row["same_person"] for row in predicted)
    return {"threshold": threshold, "labeled": len(labels), "positive": len(positives),
            "precision": true / len(predicted) if predicted else None,
            "recall_on_annotated_set": true / len(positives) if positives else None,
            "false_positives": len(predicted)-true, "false_negatives": len(positives)-true}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="data/mymulme.db")
    parser.add_argument("--face-id", type=int)
    parser.add_argument("--sheet", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--per-bin", type=int, default=12)
    args = parser.parse_args()
    if args.labels:
        rows = json.loads(args.labels.read_text())
        for threshold in (0.42, 0.55, 0.65, 0.75):
            print(json.dumps(measures(rows, threshold)))
        return
    if not args.face_id or not args.sheet or not args.manifest:
        parser.error("sheet generation requires --face-id, --sheet, and --manifest")
    with connection(args.db) as db:
        items = sample_bins(ranked_faces(db, args.face_id), args.per_bin)
    draw_sheet(items, args.sheet)
    args.manifest.write_text(json.dumps(items, indent=2))
    print(f"Sampled {len(items)} real-photo candidate faces into {args.sheet}")


if __name__ == "__main__":
    main()
