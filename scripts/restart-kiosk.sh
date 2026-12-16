#!/bin/bash
# Stop the dashboard window, clear Chromium's lock, and open one window.
# Usage: restart-kiosk.sh            (stop, then start if a desktop is running)
#        restart-kiosk.sh stop       (stop only)
set -u
mode="${1:-restart}"
here="$(cd "$(dirname "$0")" && pwd)"
kiosk="${here}/../kiosk/dalewood-kiosk.sh"

if [ "$(id -u)" -eq 0 ]; then
  target="${DALEWOOD_USER:-${SUDO_USER:-}}"
  if [ -z "$target" ] || [ "$target" = "root" ]; then
    target="$(ls /home 2>/dev/null | head -n 1 || true)"
  fi
  home_dir="$(getent passwd "$target" 2>/dev/null | cut -d: -f6)"
else
  target="${USER}"
  home_dir="${HOME}"
fi
profile="${home_dir}/.config/dalewood-home-tab/chromium"

if [ -n "$target" ]; then
  pkill -u "$target" -f 'kiosk/dalewood-kiosk.sh' 2>/dev/null || true
  pkill -u "$target" -f 'dalewood-home-tab/chromium' 2>/dev/null || true
  sleep 1
  pkill -9 -u "$target" -f 'dalewood-home-tab/chromium' 2>/dev/null || true
fi
if [ -n "$home_dir" ] && [ -d "$profile" ]; then
  rm -f "$profile/SingletonLock" "$profile/SingletonCookie" "$profile/SingletonSocket"
fi

if [ "$mode" = "stop" ]; then
  echo "Dashboard window stopped."
  exit 0
fi

if [ -z "$target" ] || [ -z "$home_dir" ] || [ ! -x "$kiosk" ]; then
  echo "The window was stopped. Reboot and the screen will open on its own."
  exit 0
fi
uid_n="$(id -u "$target")"
runtime="/run/user/${uid_n}"
if [ ! -S "$runtime/wayland-0" ] && [ ! -S "$runtime/wayland-1" ]; then
  echo "No desktop session yet. Reboot and the screen will open on its own."
  exit 0
fi
display="wayland-0"
if [ ! -S "$runtime/wayland-0" ]; then
  display="wayland-1"
fi
launch=(env HOME="$home_dir" XDG_RUNTIME_DIR="$runtime" WAYLAND_DISPLAY="$display" nohup "$kiosk")
if [ "$(id -u)" -eq 0 ]; then
  sudo -u "$target" "${launch[@]}" >/tmp/dalewood-kiosk.log 2>&1 &
else
  "${launch[@]}" >/tmp/dalewood-kiosk.log 2>&1 &
fi
echo "Opened one dashboard window."
