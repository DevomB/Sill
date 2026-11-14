# Interaction and states

## The shelf

| Part | Behaviour |
|---|---|
| Header | Wordmark, freshness in `meta` ("Updated 2:10 pm"), settings button. |
| Row | `meta` line, rewritten headline. Clicking the headline opens the reader. A row that arrived since the shelf was last seen carries the `signal` dot; dots clear the next time the pointer enters the shelf or it takes keyboard focus. |
| Disclosure | The chevron button opens the quick summary in place. One summary open at a time. Opening one never triggers processing: summaries are prepared with the selection and read from the cache. |
| Quick summary | AI summary in a well, one why-this line, the original headline, then Read, More, Less, Hide. |
| Footer | One status line, an optional state action, and Different selection with a hint about what it will do. |

Tags in the `meta` line: **Primer** for evergreen explainers, **Excerpt only** when the full text could not be retrieved, so opening it is never a surprise.

## Feedback

Feedback lives inside the open summary and takes two clicks.

1. **More** or **Less** asks "of what?" and offers chips: the topic, the narrower subject, the source, and difficulty ("This difficulty" for More; "Too basic" and "Too advanced" for Less).
2. Picking a chip shows "Noted: less Gradient Notes. Applies from the next update." with Undo. Nothing in the current selection moves.

**Hide** removes one article. The row collapses to a line with Undo, and the article does not return in later selections. Hide is not a signal about the topic.

Reading is also a signal: opening an article and reaching its end counts as mild interest in its subject. This is never shown in the interface.

## Different selection

- First it uses saved articles you have not seen. This is instant and costs no processing. The hint reads "5 saved, unread."
- When none are left it prepares new ones. The hint reads "Prepares new articles." The current selection stays in place until the new one is ready.
- Hidden articles and the selection just replaced are not offered again for at least three selections.
- Offline or at the daily ceiling with nothing saved, the button is disabled and the hint says why.

## Refresh

- A scheduled update runs about every four hours while the computer is awake. If one was missed during sleep, one runs after waking. Missed updates are never stacked.
- While updating, the header shows a small dot and "Updating". All rows stay usable.
- When the new selection is ready: if the pointer and keyboard focus are elsewhere and no summary is open, it crossfades in. Otherwise the footer says "A new selection is ready." with Show it, and nothing moves until asked.
- Freshness is the header time and the row dots. There are no badges, sounds or desktop notifications.

## States

All are shown in the States preview and can be switched live in the prototype.

| State | Header | Footer line | What still works |
|---|---|---|---|
| Up to date | Updated 2:10 pm | Next update around 6:10 pm. | Everything |
| Updating | dot, Updating | Preparing a new selection. This one stays until it is ready. | Reading, summaries, feedback. Different selection is disabled. |
| New selection ready | Updated 2:10 pm | A new selection is ready. [Show it] | Everything |
| No new articles | Checked 6:10 pm | Nothing new since 2:10 pm. Still showing the earlier selection. | Everything. Different selection pulls from saved articles and primers. |
| Offline | Offline | Offline. Saved articles still open. Updates resume when you reconnect. | Reading and summaries from the cache. Feedback is queued. |
| Processing limit | Updated 2:10 pm | Today's update limit is reached (16 of 16). Saved articles still open. Updates resume tomorrow. [Change limit] | Reading, summaries, saved selections |
| Update did not finish | Updated 2:10 pm | The 6:10 pm update did not finish. Sill will try again around 10:10 pm. [Try now] | Everything |

The limit counts only the model calls Sill itself has made today. Sill does not show, estimate or imply the usage of the Claude plan as a whole.

## The reader

A normal application window. It opens above other windows and behaves like any other window afterwards.

- Header bar: previous and next article in the current selection, source name, Notes toggle, appearance, Original (opens the source link in the browser), close.
- Top of the article: `meta` line, rewritten headline, original headline with "headline rewritten by AI".
- **AI context · before you read**: at most two points, in a well, above the article. Why it matters and what to watch for.
- **Margin notes**: terms a beginner may not know get a dotted `note` underline. Their definitions sit in the right margin beside the paragraph. Clicking a term or focusing it highlights its note. Below 900px window width the margin folds away and a term opens its note as a popover.
- **Notes off** (N) hides the context block, the underlines and the margin, and centres the column. The article is then exactly the source's text.
- **Go deeper**, after the article: one primer and one piece a step harder. Never more than two.
- **Excerpt only**: the retrieved text is shown as far as it goes, then a dashed rule and "The retrieved text ends here". Below it: open the original in a browser, readable coverage of the same story when Sill found any, and "Show fewer excerpt-only articles". Nothing AI-written is placed where the missing text would be.

## Keys

| Where | Key | Action |
|---|---|---|
| Anywhere | Super + Shift + R (configurable) | Show the desktop and focus the shelf |
| Shelf | Up, Down or K, J | Move between articles |
| Shelf | Right, Left | Open, close the quick summary |
| Shelf | Enter | Read |
| Shelf | +, - | More, Less |
| Shelf | X | Hide |
| Shelf | R | Different selection |
| Reader | J, K | Next, previous article |
| Reader | N | Notes on or off |
| Reader | O | Open the original in the browser |
| Reader | Ctrl + plus, Ctrl + minus | Text size |
| Reader, settings | Esc | Close, focus returns to the row it came from |

Tab order in the shelf: settings, then each row's headline and disclosure, then the open summary's actions, then the footer.
