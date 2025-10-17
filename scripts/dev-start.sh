#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PID_DIR="$ROOT_DIR/.dev"
mkdir -p "$PID_DIR"

API_PID_FILE="$PID_DIR/api.pid"
WEB_PID_FILE="$PID_DIR/web.pid"
NEO4J_STATE_FILE="$PID_DIR/neo4j.touch"

log() {
  printf '[dev] %s\n' "$1"
}

start_process() {
  local name="$1"
  local cmd="$2"
  local workdir="$3"
  local pidfile="$4"
  local logfile="$PID_DIR/$name.log"

  if [ -f "$pidfile" ]; then
    local existing_pid
    existing_pid=$(cat "$pidfile") || true
    if [ -n "$existing_pid" ] && kill -0 "$existing_pid" 2>/dev/null; then
      log "$name already running (pid $existing_pid)."
      return 0
    else
      rm -f "$pidfile"
    fi
  fi

  log "Starting $name..."
  (
    cd "$workdir"
    eval "$cmd"
  ) >"$logfile" 2>&1 &
  echo $! > "$pidfile"
}

# Start Neo4j if available
if [ -d "$ROOT_DIR/neo4j" ]; then
  if [ ! -f "$NEO4J_STATE_FILE" ]; then
    log "Starting Neo4j..."
    JAVA_HOME="${JAVA_HOME:-$ROOT_DIR/jdk-17}" "$ROOT_DIR/neo4j/bin/neo4j" start >"$PID_DIR/neo4j.log" 2>&1 || true
    touch "$NEO4J_STATE_FILE"
  else
    log "Neo4j already started (state file present)."
  fi
else
  log "Neo4j directory not found; skipping database startup."
fi

# Start API (uvicorn)
API_CMD="$ROOT_DIR/apps/api/.venv/bin/uvicorn app.main:app --reload --port 8000"
if [ ! -x "$ROOT_DIR/apps/api/.venv/bin/uvicorn" ]; then
  log "uvicorn not found in apps/api/.venv; did you create the virtualenv?"
  exit 1
fi
start_process "api" "$API_CMD" "$ROOT_DIR/apps/api" "$API_PID_FILE"

# Start static web server
PYTHON_BIN="$(command -v python3 || command -v python || true)"
if [ -z "$PYTHON_BIN" ]; then
  log "python3 (or python) not found; cannot start web server."
  exit 1
fi
WEB_CMD="$PYTHON_BIN -m http.server 5173"
start_process "web" "$WEB_CMD" "$ROOT_DIR/apps/web/public" "$WEB_PID_FILE"

log "Development services started."
log "API:    http://localhost:8000"
log "Web UI: http://localhost:5173"
log "Prometheus metrics: http://localhost:8000/metrics"
