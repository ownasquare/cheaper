# Gateway dashboard Features tab: contrast in every theme layer (2026-12-21 correction)

Found while auditing the three toggle surfaces after a screenshot of the web admin showed dark text on a dark card. Rendering the real gateway dashboard
(`cli/assets/gateway/app/dashboard.html`, Features tab, 196 rows from the live registry) and computing the contrast of every text node from the real styles:

| Theme | Before | After |
|---|---|---|
| dark | minimum 6.59:1 | minimum 6.59:1 (unchanged) |
| light | **2.71:1**, the label on the selected switch (508 switch buttons, 171 selected) | minimum 5.48:1 |

Cause: `.seg-btn[aria-pressed="true"]` used a fixed dark green label (`#052e1b`). On the dark theme's bright green (`#34d399`) that is 9.3:1; on the light
theme's darker green (`#047857`) it is 2.71:1. The page defines its tokens four times (dark default, OS-light media query, explicit light, explicit dark), which is
how a defect could hide from anyone looking at only one of them.

Fix: a role token `--on-green` in all four layers (`#052e1b` on the dark greens, `#ffffff` on the light green, 5.48:1), read by the selected switch, plus a 2px
keyboard focus ring on the switch buttons. `tests/test_dashboard_contrast.py` computes the contrast from the file for every layer (the selected label, and 20
text pairs the page relies on), asserts the rule reads the token and not a fixed colour, and asserts the focus state. Against `origin/dev`'s `dashboard.html`
4 of its 5 tests fail; the fifth (the existing text pairs) passes, as it should. With the existing `test_reporting.py` (which reads the same file): 144 passed.

Checked live in a browser against a sandbox gateway (own HOME, database and token, loopback only): the token was lifted out of the URL by the page as designed,
the tab listed 196 rows, and both themes measured as in the table. Not verified: hover on the switch in a real pointer session, and forced-colors mode.
