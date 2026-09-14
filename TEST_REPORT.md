# MyMulMe Desktop V17.1 — Test Report

**Build date:** 2026-09-14  
**Release:** 17.1.0  
**Target:** Windows 11, i7-10750H, 16 GB RAM, GTX 1650 Ti 4 GB

## Test environment actually used

- Isolated virtual environment created specifically for V17.1
- Linux x86-64 build host
- Python 3.12.14
- 15 GB RAM available to the workspace
- CPU execution; no CUDA GPU exposed

This environment differs from the target Windows/Python 3.11/GTX machine. CPU model correctness and application logic were executed here; Windows launcher behavior and GTX FP16/provider behavior require the included target-machine acceptance script.

## Results

| Area | Result | What was actually verified |
|---|---:|---|
| Clean dependency resolution | PASS | Pinned requirements installed into a new virtual environment. |
| Windows ONNX Runtime wheel | PASS | Corrected the unavailable 1.20.1 GPU pin; pip successfully resolved and downloaded `onnxruntime_gpu-1.20.2-cp311-cp311-win_amd64.whl`. |
| Windows StringZilla wheel | PASS | `stringzilla-4.6.3-cp311-cp311-win_amd64.whl` was resolved and downloaded; the unavailable 5.1.2 Windows pin was removed. |
| InsightFace compiler independence | PASS | The bundled 0.7.3 inference wheel is tagged `py3-none-any`, contains FaceAnalysis/model-zoo code, and has no compiled extension. It installed in a clean environment; `insightface.app.FaceAnalysis` imported and `pip check` passed. |
| InsightFace without native ONNX parser | PASS | With the `onnx` package absent, all five `buffalo_l` model files loaded through CPU ONNX Runtime; a real test image produced one detected face and a normalized 512-D embedding. |
| Dependency integrity | PASS | pip check reported no broken requirements. |
| Jina dependency imports | PASS | Transformers, Torchvision, Einops, Timm, Accelerate and related packages imported. |
| Exact Jina model | PASS | jinaai/jina-clip-v2 loaded from pinned weights commit; external Jina CLIP code commit was supplied separately. |
| Jina image embedding | PASS | Real model produced a finite, normalized 1024-D vector from an image. |
| Jina text embedding | PASS | Real model produced a finite, normalized 1024-D retrieval-query vector. |
| Cross-modal compatibility | PASS | Real text/image dot product was finite; observed smoke score: 0.3490. |
| InsightFace indexing | PASS | Real buffalo_l detected one face in the standard astronaut image and produced a normalized 512-D embedding. |
| Semantic search | PASS | Real Jina query ranked the astronaut image above the coffee image. |
| Face search | PASS | Real reference-face embedding ranked the matching astronaut photograph first. |
| Hybrid search | PASS | Real face + semantic search ranked the matching astronaut photograph first. |
| Individual tagging | PASS | Tag replacement was written and read back. |
| Mass/bulk tagging | PASS | One tag was added to two photographs and read back for both. |
| Notes | PASS | Unicode note text was written and read back. |
| Restart persistence | PASS | Database was closed, reopened, and tags/notes/vectors/counts remained. |
| Incremental indexing | PASS | Unchanged files were skipped; a modified file invalidated both stale index branches. |
| Cancellation | PASS | Pre-cancelled indexing exited without processing; safe-stop path and model unloading were exercised. |
| Model memory sequencing | PASS | Index workflow unloaded the inactive model between stages; hybrid implementation does the same. |
| Diagnostics | PASS | Headless UI start produced all 21 diagnostic fields, including requested data. |
| Error handling contract | PASS | Background exceptions are logged with tracebacks and mapped to concise dialogs. |
| UI startup | PASS | Main window constructed and closed using Qt's off-screen platform. |
| Low-VRAM Jina policy | PASS | Simulated CUDA availability with a 4-GB device; Jina selected CPU/FP32 before attempting a CUDA model load. |
| Automated suite | PASS | 6 tests passed. |

## Commands executed

    python -m pip install -r requirements-dev.txt
    python -m pip check
    python -m pytest -q tests
    QT_QPA_PLATFORM=offscreen python <UI diagnostics smoke test>
    python tools/model_smoke_test.py --jina
    python tools/model_smoke_test.py --face
    python tools/model_smoke_test.py --all
    python -m compileall -q .

After correcting the Windows source-build issue, the regression suite was rerun in a fresh environment and passed. The bundled InsightFace wheel was installed there with its inference dependencies; `FaceAnalysis` imported successfully and `pip check` reported no broken requirements. A sixth regression test now covers automatic Jina CPU selection on a simulated 4-GB CUDA device.

## Limitations and required target-machine check

- A target-machine installer attempt exposed the unavailable `onnxruntime-gpu==1.20.1` pin. This corrected package pins 1.20.2, and its exact CPython 3.11 Windows x64 wheel was resolved and downloaded during packaging. The complete installer must now be rerun on the target machine; the failed attempt never reached PyQt6.
- A subsequent target attempt exposed source builds for InsightFace 0.7.3 and StringZilla 5.1.2; Visual Studio 2019 lacked `windows.h`. This package eliminates both builds. The existing successful 13-photo/33-face index used the same InsightFace 0.7.3 `buffalo_l` inference path retained here.
- The next target verification exposed a DLL initialization failure in the separate `onnx` parser even though `onnxruntime-gpu` loaded correctly. The parser was used only for graph inspection by upstream InsightFace. The bundled wheel now uses the known preprocessing constants for the pinned `buffalo_l` models and executes them directly with ONNX Runtime; real face inference was rerun successfully with `onnx` absent.
- The submitted V17.0 ZIP did not contain the user's 13 photographs, 33 detected face records, or an existing database. Those exact counts could not be independently rechecked.
- Target-machine logs and screenshots verified successful Windows installation, PyTorch CUDA 12.1, ONNX `CUDAExecutionProvider`, 13/13 face-indexed photographs, and 33 detected faces. A semantic query then terminated the process during Jina model loading on the 4-GB GPU without a Python traceback. The proactive CPU policy was added and unit-tested afterward; this exact correction still requires confirmation on the target machine.
- The pinned upstream Jina configuration can emit a `torch_dtype` compatibility warning even though MyMulMe passes the current `dtype` argument. The application now filters only this known message from the user console during model loading; upstream cached code is not modified.

Run test_windows.ps1 on the target machine. A successful result records Windows/Python/GPU/provider details and executes the same real-model end-to-end scenario in data\logs\windows_acceptance.txt.
