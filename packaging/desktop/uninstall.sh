#!/usr/bin/env bash
# Remove exactly the files installed by packaging/desktop/install.sh.
# Never touches user data under $XDG_DATA_HOME/sill (SILL_PURGE_DATA is
# handled by the top-level uninstall script) and never changes GNOME settings.
#
# Interface (see packaging/desktop/README.md):
#   PREFIX (default $HOME/.local), XDG_DATA_HOME (default $HOME/.local/share)
#   SILL_PREFIX, SILL_BINDIR, SILL_XDG_DATA_HOME, SILL_DRY_RUN=0|1
# Flags: --prefix DIR --bin-dir DIR --xdg-data-home DIR --dry-run --help
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../common/lib.sh
. "${SCRIPT_DIR}/../common/lib.sh"

usage() {
    sed -n '2,10p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

SILL_PREFIX="${SILL_PREFIX:-${PREFIX:-${HOME}/.local}}"
BINDIR="${SILL_BINDIR:-}"
XDG_DATA_HOME="${SILL_XDG_DATA_HOME:-${XDG_DATA_HOME:-}}"
DRY_RUN="${SILL_DRY_RUN:-0}"

while [ $# -gt 0 ]; do
    case "$1" in
        --prefix) SILL_PREFIX="$2"; shift 2 ;;
        --prefix=*) SILL_PREFIX="${1#*=}"; shift ;;
        --bin-dir) BINDIR="$2"; shift 2 ;;
        --bin-dir=*) BINDIR="${1#*=}"; shift ;;
        --xdg-data-home) XDG_DATA_HOME="$2"; shift 2 ;;
        --xdg-data-home=*) XDG_DATA_HOME="${1#*=}"; shift ;;
        --dry-run) DRY_RUN=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "uninstall.sh: unknown argument: $1" >&2; usage >&2; exit 2 ;;
    esac
done

: "${BINDIR:=$SILL_PREFIX/bin}"
: "${XDG_DATA_HOME:=$HOME/.local/share}"

for path in "$SILL_PREFIX" "$BINDIR" "$XDG_DATA_HOME"; do
    case "$path" in
        /*) ;;
        *) echo "uninstall.sh: paths must be absolute: $path" >&2; exit 2 ;;
    esac
done
case "$DRY_RUN" in
    0|1) ;;
    *) echo "uninstall.sh: SILL_DRY_RUN must be 0 or 1" >&2; exit 2 ;;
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
ICON_SVG_DEST="${ICON_THEME_DIR}/scalable/apps/invalid.sill.Sill.svg"
MANIFEST_DIR="${XDG_DATA_HOME}/sill-desktop"
MANIFEST="${MANIFEST_DIR}/install-manifest.txt"

run() {
    if [ "$DRY_RUN" = 1 ]; then
        printf '[dry-run]'
        printf ' %q' "$@"
        printf '\n'
    else
        "$@"
    fi
}

# Allow deletion only inside the directories this installer owns.
allowed_path() {
    local p="$1"
    case "$p" in
        *"/../"*|*"/.."|*"/./"*|*"/.") return 1 ;;
    esac
    case "$p" in
        "${BINDIR}/sill"|"${BINDIR}/sill-shelf"|"${BINDIR}/sill-reader") return 0 ;;
    "${DESKTOP_DEST}"|"${DBUS_APP_DEST}"|"${DBUS_SHELF_DEST}") return 0 ;;
    "${ICON_SVG_DEST}"|"${ICON_THEME_DIR}/"*/apps/invalid.sill.Sill.png) return 0 ;;
    "${SILL_PREFIX}/assets/fonts/"*) return 0 ;;
        "${XDG_DATA_HOME}/fonts/sill/"*) return 0 ;;
        "${EXT_DEST}/"*) return 0 ;;
        *) return 1 ;;
    esac
}

FILES=()
if [ -f "${MANIFEST}" ]; then
    while IFS= read -r line || [ -n "${line}" ]; do
        [ -n "${line}" ] || continue
        FILES+=("${line}")
    done < "${MANIFEST}"
elif [ -e "${EXT_DEST}/.installed-by-sill-desktop" ] || [ -e "${BINDIR}/sill" ] || [ -e "${DESKTOP_DEST}" ]; then
    echo "note: ${MANIFEST} is missing; removing the known desktop install paths" >&2
    FILES+=(
        "${BINDIR}/sill" "${BINDIR}/sill-shelf" "${BINDIR}/sill-reader"
        "${DESKTOP_DEST}" "${DBUS_APP_DEST}" "${DBUS_SHELF_DEST}"
        "${ICON_SVG_DEST}"
        "${EXT_DEST}/.installed-by-sill-desktop"
        "${EXT_DEST}/extension.js" "${EXT_DEST}/metadata.json"
        "${EXT_DEST}/schemas/org.gnome.shell.extensions.sill-shelf.gschema.xml"
        "${EXT_DEST}/schemas/gschemas.compiled"
    )
    for dest in "${FONT_DIRS[@]}"; do
        for font in "${FONT_FILES[@]}" "${LICENSE_FILES[@]}"; do
            FILES+=("${dest}/${font}")
        done
    done
    for size in "${ICON_SIZES[@]}"; do
        FILES+=("${ICON_THEME_DIR}/${size}x${size}/apps/invalid.sill.Sill.png")
    done
fi

if [ "${#FILES[@]}" -eq 0 ]; then
    echo "nothing to remove for prefix ${SILL_PREFIX}"
    exit 0
fi

# Validate every path before removing anything.
for p in "${FILES[@]}"; do
    if ! allowed_path "${p}"; then
        echo "uninstall.sh: refusing manifest path outside installed locations: ${p}" >&2
        exit 1
    fi
done

removed=0
for p in "${FILES[@]}"; do
    if [ -e "${p}" ] || [ -L "${p}" ]; then
        run rm -f -- "${p}"
        removed=$((removed + 1))
    fi
done
if [ -f "${MANIFEST}" ]; then
    run rm -f -- "${MANIFEST}"
fi

# Remove only directories that are now empty; parent XDG dirs stay.
ICON_DIRS=()
for size in "${ICON_SIZES[@]}"; do
    ICON_DIRS+=("${ICON_THEME_DIR}/${size}x${size}/apps" "${ICON_THEME_DIR}/${size}x${size}")
done
ICON_DIRS+=("${ICON_THEME_DIR}/scalable/apps" "${ICON_THEME_DIR}/scalable" "${ICON_THEME_DIR}")
for dir in \
    "${EXT_DEST}/schemas" \
    "${EXT_DEST}" \
    "${ICON_DIRS[@]}" \
    "${SILL_PREFIX}/assets/fonts" \
    "${SILL_PREFIX}/assets" \
    "${XDG_DATA_HOME}/fonts/sill" \
    "${MANIFEST_DIR}"; do
    if [ -d "${dir}" ]; then
        if [ "$DRY_RUN" = 1 ]; then
            printf '[dry-run] rmdir-if-empty %q\n' "${dir}"
        else
            rmdir --ignore-fail-on-non-empty -- "${dir}" 2>/dev/null || true
        fi
    fi
done

if [ "$DRY_RUN" = 1 ]; then
    echo "[dry-run] would remove ${removed} installed file(s); user data untouched"
else
    sill_reload_dbus_activation
    echo "removed ${removed} installed desktop file(s); user data under ${XDG_DATA_HOME}/sill preserved"
fi
