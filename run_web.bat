@echo off
cd /d %~dp0
echo Starting MyMulMe Local Web Server...
if exist .venv\Scripts\python.exe (
  .venv\Scripts\python.exe run_web.py --port 8000
) else (
  python run_web.py --port 8000
)
pause
