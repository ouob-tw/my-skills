#!/bin/bash
# Tap the Xiaomi "USB install" confirm button while `adb install` runs in another shell.
# Usage: install-tap.sh <serial>   (serial like 100.64.0.2:5555)
# Polls uiautomator ~every 0.5s for up to 60s wall clock; exits 0 once the dialog was tapped and is gone.
set -u
S="${1:?usage: install-tap.sh <serial>}"
F=/sdcard/ui_tap.xml
TEXT_RE='text="(繼續安裝|继续安装|Continue install(ation)?|Continue)"'
trap 'adb -s "$S" shell rm -f "$F" >/dev/null 2>&1' EXIT
tapped=0
SECONDS=0
while [ "$SECONDS" -lt 60 ]; do
  adb -s "$S" shell rm -f "$F" >/dev/null 2>&1
  node=""
  if adb -s "$S" shell uiautomator dump "$F" >/dev/null 2>&1; then
    node=$(adb -s "$S" shell cat "$F" 2>/dev/null | grep -oE "<node[^>]*>" \
      | grep 'package="com.miui.securitycenter"' | grep -E "$TEXT_RE" | head -1)
  fi
  if [ -n "$node" ]; then
    read -r x1 y1 x2 y2 <<<"$(echo "$node" | grep -o 'bounds="[^"]*"' | grep -o '[0-9]*' | tr '\n' ' ')"
    if [ -z "${y2:-}" ]; then echo "could not parse bounds"; exit 1; fi
    adb -s "$S" shell input tap $(( (x1+x2)/2 )) $(( (y1+y2)/2 ))
    echo "tapped at $(( (x1+x2)/2 )),$(( (y1+y2)/2 ))"
    tapped=$((tapped+1)); [ "$tapped" -ge 3 ] && exit 0
    sleep 1
  elif [ "$tapped" -gt 0 ]; then
    echo "dialog gone"; exit 0
  fi
  sleep 0.4
done
[ "$tapped" -gt 0 ] || { echo "no install dialog seen"; exit 1; }
