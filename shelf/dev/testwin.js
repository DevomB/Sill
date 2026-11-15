// A plain GTK4 window for the nested test shell. It appends one JSON line per
// event (click, key, focus change) to the file named by SILL_TESTWIN_LOG, so
// tests can assert which client received which input.
//   gjs -m testwin.js <application-id> <title> <width> <height> [css-colour]
import Gdk from 'gi://Gdk?version=4.0';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk?version=4.0';

const [appId, title, width, height, colour = '#335577'] = ARGV;
const logPath = GLib.getenv('SILL_TESTWIN_LOG');
const log = logPath
    ? Gio.File.new_for_path(logPath).append_to(Gio.FileCreateFlags.NONE, null)
    : null;

function emit(event) {
    const line = `${JSON.stringify({win: title, ...event})}\n`;
    if (log) {
        log.write_all(new TextEncoder().encode(line), null);
        log.flush(null);
    } else {
        print(line);
    }
}

const app = new Gtk.Application({
    application_id: appId,
    flags: Gio.ApplicationFlags.NON_UNIQUE,
});

app.connect('activate', () => {
    const provider = new Gtk.CssProvider();
    provider.load_from_string(`window.testwin { background: ${colour}; color: white; font-size: 20px; }`);
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION);

    const win = new Gtk.ApplicationWindow({
        application: app,
        title,
        default_width: Number(width),
        default_height: Number(height),
        css_classes: ['testwin'],
        child: new Gtk.Label({label: title}),
    });

    const click = new Gtk.GestureClick({button: 0});
    click.connect('pressed', (gesture, _n, x, y) =>
        emit({ev: 'click', button: gesture.get_current_button(), x: Math.round(x), y: Math.round(y)}));
    win.add_controller(click);

    const keys = new Gtk.EventControllerKey();
    keys.connect('key-pressed', (_c, keyval) => {
        emit({ev: 'key', key: Gdk.keyval_name(keyval)});
        return false;
    });
    win.add_controller(keys);

    win.connect('notify::is-active', () => emit({ev: 'active', value: win.is_active}));
    win.connect('close-request', () => { emit({ev: 'close'}); return false; });
    win.present();
    emit({ev: 'presented'});
});

app.run([]);
