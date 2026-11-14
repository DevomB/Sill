# Implementation handoff

For the coding agent. Read the brand book first, then Interaction and states. This page says what to build and where each value lives.

## What is in this system

| File | Use |
|---|---|
| `tokens.json` | Every colour (two themes), type style, spacing step, radius, shadow, size and opacity. The only source for values. |
| `components/bundle.css` | Reference CSS for every component, written against the tokens. Class names and structure can be ported directly to a web view, or translated to GTK CSS. |
| `components/bundle.js` | The prototype runtime: sample data, HTML for each component, and the state machine. Plain DOM, no libraries. It is a reference for behaviour, not production code. |
| `components/*/preview.html` | One live preview per component. `Prototype` is the whole flow. |
| `components/*/README.md` | What each component is given and what it must do. |

## Components

| Component | Class root | Notes |
|---|---|---|
| Shelf | `.sl-shelf` | Header, list of rows, footer. Fixed `shelf-width`. |
| Article row | `.sl-row` | Headline button, disclosure button, quick summary region. |
| AI well | `.sl-ai` | Any AI-written text about an article. Always has a tag. |
| Feedback chooser | `.sl-fb` | Chips, then a confirmation with Undo. |
| Buttons and chips | `.sl-btn`, `.sl-chip`, `.sl-icon` | One `.is-primary` per view. |
| Reader | `.rd` | Header bar, two-column grid of text and notes. |
| Margin note, term | `.rd-note`, `.rd-term` | Linked by a shared key. |
| Excerpt break | `.rd-break` | Ends the source's text. Lists alternatives. |
| Settings | `.st`, `.seg`, `.st-sw` | Four tabs. |

The `.dk-*` and `.px-*` classes draw the desktop mock and the prototype controls. They are not part of the app.

## Data each article needs

```json
{
  "id": "a1",
  "kind": "news | primer",
  "topic": "Macro",
  "subject": "Central banks",
  "source": {"name": "Harbor Ledger", "url": "https://…"},
  "published": "2026-11-13T19:10:00Z",
  "read_minutes": 6,
  "headline_rewritten": "…",
  "headline_original": "…",
  "summary": "…",
  "summary_basis": "full | excerpt",
  "why": "…",
  "access": "full | partial | none",
  "body": [{"text": "…", "terms": [{"key": "bp", "span": [42, 54]}]}],
  "notes": [{"key": "bp", "term": "Basis point", "text": "…"}],
  "context": ["…", "…"],
  "alternatives": [{"source": "…", "headline": "…", "url": "…", "access": "full"}],
  "deeper": [{"label": "Primer | One step harder", "id": "…"}],
  "seen": false, "hidden": false, "read": false
}
```

Everything from `headline_rewritten` to `deeper` except `body` is generated once per article, stored locally, and never regenerated on open.

## Processing

- One update prepares about five articles in two model calls: one to choose and rank from candidates, one to write headlines, summaries, why-lines, context and notes for the chosen five. Keep it to two so the daily ceiling stays predictable.
- Prepare a few more articles than are shown when candidates allow, so Different selection can draw on saved ones without a call.
- Count Sill's own calls per local day. At the ceiling, skip scheduled updates and show the processing-limit state. Do not read or display account-wide usage.
- The headline prompt must keep the story's own uncertainty, attribute claims to whoever makes them, and add nothing the article does not say. Reject a rewrite that is more certain than the original.
- Reading level and the ticked math skills from settings go into the notes prompt. Notes may only use math that is ticked.

## Platform notes: GNOME 50, Wayland

The design needs a surface above the wallpaper and below all windows that still takes clicks and keyboard focus. As far as I know, Mutter does not implement the layer-shell protocol, so an ordinary Wayland client cannot place itself there. Verify this against GNOME 50 before choosing. The two routes I would evaluate:

1. **A GNOME Shell extension that draws the shelf itself**, as shell actors in the background layer. Tightest integration, and the stacking is correct by construction. The shelf UI is then written in shell JavaScript and styled with the shell's CSS subset, so `bundle.css` is a reference to translate, not a file to load.
2. **A small extension that pins a normal GTK window to the desktop layer**, the approach desktop-icon extensions take. The shelf can then be GTK4 or a web view, and `bundle.css` ports almost directly. More moving parts.

Either way the reader and settings are ordinary application windows (GTK4 with libadwaita fits the platform), and the background service that schedules updates and runs the Claude CLI is separate from both.

Other platform points:

- Detect resume from sleep and run at most one catch-up update.
- Follow the system colour scheme and the reduced-motion setting.
- Register the focus shortcut through the shell's keybinding settings, not a global key grab.
- The shelf must never raise itself, steal focus, or post notifications.

## Fonts

IBM Plex Sans (400, 500, 600), IBM Plex Mono (400, 500) and Newsreader (400, 500, 400 italic), all under the SIL Open Font License. No font files are stored in this system: install them from the Fedora repositories if packaged, otherwise bundle them with the app. The stacks in `tokens.json` fall back to Adwaita Sans, Adwaita Mono and a system serif.

## Checks before calling it done

- Headline, meta and summary text over a pure white and a pure black wallpaper: at least 4.5:1. With the tokens as given the worst case is 5.8:1.
- Every action reachable and operable by keyboard alone, with a visible `focus-ring`.
- With reduced motion on, nothing animates.
- Offline from a cold start: the last selection renders, summaries open, cached articles open.
- An article with `access: partial` never shows AI text where source text is missing.
- No sample story from this system ships in the app.
