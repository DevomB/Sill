#!/usr/bin/env bash
# Remove a per-user Sill installation created by packaging/install.sh.
#
# Removes installed files, delayed D-Bus activation files and any opt-in login
# startup file. Preserves user data under XDG_DATA_HOME/sill unless
# --purge-data is explicitly passed.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
# shellcheck source=common/lib.sh
. "${SCRIPT_DIR}/common/lib.sh"

usage() {
    cat <<'EOF'
Usage: packaging/uninstall.sh [options]

Remove installed Sill program and desktop files. User data is preserved unless
--purge-data is passed.

Options:
  --prefix DIR         Install prefix (default: $PREFIX or $HOME/.local)
  --dry-run            Print planned actions without changing files
  --purge-data         Also remove the installed product's data directory
                       (XDG_DATA_HOME/sill). Development profile data such as
                       sill-dev-a is never touched.
  -h, --help           Show this help

Environment:
  PREFIX, XDG_DATA_HOME, XDG_CONFIG_HOME
EOF
}

DRY_RUN=0
PURGE_DATA=0
PREFIX_GIVEN="${PREFIX:-}"
XDG_DATA_GIVEN="${XDG_DATA_HOME:-}"
XDG_CONFIG_GIVEN="${XDG_CONFIG_HOME:-}"

while [ $# -gt 0 ]; do
    case "$1" in
        --prefix)
            [ $# -ge 2 ] || sill_die "--prefix needs a directory"
            PREFIX_GIVEN="$2"
            shift 2
            ;;
        --prefix=*)
            PREFIX_GIVEN="${1#*=}"
            shift
            ;;
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --purge-data)
            PURGE_DATA=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            sill_die "unknown option: $1 (try --help)"
            ;;
    esac
done

[ -n "${HOME:-}" ] || sill_die "HOME is not set"
if [ -z "${PREFIX_GIVEN}" ]; then
    PREFIX_GIVEN="${HOME}/.local"
fi
if [ -z "${XDG_DATA_GIVEN}" ]; then
    XDG_DATA_GIVEN="${HOME}/.local/share"
fi
if [ -z "${XDG_CONFIG_GIVEN}" ]; then
    XDG_CONFIG_GIVEN="${HOME}/.config"
fi

sill_export_paths "${PREFIX_GIVEN}" "${XDG_DATA_GIVEN}" "${XDG_CONFIG_GIVEN}"

unset SILL_PROFILE SILL_DATA_DIR SILL_DEV_NOW

SILL_PYTHON="${SILL_PYTHON:-python3}"
command -v "${SILL_PYTHON}" >/dev/null 2>&1 || sill_die "python3 is required (SILL_PYTHON=${SILL_PYTHON})"

BACKEND="${REPO_ROOT}/packaging/backend/install.py"
if [ ! -f "${BACKEND}" ]; then
    BACKEND="${SILL_LIBDIR}/sill/install.py"
fi
DESKTOP_UNINSTALL="${REPO_ROOT}/packaging/desktop/uninstall.sh"
[ -f "${DESKTOP_UNINSTALL}" ] || sill_die "missing desktop uninstall module: ${DESKTOP_UNINSTALL}"

export SILL_REPO_ROOT="${REPO_ROOT}"
export SILL_DRY_RUN="${DRY_RUN}"
export SILL_PURGE_DATA="${PURGE_DATA}"
export SILL_START_AT_LOGIN=0
export SILL_PYTHON

sill_log "prefix: ${SILL_PREFIX}"
sill_log "data:   ${SILL_XDG_DATA_HOME}"
[ "${DRY_RUN}" = 1 ] && sill_log "dry run: no files will be changed"

# --- desktop (binaries, fonts/licenses, desktop entry, extension, activation) ---
desktop_args=(--prefix "${SILL_PREFIX}"
    --xdg-data-home "${SILL_XDG_DATA_HOME}"
    --bin-dir "${SILL_BINDIR}")
if [ "${DRY_RUN}" = 1 ]; then
    desktop_args+=(--dry-run)
fi
sill_log "desktop: bash ${DESKTOP_UNINSTALL} ${desktop_args[*]}"
bash "${DESKTOP_UNINSTALL}" "${desktop_args[@]}"

# --- backend (service package, service activation, opt-in login startup) ---
if [ -f "${BACKEND}" ]; then
    backend_args=(uninstall
        --prefix "${SILL_PREFIX}"
        --bindir "${SILL_BINDIR}"
        --libdir "${SILL_LIBDIR}"
        --xdg-data-home "${SILL_XDG_DATA_HOME}"
        --xdg-config-home "${SILL_XDG_CONFIG_HOME}")
    if [ "${PURGE_DATA}" = 1 ]; then
        backend_args+=(--purge-data)
    fi
    if [ "${DRY_RUN}" = 1 ]; then
        backend_args+=(--dry-run)
    fi
    sill_log "backend: ${SILL_PYTHON} ${BACKEND} ${backend_args[*]}"
    # Desktop removal refreshed activation for app/shelf; this script refreshes
    # once more after the backend service file is removed.
    SILL_SKIP_DBUS_RELOAD=1 "${SILL_PYTHON}" "${BACKEND}" "${backend_args[@]}"
else
    sill_warn "backend uninstall module not found; skipping service removal"
fi

if [ "${DRY_RUN}" = 1 ]; then
    sill_log "dry run complete; nothing was changed"
    exit 0
fi

# Desktop removal refreshed activation for its app/shelf entries; the backend
# service entry is removed after that, so refresh once more after backend.
sill_reload_dbus_activation

if [ "${PURGE_DATA}" = 1 ]; then
    if [ -e "${SILL_XDG_DATA_HOME}/sill" ] || [ -L "${SILL_XDG_DATA_HOME}/sill" ]; then
        sill_warn "user data was not purged (refused or non-removable): ${SILL_XDG_DATA_HOME}/sill"
    else
        sill_log "user data purged: ${SILL_XDG_DATA_HOME}/sill"
    fi
else
    sill_log "user data preserved: ${SILL_XDG_DATA_HOME}/sill"
fi
sill_log "uninstall complete"
