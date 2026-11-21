"""The store: migrations, the lock, transactions, the revision, and the data directory."""

from __future__ import annotations

import os
import resource
import shutil
import signal
import sqlite3
import tempfile
import unittest
from pathlib import Path

from support import NOW, StoreCase, problems

from sill import config, migrations
from sill.errors import EXIT_RUNNING, EXIT_STORE, EXIT_USAGE, StartupError
from sill.store import FILE, Store


class Opening(StoreCase):
    def test_new_store_is_at_the_latest_version_with_revision_zero(self):
        version = self.store.db.execute("pragma user_version").fetchone()[0]
        self.assertEqual(version, len(migrations.STEPS))
        self.assertEqual(self.store.rev(), 0)

    def test_files_are_for_the_user_alone(self):
        for path in self.directory.iterdir():
            self.assertEqual(path.stat().st_mode & 0o077, 0, path.name)

    def test_reopening_runs_no_step_and_keeps_the_revision(self):
        self.store.run(lambda: self.store.touch("settings"))
        self.open()
        self.assertEqual(self.store.rev(), 1)
        self.assertEqual(migrations.migrate(self.store.db, NOW), 0)

    def test_a_second_store_on_the_directory_is_refused_until_the_first_closes(self):
        with self.assertRaises(StartupError) as caught:
            Store(self.directory, NOW)
        self.assertEqual(caught.exception.status, EXIT_RUNNING)
        self.store.close()
        Store(self.directory, NOW).close()

    def test_a_store_from_a_later_version_is_refused_and_left_alone(self):
        self.store.db.execute("pragma user_version = 99")
        self.store.close()
        before = (self.directory / FILE).read_bytes()
        with self.assertRaises(StartupError) as caught:
            Store(self.directory, NOW)
        self.assertEqual(caught.exception.status, EXIT_STORE)
        self.assertEqual((self.directory / FILE).read_bytes(), before)
        # The refusal released the lock.
        db = sqlite3.connect(self.directory / FILE)
        db.execute(f"pragma user_version = {len(migrations.STEPS)}")
        db.close()
        Store(self.directory, NOW).close()

    def test_a_file_that_is_not_a_store_is_refused(self):
        self.store.close()
        for extra in ("-wal", "-shm"):
            (self.directory / (FILE + extra)).unlink(missing_ok=True)
        (self.directory / FILE).write_bytes(b"this is not a database" * 100)
        with self.assertRaises(StartupError) as caught:
            Store(self.directory, NOW)
        self.assertEqual(caught.exception.status, EXIT_STORE)

    def test_a_start_with_no_room_to_tidy_the_log_reads_the_store_and_tidies_later(self):
        """A full disk after a kill: the log cannot be carried into the store. Here no file may grow."""
        for n in range(40):
            self.store.run(lambda n=n: self.store.db.execute(
                "insert into meta (key, value) values (?, ?)", (f"filler{n}", "x" * 4000)))
        left = tempfile.TemporaryDirectory()
        self.addCleanup(left.cleanup)
        for path in self.directory.iterdir():           # what a kill leaves: the store with its log
            shutil.copy2(path, left.name)
        self.store.close()
        self.store, self.directory = None, Path(left.name)
        log = self.directory / (FILE + "-wal")
        soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
        was = signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, ((self.directory / FILE).stat().st_size, hard))
        try:
            self.open()
        finally:
            resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))
            signal.signal(signal.SIGXFSZ, was)
        self.assertGreater(log.stat().st_size, 0, "the start had room after all, so this shows nothing")
        held = self.store.db.execute("select count(*) from meta where key like 'filler%'").fetchone()[0]
        self.assertEqual(held, 40)
        self.result("settings.get", {})                 # with room again, the next call tidies
        self.assertEqual(log.stat().st_size, 0)

    def test_a_step_that_fails_leaves_the_store_as_it_was(self):
        def broken(db, now):
            db.execute("create table half_made (id integer primary key) strict")
            raise RuntimeError("the step failed")

        steps = migrations.STEPS
        migrations.STEPS = steps + (broken,)
        self.addCleanup(setattr, migrations, "STEPS", steps)
        with self.assertRaises(RuntimeError):
            migrations.migrate(self.store.db, NOW)
        self.assertEqual(self.store.db.execute("pragma user_version").fetchone()[0], len(steps))
        tables = [row[0] for row in self.store.db.execute("select name from sqlite_master")]
        self.assertNotIn("half_made", tables)
        self.assertFalse(self.store.db.in_transaction)


class Transactions(StoreCase):
    def test_a_read_moves_nothing_and_raises_nothing(self):
        result, rev, event = self.store.run(lambda: "read")
        self.assertEqual((result, rev, event), ("read", 0, None))

    def test_a_change_moves_the_revision_once_and_names_its_topics_in_order(self):
        def work():
            self.store.touch("settings", "status")
            self.store.touch("settings", "shelf")

        _, rev, event = self.store.run(work)
        self.assertEqual(rev, 1)
        self.assertEqual(event, {"v": 1, "event": "changed", "rev": 1, "topics": ["settings", "status", "shelf"]})
        self.assertEqual(problems(event, "envelope.json#/$defs/event"), [])

    def test_each_change_is_synced_to_the_disk_as_it_is_stored(self):
        """Only the setting can be held here: no test of this kind can cut the power."""
        self.assertEqual(self.store.db.execute("pragma journal_mode").fetchone()[0], "wal")
        self.assertEqual(self.store.db.execute("pragma synchronous").fetchone()[0], 2)     # full
        self.open()
        self.assertEqual(self.store.db.execute("pragma synchronous").fetchone()[0], 2)

    def test_work_that_fails_stores_nothing(self):
        def work():
            self.store.db.execute("update meta set value = 'changed' where key = 'created_at'")
            self.store.touch("settings")
            raise RuntimeError("after the write")

        with self.assertRaises(RuntimeError):
            self.store.run(work)
        self.assertEqual(self.store.rev(), 0)
        created = self.store.db.execute("select value from meta where key = 'created_at'").fetchone()[0]
        self.assertEqual(created, NOW)
        self.assertEqual(self.store.run(lambda: None), (None, 0, None))

    def test_an_event_holds_sixteen_topics_and_drops_articles_first(self):
        articles = [f"article:a_fixture{number:04d}" for number in range(20)]
        _, _, event = self.store.run(lambda: self.store.touch(*articles, "shelf", "library"))
        self.assertEqual(len(event["topics"]), 16)
        self.assertIn("shelf", event["topics"])
        self.assertIn("library", event["topics"])
        self.assertEqual(problems(event, "envelope.json#/$defs/event"), [])


class DataDirectory(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)

    def refused(self, path: Path) -> str:
        with self.assertRaises(StartupError) as caught:
            config.prepare_data_dir(path)
        self.assertEqual(caught.exception.status, EXIT_USAGE)
        return str(caught.exception)

    def test_it_is_made_for_the_user_alone(self):
        path = self.base / "one" / "two"
        config.prepare_data_dir(path)
        self.assertEqual(path.stat().st_mode & 0o777, 0o700)

    def test_a_relative_path_is_refused(self):
        self.assertIn("absolute", self.refused(Path("relative/sill")))

    def test_a_directory_open_to_others_is_refused(self):
        path = self.base / "open"
        path.mkdir()
        for mode in (0o750, 0o705, 0o701):
            os.chmod(path, mode)
            self.assertIn("other users", self.refused(path))

    def test_a_file_or_a_link_in_its_place_is_refused(self):
        (self.base / "file").write_text("")
        self.refused(self.base / "file")
        (self.base / "real").mkdir(mode=0o700)
        (self.base / "link").symlink_to(self.base / "real")
        self.assertIn("not a directory", self.refused(self.base / "link"))

    def test_where_it_is(self):
        home = {"XDG_DATA_HOME": "/x/data"}
        self.assertEqual(config.data_dir("dev-a", home), Path("/x/data/sill-dev-a"))
        self.assertEqual(config.data_dir("", home), Path("/x/data/sill"))
        self.assertEqual(config.data_dir("dev-a", {"SILL_DATA_DIR": "/y", **home}), Path("/y"))


class Names(unittest.TestCase):
    def test_bus_name_carries_the_profile(self):
        self.assertEqual(config.bus_name(""), "invalid.sill.Sill.Service")
        self.assertEqual(config.bus_name("dev-a"), "invalid.sill.Sill.Service.DevA")
        self.assertEqual(config.object_path(), "/invalid/sill/Sill/Service")
        self.assertEqual(config.interface(), "invalid.sill.Sill.Service1")

    def test_a_profile_is_a_name_the_contract_allows(self):
        self.assertEqual(config.profile({}), "")
        self.assertEqual(config.profile({"SILL_PROFILE": "dev-b"}), "dev-b")
        for bad in ("Dev", "dev_a", "../x", "dev-", "a" * 17, "dev a"):
            with self.assertRaises(StartupError, msg=bad):
                config.profile({"SILL_PROFILE": bad})


if __name__ == "__main__":
    unittest.main()
