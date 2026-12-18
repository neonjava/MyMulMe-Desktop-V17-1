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

# Always use the project environment, including when invoked with system Python.
project_python = PROJECT_ROOT / ".venv" / "bin" / "python"
if project_python.exists() and Path(sys.prefix).resolve() != (PROJECT_ROOT / ".venv").resolve():
    os.execv(str(project_python), [str(project_python), str(Path(__file__).resolve()), *sys.argv[1:]])

from mymulme.config import APP_NAME, APP_VERSION, WEB_HOST, WEB_PORT, is_external_drive_mounted, DB_PATH, DATA_DIR
from mymulme.logging_config import LOGGER, install_exception_hook
import uvicorn


def main():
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
    if pid_file.exists():
        try:
            old_pid = int(pid_file.read_text().strip())
            if old_pid != os.getpid():
                try:
                    os.kill(old_pid, 0)
                    is_active = True
                    try:
                        import psutil
                        p = psutil.Process(old_pid)
                        cmd = " ".join(p.cmdline())
                        if "run_web.py" not in cmd and "mymulme" not in cmd:
                            is_active = False
                    except Exception:
                        pass
                    if is_active:
                        print(f"Error: MyMulMe Web Server is already running with PID {old_pid}.", file=sys.stderr)
                        print("Use './run.sh stop-web' to stop the existing server first.", file=sys.stderr)
                        sys.exit(1)
                except OSError:
                    pass
        except (ValueError, IOError):
            pass
    pid_file.write_text(str(os.getpid()))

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
        if pid_file.exists():
            try:
                pid_file.unlink()
            except Exception:
                pass



if __name__ == "__main__":
    main()
