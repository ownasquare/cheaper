# UI tokens, info icon and accordion (spec 009, contracts C1 to C3)

Written 2026-12-26 for task T002 of `specs/009-ui-clutter-fixes`. The data is in [`ui-tokens.json`](ui-tokens.json); this page says what it is for and how to read it. The first check is `cli/test/ui_tokens.test.js`.

## Why this exists

The dashboard, the printed report, the website and the desktop app each carry their own colour values, and they have drifted apart (a site text colour once sat at 4.2:1 on its card while the dashboard had already been raised to 5.3:1). Requirement FR-005 asks for one value per role and theme in one file, a test per repository that fails when a surface differs, text contrast of at least 4.5 to 1, and edges and rings of at least 3 to 1, in both themes.

## C3. Tokens

`ui-tokens.json` holds:

- **roles**: 16, each with a `light` and a `dark` value (`bg`, `card`, `line`, `text`, `muted`, `accent`, `accent-hover`, `on-accent`, `bad`, `bad-fill`, `warn`, `info`, `love`, `love-text`, `focus`, `hover`). The values are the dashboard's own, so the file starts from what is shown today.
- **sizes**: space 4, 8, 12, 16, 24, 32 px; radius 8 and 12 px; target 24 px; panel height 14rem; text .72, .82, .95 and 1.6 rem. A second, compact column is not built (G12).
- **states**: default, hover, focus, pressed, selected, disabled, loading, error, each naming roles (never an opacity: a dimmed control falls under 4.5:1).
- **names**: the name each surface uses for a role. Variable names are not renamed anywhere; the file maps role to name (`muted` is `--muted` in the dashboard, `--mut` on the site and in the report).
- **pairs**: foreground and background roles with the ratio they must reach (4.5 for text, 3 for rings and marks) and the computed ratio in each theme (the test recomputes it with the WCAG formula and fails when the stored number is wrong).

Two roles are not text pairs on purpose: `line` is a quiet divider (1.27:1 on the light card, 1.15:1 on the dark card), and `love` is a fill. A control that is told apart from its surroundings by its border alone would need 3:1 for that border; the dashboard's `.info-btn` has only its `line` border. That is a known gap for T020 (draw the box and the border with `focus`/`muted` strength or fill it), not hidden by the file.

### What differs today (the lists inside the test)

| Surface | Difference | Who closes it |
|---|---|---|
| Dashboard | `--on-green` in dark is `#052e1b`; the file says `#04130b` (higher contrast on `#34d399`) | T020 |
| Dashboard | no `--green-hover` and no `--hover` variable yet | T020 |
| Dashboard | info button box is 20 px and its panel 8.5em high; the file says 24 px and 14rem | T020 |
| Report (paper) | bg, card, line, text, muted, bad and warn differ in 10 role-and-theme places (for example bg `#ffffff` against `#f6f6f8`, warn light `#8a5a00` against `#b45309`) | T063 decides which side moves |
| Website (read, not tested here) | dark `--mut` is `#8b8b95` (dashboard `#9a9aa4`); light `--bg` is `#ffffff`; `--line` `#e7e7ec`; `--accent2` as accent in light | lane C T030, with its own copy and test |
| Desktop welcome (read, not tested here) | its own greys (`#0b0b0d`, `#ececf0`, `#a6a6b0`, `#1c1c22`) and an orange accent in `welcome.js` | lane D T043 |

The lists are short on purpose. When T020 puts the file's values into `dashboard.html` it empties the dashboard lists in the test; the test fails if a listed difference stops being true or a new one appears.

## C1. Info icon (one example)

The dashboard's `.info-btn` and `.info-pop` are the base. Directly after the label:

```
<span id="cap-title">Basis</span>
<button type="button" class="info-btn" aria-expanded="false" aria-controls="cap-pop" aria-label="Explain the basis line">i</button>
<div class="info-pop" id="cap-pop" tabindex="0" role="group" aria-label="Explain the basis line" hidden>Short paragraphs, lists or a table. No action that exists only here.</div>
```

The button's own box is 24 by 24 px (the circle may be drawn 20 px), the panel has `max-height:14rem; overflow:auto` and opens in the flow under the label. Enter and Space open it, Esc closes it and puts the focus back on the button. Never inside a `<th>`. Refresh writes the panel only when its markup changed.

## C2. Accordion (one example)

The dashboard's `.ev-sec` pattern: the whole header is a button.

```
<section class="ev-sec">
  <button type="button" class="ev-sec-h" aria-expanded="true" aria-controls="sec-a-body">Section title <span>12</span> <i class="ev-chev"></i></button>
  <div class="ev-sec-b" id="sec-a-body">Body</div>
</section>
```

The first section is open, the others closed; a long body is drawn when it is first opened. On paper every body is shown (FR-087).

## Tests and affected files

- `cli/test/ui_tokens.test.js` (new): complete roles, ratios reached and stored correctly, dashboard theme blocks equal to the file apart from the listed differences, report likewise, a planted wrong value caught. Run with `node --test cli/test/ui_tokens.test.js`.
- Related and unchanged: `cli/assets/gateway/tests/test_dashboard_contrast.py` reads the same four theme blocks and must stay green; T020 edits `dashboard.html`, T030 and T043 add byte copies in cheaper-web and cheaper-desktop.
- Nothing here changes a route, a record or a number; the file is not read at runtime.
