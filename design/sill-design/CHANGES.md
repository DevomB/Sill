# Changes, 2026-11-15

Answers to the eleven design requests, with where each is specified. `docs/2-behavior.md` and `docs/3-handoff.md` are the authority; this page is an index.

## New states

| # | Case | Decision | Preview |
|---|---|---|---|
| 1 | First launch | No rows. One sentence, the interests in use with "Change interests", and a "Start Sill when I log in" switch. Header "First update". No Different selection button. Without a connection: "Not updated yet" and Try now. | FirstLaunch |
| 2 | Summaries off | Rows show the publisher's headline in serif (`source-headline`). The disclosure becomes "Opening lines": the article's first sentences in serif, no well. Why-this and all actions stay. The reader shows the publisher's headline, the text, and no context, notes, Notes toggle or "rewritten by AI". Footer names what is wrong with each CLI; one action, Sign-in help, opens Settings at Advanced. | SummariesOff, ReaderPlain |
| 3 | Not yet prepared | The row carries a "Preparing" tag and renders like a summaries-off row, plus "The summary is still being prepared." Header "Preparing 3 of 5". The headline swaps to the rewritten one only while the pointer and focus are elsewhere. | Preparing |
| 4 | Fallback model | AI wells never name a model. Each article records who wrote it; the reader shows one `meta` line after the article. Settings, Advanced, Models lists both with status and role. The fallback is silent. | Reader, Settings |

## New features

| # | Feature | Decision | Preview |
|---|---|---|---|
| 5 | Keeping | The word is "Keep" / "Kept". A toggle in the summary actions, the reader header bar and library rows. Key B. Marked by a "Kept" tag in `meta`. Listed in the Library, a view of the application window, opened from a new button in the shelf header or with L. | ArticleRow, Reader, Library |
| 6 | Search | Lives in the Library. `/` opens it with the field focused and All saved selected. Local phrase match, no model, works offline. Result rows mark the match; snippets are serif from article text, sans with an "AI summary" prefix from summaries. | LibrarySearch |

## Settings

| # | Control | Decision |
|---|---|---|
| 7 | Shelf edge | New General tab. Left or Right, default Right. Contents are not mirrored. |
| 8 | Start at login | General tab, off by default. Also offered once as a switch in the first-launch block. |
| 9 | Adjacent discovery | Gets a control: Interests, Neighbouring subjects, Off / Some / More, default Some. Also responds to More and Less. No tag; the why-this line names the neighbour. |
| 10 | Full-text retrieval | On by default. Help text says the article's address is sent to Wallhop. The "Experimental" tag is removed. |
| 11 | Daily processing ceiling | Help text: "Model calls Sill may make per day, across Claude and Codex. Recent updates used about N each. Different selection uses saved articles first." N is measured by the app, not hard-coded. "Used today" adds the split per CLI. |

## Also changed, because the above required it

- The why-this line is now written by the ranker from templates, not by a model, so it exists when summaries are off.
- "Shortcut to focus Sill" moved from Updates to General.
- Three type styles added: `source-title`, `source-headline`, `source-excerpt`.
- Row tags now have a fixed order: Preparing, Primer, Excerpt only, Kept.
- When several states apply, one footer line wins. The order is in `docs/2-behavior.md`, States.
- Keys added: B (keep), L (library), / (search), plus library navigation.

## Decisions made here that are product policy, not only design

Change them if they are wrong; the design does not depend on the exact values.

- Saved articles expire after 30 days. Kept ones never do.
- Neighbouring subjects: Some means about one article per selection, More means up to two.
- Opening lines are capped at about 60 words.
- The sample "about 3 each" and "Claude 5 · Codex 1" in Settings are placeholder values.
