"""Settings: the defaults, what a change may be, and the stored document.

The defaults are the brief's. Where the brief is silent they are the design's, with the
overrides in plan/DESIGN_REQUESTS.md applied. This table is the only place they are written.
"""

from __future__ import annotations

import copy
import json
import math
import re
import unicodedata

from .errors import ContractError

MAX_TOPICS = 24
MAX_TOPIC_NAME = 40

WEIGHTS = ("less", "normal", "more")
LEVELS = ("new", "comfortable", "confident")
MATH = ("algebra", "statistics", "calculus", "linear_algebra")

# The topics a new store follows, in the order Settings lists them:
# the name, the name the first-launch line uses, and the weight.
SEED_TOPICS = (
    ("Economics", "Economics", "normal"),
    ("Finance and markets", "Finance", "normal"),
    ("AI", "AI", "more"),
    ("Technology", "Technology", "normal"),
    ("Quantitative finance", "Quantitative finance", "more"),
)

# The areas a level is kept for, in the order Settings lists them. The names are fixed.
SEED_AREAS = (
    ("Quantitative finance", "new"),
    ("Economics and finance", "new"),
    ("AI and technology", "confident"),
)

_SHORTCUT = re.compile(r"(<[A-Za-z0-9_]+>)*[A-Za-z0-9_]+")


def defaults() -> dict:
    return {
        "interests": {
            "topics": {name: weight for name, _, weight in SEED_TOPICS},
            "neighbouring": "some",
            "primers": "often",
            "show_why": True,
        },
        "level": {
            "areas": dict(SEED_AREAS),
            "math": list(MATH),
            "stretch": True,
            "notes": "key_terms",
        },
        "updates": {
            "interval_hours": 4,
            "articles": 8,
            "catch_up": True,
            "swap": "away",
            "paused": False,
        },
        "general": {
            "shelf_edge": "right",
            "start_at_login": False,
            "shortcut": "<Super><Shift>r",
        },
        "advanced": {
            "call_limit": 40,
            "full_text_retrieval": True,
            "prefer_free": True,
        },
        "reader": {
            "appearance": "system",
            "text_scale": 1.0,
            "notes_shown": True,
        },
    }


class _Invalid(Exception):
    pass


def _one_of(*allowed):
    def check(_current, value):
        # `type(...) is` and not `==`: True is not 1 here, and 4.0 is not 4.
        if not any(type(value) is type(option) and value == option for option in allowed):
            raise _Invalid
        return value
    return check


def _boolean(_current, value):
    if type(value) is not bool:
        raise _Invalid
    return value


def _integer(low: int, high: int):
    def check(_current, value):
        if type(value) is not int or not low <= value <= high:
            raise _Invalid
        return value
    return check


def _number(low: float, high: float):
    def check(_current, value):
        if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
            raise _Invalid
        return round(float(value), 2)
    return check


def _shortcut(_current, value):
    if type(value) is not str or len(value) > 60 or not _SHORTCUT.fullmatch(value):
        raise _Invalid
    return value


def _math(_current, value):
    """The skills the user has, each named once. Stored in the order Settings lists them."""
    if type(value) is not list or any(type(item) is not str or item not in MATH for item in value):
        raise _Invalid
    if len(set(value)) != len(value):
        raise _Invalid
    return [item for item in MATH if item in value]


def clean_name(value) -> str:
    """A topic name as stored: NFC, 1 to 40 characters, no control character, no space at an end."""
    if type(value) is not str:
        raise _Invalid
    name = unicodedata.normalize("NFC", value)
    if not 1 <= len(name) <= MAX_TOPIC_NAME or name != name.strip():
        raise _Invalid
    if any(unicodedata.category(char) in ("Cc", "Cs", "Zl", "Zp") for char in name):
        raise _Invalid
    return name


def _topics(current, value):
    """Weights by topic name. A name the store does not have is added after the others."""
    if type(value) is not dict:
        raise _Invalid
    merged = dict(current)
    named = set()
    for raw, weight in value.items():
        name = clean_name(raw)
        if name in named or type(weight) is not str or weight not in WEIGHTS:
            raise _Invalid
        named.add(name)
        merged[name] = weight
    if len(merged) > MAX_TOPICS:
        raise _Invalid
    return merged


def _areas(current, value):
    """Levels by area. The areas are fixed, so a name the store does not have is refused."""
    if type(value) is not dict:
        raise _Invalid
    merged = dict(current)
    for name, level in value.items():
        if name not in merged or type(level) is not str or level not in LEVELS:
            raise _Invalid
        merged[name] = level
    return merged


_SPEC = {
    "interests": {
        "topics": _topics,
        "neighbouring": _one_of("off", "some", "more"),
        "primers": _one_of("off", "sometimes", "often"),
        "show_why": _boolean,
    },
    "level": {
        "areas": _areas,
        "math": _math,
        "stretch": _boolean,
        "notes": _one_of("off", "key_terms", "detailed"),
    },
    "updates": {
        "interval_hours": _one_of(2, 4, 6, 8),
        "articles": _integer(3, 8),
        "catch_up": _boolean,
        "swap": _one_of("away", "ask"),
        "paused": _boolean,
    },
    "general": {
        "shelf_edge": _one_of("left", "right"),
        "start_at_login": _boolean,
        "shortcut": _shortcut,
    },
    "advanced": {
        "call_limit": _integer(2, 64),
        "full_text_retrieval": _boolean,
        "prefer_free": _boolean,
    },
    "reader": {
        "appearance": _one_of("system", "ink", "paper"),
        "text_scale": _number(0.8, 1.6),
        "notes_shown": _boolean,
    },
}


def changed(current: dict, changes) -> dict:
    """`current` with `changes` applied, or `invalid_params` naming every setting that was refused."""
    if type(changes) is not dict:
        raise ContractError("invalid_params", "changes is required.")
    document = copy.deepcopy(current)
    invalid = []
    for section, part in changes.items():
        if section not in _SPEC or type(part) is not dict:
            raise ContractError("invalid_params", "changes names something that is not a setting.")
        for key, value in part.items():
            check = _SPEC[section].get(key)
            if check is None:
                raise ContractError("invalid_params", "changes names something that is not a setting.")
            try:
                document[section][key] = check(document[section][key], value)
            except _Invalid:
                invalid.append(f"{section}.{key}")
    if invalid:
        raise ContractError(
            "invalid_params", "One or more settings are not valid.",
            {"invalid": list(dict.fromkeys(invalid))},
        )
    return document


def read(store) -> dict:
    """The settings document. A setting the stored document lacks takes its default."""
    document = defaults()
    row = store.db.execute("select document from settings where id = 1").fetchone()
    if row is not None:
        stored = json.loads(row["document"])
        for section, part in document.items():
            for key in part:
                if key in stored.get(section, {}):
                    part[key] = stored[section][key]
        # The areas are fixed by this table, whatever an older document listed.
        kept = stored.get("level", {}).get("areas", {})
        document["level"]["areas"] = {name: kept.get(name, level) for name, level in SEED_AREAS}
    return document


def topic_name(value) -> str | None:
    """The name a topic is stored under, or None when it is not one a topic can have."""
    try:
        return clean_name(value)
    except _Invalid:
        return None


def add_topic(store, name, now: str) -> str | None:
    """Add a topic to Interests at Normal. Returns the name as stored, or None when nothing was added:
    the topic is already there, Interests is full, or the name is not one a topic can have."""
    name = topic_name(name)
    document = read(store)
    topics = document["interests"]["topics"]
    if name is None or name in topics or len(topics) >= MAX_TOPICS:
        return None
    topics[name] = "normal"
    write(store, document, now)
    return name


def drop_topic_at_normal(store, name: str, now: str) -> bool:
    """Remove a topic that still stands at Normal. Returns whether it went."""
    document = read(store)
    topics = document["interests"]["topics"]
    if topics.get(name) != "normal":
        return False
    del topics[name]
    write(store, document, now)
    return True


def write(store, document: dict, now: str) -> None:
    store.db.execute(
        "insert into settings (id, document, updated_at) values (1, ?, ?)"
        " on conflict (id) do update set document = excluded.document, updated_at = excluded.updated_at",
        (json.dumps(document, ensure_ascii=False, separators=(",", ":")), now),
    )


def first_launch_interests(document: dict) -> list[str]:
    """The topics the first-launch line names: every topic not turned down, in order."""
    short = {name: label for name, label, _ in SEED_TOPICS}
    topics = document["interests"]["topics"]
    return [short.get(name, name) for name, weight in topics.items() if weight != "less"][:12]
