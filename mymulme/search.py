from __future__ import annotations
import numpy as np
from .models import l2norm

class SearchEngine:
    """Exact inner-product retrieval. Uses FAISS IndexFlatIP when available."""
    def __init__(self, db):
        self.db = db

    @staticmethod
    def _faiss_or_numpy(X, q, ids, k):
        X=np.asarray(X,dtype=np.float32)
        q=np.asarray(q,dtype=np.float32).reshape(1,-1)
        try:
            import faiss
            index=faiss.IndexFlatIP(X.shape[1])
            index.add(X)
            D,I=index.search(q,min(k,len(ids)))
            return [(int(ids[j]),float(score)) for score,j in zip(D[0],I[0]) if j>=0]
        except Exception:
            scores=X @ q.reshape(-1)
            order=np.argsort(-scores)[:k]
            return [(int(ids[i]),float(scores[i])) for i in order]

    def semantic_search(self, query_vec, k=50):
        rows=self.db.semantic_rows()
        if not rows: return []
        ids=[]; vecs=[]
        for r in rows:
            ids.append(r['id'])
            vecs.append(np.frombuffer(r['semantic'],dtype=np.float32,count=r['semantic_dim']))
        X=np.vstack(vecs).astype(np.float32)
        return self._faiss_or_numpy(X,l2norm(query_vec),ids,k)

    def face_search(self, face_vec, k=100):
        rows=self.db.face_rows()
        if not rows: return []
        face_ids=[]; photo_ids=[]; vecs=[]
        for r in rows:
            face_ids.append(r['id']); photo_ids.append(int(r['photo_id']))
            vecs.append(np.frombuffer(r['embedding'],dtype=np.float32,count=r['dim']))
        X=np.vstack(vecs).astype(np.float32)
        # Retrieve more faces than photos because many faces can map to one photo.
        raw=self._faiss_or_numpy(X,l2norm(face_vec),list(range(len(rows))),min(len(rows),max(k*10,k)))
        best={}
        for row_index,score in raw:
            pid=photo_ids[row_index]
            if pid not in best or score>best[pid]: best[pid]=score
        return sorted(best.items(),key=lambda x:x[1],reverse=True)[:k]

    def hybrid(self, query_vec, face_vec, k=50, beta=10.0, face_candidates=50):
        sem=dict(self.semantic_search(query_vec,k=max(k,face_candidates*4)))
        face=self.face_search(face_vec,k=face_candidates)
        out=[]
        for pid,fs in face:
            ss=sem.get(pid,-1.0)
            out.append((pid,float(ss+beta*fs),ss,fs))
        out.sort(key=lambda x:x[1],reverse=True)
        return out[:k]
