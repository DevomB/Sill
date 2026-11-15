// Run JavaScript inside the nested test shell and print the JSON result.
//   gjs -m eval.js file.js        (or "-" for stdin)
// Needs the client environment from `nested.sh env`. The code is the body of
// an async function: it may use await and must `return` a JSON-serialisable
// value. Main, Meta, Shell, St, Clutter, Gio and GLib are in scope, with the
// helpers from prelude.js.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

const path = ARGV[0] ?? '-';
let body;
if (path === '-') {
    body = new TextDecoder().decode(GLib.file_get_contents('/dev/stdin')[1]);
} else {
    body = new TextDecoder().decode(GLib.file_get_contents(path)[1]);
}

const here = GLib.path_get_dirname(import.meta.url.replace('file://', ''));
const prelude = new TextDecoder().decode(GLib.file_get_contents(`${here}/prelude.js`)[1]);

const code = `(async () => {
    const Main = await import('resource:///org/gnome/shell/ui/main.js');
    const Meta = (await import('gi://Meta')).default;
    const Shell = (await import('gi://Shell')).default;
    const St = (await import('gi://St')).default;
    const Clutter = (await import('gi://Clutter')).default;
    const Gio = (await import('gi://Gio')).default;
    const GLib = (await import('gi://GLib')).default;
    ${prelude}
    ${body}
})()`;

if (GLib.getenv('SILL_NESTED') !== '1') {
    printerr('eval.js: refusing to run outside the nested test environment');
    imports.system.exit(2);
}
const bus = Gio.DBusConnection.new_for_address_sync(
    GLib.getenv('DBUS_SESSION_BUS_ADDRESS'),
    Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT |
        Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
    null, null);
const reply = bus.call_sync('org.gnome.Shell', '/org/gnome/Shell',
    'org.gnome.Shell', 'Eval', new GLib.Variant('(s)', [code]),
    new GLib.VariantType('(bs)'), Gio.DBusCallFlags.NONE,
    Number(GLib.getenv('SILL_EVAL_TIMEOUT_MS') ?? 300000), null);
const [ok, result] = reply.deepUnpack();
if (!ok) {
    printerr(`eval failed: ${result || '(unsafe mode is off: is the driver extension enabled?)'}`);
    imports.system.exit(1);
}
print(result);
