#!/usr/bin/env bash
# Desktop packaging test: install and uninstall under a throwaway HOME/XDG tree.
# Needs release binaries in app/target/release (or SILL_RELEASE_DIR).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
RELEASE_DIR="${SILL_RELEASE_DIR:-${ROOT}/app/target/release}"
for binary in sill sill-shelf; do
    if [ ! -x "${RELEASE_DIR}/${binary}" ]; then
        echo "test-desktop: missing ${RELEASE_DIR}/${binary}; run 'cd app && cargo build --release' first" >&2
        exit 2
    fi
done

TMP="$(mktemp -d "${TMPDIR:-/tmp}/sill-desktop-test.XXXXXX")"
cleanup() { rm -rf -- "${TMP}"; }
trap cleanup EXIT

# Never see the caller's live session or its D-Bus activation state.
export XDG_RUNTIME_DIR="${TMP}/runtime"
mkdir -p "${XDG_RUNTIME_DIR}"
chmod 0700 "${XDG_RUNTIME_DIR}"
unset DBUS_SESSION_BUS_ADDRESS SILL_SKIP_DBUS_RELOAD SILL_PROFILE

export HOME="${TMP}/home"
export XDG_DATA_HOME="${HOME}/.local/share"
export XDG_CONFIG_HOME="${HOME}/.config"
export XDG_CACHE_HOME="${HOME}/.cache"
export GSETTINGS_BACKEND=memory
mkdir -p "${HOME}" "${XDG_DATA_HOME}/sill" "${XDG_CONFIG_HOME}" "${XDG_CACHE_HOME}"
PREFIX="${HOME}/.local"
BINDIR="${PREFIX}/bin"
EXT_DEST="${XDG_DATA_HOME}/gnome-shell/extensions/sill-shelf@sill.invalid"
DESKTOP_FILE="${XDG_DATA_HOME}/applications/invalid.sill.Sill.desktop"
ICON_THEME="${XDG_DATA_HOME}/icons/hicolor"
ICON_SVG="${ICON_THEME}/scalable/apps/invalid.sill.Sill.svg"
ICON_PNG="${ICON_THEME}/128x128/apps/invalid.sill.Sill.png"
DBUS_APP="${XDG_DATA_HOME}/dbus-1/services/invalid.sill.Sill.service"
DBUS_SHELF="${XDG_DATA_HOME}/dbus-1/services/invalid.sill.Sill.Shelf.service"
MANIFEST="${XDG_DATA_HOME}/sill-desktop/install-manifest.txt"
FONT_FILES="IBMPlexSans-Regular.ttf IBMPlexSans-Medium.ttf IBMPlexSans-SemiBold.ttf IBMPlexMono-Regular.ttf IBMPlexMono-Medium.ttf Newsreader-Variable.ttf Newsreader-Italic-Variable.ttf IBM-Plex-OFL.txt Newsreader-OFL.txt"

pass=0
fail=0
ok() { echo "PASS $*"; pass=$((pass + 1)); }
bad() { echo "FAIL $*" >&2; fail=$((fail + 1)); }
check() { if eval "$1"; then ok "$2"; else bad "$2"; fi; }

# Seed user data and unrelated files that must survive install and removal.
printf '{"settings":{"kept":true}}\n' > "${XDG_DATA_HOME}/sill/state.json"
STATE_SHA="$(sha256sum "${XDG_DATA_HOME}/sill/state.json" | awk '{print $1}')"
mkdir -p "${XDG_DATA_HOME}/fonts/other" "${XDG_DATA_HOME}/applications"
printf 'unrelated\n' > "${XDG_DATA_HOME}/fonts/other/keep.ttf"
printf '[Desktop Entry]\nType=Application\nName=Other\nExec=/bin/true\n' > "${XDG_DATA_HOME}/applications/other.desktop"

# Export the coordinator contract for both module calls.
export SILL_REPO_ROOT="${ROOT}"
export SILL_PREFIX="${PREFIX}"
export SILL_BINDIR="${BINDIR}"
export SILL_LIBDIR="${PREFIX}/lib"
export SILL_LIBEXECDIR="${PREFIX}/libexec"
export SILL_XDG_DATA_HOME="${XDG_DATA_HOME}"
export SILL_XDG_CONFIG_HOME="${XDG_CONFIG_HOME}"
export SILL_RELEASE_DIR="${RELEASE_DIR}"
export SILL_START_AT_LOGIN=0
export SILL_PURGE_DATA=0

# Stub busctl so the session-bus refresh path is exercised without touching the
# caller's real session bus.
STUB_BIN="${TMP}/stub-bin"
mkdir -p "${STUB_BIN}"
cat > "${STUB_BIN}/busctl" <<'STUB'
#!/usr/bin/env sh
printf '%s\n' "$*" >> "${SILL_STUB_BUSCTL_LOG:?}"
exit 0
STUB
chmod +x "${STUB_BIN}/busctl"
export SILL_STUB_BUSCTL_LOG="${TMP}/busctl.log"
export PATH="${STUB_BIN}:${PATH}"
export DBUS_SESSION_BUS_ADDRESS="unix:path=${TMP}/session-bus"

# 1. Dry run changes nothing.
SILL_DRY_RUN=1 bash "${ROOT}/packaging/desktop/install.sh" >"${TMP}/dry-run.log"
check '[ ! -e "${BINDIR}/sill" ] && [ ! -e "${DESKTOP_FILE}" ] && [ ! -e "${EXT_DEST}" ]' "install --dry-run makes no changes"
check 'grep -q "dry-run" "${TMP}/dry-run.log"' "install --dry-run prints planned actions"
check '[ ! -e "${SILL_STUB_BUSCTL_LOG}" ]' "install --dry-run does not refresh session D-Bus activation"

# 2. Install using coordinator env contract.
SILL_DRY_RUN=0 bash "${ROOT}/packaging/desktop/install.sh" >"${TMP}/install.log"
check '[ -x "${BINDIR}/sill" ] && [ -x "${BINDIR}/sill-shelf" ]' "release binaries installed executable"
check 'cmp -s "${RELEASE_DIR}/sill" "${BINDIR}/sill" && cmp -s "${RELEASE_DIR}/sill-shelf" "${BINDIR}/sill-shelf"' "installed binaries match release build"
if [ -x "${RELEASE_DIR}/sill-reader" ]; then
    check '[ -x "${BINDIR}/sill-reader" ]' "optional sill-reader installed when built"
fi
check '[ -f "${DESKTOP_FILE}" ]' "desktop entry installed under application id name"
check 'grep -qx "Exec=${BINDIR}/sill" "${DESKTOP_FILE}" && grep -qx "TryExec=${BINDIR}/sill" "${DESKTOP_FILE}"' "desktop Exec/TryExec use absolute PREFIX path"
check 'grep -qx "Icon=invalid.sill.Sill" "${DESKTOP_FILE}"' "desktop entry uses the installed Sill icon name"
check '[ -f "${ICON_SVG}" ] && [ -f "${ICON_PNG}" ]' "scalable and PNG Sill icons installed in the user hicolor theme"
check 'cmp -s "${ROOT}/packaging/desktop/icons/invalid.sill.Sill.svg" "${ICON_SVG}"' "installed icon matches source asset"
if command -v desktop-file-validate >/dev/null 2>&1; then
    check 'desktop-file-validate "${DESKTOP_FILE}"' "desktop-file-validate passes"
fi
check '[ -f "${DBUS_APP}" ] && grep -q "Name=invalid.sill.Sill$" "${DBUS_APP}" && grep -q -- "--gapplication-service" "${DBUS_APP}"' "application D-Bus activation file installed"
check '[ -f "${DBUS_SHELF}" ] && grep -q "Name=invalid.sill.Sill.Shelf$" "${DBUS_SHELF}" && grep -q "Exec=${BINDIR}/sill-shelf" "${DBUS_SHELF}"' "shelf D-Bus activation file installed"
check '[ -f "${EXT_DEST}/extension.js" ] && [ -f "${EXT_DEST}/metadata.json" ] && [ -f "${EXT_DEST}/schemas/org.gnome.shell.extensions.sill-shelf.gschema.xml" ] && [ -f "${EXT_DEST}/schemas/gschemas.compiled" ]' "extension and freshly compiled schema installed"
if command -v gsettings >/dev/null 2>&1; then
    check 'gsettings --schemadir "${EXT_DEST}/schemas" list-keys org.gnome.shell.extensions.sill-shelf | grep -qx focus-shelf' "compiled extension schema is valid and has focus-shelf"
fi
for dest in "${PREFIX}/assets/fonts" "${XDG_DATA_HOME}/fonts/sill"; do
    all_fonts=1
    for font in ${FONT_FILES}; do
        [ -f "${dest}/${font}" ] || all_fonts=0
    done
    if [ "${all_fonts}" = 1 ]; then ok "fonts and OFL licenses installed in ${dest}"; else bad "fonts and OFL licenses installed in ${dest}"; fi
done
check 'cmp -s "${ROOT}/app/assets/fonts/IBM-Plex-OFL.txt" "${PREFIX}/assets/fonts/IBM-Plex-OFL.txt" && cmp -s "${ROOT}/app/assets/fonts/Newsreader-OFL.txt" "${XDG_DATA_HOME}/fonts/sill/Newsreader-OFL.txt"' "OFL license texts match source"
check '[ -f "${MANIFEST}" ]' "install manifest written"
check '[ ! -e "${XDG_CONFIG_HOME}/dconf" ] && [ ! -e "${XDG_CONFIG_HOME}/autostart" ]' "install writes no dconf or autostart settings (extension stays disabled)"
check 'grep -q "refreshed session D-Bus activation" "${TMP}/install.log"' "install refreshes session D-Bus activation"
check 'grep -q -- "--user call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus ReloadConfig" "${SILL_STUB_BUSCTL_LOG}"' "install calls session bus ReloadConfig"

# 3. No machine-specific or development-profile strings in package artifacts.
check '! grep -R -I -n -E "/home/kryptik|dev-[ab]|sill-dev-" "${DESKTOP_FILE}" "${DBUS_APP}" "${DBUS_SHELF}" "${EXT_DEST}"' "installed desktop/extension files contain no /home/kryptik or dev-profile strings"
check '! grep -R -I -n -E "/home/kryptik|dev-[ab]|sill-dev-" "${ROOT}/packaging/desktop" --include="*.in"' "packaging templates contain no machine-specific paths or dev-profile strings"
check 'grep -q "@EXEC@" "${ROOT}/packaging/desktop/sill.desktop.in"' "desktop template keeps an install-time placeholder"

# 4. User data untouched by install.
check '[ "$(sha256sum "${XDG_DATA_HOME}/sill/state.json" | awk "{print \$1}")" = "${STATE_SHA}" ]' "user data under XDG_DATA_HOME/sill preserved by install"

# 5. Uninstall dry-run changes nothing.
SILL_DRY_RUN=1 bash "${ROOT}/packaging/desktop/uninstall.sh" >"${TMP}/uninstall-dry.log"
check '[ -x "${BINDIR}/sill" ] && [ -d "${EXT_DEST}" ]' "uninstall --dry-run makes no changes"
check '[ "$(wc -l < "${SILL_STUB_BUSCTL_LOG}")" -eq 1 ]' "uninstall --dry-run does not refresh session D-Bus activation"

# 6. Uninstall removes installed files only, preserving user data and unrelated files.
SILL_DRY_RUN=0 bash "${ROOT}/packaging/desktop/uninstall.sh" >"${TMP}/uninstall.log"
check '[ ! -e "${BINDIR}/sill" ] && [ ! -e "${BINDIR}/sill-shelf" ] && [ ! -e "${BINDIR}/sill-reader" ]' "uninstall removes installed binaries"
check '[ ! -e "${DESKTOP_FILE}" ] && [ ! -e "${DBUS_APP}" ] && [ ! -e "${DBUS_SHELF}" ]' "uninstall removes desktop entry and D-Bus activation files"
check '[ ! -e "${ICON_SVG}" ] && [ ! -e "${ICON_PNG}" ] && [ ! -e "${ICON_THEME}" ]' "uninstall removes installed icons and empty hicolor directories"
check '[ ! -e "${EXT_DEST}" ]' "uninstall removes the installed extension directory"
check 'for f in ${FONT_FILES}; do [ ! -e "${PREFIX}/assets/fonts/${f}" ] && [ ! -e "${XDG_DATA_HOME}/fonts/sill/${f}" ] || exit 1; done' "uninstall removes installed fonts and license copies"
check '[ ! -e "${PREFIX}/assets/fonts" ] && [ ! -e "${XDG_DATA_HOME}/fonts/sill" ]' "uninstall removes now-empty owned font directories"
check '[ ! -e "${MANIFEST}" ] && [ ! -e "${XDG_DATA_HOME}/sill-desktop" ]' "uninstall removes manifest and its directory"
check '[ -f "${XDG_DATA_HOME}/sill/state.json" ] && [ "$(sha256sum "${XDG_DATA_HOME}/sill/state.json" | awk "{print \$1}")" = "${STATE_SHA}" ]' "uninstall preserves user data under XDG_DATA_HOME/sill"
check '[ -f "${XDG_DATA_HOME}/fonts/other/keep.ttf" ] && [ -f "${XDG_DATA_HOME}/applications/other.desktop" ]' "uninstall preserves unrelated files in shared XDG directories"
check 'grep -q "refreshed session D-Bus activation" "${TMP}/uninstall.log"' "uninstall refreshes session D-Bus activation"
check '[ "$(wc -l < "${SILL_STUB_BUSCTL_LOG}")" -eq 2 ]' "uninstall calls session bus ReloadConfig once"

# 7. Second uninstall is harmless.
SILL_DRY_RUN=0 bash "${ROOT}/packaging/desktop/uninstall.sh" >"${TMP}/uninstall2.log"
check '[ -f "${XDG_DATA_HOME}/sill/state.json" ]' "repeated uninstall is idempotent and keeps user data"
check '[ "$(wc -l < "${SILL_STUB_BUSCTL_LOG}")" -eq 2 ]' "repeated uninstall does not refresh session D-Bus activation"

echo "desktop packaging test: ${pass} passed, ${fail} failed"
[ "${fail}" -eq 0 ]
