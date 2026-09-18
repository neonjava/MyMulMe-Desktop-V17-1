# Installation & Setup Guide — MyMulMe V17.1

MyMulMe supports two user interface experiences sharing the same local SQLite database and AI inference pipeline:
1. **Desktop GUI**: Native PyQt6 desktop interface.
2. **Local Browser Web Interface**: Modern, lightweight macOS-inspired web application powered by FastAPI, with asynchronous inference offloading, interactive 48-node indexing visualizer, instant cached thumbnail browsing, and multi-modal AI search.

---

## 1. Supported Environments

## 1. Supported Environments

### Linux (Tested on Fedora 44 with Python 3.14.5 & CUDA 13.0)
- **OS**: Linux (kernel 5.15+ or 6.x / 7.x, x86_64)
- **Python**: Python 3.11, 3.12, 3.13, or 3.14 (64-bit)
- **GPU**: NVIDIA GeForce / RTX GPU with CUDA 12.x / 13.x (or CPU-only fallback)
- **RAM**: 16 GB+ recommended (8 GB minimum)
- **Storage**: ~12 GB free space for virtual environment and model cache

### Windows (Targeted for Python 3.11)
- **OS**: Windows 10 / 11, 64-bit
- **Python**: Python 3.11 x64 (recommended due to pinned binary wheels)
- **GPU**: NVIDIA GPU (e.g. GTX 1650 Ti or RTX series with CUDA drivers) or CPU-only
- **RAM**: 16 GB RAM recommended
- **Storage**: ~12 GB free space

---

## 2. Linux Setup & Execution

### A. Environment Initialization
From the repository root `/home/neonjava/MyMulMe-analysis/MyMulMe_Desktop_V17_1`:

```bash
# 1. Create a Python virtual environment
python3 -m venv .venv

# 2. Activate virtual environment
source .venv/bin/activate

# 3. Install dependencies for Linux (compatible with PyTorch 2.x and NumPy 1.26+ on Python 3.11-3.14)
pip install -r requirements-linux.txt
```

### B. Launching the Local Browser Interface
You can run the web server in foreground or background mode via `./run.sh`:

```bash
# Launch web server interactively in foreground
./run.sh web

# Or launch as a detached background service with PID tracking
./run.sh web-bg

# Access in your browser:
# http://127.0.0.1:8000
```

To stop the background server:
```bash
./run.sh stop-web
```

### C. Launching the Native Desktop GUI
```bash
# Foreground GUI
./run.sh gui

# Background GUI
./run.sh bg

# Stop desktop GUI
./run.sh stop
```

---

## 3. Windows Setup & Execution

### A. Automatic Installation
1. Open PowerShell or Terminal in the project root directory.
2. Run the provided batch installer:
   ```cmd
   .\install.bat
   ```
   Or run the PowerShell script with execution policy bypass:
   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install.ps1
   ```
3. For CPU-only installations:
   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 -CpuOnly
   ```
4. Install dependencies using Windows-specific pins:
   ```cmd
   .\.venv\Scripts\pip.exe install -r requirements-windows.txt
   ```

### B. Launching on Windows
- **Web Interface**: Double-click `run_web.bat` or run:
  ```cmd
  .\.venv\Scripts\python.exe run_web.py --port 8000
  ```
  Then navigate to `http://127.0.0.1:8000` in Chrome, Firefox, or Edge.
- **Desktop GUI**: Double-click `run.bat` or run:
  ```cmd
  .\.venv\Scripts\python.exe app.py
  ```

---

## 4. Running the Test Suite

MyMulMe includes comprehensive automated regression, contract, concurrency, and browser tests:
```bash
# Run all isolated unit, model, web API, and interaction tests
.venv/bin/python -m pytest tests/ -v

# Expected output:
# ============================== 23 passed in ~12s ==============================
```

The test suite covers:
- **`tests/test_core.py`**: SQLite database operations, nanosecond modification validation, tagging, semantic, face, and hybrid vector search scoring.
- **`tests/test_indexing_workflow.py`**: Indexing lifecycle, skipping unchanged folders, cooperative cancellation, and progress telemetry.
- **`tests/test_model_contract.py`**: Jina CLIP v2 and InsightFace Buffalo_L API contracts, model revision pins, and safe CPU fallback under low VRAM.
- **`tests/test_model_concurrency_and_cache.py`**: Cross-connection and cross-process cache freshness, `_db_state` version signal, true concurrent thread competition with zero overlapping inference, failure recovery, and indexing pre-calculation.
- **`tests/test_production_readonly.py`**: Read-only verification of existing database integrity (24,027 photos, 209,159 faces).
- **`tests/test_web.py`**: Isolated FastAPI endpoint tests, pagination, bounds validation ($k \in [1, 200]$), chunked bounded upload streaming (20 MB cap + 413 error), empty query rejection, and local-only CORS/CSRF protections.
- **`tests/test_pid_safety.py`**: Process identity verification via `/proc/$pid/cmdline`, protection of unrelated PIDs from accidental signals, and duplicate instance detection.
- **`tests/test_browser_interactions.py`**: Real browser interaction testing covering photo card rendering, Inspector opening, notes editing and persistence, tag modifications on isolated databases, multi-selection (Ctrl+click, selection counter, clear selection), and responsive viewport checks (375px mobile).

---

## 5. Offline Data & Model Cache Architecture

MyMulMe is strictly **local-first** and **offline-capable**:
- **Database (`data/mymulme.db`)**: Stores metadata, tags, notes, 1024-D semantic embeddings, and 512-D face vectors.
- **Thumbnail Cache (`data/thumbs/`)**: Pre-generated JPEG thumbnails (200x200) for all indexed photos. Even if external storage drives are disconnected, the photo library, metadata inspection, text semantic search, and library face matching remain fully operational.
- **Hugging Face Model Cache**: Cached under `~/.cache/huggingface/hub/models--jinaai--jina-clip-v2`. Text semantic queries run locally without internet access.
- **External Storage Dependency**: Original high-resolution photo viewing and new reference photo face extraction upload require the external drive and InsightFace model cache to be mounted.
- **Process ID Tracking (`data/run/`)**: Manages `mymulme-web.pid` and `mymulme-desktop.pid` for clean lifecycle management with process signature validation and SIGTERM/SIGKILL escalation.
