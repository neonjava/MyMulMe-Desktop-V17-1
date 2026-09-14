# Installation — MyMulMe Desktop V17.1

## Supported target

- Windows 11, 64-bit
- Python 3.11, 64-bit
- Intel Core i7-10750H or equivalent
- 16 GB RAM
- NVIDIA GTX 1650 Ti, 4 GB VRAM, or CPU-only operation
- At least 12 GB free disk space for the environment and model caches

## Prerequisites

1. Install **Python 3.11 x64** from python.org. Enable the Python Launcher.
2. Install the current NVIDIA driver if GPU acceleration is wanted.
3. Keep internet access enabled for installation and the first model load.

Visual Studio, Microsoft C++ Build Tools, and the Windows SDK are **not required** by this package. V17.1 includes an inference-only InsightFace 0.7.3 wheel and installs binary wheels only.

The installer also removes the separate native `onnx` parser. MyMulMe performs inference with `onnxruntime-gpu`; it does not need the parser, and removing it avoids `onnx_cpp2py_export` DLL failures on some Windows installations.

## Automatic installation

Right-click the extracted folder, choose **Open in Terminal**, and run the batch wrapper (recommended):

    .\install.bat

The wrapper applies `-ExecutionPolicy Bypass` only to its installer process, so it works even when direct `.ps1` execution is disabled. It does not change the machine or user execution policy. To pass advanced switches, use:

    powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 -CpuOnly

The installer:

- creates .venv with Python 3.11;
- detects nvidia-smi;
- installs matched Torch 2.5.1 and Torchvision 0.20.1 CUDA 12.1 wheels when an NVIDIA GPU is present;
- retries with CPU Torch if the CUDA wheel installation fails;
- installs the complete pinned dependency set;
- refuses accidental source builds that would otherwise require a compiler;
- runs pip check;
- imports every critical component and prints CUDA/ONNX provider information.

For an intentionally CPU-only installation:

    powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 -CpuOnly

To replace a damaged or wrong-version environment:

    powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 -Recreate

Recreate deletes only this project's .venv; it does not touch photographs, the database, tags, notes, indexes, or global Python installations.

## Start

    .\run.bat

or:

    .\.venv\Scripts\python.exe app.py

## Confirm the installation

Open **Diagnostics** in the application. On the target NVIDIA system, PyTorch should normally show CUDA available. InsightFace may show either CUDAExecutionProvider or CPUExecutionProvider; both are supported.

Run the full acceptance test:

    Set-ExecutionPolicy -Scope Process Bypass
    .\test_windows.ps1

## Troubleshooting

### An old installer tries to build InsightFace or StringZilla

Use the latest V17.1 ZIP. It contains `wheels\insightface-0.7.3-py3-none-any.whl`, pins the published Windows `stringzilla==4.6.3` wheel, and does not compile either package.

### `onnx_cpp2py_export` DLL initialization failure

Use the latest ZIP and rerun `install.bat`. The corrected inference wheel no longer imports the unnecessary native ONNX parser, and the installer removes its old copy before verification.

### Jina reports a missing module

Do not install modules one by one. Rebuild from the pinned manifest with `install.bat`, or use the advanced `-Recreate` command above. Required Jina packages include einops, timm, and torchvision.

### `run.bat` reports that PyQt6 is missing

The dependency installation stopped before it completed. Do not install PyQt6 separately: rerun `install.bat` and wait for `Installation verified` before starting the app.

### CUDA out of memory

MyMulMe selects CPU for Jina automatically when total GPU VRAM is below 6 GB and still permits InsightFace to use CUDA. On larger GPUs it retries Jina on CPU after a catchable CUDA memory error. You may also select **Force CPU**. Completed index records are retained, so retrying does not redo unchanged images.

### ONNX Runtime uses CPU

Update the NVIDIA driver, restart Windows, and run install.ps1 again. CPU provider fallback is expected and does not disable face search.

### Read the technical error

User dialogs intentionally omit tracebacks. The full traceback is saved at data\logs\mymulme.log.
