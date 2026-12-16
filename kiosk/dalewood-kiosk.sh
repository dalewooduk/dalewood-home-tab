#!/bin/bash
# Opens the dashboard full screen after each login, and again if the window closes.
# A mouse and a keyboard work. The pointer is hidden by the page, not by this script,
# so it can come back when the mouse moves.
#
# The menu add-on is loaded with --load-extension. Raspberry Pi OS uses Chromium,
# which still honours that. Branded Google Chrome (137 and newer) ignores it.

set -u
exec 9>/tmp/dalewood-kiosk.lock
if ! flock -n 9; then
  exit 0
fi

export HOME="${HOME:-/home/${USER}}"

# If the touch panel has come up taller than it is wide, turn it to landscape.
if command -v wlr-randr >/dev/null 2>&1; then
  sleep 1
  name=""
  wlr-randr 2>/dev/null | awk '
    /^[^ ]/ { out=$1 }
    /current/ && $1 ~ /x/ {
      split($1, a, "x")
      if (a[2]+0 > a[1]+0) print out
    }
  ' | while read -r output; do
    [ -n "$output" ] && wlr-randr --output "$output" --transform 90 || true
  done
fi

ready=0
for _ in $(seq 1 90); do
  if curl -fsS "http://127.0.0.1:8090/api/health" >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 1
done
if [ "$ready" -ne 1 ]; then
  echo "Dalewood Home Tab did not start. The screen will keep trying."
fi

browser=""
for candidate in chromium-browser chromium google-chrome google-chrome-stable; do
  if command -v "$candidate" >/dev/null 2>&1; then
    browser="$candidate"
    break
  fi
done
if [ -z "$browser" ]; then
  echo "Chromium is not installed, so the screen cannot open."
  exit 1
fi

# Logins live here, outside the installed program, so an update cannot wipe them.
# Do not use incognito, a guest session, or a temporary profile.
profile="${HOME}/.config/dalewood-home-tab/chromium"
mkdir -p "$profile"
ext="/opt/dalewood-home-tab/extension"

args=(
  --kiosk
  --start-fullscreen
  --no-first-run
  --disable-translate
  --disable-infobars
  --disable-session-crashed-bubble
  --disable-features=TranslateUI
  --check-for-update-interval=31536000
  --autoplay-policy=no-user-gesture-required
  --password-store=basic
  --overscroll-history-navigation=0
  --touch-events=enabled
  --user-data-dir="$profile"
  --load-extension="$ext"
  --disable-extensions-except="$ext"
)
# labwc and wayfire pass touches through Wayland. Chromium has to be told.
if [ -n "${WAYLAND_DISPLAY:-}" ]; then
  args+=(--ozone-platform=wayland --enable-features=UseOzonePlatform)
fi

while true; do
  "$browser" "${args[@]}" "http://127.0.0.1:8090/" || true
  sleep 2
done
