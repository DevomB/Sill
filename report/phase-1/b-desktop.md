# Phase 1, Agent B: the desktop side

What the shelf routes and the Rust application were found to do on GNOME 50, for the user's architecture decision. The service side is in `a-service.md`, and what the two workers agreed is in `joint.md`. Requirements are in `PRODUCT_BRIEF.md` and are not repeated here.

Everything below was run in an isolated headless GNOME Shell (`shelf/dev/nested.sh`). Nothing has been loaded into the live session, so the gate item "layering demonstrated on the real desktop" is still open and needs the user's go-ahead.

The user has since chosen the pinned window; the decision is in `PRODUCT_BRIEF.md` under Architecture. The comparison below is kept as it was written for that decision.

## What I recommend

1. **The shelf as a pinned GTK window**, in its own Rust process, with a small extension that only places it. Mutter has no layer-shell. An X11 window can put itself in the desktop layer with no extension, but then nothing can refuse it the keyboard, so every route that meets the brief needs an extension, and the choice is how much code runs inside GNOME Shell. With the pinned window, nothing that reads article text or talks to the service runs in the compositor, the shelf shares its toolkit and contract code with the reader, and it costs about 20 MB more than drawing the shelf inside the shell. The comparison on the brief's five criteria is under Shelf routes. The user decides.
2. **The reader as native GTK widgets, one label per block.** A term is a link inside the label, and the margin note sits in a grid column beside the block. This gave wrapping, selection, keyboard focus on each term and an accessible text tree without a web view. The design's dotted underline is the one thing drawn by hand.
3. **One application process for the reader, the library and settings**, started by D-Bus activation. All three windows open cost 48 MB.
4. **The Cairo renderer for the shelf window** if the pinned window is chosen. The shelf is small and mostly still, and with Cairo its process is 11 MB whatever the state of the shader cache, against 23 MB warm and 71 MB after a cold start with GTK's default. It was selected with the `GSK_RENDERER` environment variable, which GTK documents as a debugging setting; GTK has no call that gives one window a renderer. The product would set the variable in the shelf's own process before GTK starts, which a separate shelf process allows without touching the reader. If a later GTK drops the variable, the shelf falls back to the default renderer and its cold cost. How Cairo draws the shelf on real hardware and at scale 2 is not verified.

## Not verified, and why

- **The live session.** Every figure and every layering result comes from a headless nested shell with one virtual 1920x1200 monitor at scale 1. The real desktop needs the user's go-ahead and a logout.
- **A second monitor, a scale other than 1, and touch.** The nested shell has none of them. The pinned-window extension tells a click from a default focus change by the pointer's button state, which a touch does not set.
- **A screen reader reading the reader.** The accessibility tree and the keyboard path are checked. Orca was not run.
- **The design's fonts.** IBM Plex and Newsreader are not installed, so line heights and widths are not the design's.
- **A long article.** The reader was measured on the fixture article, which has every block type and about fifteen blocks.
- **Memory held by the GPU.** PSS does not count it.
- **The Cairo renderer outside the nested shell.** It was measured and drawn headless at scale 1. Its text and rounded corners on a real monitor and at scale 2 have not been looked at, and it is selected by a variable GTK documents for debugging.
- **Five contract calls.** Neither shelf spike calls `shelf.mark_seen`, `shelf.different` (Refresh), `feedback.add`, `feedback.undo` or `article.set`; they call only `service.hello`, `shelf.get` and `shelf.commit`. For `shelf.mark_seen` on the pinned window there is a trap: it must follow the pointer entering or keyboard focus the user asked for, as the extension confirms it, and not GTK's `is-active`, which turns true for a moment when Mutter hands the window default focus.
- **The pinned shelf when its extension is missing.** The spike hands the window back as an ordinary one. The product needs the shelf to show nothing until the extension is there. A way to get that is proposed under What else differed, and it is not built.
- **The library and settings.** Both are shells with placeholder rows, built to measure what the windows cost and to prove the actions that open them.
- **The wait before a row's text changes.** The package has a row change from the publisher's headline to the rewritten one only while the shelf is not in use. The spikes redraw a row as soon as its text arrives. The real shelf must hold the change, as it already holds a new selection.
- **Text lengths in the Rust decoder, and `why.code`.** The Rust client bounds a reply's size but not each string, and does not read the why line. Both are phase 2 work.

## Shelf routes

Three routes were built as throwaway spikes and tested with the same suites.

- **In-shell.** The shelf is drawn by an extension as shell actors in the background group, above the wallpaper and below the window layer. All shelf code runs inside GNOME Shell, in GJS.
- **Pinned window.** The shelf is a GTK4 window in its own process. An extension of 177 lines sets its window type to desktop, which is a real Mutter layer below every ordinary window, places it, and refuses keyboard focus the user did not ask for.
- **Xwayland.** An X11 window may declare the desktop type itself, so no extension is needed for layering. It is not a candidate; see the end of this section.

### On the brief's five criteria

| Criterion | In-shell | Pinned window |
| --- | --- | --- |
| Memory | Below what can be measured: the shell's PSS with and without it differs by less than the 3 MB spread between readings | The shelf process: 21.2 to 23.2 MB warm, 70.3 to 70.7 MB after a cold start, 10.7 to 11.3 MB with Cairo. The extension and the extra window add nothing measurable to the shell |
| Cleanup | Disabling destroys the actors and the shortcut. Over 30 enable and disable cycles the shell's actor count returned to the same number every time. Anything a later version forgets to release stays in the shell until logout | Ending the process frees everything it had. The extension holds a few signal connections and one shortcut, all released on disable; same 30 cycles, same count each time |
| Crash isolation | None. A hang in shelf code freezes the desktop, a leak grows the shell, and the 64 kB bound on a shelf document is checked only after the shell has already received it | A crash or hang in the shelf leaves the shell untouched. When the test killed the shelf process and started another, the extension pinned the new window |
| Breakage on a GNOME upgrade | All shelf drawing depends on shell internals (St, Clutter, and one private field, `_backgroundGroup`). Each GNOME release needs a retest, and a break takes the whole shelf with it | The same retest, on a much smaller surface: one call, `Meta.Window.set_type`, plus focus signals and a shortcut. If the extension is off, the shelf is absent but the application still works |
| Portability | GNOME only. None of the shelf's interface could be reused elsewhere | The shelf's interface is ordinary GTK. On a desktop with layer-shell only the pinning would differ |

### What else differed

| Finding | In-shell | Pinned window |
| --- | --- | --- |
| Switching workspace | The shelf vanishes for about a quarter of a second. The shell covers the window layer with an animation layer and does not copy background actors into it | Stays visible. The shell copies desktop-layer windows into the animation |
| Minimizing the last window | Nothing happens to the shelf | Mutter gives the shelf window focus for a moment and the extension takes it back. A key pressed afterwards reaches nothing, as it should |
| The extension is disabled or missing | The shelf is absent | In the spike the shelf becomes an ordinary window with a dash icon and an Alt+Tab entry. The product must not show a window until the extension answers |
| The lock screen | The shell disables extensions while locked, so nothing is drawn and the shortcut is gone. Both return on unlock, below the windows | The same, tested the same way |
| Languages | A second client of the contract in GJS, beside the Rust one. It exists: 351 lines without any toolkit code, tested against the same vectors | One Rust client for the shelf and the application. The extension does not talk to the service |
| Who starts it | The shell loads it at login once the user has enabled the extension | Proposed: the extension asks D-Bus to start the shelf when it is enabled and asks it to quit when disabled. Enabling the extension is then the one opt-in on either route, and nothing is added to autostart |
| A window that is not focused | Shell actors have no such state | GTK's stock theme gives a button its own text colour, greyer while its window is not focused, and the shelf is in that state nearly always. The spike's rows are buttons, so their headlines were drawn in the theme's grey on the dark plate until the advisor saw it in a screenshot. One declaration fixed it in the stand-in and in the Rust window: a headline is now the same colour focused and unfocused, read from the screenshots. The product's shelf stylesheet has to set its colours for both states, and a check should compare them |
| What the extension trusts | Its own code | The spike pins any window whose application id is the shelf's, and a Wayland client names its own application id, so any program claiming the id would be pinned below the windows. The product should also require that the window's process owns the shelf's bus name. Not built |

Both routes passed the same layering, input and focus checks, listed in the next section. On both, the shortcut minimizes only the windows that cover the shelf, since an extension cannot ask Mutter to show the desktop (row 14 in `plan/DESIGN_REQUESTS.md`). On both, a selection of eight rows makes the shelf taller than the spikes handle; the package has it scroll inside itself (row 24).

### Why I recommend the pinned window

The in-shell shelf is lighter by about 20 MB and has no second process. Against that, it puts the code that lays out untrusted text and waits on the service inside the one process whose failure takes the desktop with it, in a second language and a second toolkit, and with the largest exposure to GNOME changes. The memory it saves is small beside the tiers: with the pinned window, Sill idle is 42.7 MB against 250.

What the pinned window costs, so the choice is made with it in view: the extension-missing case above has to be built, the moment of focus when the last window is minimized exists (it is taken back within the same event), a cold renderer start is expensive unless the shelf uses Cairo, the stylesheet has to hold its colours while the window is unfocused, and the extension should check whose window it pins.

### The Xwayland route

Mutter honours the desktop window type for an X11 client, so the probe sat below every window with no extension. Nothing then stops it becoming the default keyboard focus, which the brief's shelf must never do, and there is no extension to refuse it. It would also run on GTK's deprecated X11 backend and needs Xwayland running. Not recommended.

## Layering, input and focus

`shelf/tests/run.sh <route> layering lifecycle focus service` runs the suites in a fresh nested shell and writes results and screenshots to `shelf/out/`, which is not committed. The latest run of each, after the last code change:

| Suite | In-shell | Pinned window | What it proves |
| --- | --- | --- | --- |
| Layering | 40 of 40 | 40 of 40 | Painted directly above the wallpaper and below every window. A click on an uncovered row reaches the shelf and gives it the keyboard without raising it. A click where a window covers the shelf goes to the window. Keys go to whichever has focus and never to both. The shortcut focuses the shelf and minimizes only the windows over it. The shelf never takes the keyboard by itself. It is in neither Alt+Tab nor the dash, is on every workspace, is hidden with the windows in the overview, and stays in place when the wallpaper changes. A maximized or fullscreen window covers it and takes its clicks, and it is back when the window returns to its size |
| Lifecycle | 13 of 13 | 17 of 17 | Enable and disable 30 times with the same actor count each time; the shell's memory growth over the cycles is inside the noise; lock and unlock; the pinned window's process killed and started again |
| Focus | 10 of 10 | 10 of 10 | Question 4, below. Run with the GJS stand-in and again with the Rust application |
| Service | 50 of 50 | 44 of 44 | Both read every shelf state from the replay service, commit a waiting selection when the shelf is not in use, hold it and offer "Show it" when it is, draw three to eight rows, keep the last selection when the service stops, ignore a field they do not know, and refuse eleven kinds of bad response without drawing them. A headline containing markup is drawn as plain characters |

Each run also fails if the shell's journal or a test client's output holds a JavaScript error. None did.

A read from the service took 3 to 5 ms for a 3,957-byte selection. With the service stopped mid-call, the in-shell shelf gave up after 2.3 s and the shell's main loop never paused for more than 11 ms meanwhile.

## The application: reader, library and settings

`app/spike` is a throwaway Rust application on GTK 4.22 and libadwaita 1.9, through the `gtk4` 0.11 and `libadwaita` 0.9 crates, with `serde`, `serde_json` and `unicode-segmentation`. It built first time against the installed packages: 35 s for the first build, a 1.6 MB binary for the application and 1.0 MB for the Rust shelf window. `app/spike/checks/run.sh` drives it in the nested shell against the replay service and passes 15 of 15; eleven unit tests run against `contract/vectors` and the cases the vectors cannot carry.

### The pattern for margin notes

- **One `GtkLabel` per block of text.** GTK then does the wrapping, selection, keyboard focus and the accessible text interface. The source's own marks (emphasis, strong, code, superscript, subscript, links) become Pango markup.
- **A term is a link inside the label**, with the note's text as its description. Clicking it, or Enter while it has focus, activates it.
- **The dotted underline is drawn by a small wrapper widget.** Pango has no dotted underline, so the wrapper asks the label's own layout where each term's glyphs are, line by line, and strokes the dots under them. It follows a term across a line break.
- **The note sits in a second grid column** beside the first block its term occurs in, 240 px wide, with the text column held at 640 px. Activating a term highlights its note and the term.
- **Below 900 px the margin folds away** and a term opens its note in a popover. Notes off draws the article with no notes, no context and no term marks.
- **Text is never trusted.** The block's text is cut at every span edge and each piece is escaped by itself, so neither the source's text, a term's key nor a note can inject markup. A term or a mark that is out of range, cuts a character cluster or overlaps one of its kind already kept is dropped, and no span is moved.

### What assistive technology is told

Read over AT-SPI from the running reader (`app/spike/out/reader-a11y.json` after a run):

- An article containing headings with their level, paragraphs, a block quote, a list with list items, and a table with cells.
- Each paragraph's text, with every link and term as a child that carries its character range, its address and, for a term, the note's text as its description.
- Each margin note as a note named "AI note: " and the term, tied to its paragraph by a details relation in both directions.

Reached from the keyboard: Tab stops on each text block and then on each link and term inside it, a focus ring marks the term, and Enter activates it.

### Problems found while building it

1. **Tab skipped every term at first**, for two reasons. A custom widget does not pass focus to its child unless told to, and GTK selects all of a selectable label's text when Tab reaches it, which makes Tab skip the links inside. Both are fixed in the spike (two overridden methods; `gtk-label-select-on-focus` off). Without the keyboard check neither would have been noticed.
2. **Crossing the 900 px breakpoint moves keyboard focus** to the top of the article. libadwaita's stock breakpoint does this. The product must put focus back on the term.
3. **Every text block is a Tab stop.** The first term in the fixture article is the seventh stop. The intended order, and focus at the fold, are row 25 of the design requests.
4. **GTK gives a link inside a label no name and no action of its own.** A screen reader reads the link's text from the paragraph by its range, and activates it from the keyboard. A link also keeps its "focused" state after its block loses focus.
5. **Table headers are not announced as headers.** The header cells reach AT-SPI as generic cells, and a GTK grid has no row objects. Tables need another structure and a pass with Orca.
6. **The popover points at the term's first occurrence**, not the one that was activated. A spike shortcut, to be done properly.
7. **Agent A's review of the spike found seven gaps against the contract.** Fixed in the spike, each with a test or a check: marks were not held to the span rule that terms were; a mark for omitted content was trusted to cover one placeholder character; `access`, `prepared`, the status state, the math notation and the figure's media accepted values the contract does not list; the client never asked the service for its contract version and profile; a failed read showed the service's log message; a reply had no size bound. Left for phase 2: a length bound on each string.

### Not blocking on the service

The reader window is presented before anything is read. With the service stopped mid-call, the window appeared in 5 to 10 ms, a second window opened in 15 to 26 ms while the read was still waiting, and the read gave up after 5 s with a sentence of the window's own. No GTK or application warning was logged in any run.

## Memory

Summed PSS in decimal MB (the kernel's kB x 1.024 / 1000), as `joint.md` defines it. Raw tables are regenerated by `shelf/tests/renderer-memory.sh` and `app/spike/checks/run.sh`.

| Process | State | PSS, MB | Peak RSS, MB |
| --- | --- | --- | --- |
| Shelf, in-shell | Rows from the replay service | Not measurable; under 3 | |
| Shelf, pinned window, Rust | GTK's default renderer (Vulkan), warm cache, eighteen starts over three runs | 21.2 to 23.2 | 92 |
| | Vulkan, first start with an empty cache | 70.3 to 70.7, the same 45 s later | 133 |
| | GL renderer, warm | 37.6 to 38.0 | 117 |
| | GL renderer, first start with an empty cache | 107.6 to 108.0, the same 45 s later | 188 |
| | Cairo renderer, cold or warm | 10.7 to 11.3 | 47 |
| Application | Reader open on the article with every block type, warm, five runs | 46.3 to 46.7 | 117 |
| | The same, first run with an empty cache | 75.2 to 75.4 | 146 |
| | Reader and library | 47.0 to 48.0 | 120 |
| | Reader, library and settings | 47.1 to 48.1 | 120 |

What to know when reading it:

- **A cold start is not a spike.** A GTK process that starts with no shader cache compiles its pipelines and keeps the memory for as long as it lives: about 47 MB more for the shelf window with Vulkan, about 70 MB more with GL, and about 29 MB more for the application. It happens on the first run and after a graphics driver or GTK update. A cache warmed by one program did not make another program's window warm: in two runs the GJS stand-in read 74.0 and 76.1 MB on a cache that held only the Rust window's pipelines, and 31.8 and 33.8 MB on its next start. Inside one warm process it did not come back: the library and settings, drawn for the first time, added 0.8 to 1.4 MB. A long-lived shelf process that started cold stays at 70 MB until it is restarted.
- **Cairo avoids it.** It uses no GPU pipelines. For the shelf, a 380 px panel that changes a few times a day, I recommend it. The reader scrolls long text and should keep GTK's default.
- **The earlier pinned-window figures were GJS standing in for Rust** (31.4 MB warm). The GJS runtime is about 9 MB of that.
- **Each further window is cheap.** The library and settings together add 0.8 to 1.4 MB to an application that already has the reader open. The low end of the two ranges is Agent A's rerun, which read about half a megabyte under mine.

Against the provisional tiers, taking the largest figure of each range, 3 MB for the in-shell shelf, and the service's 19.5 MB idle and 60.9 MB peak from `a-service.md`:

| Tier | In-shell shelf | Pinned window, warm | Pinned window and application both started cold |
| --- | --- | --- | --- |
| Idle, 250 MB (aim 150) | 22.5 | 42.7 | 90.2 |
| Reader, library and settings open, 400 MB | 70.6 | 90.8 | 165.6 |
| Peak, 500 MB: the same during an update | 112.0 | 132.2 | 207.0 |

The first two columns count the application with all three windows open, 48.1 MB. The cold application was measured with the reader alone, 75.4 MB, so the last column is that; the other two windows added 0.8 to 1.4 MB when warm.

A model CLI adds up to 185.8 MB while one request runs; it is reported apart, as `joint.md` says.

**At a memory limit.** No hard limit is proposed for any Sill process. `a-service.md` found that a hard limit ends in a GNOME system alert, and proposes a guard inside the service that reads its own memory and sheds work. The application and a pinned shelf have no guard. What bounds them is what they hold: a shelf reply is refused above 64 kB and any other above 2 MB, the reader holds one article, the shelf one selection of at most eight rows, the library list builds widgets only for the rows on screen, and nothing is cached. What an article near the 2 MB bound costs once drawn was not measured. When the test killed the pinned shelf's process the shell was untouched and a new window was pinned again. The application was not killed in a test; it is a separate process, started again by D-Bus on the next open. A soft limit on either process (systemd's `MemoryHigh`) is an idea of mine and untested; what kernel reclaim does to a GTK window under it is not known. An in-shell shelf cannot be limited apart from GNOME Shell, and the shell must never be limited. What bounds it is the contract: at most eight rows, every string capped, 64 kB a document.

## Lifecycle

- **Enable and disable.** 30 cycles on each route left the same number of shell actors as before the first, no shelf in the paint order and no shortcut. The shell's PSS moved by less than 1 MB over the cycles, inside the 3 MB spread of single readings, so a leak under about 100 kB a cycle could not be seen.
- **Lock and unlock.** Simulated with the shell's own unlock-dialog mode. Nothing of the shelf is drawn or reachable while locked. After unlock it is drawn below the windows and has not taken the keyboard.
- **The service stops and starts.** Both shelves keep the last selection they read, say the service is not running, and read again when it returns. A shelf call never starts the service.
- **The shelf process dies** (pinned window). Its window goes, the shell is unaffected, and a new process's window is pinned again.
- **The application.** One process holds all three windows and exits when the last closes. Opening a window when none is running starts it by D-Bus activation.

## Proposed answers to the open questions

### 4. Window focus

Yes, on both routes, provided the shelf passes an activation token made from the click or key press that asked. The mechanism is in `contract/README.md` under Opening application windows.

| Case | Result |
| --- | --- |
| Application not running, token passed | The window opens focused and on top. No notification |
| Window already open behind others, token passed | It comes to the front focused. No notification |
| Opened from the keyboard: the shortcut, then Enter on a row | The same |
| Window already open, no token | It stays behind, is marked as demanding attention, and GNOME posts "is ready". This is the failure the question asks about, and the token is what prevents it |

The results are the same with the Rust application as with the stand-in. One thing the design does not yet settle: when a reader opened from the shelf is closed, focus goes to the most recently used ordinary window, not back to the shelf (row 20).

### 5. Testing shell code

**The nested setup.** `shelf/dev/nested.sh` starts a headless GNOME Shell as its own transient systemd unit, with a private session bus, an empty stand-in for the system bus, its own runtime, configuration, data and cache directories, and file-based settings. It cannot reach the user's keyring, dconf, logind or session. A small driver extension inside it lets a test run code in the shell, press keys, click, read the paint order and take screenshots. With `SILL_NESTED_A11Y=1` it also runs an accessibility bus. Extension code is loaded fresh on every start, so a change is tested in about a minute without logging out, and nothing appears on the user's desktop.

**What it cannot show:** a real monitor or a second one, a scale other than 1, touch, the real lock screen, GPU memory, and a screen reader's speech.

**When the live session is used.** Not for development. Only for what the list above leaves out, at a moment the user picks, since loading an extension needs a logout that ends every agent's session:

1. Once in this phase, for the layering demonstration the gate asks for and the shell's real memory figure.
2. At the end of the phase that builds the shelf, and before any release.

`shelf/dev/live.sh` is the only script that touches the live session, and it is run only with the user's go-ahead. `live.sh install` copies the pinned-window spike into the user's extension directory under its development id, or both spikes when asked, and enables nothing, so logging in again loads no spike code: the shell reads only an extension's `metadata.json` until it is enabled, and catches an error thrown while enabling one (read in the installed shell's `extensionSystem.js`). `install` copies committed code only and refuses when a route folder has uncommitted changes. It also refuses while either id is still listed as enabled in the shell's settings, since the next login would then load it unasked. Each folder is built outside the extension directory and moved in whole, so a failed step leaves nothing behind. The user then turns a route on, looks, and turns it off. `live.sh measure` turns the route off on its way out, however it ends. `live.sh remove` deletes what was copied and takes both ids out of the shell's enabled and disabled lists. If the desktop freezes with a route on, deleting the directories from a text console and ending the session there is the way out; the commands are at the top of the script and under Needed from the user. The script was tested against a scratch directory and scratch settings with a stand-in for `gnome-extensions`; it has not been run against the real ones.

`mutter-devkit` is not needed. It would give a visible nested window for poking at by hand; the suites do not use one.

### 11. Second client, from the client side

Both clients are held to `contract/vectors`, by different means that test the same things.

- **Rust:** unit tests read the vector files directly. Every offset case must map to the expected text and byte range, every list of untrusted spans must keep exactly the spans the vector names, as terms and as marks, and every article and shelf document must decode. More tests cover what the vectors cannot carry: a block type, a mark type and a field the client does not know, a coded value it does not know, and markup injection.
- **GJS:** `shelf/tests/service.js` reads the same vectors from the replay service over the real bus, through every shelf state, and then puts a fake service in its place to send documents the vectors cannot hold: the eleven refusals, a field from a later revision, and selections of three and eight.

It settles the transport. The session bus needs nothing added on either side: the shell already has it, and the Rust client uses the D-Bus support in gio, with no further crate. Neither client blocked while the service was stopped mid-call.

If the user chooses the pinned window, the GJS client is no longer needed and one Rust client serves the shelf and the application. If the user chooses the in-shell shelf, the GJS client is kept and tested as now.

### 12. Content model, from the renderer side

Every block type in the contract was drawn by the Rust reader from the fixture article.

| Block | Drawn as |
| --- | --- |
| Paragraph, quote, list item | A label, with the source's marks and the terms |
| Heading | A label announced as a heading with its level |
| List | Items with their own depth, so a nested list stays nested |
| Table | A grid that scrolls sideways inside the text column when it is wide; a line under it when the service cut it short |
| Code | Monospace lines that scroll sideways, never wrapped |
| Math | Plain-text notation is shown as it is. TeX and MathML are not drawn; a line says a formula is not shown |
| Figure | No media is stored, so a line says what is not shown, followed by the caption and the alternative text |
| Correction | The publisher's text, in its own style |
| Omitted, and any type this version does not know | A line saying something is not shown, so nothing is silently dropped |

Offsets arrive in Unicode code points and Pango counts UTF-8 bytes. The conversion is tested against the contract's offset vectors, which include characters outside the basic plane, combining marks and joined emoji.

The contract needs no change for the renderer. Two things are not settled: how a formula in TeX or MathML should be shown, since GTK has no widget for one, and the look of each block type, which is row 11 of the design requests. Every "not shown" line in the spike is stand-in wording.

## What is kept and what is thrown away

Thrown away: the three route spikes, the GJS stand-ins under `shelf/`, and all of `app/spike`. They were written to answer questions.

Kept: `shelf/dev` (the nested shell and its driver) and `shelf/tests` (the suites), and the way `app/spike/checks` drives the application, which moves with the real application. Worth carrying over as ideas: the label-and-wrapper pattern for terms, the rule for holding a new selection, and the refusals in the shelf's decoder.

## Needed from the user

1. **The shelf route.** Decided: the pinned window (`PRODUCT_BRIEF.md`, Architecture).
2. **The go-ahead, and a time, for the demonstration in the live session.** It is the only way to close the gate item on real-desktop layering and to measure the real shell. It needs one logout and login, which ends every agent's session, so the steps are written to be done without one. The live session today has no user extension directory, lists only Fedora's `background-logo` as enabled, and has nothing bound to Super+Shift+R.
   - **Before the logout, with the go-ahead:** `shelf/dev/live.sh install`. It copies one folder, `sill-dev-b-window@sill.invalid`, from `shelf/route-window` into `~/.local/share/gnome-shell/extensions/`. That is the pinned-window route, whose extension is 177 lines that place a window. Nothing is enabled and no setting is written. It refuses if either development id is already listed as enabled, or if the route's code has uncommitted changes.
   - **To see the in-shell route as well,** run `shelf/dev/live.sh install window inshell` instead. It also copies `sill-dev-b-inshell@sill.invalid`, which runs the whole shelf spike inside GNOME Shell. The route is decided, so this is needed only if you want to see the two side by side on the real desktop.
   - **Log out and in.** Nothing of Sill's appears.
   - **Save your work before enabling a route.** On Wayland a GNOME Shell crash ends the session and every open application with it. Both routes ran clean through every nested test; the live shell is the first place either meets real hardware.
   - **The pinned window:** `gnome-extensions enable sill-dev-b-window@sill.invalid`, then `shelf/dev/live.sh shelf`. A dark panel 380 px wide, headed "Sill" and "SPIKE · PINNED WINDOW", appears at the top right of the main monitor with five placeholder rows. Drag a window over it: the window covers it. Click a row where it shows: the row opens and the panel does not come forward. Press Super+Shift+R: the windows over it minimize and the arrow keys move between rows. Switch workspace: it stays visible. Open the overview: it hides with the windows. Then `gnome-extensions disable sill-dev-b-window@sill.invalid`, after which the panel is an ordinary window until `live.sh remove` closes it.
   - **The in-shell route, only if it was installed:** `gnome-extensions enable sill-dev-b-inshell@sill.invalid`. The same panel, headed "SPIKE · IN-SHELL". Try the same things; on a workspace switch it blinks out for a moment, as reported above. Then `gnome-extensions disable sill-dev-b-inshell@sill.invalid`. Enable one route at a time, since both use Super+Shift+R.
   - **Fedora's logo.** The live session draws Fedora's logo at the bottom right of the default wallpaper, which the nested shell does not have. It is part of the wallpaper, so the panel should be on top wherever they meet. Say if it is not.
   - **Optional, about a minute each:** `shelf/dev/live.sh measure window`, and `measure inshell` if it was installed, print GNOME Shell's memory with the route off and on, eight times. For the pinned window that is the extension's cost only; the shelf window is another process, and its figure is printed on a line of its own when it is running. The panel blinks while it runs, and the pinned window turns into an ordinary window and back each time. The route is turned off when the command ends, also if it is interrupted.
   - **Afterwards:** `shelf/dev/live.sh remove` disables both, closes the shelf window, deletes what was copied and clears both ids from the shell's lists.
   - **If the desktop freezes or misbehaves with a route on:** press Ctrl+Alt+F3, log in, and run `rm -r ~/.local/share/gnome-shell/extensions/sill-dev-b-*` and then `loginctl terminate-user "$USER"`. The first leaves the shell nothing of Sill's to load. The second ends the session, which is the only way to stop code a hung shell has already loaded; unsaved work is lost. After logging in again, run `shelf/dev/live.sh remove` to clear the two ids, which stay listed once the folders are gone. I have not run this recovery.
   - The Read buttons on the panel do nothing there, because the application is not installed in the live session. The rows are placeholders, because no service runs there.
   - What I need back: whether the panel sat on the wallpaper under the windows as described, anything that looked wrong, and the `measure` output if it was run.
3. **Where the design's fonts come from.** IBM Plex and Newsreader are not installed, and the design package ships no font files; its tokens fall back to Adwaita Sans, Adwaita Mono and a serif. Neither choice is needed to close this phase, and nothing was downloaded.
   - **Installed on the system.** Fedora packages IBM Plex Sans and Mono (`ibm-plex-sans-fonts`, `ibm-plex-mono-fonts`), which the user would install. It has no Newsreader package, so that file would be a download by the user or with the user's leave.
   - **Shipped inside the application.** The design then looks the same on any machine. It needs the user's leave to download the font files, which the leave for crates and PyPI does not cover, and it puts binary files and their licence texts in the repository.
