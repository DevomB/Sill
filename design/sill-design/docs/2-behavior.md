# Interaction and states

## The shelf

| Part | Behaviour |
|---|---|
| Header | Wordmark, freshness in `meta` ("Updated 2:10 pm"), Library button, settings button. |
| Row | `meta` line, headline. Clicking the headline opens the reader. A row that arrived since the shelf was last seen carries the `signal` dot; dots clear the next time the pointer enters the shelf or it takes keyboard focus. |
| Disclosure | The chevron button opens the quick summary in place. One open at a time. Opening one never triggers processing: it shows what is already stored. |
| Quick summary | AI summary in a well, one why-this line, the original headline, then Read, More, Less, Keep, Hide. |
| Footer | One status line, an optional state action, and Different selection with a hint about what it will do. |

Tags in the `meta` line, in this order: **Preparing** (the article's AI text is not ready), **Primer** (evergreen explainer), **Excerpt only** (the full text could not be retrieved), **Kept**. Tags never wrap mid-tag; a long line wraps before a tag.

The why-this line is written by the ranker, not by a model, so it exists even when summaries are off. It names the reason in plain words: "You asked for more on central banks.", "A primer. It uses arithmetic only.", "Next to Finance, which you follow."

## Rows without AI text

A row has no AI text in two cases: summaries are off, or the article is not yet prepared. The row then shows only what the source wrote.

- The headline is the publisher's own, in `source-headline`.
- The disclosure is labelled "Opening lines". It shows a `meta` label "Opening lines", then the first two or three sentences of the article in `source-excerpt`, cut at a sentence end, at most about 60 words. No well.
- A waiting row adds one `small` line: "The summary is still being prepared."
- Then the why-this line and the same actions: Read, More, Less, Keep, Hide. There is no "Original headline" line.
- If no text at all was retrieved, the disclosure shows "No text could be retrieved for this article." and the actions.

When an article becomes prepared, its row changes from the publisher's headline to the rewritten one with a 200ms crossfade, under the same rule as a new selection: only while the pointer and keyboard focus are elsewhere and that row's disclosure is closed. Otherwise the change waits.

## Feedback

Feedback lives inside the open summary and takes two clicks.

1. **More** or **Less** asks "of what?" and offers chips: the topic, the narrower subject, the source, and difficulty ("This difficulty" for More; "Too basic" and "Too advanced" for Less).
2. Picking a chip shows "Noted: less Gradient Notes. Applies from the next update." with Undo. Nothing in the current selection moves.

**Hide** removes one article. The row collapses to a line with Undo, and the article does not return in later selections. Hide is not a signal about the topic. Hiding a kept article removes it from selections and leaves it in Kept.

Reading is also a signal: opening an article and reaching its end counts as mild interest in its subject. This is never shown in the interface.

## Neighbouring subjects

About one article per selection may come from a subject next to one you follow. It is a setting (Interests, Neighbouring subjects: Off, Some, More) and it also responds to feedback.

- Off: none. Some, the default: about one per selection. More: up to two.
- A neighbouring article has no tag. Its topic in the `meta` line and its why-this line ("Next to Macro, which you follow.") say what it is.
- More on its topic adds that topic to Interests at Normal. Less on its topic stops that neighbour from being offered.

## Keeping articles

- **Keep** holds an article until you remove it. The action is in the open summary's actions, in the reader's header bar, and on each library row. Key: B.
- The control is a toggle. Off: outline symbol, "Keep". On: filled symbol, "Kept". Pressing it again removes the article from Kept.
- A kept article shows a "Kept" tag in its `meta` line on the shelf, in the reader and in All saved.
- Keeping does not pin an article to the shelf. When the selection moves on, the article is found in the library.
- Kept articles keep their text and AI text. They are exempt from the 30-day expiry of saved articles and from Clear in settings.
- Removing from the Kept list collapses the row to "Removed from Kept." with Undo. The line goes when the list is next changed or closed.

## Library and search

The shelf never lists more than the current selection and never carries a search field. Kept articles, saved articles and search live in the **Library**, a view of the Sill application window.

- **Open it** with the Library button in the shelf header or L from the shelf. `/` from the shelf, the reader or the library opens it with the search field focused and All saved selected.
- **Layout:** header bar with the title, then a search field and a two-way control: **Kept** (default) and **All saved**. Below, a `meta` count line ("3 kept", "14 saved on this computer", "4 saved on this computer · matching “bond”"), then the list, newest first. Primers sort last.
- **Row:** `meta` line (topic, source, date, tags), headline, the Keep toggle at the right. In Kept the "Kept" tag is omitted. Clicking the row opens the article in the reader.
- **From the library, the reader** shows a "Library" back button before previous and next. Previous and next step through the listed rows. Closing the reader returns to the library with focus on the row it came from.
- **Search** runs as you type, on this computer only, with no model call. It works offline. It matches the query as a phrase, ignoring case, against the rewritten headline, the original headline, topic, subject, source, AI summary and the retrieved text.
- **Result rows** are library rows. A match in the headline is marked there and needs no snippet. A match only in the summary adds one `small` line prefixed "AI summary ·". A match only in the article text adds one `source-excerpt` line. Matched text is weight 600 on `sunken`.
- **Excerpt-only results** carry the "Excerpt only" tag. Only the retrieved part is searched.
- **No results:** "No saved articles match “yield farming”. Search covers articles on this computer, not the web." with one action: Clear search. In Kept the line reads "No kept articles match …" and the action is "Search all saved".
- **Empty:** Kept: "Nothing kept yet. Press B on an article, or use Keep, and it stays here until you remove it." All saved: "No saved articles yet. They appear here after the first update."
- Hidden articles never appear in the library.

## Different selection

- First it uses saved articles you have not seen. This is instant and costs no processing. The hint reads "5 saved, unread."
- When none are left it prepares new ones. The hint reads "Prepares new articles." The current selection stays in place until the new one is ready.
- Hidden articles and the selection just replaced are not offered again for at least three selections.
- Offline or at the daily ceiling with nothing saved, the button is disabled and the hint says why.
- While some articles are still being prepared it works as long as saved unread articles exist. Otherwise it is disabled with "Available once these are prepared." Preparation of the replaced articles continues and they become saved articles.
- On first launch there is no selection, so the button is not shown.

## Refresh

- A scheduled update runs about every four hours while the computer is awake. If one was missed during sleep, one runs after waking. Missed updates are never stacked.
- While updating, the header shows a small dot and "Updating". All rows stay usable.
- A new selection appears as soon as its articles are fetched and ranked. Rows whose AI text is not ready show as "Preparing" and fill in one by one.
- When the new selection is ready: if the pointer and keyboard focus are elsewhere and no summary is open, it crossfades in. Otherwise the footer says "A new selection is ready." with Show it, and nothing moves until asked.
- Freshness is the header time and the row dots. There are no badges, sounds or desktop notifications.

## First launch

Before any selection exists the plate has no rows. In their place:

1. One sentence in `headline`: "Sill keeps a few articles here, behind your windows."
2. One `small` line naming the interests the first selection draws on, with "Change interests", which opens settings.
3. One switch: "Start Sill when I log in". It is the same setting as in General and is off.

The header reads "First update" with the dot. The footer reads "Preparing your first selection. Nothing else is needed from you." There is no Different selection button. The Library and settings buttons work; the library is empty.

Without a connection the header reads "Not updated yet" and the footer reads "No connection yet. Sill needs one for its first selection and will start when you connect." with Try now.

The block is replaced by the first selection as soon as articles are fetched, without waiting for the pointer to leave. It is never shown again.

## States

All are shown in the States preview and can be switched live in the prototype. When several apply, show the first that applies in this order: first launch, offline, summaries off, processing limit, update did not finish, preparing, new selection ready, no new articles, up to date.

| State | Header | Footer line | What still works |
|---|---|---|---|
| Up to date | Updated 2:10 pm | Next update around 6:10 pm. | Everything |
| Updating | dot, Updating | Preparing a new selection. This one stays until it is ready. | Reading, summaries, feedback. Different selection is disabled. |
| New selection ready | Updated 2:10 pm | A new selection is ready. [Show it] | Everything |
| No new articles | Checked 6:10 pm | Nothing new since 2:10 pm. Still showing the earlier selection. | Everything. Different selection pulls from saved articles and primers. |
| Offline | Offline | Offline. Saved articles still open. Updates resume when you reconnect. | Reading and summaries from saved articles, the library and search. Feedback is queued. |
| Processing limit | Updated 2:10 pm | Today's update limit is reached (16 of 16). Saved articles still open. Updates resume tomorrow. [Change limit] | Reading, summaries, saved selections, the library |
| Update did not finish | Updated 2:10 pm | The 6:10 pm update did not finish. Sill will try again around 10:10 pm. [Try now] | Everything |
| Some articles not yet prepared | dot, Preparing 3 of 5 | Three summaries are still being prepared. All five articles open now. | Everything. Waiting rows show the source's headline and opening lines. |
| Summaries off | Updated 2:10 pm | Claude and Codex are signed out. Summaries are off. Original articles still open. [Sign-in help] | Updates, reading, feedback, keeping, the library. No new AI text is written. |
| First launch | dot, First update | Preparing your first selection. Nothing else is needed from you. | Settings, the start-at-login switch |
| First launch, no connection | Not updated yet | No connection yet. Sill needs one for its first selection and will start when you connect. [Try now] | Settings, the start-at-login switch |

The limit counts only the model calls Sill itself has made today, across both CLIs. Sill does not show, estimate or imply the usage of either plan as a whole.

**Summaries off** applies when neither CLI can write: each is signed out or not installed. The first sentence names what is wrong with each: "Claude and Codex are signed out.", "Claude and Codex were not found.", "Claude is signed out and Codex was not found." Sign-in help opens settings at Advanced, where the Models row shows each CLI's status and a Check again button. Updates keep running: articles are fetched and ranked without a model. Articles prepared earlier keep their AI text. When either CLI is available again, the unprepared articles in the current selection are prepared and show as "Preparing"; older ones are left as they are.

## Which model wrote it

Sill writes with Claude Sonnet and falls back to GPT-6.1 Terra through the Codex CLI when Claude is unavailable. The fallback is silent: no status line, no tag.

- AI wells say "AI summary", "AI context", "AI note". They never name a model.
- Each prepared article records the model that wrote its text. The reader shows it once, in `meta`, after the article: "Headline, summary and notes written by Claude Sonnet · 13 Nov 2026, 2:09 pm".
- Settings, Advanced, Models lists both with their status and role.

## The reader

A normal application window. It opens above other windows and behaves like any other window afterwards.

- Header bar: previous and next article, source name, Notes toggle, Keep toggle, appearance, Original (opens the source link in the browser), close. Opened from the library, a "Library" back button comes first.
- Top of the article: `meta` line, rewritten headline, original headline with "headline rewritten by AI".
- **AI context · before you read**: at most two points, in a well, above the article. Why it matters and what to watch for.
- **Margin notes**: terms a beginner may not know get a dotted `note` underline. Their definitions sit in the right margin beside the paragraph. Clicking a term or focusing it highlights its note. Below 900px window width the margin folds away and a term opens its note as a popover.
- **Notes off** (N) hides the context block, the underlines and the margin, and centres the column. The article is then exactly the source's text.
- **Go deeper**, after the article: one primer and one piece a step harder. Never more than two. These are chosen by the ranker and appear with or without AI text.
- **Written by**: one `meta` line after the article, as above.
- **Excerpt only**: the retrieved text is shown as far as it goes, then a dashed rule and "The retrieved text ends here". Below it: open the original in a browser, readable coverage of the same story when Sill found any, and "Show fewer excerpt-only articles". Nothing AI-written is placed where the missing text would be.
- **Without AI text** (summaries off, or not yet prepared): the publisher's headline in `source-title`, then the text. No original-headline line, no context, no underlines, no margin, no written-by line, and no Notes toggle in the header bar. N does nothing. If the article becomes prepared while it is open, nothing changes until it is next opened.

## Keys

| Where | Key | Action |
|---|---|---|
| Anywhere | Super + Shift + R (configurable) | Show the desktop and focus the shelf |
| Shelf | Up, Down or K, J | Move between articles |
| Shelf | Right, Left | Open, close the quick summary |
| Shelf | Enter | Read |
| Shelf | +, - | More, Less |
| Shelf | B | Keep, or remove from Kept |
| Shelf | X | Hide |
| Shelf | R | Different selection |
| Shelf | L | Open the library |
| Shelf, reader, library | / | Open the library with search focused |
| Reader | J, K | Next, previous article |
| Reader | N | Notes on or off |
| Reader | B | Keep, or remove from Kept |
| Reader | O | Open the original in the browser |
| Reader | Ctrl + plus, Ctrl + minus | Text size |
| Library | Up, Down or K, J | Move between rows. Up from the first row goes to the search field |
| Library | Enter | Open the article |
| Library | B | Keep, or remove from Kept |
| Library, in the search field | Down or Enter | Move to the first result |
| Library, in the search field | Esc | Clear the search. If already empty, close the library |
| Reader, library, settings | Esc | Close. Focus returns to where it came from |

Letter keys do nothing while the search field has focus. Tab order in the shelf: Library, settings, then each row's headline and disclosure, then the open summary's actions, then the footer.
