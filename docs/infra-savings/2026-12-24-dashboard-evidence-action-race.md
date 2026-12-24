# Features tab: the action icon could be missing from a row's evidence strip

2026-12-24. Source: `cli/assets/gateway/app/dashboard.html` (`attrRowExtra`). Test:
`tests/e2e/attribution.spec.js`, "the action icon is there when the list is built after the evidence has arrived".

## What was wrong

`attrRowExtra` drew a row's strip before it recorded the row's editable states in `attrBase`, and the strip's action
icon (turn off, try on, try in shadow) is drawn only from `attrBase`. When the evidence answer arrived before the
feature list, the list was built with the evidence but without the icon, and nothing repainted it until the next
refresh. When the list arrived first, the later evidence paint drew the icon, so the fault depended on request order.

## Why it surfaced

CI runs on `dev` failed `attribution.spec.js` "the filter hides non-matching rows ..." from time to time, waiting
10 s for that icon after a reload (6b4c2264, 303ab6df, 04823a49, b05b3890, 500fa70a). The new test holds the list
back until the evidence has arrived, so the order is fixed.
