// Phase-1 feasibility spike: the shelf as an ordinary GTK4 window in its own
// process. GJS stands in for the Rust shelf so that the suites run the same
// service client and rules as the in-shell route; the GTK and Wayland behaviour
// under test is the same C code. The Rust window that the memory figures come
// from is app/spike/src/bin/sill-shelf-spike.rs.
// Placeholder rows only. Appends one JSON line per event to SILL_TESTWIN_LOG.
import Gdk from 'gi://Gdk?version=4.0';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk?version=4.0';

// The service client and the shelf's rules are the same files the in-shell route runs.
import {ShelfController} from '../../route-inshell/sill-dev-b-inshell@sill.invalid/shelfController.js';

const APP_ID = 'invalid.sill.Sill.Shelf.DevB';
const SHELF_WIDTH = 380;
const ROWS = 8;            // the most a selection may hold (contract/schema/shelf.json)
const PLACEHOLDERS = 5;    // rows drawn before any selection has been read
const READER_APP_ID = 'invalid.sill.Sill.DevB';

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
/* A row is a stock button, and the stock theme gives a button its own text
   colour, greyer while the window is not focused. The shelf is rarely the
   focused window, so the row takes the plate's colour in every state. */
.sill-row { border-radius: 8px; padding: 12px; border-top: 1px solid #2f343d; background: none; box-shadow: none; color: inherit; }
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
function openReader(widget, withToken, view, row = 0) {
    // The reader is told which selection it was opened from, and the article.
    const target = new GLib.Variant('(ss)', [view?.selectionId ?? 'spike', view?.rows[row]?.articleId ?? 'spike']);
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
        new GLib.Variant('(sava{sv})', ['open-article', [target], platformData]),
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
        button.connect('clicked', () => openReader(button, withToken, controller.view));
        header.append(button);
        readButtons.push(button);
    }
    plate.append(header);

    const rows = [];
    const labels = [];
    for (let i = 0; i < ROWS; i++) {
        const box = new Gtk.Box({orientation: Gtk.Orientation.VERTICAL});
        const meta = new Gtk.Label({label: `PLACEHOLDER · row ${i + 1}`, css_classes: ['sill-meta'], xalign: 0});
        const headline = new Gtk.Label({label: `Placeholder headline ${i + 1}`, css_classes: ['sill-headline'],
            xalign: 0, wrap: true});
        box.append(meta);
        box.append(headline);
        const summary = new Gtk.Label({
            label: 'Placeholder summary region, opened in place.',
            css_classes: ['sill-summary'], xalign: 0, visible: false, wrap: true,
        });
        box.append(summary);
        labels.push({meta, headline, summary});
        const row = new Gtk.Button({child: box, css_classes: ['sill-row', 'flat'], visible: i < PLACEHOLDERS});
        row.connect('clicked', () => {
            summary.visible = !summary.visible;
            emit({ev: 'row-clicked', row: i, open: summary.visible});
        });
        rows.push(row);
        plate.append(row);
    }
    const footer = new Gtk.Box({css_classes: ['sill-footer']});
    const footerLabel = new Gtk.Label({label: 'Placeholder rows. Layering, input and focus test.',
        xalign: 0, hexpand: true});
    // Shown only while a written selection is held back because the shelf was in use.
    const showIt = new Gtk.Button({label: 'Show it', css_classes: ['sill-read'], visible: false});
    showIt.connect('clicked', () => controller.showPending());
    footer.append(footerLabel);
    footer.append(showIt);
    plate.append(footer);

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
            rows[Math.min(index + 1, rows.findLastIndex(row => row.visible))].grab_focus();
            return true;
        }
        if (name === 'k' || name === 'Up') {
            rows[Math.max(index - 1, 0)].grab_focus();
            return true;
        }
        // The design's key map: Enter reads, Right and Left open and close the summary.
        if ((name === 'Return' || name === 'KP_Enter') && index >= 0) {
            openReader(rows[index], true, controller.view, index);
            return true;
        }
        if ((name === 'Right' || name === 'Left') && index >= 0) {
            labels[index].summary.visible = name === 'Right';
            return true;
        }
        return false;
    });
    win.add_controller(keys);

    win.connect('notify::is-active', () => emit({ev: 'active', value: win.is_active}));

    // Tests cannot look inside another process's window, so say where the
    // buttons ended up, in window coordinates, once a layout has settled.
    const centre = button => {
        const [, bounds] = button.compute_bounds(win);
        return [Math.round(bounds.origin.x + bounds.size.width / 2),
            Math.round(bounds.origin.y + bounds.size.height / 2)];
    };
    const reportLayout = () => GLib.timeout_add(GLib.PRIORITY_DEFAULT, 400, () => {
        emit({ev: 'layout', read: centre(readButtons[0]), readNoToken: centre(readButtons[1]),
            showIt: showIt.visible ? centre(showIt) : null});
        return GLib.SOURCE_REMOVE;
    });

    // Rows come from the service when it is running. The shelf never starts it.
    const motion = new Gtk.EventControllerMotion();
    win.add_controller(motion);
    const controller = new ShelfController(GLib.getenv('SILL_PROFILE') ?? 'dev-b', 'shelf-window-spike', {
        // The brief's rule for holding a new selection back.
        inUse: () => motion.contains_pointer || win.is_active || labels.some(({summary}) => summary.visible),
        // view: the decoded shelf document, or null before the first one.
        draw: (view, {connected, held}) => {
            labels.forEach(({meta, headline, summary}, i) => {
                const data = view?.rows[i];
                rows[i].visible = view ? Boolean(data) : i < PLACEHOLDERS;
                if (!data)
                    return;
                meta.label = [data.topic, data.sourceName, data.access === 'full' ? null : 'Excerpt only',
                    data.kept ? 'Kept' : null, data.waiting ? 'preparing' : null].filter(Boolean).join(' · ');
                headline.label = data.headline;
                // Spike labelling only. The design's AI well and source styles are phase 5.
                summary.label = `${data.written ? 'AI' : 'SOURCE'} · ${data.detail ?? ''}`;
            });
            if (!connected)
                footerLabel.label = view ? 'Service not running. Last selection read.' : 'Service not running. Placeholder rows.';
            else
                footerLabel.label = `status: ${view.state}`;
            emit({ev: 'drawn', rowsVisible: rows.filter(row => row.visible).length});
            if (showIt.visible !== (connected && held)) {
                showIt.visible = connected && held;
                reportLayout();
            }
        },
        record: (kind, detail = {}) => emit({ev: kind, ...detail}),
    });
    controller.start();
    win.connect('close-request', () => { controller.stop(); return false; });

    win.present();
    emit({ev: 'presented'});
    reportLayout();
});

app.run([]);
