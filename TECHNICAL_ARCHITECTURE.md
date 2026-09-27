# MyMulMe Technical Architecture & Overview

This document provides a brief but comprehensive technical breakdown of every component, workflow, and application layer in the **MyMulMe** (Multi-Modal Photo Search) system.

---

## 1. High-Level Concept
**MyMulMe** is a local-first, privacy-respecting photo management and retrieval engine. It operates entirely offline, using local AI models to index and search photos. It supports three main search modalities:
1. **Semantic Search**: Text-to-image concept search (e.g., "a dog in a park").
2. **Face/Identity Search**: Finding all photos of a specific person based on their unique facial structure.
3. **Hybrid Search**: Fusing both concepts (e.g., "Person A" + "giving a speech") using an adjustable weighting algorithm, enriched with explicit expression verification (e.g., "laughing").

It provides two user interfaces:
- A local **FastAPI + Vanilla JS web application** (macOS aesthetic).
- A native **PyQt6 desktop application**.

---

## 2. Core Workflows

### A. Indexing Pipeline (Ingestion)
1. **Discovery**: Scans local directories or external drives for supported image formats.
2. **Thumbnail Generation**: Pre-generates and caches thumbnails for instant UI rendering, even if the external drive is disconnected later.
3. **AI Feature Extraction**:
   - **Semantic**: Passes the image through `Jina CLIP v2` to extract a 1024-dimensional floating-point vector.
   - **Faces**: Passes the image through `InsightFace (buffalo_l)` to detect bounding boxes and extract 512-dimensional identity vectors.
4. **Persistence**: Saves file metadata, cache paths, and the binary vector blobs into the local SQLite database.

### B. Search Pipeline (Retrieval)
1. **Query Processing**: The text query is embedded via `Jina CLIP`. If an expression (like "laughing") is detected, it is parsed out of the query.
2. **Vector Math**: The backend uses highly optimized `numpy` dot-products (Cosine Similarity) between the query vectors (semantic/face) and the stored database vectors.
3. **Filtering & Evidence**: If an expression was requested, candidates are passed to a secondary heuristic pipeline that dynamically crops the face, runs a facial emotion classifier, and measures mouth-open ratios via a 68-point 3D landmark model.
4. **Fusion**: Results are linearly combined ($S_{final} = S_{semantic} + \beta \times S_{face} + \gamma \times S_{expression}$) and returned to the client.

---

## 3. The Codebase: File-by-File Breakdown

### Backend Application Layer
* **`mymulme/web_backend.py`**: The main FastAPI entry point. Defines all REST API routes (`/api/search/multi`, `/api/photos`, `/api/indexing`). It handles request validation, HTTP error codes, serving the static frontend, and invoking backend services.
* **`mymulme/ui.py`**: The native Desktop GUI implementation built in `PyQt6`. 
* **`mymulme/production_portal.py`**: Handles advanced organizational layouts, participant navigation, media access validation, and caching statuses.

### AI Models & Concurrency Layer
* **`mymulme/models.py`**: The low-level AI wrappers. Contains classes to download, cache, and execute inference for:
  - `JinaService` (Transformers / CLIP)
  - `InsightFaceService` (ONNX / buffalo_l)
  - `ExpressionService` (Emotion classification)
  - `ObjectSegmentationService` (TorchVision Mask R-CNN)
* **`mymulme/model_coordinator.py`**: **The most critical concurrency manager.** Because loading 4 different AI models into a consumer GPU will cause VRAM Out-Of-Memory errors, the `ModelCoordinator` uses Python `contextlib` managers (`face_context`, `expression_context`) to strictly enforce **Mutual Exclusion**. It safely unloads conflicting models from the GPU before loading the requested one.

### Search & Logic Layer
* **`mymulme/search.py`**: The core search engine matrix math. It handles loading the embedding blobs from SQLite into `numpy` matrices, performing matrix multiplication for lightning-fast retrieval, and blending the scores.
* **`mymulme/expression_search.py`**: Implements the expression heuristic. It detects words like "laughing", dynamically crops the matched face, runs the Emotion classifier, and calculates physical mouth width vs. height using the `landmark_3d_68` model.
* **`mymulme/people_search.py`**: Specialized logic for listing unique distinct people in the database, handling face clustering, and managing identity corrections.
* **`mymulme/search_helper.py`**: Helper utilities for parsing search weights and formatting results.
* **`mymulme/image_utils.py`**: Standardized utilities for opening images safely (handling EXIF orientation) and color extraction.

### Infrastructure Layer
* **`mymulme/db.py`**: The SQLite wrapper. It runs in `autocommit` mode (`isolation_level=None`) and uses thread-safe locking (`RLock`) to ensure database writes from the background indexing thread do not collide with API reads.
* **`mymulme/tasks.py`**: The background asynchronous job runner. Manages the 48-chunk indexing pipeline and generates real-time telemetry (images/sec) for the frontend.
* **`mymulme/config.py`**: Central source of truth for environment variables, model versions, and storage paths.
* **`mymulme/diagnostics.py`**: Hardware introspection. Queries CUDA availability, PyTorch versions, and RAM/VRAM usage.

---

## 4. Web Frontend (`mymulme/web_static/`)
The web interface is built without heavy frameworks (Vanilla JS, HTML, CSS), prioritizing a clean, native macOS light aesthetic.
* **`index.html`**: The single-page layout featuring a library grid, search sidebar, telemetry modal, and photo inspector pane.
* **`app.js`**: The monolithic frontend logic. It manages:
  - **State**: The current loaded photos and pagination.
  - **DOM Manipulation**: Rendering masonry grids and "glassmorphism" cards.
  - **API Communication**: Fetching from FastAPI and handling HTTP 422 errors gracefully.
  - **Interactivity**: Dynamic weight sliders ($\beta$) for balancing text vs. face identity.

---

## 5. Storage & Database
* **Vector Caching**: All high-dimensional vectors (1024D for Jina, 512D for InsightFace) are stored as binary blobs directly in the SQLite rows to maintain ACID compliance without needing a complex standalone vector database like Milvus or Pinecone.
* **File System**: Thumbnails are pre-rendered as JPEGs and stored in `data/thumbs/` to ensure the gallery is instantly responsive and doesn't require spinning up external hard drives just to browse history.
