#!/usr/bin/env bash
# Download the Open Policy Agent binary for the optional OPA policy lane into .tools/ (ignored by git).
# Pinned version and checksum verification; nothing is installed system-wide.
set -euo pipefail
VERSION="${OPA_VERSION:-v1.4.2}"
DEST="$(cd "$(dirname "$0")/.." && pwd)/.tools"
mkdir -p "$DEST"
URL="https://github.com/open-policy-agent/opa/releases/download/${VERSION}/opa_linux_amd64_static"
curl -fsSL --retry 3 -o "$DEST/opa.tmp" "$URL"
curl -fsSL --retry 3 -o "$DEST/opa.sha256" "$URL.sha256"
echo "$(cut -d' ' -f1 "$DEST/opa.sha256")  $DEST/opa.tmp" | sha256sum -c - >/dev/null
mv "$DEST/opa.tmp" "$DEST/opa" && chmod +x "$DEST/opa" && rm -f "$DEST/opa.sha256"
"$DEST/opa" version | head -1
