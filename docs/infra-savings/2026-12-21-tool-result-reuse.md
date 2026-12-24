# Semantic tool-result reuse (layer 6 of the second-wave six): feasibility, library, measurement

Date: 2026-12-21. Branch: `dev`. Module: `cli/assets/gateway/app/tool_result_cache.py`. Tests:
`cli/assets/gateway/tests/test_tool_result_cache.py`. Kill switch: `tool_result_reuse`.
Spec: the dispatching session's brief, which is not committed in the repo. Its terms: key tool results by tool name,
arguments and a content fingerprint of the target (file mtime plus size, or command plus cwd); on a hit return the
cached result without re-execution and without re-sending the payload if the model already saw it this session;
near-duplicate detection by a local embedding is optional phase two; invalidate when the fingerprint changes; the
cache is local-only; a hit is logged as its own savings category; disabled for tools with side effects.

Labels: **observed** = read or run in this repo (place named). **inferred** = follows from observed facts, no
control run. **unverified** = not checked.

## 0. Status on `origin/dev` (read 2026-12-24)

- **Landed.** The module, its tests and this doc are on `origin/dev`: my commits `8ce66b1f` and `d40ec89c`, then the
  rest of the doc through the harvest snapshot `8493de21` (merged as `7e138863`) after my worktree was reaped.
- **Wired by someone else, after this was written.** `layer_catalog.py` lists `tool_result_reuse` in `ADOPTED_DIRECT`
  and maps it to this module in `STAGE_MODULE`; `more_layers.py` runs adopted layers in one generic stage
  (`layer_catalog.load(name)`, then the module's `pre_forward`, line 311 onward) and calls the module's own
  `post_usage` with the normalised usage (lines 449 to 451). It is default off. It is not in `BOOKED_NAMES`, so its
  `apply` event is counted and not booked as a ledger row. Where the sections below say "no caller", "not wired" or
  "no seam", that was true when written and is superseded by this paragraph.
- **A defect of mine, fixed by another session in `482cf5d0`.** My `EST_BASIS` was 42 characters; `layer_events.basis`
  keeps 40 and the display tables are keyed by it. It is now `dup_result_chars_div4_less_pointer` (34). I did not
  check the column width. The tests compare against the constant, so they pass with either value.
- **Not measured, still.** Nothing here has seen real traffic; section 4 stands.

## 1. Bottom line

The spec cannot be built as written at the gateway, and its value is **unmeasured**. What is built is the part
the repo can truthfully support, as a pure library, default off (reachable since section 0 through the
catalog's generic stage):

- **History reuse (gateway-visible).** In one request's history, find a tool call whose arguments and result are
  identical to an earlier call's, and (in `on`) replace the later result with a one-line pointer to the earlier
  one. The earlier copy stays, so nothing is lost. In `shadow` it only counts.
- **Execution-side cache primitives (phase two, harness-side).** Keying, a file fingerprint, invalidation on a
  changed fingerprint, and a default-deny policy, for a hook that wants to skip a repeat of an unchanged `Read`.
  Digests only; no result body is ever stored.

Not built: skipping an execution (the gateway executes nothing), a near-duplicate match by local embedding (no
embedding runtime exists), any wire change beyond the pointer. **No saving is claimed.** Whether duplicates occur
often enough to matter cannot be read from the event store (section 4); the layer's shadow mode is the instrument
that would measure it, and it has not been run on real traffic.

## 2. Premises that fail (observed unless marked)

1. **"Return the cached result without re-execution."** The gateway runs no tool: `grep -n "subprocess\|os.system\|Popen"
   cli/assets/gateway/app/*.py` finds nothing. It proxies `/v1/messages`; the harness executes the tool and sends the
   result in the NEXT request. The CLI is not between them either: `cli/src/gateway.js:619` spawns the gateway,
   `cli/src/install.js:105-110` writes a Cheaper hook entry into the harness settings and `install.js:579` and `:635`
   only PRINT `export ANTHROPIC_BASE_URL=...`; `cli/src/peek/adapters.js` and `cli/src/stop_trippin.js:454` read
   transcripts and DROP `tool_use` and `tool_result` blocks. Skipping an execution is a harness-side act, a hook the
   harness runs before the tool. That is phase two and needs the owner's decision (section 7).
2. **"A content fingerprint of the target (mtime plus size, or command plus cwd)."** `command plus cwd` is part of a
   key, not a freshness fingerprint: it does not change when the world changes, so a result keyed by it can be stale
   with no signal. Only a single file has a cheap fingerprint, and even that has a stated limit: a same-size edit
   inside the file system's mtime granularity is invisible (pinned by `test_weak_fingerprint_misses...`). `Grep`,
   `Glob` and `LS` read a tree, `Bash` reads the world: none can be fingerprinted from one target, so the execution
   cache refuses them (`deny:no_fingerprint`).
3. **"Measure how often a call repeats on the real store."** Impossible there. `cli/src/peek/emit.js` keeps a
   privacy allowlist (`FORBIDDEN_KEYS = text, prompt, path, file, cwd, dir, snippet`; the file header calls it
   "an enforceable allowlist, not a caution"), and a search for "tool" in `emit.js`, `events.js` and `store.py` finds
   no tool name, argument or result hash (only a comment at `store.py:480`). The step-one report says the same for
   file re-reads (`2026-12-21-step-one-traffic-measurement.md`, section 7). Raw harness transcripts do hold tool
   calls, but they can carry credential-bearing output, and that report says a pass over them needs "an authorised,
   tested sanitizer". None exists and none was run here.
4. **"Near-duplicate detection by a local embedding."** No embedding runtime exists in the gateway (survey
   `2026-12-20-net-new-layers-survey.md` section 1). Phase two. v1's "near-identical" is key-order and whitespace
   insensitive argument matching only (`canonical_json`).
5. **Overlap is not what the board row says.** The board says the first plan dropped its tool-dedup layer "because the
   wire has no hash reference". What `2026-12-21-six-layer-feasibility.md` dropped (lines 18 and 119-127, section 4.2)
   is **tool-definition** dedup, the `tools` schemas, which are billed on parsed content already at the cache-read
   rate. **Tool-RESULT dedup was never evaluated there.** What overlaps, precisely:
   - `clear_tool_uses` (the shipped trim layer, feasibility section 4.5 and lines 152-167) clears old tool results
     wholesale and invalidates the cached prefix. This layer collapses only an identical later copy, loses nothing,
     and keeps the prefix stable (section 3). They are different operations; this layer stands down when a
     `context_management` edit is on the body.
   - `gateway-optimizer`'s `stale_tool_results` (feasibility lines 256 and 281) is lossy, off, and refuses requests
     that carry prompt caching. Unmerged source; not reused.
   - `delta_context.py` places cache breakpoints and leaves wire bytes unchanged (`2026-12-21-six-more-layers-feasibility.md`
     line 52); no content dedup. The planned exact response cache has a measured hit rate of 0.08% to 6.9%
     (step-one, section 3.3); a repeated tool result inside one request is not a repeated request, so that number
     does not bound this layer.
   - `elide` (unique-layers set, `2026-12-21-unique-layers-spec.md` lines 71-82, survey section 4 item 4) specifies the
     same shadow measurement: fingerprint (tool, input hash) against the result hash that returns in the next
     request's `tool_result`, count "would elide" and "asked again". **Do not build it twice:** `elision.py` should
     import `scan_history`, `call_key` and `Policy` from this module. Not done by this thread (that module does not
     exist yet).
   - `incremental_tools.py` (layer 4 of this wave, board row) addresses growth inside ONE result (manifest and slices);
     this layer addresses an identical whole result appearing twice. No shared code.

## 3. What is built

| Piece | What it does |
|---|---|
| `Policy`, `policy_from_env` | Default-deny. Allowed: `Read`, `Grep`, `Glob`, `LS`, `NotebookRead` plus names in `CHEAPER_TOOL_REUSE_ALLOW`. `NEVER` (`Bash`, `Write`, `Edit`, `Task`, ...) cannot be allowed. An `mcp__` tool needs the operator to list it, and a listed name that looks mutating is refused. |
| `call_key`, `digest` | SHA-256 over tool, key-order-insensitive arguments and cwd; SHA-256 over a result. Nothing else about a result is kept. |
| `file_fingerprint`, `fingerprint_for` | `f1:size:mtime_ns:inode`, optionally a content hash. Only `Read` and `NotebookRead` have one. The gateway path never calls them (pinned by a test). |
| `ToolResultCache` | Phase two. In memory, per session, bounded, digests only. Hit, miss, `stale:fingerprint_changed` (the entry is dropped), `stale:expired`, `deny:*`. `shadow` reports `would_hit` without acting. |
| `scan_history`, `rewrite` | Find the later copy of an identical (tool, arguments, result) in one body; replace its `content` with a one-line pointer to the kept copy. Only the path to the changed message is copied. |
| `pre_forward`, `post_usage` | The seam shape every other layer has. `post_usage` records provider-reported usage; only an applied call carries the estimate. |

Left alone, by name: an error result, a result carrying the client's own `cache_control`, a non-text result, one under
2,000 characters (the pointer is about 40 tokens), an id that is not `[A-Za-z0-9_-]{1,80}` (the id is quoted in the
pointer, so an odd one is refused rather than risk injecting text), a body over 24 million characters (latency), and a
request with a `context_management` edit.

### Why the provider's prompt cache stays warm

The client re-sends its ORIGINAL history on every turn. If turn N rewrote message k and turn N+1 did not, the cached
prefix from k on would miss and be re-written (inferred 1.25x, feasibility section 4.5). So `on` mode:

1. rewrites a duplicate only in the newest user turn, or when this session already rewrote that exact `tool_use_id`;
2. never rewrites a duplicate already in older history (`dups_pre_existing`), so turning the layer on mid-session
   changes no old byte;
3. produces message k from messages up to k only, so turn N+1 reproduces turn N's bytes.

Tests `test_every_turn_reproduces_the_bytes_the_previous_turn_sent` and
`test_switching_on_mid_session_changes_no_old_bytes` pin 1 to 3 on our own output; they do not show what the provider
does with those bytes (no provider call was made). Two one-time costs are pinned, not hidden: the memo is in memory,
so a gateway restart is one changed prefix (`test_a_restart_forgets_the_memo...`), and so is one request sent with
`x-cheaper-layers-off`. A request with no session id is never rewritten.

### What a rewrite could be worth (inferred arithmetic, not a measurement)

With T tokens in the duplicate, about 40 for the pointer, m later calls in which it stays in the history, writes at
1.25x and reads at 0.1x of fresh input (the ratios the feasibility doc uses): the saving is about (T - 40) x (1.0 to
1.25 + 0.1 m). For T = 5,000 and m = 50 that is about 31,000 fresh-input token equivalents. The layer's own estimate
claims only the first term at 1.0x and counts characters over 4, so it under-claims on purpose. The cost side is a
one-time re-write of everything after the first rewritten message whenever the prefix changes (restart, a kill header).
Quality is unmeasured: a model that expected content and sees a pointer may re-ask. `asked_again` (a third or later copy
of one call) is a proxy for that and is not a measure of answer quality.

## 4. What can be measured, and what was

| Source | Holds | Answers the repeat rate? |
|---|---|---|
| Event store `~/.cheaper/events` | tokens and frozen inputs; an enforced allowlist, no tool name, argument or result hash | **No** |
| Gateway ledger | 94 rows, none with provider-reported usage (step-one, section 7) | No |
| Raw harness transcripts | the calls and results | Yes, but they can carry credential-bearing output; needs an authorised, tested sanitizer. **Not run.** |
| This layer in `shadow` (`CHEAPER_LAYER_TOOL_RESULT_REUSE=shadow`; reachable through the catalog stage since section 0) | per request: `considered`, `dups_total`, `dups_new`, `dups_pre_existing`, `dup_chars_new`, `asked_again`, skip reasons; no text, no ids, no hashes | Yes, on live traffic. **It has not been run on traffic, so there is no data.** |

The only bound the store gives is indirect: cache reads are 98.2% of input tokens and 76.3% of input spend (step-one).
A duplicate already in the history is mostly priced at the cache-read rate, so the saving sits in the first appearance
in the uncached tail and in a smaller prefix afterwards. That bounds the saving per duplicate; it says nothing about
how many duplicates there are. **Measured repeat rate: none.** No threshold for "worth keeping" is set here; that is the
owner's call once shadow data exists.

## 5. Tests, mutation check, latency (observed, heavy-run `--local`, Python 3.11, explicit paths)

- **98 passed in 0.19 s** (`test_tool_result_cache.py`, run 2026-12-21 23:37, on the tree before the catalog adopted the
  module). The module imports only `layer_kit`; at that time nothing loaded it, so its own file was the blast radius,
  and the four `layer_kit` neighbours were run for the registration question (section 6). The run at the landed commit
  is in section 6.
- **Mutation check: 31 of 31 mutants killed**, each a single-line break of a guard, applied in place to the committed
  file, anchor asserted to occur once, new text asserted present, file restored and compared; control green first.
  Each died on a named test (examples: `NEVER` check off, `mcp__` allowed by default, fingerprint compare off, TTL off,
  body stored instead of digest, error result deduplicated, client breakpoint touched, rewrite of old history, memo not
  recorded, shadow that mutates, off switch ignored, estimate without basis or too high, the gateway path calling the
  file fingerprint, a network import, a sleeping scan). The driver and mutant list are in the session scratchpad, not
  committed. This checks the tests, not the layer's value.
- **Latency (spec section 8, 200 ms):** the test makes 15 passes over a 6 MB history (300 results of 20 KB, 240 of them
  repeats) and asserts p95 under `LATENCY_BUDGET_MS`. The whole file ran in 0.19 s, so each pass took under 13 ms
  (an upper bound from that total, not a separate measurement). The scan hashes every eligible result once, so cost
  is linear in tool-result bytes and the 24-million-character cap bounds it.
- **Not run:** the rest of the gateway suite, CI, any real provider, any real harness request.

## 6. Registration (observed on the tree at `b4a6050`, heavy-run `--local`, failure NAMES compared)

Neighbour files `test_layer_kit.py`, `test_features.py`, `test_features_api.py`, `test_layers_endpoint.py`,
`test_more_layers.py` and `test_more_layers_seam.py`, with and without this layer:

- **Base (no registration):** 3 failed, 263 passed: `test_layers_endpoint.py::test_the_body_shape_and_defaults`,
  `test_more_layers_seam.py::test_off_sends_exactly_what_the_gateway_sent_before_this_seam_existed` and
  `...::test_the_per_request_kill_header_actually_reaches_the_layer_and_is_not_forwarded`. All three fail with no change
  of mine, so they are the baseline (the first reads the operator's real `~/.cheaper/features.json`).
- **One name appended to `layer_kit.LAYERS` and nothing else: introduces
  `test_features.py::test_ids_are_unique_and_every_mode_feature_uses_layer_kits_env_name`.** The brief asked for the
  one-line registration alone; that line by itself turns a dev test red, because the registry pins that every layer has
  a switch row.
- **The name plus one `Feature` row (`wired=False`): introduces nothing.** Failures identical to base by name.

So registration needed the `Feature` row beside the `LAYERS` line, and I did not push the line alone. The catalog work
(section 0) later registered the layer its own way (`layer_catalog.py`), which made the pair moot.

## 7. Decisions for the owner

The seam question in the first draft of this section is closed by section 0: the catalog's generic stage calls
`pre_forward` and `post_usage`, default off, and keeps `tool_result_reuse` out of `BOOKED_NAMES`, which matches what
this doc asked for (no ledger row until shadow data shows the estimate is worth one). What is left:

1. **Run it in `shadow` and read it.** Set `CHEAPER_LAYER_TOOL_RESULT_REUSE=shadow` (or use the Features tab), send
   real sessions, read `GET /api/v1/layers`. That is the only measurement of the repeat rate this repo can make
   without reading raw transcripts. Not done by me.
2. **Authorise a sanitized, counts-only transcript pass?** Faster than waiting for shadow data; needs a tested sanitizer
   that discards tool-output bodies and prints counts only. Not started, because the step-one report names this as the
   owner's decision.
3. **A harness-side hook to skip an execution (phase two).** The only place an execution can be skipped. Cheaper already
   writes a hook entry into the harness settings (`install.js:105-110`), so an install path exists. Risks, none tested:
   a deny is visible to the model and can loop, compaction can make "already seen" false, each harness needs its own
   probe. Not built.
4. **`elide` should import this module** (`scan_history`, `call_key`, `Policy`) instead of rebuilding the measurement.
5. **Confirm the default allowlist** (`Read`, `Grep`, `Glob`, `LS`, `NotebookRead`). These are the read tools as I know
   them from Claude Code; they are named nowhere in this repo, so the names are **unverified**, and another harness gets no
   benefit until its names are added through `CHEAPER_TOOL_REUSE_ALLOW`.

## 8. Not verified

- That a real harness sends results in the shape tested (`tool_use` in assistant content, `tool_result` blocks in user
  content carrying `tool_use_id`). It is the Messages API shape and matches `layer_kit.last_user_has_tool_result`, but no
  real request was captured here.
- What the provider does with the rewritten bytes. The claim that the prefix stays warm is argued from determinism and
  pinned on our own output; no provider call was made, and the 1.25x and 0.1x rates are the feasibility doc's ratios,
  not re-read from the provider's price table.
- Answer quality with a pointer in place of a result, and the retry rate it causes. Unmeasured.
- Whether `Grep`, `Glob` and `LS` collapse safely in practice. They are in the default allowlist because an identical
  result is identical, but a model may treat a repeated search differently from a repeated file read.
- The repeat rate itself, the share of tool-result characters that are duplicates, and the dollar value. None exists.
- CI, the rest of the gateway suite, and the layer under real traffic through the catalog's generic stage.

## 9. Task-support lock-step status

Application code, so the full lock-step applies; this table is the record of what ran.

| Phase | State | Evidence or reason |
|---|---|---|
| issue-reporter | done | sections 1 and 2 (premises, overlaps) |
| backlog-groomer | done | section 7 (decisions) and the board row |
| sprint-planner | done | the build order: policy and keys, fingerprints, cache, scan and rewrite, memo, layer |
| dev-implementer | done | `tool_result_cache.py` and its test file |
| reviewer | **not run** | author only; the advisor was rate-limited and gave no review |
| qa-runner | done, scoped | section 5 |
| reviewer-qa | **not run** | no independent review of the test selection or the mutants |
| uat-releaser | N/A | default off; the layer is reachable only when an operator sets its flag, and nothing user-visible changes until then |
| auditor | partial | section 8 lists what was not verified; no separate audit pass |
| sprint-reporter | this table | the account and community teams and both plan sub-agents did not run: a skipped phase, not a completed one |
