// Helpers shared by every snippet run through eval.js. This text is inlined
// into the async function that eval.js sends to the nested test shell.
const T = (globalThis.__sillTest ??= {});
const seat = Clutter.get_default_backend().get_default_seat();
T.pointer ??= seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
T.keyboard ??= seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);

const sleep = ms => new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
    resolve();
    return GLib.SOURCE_REMOVE;
}));
const now = () => GLib.get_monotonic_time();

// Real input path: these go through Mutter's seat exactly like a device would.
async function moveTo(x, y) {
    T.pointer.notify_absolute_motion(now(), x, y);
    await sleep(60);
}
async function click(x, y, button = Clutter.BUTTON_PRIMARY) {
    await moveTo(x, y);
    T.pointer.notify_button(now(), button, Clutter.ButtonState.PRESSED);
    await sleep(40);
    T.pointer.notify_button(now(), button, Clutter.ButtonState.RELEASED);
    await sleep(150);
}
async function key(keyval, modifiers = []) {
    for (const m of modifiers)
        T.keyboard.notify_keyval(now(), m, Clutter.KeyState.PRESSED);
    T.keyboard.notify_keyval(now(), keyval, Clutter.KeyState.PRESSED);
    await sleep(40);
    T.keyboard.notify_keyval(now(), keyval, Clutter.KeyState.RELEASED);
    for (const m of [...modifiers].reverse())
        T.keyboard.notify_keyval(now(), m, Clutter.KeyState.RELEASED);
    await sleep(150);
}

const LAYERS = {0: 'desktop', 1: 'bottom', 2: 'normal', 4: 'top/dock', 7: 'override-redirect'};
const TYPES = ['normal', 'desktop', 'dock', 'dialog', 'modal-dialog', 'toolbar', 'menu', 'utility',
    'splashscreen', 'dropdown-menu', 'popup-menu', 'tooltip', 'notification', 'combo', 'dnd', 'override-other'];

function describeWindow(w) {
    const r = w.get_frame_rect();
    return {
        title: w.title, type: TYPES[w.get_window_type()], layer: LAYERS[w.get_layer()],
        rect: [r.x, r.y, r.width, r.height], focused: w.has_focus(), minimized: w.minimized,
        allWorkspaces: w.is_on_all_workspaces(), skipTaskbar: w.is_skip_taskbar(),
        above: w.is_above(), pid: w.get_pid(), appId: w.get_gtk_application_id(),
        wmClass: w.get_wm_class(), sandboxedAppId: w.get_sandboxed_app_id(), tag: w.get_tag?.() ?? null,
    };
}
const allWindows = () => global.display.list_all_windows();
const findWindow = title => allWindows().find(w => w.title === title) ?? null;
const windows = () => allWindows().map(describeWindow);

// Bottom-to-top paint order of everything in the window group, with the
// background group expanded, so "above the wallpaper, below the windows" can
// be read straight off the list.
function describeActor(a) {
    if (a instanceof Meta.WindowActor)
        return `window:${a.meta_window.title}`;
    if (a instanceof Meta.BackgroundActor)
        return 'wallpaper';
    return a.style_class ? `actor:${a.style_class}` : `actor:${a.constructor.name}`;
}
function paintOrder() {
    const out = [];
    for (const child of global.window_group.get_children()) {
        if (child instanceof Meta.BackgroundGroup)
            out.push(...child.get_children().map(describeActor));
        else if (child.visible)
            out.push(describeActor(child));
    }
    return out;
}
// What a pointer event at (x, y) would hit.
function pick(x, y) {
    const a = global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, x, y);
    for (let p = a; p; p = p.get_parent()) {
        if (p instanceof Meta.WindowActor)
            return `window:${p.meta_window.title}`;
        if (p.style_class?.split(' ').includes('sill-plate'))
            return 'shelf-plate';
    }
    return a ? describeActor(a) : null;
}
async function screenshot(path) {
    const stream = Gio.File.new_for_path(path).replace(null, false, Gio.FileCreateFlags.NONE, null);
    const shot = new Shell.Screenshot();
    await new Promise((resolve, reject) => shot.screenshot(false, stream, (o, res) => {
        try { o.screenshot_finish(res); resolve(); } catch (e) { reject(e); }
    }));
    stream.close(null);
    return path;
}
async function waitFor(predicate, what, timeout = 5000) {
    for (let waited = 0; waited < timeout; waited += 50) {
        const value = predicate();
        if (value)
            return value;
        await sleep(50);
    }
    throw new Error(`timed out waiting for ${what}`);
}
// check(): must hold for the route to be usable. observe(): a property the
// routes are allowed to differ on; it is reported, not enforced.
const checks = [];
function check(name, pass, detail) {
    checks.push({name, kind: 'check', pass: Boolean(pass), detail});
}
function observe(name, value, note) {
    checks.push({name, kind: 'observation', pass: value, detail: note});
}

// --- Route adapters -------------------------------------------------------
// The tests are the same for every shelf route. Only "what did the shelf
// receive" differs: the in-shell route records it in the extension, the
// pinned-window route's process appends it to the client log.
const ROUTES = {
    inshell: 'sill-dev-b-inshell@sill.invalid',
    window: 'sill-dev-b-window@sill.invalid',
    sill: 'sill-shelf@sill.invalid',
};
const clientLogPath = `${GLib.getenv('XDG_RUNTIME_DIR')}/testwin.log`;
function clientLog() {
    let contents;
    try {
        contents = GLib.file_get_contents(clientLogPath)[1];
    } catch (e) {
        return [];
    }
    const lines = new TextDecoder().decode(contents).split('\n').filter(Boolean);
    const events = [];
    for (const [i, line] of lines.entries()) {
        try {
            events.push(JSON.parse(line));
        } catch (e) {
            // A writer appends one line at a time; a partial trailing line is
            // still being written, not a corrupt log.
            if (i === lines.length - 1)
                break;
            throw e;
        }
    }
    return events;
}
function routeState(route) {
    return Main.extensionManager.lookup(ROUTES[route])?.stateObj ?? null;
}
// One merged, ordered-per-source list of everything observed, as short strings:
//   shelf:row-clicked:0  shelf:key:j  shelf:focus  ext:<kind>  Cover:key:j  Cover:click ...
function observed(route) {
    const out = [];
    for (const e of routeState(route)?.events ?? []) {
        if (route === 'inshell' && e.kind === 'row-clicked')
            out.push(`shelf:row-clicked:${e.row}`);
        else if (route === 'inshell' && e.kind === 'key')
            out.push(`shelf:key:${e.symbol}`);
        else
            out.push(`ext:${e.kind}${e.by ? `:${e.by}` : ''}`);
    }
    for (const e of clientLog()) {
        const who = e.win === 'Shelf' ? 'shelf' : e.win;
        if (e.ev === 'row-clicked')
            out.push(`${who}:row-clicked:${e.row}`);
        else if (e.ev === 'key')
            out.push(`${who}:key:${e.key}`);
        else if (e.ev === 'active')
            out.push(`${who}:active:${e.value}`);
        else
            out.push(`${who}:${e.ev}`);
    }
    return out;
}
// Run `action`, then return only what was observed because of it.
async function during(route, action) {
    const before = observed(route);
    await action();
    await sleep(200);
    const after = observed(route);
    const seen = new Map();
    for (const item of before)
        seen.set(item, (seen.get(item) ?? 0) + 1);
    const fresh = [];
    for (const item of after) {
        const n = seen.get(item) ?? 0;
        if (n > 0)
            seen.set(item, n - 1);
        else
            fresh.push(item);
    }
    return fresh;
}
function shelfHasKeyboard(route) {
    if (route === 'inshell')
        return global.stage.key_focus?._sillIndex !== undefined;
    return global.display.focus_window?.title === 'Sill shelf';
}
// Stage rectangle of the shelf, whichever route drew it.
function shelfRect(route) {
    if (route === 'inshell') {
        const plate = routeState(route)._plate;
        const [x, y] = plate.get_transformed_position();
        const [w, h] = plate.get_transformed_size();
        return {x, y, w, h};
    }
    const r = findWindow('Sill shelf').get_frame_rect();
    return {x: r.x, y: r.y, w: r.width, h: r.height};
}
const shelfName = route => (route === 'inshell' ? 'actor:sill-plate' : 'window:Sill shelf');
async function ensureDesktop() {
    if (Main.overview.visible) {
        Main.overview.hide();
        await waitFor(() => !Main.overview.visible && Main.modalCount === 0, 'overview to close');
        await sleep(400);
    }
}

// --- Memory and lifecycle helpers ----------------------------------------
// Memory of a process from /proc/<pid>/smaps_rollup, in kB as the kernel
// reports it. PSS is the comparable figure: shared pages are divided among
// the processes that map them. It does not include GPU buffers.
function processMemory(pid = 'self') {
    const text = new TextDecoder().decode(GLib.file_get_contents(`/proc/${pid}/smaps_rollup`)[1]);
    const field = name => Number(text.match(new RegExp(`^${name}:\\s+(\\d+) kB`, 'm'))?.[1] ?? 0);
    return {rssKb: field('Rss'), pssKb: field('Pss'), pssAnonKb: field('Pss_Anon'),
        pssFileKb: field('Pss_File'), pssShmemKb: field('Pss_Shmem'), swapKb: field('Swap')};
}
async function settledShellMemory() {
    for (let i = 0; i < 3; i++) {
        imports.system.gc();
        await sleep(150);
    }
    return processMemory('self');
}
function countActors(root = global.stage) {
    let n = 1;
    for (const child of root.get_children())
        n += countActors(child);
    return n;
}
function shellJsErrors() {
    // Looking Glass keeps the errors each extension has raised.
    return Object.values(ROUTES).flatMap(uuid => Main.extensionManager.lookup(uuid)?.errors ?? []);
}
