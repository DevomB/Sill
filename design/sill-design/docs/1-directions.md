# Directions and recommendation

Three ways for a reading surface to sit on the desktop were explored. Switch between them, over a simple and a busy wallpaper, in the Directions preview.

## A · Shelf (recommended)

A 380px column pinned to one edge. Five rewritten headlines, each with a disclosure that opens the summary in place. Everything else happens in a reading window.

- **Footprint:** about a fifth of a 1920px screen. It stays visible beside a centred or left-tiled window, which is the common case.
- **Wallpaper:** one opaque plate, so legibility does not depend on the image behind it.
- **Reading path:** glance, open a summary, press Read. Three steps, each optional.
- **Cost:** only five headlines fit without scrolling, and long summaries push lower rows down.

## B · Broadsheet

A 900px front page across the middle of the desktop: a lead story with its summary always showing, four more in columns.

- **For it:** the most editorial of the three, and the lead summary needs no click.
- **Against it:** it sits exactly where windows open, so it is covered almost all the time. It hides most of the wallpaper. One story is always promoted, which asks the ranking to be right. Summaries for the other four still need a disclosure, so there are two patterns to learn.

## C · Ledge

One line along the bottom edge: one headline at a time, with previous and next.

- **For it:** the smallest footprint, and it never competes with the wallpaper.
- **Against it:** a small selection you notice at a glance becomes a carousel you have to operate. Four of five stories are invisible at any moment. The summary has to open upward into a popover, which is the kind of floating panel the brief rules out.

## Why A

The brief asks for a selection that is noticed naturally and an easy path into reading. Only the shelf shows the whole selection at once while staying out from under most windows. It also degrades best: when a window does cover it, nothing is lost, and when the desktop is empty it reads as a short table of contents.

Two ideas are carried over from the others. From the broadsheet: mono datelines and a strict typographic hierarchy. From the ledge: nothing moves on its own.

## Assumptions

- You see the bare desktop several times a day: after login, on an empty workspace, or beside a tiled window. If your windows are always maximised, add a shortcut that shows the desktop and focuses Sill (proposed: Super + Shift + R).
- One primary monitor. On several, Sill lives on the primary one only.
- Five articles per selection, one of which may be a primer.
- The shelf follows the system dark or light preference. Ink is shown first because most wallpapers are darker than paper.
- Right edge by default. Settings, General, Shelf edge switches it to the left.

## Open questions

Neither changes the design, both change the build.

1. How the surface is placed in the desktop layer on GNOME 50 under Wayland. See the handoff.
2. Whether Wallhop is used at all. The excerpt-only state is designed to be the normal case, not the exception.
