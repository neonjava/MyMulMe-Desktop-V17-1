# MyMulMe — Intelligent Multi-Modal Photo Search & Management (V17.1)

MyMulMe is a local, private photo-retrieval system providing three complementary evidence channels:
1. **Semantic Search** with `jinaai/jina-clip-v2` (1024-dimensional normalized embeddings).
2. **Face Search** with InsightFace `buffalo_l` (512-dimensional identity vectors).
3. **Personal Knowledge Metadata** (instant custom tags, notes, and directory clustering).

The system features both a **native desktop GUI** (PyQt6) and a **modern local browser web application** (FastAPI + Vanilla JS with a refined macOS light visual aesthetic).

---

## Key Features

- **Mac-Inspired Light Web Interface**: Clean warm-gray backgrounds (`#f5f5f7`), frosted glass cards, Apple system fonts (`-apple-system`, `SF Pro Text`), and native macOS traffic lights.
- **Instant Pre-Generated Thumbnail Browsing**: Complete library access for 24,000+ photos via cached thumbnails (`data/thumbs/`), functioning seamlessly even when source external drives are offline.
- **Multi-Modal Hybrid Search**: Combines semantic query text with reference facial identity using the exact formula:
  $$S_{final} = S_{semantic} + \beta \times S_{face}$$
  Adjustable weight balance slider ($\beta \in [0, 30]$) balances text context and facial identity.
- **Distributed Indexing Telemetry**: 48-chunk visual pipeline map with real-time throughput metrics (img/s, time per image, elapsed/ETA, and separate semantic/face progress counters).
- **GPU & Concurrency Safety**: Dedicated `ModelCoordinator` enforcing mutual exclusion between Jina CLIP v2 and InsightFace Buffalo_L on GPU/VRAM to prevent out-of-memory errors and driver stalls.
- **Automatic Cache Freshness**: Version-tracked vector caching with thread-safe RLock invalidation whenever photos, embeddings, or tags are mutated.
- **Hardened Local API**: Strictly bounded limits ($k \in [1, 200]$, file uploads $\le 20$ MB / 50 MP, Pillow verification, randomized UUID storage, local-only CORS, and cross-origin mutation blocks).

---

## User Interface & Screenshots

Verified screenshots captured via headless Firefox:

| View | Description | File |
| :--- | :--- | :--- |
| **Library Grid** | 24,027 photos paginated at 60 items/page with folder tree, tag filter badges, and offline drive banner. | `screenshots/01_library_grid.png` |
| **Photo Inspector** | Detail pane showing 1024-D semantic status, 5 detected faces with confidence ratings, resolution, and tags. | `screenshots/02_photo_inspector.png` |
| **Semantic AI Search** | Real-time text search for concepts (e.g. "outdoor landscape") returning similarity percentages. | `screenshots/03_semantic_search.png` |
| **Hybrid Search** | Text prompt + face reference balancing with interactive $\beta$ weight slider. | `screenshots/04_hybrid_search.png` |
| **Indexing Telemetry** | Real-time scan engine with stage stepper, 48-node distributed visual chunk map, and throughput stats. | `screenshots/05_indexing_telemetry.png` |
| **System Diagnostics** | Hardware status table detailing GPU VRAM, PyTorch CUDA 13.0, ONNX providers, and DB integrity. | `screenshots/06_system_diagnostics.png` |

---

## Quick Start

### 1. Requirements & Dependencies
```bash
# Core desktop dependencies
pip install -r requirements.txt

# Local web backend dependencies
pip install -r requirements-web.txt
```

### 2. Launch Local Web Application
```bash
# Launch interactive web server (default: http://127.0.0.1:8000)
./run.sh web

# Or launch as a detached background service
./run.sh web-bg

# Stop background service
./run.sh stop-web
```
On Windows, double-click `run_web.bat`.

### 3. Launch Native Desktop GUI
```bash
./run.sh gui
# Or on Windows: run.bat
```

### 4. Run Automated Test Suite
```bash
.venv/bin/python -m pytest tests/
# Result: 17 passed in 1.20s
```

---

## Web API Architecture

The FastAPI backend exposes clean, strictly validated endpoints:

- `GET /api/status`: Overall system status, database statistics, external drive state, and model cache info.
- `GET /api/photos?page=1&limit=60&folder=&tag=&has_notes=`: Paginated photo catalog with filtering.
- `GET /api/photos/{id}`: Detailed photo metadata, tags, notes, and detected faces.
- `GET /api/photos/{id}/thumbnail`: Pre-rendered JPEG thumbnail (cached with HTTP `max-age=86400`).
- `POST /api/search/semantic`: Query vector search with Jina CLIP v2 ($k \in [1, 200]$).
- `POST /api/search/face`: Identity vector search using reference face ID or uploaded image.
- `POST /api/search/hybrid`: Fused multi-modal search ($S_{final} = S_{semantic} + \beta \times S_{face}$).
- `POST /api/photos/{id}/tags`: Add or replace tags with automated cache version invalidation.
- `POST /api/photos/{id}/notes`: Update photo notes.
- `POST /api/photos/{id}/scene-analysis`: Trigger on-demand Mask R-CNN segmentation or return valid cache (supports `?wait=true` and `?force=true`).
- `GET /api/photos/{id}/scene-analysis`: Retrieve analysis status and full overlay payload (simplified polygons, bboxes, linked faces).
- `POST /api/search/subject`: Unified subject similarity search for detected faces or cropped objects fused with Jina CLIP label embeddings.
- `POST /api/indexing/start`: Initiate background folder scan and feature extraction.
- `GET /api/indexing/status`: Polling endpoint returning 48-chunk node map and stage progress.
- `POST /api/indexing/cancel`: Graceful cancellation of active indexing tasks.
- `GET /api/diagnostics`: System hardware, runtime telemetry, and segmentation model state.

---

## Interactive Scene Explorer

The **Interactive Scene Explorer** provides on-demand instance segmentation and subject search:
- **Pinned Model**: TorchVision Mask R-CNN ResNet-50 FPN v2 (`torchvision.models.detection.maskrcnn_resnet50_fpn_v2`, default weights `MaskRCNN_ResNet50_FPN_V2_Weights.DEFAULT` / `COCO_V1`).
- **GPU Mutual Exclusion**: Strict 4-way GPU mutual exclusion across Jina CLIP, InsightFace, Expression, and Mask R-CNN via `ModelCoordinator`. Safe automatic fallback to CPU on CUDA OOM.
- **Contour Mapping & Face Association**: Input images resized to max 1280px maintaining aspect ratio; confidence threshold $\ge 0.55$, max 30 objects; normalized `0..1` coordinates with Douglas-Peucker polygon simplification (`cv2.approxPolyDP`). InsightFace face embeddings linked to person masks via polygon point test containment and overlap.
- **Cinematic Futuristic HUD**: Scoped futuristic UI overlay with scanning line, step progress indicators, SVG overlay synchronized with image `object-fit: contain`, desktop right rail, mobile bottom sheet, keyboard accessibility (Escape, Tab, Arrows), and reduced motion compliance.
- **Database & Cache**: Additive, idempotent tables `scene_analyses` and `scene_objects`. Automatic cache invalidation when photo `mtime_ns` or `file_size` change.

---

## Data & Model Persistence

- **Database**: `data/mymulme.db` (verified 24,027 photos and 209,159 face embeddings).
- **Process PID Management**: `data/run/mymulme-web.pid` and `data/run/mymulme-desktop.pid` ensure reliable process isolation and graceful shutdown.
- **Model Storage**: Pre-cached Jina weights under `~/.cache/huggingface`, InsightFace under `~/.insightface`, and TorchVision Mask R-CNN weights under `~/.cache/torch/hub/checkpoints/`.
