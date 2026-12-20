"""Backend packaging tests: throwaway HOME/XDG trees, reversible install/remove, opt-in
login startup, diagnostics, and an installed service on a private bus.

No test here touches the caller's HOME, XDG directories, session bus or live services.
Run with: PYTHONPATH=service python3 -m unittest discover -s packaging/tests -q
"""

from __future__ import annotations

import json
import os
import select
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
INSTALL = REPO / "packaging" / "backend" / "install.py"
SERVICE = REPO / "service"
NOW = "2026-11-15T12:00:00Z"
FORBIDDEN = ("/" + "home" + "/" + "kryptik", "sill-dev-a", "dev-b", "DevB")

BUS_CONFIG = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <listen>unix:path={socket}</listen>
  <auth>EXTERNAL</auth>
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/>
    <allow own="*"/>
  </policy>
</busconfig>
"""


class Tree:
    """A throwaway HOME/XDG/prefix tree and a minimal isolated environment."""

    def __init__(self, case: unittest.TestCase, custom: bool = False):
        self._tmp = tempfile.TemporaryDirectory(prefix="sill-packaging-test-")
        case.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.home = self.root / "home"
        self.home.mkdir(mode=0o700)
        self.runtime = self.root / "runtime"
        self.runtime.mkdir(mode=0o700)
        self.tmp = self.root / "tmp"
        self.tmp.mkdir()
        if custom:
            self.prefix = self.root / "opt" / "sill"
            self.data_home = self.root / "xdg-data"
            self.config_home = self.root / "xdg-config"
        else:
            self.prefix = self.home / ".local"
            self.data_home = self.home / ".local" / "share"
            self.config_home = self.home / ".config"
        self.bindir = self.prefix / "bin"
        self.libdir = self.prefix / "lib"
        self.path_args = [
            "--prefix", str(self.prefix),
            "--bindir", str(self.bindir),
            "--libdir", str(self.libdir),
            "--xdg-data-home", str(self.data_home),
            "--xdg-config-home", str(self.config_home),
        ] if custom else []
        self.env = {
            "PATH": os.environ.get("PATH", "/usr/bin"),
            "HOME": str(self.home),
            "XDG_RUNTIME_DIR": str(self.runtime),
            "XDG_DATA_HOME": str(self.data_home),
            "XDG_CONFIG_HOME": str(self.config_home),
            "TMPDIR": str(self.tmp),
            "LC_ALL": "C.UTF-8",
            "PYTHONDONTWRITEBYTECODE": "1",
            "SILL_PYTHON": sys.executable,
        }

    @property
    def service_launcher(self) -> Path:
        return self.bindir / "sill-service"

    @property
    def cli_launcher(self) -> Path:
        return self.bindir / "sill-backend"

    @property
    def dbus_activation(self) -> Path:
        return self.data_home / "dbus-1" / "services" / "invalid.sill.Sill.Service.service"

    @property
    def autostart(self) -> Path:
        return self.config_home / "autostart" / "invalid.sill.Sill.desktop"

    @property
    def data_dir(self) -> Path:
        return self.data_home / "sill"

    def run_installer(self, *args: str, extra_env: dict | None = None):
        env = dict(self.env)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [sys.executable, str(INSTALL), *args, *self.path_args],
            env=env, text=True, capture_output=True, timeout=60, cwd=str(self.root))

    def run_cli(self, *args: str, extra_env: dict | None = None):
        env = dict(self.env)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [str(self.cli_launcher), *args],
            env=env, text=True, capture_output=True, timeout=60, cwd=str(self.root))


def text_files(root: Path):
    if not root.exists():
        return
    for path in sorted(root.rglob("*")):
        if path.is_file():
            yield path, path.read_bytes().decode("utf-8", "ignore")


class BackendPackagingCase(unittest.TestCase):
    def test_dry_run_install_diagnostics_reversible_and_data_preserved(self):
        tree = Tree(self)

        dry = tree.run_installer("install", "--dry-run")
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn("would write", dry.stdout)
        self.assertFalse(tree.prefix.exists())
        self.assertFalse(tree.config_home.exists())
        self.assertFalse(tree.dbus_activation.exists())

        tree.data_dir.mkdir(mode=0o700, parents=True)
        os.chmod(tree.data_dir, 0o700)
        sentinel = tree.data_dir / "sentinel.txt"
        sentinel.write_text("precious user data\n", encoding="utf-8")
        os.chmod(sentinel, 0o600)
        sibling = tree.data_home / "sill-dev-a" / "sentinel.txt"
        sibling.parent.mkdir(mode=0o700, parents=True)
        sibling.write_text("dev data\n", encoding="utf-8")

        installed = tree.run_installer("install")
        self.assertEqual(installed.returncode, 0, installed.stderr)

        for path in (tree.service_launcher, tree.cli_launcher,
                     tree.libdir / "sill" / "install.py",
                     tree.libdir / "sill" / "install.json",
                     tree.libdir / "sill" / "sill-service.desktop.in",
                     tree.libdir / "sill" / "service" / "sill" / "__main__.py",
                     tree.libdir / "sill" / "service" / "sill" / "data" / "explainers.json",
                     tree.dbus_activation):
            self.assertTrue(path.is_file(), path)
        self.assertTrue(os.access(tree.service_launcher, os.X_OK))
        self.assertTrue(os.access(tree.cli_launcher, os.X_OK))
        self.assertFalse(tree.autostart.exists(), "install must not opt in to login startup")
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "precious user data\n")
        self.assertEqual(stat.S_IMODE(tree.data_dir.stat().st_mode), 0o700)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "precious user data\n")
        self.assertTrue(sibling.is_file())

        activation = tree.dbus_activation.read_text(encoding="utf-8")
        self.assertIn("Name=invalid.sill.Sill.Service", activation)
        self.assertIn(f"Exec={tree.service_launcher}", activation)

        marker = json.loads((tree.libdir / "sill" / "install.json").read_text(encoding="utf-8"))
        self.assertEqual(marker["service_version"], "0.2.0")
        self.assertEqual(marker["contract"], 1)
        self.assertEqual(marker["service_launcher"], str(tree.service_launcher))
        self.assertFalse(marker["start_at_login"])

        for path, text in text_files(tree.home / ".local"):
            for token in FORBIDDEN:
                self.assertNotIn(token, text, f"{token!r} found in installed {path}")

        version = tree.run_cli("--version")
        self.assertEqual(version.returncode, 0, version.stderr)
        self.assertEqual(version.stdout.strip(), "sill 0.2.0 (contract 1)")

        diagnostics = tree.run_cli("diagnostics")
        self.assertEqual(diagnostics.returncode, 0, diagnostics.stderr)
        for fragment in ("Sill service 0.2.0 (contract 1)",
                         "Profile: (installed product)",
                         "Bus name: invalid.sill.Sill.Service",
                         f"Data directory: {tree.data_dir}",
                         "private (0700)",
                         "Log: stderr",
                         "D-Bus activation:",
                         "Autostart entry:",
                         "Retention:",
                         "14 days"):
            self.assertIn(fragment, diagnostics.stdout)
        self.assertFalse((tree.data_dir / "sill.db").exists(),
                         "diagnostics must not create or migrate the store")

        document = tree.run_cli("diagnostics", "--json")
        self.assertEqual(document.returncode, 0, document.stderr)
        parsed = json.loads(document.stdout)
        self.assertEqual(parsed["service"]["version"], "0.2.0")
        self.assertEqual(parsed["service"]["contract"], 1)
        self.assertEqual(parsed["bus_name"], "invalid.sill.Sill.Service")
        self.assertEqual(parsed["data"]["data_dir"]["path"], str(tree.data_dir))
        self.assertTrue(parsed["data"]["data_dir"]["private_700"])
        self.assertFalse(parsed["autostart"]["exists"])
        self.assertEqual(parsed["retention"]["saved_article_days"], 14)

        enable = tree.run_cli("autostart", "enable")
        self.assertEqual(enable.returncode, 0, enable.stderr)
        entry = tree.autostart.read_text(encoding="utf-8")
        self.assertIn("# Sill login startup entry (managed by sill-service)", entry)
        self.assertIn(f"Exec={tree.service_launcher}", entry)
        status = tree.run_cli("autostart", "status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("autostart: enabled", status.stdout)
        disable = tree.run_cli("autostart", "disable")
        self.assertEqual(disable.returncode, 0, disable.stderr)
        self.assertFalse(tree.autostart.exists())

        self.assertEqual(tree.run_cli("autostart", "enable").returncode, 0)
        removed = tree.run_installer("uninstall")
        self.assertEqual(removed.returncode, 0, removed.stderr)
        for path in (tree.service_launcher, tree.cli_launcher,
                     tree.libdir / "sill", tree.dbus_activation, tree.autostart):
            self.assertFalse(path.exists(), path)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "precious user data\n")
        self.assertEqual(stat.S_IMODE(tree.data_dir.stat().st_mode), 0o700)
        self.assertTrue(sibling.is_file())

        self.assertEqual(tree.run_installer("install").returncode, 0)
        purged = tree.run_installer("uninstall", "--purge-data")
        self.assertEqual(purged.returncode, 0, purged.stderr)
        self.assertFalse(tree.data_dir.exists())
        self.assertTrue(sibling.is_file(), "purge must not touch dev profile data")

    def test_custom_prefix_and_xdg_paths(self):
        tree = Tree(self, custom=True)
        result = tree.run_installer("install", "--start-at-login")
        self.assertEqual(result.returncode, 0, result.stderr)
        for path in (tree.service_launcher, tree.cli_launcher,
                     tree.libdir / "sill" / "service" / "sill" / "__main__.py",
                     tree.dbus_activation, tree.autostart):
            self.assertTrue(path.is_file(), path)
        self.assertFalse((tree.home / ".local").exists())
        for path, text in text_files(tree.prefix):
            for token in FORBIDDEN:
                self.assertNotIn(token, text, f"{token!r} found in {path}")
            self.assertNotIn(str(REPO), text, f"checkout path leaked into {path}")

        # The installed CLI finds its embedded prefix without SILL_PREFIX in the environment.
        env = {key: value for key, value in tree.env.items() if not key.startswith("SILL_")}
        env["SILL_PYTHON"] = sys.executable
        diagnostics = subprocess.run(
            [str(tree.cli_launcher), "diagnostics"], env=env,
            text=True, capture_output=True, timeout=60)
        self.assertEqual(diagnostics.returncode, 0, diagnostics.stderr)
        self.assertIn(f"Data directory: {tree.data_dir}", diagnostics.stdout)
        self.assertIn(f"Service package: {tree.libdir / 'sill' / 'service' / 'sill'}",
                      diagnostics.stdout)
        self.assertIn("present, managed", diagnostics.stdout)

        removed = tree.run_installer("uninstall")
        self.assertEqual(removed.returncode, 0, removed.stderr)
        for path in (tree.service_launcher, tree.cli_launcher,
                     tree.libdir / "sill", tree.dbus_activation, tree.autostart):
            self.assertFalse(path.exists(), path)

    def test_unmanaged_autostart_is_never_replaced_or_removed(self):
        tree = Tree(self)
        tree.autostart.parent.mkdir(parents=True)
        tree.autostart.write_text("[Desktop Entry]\nExec=/usr/bin/my-own-startup\n",
                                  encoding="utf-8")
        original = tree.autostart.read_text(encoding="utf-8")

        refused = tree.run_installer("install", "--start-at-login")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("unmanaged autostart", refused.stderr)
        self.assertFalse(tree.prefix.exists(), "refused opt-in must not leave partial files")
        self.assertEqual(tree.autostart.read_text(encoding="utf-8"), original)

        self.assertEqual(tree.run_installer("install").returncode, 0)
        self.assertEqual(tree.autostart.read_text(encoding="utf-8"), original)
        enable = tree.run_cli("autostart", "enable")
        self.assertEqual(enable.returncode, 2)
        self.assertIn("unmanaged autostart", enable.stderr)
        self.assertEqual(tree.autostart.read_text(encoding="utf-8"), original)
        disable = tree.run_cli("autostart", "disable")
        self.assertEqual(disable.returncode, 0, disable.stderr)
        self.assertIn("not managed", disable.stdout)
        self.assertEqual(tree.autostart.read_text(encoding="utf-8"), original)

        self.assertEqual(tree.run_installer("uninstall").returncode, 0)
        self.assertEqual(tree.autostart.read_text(encoding="utf-8"), original)

    def test_product_start_at_login_setting_syncs_autostart(self):
        tree = Tree(self)
        self.assertEqual(tree.run_installer("install").returncode, 0)
        sys.path.insert(0, str(SERVICE))
        try:
            from sill.clock import Clock
            from sill.core import Service
            from sill.store import Store
        finally:
            sys.path.remove(str(SERVICE))

        with mock.patch.dict(os.environ, tree.env, clear=True):
            tree.data_dir.mkdir(mode=0o700, parents=True)
            os.chmod(tree.data_dir, 0o700)
            def change(service, start_at_login: bool) -> dict:
                request = {"v": 1, "id": 1, "method": "settings.set",
                           "params": {"changes": {"general": {"start_at_login": start_at_login}}}}
                answer, _ = service.call(json.dumps(request))
                response = json.loads(answer)
                self.assertTrue(response["ok"], response)
                return response

            store = Store(tree.data_dir, NOW)
            try:
                service = Service(store, Clock(NOW), "", dev=False)
                change(service, True)
                self.assertTrue(tree.autostart.is_file())
                entry = tree.autostart.read_text(encoding="utf-8")
                self.assertIn("# Sill login startup entry (managed by sill-service)", entry)
                self.assertIn(f"Exec={tree.service_launcher}", entry)

                change(service, False)
                self.assertFalse(tree.autostart.exists())

                tree.autostart.parent.mkdir(parents=True, exist_ok=True)
                tree.autostart.write_text("[Desktop Entry]\nExec=/usr/bin/own\n", encoding="utf-8")
                change(service, True)
                self.assertEqual(tree.autostart.read_text(encoding="utf-8"),
                                 "[Desktop Entry]\nExec=/usr/bin/own\n",
                                 "service sync must not replace an unmanaged autostart entry")
                tree.autostart.unlink()
            finally:
                store.close()

            dev_data = tree.data_home / "sill-dev-a"
            dev_data.mkdir(mode=0o700, parents=True)
            os.chmod(dev_data, 0o700)
            store = Store(dev_data, NOW)
            try:
                dev_service = Service(store, Clock(NOW), "dev-a", dev=True)
                change(dev_service, True)
                self.assertFalse(tree.autostart.exists(),
                                 "dev profiles must never change OS login startup")
            finally:
                store.close()


@unittest.skipUnless(shutil.which("dbus-daemon") and shutil.which("gdbus"),
                     "dbus-daemon or gdbus is not installed")
class InstalledServiceCase(unittest.TestCase):
    def setUp(self):
        self.tree = Tree(self)
        self.assertEqual(self.tree.run_installer("install").returncode, 0)
        self.root = self.tree.root
        self.address_file = self.root / "bus.address"
        config = self.root / "bus.conf"
        config.write_text(BUS_CONFIG.format(socket=self.root / "bus"), encoding="utf-8")
        self.bus = subprocess.Popen(
            [shutil.which("dbus-daemon"), "--config-file", str(config),
             "--nofork", "--print-address=1"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            env={"PATH": os.environ.get("PATH", "/usr/bin")})
        self.addCleanup(self._stop_bus)
        ready, _, _ = select.select([self.bus.stdout], [], [], 10)
        self.assertTrue(ready, "private bus daemon did not print an address")
        self.address = self.bus.stdout.readline().strip()
        self.assertTrue(self.address.startswith("unix:path="), self.address)
        self.service_env = dict(self.tree.env)
        self.service_env["DBUS_SESSION_BUS_ADDRESS"] = self.address
        for name in ("SILL_PROFILE", "SILL_DATA_DIR", "SILL_SERVICE_LAUNCHER"):
            self.service_env.pop(name, None)

    def _stop_bus(self):
        if self.bus.poll() is None:
            self.bus.terminate()
            try:
                self.bus.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.bus.kill()
                self.bus.wait(timeout=5)
        if self.bus.stdout is not None:
            self.bus.stdout.close()

    def _owned(self) -> bool:
        result = subprocess.run(
            [shutil.which("gdbus"), "call", "--address", self.address,
             "--dest", "org.freedesktop.DBus", "--object-path", "/org/freedesktop/DBus",
             "--method", "org.freedesktop.DBus.NameHasOwner", "invalid.sill.Sill.Service"],
            env={"PATH": os.environ.get("PATH", "/usr/bin")},
            text=True, capture_output=True, timeout=10)
        return result.returncode == 0 and "(true,)" in result.stdout

    def _start(self) -> subprocess.Popen:
        proc = subprocess.Popen(
            [str(self.tree.service_launcher)], env=self.service_env,
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                self.fail(f"service exited early with {proc.returncode}: {proc.stderr.read()}")
            if self._owned():
                return proc
            time.sleep(0.05)
        proc.kill()
        _, error = proc.communicate(timeout=5)
        self.fail(f"service did not own its bus name in time: {error}")

    def _stop(self, proc: subprocess.Popen):
        self.assertIsNone(proc.poll(), "service already exited before SIGTERM")
        proc.send_signal(signal.SIGTERM)
        _, error = proc.communicate(timeout=10)
        self.assertEqual(proc.returncode, 0, f"clean stop failed: {error}")
        self.assertIn("sill: ready as invalid.sill.Sill.Service", error)

    def test_start_stop_single_instance_and_private_data_dir(self):
        first = self._start()
        mode = stat.S_IMODE(self.tree.data_dir.stat().st_mode)
        self.assertEqual(mode, 0o700)
        self.assertEqual(stat.S_IMODE((self.tree.data_dir / "sill.db").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((self.tree.data_dir / "lock").stat().st_mode), 0o600)

        second = subprocess.run(
            [str(self.tree.service_launcher)], env=self.service_env,
            text=True, capture_output=True, timeout=15)
        self.assertEqual(second.returncode, 4)
        self.assertIn("refused: a Sill service is already running for this profile.",
                      second.stderr)

        self._stop(first)

        # Clean stop released the lock: the service starts again and stops cleanly.
        again = self._start()
        self._stop(again)
        self.assertEqual(stat.S_IMODE(self.tree.data_dir.stat().st_mode), 0o700)

        # Diagnostics now reads the real store without connecting to the bus.
        env = {key: value for key, value in self.tree.env.items()
               if key != "DBUS_SESSION_BUS_ADDRESS"}
        env.pop("SILL_PROFILE", None)
        env.pop("SILL_DATA_DIR", None)
        diagnostics = self.tree.run_cli("diagnostics", extra_env=env)
        self.assertEqual(diagnostics.returncode, 0, diagnostics.stderr)
        self.assertIn("schema version: 4", diagnostics.stdout)
        self.assertIn("private (0700)", diagnostics.stdout)


if __name__ == "__main__":
    unittest.main()
