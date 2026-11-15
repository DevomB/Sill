// Enable/disable cycles and cleanup. ROUTE and OUT are defined by run.sh.
// Returns {checks, observations}.
const CYCLES = 30;
const uuid = ROUTES[ROUTE];
const name = shelfName(ROUTE);
const observations = {cycles: CYCLES};
await ensureDesktop();
// The shell's own notification banners come and go and would change the
// actor count under the test. Clear them and let the tray settle first.
Main.messageTray.getSources().forEach(source => source.destroy());
await sleep(1500);

const manager = Main.extensionManager;
// The overview mirrors the list of running applications (dash icons, window
// previews) and rebuilds lazily, so its actors come and go when the shelf
// window changes between an ordinary and a desktop window. They are the
// shell's, not the extension's, and are counted separately.
const actorsOutsideOverview = () => countActors() - countActors(Main.layoutManager.overviewGroup);
const tracker = Shell.WindowTracker.get_default();
const shelfIsRunningApp = () => {
    const w = findWindow('Sill shelf');
    return Boolean(w) && tracker.get_window_app(w)?.state === Shell.AppState.RUNNING;
};
const snapshot = async () => ({
    stageActors: actorsOutsideOverview(),
    overviewActors: countActors(Main.layoutManager.overviewGroup),
    backgroundGroupChildren: Main.layoutManager._backgroundGroup.get_n_children(),
    // The shell keeps a removed binding's entry and sets its modes to NONE (0).
    shortcutModes: Main.wm._allowedKeybindings['focus-shelf'] ?? 0,
    shelfInPaintOrder: paintOrder().includes(name),
    memory: await settledShellMemory(),
});
const shelfProcessAlive = pid => GLib.file_test(`/proc/${pid}`, GLib.FileTest.EXISTS);

// The pinned-window route's shelf is a separate process. Remember it.
const shelfPid = ROUTE === 'window' ? findWindow('Sill shelf').get_pid() : null;

check('setup: the route is enabled and the shelf is drawn', paintOrder().includes(name));
const enabledAtStart = await snapshot();

manager.disableExtension(uuid);
await sleep(500);
const disabledAtStart = await snapshot();
observations.enabledAtStart = enabledAtStart;
observations.disabledAtStart = disabledAtStart;

if (ROUTE === 'inshell') {
    check('disabling removes the shelf actors', !disabledAtStart.shelfInPaintOrder &&
        disabledAtStart.backgroundGroupChildren === enabledAtStart.backgroundGroupChildren - 1, disabledAtStart);
    check('disabling lowers the stage actor count',
        disabledAtStart.stageActors < enabledAtStart.stageActors, [enabledAtStart.stageActors, disabledAtStart.stageActors]);
} else {
    const w = findWindow('Sill shelf');
    check('disabling hands the shelf window back as an ordinary window',
        w && TYPES[w.get_window_type()] === 'normal' && LAYERS[w.get_layer()] === 'normal',
        w ? describeWindow(w) : null);
    check('the shelf process is untouched by disabling the extension', shelfProcessAlive(shelfPid));
    // Reported for the comparison: with the extension off, the shelf window is
    // an ordinary application window to the shell.
    observe('with the extension disabled the shelf process is listed as a running application',
        shelfIsRunningApp(), 'It then has a dash icon and an Alt+Tab entry until the extension is enabled again.');
}
check('disabling removes the focus shortcut',
    enabledAtStart.shortcutModes !== 0 && disabledAtStart.shortcutModes === 0,
    [enabledAtStart.shortcutModes, disabledAtStart.shortcutModes]);
const cover = findWindow('Cover');
await key(Clutter.KEY_r, [Clutter.KEY_Super_L, Clutter.KEY_Shift_L]);
await sleep(400);
check('with the route disabled the shortcut does nothing', !cover.minimized);

// Repeated cycles, ending disabled. The baseline is taken here, after the key
// press above, which can itself make the shell build some of its own UI.
const beforeCycles = await snapshot();
observations.beforeCycles = beforeCycles;
const actorsPerCycle = [];
for (let i = 0; i < CYCLES; i++) {
    manager.enableExtension(uuid);
    await sleep(120);
    manager.disableExtension(uuid);
    await sleep(120);
    actorsPerCycle.push(actorsOutsideOverview());
}
await sleep(500);
const disabledAtEnd = await snapshot();
observations.disabledAtEnd = disabledAtEnd;
observations.actorsPerCycle = actorsPerCycle;
// This is the leak evidence: the count after every cycle equals the count
// before the first one.
check(`after each of ${CYCLES} enable/disable cycles the stage, outside the overview, holds the same number of actors as before`,
    disabledAtEnd.stageActors === beforeCycles.stageActors &&
    actorsPerCycle.every(n => n === beforeCycles.stageActors),
    [beforeCycles.stageActors, ...new Set(actorsPerCycle), disabledAtEnd.stageActors]);
check('and the focus shortcut is still removed', disabledAtEnd.shortcutModes === 0);
check('and the background group holds only wallpapers',
    disabledAtEnd.backgroundGroupChildren === disabledAtStart.backgroundGroupChildren);
const growthKb = disabledAtEnd.memory.pssKb - beforeCycles.memory.pssKb;
observations.shellPssGrowthKbOverCycles = growthKb;
observations.shellPssGrowthKbPerCycle = Math.round(growthKb / CYCLES * 10) / 10;
observe(`gnome-shell PSS growth over ${CYCLES} cycles, kB`, growthKb,
    'Headless nested shell after forced garbage collection. Whole-shell readings vary by about 3,000 kB ' +
    'between samples, so this run could only show a leak above roughly 100 kB per cycle.');
check('the extension raised no JavaScript errors', shellJsErrors().length === 0, shellJsErrors());

// Re-enable and confirm the route works again.
manager.enableExtension(uuid);
await sleep(600);
check('re-enabling draws the shelf again in the right layer', (() => {
    const order = paintOrder();
    return order.includes(name) && order.indexOf(name) > order.lastIndexOf('wallpaper') &&
        order.filter(a => a.startsWith('window:') && a !== name).every(a => order.indexOf(a) > order.indexOf(name));
})(), paintOrder());

// Lock and unlock. The shell disables every extension when the session mode
// becomes the unlock dialog and enables it again afterwards. This drives that
// mode change itself; the nested shell has no login manager to lock against.
{
    const typeOf = () => (ROUTE === 'window' ? TYPES[findWindow('Sill shelf').get_window_type()] : null);
    const stateOf = () => manager.lookup(uuid).state;
    const before = {state: stateOf(), type: typeOf()};
    Main.sessionMode.pushMode('unlock-dialog');
    await sleep(800);
    const locked = {state: stateOf(), type: typeOf(), drawnInShell: ROUTE === 'inshell' ? paintOrder().includes(name) : null,
        shortcutModes: Main.wm._allowedKeybindings['focus-shelf'] ?? 0};
    Main.sessionMode.popMode('unlock-dialog');
    await sleep(1000);
    await ensureDesktop();
    const order = paintOrder();
    const unlocked = {state: stateOf(), type: typeOf(), drawn: order.includes(name),
        belowWindows: order.filter(a => a.startsWith('window:') && a !== name).every(a => order.indexOf(a) > order.indexOf(name)),
        shortcutModes: Main.wm._allowedKeybindings['focus-shelf'] ?? 0, focus: global.display.focus_window?.title ?? null};
    observations.lock = {before, locked, unlocked};
    check('locking disables the extension and removes its shortcut',
        locked.state !== before.state && locked.shortcutModes === 0 &&
        (ROUTE === 'inshell' ? locked.drawnInShell === false : locked.type === 'normal'), {before, locked});
    check('unlocking brings the shelf back in the desktop layer with its shortcut',
        unlocked.state === before.state && unlocked.drawn && unlocked.belowWindows && unlocked.shortcutModes !== 0 &&
        (ROUTE === 'inshell' || unlocked.type === 'desktop'), unlocked);
    check('and the shelf does not hold the keyboard after unlocking', !shelfHasKeyboard(ROUTE), unlocked);
}

if (ROUTE === 'window') {
    // Crash isolation: kill the shelf process outright.
    const before = routeState(ROUTE).events.length;
    GLib.spawn_command_line_sync(`kill -9 ${shelfPid}`);
    await waitFor(() => !findWindow('Sill shelf'), 'the shelf window to go');
    await sleep(300);
    const after = routeState(ROUTE).events.slice(before).map(e => e.kind);
    check('killing the shelf process leaves the shell running and the extension notices',
        after.includes('shelf-window-gone') && !shelfProcessAlive(shelfPid), after);
    check('the other windows are unaffected', Boolean(findWindow('Aside')) && Boolean(findWindow('Cover')));

    // Start a new shelf process and expect it to be pinned again.
    const launcher = new Gio.SubprocessLauncher({flags: Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE});
    launcher.setenv('WAYLAND_DISPLAY', WAYLAND_NAME, true);
    launcher.setenv('GDK_BACKEND', 'wayland', true);
    launcher.setenv('GTK_A11Y', 'none', true);
    launcher.setenv('SILL_TESTWIN_LOG', clientLogPath, true);
    const proc = launcher.spawnv(['gjs', '-m', SHELF_CLIENT]);
    const w = await waitFor(() => findWindow('Sill shelf'), 'the new shelf window');
    await sleep(500);
    check('a restarted shelf process is pinned to the desktop layer again',
        TYPES[w.get_window_type()] === 'desktop' && LAYERS[w.get_layer()] === 'desktop' && w.get_pid() !== shelfPid,
        describeWindow(w));
    check('and does not take keyboard focus when it appears', global.display.focus_window !== w,
        global.display.focus_window?.title ?? null);
    observations.restartedShelfPid = w.get_pid();
}

return {route: ROUTE, checks, observations};
