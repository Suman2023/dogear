#!/usr/bin/env bash
#
# Install Dogear as a systemd service so it starts on boot and restarts if
# it ever falls over.
#
#   ./scripts/install.sh                     system service on port 8000
#   ./scripts/install.sh --port 9000         a different port
#   ./scripts/install.sh --user              per-user service, no sudo
#   ./scripts/install.sh --host 127.0.0.1    this machine only
#   ./scripts/install.sh --no-start          install but do not start yet
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVER_DIR="$ROOT/server"
VENV_DIR="$SERVER_DIR/.venv"
DATA_DIR="$SERVER_DIR/data"

SERVICE_NAME="dogear"
PORT=8000
HOST="0.0.0.0"
MODE="system"
START=1

RED=$'\033[31m'; GREEN=$'\033[32m'; YELLOW=$'\033[33m'
BOLD=$'\033[1m'; DIM=$'\033[2m'; OFF=$'\033[0m'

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
    --port)     PORT="${2:?--port needs a value}"; shift 2 ;;
    --host)     HOST="${2:?--host needs a value}"; shift 2 ;;
    --name)     SERVICE_NAME="${2:?--name needs a value}"; shift 2 ;;
    --user)     MODE="user"; shift ;;
    --no-start) START=0; shift ;;
    -h|--help)  usage ;;
    *) die "Unknown option: $1 (try --help)" ;;
  esac
done

command -v systemctl >/dev/null || die "systemd was not found on this machine."

PYTHON="$(command -v python3 || true)"
[[ -n "$PYTHON" ]] || die "python3 is not installed."

"$PYTHON" - <<'PY' || die "Dogear needs Python 3.10 or newer."
import sys
sys.exit(0 if sys.version_info >= (3, 10) else 1)
PY

# --------------------------------------------------------------------------
# Dependencies
# --------------------------------------------------------------------------

info "Creating the virtual environment"

if [[ ! -d "$VENV_DIR" ]]; then
  "$PYTHON" -m venv "$VENV_DIR" \
    || die "Could not create a venv. On Debian/Ubuntu: sudo apt install python3-venv"
fi

"$VENV_DIR/bin/pip" install --quiet --upgrade pip
"$VENV_DIR/bin/pip" install --quiet -r "$SERVER_DIR/requirements.txt"
ok "Dependencies installed"

mkdir -p "$DATA_DIR/media"

# --------------------------------------------------------------------------
# The unit file
# --------------------------------------------------------------------------

UNIT_BODY="[Unit]
Description=Dogear bookmark server
After=network-online.target
Wants=network-online.target

[Service]
Type=exec
WorkingDirectory=$SERVER_DIR
Environment=BOOKMARKS_DATA_DIR=$DATA_DIR
Environment=PYTHONUNBUFFERED=1
ExecStart=$VENV_DIR/bin/uvicorn app.main:app --host $HOST --port $PORT
Restart=always
RestartSec=3
TimeoutStopSec=20

# Light hardening: the service only ever writes to its own data directory.
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=read-only
ReadWritePaths=$DATA_DIR
"

if [[ "$MODE" == "user" ]]; then
  UNIT_DIR="$HOME/.config/systemd/user"
  UNIT_PATH="$UNIT_DIR/$SERVICE_NAME.service"
  SYSTEMCTL=(systemctl --user)

  mkdir -p "$UNIT_DIR"
  printf '%s\n[Install]\nWantedBy=default.target\n' "$UNIT_BODY" > "$UNIT_PATH"

  info "Installed unit at $UNIT_PATH"

  # Without lingering enabled, a user service stops the moment you log out
  # and does not come back at boot.
  if command -v loginctl >/dev/null; then
    LINGER="$(loginctl show-user "$USER" -p Linger --value 2>/dev/null || echo no)"

    if [[ "$LINGER" != "yes" ]]; then
      info "Enabling lingering so the service survives logout and reboot"
      sudo loginctl enable-linger "$USER" \
        || warn "Could not enable lingering; the service will stop at logout."
    fi
  fi
else
  SUDO=""
  [[ $EUID -ne 0 ]] && SUDO="sudo"

  UNIT_PATH="/etc/systemd/system/$SERVICE_NAME.service"
  SYSTEMCTL=($SUDO systemctl)

  printf '%s\nUser=%s\nGroup=%s\n\n[Install]\nWantedBy=multi-user.target\n' \
    "$UNIT_BODY" "$USER" "$(id -gn)" | $SUDO tee "$UNIT_PATH" >/dev/null

  info "Installed unit at $UNIT_PATH"
fi

"${SYSTEMCTL[@]}" daemon-reload

# --------------------------------------------------------------------------
# Start
# --------------------------------------------------------------------------

if [[ $START -eq 1 ]]; then
  # enable, then restart rather than `enable --now`: --now only *starts* a
  # stopped service, so re-running this after an update would leave the old
  # code running. restart covers both the first install and every update.
  "${SYSTEMCTL[@]}" enable "$SERVICE_NAME.service"
  "${SYSTEMCTL[@]}" restart "$SERVICE_NAME.service"

  sleep 1.5

  if "${SYSTEMCTL[@]}" is-active --quiet "$SERVICE_NAME.service"; then
    ok "Service is running and will start again at boot"
  else
    warn "The service did not come up. Recent log:"
    "${SYSTEMCTL[@]}" status "$SERVICE_NAME.service" --no-pager --lines 20 || true
    exit 1
  fi
else
  "${SYSTEMCTL[@]}" enable "$SERVICE_NAME.service"
  ok "Service enabled but not started (--no-start)"
fi

LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
USER_FLAG=""
[[ "$MODE" == "user" ]] && USER_FLAG="--user "

echo
echo "${BOLD}Dogear is ready.${OFF}"
echo "  On this machine     http://localhost:$PORT"
[[ -n "$LAN_IP" && "$HOST" != "127.0.0.1" ]] && \
  echo "  From your phone     http://$LAN_IP:$PORT"
echo
echo "${DIM}  logs      journalctl ${USER_FLAG}-u $SERVICE_NAME -f"
echo "  restart   systemctl ${USER_FLAG}restart $SERVICE_NAME"
echo "  status    systemctl ${USER_FLAG}status $SERVICE_NAME"
echo "  remove    ./scripts/uninstall.sh ${USER_FLAG}${OFF}"
echo
echo "Next: load the extension in Firefox and point it at the address above."
