#!/usr/bin/env bash
# Install Sill for the current user from this checkout.
#
# Defaults:
#   PREFIX=$HOME/.local
#   XDG_DATA_HOME=$HOME/.local/share
#   XDG_CONFIG_HOME=$HOME/.config
#
# Installation never launches Sill, never enables the GNOME Shell extension and
# never enables login startup unless --start-at-login is passed. User data under
# XDG_DATA_HOME/sill is never touched by installation.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
# shellcheck source=common/lib.sh
. "${SCRIPT_DIR}/common/lib.sh"

usage() {
    cat <<'EOF'
Usage: packaging/install.sh [options]

Install Sill under PREFIX with data/config files under the XDG base
directories. Uses release binaries already built in app/target/release unless
--build is given.

Options:
  --prefix DIR         Install prefix (default: $PREFIX or $HOME/.local)
  --dry-run            Print planned actions without changing files
  --build              Build the Rust release binaries first
  --start-at-login     Install the opt-in login startup file (off by default)
  -h, --help           Show this help

Environment:
  PREFIX, XDG_DATA_HOME, XDG_CONFIG_HOME, CARGO_TARGET_DIR,
  SILL_BINARY_DIR      Override the directory holding release binaries.

The desktop entry is installed, but the GNOME Shell extension stays disabled
until you explicitly enable it (for example: gnome-extensions enable
sill-shelf@sill.invalid) and log in again.
EOF
}

DRY_RUN=0
START_AT_LOGIN=0
BUILD=0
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
        --build)
            BUILD=1
            shift
            ;;
        --start-at-login)
            START_AT_LOGIN=1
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

# Never let a development profile from the caller's shell leak into installed
# artifacts or configuration. The installed product uses the empty profile.
unset SILL_PROFILE SILL_DATA_DIR SILL_DEV_NOW

SILL_PYTHON="${SILL_PYTHON:-python3}"
command -v "${SILL_PYTHON}" >/dev/null 2>&1 || sill_die "python3 is required (SILL_PYTHON=${SILL_PYTHON})"

BACKEND="${REPO_ROOT}/packaging/backend/install.py"
DESKTOP_INSTALL="${REPO_ROOT}/packaging/desktop/install.sh"
[ -f "${BACKEND}" ] || sill_die "missing backend module: ${BACKEND}"
[ -f "${DESKTOP_INSTALL}" ] || sill_die "missing desktop module: ${DESKTOP_INSTALL}"

RELEASE_DIR="${SILL_BINARY_DIR:-${CARGO_TARGET_DIR:-${REPO_ROOT}/app/target}/release}"

if [ "${BUILD}" = 1 ]; then
    command -v cargo >/dev/null 2>&1 || sill_die "cargo is required for --build"
    # Keep compile-time source paths out of release artifacts so they never
    # embed the builder's home or checkout path. Remap the cargo/rustup homes
    # rather than $HOME so throwaway-HOME test builds share one cargo cache.
    build_cargo_home="${CARGO_HOME:-${HOME}/.cargo}"
    build_rustup_home="${RUSTUP_HOME:-${HOME}/.rustup}"
    build_rustflags="${RUSTFLAGS:-}"
    build_rustflags="${build_rustflags:+${build_rustflags} }--remap-path-prefix=${REPO_ROOT}=/build/sill --remap-path-prefix=${build_cargo_home}=/build/cargo --remap-path-prefix=${build_rustup_home}=/build/rustup"
    if [ "${DRY_RUN}" = 1 ]; then
        sill_log "would build release binaries with RUSTFLAGS='${build_rustflags}': cargo build --release --locked -p sill-shell -p sill-shelf -p sill-reader"
    else
        sill_log "building release binaries"
        (
            cd "${REPO_ROOT}/app"
            RUSTFLAGS="${build_rustflags}" cargo build --release --locked -p sill-shell -p sill-shelf -p sill-reader
        )
    fi
fi

if [ "${DRY_RUN}" != 1 ]; then
    [ -x "${RELEASE_DIR}/sill" ] || sill_die "missing release binary ${RELEASE_DIR}/sill (run with --build)"
    [ -x "${RELEASE_DIR}/sill-shelf" ] || sill_die "missing release binary ${RELEASE_DIR}/sill-shelf (run with --build)"
fi

export SILL_REPO_ROOT="${REPO_ROOT}"
export SILL_RELEASE_DIR="${RELEASE_DIR}"
export SILL_RELEASE_BIN_DIR="${RELEASE_DIR}"
export SILL_PYTHON
export SILL_DRY_RUN="${DRY_RUN}"
export SILL_START_AT_LOGIN="${START_AT_LOGIN}"
export SILL_PURGE_DATA=0

sill_log "prefix: ${SILL_PREFIX}"
sill_log "data:   ${SILL_XDG_DATA_HOME}"
sill_log "config: ${SILL_XDG_CONFIG_HOME}"
[ "${DRY_RUN}" = 1 ] && sill_log "dry run: no files will be changed"

# --- backend (service package, service activation, opt-in login startup) ---
backend_args=(install
    --prefix "${SILL_PREFIX}"
    --bindir "${SILL_BINDIR}"
    --libdir "${SILL_LIBDIR}"
    --xdg-data-home "${SILL_XDG_DATA_HOME}"
    --xdg-config-home "${SILL_XDG_CONFIG_HOME}")
if [ "${START_AT_LOGIN}" = 1 ]; then
    backend_args+=(--start-at-login)
fi
if [ "${DRY_RUN}" = 1 ]; then
    backend_args+=(--dry-run)
fi
sill_log "backend: ${SILL_PYTHON} ${BACKEND} ${backend_args[*]}"
# The desktop step runs last and refreshes session D-Bus activation once for
# all newly written service files (app, shelf and backend).
SILL_SKIP_DBUS_RELOAD=1 "${SILL_PYTHON}" "${BACKEND}" "${backend_args[@]}"

# --- desktop (binaries, fonts/licenses, desktop entry, extension, activation) ---
desktop_args=(--prefix "${SILL_PREFIX}"
    --xdg-data-home "${SILL_XDG_DATA_HOME}"
    --repo-root "${REPO_ROOT}"
    --release-dir "${RELEASE_DIR}"
    --bin-dir "${SILL_BINDIR}")
if [ "${DRY_RUN}" = 1 ]; then
    desktop_args+=(--dry-run)
fi
sill_log "desktop: bash ${DESKTOP_INSTALL} ${desktop_args[*]}"
bash "${DESKTOP_INSTALL}" "${desktop_args[@]}"

if [ "${DRY_RUN}" = 1 ]; then
    sill_log "dry run complete; nothing was changed"
    exit 0
fi

sill_log "installed Sill under ${SILL_PREFIX}"
sill_log "Sill was not launched and the GNOME extension remains disabled."
sill_log "Enable the shelf extension explicitly after logging out and in:"
sill_log "  gnome-extensions enable sill-shelf@sill.invalid"
if [ "${START_AT_LOGIN}" = 1 ]; then
    sill_log "login startup: enabled"
else
    sill_log "login startup: disabled (enable later with sill-backend autostart enable)"
fi
sill_log "Remove with: ${SCRIPT_DIR}/uninstall.sh --prefix ${SILL_PREFIX}"
