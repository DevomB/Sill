# Design differences and open requests

This file has two readers.

- **Claude Design:** these are the open requests on the approved package in `design/sill-design`. Please update `docs/2-behavior.md`, `docs/3-handoff.md` and the affected previews so the package agrees with the brief. Nothing here changes tokens, type or layout.
- **Workers:** until the package is updated, build what the "Brief" column says and leave the undefined cases unbuilt.

The advisor removes a row when the package answers it.

## Where the brief overrides the package

| # | The package says | The brief says | Where in the package |
| --- | --- | --- | --- |
| 1 | A new selection appears as soon as its articles are fetched and ranked; rows fill in one by one. | A scheduled update swaps in only once its headlines and summaries are written, and the old selection stays up meanwhile. Preparing rows appear only when there is nothing written to show: first launch, a Refresh the user asked for, or after summaries come back. | Behaviour: Refresh, Different selection, the "Some articles not yet prepared" state. Handoff: Processing. |
| 2 | Saved articles expire after 30 days. | One week. Explainers are exempt so Go deeper links keep resolving. Kept articles never expire. | Behaviour: Keeping articles. Handoff: Library, keeping and search; the final checks. |
| 3 | Codex takes over when the Claude CLI "is signed out, missing or fails". | Codex takes over when the Claude CLI is missing, signed out or reports its plan limit reached. A one-off error or timeout retries at the next update and does not fall back. | Behaviour: Which model wrote it. Handoff: Processing. |
| 4 | Evergreen primers default to Sometimes. | Often: one explainer in every selection. | Handoff: Settings and defaults. Settings preview. |
| 22 | The shelf's button for other articles is called "Different selection", in the footer, the key map and the ceiling's help text. | It is called "Refresh". Its behaviour and its key, R, stay as designed. The user decided this directly, so it needs no design review. | Behaviour: The shelf, Different selection, Keys. Changes: row 11. |
| 26 | "Math I can follow" defaults to Algebra and Statistics. | All four listed skills are ticked by default. The user's mathematics, as the brief now states it, covers calculus and linear algebra as well. | Handoff: Settings and defaults. Settings preview. |
| 28 | Sill prepares a few more articles than are shown, so the button for other articles can draw on saved ones without a model call. | For now no spare articles are written in advance. A Refresh with no unseen saved article shows publishers' headlines at once and the written text follows. The user decides again on real articles at the end of phase 3. | Handoff: Processing. Behaviour: Different selection. |

## Undefined cases

| # | Case | What is needed |
| --- | --- | --- |
| 5 | Hidden and kept | Behaviour says hidden articles never appear in the library, and also that hiding a kept article leaves it in Kept. Say which holds. Suggested: a hidden article is absent from All saved, and a kept one stays in Kept. |
| 6 | Empty shelf after first launch | After Clear in settings, or after the computer has been off longer than the expiry, there may be no saved articles, and the first-launch block is never shown again. Either exempt the current selection from Clear and expiry, or give the shelf a line for this state. |
| 7 | Updating in the state order | The precedence list omits Updating. Say where it sits, and what the header shows when an update runs while rows are still preparing. |
| 8 | Summaries off because of a plan limit | The summaries-off sentences cover "signed out" and "were not found". Add wording for Claude at its plan limit with Codex unavailable, without stating or implying how much of a plan is used. |
| 9 | First launch with both CLIs signed out | First launch outranks summaries off, so the footer says "Nothing else is needed from you" when signing in is needed. Give the first-launch footer a variant for this case. |
| 10 | What search matches | Behaviour says the query is matched as a phrase; the LibrarySearch preview marks "bond" inside "bonds". Say whether a match may start or end inside a word. |
| 11 | Article content other than paragraphs | The reader is specified for paragraphs with term notes. Articles also carry quotes, headings, lists, tables, code, math, figures (caption and alternative text only, since no media is stored), the publisher's corrections, and inline emphasis, code, superscript, subscript and links. Give each a type style and layout. Also give the wording and look of the line that stands in for a block the reader cannot show, such as an interactive or an oversized table. |
| 12 | Label for research and opinion | The brief has research and opinion always labelled. The `meta` line and the tag order have no place for a source-type label on the shelf, in the reader or in the library. Say the wording, where it sits, and whether news and primary sources carry one too. |
| 13 | Shelf when the service is not running | There is no state for a service that was never started, was stopped or has crashed, and the shelf must not start it. Suggested: the shelf draws nothing until the service is there. |
| 14 | Show the desktop | The focus shortcut is said to show the desktop, which the workers found an extension cannot ask Mutter to do. Say which windows move aside and what brings them back. Suggested: only the windows covering the shelf. |
| 15 | Opening Sill from the application grid | Nothing says what the application window shows when it is opened without an article. Suggested: the Library on Kept. |
| 16 | The hidden row's Undo line | Hide collapses the row to a line with Undo, and nothing says when the line goes. Say how long it stays, including across a restart of the shelf. |
| 17 | "Show fewer excerpt-only articles" | The reader offers this under an excerpt-only article. Say what it changes, whether it confirms with Undo as More and Less do, and what it does when nothing lower is possible. |
| 18 | Reader appearance and text size | Both are in the header bar and the key map but not in the settings table. Say whether each is remembered and whether Settings shows it. |
| 19 | A model without a display name | The written-by line and the Models row name the two models known today. Say what is shown for a model the design has no name for. Suggested: the identifier as the CLI reported it. |
| 20 | Focus after the reader closes | Esc closes the reader and "focus returns to where it came from". When the reader was opened from the shelf, focus goes to the most recently used ordinary window on both shelf routes. Say whether that is right, or what should happen. |
| 21 | Articles per update | The brief now has Sill choose the number of articles, three to eight, from how much novel news has come out since the user last looked at the shelf. The control no longer sets the number. Say whether it goes or becomes the most the shelf shows. |
| 23 | An update that stopped early | After repeated model failures an update stops, and it may have written fewer articles than it chose. "Update did not finish" covers only the case where the earlier selection stays up. Say what the shelf shows when the stopped update wrote enough for a selection. Suggested: three or more appear as an ordinary selection, and fewer leave the earlier selection up with the "Update did not finish" line. |
| 24 | A shelf taller than the screen | The package has the shelf scroll inside itself past the bottom margin, and the prototype scrolls the whole plate. With eight rows or an open summary on a small display, the footer's status line, Show it and Refresh can then be out of view. Say whether the header and footer stay in place while the rows scroll. |
| 25 | Tab order in the reader | The package gives the Tab order for the shelf only. Say which parts of the reader are Tab stops and in what order: the header bar and then the terms and links, or every block of text as well. Built natively, every text block is a stop, so the first term is the seventh. Also say what happens to keyboard focus when the window crosses 900px and the margin folds. Suggested: it stays on the term. |
| 27 | Math skills not in the list | The user's mathematics also covers differential equations and discrete mathematics, and "Math I can follow" has no entry for either. Say whether the list gains them, and in what order. |
| 29 | After a Refresh with nothing saved | Row 28 makes two rare states the usual ones after a Refresh. A row's written text waits until the pointer and keyboard focus are elsewhere, and the user has just pressed the button or R, so publishers' headlines stay until they move away. The button is disabled until the rows are written. Say whether both rules stand for a Refresh the user asked for. Suggested for the first: a row that is not under the pointer, not focused and has its disclosure closed may fill in. |
| 30 | What counts as a look | The size of a selection now counts from the selection the user last looked at, and a look is what clears the dots: the pointer entering the shelf or the shelf taking keyboard focus. The pointer crosses the shelf on its way elsewhere, and a crossing then marks as looked at a selection the user may not have read. Say whether a look needs the pointer to rest on the shelf for a moment, with a click and the shortcut counting at once. |
