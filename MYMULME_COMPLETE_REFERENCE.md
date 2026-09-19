# MyMulMe Desktop & Web V17.1 — Complete Reference

Last verified: 2026-09-18, Asia/Kolkata

## 1. What this project is

MyMulMe is a private, local-first photo library and AI search application. It lets a user browse a large photo collection and find photographs using:

- natural-language descriptions, such as “people giving a presentation”;
- a reference face selected from the library;
- an uploaded reference-face image;
- a hybrid combination of text and face identity;
- filenames, folders, tags, and personal notes.

The project has two user interfaces over the same database:

1. A native PyQt6 desktop application.
2. A local FastAPI web application with a responsive, light macOS-inspired interface.

All photos, metadata, semantic vectors, and face embeddings remain on the local computer. The web server listens on `127.0.0.1` by default and is not exposed to the network.

## 2. Current verified state

| Item | Verified value |
|---|---:|
| Application version | 17.1.0 |
| Photos registered | 24,027 |
| Semantic-indexed photos | 24,027 — 100% |
| Face-indexed photos | 24,027 — 100% |
| Semantic vectors | 24,027 |
| Semantic vector dimension | 1,024 |
| Detected face embeddings | 209,159 |
| Face vector dimension | 512 |
| Photos with one or more detected faces | 22,499 |
| Photos with no detected face | 1,528 |
| Tags | 8 |
| Photo-tag relationships | 105 |
| Photos with notes | 1 |
| Indexed folder records | 3 |
| Database integrity | `ok` |
| Automated tests | 46 passed, 0 failed |

The external photo disk is mounted at:

```text
/run/media/neonjava/neonjava
```

The primary collection is:

```text
/run/media/neonjava/neonjava/MyMulMe
```

## 3. Main capabilities

### Photo library

- Paginated photo grid with cached thumbnails.
- Folder, tag, notes, and text filters.
- Original-photo preview and slideshow.
- Responsive desktop, tablet, and mobile layouts.
- Cached browsing when the original drive is unavailable.

### Metadata

- View and edit tags.
- View and edit personal notes.
- Select multiple photos and apply tags in bulk.
- Inspect dimensions, file size, folder, index state, and detected faces.

### AI search

- Semantic text search.
- Face search using an existing photo or detected face.
- Face search using an uploaded image.
- Hybrid text-and-face search.
- Uploaded-reference hybrid search.
- Face detection preview before running a search.

### Indexing and diagnostics

- Explicit folder scanning and indexing.
- Semantic-only, face-only, or combined indexing.
- Real stage, processed, skipped, failed, pending, speed, elapsed time, and ETA values.
- Cancellation and resumable work through stored completion flags.
- A 48-node visual representation of job progress.
- Diagnostics for models, cache, database, RAM, GPU, CUDA, ONNX Runtime, and storage availability.

## 4. Architecture

```text
                         User
                          |
              +-----------+-----------+
              |                       |
       Browser interface       PyQt6 desktop UI
       HTML/CSS/JavaScript      native window
              |                       |
              +-----------+-----------+
                          |
                 Application services
                          |
      +-------------------+--------------------+
      |                   |                    |
 SQLite database     ModelCoordinator      Thumbnail cache
      |                   |                    |
 metadata/vectors     Jina / InsightFace   JPEG previews
                          |
                PyTorch CUDA / ONNX CPU
```

The browser never receives the complete vector database. Search happens in Python, and the browser receives paginated metadata and ranked result records.

## 5. Important files

| File | Purpose |
|---|---|
| `app.py` | Desktop application entry point. |
| `run_web.py` | Web-server entry point and PID lifecycle. |
| `run.sh` | Linux commands for running, stopping, testing, logs, diagnostics, and CLI search. |
| `mymulme/config.py` | Paths, model revisions, dimensions, cache selection, host, and port. |
| `mymulme/db.py` | SQLite schema, photos, file state, vectors, faces, tags, notes, pagination, and migrations. |
| `mymulme/models.py` | Jina and InsightFace model loading and inference. |
| `mymulme/model_coordinator.py` | Serializes large model use and manages loading/unloading. |
| `mymulme/search.py` | Semantic, face, and hybrid vector search. |
| `mymulme/ui.py` | PyQt6 desktop interface. |
| `mymulme/web_backend.py` | FastAPI routes, uploads, search, metadata, indexing, and diagnostics. |
| `mymulme/web_static/index.html` | Web-page structure. |
| `mymulme/web_static/style.css` | Light macOS-inspired styling and responsive layouts. |
| `mymulme/web_static/app.js` | Browser behavior and API integration. |
| `mymulme/diagnostics.py` | Hardware/software diagnostic collection. |
| `mymulme/logging_config.py` | Rotating application logs and friendly error translation. |
| `tests/` | Core, model, API, browser, concurrency, indexing, and process-safety tests. |
| `screenshots/` | Visual evidence for library, inspector, searches, indexing, diagnostics, slideshow, and responsive layouts. |

## 6. AI models

### Jina CLIP v2

| Property | Value |
|---|---|
| Model | `jinaai/jina-clip-v2` |
| Use | Semantic text and image embeddings |
| Output size | 1,024 values |
| Weights revision | `e10d47f5691d0454a0fb5d13f46f2199b74cb436` |
| Code revision | `39e6a55ae971b59bea6e44675d237c99762e7ee2` |
| Framework | PyTorch and Transformers |
| Device policy | CUDA FP16 with at least 6 GiB VRAM; otherwise CPU FP32 |
| Current tested device | NVIDIA CUDA |

Jina maps text and images into the same mathematical space. During indexing, every image receives a normalized vector. During search, the query text receives another normalized vector. Similar images have a larger inner-product/cosine score.

Semantic scores are ranking similarities, not probabilities or confidence percentages.

### InsightFace buffalo_l

| Property | Value |
|---|---|
| Model pack | `buffalo_l` |
| Use | Face detection and recognition embeddings |
| Embedding size | 512 values per detected face |
| Stored embeddings | 209,159 |
| Framework | InsightFace 0.7.3 and ONNX Runtime |
| Current provider | `CPUExecutionProvider` |
| CUDA provider available | No |

The cached model pack contains detection, recognition, landmark, and attribute ONNX files. MyMulMe stores face boxes and recognition embeddings. Face similarity is not proof of identity and should be reviewed by a person.

### Mask R-CNN ResNet-50 FPN v2 (Interactive Scene Explorer)

| Property | Value |
|---|---|
| Model | `torchvision.models.detection.maskrcnn_resnet50_fpn_v2` |
| Weights | `MaskRCNN_ResNet50_FPN_V2_Weights.DEFAULT` (`COCO_V1`) |
| Weights URL | `https://download.pytorch.org/models/maskrcnn_resnet50_fpn_v2_coco-73cbd019.pth` |
| Use | Instance segmentation, polygon contour extraction, and subject bounding boxes |
| Categories | 91 COCO categories |
| Confidence threshold | 0.55 |
| Max detections | 30 objects per image |
| Image preprocessing | Max 1280px maintaining aspect ratio |
| Contour approximation | Douglas-Peucker `cv2.approxPolyDP` (epsilon = 0.005 * perimeter) |
| Framework | PyTorch and TorchVision |
| GPU Safety | Strict mutual exclusion via `ModelCoordinator` with automatic fallback to CPU on CUDA OOM |

During on-demand scene exploration, Mask R-CNN detects instances, generates normalized [0..1] bounding boxes and simplified polygon contours, and associates InsightFace face embeddings with detected person masks using polygon containment and intersection scoring.

### FAISS and NumPy

FAISS is a vector-search library, not a neural model. Semantic search uses exact FAISS inner-product retrieval when available, with NumPy as a fallback. Face retrieval uses exact matrix multiplication and keeps the strongest face match for each photo.

## 7. AI runtime and hardware

| Component | Observed value |
|---|---|
| GPU | NVIDIA GeForce RTX 4060 Laptop GPU |
| GPU memory | 8,188 MiB |
| NVIDIA driver | 595.80 |
| PyTorch | 2.13.0+cu130 |
| PyTorch CUDA | 13.0 |
| Jina server GPU allocation | Approximately 1,866 MiB while loaded |
| InsightFace execution | CPU |
| ONNX Runtime | 1.26.0 |
| Python | 3.14.5 |

CUDA core count is a hardware specification, but the program does not reserve a fixed number of CUDA cores. The GPU scheduler uses cores dynamically. GPU utilization and memory allocation are the meaningful runtime measurements.

## 8. Model cache locations

| Location | Approximate size | Contents |
|---|---:|---|
| `/run/media/neonjava/neonjava/.mymulme-model-cache` | 4.1 GB | External Jina and InsightFace cache. |
| `/home/neonjava/.cache/huggingface` | 47 GB | Shared Hugging Face cache, including unrelated models. |
| `/home/neonjava/.cache/insightface` | 601 MB | Local buffalo_l model files. |

Model cache selection happens when the process starts. If the drive is mounted after the server starts, photo access updates dynamically, but changing the selected model cache requires a server restart.

## 9. How search works

### Semantic search

```text
text query -> Jina 1024-D vector -> normalized vector
           -> compare with 24,027 image vectors
           -> return highest-scoring photos
```

### Face search

```text
reference photo -> InsightFace -> 512-D face vector
                -> compare with 209,159 face vectors
                -> keep best face score per photo
                -> return ranked photos
```

If the reference comes from an existing indexed photo, MyMulMe can reuse its stored face embedding without loading InsightFace.

### Hybrid search

The current formula is:

```text
final score = semantic score + beta × face score
```

`beta` controls how strongly face similarity influences ranking. A high beta makes identity dominate; a low beta gives more influence to the text description.

## 10. Database and storage

The database is:

```text
data/mymulme.db
```

Observed size: approximately 983.5 MB. SQLite integrity check returned `ok`.

The database stores:

- file path, filename, and folder;
- image dimensions and file size;
- modification time and nanosecond file state;
- semantic vector and dimension;
- semantic/face completion flags;
- face boxes, detection scores, and embeddings;
- tags and photo-tag relationships;
- personal notes;
- scene analyses (`scene_analyses`: model metadata, source quality, cache signatures, dimensions, status);
- scene objects (`scene_objects`: class ID, label, confidence, normalized bbox, simplified polygon JSON, area ratio).

Storage summary:

| Item | Approximate size |
|---|---:|
| Database | 983.5 MB |
| Database backup | 983.5 MB |
| Thumbnail cache | 526 MB |
| Entire `data` directory | 1.9 GB |

The original photographs are not copied into SQLite. A complete recovery therefore requires both the database and the external photo collection.

## 11. Indexed source folders

| Folder | Photos |
|---|---:|
| `/run/media/neonjava/neonjava/MyMulMe` | 15,347 |
| `/run/media/neonjava/neonjava/MyMulMe/ComLot 10-06-26` | 8,674 |
| `/home/neonjava/MyMulMe-analysis/test-photos` | 6 |

Every registered photo has both semantic and face indexing completed.

## 12. Web API

| Route | Function |
|---|---|
| `GET /api/status` | Database, drive, cache, software, model, and hardware status. |
| `GET /api/photos` | Paginated and filtered photo library. |
| `GET /api/photos/{id}` | Detailed metadata and detected faces. |
| `GET /api/photos/{id}/thumbnail` | Cached thumbnail. |
| `GET /api/photos/{id}/file` | Original image, or thumbnail fallback. |
| `POST /api/search/semantic` | Natural-language search. |
| `POST /api/search/face` | Search using an indexed face. |
| `POST /api/faces/detect-preview` | Validate an uploaded reference and show detected faces. |
| `POST /api/search/face-upload` | Search using an uploaded face. |
| `POST /api/search/hybrid` | Text plus indexed-face search. |
| `POST /api/search/hybrid-upload` | Text plus uploaded-face search. |
| `GET /api/tags` | Tags and counts. |
| `GET /api/folders` | Indexed folders. |
| `POST /api/photos/{id}/tags` | Replace tags. |
| `POST /api/photos/{id}/notes` | Save notes. |
| `POST /api/photos/{id}/scene-analysis` | Start on-demand Mask R-CNN segmentation or return cached analysis. Supports `?wait=true` and `?force=true`. |
| `GET /api/photos/{id}/scene-analysis` | Return scene analysis status, model metadata, and complete overlay payload. |
| `POST /api/search/subject` | Subject similarity search for detected faces or cropped objects fused with Jina CLIP text embeddings. |
| `POST /api/photos/bulk-tags` | Add tags to multiple photos. |
| `POST /api/photos/bulk-remove-tag` | Remove a tag from multiple photos. |
| `POST /api/indexing/start` | Start a folder indexing job. |
| `POST /api/indexing/cancel` | Request cancellation. |
| `GET /api/indexing/progress` | Current job telemetry. |

## 13. Indexing workflow

1. Scan supported image files in the selected folder.
2. Read dimensions and filesystem state.
3. Insert new photo records or compare existing file state.
4. Invalidate vectors only when file contents changed.
5. Determine semantic and face operations still pending.
6. Load the required model under the coordinator lock.
7. Save successful results as each photo completes.
8. Record successful, skipped, failed, and pending counts.
9. Publish speed, time per image, elapsed time, ETA, errors, and node-map state.
10. Preserve completed work when cancellation or failure occurs.

A face-indexed photo can contain zero detected faces. This means detection completed successfully but found no usable face.

## 14. Running the project

Open a terminal:

```bash
cd /home/neonjava/MyMulMe-analysis/MyMulMe_Desktop_V17_1
```

Start the web application:

```bash
./run.sh web
```

Open:

```text
http://127.0.0.1:8000
```

Other commands:

```bash
./run.sh stop-web
./run.sh gui
./run.sh test
./run.sh stats
./run.sh logs
./run.sh search "people giving a presentation"
```

If the drive is connected but shown as offline:

```bash
udisksctl mount -b /dev/sda1
```

Then reload the web page or click the circular refresh button.

## 15. Testing and evidence

Latest complete test command:

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests
```

Latest result:

```text
46 passed, 0 failed, 1 warning in 47.74s
```

Covered areas include:

- metadata persistence;
- semantic, face, and hybrid ranking;
- changed-file invalidation;
- same-connection and cross-connection search-cache freshness;
- model coordinator concurrency and 4-way GPU mutual exclusion (Jina, InsightFace, Expression, Mask R-CNN);
- automatic CUDA OOM fallback to CPU;
- on-demand instance segmentation, polygon contour mapping, and face-to-mask association;
- indexing completion, failure, skipping, and cancellation;
- API browsing, filters, uploads, mutations, validation, and error responses;
- browser-driven interactions with Selenium across 1440x900, 1024x768, 768x1024, and 390x844 viewports;
- safe PID/process management;
- production database read-only verification.

Live checks also verified real Jina text inference, real InsightFace detection, semantic API search, uploaded-face search, library and uploaded hybrid search, and original-photo serving.

Screenshots are stored under `screenshots/` for the library, inspector, semantic search, face results, hybrid search, indexing, diagnostics, slideshow, multi-selection, tablet, and mobile views.

## 16. Privacy and security

- The server binds to localhost by default.
- Private photographs and embeddings remain local.
- Browser mutation requests accept trusted local origins.
- Image files are requested using database IDs, not arbitrary user paths.
- Reference uploads have byte and pixel limits.
- Uploaded files are verified as images, assigned random temporary names, and removed after processing.
- Long-running model operations do not execute directly on the browser event loop.
- Model access is serialized to avoid unsafe simultaneous large-model use.
- PID files and process checks reduce the chance of stopping unrelated programs.

The SQLite database and its backups contain biometric-derived face embeddings. They should be protected like sensitive personal data.

## 17. Known limitations

1. InsightFace currently uses CPU because the installed ONNX Runtime has no CUDA execution provider.
2. The project virtual environment inherits system packages. It works on this computer, but it is not a perfectly isolated reproducible environment.
3. The runtime uses Transformers 5.14.1 while Jina’s pinned remote code expects an older `clip_loss` symbol. A compatibility alias is applied and verified, but this remains an upgrade risk.
4. `/api/status` can report a newly created service as “not loaded” even while the global coordinator retains Jina and GPU memory.
5. The 47 GB local Hugging Face cache includes models unrelated to MyMulMe.
6. There is no labeled accuracy benchmark for semantic retrieval or face matching.
7. Face similarity cannot independently prove a person’s identity.
8. Original-resolution viewing depends on the external drive being mounted.
9. A Starlette/AnyIO deprecation warning remains in the test stack.

## 18. Backup guidance

- Keep the external photo folder backed up separately.
- Keep timestamped SQLite-consistent backups.
- Do not copy only `mymulme.db` during active writes without also accounting for WAL state.
- Prefer stopping the application or using SQLite’s backup API.
- Periodically perform a restore test, not only a backup creation check.

## 19. Recommended future work

### High priority

- Create a reproducible Linux environment lock for the actual Python 3.14 runtime.
- Add automated consistent database backups and restore verification.
- Protect backup copies because they contain face embeddings.
- Create a labeled evaluation set before using face results for important decisions.

### Useful engineering improvements

- Expose the real coordinator model/device state through the status API.
- Add query latency metrics for model loading, text encoding, matrix building, and retrieval.
- Add health and readiness endpoints.
- Add a dependency SBOM and vulnerability scan.
- Resolve the Starlette/AnyIO deprecation warning.
- Add automated missing/corrupt-file and index-drift reports.

### Possible analytics reports

- semantic-query accuracy benchmark;
- face-match threshold calibration;
- duplicate and near-duplicate photos;
- missing/corrupt originals;
- thumbnail coverage;
- tag coverage and consistency;
- storage growth forecast;
- indexing performance history;
- GPU versus CPU benchmark;
- accessibility audit;
- browser compatibility matrix;
- backup restoration drill.

## 20. Plain-language summary

MyMulMe is an offline-capable AI photo search system. It has already processed the complete 24,027-photo collection into semantic and face indexes. Jina CLIP understands text descriptions and compares them with image meaning. InsightFace finds faces and creates vectors that can retrieve visually similar faces. FAISS and NumPy perform the actual vector comparisons. SQLite stores indexes, paths, tags, and notes. The same data is available through a desktop program and a local browser interface.

The current system is functional: the database is healthy, all photos are indexed, real semantic/face/hybrid queries work, the drive is mounted, and 26 automated tests pass. The largest remaining technical concerns are reproducible dependency management, CPU-only InsightFace inference, more accurate runtime status reporting, formal search-quality evaluation, and robust backup operations.
