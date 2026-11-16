#!/usr/bin/env bash
# Put a route spike where the LIVE GNOME session can load it, for the
# demonstration the phase gate asks for. This is the only script under shelf/
# that touches the live session. It is run only with the user's go-ahead
# (AGENTS.md, Authorization) and never by a test.
#
# install copies committed files and enables nothing, so logging in again
# cannot load spike code by itself: GNOME Shell 50 reads only metadata.json of
# an extension that is not enabled (extensionSystem.js, loadExtension), and it
# looks for extension directories only when it starts. install refuses to copy
# while either spike is still listed as enabled in the shell's settings. The
# user turns a route on after logging in, looks, and turns it off.
#
#   live.sh install [window] [inshell]
#                            copy the named route spikes into the user's extension directory,
#                            disabled. With no name: window, the pinned-window route, whose
#                            extension only places a window. inshell puts the whole shelf in
#                            the shell and is needed only to compare the two routes.
#   live.sh status           what is installed, what is listed as enabled, what the running shell says
#   live.sh shelf            start the pinned-window route's shelf window (placeholder rows)
#   live.sh measure <route>  the running shell's memory with the route off and on, eight times
#   live.sh remove           disable both, stop the shelf window, delete what install copied,
#                            and take both ids out of the shell's enabled and disabled lists
#
# After install, log out and in. SAVE YOUR WORK before enabling a route: on
# Wayland a GNOME Shell crash ends the session and every open application.
#   gnome-extensions enable  sill-dev-b-window@sill.invalid      # then: live.sh shelf
#   gnome-extensions disable sill-dev-b-window@sill.invalid
# and, only if inshell was installed, one route at a time (both use Super+Shift+R):
#   gnome-extensions enable  sill-dev-b-inshell@sill.invalid
#   gnome-extensions disable sill-dev-b-inshell@sill.invalid
#
# If the desktop freezes or misbehaves with a route enabled: press Ctrl+Alt+F3,
# log in, and run
#   rm -r ~/.local/share/gnome-shell/extensions/sill-dev-b-*
#   loginctl terminate-user "$USER"
# The first line leaves the shell nothing of Sill's to load. The second ends
# the session, which is the only way to stop code a hung shell has already
# loaded; unsaved work in open applications is lost. Then log in again on the
# graphical screen and run   live.sh remove   to clear the two ids from the
# shell's lists, which the deleted folders can no longer do for themselves.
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

# Is the id in the shell's list of enabled extensions? The list is a setting,
# so an id can be in it with no folder behind it.
listed() {
    gsettings get org.gnome.shell enabled-extensions | grep -qF "'$1'"
}

# Take both ids out of the shell's enabled and disabled lists, and nothing else.
# `gnome-extensions disable` cannot do it for an extension the running shell
# does not know, which is the state after the folders were deleted by hand.
forget() {
    gjs -c '
        const {Gio} = imports.gi;
        const settings = new Gio.Settings({schema_id: "org.gnome.shell"});
        for (const key of ["enabled-extensions", "disabled-extensions"]) {
            const now = settings.get_strv(key);
            const kept = now.filter(id => !ARGV.includes(id));
            if (kept.length !== now.length)
                settings.set_strv(key, kept);
        }
        Gio.Settings.sync();' "${INSHELL}" "${WINDOW}"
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
        shift
        ids=()
        for route in "${@:-window}"; do
            case "${route}" in
                window) ids+=("${WINDOW}") ;;
                inshell) ids+=("${INSHELL}") ;;
                *) echo "usage: $0 install [window] [inshell]" >&2; exit 2 ;;
            esac
        done
        # Only committed code goes to the live session, so the marker names what was copied.
        if [ -n "$(git -C "${SHELF}" status --porcelain -- route-inshell route-window)" ]; then
            echo "shelf/route-inshell or shelf/route-window has uncommitted changes. Commit them first; nothing was copied." >&2
            exit 1
        fi
        for id in "${INSHELL}" "${WINDOW}"; do
            if listed "${id}"; then
                echo "${id} is listed as enabled in the shell's settings, so the next login would load it." >&2
                echo "Nothing was copied. Run '$0 remove' first, which clears it, then install again." >&2
                exit 1
            fi
        done
        for id in "${ids[@]}"; do
            if [ -e "${EXTENSIONS}/${id}" ] && [ ! -f "${EXTENSIONS}/${id}/${MARKER}" ]; then
                echo "${EXTENSIONS}/${id} exists and was not put there by this script; leaving it alone" >&2
                exit 1
            fi
        done
        # Each folder is built beside the extension directory and moved in whole,
        # so a step that fails leaves nothing half-made where the shell looks.
        staging="$(dirname "${EXTENSIONS}")/.sill-live-incoming"
        rm -rf "${staging}"
        mkdir -p "${EXTENSIONS}" "${staging}"
        trap 'rm -rf "${staging}"' EXIT
        for id in "${ids[@]}"; do
            cp -r "$(source_of "${id}")" "${staging}/${id}"
            git -C "${SHELF}" rev-parse HEAD > "${staging}/${id}/${MARKER}"
            glib-compile-schemas "${staging}/${id}/schemas"
            rm -rf "${EXTENSIONS:?}/${id}"
            mv "${staging}/${id}" "${EXTENSIONS}/${id}"
            echo "copied ${id}; it is not in the shell's list of enabled extensions"
        done
        echo "Nothing is enabled. Log out and in so the shell finds it, then see the top of this script."
        ;;
    status)
        for id in "${INSHELL}" "${WINDOW}"; do
            target="${EXTENSIONS}/${id}"
            if [ -f "${target}/${MARKER}" ]; then
                echo "${id}: installed from commit $(cat "${target}/${MARKER}")"
            else
                echo "${id}: not installed"
            fi
            listed "${id}" && echo "  listed as enabled in the shell's settings" || echo "  not listed as enabled"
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
        pss() { awk '$1 == "Pss:" {print $2}' "/proc/${1:-${shell}}/smaps_rollup"; }
        # Interrupted or failed, the route is never left on.
        trap 'gnome-extensions disable "${id}" 2>/dev/null || true' EXIT
        echo "# GNOME Shell's own PSS (pid ${shell}) with ${id} off and on."
        if [ "${id}" = "${WINDOW}" ]; then
            echo "# The shelf window is another process and is not in these figures; the extension only places it."
            if [ -f "${PIDFILE}" ] && kill -0 "$(cat "${PIDFILE}")" 2>/dev/null; then
                echo "# The shelf window's process, the GJS stand-in: $(pss "$(cat "${PIDFILE}")") kB PSS."
            fi
        fi
        # The live shell cannot be asked to collect garbage first, so single
        # readings are noisier here than in the nested shell. Read the spread.
        printf 'pair\toff_kb\ton_kb\tdifference_kb\n'
        for pair in $(seq 1 8); do
            gnome-extensions disable "${id}"; sleep 4; off="$(pss)"
            gnome-extensions enable "${id}"; sleep 4; on="$(pss)"
            printf '%s\t%s\t%s\t%s\n' "${pair}" "${off}" "${on}" "$((on - off))"
        done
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
        forget
        for id in "${INSHELL}" "${WINDOW}"; do
            listed "${id}" && { echo "${id} is still listed as enabled; clear it before installing again" >&2; exit 1; }
        done
        echo "Neither id is in the shell's lists. The shell forgets the code itself at the next logout."
        ;;
    *)
        sed -n '2,41p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
        exit 2
        ;;
esac
