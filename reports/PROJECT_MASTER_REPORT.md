# MyMulMe Desktop & Web V17.1 — Master Project Report

Generated: 2026-09-18

## Executive description

MyMulMe is a private, local-first photo library and multimodal search application. It indexes photographs into semantic image vectors and face embeddings, then supports natural-language search, reference-face search, hybrid text-and-face ranking, human tags, notes, browsing, and controlled reindexing. The application has two interfaces over the same SQLite database:

- a native PyQt6 desktop application;
- a FastAPI web application with a responsive light macOS-inspired frontend.

Photos and embeddings stay on the machine. The web server binds to `127.0.0.1` by default. Model inference is local after the model artifacts are cached.

## Current operational state

| Item | Observed state |
|---|---|
| Application version | 17.1.0 |
| Web URL | `http://127.0.0.1:8000` |
| Web process | PID 14330, project `.venv` Python |
| External photo drive | Mounted at `/run/media/neonjava/neonjava` |
| Photo collection | `/run/media/neonjava/neonjava/MyMulMe` |
| Database | `data/mymulme.db`, integrity `ok` |
| Photos | 24,027 |
| Semantic indexed | 24,027 (100%) |
| Face indexed | 24,027 (100%) |
| Face embeddings | 209,159 |
| Tests | 26 passed, 1 dependency deprecation warning |

## User-facing features

- Browse a paginated photo grid with cached thumbnails.
- Filter by folder, tag, notes, and filename/metadata text.
- Inspect an original photo, dimensions, file size, tags, notes, index state, and detected faces.
- Add and remove tags; edit notes; bulk-tag selected photos.
- Search photos using natural-language text through Jina CLIP.
- Search for matching people using an existing indexed face or an uploaded reference image.
- Run hybrid search using a text concept and face identity.
- View search results as a grid or slideshow.
- Detect faces in an uploaded preview before searching.
- Explicitly scan/index a folder and view stage, counts, speed, time per image, ETA, errors, cancellation, and a 48-node progress visualization.
- View diagnostics for the database, operating system, model revisions, RAM, CUDA, GPU, and ONNX providers.
- Continue browsing cached thumbnails and indexed metadata if original storage is unavailable.

## Architecture

```text
Browser UI (HTML/CSS/JavaScript)       PyQt6 Desktop UI
                 |                            |
                 +------ application API -----+
                              |
                    FastAPI / domain services
                              |
          +-------------------+-------------------+
          |                   |                   |
       SQLite DB        ModelCoordinator      Thumbnail cache
          |                   |                   |
   vectors/metadata     Jina + InsightFace    JPEG previews
                              |
                  PyTorch CUDA / ONNX CPU
```

## Main source components

| File | Responsibility |
|---|---|
| `app.py` | Desktop application entry point. |
| `run_web.py` | Web entry point, PID lifecycle, and automatic project-venv re-execution. |
| `run.sh` | Linux control script for desktop, web, background service, tests, logs, diagnostics, and CLI search. |
| `mymulme/config.py` | Paths, model identifiers/revisions, dimensions, cache resolution, and web host/port. |
| `mymulme/db.py` | SQLite schema, migrations, file-state invalidation, photos, vectors, faces, tags, notes, and pagination. |
| `mymulme/models.py` | Jina CLIP and InsightFace loading, device policy, inference, retry, and unloading. |
| `mymulme/model_coordinator.py` | Serializes large-model loading/inference and switches models to control memory use. |
| `mymulme/search.py` | Exact cosine/inner-product semantic, face, and hybrid search with cached matrices and freshness checks. |
| `mymulme/ui.py` | Native PyQt6 library, editing, search, indexing, diagnostics, and progress UI. |
| `mymulme/web_backend.py` | REST API, local-origin protection, uploads, search, metadata, files, background indexing, and telemetry. |
| `mymulme/web_static/index.html` | Web interface structure. |
| `mymulme/web_static/style.css` | Light macOS-inspired responsive styling. |
| `mymulme/web_static/app.js` | Browser state, API client, browsing, selection, search, metadata, slideshow, diagnostics, and indexing UI. |
| `mymulme/diagnostics.py` | Runtime and hardware diagnostic collection. |
| `mymulme/logging_config.py` | Rotating logs and friendly desktop error translation. |

## REST API inventory

| Method and route | Purpose |
|---|---|
| `GET /api/status` | Runtime, drive, cache, database, model, and hardware status. |
| `GET /api/photos` | Paginated/filterable library. |
| `GET /api/photos/{id}` | Photo metadata and detected-face list. |
| `GET /api/photos/{id}/thumbnail` | Cached/on-demand thumbnail by validated database ID. |
| `GET /api/photos/{id}/file` | Original photo, with thumbnail fallback if unavailable. |
| `POST /api/search/semantic` | Natural-language semantic search. |
| `POST /api/search/face` | Face search from an existing photo/face ID. |
| `POST /api/faces/detect-preview` | Validate and preview faces in an uploaded reference. |
| `POST /api/search/face-upload` | Face search from a local uploaded image. |
| `POST /api/search/hybrid` | Text plus existing-library face search. |
| `POST /api/search/hybrid-upload` | Text plus uploaded-reference face search. |
| `GET /api/tags` | Tag counts. |
| `GET /api/folders` | Indexed folders. |
| `POST /api/photos/{id}/tags` | Replace tags for one photo. |
| `POST /api/photos/{id}/notes` | Save notes for one photo. |
| `POST /api/photos/bulk-tags` | Add tags to selected photos. |
| `POST /api/photos/bulk-remove-tag` | Remove a tag from selected photos. |
| `POST /api/indexing/start` | Start an explicit background scan/index job. |
| `POST /api/indexing/cancel` | Request cancellation. |
| `GET /api/indexing/progress` | Real job telemetry and node states. |

## Search behavior

- Semantic search encodes query text into a normalized 1,024-dimensional vector and compares it with all stored image vectors.
- Face search compares a normalized 512-dimensional face vector with indexed face embeddings, then keeps the best face score per photo.
- Hybrid search uses `semantic_score + beta × face_score` over face candidates.
- FAISS `IndexFlatIP` is used when importable; NumPy exact matrix multiplication is the fallback.
- Search matrices are held in memory for speed and rebuilt when database change signals indicate stale data.

## Indexing behavior

Indexing is explicit. A job scans supported image files, registers file state, determines which semantic and/or face operations remain, processes them under the model coordinator, commits results, records success/skipped/failed/pending counts, and exposes cancellation and ETA. Existing unchanged indexes are preserved. File size and nanosecond modification time are used to invalidate changed content.

## Storage and privacy

- Originals remain in the selected filesystem folder.
- SQLite contains paths, dimensions, file state, tags, notes, semantic vectors, face boxes, and face embeddings.
- Cached thumbnails are stored under `data/thumbs`.
- Uploaded reference files are bounded, validated as images, randomly named, processed locally, and removed.
- The web server is loopback-only by default, applies local-origin restrictions to mutations, and does not need cloud APIs for cached-model inference.
- Hugging Face access may occur if required models are absent from the selected cache.

## Start and stop

```bash
cd /home/neonjava/MyMulMe-analysis/MyMulMe_Desktop_V17_1
./run.sh web
./run.sh stop-web
./run.sh gui
./run.sh test
./run.sh stats
```

## Material limitations

- InsightFace is currently CPU-only because installed ONNX Runtime providers are `AzureExecutionProvider` and `CPUExecutionProvider`; there is no CUDA provider.
- Runtime dependency versions differ substantially from the original Windows-oriented pins. The current venv inherits system packages and is functional on this machine, but a clean reproducible Python 3.14 installation remains a maintenance risk.
- The status endpoint creates diagnostic service descriptions rather than exposing coordinator-resident model state, so it can say `not loaded` while the server process still holds Jina on the GPU.
- The local Hugging Face cache is 47 GB and includes models beyond this project; it should not be treated as MyMulMe-only storage.
- Face detection reports embeddings, not identities or verified names. Similarity results require human judgment.
- No classification accuracy, precision/recall, demographic bias, or false-match benchmark exists for this private dataset.
- The database contains biometric embeddings. Backups and machine access should be protected accordingly.

