#!/usr/bin/env bash
# Starts the USB phone-scanner helper in the background (macOS / Linux). Safe to run again: a second copy exits at once.
cd "$(dirname "$0")/.." || exit 0
if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 was not found: scanning with a phone over USB is disabled."
  exit 0
fi
log=tools/phone_bridge.log
[[ -f "$log" && "$(wc -c < "$log")" -gt 1000000 ]] && mv -f "$log" "$log.1"
nohup python3 tools/phone_bridge.py >> "$log" 2>&1 &
disown 2>/dev/null || true
echo "Phone bridge running in the background (log: tools/phone_bridge.log). Stop it with tools/stop-phone-bridge.sh"
