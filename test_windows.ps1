$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    throw "The project environment does not exist. Run .\install.ps1 first."
}

New-Item -ItemType Directory -Force "data\logs" | Out-Null
$report = "data\logs\windows_acceptance.txt"

"MyMulMe Desktop V17.1 Windows acceptance test" | Set-Content $report
("Started: " + (Get-Date -Format o)) | Add-Content $report

& ".\.venv\Scripts\python.exe" "tools\verify_install.py" 2>&1 |
    Tee-Object -FilePath $report -Append
if ($LASTEXITCODE -ne 0) { throw "Dependency verification failed." }

& ".\.venv\Scripts\python.exe" -m pytest -q tests 2>&1 |
    Tee-Object -FilePath $report -Append
if ($LASTEXITCODE -ne 0) { throw "Automated tests failed." }

& ".\.venv\Scripts\python.exe" "tools\model_smoke_test.py" --all 2>&1 |
    Tee-Object -FilePath $report -Append
if ($LASTEXITCODE -ne 0) { throw "Real-model end-to-end test failed." }

("Completed: " + (Get-Date -Format o)) | Add-Content $report
Write-Host "All acceptance tests passed. Report: $report"
