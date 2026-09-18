# Changelog

## V17.1.0 — 2026-09-14

### Fixed

- Added a proactive low-VRAM policy: Jina selects CPU below 6 GB VRAM, preventing an uncatchable Windows CUDA/native termination observed while creating a text-query embedding on the GTX 1650 Ti 4 GB; InsightFace may continue using CUDA independently.
- Suppressed only the known upstream `torch_dtype` compatibility warning during Jina loading; MyMulMe continues to pass the current `dtype` argument.
- Removed MyMulMe's unnecessary dependency on the native ONNX parser, resolving Windows `onnx_cpp2py_export` DLL initialization failures while retaining ONNX Runtime GPU/CPU inference.
- Forced replacement of the bundled InsightFace wheel during installation so an earlier 0.7.3 build cannot remain merely because it has the same public version.
- Removed the Windows SDK/compiler dependency by packaging InsightFace 0.7.3 as an inference-only pure-Python wheel; the unused Face3D extension is not required for detection or `buffalo_l` embeddings.
- Replaced `stringzilla==5.1.2`, which lacked the required CPython 3.11 Windows wheel, with verified wheel-backed `stringzilla==4.6.3`.
- Made the installer accept binary wheels only, preventing unplanned local C/C++ builds.
- Corrected the unavailable Windows `onnxruntime-gpu==1.20.1` pin to the published `1.20.2` CPython 3.11 x64 wheel.
- Clarified that `install.bat` is the execution-policy-safe entry point and that the app must not be started after an incomplete dependency installation.
- Added the missing Jina dependencies einops, timm, and torchvision.
- Replaced open-ended requirements with a reproducible, compatible lock.
- Matched Torch 2.5.1 with Torchvision 0.20.1.
- Pinned jinaai/jina-clip-v2 weights and external remote-code revisions.
- Replaced MyMulMe's deprecated torch_dtype model-load argument with dtype.
- Added CUDA FP16 selection, one-image Jina batches, and CPU retry after CUDA memory/provider failures.
- Added ONNX CUDA-provider detection and CPU fallback for InsightFace.
- Prevented simultaneous intentional GPU residency of Jina and InsightFace.
- Corrected folder rescans so modified photographs update database state.
- Prevented redundant semantic and face indexing of unchanged photographs.
- Preserved completed records when indexing is cancelled or a later image fails.
- Logged full tracebacks while replacing traceback dialogs with clear messages.

### Added

- Diagnostics screen containing CPU, RAM, GPU, PyTorch CUDA state, ONNX providers, Jina model/revisions/runtime, InsightFace model/provider, database path, photo count, face count, and semantic-vector count.
- Indexing progress across semantic and face stages.
- Cancellation that stops safely after the current image.
- Database migration for file fingerprints and per-index fingerprints.
- Automated DB/search/tag/notes/persistence/incremental-index/model-contract tests.
- Real-model smoke and Windows acceptance scripts.
- INSTALL.md, CHANGELOG.md, and evidence-based TEST_REPORT.md.

### Preserved

- Folder ingestion and thumbnail browser.
- Text/tag/notes search.
- Semantic, face, and hybrid retrieval.
- Individual tag replacement, mass tag addition/removal, and notes.
- SQLite metadata persistence and the manuscript-style hybrid score.

## [17.1.1] - 2026-09-19
### Added
- Advanced Multi-Criteria Search supporting text ensembling, specific identities (`face_id`), deduplication.
- Hash backfilling background task leveraging cached thumbnails for offline drives.
- CIEDE2000-based Color Scoring with smart bounding box region scaling.
- Exact Duplicate and Burst grouping algorithm persisting stable `duplicate_group_id`.
- Expression normalization ("smiling" -> "happy").

### Fixed
- Stabilized browser interaction tests across desktop and mobile widths.
- Fixed 500 server crashes related to JSON serialization of BLOB embeddings.
- Stripped internal indexing schema leakage from public endpoints.
- Handled empty search results natively without UI stalls.
- Fixed `sqlite3.Row` property resolution bugs.
