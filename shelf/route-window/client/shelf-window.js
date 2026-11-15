// Phase-1 feasibility spike: the shelf as an ordinary GTK4 window in its own
// process. GJS stands in for the Rust application here because gtk4-devel is
// not installed; the GTK and Wayland behaviour under test is the same C code.
// Placeholder rows only. Appends one JSON line per event to SILL_TESTWIN_LOG.
import Gdk from 'gi://Gdk?version=4.0';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk?version=4.0';

const APP_ID = 'invalid.sill.Sill.Shelf.DevB';
const SHELF_WIDTH = 380;
const ROWS = 5;
const READER_APP_ID = 'invalid.sill.Sill.Reader.DevB';

const logPath = GLib.getenv('SILL_TESTWIN_LOG');
const log = logPath
    ? Gio.File.new_for_path(logPath).append_to(Gio.FileCreateFlags.NONE, null)
    : null;
function emit(event) {
    const line = `${JSON.stringify({win: 'Shelf', ...event})}\n`;
    if (log) {
        log.write_all(new TextEncoder().encode(line), null);
        log.flush(null);
    }
}

// Ink theme values from design/sill-design/tokens/tokens.json.
const CSS = `
window.sill-shelf { background: transparent; }
.sill-plate {
    background: rgba(26, 29, 35, 0.96);
    border: 1px solid #2f343d;
    border-radius: 14px;
    padding: 8px;
    color: #ede8dd;
}
.sill-header { padding: 12px; }
.sill-wordmark { font-weight: 600; font-size: 17px; }
.sill-meta { font-family: "IBM Plex Mono", "Adwaita Mono", monospace; font-size: 12px; color: #a8a498; }
.sill-row { border-radius: 8px; padding: 12px; border-top: 1px solid #2f343d; background: none; box-shadow: none; }
.sill-row:hover { background: #23272f; }
.sill-row:focus-visible { outline: 2px solid #ff9466; outline-offset: 2px; }
.sill-headline { font-weight: 600; font-size: 17px; }
.sill-summary { background: #16302c; border-radius: 8px; padding: 12px; font-size: 15px; margin-top: 8px; }
.sill-read { padding: 2px 8px; font-size: 13px; min-height: 0; }
.sill-footer { padding: 12px; font-size: 13px; color: #a8a498; border-top: 1px solid #2f343d; }
`;

// Open an article in the reader, which is another process. GTK asks the
// compositor for an activation token on behalf of the click that is being
// handled, and the reader presents its window with it.
function openReader(widget, withToken) {
    const platformData = {};
    if (withToken) {
        const context = widget.get_display().get_app_launch_context();
        const token = context.get_startup_notify_id(null, []);
        platformData['activation-token'] = GLib.Variant.new_string(token);
        platformData['desktop-startup-id'] = GLib.Variant.new_string(token);
    }
    Gio.DBus.session.call(
        READER_APP_ID, `/${READER_APP_ID.replaceAll('.', '/')}`,
        'org.freedesktop.Application', 'ActivateAction',
        new GLib.Variant('(sava{sv})', ['open-article', [GLib.Variant.new_string('spike')], platformData]),
        null, Gio.DBusCallFlags.NONE, 10000, null,
        (bus, result) => {
            try {
                bus.call_finish(result);
                emit({ev: 'reader-asked', withToken});
            } catch (e) {
                emit({ev: 'reader-ask-failed', message: e.message});
            }
        });
}

const app = new Gtk.Application({application_id: APP_ID, flags: Gio.ApplicationFlags.NON_UNIQUE});

app.connect('activate', () => {
    const provider = new Gtk.CssProvider();
    provider.load_from_string(CSS);
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION);

    const plate = new Gtk.Box({orientation: Gtk.Orientation.VERTICAL, css_classes: ['sill-plate']});

    const header = new Gtk.Box({css_classes: ['sill-header']});
    header.append(new Gtk.Label({label: 'Sill', css_classes: ['sill-wordmark'], hexpand: true, xalign: 0}));
    header.append(new Gtk.Label({label: 'SPIKE · PINNED WINDOW', css_classes: ['sill-meta']}));
    // Focus hand-off test: ask the reader application to open, with and
    // without an activation token.
    const readButtons = [];
    for (const [label, withToken] of [['Read', true], ['Read, no token', false]]) {
        const button = new Gtk.Button({label, css_classes: ['sill-read'], margin_start: 6});
        button.connect('clicked', () => openReader(button, withToken));
        header.append(button);
        readButtons.push(button);
    }
    plate.append(header);

    const rows = [];
    for (let i = 0; i < ROWS; i++) {
        const box = new Gtk.Box({orientation: Gtk.Orientation.VERTICAL});
        box.append(new Gtk.Label({label: `PLACEHOLDER · row ${i + 1}`, css_classes: ['sill-meta'], xalign: 0}));
        box.append(new Gtk.Label({label: `Placeholder headline ${i + 1}`, css_classes: ['sill-headline'], xalign: 0}));
        const summary = new Gtk.Label({
            label: 'Placeholder summary region, opened in place.',
            css_classes: ['sill-summary'], xalign: 0, visible: false,
        });
        box.append(summary);
        const row = new Gtk.Button({child: box, css_classes: ['sill-row', 'flat']});
        row.connect('clicked', () => {
            summary.visible = !summary.visible;
            emit({ev: 'row-clicked', row: i, open: summary.visible});
        });
        rows.push(row);
        plate.append(row);
    }
    plate.append(new Gtk.Label({
        label: 'Placeholder rows. Layering, input and focus test.',
        css_classes: ['sill-footer'], xalign: 0,
    }));

    const win = new Gtk.ApplicationWindow({
        application: app,
        title: 'Sill shelf',
        decorated: false,
        resizable: false,
        default_width: SHELF_WIDTH,
        css_classes: ['sill-shelf'],
        child: plate,
    });
    plate.set_size_request(SHELF_WIDTH, -1);

    const keys = new Gtk.EventControllerKey({propagation_phase: Gtk.PropagationPhase.CAPTURE});
    keys.connect('key-pressed', (_c, keyval) => {
        const name = Gdk.keyval_name(keyval);
        const index = rows.indexOf(win.get_focus());
        emit({ev: 'key', key: name, row: index});
        if (name === 'j' || name === 'Down') {
            rows[Math.min(index + 1, ROWS - 1)].grab_focus();
            return true;
        }
        if (name === 'k' || name === 'Up') {
            rows[Math.max(index - 1, 0)].grab_focus();
            return true;
        }
        return false;
    });
    win.add_controller(keys);

    win.connect('notify::is-active', () => emit({ev: 'active', value: win.is_active}));
    win.present();
    emit({ev: 'presented'});
    // Tests cannot look inside another process's window, so say where the
    // header buttons ended up, in window coordinates.
    GLib.timeout_add(GLib.PRIORITY_DEFAULT, 400, () => {
        const centre = button => {
            const [, bounds] = button.compute_bounds(win);
            return [Math.round(bounds.origin.x + bounds.size.width / 2),
                Math.round(bounds.origin.y + bounds.size.height / 2)];
        };
        emit({ev: 'layout', read: centre(readButtons[0]), readNoToken: centre(readButtons[1])});
        return GLib.SOURCE_REMOVE;
    });
});

app.run([]);
