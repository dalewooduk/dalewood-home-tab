#!/bin/bash
# The same update as: dalewood-home-tab update
# systemd starts this on its own, so it keeps going when the dashboard restarts.
# Settings and the browser profile are not touched.
set -u
status_dir=/var/lib/dalewood-home-tab
status="$status_dir/update-status.json"
mkdir -p "$status_dir"
chmod 755 "$status_dir"

write_status() {
  DALEWOOD_UPDATE_STATE="$1" DALEWOOD_UPDATE_ERROR="$2" python3 - "$status" << 'PY'
import json, os, sys
path = sys.argv[1]
json.dump({"state": os.environ.get("DALEWOOD_UPDATE_STATE", "error"), "error": os.environ.get("DALEWOOD_UPDATE_ERROR", "")[:200]}, open(path, "w", encoding="utf-8"))
PY
  chmod 644 "$status" 2>/dev/null || true
}

user="${DALEWOOD_USER:-}"
if [ -z "$user" ] || [ "$user" = "root" ]; then
  write_status error "The update does not know which account to use."
  exit 1
fi
for group in input video; do
  if getent group "$group" >/dev/null 2>&1; then
    usermod -aG "$group" "$user" >/dev/null 2>&1 || true
  fi
done
if [ ! -x /usr/local/bin/dalewood-home-tab ]; then
  write_status error "Dalewood Home Tab is not installed on this Pi."
  exit 1
fi

write_status running ""
log=$(sudo -u "$user" /usr/local/bin/dalewood-home-tab update 2>&1) || {
  line=$(printf '%s\n' "$log" | tail -n 1)
  write_status error "${line:-The update did not finish. This Pi is still on the old version.}"
  exit 1
}
if [ -x /opt/dalewood-home-tab/scripts/install-splash.sh ]; then
  bash /opt/dalewood-home-tab/scripts/install-splash.sh >/dev/null 2>&1 || true
fi
write_status ok ""
