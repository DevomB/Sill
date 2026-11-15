// Phase-1 feasibility probe: a shelf with no shell extension at all. An X11
// client may declare its own window type, and Mutter honours
// _NET_WM_WINDOW_TYPE_DESKTOP for clients that reach it through Xwayland.
// GTK 3 is used only because it still has a call for the hint; a GTK 4 shelf
// would have to set the property itself and run on GTK's deprecated X11 backend.
// Appends one JSON line per event to SILL_TESTWIN_LOG.
imports.gi.versions.Gtk = '3.0';
imports.gi.versions.Gdk = '3.0';
const {Gdk, Gio, GLib, Gtk} = imports.gi;

const logPath = GLib.getenv('SILL_TESTWIN_LOG');
const log = logPath ? Gio.File.new_for_path(logPath).append_to(Gio.FileCreateFlags.NONE, null) : null;
function emit(event) {
    if (!log)
        return;
    log.write_all(new TextEncoder().encode(`${JSON.stringify({win: 'Shelf', ...event})}\n`), null);
    log.flush(null);
}

Gtk.init(null);
const win = new Gtk.Window({title: 'Sill shelf', default_width: 380, default_height: 434, decorated: false});
win.set_type_hint(Gdk.WindowTypeHint.DESKTOP);
win.stick();
const box = new Gtk.Box({orientation: Gtk.Orientation.VERTICAL, spacing: 6, margin: 12});
box.add(new Gtk.Label({label: 'Sill   SPIKE · XWAYLAND DESKTOP WINDOW', xalign: 0}));
for (let i = 0; i < 5; i++) {
    const row = new Gtk.Button({label: `Placeholder headline ${i + 1}`});
    row.connect('clicked', () => emit({ev: 'row-clicked', row: i}));
    box.add(row);
}
win.add(box);
win.connect('key-press-event', (_w, event) => {
    emit({ev: 'key', key: Gdk.keyval_name(event.get_keyval()[1])});
    return false;
});
win.connect('notify::is-active', () => emit({ev: 'active', value: win.is_active}));
win.connect('destroy', () => Gtk.main_quit());
win.show_all();
// An X11 client may also place itself.
win.move(Number(ARGV[0] ?? 1516), Number(ARGV[1] ?? 56));
emit({ev: 'presented'});
Gtk.main();
