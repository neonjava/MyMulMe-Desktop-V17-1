# MyMulMe Desktop V17.1

MyMulMe is a local Windows photo-retrieval application with three complementary evidence channels:

1. **Semantic search** with the exact model jinaai/jina-clip-v2.
2. **Face search** with InsightFace buffalo_l.
3. **Human tags and notes** for personal context that vision models cannot infer.

Hybrid search uses a reference face to identify candidate photographs and a text query to rank their context:

    S_final = S_semantic + beta × S_face

The V17.0 workflows for adding folders, browsing thumbnails, semantic search, face search, hybrid search, individual tags, bulk tags, and notes are preserved.

## What V17.1 fixes

- Pins every direct runtime dependency and the important transitive dependencies.
- Includes einops, timm, and matched Torch/Torchvision versions.
- Includes the verified InsightFace 0.7.3 inference wheel and uses only published binary dependency wheels; Visual Studio Build Tools are not required.
- Uses ONNX Runtime directly for `buffalo_l`; the separate native ONNX parser is neither installed nor required.
- Pins Jina weights commit e10d47f5691d0454a0fb5d13f46f2199b74cb436.
- Pins Jina remote-code commit 39e6a55ae971b59bea6e44675d237c99762e7ee2.
- Uses the current Transformers dtype argument in MyMulMe code.
- Uses CUDA automatically, FP16 for Jina on CUDA, and batch size 1.
- Retries safely on CPU when CUDA loading or inference runs out of memory.
- Unloads Jina before InsightFace and vice versa, including hybrid search.
- Skips images already indexed with the same nanosecond timestamp and file size.
- Invalidates stale semantic and face vectors if an image changes.
- Adds cancellable indexing and accurate progress across both indexing stages.
- Logs complete tracebacks to data\logs\mymulme.log while showing concise dialogs.
- Adds a **Diagnostics** screen with hardware, provider, model, count, and database details.

## Install and start

On Windows 11, open this folder and double-click install.bat. For detailed instructions and troubleshooting, read INSTALL.md.

After installation, double-click run.bat.

## First indexing run

1. Click **Add Folder** and select the photo folder.
2. Select 10–20 photographs for the first test.
3. Click **Index Semantic (Jina)**.
4. Click **Index Faces (InsightFace)**.
5. Open **Diagnostics** and confirm non-zero semantic-vector and face counts.
6. Search using each mode.

The first model use requires internet access. Later runs use the local model cache. Indexing can be cancelled between images; completed records remain valid.

## GPU policy for the GTX 1650 Ti

On GPUs with at least 6 GB VRAM, Jina uses CUDA FP16 and a one-image batch. On the 4 GB GTX 1650 Ti, MyMulMe proactively runs Jina on CPU because the Windows CUDA/native layer can terminate before Python can catch an out-of-memory exception. InsightFace remains independently eligible for the ONNX CUDA provider and falls back to its CPU provider if initialization or inference fails.

For **Index Both**, all semantic images are processed first, Jina is unloaded, and only then is InsightFace loaded. Hybrid query embeddings are also computed sequentially, so the two models are not intentionally resident on the GPU at the same time.

Use **Force CPU** to run both model families on CPU when other GPU-heavy software is running.

## Incremental indexing

MyMulMe stores each image's file size and nanosecond modification timestamp. Unchanged images are reported as unchanged and skipped. If either value changes, old semantic and face records are invalidated before re-indexing.

## Stored data

All metadata remains local under data:

    data\
      mymulme.db
      thumbs\
      logs\mymulme.log

The original photographs are referenced by path and are not copied.

## Testing

Fast automated tests:

    .\.venv\Scripts\python.exe -m pytest -q tests

Complete real-model acceptance test:

    .\test_windows.ps1

The latter downloads models on first use and writes data\logs\windows_acceptance.txt. See TEST_REPORT.md for verification performed while building this release.

## Model license

Jina CLIP v2 is published under CC BY-NC 4.0 for downloadable use. Confirm model licensing before commercial deployment. InsightFace models may carry separate non-commercial research restrictions; verify the upstream model license for the intended use. See THIRD_PARTY_NOTICES.md for the bundled inference-wheel notice and license.
