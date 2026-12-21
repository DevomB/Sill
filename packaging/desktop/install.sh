#!/usr/bin/env bash
# Install Sill's desktop pieces: Rust binaries, GNOME Shell extension,
# fonts and OFL licenses, application entry, and D-Bus activation files.
#
# Interface (see packaging/desktop/README.md):
#   PREFIX (default $HOME/.local), XDG_DATA_HOME (default $HOME/.local/share)
#   SILL_PREFIX, SILL_BINDIR, SILL_XDG_DATA_HOME, SILL_REPO_ROOT,
#   SILL_RELEASE_DIR (or SILL_BINARY_DIR), SILL_DRY_RUN=0|1
# Flags: --prefix DIR --bin-dir DIR --xdg-data-home DIR --release-dir DIR
#        --repo-root DIR --dry-run --no-fontconfig --help
#
# This script copies files only. It never launches Sill, never calls
# gsettings/gnome-extensions and never enables the extension. It never
# touches user data under $XDG_DATA_HOME/sill.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEFAULT_REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
# shellcheck source=../common/lib.sh
. "${SCRIPT_DIR}/../common/lib.sh"

usage() {
    sed -n '2,14p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

SILL_PREFIX="${SILL_PREFIX:-${PREFIX:-${HOME}/.local}}"
BINDIR="${SILL_BINDIR:-}"
XDG_DATA_HOME="${SILL_XDG_DATA_HOME:-${XDG_DATA_HOME:-}}"
REPO_ROOT="${SILL_REPO_ROOT:-}"
RELEASE_DIR="${SILL_RELEASE_DIR:-${SILL_BINARY_DIR:-}}"
DRY_RUN="${SILL_DRY_RUN:-0}"
NO_FONTCONFIG=0

while [ $# -gt 0 ]; do
    case "$1" in
        --prefix) SILL_PREFIX="$2"; shift 2 ;;
        --prefix=*) SILL_PREFIX="${1#*=}"; shift ;;
        --bin-dir) BINDIR="$2"; shift 2 ;;
        --bin-dir=*) BINDIR="${1#*=}"; shift ;;
        --xdg-data-home) XDG_DATA_HOME="$2"; shift 2 ;;
        --xdg-data-home=*) XDG_DATA_HOME="${1#*=}"; shift ;;
        --release-dir) RELEASE_DIR="$2"; shift 2 ;;
        --release-dir=*) RELEASE_DIR="${1#*=}"; shift ;;
        --repo-root) REPO_ROOT="$2"; shift 2 ;;
        --repo-root=*) REPO_ROOT="${1#*=}"; shift ;;
        --dry-run) DRY_RUN=1; shift ;;
        --no-fontconfig) NO_FONTCONFIG=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "install.sh: unknown argument: $1" >&2; usage >&2; exit 2 ;;
    esac
done

: "${BINDIR:=$SILL_PREFIX/bin}"
: "${XDG_DATA_HOME:=$HOME/.local/share}"
: "${REPO_ROOT:=$DEFAULT_REPO_ROOT}"
: "${RELEASE_DIR:=$REPO_ROOT/app/target/release}"

for path in "$SILL_PREFIX" "$BINDIR" "$XDG_DATA_HOME" "$REPO_ROOT" "$RELEASE_DIR"; do
    case "$path" in
        /*) ;;
        *) echo "install.sh: paths must be absolute: $path" >&2; exit 2 ;;
    esac
done

case "$DRY_RUN" in
    0|1) ;;
    *) echo "install.sh: SILL_DRY_RUN must be 0 or 1" >&2; exit 2 ;;
esac

FONT_FILES=(
    IBMPlexSans-Regular.ttf
    IBMPlexSans-Medium.ttf
    IBMPlexSans-SemiBold.ttf
    IBMPlexMono-Regular.ttf
    IBMPlexMono-Medium.ttf
    Newsreader-Variable.ttf
    Newsreader-Italic-Variable.ttf
)
LICENSE_FILES=(IBM-Plex-OFL.txt Newsreader-OFL.txt)
FONT_DIRS=("${SILL_PREFIX}/assets/fonts" "${XDG_DATA_HOME}/fonts/sill")
EXT_DEST="${XDG_DATA_HOME}/gnome-shell/extensions/sill-shelf@sill.invalid"
DESKTOP_DEST="${XDG_DATA_HOME}/applications/invalid.sill.Sill.desktop"
DBUS_APP_DEST="${XDG_DATA_HOME}/dbus-1/services/invalid.sill.Sill.service"
DBUS_SHELF_DEST="${XDG_DATA_HOME}/dbus-1/services/invalid.sill.Sill.Shelf.service"
ICON_SIZES=(16 22 24 32 48 64 128 256 512)
ICON_THEME_DIR="${XDG_DATA_HOME}/icons/hicolor"
ICON_SVG_SRC="${SCRIPT_DIR}/icons/invalid.sill.Sill.svg"
ICON_SVG_DEST="${ICON_THEME_DIR}/scalable/apps/invalid.sill.Sill.svg"
MANIFEST_DIR="${XDG_DATA_HOME}/sill-desktop"
MANIFEST="${MANIFEST_DIR}/install-manifest.txt"

# Quote one Exec argument for desktop-entry / D-Bus activation files.
exec_quote() {
    local value="$1"
    if [[ "$value" =~ ^[A-Za-z0-9_./:+-]+$ ]]; then
        printf '%s' "$value"
    else
        value="${value//\\/\\\\}"
        value="${value//\"/\\\"}"
        value="${value//\`/\\\`}"
        value="${value//\$/\\\$}"
        value="${value//%/%%}"
        printf '"%s"' "$value"
    fi
}

render_template() {
    local template="$1" exec_value="$2" tryexec_value="$3" destination="$4"
    local content
    content="$(<"${template}")"
    content="${content//@EXEC@/${exec_value}}"
    content="${content//@TRYEXEC@/${tryexec_value}}"
    printf '%s\n' "${content}" > "${destination}"
}

if [ "$DRY_RUN" = 1 ]; then
    echo "[dry-run] install desktop packaging (no files changed)"
    echo "[dry-run] binaries: ${RELEASE_DIR}/sill ${RELEASE_DIR}/sill-shelf [${RELEASE_DIR}/sill-reader] -> ${BINDIR}/"
    echo "[dry-run] fonts + OFL licenses: ${REPO_ROOT}/app/assets/fonts -> ${FONT_DIRS[*]}"
    echo "[dry-run] application entry: ${DESKTOP_DEST} (Exec=${BINDIR}/sill)"
    echo "[dry-run] application icon: ${ICON_THEME_DIR}/{scalable,<size>}/apps/invalid.sill.Sill.{svg,png}"
    echo "[dry-run] extension: ${REPO_ROOT}/extension -> ${EXT_DEST} (schemas compiled from XML)"
    echo "[dry-run] D-Bus activation: ${DBUS_APP_DEST}, ${DBUS_SHELF_DEST}"
    echo "[dry-run] manifest: ${MANIFEST}"
    echo "[dry-run] user data under ${XDG_DATA_HOME}/sill untouched; extension stays disabled"
    exit 0
fi

fail() {
    echo "install.sh: $*" >&2
    exit 2
}

for required in sill sill-shelf; do
    if [ ! -x "${RELEASE_DIR}/${required}" ]; then
        fail "missing executable ${RELEASE_DIR}/${required}; build the Rust workspace in release mode first (cd app && cargo build --release)"
    fi
done
for template in sill.desktop.in invalid.sill.Sill.service.in invalid.sill.Sill.Shelf.service.in; do
    [ -f "${SCRIPT_DIR}/${template}" ] || fail "missing template ${SCRIPT_DIR}/${template}"
done
[ -f "${ICON_SVG_SRC}" ] || fail "missing icon asset ${ICON_SVG_SRC}"
for size in "${ICON_SIZES[@]}"; do
    icon="${SCRIPT_DIR}/icons/hicolor/${size}x${size}/apps/invalid.sill.Sill.png"
    [ -f "${icon}" ] || fail "missing icon asset ${icon}"
done
[ -f "${REPO_ROOT}/extension/extension.js" ] || fail "missing ${REPO_ROOT}/extension/extension.js"
[ -f "${REPO_ROOT}/extension/metadata.json" ] || fail "missing ${REPO_ROOT}/extension/metadata.json"
[ -f "${REPO_ROOT}/extension/schemas/org.gnome.shell.extensions.sill-shelf.gschema.xml" ] \
    || fail "missing extension schema XML under ${REPO_ROOT}/extension/schemas"
for font in "${FONT_FILES[@]}" "${LICENSE_FILES[@]}"; do
    [ -f "${REPO_ROOT}/app/assets/fonts/${font}" ] || fail "missing font asset ${REPO_ROOT}/app/assets/fonts/${font}"
done
command -v glib-compile-schemas >/dev/null 2>&1 \
    || fail "glib-compile-schemas is required to compile the extension schema"

# Refuse to replace an extension directory this installer did not create.
if [ -e "${EXT_DEST}" ] && [ ! -f "${EXT_DEST}/.installed-by-sill-desktop" ]; then
    fail "${EXT_DEST} exists and was not installed by packaging/desktop/install.sh; leaving it alone"
fi

MANIFEST_FILES=()
track() {
    MANIFEST_FILES+=("$1")
}

STAGE=""
cleanup() {
    if [ -n "${STAGE}" ] && [ -d "${STAGE}" ]; then
        rm -rf -- "${STAGE}"
    fi
}
trap cleanup EXIT

# 1. Rust binaries.
install -d -m 0755 "${BINDIR}"
for binary in sill sill-shelf; do
    install -m 0755 "${RELEASE_DIR}/${binary}" "${BINDIR}/${binary}"
    track "${BINDIR}/${binary}"
done
if [ -x "${RELEASE_DIR}/sill-reader" ]; then
    install -m 0755 "${RELEASE_DIR}/sill-reader" "${BINDIR}/sill-reader"
    track "${BINDIR}/sill-reader"
else
    echo "note: ${RELEASE_DIR}/sill-reader not built; skipping the optional standalone reader" >&2
fi

# 2. Fonts and their OFL license texts. Reader loads $PREFIX/assets/fonts by
# walking ancestors of its executable; shelf uses family names through
# fontconfig, so keep a user cache directory current too.
for dest in "${FONT_DIRS[@]}"; do
    install -d -m 0755 "${dest}"
    for font in "${FONT_FILES[@]}" "${LICENSE_FILES[@]}"; do
        install -m 0644 "${REPO_ROOT}/app/assets/fonts/${font}" "${dest}/${font}"
        track "${dest}/${font}"
    done
done
if [ "$NO_FONTCONFIG" = 0 ] && command -v fc-cache >/dev/null 2>&1; then
    fc-cache -f "${XDG_DATA_HOME}/fonts/sill" >/dev/null 2>&1 \
        || echo "warning: fc-cache failed for ${XDG_DATA_HOME}/fonts/sill; the reader still loads fonts from ${SILL_PREFIX}/assets/fonts" >&2
fi

# 3. Application entry and D-Bus activation files.
APP_EXEC="$(exec_quote "${BINDIR}/sill")"
SHELF_EXEC="$(exec_quote "${BINDIR}/sill-shelf")"
install -d -m 0755 "${XDG_DATA_HOME}/applications" "$(dirname "${DBUS_APP_DEST}")"
render_template "${SCRIPT_DIR}/sill.desktop.in" "${APP_EXEC}" "${BINDIR}/sill" "${DESKTOP_DEST}"
chmod 0644 "${DESKTOP_DEST}"
track "${DESKTOP_DEST}"
render_template "${SCRIPT_DIR}/invalid.sill.Sill.service.in" "${APP_EXEC}" "" "${DBUS_APP_DEST}"
chmod 0644 "${DBUS_APP_DEST}"
track "${DBUS_APP_DEST}"
render_template "${SCRIPT_DIR}/invalid.sill.Sill.Shelf.service.in" "${SHELF_EXEC}" "" "${DBUS_SHELF_DEST}"
chmod 0644 "${DBUS_SHELF_DEST}"
track "${DBUS_SHELF_DEST}"

# Application icon in the user's hicolor theme. The scalable SVG keeps GNOME's
# running-applications and dash views crisp at every shell scale; PNGs are
# included for desktop environments that do not rasterize SVG icons.
install -d -m 0755 "${ICON_THEME_DIR}/scalable/apps"
install -m 0644 "${ICON_SVG_SRC}" "${ICON_SVG_DEST}"
track "${ICON_SVG_DEST}"
for size in "${ICON_SIZES[@]}"; do
    icon_dir="${ICON_THEME_DIR}/${size}x${size}/apps"
    icon_src="${SCRIPT_DIR}/icons/hicolor/${size}x${size}/apps/invalid.sill.Sill.png"
    icon_dest="${icon_dir}/invalid.sill.Sill.png"
    install -d -m 0755 "${icon_dir}"
    install -m 0644 "${icon_src}" "${icon_dest}"
    track "${icon_dest}"
done

# 4. GNOME Shell extension, staged in the same parent directory and moved in
# whole. Its schema is compiled from the XML source, never taken from a
# possibly stale compiled file in the checkout.
EXT_PARENT="$(dirname "${EXT_DEST}")"
install -d -m 0755 "${EXT_PARENT}"
STAGE="${EXT_PARENT}/.sill-shelf.incoming.$$"
rm -rf -- "${STAGE}"
mkdir -p "${STAGE}/schemas"
cp -p "${REPO_ROOT}/extension/extension.js" "${STAGE}/extension.js"
cp -p "${REPO_ROOT}/extension/metadata.json" "${STAGE}/metadata.json"
cp -p "${REPO_ROOT}/extension/schemas/org.gnome.shell.extensions.sill-shelf.gschema.xml" \
    "${STAGE}/schemas/org.gnome.shell.extensions.sill-shelf.gschema.xml"
glib-compile-schemas --strict --targetdir "${STAGE}/schemas" "${REPO_ROOT}/extension/schemas"
printf 'installed by packaging/desktop/install.sh\n' > "${STAGE}/.installed-by-sill-desktop"
chmod 0644 "${STAGE}/extension.js" "${STAGE}/metadata.json" \
    "${STAGE}/schemas/org.gnome.shell.extensions.sill-shelf.gschema.xml" \
    "${STAGE}/schemas/gschemas.compiled" "${STAGE}/.installed-by-sill-desktop"
if [ -e "${EXT_DEST}" ]; then
    rm -rf -- "${EXT_DEST}"
fi
mv "${STAGE}" "${EXT_DEST}"
STAGE=""
track "${EXT_DEST}/.installed-by-sill-desktop"
track "${EXT_DEST}/extension.js"
track "${EXT_DEST}/metadata.json"
track "${EXT_DEST}/schemas/org.gnome.shell.extensions.sill-shelf.gschema.xml"
track "${EXT_DEST}/schemas/gschemas.compiled"

# 5. Manifest so uninstall removes exactly what was installed here.
install -d -m 0755 "${MANIFEST_DIR}"
printf '%s\n' "${MANIFEST_FILES[@]}" | sort > "${MANIFEST}.tmp"
mv "${MANIFEST}.tmp" "${MANIFEST}"

# New activation files must be visible to an already-running session bus;
# otherwise clicks fail with ServiceUnknown until logout/login.
sill_reload_dbus_activation

echo "installed Sill desktop files:"
echo "  binaries: ${BINDIR}/{sill,sill-shelf[,sill-reader]}"
echo " application entry: ${DESKTOP_DEST}"
echo " application icon: ${ICON_SVG_DEST}"
echo "  extension (disabled): ${EXT_DEST}"
echo "  fonts and OFL licenses: ${FONT_DIRS[*]}"
echo "  D-Bus activation: ${DBUS_APP_DEST}, ${DBUS_SHELF_DEST}"
echo "  user data preserved: ${XDG_DATA_HOME}/sill"
echo "Nothing was launched and no GNOME settings were changed."
