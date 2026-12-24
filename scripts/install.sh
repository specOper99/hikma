#!/bin/bash
# Install Hikma for the current user from this checkout (no root needed):
#   - a `hikma` command in ~/.local/bin
#   - a starter config at ~/.config/hikma/config.toml (kept if it exists)
#   - the dashboard as a user service that starts at login and at boot
# The work is done by `hikma install`, which a pip or pipx install uses too.
# Then, once and optionally, `sudo bash root/install.sh` for model management, updates and restarts.
set -euo pipefail
HIKMA_DIR="$(cd "$(dirname "$0")/.." && pwd)"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Hikma needs Python 3.11 or newer"; exit 1; }
exec python3 "$HIKMA_DIR/bin/hikma" install "$@"
