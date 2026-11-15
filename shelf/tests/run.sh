#!/usr/bin/env bash
# Run shelf checks for one route in a fresh, isolated nested shell.
#   tests/run.sh <inshell|window> [suite ...]      suites: layering (default), lifecycle
# Results and screenshots go to shelf/out/. Exits non-zero if any check fails.
set -euo pipefail

ROUTE="${1:?usage: run.sh <inshell|window> [suite ...]}"
shift
SUITES=("$@")
[ ${#SUITES[@]} -eq 0 ] && SUITES=(layering)

TESTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHELF="$(dirname "${TESTS}")"
DEV="${SHELF}/dev"
OUT="${SHELF}/out"
case "${ROUTE}" in
    inshell) EXTENSION="${SHELF}/route-inshell/sill-dev-b-inshell@sill.invalid" ;;
    window)  EXTENSION="${SHELF}/route-window/sill-dev-b-window@sill.invalid" ;;
    *) echo "unknown route: ${ROUTE}" >&2; exit 2 ;;
esac
mkdir -p "${OUT}"

"${DEV}/nested.sh" stop >/dev/null 2>&1 || true
"${DEV}/nested.sh" start "${EXTENSION}" >/dev/null
trap '"${DEV}/nested.sh" stop >/dev/null' EXIT
eval "$("${DEV}/nested.sh" env)"

# Wait until the shell has finished starting and Eval answers.
for _ in $(seq 1 100); do
    if echo 'return !Main.layoutManager._startingUp;' | gjs -m "${DEV}/eval.js" - 2>/dev/null | grep -q true; then
        break
    fi
    sleep 0.2
done
echo 'await ensureDesktop(); return true;' | gjs -m "${DEV}/eval.js" - >/dev/null 2>&1

"${DEV}/start-windows.sh"
export SILL_TESTWIN_LOG="${XDG_RUNTIME_DIR}/testwin.log" GTK_A11Y=none
if [ "${ROUTE}" = window ]; then
    setsid gjs -m "${SHELF}/route-window/client/shelf-window.js" >/dev/null 2>&1 &
    for _ in $(seq 1 50); do
        grep -q '"win":"Shelf","ev":"presented"' "${SILL_TESTWIN_LOG}" && break
        sleep 0.1
    done
    sleep 0.5
fi

status=0
for suite in "${SUITES[@]}"; do
    result="${OUT}/${ROUTE}-${suite}.json"
    echo "== ${ROUTE}: ${suite}"
    {
        echo "const ROUTE = '${ROUTE}';"
        echo "const OUT = '${OUT}';"
        echo "const WAYLAND_NAME = '${WAYLAND_DISPLAY}';"
        echo "const SHELF_CLIENT = '${SHELF}/route-window/client/shelf-window.js';"
        cat "${TESTS}/${suite}.js"
    } | gjs -m "${DEV}/eval.js" - 2>"${OUT}/${ROUTE}-${suite}.err" > "${result}" || {
        echo "  the suite did not finish:"; sed 's/^/    /' "${OUT}/${ROUTE}-${suite}.err"; status=1; continue;
    }
    gjs -m "${TESTS}/report.js" "${result}" || status=1
done
exit "${status}"
