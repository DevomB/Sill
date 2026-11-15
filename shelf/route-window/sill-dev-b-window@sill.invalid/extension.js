// Phase-1 feasibility spike: pin the shelf process's window to the desktop layer.
// The shelf UI lives in another process. This file only places its window.
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const SHELF_APP_ID = 'invalid.sill.Sill.Shelf.DevB';
const MARGIN = 24;   // space-5

export default class SillWindowSpike extends Extension {
    enable() {
        // Everything the tests assert on is recorded here.
        this.events = [];
        this._settings = this.getSettings();
        this._window = null;
        this._intent = false;
        // Windows whose class has not arrived yet. Their handlers are removed
        // on disable; the shell does not do that for a plain object.
        this._waiting = new Set();

        global.display.connectObject(
            'window-created', (_d, window) => this._consider(window),
            'workareas-changed', () => this._reposition(),
            'notify::focus-window', () => this._onFocusChanged(), this);
        Main.layoutManager.connectObject('monitors-changed', () => this._reposition(), this);

        // The shelf may already be running, for example after the shell
        // re-enables extensions on unlock.
        for (const window of global.display.list_all_windows())
            this._consider(window);

        Main.wm.addKeybinding('focus-shelf', this._settings,
            Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
            Shell.ActionMode.NORMAL,
            () => this.focusShelf());
    }

    disable() {
        Main.wm.removeKeybinding('focus-shelf');
        if (this._focusLater)
            global.compositor.get_laters().remove(this._focusLater);
        this._focusLater = 0;
        global.display.disconnectObject(this);
        Main.layoutManager.disconnectObject(this);
        for (const window of this._waiting)
            window.disconnectObject(this);
        this._waiting = null;
        this._release();
        this._settings = null;
        this.events = null;
    }

    _isShelf(window) {
        // On Wayland the application id arrives with the first configure, so
        // it can still be empty at window-created.
        return window.get_gtk_application_id() === SHELF_APP_ID ||
            window.get_wm_class() === SHELF_APP_ID;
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
        // DESKTOP is a real Mutter stacking layer: below every normal window
        // by construction, not movable, resizable or minimizable, and left out
        // of the window lists. No restacking code is needed.
        window.set_type(Meta.WindowType.DESKTOP);
        window.stick();
        window.connectObject(
            'unmanaged', () => {
                this._record('shelf-window-gone');
                this._window = null;
            },
            'size-changed', () => this._reposition(), this);
        this._reposition();
        this._record('adopted', {pid: window.get_pid(), mapped: window.get_compositor_private()?.mapped ?? false});
    }

    _release() {
        if (!this._window)
            return;
        this._window.disconnectObject(this);
        // Hand the window back as an ordinary one. The product would instead
        // ask the shelf process to quit.
        this._window.unstick();
        this._window.set_type(Meta.WindowType.NORMAL);
        this._window = null;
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

    // A desktop-layer window is Mutter's default focus when no other window is
    // left on the workspace. The shelf must not take the keyboard on its own,
    // so focus is allowed to stay only when the user asked for it: a click on
    // the shelf (a pointer button is down while focus changes) or the shortcut.
    _onFocusChanged() {
        const focus = global.display.focus_window;
        if (!this._window || focus !== this._window) {
            this._intent = false;
            return;
        }
        const [, , modifiers] = global.get_pointer();
        const anyButton = Clutter.ModifierType.BUTTON1_MASK | Clutter.ModifierType.BUTTON2_MASK |
            Clutter.ModifierType.BUTTON3_MASK;
        // Touch has no button state and is not handled by this spike.
        const clicking = (modifiers & anyButton) !== 0 && this._window.has_pointer();
        if (clicking || this._intent) {
            this._record('shelf-focused', {by: clicking ? 'click' : 'shortcut'});
            return;
        }
        global.display.unset_input_focus(global.get_current_time());
        this._record('default-focus-refused');
    }

    // "Show the desktop and focus the shelf."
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
            return GLib.SOURCE_REMOVE;
        });
    }

    _record(kind, detail = {}) {
        this.events?.push({kind, ...detail});
    }
}
