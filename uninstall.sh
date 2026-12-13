#!/bin/bash
# Removes Dalewood Home Tab from this Pi.
# Your settings are kept unless you add --remove-settings.
# The Eufy login in the browser is kept unless you add --forget-logins.

set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Removing Dalewood Home Tab needs your password."
  exec sudo bash "$0" "$@"
fi

TARGET_USER="${SUDO_USER:-}"
if [ -z "$TARGET_USER" ] || [ "$TARGET_USER" = "root" ]; then
  TARGET_USER="$(ls /home 2>/dev/null | head -n 1 || true)"
fi
TARGET_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6 || true)"

echo "Stopping Dalewood Home Tab."
systemctl disable --now dalewood-home-tab.service 2>/dev/null || true
systemctl disable --now dalewood-cameras.service 2>/dev/null || true
rm -f /etc/systemd/system/dalewood-home-tab.service /etc/systemd/system/dalewood-cameras.service
systemctl daemon-reload || true

rm -f /etc/sudoers.d/dalewood-home-tab /etc/udev/rules.d/99-dalewood-backlight.rules

if [ -n "$TARGET_HOME" ] && [ -d "$TARGET_HOME" ]; then
  if [ -f "$TARGET_HOME/.config/labwc/autostart" ]; then
    sed -i '/dalewood-kiosk\.sh/d' "$TARGET_HOME/.config/labwc/autostart" || true
  fi
  rm -f "$TARGET_HOME/.config/autostart/dalewood-kiosk.desktop"
fi

forget=0
wipe=0
speaker=0
for arg in "$@"; do
  case "$arg" in
    --forget-logins) forget=1 ;;
    --remove-settings) wipe=1 ;;
    --remove-speaker) speaker=1 ;;
  esac
done

if [ "$forget" -eq 1 ] && [ -n "$TARGET_HOME" ]; then
  echo "Forgetting the browser login (including Eufy)."
  rm -rf "$TARGET_HOME/.config/dalewood-home-tab/chromium"
fi
if [ "$wipe" -eq 1 ] && [ -n "$TARGET_HOME" ]; then
  echo "Deleting the settings file, including camera passwords and Spotify."
  rm -rf "$TARGET_HOME/.config/dalewood-home-tab"
fi
if [ "$speaker" -eq 1 ]; then
  systemctl disable --now raspotify 2>/dev/null || true
  apt-get remove -y raspotify 2>/dev/null || true
fi

rm -rf /opt/dalewood-home-tab

echo ""
echo "Dalewood Home Tab has been removed."
if [ "$wipe" -eq 0 ]; then
  echo "Your settings are still on the Pi, in ${TARGET_HOME:-the home folder}/.config/dalewood-home-tab"
  echo "Run this again with --remove-settings if you want those deleted too."
fi
echo "Screen blanking was turned off during install. You can turn it back on in Raspberry Pi Configuration if you want the screen to go black by itself."
echo "The Spotify speaker was left in place. Add --remove-speaker if you want that removed as well."
