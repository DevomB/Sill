# Sill phased plan

Status: restored and revised draft. The user is reviewing and extending this plan. No phase is authorized merely by being listed here.

## Working rules

- The user creates both implementation agents and controls phase starts.
- The advisor maintains requirements, architecture advice, review findings and acceptance evidence; it does not implement application code or launch agents.
- Both workers work on the same numbered phase. Split that phase's tasks between them, integrate early, cross-review, test, and refine together.
- Do not advance until the phase's shared gate passes and the user directs the next phase.
- Design source of truth: ../design/sill-design/START-HERE.md, docs/0-brand-book.md, docs/2-behavior.md, docs/3-handoff.md, tokens and screenshots.
- Rust is preferred for the desktop application. Python is acceptable for the backend. GNOME-required GJS is a platform boundary, not a reason to put the frontend in Python.

## Phases

1. [Architecture and feasibility](phase-1-foundation.md)
2. [Local data and service contract](phase-2-local-service.md)
3. [Sources, Claude and scheduling](phase-3-article-pipeline.md)
4. [Rust reader and settings](phase-4-reader-settings.md)
5. [Desktop shelf and GNOME integration](phase-5-gnome-shelf.md)
6. [Integrated refinement and acceptance](phase-6-integration.md)
7. [Packaging and delivery](phase-7-delivery.md)

[Two-agent allocations](AGENT_TASKS.md) | [Architecture and contract draft](CONTRACT.md) | [Acceptance matrix](ACCEPTANCE.md) | [Status](STATUS.md) | [Decisions to resolve](DECISIONS.md)

## Phase completion record

For each phase, workers report owned files, implemented behavior, checks and results, defects found/fixed, remaining concerns, and a proposed next-phase handoff. The advisor maps evidence to acceptance items and reports gaps. The user decides whether to advance.
