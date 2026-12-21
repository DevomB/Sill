#!/usr/bin/env bash
# Isolated test for packaging/dev-activation.sh: writes and removes the three
# profiled activation files and matching desktop entry, checks their names,
# fields/Exec quoting and confirms the bus reload is requested only when a
# stubbed session bus is reachable.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
HELPER="${ROOT}/packaging/dev-activation.sh"
TMP="$(mktemp -d)"
trap 'rm -rf "${TMP}"' EXIT

export HOME="${TMP}/home"
export XDG_DATA_HOME="${TMP}/data"
export XDG_RUNTIME_DIR="${TMP}/runtime"
export DBUS_SESSION_BUS_ADDRESS="unix:path=${TMP}/session-bus"
export SILL_STUB_BUSCTL_LOG="${TMP}/busctl.log"
mkdir -p "${HOME}" "${XDG_RUNTIME_DIR}" "${TMP}/bin" "${TMP}/service"
chmod 700 "${XDG_RUNTIME_DIR}"

cat > "${TMP}/bin/busctl" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >> "${SILL_STUB_BUSCTL_LOG}"
exit 0
EOF
chmod +x "${TMP}/bin/busctl"

for binary in sill sill-shelf; do
    printf '#!/bin/sh\nexit 0\n' > "${TMP}/service/${binary}"
    chmod +x "${TMP}/service/${binary}"
done

PATH="${TMP}/bin:${PATH}" "${HELPER}" --profile dev-b \
    --app-binary "${TMP}/service/sill" \
    --shelf-binary "${TMP}/service/sill-shelf" \
    --service-dir "${TMP}/service" \
    --data-dir "${TMP}/data/sill-dev-a" \
    --python /usr/bin/python3 \
    --wayland-display wayland-test

services="${XDG_DATA_HOME}/dbus-1/services"
applications="${XDG_DATA_HOME}/applications"
for name in invalid.sill.Sill.DevB invalid.sill.Sill.Shelf.DevB invalid.sill.Sill.Service.DevB; do
    [ -f "${services}/${name}.service" ] || { echo "missing ${name}.service" >&2; exit 1; }
done
grep -q '^Name=invalid.sill.Sill.DevB$' "${services}/invalid.sill.Sill.DevB.service"
grep -q -- '--gapplication-service' "${services}/invalid.sill.Sill.DevB.service"
grep -q 'WAYLAND_DISPLAY=wayland-test' "${services}/invalid.sill.Sill.DevB.service"
grep -q 'SILL_PROFILE=dev-b' "${services}/invalid.sill.Sill.DevB.service"
grep -q '^Name=invalid.sill.Sill.Shelf.DevB$' "${services}/invalid.sill.Sill.Shelf.DevB.service"
grep -q 'SILL_PROFILE=dev-b' "${services}/invalid.sill.Sill.Shelf.DevB.service"
grep -q '^Name=invalid.sill.Sill.Service.DevB$' "${services}/invalid.sill.Sill.Service.DevB.service"
grep -q 'SILL_DATA_DIR=.*/sill-dev-a' "${services}/invalid.sill.Sill.Service.DevB.service"
grep -q 'PYTHONPATH=.*/service' "${services}/invalid.sill.Sill.Service.DevB.service"
grep -q -- '-m sill --dev' "${services}/invalid.sill.Sill.Service.DevB.service"

desktop="${applications}/invalid.sill.Sill.DevB.desktop"
[ -f "${desktop}" ] || { echo "missing invalid.sill.Sill.DevB.desktop" >&2; exit 1; }
[ "$(stat -c '%a' "${desktop}")" = "644" ] || { echo "desktop entry mode is not 644" >&2; exit 1; }
grep -Fxq '[Desktop Entry]' "${desktop}"
grep -Fxq 'Type=Application' "${desktop}"
grep -Fxq 'Name=Sill' "${desktop}"
grep -Fxq 'Comment=Personal reading shelf, library and reader' "${desktop}"
grep -Fxq "Exec=/usr/bin/env WAYLAND_DISPLAY=wayland-test GDK_BACKEND=wayland SILL_PROFILE=dev-b ${TMP}/service/sill" "${desktop}"
grep -Fxq "TryExec=${TMP}/service/sill" "${desktop}"
grep -Fxq 'Icon=invalid.sill.Sill' "${desktop}"
grep -Fxq 'Terminal=false' "${desktop}"
grep -Fxq 'StartupNotify=true' "${desktop}"
grep -Fxq 'StartupWMClass=invalid.sill.Sill.DevB' "${desktop}"
grep -Fxq 'DBusActivatable=false' "${desktop}"
grep -Fxq 'NoDisplay=true' "${desktop}"
grep -Fxq 'Categories=Office;' "${desktop}"
grep -Fxq 'Keywords=reading;articles;news;library;' "${desktop}"
if grep -q -- '--gapplication-service' "${desktop}"; then
    echo "desktop entry launches the service mode instead of the app" >&2
    exit 1
fi
if command -v desktop-file-validate >/dev/null 2>&1; then
    desktop-file-validate "${desktop}" || { echo "invalid desktop entry: ${desktop}" >&2; exit 1; }
fi
icon_svg="${XDG_DATA_HOME}/icons/hicolor/scalable/apps/invalid.sill.Sill.svg"
icon_png="${XDG_DATA_HOME}/icons/hicolor/128x128/apps/invalid.sill.Sill.png"
[ -f "${icon_svg}" ] || { echo "missing scalable icon ${icon_svg}" >&2; exit 1; }
[ -f "${icon_png}" ] || { echo "missing PNG icon ${icon_png}" >&2; exit 1; }

grep -q 'ReloadConfig' "${SILL_STUB_BUSCTL_LOG}"
reloads="$(wc -l < "${SILL_STUB_BUSCTL_LOG}")"
[ "${reloads}" = "1" ] || { echo "expected 1 reload after install, got ${reloads}" >&2; exit 1; }

# The helper is dev-only and rejects malformed or non-dev profile names.
if PATH="${TMP}/bin:${PATH}" "${HELPER}" --profile prod >/dev/null 2>&1; then
    echo "invalid profile was accepted" >&2
    exit 1
fi
if PATH="${TMP}/bin:${PATH}" "${HELPER}" --profile '../dev-b' >/dev/null 2>&1; then
    echo "path-like profile was accepted" >&2
    exit 1
fi

PATH="${TMP}/bin:${PATH}" "${HELPER}" --profile dev-b --remove
for name in invalid.sill.Sill.DevB invalid.sill.Sill.Shelf.DevB invalid.sill.Sill.Service.DevB; do
    [ ! -e "${services}/${name}.service" ] || { echo "not removed: ${name}.service" >&2; exit 1; }
done
[ ! -e "${desktop}" ] || { echo "not removed: invalid.sill.Sill.DevB.desktop" >&2; exit 1; }
[ ! -e "${icon_svg}" ] || { echo "not removed: ${icon_svg}" >&2; exit 1; }
[ ! -e "${icon_png}" ] || { echo "not removed: ${icon_png}" >&2; exit 1; }
reloads="$(wc -l < "${SILL_STUB_BUSCTL_LOG}")"
[ "${reloads}" = "2" ] || { echo "expected 2 reloads after remove, got ${reloads}" >&2; exit 1; }
# Removing again without any files present still succeeds and reloads.
PATH="${TMP}/bin:${PATH}" "${HELPER}" --profile dev-b --remove
reloads="$(wc -l < "${SILL_STUB_BUSCTL_LOG}")"
[ "${reloads}" = "3" ] || { echo "expected 3 reloads after absent remove, got ${reloads}" >&2; exit 1; }

# Paths and profile environment with spaces/percent signs must be quoted
# correctly in the desktop Exec line.
space_dir="${TMP}/space dir"
mkdir -p "${space_dir}"
for binary in sill sill-shelf; do
    printf '#!/bin/sh\nexit 0\n' > "${space_dir}/${binary}"
    chmod +x "${space_dir}/${binary}"
done
PATH="${TMP}/bin:${PATH}" "${HELPER}" --profile dev-quote \
    --app-binary "${space_dir}/sill" \
    --shelf-binary "${space_dir}/sill-shelf" \
    --service-dir "${TMP}/service" \
    --data-dir "${TMP}/data/sill-dev-quote" \
    --python /usr/bin/python3 \
    --wayland-display 'way%land test'
for name in invalid.sill.Sill.DevQuote invalid.sill.Sill.Shelf.DevQuote invalid.sill.Sill.Service.DevQuote; do
    [ -f "${services}/${name}.service" ] || { echo "missing ${name}.service" >&2; exit 1; }
done
quote_desktop="${applications}/invalid.sill.Sill.DevQuote.desktop"
[ -f "${quote_desktop}" ] || { echo "missing invalid.sill.Sill.DevQuote.desktop" >&2; exit 1; }
grep -Fxq "Exec=/usr/bin/env \"WAYLAND_DISPLAY=way%%land test\" GDK_BACKEND=wayland SILL_PROFILE=dev-quote \"${space_dir}/sill\"" "${quote_desktop}" \
    || { echo "unexpected quoted desktop Exec" >&2; exit 1; }
grep -Fxq "TryExec=${space_dir}/sill" "${quote_desktop}"
grep -Fxq 'StartupWMClass=invalid.sill.Sill.DevQuote' "${quote_desktop}"
if command -v desktop-file-validate >/dev/null 2>&1; then
    desktop-file-validate "${quote_desktop}" || { echo "invalid desktop entry: ${quote_desktop}" >&2; exit 1; }
fi
PATH="${TMP}/bin:${PATH}" "${HELPER}" --profile dev-quote --remove
for name in invalid.sill.Sill.DevQuote invalid.sill.Sill.Shelf.DevQuote invalid.sill.Sill.Service.DevQuote; do
    [ ! -e "${services}/${name}.service" ] || { echo "not removed: ${name}.service" >&2; exit 1; }
done
[ ! -e "${quote_desktop}" ] || { echo "not removed: invalid.sill.Sill.DevQuote.desktop" >&2; exit 1; }
stray="$(find "${services}" "${applications}" "${XDG_DATA_HOME}/icons" -type f -print -quit 2>/dev/null || true)"
[ -z "${stray}" ] || { echo "stray file left behind: ${stray}" >&2; exit 1; }
[ ! -e "${XDG_DATA_HOME}/icons/hicolor" ] || { echo "icon directory left behind" >&2; exit 1; }
reloads="$(wc -l < "${SILL_STUB_BUSCTL_LOG}")"
[ "${reloads}" = "5" ] || { echo "expected 5 reloads after cleanup, got ${reloads}" >&2; exit 1; }

echo "dev activation helper: ok"
