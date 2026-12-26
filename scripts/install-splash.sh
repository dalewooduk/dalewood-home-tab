#!/bin/bash
# Install the Dalewood boot splash on a Raspberry Pi.
# Safe to run again. It does not touch dashboard settings.

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/assets/plymouth-splash.png"
THEME_DIR="/usr/share/plymouth/themes/pix"
DEST="$THEME_DIR/splash.png"

if [ ! -f "$SRC" ]; then
  echo "The Dalewood splash picture is missing."
  exit 0
fi

model="$(tr -d '\0' < /proc/device-tree/model 2>/dev/null || true)"
case "$model" in
  *"Raspberry Pi"*) ;;
  *)
    echo "Boot splash is only installed on a Raspberry Pi."
    exit 0
    ;;
esac

if [ ! -d /usr/share/plymouth ]; then
  echo "Plymouth is not installed, so the boot splash was left as it is."
  exit 0
fi

if [ "$(id -u)" -ne 0 ]; then
  if command -v sudo >/dev/null 2>&1; then
    exec sudo -n bash "$0" "$@"
  fi
  echo "Installing the boot splash needs sudo."
  exit 0
fi

mkdir -p "$THEME_DIR"
if [ ! -f "$DEST" ] || ! cmp -s "$SRC" "$DEST"; then
  cp "$SRC" "$DEST"
  chmod 644 "$DEST"
  echo "Dalewood boot splash installed."
else
  echo "Dalewood boot splash is already in place."
fi

config=""
for candidate in /boot/firmware/config.txt /boot/config.txt; do
  if [ -f "$candidate" ]; then
    config="$candidate"
    break
  fi
done
if [ -n "$config" ]; then
  if grep -Eq '^[[:space:]]*disable_splash=' "$config"; then
    sed -i 's/^[[:space:]]*disable_splash=.*/disable_splash=1/' "$config"
  else
    printf '\n# Dalewood Home Tab hides the rainbow splash.\ndisable_splash=1\n' >> "$config"
  fi
fi

cmdline=""
for candidate in /boot/firmware/cmdline.txt /boot/cmdline.txt; do
  if [ -f "$candidate" ]; then
    cmdline="$candidate"
    break
  fi
done
if [ -n "$cmdline" ]; then
  line="$(tr -d '\n' < "$cmdline")"
  for flag in quiet splash plymouth.ignore-serial-consoles logo.nologo vt.global_cursor_default=0; do
    case " $line " in
      *" $flag "*) ;;
      *) line="$line $flag" ;;
    esac
  done
  printf '%s\n' "$line" > "$cmdline"
fi
