#!/bin/sh
# POSIX convenience wrapper: install the Sill backend with install.py.
# Every path is derived from the environment/flags; see README.md.
set -eu
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "${SILL_PYTHON:-python3}" "$DIR/install.py" install "$@"
