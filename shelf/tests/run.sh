#!/usr/bin/env bash
# Run shelf checks for one route in a fresh, isolated nested shell.
# tests/run.sh [sill|inshell|window] [suite ...]
# suites: layering (default), lifecycle, memory, focus, service
# sill (the product app/shelf binary + extension/) is the default route.
# Results and screenshots go to shelf/out/. Exits non-zero if any check fails.
set -euo pipefail

ROUTE="${1:-sill}"
if [ $# -gt 0 ]; then shift; fi
SUITES=("$@")
[ ${#SUITES[@]} -eq 0 ] && SUITES=(layering)

TESTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHELF="$(dirname "${TESTS}")"
ROOT="$(dirname "${SHELF}")"
# One nested session at a time: the runtime directory and systemd unit are shared.
if [ "${SILL_SUITE_CHILD:-0}" != 1 ]; then
    mkdir -p "${ROOT}/.git"
    exec 8>"${ROOT}/.git/sill-worker.lock"
    flock 8
fi
# Suites assume a fresh shell, shelf and client log (lifecycle intentionally
# restarts/kills the shelf), so each requested suite gets its own invocation.
if [ "${#SUITES[@]}" -gt 1 ] && [ "${SILL_SUITE_CHILD:-0}" != 1 ]; then
    status=0
    for suite in "${SUITES[@]}"; do
        SILL_SUITE_CHILD=1 "${BASH_SOURCE[0]}" "${ROUTE}" "${suite}" || status=1
    done
    exit "${status}"
fi
DEV="${SHELF}/dev"
OUT="${SHELF}/out"
case "${ROUTE}" in
    inshell) EXTENSION="${SHELF}/route-inshell/sill-dev-b-inshell@sill.invalid" ;;
    window) EXTENSION="${SHELF}/route-window/sill-dev-b-window@sill.invalid" ;;
    sill) EXTENSION="${ROOT}/extension" ;;
    *) echo "unknown route: ${ROUTE}" >&2; exit 2 ;;
esac
mkdir -p "${OUT}"

"${DEV}/nested.sh" stop >/dev/null 2>&1 || true
STARTED="$(date +%s)"
if [ "${ROUTE}" = sill ]; then
    STAGE="${OUT}/extensions/sill-shelf@sill.invalid"
    rm -rf "${STAGE}"
    mkdir -p "${STAGE}"
    cp -R "${EXTENSION}/." "${STAGE}/"
    EXTENSION="${STAGE}"
    export SILL_SHELF_BIN="${ROOT}/app/target/debug/sill-shelf"
    export SILL_APP_BIN="${ROOT}/app/target/debug/sill"
    if [ ! -x "${SILL_SHELF_BIN}" ]; then
        echo "missing ${SILL_SHELF_BIN}; build app/shelf first" >&2
        exit 2
    fi
    if [ ! -x "${SILL_APP_BIN}" ]; then
        echo "missing ${SILL_APP_BIN}; build app/shell first" >&2
        exit 2
    fi
fi
"${DEV}/nested.sh" start "${EXTENSION}" >/dev/null
trap '"${DEV}/nested.sh" stop >/dev/null 2>&1 || true' EXIT
eval "$("${DEV}/nested.sh" env)"

# Wait until the shell has finished starting and Eval answers.
for _ in $(seq 1 100); do
    if echo 'return !Main.layoutManager._startingUp;' | gjs -m "${DEV}/eval.js" - 2>/dev/null | grep -q true; then
        break
    fi
    sleep 0.2
done
echo 'await ensureDesktop(); return true;' | gjs -m "${DEV}/eval.js" - >/dev/null 2>&1

# Test clients run outside the unit, so their errors go to files the check reads.
export SILL_CLIENT_STDERR="${OUT}/${ROUTE}-clients.stderr"
: > "${SILL_CLIENT_STDERR}"
"${DEV}/start-windows.sh"
export SILL_TESTWIN_LOG="${XDG_RUNTIME_DIR}/testwin.log" GTK_A11Y=none
if [ "${ROUTE}" = sill ]; then
    for _ in $(seq 1 80); do
        grep -q '"ev":"presented"' "${SILL_TESTWIN_LOG}" && break
        sleep 0.1
    done
    sleep 0.7
fi
if [ "${ROUTE}" = window ]; then
    setsid gjs -m "${SHELF}/route-window/client/shelf-window.js" >/dev/null 2>>"${SILL_CLIENT_STDERR}" &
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
        echo "const SERVICE_SPIKE = '$(dirname "${SHELF}")/service/spike/serve_dbus.py';"
        cat "${TESTS}/${suite}.js"
    } | gjs -m "${DEV}/eval.js" - 2>"${OUT}/${ROUTE}-${suite}.err" > "${result}" || {
        echo "  the suite did not finish:"; sed 's/^/    /' "${OUT}/${ROUTE}-${suite}.err"; status=1; continue;
    }
    gjs -m "${TESTS}/report.js" "${result}" || status=1
done

# An exception in a signal handler, a timeout or a promise reaches only the
# journal, so that is where "no JavaScript errors" is asserted, for the shell
# and for every test client it started.
errors="$( { "${DEV}/nested.sh" log --since "@${STARTED}"; cat "${SILL_CLIENT_STDERR}"; } | grep -E 'JS ERROR|Gjs-CRITICAL|Gjs-WARNING|unhandled promise rejection' || true)"
if [ -n "${errors}" ]; then
    echo "  FAIL  no JavaScript error in the nested shell's journal or the test clients' output for this run"
    echo "${errors}" | sed 's/^/        /' | head -20
    status=1
else
    echo "  PASS  no JavaScript error in the nested shell's journal or the test clients' output for this run"
fi
exit "${status}"
