import os
from pathlib import Path
from mymulme.logging_config import install_exception_hook
from mymulme.config import DATA_DIR
from mymulme.ui import run_app

if __name__ == "__main__":
    install_exception_hook()
    run_dir = DATA_DIR / "run"
    run_dir.mkdir(parents=True, exist_ok=True)
    pid_file = run_dir / "mymulme-desktop.pid"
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
                        if "app.py" not in cmd and "mymulme" not in cmd:
                            is_active = False
                    except Exception:
                        pass
                    if is_active:
                        import sys
                        print(f"Error: MyMulMe Desktop GUI is already running with PID {old_pid}.", file=sys.stderr)
                        sys.exit(1)
                except OSError:
                    pass
        except (ValueError, IOError):
            pass
    pid_file.write_text(str(os.getpid()))
    try:
        run_app()
    finally:
        if pid_file.exists():
            try:
                pid_file.unlink()
            except Exception:
                pass

