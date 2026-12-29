# Menu bar help text

`cheaper desktop` help said "today's savings next to the clock and a savings popover". The app shows
the gateway's all-recorded-calls figure (`/metrics` `dollars.saved`) and has no popover. The two help
strings in `cli/bin/cheaper.js` and `cli/src/desktop.js` now say what it does. Text only, no behaviour
change; no test reads these strings. App change: cheaper-desktop `e1e634e`, `docs/desktop/tray.md`.
