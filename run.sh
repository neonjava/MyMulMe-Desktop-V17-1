#!/usr/bin/env bash
# ==============================================================================
# MyMulMe Desktop V17.1 — Linux Control & Run Script
# ==============================================================================
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

VENV_PYTHON="$SCRIPT_DIR/.venv/bin/python"
if [ ! -f "$VENV_PYTHON" ]; then
    VENV_PYTHON="python3"
fi

# Ensure external cache is pointed to if mounted
EXTERNAL_CACHE="/run/media/neonjava/neonjava/.mymulme-model-cache"
if [ -d "$EXTERNAL_CACHE/huggingface" ]; then
    export HF_HOME="$EXTERNAL_CACHE/huggingface"
fi
if [ -d "$EXTERNAL_CACHE/insightface" ] && [ ! -e "$HOME/.insightface" ]; then
    ln -s "$EXTERNAL_CACHE/insightface" "$HOME/.insightface" 2>/dev/null || true
fi

# Make sure log dir exists
mkdir -p data/logs

show_help() {
    cat << 'EOF'
==============================================================================
MyMulMe Desktop — Control Commands
==============================================================================
Usage: ./run.sh [COMMAND]

Commands:
  gui | start (default)  Launch the GUI application (All 24k photos & search)
  web                    Launch the local Web Application (macOS Light UI, FastAPI)
  web-bg                 Launch the local Web Application in the background
  bg                     Launch the GUI application in the background
  stop                   Stop any running MyMulMe GUI process
  stop-web               Stop any running MyMulMe Web process
  search "<text query>"  Instant CLI semantic search across all 24k photos
  stats | diag           Show hardware, GPU, and 24k database indexing stats
  logs                   Follow live application logs (tail -f data/logs/mymulme.log)
  test                   Run the automated test suite
  help                   Show this help message
==============================================================================
EOF
}

cmd="${1:-gui}"

PID_DIR="$SCRIPT_DIR/data/run"
mkdir -p "$PID_DIR"
APP_PID_FILE="$PID_DIR/mymulme-desktop.pid"
WEB_PID_FILE="$PID_DIR/mymulme-web.pid"

is_mymulme_process() {
    local pid="$1"
    if [ -z "$pid" ] || ! kill -0 "$pid" 2>/dev/null; then
        return 1
    fi
    local cmdline=""
    if [ -f "/proc/$pid/cmdline" ]; then
        cmdline=$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)
    else
        cmdline=$(ps -p "$pid" -o args= 2>/dev/null || true)
    fi
    if echo "$cmdline" | grep -Eq '(mymulme|run_web\.py|app\.py)'; then
        return 0
    fi
    return 1
}

stop_pid_service() {
    local pid_file="$1"
    local name="$2"
    if [ -f "$pid_file" ]; then
        local pid
        pid=$(cat "$pid_file" 2>/dev/null || true)
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            if ! is_mymulme_process "$pid"; then
                echo "==> Warning: Stale PID $pid does not belong to $name. Skipping signal to protect unrelated process."
                rm -f "$pid_file"
                return 0
            fi
            echo "==> Sending SIGTERM to $name (PID: $pid)..."
            kill -TERM "$pid" 2>/dev/null || true
            for i in {1..10}; do
                if ! kill -0 "$pid" 2>/dev/null; then
                    break
                fi
                sleep 0.5
            done
            if kill -0 "$pid" 2>/dev/null; then
                echo "==> Process still active; sending SIGKILL to PID $pid..."
                kill -KILL "$pid" 2>/dev/null || true
            fi
            echo "==> $name stopped successfully."
        else
            echo "==> No active $name process found for PID $pid."
        fi
        rm -f "$pid_file"
    else
        echo "==> No active $name PID file found."
    fi
}

case "$cmd" in
    gui|start|"")
        echo "==> Starting MyMulMe Desktop GUI..."
        echo "==> Display: ${DISPLAY:-:0} | Wayland: ${WAYLAND_DISPLAY:-wayland-1}"
        echo "==> Model Cache: ${HF_HOME:-default}"
        PYTHONUNBUFFERED=1 exec "$VENV_PYTHON" app.py
        ;;

    bg)
        if [ -f "$APP_PID_FILE" ]; then
            OLD_PID=$(cat "$APP_PID_FILE" 2>/dev/null || true)
            if is_mymulme_process "$OLD_PID"; then
                echo "==> Error: MyMulMe Desktop GUI is already running (PID: $OLD_PID)."
                echo "==> Stop it first using './run.sh stop' or attach to the active process."
                exit 1
            else
                rm -f "$APP_PID_FILE"
            fi
        fi
        echo "==> Launching MyMulMe Desktop GUI in background..."
        nohup "$VENV_PYTHON" app.py </dev/null > "$SCRIPT_DIR/data/logs/terminal.log" 2>&1 &
        APP_PID=$!
        disown "$APP_PID" 2>/dev/null || true
        echo "$APP_PID" > "$APP_PID_FILE"
        echo "==> MyMulMe launched with PID: $APP_PID"
        echo "==> Terminal output redirected to: data/logs/terminal.log"
        echo "==> Use './run.sh logs' to monitor runtime logs."
        ;;

    web)
        echo "==> Launching MyMulMe Local Web Server..."
        shift
        PYTHONUNBUFFERED=1 exec "$VENV_PYTHON" run_web.py "$@"
        ;;

    web-bg)
        if [ -f "$WEB_PID_FILE" ]; then
            OLD_PID=$(cat "$WEB_PID_FILE" 2>/dev/null || true)
            if is_mymulme_process "$OLD_PID"; then
                echo "==> Error: MyMulMe Web Server is already running (PID: $OLD_PID)."
                echo "==> Stop it first using './run.sh stop-web' or visit http://127.0.0.1:8000."
                exit 1
            else
                rm -f "$WEB_PID_FILE"
            fi
        fi
        echo "==> Launching MyMulMe Web Server in background..."
        shift
        nohup "$VENV_PYTHON" run_web.py "$@" </dev/null > "$SCRIPT_DIR/data/logs/web_server.log" 2>&1 &
        WEB_PID=$!
        disown "$WEB_PID" 2>/dev/null || true
        echo "$WEB_PID" > "$WEB_PID_FILE"
        echo "==> MyMulMe Web launched with PID: $WEB_PID"
        echo "==> Output logged to data/logs/web_server.log"
        ;;

    stop-web)
        stop_pid_service "$WEB_PID_FILE" "MyMulMe Web Server"
        ;;

    stop)
        echo "==> Stopping MyMulMe processes..."
        stop_pid_service "$APP_PID_FILE" "MyMulMe Desktop GUI"
        stop_pid_service "$WEB_PID_FILE" "MyMulMe Web Server"
        ;;

    search)
        QUERY="$2"
        if [ -z "$QUERY" ]; then
            echo "Error: Please specify a search query."
            echo "Example: ./run.sh search 'astronaut in space'"
            exit 1
        fi
        echo "==> Running Semantic Search for: \"$QUERY\""
        "$VENV_PYTHON" -c '
import sys
from mymulme.db import DB
from mymulme.config import DB_PATH
from mymulme.models import JinaService
from mymulme.search import SearchEngine

query = sys.argv[1]
db = DB(DB_PATH)
searcher = SearchEngine(db)
jina = JinaService()

print(f"[*] Encoding text query: \"{query}\"...")
qv = jina.encode_text(query)
jina.unload()

print("[*] Searching across indexed database...")
hits = searcher.semantic_search(qv, k=10)

print("\n" + "="*80)
print(f" TOP RESULTS FOR: \"{query}\"")
print("="*80)
for rank, (photo_id, score) in enumerate(hits, 1):
    photo = db.photo(photo_id)
    print(f"[{rank}] Score: {score:.4f} | ID: {photo_id}")
    path = photo["path"]
    print(f"    Path: {path}")
    tags = db.tags_for(photo_id)
    if tags:
        print(f"    Tags: {tags}")
    print("-" * 80)
' "$QUERY"
        ;;

    stats|diag)
        echo "==> Collecting Diagnostics and Database Statistics..."
        "$VENV_PYTHON" -c '
from mymulme.db import DB
from mymulme.config import DB_PATH
from mymulme.diagnostics import collect_diagnostics

db = DB(DB_PATH)
diag = collect_diagnostics(db)
print("="*60)
print("  MYMULME SYSTEM & DATABASE DIAGNOSTICS")
print("="*60)
for k, v in diag.items():
    print(f"  {k:26}: {v}")
print("="*60)
'
        ;;

    logs)
        echo "==> Tailing data/logs/mymulme.log (Press Ctrl+C to exit)..."
        tail -f -n 50 data/logs/mymulme.log
        ;;

    test)
        echo "==> Running Pytest Test Suite..."
        "$VENV_PYTHON" -m pytest -v tests
        ;;

    help|--help|-h)
        show_help
        ;;

    *)
        echo "Unknown command: $cmd"
        show_help
        exit 1
        ;;
esac
