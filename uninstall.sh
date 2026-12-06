#!/usr/bin/env bash
# Remove redragon-aio.   ./uninstall.sh [--purge]   (--purge also removes your config)
set -uo pipefail

DATA="${XDG_DATA_HOME:-$HOME/.local/share}/redragon-aio"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}/redragon-aio"
UNIT="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/redragon-aio.service"

systemctl --user disable --now redragon-aio.service 2>/dev/null
rm -f "$UNIT"
systemctl --user daemon-reload 2>/dev/null
rm -rf "$DATA" "$HOME/.local/bin/redragon-aio"
[[ "${1:-}" == "--purge" ]] && rm -rf "$CONF"
echo "Removed the program and the user service."

if [[ -e /etc/udev/rules.d/70-redragon-aio.rules || -e /etc/modules-load.d/redragon-aio-sensors.conf ]]; then
  read -r -p "Also remove the udev rule and fan driver autoload from /etc (sudo)? [y/N] " r </dev/tty || true
  if [[ "$r" =~ ^[Yy] ]]; then
    sudo rm -f /etc/udev/rules.d/70-redragon-aio.rules /etc/modules-load.d/redragon-aio-sensors.conf
    sudo udevadm control --reload
    echo "Removed system files."
  fi
fi
