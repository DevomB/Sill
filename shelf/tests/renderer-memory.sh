#!/usr/bin/env bash
# Memory of the pinned-window shelf process under each GTK renderer, with cold
# and warm shader caches, plus a bare GJS runtime as the baseline the stand-in
# carries and a Rust binary would not.
#   tests/renderer-memory.sh            writes shelf/out/renderer-memory.tsv
# Figures are kB from /proc/<pid>/smaps_rollup, read SETTLE seconds after launch
# in the headless nested shell. VmHWM is the process's peak resident set.
set -euo pipefail

TESTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHELF="$(dirname "${TESTS}")"
DEV="${SHELF}/dev"
OUT="${SHELF}/out"
SETTLE="${SETTLE:-4}"
WARM_RUNS="${WARM_RUNS:-5}"
mkdir -p "${OUT}"

"${DEV}/nested.sh" stop >/dev/null 2>&1 || true
"${DEV}/nested.sh" start "${SHELF}/route-window/sill-dev-b-window@sill.invalid" >/dev/null
trap '"${DEV}/nested.sh" stop >/dev/null' EXIT
eval "$("${DEV}/nested.sh" env)"
export GTK_A11Y=none
sleep 3

field() { awk -v k="$1:" '$1 == k {print $2}' "/proc/$2/$3"; }

sample() {  # sample <label> <cache> <command...>
    local label="$1" cache="$2"
    shift 2
    "$@" >/dev/null 2>&1 &
    local pid=$!
    sleep "${SETTLE}"
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "${label}" "${cache}" \
        "$(field Pss "${pid}" smaps_rollup)" "$(field Pss_Anon "${pid}" smaps_rollup)" \
        "$(field Pss_File "${pid}" smaps_rollup)" "$(field Rss "${pid}" smaps_rollup)" \
        "$(field VmHWM "${pid}" status)"
    kill "${pid}"
    wait "${pid}" 2>/dev/null || true
}

{
    printf 'case\tcache\tpss_kb\tpss_anon_kb\tpss_file_kb\trss_kb\tpeak_rss_kb\n'
    for _ in 1 2 3; do
        sample 'bare GJS main loop, no GTK' - gjs -c 'new imports.gi.GLib.MainLoop(null, false).run();'
    done
    for renderer in vulkan ngl cairo; do
        # Cold: no shader or pipeline cache from an earlier run.
        rm -rf "${XDG_CACHE_HOME:?}"/*
        sample "shelf window, GSK_RENDERER=${renderer}" cold \
            env GSK_RENDERER="${renderer}" gjs -m "${SHELF}/route-window/client/shelf-window.js"
        for _ in $(seq 1 "${WARM_RUNS}"); do
            sample "shelf window, GSK_RENDERER=${renderer}" warm \
                env GSK_RENDERER="${renderer}" gjs -m "${SHELF}/route-window/client/shelf-window.js"
        done
    done
    rm -rf "${XDG_CACHE_HOME:?}"/*
    sample 'shelf window, renderer left to GTK' cold gjs -m "${SHELF}/route-window/client/shelf-window.js"
    sample 'shelf window, renderer left to GTK' warm gjs -m "${SHELF}/route-window/client/shelf-window.js"
} | tee "${OUT}/renderer-memory.tsv" | column -t -s "$(printf '\t')"
