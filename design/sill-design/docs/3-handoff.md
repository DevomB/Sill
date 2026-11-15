# Implementation handoff

For the coding agent. Read the brand book first, then Interaction and states. This page says what to build and where each value lives.

## What is in this system

| File | Use |
|---|---|
| `tokens.json` | Every colour (two themes), type style, spacing step, radius, shadow, size and opacity. The only source for values. |
| `components/bundle.css` | Reference CSS for every component, written against the tokens. Class names and structure can be ported directly to a web view, or translated to GTK CSS. |
| `components/bundle.js` | The prototype runtime: sample data, HTML for each component, and the state machine. Plain DOM, no libraries. It is a reference for behaviour, not production code. |
| `components/*/preview.html` | One live preview per component. `Prototype` is the whole flow, including every state, keeping, the library, search and settings. |
| `components/*/README.md` | What each component is given and what it must do. |

## Components

| Component | Class root | Notes |
|---|---|---|
| Shelf | `.sl-shelf` | Header, list of rows, footer. Fixed `shelf-width`. |
| First-launch block | `.sl-first` | Replaces the list before any selection exists. |
| Article row | `.sl-row` | Headline button, disclosure button, quick summary region. |
| Source headline, opening lines | `.sl-title.is-source`, `.sl-lede` | A row with no AI text. |
| Keep toggle | `.sl-btn[aria-pressed]` with `.bm` | Same control in the summary, the reader bar and library rows. |
| AI well | `.sl-ai` | Any AI-written text about an article. Always has a tag. |
| Feedback chooser | `.sl-fb` | Chips, then a confirmation with Undo. |
| Buttons and chips | `.sl-btn`, `.sl-chip`, `.sl-icon` | One `.is-primary` per view. |
| Reader | `.rd` | Header bar, two-column grid of text and notes. |
| Margin note, term | `.rd-note`, `.rd-term` | Linked by a shared key. |
| Excerpt break | `.rd-break` | Ends the source's text. Lists alternatives. |
| Reader without AI text | `.rd.no-notes` with `.rd-title.is-source` | No context, notes or Notes toggle. |
| Library | `.lb` | Search field, Kept and All saved, list of rows. A view of the same application window as the reader. |
| Library row, snippet, match | `.lb-row`, `.lb-snip`, `.lb-hit` | Snippet is serif when it quotes the article, sans when it quotes the summary. |
| Settings | `.st`, `.seg`, `.st-sw` | Five tabs: Interests, Reading level, Updates, General, Advanced. |

The `.dk-*` and `.px-*` classes draw the desktop mock and the prototype controls. They are not part of the app.

## Data each article needs

```json
{
  "id": "a1",
  "kind": "news | primer",
  "topic": "Macro",
  "subject": "Central banks",
  "neighbour_of": null,
  "source": {"name": "Harbor Ledger", "url": "https://…"},
  "published": "2026-11-13T19:10:00Z",
  "read_minutes": 6,
  "headline_original": "…",
  "opening_lines": "…",
  "why": "…",
  "access": "full | partial | none",
  "body": [{"text": "…", "terms": [{"key": "bp", "span": [42, 54]}]}],
  "alternatives": [{"source": "…", "headline": "…", "url": "…", "access": "full"}],
  "deeper": [{"label": "Primer | One step harder", "id": "…"}],

  "prepared": "ready | waiting | none",
  "written_by": "Claude Sonnet | GPT-6.1 Terra via Codex",
  "written_at": "2026-11-13T22:09:00Z",
  "headline_rewritten": "…",
  "summary": "…",
  "summary_basis": "full | excerpt",
  "context": ["…", "…"],
  "notes": [{"key": "bp", "term": "Basis point", "text": "…"}],

  "seen": false, "hidden": false, "read": false,
  "kept": false, "kept_at": null
}
```

- The first block comes from fetching and ranking and needs no model. `why` is written by the ranker from a small set of templates. `opening_lines` is the first two or three sentences of the retrieved text, cut at a sentence end. `neighbour_of` names the followed topic when the article comes from a neighbouring subject.
- The second block is the AI text. It exists only when `prepared` is `ready`. `waiting` means a model call is queued or running. `none` means nothing is queued: summaries were off, or the ceiling was reached. `terms` inside `body` belong to the AI text too and are ignored unless `prepared` is `ready`.
- AI text is written once per article, stored locally, and never regenerated on open.
- An article renders with AI text if and only if `prepared` is `ready`. The app-wide state does not change how a stored article renders.

## Processing

- Fetching and ranking use no model call. A selection can be shown as soon as its articles are fetched and ranked.
- AI text is written per article and may finish at different times. The design does not depend on how many calls an update uses.
- Sill writes with Claude Sonnet through the Claude CLI. If that CLI is signed out, missing or fails, it uses GPT-6.1 Terra through the Codex CLI. Record `written_by` on every prepared article. The fallback is not announced.
- If neither CLI can write, Sill is in the summaries-off state. Updates continue without AI text.
- Prepare a few more articles than are shown when candidates allow, so Different selection can draw on saved ones without a call.
- Count Sill's own calls per local day across both CLIs, and keep the per-CLI split for the "Used today" row. At the ceiling, skip scheduled updates and show the processing-limit state. Do not read or display plan-wide usage.
- The ceiling's help text contains a measured number: "Recent updates used about N each." N is the rounded average of calls per update over the last several updates. Do not hard-code it. Before any update has run, leave that sentence out.
- The headline prompt must keep the story's own uncertainty, attribute claims to whoever makes them, and add nothing the article does not say. Reject a rewrite that is more certain than the original.
- Reading level and the ticked math skills from settings go into the notes prompt. Notes may only use math that is ticked.

## Library, keeping and search

- Saved articles are every article stored on the computer, shown or not. They expire 30 days after they were fetched. Kept articles do not expire and are not removed by Clear.
- Keeping stores the article's text, AI text and metadata as they are at that moment. A kept article that is later prepared gains its AI text.
- Search is a local full-text search over saved and kept articles: rewritten and original headline, topic, subject, source, summary, retrieved text. Phrase match, case-insensitive. No network, no model.
- The library is a view of the same application window as the reader, not a second window.

## Settings and defaults

| Tab | Control | Values | Default |
|---|---|---|---|
| Interests | Each topic | Less, Normal, More | as seeded |
| Interests | Neighbouring subjects | Off, Some, More | Some |
| Interests | Evergreen primers | Off, Sometimes, Often | Sometimes |
| Interests | Show why an article was picked | on, off | on |
| Reading level | Per area | New to this, Comfortable, Confident | as seeded |
| Reading level | Math I can follow | Algebra, Statistics, Calculus, Linear algebra | Algebra, Statistics |
| Reading level | Stretch reading | on, off | on |
| Reading level | Notes in the reader | Off, Key terms, Detailed | Key terms |
| Updates | Update every | 2, 4, 6, 8 hours | 4 hours |
| Updates | Articles per update | 3 to 8 | 5 |
| Updates | Catch up after sleep | on, off | on |
| Updates | Swap in a new selection | When I am away, Only when I ask | When I am away |
| Updates | Pause updates | on, off | off |
| General | Shelf edge | Left, Right | Right |
| General | Start Sill when I log in | on, off | off |
| General | Shortcut to focus Sill | key combination | Super + Shift + R |
| Advanced | Daily processing ceiling | 2 to 64 calls | 16 |
| Advanced | Used today by Sill | read-only: total, and per CLI | |
| Advanced | Models | read-only: each CLI's model, status and role. Check again appears when summaries are off | |
| Advanced | Full-text retrieval | on, off | on |
| Advanced | Prefer freely readable sources | on, off | on |
| Advanced | Saved articles | Clear | |

- "Shortcut to focus Sill" moved from Updates to General.
- "Start Sill when I log in" is also offered once, as a switch in the first-launch block. Both write the same setting.
- Full-text retrieval's help text must say that the article's address is sent to Wallhop.
- Settings opens on Interests. "Change limit" and "Sign-in help" open it on Advanced.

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
- With both CLIs signed out: updates still bring articles, every new row shows the publisher's headline in serif, and nothing on screen is labelled AI.
- A publisher's headline is never set in sans, and a rewritten one never in serif.
- No AI well names a model. The written-by line names the right one for an article written by the fallback.
- A kept article survives Clear and the 30-day expiry.
- Search works offline and makes no model call.
- With the shelf edge set to Left, the plate sits `space-5` from the top left and nothing inside it is mirrored.
- No sample story from this system ships in the app.
