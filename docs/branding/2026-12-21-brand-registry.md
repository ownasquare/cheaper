# Brand registry: one source for every tool, provider and logo

Status 2026-12-21. Part 1 (this file's first commit): the registry, the logo assets, the shared
runtime, the Python twin, the terminal cells and their gates. Later parts (gateway pages, CLI
tables, end-of-chat clause, desktop, web) are listed under "What is not done yet".

## Corrected plan (after the design critic and the owner's override, 2026-12-21)

What differs from `design-final.md`, in the order the owner will notice it:

1. **Logos are downloaded.** The design shipped zero third-party logos; the owner's instruction
   overrides that. 31 marks are in the repository with source, terms, check date and size per
   file (`docs/branding/logo-assets.md`). Marks are drawn on the HTML surfaces only: dashboard,
   report, web. Terminals, the end-of-chat line and plugin notices stay monogram (a test reads the
   terminal projection and fails if any path data appears). The trademark and comparative
   advertising question is **not resolved** and the files are not counsel-reviewed.
2. **The desktop window is the gateway's `/dashboard`.** `cheaper-desktop/renderer/*` is loaded by
   nothing (the desktop work confirmed it: `loadFile` has zero uses). Desktop gets the dashboard's
   marks through that page, plus a registry-built splash and error page. No third-party logo is
   drawn in the tray, menu, splash or app icon.
3. **The five facts, honestly.** Harness on live gateway rows: **not nameable yet**, because no
   user-agent token is verified (the only local evidence is 4 ledger rows of unconfirmed origin
   among 94, 90 of them test-client fixtures), so a live row shows a neutral tile and its raw
   source text. Rows that carry a transcript harness are named. Mistral Vibe and Antigravity have
   no token and no installer header, so they are named only from a transcript or an exact
   configured name until a captured string is verified. Gate to close this: run
   `/api/v1/brand/sources` on real traffic from each reachable tool, then set `verified: true`
   with an `evidence` note (the validator now refuses `verified` without one). Sending an
   `x-cheaper-source` header from `cheaper install` per tool is the follow-up that makes it
   exact; it needs each tool's own config to support a custom header and is not done here.
   Reasoning is the requested level in four buckets. Tokens saved per harness is not shown (see
   below). Default versus picked model is not recorded and is never guessed.
4. **No schema added.** The `brand` object on a row is derived at read time from fields the
   gateway already stores (`requested_effort`, `source`, `harness`). New attribution fields belong
   to the feature-analytics lane; this work reads them when they land.
5. **Reasoning labels.** The gateway folds `max`, `xhigh` and any large thinking budget into
   `high`. A bucketed `high` is therefore shown as **high or above** (short form `high+`, with a
   tooltip), never as plain `high`. The fold is a registry fact that switches off with
   `capabilities.effortRaw` once raw capture exists. `max` is now a level in the registry.
6. **"Not applied by Cheaper" was false** when `ROUTER_GROK_EFFORT_ROUTING` is on (the router
   rewrites the request's effort and no applied level is stored). The words are now
   **applied level not recorded**, and the other phrase is out of the registry.
7. **Fail open.** Every public function of the shared runtime returns a safe value for any input
   (null, a number, an object whose `toString` throws, 10 KB of text, a row from an older
   gateway). A fuzz test calls each function with hostile input, with and without a registry. A
   registry with a schema the runtime does not know is refused and callers fall back to the
   neutral tile. Names such as `constructor` and `__proto__` find nothing (the desktop work found
   `harness('constructor')` returning a built-in).
8. **Terminal cells are not hue-coloured.** A terminal has one colour per entity and an unknown
   background, and the design critic measured 31 of 46 hues under 4.5:1 on a dark terminal. The
   cell is `[CC]` in the terminal's own foreground, bold on a colour terminal, with the registry
   label beside it. The `ansi` mapping is gone.
9. **The same call shows the same harness everywhere.** The reports `harness` dimension (and so
   `cheaper reports --dim harness`) now groups by the same resolution as `/logs?include=brand`
   and the dashboard chip (`reporting.harness_group`). One fixture of ten rows is asserted by
   JavaScript and Python.
10. **Packaging.** The dashboard is served out of the npm package, so the marks do ship, once,
    inside `assets/gateway/app/brand_registry.json`, next to `THIRD-PARTY-NOTICES.md`. The raw
    SVG sources, the provenance ledger, the registry source and the build tooling are excluded
    from the package, and `cli/test/brand_packaging.test.js` reads `npm pack --dry-run` to prove
    it. The design's "npm stays monogram" claim is therefore dropped for the dashboard and kept
    for the terminal data.
11. **Tokens saved per harness** is not shown. The product already has the join
    (`Metrics.layer_summary_for_requests`, `/api/v1/layers/lookup`, board row 147's layers panel);
    a later part should group those request ids by harness rather than add a second join, and
    report how many rows it covers. Not built here to avoid colliding in `dashboard.html` and
    `tagline.js`.
12. **Model defaults** (`effort_downgrade.DEFAULT_LEVEL`, five-level `LADDER`) are the first source
    for a verified "model default" on Anthropic models. Not wired: the registry's `defaults`
    field is empty at launch.
13. **Aliases are names.** `anti-gravity` and `anti gravity` resolve to Antigravity; the validator
    refuses an alias with brackets, slashes or notes.

## Why this exists

Cheaper shows which tool a person used, where they saved, which reasoning level a call asked
for, and which model ran versus which was requested. Before this, that was written down in
eight places that disagreed (the peek adapter labels, the installer labels, the tagline
targets, the dashboard's family table, the desktop's family table, the web's tool tiles, three
inline sprites and the docs). A tool could be "Codex" in one place, "Codex CLI" in another and
a lettered tile in a third, with a different colour in each.

The owner asked for every tool and provider to carry its logo wherever people see it, and for
the same words everywhere. That needs one source and a test that fails when a surface goes its
own way.

## The shape

```
cli/src/brand/registry.json              SOURCE, hand-edited: 55 harnesses, 10 providers, copy, tokens
cli/src/brand/marks/<id>.svg             SOURCE: 31 logo files, canonical, one path each
cli/src/brand/marks/PROVENANCE.json      SOURCE: pack, file, source URL, sizes, SHA-256, owner approval
cli/src/brand/sanitize.js                the strict SVG intake (paths only)
cli/src/brand/validate.js                the registry rules (also what the generator enforces)
cli/scripts/brand-intake.js              owner intake: validate an SVG, write the canonical file and its record
cli/scripts/sync-brand.js                generator and drift gate (--check is in npm test)
  -> cli/assets/gateway/app/brand_registry.json   GENERATED wire file: the gateway serves and pages inline it
  -> cli/src/peek/marks.data.js                   GENERATED terminal table
  -> docs/branding/logo-assets.md                 GENERATED list of every downloaded file
  -> docs/branding/harness-table.md               GENERATED roster table
cli/assets/gateway/app/brand_core.js     the shared runtime (browser, Node, desktop, web)
cli/assets/gateway/app/brand.py          the Python twin
cli/src/peek/marks.js                    terminal cells (pure key lookup)
cli/src/brand.js                         CLI entry: the core, initialised, plus the cells
```

Two id spaces are never merged: a HARNESS is the program a person types into (a rounded square
chip) and a PROVIDER is the model family the gateway names from a model id (a round chip). A
string such as `codex` or `claude` is legitimately a harness key and a provider alias, so the
caller picks the space.

## Resolution (the same in JavaScript and Python)

* `norm`: ASCII lowercase, controls stripped, whitespace collapsed, 64 characters at most. No
  regular expressions in the matching, so the two languages cannot disagree on a dialect.
* `harness(raw)`: exact match on a harness key, label, long label or alias, else unknown.
* `classifySource(source)`: for the gateway's stored request source. Strip ONE trailing
  ` (<family>)`, then an exact key or alias, else the first token if it equals a VERIFIED user
  agent token. No prefix, no substring: `claude-cli-evil` and `xclaude-cli` match nothing.
* A user agent token is inert until `verified: true`. None is verified today, so a live gateway
  row with no transcript harness shows the neutral tile and its raw source text. See
  "What is not done yet".
* Provider chips come from the price catalogue only (`pricing.resolve_model(id)["family"]`),
  never the regex `pricing.detect_family`, which files `ollama/mistral:7b` under meta.

## Logos: what was downloaded, and the stance

Decision: the owner instructed, in the task brief of 2026-12-21, that logos must be downloaded
and added for each AI tool whose token spend Cheaper changes. This overrides the design's
"nothing is downloaded" default. Each mark's `ownerNote` carries those words.

* 31 files, 28,289 bytes in total, from two packs recorded in `PROVENANCE.json` and listed with
  source URL, original and committed size and SHA-256 in `docs/branding/logo-assets.md`:
  `@lobehub/icons-static-svg` 1.107.0 (MIT) and `simple-icons` 16.41.0 (CC0 1.0; Warp and Zed
  only). Licence texts are in `cli/src/brand/marks/THIRD-PARTY-NOTICES.md`.
* Only the monochrome `currentColor` variants are used. One file serves light and dark, tinted
  by the tile colour. The colour variants carry gradients, filters or masks, which the intake
  refuses.
* Stored in the repository, no hotlinking, no runtime fetch, no remote image. The gateway pages
  carry `Content-Security-Policy: img-src 'self' data:` (a later part).
* Logos are drawn only on HTML surfaces (dashboard, report, web); the desktop window shows the
  dashboard, so it gets the dashboard's. Terminals, the end-of-chat line and plugin notices carry
  names and ASCII monograms only (`brand_packaging.test.js`).
* Nominative use: a logo appears only beside the name of the tool or provider it identifies.
  The MIT and CC0 licences cover the files; the logos are trademarks of their owners and neither
  pack grants trademark rights. Cheaper is not affiliated with or endorsed by them
  (`brand.legalNotice`). This has not been reviewed by counsel and no vendor's own brand
  guidelines were read.
* Tools with no clearly licensed mark found stay on the monogram: Aider, Continue, Amazon Q,
  Tabnine, Cody, Bolt, Droid, Crush, OMP, OpenClaw (its file needs a clip path the intake
  refuses) and Pi (the pack's "Pi" mark is not verified to be PI.dev's, so it was not used).
* An unidentified tool gets a dashed round tile with the first letter of its raw name, never a
  registered monogram or hue.

## The display contract

The same facts in the same words on every surface; the words live in the registry's `copy` table
and `brand_core.describe(row)` builds them. `cli/test/fixtures/brand/describe.golden.json` holds
hand-derived known answers; the core asserts them here and the vendored core in cheaper-web and
the bundled core in cheaper-desktop assert the same file.

| Field | Wording | When the gateway does not know |
|---|---|---|
| Harness | `Claude Code`, `Claude Code (sub-agent)` | neutral tile and the raw source, tagged `(unidentified)` |
| Requested / Served | `Routed to X (requested Y)`, `Ran on X (...)`, `not served (HTTP n)` | `not recorded` |
| Reasoning | `medium (requested)`; a bucketed high is `high or above (requested)` (`high+` in a narrow cell); `none` is shown as `none or not captured` | `not recorded` |
| Saved | `$0.42 measured`, `$0.31 estimated`, tokens only with their own basis | `- (reason)` |
| Default versus picked | never shown: the gateway cannot tell a harness default from an explicit pick | the pair is Requested to Served |

"Reasoning applied" needs the raw-effort capture inside `messages()` and `chat_completions()`,
which belong to the router owner (board rule 1). It is reported as not done, and the tooltip says
`applied level not recorded`, never that Cheaper did not apply it.

### Where the end-of-chat line differs from the other surfaces

The line a harness prints (`tagline.js`) and the tables share the registry's words for the tool
(`Harness: Claude Code`) and for reasoning (`Reasoning: mostly high or above (31 of 38 calls)`),
because the optional clause is built by the same `contextSentence`. They differ on purpose where
the hook grammar or the line's purpose requires it:

| Fact | Chat line | Dashboard, logs, reports | Why |
|---|---|---|---|
| Saved | lifetime and per-chat sentence, `~$0.42`, a `~` marking an estimate | `Saved: $0.42 measured` or `estimated` per row | the line is one short ASCII sentence the hooks accept; it is a running total, a table row is one call |
| Model | `haiku tier` | `Routed to claude-haiku-5-5 (requested claude-opus-5-5)` | a tier is the line's own vocabulary; a row names the model id |
| Reasoning | only when the clause is on, one aggregate sentence | one level per row | a chat has no single level |
| Tool | only when the clause is on (default off) | always | the person already knows which tool they typed into |

The line's existing wording is not changed (many suites pin it); making it say "measured" or a
model id is a product decision for the owner, listed under the open items.

## Gates in this part

| Gate | File | Red control |
|---|---|---|
| Registry rules | `cli/test/brand_registry.test.js` | 14 named mutations each turn a rule red |
| Generated files current | same file, `sync-brand --check` (in `npm test`) | a stale projection exits 1 naming the file |
| Mark intake | `cli/test/brand_marks_intake.test.js` | 26 hostile SVGs rejected; every committed mark canonical, hashed, approved |
| Resolver parity | `cli/test/brand_parity.test.js`, `cli/assets/gateway/tests/test_brand_parity.py` | one fixture file, two languages |
| Display contract | `cli/test/brand_core.test.js` | a copy edit changes the golden |
| Contrast | `cli/test/brand_contrast.test.js` | all 360 hues, both themes, computed from the colours the CSS uses |
| Terminal cells | `cli/test/brand_terminal.test.js` | capability matrix, ASCII only, unknown never branded |
| Provider lookup | `cli/assets/gateway/tests/test_brand.py` | the regex answer and the catalogue answer are both pinned |
| Cross-surface drift | `cli/test/brand_drift.test.js` | a hard-coded name or logo injected into the real dashboard, a pasted mark path, a roster label that disagrees |
| Dashboard cells | `cli/test/dashboard_brand.test.js` | the page's own cell functions run against the real runtime; unknown stays unbranded |
| Terminal tables | `cli/test/brand_cli_cells.test.js` | alignment shifts by exactly the cell; pipes unchanged; the cell carries no hue |
| Fail open and honest labels | `cli/test/brand_failopen.test.js` | hostile input to every function with and without a registry; `constructor`; unknown schema; `high or above`; forced-colors specificity beats every theme layer; the cross-surface harness fixture |
| Packaging | `cli/test/brand_packaging.test.js` | `npm pack --dry-run`: one wire registry and its notice ship; no raw SVG, ledger or tooling; terminal data holds no path |
| Gateway over HTTP | `cli/assets/gateway/tests/test_brand_routes.py` | routes, placeholders, CSP, `include=brand` (not yet run under pytest, see Measured) |
| All of the above | `cli/scripts/check-brand-mutations.js` | 26 named mutations (M1 to M26), each must turn its named gate red |

## How to add a harness or a provider

Edit `cli/src/brand/registry.json` (unique key, two-letter unique monogram, integer hue 60 to
359, aliases unique inside the space), run `node scripts/sync-brand.js`, commit the source and
the four generated files together. `npm test` fails if they differ.

## How to add a logo

Download the file, put the pack facts and the owner's words in a manifest, run
`node scripts/brand-intake.js --manifest <file>`. It refuses without the owner's words and
refuses any SVG that is not plain filled paths. Point the entity's `mark` at the new id and run
`sync-brand`.

## The gateway and the pages

* `app.py` fills every page placeholder in ONE function, `_render_page`: the chart primitives,
  the brand runtime (`__BRAND_LIB__`), the registry (`__BRAND_DATA__`, escaped so it cannot
  close its `<script>`) and, last, the report payload (so a payload string that happens to
  contain a placeholder name is never expanded). `/dashboard`, `/report` and
  `/api/v1/report.html` all use it, which also fixes the standalone report, which used to ship a
  literal chart placeholder.
* Every HTML page carries `Content-Security-Policy: img-src 'self' data:`. A policy naming only
  `img-src` restricts nothing else, and no page needs a remote image.
* `GET /api/v1/brand` (token-gated, ETag, 304) returns the wire registry; it answers
  `{"schema":0,"available":false}` when the file is missing. `GET /api/v1/brand/sources` (read-only,
  token-gated) lists the gateway's own stored client strings and model ids with what each resolves
  to, strings and counts only, the capture tool for user-agent tokens. `/healthz` gains a `brand`
  block of hashes.
* `include=brand` on `/logs` and `/api/v1/logs` adds exactly one key, `brand`, to each row,
  derived at read time (nothing is stored): the harness (key, basis, sub-agent), the served basis
  (a non-2xx row is "not served"), the provider of the requested and served model (catalogue
  only), and the reasoning level the caller asked for. Without the flag the rows are what they
  were. `reporting.metrics_events` also returns the gateway side map (id to effort) so a folded
  row keeps its requested effort.
* Dashboard: the harness cell is a chip plus the registry label in Monitor, Savings by tool, Logs,
  the Reports harness dimension and the peek card; Logs shows provider tiles beside the requested
  and served models and a new **Reasoning** column. The column is LAST so every existing column
  keeps its index (`tests/e2e/compliance.spec.js` reads cells by index). The printed report draws
  the same tile beside its harness key and prints it as a plain outline.
* No router, `decide`, `messages()` or `chat_completions()` change. "Reasoning applied" needs the
  raw-effort capture inside those handlers and belongs to the router owner; it is not done, and
  the column's tooltip says "not applied by Cheaper".

## The terminal

`cheaper peek`, `cheaper logs --terminal` and `cheaper reports --terminal --dim harness` put an
ASCII cell (`[CC]` for a harness, `(OA)` for a provider, `[--]` for anything the registry does not
know) in front of the name. It is TTY-only (`CHEAPER_MARKS=never` is the screen-reader switch,
`always` forces it; `NO_COLOR` strips the bold of the new cell only; the cell is never hue-coloured), so a pipe, a file, CI or a test
prints exactly what it printed before, and with the cell on the header and every row move by the
same five characters, so the columns stay aligned. `logs` shows the registry label behind the cell
for a recognised source and the raw text behind `[--]`; it also asks the gateway for `include=brand`
and adds a **Reasoning** column (after Decision, in the table's own words: a level, `none*`, or an
em dash for not recorded) only when at least one row carries the level the caller asked for. The
`reports` Composition heading now names the dimension that was asked for (it said "by served model"
for every `--dim`); the default is unchanged. `cheaper peek --json` and `logs --json` carry no new
brand object from the CLI itself: `logs --json` passes through whatever the gateway sends.

## Measured

* Wire file 35,813 bytes (marks 25,246 of them); `brand_core.js` 20,680 bytes. The served
  dashboard is 359,290 bytes (351 KB) against the 400 KB budget in `tests/e2e/perf.spec.js`, so
  the brand adds about 66 KB of the headroom the other dashboard changes share. It was 294 KB
  before. That figure is the sum of the files on disk, not a browser measurement.
* The Python route tests could not run on this Mac while its load stayed at 28 or more (the
  runner refused: "NOT RUN"). They are queued with a long wait; until a run completes the
  gateway behaviour is checked only by a hand-run script that drives the real app through
  `TestClient` (30 checks, all passing), which is not a pytest result.

## The end-of-chat clause

`cli/src/peek/tagline.js` can append one short sentence, ` Harness: Claude Code.`, before the
"See logs" link, built by `brand_core.contextSentence` from the registry label so the pasted
line, `cheaper logs`, the dashboard and the desktop name the tool alike. It is OFF by default
(`CONTEXT_DEFAULT = false`, or `CHEAPER_TAGLINE_CONTEXT=on|off`): a person already knows which
harness they typed into, and the line is pinned by many tests. When off, the line's bytes are
exactly what they were. When on it is plain ASCII, one line, no dollar sign, placed before the
link so the line still ends with it, appended only to a line that already prints, and accepted by
both copies of the hooks' `acceptTagline` grammar. A reasoning-level sentence is not added: the
gateway does not expose a per-chat level, so it would read "none or not captured" on every
chat. Gate: `cli/test/tagline_context.test.js`, plus the pinning suites `tagline`, `peek`,
`inject_tagline`, `tagline_layers`, `tagline_referral`, `tool_diet`, `tagline_install` (all green
with it off; `layer_display_bases.test.js` has one failure, "every ledger basis a second-wave
layer module on this tree writes has a display row and fits the ledger", which fails by the
same name on a detached origin/dev control tree, so it is not from this change). Turning the
clause on is the owner's first switch.

## What is not done yet

A `brand` object in `peek --json`, per-harness tokens saved, a verified user-agent token for any tool, `x-cheaper-source` from `cheaper install`, the darwin
Playwright baselines for the dashboard Logs screens (the new column and tiles change
them; they must be regenerated on the reference Mac and each diff reviewed), per-chat layer
tokens, and the raw-effort capture. Raw-effort capture belongs to the router owner. No user agent token is verified: capture
real strings with the audit route, then mark them verified.
