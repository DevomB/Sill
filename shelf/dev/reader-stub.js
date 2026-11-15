// Stand-in for the reader application, for focus hand-off tests only. A
// single-instance, D-Bus activatable GTK application with one action,
// open-article (ss): selection id, article id. Appends one JSON line per
// event to SILL_TESTWIN_LOG.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk?version=4.0';

const APP_ID = 'invalid.sill.Sill.Reader.DevB';
const logPath = GLib.getenv('SILL_TESTWIN_LOG');
const log = logPath
    ? Gio.File.new_for_path(logPath).append_to(Gio.FileCreateFlags.NONE, null)
    : null;
function emit(event) {
    if (!log)
        return;
    log.write_all(new TextEncoder().encode(`${JSON.stringify({win: 'Reader', ...event})}\n`), null);
    log.flush(null);
}

const app = new Gtk.Application({application_id: APP_ID});
let win = null;

function show(selection, article) {
    if (!win) {
        win = new Gtk.ApplicationWindow({
            application: app,
            title: 'Sill reader',
            default_width: 900,
            default_height: 700,
        });
        // The handler outlives the variable: is-active changes once more after close-request.
        const opened = win;
        opened.connect('notify::is-active', () => emit({ev: 'active', value: opened.is_active}));
        opened.connect('close-request', () => { win = null; return false; });
    }
    win.set_child(new Gtk.Label({label: `Reader stand-in\n${article}\nfrom ${selection}`}));
    // present() uses the activation token GTK took from the platform data of
    // the D-Bus call that led here, when there was one.
    win.present();
    emit({ev: 'presented', selection, article});
}

const open = new Gio.SimpleAction({name: 'open-article', parameter_type: new GLib.VariantType('(ss)')});
open.connect('activate', (_action, parameter) => show(...parameter.deepUnpack()));
app.add_action(open);
app.connect('activate', () => show('(no selection)', '(no article)'));
app.run(ARGV.includes('--gapplication-service') ? ['reader-stub', '--gapplication-service'] : ['reader-stub']);
