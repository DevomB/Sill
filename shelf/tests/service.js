// The shelf against the service contract over the session bus, on the
// transport the contract proposes. ROUTE, OUT, WAYLAND_NAME and SERVICE_SPIKE
// are defined by run.sh. The service is Agent A's replay of the golden vectors
// (service/spike/serve_dbus.py --replay), and for the bad-response cases a
// stand-in owned by this test.
const out = `${OUT}/${ROUTE}`;
const observations = {};
const pickAt = pick;
const NAME = 'invalid.sill.Sill.Service.DevB';
const PATH = '/invalid/sill/Sill/Service';
const IFACE = 'invalid.sill.Sill.Service1';
const PENDING = 'a written selection is waiting to be committed';
await ensureDesktop();
Main.messageTray.getSources().forEach(source => source.destroy());

// Keep the test windows clear of the shelf.
const aside = await waitFor(() => findWindow('Aside'), 'the Aside window');
const cover = await waitFor(() => findWindow('Cover'), 'the Cover window');
aside.move_frame(true, 120, 120);
cover.move_frame(true, 120, 700);
await sleep(300);
const rect = shelfRect(ROUTE);
const away = () => moveTo(60, 60);
const ontoShelf = () => moveTo(rect.x + rect.w / 2, rect.y + 20);

// What the shelf reported, whichever route drew it.
const events = kind => (ROUTE === 'inshell'
    ? routeState(ROUTE).events.filter(e => e.kind === kind)
    : clientLog().filter(e => e.win === 'Shelf' && e.ev === kind));
const last = kind => events(kind).at(-1) ?? null;
// waitFor, but a timeout says what the shelf did report.
async function reported(predicate, what, timeout = 5000) {
    try {
        return await waitFor(predicate, what, timeout);
    } catch (e) {
        const recent = ['shelf-shown', 'shelf-load-failed', 'shelf-commit-failed'].flatMap(events).slice(-4);
        throw new Error(`${e.message}; the shelf last reported ${JSON.stringify(recent)}`);
    }
}
async function next(kind, action, what = kind, timeout = 5000) {
    const before = events(kind).length;
    await action();
    await reported(() => events(kind).length > before, what, timeout);
    await sleep(250);   // let a re-read triggered by the same change land too
    return last(kind);
}
// The service as another client (the reader) would call it.
function call(method, params = {}, flags = Gio.DBusCallFlags.NO_AUTO_START, timeout = 2000) {
    return new Promise((resolve, reject) => Gio.DBus.session.call(NAME, PATH, IFACE, 'Call',
        new GLib.Variant('(s)', [JSON.stringify({v: 1, id: 0, method, params})]),
        new GLib.VariantType('(s)'), flags, timeout, null, (bus, result) => {
            try {
                resolve(JSON.parse(bus.call_finish(result).deepUnpack()[0]));
            } catch (e) {
                reject(e);
            }
        }));
}
const marker = `${GLib.getenv('XDG_RUNTIME_DIR')}/service-activated`;
const activated = () => GLib.file_test(marker, GLib.FileTest.EXISTS);
function startService() {
    const launcher = new Gio.SubprocessLauncher({
        flags: Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE});
    launcher.setenv('SILL_PROFILE', 'dev-b', true);
    launcher.setenv('PYTHONDONTWRITEBYTECODE', '1', true);
    return launcher.spawnv(['python3', '-W', 'ignore', SERVICE_SPIKE, '--replay']);
}
// Stage coordinates of a shelf button.
function button(label) {
    if (ROUTE === 'inshell') {
        const find = a => (a instanceof St.Button && a.label === label && a.visible) ? a
            : a.get_children().map(find).find(Boolean);
        const found = find(routeState(ROUTE)._plate);
        const [x, y] = found.get_transformed_position();
        const [w, h] = found.get_transformed_size();
        return [Math.round(x + w / 2), Math.round(y + h / 2)];
    }
    const key = {'Read': 'read', 'Show it': 'showIt', 'Keep': 'keep', 'Kept': 'keep',
        'Refresh': 'refresh', 'Hide': 'hide', 'More': 'more', 'Less': 'less', 'Undo': 'undo'}[label];
    const layout = clientLog().filter(e => e.win === 'Shelf' && e.ev === 'layout').pop();
    const target = layout?.[key] ?? layout?.buttons?.[label];
    if (!target)
        throw new Error(`no visible ${label} button in layout ${JSON.stringify(layout?.buttons ?? {})}`);
    const frame = findWindow('Sill shelf').get_frame_rect();
    return [frame.x + target[0], frame.y + target[1]];
}

// --- 1. No service --------------------------------------------------------
await away();
check('with no service the shelf is drawn and has read nothing',
    paintOrder().includes(shelfName(ROUTE)) && events('service-unavailable').length >= 1 &&
    events('shelf-shown').length === 0, {unavailable: events('service-unavailable').length});
check('the shelf running with no service has not started it', !activated());
const refused = await call('shelf.get').then(() => null, e => e.message);
check('a call with auto-start off fails and starts nothing', refused !== null && !activated(), refused);
await call('shelf.get', {}, Gio.DBusCallFlags.NONE, 3000).catch(() => null);
await sleep(300);
check('control: the same call with auto-start on would have started the service', activated());
GLib.unlink(marker);

// --- 2. The service appears -----------------------------------------------
let service = startService();
let shown = await next('shelf-shown', async () => {}, 'the shelf to read the selection', 10000);
observations.firstRead = shown;
check('when the service appears the shelf reads and draws the selection',
    shown.state === 'up_to_date' && shown.rows === 5 && shown.written === 5 &&
    shown.first === 'Fixture rewritten headline 0' && shown.selection === 's_fixture0001', shown);
check('the document is inside the shelf bound of 131072 bytes', shown.bytes > 0 && shown.bytes <= 131072, shown.bytes);
if (ROUTE === 'inshell') {
    const row = routeState(ROUTE)._rows[0];
    check('the row on screen carries the headline and source from the document',
        row._sillHeadline.text === 'Fixture rewritten headline 0' && row._sillMeta.text.includes('Fixture Source'),
        [row._sillMeta.text, row._sillHeadline.text]);
}
await screenshot(`${out}-service-01-selection.png`);

if (ROUTE === 'sill') {
    const meta = (await call('shelf.get')).result.selection.rows[0];
    observations.firstRow = meta;
    check('the first shelf row reports its reason and written tags',
        shown.first === 'Fixture rewritten headline 0' &&
        shown.rowTags?.[0]?.includes('Kept') === meta.state.kept, shown);
}

if (ROUTE === 'sill') {
    // A real selection: disclosure, actions, feedback, keep, hide and refresh.
    const disc = await waitFor(() => {
        const e = clientLog().filter(x => x.win === 'Shelf' && x.ev === 'layout').pop();
        return e?.rows?.[0]?.disc ? e : null;
    }, 'the first row disclosure');
    const frame = findWindow('Sill shelf').get_frame_rect();
    await click(frame.x + disc.rows[0].disc[0], frame.y + disc.rows[0].disc[1]);
    await reported(() => clientLog().filter(e => e.win === 'Shelf' && e.ev === 'layout').pop()?.open === 0,
        'the row disclosure to open');
    const opened = clientLog().filter(e => e.win === 'Shelf' && e.ev === 'layout').pop();
    check('clicking a row disclosure opens its quick summary', opened.open === 0 &&
        clientLog().filter(e => e.win === 'Shelf' && e.ev === 'drawn').pop()?.openKind === 'quick_summary',
        {open: opened.open, drawn: clientLog().filter(e => e.win === 'Shelf' && e.ev === 'drawn').pop()});
    const more = await waitFor(() => button('More'), 'the More control');
    const frameFor = () => findWindow('Sill shelf').get_frame_rect();
    const moreFrame = frameFor();
    observations.more = {button: more, frame: [moreFrame.x, moreFrame.y], hit: pickAt(...more)};
    await click(...more);
    const chips = await waitFor(() => {
        const e = clientLog().filter(x => x.win === 'Shelf' && x.ev === 'layout' && x.open === 0 && x.buttons && Object.keys(x.buttons).length > 12).pop();
        return e?.buttons && Object.keys(e.buttons).some(k => /subject|topic|source|difficulty/i.test(k)) ? e : null;
    }, 'the feedback chooser');
    check('More opens the feedback chooser without sending a note yet', events('feedback-asked').length === 0,
        chips?.buttons);
    const chipLabels = Object.keys(chips?.buttons ?? {});
    check('the feedback chooser has a chip control',
        ['Fixture topic', 'Fixture subject', 'Fixture Source', 'This difficulty'].every(label => chipLabels.includes(label)),
        chips?.buttons);
    check('the feedback chooser shows the source chip without sending it',
        chipLabels.includes('Fixture Source'), chips?.buttons);
    await screenshot(`${out}-service-06-feedback.png`);
    const firstRow = (await call('shelf.get')).result.selection.rows[0];
    const before = call('feedback.add', {article_id: firstRow.article_id, direction: 'more', scope: 'topic'});
    const pick = Object.entries(chips?.buttons ?? {}).find(([k]) => /^(Fixture topic|Fixture subject|This difficulty)$/i.test(k));
    check('the feedback chooser exposes a clickable chip', Boolean(pick), chips?.buttons);
    if (pick) {
        const currentFrame = frameFor();
        const target = [currentFrame.x + pick[1][0], currentFrame.y + pick[1][1]];
        observations.feedbackChip = {label: pick[0], target, frame: [currentFrame.x, currentFrame.y],
            hit: pickAt(...target), buttons: chips.buttons};
        await click(...target);
    }
    await reported(() => events('feedback-asked').length > 0, 'the feedback request').catch(e => {
        throw new Error(`${e.message}; more=${JSON.stringify(observations.more)}; chip=${JSON.stringify(observations.feedbackChip)}`);
    });
    await reported(() => events('feedback-result').length > 0, 'the feedback confirmation');
    check('the feedback chooser sends More and shows Noted', events('feedback-asked').at(-1)?.chip?.length > 0 &&
        events('feedback-result').at(-1)?.confirmation?.includes('more'), events('feedback-result').at(-1));
    await before;
    const keep = await waitFor(() => button('Keep'), 'the Keep control');
    await click(...keep);
    await reported(() => events('keep-asked').length > 0, 'the Keep request');
    await reported(() => events('keep-result').length > 0, 'the Keep result');
    check('Keep asks the service to keep the open row', events('keep-result').at(-1)?.kept === true,
        events('keep-result').at(-1));
    const kept = await waitFor(() => button('Kept'), 'the Kept state');
    check('Keep toggles the button to Kept', Boolean(kept));
    await screenshot(`${out}-service-07-kept.png`);
    const hide = await waitFor(() => button('Hide'), 'the Hide control');
    await click(...hide);
    await reported(() => events('hide-asked').length > 0, 'the Hide request');
    await reported(() => events('hide-result').length > 0, 'the Hide result');
    check('Hide asks the service to hide the open row', events('hide-result').at(-1)?.hidden === true,
        events('hide-result').at(-1));
    const refresh = await waitFor(() => button('Refresh'), 'the Refresh control');
    await click(...refresh);
    await reported(() => events('different-asked').length > 0, 'the Refresh request');
    check('Refresh calls shelf.different', events('different-asked').length > 0);
    await key(Clutter.KEY_Escape);
    await reported(() => {
        const e = clientLog().filter(x => x.win === 'Shelf' && x.ev === 'layout').pop();
        return e && e.open === null;
    }, 'the row disclosure to close');
    global.stage.set_key_focus(null);
    global.display.focus_default_window(global.get_current_time());
    await sleep(200);
    await away();
    await sleep(300);
}

// --- 3. Every shelf state the vectors carry --------------------------------
const states = [
    ['first launch, nothing cached', {state: 'first_launch', rows: 0, written: 0}],
    ["summaries off: only the source's words", {state: 'summaries_off', rows: 5, written: 0, first: 'Fixture original headline 0'}],
    ['some rows still preparing', {state: 'preparing', rows: 5, written: 2}],
    ['limit reached', {state: 'processing_limit', rows: 5, written: 5}],
    ['no new articles', {state: 'no_new_articles', rows: 5, written: 5}],
    ['offline', {state: 'offline', rows: 5, written: 5}],
    ['the update did not finish', {state: 'update_failed', rows: 5, written: 5}],
    ['first launch with no connection', {state: 'first_launch_offline', rows: 0, written: 0}],
    ['up to date', {state: 'up_to_date', rows: 5, written: 5}],
];
observations.states = {};
for (const [name, expect] of states) {
    shown = await next('shelf-shown', () => call('spike.state', {name}), `the shelf to show "${name}"`);
    observations.states[name] = shown;
    check(`a change event makes the shelf re-read: ${name}`,
        Object.entries(expect).every(([k, v]) => shown[k] === v), shown);
}

// --- 4. A change made by another client ------------------------------------
// The fixture selection already has kept rows, so count from where it stands.
const keptBefore = shown.kept;
shown = await next('shelf-shown', () => call('article.set', {id: 'a_fixture0000', kept: true}), 'the kept row');
check('an article kept in another client shows as kept on the shelf', shown.kept === keptBefore + 1, shown);
shown = await next('shelf-shown', () => call('article.set', {id: 'a_fixture0000', kept: false}), 'the row not kept');
check('and no longer kept after the other client undoes it', shown.kept === keptBefore, shown);

// --- 5. A written selection arrives while the shelf is not in use ----------
await away();
await next('shelf-shown', () => call('spike.state', {name: PENDING}), 'the pending selection');
shown = await reported(() => {
    const e = last('shelf-shown');
    return e.selection === 's_fixture0002' && e.pending === null ? e : null;
}, 'the shelf to commit');
let served = (await call('shelf.get')).result;
observations.committedWhenIdle = shown;
check('not in use: the shelf commits the waiting selection itself and shows it',
    shown.selection === 's_fixture0002' && served.pending === null && served.selection.id === 's_fixture0002',
    {shown, servedPending: served.pending});

// --- 6. A written selection arrives while the pointer is on the shelf ------
await next('shelf-shown', () => call('spike.state', {name: 'up to date'}), 'the first selection again');
await ontoShelf();
await sleep(200);
shown = await next('shelf-shown', () => call('spike.state', {name: PENDING}), 'the pending selection');
await sleep(600);
shown = last('shelf-shown');
served = (await call('shelf.get')).result;
check('pointer on the shelf: the waiting selection is held and the rows do not change',
    shown.held === true && shown.commits === false && shown.selection === 's_fixture0001' &&
    served.pending?.selection_id === 's_fixture0002', {shown, servedPending: served.pending});
await screenshot(`${out}-service-02-held.png`);
await away();
await sleep(800);
served = (await call('shelf.get')).result;
check('it stays held after the pointer leaves', last('shelf-shown').selection === 's_fixture0001' &&
    served.pending?.selection_id === 's_fixture0002', last('shelf-shown'));
const showIt = await waitFor(() => { try { return button('Show it'); } catch (e) { return null; } }, 'the Show it button');
await click(...showIt);
shown = await reported(() => {
    const e = last('shelf-shown');
    return e.selection === 's_fixture0002' && e.pending === null ? e : null;
}, 'the shelf to commit when asked');
check('"Show it" commits it', shown.selection === 's_fixture0002' && shown.held === false, shown);
if (ROUTE === 'inshell') {
    global.stage.set_key_focus(null);
    global.display.focus_default_window(global.get_current_time());
}
await away();

// --- 7. The reader is told the selection and the article -------------------
const read = button('Read');
await click(...read);
const readerTitle = ROUTE === 'sill' ? 'Sill' : 'Sill reader';
const reader = await waitFor(() => findWindow(readerTitle), 'the reader window', 10000);
await sleep(500);
const presented = ROUTE === 'sill'
    ? {selection: last('reader-asked')?.selection, article: last('reader-asked')?.article,
       opened: events('reader-opened').length > 0}
    : clientLog().filter(e => e.win === 'Reader' && e.ev === 'presented').pop();
observations.readerAsked = presented;
check('the reader is opened with the selection id and the article id',
    presented?.selection === 's_fixture0002' && /^a_fixture\d+$/.test(presented?.article ?? '') &&
    (ROUTE !== 'sill' || presented.opened), presented);
reader.delete(global.get_current_time());
await waitFor(() => !findWindow(readerTitle), 'the reader window to close');

// --- 8. The service stops and comes back -----------------------------------
const drawn = () => (ROUTE === 'inshell' ? {
    rowsVisible: routeState(ROUTE)._rows.filter(r => r.visible).length,
    first: routeState(ROUTE)._rows[0]._sillHeadline.text,
    footer: routeState(ROUTE)._footer.text,
} : null);
await next('service-unavailable', async () => service.send_signal(15), 'the shelf to notice the service stopped');
observations.afterStop = drawn();
check('the service stopping leaves the shell running and the shelf drawn',
    paintOrder().includes(shelfName(ROUTE)) && shellJsErrors().length === 0, shellJsErrors());
if (ROUTE === 'inshell') {
    const d = drawn();
    check('the shelf keeps the last selection it read and says the service is not running',
        d.rowsVisible === 5 && d.first.startsWith('Fixture') && d.footer.includes('not running'), d);
}
await screenshot(`${out}-service-03-stopped.png`);
check('the shelf did not try to start it again', !activated());
service = startService();
shown = await next('shelf-shown', async () => {}, 'the shelf to read again', 10000);
const availableBefore = events('service-available').length;
check('when the service returns the shelf reads again by the same path', shown.method === 'shelf.get' &&
    shown.rows === 5 && availableBefore >= 2, shown);

// --- 9. A service that stops answering --------------------------------------
// In-shell only: the client runs inside the compositor, so a stalled service
// must cost it nothing but a failed read.
if (ROUTE === 'inshell') {
    const pid = Number(service.get_identifier());
    GLib.spawn_command_line_sync(`kill -STOP ${pid}`);
    let longest = 0, previous = now();
    const ticker = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 10, () => {
        const t = now();
        longest = Math.max(longest, (t - previous) / 1000);
        previous = t;
        return GLib.SOURCE_CONTINUE;
    });
    const started = now();
    const failed = await next('shelf-load-failed', async () => routeState(ROUTE)._controller.load(),
        'the stalled read to give up', 6000);
    GLib.source_remove(ticker);
    GLib.spawn_command_line_sync(`kill -CONT ${pid}`);
    observations.stalled = {failed, gaveUpAfterMs: Math.round((now() - started) / 1000), longestLoopGapMs: Math.round(longest)};
    check('a stalled service: the read gives up at its timeout', failed.code === 'transport', observations.stalled);
    check('and the shell main loop kept turning meanwhile', longest < 100, observations.stalled);
    await sleep(500);
}

// --- 10. Responses a shelf must refuse --------------------------------------
// The replay only serves valid documents, so this test owns the name itself.
const good = (await call('shelf.get')).result;
service.send_signal(15);
await waitFor(() => events('service-unavailable').length >= 3 || !last('service-available'), 'the replay to stop', 5000).catch(() => null);
await sleep(500);
let reply = () => JSON.stringify({v: 1, id: 0, ok: true, rev: 1, result: good});
let helloProfile = 'dev-b';
const fake = Gio.DBusExportedObject.wrapJSObject(`<node><interface name="${IFACE}">
    <method name="Call"><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
    <signal name="Changed"><arg type="t"/><arg type="s"/></signal></interface></node>`, {
    Call(request) {
        const {id, method} = JSON.parse(request);
        if (method === 'service.hello')
            return JSON.stringify({v: 1, id, ok: true, rev: 1, result: {contract: 1, service: '0.0.0-test', profile: helloProfile}});
        return reply(method).replace('"id":0', `"id":${JSON.stringify(id)}`);
    },
});
fake.export(Gio.DBus.session, PATH);
const owner = Gio.bus_own_name_on_connection(Gio.DBus.session, NAME, Gio.BusNameOwnerFlags.NONE, null, null);
let rev = 1;
const announce = async () => fake.emit_signal('Changed',
    new GLib.Variant('(ts)', [++rev, JSON.stringify({v: 1, event: 'changed', rev, topics: ['shelf']})]));
shown = await next('shelf-shown', async () => {}, 'the shelf to read from the stand-in', 10000);
check('setup: the stand-in service is read like the real one', shown.rows === 5, shown);

const envelope = result => JSON.stringify({v: 1, id: 0, ok: true, rev, result});
const mutate = change => {
    const doc = JSON.parse(JSON.stringify(good));
    change(doc);
    return doc;
};
const refusals = [
    ['larger than the shelf bound of 131072 bytes', () => envelope(good) + ' '.repeat(131072), 'too_large'],
    ['not JSON', () => 'not json {', 'bad_response'],
    ['another contract version', () => JSON.stringify({v: 2, id: 0, ok: true, rev, result: good}), 'unsupported_version'],
    ['an error envelope', () => JSON.stringify({v: 1, id: 0, ok: false, error: {code: 'busy', message: 'x'}}), 'busy'],
    ['a row with no source headline', () => envelope(mutate(d => delete d.selection.rows[2].headline_original)), 'bad_document'],
    ['nine rows', () => envelope(mutate(d => {
        while (d.selection.rows.length < 9)
            d.selection.rows.push(d.selection.rows[0]);
    })), 'bad_document'],
    ['an unknown status', () => envelope(mutate(d => { d.status.state = 'exploded'; })), 'bad_document'],
    ['a selection that is a string', () => envelope(mutate(d => { d.selection = 'x'; })), 'bad_document'],
    ['ok with no result', () => JSON.stringify({v: 1, id: 0, ok: true, rev, result: null}), 'bad_response'],
    ['a rewritten headline with no summary', () => envelope(mutate(d => { d.selection.rows[1].summary = null; })), 'bad_document'],
    ['a headline longer than the schema allows', () => envelope(mutate(d => { d.selection.rows[0].headline_original = 'x'.repeat(301); })), 'bad_document'],
];
observations.refusals = {};
for (const [name, body, code] of refusals) {
    reply = body;
    const shownBefore = events('shelf-shown').length;
    const failed = await next('shelf-load-failed', announce, `the shelf to refuse ${name}`);
    observations.refusals[name] = failed.code;
    check(`refused without drawing: ${name}`, failed.code === code && events('shelf-shown').length === shownBefore &&
        shellJsErrors().length === 0, {failed, errors: shellJsErrors()});
}
if (ROUTE === 'inshell') {
    const d = drawn();
    check('after every refusal the last good selection is still on screen',
        d.rowsVisible === 5 && d.first.startsWith('Fixture'), d);
}
// Text is drawn as text. Markup in a headline is not interpreted.
const hostile = '<b>bold</b> &amp; <span size="90000">big</span> <a href="x">link</a>';
reply = () => envelope(mutate(d => { d.selection.rows[0].headline_rewritten = hostile; }));
shown = await next('shelf-shown', announce, 'the row with markup in it');
check('markup in a headline reaches the row as plain characters', shown.first === hostile, shown.first);
if (ROUTE === 'inshell') {
    const label = routeState(ROUTE)._rows[0]._sillHeadline;
    check('and the label does not interpret it', label.text === hostile && label.clutter_text.use_markup === false,
        [label.text, label.clutter_text.use_markup]);
}
await screenshot(`${out}-service-04-markup-as-text.png`);

// A field the shelf does not know is ignored and the rest is drawn (contract, Changing the contract).
reply = () => envelope(mutate(d => {
    d.added_later = {anything: [1, 2]};
    d.selection.rows[0].added_later = 'x';
    d.selection.rows[0].headline_rewritten = 'Drawn beside a field from a later revision';
}));
shown = await next('shelf-shown', announce, 'the document with fields from a later revision');
check('a field the shelf does not know is ignored and the document is drawn',
    shown.first === 'Drawn beside a field from a later revision' && shown.rows === 5, shown);

// A selection holds three to eight articles (the brief). Both ends are drawn in full.
for (const size of [3, 8]) {
    reply = () => envelope(mutate(d => {
        d.selection.rows = Array.from({length: size},
            (_, i) => ({...d.selection.rows[i % 5], position: i, article_id: `a_size${size}row${i}`}));
    }));
    shown = await next('shelf-shown', announce, `a selection of ${size} articles`);
    await sleep(300);
    const visible = ROUTE === 'inshell' ? drawn().rowsVisible
        : clientLog().filter(e => e.win === 'Shelf' && e.ev === 'drawn').pop()?.rowsVisible;
    check(`a selection of ${size} articles is drawn in full`, shown.rows === size && visible === size, {rows: shown.rows, visible});
    await screenshot(`${out}-service-05-${size}-rows.png`);
}
reply = () => envelope(good);
await next('shelf-shown', announce, 'the fixture selection again');

// A commit that fails must not leave the waiting selection neither shown nor offered.
const showItOffered = () => (ROUTE === 'inshell' ? routeState(ROUTE)._showIt.visible
    : clientLog().filter(e => e.win === 'Shelf' && e.ev === 'layout').pop()?.showIt != null);
const waiting = mutate(d => {
    d.status.state = 'new_selection_ready';
    d.pending = {selection_id: 's_fixture0009', ready_at: '2026-11-15T18:10:00Z'};
});
reply = method => (method === 'shelf.commit'
    ? JSON.stringify({v: 1, id: 0, ok: false, error: {code: 'busy', message: 'x'}}) : envelope(waiting));
global.stage.set_key_focus(null);
global.display.focus_default_window(global.get_current_time());
await sleep(200);
await away();
const commitFailed = await next('shelf-commit-failed', announce, 'the commit to fail');
await reported(showItOffered, 'Show it to be offered after the failed commit').catch(() => null);
check('a commit that fails leaves the waiting selection held and offered',
    commitFailed.code === 'busy' && showItOffered(), {commitFailed, offered: showItOffered()});

// The hello answer names the service's profile. Another profile's service is not read.
Gio.bus_unown_name(owner);
await next('service-unavailable', async () => {}, 'the stand-in to go').catch(() => null);
helloProfile = 'dev-a';
reply = () => envelope(good);
const shownBeforeOther = events('shelf-shown').length;
const other = Gio.bus_own_name_on_connection(Gio.DBus.session, NAME, Gio.BusNameOwnerFlags.NONE, null, null);
const wrongProfile = await next('shelf-load-failed', async () => {}, 'the shelf to refuse the other profile');
check("a service that answers hello with another profile is not read",
    wrongProfile.code === 'wrong_profile' && events('shelf-shown').length === shownBeforeOther, wrongProfile);
Gio.bus_unown_name(other);
fake.unexport();
await sleep(300);

check('no extension error was raised during the whole run', shellJsErrors().length === 0, shellJsErrors());
return {route: ROUTE, checks, observations};
