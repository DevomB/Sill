"""The export: one new zip file holding what the user would want back, and no credential.

  manifest.json       what wrote the file and when, and how many records each part holds
  settings.json       the settings document
  feedback.jsonl      each More and Less note, as stored
  hidden.jsonl        each hidden article: its id and when it was hidden
  reading.jsonl       each article seen or read to the end: its id, topic, subject and the two times
  calls.jsonl         model attempts counted on each local day, in all and for each provider
  kept/<id>.json      each kept article as `article.get` gives it, with its AI text and who wrote it

A `.jsonl` file holds one JSON object on each line. Ids and times are the stored ones. The file is
created new and private, and nothing is ever written over.
"""

from __future__ import annotations

import json
import os
import unicodedata
import zipfile

from . import CONTRACT, VERSION, articles, ledger, settings
from .errors import ContractError

FORMAT = 1
MAX_PATH_BYTES = 4096
MAX_NAMES = 1000    # how many exports of one second a directory may hold

_NEW = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC


def _refuse(message: str):
    raise ContractError("invalid_params", message)


def _plain(path: str) -> bool:
    """Whether an answer can carry this path: UTF-8, at most 4096 bytes, no control character."""
    try:
        size = len(path.encode("utf-8"))
    except UnicodeError:
        return False
    return size <= MAX_PATH_BYTES and not any(
        unicodedata.category(char) == "Cc" or char in "\u2028\u2029" for char in path)


def place(store, directory) -> str:
    """The directory an export may be written to, resolved. Refuses anything else."""
    if type(directory) is not str or not directory:
        _refuse("directory is required.")
    if not _plain(directory):
        _refuse("directory is a path of at most 4096 bytes with no control character.")
    if not os.path.isabs(directory):
        _refuse("directory is an absolute path.")
    try:
        resolved = os.path.realpath(directory, strict=True)
    except (OSError, ValueError):
        _refuse("directory names no directory.")
    if not os.path.isdir(resolved):
        _refuse("directory names no directory.")
    # The answer carries the resolved path, and a link can lead to a name the given one did not show.
    if not _plain(resolved):
        _refuse("directory is a path of at most 4096 bytes with no control character.")
    own = os.path.realpath(store.directory)
    if resolved == own or resolved.startswith(own.rstrip(os.sep) + os.sep):
        _refuse("directory is outside Sill's own data.")
    return resolved


def _lines(records) -> bytes:
    return "".join(
        json.dumps(record, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"
        for record in records).encode("utf-8")


def _document(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, indent=1) + "\n").encode("utf-8")


def _reading(store) -> list[dict]:
    """What was seen and what was read to the end, one record for each article id."""
    records = {}
    for row in store.db.execute(
            "select id, topic, subject, seen_at from article where seen_at is not null order by n"):
        records[row["id"]] = {
            "article_id": row["id"], "topic": row["topic"], "subject": row["subject"],
            "seen_at": row["seen_at"], "read_at": None}
    for row in store.db.execute("select * from reading order by read_at, article_id"):
        record = records.setdefault(row["article_id"], {
            "article_id": row["article_id"], "topic": row["topic"], "subject": row["subject"],
            "seen_at": None, "read_at": None})
        record["read_at"] = row["read_at"]
    return list(records.values())


def _parts(store, now: str) -> dict[str, bytes]:
    db = store.db
    feedback = [dict(row) for row in db.execute("select * from feedback order by created_at, id")]
    hidden = [dict(row) for row in db.execute("select * from hidden order by hidden_at, article_id")]
    reading = _reading(store)
    calls = ledger.daily(store)
    kept = db.execute("select * from article where kept_at is not null order by kept_at, id").fetchall()
    parts = {
        "settings.json": _document(settings.read(store)),
        "feedback.jsonl": _lines(feedback),
        "hidden.jsonl": _lines(hidden),
        "reading.jsonl": _lines(reading),
        "calls.jsonl": _lines(calls),
    }
    for row in kept:
        parts[f"kept/{row['id']}.json"] = _document(articles.document(store, row))
    manifest = {
        "format": FORMAT,
        "service": VERSION,
        "contract": CONTRACT,
        "storage": db.execute("pragma user_version").fetchone()[0],
        "exported_at": now,
        "store_created_at": store.note("created_at"),
        "records": {
            "feedback": len(feedback), "hidden": len(hidden), "reading": len(reading),
            "call_days": len(calls), "kept": len(kept)},
        "kept": [{"article_id": row["id"], "kept_at": row["kept_at"]} for row in kept],
    }
    return {"manifest.json": _document(manifest), **parts}


def _create(directory: str, now: str) -> tuple[int, str]:
    """Make the new file. Its name says when; a later one of the same second takes a number."""
    stem = "sill-export-" + now.replace("-", "").replace(":", "")
    for number in range(1, MAX_NAMES + 1):
        path = os.path.join(directory, stem + ("" if number == 1 else f"-{number}") + ".zip")
        try:
            return os.open(path, _NEW, 0o600), path
        except FileExistsError:
            continue
        except OSError:
            _refuse("directory cannot be written to.")
    _refuse("directory cannot take another export.")


def write(store, clock, directory) -> str:
    """Write the export into `directory` and return the new file's path."""
    resolved = place(store, directory)
    now = clock.stamp()
    parts = _parts(store, now)
    fd, path = _create(resolved, now)
    moment = clock.now()
    stamp = (max(moment.year, 1980), moment.month, moment.day, moment.hour, moment.minute, moment.second)
    try:
        with os.fdopen(fd, "wb") as file:
            os.fchmod(file.fileno(), 0o600)
            with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
                for name, data in parts.items():
                    entry = zipfile.ZipInfo(name, date_time=stamp)
                    entry.compress_type = zipfile.ZIP_DEFLATED
                    entry.external_attr = 0o600 << 16
                    archive.writestr(entry, data)
            file.flush()
            os.fsync(file.fileno())
        # The name has to be stored as well before anything is removed on the strength of it.
        folder = os.open(resolved, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)
    except BaseException:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise
    return path
