"""Tests for unlock_keyring.py.

Run from the skill folder:
  uv run --no-project --with jeepney --with pyyaml python -m unittest discover -s tests

FakeBusTests need no D-Bus. ThrowawayKeyringTests start a private D-Bus and a fresh
gnome-keyring-daemon under a temporary HOME, so they never touch the real login keyring;
they are skipped when dbus-run-session or gnome-keyring-daemon is missing.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/unlock_keyring.py'
spec = importlib.util.spec_from_file_location('unlock_keyring', SCRIPT)
uk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(uk)

PASSWORD = 'correct horse 電池'  # betterleaks:allow (test fixture, not a real password)


class FakeBus:
    """Answers like gnome-keyring: unlocks only with PASSWORD, can be told to fail calls."""

    def __init__(self, locked=True, lock_error=None, unlock_error=None, wrong_reply=None):
        self.locked = locked
        self.lock_error = lock_error
        self.unlock_error = unlock_error
        self.wrong_reply = wrong_reply or uk.BusError('org.freedesktop.DBus.Error.InvalidArgs')
        self.unlock_calls = []

    def is_locked(self, collection):
        assert collection == uk.LOGIN
        if self.lock_error:
            raise uk.BusError(self.lock_error)
        return self.locked

    def unlock(self, collection, password):
        self.unlock_calls.append(password)
        if self.unlock_error:
            raise uk.BusError(self.unlock_error)
        if password != PASSWORD.encode('utf-8'):
            raise self.wrong_reply
        self.locked = False


class FakeBusTests(unittest.TestCase):
    def run_tool(self, bus, environ=None):
        lines = []
        environ = {'KEYRING_PASSWORD': PASSWORD} if environ is None else environ
        code = uk.run(bus, 'KEYRING_PASSWORD', environ, out=lines.append)
        output = '\n'.join(lines)
        self.assertNotIn(PASSWORD, output)
        return code, output, environ

    def test_already_unlocked_needs_no_password(self):
        bus = FakeBus(locked=False)
        code, output, _ = self.run_tool(bus, environ={})
        self.assertEqual(code, uk.OK)
        self.assertIn('already unlocked', output)
        self.assertEqual(bus.unlock_calls, [])

    def test_unlocks_with_right_password_and_clears_variable(self):
        bus = FakeBus()
        code, output, environ = self.run_tool(bus)
        self.assertEqual(code, uk.OK)
        self.assertFalse(bus.locked)
        self.assertIn('Locked is now false', output)
        self.assertNotIn('KEYRING_PASSWORD', environ)

    def test_wrong_password(self):
        bus = FakeBus()
        code, output, _ = self.run_tool(bus, environ={'KEYRING_PASSWORD': 'nope-wrong'})  # betterleaks:allow
        self.assertEqual(code, uk.WRONG_PASSWORD)
        self.assertIn('still locked', output)
        self.assertNotIn('nope-wrong', output)

    def test_wrong_password_without_error_reply(self):
        bus = FakeBus()
        bus.unlock = lambda collection, password: None  # silently ignores the password
        code, _, _ = self.run_tool(bus)
        self.assertEqual(code, uk.WRONG_PASSWORD)

    def test_missing_password(self):
        for environ in ({}, {'KEYRING_PASSWORD': ''}):
            bus = FakeBus()
            code, output, _ = self.run_tool(bus, environ=environ)
            self.assertEqual(code, uk.NO_PASSWORD)
            self.assertIn('pd run', output)
            self.assertEqual(bus.unlock_calls, [])

    def test_custom_variable_name(self):
        lines = []
        code = uk.run(FakeBus(), 'MY_PW', {'MY_PW': PASSWORD}, out=lines.append)
        self.assertEqual(code, uk.OK)
        self.assertNotIn(PASSWORD, '\n'.join(lines))

    def test_unlock_timeout_still_rechecks_locked(self):
        bus = FakeBus()
        real_unlock = bus.unlock

        def slow_unlock(collection, password):
            real_unlock(collection, password)  # the daemon unlocked, but the reply was lost
            raise uk.BusError('org.freedesktop.DBus.Error.NoReply')
        bus.unlock = slow_unlock
        code, output, _ = self.run_tool(bus)
        self.assertEqual(code, uk.OK)
        self.assertIn('Locked is now false', output)

    def test_no_secret_service(self):
        code, output, _ = self.run_tool(FakeBus(lock_error='org.freedesktop.DBus.Error.ServiceUnknown'))
        self.assertEqual(code, uk.NO_SERVICE)
        self.assertIn('gnome-keyring-daemon', output)

    def test_no_login_collection(self):
        code, output, _ = self.run_tool(FakeBus(lock_error='org.freedesktop.DBus.Error.UnknownObject'))
        self.assertEqual(code, uk.NOT_GNOME)
        self.assertIn('No login collection', output)

    def test_not_gnome_keyring(self):
        code, output, _ = self.run_tool(FakeBus(unlock_error='org.freedesktop.DBus.Error.UnknownMethod'))
        self.assertEqual(code, uk.NOT_GNOME)
        self.assertIn('not GNOME keyring', output)

    def test_no_session_bus(self):
        env = {k: v for k, v in os.environ.items() if k != 'DBUS_SESSION_BUS_ADDRESS'}
        env['XDG_RUNTIME_DIR'] = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, env['XDG_RUNTIME_DIR'])
        try:
            import jeepney  # noqa: F401
        except ImportError:
            self.skipTest('jeepney not installed')
        result = subprocess.run([sys.executable, '-I', str(SCRIPT)], env=env, text=True, capture_output=True)
        self.assertEqual(result.returncode, uk.NO_SERVICE, result.stderr)
        self.assertIn('Cannot talk to the session D-Bus', result.stdout)

    def test_password_not_accepted_as_argument(self):
        import contextlib
        import io
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            uk.main(['--password', 'x'])


class SkillFrontmatterTests(unittest.TestCase):
    def test_frontmatter_is_valid_yaml(self):
        try:
            import yaml
        except ImportError:
            self.skipTest('pyyaml not installed')
        text = (SCRIPT.parents[1] / 'SKILL.md').read_text(encoding='utf-8')
        self.assertTrue(text.startswith('---\n'))
        meta = yaml.safe_load(text.split('---\n', 2)[1])
        self.assertEqual(meta['name'], 'gnome-keyring-unlock')
        self.assertIsInstance(meta['description'], str)
        self.assertIn('git push', meta['description'])
        self.assertLessEqual(len(meta['description']), 1024)


# Runs inside a private bus: creates a login keyring with a known password, locks it, then
# drives the script through missing / wrong / right password. Prints markers the test checks.
HARNESS = textwrap.dedent('''
    set -u
    case "$DBUS_SESSION_BUS_ADDRESS" in "$PARENT_BUS"|"") echo "UNSAFE_BUS"; exit 99;; esac
    case "$HOME" in /tmp/*|"$TMPDIR"/*) ;; *) echo "UNSAFE_HOME"; exit 99;; esac
    printf %s "$TEST_PW" | gnome-keyring-daemon --unlock --components=secrets >/dev/null
    run() { "$PY" -I "$SCRIPT"; echo "EXIT=$?"; }
    run
    "$PY" -I -c "
    from jeepney import DBusAddress, new_method_call
    from jeepney.io.blocking import open_dbus_connection
    c = open_dbus_connection(bus='SESSION')
    a = DBusAddress('/org/freedesktop/secrets', bus_name='org.freedesktop.secrets',
                    interface='org.freedesktop.Secret.Service')
    c.send_and_get_reply(new_method_call(a, 'Lock', 'ao', (['/org/freedesktop/secrets/collection/login'],)))
    "
    run
    KEYRING_PASSWORD=wrong-password run
    KEYRING_PASSWORD="$TEST_PW" run
    run
''')


@unittest.skipUnless(shutil.which('dbus-run-session') and shutil.which('gnome-keyring-daemon'),
                     'needs dbus-run-session and gnome-keyring-daemon')
class ThrowawayKeyringTests(unittest.TestCase):
    def test_lock_unlock_cycle_on_private_bus(self):
        try:
            import jeepney  # noqa: F401
        except ImportError:
            self.skipTest('jeepney not installed')
        with tempfile.TemporaryDirectory(dir='/tmp') as home:
            run_dir = Path(home) / 'run'
            run_dir.mkdir(mode=0o700)
            env = {
                'PATH': os.environ['PATH'], 'HOME': home, 'TMPDIR': '/tmp',
                'XDG_DATA_HOME': f'{home}/data', 'XDG_CONFIG_HOME': f'{home}/config',
                'XDG_RUNTIME_DIR': str(run_dir),
                'PARENT_BUS': os.environ.get('DBUS_SESSION_BUS_ADDRESS', 'none'),
                'PY': sys.executable, 'SCRIPT': str(SCRIPT), 'TEST_PW': PASSWORD,
            }
            result = subprocess.run(['dbus-run-session', '--', 'bash', '-c', HARNESS], env=env,
                                    text=True, capture_output=True, timeout=120)
        out = result.stdout
        self.assertNotIn('UNSAFE', out)
        self.assertNotIn(PASSWORD, out + result.stderr)
        self.assertNotIn('wrong-password', out + result.stderr)
        exits = [line for line in out.splitlines() if line.startswith('EXIT=')]
        # unlocked at start, locked without password, wrong password, right password, unlocked again
        self.assertEqual(exits, ['EXIT=0', 'EXIT=4', 'EXIT=1', 'EXIT=0', 'EXIT=0'], out + result.stderr)
        self.assertIn('Locked is now false', out)


if __name__ == '__main__':
    unittest.main()
