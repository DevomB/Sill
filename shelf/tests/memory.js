// What each route costs in memory. ROUTE, OUT, WAYLAND_NAME and SHELF_CLIENT are
// defined by run.sh. Figures are PSS in kB from /proc/<pid>/smaps_rollup, read
// after forced garbage collection in the shell. PSS leaves out GPU buffers.
// This runs in the headless nested shell, not the real session.
const PAIRS = 8;
const uuid = ROUTES[ROUTE];
const manager = Main.extensionManager;
const observations = {route: ROUTE, pairs: PAIRS, shell: 'headless nested gnome-shell', unit: 'kB'};
await ensureDesktop();
Main.messageTray.getSources().forEach(source => source.destroy());
await sleep(1500);

const stats = values => {
    const sorted = [...values].sort((a, b) => a - b);
    const mean = values.reduce((a, b) => a + b, 0) / values.length;
    return {mean: Math.round(mean), median: sorted[Math.floor(sorted.length / 2)],
        min: sorted[0], max: sorted[sorted.length - 1], n: values.length, values};
};

function spawnShelf() {
    const launcher = new Gio.SubprocessLauncher({
        flags: Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE});
    launcher.setenv('WAYLAND_DISPLAY', WAYLAND_NAME, true);
    launcher.setenv('GDK_BACKEND', 'wayland', true);
    launcher.setenv('GTK_A11Y', 'none', true);
    launcher.setenv('SILL_TESTWIN_LOG', clientLogPath, true);
    return launcher.spawnv(['gjs', '-m', SHELF_CLIENT]);
}
async function killShelf() {
    const w = findWindow('Sill shelf');
    if (!w)
        return;
    GLib.spawn_command_line_sync(`kill ${w.get_pid()}`);
    await waitFor(() => !findWindow('Sill shelf'), 'the shelf window to go');
}

if (ROUTE === 'inshell') {
    // The shelf lives inside gnome-shell, so its cost is the difference
    // between two whole-shell readings: extension disabled, then enabled.
    const deltas = [], disabled = [], enabled = [];
    for (let i = 0; i < PAIRS; i++) {
        manager.disableExtension(uuid);
        await sleep(600);
        const off = await settledShellMemory();
        manager.enableExtension(uuid);
        await sleep(600);
        const on = await settledShellMemory();
        disabled.push(off.pssKb);
        enabled.push(on.pssKb);
        deltas.push(on.pssKb - off.pssKb);
    }
    observations.shellPssDisabled = stats(disabled);
    observations.shellPssEnabled = stats(enabled);
    observations.shelfShareOfShellPss = stats(deltas);
    observe('in-shell shelf: share of gnome-shell PSS, kB (median of paired differences)',
        observations.shelfShareOfShellPss.median, 'placeholder rows only; the real shelf adds text, state and a service client');
} else if (ROUTE === 'sill') {
    // The product shelf is its own Rust process, started and stopped by the
    // extension. Measure its PSS and what its window adds to gnome-shell.
    const shellDeltas = [], processPss = [], processAnon = [], processRss = [];
    const stopShelf = async () => {
        try {
            await waitFor(() => !findWindow('Sill shelf'), 'the product shelf to stop', 5000);
        } catch (e) { /* reported by the next wait if it never comes back */ }
        await sleep(500);
    };
    for (let i = 0; i < PAIRS; i++) {
        manager.disableExtension(uuid);
        await stopShelf();
        const off = await settledShellMemory();
        manager.enableExtension(uuid);
        const w = await waitFor(() => findWindow('Sill shelf'), 'the product shelf window', 6000);
        await sleep(1500);
        const on = await settledShellMemory();
        const proc = processMemory(w.get_pid());
        shellDeltas.push(on.pssKb - off.pssKb);
        processPss.push(proc.pssKb);
        processAnon.push(proc.pssAnonKb);
        processRss.push(proc.rssKb);
    }
    observations.shelfProcessPss = stats(processPss);
    observations.shelfProcessPssAnon = stats(processAnon);
    observations.shelfProcessRss = stats(processRss);
    observations.shellPssDeltaForWindow = stats(shellDeltas);
    observations.note = 'The product shelf is the Rust app/shelf binary; shell delta includes the extension and its window.';
    observe('product shelf: its own process PSS, kB (median)', observations.shelfProcessPss.median,
        'Rust app/shelf under GTK4 with no service connection');
    observe('product shelf: extra gnome-shell PSS while the extension and window exist, kB (median)',
        observations.shellPssDeltaForWindow.median, 'extension plus the shelf window actor and surface');
} else {
    // Three states: (a) no shelf process, (b) shelf process running and pinned.
    // The shelf's cost is its own process plus what the shell holds for its window.
    const shellDeltas = [], processPss = [], processAnon = [], processRss = [];
    for (let i = 0; i < PAIRS; i++) {
        await killShelf();
        await sleep(600);
        const off = await settledShellMemory();
        spawnShelf();
        const w = await waitFor(() => findWindow('Sill shelf'), 'the shelf window');
        await sleep(1500);
        const on = await settledShellMemory();
        const proc = processMemory(w.get_pid());
        shellDeltas.push(on.pssKb - off.pssKb);
        processPss.push(proc.pssKb);
        processAnon.push(proc.pssAnonKb);
        processRss.push(proc.rssKb);
    }
    observations.shelfProcessPss = stats(processPss);
    observations.shelfProcessPssAnon = stats(processAnon);
    observations.shelfProcessRss = stats(processRss);
    observations.shellPssDeltaForWindow = stats(shellDeltas);
    observations.note = 'The shelf process here is GJS standing in for the Rust application.';
    observe('pinned-window shelf: its own process PSS, kB (median)', observations.shelfProcessPss.median,
        'GJS stand-in; includes the GJS runtime, which a Rust binary would not carry');
    observe('pinned-window shelf: extra gnome-shell PSS while the window exists, kB (median)',
        observations.shellPssDeltaForWindow.median, 'window actor, surface and the extension state');
    // The placement extension on its own.
    await killShelf();
    const extDeltas = [];
    for (let i = 0; i < PAIRS; i++) {
        manager.disableExtension(uuid);
        await sleep(400);
        const off = await settledShellMemory();
        manager.enableExtension(uuid);
        await sleep(400);
        const on = await settledShellMemory();
        extDeltas.push(on.pssKb - off.pssKb);
    }
    observations.placementExtensionShareOfShellPss = stats(extDeltas);
    observe('pinned-window shelf: the placement extension alone, share of gnome-shell PSS, kB (median)',
        observations.placementExtensionShareOfShellPss.median);
}
check('the extension raised no JavaScript errors', shellJsErrors().length === 0, shellJsErrors());
return {route: ROUTE, checks, observations};
