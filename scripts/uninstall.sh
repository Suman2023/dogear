#!/usr/bin/env bash
#
# Remove Dogear. Your bookmarks are kept unless you pass --purge.
#
#   ./scripts/uninstall.sh                stop and remove the service
#   ./scripts/uninstall.sh --user         remove a per-user service
#   ./scripts/uninstall.sh --purge        also delete the database and previews
#   ./scripts/uninstall.sh --purge --yes  no confirmation prompt
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVER_DIR="$ROOT/server"
VENV_DIR="$SERVER_DIR/.venv"
DATA_DIR="$SERVER_DIR/data"

SERVICE_NAME="dogear"
MODE="system"
PURGE=0
ASSUME_YES=0

RED=$'\033[31m'; GREEN=$'\033[32m'; YELLOW=$'\033[33m'
BOLD=$'\033[1m'; OFF=$'\033[0m'

info() { printf '%s==>%s %s\n' "$BOLD" "$OFF" "$*"; }
ok()   { printf '%s  ok%s %s\n' "$GREEN" "$OFF" "$*"; }
warn() { printf '%s  !!%s %s\n' "$YELLOW" "$OFF" "$*"; }
die()  { printf '%s error:%s %s\n' "$RED" "$OFF" "$*" >&2; exit 1; }

# Prints the comment block at the top of this file, minus the shebang.
usage() {
  awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"
  exit 0
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --name)    SERVICE_NAME="${2:?--name needs a value}"; shift 2 ;;
    --user)    MODE="user"; shift ;;
    --purge)   PURGE=1; shift ;;
    -y|--yes)  ASSUME_YES=1; shift ;;
    -h|--help) usage ;;
    *) die "Unknown option: $1 (try --help)" ;;
  esac
done

confirm() {
  [[ $ASSUME_YES -eq 1 ]] && return 0

  read -r -p "$1 [y/N] " reply
  [[ "$reply" =~ ^[Yy] ]]
}

if [[ "$MODE" == "user" ]]; then
  UNIT_PATH="$HOME/.config/systemd/user/$SERVICE_NAME.service"
  SYSTEMCTL=(systemctl --user)
else
  SUDO=""
  [[ $EUID -ne 0 ]] && SUDO="sudo"

  UNIT_PATH="/etc/systemd/system/$SERVICE_NAME.service"
  SYSTEMCTL=($SUDO systemctl)
fi

# --------------------------------------------------------------------------
# Service
# --------------------------------------------------------------------------

if command -v systemctl >/dev/null; then
  info "Stopping the service"

  "${SYSTEMCTL[@]}" disable --now "$SERVICE_NAME.service" 2>/dev/null \
    || warn "Service was not installed, or was already stopped"

  if [[ -f "$UNIT_PATH" ]]; then
    if [[ "$MODE" == "user" ]]; then
      rm -f "$UNIT_PATH"
    else
      $SUDO rm -f "$UNIT_PATH"
    fi

    ok "Removed $UNIT_PATH"
  fi

  "${SYSTEMCTL[@]}" daemon-reload
  "${SYSTEMCTL[@]}" reset-failed 2>/dev/null || true
else
  warn "systemd not found; nothing to unregister"
fi

# --------------------------------------------------------------------------
# Build artefacts
# --------------------------------------------------------------------------

if [[ -d "$VENV_DIR" ]]; then
  rm -rf "$VENV_DIR"
  ok "Removed the virtual environment"
fi

find "$ROOT" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
find "$ROOT" -name '.pytest_cache' -type d -prune -exec rm -rf {} + 2>/dev/null || true
rm -rf "$ROOT/dist"

ok "Removed caches and build output"

# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------

if [[ $PURGE -eq 1 ]]; then
  if [[ -d "$DATA_DIR" ]]; then
    COUNT="?"

    if command -v sqlite3 >/dev/null && [[ -f "$DATA_DIR/bookmarks.db" ]]; then
      COUNT="$(sqlite3 "$DATA_DIR/bookmarks.db" \
        'SELECT COUNT(*) FROM bookmarks' 2>/dev/null || echo '?')"
    fi

    echo
    warn "This deletes $COUNT bookmarks, every cached preview, and the database."

    if confirm "Really delete $DATA_DIR?"; then
      rm -rf "$DATA_DIR"
      ok "Data deleted"
    else
      info "Kept your data at $DATA_DIR"
    fi
  else
    info "No data directory to remove"
  fi
else
  echo
  info "Your bookmarks are still at $DATA_DIR"
  echo "    Re-run with --purge to delete them too."
fi

echo
ok "Dogear removed."
