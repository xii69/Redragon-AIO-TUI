#!/usr/bin/env bash
# Install redragon-aio for the current user (no root needed except for the
# optional udev rule / fan sensor driver step).
#
#   ./install.sh            interactive
#   ./install.sh -y         yes to everything
#   ./install.sh --no-setup --no-service
set -euo pipefail

YES=0 SETUP=1 SERVICE=1
for a in "$@"; do
  case "$a" in
    -y|--yes) YES=1 ;;
    --no-setup) SETUP=0 ;;
    --no-service) SERVICE=0 ;;
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
    *) echo "unknown option: $a" >&2; exit 2 ;;
  esac
done

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/redragon-aio"
BIN="$HOME/.local/bin"

ask() {  # ask "question" -> 0 for yes
  [[ $YES == 1 ]] && return 0
  read -r -p "$1 [Y/n] " r </dev/tty || true
  [[ -z "$r" || "$r" =~ ^[Yy] ]]
}

command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
python3 - <<'EOF' || { echo "Python 3.9 or newer is required" >&2; exit 1; }
import sys; sys.exit(sys.version_info < (3, 9))
EOF
python3 -c 'import curses' 2>/dev/null || { echo "Python is missing the curses module (install python3-curses / ncurses)" >&2; exit 1; }

echo "==> Installing to $DATA"
# stop a running service first so it picks up the new files
systemctl --user stop redragon-aio.service 2>/dev/null || true
rm -rf "$DATA/redragon_aio"
mkdir -p "$DATA" "$BIN"
cp -r "$SRC/redragon_aio" "$DATA/"
find "$DATA/redragon_aio" -name '__pycache__' -prune -exec rm -rf {} +

cat > "$BIN/redragon-aio" <<EOF
#!/bin/sh
PYTHONPATH="$DATA\${PYTHONPATH:+:\$PYTHONPATH}" exec python3 -m redragon_aio "\$@"
EOF
chmod +x "$BIN/redragon-aio"
echo "    command: $BIN/redragon-aio"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "    note: $BIN is not in your PATH; add it to use 'redragon-aio' directly" ;; esac

RUN="$BIN/redragon-aio"

if [[ $SETUP == 1 ]]; then
  echo
  echo "The screen's USB serial port is root-only by default, and motherboard fan"
  echo "speeds (pump / CPU fan) need a sensor driver. This step uses sudo to:"
  echo "  - install /etc/udev/rules.d/70-redragon-aio.rules (access for your login)"
  echo "  - load the nct6775 fan sensor driver at boot, if your board has that chip"
  if ask "Run it now?"; then "$RUN" setup || echo "    setup failed; run 'redragon-aio setup' later"; fi
fi

if [[ $SERVICE == 1 ]] && command -v systemctl >/dev/null; then
  echo
  if ask "Keep the screen updated in the background (systemd user service, starts at login)?"; then
    "$RUN" install-service || true
  fi
fi

echo
echo "Done. Open the dashboard with:  redragon-aio"
