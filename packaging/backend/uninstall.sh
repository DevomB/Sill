#!/bin/sh
# POSIX convenience wrapper: remove the Sill backend with install.py.
# Preserves user data unless --purge-data (or SILL_PURGE_DATA=1) is given.
set -eu
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "${SILL_PYTHON:-python3}" "$DIR/install.py" uninstall "$@"
