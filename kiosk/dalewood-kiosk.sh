#!/bin/bash
# One full-screen window for the dashboard.
# Logins stay in the home folder. This script does not use incognito or a guest profile.
# If the window dies straight away it waits, then gives up, so a 1 GB Pi is not flooded
# with new Chromium processes.

set -u
exec 9>/tmp/dalewood-kiosk.lock
if ! flock -n 9; then
  exit 0
fi

export HOME="${HOME:-/home/${USER}}"

if command -v wlr-randr >/dev/null 2>&1; then
  sleep 1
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
  if curl -fsS --max-time 2 "http://127.0.0.1:8090/api/health" >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 1
done
if [ "$ready" -ne 1 ]; then
  echo "Dalewood Home Tab did not start. Not opening a browser."
  exit 1
fi

browser=""
# Prefer the Raspberry Pi Chromium wrapper. It already sets Wayland and touch.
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

profile="${HOME}/.config/dalewood-home-tab/chromium"
mkdir -p "$profile"
# A crashed window leaves a lock. A new Chromium then exits at once and this script
# would start another. Remove only the lock files, never the profile itself.
rm -f "$profile/SingletonLock" "$profile/SingletonCookie" "$profile/SingletonSocket"

if pgrep -f "user-data-dir=${profile}" >/dev/null 2>&1; then
  echo "The dashboard window is already open."
  exit 0
fi

ext="/opt/dalewood-home-tab/extension"
# Flags chosen for a 1 GB Pi. GPU drawing stays on.
# 128 MB of JavaScript heap. 96 MB made the collector stutter. Two renderers still fit.
# Do not force a Wayland platform flag. The Pi's Chromium wrapper already
# selects Wayland, and forcing that flag stopped touch.
# --touch-events=enabled keeps taps and finger-drags. Do not disable touch
# scrolling, and do not add a platform flag of our own.
args=(
  --kiosk
  --start-fullscreen
  --no-first-run
  --disable-sync
  --disable-translate
  --disable-infobars
  --disable-session-crashed-bubble
  --disable-background-networking
  --disable-component-update
  --disable-features=Translate,TranslateUI,MediaRouter,OptimizationHints,InterestFeedContentSuggestions
  --check-for-update-interval=31536000
  --autoplay-policy=no-user-gesture-required
  --password-store=basic
  --overscroll-history-navigation=0
  --touch-events=enabled
  --renderer-process-limit=2
  --enable-low-end-device-mode
  --enable-gpu-rasterization
  --disable-gpu-shader-disk-cache
  --disk-cache-size=33554432
  --media-cache-size=33554432
  --js-flags=--max-old-space-size=128
  --user-data-dir="$profile"
  --load-extension="$ext"
  --disable-extensions-except="$ext"
)

fails=0
while [ "$fails" -lt 4 ]; do
  start=$(date +%s)
  "$browser" "${args[@]}" "http://127.0.0.1:8090/" &
  cpid=$!
  echo 500 > "/proc/${cpid}/oom_score_adj" 2>/dev/null || true
  wait "$cpid" || true
  ran=$(( $(date +%s) - start ))
  if [ "$ran" -ge 30 ]; then
    fails=0
    sleep 5
    continue
  fi
  fails=$((fails + 1))
  echo "The window closed after ${ran} seconds (attempt ${fails}). Waiting so the Pi can recover."
  sleep $((15 * fails))
done
echo "Stopped opening the window. The Pi is left usable. From another computer, update, then reboot."
exit 1
