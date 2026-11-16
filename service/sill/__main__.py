"""Start the service: `PYTHONPATH=service python3 -m sill [--dev]`.

Reads SILL_PROFILE (a development profile such as dev-a; empty for the installed product),
SILL_DATA_DIR (default: sill or sill-<profile> under XDG_DATA_HOME) and the session bus address.
With --dev it also answers the dev.* methods the tests fill and age the store with, and reads
SILL_DEV_NOW as a fixed time.

Exit status: 0 stopped by a signal, 2 bad argument or directory, 3 no bus, 4 already running,
5 the store cannot be used.
"""

from __future__ import annotations

import argparse
import os
import sys

from .errors import StartupError


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m sill", description="Sill's background service.")
    parser.add_argument("--dev", action="store_true",
                        help="answer the dev.* methods too; needs a profile in SILL_PROFILE")
    arguments = parser.parse_args(argv)
    os.umask(0o077)
    try:
        from .dbus_transport import serve
        return serve(dev=arguments.dev)
    except StartupError as refusal:
        print("sill: " + str(refusal), file=sys.stderr)
        return refusal.status


if __name__ == "__main__":
    sys.exit(main())
