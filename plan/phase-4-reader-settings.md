# Phase 4: Rust reader and settings

Both workers stay in phase 4 until the shared gate passes.

Agent A: implement native Rust reader content, article navigation, exact source text, term notes/context, narrow-window behavior, partial boundaries and deeper links, plus the reader without AI text, the Keep toggle and the written-by line.

Agent B: implement native Rust app shell and five settings tabs, persisted controls, themes, typography, focus/keyboard and accessibility; connect settings to the actual service. Implement the Library (Kept, All saved) and local search as a view of the same application window.

Together: wire real service data, test offline cached reading and offline search, compare Ink/Paper with the approved export and refine interactions. Keep I/O/model work off the UI thread. Notes off shows only original source text. Where DESIGN_REQUESTS.md round 2 is still unanswered, follow DECISIONS.md and leave the undefined cases unbuilt.

Gate: responsive Rust application windows, faithful approved design, honest provenance/access states, working settings and meaningful reader/keyboard integration checks. No Python frontend.
