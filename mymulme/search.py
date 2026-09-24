from __future__ import annotations

import threading
import numpy as np
from .models import l2norm

class SearchEngine:
    """Exact inner-product retrieval with thread-safe, version-validated matrix caching."""
    def __init__(self, db):
        self.db = db
        self._lock = threading.RLock()
        self._sem_ids: list[int] | None = None
        self._sem_matrix: np.ndarray | None = None
        self._sem_version: int = -1
        self._face_photo_ids: list[int] | None = None
        self._face_matrix: np.ndarray | None = None
        self._face_version: int = -1
        self._face_evidence = []

    def invalidate_cache(self):
        """Explicitly invalidate in-memory matrix caches."""
        with self._lock:
            self._sem_ids = None
            self._sem_matrix = None
            self._sem_version = -1
            self._face_photo_ids = None
            self._face_matrix = None
            self._face_version = -1

    @staticmethod
    def _faiss_or_numpy(X, q, ids, k):
        X = np.asarray(X, dtype=np.float32)
        q = np.asarray(q, dtype=np.float32).reshape(1, -1)
        try:
            import faiss
            index = faiss.IndexFlatIP(X.shape[1])
            index.add(X)
            D, I = index.search(q, min(k, len(ids)))
            return [(int(ids[j]), float(score)) for score, j in zip(D[0], I[0]) if j >= 0]
        except Exception:
            scores = X @ q.reshape(-1)
            order = np.argsort(-scores)[:k]
            return [(int(ids[i]), float(scores[i])) for i in order]

    def _get_semantic_matrix(self):
        with self._lock:
            db_ver = getattr(self.db, "semantic_version", None)
            if (
                self._sem_matrix is not None
                and self._sem_ids is not None
                and (db_ver is None or self._sem_version == db_ver)
            ):
                return self._sem_ids, self._sem_matrix

            rows = self.db.semantic_rows()
            if not rows:
                self._sem_ids = []
                self._sem_matrix = None
                self._sem_version = db_ver if db_ver is not None else 0
                return [], None

            ids = []
            vecs = []
            for r in rows:
                ids.append(r['id'])
                vecs.append(np.frombuffer(r['semantic'], dtype=np.float32, count=r['semantic_dim']))
            X = np.vstack(vecs).astype(np.float32)
            self._sem_ids = ids
            self._sem_matrix = X
            self._sem_version = db_ver if db_ver is not None else 0
            return ids, X

    def _get_face_matrix(self):
        with self._lock:
            db_ver = getattr(self.db, "face_version", None)
            if (
                self._face_matrix is not None
                and self._face_photo_ids is not None
                and (db_ver is None or self._face_version == db_ver)
            ):
                return self._face_photo_ids, self._face_matrix

            rows = self.db.face_rows()
            self._face_evidence = [dict(row) for row in rows]
            if not rows:
                self._face_photo_ids = []
                self._face_matrix = None
                self._face_version = db_ver if db_ver is not None else 0
                return [], None

            photo_ids = []
            vecs = []
            for r in rows:
                photo_ids.append(int(r['photo_id']))
                vecs.append(np.frombuffer(r['embedding'], dtype=np.float32, count=r['dim']))
            X = np.vstack(vecs).astype(np.float32)
            self._face_photo_ids = photo_ids
            self._face_matrix = X
            self._face_version = db_ver if db_ver is not None else 0
            return photo_ids, X

    def people_search(self, references, *, minimum=0.55, high=0.65, page=1, page_size=60, query_vec=None, semantic_min=None, decisions=None, photo_filter=None, expression=None, expression_min=0.60):
        """Exact cosine threshold retrieval; one distinct detection per selected person.

        references is a sequence of nonempty sequences of confirmed reference vectors.
        Thresholds are operating parameters, not calibrated identity probabilities.
        """
        if not references or len(references) > 8:
            raise ValueError("Select between one and eight people")
        if not -1 <= minimum <= high <= 1 or page < 1 or not 1 <= page_size <= 200:
            raise ValueError("Invalid thresholds or pagination")
        with self._lock:
            photo_ids, matrix = self._get_face_matrix()
            evidence = self._face_evidence[:]
        if matrix is None:
            return {"results": [], "total": 0, "page": page, "page_size": page_size, "pages": 0}
        norms = np.linalg.norm(matrix, axis=1)
        valid = np.isfinite(matrix).all(axis=1) & (norms > 0)
        normalized = matrix / np.where(norms > 0, norms, 1)[:, None]
        score_columns = []
        for person in references:
            if not person:
                raise ValueError("Each person requires a reference")
            vectors = np.asarray(person, dtype=np.float32)
            if vectors.ndim != 2 or vectors.shape[1] != matrix.shape[1]:
                raise ValueError("Reference embedding dimensions do not match the index")
            lengths = np.linalg.norm(vectors, axis=1)
            if not np.isfinite(vectors).all() or (lengths <= 0).any():
                raise ValueError("Reference embeddings must be finite and nonzero")
            score_columns.append(np.max(normalized @ (vectors / lengths[:, None]).T, axis=1))
        scores = np.stack(score_columns, axis=1)
        measured_scores = scores.copy()
        if decisions:
            for idx, row in enumerate(evidence):
                for person, choices in enumerate(decisions):
                    if row["id"] in choices:
                        scores[idx, person] = 1.0 if choices[row["id"]] else -np.inf
        expression_scores = {}
        expression_missing = 0
        if expression:
            import json
            label = expression.casefold().strip()
            if label in {"smile", "smiling", "laugh", "laughing"}:
                label = "happy"
            if label not in {"happy", "neutral", "sad", "angry", "surprise", "fear", "disgust"}:
                raise ValueError("Unsupported facial expression")
            if not 0 <= expression_min <= 1:
                raise ValueError("Invalid expression threshold")
            for idx, row in enumerate(evidence):
                if not valid[idx] or not (scores[idx] >= minimum).any():
                    continue
                try:
                    probabilities = json.loads(row.get("attributes") or "{}").get("expressions")
                except (TypeError, ValueError):
                    probabilities = None
                if not isinstance(probabilities, dict):
                    expression_missing += 1
                    scores[idx, :] = -np.inf
                    continue
                value = probabilities.get(label)
                if not isinstance(value, (int, float)) or not np.isfinite(value):
                    expression_missing += 1
                    scores[idx, :] = -np.inf
                    continue
                expression_scores[idx] = float(value)
                if value < expression_min:
                    scores[idx, :] = -np.inf
        by_photo = {}
        for idx in np.flatnonzero(valid & (scores >= minimum).any(axis=1)):
            by_photo.setdefault(photo_ids[idx], []).append(int(idx))

        def assignment(indices, threshold):
            # Augmenting-path bipartite matching avoids greedy reuse of a face.
            options = [[i for i in indices if scores[i, p] >= threshold] for p in range(len(references))]
            owners = {}
            def place(person, seen):
                for idx in sorted(options[person], key=lambda i: (-scores[i, person], i)):
                    if idx in seen:
                        continue
                    seen.add(idx)
                    if idx not in owners or place(owners[idx], seen):
                        owners[idx] = person
                        return True
                return False
            if not all(place(p, set()) for p in sorted(range(len(references)), key=lambda p: len(options[p]))):
                return None
            return sorted(((p, i) for i, p in owners.items()))

        import json
        results = []
        for pid, indices in by_photo.items():
            selected = assignment(indices, high)
            tier = "high_confidence" if selected is not None else "possible"
            if selected is None:
                selected = assignment(indices, minimum)
            if selected is None:
                continue
            faces = []
            for person, idx in selected:
                row = evidence[idx]
                try:
                    bbox = json.loads(row.get("bbox") or "[]")
                except (TypeError, ValueError):
                    bbox = []
                faces.append({"person_index": person, "face_id": row["id"], "bbox": bbox,
                              "score": float(np.clip(measured_scores[idx, person], -1, 1)),
                              **({"expression_score": expression_scores[idx]} if expression else {}),
                              "confirmed": bool(decisions and decisions[person].get(row["id"], False))})
            if all(f["confirmed"] for f in faces):
                tier = "confirmed"
            results.append({"id": pid, "score": min(f["score"] for f in faces),
                            "tier": tier, "matched_faces": faces})
        if query_vec is not None:
            semantic_ids, semantic_matrix = self._get_semantic_matrix()
            semantic_scores = {} if semantic_matrix is None else dict(zip(semantic_ids, (semantic_matrix @ l2norm(query_vec)).tolist()))
            for result in results:
                result["semantic_score"] = semantic_scores.get(result["id"], -1.0)
            if semantic_min is not None:
                results = [result for result in results if result["semantic_score"] >= semantic_min]
        tier_order = {"confirmed": 0, "high_confidence": 1, "possible": 2}
        if photo_filter is not None:
            allowed = set(photo_filter([r["id"] for r in results]))
            results = [r for r in results if r["id"] in allowed]
        results.sort(key=lambda r: (tier_order[r["tier"]], -r.get("semantic_score", r["score"]), -r["score"], r["id"]))
        total = len(results)
        start = (page - 1) * page_size
        return {"results": results[start:start + page_size], "total": total, "page": page,
                "expression_missing_faces": expression_missing,
                "page_size": page_size, "pages": (total + page_size - 1) // page_size}

    def semantic_search(self, query_vec, k=50):
        ids, X = self._get_semantic_matrix()
        if X is None or len(ids) == 0:
            return []
        return self._faiss_or_numpy(X, l2norm(query_vec), ids, k)

    def face_search(self, face_vec, k=100):
        photo_ids, X = self._get_face_matrix()
        if X is None or len(photo_ids) == 0:
            return []
        q = l2norm(face_vec).reshape(-1)
        scores = X @ q
        # Retrieve more faces than photos because many faces can map to one photo.
        raw_k = min(len(photo_ids), max(k * 10, k))
        top_indices = np.argsort(-scores)[:raw_k]
        best = {}
        for idx in top_indices:
            pid = photo_ids[idx]
            sc = float(scores[idx])
            if pid not in best or sc > best[pid]:
                best[pid] = sc
        return sorted(best.items(), key=lambda x: x[1], reverse=True)[:k]


    def _compute_visibility(self, face_data: dict, photo_width: int, photo_height: int) -> float:
        import json
        try:
            bbox = json.loads(face_data.get("bbox", "[]"))
            det_score = float(face_data.get("det_score", 0.0))
            if len(bbox) != 4 or photo_width <= 0 or photo_height <= 0:
                return det_score * 0.5
            
            x1, y1, x2, y2 = bbox
            area = max(0, (x2 - x1)) * max(0, (y2 - y1))
            rel_area = min(1.0, area / (photo_width * photo_height))
            
            cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
            icx, icy = photo_width / 2, photo_height / 2
            dist = ((cx - icx)**2 + (cy - icy)**2)**0.5
            max_dist = ((photo_width/2)**2 + (photo_height/2)**2)**0.5
            centering = 1.0 - (dist / max_dist) if max_dist > 0 else 0.0
            
            attrs_str = face_data.get("attributes")
            attrs = json.loads(attrs_str) if attrs_str else {}
            sharpness = float(attrs.get("sharpness", 0.5))
            pose_score = float(attrs.get("pose_score", 0.5))
            
            return (0.3 * det_score) + (0.3 * min(1.0, rel_area * 5)) + (0.15 * centering) + (0.15 * sharpness) + (0.1 * pose_score)
        except Exception:
            return 0.0

    def multi_search(
        self,
        face_vec: np.ndarray = None,
        query_vec: np.ndarray = None,
        expression: str = None,
        color_target: str = None,
        k: int = 50,
        weights: dict = None
    ):
        w_sem = weights.get("semantic", 0.85) if weights else 0.85
        w_face = weights.get("face", 0.15) if weights else 0.15
        w_expr = weights.get("expression", 0.2) if weights else 0.2
        w_color = weights.get("color", 0.2) if weights else 0.2

        out = []
        
        sem_map = {}
        if query_vec is not None:
            ids, X_sem = self._get_semantic_matrix()
            if X_sem is not None and len(ids) > 0:
                q_sem = l2norm(query_vec).reshape(-1)
                sem_scores = X_sem @ q_sem
                sem_map = dict(zip(ids, sem_scores.tolist()))

        if face_vec is not None:
            # When query_vec is also provided, search a wide pool of candidates of that person
            cand_k = max(k * 20, 2000) if query_vec is not None else max(k * 5, 300)
            face_matches = self.face_search(face_vec, k=cand_k)
            matched_candidates = [(pid, fs) for pid, fs in face_matches if fs >= 0.42]
            if len(matched_candidates) < 10:
                matched_candidates = [(pid, fs) for pid, fs in face_matches[:100] if fs >= 0.35]
            
            for pid, identity_score in matched_candidates:
                row = self.db.photo(pid)
                if not row: continue
                
                faces = self.db.faces_for(pid)
                import json
                best_face = None
                best_face_sim = -1
                for f in faces:
                    emb = np.frombuffer(f["embedding"], dtype=np.float32, count=f["dim"])
                    sim = float(emb @ face_vec)
                    if sim > best_face_sim:
                        best_face_sim = sim
                        best_face = dict(f)
                        best_face.pop("embedding", None)
                
                if not best_face: continue
                
                width, height = row["width"] or 1, row["height"] or 1
                visibility_score = self._compute_visibility(best_face, width, height)
                
                expr_score = 0.0
                if expression:
                    attrs_str = best_face.get("attributes")
                    attrs = json.loads(attrs_str) if attrs_str else {}
                    expr_probs = attrs.get("expressions", {})
                    # normalize expression to handle smile/smiling -> happy
                    target_expr = expression.lower()
                    if target_expr in ("smile", "smiling"):
                        target_expr = "happy"
                    expr_score = float(expr_probs.get(target_expr, 0.0))
                
                color_score = 0.0
                if color_target:
                    from .image_utils import compute_color_score
                    path = row["path"]
                    bbox = json.loads(best_face.get("bbox", "[]"))
                    color_score = compute_color_score(
                        image_path=path, 
                        target_color=color_target, 
                        bbox=bbox, 
                        photo_id=pid,
                        orig_width=width,
                        orig_height=height
                    )
                
                ss = float(sem_map.get(pid, 0.0)) if query_vec is not None else 0.0
                norm_fs = max(0.0, float(identity_score))
                
                if query_vec is not None:
                    # Hybrid search: Scale semantic similarity (~0.05..0.23) to 0.0..1.0
                    norm_sem = max(0.0, min(1.0, (ss - 0.05) / 0.18))
                    norm_face_conf = max(0.0, min(1.0, (norm_fs - 0.40) / 0.50))
                    total_w = (w_sem + w_face) or 1.0
                    final_score = (w_sem / total_w) * norm_sem + (w_face / total_w) * norm_face_conf
                    if expr_score:
                        final_score += w_expr * expr_score
                    if color_score:
                        final_score += w_color * color_score
                else:
                    final_score = norm_fs + (w_expr * expr_score) + (w_color * color_score) + (0.05 * visibility_score)
                
                out.append({
                    "photo_id": pid,
                    "final_score": final_score,
                    "identity_score": identity_score,
                    "visibility_score": visibility_score,
                    "semantic_score": ss,
                    "expression_score": expr_score,
                    "color_score": color_score,
                    "matched_face": best_face
                })
        else:
            if query_vec is not None:
                for pid, ss in sem_map.items():
                    norm_sem = max(0.0, min(1.0, (ss - 0.05) / 0.18))
                    if ss > 0.10:
                        out.append({
                            "photo_id": pid,
                            "final_score": norm_sem,
                            "semantic_score": ss
                        })
                        
        out.sort(key=lambda x: x["final_score"], reverse=True)
        return out[:k]
    def hybrid(self, query_vec, face_vec, k=50, beta=10.0, face_candidates=50):
        # Route old hybrid calls through the new scorer
        # The new multi_search can emulate the behavior
        w_sem = 1.0 / (1.0 + beta)
        w_face = beta / (1.0 + beta)
        res = self.multi_search(
            face_vec=face_vec,
            query_vec=query_vec,
            k=k,
            weights={"semantic": w_sem, "face": w_face, "expression": 0.0, "color": 0.0}
        )
        return [(r["photo_id"], r["final_score"], r["semantic_score"], r["identity_score"]) for r in res]


def deduplicate_results(results, db_instance=None):
    if not db_instance:
        
        db_instance = get_db()
        
    seen_groups = set()
    final_results = []
    suppressed = 0
    
    for r in results:
        # handle dicts or tuples depending on search endpoint output
        pid = None
        if isinstance(r, dict):
            pid = r.get("photo_id") or r.get("id")
        elif isinstance(r, (list, tuple)):
            pid = r[0]
            
        if pid is None:
            continue
            
        row = db_instance.photo(pid)
        if not row:
            continue
            
        group_id = dict(row).get("duplicate_group_id")
        if not group_id:
            group_id = f"group_{pid}"
            
        if group_id in seen_groups:
            suppressed += 1
            continue
            
        seen_groups.add(group_id)
        if isinstance(r, dict):
            r["duplicate_group_id"] = group_id
        final_results.append(r)
        
    return final_results, suppressed
