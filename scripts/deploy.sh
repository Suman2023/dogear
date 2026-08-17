#!/usr/bin/env bash
#
# Copy Dogear to another machine (a Raspberry Pi, say) and optionally
# install it there as a systemd service.
#
#   ./scripts/deploy.sh john@raspberrypi.local
#   ./scripts/deploy.sh john@192.168.1.50 --install
#   ./scripts/deploy.sh john@raspberrypi.local --with-data --install
#
# Options
#   --path DIR      where to put it        (default /home/<user>/Projects/dogear)
#   --port N        port for the service   (default 8010)
#   --install       run scripts/install.sh on the remote afterwards
#   --with-data     also copy your bookmarks database and cached previews
#   --restart       just restart the remote service and exit
#   --setup-keys    install your SSH key on the remote, then exit
#   --dry-run       show what rsync would transfer, change nothing
#
# Every step shares a single SSH connection, so you are asked for a
# password at most once. Run --setup-keys to stop being asked at all.
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

TARGET=""
REMOTE_PATH=""
PORT=8010
INSTALL=0
WITH_DATA=0
RESTART_ONLY=0
SETUP_KEYS=0
DRY_RUN=0
SERVICE_NAME="dogear"

RED=$'\033[31m'; GREEN=$'\033[32m'; YELLOW=$'\033[33m'
BOLD=$'\033[1m'; DIM=$'\033[2m'; OFF=$'\033[0m'

info() { printf '%s==>%s %s\n' "$BOLD" "$OFF" "$*"; }
ok()   { printf '%s  ok%s %s\n' "$GREEN" "$OFF" "$*"; }
warn() { printf '%s  !!%s %s\n' "$YELLOW" "$OFF" "$*"; }
die()  { printf '%s error:%s %s\n' "$RED" "$OFF" "$*" >&2; exit 1; }

usage() {
  awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"
  exit 0
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --path)       REMOTE_PATH="${2:?--path needs a value}"; shift 2 ;;
    --port)       PORT="${2:?--port needs a value}"; shift 2 ;;
    --name)       SERVICE_NAME="${2:?--name needs a value}"; shift 2 ;;
    --install)    INSTALL=1; shift ;;
    --with-data)  WITH_DATA=1; shift ;;
    --restart)    RESTART_ONLY=1; shift ;;
    --setup-keys) SETUP_KEYS=1; shift ;;
    --dry-run)    DRY_RUN=1; shift ;;
    -h|--help)    usage ;;
    -*)           die "Unknown option: $1 (try --help)" ;;
    *)            TARGET="$1"; shift ;;
  esac
done

[[ -n "$TARGET" ]] || die "Give me a destination, e.g. john@raspberrypi.local"

command -v rsync >/dev/null || die "rsync is not installed locally."
command -v ssh   >/dev/null || die "ssh is not installed locally."

REMOTE_USER="${TARGET%@*}"
[[ "$REMOTE_USER" == "$TARGET" ]] && REMOTE_USER="$USER"

if [[ -z "$REMOTE_PATH" ]]; then
  REMOTE_PATH="/home/$REMOTE_USER/Projects/$SERVICE_NAME"
fi

# --------------------------------------------------------------------------
# Offer to set up key authentication
# --------------------------------------------------------------------------

if [[ $SETUP_KEYS -eq 1 ]]; then
  KEY="$HOME/.ssh/id_ed25519"

  if [[ ! -f "$KEY" ]]; then
    info "Creating an SSH key"
    ssh-keygen -t ed25519 -f "$KEY" -N "" -C "$USER@$(hostname)"
  fi

  info "Copying the public key to $TARGET (last password you will need)"
  ssh-copy-id -i "$KEY.pub" "$TARGET"

  ok "Done. Future deploys will not ask for a password."
  exit 0
fi

# --------------------------------------------------------------------------
# One shared connection for everything
#
# Without this each ssh and rsync call authenticates separately, which
# means a password prompt per step.
# --------------------------------------------------------------------------

SOCKET_DIR="$(mktemp -d "${TMPDIR:-/tmp}/dogear-ssh.XXXXXX")"
SOCKET="$SOCKET_DIR/cm"

SSH_OPTS=(
  -o ControlMaster=auto
  -o "ControlPath=$SOCKET"
  -o ControlPersist=120
)

cleanup() {
  ssh "${SSH_OPTS[@]}" -O exit "$TARGET" 2>/dev/null || true
  rm -rf "$SOCKET_DIR"
}
trap cleanup EXIT

remote() { ssh "${SSH_OPTS[@]}" "$TARGET" "$@"; }

info "Connecting to $TARGET"

# The first call authenticates and becomes the master; the rest are free.
remote true || die "Cannot reach $TARGET over SSH."

if ! ssh -o BatchMode=yes -o ConnectTimeout=5 "$TARGET" true 2>/dev/null; then
  warn "No SSH key on $TARGET — run: ./scripts/deploy.sh $TARGET --setup-keys"
fi

ok "Connected"

# --------------------------------------------------------------------------
# Restart only
# --------------------------------------------------------------------------

if [[ $RESTART_ONLY -eq 1 ]]; then
  info "Restarting $SERVICE_NAME"
  ssh "${SSH_OPTS[@]}" -t "$TARGET" \
    "sudo systemctl restart $SERVICE_NAME && sleep 1 && \
     systemctl is-active $SERVICE_NAME"
  exit 0
fi

# --------------------------------------------------------------------------
# Preflight, in a single round trip
# --------------------------------------------------------------------------

PREFLIGHT="$(remote bash -s <<'EOF'
python3 -c 'import sys; print("PY_OK" if sys.version_info >= (3,10) else "PY_OLD")' 2>/dev/null || echo PY_MISSING
python3 -c 'import venv' 2>/dev/null && echo VENV_OK || echo VENV_MISSING
command -v systemctl >/dev/null && echo SYSTEMD_OK || echo SYSTEMD_MISSING
EOF
)"

case "$PREFLIGHT" in
  *PY_MISSING*) die "python3 is not installed on $TARGET." ;;
  *PY_OLD*)     die "$TARGET has Python older than 3.10." ;;
esac

[[ "$PREFLIGHT" == *VENV_OK* ]] \
  || warn "python3-venv is missing. On the Pi: sudo apt install -y python3-venv"

[[ "$PREFLIGHT" == *SYSTEMD_OK* ]] \
  || warn "systemd not found on $TARGET; --install will not work."

ok "Remote has a usable Python"

# --------------------------------------------------------------------------
# Transfer
# --------------------------------------------------------------------------

EXCLUDES=(
  --exclude ".venv/"
  --exclude "__pycache__/"
  --exclude ".pytest_cache/"
  --exclude "dist/"
  --exclude "*.pyc"
  --exclude ".git/"
  --exclude ".DS_Store"
)

# The remote keeps its own bookmarks unless you explicitly send yours.
if [[ $WITH_DATA -eq 0 ]]; then
  EXCLUDES+=(--exclude "server/data/")
else
  warn "Sending server/data — this replaces the bookmarks already on $TARGET"
fi

RSYNC=(rsync -az --delete --human-readable
       -e "ssh -o ControlMaster=auto -o ControlPath=$SOCKET -o ControlPersist=120"
       "${EXCLUDES[@]}")

[[ $DRY_RUN -eq 1 ]] && RSYNC+=(--dry-run --itemize-changes)

info "Copying to $TARGET:$REMOTE_PATH"

remote "mkdir -p '$REMOTE_PATH'"
"${RSYNC[@]}" "$ROOT/" "$TARGET:$REMOTE_PATH/"

if [[ $DRY_RUN -eq 1 ]]; then
  ok "Dry run only, nothing was changed."
  exit 0
fi

remote "chmod +x '$REMOTE_PATH'/scripts/*.sh"
ok "Files copied"

# --------------------------------------------------------------------------
# Install
# --------------------------------------------------------------------------

if [[ $INSTALL -eq 0 ]]; then
  # If the service is already installed, new files on disk mean nothing
  # until it restarts — so do that rather than leaving stale code running.
  if remote "systemctl list-unit-files '$SERVICE_NAME.service' \
       --no-legend 2>/dev/null | grep -q ." ; then
    info "Service is installed — restarting it to pick up the new files"

    ssh "${SSH_OPTS[@]}" -t "$TARGET" \
      "sudo systemctl restart $SERVICE_NAME && sleep 1 && \
       systemctl is-active $SERVICE_NAME"

    ok "Restarted"
  else
    echo
    info "Copied but not installed yet. To finish:"
    echo "    ssh $TARGET"
    echo "    cd $REMOTE_PATH && ./scripts/install.sh --port $PORT"
  fi

  exit 0
fi

info "Installing the service"

# -t so sudo can prompt on the remote.
ssh "${SSH_OPTS[@]}" -t "$TARGET" \
  "cd '$REMOTE_PATH' && ./scripts/install.sh --port $PORT --name $SERVICE_NAME"

REMOTE_IP="$(remote "hostname -I 2>/dev/null | awk '{print \$1}'" || true)"
REMOTE_HOST="${TARGET#*@}"

echo
echo "${BOLD}Deployed.${OFF}"
[[ -n "$REMOTE_IP" ]] && echo "  Library      http://$REMOTE_IP:$PORT"
echo "  Or           http://$REMOTE_HOST:$PORT"
echo
echo "${DIM}  logs      ssh $TARGET journalctl -u $SERVICE_NAME -f"
echo "  restart   ./scripts/deploy.sh $TARGET --restart"
echo "  update    ./scripts/deploy.sh $TARGET --install${OFF}"
echo
echo "Point the extension at the address above in its settings."
