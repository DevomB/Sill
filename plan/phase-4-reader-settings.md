# Phase 4: Rust reader and settings

Both workers stay in phase 4 until the shared gate passes.

Agent A: implement native Rust reader content, article navigation, exact source text, term notes/context, narrow-window behavior, partial boundaries and deeper links.

Agent B: implement native Rust app shell and four settings tabs, persisted controls, themes, typography, focus/keyboard and accessibility; connect settings to the actual service.

Together: wire real service data, test offline cached reading, compare Ink/Paper with the approved export and refine interactions. Keep I/O/model work off the UI thread. Notes off shows only original source text.

Gate: responsive Rust application windows, faithful approved design, honest provenance/access states, working settings and meaningful reader/keyboard integration checks. No Python frontend.
