# Per-layer savings in the peek tagline and the dashboard

2026-12-21. Branch `wt/layer-savings-ui`. This is the follow-up every layer survey left open:
"tokens and dollars avoided appear as distinct categories in the peek tagline and dashboard, and
are never blended into routing savings" (net-new spec section 7; repeated in each set's section 7).
It touches no `decide`, no `router.py`, no `fingerprints_*`, and no existing handler in `app.py`.

## What it does

| Where | Change | File |
|---|---|---|
| Gateway ledger reader | `layer_summary` now returns `bases` (how each layer's figure was reached); new `layer_summary_for_requests(request_ids)` reads exactly the named provider requests | `cli/assets/gateway/app/metrics.py` |
| Gateway route | `POST /api/v1/layers/lookup` (token-gated, read-only): body `{"request_ids": [...]}`, answer is the per-layer totals for those requests plus `estimated_layers`. One new route, declared before the catch-all | `cli/assets/gateway/app/app.py` |
| Gateway capability | the `/metrics` summary now carries `capabilities: {layer_lookup: true}` so a client can ask before it asks | `cli/assets/gateway/app/metrics.py` |
| Tagline | one extra clause after the routing sentence: `Token-saving layers, each on its own basis and apart from routing (gateway calls only): trim 12.4K tokens (provider-reported, gross, about $0.09), hoist about 3.1K tokens (net estimate).` Also `layerSavings` in `--json` | `cli/src/peek/tagline.js` |
| Dashboard | a "Token-saving layers" panel, last block of the Dashboard tab, hidden until `GET /api/v1/layers` returns a layer with a saving or a cost; one row per layer with net tokens, a value or a dash, and its basis label; no total row; the explanation sits behind an info button | `cli/assets/gateway/app/dashboard.html` |
| Release note | one entry under `## Unreleased` | `CHANGELOG.md` |

## The dashboard panel

- **Where and when.** `<div class="panel" id="layerSavings" hidden>` after `#analyticsWrap`. The page's own
  comment on the analytics block explains why a late-arriving block must be last in the tab: it starts
  hidden and appears a moment after first paint, and anywhere above another panel it pushes that panel
  down while the reader is looking at it (a layout shift the page's 0.1 budget does not have room for).
  This one follows the same rule. It stays hidden on an older gateway (404) and while the ledger holds no
  layer with a saving or a cost, so a fresh install's page does not change.
- **Source.** The page's existing `GET /api/v1/layers`, `events.layers`, whole ledger ("all recorded
  calls"). It uses the `bases` field this change adds. The dashboard is served by the gateway it talks
  to, so the route and the page are always the same build.
- **What a row says.** Net tokens (avoided minus spent; "about" in front of an estimate; red when a layer
  cost more than it saved), a dollar value or a dash whose hover text gives the reason (a model outside the
  price catalog, tokens spent, unknown basis, under one cent), and the basis label. There is no total.
- **Refresh.** Every 60 s, like the analytics block. A failed refresh keeps the last good figures and says
  so; before any good answer the panel stays out of the page and announces nothing.
- **Explanation.** Behind an info button (closed by default, `aria-expanded`, a fixed-height scrolling
  popover), not as a block of text on the page.
- **Same rules as the tagline.** The normaliser restates the tagline's: one basis per layer, an unknown
  or mixed basis is an estimate with no dollars, a layer name must be a plain identifier, keys are looked
  up as own properties only.

## Why it is built this way

**Why request ids and not `session`.** `layer_events.session` is filled from the `x-session-id`
request header (`app.py` `messages()` and `chat_completions()`), and Claude Code and Codex do not
send it (`docs/savings-tagline/2026-08-06-cheaper-savings-tagline.md`, "Known follow-ups": the
gateway-exact path "stays dormant until a harness or wrapper sends it"; the layer surveys count 0 of
94 ledger rows carrying one). So `/metrics?session=` cannot scope layer rows to a chat. The provider's
request id can: the gateway stores `anthropic-request-id` as `request_id` on every layer row
(`app.py` `_forward`, `usage["request_id"] = _request_id(upstream)`; `layers.py` and `more_layers.py`
pass it through), and the transcript carries the same id as `requestId` (`cli/src/peek/adapters.js`
line 282, "1:1 with the API call"). It is the key the per-call store already folds gateway rows into
transcript rows with (`reconcile.js`, `isStrongKey`). `(request_id, layer)` is unique, so a lookup
reads each event at most once.

**Why a capability flag.** The gateway's `/{path:path}` catch-all proxies any path it does not know to
the provider. A tagline run against a gateway built before this route would POST a chat's request ids
upstream. The tagline therefore posts only when the metrics answer it already fetched says
`capabilities.layer_lookup === true`; on an older build, a dead gateway, or a chat with no ids it makes
no request at all. Cost on the healthy path: one POST, bounded to the newest 5,000 ids and a 600 ms
timeout, only when the transcript has ids.

**Why per-layer figures are never added up.** `/api/v1/layers` already says it: trim's row is the
provider's own gross figure (`gross_cache_read`), delta and hoist are net estimates
(`net_cache_estimate`). Summing them would add a measurement to an estimate. The clause names each
layer with its own basis label, and a basis this build does not know is printed as an estimate with
no label and no dollars.

**Why dollars are sometimes missing.** The gateway values avoided tokens only. A layer that also spent
tokens (a net loss on some events) would have an overstated dollar sum, and an event whose model is
outside the price catalog has no dollar value at all. Dollars print only when the basis is known, no
tokens were spent, and no event with avoided tokens was unpriced. Otherwise the tokens print alone.

**Why it never touches routing.** Layer tokens are tokens a call did not send; routing is priced on
tokens it did. The clause is built after `computeSavings`, never modifies its `result`, and is not
written to the lifetime ledger. A test runs the same chat with and without layer rows and asserts the
routing line, the routing result and the lifetime record are identical.

## Rules and procedures it implements

- Board rule 2 (tagline files): `cli/src/peek/tagline.js` is staged, so `.githooks/pre-commit` runs
  `cli/test/tagline.test.js` through heavy-run before the commit lands.
- Net-new spec section 7 and section 8: "All savings are attributed separately", "never blended into
  routing savings".
- App development mandate, the tagline is a Stop hook on a 15 s budget: no request on a dead gateway,
  one bounded request otherwise, silence on any failure (Reliability); one POST for a whole chat
  (Speed); the same basis words as `/api/v1/layers` (Consistency).
- The Stop hook's `looksLikeTagline` rule: every `$` begins a complete amount. A test pins it.

## What else it affects

- `GET /api/v1/layers` gains `bases` inside each `events.layers.<name>` (additive). Nothing in the
  repository reads that key yet except the tagline's lookup path and the dashboard panel below.
- `Metrics.summary()` gains one top-level key, `capabilities`. No test asserted its full key set.
- The injected policy text that tells models to append the tagline is unchanged: the clause is part
  of the same single line the CLI prints.
- Harnesses whose adapter records no `requestId` (anything but Claude Code today) print no clause.

## Independent review, and what it changed

A separate read-only reviewer (given the diff and the design rules, not my conclusions) found, and I
fixed:

1. **An answer over 1 MB would have hung the tagline.** `req.destroy()` after the response started emits
   no `error`, so the promise never settled and `run()` would never have printed the chat's line. The
   promise now settles before the destroy, and a test makes the fake gateway answer 1.2 MB.
2. **The POST could go to a different port than the capability was read from.** A gateway restarting
   onto another port between the two requests could put an older build there, whose catch-all would
   proxy the ids upstream. The POST now uses the probed port, with a test that sets the environment's
   port to a dead one.
3. **`bases` dropped unlabelled events,** so a layer with some unlabelled and some gross events reported
   one known basis and could be priced as gross. Unlabelled events now contribute `""`, which makes the
   layer mixed, which both clients treat as an unknown basis (an estimate, no dollars).
4. **The panel rebuilt its markup every 60 s,** dropping focus on the info button and the table and
   resetting their scroll. It now writes only when the markup changed.
5. **The panel could be pushed down by the analytics block above it.** The first layer fetch now waits
   for the analytics block's first answer.
6. **Test claims that overreached.** A test titled "500, malformed, hang" ran only a 500; it now runs all
   three plus the oversized answer, and checks the routing line is identical to the no-lookup line.
   The dead-gateway test no longer claims "makes no lookup" (nothing was listening to count).
7. The panel test lifted incomplete source (`LS_PATH` missing from its prelude); fixed before it was
   ever green. The scroll region is now named "(scrollable)" like the page's other table regions.

Accepted, with the reason: the dashboard asks for `/api/v1/layers` without a capability check. The page
and the gateway ship together; only an older gateway process serving a newer page from disk would send
the GET into the catch-all, which forwards an allowlist of headers (no cookie, no token) and no user
data. Checked: SQLite uses the unique `(request_id, layer)` index for the `IN` lookup
(`EXPLAIN QUERY PLAN`: `SEARCH layer_events USING COVERING INDEX ux_layer_events_rid`).

## Tests

- `cli/assets/gateway/tests/test_layer_lookup.py` (new, 19 tests, 24 cases): the lookup reads only the
  named requests, a repeated id is one saving, nothing is lost across the 500-id SQL chunk boundary
  (1,100 ids, rows in three chunks), a cut list says `truncated`, the lookup and `layer_summary` agree on
  identical rows, unknown dollars stay `None`, `bases` is reported and an unlabelled event makes a layer
  mixed (also across chunks), the summary advertises the capability for a chat with no rows, and the
  route is token-gated, answered locally (never proxied), and returns 400 not 500 for a bad body.
- `cli/test/tagline_layers.test.js` (new, 20 tests): the pure normaliser and sentence rules; six runs of
  the real `run()` against a controlled gateway (the clause follows the routing line with routing and
  the lifetime record unchanged, an older gateway is never sent the ids, a chat with no ids makes no
  lookup, a dead gateway prints nothing, four kinds of failing lookup print nothing and leave the
  routing line identical); and the 5,000-id cap and the probed-port rule, called directly because
  scanning a 5,010-line transcript is seconds of CPU and under load the run's own 600 ms probe can
  time out.
- `cli/test/layer_savings_panel.test.js` (new, 16 tests): the page's real functions lifted out of
  `dashboard.html` and evaluated: placement and hidden start, no total row, the dollar rules, own-property
  basis lookup, escaping by construction, closed-by-default explanation, one click binding, no rebuild on
  an unchanged refresh, stale handling, and the fetch order after the analytics block.
- `tests/e2e/layer-savings.spec.js` (new, Playwright, the seeded real gateway with only
  `GET /api/v1/layers` stubbed): hidden with no rows and a clean console, rows with their own bases and
  no total, last panel in the tab, the info button closed until pressed, axe in the project's theme.
- `scripts/layer_savings_mutation_check.py` (new): breaks 31 rules one at a time in a private copy of
  `cli/` (tagline clause, gateway lookup, dashboard panel) and requires the named test to fail; the
  control must be green first. First run: 29 caught and two faults in the mutants themselves (an
  outdated anchor; and a mutant that removed one of two independent defences against the 1 MB hang,
  which is an equivalent mutant). Both were corrected.
- Run on 2026-12-21 through heavy-run, on the final file state of the code: node 291 of 291 (the new
  files plus `html.test.js`, `tagline.test.js`, `tagline_referral.test.js`, `inject_tagline.test.js`,
  `render_changelog.test.js`), gateway pytest 442 passed over the 14 files that call `Metrics.summary()`,
  `layer_summary` or the layer routes.
- CI on PR #68, two runs. **Head `2018da3`:** the Linux CLI step passed 888 of 889 tests; the one failure
  was `parity_gate_launcher.test.js` "no script spawns a LITERAL interpreter name", flagging
  `cli/scripts/thread-watchdog.js` (a literal `python3`), a file that was not in this change and was
  byte-identical on `origin/dev`; the Windows job failed on the same test. The watchdog thread then fixed
  it on `dev` (`pyExe()` from `src/gateway.js`). **Head `8e4581c` (this branch with `origin/dev` merged, one
  CHANGELOG conflict resolved keeping both entries):** Windows green; the Linux CLI step green, which runs
  all of this change's node tests; the gateway pytest step failed with `17 failed, 4887 passed, 1 skipped,
  2 xfailed`, and all 17 failing ids are in `cli/assets/gateway/tests/test_max_tokens_adapt.py` (observed:
  17 distinct ids, 0 outside that file, 0 in this change's files, and this change touches no
  `max_tokens` file). That is the count and file `dev`'s own baseline note records for the same red
  (inferred to be the same ids: I compared the file and the count, not each id against a stored list).
  A red pytest step makes CI skip the Playwright step, so the Playwright spec has still not run anywhere.

## Checked by hand against the real gateway (2026-12-21)

Because the Playwright spec could not run locally, the same behaviour was checked once by hand, on the
real thing and not on stubs: a private sandbox (own HOME, own metrics database, own token file, nothing
under `~/.cheaper`), the real gateway process (`uvicorn`, port 18793) on the branch's files, and five
`layer_events` rows written through `Metrics.record_layer_event` (trim twice, hoist with a model outside
the catalog, delta with spent tokens, and a shadow row).

- `GET /api/v1/layers` answered those rows with their `bases`; `POST /api/v1/layers/lookup` for four ids
  (one unknown) returned only trim and delta, `requests_asked` 4; `/metrics` carried
  `capabilities: {layer_lookup: true}`.
- The Dashboard tab in the built-in browser (a real page, `innerWidth` 1024, document visible): the panel
  showed three rows (the shadow layer left out), `trim 12.4k provider-reported, gross`, `hoist about 3.1k
  net estimate`, `delta about -1.2k net estimate` in red, a dash in every Value cell (trim's
  `$0.0062` is under one cent, hoist's event was unpriced, delta spent tokens), no "total" anywhere, the
  panel was the last `.panel` of the tab and sat below the analytics block without moving it, the info
  button toggled `aria-expanded` and the popover, and the scroll region was named "(scrollable)". The dark
  and the light theme both rendered cleanly and matched the page's other panels.
- The real `tagline.run()` against that gateway, with a transcript whose `requestId`s matched the seeded
  ids, printed: `Cheaper.app ran this chat on claude-opus-4 — no routing saving to claim. This session ran
  8.0K tokens, worth about $0.36 at list API rates. Token-saving layers, each on its own basis and apart
  from routing (gateway calls only): trim 12.4K tokens (provider-reported, gross), hoist about 3.1K
  tokens (net estimate) and delta cost about 1.2K more tokens than it saved (net estimate). See logs: ...`
- The sandbox gateway was stopped and its files removed.

This proves the route, the capability read, the POST, the normaliser, the sentence and the page together.
It does not prove that Claude Code's `requestId` equals the provider's response header (below).

## Not verified

- **The join on real traffic.** No gateway request id is stored on this machine (`decisions.request_id`
  has 0 distinct values, `layer_events` has 0 rows), so the equality of the gateway's
  `anthropic-request-id` and the transcript's `requestId` was proven only through the code's own
  convention and through fixtures, not on a real call. The first real chat through a gateway with a
  layer in `on` mode is the check; until then the clause prints for no one.
- Layer rows exist only for trim, delta and hoist. Every other layer writes counters (`GET /api/v1/layers`
  `counters`), not rows, so it has no per-chat figure to show.
- **`tests/e2e/layer-savings.spec.js` has not run.** The installed Chromium is revision 1223 and the
  pinned Playwright (1.62.1) wants 1234; a browsers folder with revision folders linked to 1223 was
  prepared, but the run sat in heavy-run's line (about twenty jobs, several needing a whole lane) and
  the one earlier attempt was stopped by the memory guard (exit 70). PR #68's CI skips it while the
  gateway pytest step fails on `dev`'s 17 `test_max_tokens_adapt.py` failures (above). The by-hand check
  above covers the same assertions once, in one theme at a time.
- **The two corrected mutants** (`T11`, `G4`) were not re-run: the 29 that were caught were caught on the
  first run, with a green control.
- Windows: the new test files use `os.tmpdir()` and 127.0.0.1 only, but were run on macOS only, and the
  PR's Windows job failed on the same dev file before reaching them.
- `chatRequestIds` sorts a record with no timestamp as the oldest, so "newest first" is not guaranteed
  for such records; the Claude Code adapter always sets one.
