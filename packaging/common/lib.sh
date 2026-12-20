# Shared shell helpers for Sill's packaging entry points.
# Sourced by packaging/install.sh and packaging/uninstall.sh.
# shellcheck shell=bash

sill_log() {
    printf 'sill-package: %s\n' "$*"
}

sill_warn() {
    printf 'sill-package: warning: %s\n' "$*" >&2
}

sill_die() {
    printf 'sill-package: error: %s\n' "$*" >&2
    exit 1
}

# Refresh session-bus service definitions after writing or removing D-Bus
# activation files. dbus-broker-launch may not notice a user service directory
# that was created after the session bus started, leaving clicks with
# ServiceUnknown until logout/login. ReloadConfig asks the running bus to
# rescan its service directories without restarting the session bus.
# No-op when no session bus is present (for example in a throwaway test or a
# non-graphical shell); set SILL_SKIP_DBUS_RELOAD=1 to skip explicitly.
sill_reload_dbus_activation() {
    [ "${SILL_SKIP_DBUS_RELOAD:-0}" = "1" ] && return 0

    local runtime_bus="${XDG_RUNTIME_DIR:-}/bus"
    if [ -z "${DBUS_SESSION_BUS_ADDRESS:-}" ] && \
       { [ -z "${XDG_RUNTIME_DIR:-}" ] || [ ! -S "${runtime_bus}" ]; }; then
        return 0
    fi

    local method="org.freedesktop.DBus.ReloadConfig"
    local output=""
    if command -v busctl >/dev/null 2>&1; then
        if output="$(busctl --user call org.freedesktop.DBus /org/freedesktop/DBus \
                org.freedesktop.DBus ReloadConfig 2>&1)"; then
            sill_log "refreshed session D-Bus activation"
            return 0
        fi
    fi
    if command -v dbus-send >/dev/null 2>&1; then
        if output="$(dbus-send --session --print-reply --dest=org.freedesktop.DBus \
                /org/freedesktop/DBus "${method}" 2>&1)"; then
            sill_log "refreshed session D-Bus activation"
            return 0
        fi
    fi
    [ -n "${output}" ] || output="no busctl or dbus-send available"
    output="${output//$'\n'/ }"
    sill_warn "could not refresh session D-Bus activation (${output}); log out and back in if activation fails"
    return 0
}

# Resolve a directory to an absolute, normalised path without requiring it to exist.
sill_abs_dir() {
    local value="$1"
    [ -n "${value}" ] || sill_die "empty path"
    realpath -m -- "${value}"
}

# Resolve the standard install roots from options/environment and export both
# the SILL_* and conventional names used by the backend and desktop modules.
# Arguments: prefix xdg_data_home xdg_data_home_given xdg_config_home xdg_config_home_given
sill_export_paths() {
    local prefix="$1"
    local data_home="$2"
    local config_home="$3"

    [ -n "${HOME:-}" ] || sill_die "HOME is not set"
    case "${HOME}" in
        /*) ;;
        *) sill_die "HOME must be an absolute path: ${HOME}" ;;
    esac

    SILL_PREFIX="$(sill_abs_dir "${prefix}")"
    SILL_XDG_DATA_HOME="$(sill_abs_dir "${data_home}")"
    SILL_XDG_CONFIG_HOME="$(sill_abs_dir "${config_home}")"
    SILL_BINDIR="${SILL_PREFIX}/bin"
    SILL_LIBDIR="${SILL_PREFIX}/lib"
    SILL_LIBEXECDIR="${SILL_PREFIX}/libexec/sill"

    case "${SILL_XDG_DATA_HOME}" in
        /*) ;;
        *) sill_die "XDG_DATA_HOME must be an absolute path: ${SILL_XDG_DATA_HOME}" ;;
    esac
    case "${SILL_XDG_CONFIG_HOME}" in
        /*) ;;
        *) sill_die "XDG_CONFIG_HOME must be an absolute path: ${SILL_XDG_CONFIG_HOME}" ;;
    esac

    export HOME
    export SILL_PREFIX SILL_BINDIR SILL_LIBDIR SILL_LIBEXECDIR
    export SILL_XDG_DATA_HOME SILL_XDG_CONFIG_HOME
    # Conventional variables understood by the worker modules.
    export PREFIX="${SILL_PREFIX}"
    export BINDIR="${SILL_BINDIR}"
    export LIBDIR="${SILL_LIBDIR}"
    export XDG_DATA_HOME="${SILL_XDG_DATA_HOME}"
    export XDG_CONFIG_HOME="${SILL_XDG_CONFIG_HOME}"
}
