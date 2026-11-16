"""The store's schema, as a list of steps. `PRAGMA user_version` counts the steps applied.

A step is never edited once a store may have run it; a change to the schema is a new step.
Each step runs in one transaction with the version change, so a failed step leaves the store as it was.
"""

from __future__ import annotations

import sqlite3


class StoreTooNew(Exception):
    """The store was written by a later version of Sill."""


def _1_meta_and_settings(db: sqlite3.Connection, now: str) -> None:
    db.execute("create table meta (key text primary key, value any not null) strict, without rowid")
    db.execute("insert into meta (key, value) values ('rev', 0), ('created_at', ?)", (now,))
    # One row: the settings document as the user last left it. No row means every default.
    db.execute(
        "create table settings ("
        " id integer primary key check (id = 1),"
        " document text not null,"
        " updated_at text not null) strict"
    )


STEPS = (_1_meta_and_settings,)


def migrate(db: sqlite3.Connection, now: str) -> int:
    """Bring the store to the latest version. Returns the number of steps run."""
    version = db.execute("pragma user_version").fetchone()[0]
    if version > len(STEPS):
        raise StoreTooNew
    for number in range(version, len(STEPS)):
        db.execute("begin immediate")
        try:
            STEPS[number](db, now)
            db.execute(f"pragma user_version = {number + 1}")
            db.execute("commit")
        except BaseException:
            db.execute("rollback")
            raise
    return len(STEPS) - version
