#!/usr/bin/env bash
# ==============================================================================
#  ✦ Nexora — Desktop Setup Installer Entrypoint
#  https://github.com/AmanicX/nexora-linux
# ==============================================================================

set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" 2>/dev/null && pwd -P)"
exec bash "${SCRIPT_DIR}/bin/nexora-installer" "$@"
