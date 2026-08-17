#!/usr/bin/env bash
#
# Build the zip you upload to addons.mozilla.org, and lint it first.
#
#   ./scripts/package-extension.sh
#
# Produces dist/dogear-<version>.zip
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EXT_DIR="$ROOT/extension"
DIST_DIR="$ROOT/dist"

BOLD=$'\033[1m'; GREEN=$'\033[32m'; YELLOW=$'\033[33m'; OFF=$'\033[0m'

VERSION="$(grep -o '"version"[[:space:]]*:[[:space:]]*"[^"]*"' \
  "$EXT_DIR/manifest.json" | head -1 | cut -d'"' -f4)"

[[ -n "$VERSION" ]] || { echo "Could not read the version from manifest.json" >&2; exit 1; }

TARGET="$DIST_DIR/dogear-$VERSION.zip"

mkdir -p "$DIST_DIR"
rm -f "$TARGET"

# The icons are generated, so make sure they are present and current.
if command -v python3 >/dev/null && python3 -c "import PIL" 2>/dev/null; then
  python3 "$ROOT/scripts/make-icons.py" >/dev/null
  echo "${GREEN}==>${OFF} Icons regenerated"
fi

command -v zip >/dev/null || { echo "'zip' is not installed." >&2; exit 1; }

# Documentation is for us, not for the shipped add-on — STORE.md in
# particular contains the notes we send to reviewers.
( cd "$EXT_DIR" && zip -r -FS -q "$TARGET" . \
    -x '*.DS_Store' '*/.*' '.*' '*~' '*.zip' '*.md' )

echo "${GREEN}==>${OFF} Built ${BOLD}$TARGET${OFF} ($(du -h "$TARGET" | cut -f1))"

# web-ext catches most things AMO's automated validator would reject.
if command -v npx >/dev/null; then
  echo "${GREEN}==>${OFF} Linting with web-ext"

  if npx --yes web-ext lint --source-dir "$EXT_DIR" --warnings-as-errors=false; then
    echo "${GREEN}==>${OFF} Lint passed"
  else
    echo "${YELLOW}==>${OFF} web-ext reported problems — fix them before uploading"
    exit 1
  fi
else
  echo "${YELLOW}==>${OFF} npx not found; skipping the lint step."
  echo "    Install Node.js and re-run to validate before uploading."
fi

echo
echo "Upload $TARGET at:"
echo "  https://addons.mozilla.org/developers/addon/submit/distribution"
echo "See extension/STORE.md for the listing text to paste in."
