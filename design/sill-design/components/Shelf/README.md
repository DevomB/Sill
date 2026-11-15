The desktop surface. A fixed-width plate above the wallpaper and below every window, listing the current selection.

**Give it:** the selection (five articles), the update status, and how many saved unread articles exist.

- Pin it `space-5` from the top right of the work area. Paint it on `plate` at `plate-opacity`.
- It grows with content and scrolls inside itself past the bottom margin.
- It never raises itself above a window, takes focus on its own, or animates unprompted.
- The footer always holds one status line and Different selection. A state may add one action before it.
- Do not add a search field, tabs, unread counts or a scrollable archive. The shelf is the current selection and nothing else.
- The header holds two buttons after the freshness text: Library, then settings.
- The shelf edge setting moves the plate to the top left. Nothing inside is mirrored.
