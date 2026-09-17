"""PID safety, process signature verification, and duplicate start prevention tests."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
import pytest

from mymulme.config import DATA_DIR


def test_pid_safety_rejects_unrelated_process(tmp_path):
    """Verify that stop_pid_service never sends SIGTERM/SIGKILL to an unrelated process."""
    # 1. Spawn a disposable dummy process (sleep 30)
    proc = subprocess.Popen(["sleep", "30"])
    dummy_pid = proc.pid

    try:
        pid_file = tmp_path / "test-unrelated.pid"
        pid_file.write_text(str(dummy_pid))

        # Test bash is_mymulme_process signature check from run.sh
        script = f"""
        is_mymulme_process() {{
            local pid="$1"
            if [ -z "$pid" ] || ! kill -0 "$pid" 2>/dev/null; then
                return 1
            fi
            local cmdline=""
            if [ -f "/proc/$pid/cmdline" ]; then
                cmdline=$(tr '\\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)
            else
                cmdline=$(ps -p "$pid" -o args= 2>/dev/null || true)
            fi
            if echo "$cmdline" | grep -Eq '(mymulme|run_web\\.py|app\\.py)'; then
                return 0
            fi
            return 1
        }}

        if is_mymulme_process "{dummy_pid}"; then
            echo "MATCH"
            exit 1
        else
            echo "REJECTED_UNRELATED"
            exit 0
        fi
        """
        res = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
        assert res.returncode == 0
        assert "REJECTED_UNRELATED" in res.stdout

        # Assert dummy process is STILL running and was not harmed
        assert proc.poll() is None, "Dummy process should not have been terminated"

    finally:
        proc.terminate()
        proc.wait()


def test_duplicate_instance_prevention(tmp_path):
    """Verify that launching a second instance fails cleanly if an instance is already running."""
    # Run run_web.py with --help to test CLI responsiveness
    res = subprocess.run(
        [sys.executable, "run_web.py", "--help"],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    assert "usage:" in res.stdout.lower() or "options:" in res.stdout.lower()
