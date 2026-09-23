#!/usr/bin/env python3
"""Launcher for MyMulMe Local Web Application."""
import argparse
import os
import sys
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Always use the project environment when launched as a program.
project_python = PROJECT_ROOT / ".venv" / "bin" / "python"

from mymulme.config import APP_NAME, APP_VERSION, WEB_HOST, WEB_PORT, is_external_drive_mounted, DB_PATH, DATA_DIR
from mymulme.logging_config import LOGGER, install_exception_hook
import uvicorn


def main():
    if project_python.exists() and Path(sys.prefix).resolve() != (PROJECT_ROOT / ".venv").resolve():
        os.execv(str(project_python), [str(project_python), str(Path(__file__).resolve()), *sys.argv[1:]])
    parser = argparse.ArgumentParser(description=f"{APP_NAME} Web Server v{APP_VERSION}")
    parser.add_argument("--host", default=WEB_HOST, help=f"Host address to bind (default: {WEB_HOST})")
    parser.add_argument("--port", type=int, default=WEB_PORT, help=f"Port number to listen on (default: {WEB_PORT})")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload for development")
    args = parser.parse_args()

    install_exception_hook()
    drive_status = "MOUNTED" if is_external_drive_mounted() else "OFFLINE (Unmounted)"

    # PID file management with duplicate instance check
    run_dir = DATA_DIR / "run"
    run_dir.mkdir(parents=True, exist_ok=True)
    pid_file = run_dir / "mymulme-web.pid"
    for _ in range(3):
        try:
            descriptor = os.open(pid_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "w") as handle:
                handle.write(str(os.getpid()))
            break
        except FileExistsError:
            old_pid = None
            try:
                old_pid = int(pid_file.read_text().strip())
                os.kill(old_pid, 0)
                import psutil
                command = " ".join(psutil.Process(old_pid).cmdline())
                if "run_web.py" in command or "mymulme" in command:
                    print(f"Error: MyMulMe Web Server is already running with PID {old_pid}.", file=sys.stderr)
                    sys.exit(1)
            except (ValueError, OSError, ImportError):
                pass
            try:
                if old_pid is not None and pid_file.read_text().strip() == str(old_pid):
                    pid_file.unlink()
            except FileNotFoundError:
                pass
    else:
        raise RuntimeError("Could not claim the web server PID file")

    print("=" * 72)
    print(f"  {APP_NAME} Web Server v{APP_VERSION}")
    print("=" * 72)
    print(f"  Local Web URL   : http://{args.host}:{args.port}")
    print(f"  Database Path   : {DB_PATH}")
    print(f"  External Drive  : {drive_status}")
    print(f"  Process PID     : {os.getpid()}")
    print("  Status          : Ready for local browser access (macOS Light Theme)")
    print("=" * 72)
    print("Press Ctrl+C to stop the web server.\n")

    try:
        uvicorn.run(
            "mymulme.web_backend:app",
            host=args.host,
            port=args.port,
            reload=args.reload,
            log_level="info",
        )
    finally:
        if pid_file.exists() and pid_file.read_text().strip() == str(os.getpid()):
            try:
                pid_file.unlink()
            except Exception:
                pass



if __name__ == "__main__":
    main()
