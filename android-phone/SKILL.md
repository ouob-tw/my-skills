---
name: android-phone
description: "Use before running any adb command against the user's physical Android phone (not an emulator): connecting over Tailscale, checking screen and lock state, installing an APK (including the Xiaomi, Redmi and POCO USB-install prompt), unlocking it with the PIN from Bitwarden, and not disturbing what the user did not ask you to touch."
---

# Android phone over adb

Applies to the user's real phone. Emulators go through the `vm` skill.

`<serial>` / `S` below means `<ip>:5555`, the phone's Tailscale address. `scripts/` paths are relative to this skill's directory.

## Connect

1. `tailscale status`. If the phone is offline, ask the user to open Tailscale on it and stop.
2. `adb -s <ip>:5555 connect <ip>:5555`.
3. Pass `-s <serial>` on every adb command; host-guard rejects adb without it.

## Check state before acting

- `adb -s S shell dumpsys power | grep mWakefulness`: `Dozing` is the always-on display, not awake.
- `adb -s S shell dumpsys window | grep isKeyguardShowing`. It can still say `true` for a moment after unlocking; recheck or look at `uiautomator dump`.
- Lock screen and FLAG_SECURE apps screencap as black. Read the screen with `uiautomator dump` instead; its XML is the source of truth.

## Install an APK

Try `adb -s S install -r app.apk` first, even when the phone is locked (worked locked on 2026-12-18).

Xiaomi/Redmi/POCO (MIUI, HyperOS) show a "USB install" prompt from `com.miui.securitycenter` after the file is transferred, with 繼續安裝 and a ~10 s countdown 拒絕 (N). At zero it counts as refused and adb returns `INSTALL_FAILED_USER_RESTRICTED: Install canceled by user`, although nobody pressed anything.

1. Run `adb install` in the background (big files take 10+ s before the prompt appears).
2. In parallel run `scripts/install-tap.sh <serial>`. It polls `uiautomator dump` and taps the centre of the button's `bounds` (matches zh-TW, zh-CN and en text).
3. Leave "don't remind again after refusing" unchecked; checking it makes later installs fail silently.

If the prompt never appears, the developer option "Install via USB" is off. Only the phone's owner can turn it on (often needs SIM and Xiaomi account). `adb push` plus `pm install` hits the same limit. Report it; do not work around it.

## Unlock (only when UI work needs it)

Skip unlocking for installs and shell-only work. The PIN is in Bitwarden item `poco f5/f8 lockscreen password`; the agent unlocks it itself:

```
pd run --item "poco f5/f8 lockscreen password" --field password=PW -- scripts/unlock.sh <serial>
```

Each `pd run` needs the user's approval on the board unless whitelisted. The script wakes the screen, waits for the PIN pad (`keyguard_pin_view`), sends the digits as `input keyevent` via stdin so the PIN never shows in argv or output, then Enter, and checks `isKeyguardShowing=false`.

- One attempt per run. On failure stop and report; retries risk a lockout.
- `input text` before the PIN pad exists silently does nothing, hence the wait.
- Swiping up on the Xiaomi lock screen too far opens the app drawer; prefer KEYCODE_MENU.

## Typing and input methods

Typing tools such as Mobilerun Portal replace the default keyboard and do not restore it. Before starting note `settings get secure default_input_method`; set it back before handing the phone over.

## Stay in scope

- Touch only what the user authorised for this task.
- Never move or resize other apps' widgets or icons (2026-12-18: an agent resized a third-party widget by mistake). If you changed a size or position, restore it.
- Do not change system settings. Exception: put `default_input_method` back if a typing tool changed it.
