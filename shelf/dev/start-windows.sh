#!/usr/bin/env bash
# Open the two standard test windows in the nested shell and wait for them.
# "Aside" sits clear of the shelf; "Cover" is moved over it by the tests.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
eval "$("${HERE}/nested.sh" env)"
export SILL_TESTWIN_LOG="${XDG_RUNTIME_DIR}/testwin.log"
# nested.sh clears the log before the shell starts; do not truncate here or the
# product shelf's startup events (service-unavailable/presented/layout) vanish.
export GTK_A11Y="${GTK_A11Y:-none}"
setsid gjs -m "${HERE}/testwin.js" invalid.sill.devb.TestA Aside 700 500 '#335577' >/dev/null 2>>"${SILL_CLIENT_STDERR:-/dev/null}" &
sleep 1
setsid gjs -m "${HERE}/testwin.js" invalid.sill.devb.TestB Cover 600 400 '#774433' >/dev/null 2>>"${SILL_CLIENT_STDERR:-/dev/null}" &
for _ in $(seq 1 50); do
    [ "$(grep -c '"presented"' "${SILL_TESTWIN_LOG}")" -ge 2 ] && exit 0
    sleep 0.1
done
echo "test windows did not appear" >&2
exit 1
