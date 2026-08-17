#!/usr/bin/env bash
#
# Run Dogear locally for development, with auto-reload.
#
#   ./scripts/dev.sh              http://127.0.0.1:8000
#   ./scripts/dev.sh --port 9000
#   ./scripts/dev.sh --lan        also reachable from your phone
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVER_DIR="$ROOT/server"
VENV_DIR="$SERVER_DIR/.venv"

PORT=8000
HOST="127.0.0.1"

usage() {
  awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"
  exit 0
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --port)    PORT="${2:?}"; shift 2 ;;
    --lan)     HOST="0.0.0.0"; shift ;;
    --host)    HOST="${2:?}"; shift 2 ;;
    -h|--help) usage ;;
    *) echo "Unknown option: $1 (try --help)" >&2; exit 1 ;;
  esac
done

if [[ ! -d "$VENV_DIR" ]]; then
  echo "==> Creating the virtual environment"
  python3 -m venv "$VENV_DIR"
  "$VENV_DIR/bin/pip" install --quiet --upgrade pip
  "$VENV_DIR/bin/pip" install --quiet -r "$SERVER_DIR/requirements-dev.txt"
fi

mkdir -p "$SERVER_DIR/data/media"

echo "==> http://localhost:$PORT"

if [[ "$HOST" == "0.0.0.0" ]]; then
  LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
  [[ -n "$LAN_IP" ]] && echo "==> http://$LAN_IP:$PORT  (phone)"
fi

cd "$SERVER_DIR"
exec "$VENV_DIR/bin/uvicorn" app.main:app --reload --host "$HOST" --port "$PORT"
