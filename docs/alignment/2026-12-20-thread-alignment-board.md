# Cheaper thread alignment board

Created 2026-12-20 on `dev`. One board for every live Cheaper thread across
`cheaper-app`, `cheaper-desktop` and `cheaper-web`. Each thread updates its own row when it
starts a step, finishes a step, opens or merges a PR, or stops. A row that has not changed in
a day is stale and must be re-read before anyone relies on it.

Evidence in this file comes from the session list, `git status`, `git worktree list` and
`git log` on 2026-12-20. Transcripts were not read, so every "last doing" entry is marked
`unverified` until its owning thread confirms it.

## Hard rules

1. **Router `decide` path has one owner.** The thread named in the Router row owns every edit
   to the decide function and its callers. Every other thread submits a proposed patch as a
   review comment on that thread's PR. No other thread merges a change to the decide path.
2. **Tagline edits on `dev` land or revert before anything else merges.** `cli/src/peek/tagline.js`
   and `cli/test/tagline.test.js` are shared across every harness Stop hook. Until the Tagline
   row is `landed` or `reverted`, no other PR that touches `cli/src/peek/` merges.
   **Enforced:** `.githooks/pre-commit` blocks any commit that stages `cli/src/peek/tagline.js` or
   `cli/test/tagline.test.js` unless the tagline test passes (run through heavy-run). It is a
   pass/fail check, not a judgment about the diff. Each clone must run
   `git config core.hooksPath .githooks` once; it is not automatic.
3. **Paid tier billing contract source of truth is `cheaper-web`.** `cheaper-desktop` is the
   consumer. Desktop must not define or change billing API fields. Pricing changes start in
   the web repo.
4. **A half-finished spec is never silent.** A thread that stops mid-spec writes its row to
   `stalled`, with the last step it finished, the next step, and a resume or kill decision
   requested from the user.
5. **Commit each finished file immediately** on `dev`, with explicit paths, then push to
   `origin/dev` and read it back.

## Thread rows

Status values: `active`, `stalled`, `pr-open`, `landed`, `reverted`, `closed`.

| Thread (session) | Repo | Scope | Branch / PR | Status | Last doing (source) | Next / decision |
|---|---|---|---|---|---|---|
| Codex capability-matched router spec (`local_10d3b300`) | cheaper-app | capability-matched routing; decide-path owner | all merged: PR #3 `e5fb021` (Codex fingerprints, vendor dispatch), K1 PR #7 `5a4cccd`, infra seam PR #9 `470dc34` and PR #10 `6041ef2`; my branches and worktrees removed | landed, idle | K1 fix (UTF-8 stdin in the parity gate) is on `dev`; both Windows runs on PR #7 passed (runs 50701413933, 50701394441). Reviewed as decide-path owner: PR #10 (found and had fixed a `context_management` leak into the Meta fallback; re-verified, 524 passed on a merged tree, mutant caught), the catalog refresh `78381c8` (no objection), and the Kimi `app.py` patch (already on `dev` as `b76e710`; my independent apply matched it byte for byte, 747 control vs 777 patched, by test name). Dev Linux CI at 02:25 UTC: the last completed runs are green; two earlier red runs had one different CLI test each, cause unverified. | **Open, nobody started:** spec section 6 retry-rate learning loop (needs a retry field in telemetry); real Codex model ids and prices (`peek/models.js`, `sync-prices.js`); `sync-prices.js:276` reads stdin with the locale code page; `peek` carries Claude fingerprints only; three pinned rubric gaps; no controlled gate probe from this session (cannot restart itself). Decision log row for the decide-path owner stays as written. |
| Cheaper Router v2 capability-matched routing spec (`local_13460011`) | cheaper-app | capability-matched routing | PR #5 | active | last activity 23:55 UTC (session list) | Candidate decide-path owner. **Decision needed:** confirm which of the two capability-matched sessions owns `decide`. |
| Gemini Antigravity capability-matched routing spec (`local_54ffc0a2`) | cheaper-app | Gemini/Antigravity routing layer | landed on `origin/dev`: `fingerprints_gemini.py`, `decide_for_vendor` seam in `router.py` (append-only, `decide()` untouched), 4 quarantined catalog ids, 43 tests; effort cap `4599cdb` (owner: cap at caller effort). Branches and worktrees removed. | landed, active (not stalled; this row was wrong) | Not wired to any live route: no Google-facing route exists. Not deployed. Facts about Google's models are the owner's and unverified. Source: `docs/gemini-routing/2026-12-20-gemini-antigravity-router.md`. | **Decisions:** add a Google-facing route that calls `decide_for_vendor`, never `decide()`; Carbon vs Neon for HARD work on Antigravity (3x weight). Touches no `decide` code. |
| Model router rubric parity fixes (`local_f47271a6`) | cheaper-app | rubric parity | PR #1 | pr-open, idle | last activity 23:24 UTC (session list) | Review and merge decision by owner. Does not touch decide path unless verified. |
| Cheaper router v2 DeepSeek routing spec (`local_696a7a89`) | cheaper-app | DeepSeek provider routing | PR #4, `wt/deepseek-routing`, base retargeted to `dev` (PR #3 merged as `e5fb021`); head `3c98713`; worktree still on disk | pr-open, waiting on review | `fingerprints_deepseek.py` (46 cases) and the vendor registration in `router.py`; owner decided 2026-12-20 that DeepSeek never escalates to Pro (`cap_model_map`, wired through `app.py` `_serve_cap`). `decide()` is not edited; one caller, `app.py`, is. Local, merged head: 409 passed, 2 skipped on nine gateway files; node `policy_parity` and `install` 74 of 74; a mutant that disables the cap turned 3 tests red. PR CI is red on 14 Playwright specs, the same 14 names that fail at PR #3's head `9fe29d8` (matched by spec name to K2, K3, K4, not test by test). The Windows job also fails; its failing names were not compared. Commented on PR #3 (`issuecomment-7898502965`). Source: `docs/model-routing-installer/2026-12-20-router-v2-deepseek.md`. | **Decide-path owner (`local_10d3b300`):** review the `app.py` seam (`_serve_cap`, and `vendor="deepseek"` passed to `decide`) on PR #4. I do not merge it. Not verified: the DeepSeek 1-100 dial, benchmark scores, cache-hit rate and holiday table (labelled unverified in the doc); the repo price catalog is stale for DeepSeek and has no `deepseek-flash` id, so that id gets no dollar ceiling. |
| Cheaper Router v2 Kimi routing (`local_b9d9dd75`) | cheaper-app | Kimi provider routing | landed on `origin/dev` as `b276f0b`; branch and worktrees removed | landed | Kimi K3 fingerprints, model selection, K2-series hard block (`DeprecationError`), and a priced `moonshot` family so the cross-vendor guard covers `kimi-*`. Gateway suite 880 passed vs 766 at a control on `d75cfe4` with no Kimi code, identical by test name (the 114 additions are the new file); 10 of 10 mutants caught; the 2 failing JS tests (`inject_tagline` savings line, `store.test.js` concurrent mutators) fail identically at the control. Touches no `decide` code; `router.py` equals `origin/dev`. Source: `docs/model-catalog/2026-12-20-kimi-routing.md`. | **Decisions needed:** (1) **decide-path owner, optional:** `docs/model-catalog/2026-12-20-kimi-decide-for-vendor.patch` (a `decide_for_vendor` entry, 11 added lines, plus 10 tests) is NOT applied and is not needed to serve Kimi: `chat_completions` calls `decide_kimi` directly (`app.py`, line 1265) and nothing calls `decide_for_vendor`. Apply it only if the dispatcher is ever wired. (2) **Applied** to `origin/dev` as `b76e710` (docs `8fc43c8`) on the owner's instruction ("Apply the patch", 2026-12-20), by this thread, as the owner's explicit departure from hard rule 1 for this one patch; it touches `chat_completions` only and not `decide` or `decide_for_vendor`. Gateway suite at `83465a4`: control 1632 passed vs 1662 applied, identical by test name; 7 of 7 mutants killed. **Reviewed by the decide-path owner (`local_10d3b300`), no objection under rule 1**, as that session reported in chat (not re-run by this thread): it re-applied the patch independently and got `app.py` and the test file identical to `origin/dev`; control 747 vs 777 passed, 30 added, 0 missing, 0 status changes; 4 mutants caught. Not covered by that review: the whole gateway suite, JS, CI, any real Moonshot call. Moonshot's `/v1/models` and `/v1/chat/completions` paths and Bearer scheme confirmed by a key-less probe (401s); a valid-key call is still unverified. Metrics-on-410 and membership closed by recorded defaults (see the doc). `peek` reports $0 saved on Kimi rows. `render-changelog.js --check` fails identically before and after this lane (`## Unreleased` heading), not ours. **Decided (owner, 2026-12-20):** K3 trigger kept as the brief wrote it (context above 262,144 or `max` effort), recorded in the decision log. K3 and K3.1 Pro prices were not read from Moonshot's tables (empty in the fetch). |
| Cheaper Router v2 Grok routing spec (`local_296e32f7`) | cheaper-app | Grok provider routing | `wt/grok-wire-verified` (unverified mapping) | active | last activity 23:55 UTC | Patch-only on decide path. |
| Qwen routing spec for Cheaper Router v2 (`local_ff5ce366`) | cheaper-app | Qwen provider routing | landed on `origin/dev` as `444af53` (PR #8, merged 2026-12-21 on the owner's instruction, under the K2-K4 waiver); worktree removed | landed | `fingerprints_qwen.py` plus `QwenRoute` and `decide_qwen` appended to `router.py` (+233 lines, 0 removed), registered in the v2 vendor tables. Gateway suite 910 passed, 2 skipped vs 766 passed, 2 skipped at a same-base control (+144, same skips); 24 of 24 mutants caught; policy parity 170,400 decisions; node tests 182 of 182. PR CI: CLI suite, all three parity gates and gateway pytest pass on Linux; the only failures are the same 14 Playwright tests that fail on `dev` at `cc431f1` and `b276f0b` (8 K2, 5 K3, 1 K4; compared by name). **CI on the merge commit `444af53` (runs 50709177875 Linux, 50709177962 Windows): both succeeded, including the Playwright E2E stage**, so the 14 K2/K3/K4 tests pass at that commit. Between PR #8's parent `cc431f1` and the commit it merged onto, `dev` changed `dashboard.html`, `pricing.py` and `tests/e2e/perf.spec.js`, `regression.spec.js`, `seed.js`; **which commit fixed K2-K4 was not determined**, and this PR did not touch those files. Remote branch `wt/qwen-routing` deleted (its tip `267333f` is in `origin/dev`). Touches no `decide` code and is not called from `app.py`. Source: `docs/qwen-routing/2026-12-20-qwen-router.md`. | **Decisions needed:** (1) **owner:** confirm the spec assumptions the PR flags: the Coding Plan's covered-model list is not given (only the exclusion), and `high` is read as `xhigh`. (2) serving Qwen needs a Qwen upstream and a source for live quotes, plan counters and the retry number (separate change; wiring `app.py` is a patch for the decide-path owner). (3) local branch `wt/router-v2-qwen` is superseded and unpushed; deleting it needs `git branch -D` and the owner's OK. |
| Cheaper Router v2 Meta Muse spec (`local_e3bd273c`) | cheaper-app | Meta routing | landed on `origin/dev`: router and fingerprints `ec9b841`, `12c37b4`, `b7334b0`; gateway wiring `445e44e`. Branches `wt/meta-router` and `wt/meta-wiring` and their worktrees removed | landed | `fingerprints_meta.py`, `decide_meta` and `meta_fallback_route` appended to `router.py` (`decide()` untouched), and the wiring: `meta_gateway.py` plus `app.py` edits in `messages()`, `chat_completions()` and `_forward` (off unless `ROUTER_META_UPSTREAMS` is set; `ROUTER_META_FALLBACK=true` overflows a quota-exhausted answer to Meta). Gateway suite 1187 passed, 1 skipped, 7 xfailed on the merged tree; policy parity in sync across both runtimes. Mutations on the wiring (caller credentials forwarded, every 429 read as exhaustion, flag ignored, Meta-named request falling into `decide()`, effort fields not stripped, fallback exception propagating) each turned named tests red. **Not verified:** no real Meta provider was contacted; prices, benchmarks, URLs and model ids are the owner's spec figures or operator config. No Anthropic/OpenAI translation, passive health only, quota signal is a heuristic. Source: `docs/meta-routing/2026-12-20-meta-gateway-wiring.md`. | **Decide-path owner (`local_10d3b300`): review needed.** The wiring edits callers of `decide()` (`app.py` handlers and `_forward`) and was pushed on the owner's instruction (rule 1 not followed by this thread). It also overlaps the infra-layers seam and the `wt/gw-safeguards` rewrite of the two `_forward` calls; whoever lands second reconciles with the Meta fallback callback. **Owner:** verify Meta prices and a real provider before enabling anywhere. |
| Cheaper Router v2 Mistral Vibe routing (`local_8d773dab`) | cheaper-app | Mistral routing | landed on `origin/dev` as `ebdc9f9` (re-point) after `37fe924` (the catalog refresh, `wt/catalog-refresh`'s 7 commits plus the merge); both branches' worktrees of this session removed | landed | Owner said "Land it" (2026-12-21). **Catalog refresh** landed first: merged 61 commits of `origin/dev` in, fixing what a clean textual merge hid: three Gemini 4 ids defined twice (priced twice), re-derived pins 94 / 78 / $2072.30, and a Codex test expecting the shut-down `gpt-5-mini`. **Mistral re-point** then landed: Nano / Flash / Large 4 are the route targets, pins 94 / 81 / $2117.055. Gates on each merged tree: price sync, routing parity 234,720 decisions agree, JS 464 of 465, Python 1042 passed. The 1 JS failure (`store.test.js` CONCURRENT MUTATORS tombstone) fails on `origin/dev` too, cause unverified. Touches no `decide` code. Source: `docs/model-catalog/2026-12-20-mistral-route-targets.md`, `docs/model-catalog/2026-12-15-catalog-refresh.md`. | **Decisions needed (1 resolved):** (1) ~~Gemini 4 tiers~~ **decided 2026-12-21: keep `origin/dev`'s** (neon opus, hydrogen sonnet); see the decision log. (2) ~~decide-path owner review of `_FALLBACK_MODELS`~~ **reviewed 2026-12-21, no objection** (`local_10d3b300`, by message; it read and ran things on an archive of `origin/dev` and edited nothing). Its own observations, which I have not re-run: the literals and the catalog agree on the three 5.5 ids with pricing loaded and with `_PRICING` emptied, so the empty-pricing path is not a behaviour change; `test_router.py:876` guards the literals. No test forces empty pricing (its run was one-off). (3) **owner:** `wt/catalog-refresh` (its own worktree) is now fully contained in `origin/dev`; its session can remove it. Not verified live: the upstream id `mistral-large-4` vs `mistral-large-4-0`. |
| Cheaper tagline lifetime branding and referral (`local_24d0980b`) | cheaper-app | tagline lifetime line, referral | `wt/tagline-referral` (merged, branch and worktree removed) | landed | `fe72712` on `origin/dev`: lifetime-only line names the brand (committed from another session's uncommitted diff at the owner's instruction). Referral line (`501d5bc`) merged to `origin/dev` in the merge commit `35758dd`: free-tier only, $1 threshold, 30-day cooldown, after See logs. `tagline_referral`, `tagline`, `inject_tagline` and `tagline_install` 72 of 72 pass via heavy-run (runs `20261220T184426-14673`, `20261220T184453-17580`). | Hard rule 2 is satisfied. Open for the owner: nothing writes `tier: "free"` to `~/.cheaper/config.json` yet, so the referral line never prints until a writer exists. |
| Model savings waterfall visualization (`local_4855546d`) | cheaper-desktop | savings waterfall UI | none verified | active | last activity 23:55 UTC | Consumer of router output only. No billing contract changes. |
| Cheaper desktop paid tier spec (`local_0d587ff2`) | cheaper-desktop | paid tier spec | none verified | active | last activity 23:55 UTC | **Consumer of billing contract.** Must follow `cheaper-web` as source of truth. |
| Cheaper paid tier pricing spec (`local_0510c30f`) | cheaper-web | pricing spec | none verified | active | last activity 23:55 UTC | **Source of truth for billing API contract.** Its decisions go in the decision log below. |
| Cheaper web repo upgrade spec (`local_5cd7366e`) | cheaper-web | web repo upgrade | none verified | active | last activity 23:55 UTC | Coordinate with the pricing spec above on any shared billing fields. |
| Disk space exhaustion from stale worktrees (`local_9964fb05`) | scratch workspace | worktree cleanup | n/a | idle | last activity 2026-12-15 (session list) | Idle since 12-15. Its findings belong to the worktree sprawl item below. Close if nothing is pending. |
| Six infra token-saving layers spec (`local_d0b35742`) | cheaper-app | compression, tool dedup, early termination, batching, trimming, semantic cache | PR #9 (`470dc34`, phase 0), PR #10 (`6041ef2`, the seam) and PR #11 (`f3b58be`, 02:43Z, layer 3 shadow sentinel, CI 4 of 4 passed) are all **merged** into `dev`. `dev` and `origin/dev` were identical at `077db7e` when I checked, and hold all of this thread's code, tests and docs. All three worktrees and local branches are removed. The remote branches `wt/infra-layers-p0`, `-seam` and `-shadow` are merged but still exist: a release guard refused `git push --delete` (`RELEASE_BLOCKED: direct release command is disabled`), so the owner deletes them | **stalled** (work landed; layers 4 to 6 not built; decisions requested below) | Plan approved (decision log, 2026-12-21). Phase 0: 240 tests passed, mutation check 7 of 7 caught, no handler edits: `layer_events` table, pure trimming core with one entry point `layers.apply_request(body, headers, *, cfg, family, session, model, record_event) -> (body, headers, on_complete)`, stream and body parsing of `applied_edits`. **Found after approval:** two unmerged, local-only branches from 2026-12-15, `wt/gateway-optimizer` (`optimize.py`) and `wt/gw-safeguards` (`safeguards.py`, exact-response cache, Batch API routing), both 83 commits behind `dev`, overlap layers 3 to 6. Feasibility doc section 10. | Owner decided 2026-12-21: those two branches are **reused as source**, not landed and not deleted. Seam review by `local_10d3b300`: their own check on a merged tree passed 524 tests, they found one defect, fixed in `d512531`, then landed it on the owner's instruction. Layer 3 shadow sentinel built on the owner's go (PR #11: 872 tests passed, mutation check 13 of 13 caught; real-traffic share unknown until the flag has run). **Rule 4, stopped mid-spec.** Last step finished: PR #11, the layer 3 shadow sentinel, merged. Next step: layer 6 response cache ported from `gw-safeguards` `cache.py`, which needs its **own second seam** (a handler hook that can answer before the upstream call), to be sent to `local_10d3b300` as a patch the same way. **Decisions requested from the owner:** (1) may the response cache store prompts on disk; (2) resume or kill layers 4 to 6; (3) delete the three merged remote branches above. Also open and not built: a read surface for `Metrics.layer_shadow_summary()` (dashboard and CLI, other threads' ground), the net-saving holdout for trimming, the compaction round-trip probe, and a flag-on trial on real sessions to learn the shadow share. The sibling row below can call the same `apply_request` shape. **CI, unattributed, needs an owner:** Linux CI on `dev` fails intermittently with one CLI test process killed by `signal: 'SIGTERM'` (autostart:369 on PR #9's run, inject_tagline, install, html on others). The same signature is in `dev` runs that predate #9 (`428cf17`, `853e7bb`), and the autostart test drives a stub python through `cli/src/gateway.js`, which neither PR touches. Cause unverified. |
| Six MORE token-saving layers: prefetch, output budgeting, delta context, cascade, hoisting, decomposition (session id not recorded) | cheaper-app | companion set to the row above; new `app/` modules only: `layer_kit.py`, `task_class.py`, then one module per layer | on `origin/dev`: `28b2628`, `428cf17`, `9458afd`, `c1f2361`, `0dcdc5a`, `8d37c93`, `892efa7`, docs `e1fff60`; no branch or worktree left | **landed** as libraries: default off, no caller | Feasibility read done. Five spec premises fail (no managed key, no semantic cache, no task class in the log, `max_tokens` caps waste billed turns per the provider docs, no hash reference on the wire). All six built (2,186 source lines, 308 new tests, 446 beside `test_app` and the sibling's layer and seam tests, 23 of 23 mutants caught, `reviewer` and `reviewer-qa` **not run**). Pure libraries, default off, **no edit to `app.py`, `router.py` or any `fingerprints_*`**, no column on `decisions`. Layer modules take the same seam shape as the row above, so either thread's seam can call them. | **Seam patch ready for the decide-path owner (`local_10d3b300`), rule 1:** branch `wt/more-layers-seam` (`36724ba`, pushed, **not merged**), cover note and a `git apply` patch on `dev` (`b3b6462`, `docs/infra-savings/2026-12-21-more-layers-seam*`): 3 hunks and 11 added lines in `messages()` (import, one call after `layers.apply_request` taking the ORIGINAL `request.headers`, `_more_done(u)` in `_record`) plus `more_layers.py`; `body` never rebound. Covers hoist, delta, budget and the prefetch observer; cascade and decompose replace the upstream call and stay libraries. 601 + 230 tests pass, 11 of 11 mutants caught; `reviewer` and `reviewer-qa` **not run**. **Decision needed (decide-path owner or the user): land or hold.** Expected ROI on harness traffic is small (feasibility section 4); the reason to land it is `shadow` measurement. Other owner decisions: feasibility doc section 6. |
| Cheaper thread watchdog (this thread, `wt/thread-watchdog-resume`) | cheaper-app, cheaper-desktop, cheaper-web | detect stopped threads and resume them | merged to `origin/dev`; docs `docs/thread-watchdog/2026-12-21-thread-watchdog.md` | landed, **resume mode ON** (owner, 2026-12-20 18:20 PT, "switch to resume mode if the log looks clean") | First report runs (6:10-6:14 PM PT): 3 of 3 succeeded; 5 log lines; both would-resume threads idle over 30 min with no question; 2 held (waiting on owner), 1 owner-stopped skipped; no message sent. Registry now `resume`; the owner's coordinator thread (`local_f3f1046a`) is `ask`. | **Owner:** to stop it, set `mode` back to `report` in `docs/alignment/watchdog.json` and run `install --repo all`, or pause the three scheduled tasks. A thread to leave alone goes in the registry as `never` with a reason. |
| Token-saving caching, search and indexing spec, step one (`local_21c881f1`) | cheaper-app | measure before building: exact response cache, context retrieval, workspace index (overlaps the two rows above) | `2071d86` on `origin/dev` (analyzer, tests, report); no branch, no layer code | closed, **folded into the six-layer row on the owner's word, 2026-12-21** | Measured 137,749 Claude Code calls (folded from 645,014 log lines). Layer-one gate (10%) **not cleared**: flagged exact-duplicate ceiling 0.45% of calls within a session and 8.3% across sessions, but a chance control attributes 99% of the cross-session matches to coincidence (about 0.08% real). Cache reads are 98.2% of input tokens but 76.3% of input spend. The spec's third question (files re-read) cannot be answered from the store. The gateway ledger holds 94 rows. Replicates row 55's traffic table and corrects it: its "calls" are raw log lines (296,330 and 74,274 reproduce exactly). Found `store.fold` raising `KeyError('source_mask')` on a weak-key restatement where `reconcile.js` does not; fixed afterwards in `dec151a` by a separate session, which I checked independently (red 6 failed and 183 passed at the parent's `store.py`; on the real store Python and JS fold to 180,903 rows with equal counters and digest; report section 6). Touches no `decide` code and no handler. 21 tests pass, 15 of 15 mutations caught (the analyzer's workaround was dropped in `73674e2` and its conflicts counter renamed to say it is a lower bound); the whole gateway test directory still collected when checked (1,463 tests then) and the 4 suites that share pricing and store state pass with it in either order. CI cannot vouch for it: the gateway pytest step was skipped in both recent Linux runs because the Node CLI step fails first. Source: `docs/infra-savings/2026-12-21-step-one-traffic-measurement.md`. | **Decided 2026-12-21 by the owner, in chat: folded into the six-layer row (decision log).** Layer one is that row's layer 6 (response cache, default off, behind its seam); layers two and three are dropped as specified; this thread writes no layer code. For the port of `gw-safeguards` `cache.py` (owner: reuse as source), the measured hit rate is a flagged ceiling of 0.44% (within a session) to 6.9% (across sessions) of spend and a chance-corrected cross-session repeat rate near 0.08% of calls (report section 3.3), so the port needs a reason other than hit rate; coalescing, batch routing and the avoided-call ledger were not measured here. **Nothing open in this thread.** The sanitized file re-read pass is moot: its only consumer, the persistent index (layer three), was dropped, so revisit it only if the owner revives that layer. The `store.fold` parity fix is done (`dec151a`) and its worktree and branch are removed. The Linux CI failures in the six-layer row's last note match what I saw (a different CLI test fails per run; the gateway pytest step is skipped). |
| `store.fold` weak-key restatement parity fix (started by `local_21c881f1`; row 58 calls it `fix-store-fold-keyerror`, `local_32ee8b2f`, which this session could not confirm as its own id; worktree branch `claude/zen-euler-58671a`) | cheaper-app | Python/JS parity of `store.fold` on a `wk:` row restated at a higher rev | landed on `origin/dev` as `dec151a` | landed | `store.fold` indexed `m["source_mask"]` where `reconcile.js` reads `undefined & n`; a weak-key restatement raised `KeyError`, so `reporting.unified_rows` raised on the real store (645,014 log lines, 180,903 calls) and four report endpoints answered 500 on a synthetic store. Fixed with `m.get("source_mask") or 0` read once; Python and JS now agree on all nine fold counters and on a row-level digest over the real store, and the report readers that could be called directly ran clean on it. Gateway tests: 369 passed across the 7 files that reach `fold`, and all 134 control names still pass. The new tests fail on the unfixed code (6 red), on a true revert (the same 6) and on a wrong-default mutant (5). JS store tests 64 of 65 before and after, the same `CONCURRENT MUTATORS` failure that fails on the clean tree. Touches no `decide`, `router.py`, `fingerprints_*` or JS. Source: `docs/parity-gates/2026-12-21-weak-key-restatement-fold.md`. | **Nothing open from this thread.** Its follow-ups landed in `73674e2`: the analyzer's `source_mask` pre-set is removed (analysis identical with and without it on one read of the real store; its weak-key test is the one failing test against a pre-fix `store.py`), step-one section 6 carries an update, and a sweep of indexed reads in `store.py`, `reporting.py` and `export_fmt.py` found no other unguarded read of a field a writer can omit (classified by variable name; only `row_view` was opened). **Owner of `local_21c881f1`:** a mutation check that deletes the analyzer pre-set has no line left to delete. |

## Known issues to resolve

- **Worktree sprawl.** 27 linked worktrees under `/Volumes/General-Cache/worktrees/ownasquare/`
  (checked 2026-12-20). Several names duplicate: `router-v2-codex`, `deepseek-routing`,
  `kimi-routing`, `meta-router`, `mistral-targets`, `qwen-routing`. Owners must remove their
  own worktrees after merge. No thread removes another thread's worktree.
- **Qwen worktree path.** `qwen-routing` lives under `.../ownasquare/cheaper/` while every
  other cheaper-app worktree lives under `.../ownasquare/cheaper-app/`.
- **Uncommitted main checkout.** `cli/src/peek/tagline.js` and `cli/test/tagline.test.js` are
  modified on `dev` in the main checkout, with no owner recorded in git.

## Decision log

Record every decision that another thread depends on, with date, owner and evidence.
Nothing here is decided yet except the hard rules above.

| Date | Decision | Owner | Evidence |
|---|---|---|---|
| 2026-12-20 | Hard rules 1 to 5 adopted on the owner's instruction. | owner (user) | this file |
| 2026-12-20 | **Router `decide` owner: Codex session `local_10d3b300`, PR #3, branch `wt/router-v2-codex`.** Evidence at PR #3 head `9fe29d8f3a86dab034368333ec5ee582e3764f87` (`cli/assets/gateway/app/router.py`): `def decide` at line 713 takes the new `vendor` parameter; line 733 `fp = _fingerprint_for(vendor)`; line 734 `req_effort = requested_effort(body)`; line 796 `_content_tier(text, cfg, fp)`; line 799 `effort = choose_effort(tier, req_effort)`; lines 878 and 881 return `Decision(... vendor=vendor, rung=..., effort=effort)`. PR #5 head `6b5d0374fd98d5989fd43b78a3d303a8255339da` changes three files (`fingerprints_codex.py`, `test_fingerprints_codex.py`, one doc) and not `router.py`, so it has no decide edit to submit. PR #3 CI is red on Linux (Playwright a11y, perf and timezone-promo specs) and on Windows (launcher). Router unit tests are not verified. Merged as `e5fb021` on 2026-12-21 under the K1–K4 waiver (see Known debt). CI was red on K1–K4, which also fail on `dev`. | owner (user), by voice instruction | `gh pr diff 3`, `gh pr diff 5`, `gh pr checks 3` and `5` |
| 2026-12-21 | **Infra token-saving layers: revised plan approved.** Provider-native `context_management` for layers 1 and 5, drop layer 2, layer 3 shadow-mode only, layer 4 deferred, layer 6 last and default off, each phase its own PR. The question put to the owner named the seam request to `local_10d3b300`. Not yet answered: whether the response cache may store prompts on disk (doc section 8, item 4). Until the seam lands, no layer code touches `messages()` or `chat_completions()`. | owner (user), "Approve plan" in chat | `docs/infra-savings/2026-12-21-six-layer-feasibility.md` at `0789a28` |
| 2026-12-21 | **Infra layers: `wt/gateway-optimizer` and `wt/gw-safeguards` are reused as source, not landed and not deleted.** Code is ported layer by layer into new tested modules on current `dev`. The seam for the decide-path owner was sent as draft PR #10 (stacked on PR #9, not for `dev`); `local_10d3b300` was messaged once. | owner (user), "Reuse as source" in chat | feasibility doc section 10, PR #9, PR #10 |
| 2026-12-20 | **Kimi K3 trigger kept as the brief wrote it:** `kimi-k3` is chosen when context exceeds 262,144 tokens or effort resolves to `max`; otherwise `kimi-k3.1-pro`. Known and accepted: Moonshot's page gives every K3-series model 1,048,576 tokens (so 262,144 is not a K3-only limit) and K3 scored 23.03% vs 59.70% for K3.1 Pro on Terminal-Bench 4.1, so max-effort coding goes to the weaker coder. The decide-path patch's dispatch tests pin this behaviour, so the owner applying it should not change it. | owner (user), in chat | `docs/model-catalog/2026-12-20-kimi-routing.md` conflicts 1 and 2; `fingerprints_kimi.py` `K3_CONTEXT_THRESHOLD` |
| 2026-12-21 | **Gemini 4 catalog tiers: keep `origin/dev`'s** (carbon opus, neon opus, hydrogen sonnet, no cache rates), not the 2026-12-15 refresh's reading (neon sonnet, hydrogen haiku, with cache rates). Already the shipped state; no code change. | owner (user), in conversation | `docs/model-catalog/2026-12-15-catalog-refresh.md` ("Landing on origin/dev"); `cli/src/peek/models.js` on `origin/dev` `07a137d` |
| 2026-12-21 | **Token-saving caching, search and indexing spec folded into the six-layer plan.** Layer one is that plan's layer 6 (response cache, default off, behind its seam). Layers two and three are dropped as specified: the gateway does not assemble context, and catalog items 45 and 97 class retrieval as a harness item. The step-one thread (`local_21c881f1`) is closed and writes no layer code. The earlier decision that `wt/gw-safeguards` is reused as source stands; the number to read before porting its cache is the exact-cache hit rate, a flagged ceiling of 0.44% (within a session) to 6.9% (across sessions) of spend and a chance-corrected cross-session repeat rate near 0.08% of calls. | owner (user), "Yes, fold them" and "Fold it into the six-layer thread" in chat | `docs/infra-savings/2026-12-21-step-one-traffic-measurement.md` at `2005cee`, sections 3.3, 5 and 8 |

## Process deviations

Record every skipped task-support phase here with its reason. A reader applies the skip only if
their change matches the stated scope.

| Date | Work | Skipped | Reason (scope) | Applies to other work? |
|---|---|---|---|---|
| 2026-12-20 | Alignment board, its gate in cheaper-app, cheaper-desktop and cheaper-web, the tagline pre-commit gate, and their docs | Full ten-phase task-support lock-step, the account and community teams, and both plan sub-agents | These are process and docs changes with no product, payment, or customer-facing code. The full roster was judged disproportionate. The gate and hook tests (7 + 7 + 30 tagline) were run instead. Each phase is N/A, not run, and none counts as done. | **No.** Application code, billing, routing, or any customer surface still needs the full lock-step. The skip covers only docs and process files like these. |
| 2026-12-21 | Step-one traffic analyzer (`scripts/traffic_analysis.py`), its tests and report | Independent reviewer, UAT, auditor and reporter phases; the account and community teams; both plan sub-agents | Read-only measurement script plus docs; no layer code and no product code changed. The implement, test (21 pass) and mutation (15 of 15) steps ran. Each skipped phase is N/A, not done. | **No.** Any layer build, or any change to `store.py`, needs the full lock-step. |

## Manual: relaunch queue for the gate probes

**Owner: Fortune (the user).** Agents cannot relaunch sessions. This is the only item on the board an agent cannot
run. Each session below must be restarted from the desktop app or terminal, then probed.

**Probe rule, applies to every session below:** on the fresh start, run `echo gate-probe` **before any board read**.
It must be blocked and name the current board head. Then read the board and run it again. It must pass. Record both
outputs. A probe that does not block means the gate did not load in that session. Stop, and append a pending entry
here. Do not overwrite.

| Session | Repo | Owner | Why it probes | Status |
|---|---|---|---|---|
| `local_10d3b300` Codex capability-matched router spec | cheaper-app | Fortune | K1 owner. Said it cannot restart itself. | not relaunched |
| ↳ `local_10d3b300`, partial | cheaper-app | n/a | Deployment side block observed, uncontrolled. Correct order: blocked twice before a read, passed after. No restart. No literal pre-read `echo gate-probe`. Not a pass, not a failure. | partial, not a controlled probe |
| `local_f47271a6` Model router rubric parity fixes | cheaper-app | Fortune | K2–K4 owner. Probe was requested. | not relaunched |
| `local_5cd7366e` Cheaper web repo upgrade spec | cheaper-web | Fortune | First probe request. Not yet reported. | not relaunched |
| `local_4855546d` Model savings waterfall visualization | cheaper-desktop | Fortune | Desktop probe. Sent to the idle session. | not relaunched |

**Not in this queue:** `local_0510c30f` (web pricing spec) owns gate 1 of the paid-tier freeze, not a probe.
`local_0d587ff2` (paid tier, desktop) was stopped on the owner's instruction.

Status stays "not relaunched" until the owner records the probe result here. Agents do not mark a session probed
from its own output alone.

## Freeze: paid-tier branch

- **Branch:** `fix/desktop-paid-tier` in cheaper-desktop. It has 9 unpushed commits and does not exist on
  `origin`. It was frozen 2026-12-21 because `src/account.js` declares billing shapes and prices
  ($19/$49/$129 fallbacks, lines 28 and 31) that web has not ratified. See the web-session note.
- **Session:** `local_0d587ff2` was stopped on the owner's instruction, 2026-12-21. Its turn ended. The session
  stays open; the hold message is queued and runs when it next starts.
- **Local enforcement:** `cheaper-desktop/.git/hooks/pre-push`, a local hook, not shared. It refuses any push
  of `refs/heads/fix/desktop-paid-tier` from that clone and exits 1. Tested: frozen push refused; `dev` allowed.
- **Limits:** it protects only that clone. It does not stop a push from another machine or clone. Branch
  protection cannot apply until the branch exists on `origin`.
- **Lift: three gates, in order. Each one is recorded here as it clears, so the board shows which gate holds.**
  - **Gate 1, ratification:** web ratifies or overrides the billing contract. Record: ratifying file and commit.
    Status: **HOLDING** (waiting on the web pricing-spec session, `local_0510c30f`).
  - **Gate 2, fallback price rewrite:** desktop removes the hard-coded fees (`src/account.js` lines 28 and 31) and
    consumes the contract from gate 1 instead of defining it. Record: rewrite commit. Status: **NOT STARTED,
    UNASSIGNED.** Blocked on gate 1. The scope is not settled: web may override the shapes, which would change the
    rewrite target. An owner is named when gate 1 clears, not before.
  - **Gate 3, hook lift:** delete `.git/hooks/pre-push` in the cheaper-desktop clone, then push the branch under
    the normal rules. Record: the deletion and the push. Status: **NOT STARTED** (blocked on gates 1 and 2).
  - Ratification alone does not lift the freeze. The price rewrite must land first.

## Known debt on dev (pre-existing, not PR #3)

Four separate failure groups. Each has its own cause. Each reproduces on `dev`, so none is a
PR #3 blocker. Each needs its own fix, owned by the thread that changed its code. No single bisect
covers all four.

| # | Failure | Where | Reproduces on dev? | Evidence |
|---|---|---|---|---|
| K1 | JS vs Python routing-policy parity gate disagrees on decisions (Windows only) | `scripts/check-policy-parity.js --check`, job `Python launcher + portable parity gates (windows-latest)` | Yes. `CI (Windows)` failed on every `dev` run sampled (60 runs back to 2026-08-10), no pass. Top shapes `js=opus:target vs haiku:target` (246x) and `js=sonnet:target vs haiku:target` (64x) match PR #3's shape names. Counts differ (PR #3 410 of 163,584; dev 418 of 162,000). | `gh run view 50698827842 --log-failed` (dev, `318a5fe`) |
| K2 | axe-core color-contrast violations on `#dashboard`, `#reports`, `#logs`, `#monitor` | `tests/e2e/a11y.spec.js:26` (desktop-light, a11y projects) | Yes. Same four specs fail on dev's recent Linux runs. | `gh run view 50698092623 --log-failed` (dev) |
| K3 | Promo-window timezone: a local 2025-12-31 23:30 -07:00 call priced at 12, expected 18.00 | `tests/e2e/regression.spec.js:18` (4 projects) | Yes. Same spec fails on dev. | same dev run, assertion `priced at 12, expected the standard 18.00` |
| K4 | Layout shift after first paint (`perf.spec.js:49`) | desktop-dark, desktop-light, tablet, mobile | Yes. Fails on dev's Linux run `50698092623`. | same dev run |

**Owners, one per item.** Assigned by the owner on 2026-12-21 to the lightest-loaded idle sessions.
Each K has exactly one owner. Status for all: assigned, unfixed.

| Item | Owner | Why this session |
|---|---|---|
| K1 routing parity (Windows) | `local_10d3b300` (Codex router spec) | Idle, PR #3 merged, has the router parity context. |
| K2 axe color-contrast | `local_f47271a6` (model router rubric parity) | Idle, the lightest remaining session. Its PR #1 is still open, so check for a conflict first. |
| K3 promo-window timezone | `local_f47271a6` | Same session as K2, by the same lightest-load rule. |
| K4 layout shift (perf) | `local_f47271a6` | Same session as K2, by the same lightest-load rule. |

K2–K4 share one session because only two sessions are idle. If that session is busy when a fix
starts, the owner reassigns that item on this board and nowhere else.

**Gate probe rule.** An owner starts a fix only after the gate probe passes: `echo gate-probe` is
blocked before a board read and passes after it, both at the SHA the owner cites. If the probe does
not block, the session stops, does not fix, and appends a pending entry to this section with the
SHA, the observed output, and the time. It appends and does not overwrite, the same way the waiver's
pending line was kept as evidence.

**Partial results.** A probe result missing either the fresh restart or the literal pre-read `echo gate-probe`
is recorded as **partial**, never counted toward verification. A block observed from a session that was not
restarted is deployment-side but uncontrolled. It is not a pass, and it is not a failure either. Example: the
Codex row, `e73231e`.

Scope limits: the Linux sample is the last 25 `CI` runs on `dev`. The Windows sample is the last 60
`CI (Windows)` runs. "First failing commit" for each group is not established. A bisect is needed only
if the owner wants the origin, and it has to run per group, since the groups are independent.

PR #3 (`9fe29d8f`, `wt/router-v2-codex`) adds no failure identity the Linux and Windows runs above lack.
Its failing Playwright specs match dev's list, and its Windows shapes match dev's. Count differences
are unverified as a cause. Merge of PR #3 is therefore blocked only by the same known debt that blocks
`dev` itself, and the owner decides whether to waive it. The waiver needs a rationale on this board,
like the lock-step skip.

### Waiver: merge PR #3 with K1–K4 failing

- **Decision:** owner (user), by voice instruction, 2026-12-21: merge PR #3 with the waiver. K1–K4 are
  dev's debt, and blocking the decide-path owner on unrelated debt inverts the priority.
- **Scope:** PR #3 (`9fe29d8f`, `wt/router-v2-codex`) merges into `dev`. The waiver covers K1–K4 only.
  It does not cover any new failure. A failure outside K1–K4 still blocks.
- **Confidence, read this before relying on it:**
  - K1 match is by **shape name**, not test by test. The top two shapes and their counts (246x and
    64x) match, but the third shape differs (55x on PR #3, 63x on dev), and the totals differ
    (410 of 163,584 vs 418 of 162,000). A test-by-test identity check was not done.
  - Sample windows are unequal: Linux, the last 25 `CI` runs on dev; Windows, the last 60
    `CI (Windows)` runs on dev. Neither establishes the first failing commit.
  - K2–K4 match by spec name and project on the sampled dev run.
- **Not verified:** whether PR #3's own unit tests pass. The failing set is E2E and parity only.
- **Gap, tracked:** PR #3 gateway unit tests on the merged SHA (`test_app.py`, `test_codex_routing.py`,
  `test_router_meta_parity.py`, `test_rubric_corpus_parity.py`): **PASSED, 180 passed, exit 0**,
  run locally via heavy-run (`--local`) on the merged code at `f511ada`. Commits after `f511ada`
  changed docs only (`990cdf1`, `82a6d02`), so the tested code is the merged code. Scope: these four
  files only, not the whole gateway suite. The waiver's scope is confirmed for these files.
- **Reopen if:** a failure outside K1–K4 appears on PR #3, or K1 is shown to differ test by test.

## Open questions for the owner

1. Resolved: PR #3 owns the router decide path (see the decision log). Its CI must go green first.
2. Resume or kill the stalled sessions: Gemini Antigravity (duplicate spec) and Mistral Vibe?
3. Who owns the uncommitted tagline edits on `dev`: the Tagline row's session, or someone else?

## How to update this board

1. Read this file on `origin/dev` before changing a router, billing or tagline file. A PreToolUse
   gate blocks tool calls until the session has Read this file at the commit currently on
   `origin/dev`. It runs in cheaper-app (`.claude/`), cheaper-desktop (`5b9787b`, `b94bf65`)
   and cheaper-web (`b755b53`, `0e13ef9`). Desktop and web read this board from the cheaper-app
   checkout on this Mac. Sessions already running in those repos may need a restart to load the
   new settings; that is not verified.
2. Change only your own row. Commit this file alone with an explicit path.
3. Push to `origin/dev` and read back `git log origin/dev -1 -- docs/alignment/`.
