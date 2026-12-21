# branch_prune (layers C, layer 4): step zero, design and result

Date: 2026-12-21. Branch: `wt/branch-prune`, cut from `origin/dev` `96dd963`. Spec:
`2026-12-21-layers-c-spec.md` section 4. Survey: `2026-12-21-layers-c-survey.md` sections 3 to 5.

Labels: **observed** = read in this tree or in the provider docs (read 2026-12-21), with the place named.
**inferred** = follows from observed facts, no control run. **unmeasured** = the available data cannot answer it.
**Nothing here was measured on real conversation bodies**: the store holds counts, not content (section 8).

## 1. Go / no-go

**GO as a pure library, off, not wired: a shadow instrument first.** `cli/assets/gateway/app/branch_prune.py`
decides which tool rounds to drop and returns the caller's own body unless mode is `on` and a decision exists. It
ships with `wired=False`, so no switch can turn it on until a handler seam calls it (board hard rule 1: that call
is the decide-path owner's).

**Expect a small payoff, and say so.** Three observed limits stack:

1. A dropped round invalidates every thinking block after it (section 3). A session that sends thinking back
   keeps no droppable run, because the last thinking block sits in the protected tail.
2. A drop moves the cached prefix, so it is only free at a cold call, and a cold call is rare (section 8).
3. Only read-only, error-free, text-free rounds whose results nothing later names qualify (section 4). The
   share of tokens in such rounds is **unmeasured**: shadow mode is the instrument that measures it.

The honest summary for the dispatcher: the mechanism is sound and tested; whether it saves anything on real
traffic is unknown until it has run in shadow, and the cold-pool bound in section 8 says the default (cold-only)
path will rarely fire.

## 2. Insertion point (observed)

| What | Observed |
|---|---|
| Seam | `more_layers.py:103-161` `apply_more(body, headers, *, req_headers, session, model, record_event, family, env)` returns `(body, headers, on_complete)`; it acts only for `family == "anthropic"` and a dict body, never raises, and isolates each stage. Its mode map is the fixed tuple `("hoist","delta","budget","prefetch")` at `:110`. |
| Stage order (survey 3) | `rewrite`, `dead_code`, `partial_eval`, `ast_diff`, `toolsubset`, `prune`, **`branch_prune`**, `substring_hoist`, then `hoist`, `delta`, `budget`, `short_answer`, observers. Not wired in this PR; the wiring is its own small follow-up. |
| Mode switch | `layer_kit.py:90-108` `layer_mode` returns `off` for a name not in `LAYERS` (`:43`). Until the last commit adds the name, the library takes `mode` as an argument. |
| Cache | `cache_prefix.py:45` `TTL_SECONDS = 300`; `:283` `PrefixTracker`; `:354` the write-premium arithmetic. I import only the constant. |
| Ledger | `metrics.py:744` `record_layer_event(layer, *, tokens_avoided, tokens_spent, calls_avoided, model, token_class, request_id, session, basis, detail, ts)`; one row per `(request_id, layer)`. |
| Pins | `tests/test_layer_kit.py:30` pins `LAYERS` to the six; `tests/test_features.py:44-53` requires the MODES features to equal `set(LAYERS)` and pins the not-wired set to `{cascade, decompose}`. Adding a layer edits both, in the one last commit. |

**Dollars (a correction to the brief, observed).** The brief and survey section 1 say no dollar column exists.
`metrics.py:583` creates `dollars_avoided REAL` on `layer_events`, and `record_layer_event` values it at write time
from `model` and `token_class` (`:787-790`), storing NULL when the model is outside the catalog. So the layer logs
`tokens_avoided`, `token_class` and `model` and nothing else; the ledger derives dollars. Neither `metrics.py` nor
`store.py` is touched here.

## 3. Provider facts the design respects (observed, docs 2026-12-21)

- **Prefix check on thinking** (`/docs/en/build-with-claude/preserved-thinking/prefix-checks`): "A change makes
  only the thinking that already follows it invalid. The thinking before it ... stay valid." "Changing, inserting,
  moving, or deleting an earlier message counts, whatever its role." Result on a failed check: 400 on Fable 5.2,
  Mythos 5.1 and 5.2; "possible 400" on Fable 5.1, Opus 5.5, Sonnet 5.5, Haiku 5.5. **Consequences:** (1) a run may
  be DECIDED only when no thinking or redacted-thinking block sits at or after it, and never on a request that
  enables thinking; (2) once decided, the run must keep being dropped on every later call, even after a thinking
  block follows it, because that thinking was produced against the pruned prefix and un-dropping the run would
  invalidate it (the independent review caught that the first draft did the reverse). The rules apply to every
  model, because the gateway cannot be sure which one a caller will be routed to. The exposure that remains: a
  lapse (gateway restart, memo eviction, a kill-switch or literal-header request) in a session whose thinking
  follows a decision sends an unpruned prefix that thinking is not bound to.
- **Tool results first** (`/docs/en/agents-and-tools/tool-use/handle-tool-calls`): in a user message holding tool
  results "the tool_result blocks must come FIRST in the content array. Any text must come AFTER all tool results."
  **Consecutive user messages are valid** and are merged (`.../tool-use/advisor-tool`, `.../async-tool-errors`).
  So the marker is a text block appended at the END of the user message that precedes the dropped run: legal after
  tool results, and never an assistant-role fabrication.
- **Caching** (`cache_prefix.py` docstring, prompt-caching page): a byte-identical prefix cache with breakpoints
  and a 5-minute default lifetime; a request that changes bytes before a breakpoint misses from the change onward.

## 4. What "branch" means from a linear array, and what is protected

The gateway sees `messages`, a flat list. There is no branch structure and no transcript store. **Definition:** a
**round** is an assistant message with at least one `tool_use` block plus the user message that answers it. A
**branch** is a maximal run of adjacent rounds that are all droppable (below). It is "abandoned" when nothing the
model or the user wrote later names anything in it.

**Droppable round.** Every test must hold; each failure is counted by reason in `protected.<reason>`.

| Reason (protected) | Test |
|---|---|
| `unmatched_pair` | the user message carries exactly the `tool_result` ids of the assistant message's `tool_use` ids. A request that fails the structure check as a whole (an orphan result, two assistant turns in a row) stands the layer down: `invalid_structure`. |
| `not_read_only` | every tool name is in the read-only allowlist (`Read`, `Grep`, `Glob`, `LS`, `NotebookRead`, `WebFetch`, `WebSearch`). A write, an edit or a shell call is never dropped: its record is the model's memory of what it did. A read can be repeated. |
| `error` | no `is_error` result, no result that opens with an error word (`Error`, `Traceback`, `Fatal`, `Exception`, `Failed`, `Cannot`, `Permission denied`, `No such file`, `Not found`, `tool_use_error`), and no Python traceback inside one. An error word deep in a source file does not count: a read of code is full of them. |
| `directive` | the user message holds nothing but `tool_result` blocks. Any text beside them could be a directive, so the round is kept. |
| `narration` | the assistant message holds only `tool_use` blocks (`max_assistant_text_chars` is 0 by default). Assistant text carries findings and open items. |
| `open_item` | if that limit is raised, text under it that holds `?`, `TODO`, `FIXME`, `next`, `still need`, `unresolved` or `remaining` still keeps the round |
| `thinking` | no `thinking` or `redacted_thinking` block in the round, none anywhere at or after the run, and the request does not enable thinking (`thinking_enabled`; section 3) |
| `oversized` | no single result over `max_result_chars` (400,000). Such a token run is a cost risk for the anchor scan, and a result that large is unusual. |
| `binary` | only text or string results; an image, a document or an unknown block type keeps the round |
| `client_breakpoint` | no `cache_control` on any block of the round |
| `recent` | not among the last `keep_last_messages` messages (default 12) |
| `referenced` | none of the round's anchors appears in a later kept message (below) |
| `no_gain` | the run's net saving (dropped tokens minus the marker) is at least `min_net_tokens` (default 2,000) |

**Referenced, without a model.** A later message refers to a round when it shares an *anchor* with it. Anchors are
paths (a token with a slash, sentence punctuation stripped, kept whole and as its last two components so a relative
mention names an absolute path), file names with one of about 40 known extensions, `Dockerfile`, `Makefile` and
their kin, and code-like identifiers (nine or more characters, containing `_`, a digit or an inner capital). The
scan is linear in the length of a token run: a match can only start at the start of a token. The round's anchors come from the string VALUES of its
`tool_use` input (never the keys: `file_path` is in every read, and counting it kept everything in the first
test run) and from its results. Evidence of reference comes only from text the model or the user wrote: assistant text, `tool_use`
input and user text. A later `tool_result` is not a reference: a tool returns what was asked for, which says
nothing about whether the model still needs the old result. The pass runs backward, so a round kept because a later
kept round names it contributes its own model-authored text to what earlier rounds are checked against. One shared
anchor keeps the round: a coincidental match keeps more, which is the safe direction. (The definition follows the
one in the unmerged `relevance_decay` step zero; no code is copied from it. If `relevance_decay` lands, the
dispatcher should merge the two detectors.)

**What this misses (inferred).** Use of a result that names none of its anchors: a finding carried in hidden
reasoning, or paraphrased without a path or identifier. Such a result is dropped and the model may read again; the
cost is one extra read round. A user who later says "go back to what you read first" is a miss. A decision stated
only inside a tool result is a miss. These are the reasons the layer ships in shadow.

**The marker.** One user-role text block appended to the user message before the run, deterministic and made from
counts and tool names only (no model, no content): `[cheaper: omitted 3 earlier read-only tool rounds (Read x2,
Grep x1); about 4,200 tokens; nothing written afterwards named them. Run a tool again to see them.]` The token
figure is rounded to the nearest 100 so the same run always yields the same bytes.

## 5. Prefix stability: which mechanism, and the proof

Dropping a middle round changes every byte after it, so a drop is a cache miss unless the cache is already dead.
The layer uses **both** mechanisms the survey allows, in this order:

1. **Decide only at a conservatively cold call; replay the decision on every later call.** A decision is a
   `(start, length, digest)` triple plus its marker, kept in a bounded in-memory memo keyed by the session id AND the
   digest of the conversation's first message (a side call or a sub-agent that shares a session id has its own
   state, and cannot erase another's). A later request whose messages at those indices hash to the same digest
   gets the same replacement, provided the dropped slice still ends before the protected tail (a client that
   rewinds its history loses the decision). The output of the layer is a
   pure function of the client's resent history and the memo, and the memo only grows between cold calls. The cold
   commit pays no extra miss: the cache was dead at that call, so the pruned prompt is written instead of the full
   one.
2. **Cold means: a previous call for this session is known, and the gap since it exceeds the longest cache lifetime
   that session has used.** The lifetime is 3,600 s when any earlier request carried `cache_control` with `ttl`
   `1h`, else `cache_prefix.TTL_SECONDS` (300 s). **A gap over 300 s is not proof of a cold cache**: the step-one
   traffic measurement (`2026-12-21-step-one-traffic-measurement.md` 3.1) found 95.27% of calls more than 5
   minutes after the previous one still read the cache. First sight of a conversation, an empty `session`, and a lost
   memo all count as warm: no decision, the caller's own body. A request the layer stood down on (the literal
   header, `context_management`, the kill switch) still refreshes the clock, because it still reached the provider.
   A cold call does not recompute a decision that a later thinking block pins: it replays it.
3. **Warm decisions are off by default** (`allow_warm=False`). When on, a warm decision is taken only when its
   break-even is short: one-time `extra = w*(T - d) - 0.1*T` (T = tokens from the first changed message to the end,
   d = dropped minus marker, w = 1.25 for a 5-minute write or 2.0 for a 1-hour write), saved `0.1*d` per later
   call, so `break-even calls = extra / (0.1*d)`, which must be at most `warm_max_breakeven_calls` (default 25).
   With `T = 50,000` and `d = 10,000`: `extra = 1.25*40,000 - 5,000 = 45,000`, 45 calls to break even, so that drop
   is refused. A warm drop pays only when `d` is a large share of `T`: a run just behind the protected tail, almost
   never an old one.

**Costs the design accepts.** A client compaction, a gateway restart or an LRU eviction loses or invalidates the
memo: the next request carries the unpruned history and pays one prefix rewrite. A digest mismatch drops that
decision and is counted (`memo_mismatch`). The layer cannot detect a lost memo, because it cannot see a decision it
no longer holds.

**Proof by test** (`test_branch_prune.py`): replaying a cold commit yields byte-identical pruned prefixes across
consecutive turns; a control that re-decides every turn yields different bytes as soon as a later turn references a
dropped run; a warm turn with no memo returns the caller's own body.

## 6. Net accounting (fresh-input-token equivalents; read 0.1, 5-minute write 1.25)

`D` = estimated tokens of the dropped messages (`chars / 4`, deliberately low; not a tokenizer count), `M` = the
marker's tokens, `d = D - M`.

- **Cold commit.** The prompt is rewritten anyway, so `d` fewer tokens are written: at least `d` fresh-input
  equivalents (1.25 `d` when a 5-minute write was due). Logged as `tokens_avoided = d`, `token_class = "in_tok"`,
  basis `cold_write_avoided` (a lower bound).
- **Replay.** Each later call reads `d` fewer tokens at 0.1. Logged as `tokens_avoided = d`, `token_class =
  "cache_read"`, basis `replay_read_avoided`. A replay that reads nothing from the cache twice in a row switches the
  session's layer off (the same rule as `cache_prefix.record_usage`).
- **Shadow writes no `tokens_avoided` row.** `layer_summary` sums rows regardless of basis, so a would-drop figure
  in a row would be counted as a saving. Shadow figures live in counters and in the event `detail`.
- No dollar figure is computed here (section 2).

## 7. Boundary with the other layers

| Layer | State | Boundary |
|---|---|---|
| `prune` (batch A, importance-weighted pruning) | **Landed on `origin/dev` as `importance_prune.py`** after my first draft (observed when I merged `dev` into this branch). | It scores whole exchanges (a human turn and everything up to the next) against the current request and drops the ones under a threshold, leaving one digest line before the next kept human message. Mine drops only read-only tool rounds that nothing written later names, with a counts-only marker after the tool results of the user message before the run. **The two reached the same mechanism independently** (decide at a cold call, replay from a memo checked by a hash of what was dropped, keyed by the first message). `branch_prune` runs after it and sees what it left; both read `x-cheaper-literal`. **A difference to settle (not mine to change):** `importance_prune` stands down on ANY thinking block in the history, which un-drops a run once a thinking block follows it. Section 3 argues that invalidates the thinking produced against the pruned prefix, so I keep replaying. The two layers should agree; the owner of the decide path or the `prune` owner should read section 3. |
| `relevance_decay` (batch D, a scorer) | One step-zero doc on an unmerged branch (observed); no module on `origin/dev`. | Decay scores and never edits. Not reused: my reference test is a minimal detector of the same definition, written here. Fold the two once it lands. |
| `resize` (batch B) | No module on `origin/dev` (observed). | `resize` drops blocks to get under the long-context price tier; mine drops by abandonment at any size. Both can act; `resize` would run first. |
| Provider clearing (`layers.py` `plan_trim`, `clear_tool_uses`) | On `origin/dev`. | The provider clears tool results by age and keeps the tool_use stubs; the client's history is unchanged. Mine edits the request. **A request that already carries `context_management` is left alone** (`skip:context_management`), so they never stack. |
| `hoist`, `delta` (`cache_prefix`) | On `origin/dev`. | They run after me and see the pruned prefix; on a decision call their digest comparison sees the change, which is true. |

## 8. Real-traffic measurement

**What can and cannot be measured.** The local store (`~/.cheaper/events`) holds token counts, timestamps and
session ids; the gateway ledger holds no message content. The share of tokens that sit in abandoned rounds needs
message bodies and is **unmeasured**. I did not read session transcripts: the secret-safe rule allows only a tested
sanitizer, and the survey forbids it for ceiling work. The instrument for that number is this library in `shadow` on
live traffic, which records counts and sizes only (`COUNTERS` keys `branch_prune.would_*` and `protected.*`).

**The cold pool, the bound on the default path** (read from `2026-12-21-step-one-traffic-measurement.md` 3.1, which
used `scripts/traffic_analysis.py`; the re-run is in section 8.1). Of 136,323 later Claude Code calls within 5
minutes of the previous one, 99.44% read the cache. Of 1,162 calls more than 5 minutes after it, 1,107 (95.27%)
still read it. So a call that is both past the gap and had no cache read, the only call the cold path may use, is
55 of 137,485 later calls (0.04%). Every other long-gap call has a live cache that a drop would break.

### 8.1 Re-run of the analyser

Observed 2026-12-21, `python3 scripts/traffic_analysis.py --since 2026-08-01` through heavy-run `--local`, on
`~/.cheaper/events` (645,014 lines folded to 180,903 calls; 137,749 Claude Code calls in 264 sessions, 2026-08 to
2026-11). It prints counts only, never an id or a path. The Q1 block, read from its JSON:

| Later calls in a session | Calls | With `cache_read` of 1,000 or more |
|---|---|---|
| all | 137,485 | 136,663 (99.40%) |
| within 5 minutes of the previous call | 136,323 | 135,556 (99.44%) |
| more than 5 minutes after it | 1,162 | 1,107 (95.27%) |

So **55 calls (0.04% of 137,485) were both past the 5-minute gap and had no cache read of 1,000 tokens**, the only
calls where a drop costs nothing extra. 1,107 long-gap calls still read the cache, which is why a gap alone is not
cold. Two limits on this bound: the "previous call" is the previous call in the session whatever agent made it, and
half of all calls are sub-agent calls (50.06%, the step-one measurement), so a session's gap can be shorter than any
one agent's; and `cache_read >= 1,000` is the analyser's proxy for a live cache, not the provider's statement of
one. It is an upper bound on how often the default (cold-only) path can fire, **not** a measure of what it would
save: the tokens in abandoned rounds at those 55 calls are unmeasured.

**Reading it.** With the cold pool this thin, the default path will almost never decide. The warm path
(`allow_warm`) is where most of any saving would be, and its break-even (section 5) needs the number this store
cannot give: how large a share of a long prompt is abandoned reads. That is what shadow mode records
(`would_drop_tokens`, `protected.*`, `cold_commit`/`warm_no_memo` counts). **The layer stays off and unwired; the next
step is a shadow-only call behind the dispatcher's seam, to measure that share before anyone turns it on.**

## 9. Interface

`branch_prune.prune_branches(body, *, mode, session, now=None, cfg=None, headers=None, sink=None, memo=None,
family="anthropic") -> (body, Outcome)`. It returns the caller's own object, unchanged, whenever nothing applies:
in `off`, in `shadow`, and on any fault. `post_usage(outcome, usage, *, memo)` feeds the zero-read rule.
`ledger_kwargs(outcome, *, model, session, request_id)` returns the arguments for `record_event`, or `None` when
there is no saving to record (shadow, a skip, a net loss). `pre_forward(...)` reads the mode through
`layer_kit.layer_mode`, which needs the name in `LAYERS` (the last commit).

## 10. Not verified

- The abandoned share of real conversations (needs shadow on live traffic).
- Whether a Claude Code sub-agent sends its own `x-session-id`; the layer needs one per conversation. If sub-agents
  share their parent's, a gap is measured against the latest call of any of them: that can only make a cold cache
  look warm, never the reverse.
- Whether harnesses re-send the history verbatim after a tool-result round (assumed, as the other layers assume).
- Shadow cannot mimic the zero-read self-disable: its provider reads describe the unpruned prefix, so a session
  that `on` would have switched off keeps reporting would-drop figures in shadow.
- Whether the provider's thinking binding survives a pruned prefix that a lapse later un-prunes (section 3): argued
  from the prefix-check page, never exercised against a real model.
- The marker's effect on answer quality: no model was asked. A dropped read that the model needed costs one extra
  read round; the replay counts a dropped run whose tool input the model asks for again (`regret_runs`).
- CI on `dev` (K1 to K4 still fail there); the whole gateway suite; any real provider call.
- Real latency on a million-token body: measured only on generated fixtures.

## 11. Independent review: findings and what was done

A fresh read-only subagent read the module and its tests with the Read tool only (it could not run code). Each
finding is a lead; I checked each against the code before acting.

| # | Finding | Checked | Disposition |
|---|---|---|---|
| F1 | a top-level `cache_control` with `ttl: "1h"` was not seen, so a one-hour entry looked cold | yes | fixed; `test_a_top_level_one_hour_breakpoint_is_a_one_hour_entry` |
| F2 | a request the layer stood down on (literal header, `context_management`, the kill switch) never refreshed the clock | yes | fixed (`_touch`); `test_a_request_that_stood_down_still_refreshes_the_clock` |
| F3 | replay did not re-check the protected tail, so a client rewind could expose it | yes | fixed (`tail_limit` in `_verify`); `test_a_replay_never_reaches_into_the_protected_tail` |
| F4 | decisions were committed before steps that can still abort | yes | fixed (committed last); `test_a_failure_after_the_plan_leaves_no_decision_behind` |
| F5 | the memo was keyed by session only, so a side call could erase it | plausible; whether handlers share ids is unread | fixed anyway: the key adds the digest of the first message; `test_a_side_call_in_the_same_session_does_not_erase_the_memo` |
| F6 | anchors missed trailing punctuation, absolute against relative paths, other extensions, bare `Dockerfile`, `tool_use_error` | yes | fixed; `test_paths_match_across_prose_punctuation_and_absolute_prefixes`. `_OPEN_ITEM` being unreachable at the default limit of 0 is by design (the knob exists to measure it). |
| F7 | regex cost is unbounded and the time budget cannot interrupt a regex | yes, and the first mutation run hung on it | fixed: token-start look-behinds, an `oversized` guard, a deadline check in every loop; `test_a_long_unbroken_token_is_scanned_in_linear_time` |
| F8 | shadow cannot mimic the zero-read self-disable | true | documented (section 10) |
| F9 | a replay could be aborted by the clock | yes | fixed: the deadline is enforced only while planning |
| F10 | an aborted call left stale figures in its event | yes | fixed; asserted in `test_a_failure_after_the_plan_leaves_no_decision_behind` |
| F11 | `protected.dropped` counted capped rounds | yes | fixed (`capped`). The latency test compares five wall-clock samples to the module's 200 ms budget and could flake on a loaded runner: left as is, and noted. |
| U1 | un-dropping a run once a thinking block follows it | the reviewer was right to doubt it; **I had it backwards** | fixed: a decision keeps replaying, a cold call does not recompute a pinned one, a thinking request gets no new decision (section 3); the test that asserted the old rule was rewritten |
| U2 | whether a top-level `cache_control` is a real Messages API field | not re-read; `cache_prefix.count_breakpoints` treats it as one | unverified |

## 12. Task-support lock-step status

Written last, once the build ends.
