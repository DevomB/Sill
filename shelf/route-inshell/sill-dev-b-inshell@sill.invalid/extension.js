// Phase-1 feasibility spike: the shelf as shell actors in the background group.
// Placeholder rows only. Nothing here is product UI.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Mtk from 'gi://Mtk';
import Shell from 'gi://Shell';
import St from 'gi://St';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const SHELF_WIDTH = 380;   // shelf-width
const MARGIN = 24;         // space-5
const ROWS = 5;
const READER_APP_ID = 'invalid.sill.Sill.Reader.DevB';

export default class SillInShellSpike extends Extension {
    enable() {
        // Everything the tests assert on is recorded here.
        this.events = [];
        this._settings = this.getSettings();

        this._plate = new St.BoxLayout({
            style_class: 'sill-plate',
            orientation: Clutter.Orientation.VERTICAL,
            width: SHELF_WIDTH,
            reactive: true,
        });

        const header = new St.BoxLayout({style_class: 'sill-header'});
        header.add_child(new St.Label({text: 'Sill', style_class: 'sill-wordmark', x_expand: true}));
        header.add_child(new St.Label({text: 'SPIKE · IN-SHELL', style_class: 'sill-meta',
            y_align: Clutter.ActorAlign.CENTER}));
        // Focus hand-off test: ask the reader application to open, with and
        // without an activation token.
        for (const [label, withToken] of [['Read', true], ['Read, no token', false]]) {
            const button = new St.Button({label, style_class: 'sill-read', can_focus: true});
            button.connect('clicked', () => this.openReader(withToken));
            header.add_child(button);
        }
        this._plate.add_child(header);

        this._rows = [];
        for (let i = 0; i < ROWS; i++)
            this._plate.add_child(this._createRow(i));

        this._plate.add_child(new St.Label({
            text: 'Placeholder rows. Layering, input and focus test.',
            style_class: 'sill-footer',
        }));

        this._plate.connect('key-press-event', (_actor, event) => this._onKey(event));

        // The background group is the lowest child of the window group, and
        // Mutter restacks it as one unit below every window. New wallpaper
        // actors are lowered to the bottom of it, so the plate stays on top of
        // the wallpaper and below all windows without any restacking code here.
        Main.layoutManager._backgroundGroup.add_child(this._plate);

        Main.layoutManager.connectObject('monitors-changed', () => this._reposition(), this);
        global.display.connectObject(
            'workareas-changed', () => this._reposition(),
            'notify::focus-window', () => this._record('focus-window', {
                title: global.display.focus_window?.title ?? null,
                stageKeyFocus: this._describe(global.stage.key_focus),
            }), this);
        this._reposition();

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
        Main.layoutManager.disconnectObject(this);
        global.display.disconnectObject(this);
        this._plate.destroy();
        this._plate = null;
        this._rows = null;
        this._settings = null;
        this.events = null;
    }

    _createRow(index) {
        const row = new St.Button({
            style_class: 'sill-row',
            can_focus: true,
            track_hover: true,
            x_expand: true,
        });
        const box = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, x_expand: true});
        box.add_child(new St.Label({text: `PLACEHOLDER · row ${index + 1}`, style_class: 'sill-meta'}));
        box.add_child(new St.Label({text: `Placeholder headline ${index + 1}`, style_class: 'sill-headline'}));
        const summary = new St.Label({
            text: 'Placeholder summary region, opened in place.',
            style_class: 'sill-summary',
            visible: false,
        });
        box.add_child(summary);
        row.set_child(box);

        row.connect('button-press-event', () => {
            this._takeKeyFocus(row);
            return Clutter.EVENT_PROPAGATE;
        });
        row.connect('clicked', () => {
            summary.visible = !summary.visible;
            this._record('row-clicked', {row: index, open: summary.visible});
        });
        row.connect('key-focus-in', () => this._record('row-focus-in', {row: index}));
        row.connect('key-focus-out', () => this._record('row-focus-out', {row: index}));
        row._sillIndex = index;
        row._sillSummary = summary;
        this._rows.push(row);
        return row;
    }

    _onKey(event) {
        const symbol = event.get_key_symbol();
        const focused = global.stage.key_focus;
        const index = focused?._sillIndex ?? -1;
        this._record('key', {symbol: Clutter.keyval_name?.(symbol) ?? symbol, row: index});

        switch (symbol) {
        case Clutter.KEY_Down:
        case Clutter.KEY_j:
            this._rows[Math.min(index + 1, ROWS - 1)].grab_key_focus();
            return Clutter.EVENT_STOP;
        case Clutter.KEY_Up:
        case Clutter.KEY_k:
            this._rows[Math.max(index - 1, 0)].grab_key_focus();
            return Clutter.EVENT_STOP;
        case Clutter.KEY_Escape:
            // Give keyboard focus back to the windows.
            global.stage.set_key_focus(null);
            global.display.focus_default_window(event.get_time());
            return Clutter.EVENT_STOP;
        default:
            return Clutter.EVENT_PROPAGATE;
        }
    }

    // "Show the desktop and focus the shelf." Mutter's own show-desktop is not
    // callable from an extension, so the spike minimizes the windows that
    // cover the plate on the active workspace.
    focusShelf() {
        const workspace = global.workspace_manager.get_active_workspace();
        const [x, y] = this._plate.get_transformed_position();
        const [w, h] = this._plate.get_transformed_size();
        const plateRect = new Mtk.Rectangle({x, y, width: w, height: h});
        let minimized = 0;
        for (const window of workspace.list_windows()) {
            if (window.minimized || window.is_skip_taskbar())
                continue;
            if (window.get_frame_rect().overlap(plateRect)) {
                window.minimize();
                minimized++;
            }
        }
        // Minimizing moves window focus to the next window in a later pass,
        // so take the keyboard only after that has settled.
        const laters = global.compositor.get_laters();
        this._focusLater = laters.add(Meta.LaterType.IDLE, () => {
            this._focusLater = 0;
            this._takeKeyFocus(this._rows[0]);
            this._record('focus-shelf', {minimized});
            return GLib.SOURCE_REMOVE;
        });
    }

    // Open an article in the reader, which is another process. The shell
    // mints the activation token itself, the way it does for notifications
    // and search results; the reader presents its window with it.
    openReader(withToken) {
        const platformData = {};
        if (withToken) {
            const context = global.create_app_launch_context(0, -1);
            const token = context.get_startup_notify_id(null, []);
            platformData['activation-token'] = GLib.Variant.new_string(token);
        }
        Gio.DBus.session.call(
            READER_APP_ID, `/${READER_APP_ID.replaceAll('.', '/')}`,
            'org.freedesktop.Application', 'ActivateAction',
            new GLib.Variant('(sava{sv})', ['open-article', [GLib.Variant.new_string('spike')], platformData]),
            null, Gio.DBusCallFlags.NONE, 10000, null,
            (bus, result) => {
                try {
                    bus.call_finish(result);
                    this._record('reader-asked', {withToken});
                } catch (e) {
                    this._record('reader-ask-failed', {message: e.message});
                }
            });
    }

    // A shell actor does not take key focus on click by itself, and giving it
    // stage key focus leaves the previous window looking focused. Dropping the
    // window focus makes that window draw itself unfocused, and Mutter gives
    // focus back as soon as a window is clicked or activated.
    _takeKeyFocus(row) {
        row.grab_key_focus();
        if (global.display.focus_window)
            global.display.unset_input_focus(global.get_current_time());
    }

    _reposition() {
        const area = Main.layoutManager.getWorkAreaForMonitor(Main.layoutManager.primaryIndex);
        this._plate.set_position(area.x + area.width - SHELF_WIDTH - MARGIN, area.y + MARGIN);
        // "Scrolls inside itself if it would pass the bottom margin" is not
        // part of this spike; the height cap is recorded for the report.
        this._record('reposition', {x: this._plate.x, y: this._plate.y,
            maxHeight: area.height - 2 * MARGIN});
    }

    _describe(actor) {
        if (!actor)
            return null;
        return actor._sillIndex !== undefined ? `row-${actor._sillIndex}` : actor.toString();
    }

    _record(kind, detail = {}) {
        this.events?.push({kind, ...detail});
    }
}
