// Layering, input and focus checks. The same file runs for every shelf route;
// ROUTE is defined by run.sh. Returns {checks, observations}.
const out = `${OUT}/${ROUTE}`;
const observations = {};
await ensureDesktop();

const aside = await waitFor(() => findWindow('Aside'), 'the Aside window');
const cover = await waitFor(() => findWindow('Cover'), 'the Cover window');
const rect = shelfRect(ROUTE);
const name = shelfName(ROUTE);
// Aside is clear of the shelf. Cover overlaps the lower rows and leaves row 1 free.
aside.move_frame(true, 200, 200);
cover.move_frame(true, rect.x - 116, rect.y + 244);
await sleep(400);
const row1 = [rect.x + 190, rect.y + 86];           // inside row 1, uncovered
const coveredRow = [rect.x + 60, rect.y + 320];     // a shelf row underneath Cover
const emptyDesktop = [900, 900];
observations.shelfRect = rect;

// --- Stacking ---
let order = paintOrder();
observations.paintOrderBottomToTop = order;
check('painted directly above the wallpaper',
    order.indexOf(name) > order.lastIndexOf('wallpaper') &&
    order.slice(0, order.indexOf(name)).every(a => a === 'wallpaper'), order);
check('painted below every ordinary window',
    order.filter(a => a.startsWith('window:') && a !== name).every(a => order.indexOf(a) > order.indexOf(name)), order);
check('pointer over an uncovered part of the shelf hits the shelf',
    ROUTE === 'inshell' ? pick(...row1) === 'shelf-plate' : pick(...row1) === name, pick(...row1));
check('pointer over a covered part of the shelf hits the covering window',
    pick(...coveredRow) === 'window:Cover', pick(...coveredRow));
await screenshot(`${out}-01-window-over-shelf.png`);

// --- Input and focus ---
await click(aside.get_frame_rect().x + 100, aside.get_frame_rect().y + 100);
check('setup: Aside has keyboard focus', global.display.focus_window === aside);

let seen = await during(ROUTE, () => click(...row1));
observations.clickOnShelfRow = seen;
if (ROUTE === 'sill') {
    // The product shelf has no rows until the service has a selection; the
    // click still has to reach the shelf and look at it.
    check('a click on an uncovered part of the shelf reaches the product shelf',
        seen.includes('ext:shelf-focused:click') && seen.includes('shelf:looked'), seen);
} else {
    check('a click on an uncovered shelf row reaches the shelf', seen.includes('shelf:row-clicked:0'), seen);
}
check('that click gives the shelf the keyboard', shelfHasKeyboard(ROUTE));
check('the previously focused window is told it lost focus', seen.includes('Aside:active:false'), seen);
order = paintOrder();
check('clicking the shelf does not raise it above any window',
    order.filter(a => a.startsWith('window:') && a !== name).every(a => order.indexOf(a) > order.indexOf(name)), order);

seen = await during(ROUTE, () => key(Clutter.KEY_j));
observations.keyWhileShelfFocused = seen;
check('a key pressed while the shelf has the keyboard reaches the shelf', seen.includes('shelf:key:j'), seen);
check('and reaches no window', !seen.some(s => /^(Aside|Cover):key/.test(s)), seen);

seen = await during(ROUTE, () => click(...coveredRow));
observations.clickWhereWindowCoversShelf = seen;
check('a click where a window covers the shelf goes to that window', seen.includes('Cover:click'), seen);
check('and not to the shelf', !seen.some(s => s.startsWith('shelf:row-clicked')), seen);
check('the shelf gives up the keyboard when a window is clicked', !shelfHasKeyboard(ROUTE));

seen = await during(ROUTE, () => key(Clutter.KEY_j));
check('a key pressed while a window has focus reaches the window', seen.includes('Cover:key:j'), seen);
check('and not the shelf', !seen.some(s => s.startsWith('shelf:key')), seen);

// --- Shortcut: show the desktop and focus the shelf ---
seen = await during(ROUTE, async () => {
    await key(Clutter.KEY_r, [Clutter.KEY_Super_L, Clutter.KEY_Shift_L]);
    await sleep(600);
});
observations.shortcut = seen;
check('Super+Shift+R gives the shelf the keyboard', shelfHasKeyboard(ROUTE), seen);
check('Super+Shift+R uncovers the shelf (the covering window is minimized)', cover.minimized);
check('Super+Shift+R leaves windows that do not cover the shelf alone', !aside.minimized);
check('the shortcut key itself is not delivered to any window', !seen.some(s => /:key:[rR]$/.test(s)), seen);
await screenshot(`${out}-02-after-shortcut.png`);
seen = await during(ROUTE, () => key(Clutter.KEY_Down));
check('arrow keys then drive the shelf', seen.includes('shelf:key:Down'), seen);

// --- The shelf must never take the keyboard on its own ---
await click(aside.get_frame_rect().x + 100, aside.get_frame_rect().y + 100);
check('clicking a window takes the keyboard back from the shelf',
    global.display.focus_window === aside && !shelfHasKeyboard(ROUTE));
seen = await during(ROUTE, async () => { aside.minimize(); await sleep(500); });
observations.lastWindowMinimized = seen;
check('with no ordinary window left, the shelf does not end up with the keyboard', !shelfHasKeyboard(ROUTE), seen);
seen = await during(ROUTE, () => key(Clutter.KEY_x));
check('a key pressed then reaches neither the shelf nor a window', seen.filter(s => s.includes(':key:')).length === 0, seen);
aside.unminimize();
cover.unminimize();
await sleep(500);
await click(...emptyDesktop);
seen = await during(ROUTE, () => key(Clutter.KEY_x));
check('a click on the bare wallpaper does not give the shelf the keyboard',
    !shelfHasKeyboard(ROUTE) && !seen.some(s => s.startsWith('shelf:key')), seen);

// --- Window lists ---
const tabList = global.display.get_tab_list(Meta.TabList.NORMAL, null).map(w => w.title);
observations.altTabList = tabList;
check('the shelf is not in the Alt+Tab list', !tabList.includes('Sill shelf'), tabList);
const tracker = Shell.WindowTracker.get_default();
const running = Shell.AppSystem.get_default().get_running().map(a => a.get_id());
observations.runningApps = running;
check('the shelf adds no running-application entry to the dash',
    !running.some(id => id.includes('Shelf')), running);

// --- Workspaces ---
const wm = global.workspace_manager;
const shelfClones = () => {
    // Is the shelf drawn inside the shell's workspace-switch animation layer?
    const source = ROUTE === 'inshell' ? routeState(ROUTE)._plate : findWindow('Sill shelf').get_compositor_private();
    let found = 0;
    const walk = a => {
        if (a instanceof Clutter.Clone && a.source === source)
            found++;
        a.get_children().forEach(walk);
    };
    Main.uiGroup.get_children().filter(a => a.style_class === 'workspace-animation').forEach(walk);
    return found;
};
wm.get_workspace_by_index(1).activate(global.get_current_time());
await sleep(110);
const animating = Main.uiGroup.get_children().some(a => a.style_class === 'workspace-animation');
observations.workspaceSwitch = {animationLayerPresent: animating, shelfCopiesInAnimation: shelfClones()};
await screenshot(`${out}-03-mid-workspace-switch.png`);
check('setup: the workspace switch animation was caught mid-way', animating);
observe('the shelf stays visible during the workspace switch animation',
    observations.workspaceSwitch.shelfCopiesInAnimation > 0,
    'For about a quarter of a second the shell covers the window layer with an animation layer holding its own ' +
    'wallpapers and copies of windows. It copies desktop-layer windows into it; shell actors in the background ' +
    'group are not copied.');
await sleep(700);
order = paintOrder();
check('the shelf is present on a second, empty workspace', order.includes(name) && wm.get_active_workspace_index() === 1, order);
check('the shelf answers the pointer on the second workspace',
    pick(...row1) === (ROUTE === 'inshell' ? 'shelf-plate' : name), pick(...row1));
await screenshot(`${out}-04-second-workspace.png`);
wm.get_workspace_by_index(0).activate(global.get_current_time());
await sleep(800);

// --- Overview ---
Main.overview.show();
await sleep(900);
check('the window layer, and the shelf with it, is hidden while the overview is open',
    !global.window_group.visible);
await screenshot(`${out}-05-overview.png`);
await ensureDesktop();
order = paintOrder();
check('the shelf is back in place after the overview closes',
    global.window_group.visible && order.includes(name), order);

// --- A maximized and a fullscreen window ---
// Either covers the whole shelf. The shelf must stay underneath, take no click,
// and come back when the window returns to its size.
const onShelf = () => pick(...row1) === (ROUTE === 'inshell' ? 'shelf-plate' : name);
const coversShelf = () => {
    const r = cover.get_frame_rect();
    return r.x <= rect.x && r.y <= rect.y && r.x + r.width >= rect.x + rect.w && r.y + r.height >= rect.y + rect.h;
};
cover.unminimize();
cover.move_frame(true, rect.x - 116, rect.y + 244);
cover.activate(global.get_current_time());
await sleep(500);
observations.coveringStates = {};
for (const [state, enter, leave] of [
    ['maximized', () => cover.maximize(), () => cover.unmaximize()],
    ['fullscreen', () => cover.make_fullscreen(), () => cover.unmake_fullscreen()],
]) {
    enter();
    await sleep(900);
    order = paintOrder();
    seen = await during(ROUTE, () => click(...row1));
    observations.coveringStates[state] = {frame: describeWindow(cover).rect, order, click: seen};
    check(`a ${state} window covers the whole shelf and the shelf stays below it`,
        coversShelf() && order.indexOf('window:Cover') > order.indexOf(name), observations.coveringStates[state]);
    check(`a click over the shelf goes to the ${state} window and not the shelf`,
        seen.includes('Cover:click') && !seen.some(s => s.startsWith('shelf:row-clicked')), seen);
    await screenshot(`${out}-07-${state}-window.png`);
    if (state === 'maximized') {
        // The shortcut uncovers the shelf under a maximized window as it does under any other.
        await key(Clutter.KEY_r, [Clutter.KEY_Super_L, Clutter.KEY_Shift_L]);
        await sleep(600);
        check('Super+Shift+R minimizes a maximized window and gives the shelf the keyboard',
            cover.minimized && shelfHasKeyboard(ROUTE) && onShelf(), {minimized: cover.minimized});
        cover.unminimize();
        cover.activate(global.get_current_time());
        await sleep(500);
    }
    leave();
    await sleep(900);
    check(`the shelf is uncovered again once the window is no longer ${state}`, !coversShelf() && onShelf(), pick(...row1));
}

// --- Wallpaper change ---
const bg = new Gio.Settings({schema_id: 'org.gnome.desktop.background'});
const current = bg.get_string('picture-uri-dark') || bg.get_string('picture-uri');
const candidates = ['/usr/share/backgrounds/gnome/adwaita-d.jxl', '/usr/share/backgrounds/gnome/blobs-d.svg',
    '/usr/share/backgrounds/gnome/adwaita-l.jxl'];
const other = candidates.map(p => `file://${p}`).find(u => u !== current && GLib.file_test(u.slice(7), GLib.FileTest.EXISTS));
if (other) {
    bg.set_string('picture-uri', other);
    bg.set_string('picture-uri-dark', other);
    await sleep(2500);
    order = paintOrder();
    observations.afterWallpaperChange = order;
    check('after the wallpaper changes the shelf is still above it and below the windows',
        order.indexOf(name) > order.lastIndexOf('wallpaper') &&
        order.filter(a => a.startsWith('window:') && a !== name).every(a => order.indexOf(a) > order.indexOf(name)), order);
    await screenshot(`${out}-06-after-wallpaper-change.png`);
} else {
    observe('wallpaper change', null, 'No second wallpaper file found to switch to; not tested.');
}

return {route: ROUTE, checks, observations};
