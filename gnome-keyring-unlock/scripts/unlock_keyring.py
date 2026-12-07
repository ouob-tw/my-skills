"""Unlock the GNOME keyring login collection with a password taken from an environment variable.

Run:  uv run --no-project --with jeepney python -I unlock_keyring.py [--env-var NAME]

The password is read only from the environment (default KEYRING_PASSWORD), removed from this
process's environment right after reading, and never printed or written anywhere.

Exit codes:
  0  unlocked now, or already unlocked
  1  wrong password (still locked after the attempt)
  2  no session bus or no secret service on it
  3  secret service is not GNOME keyring, or it has no login collection
  4  keyring is locked and the password variable is missing or empty
"""

import argparse
import os
import sys

SERVICE = 'org.freedesktop.secrets'
SERVICE_PATH = '/org/freedesktop/secrets'
SERVICE_IFACE = 'org.freedesktop.Secret.Service'
COLLECTION_IFACE = 'org.freedesktop.Secret.Collection'
GNOME_IFACE = 'org.gnome.keyring.InternalUnsupportedGuiltRiddenInterface'
LOGIN = '/org/freedesktop/secrets/collection/login'

OK, WRONG_PASSWORD, NO_SERVICE, NOT_GNOME, NO_PASSWORD = 0, 1, 2, 3, 4

# D-Bus error names that mean "nobody is serving org.freedesktop.secrets".
NO_SERVICE_ERRORS = {
    'org.freedesktop.DBus.Error.ServiceUnknown',
    'org.freedesktop.DBus.Error.NameHasNoOwner',
    'org.freedesktop.DBus.Error.Spawn.ServiceNotFound',
    'org.freedesktop.DBus.Error.Spawn.ExecFailed',
    'org.freedesktop.DBus.Error.Spawn.ChildExited',
}
# Errors that mean the object or method is not there: not GNOME keyring, or no login collection.
MISSING_ERRORS = {
    'org.freedesktop.DBus.Error.UnknownMethod',
    'org.freedesktop.DBus.Error.UnknownInterface',
    'org.freedesktop.DBus.Error.UnknownObject',
    'org.freedesktop.DBus.Error.UnknownProperty',
    'org.freedesktop.Secret.Error.NoSuchObject',
}


class BusError(Exception):
    """A D-Bus error reply; `name` is the D-Bus error name."""

    def __init__(self, name):
        super().__init__(name)
        self.name = name


class NoBus(Exception):
    """The session bus could not be reached."""


class JeepneyBus:
    """The three secret-service calls this tool needs, over the real session bus."""

    def __init__(self):
        from jeepney.io.blocking import open_dbus_connection
        try:
            self.conn = open_dbus_connection(bus='SESSION')
        except Exception as exc:  # missing DBUS_SESSION_BUS_ADDRESS, dead socket, auth failure
            raise NoBus(type(exc).__name__) from None

    def _call(self, msg):
        from jeepney import DBusErrorResponse
        from jeepney.wrappers import unwrap_msg
        try:
            reply = self.conn.send_and_get_reply(msg, timeout=30)
        except (OSError, EOFError) as exc:  # TimeoutError, dropped connection
            raise NoBus(type(exc).__name__) from None
        try:
            return unwrap_msg(reply)
        except DBusErrorResponse as exc:
            raise BusError(exc.name) from None

    def is_locked(self, collection):
        from jeepney import DBusAddress, Properties
        addr = DBusAddress(collection, bus_name=SERVICE, interface=COLLECTION_IFACE)
        (_sig, value), = self._call(Properties(addr).get('Locked'))
        return bool(value)

    def unlock(self, collection, password):
        from jeepney import DBusAddress, new_method_call
        service = DBusAddress(SERVICE_PATH, bus_name=SERVICE, interface=SERVICE_IFACE)
        _output, session = self._call(new_method_call(service, 'OpenSession', 'sv', ('plain', ('s', ''))))
        gnome = DBusAddress(SERVICE_PATH, bus_name=SERVICE, interface=GNOME_IFACE)
        secret = (session, b'', password, 'text/plain')
        self._call(new_method_call(gnome, 'UnlockWithMasterPassword', 'o(oayays)', (collection, secret)))

    def close(self):
        self.conn.close()


TIMEOUT_ERRORS = {'org.freedesktop.DBus.Error.NoReply', 'org.freedesktop.DBus.Error.TimedOut'}


class Failed(Exception):
    """Stop with this exit code and message."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def check_locked(bus):
    """Read Locked on the login collection; turn known D-Bus errors into Failed."""
    try:
        return bus.is_locked(LOGIN)
    except BusError as err:
        if err.name in NO_SERVICE_ERRORS | TIMEOUT_ERRORS:
            raise Failed(NO_SERVICE, f'No secret service answered ({err.name}). '
                         'Is gnome-keyring-daemon running in this login session?') from None
        if err.name in MISSING_ERRORS:
            raise Failed(NOT_GNOME, f'No login collection on the secret service ({err.name}). '
                         'It may not be GNOME keyring, or the login keyring was never created.') from None
        raise


def try_unlock(bus, secret):
    """Send the unlock request. Errors other than "not GNOME keyring" are left to the Locked recheck."""
    try:
        bus.unlock(LOGIN, secret)
    except BusError as err:
        if err.name in NO_SERVICE_ERRORS:
            raise Failed(NO_SERVICE, f'No secret service answered while unlocking ({err.name}).') from None
        if err.name in MISSING_ERRORS:
            raise Failed(NOT_GNOME, f'The secret service is not GNOME keyring ({err.name}); '
                         'this tool only works with gnome-keyring-daemon.') from None
        # gnome-keyring answers a wrong password with an error reply; a timeout may still have
        # unlocked. Either way the Locked recheck decides.


def run(bus, env_var, environ, out=print):
    try:
        return _run(bus, env_var, environ, out)
    except Failed as stop:
        out(stop.message)
        return stop.code


def _run(bus, env_var, environ, out):
    if not check_locked(bus):
        out('The login keyring is already unlocked. Nothing to do.')
        return OK

    password = environ.pop(env_var, '')
    if not password:
        out(f'The login keyring is locked and ${env_var} is empty or unset. '
            f'Run this under `pd run ... --field password={env_var}`.')
        return NO_PASSWORD
    try_unlock(bus, password.encode('utf-8'))
    if check_locked(bus):
        out('Unlock failed: the login keyring is still locked. The password is probably wrong; '
            'check you picked the right password item. Do not retry in a loop.')
        return WRONG_PASSWORD
    out('Unlocked the login keyring (Locked is now false).')
    return OK


def main(argv=None):
    parser = argparse.ArgumentParser(description='Unlock the GNOME keyring login collection.')
    parser.add_argument('--env-var', default='KEYRING_PASSWORD',
                        help='environment variable holding the password (default: KEYRING_PASSWORD)')
    args = parser.parse_args(argv)
    try:
        from jeepney.io.blocking import open_dbus_connection  # noqa: F401
    except ImportError:
        print('jeepney is missing. Run with: uv run --no-project --with jeepney python -I unlock_keyring.py')
        return NO_SERVICE
    bus = None
    try:
        bus = JeepneyBus()
        return run(bus, args.env_var, os.environ)
    except NoBus as exc:
        print(f'Cannot talk to the session D-Bus ({exc}). Run this inside the desktop login session, '
              'or set DBUS_SESSION_BUS_ADDRESS (usually unix:path=/run/user/<uid>/bus).')
        return NO_SERVICE
    except BusError as err:
        print(f'Unexpected D-Bus error: {err.name}')
        return NO_SERVICE
    finally:
        if bus:
            bus.close()


if __name__ == '__main__':
    sys.exit(main())
