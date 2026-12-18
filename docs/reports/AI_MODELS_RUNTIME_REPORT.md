# AI Models and Runtime Report

Generated: 2026-09-18

## Model inventory

### Jina CLIP v2

| Property | Value |
|---|---|
| Model | `jinaai/jina-clip-v2` |
| Purpose | Shared text/image embeddings for semantic search |
| Stored vector size | 1,024 float32 values per photo |
| Indexed vectors | 24,027 |
| Weights revision | `e10d47f5691d0454a0fb5d13f46f2199b74cb436` |
| Remote-code revision | `39e6a55ae971b59bea6e44675d237c99762e7ee2` |
| Framework | PyTorch + Transformers + trusted pinned remote code |
| Device policy | CUDA FP16 when GPU has at least 6 GiB VRAM; CPU FP32 fallback |
| Current observed execution | Real text encoding succeeded; server GPU allocation about 1,866 MiB |
| Verification | Produced a finite `(1024,)` query vector and live semantic results |

Jina creates a common vector space for text and images. Indexing encodes each photo with `encode_image`; searching encodes the text with `encode_text`. Both outputs are L2-normalized, making inner product equivalent to cosine similarity.

The running environment uses Transformers 5.14.1. The pinned Jina code expects the older `clip_loss` symbol, so the application supplies a compatibility alias to `image_text_contrastive_loss`. This was exercised successfully but remains an upstream-version compatibility point.

### InsightFace buffalo_l

| Property | Value |
|---|---|
| Model pack | `buffalo_l` |
| Purpose | Face detection, landmarks/attributes, and recognition embeddings |
| Stored vector size | 512 float32 values per detected face |
| Indexed embeddings | 209,159 |
| Face-indexed photos | 24,027 |
| Photos with no detected face | 1,528 |
| Framework | InsightFace 0.7.3 + ONNX Runtime |
| Current provider | `CPUExecutionProvider` |
| CUDA provider available | No |
| Verification | Detected one face in the astronaut test image; upload search self-match score 1.0 |

The cached buffalo_l ONNX files include detection (`det_10g`), recognition (`w600k_r50`), 2D/3D landmark, and gender/age components. The application stores recognition embeddings and bounding boxes. It does not use inferred age/gender as a user-facing identity system.

### FAISS / NumPy retrieval

FAISS is a vector search library rather than a learned AI model. The application uses exact `IndexFlatIP` search for semantic vectors where available. Face search currently computes an exact NumPy matrix product over cached embeddings and collapses multiple faces to the best score for each photo. These methods are exact for the loaded candidate matrices, not approximate nearest-neighbor indexes.

## Coordinator and memory behavior

`ModelCoordinator` serializes model use with a reentrant lock. When switching from Jina to InsightFace, it unloads the conflicting model and invokes garbage collection. Search and indexing share this coordinator.

Observed hardware/runtime:

| Item | Value |
|---|---|
| GPU | NVIDIA GeForce RTX 4060 Laptop GPU |
| Total GPU memory | 8,188 MiB reported by `nvidia-smi` |
| Driver | 595.80 |
| PyTorch | 2.13.0+cu130 |
| PyTorch CUDA | 13.0 |
| Server GPU allocation | 1,866 MiB at snapshot |
| GPU utilization | 0% while idle |
| ONNX Runtime | 1.26.0 |
| ONNX providers | Azure, CPU |

`nvidia-smi` reports allocation, not the number of CUDA cores used. CUDA cores are scheduled dynamically and the project does not record per-core usage. GPU utilization and memory are the useful runtime measurements.

## Model caches

| Cache | Observed size | Notes |
|---|---:|---|
| External MyMulMe cache | 4.1 GB | Contains Jina/Hugging Face and InsightFace artifacts. |
| Local Hugging Face cache | 47 GB | Shared cache; contains unrelated models too. |
| Local InsightFace cache | 601 MB | Contains buffalo_l ONNX files. |

The cache resolver checks an explicit environment override, external storage, and local cache locations. Because configuration is resolved at process start, mounting a drive later does not change the selected model cache until restart; photo file availability itself is checked dynamically.

## Live inference evidence

- Jina semantic query `presentation` returned real indexed photo IDs through the running API.
- Uploaded astronaut reference face returned the source photo with similarity 1.0.
- Library-reference hybrid search returned ranked astronaut results.
- Uploaded-reference hybrid search returned ranked results using `semantic + beta × face`.
- Model smoke paths worked without regenerating the production indexes.

## AI quality and risk observations

- Semantic similarity scores are relative ranking signals, not probabilities.
- Face similarity scores are not proof of identity. Threshold selection depends on image quality and risk tolerance.
- Group photos produce many embeddings; 209,159 faces across 24,027 photos average about 8.7 stored faces per photo.
- Blur, occlusion, lighting, pose, age changes, and small faces can affect results.
- No labeled evaluation set exists, so accuracy and false-positive rates are unknown.
- Face embeddings are biometric-derived data and should be treated as sensitive.

