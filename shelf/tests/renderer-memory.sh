#!/usr/bin/env bash
# Memory of the pinned-window shelf process under each GTK renderer, with cold
# and warm shader caches. The process measured is the Rust shelf window from
# app/spike, showing the rows it read from the replay service. The GJS stand-in
# and a bare GJS runtime are measured once for comparison.
#   tests/renderer-memory.sh            writes shelf/out/renderer-memory.tsv
# Figures are kB from /proc/<pid>/smaps_rollup in the headless nested shell,
# read SETTLE seconds after launch and, for a cold start, again at LATE seconds.
# VmHWM is the process's peak resident set. Memory held by the GPU is not counted.
set -euo pipefail

TESTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHELF="$(dirname "${TESTS}")"
DEV="${SHELF}/dev"
OUT="${SHELF}/out"
SETTLE="${SETTLE:-4}"
LATE="${LATE:-45}"
WARM_RUNS="${WARM_RUNS:-5}"
SPIKE="${SHELF}/../app/spike"
RUST_SHELF="${CARGO_TARGET_DIR:-${SPIKE}/target}/release/sill-shelf-spike"
GJS_SHELF="${SHELF}/route-window/client/shelf-window.js"
mkdir -p "${OUT}"
cargo build --release --quiet --manifest-path "${SPIKE}/Cargo.toml"

"${DEV}/nested.sh" stop >/dev/null 2>&1 || true
"${DEV}/nested.sh" start "${SHELF}/route-window/sill-dev-b-window@sill.invalid" >/dev/null
eval "$("${DEV}/nested.sh" env)"
export GTK_A11Y=none
sleep 3
PYTHONDONTWRITEBYTECODE=1 python3 -W ignore "${SHELF}/../service/spike/serve_dbus.py" --replay >/dev/null 2>&1 &
SERVICE=$!
trap 'kill "${SERVICE}" 2>/dev/null; "${DEV}/nested.sh" stop >/dev/null' EXIT
sleep 1

# Empty the nested shell's own cache directory, and nothing else.
clear_cache() {
    case "${XDG_CACHE_HOME:-}" in
        "${XDG_RUNTIME_DIR:?}/xdg/cache") ;;
        *) echo "XDG_CACHE_HOME is not the nested cache directory; not clearing it" >&2; exit 1 ;;
    esac
    [ "$(basename "${XDG_RUNTIME_DIR}")" = "sill-${SILL_PROFILE:-dev-b}" ] || {
        echo "not inside the nested environment; not clearing the cache" >&2; exit 1; }
    rm -rf "${XDG_CACHE_HOME:?}"/*
}

field() { awk -v k="$1:" '$1 == k {print $2}' "/proc/$2/$3"; }

row() {  # row <label> <cache> <pid>
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$1" "$2" \
        "$(field Pss "$3" smaps_rollup)" "$(field Pss_Anon "$3" smaps_rollup)" \
        "$(field Pss_File "$3" smaps_rollup)" "$(field Rss "$3" smaps_rollup)" \
        "$(field VmHWM "$3" status)"
}

sample() {  # sample <label> <cache> <command...>: a cold start is read twice
    local label="$1" cache="$2"
    shift 2
    "$@" >/dev/null 2>&1 &
    local pid=$!
    sleep "${SETTLE}"
    row "${label}" "${cache}, ${SETTLE} s" "${pid}"
    if [ "${cache}" = cold ]; then
        sleep "$((LATE - SETTLE))"
        row "${label}" "${cache}, ${LATE} s" "${pid}"
    fi
    kill "${pid}"
    wait "${pid}" 2>/dev/null || true
}

{
    printf 'case\tcache and time since launch\tpss_kb\tpss_anon_kb\tpss_file_kb\trss_kb\tpeak_rss_kb\n'
    for renderer in vulkan ngl cairo; do
        # Cold: no shader or pipeline cache from an earlier run.
        clear_cache
        sample "Rust shelf window, GSK_RENDERER=${renderer}" cold env GSK_RENDERER="${renderer}" "${RUST_SHELF}"
        for _ in $(seq 1 "${WARM_RUNS}"); do
            sample "Rust shelf window, GSK_RENDERER=${renderer}" warm env GSK_RENDERER="${renderer}" "${RUST_SHELF}"
        done
    done
    clear_cache
    sample 'Rust shelf window, renderer left to GTK' cold "${RUST_SHELF}"
    sample 'Rust shelf window, renderer left to GTK' warm "${RUST_SHELF}"
    # What the GJS runtime adds to the same window, and that runtime by itself.
    # The stand-in draws its rows differently, so its first start here shows what
    # a start costs when the cache holds another window's pipelines and not its own.
    sample 'GJS stand-in window, renderer left to GTK' cold gjs -m "${GJS_SHELF}"
    sample 'GJS stand-in window, renderer left to GTK' warm gjs -m "${GJS_SHELF}"
    sample 'bare GJS main loop, no GTK' warm gjs -c 'new imports.gi.GLib.MainLoop(null, false).run();'
} | tee "${OUT}/renderer-memory.tsv" | column -t -s "$(printf '\t')"
