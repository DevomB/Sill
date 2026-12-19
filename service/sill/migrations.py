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


def _2_articles_selections_feedback(db: sqlite3.Connection, now: str) -> None:
    # A saved article. `n` is the row number the search index and the selections use; `id` is the contract's.
    # body, alternatives, deeper and ai are JSON as the article document carries them.
    db.execute(
        "create table article ("
        " n integer primary key,"
        " id text not null unique,"
        " kind text not null,"
        " topic text not null,"
        " subject text not null,"
        " neighbour_of text,"
        " source_name text not null,"
        " source_type text not null,"
        " url text not null,"
        " published_at text,"
        " fetched_at text not null,"
        " read_minutes integer not null,"
        " headline_original text not null,"
        " opening_lines text,"
        " access text not null,"
        " prepared text not null,"
        " body text not null,"
        " alternatives text not null,"
        " deeper text not null,"
        " ai text,"
        " why_code text not null,"
        " why_text text not null,"
        " seen_at text,"
        " kept_at text,"
        " stored_at text not null) strict"
    )
    db.execute("create index article_kept on article (kept_at) where kept_at is not null")
    # These two outlive the article they name, so neither refers to its row.
    db.execute("create table hidden (article_id text primary key, hidden_at text not null) strict, without rowid")
    db.execute(
        "create table reading ("
        " article_id text primary key,"
        " topic text not null,"
        " subject text not null,"
        " read_at text not null) strict, without rowid"
    )
    # `ordinal` counts the selections shown, in the order they were shown; null while one waits.
    db.execute(
        "create table selection ("
        " id text primary key,"
        " origin text not null,"
        " created_at text not null,"
        " committed_at text,"
        " ordinal integer) strict, without rowid"
    )
    # A selection fixes its articles, their positions and why-lines. A row goes with its article.
    db.execute(
        "create table selection_item ("
        " selection_id text not null references selection (id) on delete cascade,"
        " position integer not null,"
        " article_n integer not null references article (n) on delete cascade,"
        " why_code text not null,"
        " why_text text not null,"
        " new integer not null default 0,"
        " primary key (selection_id, position)) strict, without rowid"
    )
    db.execute("create index selection_item_article on selection_item (article_n)")
    # topic, subject and source_name are the article's when the note was made: the note outlives it.
    db.execute(
        "create table feedback ("
        " id text primary key,"
        " article_id text not null,"
        " direction text not null,"
        " scope text not null,"
        " detail text,"
        " topic text not null,"
        " subject text not null,"
        " source_name text not null,"
        " added_topic text,"
        " created_at text not null) strict, without rowid"
    )
    # The search index holds no text, only word keys (see words.py), one column for each place a match is
    # reported in. Its rowid is the article's `n`.
    db.execute(
        "create virtual table search using fts5("
        " headline, topic, subject, source, headline_original, summary, text,"
        " content='', contentless_delete=1, tokenize='ascii')"
    )


def _3_call_ledger(db: sqlite3.Connection, now: str) -> None:
    # One row for each model attempt, written before the attempt is launched and never removed by
    # retention or Clear. `outcome` and `seconds` are filled when the attempt ends; a row without them
    # is an attempt that was counted and whose end the service did not see.
    db.execute(
        "create table call_ledger ("
        " id integer primary key,"
        " local_day text not null,"
        " started_at text not null,"
        " provider text not null,"
        " purpose text not null,"
        " input_bytes integer not null,"
        " outcome text,"
        " seconds real) strict"
    )
    db.execute("create index call_ledger_day on call_ledger (local_day)")


def _4_call_roles(db: sqlite3.Connection, now: str) -> None:
    # The ledger counts attempts by model role instead of provider.
    db.execute("alter table call_ledger rename column provider to role")
    db.execute(
        "update call_ledger set role = case role"
        " when 'claude' then 'primary' when 'codex' then 'fallback' else role end")

STEPS = (_1_meta_and_settings, _2_articles_selections_feedback, _3_call_ledger, _4_call_roles)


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
