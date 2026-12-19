"""Names and places: the application id, the profile, the bus name and the data directory."""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path

from .errors import EXIT_USAGE, StartupError

# A placeholder until the user chooses the application id.
APP_ID = "invalid.sill.Sill"

PROFILE = re.compile(r"([a-z][a-z0-9]{0,15}(-[a-z0-9]{1,15}){0,3})?")

# The model chain, in order: the model identifier and its role.
MODELS = (
    ("ci/deepseek-v4.1-flash-1214", "primary"),
    ("ci/gemini-3.8-flash", "fallback"),
)


def profile(environ=os.environ) -> str:
    """The development profile, or "" for the installed product."""
    name = environ.get("SILL_PROFILE", "")
    if not PROFILE.fullmatch(name):
        raise StartupError(EXIT_USAGE, "refused: SILL_PROFILE is not a profile name.")
    return name


def bus_name(profile: str) -> str:
    name = APP_ID + ".Service"
    if profile:
        name += "." + "".join(part.capitalize() for part in profile.split("-"))
    return name


def object_path() -> str:
    return "/" + APP_ID.replace(".", "/") + "/Service"


def interface() -> str:
    return APP_ID + ".Service1"


def data_dir(profile: str, environ=os.environ) -> Path:
    """Where this profile's data lives. Not created here."""
    given = environ.get("SILL_DATA_DIR")
    if given:
        return Path(given)
    base = environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return Path(base) / ("sill-" + profile if profile else "sill")


def prepare_data_dir(path: Path) -> None:
    """Create the directory for this user alone, or refuse one that others can enter."""
    if not path.is_absolute():
        raise StartupError(EXIT_USAGE, "refused: the data directory must be an absolute path.")
    try:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = path.lstat()
    except OSError as error:
        raise StartupError(EXIT_USAGE, f"refused: the data directory cannot be used ({error.strerror}).")
    if not stat.S_ISDIR(info.st_mode):
        raise StartupError(EXIT_USAGE, "refused: the data directory is not a directory.")
    if info.st_uid != os.getuid():
        raise StartupError(EXIT_USAGE, "refused: the data directory belongs to another user.")
    if info.st_mode & 0o077:
        raise StartupError(EXIT_USAGE, "refused: the data directory is open to other users (want mode 700).")
