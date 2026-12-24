# Layer 4, predictive tool-call elision (`elide`): step zero

Written 2026-12-21 on `origin/dev` `c4c6e45`. Spec: `docs/infra-savings/2026-12-21-unique-layers-spec.md`
section 4. Survey: `2026-12-21-unique-layers-survey.md` (premise check 4). **observed** means read or run
in this session and named; **inferred** means not checked; **unverified** means I say so rather than guess.

## 1. Bottom line

1. The gateway can never skip a tool call and can never edit the model's `tool_use` without corrupting the
   turn. Real elision is a harness-side hook and is phase two (section 6). What is built now is a shadow
   measurement at the gateway.
2. **The spec's saving premise fails.** Skipping a call and injecting a predicted result of the same size
   saves no tokens: the model has already emitted the `tool_use` (billed output), and the next request must
   still carry a `tool_result` for it. The saving is the tool's own execution time and local compute, which are
   not tokens. Tokens are saved only if a shorter pointer replaces the result, and that is the tool-result
   dedup layer, which a sibling thread owns (section 7). So the shadow figure I record is "tokens a pointer
   would have saved", named as such.
3. The repeat ceiling **cannot be sized from the real ledger**: the event store holds no tool name, input hash
   or result hash (section 5). I did not scan raw transcripts. The honest number is "unmeasured until the shadow
   observer has run", and the observer exists to produce it.
4. The spec's 5 % false-elision rate is **not observable as written** (nothing is elided, so "the model later
   requests the real result" never happens). What shadow can see is a prediction miss: the same (tool, input)
   came back with a different result. That is a stricter measure, because a silent stale injection never makes
   the model ask again. The auto-disable is driven by it.

## 2. Where a tool call and its result are each visible (observed)

| Moment | Where the gateway sees it | Observed in |
|---|---|---|
| The model asks for a tool | the **response**: a `content_block_start` with a `tool_use` block, then `input_json_delta` fragments (stream), or a `content[]` block (buffered) | `_SseUsageSniffer._line`, `app.py:1331` to `1338`: it reads only the block `type`, to flag a stream unsafe for the sentinel; the tool name, id and input are never read |
| The harness runs it | **never**. No `subprocess`, `Popen` or `os.system` in `cli/assets/gateway/app/*.py` (grep returned nothing; the same grep form found `x-session-id` 3 times in `app.py`) | grep |
| The result comes back | the **next request**: a `tool_result` block in the last `user` message, joined to the call by `tool_use_id` | Anthropic docs, "Parallel tool use": "return one tool_result for each tool_use block, all together in the next user message. Match each result to its call with tool_use_id" |
| The call again | the **same next request**: the client re-sends its whole history, so the assistant `tool_use` (name, id, full input) and its `tool_result` sit in the body together | inferred from the Messages API being stateless and from `learning_store.turn_facts` reading `msgs[last_i + 1:]` to count hops and tool errors |

Consequences. (a) One request body holds a complete (name, input, result) triple for every earlier call, so the
shadow observer needs the request side only: no `input_json_delta` accumulation, no `_forward` hunk. (b) Every
request replays all earlier triples, so the observer must process each `tool_use_id` once per conversation or it
recounts history as repeats (tested). (c) The code that reads `tool_result` today does not hash it:
`layer_kit.last_user_has_tool_result` and `learning_store` (the `is_error` count) only.

## 3. Spec premises that fail or need restating (each named)

| Spec text | What the code and docs show | What I do |
|---|---|---|
| "the call is skipped and a predicted result injected" | The gateway does not run tools (section 2). Rewriting a `tool_use` in the response, or dropping one, leaves a `tool_result` with no call, or a call with no result. | Shadow only at the gateway; real elision is a harness hook (section 6). |
| "Tokens avoided" for a skipped call | The injected result is the same size as the real one, and the `tool_use` output is already billed. No tokens are saved; execution time is. | Record `hyp_tokens_if_pointer` = result size minus a fixed pointer size, labelled hypothetical, in `detail`. `tokens_avoided` stays 0 on every shadow row (the `terminate_shadow` precedent), so nothing is added to any total. |
| "A false elision (the model later requests the real result) is logged" | Needs real elision. In shadow the call always runs. | Count a prediction miss: same (tool, input), different result hash. Keep "asked again" as a separate counter that shadow reports as not observable (0 by construction, never as a pass). |
| "Confidence is based on mtime, content hash, or lexical overlap" | The gateway cannot stat the user's disk. mtime and on-disk content are not in any request. | Section 4. |
| "Disabled for tools with side effects" | The gateway cannot tell a tool's effects, only its name. | Explicit allowlist, default deny; an unlisted tool is never a candidate and invalidates what came before it (section 4). |
| Session-scoped state | `session = request.headers.get("x-session-id") or ""` (`app.py:1034`). **In the real gateway ledger all 94 of 94 `decisions` rows have an empty `session`** (aggregate query, read-only, no ids printed). The ledger is old (rows end 2026-08-10), so whether today's harness sends the header is **unverified**. | Never key on the raw `session`. Key a conversation the way `learning_store.turn_facts` does: a salted hash of the session id and the first human message. Without a session id, two conversations that open with identical words collide, which is the limitation `learning_store` already states. The observer counts how many conversations were keyed by opener, so the effect is visible. |

## 4. Signals the gateway has, and does not have

| Signal | Available at the gateway? | Use |
|---|---|---|
| Tool name | yes | allowlist; per-tool counters |
| Hash of the tool input | yes (full input is in the history) | the key, with the name |
| Hash and size of a past result for the same key | yes, from the history | the prediction; the outcome |
| Whether the past result was an error (`is_error`) | yes | an error result is never stored or predicted |
| Whether any other tool ran in between | yes, from the history | **invalidation**: any call that is not on the allowlist (a shell, an edit, a write, an agent, an MCP tool) bumps a per-conversation epoch, and a fingerprint from an older epoch is never a candidate |
| Time since the earlier call | approximately (request arrival time; unknown for history first seen after a restart) | an age bucket on the outcome counters |
| File mtime, size, on-disk content hash | **no** | harness-side only (section 6) |
| An edit made by the user outside the session | **no** | shows up only as a `changed` outcome |
| Lexical overlap | no (and not needed for an exact repeat) | not used; a near match is a different layer |
| Whether the tool has side effects | no | the allowlist is inferred, see below |

**The allowlist is inferred, not read from traffic.** The event store holds no tool names (section 5), so I
cannot justify it from what real sessions call. It is `Read`, `Glob` and `Grep`: the Claude Code file read, file
pattern search and content search tools, which read the filesystem and write nothing. Not on it, on purpose:
`Bash` (arbitrary effects), `Edit`, `Write` and `NotebookEdit` (write), `Task` (spawns work), `WebFetch` and
`WebSearch` (the answer changes with the world and a repeat is not the same question), `TodoWrite` (state), and
every MCP tool (unknown effects). The observer also counts every tool name it sees that is not on the list
(capped at 64 distinct names, each truncated and restricted to a safe character set, names only), so the list can
be checked against real traffic once shadow has run.

## 5. The ceiling on the real ledger: not measurable here

- `cli/src/peek/emit.js` stores tokens and frozen inputs only, with `FORBIDDEN_KEYS = ['text', 'prompt',
  'path', 'file', 'cwd', 'dir', 'snippet']` (read, lines 23 and 43). No tool name, input hash or result hash is
  stored, so "what share of tool results are exact repeats of an earlier one in the same session" has no answer
  in the event store. The step-one report says the same about file re-reads (section 7 there).
- `scripts/traffic_analysis.py` reads that store. It reports the provider's cache counters and an exact-duplicate
  ceiling on whole prompts, not on tool results. It cannot be turned into a tool-repeat figure.
- The gateway ledger (`~/.cheaper/metrics.db`) has one table, `decisions`, 94 rows, no tool columns and no
  `layer_events` table yet (the table is created when the gateway starts on current code).
- The only source of the number is raw Claude Code transcripts. Step-one section 7 says that needs "an
  authorised, tested sanitizer", and the sibling `layer-tool-result-reuse` thread reached the same stop. **I did
  not read any transcript.** If the owner wants the number before the seam lands, that is the decision to make
  (section 8).
- A bound from what exists: none. Cache reads are 98.2 % of input tokens and 76.3 % of input spend (step-one
  report), which says repeated *context* is cheap, so a duplicate tool result already costs about a tenth of fresh
  input on every turn after its first. That makes a pointer's saving per result small, but it does not size the
  repeat rate, and I do not derive a ceiling from it.

## 6. Phase two: a harness-side hook (feasibility read, not built)

- **What exists (observed):** the CLI wires `SessionStart` and `UserPromptSubmit` hooks only (`install.js:55` to
  `112`; `freshness.js:451`). It installs no `PreToolUse` hook.
- **What a harness hook could do that the gateway cannot:** see the tool call before it runs, `stat` the file
  (mtime, size) and hash its content for `Read`, and answer with a short message instead of running the tool. That
  is the only place the spec's "mtime or content hash" confidence exists.
- **Open and unverified here:** the exact hook contract (whether a `PreToolUse` hook can supply a result or only
  block with a reason the model reads, what the model sees, whether it is flagged as an error), which tool inputs
  it receives, and whether a blocked call counts as a tool result for the turn. Read the harness's hooks reference
  before building; I did not.
- **Why it matters for tokens:** a block message that is a one-line pointer is the only variant that saves tokens
  (section 3). A hook that re-injects the full file saves execution time only.
- **Predictor reuse:** `elision.predict()` is a pure function of a conversation's state and a (name, input hash)
  key. The AST-diff survey asks the `pre_inject` layer to agree one predictor with `elide`; this one is the shared
  piece, and a hook helper under `cli/src/` would port its rules, not import it (JS, not Python).

## 7. Overlaps (the survey asked me to record each)

| Sibling | State read | What I do |
|---|---|---|
| `layer-tool-result-reuse` (semantic tool-result reuse, `tool_result_cache.py`) | board row only; 0 commits and nothing on `origin/dev` | Its row says `elide` should import it. Nothing has landed, so I build my own minimal keying and do not copy from an unmerged branch. Before my PR I re-check `origin/dev`; if it has landed I switch to its keying. My distinct part is the cross-request prediction and the per-tool miss rate, not the in-history duplicate scan. |
| `layer-incremental-tools` (layer 4, second wave) | board row; 0 commits | Different problem: slicing a tool result. No shared code. |
| `session-tool-share`, `request-collapse` | 0 commits | Not read further. |
| AST-diff `pre_inject` | survey row | Shares the predictor idea (section 6). |
| `terminate_shadow` sentinel | landed | Copied its recording shape: `tokens_avoided = 0`, hypotheticals in `detail`, `basis = "shadow_estimate"`. |

## 8. Decisions for the owner

1. **Authorise a sanitized transcript pass** (counts and hashes only, never content) to size the repeat share
   before shadow has run, or accept "unmeasured until shadow has run on real sessions". I took the second, as the
   earlier thread did.
2. **Should `on` exist at the gateway at all?** It cannot do more than `shadow` (section 3). The registry row
   lists it as identical to `shadow` unless the pinned registry tests are relaxed to allow two states.

## 9. Not verified

- That the harness sends `x-session-id` today.
- The `PreToolUse` hook contract (section 6).
- That the Claude Code tool names in section 4 are the names in real traffic (inferred from the harness's tool
  set, not from the store).
- Any real-traffic repeat or miss rate.

