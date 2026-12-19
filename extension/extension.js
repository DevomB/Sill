// Pins the Sill shelf process's window to the desktop layer, above the
// wallpaper and below every window. The shelf process owns its own D-Bus name;
// only a window whose process owns that name is pinned, and the shelf is not
// shown until this extension confirms the window after the name owner's PID
// matches.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const SHELF_BUS_BASE = 'invalid.sill.Sill.Shelf';
const SHELF_PATH = '/invalid/sill/Sill/Shelf';
const SHELF_IFACE = 'invalid.sill.Sill.Shelf1';
const DBUS = 'org.freedesktop.DBus';
const DBUS_PATH = '/org/freedesktop/DBus';
const DBUS_IFACE = 'org.freedesktop.DBus';
const MARGIN = 24;

function profileSuffix(profile) {
    if (!profile)
        return '';
    return '.' + profile.split('-').map(part =>
        part ? part[0].toUpperCase() + part.slice(1) : '').join('');
}

export default class SillShelfExtension extends Extension {
    enable() {
        this.events = [];
        this._settings = this.getSettings();
        this._profile = GLib.getenv('SILL_PROFILE') ?? '';
        this._busName = SHELF_BUS_BASE + profileSuffix(this._profile);
        this._bus = Gio.DBus.session;
        this._window = null;
        this._ownerPid = null;
        this._intent = false;
        this._hadFocus = false;
        this._focusLater = 0;
        this._shown = false;
        this._disabled = false;
        this._waiting = new Set();
        this._restartLater = 0;
        this._restartAttempts = 0;

        this._nameWatch = this._bus.signal_subscribe(
            DBUS, DBUS_IFACE, 'NameOwnerChanged', DBUS_PATH, this._busName,
            Gio.DBusSignalFlags.NONE,
            (_connection, _sender, _path, _iface, _signal, params) => {
                if (this._disabled)
                    return;
                const [name, _oldOwner, newOwner] = params.deepUnpack();
                if (name !== this._busName)
                    return;
                if (!newOwner) {
                    this._ownerPid = null;
                    this._record('name-lost');
                    if (!this._window)
                        this._scheduleRestart();
                    return;
                }
                this._record('name-acquired');
                this._refreshOwner();
            });

        global.display.connectObject(
            'window-created', (_display, window) => this._consider(window),
            'workareas-changed', () => this._reposition(),
            'notify::focus-window', () => this._onFocusChanged(), this);
        Main.layoutManager.connectObject(
            'monitors-changed', () => this._reposition(), this);

        Main.wm.addKeybinding('focus-shelf', this._settings,
            Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
            Shell.ActionMode.NORMAL,
            () => this.focusShelf());

        for (const window of global.display.list_all_windows())
            this._consider(window);

        this._startShelf();
    }

    disable() {
        this._disabled = true;
        Main.wm.removeKeybinding('focus-shelf');
        if (this._focusLater) {
            global.compositor.get_laters().remove(this._focusLater);
            this._focusLater = 0;
        }
        if (this._restartLater) {
            GLib.source_remove(this._restartLater);
            this._restartLater = 0;
        }
        global.display.disconnectObject(this);
        Main.layoutManager.disconnectObject(this);
        if (this._nameWatch) {
            this._bus.signal_unsubscribe(this._nameWatch);
            this._nameWatch = 0;
        }
        for (const window of this._waiting)
            window.disconnectObject(this);
        this._waiting.clear();
        // Hand the window back as an ordinary window; the shelf process is
        // owned by the user session and is not stopped when the extension is.
        if (this._window) {
            try {
                this._window.unstick();
                this._window.set_type(Meta.WindowType.NORMAL);
            } catch (_error) {
                // The window may already be unmanaged.
            }
        }
        this._detachWindow();
        this._window = null;
        this._ownerPid = null;
        this._settings = null;
        this._bus = null;
        this._record('disabled');
    }

    _record(kind, detail = {}) {
        this.events?.push({kind, ...detail});
    }

    _callHandshake(method, done = null) {
        if (!this._bus)
            return;
        this._bus.call(
            this._busName, SHELF_PATH, SHELF_IFACE, method, null, null,
            Gio.DBusCallFlags.NO_AUTO_START, -1, null,
            (connection, result) => {
                try {
                    connection.call_finish(result);
                    done?.();
                } catch (error) {
                    this._record('handshake-failed', {method, error: String(error)});
                }
            });
    }

    _startShelf() {
        if (!this._bus)
            return;
        // The shelf owns its name itself. D-Bus activation starts the
        // installed shelf process; if it is already running, this is a no-op.
        this._bus.call(
            DBUS, DBUS_PATH, DBUS_IFACE, 'StartServiceByName',
            new GLib.Variant('(su)', [this._busName, 0]),
            new GLib.VariantType('(u)'), Gio.DBusCallFlags.NONE, 10000, null,
            (connection, result) => {
                try {
                    connection.call_finish(result);
                    this._record('start-asked');
                } catch (error) {
                    this._record('start-failed', {error: String(error)});
                }
                if (!this._disabled)
                    this._refreshOwner();
            });
    }

    _refreshOwner() {
        if (!this._bus || this._disabled)
            return;
        this._bus.call(
            DBUS, DBUS_PATH, DBUS_IFACE, 'GetConnectionUnixProcessID',
            new GLib.Variant('(s)', [this._busName]),
            new GLib.VariantType('(u)'), Gio.DBusCallFlags.NONE, 2000, null,
            (connection, result) => {
                try {
                    const [pid] = connection.call_finish(result).deepUnpack();
                    if (this._disabled)
                        return;
                    this._ownerPid = pid;
                    this._record('owner-pid', {pid});
                    this._scanWindows();
                } catch (error) {
                    if (!this._disabled)
                        this._record('owner-unavailable');
                }
            });
    }

    _isShelf(window) {
        if (!this._ownerPid || window.get_pid() !== this._ownerPid)
            return false;
        const appId = window.get_gtk_application_id();
        const wmClass = window.get_wm_class();
        return appId === SHELF_BUS_BASE || appId === this._busName ||
            wmClass === SHELF_BUS_BASE || wmClass === this._busName;
    }

    _scanWindows() {
        if (this._window)
            return;
        for (const window of global.display.list_all_windows())
            this._consider(window);
    }

    _consider(window) {
        if (this._window)
            return;
        if (this._isShelf(window)) {
            this._adopt(window);
            return;
        }
        if (window.get_wm_class() === null && !this._waiting.has(window)) {
            this._waiting.add(window);
            const done = () => {
                window.disconnectObject(this);
                this._waiting.delete(window);
            };
            window.connectObject(
                'notify::wm-class', () => {
                    done();
                    this._consider(window);
                },
                'unmanaged', done, this);
        }
    }

    _adopt(window) {
        this._window = window;
        this._intent = false;
        this._hadFocus = false;
        this._shown = false;
        this._restartAttempts = 0;
        if (this._restartLater) {
            GLib.source_remove(this._restartLater);
            this._restartLater = 0;
        }
        window.set_type(Meta.WindowType.DESKTOP);
        window.stick();
        window.connectObject(
            'unmanaged', () => {
                this._record('window-gone');
                this._detachWindow();
                this._window = null;
                this._shown = false;
                this._intent = false;
                this._hadFocus = false;
                this._scheduleRestart();
            },
            'size-changed', () => this._reposition(), this);
        this._reposition();
        this._record('adopted', {
            pid: window.get_pid(),
            mapped: window.get_compositor_private()?.mapped ?? false,
        });
        this._showShelf();
    }

    _detachWindow() {
        if (!this._window)
            return;
        this._window.disconnectObject(this);
        this._window = null;
    }

    _scheduleRestart() {
        if (this._disabled || this._restartLater || this._window)
            return;
        if (this._restartAttempts >= 5) {
            this._record('restart-gave-up');
            return;
        }
        this._restartLater = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 250, () => {
            this._restartLater = 0;
            if (this._disabled || this._window)
                return GLib.SOURCE_REMOVE;
            this._restartAttempts++;
            this._record('restart-asked', {attempt: this._restartAttempts});
            this._startShelf();
            return GLib.SOURCE_REMOVE;
        });
    }

    _showShelf() {
        if (!this._window || !this._ownerPid || this._shown)
            return;
        this._shown = true;
        this._callHandshake('Show', () => this._record('shown'));
    }

    _reposition() {
        if (!this._window)
            return;
        const area = Main.layoutManager.getWorkAreaForMonitor(Main.layoutManager.primaryIndex);
        const frame = this._window.get_frame_rect();
        const x = area.x + area.width - frame.width - MARGIN;
        const y = area.y + MARGIN;
        if (frame.x !== x || frame.y !== y)
            this._window.move_frame(true, x, y);
        this._record('reposition', {x, y, width: frame.width, height: frame.height});
    }

    _onFocusChanged() {
        const focus = global.display.focus_window;
        if (!this._window || focus !== this._window) {
            if (this._hadFocus) {
                this._hadFocus = false;
                this._intent = false;
                this._record('focus-lost');
                this._callHandshake('FocusLost');
            }
            if (!this._focusLater)
                this._intent = false;
            return;
        }
        if (this._hadFocus)
            return;
        const [, , modifiers] = global.get_pointer();
        const anyButton = Clutter.ModifierType.BUTTON1_MASK |
            Clutter.ModifierType.BUTTON2_MASK |
            Clutter.ModifierType.BUTTON3_MASK;
        const clicking = (modifiers & anyButton) !== 0 && this._window.has_pointer();
        if (clicking || this._intent) {
            this._hadFocus = true;
            this._intent = false;
            const by = clicking ? 'click' : 'shortcut';
            this._record('shelf-focused', {by});
            this._callHandshake('Looked');
            return;
        }
        global.display.unset_input_focus(global.get_current_time());
        this._record('default-focus-refused');
    }

    focusShelf() {
        if (!this._window)
            return;
        const workspace = global.workspace_manager.get_active_workspace();
        const shelfRect = this._window.get_frame_rect();
        let minimized = 0;
        for (const window of workspace.list_windows()) {
            if (window === this._window || window.minimized || window.is_skip_taskbar())
                continue;
            if (window.get_frame_rect().overlap(shelfRect)) {
                window.minimize();
                minimized++;
            }
        }
        this._intent = true;
        const laters = global.compositor.get_laters();
        this._focusLater = laters.add(Meta.LaterType.IDLE, () => {
            this._focusLater = 0;
            this._intent = true;
            this._window?.focus(global.get_current_time());
            this._record('focus-shelf', {minimized});
            if (global.display.focus_window !== this._window)
                this._intent = false;
            return GLib.SOURCE_REMOVE;
        });
    }
}
