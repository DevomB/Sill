# Phase 7: packaging and delivery

## Phase record

- **Authorization:** User instructed "Start phase 7" on 2026-12-20 02:08 (PT).
- **Workers:** Agent A (service/packaging) and Agent B (desktop/extension/assets/docs); integration owner: coordinator (this session).
- **Contract revision:** 1. No wire-contract changes are planned; only packaging and docs.
- **Owned paths:**
  - Agent A: `packaging/backend/` scripts + service install data, `report/phase-7/a-service.md`.
  - Agent B: `packaging/desktop/` data (desktop entry, extension install, assets), `report/phase-7/b-desktop.md`.
  - Coordinator: `packaging/install.sh`, `packaging/uninstall.sh`, `packaging/README.md`, `report/phase-7/integration.md`.
- **Checkpoints:** reviewable package artifacts first; clean install + removal under a throwaway `HOME`/`XDG_*`; then live-session activation only with user go-ahead.
- **Checks:** existing phase-6 gate commands per worker plus packaging clean-install/removal test.
- **Ready commits:** `fd57012` desktop module, `065276c` desktop report, `feb8e72` coordinator entry points + runbook, `ef04ca6` backend module (including `service/sill/autostart.py` and product-profile autostart sync in `service/sill/core.py`), `63151e5` backend report, `8649277` integration report.
- **Checks:** integrated run at HEAD 2026-12-20: service suite 513 tests OK; contract check 158 cases + 4 bounds exit 0; Rust workspace tests pass; backend packaging 5 tests OK; desktop packaging 31 assertions OK; clean-install/removal 53 assertions OK (throwaway HOME/XDG; dry-run, machine-path scan, data preservation, opt-in startup, purge); `bash -n` and entry-point `--help` OK. No live GNOME session, dev-b service, real `~/.local/share/sill-dev-a`, or real autostart touched.
- **Findings/defects:** opt-in login startup is now wired to `general.start_at_login` for the installed product profile only (setting sync in `service/sill/core.py` + `service/sill/autostart.py`; dev profiles never touch OS startup); unmanaged/symlink autostart entries are left alone. Limitations recorded in `report/phase-7/integration.md`: per-user checkout-built install only (no system-wide/RPM/Flatpak/deb, signing or auto-update), extension installed disabled and needs explicit enablement + relogin, uninstall entry point expects the checkout for desktop uninstall templates, running processes are not force-killed, and live GNOME acceptance rows remain user-gated.
- **Completion decision:** pending user acceptance. Gate evidence is in `report/phase-7/integration.md` and `report/phase-7/{a-service,b-desktop}.md`.

Agent A: prepare service startup/shutdown with opt-in login startup, diagnostics, persistence/migration/retention documentation and backend packaging.

Agent B: prepare Rust desktop/extension/assets packaging, approved font licensing, user installation and UI documentation.

Together: build reviewable artifacts first, test a clean install and removal, preserve cached user data, keep the package free of user- or machine-specific paths so others could install it, verify startup/activation and recovery, and provide exact run/test commands and known limitations. Live-session activation stays under the user's control.

Gate: complete reproducible package, reversible user install/removal, evidence-based release notes and acceptance record. The advisor reviews; the user controls release and next steps.
