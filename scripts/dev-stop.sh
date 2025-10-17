#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PID_DIR="$ROOT_DIR/.dev"

API_PID_FILE="$PID_DIR/api.pid"
WEB_PID_FILE="$PID_DIR/web.pid"
NEO4J_STATE_FILE="$PID_DIR/neo4j.touch"

log() {
  printf '[dev] %s\n' "$1"
}

stop_process() {
  local name="$1"
  local pidfile="$2"
  if [ ! -f "$pidfile" ]; then
    return
  fi
  local pid
  pid=$(cat "$pidfile") || true
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
    log "Stopping $name (pid $pid)..."
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
  fi
  rm -f "$pidfile"
}

stop_process "api" "$API_PID_FILE"
stop_process "web" "$WEB_PID_FILE"

if [ -f "$NEO4J_STATE_FILE" ] && [ -d "$ROOT_DIR/neo4j" ]; then
  log "Stopping Neo4j..."
  JAVA_HOME="${JAVA_HOME:-$ROOT_DIR/jdk-17}" "$ROOT_DIR/neo4j/bin/neo4j" stop >"$PID_DIR/neo4j.log" 2>&1 || true
  rm -f "$NEO4J_STATE_FILE"
fi

log "Development services stopped."
