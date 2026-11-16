#!/usr/bin/env bash
# Run the Rust application spike in the isolated nested shell and record what it
# does: the reader with margin notes (wide, a note highlighted, narrow with a
# popover, Notes off, excerpt only, expired), what assistive technology is told,
# a read against a stalled service, and what each window costs in memory.
#   checks/run.sh        writes app/spike/out/ and exits non-zero if a check fails
# Nothing here touches the live session; see shelf/dev/nested.sh.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SPIKE="$(dirname "${HERE}")"
ROOT="$(cd "${SPIKE}/../.." && pwd)"
DEV="${ROOT}/shelf/dev"
OUT="${SPIKE}/out"
APP=invalid.sill.Sill.DevB
mkdir -p "${OUT}"
rm -f "${OUT}"/*

cargo build --release --quiet --manifest-path "${SPIKE}/Cargo.toml"
export SILL_APP_BIN="${CARGO_TARGET_DIR:-${SPIKE}/target}/release/sill-app-spike" SILL_NESTED_A11Y=1

"${DEV}/nested.sh" stop >/dev/null 2>&1 || true
STARTED="$(date +%s)"
"${DEV}/nested.sh" start >/dev/null
trap '"${DEV}/nested.sh" stop >/dev/null' EXIT
eval "$("${DEV}/nested.sh" env)"
export SILL_TESTWIN_LOG="${XDG_RUNTIME_DIR}/testwin.log"
touch "${SILL_TESTWIN_LOG}"

status=0
check() {  # check <name> <command...>
    local name="$1"
    shift
    if "$@" >/dev/null 2>&1; then echo "  PASS  ${name}"; else echo "  FAIL  ${name}"; status=1; fi
}
shell() { gjs -m "${DEV}/eval.js" -; }                      # a snippet for the nested shell, from stdin
seen() { grep -c -- "$1" "${SILL_TESTWIN_LOG}" || true; }  # how many log lines match
wait_for() {  # wait_for <pattern> [count] [seconds]
    local n="${2:-1}" tries=$(( ${3:-10} * 10 ))
    for _ in $(seq 1 "${tries}"); do [ "$(seen "$1")" -ge "${n}" ] && return 0; sleep 0.1; done
    return 1
}
action() { gapplication action "${APP}" "$@"; }
stops=0
tab_to_term() {  # tab_to_term <pattern>: Tab until assistive technology is told a term has focus, then Enter
    for stops in $(seq 1 12); do
        echo 'await key(Clutter.KEY_Tab); return true;' | shell >/dev/null
        case "$(gjs -m "${HERE}/a11y.js" sill-app-spike focused 2>/dev/null)" in sill-term:*) break ;; esac
    done
    echo 'await key(Clutter.KEY_Return); return true;' | shell >/dev/null
    wait_for "$1" 1 3
}
ms() { date +%s%3N; }
memory() {  # memory <state>: one row of PSS and peak RSS for the application process
    local pid
    pid="$(pgrep -n -x sill-app-spike)"
    sleep 2
    printf '%s\t%s\t%s\t%s\n' "$1" \
        "$(awk '$1 == "Pss:" {print $2}' "/proc/${pid}/smaps_rollup")" \
        "$(awk '$1 == "Pss_Anon:" {print $2}' "/proc/${pid}/smaps_rollup")" \
        "$(awk '$1 == "VmHWM:" {print $2}' "/proc/${pid}/status")" >> "${OUT}/memory.tsv"
}

for _ in $(seq 1 100); do
    echo 'return !Main.layoutManager._startingUp;' | shell 2>/dev/null | grep -q true && break
    sleep 0.2
done
echo 'await ensureDesktop(); await sleep(1500); Main.messageTray.getSources().forEach(s => s.destroy()); return true;' | shell >/dev/null

PYTHONDONTWRITEBYTECODE=1 python3 -W ignore "${ROOT}/service/spike/serve_dbus.py" --replay >/dev/null 2>&1 &
SERVICE=$!
sleep 1
printf 'state\tpss_kb\tpss_anon_kb\tpeak_rss_kb\n' > "${OUT}/memory.tsv"

echo "== reader"
# The article with every block type and AI text. The application is started by
# this call. The nested environment's cache directory is new, so this first
# process also compiles the renderer's shaders; it is measured, then replaced.
action open-article "('s_fixture0001', 'a_fixture0000')"
check 'the reader opens the article it was asked for' wait_for '"ev":"rendered","margin_notes":2,"narrow":false,"notes":true'
memory 'reader open, first run with an empty renderer cache'
pkill -x sill-app-spike
sleep 1.5
action open-article "('s_fixture0001', 'a_fixture0000')"
check 'a second process opens it again' wait_for '"ev":"rendered","margin_notes":2,"narrow":false,"notes":true' 2
echo "
const w = await waitFor(() => findWindow('Sill reader'), 'the reader window');
w.move_resize_frame(true, 40, 40, 1240, 1100);
await sleep(800);
await screenshot('${OUT}/reader-01-wide.png');
return describeWindow(w);" | shell > "${OUT}/reader-window.json"
memory 'reader open, article with every block type'

check 'the accessibility tree can be read' sh -c "gjs -m '${HERE}/a11y.js' sill-app-spike > '${OUT}/reader-a11y.json' 2> '${OUT}/reader-a11y.err'"

# A term is reached the way a keyboard or screen-reader user reaches it: Tab
# moves through the text blocks and the links inside them, Enter activates.
# GTK gives a link inside a label no accessible action, so this is the only path.
echo "findWindow('Sill reader').activate(global.get_current_time()); await sleep(300); return true;" | shell >/dev/null
check 'Tab and Enter reach a term and highlight its note' tab_to_term '"ev":"term","key":"basis-point","narrow":false'
echo "  NOTE  the first term was reached after ${stops} Tab stops"
echo "await sleep(400); await screenshot('${OUT}/reader-02-note-highlighted.png'); return true;" | shell >/dev/null

# Below 900 px the margin folds away and a term opens a popover.
echo "
const w = findWindow('Sill reader');
w.move_resize_frame(true, 40, 40, 760, 1100);
await sleep(800);
return describeWindow(w).rect;" | shell >/dev/null
check 'below 900 px the reader folds the margin away' wait_for '"ev":"layout","narrow":true'
check 'and Enter on a term then opens its note in a popover' tab_to_term '"ev":"term","key":"basis-point","narrow":true'
# Escape closes the popover. With no popover open it would close the reader, as the design's key map says.
echo "await sleep(600); await screenshot('${OUT}/reader-03-narrow-popover.png');
if ($(seen '"ev":"term","key":"basis-point","narrow":true') > 0) await key(Clutter.KEY_Escape);
return true;" | shell >/dev/null

# Notes off: N. The article is then the source's text only.
echo "
const w = findWindow('Sill reader');
w.move_resize_frame(true, 40, 40, 1240, 1100);
await sleep(600);
await key(Clutter.KEY_n);
await sleep(600);
await screenshot('${OUT}/reader-04-notes-off.png');
return true;" | shell >/dev/null
check 'N turns Notes off and the article is drawn without notes' wait_for '"ev":"rendered","margin_notes":0,"narrow":false,"notes":false'
echo "await key(Clutter.KEY_n); return true;" | shell >/dev/null

# An excerpt-only article with no AI text, then one that has expired.
action open-article "('s_fixture0001', 'a_fixture0002')"
check 'an excerpt-only article with no AI text is drawn without notes' wait_for '"article":"a_fixture0002","blocks":1'
echo "await sleep(600); await screenshot('${OUT}/reader-05-excerpt-no-ai.png'); return true;" | shell >/dev/null
action open-article "('s_fixture0001', 'a_fixture0004')"
check 'an expired article is reported, not drawn' wait_for '"article":"a_fixture0004","code":"not_found"'
echo "await sleep(400); await screenshot('${OUT}/reader-06-expired.png'); return true;" | shell >/dev/null

echo "== library and settings"
action open-library true
check 'open-library true opens the library on search' wait_for '"ev":"presented","search":true'
memory 'reader and library open'
action open-settings "'updates'"
check "open-settings 'updates' opens settings on that tab" wait_for '"ev":"presented","tab":"updates"'
memory 'reader, library and settings open'
echo "await sleep(300); await screenshot('${OUT}/windows-07-all-open.png'); return true;" | shell >/dev/null

echo "== a service that stops answering"
kill -STOP "${SERVICE}"
before="$(seen '"ev":"presented","selection":"s_fixture0001","win":"Reader"')"
t0="$(ms)"
action open-article "('s_fixture0001', 'a_fixture0000')"
wait_for '"ev":"presented","selection":"s_fixture0001","win":"Reader"' "$((before + 1))" 5 && presented_ms=$(( $(ms) - t0 )) || presented_ms=-1
# While that read is still waiting, the application must keep answering.
before="$(seen '"ev":"presented","tab":"general","win":"Settings"')"
t1="$(ms)"
action open-settings "'general'"
wait_for '"ev":"presented","tab":"general","win":"Settings"' "$((before + 1))" 5 && settings_ms=$(( $(ms) - t1 )) || settings_ms=-1
check 'the reader window is presented without waiting for the service' test "${presented_ms}" -ge 0 -a "${presented_ms}" -lt 1000
check 'and the application opens another window while the read is still waiting' test "${settings_ms}" -ge 0 -a "${settings_ms}" -lt 1000
check 'the stalled read gives up and says so' wait_for '"article":"a_fixture0000","code":"transport"' 1 8
kill -CONT "${SERVICE}"
printf '{"reader_presented_ms": %s, "settings_presented_ms": %s}\n' "${presented_ms}" "${settings_ms}" > "${OUT}/stalled-service.json"
echo "  NOTE  presented after ${presented_ms} ms; a second window opened in ${settings_ms} ms during the stalled read"

kill "${SERVICE}" 2>/dev/null || true
cp "${SILL_TESTWIN_LOG}" "${OUT}/events.jsonl"
column -t -s "$(printf '\t')" "${OUT}/memory.tsv" | sed 's/^/  /'

# Anything GTK or the application complained about goes to the unit's journal.
"${DEV}/nested.sh" log --since "@${STARTED}" | grep -E 'sill-app-spike|Gtk-|Adwaita-|GLib-' | grep -E 'CRITICAL|WARNING|panicked' > "${OUT}/app-warnings.txt" || true
if [ -s "${OUT}/app-warnings.txt" ]; then
    echo "  FAIL  the application logged no warning or critical"
    sed 's/^/        /' "${OUT}/app-warnings.txt" | cut -c1-240 | sort | uniq -c | head -12
    status=1
else
    echo "  PASS  the application logged no warning or critical"
fi
exit "${status}"
