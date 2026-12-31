#!/bin/sh
# Start the camera helper and the dashboard. Settings live in /config.
set -eu

CONFIG_DIR="${DALEWOOD_CONFIG_DIR:-/config}"
mkdir -p "$CONFIG_DIR/bin"

export DALEWOOD_DOCKER="${DALEWOOD_DOCKER:-1}"
export DALEWOOD_HOST="${DALEWOOD_HOST:-0.0.0.0}"
export DALEWOOD_PORT="${DALEWOOD_PORT:-8090}"
export DALEWOOD_CONFIG="${DALEWOOD_CONFIG:-$CONFIG_DIR/config.json}"
export DALEWOOD_CAMERAS="${DALEWOOD_CAMERAS:-http://127.0.0.1:8787}"
export DALEWOOD_GO2RTC="${DALEWOOD_GO2RTC:-http://127.0.0.1:1984}"
export TZ="${TZ:-Europe/London}"

if [ -x /usr/local/bin/go2rtc ]; then
  cp /usr/local/bin/go2rtc "$CONFIG_DIR/bin/go2rtc"
  printf '1.10.0\n' > "$CONFIG_DIR/bin/VERSION"
  chmod 755 "$CONFIG_DIR/bin/go2rtc"
fi

CAM_PID=""
DASH_PID=""

stop() {
  if [ -n "$DASH_PID" ]; then
    kill "$DASH_PID" 2>/dev/null || true
  fi
  if [ -n "$CAM_PID" ]; then
    kill "$CAM_PID" 2>/dev/null || true
  fi
  wait 2>/dev/null || true
}

trap stop INT TERM

/usr/local/bin/dalewood-cameras --addr 127.0.0.1:8787 --config "$CONFIG_DIR/cameras.json" &
CAM_PID=$!

python3 -m dashboard &
DASH_PID=$!

while true; do
  if ! kill -0 "$DASH_PID" 2>/dev/null; then
    stop
    wait "$DASH_PID" || true
    exit 1
  fi
  if ! kill -0 "$CAM_PID" 2>/dev/null; then
    echo "The camera program stopped. Restarting it."
    /usr/local/bin/dalewood-cameras --addr 127.0.0.1:8787 --config "$CONFIG_DIR/cameras.json" &
    CAM_PID=$!
  fi
  sleep 2
done
