#!/bin/bash
# Install Hikma for the current user (no root needed):
#   - a `hikma` command in ~/.local/bin
#   - a starter config at ~/.config/hikma/config.toml (kept if it exists)
#   - the dashboard as a user service that starts at login and at boot
# Then, once and optionally, `sudo bash root/install.sh` for model management, updates and restarts.
set -euo pipefail
HIKMA_DIR="$(cd "$(dirname "$0")/.." && pwd)"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Hikma needs Python 3.11 or newer"; exit 1; }

mkdir -p ~/.local/bin ~/.config/hikma ~/.config/systemd/user
ln -sf "$HIKMA_DIR/bin/hikma" ~/.local/bin/hikma
if [ ! -f ~/.config/hikma/config.toml ]; then
  cp "$HIKMA_DIR/hikma.example.toml" ~/.config/hikma/config.toml
  echo "Created ~/.config/hikma/config.toml; review it before you start."
fi
sed "s#@HIKMA_DIR@#$HIKMA_DIR#g" "$HIKMA_DIR/packaging/systemd/hikma.service" > ~/.config/systemd/user/hikma.service
systemctl --user daemon-reload
systemctl --user enable --now hikma.service
loginctl enable-linger "$USER" 2>/dev/null || echo "Note: run 'sudo loginctl enable-linger $USER' so Hikma starts at boot without a login."
echo
echo "Hikma is running: http://127.0.0.1:$(python3 -c 'import sys; sys.path.insert(0, "'"$HIKMA_DIR"'/src"); from hikma.config import DASH_PORT; print(DASH_PORT)')"
echo "Command line: hikma status   ·   help: hikma help"
