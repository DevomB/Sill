#!/usr/bin/env bash
# Put the two route spikes where the LIVE GNOME session can load them, for the
# demonstration the phase gate asks for. This is the only script under shelf/
# that touches the live session. It is run only with the user's go-ahead
# (AGENTS.md, Authorization) and never by a test.
#
# install copies files and enables nothing, so logging in again cannot load
# spike code by itself: GNOME Shell 50 reads only metadata.json of an extension
# that is not enabled (extensionSystem.js, loadExtension), and it looks for
# extension directories only when it starts. The user turns a route on after
# logging in, looks, and turns it off.
#
#   live.sh install          copy both route spikes into the user's extension directory, disabled
#   live.sh status           what is installed and what the running shell says about each
#   live.sh shelf            start the pinned-window route's shelf window (placeholder rows)
#   live.sh measure <route>  the running shell's memory with the route off and on, eight times
#   live.sh remove           disable both, stop the shelf window, delete what install copied
#
# After install, log out and in, then:
#   gnome-extensions enable  sill-dev-b-inshell@sill.invalid     # route 1, drawn inside the shell
#   gnome-extensions disable sill-dev-b-inshell@sill.invalid
#   gnome-extensions enable  sill-dev-b-window@sill.invalid      # route 2, then: live.sh shelf
#   gnome-extensions disable sill-dev-b-window@sill.invalid
# Enable one route at a time. They use the same shortcut, Super+Shift+R.
#
# If the desktop misbehaves with a route enabled: press Ctrl+Alt+F3, log in, and
# run   rm -r ~/.local/share/gnome-shell/extensions/sill-dev-b-*   then log in
# again on the graphical screen (Ctrl+Alt+F1 or F2). With the directories gone
# the shell has nothing of Sill's to load.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHELF="$(dirname "${HERE}")"
INSHELL="sill-dev-b-inshell@sill.invalid"
WINDOW="sill-dev-b-window@sill.invalid"
EXTENSIONS="${XDG_DATA_HOME:-${HOME}/.local/share}/gnome-shell/extensions"
MARKER=".copied-by-sill-live-sh"
PIDFILE="${XDG_RUNTIME_DIR:?}/sill-dev-b-live-shelf.pid"

if [ "${SILL_NESTED:-0}" = "1" ]; then
    echo "live.sh is for the live session and was called from inside the nested test environment" >&2
    exit 2
fi

source_of() {
    case "$1" in
        "${INSHELL}") echo "${SHELF}/route-inshell/${INSHELL}" ;;
        "${WINDOW}") echo "${SHELF}/route-window/${WINDOW}" ;;
    esac
}

# The live shell's process, never the headless one the tests start.
live_shell() {
    local pid
    for pid in $(pgrep -u "$(id -u)" -x gnome-shell); do
        tr '\0' ' ' < "/proc/${pid}/cmdline" | grep -q -- '--headless' || { echo "${pid}"; return 0; }
    done
    return 1
}

stop_shelf() {
    [ -f "${PIDFILE}" ] || return 0
    kill "$(cat "${PIDFILE}")" 2>/dev/null || true
    rm -f "${PIDFILE}"
}

case "${1:-}" in
    install)
        mkdir -p "${EXTENSIONS}"
        for id in "${INSHELL}" "${WINDOW}"; do
            target="${EXTENSIONS}/${id}"
            if [ -e "${target}" ] && [ ! -f "${target}/${MARKER}" ]; then
                echo "${target} exists and was not put there by this script; leaving it alone" >&2
                exit 1
            fi
            rm -rf "${target}"
            cp -r "$(source_of "${id}")" "${target}"
            glib-compile-schemas "${target}/schemas"
            git -C "${SHELF}" rev-parse HEAD > "${target}/${MARKER}"
            echo "copied ${id}, disabled"
        done
        echo "Nothing is enabled. Log out and in so the shell finds them, then see the top of this script."
        ;;
    status)
        for id in "${INSHELL}" "${WINDOW}"; do
            target="${EXTENSIONS}/${id}"
            if [ -f "${target}/${MARKER}" ]; then
                echo "${id}: installed from commit $(cat "${target}/${MARKER}")"
            else
                echo "${id}: not installed"
            fi
            gnome-extensions info "${id}" 2>/dev/null | grep -E '^ +(State|Enabled):' || echo "  the running shell does not know it"
        done
        [ -f "${PIDFILE}" ] && kill -0 "$(cat "${PIDFILE}")" 2>/dev/null && echo "shelf window: running, pid $(cat "${PIDFILE}")" || echo "shelf window: not running"
        ;;
    shelf)
        stop_shelf
        # The GJS stand-in. With no service on the bus it draws placeholder rows.
        SILL_PROFILE=dev-b setsid gjs -m "${SHELF}/route-window/client/shelf-window.js" >/dev/null 2>&1 &
        echo $! > "${PIDFILE}"
        echo "shelf window started, pid $(cat "${PIDFILE}"). With ${WINDOW} disabled it is an ordinary window; close it with: $0 remove"
        ;;
    measure)
        case "${2:-}" in
            inshell) id="${INSHELL}" ;;
            window) id="${WINDOW}" ;;
            *) echo "usage: $0 measure <inshell|window>" >&2; exit 2 ;;
        esac
        shell="$(live_shell)" || { echo "no live gnome-shell found" >&2; exit 1; }
        pss() { awk '$1 == "Pss:" {print $2}' "/proc/${shell}/smaps_rollup"; }
        # The live shell cannot be asked to collect garbage first, so single
        # readings are noisier here than in the nested shell. Read the spread.
        printf 'pair\toff_kb\ton_kb\tdifference_kb\n'
        for pair in $(seq 1 8); do
            gnome-extensions disable "${id}"; sleep 4; off="$(pss)"
            gnome-extensions enable "${id}"; sleep 4; on="$(pss)"
            printf '%s\t%s\t%s\t%s\n' "${pair}" "${off}" "${on}" "$((on - off))"
        done
        gnome-extensions disable "${id}"
        ;;
    remove)
        stop_shelf
        for id in "${INSHELL}" "${WINDOW}"; do
            target="${EXTENSIONS}/${id}"
            gnome-extensions disable "${id}" 2>/dev/null || true
            if [ -f "${target}/${MARKER}" ]; then
                rm -rf "${target}"
                echo "removed ${id}"
            elif [ -e "${target}" ]; then
                echo "${target} was not put there by this script; leaving it alone" >&2
            fi
        done
        echo "The shell forgets the code itself at the next logout."
        ;;
    *)
        sed -n '2,29p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
        exit 2
        ;;
esac
