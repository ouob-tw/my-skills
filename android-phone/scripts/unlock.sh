#!/bin/bash
# Unlock the phone once. PIN comes from env PW (inject with `pd run --field password=PW`).
# Usage: pd run --item "<item>" --field password=PW -- scripts/unlock.sh <serial>
# One attempt only: on failure it stops so the lockout counter is not burned.
set -u
S="${1:?usage: unlock.sh <serial>}"
[ -n "${PW:-}" ] || { echo "PW not set"; exit 2; }
case "$PW" in *[!0-9]*) echo "PIN must be digits only"; exit 2;; esac
F=/sdcard/ui_unlock.xml
trap 'adb -s "$S" shell rm -f "$F" >/dev/null 2>&1' EXIT
sh() { adb -s "$S" shell "$@"; }
kg() { sh dumpsys window | grep -o 'isKeyguardShowing=[a-z]*' | head -1; }

[ "$(kg)" = "isKeyguardShowing=false" ] && { echo "already unlocked"; exit 0; }

# 1. wake until fully Awake (Dozing = always-on display)
for _ in $(seq 1 8); do
  sh dumpsys power | grep -q 'mWakefulness=Awake' && break
  sh input keyevent KEYCODE_WAKEUP; sh input keyevent KEYCODE_MENU; sleep 0.8
done
sh dumpsys power | grep -q 'mWakefulness=Awake' || { echo "could not wake screen"; exit 1; }

# 2. wait for the PIN pad; typing before it exists silently fails
ready=0
for _ in $(seq 1 10); do
  sh rm -f "$F" >/dev/null 2>&1
  if sh uiautomator dump "$F" >/dev/null 2>&1 && sh cat "$F" | grep -q 'keyguard_pin_view'; then ready=1; break; fi
  sh input keyevent KEYCODE_MENU; sleep 0.7
done
[ "$ready" = 1 ] || { echo "PIN pad not shown"; exit 1; }

# 3. digits as keyevents through stdin: PIN never appears in argv or output
cmds=""
for ((i=0;i<${#PW};i++)); do cmds+="input keyevent KEYCODE_${PW:$i:1}; "; done
printf '%s input keyevent KEYCODE_ENTER\n' "$cmds" | adb -s "$S" shell >/dev/null 2>&1
# 4. verify: poll the state only, never re-enter the PIN
r=""
for _ in $(seq 1 6); do
  sleep 1
  r=$(kg)
  [ "$r" = "isKeyguardShowing=false" ] && break
done
echo "$r"
[ "$r" = "isKeyguardShowing=false" ] || { echo "unlock failed; stop, do not retry"; exit 1; }
