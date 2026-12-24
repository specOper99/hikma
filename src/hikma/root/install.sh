#!/bin/bash
# One-time install of Hikma's root helper, for the user who runs the dashboard.
#   sudo bash root/install.sh            (from the Hikma folder)
# Undo:  sudo rm /usr/local/sbin/hikma-root /etc/sudoers.d/hikma
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run with sudo: sudo bash $0"; exit 1; }
USER_NAME="${SUDO_USER:-}"
[ -n "$USER_NAME" ] && [ "$USER_NAME" != root ] || { echo "Run it with sudo from the account that runs the dashboard"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
install -o root -g root -m 0755 "$HERE/hikma-root" /usr/local/sbin/hikma-root
tmp=$(mktemp)
echo "$USER_NAME ALL=(root) NOPASSWD: /usr/local/sbin/hikma-root" > "$tmp"
visudo -cf "$tmp" >/dev/null
install -o root -g root -m 0440 "$tmp" /etc/sudoers.d/hikma
rm -f "$tmp"
sudo -u "$USER_NAME" sudo -n /usr/local/sbin/hikma-root status
echo "Installed for $USER_NAME. The dashboard can now manage chat models, updates and restarts."
