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
const SHELL_APP_BASE = 'invalid.sill.Sill';
const SHELF_PATH = '/invalid/sill/Sill/Shelf';
const SHELF_IFACE = 'invalid.sill.Sill.Shelf1';
const SERVICE_BUS_BASE = `${SHELL_APP_BASE}.Service`;
const SERVICE_PATH = `/${SHELL_APP_BASE.replaceAll('.', '/')}/Service`;
const SERVICE_IFACE = `${SHELL_APP_BASE}.Service1`;
const DBUS = 'org.freedesktop.DBus';
const DBUS_PATH = '/org/freedesktop/DBus';
const DBUS_IFACE = 'org.freedesktop.DBus';
const KEYBINDING = 'focus-shelf';
const DEFAULT_SHORTCUT = '<Super><Shift>r';
const SHORTCUT_PATTERN = /^(<[A-Za-z0-9_]+>)*[A-Za-z0-9_]+$/;
const MARGIN = 24;

function profileSuffix(profile) {
    if (!profile)
        return '';
    return '.' + profile.split('-').map(part =>
        part ? part[0].toUpperCase() + part.slice(1) : '').join('');
}

function validShortcut(value) {
    return typeof value === 'string' && value.length <= 60 &&
        SHORTCUT_PATTERN.test(value);
}

export default class SillShelfExtension extends Extension {
    enable() {
        this._generation = (this._generation ?? 0) + 1;
        this._disabled = false;
        this.events = [];
        this._settings = this.getSettings();
        this._profile = GLib.getenv('SILL_PROFILE') ?? '';
        this._busName = SHELF_BUS_BASE + profileSuffix(this._profile);
        this._serviceName = SERVICE_BUS_BASE + profileSuffix(this._profile);
        this._bus = Gio.DBus.session;
        this._shortcut = null;
        this._shortcutRequest = 0;
        this._shortcutId = 0;
        this._keybindingAdded = false;
        this._serviceWatch = 0;
        this._serviceSignal = 0;
        this._serviceConnection = null;
        this._window = null;
        this._ownerPid = null;
        this._intent = false;
        this._hadFocus = false;
        this._focusLater = 0;
        this._shown = false;
        this._waiting = new Set();
        this._returnWindow = null;
        this._returnLater = 0;
        this._restartLater = 0;
        this._restartAttempts = 0;
        this._edge = 'right';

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

        // The shelf reports the configured edge both as a method and as a
        // signal, so a settings change moves a shelf that is already open.
        this._edgeWatch = this._bus.signal_subscribe(
            this._busName, SHELF_IFACE, 'EdgeChanged', SHELF_PATH, null,
            Gio.DBusSignalFlags.NONE,
            (_connection, _sender, _path, _iface, _signal, params) => {
                if (this._disabled)
                    return;
                const [edge] = params.deepUnpack();
                this._setEdge(edge, 'signal');
            });

        global.display.connectObject(
            'window-created', (_display, window) => this._consider(window),
            'workareas-changed', () => this._reposition(),
            'notify::focus-window', () => this._onFocusChanged(), this);
        Main.layoutManager.connectObject(
            'monitors-changed', () => this._reposition(), this);

        this._applyShortcut(DEFAULT_SHORTCUT, 'default');
        this._addKeybinding();
        this._watchService();

        for (const window of global.display.list_all_windows())
            this._consider(window);

        this._startShelf();
    }

    disable() {
        this._disabled = true;
        this._generation++;
        if (this._keybindingAdded) {
            Main.wm.removeKeybinding(KEYBINDING);
            this._keybindingAdded = false;
        }
        if (this._serviceWatch) {
            Gio.bus_unwatch_name(this._serviceWatch);
            this._serviceWatch = 0;
        }
        this._dropServiceSignal();
        this._shortcutRequest++;
        this._shortcut = null;
        if (this._focusLater) {
            global.compositor.get_laters().remove(this._focusLater);
            this._focusLater = 0;
        }
        this._forgetReturn();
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
        if (this._edgeWatch) {
            this._bus.signal_unsubscribe(this._edgeWatch);
            this._edgeWatch = 0;
        }
        for (const window of this._waiting)
            window.disconnectObject(this);
        this._waiting.clear();
        // The shelf process is ours to stop. Quit lets it close its own
        // window and release its bus name; closing the window is the fallback
        // that guarantees the pinned window cannot outlive the extension.
        this._stopShelf();
        const window = this._window;
        if (window) {
            this._detachWindow();
            try {
                window.delete(global.get_current_time());
            } catch (_error) {
                // The window may already be unmanaged.
            }
        }
        this._window = null;
        this._ownerPid = null;
        this._shown = false;
        this._settings = null;
        this._bus = null;
        this._record('disabled');
    }

    _record(kind, detail = {}) {
        this.events?.push({kind, ...detail});
    }

    _addKeybinding() {
        this._keybindingAdded = true;
        Main.wm.addKeybinding(KEYBINDING, this._settings,
            Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
            Shell.ActionMode.NORMAL,
            () => this.focusShelf());
    }

    _applyShortcut(shortcut, source) {
        if (this._disabled || !this._settings)
            return;
        if (!validShortcut(shortcut)) {
            shortcut = DEFAULT_SHORTCUT;
            source = 'invalid';
        }
        if (this._shortcut === shortcut)
            return;
        this._shortcut = shortcut;
        const current = this._settings.get_strv(KEYBINDING);
        if (current.length !== 1 || current[0] !== shortcut)
            this._settings.set_strv(KEYBINDING, [shortcut]);
        if (this._keybindingAdded) {
            Main.wm.removeKeybinding(KEYBINDING);
            this._addKeybinding();
        }
        this._record('shortcut', {shortcut, source});
    }

    _watchService() {
        if (!this._bus || this._disabled)
            return;
        const generation = this._generation;
        this._serviceWatch = Gio.bus_watch_name_on_connection(
            this._bus, this._serviceName, Gio.BusNameWatcherFlags.NONE,
            (connection, _name, owner) => {
                if (this._disabled || generation !== this._generation || !owner)
                    return;
                this._onServiceAppeared(connection, owner, generation);
            },
            () => {
                if (this._disabled || generation !== this._generation)
                    return;
                this._onServiceVanished();
            });
    }

    _onServiceAppeared(connection, owner, generation) {
        this._dropServiceSignal();
        this._serviceConnection = connection;
        const signal = connection.signal_subscribe(
            owner, SERVICE_IFACE, 'Changed', SERVICE_PATH, null,
            Gio.DBusSignalFlags.NONE,
            (_connection, _sender, _path, _iface, _signal, params) => {
                if (this._disabled || generation !== this._generation ||
                    this._serviceSignal !== signal)
                    return;
                let event = null;
                try {
                    const [, json] = params.deepUnpack();
                    event = JSON.parse(json);
                } catch (_error) {
                    // An unreadable change still means the settings may differ.
                }
                if (Array.isArray(event?.topics) && !event.topics.includes('settings'))
                    return;
                this._refreshShortcut();
            });
        this._serviceSignal = signal;
        this._refreshShortcut();
    }

    _onServiceVanished() {
        this._dropServiceSignal();
        this._shortcutRequest++;
        this._applyShortcut(DEFAULT_SHORTCUT, 'unavailable');
    }

    _dropServiceSignal() {
        if (this._serviceSignal && this._serviceConnection)
            this._serviceConnection.signal_unsubscribe(this._serviceSignal);
        this._serviceSignal = 0;
        this._serviceConnection = null;
    }

    _refreshShortcut() {
        const bus = this._serviceConnection;
        if (!bus || this._disabled)
            return;
        const generation = this._generation;
        const request = ++this._shortcutRequest;
        const id = ++this._shortcutId;
        const payload = JSON.stringify({v: 1, id, method: 'settings.get', params: {}});
        bus.call(
            this._serviceName, SERVICE_PATH, SERVICE_IFACE, 'Call',
            new GLib.Variant('(s)', [payload]),
            new GLib.VariantType('(s)'),
            Gio.DBusCallFlags.NO_AUTO_START, 2000, null,
            (connection, result) => {
                if (this._disabled || generation !== this._generation ||
                    request !== this._shortcutRequest)
                    return;
                let shortcut = null;
                try {
                    const [text] = connection.call_finish(result).deepUnpack();
                    const response = JSON.parse(text);
                    if (!response || response.v !== 1 || response.ok !== true)
                        throw new Error('settings.get failed');
                    shortcut = response.result?.general?.shortcut ?? null;
                } catch (error) {
                    this._record('shortcut-read-failed', {error: String(error)});
                    this._applyShortcut(DEFAULT_SHORTCUT, 'unavailable');
                    return;
                }
                if (!validShortcut(shortcut)) {
                    this._record('shortcut-invalid', {shortcut});
                    this._applyShortcut(DEFAULT_SHORTCUT, 'invalid');
                    return;
                }
                this._applyShortcut(shortcut, 'service');
            });
    }

    _isSillApp(window) {
        if (!window || window === this._window)
            return false;
        for (const value of [window.get_gtk_application_id(), window.get_wm_class()]) {
            if (!value || !value.startsWith(SHELL_APP_BASE + '.'))
                continue;
            if (value.startsWith(SHELF_BUS_BASE))
                continue;
            return true;
        }
        return false;
    }

    _forgetReturn() {
        if (this._returnLater) {
            GLib.source_remove(this._returnLater);
            this._returnLater = 0;
        }
        const window = this._returnWindow;
        this._returnWindow = null;
        if (window) {
            try {
                window.disconnectObject(this);
            } catch (_error) {
                // The tracked window may already be unmanaged or destroyed.
            }
        }
    }

    _trackReturn(window) {
        if (this._returnWindow === window)
            return;
        this._forgetReturn();
        this._returnWindow = window;
        window.connectObject('unmanaged', () => {
            if (this._disabled || this._returnWindow !== window)
                return;
            this._forgetReturn();
            this._record('return-focus', {title: window.title ?? ''});
            this.focusShelf();
        }, this);
    }

    _scheduleForgetReturn() {
        if (this._returnLater)
            return;
        // A window close can move focus before its unmanaged signal arrives.
        // Keep the return target through that event so a Sill window opened
        // from the shelf still returns focus to the shelf when it closes.
        this._returnLater = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 200, () => {
            this._returnLater = 0;
            if (!this._disabled && this._returnWindow &&
                global.display.focus_window !== this._returnWindow)
                this._forgetReturn();
            return GLib.SOURCE_REMOVE;
        });
    }

    _callHandshake(method, done = null, failed = null, timeout = 3000) {
        const bus = this._bus;
        if (!bus)
            return;
        bus.call(
            this._busName, SHELF_PATH, SHELF_IFACE, method, null, null,
            Gio.DBusCallFlags.NO_AUTO_START, timeout, null,
            (connection, result) => {
                try {
                    connection.call_finish(result);
                    done?.();
                } catch (error) {
                    if (failed)
                        failed(error);
                    else if (method !== 'Quit')
                        this._record('handshake-failed', {method, error: String(error)});
                }
            });
    }

    _stopShelf() {
        if (!this._bus)
            return;
        this._callHandshake('Quit', null, () => this._record('quit-failed'), 1000);
    }

    _refreshEdge() {
        const bus = this._bus;
        if (!bus || this._disabled)
            return;
        const generation = this._generation;
        bus.call(
            this._busName, SHELF_PATH, SHELF_IFACE, 'Edge', null,
            new GLib.VariantType('(s)'),
            Gio.DBusCallFlags.NO_AUTO_START, 1000, null,
            (connection, result) => {
                if (this._disabled || generation !== this._generation)
                    return;
                try {
                    const [edge] = connection.call_finish(result).deepUnpack();
                    this._setEdge(edge, 'query');
                } catch (error) {
                    this._setEdge('right', 'query-failed');
                    this._record('edge-query-failed', {error: String(error)});
                }
            });
    }

    _setEdge(edge, source) {
        const normalized = edge === 'left' ? 'left' : 'right';
        const changed = this._edge !== normalized;
        this._edge = normalized;
        if (changed)
            this._record('edge', {edge: normalized, source});
        this._reposition();
    }

    _startShelf() {
        if (!this._bus)
            return;
        const generation = this._generation;
        // The shelf owns its name itself. D-Bus activation starts the
        // installed shelf process; if it is already running, this is a no-op.
        this._bus.call(
            DBUS, DBUS_PATH, DBUS_IFACE, 'StartServiceByName',
            new GLib.Variant('(su)', [this._busName, 0]),
            new GLib.VariantType('(u)'), Gio.DBusCallFlags.NONE, 10000, null,
            (connection, result) => {
                try {
                    connection.call_finish(result);
                    if (!this._disabled && generation === this._generation)
                        this._record('start-asked');
                } catch (error) {
                    if (!this._disabled && generation === this._generation)
                        this._record('start-failed', {error: String(error)});
                }
                if (!this._disabled && generation === this._generation)
                    this._refreshOwner();
            });
    }

    _refreshOwner() {
        if (!this._bus || this._disabled)
            return;
        const generation = this._generation;
        this._bus.call(
            DBUS, DBUS_PATH, DBUS_IFACE, 'GetConnectionUnixProcessID',
            new GLib.Variant('(s)', [this._busName]),
            new GLib.VariantType('(u)'), Gio.DBusCallFlags.NONE, 2000, null,
            (connection, result) => {
                try {
                    const [pid] = connection.call_finish(result).deepUnpack();
                    if (this._disabled || generation !== this._generation)
                        return;
                    this._ownerPid = pid;
                    this._record('owner-pid', {pid});
                    this._scanWindows();
                } catch (error) {
                    if (!this._disabled && generation === this._generation)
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
        if (this._disabled || this._window)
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
        if (this._disabled)
            return;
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
        this._refreshEdge();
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
        const left = this._edge === 'left';
        const x = left
            ? area.x + MARGIN
            : area.x + area.width - frame.width - MARGIN;
        const y = area.y + MARGIN;
        if (frame.x !== x || frame.y !== y)
            this._window.move_frame(true, x, y);
        this._record('reposition', {
            x, y, width: frame.width, height: frame.height, edge: this._edge,
        });
    }

    _onFocusChanged() {
        const focus = global.display.focus_window;
        if (!this._window || focus !== this._window) {
            const leftShelf = this._hadFocus;
            if (leftShelf) {
                this._hadFocus = false;
                this._intent = false;
                this._record('focus-lost');
                this._callHandshake('FocusLost');
            }
            if (!this._focusLater)
                this._intent = false;
            if (leftShelf && focus && this._isSillApp(focus))
                this._trackReturn(focus);
            else if (this._returnWindow && focus && focus !== this._returnWindow)
                this._scheduleForgetReturn();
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
