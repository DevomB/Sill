#!/usr/bin/env bash
# Start, stop or inspect an isolated headless GNOME Shell for testing shelf code.
#
# Nothing here touches the live session. The nested shell runs as its own
# transient systemd user unit with:
#   - a private session bus that can activate only the services listed in
#     ALLOWED_SERVICES, so no keyring, online-accounts or portal daemon starts;
#   - a private, empty stand-in for the system bus, so it cannot reach logind,
#     GDM, NetworkManager or UPower (no session registration, no sleep inhibitor);
#   - its own runtime, config, data and cache directories under
#     $XDG_RUNTIME_DIR/sill-<profile>;
#   - the keyfile GSettings backend, so the user's dconf is never read or written.
# SILL_NESTED_REAL_SYSTEM_BUS=1 lets it see the real system bus if a test needs it.
#
#   nested.sh start [extension-dir ...]   link the given extensions, enable them, start the shell
#   nested.sh stop                        stop the unit and remove the runtime directory
#   nested.sh status                      unit state, pids and memory
#   nested.sh env                         print the environment a client needs (eval it)
#   nested.sh log                         print the nested shell's journal
set -euo pipefail

PROFILE="${SILL_PROFILE:-dev-b}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Called again from inside the client environment, XDG_RUNTIME_DIR is already
# the nested directory.
if [ "${SILL_NESTED:-0}" = "1" ]; then
    RT="${XDG_RUNTIME_DIR:?}"
else
    RT="${XDG_RUNTIME_DIR:?}/sill-${PROFILE}"
fi
OUTER_RT="$(dirname "${RT}")"

# systemd's user manager lives in the real runtime directory, whichever
# environment this script was called from.
userctl() {
    env XDG_RUNTIME_DIR="${OUTER_RT}" DBUS_SESSION_BUS_ADDRESS="unix:path=${OUTER_RT}/bus" "$@"
}
UNIT="sill-${PROFILE}-nested"
DISPLAY_NAME="sill-${PROFILE}"
MONITOR="${SILL_NESTED_MONITOR:-1920x1200}"
DRIVER="${HERE}/sill-${PROFILE}-driver@sill.invalid"
# Session services the nested bus may activate from the system's own service
# files: none. The accessibility bus cannot be started that way here (SELinux
# refuses the transition when a private bus execs its launcher), so with
# SILL_NESTED_A11Y=1 the unit starts the launcher itself, before the shell.
ALLOWED_SERVICES=()

bus_config() {  # bus_config <listen-address> [service-dir]
    cat <<XML
<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <listen>${1}</listen>
  <auth>EXTERNAL</auth>
  ${2:+<servicedir>${2}</servicedir>}
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/>
    <allow own="*"/>
  </policy>
</busconfig>
XML
}

client_env() {
    cat <<ENV
export XDG_RUNTIME_DIR='${RT}'
export WAYLAND_DISPLAY='${DISPLAY_NAME}'
export DBUS_SESSION_BUS_ADDRESS='$(cat "${RT}/bus-address" 2>/dev/null || true)'
export XDG_CONFIG_HOME='${RT}/xdg/config'
export XDG_DATA_HOME='${RT}/xdg/data'
export XDG_CACHE_HOME='${RT}/xdg/cache'
export GSETTINGS_BACKEND=keyfile
export GDK_BACKEND=wayland
export SILL_NESTED=1
export SILL_PROFILE='${PROFILE}'
$( [ -S "${RT}/system-bus" ] && echo "export DBUS_SYSTEM_BUS_ADDRESS='unix:path=${RT}/system-bus'" )
unset DISPLAY XAUTHORITY
ENV
}

case "${1:-}" in
start)
    shift
    if userctl systemctl --user --quiet is-active "${UNIT}.service"; then
        echo "${UNIT} is already running" >&2
        exit 1
    fi
    mkdir -p -m 700 "${RT}"
    mkdir -p "${RT}/xdg/config/glib-2.0/settings" "${RT}/xdg/cache" \
             "${RT}/xdg/data/gnome-shell/extensions"
    uuids=()
    for dir in "${DRIVER}" "$@"; do
        dir="$(cd "${dir}" && pwd)"
        uuid="$(basename "${dir}")"
        if [ -d "${dir}/schemas" ]; then
            glib-compile-schemas --strict "${dir}/schemas"
        fi
        ln -sfn "${dir}" "${RT}/xdg/data/gnome-shell/extensions/${uuid}"
        uuids+=("'${uuid}'")
    done
    enabled="$(IFS=,; echo "${uuids[*]}")"
    cat > "${RT}/xdg/config/glib-2.0/settings/keyfile" <<KEYFILE
[org/gnome/shell]
enabled-extensions=[${enabled}]
welcome-dialog-last-shown-version='999'
disable-extension-version-validation=true

[org/gnome/desktop/session]
idle-delay=uint32 0

[org/gnome/desktop/screensaver]
lock-enabled=false

[org/gnome/desktop/interface]
enable-animations=${SILL_NESTED_ANIMATIONS:-true}
enable-hot-corners=false
color-scheme='${SILL_NESTED_COLOR_SCHEME:-prefer-dark}'
KEYFILE
    rm -f "${RT}/bus-address" "${RT}/system-bus" "${RT}/testwin.log"
    mkdir -p "${RT}/dbus-services"
    for service in ${ALLOWED_SERVICES[@]+"${ALLOWED_SERVICES[@]}"}; do
        ln -sfn "/usr/share/dbus-1/services/${service}" "${RT}/dbus-services/${service}"
    done
    # The application, started by D-Bus activation the way an installed one
    # would be: the Rust spike when SILL_APP_BIN names it, else the GJS stand-in.
    a11y="GTK_A11Y=none"
    [ "${SILL_NESTED_A11Y:-0}" = "1" ] && a11y="GTK_A11Y=atspi"
    application="/usr/bin/gjs -m ${HERE}/reader-stub.js"
    [ -n "${SILL_APP_BIN:-}" ] && application="${SILL_APP_BIN}"
    cat > "${RT}/dbus-services/invalid.sill.Sill.DevB.service" <<SERVICE
[D-BUS Service]
Name=invalid.sill.Sill.DevB
Exec=/usr/bin/env WAYLAND_DISPLAY=${DISPLAY_NAME} GDK_BACKEND=wayland ${a11y} SILL_PROFILE=${PROFILE} SILL_TESTWIN_LOG=${RT}/testwin.log ${application} --gapplication-service
SERVICE
    # The shelf window, started by the extension through D-Bus activation when
    # SILL_SHELF_BIN names the built binary.
    if [ -n "${SILL_SHELF_BIN:-}" ]; then
        shelf_suffix="$(awk -F- '{for (i = 1; i <= NF; i++) printf "%s%s", toupper(substr($i, 1, 1)), substr($i, 2)}' <<<"${PROFILE}")"
        shelf_name="invalid.sill.Sill.Shelf${shelf_suffix:+".${shelf_suffix}"}"
        cat > "${RT}/dbus-services/${shelf_name}.service" <<SERVICE
[D-BUS Service]
Name=${shelf_name}
Exec=/usr/bin/env WAYLAND_DISPLAY=${DISPLAY_NAME} GDK_BACKEND=wayland GTK_A11Y=none GSK_RENDERER=cairo SILL_PROFILE=${PROFILE} SILL_TESTWIN_LOG=${RT}/testwin.log ${SILL_SHELF_BIN}
SERVICE
    fi
    # A stand-in activation entry for the Sill service. It starts nothing; it
    # leaves a marker, so a test can tell whether any client call would have
    # started the service.
    cat > "${RT}/dbus-services/invalid.sill.Sill.Service.DevB.service" <<SERVICE
[D-BUS Service]
Name=invalid.sill.Sill.Service.DevB
Exec=/usr/bin/touch ${RT}/service-activated
SERVICE
    bus_config "unix:dir=${RT}" "${RT}/dbus-services" > "${RT}/dbus-session.conf"
    bus_config "unix:path=${RT}/system-bus" > "${RT}/dbus-system.conf"
    x11_flag="--no-x11"
    [ "${SILL_NESTED_X11:-0}" = "1" ] && x11_flag=""
    # shellcheck disable=SC2016
    session='
        if [ "${SILL_NESTED_REAL_SYSTEM_BUS:-0}" != "1" ]; then
            dbus-daemon --config-file="$XDG_RUNTIME_DIR/dbus-system.conf" --nofork &
            export DBUS_SYSTEM_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/system-bus"
            for _ in $(seq 1 50); do [ -S "$XDG_RUNTIME_DIR/system-bus" ] && break; sleep 0.1; done
        fi
        exec dbus-run-session --config-file="$XDG_RUNTIME_DIR/dbus-session.conf" -- bash -c '"'"'
            echo "$DBUS_SESSION_BUS_ADDRESS" > "$XDG_RUNTIME_DIR/bus-address"
            if [ "${SILL_NESTED_A11Y:-0}" = "1" ]; then
                /usr/libexec/at-spi-bus-launcher --launch-immediately &
                # The accessibility bus would start its registry through the
                # systemd user manager, which this environment cannot reach.
                for _ in $(seq 1 50); do
                    gdbus call --session --dest org.a11y.Bus --object-path /org/a11y/bus \
                        --method org.a11y.Bus.GetAddress >/dev/null 2>&1 && break
                    sleep 0.1
                done
                /usr/libexec/at-spi2-registryd &
            fi
            exec gnome-shell --headless --wayland $2 --force-animations --wayland-display "$0" --virtual-monitor "$1"
        '"'"' "$0" "$1" "$2"
    '
    userctl systemd-run --user --quiet --collect --unit="${UNIT}" \
        --description="Sill ${PROFILE} nested headless GNOME Shell (test only)" \
        --setenv=XDG_RUNTIME_DIR="${RT}" \
        --setenv=XDG_CONFIG_HOME="${RT}/xdg/config" \
        --setenv=XDG_DATA_HOME="${RT}/xdg/data" \
        --setenv=XDG_CACHE_HOME="${RT}/xdg/cache" \
        --setenv=GSETTINGS_BACKEND=keyfile \
        --setenv=SILL_NESTED=1 \
        --setenv=SILL_PROFILE="${PROFILE}" \
        --setenv=SILL_NESTED_REAL_SYSTEM_BUS="${SILL_NESTED_REAL_SYSTEM_BUS:-0}" \
        --setenv=SILL_NESTED_A11Y="${SILL_NESTED_A11Y:-0}" \
        -- env -u WAYLAND_DISPLAY -u DISPLAY -u XAUTHORITY -u DBUS_SESSION_BUS_ADDRESS \
           -u XDG_SESSION_ID -u DESKTOP_AUTOSTART_ID -u SESSION_MANAGER -u GNOME_SETUP_DISPLAY \
        bash -c "${session}" "${DISPLAY_NAME}" "${MONITOR}" "${x11_flag}"
    for _ in $(seq 1 100); do
        [ -S "${RT}/${DISPLAY_NAME}" ] && [ -s "${RT}/bus-address" ] && break
        sleep 0.1
    done
    if ! [ -S "${RT}/${DISPLAY_NAME}" ]; then
        echo "nested shell did not create its Wayland socket; see: $0 log" >&2
        exit 1
    fi
    echo "started ${UNIT}; client environment: eval \"\$($0 env)\""
    ;;
stop)
    # With SILL_NESTED_X11=1 the nested shell claims X display sockets in /tmp,
    # which it does not remove when stopped. Remember whose they are.
    shell_pids="$(pgrep -u "$(id -u)" -f "^(/usr/bin/)?gnome-shell --headless .*--wayland-display ${DISPLAY_NAME}( |$)" || true)"
    userctl systemctl --user stop "${UNIT}.service" 2>/dev/null || true
    for lock in /tmp/.X*-lock; do
        [ -f "${lock}" ] || continue
        owner="$(tr -d ' \n' < "${lock}")"
        for pid in ${shell_pids}; do
            if [ "${owner}" = "${pid}" ] && [ ! -d "/proc/${pid}" ]; then
                number="${lock#/tmp/.X}"
                rm -f "${lock}" "/tmp/.X11-unix/X${number%-lock}"
            fi
        done
    done
    if userctl systemctl --user --quiet is-active "${UNIT}.service"; then
        echo "${UNIT} is still running; leaving ${RT} in place" >&2
        exit 1
    fi
    # Only ever delete this profile's own directory. With SILL_NESTED=1 set by
    # mistake in an ordinary shell, RT would be the live session's runtime directory.
    if [ "$(basename "${RT}")" != "sill-${PROFILE}" ]; then
        echo "${RT} is not a nested-shell directory made by this script; not deleting it" >&2
        exit 1
    fi
    if [ ! -d "${RT}" ]; then
        echo "stopped ${UNIT}"
        exit 0
    fi
    # The nested gvfsd mounts FUSE at ${RT}/gvfs. Never delete through a mount.
    for _ in $(seq 1 50); do
        mountpoint -q "${RT}/gvfs" 2>/dev/null || break
        fusermount3 -u "${RT}/gvfs" 2>/dev/null || fusermount -u "${RT}/gvfs" 2>/dev/null || sleep 0.1
    done
    if mountpoint -q "${RT}/gvfs" 2>/dev/null; then
        echo "${RT}/gvfs is still mounted; leaving ${RT} in place" >&2
        exit 1
    fi
    rm -rf --one-file-system "${RT}"
    echo "stopped ${UNIT}"
    ;;
status)
    userctl systemctl --user --no-pager status "${UNIT}.service" 2>&1 | head -25 || true
    ;;
env)
    client_env
    ;;
log)
    userctl journalctl --user --no-pager -u "${UNIT}.service" "${@:2}"
    ;;
*)
    sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'
    exit 2
    ;;
esac
