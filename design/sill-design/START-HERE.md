# Sill: design package

Design for a personal Linux desktop reading app (Fedora 44, GNOME 50, Wayland). The recommended direction is the shelf: a 380px column on the desktop, above the wallpaper and behind every window.

All stories, sources and figures in the prototype are invented sample content. Do not ship them.

## Read in this order

1. `docs/0-brand-book.md`: the rules. Whose words get which typeface, colour use, voice, motion, focus.
2. `docs/2-behavior.md`: every interaction, the state table, the key map.
3. `docs/3-handoff.md`: components, article data shape, processing, settings and defaults, GNOME platform notes, pre-ship checks.
4. `docs/1-directions.md`: the three directions and why the shelf won. Background only.
5. `CHANGES.md`: what the 2026-11-15 revision added and decided.

## Look at it

Open `prototype/Prototype.html` in a browser. It runs from the files in this folder, no server needed. Fonts load from Google Fonts when online and fall back to system fonts offline.

| File | Shows |
|---|---|
| `prototype/Prototype.html` | The whole flow, with controls for wallpaper, state and a window on top |
| `prototype/Directions.html` | Directions A, B, C side by side |
| `prototype/Shelf.html` | Desktop surface with a quick summary open |
| `prototype/ArticleRow.html` | Row, summary, feedback chooser, Keep |
| `prototype/States.html` | All nine non-default shelf states |
| `prototype/FirstLaunch.html` | Nothing cached yet: first update running, and no connection |
| `prototype/SummariesOff.html` | Both model CLIs signed out or missing |
| `prototype/Preparing.html` | Some articles prepared, others waiting |
| `prototype/Reader.html` | Full article with margin notes, Keep, written-by line |
| `prototype/ReaderPlain.html` | Reader with no AI text |
| `prototype/ReaderUnavailable.html` | Excerpt-only article |
| `prototype/Library.html` | Kept articles |
| `prototype/LibrarySearch.html` | Search results and the no-results line |
| `prototype/Settings.html` | Interests, reading level, updates, general, advanced |

Each page opens in the Ink theme. Change `data-theme="ink"` to `data-theme="paper"` on the `<html>` tag for Paper. `screenshots/` has every view in both themes.

## Build from it

| Path | What it is |
|---|---|
| `tokens/tokens.json` | Source of truth: colours for both themes, type styles, spacing, radii, shadows, sizes, each with a usage note |
| `tokens/tokens.css` | The same values as CSS custom properties and type classes |
| `components/bundle.css` | Reference CSS for every component, written against the tokens |
| `components/bundle.js` | Prototype runtime: sample data, markup for each component, the state machine. A behaviour reference, not production code |
| `components/<Name>/README.md` | What each component is given and must do |
| `components/<Name>/preview.html` | Preview source as stored in the design system. Use `prototype/` to view |

Classes starting `.dk-` and `.px-` draw the mock desktop and prototype controls. They are not part of the app.

## Not included

- Font files. IBM Plex Sans, IBM Plex Mono and Newsreader are all SIL Open Font License; install or bundle them.
- Icons. The app should use Adwaita symbolic icons; the previews draw stand-ins.
- Any GNOME integration code. `docs/3-handoff.md` lists two routes to evaluate.
