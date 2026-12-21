#!/usr/bin/env bash
# Write session D-Bus activation files and a matching desktop entry for a
# Sill development profile.
#
# Product installs (packaging/install.sh) write the empty-profile activation
# files for the installed binaries. Development profiles such as dev-b need
# matching .DevB entries when the extension (running with SILL_PROFILE=dev-b)
# or the shelf should start the shelf, application and service on demand. The
# desktop entry lets GNOME's running-applications UI show Sill instead of the
# raw profiled application id, without adding the profile to the app grid.
# This helper only writes/removes those three activation files, the desktop
# entry and the shared Sill icon assets, and refreshes the running session bus;
# it never launches a process or changes GNOME.
#
# Defaults target a debug checkout build:
# app/target/debug/sill, app/target/debug/sill-shelf, ./service
# data: $XDG_DATA_HOME/sill-<profile>, python3 from PATH
#
# Examples:
# packaging/dev-activation.sh --profile dev-b
# packaging/dev-activation.sh --profile dev-b --remove
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
# shellcheck source=common/lib.sh
. "${SCRIPT_DIR}/common/lib.sh"

usage() {
    sed -n '2,21p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

PROFILE="${SILL_PROFILE:-}"
APP_BINARY=""
SHELF_BINARY=""
SERVICE_DIR=""
DATA_DIR=""
PYTHON_BIN=""
WAYLAND_DISPLAY_NAME="${WAYLAND_DISPLAY:-wayland-0}"
REMOVE=0

while [ $# -gt 0 ]; do
    case "$1" in
        --profile) PROFILE="$2"; shift 2 ;;
        --profile=*) PROFILE="${1#*=}"; shift ;;
        --app-binary) APP_BINARY="$2"; shift 2 ;;
        --app-binary=*) APP_BINARY="${1#*=}"; shift ;;
        --shelf-binary) SHELF_BINARY="$2"; shift 2 ;;
        --shelf-binary=*) SHELF_BINARY="${1#*=}"; shift ;;
        --service-dir) SERVICE_DIR="$2"; shift 2 ;;
        --service-dir=*) SERVICE_DIR="${1#*=}"; shift ;;
        --data-dir) DATA_DIR="$2"; shift 2 ;;
        --data-dir=*) DATA_DIR="${1#*=}"; shift ;;
        --python) PYTHON_BIN="$2"; shift 2 ;;
        --python=*) PYTHON_BIN="${1#*=}"; shift ;;
        --wayland-display) WAYLAND_DISPLAY_NAME="$2"; shift 2 ;;
        --wayland-display=*) WAYLAND_DISPLAY_NAME="${1#*=}"; shift ;;
        --remove) REMOVE=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "dev-activation: unknown argument: $1" >&2; usage >&2; exit 2 ;;
    esac
done

[ -n "${PROFILE}" ] || { echo "dev-activation: --profile NAME (or SILL_PROFILE) is required" >&2; exit 2; }
if ! [[ "${PROFILE}" =~ ^[a-z][a-z0-9]{0,15}(-[a-z0-9]{1,15}){0,3}$ ]]; then
    echo "dev-activation: invalid profile name: ${PROFILE}" >&2
    exit 2
fi
case "${PROFILE}" in
    dev-*) ;;
    *) echo "dev-activation: refused: profile must start with dev- (got ${PROFILE})" >&2; exit 2 ;;
esac

DATA_HOME="${SILL_XDG_DATA_HOME:-${XDG_DATA_HOME:-${HOME}/.local/share}}"
SERVICES_DIR="${DATA_HOME}/dbus-1/services"
APPLICATIONS_DIR="${DATA_HOME}/applications"

suffix=""
IFS='-' read -r -a parts <<< "${PROFILE}"
for part in "${parts[@]}"; do
    suffix+="$(printf '%s%s' "$(printf '%s' "${part:0:1}" | tr '[:lower:]' '[:upper:]')" "${part:1}")"
done
suffix=".${suffix}"
APP_NAME="invalid.sill.Sill${suffix}"
SHELF_NAME="invalid.sill.Sill.Shelf${suffix}"
SERVICE_NAME="invalid.sill.Sill.Service${suffix}"
APP_FILE="${SERVICES_DIR}/${APP_NAME}.service"
SHELF_FILE="${SERVICES_DIR}/${SHELF_NAME}.service"
SERVICE_FILE="${SERVICES_DIR}/${SERVICE_NAME}.service"
DESKTOP_FILE="${APPLICATIONS_DIR}/${APP_NAME}.desktop"
ICON_SIZES=(16 22 24 32 48 64 128 256 512)
ICON_THEME_DIR="${DATA_HOME}/icons/hicolor"
ICON_SVG_SRC="${SCRIPT_DIR}/desktop/icons/invalid.sill.Sill.svg"
ICON_SVG_DEST="${ICON_THEME_DIR}/scalable/apps/invalid.sill.Sill.svg"

reload_bus() {
    sill_reload_dbus_activation
}

remove_icons_if_unused() {
    local entry
    for entry in "${APPLICATIONS_DIR}"/invalid.sill.Sill*.desktop; do
        [ -e "${entry}" ] && return 0
    done
    local icon
    if [ -e "${ICON_SVG_DEST}" ]; then
        rm -f -- "${ICON_SVG_DEST}"
        echo "removed ${ICON_SVG_DEST}"
    fi
    for size in "${ICON_SIZES[@]}"; do
        icon="${ICON_THEME_DIR}/${size}x${size}/apps/invalid.sill.Sill.png"
        if [ -e "${icon}" ]; then
            rm -f -- "${icon}"
            echo "removed ${icon}"
        fi
    done
    for dir in \
        "${ICON_THEME_DIR}/scalable/apps" "${ICON_THEME_DIR}/scalable" \
        "${ICON_THEME_DIR}/16x16/apps" "${ICON_THEME_DIR}/16x16" \
        "${ICON_THEME_DIR}/22x22/apps" "${ICON_THEME_DIR}/22x22" \
        "${ICON_THEME_DIR}/24x24/apps" "${ICON_THEME_DIR}/24x24" \
        "${ICON_THEME_DIR}/32x32/apps" "${ICON_THEME_DIR}/32x32" \
        "${ICON_THEME_DIR}/48x48/apps" "${ICON_THEME_DIR}/48x48" \
        "${ICON_THEME_DIR}/64x64/apps" "${ICON_THEME_DIR}/64x64" \
        "${ICON_THEME_DIR}/128x128/apps" "${ICON_THEME_DIR}/128x128" \
        "${ICON_THEME_DIR}/256x256/apps" "${ICON_THEME_DIR}/256x256" \
        "${ICON_THEME_DIR}/512x512/apps" "${ICON_THEME_DIR}/512x512" \
        "${ICON_THEME_DIR}"; do
        rmdir --ignore-fail-on-non-empty -- "${dir}" 2>/dev/null || true
    done
}

if [ "${REMOVE}" = 1 ]; then
    for file in "${APP_FILE}" "${SHELF_FILE}" "${SERVICE_FILE}" "${DESKTOP_FILE}"; do
        if [ -e "${file}" ]; then
            rm -f -- "${file}"
            echo "removed ${file}"
        fi
    done
    remove_icons_if_unused
    reload_bus
    exit 0
fi

APP_BINARY="${APP_BINARY:-${SILL_APP_BIN:-${REPO_ROOT}/app/target/debug/sill}}"
SHELF_BINARY="${SHELF_BINARY:-${SILL_SHELF_BIN:-${REPO_ROOT}/app/target/debug/sill-shelf}}"
SERVICE_DIR="${SERVICE_DIR:-${SILL_SERVICE_DIR:-${REPO_ROOT}/service}}"
DATA_DIR="${DATA_DIR:-${SILL_DATA_DIR:-${DATA_HOME}/sill-${PROFILE}}}"
PYTHON_BIN="${PYTHON_BIN:-${SILL_PYTHON:-$(command -v python3 || true)}}"

for required in "${APP_BINARY}" "${SHELF_BINARY}"; do
    [ -x "${required}" ] || { echo "dev-activation: missing executable ${required}" >&2; exit 2; }
done
[ -d "${SERVICE_DIR}" ] || { echo "dev-activation: missing service directory ${SERVICE_DIR}" >&2; exit 2; }
[ -n "${PYTHON_BIN}" ] && [ -x "${PYTHON_BIN}" ] || { echo "dev-activation: missing python3 interpreter" >&2; exit 2; }
[ -f "${ICON_SVG_SRC}" ] || { echo "dev-activation: missing icon asset ${ICON_SVG_SRC}" >&2; exit 2; }
for size in "${ICON_SIZES[@]}"; do
    icon="${SCRIPT_DIR}/desktop/icons/hicolor/${size}x${size}/apps/invalid.sill.Sill.png"
    [ -f "${icon}" ] || { echo "dev-activation: missing icon asset ${icon}" >&2; exit 2; }
done

# Quote one Exec argument for a D-Bus service file when needed.
exec_arg() {
    local value="$1"
    if [[ "${value}" =~ ^[A-Za-z0-9_./:@%+=,-]+$ ]]; then
        printf '%s' "${value}"
        return
    fi
    value="${value//\\/\\\\}"
    value="${value//\"/\\\"}"
    value="${value//\$/\\\$}"
    printf '"%s"' "${value}"
}

# Quote one Exec argument for a desktop entry. A desktop Exec value is first
# unescaped as a string and then split with the Exec quoting rules, so its
# backslashes must be doubled for the string layer and literal percent signs
# must be written as %% so they are not expanded as field codes.
desktop_exec_arg() {
    local value="$1"
    value="${value//%/%%}"
    if [[ "${value}" =~ ^[A-Za-z0-9_./:@+,=-]+$ ]]; then
        printf '%s' "${value}"
        return
    fi
    value="${value//\\/\\\\}"
    value="${value//\"/\\\"}"
    value="${value//\`/\\\`}"
    value="${value//\$/\\\$}"
    value="\"${value}\""
    printf '%s' "${value//\\/\\\\}"
}

app_exec="/usr/bin/env $(exec_arg "WAYLAND_DISPLAY=${WAYLAND_DISPLAY_NAME}") $(exec_arg "GDK_BACKEND=wayland") $(exec_arg "SILL_PROFILE=${PROFILE}") $(exec_arg "${APP_BINARY}") --gapplication-service"
shelf_exec="/usr/bin/env $(exec_arg "WAYLAND_DISPLAY=${WAYLAND_DISPLAY_NAME}") $(exec_arg "GDK_BACKEND=wayland") $(exec_arg "SILL_PROFILE=${PROFILE}") $(exec_arg "${SHELF_BINARY}")"
service_exec="/usr/bin/env $(exec_arg "SILL_PROFILE=${PROFILE}") $(exec_arg "SILL_DATA_DIR=${DATA_DIR}") $(exec_arg "PYTHONPATH=${SERVICE_DIR}") $(exec_arg "${PYTHON_BIN}") -m sill --dev"
app_launch_exec="/usr/bin/env $(desktop_exec_arg "WAYLAND_DISPLAY=${WAYLAND_DISPLAY_NAME}") $(desktop_exec_arg "GDK_BACKEND=wayland") $(desktop_exec_arg "SILL_PROFILE=${PROFILE}") $(desktop_exec_arg "${APP_BINARY}")"

install -d -m 0755 "${SERVICES_DIR}" "${APPLICATIONS_DIR}"
write_service() {
    local file="$1" name="$2" exec_line="$3"
    local tmp="${file}.tmp.$$"
    printf '[D-BUS Service]\nName=%s\nExec=%s\n' "${name}" "${exec_line}" > "${tmp}"
    chmod 0644 "${tmp}"
    mv -f -- "${tmp}" "${file}"
    echo "wrote ${file}"
}
write_desktop() {
    local file="$1" exec_line="$2" tryexec="$3"
    local tmp="${file}.tmp.$$"
    printf '%s\n' \
        '[Desktop Entry]' \
        'Type=Application' \
        'Name=Sill' \
        'Comment=Personal reading shelf, library and reader' \
        "Exec=${exec_line}" \
        "TryExec=${tryexec}" \
        'Icon=invalid.sill.Sill' \
        'Terminal=false' \
        'StartupNotify=true' \
        "StartupWMClass=${APP_NAME}" \
        'DBusActivatable=false' \
        'NoDisplay=true' \
        'Categories=Office;' \
        'Keywords=reading;articles;news;library;' > "${tmp}"
    chmod 0644 "${tmp}"
    mv -f -- "${tmp}" "${file}"
    echo "wrote ${file}"
}
write_service "${APP_FILE}" "${APP_NAME}" "${app_exec}"
write_service "${SHELF_FILE}" "${SHELF_NAME}" "${shelf_exec}"
write_service "${SERVICE_FILE}" "${SERVICE_NAME}" "${service_exec}"
write_desktop "${DESKTOP_FILE}" "${app_launch_exec}" "${APP_BINARY}"
install -d -m 0755 "${ICON_THEME_DIR}/scalable/apps"
install -m 0644 "${ICON_SVG_SRC}" "${ICON_SVG_DEST}"
for size in "${ICON_SIZES[@]}"; do
    icon_dir="${ICON_THEME_DIR}/${size}x${size}/apps"
    icon_src="${SCRIPT_DIR}/desktop/icons/hicolor/${size}x${size}/apps/invalid.sill.Sill.png"
    install -d -m 0755 "${icon_dir}"
    install -m 0644 "${icon_src}" "${icon_dir}/invalid.sill.Sill.png"
done
reload_bus
