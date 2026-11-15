One article in the shelf: a `meta` line, the rewritten headline, and a disclosure that opens the quick summary in place.

**Give it:** topic, source, age, rewritten and original headline, summary, why-line, access level, and whether it is new or a primer.

- The headline is a button that opens the reader. The chevron is a separate button with `aria-expanded`.
- Only one summary is open at a time. Opening a summary reads from the cache and never waits.
- The summary sits in an AI well tagged "AI summary". The original headline is set in `original-headline`.
- Read is the only primary button. More, Less and Hide are quiet.
- More and Less open the chooser inline. Picking a chip confirms in place with Undo and changes nothing in the current selection.
- Tags: "Primer" and "Excerpt only". The `signal` dot marks a row that is new since the shelf was last seen.
- Keep sits between Less and Hide. It is a toggle: "Keep" with an outline symbol, "Kept" with a filled one.
- Tags, in order: "Preparing", "Primer", "Excerpt only", "Kept".
- With no AI text the headline is the publisher's, in `source-headline`, and the disclosure shows opening lines. See Summaries off and Not yet prepared.
