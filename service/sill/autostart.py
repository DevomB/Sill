"""Opt-in login startup: the user's autostart entry for the installed service.

The installed product keeps `general.start_at_login` in its settings document. When the user
changes that setting in the installed product (profile ""), this module writes or removes
`$XDG_CONFIG_HOME/autostart/invalid.sill.Sill.desktop`. Development profiles never touch the
OS startup state, so development cannot change the live session.

The entry starts the installed service launcher (`$PREFIX/bin/sill-service`, recorded in the
installed D-Bus activation file, or `$HOME/.local/bin/sill-service` as a fallback). Only files
carrying our marker are removed; a user's own file at the same path is left alone.
"""

from __future__ import annotations

import os
import shlex
from pathlib import Path

from . import config

AUTOSTART_FILENAME = config.APP_ID + ".desktop"
MARKER = "# Sill login startup entry (managed by sill-service)"

_TEMPLATE = """{marker}
[Desktop Entry]
Type=Application
Name=Sill
Comment=Start Sill's reading service at login
Exec={exec_line}
Terminal=false
NoDisplay=true
X-GNOME-Autostart-enabled=true
"""


def _home(environ) -> Path:
    return Path(environ.get("HOME") or os.path.expanduser("~"))


def autostart_path(environ=os.environ) -> Path:
    """Where GNOME looks for this user's autostart entries."""
    base = environ.get("XDG_CONFIG_HOME") or str(_home(environ) / ".config")
    return Path(base) / "autostart" / AUTOSTART_FILENAME


def _data_home(environ) -> Path:
    given = environ.get("XDG_DATA_HOME")
    if given:
        return Path(given)
    return _home(environ) / ".local" / "share"


def _activation_launcher(environ) -> str | None:
    """The Exec path in the installed service's D-Bus activation file, if one is installed."""
    path = _data_home(environ) / "dbus-1" / "services" / (
        config.APP_ID + ".Service.service")
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        if line.startswith("Exec="):
            value = line[len("Exec="):].strip()
            try:
                parts = shlex.split(value)
            except ValueError:
                return None
            return parts[0] if parts else None
    return None


def service_launcher(environ=os.environ) -> str:
    """The installed service launcher path to put in Exec=."""
    given = environ.get("SILL_SERVICE_LAUNCHER")
    if given:
        return given
    found = _activation_launcher(environ)
    if found:
        return found
    return str(_home(environ) / ".local" / "bin" / "sill-service")


def _exec_line(launcher: str) -> str:
    if any(char.isspace() or char in "\"'\\" for char in launcher):
        return shlex.quote(launcher)
    return launcher


def entry_text(launcher: str) -> str:
    return _TEMPLATE.format(marker=MARKER, exec_line=_exec_line(launcher))


def is_managed(text: str) -> bool:
    """Whether an autostart file is one this service/installer wrote."""
    return MARKER in text or "X-Sill-Managed=true" in text


def sync(enabled: bool, environ=os.environ) -> bool:
    """Write or remove the managed autostart entry. Returns whether the OS state is as asked.

    Enable only writes when the launcher exists and no unmanaged entry is in the way, so a
    setting can never create a broken startup entry or replace a user's own file. Disable
    removes only a file carrying our marker; false is returned when another (user) file is
    in the way.
    """
    path = autostart_path(environ)
    if enabled:
        launcher = service_launcher(environ)
        if not os.path.isfile(launcher) or path.is_symlink():
            return False
        if path.exists():
            try:
                existing = path.read_text(encoding="utf-8")
            except OSError:
                return False
            if not is_managed(existing):
                return False
        path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        data = entry_text(launcher)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_CLOEXEC, 0o644)
        try:
            os.fchmod(fd, 0o644)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(data)
        except BaseException:
            try:
                os.close(fd)
            except OSError:
                pass
            raise
        return True
    if path.is_symlink():
        return False
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return True
    except OSError:
        return False
    if not is_managed(text):
        return False
    try:
        path.unlink()
    except OSError:
        return False
    return True
