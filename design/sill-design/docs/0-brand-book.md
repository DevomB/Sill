Sill is a personal reading tool for one Linux desktop. It keeps a few things worth reading resting on the desktop, above the wallpaper and behind every window, and opens them in its own reading window. It is quiet by default: no badges, no counts, no notifications.

The wordmark is the name set in `title` weight (IBM Plex Sans 600). There is no logo and no icon set of its own.

## Whose words are these

This is the one rule that shapes everything else. Apply it without exception.

- **Serif (`reading`, `original-headline`) is only for the source's own words**: the article text and the publisher's headline.
- **Sans is for everything Sill wrote**: rewritten headlines (`headline`, `title`), summaries (`summary`), margin notes (`margin-note`), status lines (`small`), controls (`ui`).
- **Mono (`meta`) is for facts about the article**: topic, source, date, read time, freshness.
- **`note` and `note-soft` mark AI text about an article.** Put every summary, context block and definition in a `note-soft` well with a `meta` tag in `note` that says what it is: "AI summary", "AI context · before you read", "Basis point · AI note". Never use `note` for the source's words or for decoration.
- **When Sill has not written a headline, the publisher's headline is the headline.** This happens when summaries are off or an article is not yet prepared. Set it in `source-headline` on the shelf and `source-title` in the reader. Do not add a second "Original headline" line, and never set a publisher's headline in sans.
- Opening lines and search snippets taken from article text are the source's words: `source-excerpt`, on the plain surface, never in a well.
- **AI wells never name a model.** Which model wrote an article's text is a fact about the article: one `meta` line at the end of the reader, and the Models row in settings.
- Show the original headline in `original-headline` under the rewritten one, and keep the source name and date in `meta` on every row and at the top of the reader. A rewritten headline in the reader carries "headline rewritten by AI".

## Voice

Sill writes for an intelligent beginner: comfortable with statistics, new to finance jargon.

- Rewritten headlines state what happened, who says so, and how sure anyone is. Keep hedges the story has. "A lab says its small model matches a larger one on coding tests; nobody outside has checked yet", not "Tiny model CRUSHES the giants".
- Sentence case. No exclamation marks, no questions as headlines, no emoji, no em dashes.
- Summaries are two or three sentences. First what happened, then the number or detail that matters, then what is still unknown. If the summary was written from an excerpt, start with "Based on the public excerpt only:".
- Notes define a term in one sentence and give one concrete number: "One hundredth of a percentage point. A 25 basis point cut would take 4.50% to 4.25%."
- Status lines say what happened and what still works, in that order: "Offline. Saved articles still open. Updates resume when you reconnect." Never apologise, never use "error", "failed" in bold, or "!".
- An article the reader chooses to hold on to is **kept**. Articles stored on the computer are **saved**. Do not use "bookmark", "favourite" or "archive" in the interface.
- Address the reader as "you". Sill refers to itself as "Sill", never "we" or "I".

## Color

Two themes: `ink` (dark, first) and `paper` (light). Follow the GNOME dark or light preference for the shelf and the reader; the reader can be switched on its own.

- Paint the shelf on `plate` at `plate-opacity`, with a 1px `line` border and `shadow-plate`. Never rely on blur behind it.
- Use `text` for headlines and body, `text-muted` for `meta`, help and status. Both read on `ground`, `plate`, `raised`, `sunken` and `note-soft`.
- `signal` is the only action colour: the primary button fill (label in `on-signal`), the focus ring, and the 6px dot on rows that arrived since the shelf was last seen. One primary button per view. Do not set `signal` text on `sunken`.
- `line` is decoration only. Any border that defines a control uses `line-strong`.
- A matched search term is weight 600 on `sunken`. A kept article is marked with a "Kept" tag and a filled keep symbol in `text`. Neither uses colour.
- States (offline, limit, update did not finish, summaries off, first launch) use `text` and `text-muted` only. There is no red, amber or green in this system.

## Type

Three families, each with one job (see above). Sizes are fixed tokens; do not interpolate.

- Shelf row: `meta` line, then `headline`. Open summary: `summary` in a well, `small` for why-this, `original-headline`.
- Reader: `meta`, `title`, `original-headline`, then `reading` at a maximum measure of `reader-measure`. Notes in `margin-note` in a `notes-width` column.
- Library row: `meta` line, `headline`, then at most one snippet line: `source-excerpt` if the match is in the article text, `small` with an "AI summary" `meta` prefix if it is in the summary.
- Uppercase only the topic in the `meta` line.

## Layout and shape

- The shelf is `shelf-width` wide, pinned `space-5` from the top right of the primary monitor's work area, or the top left when the shelf edge setting says Left. Its contents are not mirrored. It grows with its content and scrolls inside itself if it would pass the bottom margin.
- Rows are separated by 1px `line`. Row padding is `space-3`. Every pointer target is at least `hit-min`.
- Radii: `radius-lg` on the plate, `radius-md` on rows, buttons and wells, `radius-sm` on tags. Windows keep the platform's own corners and shadow.
- No cards inside the plate, no side stripes, no gradients, no illustrations.

## Motion

- Opening a summary: 140ms ease-out, opacity plus a 4px rise. The chevron rotates over the same 140ms.
- The updating dot fades between 100% and 25% over 1.6s. Nothing else animates on its own.
- A new selection replaces the old one with a 200ms crossfade, and only when the pointer and keyboard focus are elsewhere.
- With reduced motion on, all of the above are instant and the dot is static.

## Focus and keyboard

- Every control shows `focus-ring` on keyboard focus: a 2px gap in `ground`, then 2px solid `signal`.
- Everything works from the keyboard. The full key map is in the Interaction section.
- The quick summary is a real disclosure: a button with `aria-expanded` that controls the region below it.

## Icons

Sill has no icons of its own. In the app, use Adwaita symbolic icons at 16px in `text-muted`, `text` on hover: `pan-down-symbolic` (summary), `view-refresh-symbolic` (different selection), `go-previous-symbolic` and `go-next-symbolic` (reader), `window-close-symbolic`, `system-search-symbolic`, a bookmark symbol for Keep (outline when off, filled when on), a library symbol for the shelf header, and the standard settings and external-link symbols. The previews draw 1.5px stroke stand-ins. Every icon-only button has a text label for assistive tech.

## Sample content

Every story, source name and figure in the previews is invented. Each desktop mock and each reader view says so on screen. Keep that label on any screenshot or prototype that uses the sample set.
