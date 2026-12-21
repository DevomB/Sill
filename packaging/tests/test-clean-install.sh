#!/usr/bin/env bash
# Verify clean per-user installation and removal in a throwaway HOME/XDG tree.
#
# This script never touches the caller's real HOME, the desktop session, or live
# dev services. It uses packaging/install.sh and packaging/uninstall.sh with
# all defaults (PREFIX=$HOME/.local, XDG_DATA_HOME=$HOME/.local/share,
# XDG_CONFIG_HOME=$HOME/.config) inside a temporary directory.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
INSTALL="${REPO_ROOT}/packaging/install.sh"
UNINSTALL="${REPO_ROOT}/packaging/uninstall.sh"

[ -x "${INSTALL}" ] || { echo "missing ${INSTALL}" >&2; exit 1; }
[ -x "${UNINSTALL}" ] || { echo "missing ${UNINSTALL}" >&2; exit 1; }

TEST_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/sill-clean-install.XXXXXX")"
cleanup() {
    if [ "${KEEP_TEST_ROOT:-0}" = 1 ]; then
        echo "test root kept: ${TEST_ROOT}"
    else
        rm -rf "${TEST_ROOT}"
    fi
}
trap cleanup EXIT

PASS_COUNT=0
pass() { PASS_COUNT=$((PASS_COUNT + 1)); printf 'ok %d - %s\n' "${PASS_COUNT}" "$*"; }
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
assert_exists() { [ -e "$1" ] || fail "expected to exist: $1"; pass "exists: ${1#"${TEST_ROOT}/"}"; }
assert_absent() { [ ! -e "$1" ] || fail "expected to be absent: $1"; pass "absent: ${1#"${TEST_ROOT}/"}"; }

# Isolate everything from the caller's desktop session, dev profile and XDG.
# Keep the cargo/rustup locations so --build works offline in the temp HOME.
ORIGINAL_HOME="${HOME}"
export HOME="${TEST_ROOT}/home"
mkdir -p "${HOME}"
if [ -z "${CARGO_HOME:-}" ] && [ -d "${ORIGINAL_HOME}/.cargo" ]; then
    export CARGO_HOME="${ORIGINAL_HOME}/.cargo"
fi
if [ -z "${RUSTUP_HOME:-}" ] && [ -d "${ORIGINAL_HOME}/.rustup" ]; then
    export RUSTUP_HOME="${ORIGINAL_HOME}/.rustup"
fi
export XDG_RUNTIME_DIR="${TEST_ROOT}/runtime"
mkdir -p -m 700 "${XDG_RUNTIME_DIR}"
unset PREFIX XDG_DATA_HOME XDG_CONFIG_HOME SILL_PROFILE SILL_DATA_DIR \
    SILL_PREFIX SILL_BINDIR SILL_LIBDIR SILL_XDG_DATA_HOME SILL_XDG_CONFIG_HOME \
    SILL_START_AT_LOGIN SILL_DRY_RUN SILL_PURGE_DATA SILL_DEV_NOW \
    SILL_BINARY_DIR CARGO_TARGET_DIR DBUS_SESSION_BUS_ADDRESS \
    WAYLAND_DISPLAY DISPLAY GNOME_DESKTOP_SESSION_ID
export XDG_CACHE_HOME="${TEST_ROOT}/cache"
export XDG_STATE_HOME="${TEST_ROOT}/state"
export XDG_DATA_DIRS="${TEST_ROOT}/nonexistent-share"
export XDG_CONFIG_DIRS="${TEST_ROOT}/nonexistent-config"

DATA_DIR="${HOME}/.local/share/sill"
BIN_DIR="${HOME}/.local/bin"
FONTS_ASSET="${HOME}/.local/assets/fonts"
FONTS_USER="${HOME}/.local/share/fonts/sill"
DBUS_DIR="${HOME}/.local/share/dbus-1/services"
AUTOSTART="${HOME}/.config/autostart/invalid.sill.Sill.desktop"
EXT_DIR="${HOME}/.local/share/gnome-shell/extensions/sill-shelf@sill.invalid"
DESKTOP_FILE="${HOME}/.local/share/applications/invalid.sill.Sill.desktop"
ICON_SVG="${HOME}/.local/share/icons/hicolor/scalable/apps/invalid.sill.Sill.svg"
ICON_PNG="${HOME}/.local/share/icons/hicolor/128x128/apps/invalid.sill.Sill.png"

echo "== dry run creates nothing =="
DRY_HOME="${TEST_ROOT}/dryhome"
mkdir -p "${DRY_HOME}"
HOME="${DRY_HOME}" XDG_CONFIG_HOME="${DRY_HOME}/.config" \
    XDG_DATA_HOME="${DRY_HOME}/.local/share" \
    "${INSTALL}" --dry-run --prefix "${DRY_HOME}/.local" >/dev/null
[ -z "$(find "${DRY_HOME}" -mindepth 1 -print -quit)" ] \
    || fail "dry-run created files under ${DRY_HOME}"
pass "install --dry-run left throwaway HOME empty"

echo "== pre-existing user data sentinel =="
mkdir -p -m 700 "${DATA_DIR}"
printf 'precious user data\n' > "${DATA_DIR}/sentinel.txt"
chmod 600 "${DATA_DIR}/sentinel.txt"
DATA_MODE_BEFORE="$(stat -c '%a' "${DATA_DIR}")"
DEV_DATA_DIR="${HOME}/.local/share/sill-dev-a"
mkdir -p -m 700 "${DEV_DATA_DIR}"
printf 'development profile data\n' > "${DEV_DATA_DIR}/sentinel.txt"

echo "== clean install (defaults, --build, with stray SILL_PROFILE=dev-b) =="
BUILD_ARG=(--build)
if [ "${SKIP_BUILD:-0}" = 1 ]; then
    BUILD_ARG=()
fi
SILL_PROFILE=dev-b "${INSTALL}" "${BUILD_ARG[@]}" > "${TEST_ROOT}/install-1.log"
tail -n 12 "${TEST_ROOT}/install-1.log"

assert_exists "${BIN_DIR}/sill"
assert_exists "${BIN_DIR}/sill-shelf"
assert_exists "${BIN_DIR}/sill-service"
assert_exists "${BIN_DIR}/sill-backend"
assert_exists "${HOME}/.local/lib/sill/install.py"
assert_exists "${HOME}/.local/lib/sill/install.json"
assert_exists "${HOME}/.local/lib/sill/service/sill/__main__.py"
assert_exists "${DBUS_DIR}/invalid.sill.Sill.Service.service"
assert_exists "${DBUS_DIR}/invalid.sill.Sill.Shelf.service"
assert_exists "${DBUS_DIR}/invalid.sill.Sill.service"
assert_exists "${DESKTOP_FILE}"
assert_exists "${ICON_SVG}"
assert_exists "${ICON_PNG}"
assert_exists "${EXT_DIR}/metadata.json"
assert_exists "${EXT_DIR}/extension.js"
assert_exists "${EXT_DIR}/schemas/gschemas.compiled"
assert_exists "${FONTS_ASSET}/IBMPlexSans-Regular.ttf"
assert_exists "${FONTS_USER}/IBMPlexSans-Regular.ttf"
assert_exists "${FONTS_ASSET}/IBM-Plex-OFL.txt"
assert_exists "${FONTS_USER}/IBM-Plex-OFL.txt"
assert_absent "${AUTOSTART}"
assert_exists "${DATA_DIR}/sentinel.txt"
[ "$(cat "${DATA_DIR}/sentinel.txt")" = "precious user data" ] || fail "install altered user data"
VERSION_OUTPUT="$("${BIN_DIR}/sill-backend" version)"
[ "${VERSION_OUTPUT}" = "sill 0.2.0 (contract 1)" ] \
    || fail "installed sill-backend version mismatch: ${VERSION_OUTPUT}"
AUTOSTART_STATUS="$("${BIN_DIR}/sill-backend" autostart status)"
case "${AUTOSTART_STATUS}" in
    "autostart: disabled"*) ;;
    *) fail "installed autostart should be disabled by default: ${AUTOSTART_STATUS}" ;;
esac
pass "installed sill-backend reports version 0.2.0 contract 1 and autostart disabled"
[ "$(stat -c '%a' "${DATA_DIR}")" = "${DATA_MODE_BEFORE}" ] || fail "install changed data dir mode"
pass "install preserved user data and data dir mode"

# No user/machine-specific paths or dev profile values in installed text artifacts.
if grep -RIl --binary-files=without-match \
    --exclude='*.ttf' --exclude='gschemas.compiled' \
    --exclude='sill' --exclude='sill-shelf' --exclude='sill-reader' \
    -E '/home/kryptik|sill-dev-a|dev-b|DevB' "${HOME}/.local" >/dev/null; then
    grep -RIn --binary-files=without-match \
        --exclude='*.ttf' --exclude='gschemas.compiled' \
        --exclude='sill' --exclude='sill-shelf' --exclude='sill-reader' \
        -E '/home/kryptik|sill-dev-a|dev-b|DevB' "${HOME}/.local" >&2 || true
    fail "installed text artifacts contain machine-specific or dev profile values"
fi
pass "installed text artifacts contain no machine-specific/dev profile values"

# Also check the compiled binaries for embedded builder source paths.
for binary in sill sill-shelf sill-reader; do
    if [ -x "${BIN_DIR}/${binary}" ]; then
        if strings "${BIN_DIR}/${binary}" | grep -qE '/home/kryptik|sill-dev-a'; then
            strings "${BIN_DIR}/${binary}" | grep -E '/home/kryptik|sill-dev-a' | head -n 5 >&2 || true
            fail "${binary} embeds machine-specific paths"
        fi
    fi
done
pass "installed binaries contain no machine-specific paths"

echo "== uninstall --dry-run changes nothing =="
"${UNINSTALL}" --dry-run > "${TEST_ROOT}/uninstall-dry.log"
assert_exists "${BIN_DIR}/sill"
assert_exists "${DBUS_DIR}/invalid.sill.Sill.Service.service"
assert_exists "${DATA_DIR}/sentinel.txt"

echo "== default uninstall preserves user data =="
"${UNINSTALL}" > "${TEST_ROOT}/uninstall-1.log"
tail -n 8 "${TEST_ROOT}/uninstall-1.log"

assert_absent "${BIN_DIR}/sill"
assert_absent "${BIN_DIR}/sill-shelf"
assert_absent "${BIN_DIR}/sill-service"
assert_absent "${BIN_DIR}/sill-backend"
assert_absent "${HOME}/.local/lib/sill/install.json"
assert_absent "${DBUS_DIR}/invalid.sill.Sill.Service.service"
assert_absent "${DBUS_DIR}/invalid.sill.Sill.Shelf.service"
assert_absent "${DBUS_DIR}/invalid.sill.Sill.service"
assert_absent "${DESKTOP_FILE}"
assert_absent "${ICON_SVG}"
assert_absent "${ICON_PNG}"
assert_absent "${EXT_DIR}"
assert_absent "${FONTS_ASSET}"
assert_absent "${FONTS_USER}"
assert_exists "${DATA_DIR}/sentinel.txt"
[ "$(cat "${DATA_DIR}/sentinel.txt")" = "precious user data" ] || fail "uninstall altered user data"
[ "$(stat -c '%a' "${DATA_DIR}")" = "${DATA_MODE_BEFORE}" ] || fail "uninstall changed data dir mode"
pass "default uninstall preserved user data and data dir mode"

echo "== reinstall with --start-at-login, then uninstall --purge-data =="
"${INSTALL}" --start-at-login > "${TEST_ROOT}/install-2.log"
assert_exists "${AUTOSTART}"
assert_exists "${BIN_DIR}/sill"
assert_exists "${DATA_DIR}/sentinel.txt"
AUTOSTART_STATUS="$("${BIN_DIR}/sill-backend" autostart status)"
case "${AUTOSTART_STATUS}" in
    "autostart: enabled"*) ;;
    *) fail "installed autostart should be enabled after --start-at-login: ${AUTOSTART_STATUS}" ;;
esac
pass "installed sill-backend reports autostart enabled after --start-at-login"
"${UNINSTALL}" --purge-data > "${TEST_ROOT}/uninstall-2.log"
assert_absent "${AUTOSTART}"
assert_absent "${BIN_DIR}/sill"
assert_absent "${DBUS_DIR}/invalid.sill.Sill.Service.service"
assert_absent "${DATA_DIR}"
assert_absent "${HOME}/.local/share/sill-desktop"
assert_exists "${DEV_DATA_DIR}/sentinel.txt"
[ "$(cat "${DEV_DATA_DIR}/sentinel.txt")" = "development profile data" ] \
    || fail "--purge-data altered a development profile directory"
pass "uninstall --purge-data removed installed files, startup file and product data, and left sill-dev-a untouched"

echo "PASS: ${PASS_COUNT} clean-install assertions"
