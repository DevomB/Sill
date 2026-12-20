#!/usr/bin/env python3
"""Sill backend packaging: install, remove, opt-in autostart and diagnostics.

Standard library only. Every generated path is derived from PREFIX, HOME and the XDG base
directories; nothing here is tied to a particular user or machine. Installing writes files
but never launches Sill, starts a service, makes a network or model call, or changes GNOME
settings. When a session D-Bus is present it asks the bus to rescan activation files so new
services work without logging out. Removing the package preserves user data unless
--purge-data is given.

Installed layout (all derived from the environment/flags):
  $BINDIR/sill-service                     POSIX wrapper: python3 -m sill with installed service
  $BINDIR/sill-backend                     POSIX wrapper: this CLI (version/diagnostics/...)
  $LIBDIR/sill/service/sill/               installed service package (PYTHONPATH root: .../service)
  $LIBDIR/sill/install.py                  installed copy of this module
  $LIBDIR/sill/install.json                install marker with the generated paths
  $LIBDIR/sill/sill-service.desktop.in     autostart template
  $XDG_DATA_HOME/dbus-1/services/invalid.sill.Sill.Service.service
  $XDG_CONFIG_HOME/autostart/invalid.sill.Sill.desktop   only when opted in
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sqlite3
import subprocess
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

APP_ID = "invalid.sill.Sill"
BUS_NAME = "invalid.sill.Sill.Service"
CONTRACT_FALLBACK = 1
VERSION_FALLBACK = "0.2.0"
DBUS_FILENAME = BUS_NAME + ".service"
AUTOSTART_FILENAME = APP_ID + ".desktop"
AUTOSTART_MARKER = "# Sill login startup entry (managed by sill-service)"
WRAPPER_MARKER = "installed by packaging/backend/install.py"
DBUS_MARKER = "Name=" + BUS_NAME
RETENTION_DAYS = 14
AUTOSTART_TEMPLATE_FALLBACK = """{marker}
[Desktop Entry]
Type=Application
Name=Sill
Comment=Start Sill's reading service at login
Exec=@SERVICE_LAUNCHER@
Terminal=false
NoDisplay=true
X-GNOME-Autostart-enabled=true
""".format(marker=AUTOSTART_MARKER)

PROFILE_RE = re.compile(r"([a-z][a-z0-9]{0,15}(-[a-z0-9]{1,15}){0,3})?")

NOT_OURS = "skip (not managed by this package)"
ABSENT = "skip (absent)"


def env_flag(environ, name: str, default: bool = False) -> bool:
    raw = environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() not in ("", "0", "false", "no", "off")


def _absolute(value, home: Path, environ) -> Path:
    text = str(value)
    if text.startswith("~"):
        text = os.path.expanduser(text)
    path = Path(text)
    if not path.is_absolute():
        path = home / path
    return Path(os.path.abspath(str(path)))


@dataclass(frozen=True)
class Paths:
    home: Path
    prefix: Path
    bindir: Path
    libdir: Path
    xdg_data_home: Path
    xdg_config_home: Path

    @property
    def lib_root(self) -> Path:
        return self.libdir / "sill"

    @property
    def service_root(self) -> Path:
        return self.lib_root / "service"

    @property
    def service_pkg(self) -> Path:
        return self.service_root / "sill"

    @property
    def install_py(self) -> Path:
        return self.lib_root / "install.py"

    @property
    def install_template(self) -> Path:
        return self.lib_root / "sill-service.desktop.in"

    @property
    def install_marker(self) -> Path:
        return self.lib_root / "install.json"

    @property
    def service_launcher(self) -> Path:
        return self.bindir / "sill-service"

    @property
    def cli_launcher(self) -> Path:
        return self.bindir / "sill-backend"

    @property
    def dbus_activation(self) -> Path:
        return self.xdg_data_home / "dbus-1" / "services" / DBUS_FILENAME

    @property
    def autostart_entry(self) -> Path:
        return self.xdg_config_home / "autostart" / AUTOSTART_FILENAME

    @property
    def product_data_dir(self) -> Path:
        return self.xdg_data_home / "sill"


def resolve_paths(args=None, environ=os.environ) -> Paths:
    home = Path(environ.get("HOME") or os.path.expanduser("~"))
    home = Path(os.path.abspath(str(home)))

    def pick(attr: str, env_names: tuple, default):
        given = getattr(args, attr, None) if args is not None else None
        if given:
            return given
        for name in env_names:
            value = environ.get(name)
            if value:
                return value
        return default

    prefix = _absolute(pick("prefix", ("SILL_PREFIX", "PREFIX"), home / ".local"), home, environ)
    bindir = _absolute(pick("bindir", ("SILL_BINDIR",), prefix / "bin"), home, environ)
    libdir = _absolute(pick("libdir", ("SILL_LIBDIR",), prefix / "lib"), home, environ)
    xdg_data = _absolute(
        pick("xdg_data_home", ("SILL_XDG_DATA_HOME", "XDG_DATA_HOME"), home / ".local" / "share"),
        home, environ)
    xdg_config = _absolute(
        pick("xdg_config_home", ("SILL_XDG_CONFIG_HOME", "XDG_CONFIG_HOME"), home / ".config"),
        home, environ)
    return Paths(home, prefix, bindir, libdir, xdg_data, xdg_config)


def resolve_profile(environ=os.environ, given: str | None = None) -> str:
    name = given if given is not None else environ.get("SILL_PROFILE", "")
    if not PROFILE_RE.fullmatch(name):
        raise ValueError("SILL_PROFILE is not a profile name")
    return name


def bus_name(profile: str) -> str:
    name = BUS_NAME
    if profile:
        name += "." + "".join(part.capitalize() for part in profile.split("-"))
    return name


def data_dir(profile: str, env=None, xdg_data_home: Path | None = None) -> Path:
    env = os.environ if env is None else env
    given = env.get("SILL_DATA_DIR")
    if given:
        return Path(given)
    base = xdg_data_home
    if base is None:
        base = Path(env.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share"))
    return base / ("sill-" + profile if profile else "sill")


def resolve_service_pkg(value) -> Path:
    raw = Path(value)
    candidates = (raw, raw / "sill", raw / "service" / "sill")
    for candidate in candidates:
        if (candidate / "__init__.py").is_file() and (candidate / "dbus_transport.py").is_file():
            return candidate.resolve()
    raise ValueError(f"not a Sill service package directory: {value}")


def default_service_pkg(script_dir: Path | None = None, environ=os.environ) -> Path:
    script_dir = Path(__file__).resolve().parent if script_dir is None else script_dir
    repo_root = environ.get("SILL_REPO_ROOT")
    candidates = []
    if repo_root:
        candidates.append(Path(repo_root) / "service" / "sill")
    candidates.extend((
        script_dir / "service" / "sill",          # installed: $LIBDIR/sill/service/sill
        script_dir.parent.parent / "service" / "sill",  # repo: packaging/backend/install.py
    ))
    for candidate in candidates:
        if (candidate / "__init__.py").is_file() and (candidate / "dbus_transport.py").is_file():
            return candidate.resolve()
    raise ValueError("cannot find the Sill service package; pass --source-service")


def service_metadata(service_pkg: Path) -> tuple[str, int]:
    """Read VERSION and CONTRACT from the service package's __init__.py without importing gi."""
    text = (service_pkg / "__init__.py").read_text(encoding="utf-8")
    version = re.search(r'^VERSION\s*=\s*["\']([^"\']+)["\']', text, re.M)
    contract = re.search(r"^CONTRACT\s*=\s*(\d+)", text, re.M)
    return (version.group(1) if version else VERSION_FALLBACK,
            int(contract.group(1)) if contract else CONTRACT_FALLBACK)


def installed_or_source_pkg(paths: Paths, environ=os.environ) -> Path | None:
    for candidate in (paths.service_pkg,):
        if (candidate / "__init__.py").is_file():
            return candidate
    try:
        return default_service_pkg(environ=environ)
    except ValueError:
        return None


def template_path(script_dir: Path | None = None) -> Path | None:
    script_dir = Path(__file__).resolve().parent if script_dir is None else script_dir
    candidate = script_dir / "sill-service.desktop.in"
    return candidate if candidate.is_file() else None


def template_text(source_dir: Path | None = None) -> str:
    path = template_path(source_dir)
    if path is not None:
        return path.read_text(encoding="utf-8")
    return AUTOSTART_TEMPLATE_FALLBACK


def _exec_quote(path: str) -> str:
    if any(char.isspace() or char in "\"'\\#" for char in path):
        return '"' + path.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return path


def autostart_content(launcher: Path, source_dir: Path | None = None) -> str:
    return template_text(source_dir).replace("@SERVICE_LAUNCHER@", _exec_quote(str(launcher)))


def service_wrapper(service_root: Path) -> str:
    root = shlex.quote(str(service_root))
    return (
        "#!/bin/sh\n"
        f"# {WRAPPER_MARKER}.\n"
        "# Runs the Sill background service as the installed product (empty SILL_PROFILE).\n"
        f"SILL_SERVICE_ROOT={root}\n"
        'if [ -n "${PYTHONPATH:-}" ]; then\n'
        '    PYTHONPATH="$SILL_SERVICE_ROOT:$PYTHONPATH"\n'
        "else\n"
        '    PYTHONPATH="$SILL_SERVICE_ROOT"\n'
        "fi\n"
        "export PYTHONPATH\n"
        'exec "${SILL_PYTHON:-python3}" -m sill "$@"\n'
    )


def cli_wrapper(paths: Paths) -> str:
    target = shlex.quote(str(paths.install_py))
    return (
        "#!/bin/sh\n"
        f"# {WRAPPER_MARKER}.\n"
        "# Default to this installation's directories unless the caller overrides them.\n"
        f': "${{SILL_PREFIX:={shlex.quote(str(paths.prefix))}}}"\n'
        f': "${{SILL_BINDIR:={shlex.quote(str(paths.bindir))}}}"\n'
        f': "${{SILL_LIBDIR:={shlex.quote(str(paths.libdir))}}}"\n'
        "export SILL_PREFIX SILL_BINDIR SILL_LIBDIR\n"
        f'exec "${{SILL_PYTHON:-python3}}" {target} "$@"\n'
    )


def dbus_service_content(service_launcher: Path) -> str:
    return (
        "[D-BUS Service]\n"
        f"Name={BUS_NAME}\n"
        f"Exec={_exec_quote(str(service_launcher))}\n"
    )


class Runner:
    """Reports and performs file operations. In dry-run mode it only reports."""

    def __init__(self, dry_run: bool = False, stream=None):
        self.dry_run = dry_run
        self.stream = sys.stdout if stream is None else stream
        self.actions: list[str] = []

    def _say(self, verb: str, path: Path, note: str = "") -> None:
        prefix = "would " if self.dry_run else ""
        line = f"{prefix}{verb} {path}" + (f" ({note})" if note else "")
        self.actions.append(line)
        print(line, file=self.stream)

    def ensure_dir(self, path: Path, mode: int = 0o755) -> None:
        if path.is_dir():
            return
        if path.exists() or path.is_symlink():
            raise RuntimeError(f"not a directory: {path}")
        self._say("create directory", path)
        if not self.dry_run:
            path.mkdir(mode=mode, parents=True, exist_ok=True)
            os.chmod(path, mode)

    def write(self, path: Path, content: str, mode: int = 0o644) -> None:
        self.ensure_dir(path.parent)
        self._say("write", path)
        if self.dry_run:
            return
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_CLOEXEC
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(path, flags, 0o600)
        except OSError as error:
            raise RuntimeError(f"cannot write {path}: {error.strerror}")
        try:
            os.fchmod(fd, mode)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
        except BaseException:
            try:
                os.close(fd)
            except OSError:
                pass
            raise

    def copy_file(self, source: Path, target: Path, mode: int = 0o644) -> None:
        self.ensure_dir(target.parent)
        self._say("copy", target, f"from {source}")
        if self.dry_run:
            return
        data = source.read_bytes()
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_CLOEXEC
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(target, flags, 0o600)
        except OSError as error:
            raise RuntimeError(f"cannot write {target}: {error.strerror}")
        try:
            os.fchmod(fd, mode)
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
        except BaseException:
            try:
                os.close(fd)
            except OSError:
                pass
            raise

    def remove_file(self, path: Path, marker: str | None = None) -> None:
        if not path.exists() and not path.is_symlink():
            self._say("remove", path, ABSENT)
            return
        if marker is not None and path.is_file() and not path.is_symlink():
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            if marker not in text:
                self._say("remove", path, NOT_OURS)
                return
        self._say("remove file", path)
        if not self.dry_run:
            try:
                path.unlink()
            except FileNotFoundError:
                pass

    def remove_dir(self, path: Path, marker: str | None = None) -> None:
        if not path.exists() and not path.is_symlink():
            self._say("remove", path, ABSENT)
            return
        if not path.is_dir() or path.is_symlink():
            self.remove_file(path, marker)
            return
        if marker is not None:
            found = False
            try:
                for child in path.rglob("*"):
                    if child.is_file() and marker in child.read_text(encoding="utf-8", errors="ignore"):
                        found = True
                        break
            except OSError:
                found = False
            if not found:
                self._say("remove", path, NOT_OURS)
                return
        self._say("remove directory", path)
        if not self.dry_run:
            import shutil
            shutil.rmtree(path)

    def remove_if_empty(self, path: Path) -> None:
        if not path.is_dir() or path.is_symlink():
            return
        try:
            next(path.iterdir())
        except StopIteration:
            self._say("remove empty directory", path)
            if not self.dry_run:
                try:
                    path.rmdir()
                except OSError:
                    pass
        except OSError:
            pass


def _install_service_tree(runner: Runner, source_pkg: Path, target_pkg: Path) -> None:
    runner.remove_dir(target_pkg)
    runner.ensure_dir(target_pkg, 0o755)
    for dirpath, dirnames, filenames in os.walk(source_pkg):
        dirnames[:] = sorted(name for name in dirnames if name != "__pycache__")
        current = Path(dirpath)
        relative = current.relative_to(source_pkg)
        target_dir = target_pkg / relative
        runner.ensure_dir(target_dir, 0o755)
        for filename in sorted(filenames):
            if filename.endswith((".pyc", ".pyo")):
                continue
            runner.copy_file(current / filename, target_dir / filename, mode=0o644)


def refresh_session_dbus(environ=os.environ) -> None:
    """Best-effort refresh of session-bus activation files.

    dbus-broker-launch may not notice a user services directory created after the
    session bus started; ReloadConfig makes new Activation files usable without a
    logout/login. No-op when no session bus is present or SILL_SKIP_DBUS_RELOAD=1.
    """
    if env_flag(environ, "SILL_SKIP_DBUS_RELOAD"):
        return
    address = environ.get("DBUS_SESSION_BUS_ADDRESS", "")
    runtime_dir = environ.get("XDG_RUNTIME_DIR")
    runtime_bus = Path(runtime_dir) / "bus" if runtime_dir else None
    if not address and not (runtime_bus is not None and runtime_bus.is_socket()):
        return
    attempts = (
        ["busctl", "--user", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus",
         "org.freedesktop.DBus", "ReloadConfig"],
        ["dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.DBus",
         "/org/freedesktop/DBus", "org.freedesktop.DBus.ReloadConfig"],
    )
    errors = []
    for command in attempts:
        try:
            completed = subprocess.run(command, env=environ, text=True,
                                       capture_output=True, timeout=5)
        except FileNotFoundError:
            continue
        except (OSError, subprocess.SubprocessError) as error:
            errors.append(str(error))
            continue
        if completed.returncode == 0:
            print("sill-package: refreshed session D-Bus activation")
            return
        detail = (completed.stderr or completed.stdout).strip()
        errors.append(detail or f"{command[0]} exited {completed.returncode}")
    detail = " ".join(" ".join(error.split()) for error in errors if error) \
        or "no busctl or dbus-send available"
    print(f"sill-package: warning: could not refresh session D-Bus activation "
          f"({detail}); log out and back in if activation fails", file=sys.stderr)

def install_backend(args=None, environ=os.environ, paths: Paths | None = None,
                    runner: Runner | None = None) -> Runner:
    """Install the backend. Returns the Runner so callers can inspect the actions."""
    paths = resolve_paths(args, environ) if paths is None else paths
    dry_run = env_flag(environ, "SILL_DRY_RUN") or bool(getattr(args, "dry_run", False))
    if runner is None:
        runner = Runner(dry_run=dry_run)
    start_at_login = env_flag(environ, "SILL_START_AT_LOGIN") or bool(
        getattr(args, "start_at_login", False))
    source_value = (getattr(args, "source_service", None)
                    or environ.get("SILL_SOURCE_SERVICE")
                    or environ.get("SILL_SERVICE_PACKAGE"))
    if source_value:
        source_pkg = resolve_service_pkg(source_value)
    else:
        source_pkg = default_service_pkg(environ=environ)
    version, contract = service_metadata(source_pkg)
    script_dir = Path(__file__).resolve().parent
    if start_at_login:
        _ensure_autostart_replaceable(paths)

    runner.ensure_dir(paths.service_root, 0o755)
    _install_service_tree(runner, source_pkg, paths.service_pkg)

    if Path(__file__).resolve() != paths.install_py.resolve():
        runner.copy_file(Path(__file__).resolve(), paths.install_py, mode=0o644)
    source_template = template_path(script_dir)
    if source_template is not None and source_template.resolve() != paths.install_template.resolve():
        runner.copy_file(source_template, paths.install_template, mode=0o644)
    elif source_template is None:
        runner.write(paths.install_template, AUTOSTART_TEMPLATE_FALLBACK, mode=0o644)

    runner.write(paths.service_launcher, service_wrapper(paths.service_root), mode=0o755)
    runner.write(paths.cli_launcher, cli_wrapper(paths), mode=0o755)
    runner.write(paths.dbus_activation, dbus_service_content(paths.service_launcher), mode=0o644)

    if start_at_login:
        runner.ensure_dir(paths.autostart_entry.parent, 0o755)
        runner.write(paths.autostart_entry,
                     autostart_content(paths.service_launcher, script_dir), mode=0o644)

    marker = {
        "format": 1,
        "app_id": APP_ID,
        "bus_name": BUS_NAME,
        "service_version": version,
        "contract": contract,
        "prefix": str(paths.prefix),
        "bindir": str(paths.bindir),
        "libdir": str(paths.libdir),
        "xdg_data_home": str(paths.xdg_data_home),
        "xdg_config_home": str(paths.xdg_config_home),
        "service_root": str(paths.service_root),
        "service_package": str(paths.service_pkg),
        "service_launcher": str(paths.service_launcher),
        "cli_launcher": str(paths.cli_launcher),
        "dbus_activation": str(paths.dbus_activation),
        "autostart_entry": str(paths.autostart_entry) if start_at_login else None,
        "start_at_login": start_at_login,
    }
    runner.write(paths.install_marker, json.dumps(marker, indent=1, sort_keys=True) + "\n",
                 mode=0o644)
    if not dry_run and not runner.dry_run:
        refresh_session_dbus(environ)
    return runner


def _read_marker(paths: Paths) -> dict:
    try:
        data = json.loads(paths.install_marker.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def uninstall_backend(args=None, environ=os.environ, paths: Paths | None = None,
                      runner: Runner | None = None) -> Runner:
    """Remove installed artifacts. User data stays unless --purge-data is given."""
    paths = resolve_paths(args, environ) if paths is None else paths
    dry_run = env_flag(environ, "SILL_DRY_RUN") or bool(getattr(args, "dry_run", False))
    if runner is None:
        runner = Runner(dry_run=dry_run)
    marker = _read_marker(paths)

    autostart_paths = {paths.autostart_entry}
    dbus_paths = {paths.dbus_activation}
    launchers = {paths.service_launcher, paths.cli_launcher}
    package_roots = {paths.lib_root}
    if isinstance(marker.get("autostart_entry"), str):
        autostart_paths.add(Path(marker["autostart_entry"]))
    if isinstance(marker.get("dbus_activation"), str):
        dbus_paths.add(Path(marker["dbus_activation"]))
    if isinstance(marker.get("service_launcher"), str):
        launchers.add(Path(marker["service_launcher"]))
    if isinstance(marker.get("cli_launcher"), str):
        launchers.add(Path(marker["cli_launcher"]))
    if isinstance(marker.get("libdir"), str):
        package_roots.add(Path(marker["libdir"]) / "sill")

    for path in sorted(autostart_paths):
        if path.is_symlink() or not path.is_file():
            if path.exists() or path.is_symlink():
                runner._say("remove autostart", path, NOT_OURS)
            else:
                runner._say("remove autostart", path, ABSENT)
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        if AUTOSTART_MARKER in text or "X-Sill-Managed=true" in text:
            runner.remove_file(path)
        else:
            runner._say("remove autostart", path, NOT_OURS)
    for path in sorted(dbus_paths):
        runner.remove_file(path, marker=DBUS_MARKER)
    for path in sorted(launchers):
        runner.remove_file(path, marker=WRAPPER_MARKER)
    for root in sorted(package_roots):
        runner.remove_dir(root / "service")
        for name in ("install.json", "install.py", "sill-service.desktop.in"):
            runner.remove_file(root / name)
        runner.remove_if_empty(root)

    if env_flag(environ, "SILL_PURGE_DATA") or bool(getattr(args, "purge_data", False)):
        data_base = paths.xdg_data_home
        if isinstance(marker.get("xdg_data_home"), str):
            data_base = Path(marker["xdg_data_home"])
        target = data_base / "sill"
        if target.is_symlink():
            print(f"refusing to purge symlinked data directory {target}", file=sys.stderr)
        elif target.is_dir():
            # Only the installed product's data directory; never a dev profile's sill-<profile>.
            runner.remove_dir(target)
        else:
            runner._say("purge data directory", target, ABSENT)
    if not dry_run and not runner.dry_run:
        refresh_session_dbus(environ)
    return runner


def _ensure_autostart_replaceable(paths: Paths) -> None:
    path = paths.autostart_entry
    if path.is_symlink():
        raise RuntimeError(f"refusing to replace symlinked autostart entry: {path}")
    if not path.exists():
        return
    if not path.is_file():
        raise RuntimeError(f"refusing to replace non-file autostart path: {path}")
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        raise RuntimeError(f"cannot read existing autostart entry {path}: {error.strerror}")
    if AUTOSTART_MARKER not in text and "X-Sill-Managed=true" not in text:
        raise RuntimeError(f"refusing to overwrite an unmanaged autostart entry: {path}")


def autostart_status(paths: Paths) -> tuple[bool, bool]:
    """(exists, managed) for the installed autostart entry."""
    path = paths.autostart_entry
    if not path.is_file():
        return False, False
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return True, False
    return True, (AUTOSTART_MARKER in text or "X-Sill-Managed=true" in text)


def set_autostart(args=None, environ=os.environ, paths: Paths | None = None,
                  enabled: bool = True, dry_run: bool = False, runner: Runner | None = None) -> Runner:
    paths = resolve_paths(args, environ) if paths is None else paths
    if runner is None:
        runner = Runner(dry_run=dry_run or env_flag(environ, "SILL_DRY_RUN"))
    source_dir = Path(__file__).resolve().parent
    if enabled:
        if not paths.service_launcher.is_file():
            raise RuntimeError(
                f"the service launcher is not installed ({paths.service_launcher}); run install first")
        _ensure_autostart_replaceable(paths)
        runner.ensure_dir(paths.autostart_entry.parent, 0o755)
        runner.write(paths.autostart_entry,
                     autostart_content(paths.service_launcher, source_dir), mode=0o644)
    else:
        exists, managed = autostart_status(paths)
        if not exists:
            runner._say("disable autostart", paths.autostart_entry, ABSENT)
        elif not managed:
            runner._say("disable autostart", paths.autostart_entry, NOT_OURS)
        else:
            runner.remove_file(paths.autostart_entry)
    return runner


def _store_summary(db_path: Path) -> dict:
    info = {"exists": db_path.is_file()}
    if not info["exists"]:
        return info
    try:
        uri = "file:" + quote(str(db_path), safe="/") + "?mode=ro"
        connection = sqlite3.connect(uri, uri=True, timeout=0.2)
        try:
            info["schema_version"] = connection.execute("pragma user_version").fetchone()[0]
            rows = connection.execute("select key, value from meta").fetchall()
            meta = {key: value for key, value in rows}
            info["created_at"] = meta.get("created_at")
            info["rev"] = meta.get("rev")
            try:
                row = connection.execute("select document from settings where id = 1").fetchone()
                document = json.loads(row[0]) if row is not None else None
                if isinstance(document, dict):
                    general = document.get("general", {})
                    info["start_at_login"] = general.get("start_at_login", False)
            except (ValueError, sqlite3.Error):
                pass
        finally:
            connection.close()
    except (OSError, sqlite3.Error) as error:
        info["error"] = error.__class__.__name__
    return info


def _dir_status(path: Path) -> dict:
    info = {"path": str(path), "exists": path.exists()}
    if not info["exists"]:
        return info
    try:
        st = path.lstat()
    except OSError as error:
        info["error"] = error.strerror
        return info
    info["is_dir"] = stat.S_ISDIR(st.st_mode)
    info["is_symlink"] = stat.S_ISLNK(st.st_mode)
    info["mode"] = oct(stat.S_IMODE(st.st_mode))
    info["private_700"] = bool(stat.S_ISDIR(st.st_mode) and (stat.S_IMODE(st.st_mode) & 0o077) == 0)
    info["owned_by_user"] = st.st_uid == os.getuid()
    info["writable"] = os.access(path, os.W_OK)
    return info


def diagnostics_document(profile: str, environ=os.environ, paths: Paths | None = None) -> dict:
    paths = resolve_paths(None, environ) if paths is None else paths
    pkg = installed_or_source_pkg(paths, environ)
    if pkg is not None:
        version, contract = service_metadata(pkg)
        service_pkg = str(pkg)
    else:
        version, contract = VERSION_FALLBACK, CONTRACT_FALLBACK
        service_pkg = None
    data = data_dir(profile, environ, paths.xdg_data_home)
    store = _store_summary(data / "sill.db")
    autostart_exists, autostart_managed = autostart_status(paths)
    setting_start = store.get("start_at_login", False)
    dbus_info = {"path": str(paths.dbus_activation), "exists": paths.dbus_activation.is_file()}
    if dbus_info["exists"]:
        try:
            for line in paths.dbus_activation.read_text(encoding="utf-8").splitlines():
                if line.startswith("Exec="):
                    dbus_info["exec"] = line[len("Exec="):].strip()
                    break
        except OSError:
            pass
    launcher_exists = paths.service_launcher.is_file()
    document = {
        "service": {
            "version": version,
            "contract": contract,
            "package": service_pkg,
            "python_version": sys.version.split()[0],
            "gi_available": __import__("importlib.util", fromlist=["find_spec"]).find_spec("gi") is not None,
        },
        "profile": profile,
        "bus_name": bus_name(profile),
        "object_path": "/" + APP_ID.replace(".", "/") + "/Service",
        "data": {
            "data_dir": _dir_status(data),
            "store": store,
            "store_file": str(data / "sill.db"),
            "lock_file": str(data / "lock"),
            "export_hint": "data.export method writes a new zip in a chosen directory; no credentials",
        },
        "logs": {
            "path": "stderr",
            "persistent_log_file": None,
            "note": "the service writes one 'sill: ...' line per event to stderr; the session manager captures it",
        },
        "launchers": {
            "service_launcher": str(paths.service_launcher),
            "service_launcher_exists": launcher_exists,
            "cli_launcher": str(paths.cli_launcher),
            "cli_launcher_exists": paths.cli_launcher.is_file(),
            "installed_marker": str(paths.install_marker),
            "installed_marker_exists": paths.install_marker.is_file(),
        },
        "dbus_activation": dbus_info,
        "autostart": {
            "entry": str(paths.autostart_entry),
            "exists": autostart_exists,
            "managed": autostart_managed,
            "setting_start_at_login": bool(setting_start),
        },
        "retention": {
            "saved_article_days": RETENTION_DAYS,
            "rules": [
                "A saved article expires 14 days after it was fetched unless it is kept, in a shown or waiting selection, or an explainer (primer).",
                "Clear removes saved articles whatever their age, except kept articles, selection rows, and explainers still linked from a staying article.",
                "Kept articles stay until removed by the user.",
                "Feedback, hidden-article records and read-to-the-end records never expire; read records outlive their article until Reset learning.",
                "Reset learning removes feedback and read-to-the-end records and returns interests and levels to defaults; kept/saved/hidden and other settings stay.",
                "Reset everything writes an export first, then removes all data except the revision counter; export is one new zip file with no credential.",
                "The daily model call ledger is kept across retention/Clear and counts 40 calls per local day by default (adjustable 2-64).",
            ],
        },
    }
    return document


def format_diagnostics(document: dict) -> str:
    service = document["service"]
    data = document["data"]
    data_dir = data["data_dir"]
    lines = [
        f"Sill service {service['version']} (contract {service['contract']})",
        f"Service package: {service['package'] or '(not found)'}",
        f"Python: {service['python_version']} (gi available: {service['gi_available']})",
        f"Profile: {document['profile'] or '(installed product)'}",
        f"Bus name: {document['bus_name']}",
        f"Object path: {document['object_path']}",
        f"Data directory: {data_dir['path']}",
    ]
    if not data_dir.get("exists"):
        lines.append("  state: absent (created mode 0700 on first service start)")
    else:
        lines.append(
            "  state: exists" + (", directory" if data_dir.get("is_dir") else ", NOT a directory")
            + (f", mode {data_dir.get('mode')}" if "mode" in data_dir else "")
            + (", private (0700)" if data_dir.get("private_700") else ", NOT private (want 0700)")
            + (", owned by user" if data_dir.get("owned_by_user") else ", owned by another user")
            + (", writable" if data_dir.get("writable") else ", not writable"))
    store = data["store"]
    lines.append(f"Store file: {data['store_file']} ({'exists' if store.get('exists') else 'absent'})")
    if store.get("error"):
        lines.append(f"  store read: unavailable ({store['error']})")
    elif store.get("exists"):
        lines.append(
            f"  schema version: {store.get('schema_version')}, revision: {store.get('rev')},"
            f" created: {store.get('created_at')}")
    lines.append(f"Lock file: {data['lock_file']}")
    lines.append(f"Log: {document['logs']['path']} (no persistent log file)")
    launchers = document["launchers"]
    lines.append(
        f"Service launcher: {launchers['service_launcher']}"
        f" ({'installed' if launchers['service_launcher_exists'] else 'absent'})")
    lines.append(
        f"Backend CLI: {launchers['cli_launcher']}"
        f" ({'installed' if launchers['cli_launcher_exists'] else 'absent'})")
    dbus = document["dbus_activation"]
    lines.append(
        f"D-Bus activation: {dbus['path']} ({'installed' if dbus.get('exists') else 'absent'}"
        + (f", Exec={dbus['exec']}" if dbus.get("exec") else "") + ")")
    auto = document["autostart"]
    lines.append(
        f"Autostart entry: {auto['entry']} ({'present' if auto['exists'] else 'absent'}"
        + (", managed" if auto.get("managed") else "")
        + f"; setting general.start_at_login={str(auto['setting_start_at_login']).lower()})")
    lines.append("Retention:")
    for rule in document["retention"]["rules"]:
        lines.append(f"  - {rule}")
    return "\n".join(lines)


def version_line(paths: Paths, environ=os.environ) -> str:
    pkg = installed_or_source_pkg(paths, environ)
    if pkg is not None:
        version, contract = service_metadata(pkg)
    else:
        version, contract = VERSION_FALLBACK, CONTRACT_FALLBACK
    return f"sill {version} (contract {contract})"


def _add_path_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--prefix", default=None, help="install prefix (default $PREFIX or $HOME/.local)")
    parser.add_argument("--bindir", default=None, help="launcher directory (default $PREFIX/bin)")
    parser.add_argument("--libdir", default=None, help="library directory (default $PREFIX/lib)")
    parser.add_argument("--xdg-data-home", dest="xdg_data_home", default=None,
                        help="XDG data home (default $XDG_DATA_HOME or $HOME/.local/share)")
    parser.add_argument("--xdg-config-home", dest="xdg_config_home", default=None,
                        help="XDG config home (default $XDG_CONFIG_HOME or $HOME/.config)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sill-backend",
        description="Sill backend packaging: install, remove, opt-in autostart and diagnostics.")
    parser.add_argument("--version", action="store_true", help="print the installed service version")
    sub = parser.add_subparsers(dest="command")

    install = sub.add_parser("install", help="install the backend files (never launches Sill)")
    _add_path_args(install)
    install.add_argument("--dry-run", action="store_true", help="print planned actions, change nothing")
    install.add_argument("--start-at-login", action="store_true",
                         help="also install the opt-in login startup entry")
    install.add_argument("--source-service", default=None,
                         help="path to the service/sill package to install")

    uninstall = sub.add_parser("uninstall", help="remove installed files (preserves user data)")
    _add_path_args(uninstall)
    uninstall.add_argument("--dry-run", action="store_true", help="print planned actions, change nothing")
    uninstall.add_argument("--purge-data", action="store_true",
                           help="also remove the installed product data dir $XDG_DATA_HOME/sill")

    autostart = sub.add_parser("autostart", help="manage the opt-in login startup entry")
    _add_path_args(autostart)
    autostart.add_argument("action", choices=("enable", "disable", "status"))
    autostart.add_argument("--dry-run", action="store_true", help="print planned actions, change nothing")

    diagnostics = sub.add_parser("diagnostics", help="report version, paths, startup and retention")
    _add_path_args(diagnostics)
    diagnostics.add_argument("--profile", default=None, help="development profile (default SILL_PROFILE)")
    diagnostics.add_argument("--json", action="store_true", help="print JSON")

    sub.add_parser("version", help="print the installed service version")
    return parser


def main(argv=None, environ=os.environ) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.version or args.command == "version":
            paths = resolve_paths(None, environ)
            print(version_line(paths, environ))
            return 0
        if args.command == "install":
            install_backend(args, environ)
            return 0
        if args.command == "uninstall":
            uninstall_backend(args, environ)
            return 0
        if args.command == "autostart":
            paths = resolve_paths(args, environ)
            if args.action == "status":
                exists, managed = autostart_status(paths)
                print(f"autostart: {'enabled' if exists and managed else 'disabled'}"
                      f" ({paths.autostart_entry})")
                return 0
            set_autostart(args, environ, paths, enabled=(args.action == "enable"),
                          dry_run=args.dry_run)
            return 0
        if args.command == "diagnostics":
            profile = resolve_profile(environ, args.profile)
            paths = resolve_paths(args, environ)
            document = diagnostics_document(profile, environ, paths)
            print(json.dumps(document, indent=1, sort_keys=True) if args.json
                  else format_diagnostics(document))
            return 0
        parser.print_help()
        return 0
    except (ValueError, RuntimeError) as error:
        print(f"sill-backend: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
