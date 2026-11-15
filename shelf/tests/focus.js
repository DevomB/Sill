// Open question 4: does a reader window opened from the shelf take focus, with
// no "is ready" notification? ROUTE and OUT are defined by run.sh.
// The reader is a separate, D-Bus activated application (dev/reader-stub.js).
const out = `${OUT}/${ROUTE}`;
const observations = {};
await ensureDesktop();
Main.messageTray.getSources().forEach(source => source.destroy());
await sleep(1000);

const aside = await waitFor(() => findWindow('Aside'), 'the Aside window');
const cover = await waitFor(() => findWindow('Cover'), 'the Cover window');
aside.move_frame(true, 120, 120);
cover.move_frame(true, 120, 700);
await sleep(300);

// Stage coordinates of the two spike buttons.
function readButtons() {
    if (ROUTE === 'inshell') {
        const centre = label => {
            const find = a => (a instanceof St.Button && a.label === label) ? a
                : a.get_children().map(find).find(Boolean);
            const button = find(routeState(ROUTE)._plate);
            const [x, y] = button.get_transformed_position();
            const [w, h] = button.get_transformed_size();
            return [Math.round(x + w / 2), Math.round(y + h / 2)];
        };
        return {read: centre('Read'), readNoToken: centre('Read, no token')};
    }
    const layout = clientLog().filter(e => e.win === 'Shelf' && e.ev === 'layout').pop();
    const frame = findWindow('Sill shelf').get_frame_rect();
    return {read: [frame.x + layout.read[0], frame.y + layout.read[1]],
        readNoToken: [frame.x + layout.readNoToken[0], frame.y + layout.readNoToken[1]]};
}
const buttons = await waitFor(() => { try { return readButtons(); } catch (e) { return null; } }, 'the Read buttons');
observations.buttons = buttons;

const reader = () => findWindow('Sill reader');
const state = () => {
    const r = reader();
    const order = paintOrder().filter(a => a.startsWith('window:'));
    return {
        readerExists: Boolean(r),
        readerFocused: Boolean(r) && global.display.focus_window === r,
        readerOnTop: order[order.length - 1] === 'window:Sill reader',
        readerDemandsAttention: Boolean(r?.demands_attention),
        focus: global.display.focus_window?.title ?? null,
        notifications: Main.messageTray.getSources().map(s => s.title),
        windowsBottomToTop: order,
    };
};
const focusAside = async () => {
    const r = aside.get_frame_rect();
    await click(r.x + 60, r.y + 60);
};
const closeReader = async () => {
    const r = reader();
    if (!r)
        return;
    r.delete(global.get_current_time());
    await waitFor(() => !reader(), 'the reader window to close');
    // Let the single-instance application exit before it is asked again.
    await sleep(1500);
};

// A. Reader not running, token passed.
await focusAside();
check('setup: Aside is focused and the reader is not running', global.display.focus_window === aside && !reader());
await click(...buttons.read);
await waitFor(reader, 'the reader window', 10000);
await sleep(700);
let s = state();
observations.notRunningWithToken = s;
check('reader not running, token passed: the reader window opens focused', s.readerFocused, s);
check('and on top of the other windows', s.readerOnTop, s);
check('and nothing asks for attention or notifies', !s.readerDemandsAttention && s.notifications.length === 0, s);
await screenshot(`${out}-focus-01-reader-opened.png`);

// B. Reader already running, behind another window and unfocused, token passed.
await focusAside();
check('setup: the reader is now behind Aside and unfocused',
    !state().readerFocused && !state().readerOnTop, state());
await click(...buttons.read);
await sleep(900);
s = state();
observations.runningBuriedWithToken = s;
check('reader already open and buried, token passed: the reader comes to the front focused',
    s.readerFocused && s.readerOnTop, s);
check('and nothing asks for attention or notifies', !s.readerDemandsAttention && s.notifications.length === 0, s);

// C. Reader already running and buried, NO token: what the token prevents.
await focusAside();
await click(...buttons.readNoToken);
await sleep(1200);
s = state();
observations.runningBuriedNoToken = s;
observe('reader already open and buried, no token: the reader gets focus', s.readerFocused,
    'Without a token the compositor treats the request as unsolicited.');
observe('reader already open and buried, no token: notifications raised', s.notifications);
observe('reader already open and buried, no token: the window is marked as demanding attention', s.readerDemandsAttention);
await screenshot(`${out}-focus-02-no-token.png`);
Main.messageTray.getSources().forEach(source => source.destroy());

// D. Reader not running, NO token.
await closeReader();
await focusAside();
await click(...buttons.readNoToken);
await waitFor(reader, 'the reader window', 10000);
await sleep(900);
s = state();
observations.notRunningNoToken = s;
observe('reader not running, no token: the new reader window gets focus', s.readerFocused);
observe('reader not running, no token: notifications raised', s.notifications);
await closeReader();

// E. Keyboard only: the shortcut gives the shelf the keyboard, Enter reads.
// The token then comes from a key press, not a click.
await focusAside();
await key(Clutter.KEY_r, [Clutter.KEY_Super_L, Clutter.KEY_Shift_L]);
await sleep(500);
check('setup: the shortcut gave the shelf the keyboard', shelfHasKeyboard(ROUTE),
    {focus: global.display.focus_window?.title ?? null});
await key(Clutter.KEY_Return);
await waitFor(reader, 'the reader window', 10000);
await sleep(900);
s = state();
observations.keyboardRead = s;
check('shortcut, then Enter on a row: the reader opens focused and on top', s.readerFocused && s.readerOnTop, s);
check('and nothing asks for attention or notifies', !s.readerDemandsAttention && s.notifications.length === 0, s);

// F. Where focus goes when that reader closes. The design says "where it came
// from", which here is the shelf. Reported, not enforced: the design does not
// say what that means for a shelf.
await closeReader();
await sleep(500);
observations.afterReaderClosed = {
    shelfHasKeyboard: shelfHasKeyboard(ROUTE),
    focusWindow: global.display.focus_window?.title ?? null,
    stageKeyFocus: global.stage.key_focus?.toString() ?? null,
    windowsNotMinimized: allWindows().filter(w => !w.minimized && w.title !== 'Sill shelf').map(w => w.title),
};
observe('reader opened from the keyboard is closed: the shelf has the keyboard again',
    observations.afterReaderClosed.shelfHasKeyboard, JSON.stringify(observations.afterReaderClosed));
for (const w of allWindows().filter(w => w.minimized))
    w.unminimize();

observations.clientLog = clientLog().filter(e => e.win === 'Reader' || e.ev?.startsWith('reader-')).map(e => `${e.win}:${e.ev}${e.value !== undefined ? ':' + e.value : ''}${e.withToken !== undefined ? ':token=' + e.withToken : ''}${e.message ? ':' + e.message : ''}`);
observations.extensionEvents = (routeState(ROUTE)?.events ?? []).filter(e => e.kind.startsWith('reader')).map(e => `${e.kind}${e.withToken !== undefined ? ':token=' + e.withToken : ''}${e.message ? ':' + e.message : ''}`);
return {route: ROUTE, checks, observations};
