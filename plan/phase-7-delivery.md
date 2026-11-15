# Phase 7: packaging and delivery

Both workers stay in phase 7 through a joint release check.

Agent A: prepare service startup/shutdown with opt-in login startup, diagnostics, persistence/migration/retention documentation and backend packaging.

Agent B: prepare Rust desktop/extension/assets packaging, approved font licensing, user installation and UI documentation.

Together: build reviewable artifacts first, test a clean install and removal, preserve cached user data, keep the package free of user- or machine-specific paths so others could install it, verify startup/activation and recovery, and provide exact run/test commands and known limitations. Live-session activation stays under the user's control.

Gate: complete reproducible package, reversible user install/removal, evidence-based release notes and acceptance record. The advisor reviews; the user controls release and next steps.
