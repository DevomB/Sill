#!/usr/bin/env bash
# Isolated test for packaging/dev-activation.sh: writes and removes the three
# profiled activation files, checks their names/Exec lines and confirms the
# bus reload is requested only when a stubbed session bus is reachable.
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
reloads="$(wc -l < "${SILL_STUB_BUSCTL_LOG}")"
[ "${reloads}" = "2" ] || { echo "expected 2 reloads after remove, got ${reloads}" >&2; exit 1; }

echo "dev activation helper: ok"
