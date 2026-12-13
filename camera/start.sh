#!/usr/bin/env bash
# Double-click equivalent for Mac and Linux. Leave this window open.
cd "$(dirname "$0")"
if ! command -v go >/dev/null 2>&1; then
  echo "Go is not installed. See the README, section Installing Go."
  exit 1
fi
exec go run ./cmd/dalewood "$@"
