[CmdletBinding()]
param(
    [switch]$CpuOnly,
    [switch]$Recreate
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Invoke-VenvPython {
    & ".\.venv\Scripts\python.exe" @args
    if ($LASTEXITCODE -ne 0) {
        throw "Python command failed with exit code $LASTEXITCODE."
    }
}

Write-Host "MyMulMe Desktop V17.1 installer"
if (-not [Environment]::Is64BitOperatingSystem) {
    throw "MyMulMe requires 64-bit Windows."
}

try {
    $pythonVersion = & py -3.11 -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
    if ($LASTEXITCODE -ne 0) { throw "Python launcher returned an error." }
} catch {
    throw "Python 3.11 x64 was not found. Install it from python.org with the Python Launcher enabled."
}

if ($Recreate -and (Test-Path ".venv")) {
    Remove-Item -Recurse -Force ".venv"
}
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    & py -3.11 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create the Python environment." }
}

$venvVersion = & ".\.venv\Scripts\python.exe" -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ($venvVersion -ne "3.11") {
    throw "The existing .venv uses Python $venvVersion. Rerun: .\install.ps1 -Recreate"
}

Invoke-VenvPython -m pip install --upgrade "pip==25.0.1" "setuptools==75.8.0" "wheel==0.45.1"

$hasNvidia = $null -ne (Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue)
$torchIndex = "https://download.pytorch.org/whl/cpu"
if ($hasNvidia -and -not $CpuOnly) {
    $torchIndex = "https://download.pytorch.org/whl/cu121"
    Write-Host "NVIDIA GPU detected: installing CUDA 12.1 PyTorch wheels."
} else {
    Write-Host "Installing CPU PyTorch wheels. The application will remain fully functional."
}

try {
    Invoke-VenvPython -m pip install --index-url $torchIndex "torch==2.5.1" "torchvision==0.20.1"
} catch {
    if ($torchIndex -like "*cu121*") {
        Write-Warning "CUDA PyTorch installation failed. Retrying with CPU wheels."
        Invoke-VenvPython -m pip install --index-url "https://download.pytorch.org/whl/cpu" "torch==2.5.1" "torchvision==0.20.1"
    } else {
        throw
    }
}

try {
    # Every runtime dependency must come from a wheel. This prevents accidental
    # local C/C++ builds on Windows and makes failures deterministic.
    Invoke-VenvPython -m pip install --only-binary=:all: -r requirements.txt
    # Replace an earlier bundled 0.7.3 wheel even though its public version is
    # identical, then remove the native ONNX parser that inference does not use.
    Invoke-VenvPython -m pip install --force-reinstall --no-deps ".\wheels\insightface-0.7.3-py3-none-any.whl"
    Invoke-VenvPython -m pip uninstall -y onnx
} catch {
    Write-Host "Dependency installation did not complete, so run.bat cannot start the app yet." -ForegroundColor Red
    Write-Host "Read the package name in pip's ERROR above, then rerun install.bat. MyMulMe's pinned runtime does not require Visual Studio or a C++ compiler." -ForegroundColor Red
    throw
}
Invoke-VenvPython -m pip check
Invoke-VenvPython tools\verify_install.py

Write-Host ""
Write-Host "Installation verified. Start MyMulMe with .\run.bat"
Write-Host "The first semantic or face operation downloads the pinned AI models."
