"""Unlock a locked macOS screen over VNC and keep the VNC session open.

macOS locks the screen again as soon as the VNC session that unlocked it ends, so this script
stays connected until it is stopped (SIGTERM / Ctrl+C) or HOLD seconds pass.

Environment:
  VNC_SERVER  vncdotool server string, e.g. localhost::5901 (an SSH tunnel to the Mac's 5900)
  MAC_USER    macOS account name (Screen Sharing accepts the account login, no separate VNC password)
  MAC_PW      that account's password
  HOLD        optional upper limit in seconds, default 1800

Prints one line when the password was sent and one line when the session closes.
"""
import os
import signal
import sys
import time

from vncdotool import api

KEY_INTERVAL = 0.15  # typing the whole string at once drops characters on the lock screen


def stop(_signum, _frame):
    raise SystemExit(0)


def main():
    for name in ('VNC_SERVER', 'MAC_USER', 'MAC_PW'):
        if not os.environ.get(name):
            print(f'missing {name}', file=sys.stderr)
            return 2
    hold = float(os.environ.get('HOLD', '1800'))
    signal.signal(signal.SIGTERM, stop)
    client = api.connect(os.environ['VNC_SERVER'], username=os.environ['MAC_USER'], password=os.environ['MAC_PW'])
    try:
        for ch in os.environ['MAC_PW']:
            client.keyPress(ch)
            time.sleep(KEY_INTERVAL)
        time.sleep(0.5)
        client.keyPress('return')  # 'enter' does not submit the lock screen
        print('password sent; holding the VNC session open', flush=True)
        time.sleep(hold)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        client.disconnect()
        api.shutdown()
        print('VNC session closed; the Mac locks again', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
