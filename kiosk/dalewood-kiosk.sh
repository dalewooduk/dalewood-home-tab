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

wake_backlight() {
  # A crashed or restarted window must never leave the Touch Display stuck black.
  if curl -fsS --max-time 2 -X POST "http://127.0.0.1:8090/api/system/wake" >/dev/null 2>&1; then
    return 0
  fi
  if command -v brightnessctl >/dev/null 2>&1; then
    brightnessctl set 80% >/dev/null 2>&1 || sudo -n brightnessctl set 80% >/dev/null 2>&1 || true
  fi
  for device in /sys/class/backlight/*/brightness; do
    [ -w "$device" ] || continue
    max_file="$(dirname "$device")/max_brightness"
    max=255
    if [ -r "$max_file" ]; then
      max="$(cat "$max_file" 2>/dev/null || echo 255)"
    fi
    level=$(( max * 80 / 100 ))
    [ "$level" -lt 1 ] && level=1
    echo "$level" > "$device" 2>/dev/null || true
  done
}

keep_display_awake() {
  # Stop the desktop blanker / DPMS from powering down the DSI panel.
  # Do not force a Chromium platform flag: that has broken Wayland touch.
  if [ -n "${DISPLAY:-}" ] && command -v xset >/dev/null 2>&1; then
    xset s off >/dev/null 2>&1 || true
    xset s noblank >/dev/null 2>&1 || true
    xset -dpms >/dev/null 2>&1 || true
  fi
  if command -v wlopm >/dev/null 2>&1; then
    wlopm --on '*' >/dev/null 2>&1 || true
  fi
  if command -v wlr-randr >/dev/null 2>&1; then
    wlr-randr 2>/dev/null | awk '/^[^[:space:]]/ { print $1 }' | while read -r output; do
      [ -n "$output" ] && wlr-randr --output "$output" --on >/dev/null 2>&1 || true
    done
  fi
  for dpms in /sys/class/drm/card*-DSI-*/dpms /sys/class/drm/card*-HDMI-A-*/dpms; do
    [ -w "$dpms" ] && echo on > "$dpms" 2>/dev/null || true
  done
}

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
  wake_backlight
  keep_display_awake
  exit 1
fi

wake_backlight
keep_display_awake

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
  --check-for-update-interval=31536000
  --autoplay-policy=no-user-gesture-required
  --password-store=basic
  --overscroll-history-navigation=0
  --touch-events=enabled
  --renderer-process-limit=1
  --enable-low-end-device-mode
  --enable-gpu-rasterization
  --disable-gpu-shader-disk-cache
  --disk-cache-size=16777216
  --media-cache-size=8388608
  --js-flags=--max-old-space-size=128
  --disable-features=Translate,TranslateUI,MediaRouter,OptimizationHints,InterestFeedContentSuggestions,BackForwardCache
  --user-data-dir="$profile"
  --load-extension="$ext"
  --disable-extensions-except="$ext"
)

fails=0
while [ "$fails" -lt 4 ]; do
  wake_backlight
  keep_display_awake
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
  wake_backlight
  sleep $((15 * fails))
done
wake_backlight
keep_display_awake
echo "Stopped opening the window. The Pi is left usable. From another computer, update, then reboot."
exit 1
