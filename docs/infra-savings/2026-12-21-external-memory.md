# External conversation-state memory (layer 2 of the second-wave six)

Date: 2026-12-21. Branch: `claude/layer-external-memory-f31b49`. Module: `cli/assets/gateway/app/external_memory.py`
(kill switch `external_memory`). Spec: `2026-12-20-net-new-layers-spec.md` (the owner's text) and its survey.

Labels: **observed** = read in this repo or run, with the place named. **inferred** = follows from observed
facts, no control run. **unverified** = not checked.

## 0. Status (2026-12-23)

- **On `origin/dev`:** the module, its 10 test files and fixtures, the economics script and its test, and the
  12-21 stage patch. They reached `dev` in the storage harvest snapshot `a782ab9f` (and `4bb29e6` before it) after
  this lane's worktree was removed with uncommitted work in it. This document, the adoption note and one more test
  are the lane's own last commit.
- **Not registered, not wired.** `layer_kit.LAYERS` does not carry the name, so `layer_mode("external_memory")` is
  `off` whatever the environment says. `layer_catalog.HELD_ROWS` holds it as a held row, and the reason it gives is
  stale (section 8).
- **The 12-21 stage patch no longer applies** to the rebuilt `more_layers.py`; the adoption note replaces it.

## 1. Bottom line

The layer is built as a pure library, off by default, with no caller. It cannot save money on its own, and the
spec's mechanism ("so the raw turns can be trimmed harder") has no actor in this gateway. What the repo can
truthfully support, and what is built:

- **Records** of six kinds: the spec's four (fact, decision, open_item, file_summary) plus the two it says must
  never be dropped (directive, error), extracted by deterministic rules from the next request's history.
- **A block** of the records that are relevant to the current turn AND no longer visible to the model, appended to
  the end of the last user turn. Records whose source is still in the prompt are not injected (they would be paid
  for twice) unless the operator sets `CHEAPER_MEMORY_INJECT=always`.
- **Its ledger row is spend** (`tokens_spent`, an estimate). It never claims `cleared_input_tokens`: that saving
  belongs to the trim layer and claiming it here would count one token twice.
- **A local-only store**: process memory by default, a 0600 SQLite file only behind a second switch that is off.
- **The cache arithmetic** (`net_saving`, `affordable_block_tokens`) and a read-only script that applies it to the
  real event store (section 4).

Phase two, not built: the Haiku extractor, embedding match, and any wiring (section 9).

## 2. The spec's premises against this repo

| # | Spec premise | What the repo shows (observed) | Consequence |
|---|---|---|---|
| 1 | After each turn, extract records from it | The gateway never sees the reply. The buffered path reads only `parsed["usage"]` (`app.py:1476`); the stream path feeds a usage sniffer (`app.py:1431`); `on_complete(usage)` (`app.py:1405`) gets counts and ids, no text. | Extraction runs on the NEXT request's history, which the client resends in full. |
| 2 | A cheap local or Haiku-low call extracts them | No managed key: `_FWD_EXACT` (`app.py:498`) forwards the caller's own credential, and the one gateway-originated call, `_triage_tier` (`app.py:587`), uses it. The seam is synchronous (`more_layers.apply_more`, `more_layers.py:108`; the `_record` closure, `app.py:1103`). `requirements.txt` ships fastapi, uvicorn, httpx and tzdata: no model runtime. `ollama` and `llama-server` exist on the maintainer's Mac only. | The extractor built is deterministic. A Haiku extractor bills the caller, needs an async hook (decide-path ground) and its cost comes off any saving (section 4). Phase two. |
| 3 | The raw turns can then be trimmed harder | The gateway may not rewrite history: the preserved-thinking prefix check fails when an earlier message changes after a thinking block (`layers.py` header, lines 7 to 15). `clear_tool_uses` clears tool results only; nothing clears a decision or a directive. | The layer never edits a message. It restores what the model can no longer see. |
| 4 | Keyed by session | 0 of 94 rows in the local ledger carry a session id, and no file under `cli/src` or `cli/bin` sends `x-session-id`; the only readers are `app.py:1034` and `app.py:1507`. | `on` needs a client-sent id. `shadow` may key on a conversation anchor (first human plus first assistant message), which measures and never changes a request. |
| 5 | Inject the relevant records | The injected block is NOT in the client's next resend: the client never saw it. A changed earlier message after a thinking block is a 400 or billed-invalid thinking. | The layer stands down when thinking is requested or any thinking block is in the history. |
| 6 | Embedding match | No embedding runtime and no numpy in the product. | Keyword, file-path and symbol match. Embedding is phase two. |
| 7 | Register the name by appending to `LAYERS` | At the start of this lane a bare append turned 4 tests red in 3 files (control 122 passed; with the append 4 failed). Other lanes then landed per-layer registrations (`4ac95ff`, `218a293`, `3e4d8ad`), and the all-layers work moved registration into one table, `layer_catalog.py`. | Registration is the catalog owner's row (section 8). This lane did not edit `layer_kit.py`, `features.py` or the catalog. |

## 3. What it does

**Extraction** (`ingest`, `extract_message`). Deterministic and bounded: at most 400,000 scanned characters per
request, oldest messages first, so a long history is caught up over a few requests; a tool result is scanned at its
first 8,000 and last 4,000 characters. The client resends the whole transcript, so a watermark skips what was read;
if the message at the watermark changed (a client-side compaction) the scan restarts from the top and the old
records are kept, which is the case the layer exists for. Rules, per kind:

| Kind | Source | Rule |
|---|---|---|
| directive (pinned) | user text, never a tool result or a harness reminder | the first human message verbatim, plus every sentence with a cue (never, always, must, do not, make sure, from now on, only use, without changing, and similar) |
| error (pinned) | tool results | an `is_error` result, or a line with an error signature (`...Error:`, `error:`, `FAILED`, `panic:`, `command not found`); the tool call's path rides along |
| decision | assistant text | decided, we will use, going with, settled on, the plan is, and similar |
| open_item | user or assistant text | TODO, remaining, next step, still failing, blocked, and similar |
| file_summary | assistant tool calls | one record per path: read and edit counts, last message index; each call counted once |
| fact | assistant text | "X is defined in / lives in / depends on / listens on Y", only when it names a path or symbol |

A record is at most 480 characters. A longer one is cut AND flagged (`truncated`), never silently. Records are keyed
by a content hash, so reading a history twice adds nothing.

**Visibility** (`hidden_reason`). A record is injectable only when the model can no longer see its source:
`absent` (the message at its index is gone or different) or `cleared` (the provider's `clear_tool_uses` removed
its tool result: the response's `applied_edits` says the clear is active, and the last `keep` tool uses stay). This
is the gate that makes the layer pay for something the prompt does not already hold.

**Selection** (`plan_memory`). Directives are all or nothing: if the hidden directives do not fit the block cap
(default 1,200 estimated tokens) the layer injects nothing and says `pinned_over_budget`, never an incomplete set
called complete. The other kinds are scored against the current turn (a file hit 3.0, a symbol hit 2.0, shared
words 0.4 each, times a kind weight and a mild recency lift) and need a score of at least 1.5; the two latest hidden
errors ride regardless. A `cleared` record also has to fit `affordable_block_tokens`: half of what the clear saves
per call at the cache-read rate (section 4). A session past 1,000 pinned records is flagged and the layer stands
down for it.

**Stand-downs** (each a counted `skip:<reason>`): off or unregistered, not the Anthropic shape, thinking requested or
present in the history, no session id (for `on`), nothing hidden, nothing relevant, uneconomic, pinned over budget,
pinned overflow, an unusable last turn.

## 4. Cache economics: does trimming raw turns save money?

**The arithmetic (observed prices, `model_prices.json`, dollars per million tokens).**

| Model | fresh input | cache read | 5-minute write | read / input |
|---|---|---|---|---|
| Opus 5.5 | 4 | 0.2 | 5 | 0.05 |
| Sonnet 5.5 | 2 | 0.1 | 2.5 | 0.05 |
| Haiku 5.5 | 0.1 | 0.01 | 0.125 | 0.10 |

- A memory block of M tokens rides in the uncached tail of every call, at the FRESH rate. A cached token costs 0.05 of
  that on Opus and Sonnet, so an M-token block costs as much per call as 20 x M cached tokens. For a clear of C tokens
  to cover it, M must stay under 0.05 x C: 1,000 tokens for a 20,000-token clear. The runtime gate allows half of
  that (`affordable_block_tokens`, 500 tokens), and only for records restored because of a clear.
- A clear invalidates the cached prefix after it, so the first call afterwards WRITES the T tokens that follow the
  cleared region instead of reading them: T x 4.8 per million on Opus, 24 times the read price. With no block the
  break-even is **24 x T / C calls**. The feasibility doc (section 4.5) says 11.5; it used the older 0.1 and 1.25
  ratios, which the 5.5 rows do not have. C = 20,000 and T = 40,000 gives 48 calls; a 500-token block doubles it to 96.
- A decision or directive sits in user or assistant text. `clear_tool_uses` never removes it, so a record of it saves
  nothing and only costs. That is why the layer injects what the prompt no longer holds, and why its row is spend.

**What follows (inferred from the arithmetic; section 7 checks it against the real store).**

1. Memory cannot pay for itself. It restores information so that a clear, or a client's own compaction, is safe; the
   saving belongs to the clear.
2. It makes a clear cost more, never less, unless it lets the clear be larger or earlier than it could safely be
   without it. Nothing here can show that: it needs answer quality with and without the block, which is unmeasured.
3. A Haiku extractor adds its own cost to every call, clear or not (the figure is in section 7).

## 5. The store and the privacy decision

Records are prompt-derived text: a decision, a file path, an error line, a user's own rule. They are as sensitive
as the prompt. The design therefore has two separate switches and an owner decision (section 8, D1):

- **Process memory (default).** `RamStore`: bounded (32 sessions, 500 non-pinned and 1,000 pinned records each, a
  24-hour idle expiry), keys are hashes of the session id, lost on restart. The client resends its history, so a
  restart only costs the records of turns the client has already compacted away.
- **Disk (second switch, default off).** `CHEAPER_MEMORY_DISK=1` attaches `DiskMirror`: a SQLite file at
  `~/.cheaper/memory.db` (`CHEAPER_MEMORY_DB` overrides), created lazily, mode 0600, its folder 0700, seven-day
  retention, write-through, a write failure counted and never raised. With the switch unset nothing is created,
  opened or written (a test points the path into a temp folder and asserts neither the file nor its folder exists).
  **Nothing is written to disk until the owner answers D1.**
- **No record text anywhere else.** A `LayerEvent` carries counts, kinds, reasons and estimated token counts only;
  a test plants a canary string in a directive, shows it reaches the request, and asserts it is in no event.
- **Local only.** The module imports no network, subprocess or ssl module (asserted on its source) and runs with
  `socket.socket` patched to raise.

## 6. How it composes with the other layers

- **trim** (`layers.apply_request`, the provider's `clear_tool_uses`) runs first. This layer reads its `keep` from
  the request's `context_management` edit (default 3) and learns from the response's `applied_edits` which
  results the provider cleared and how many tokens that was. It edits nothing trim owns and never claims its tokens.
- **hoist and delta** digest the client's original turns, so the memory stage runs after them in `apply_more`;
  it reads the conversation from the body it is given, never from another layer's edit. The block goes after the
  client's last cache breakpoint, in the uncached tail, so the cached prefix is the same objects as before.
- **budget** appends one sentence to the same turn; memory is placed before it so the hint stays last.
- **`layers.py` trimming and `delta_context.py` are not edited.**

## 7. Evidence

Run through `heavy-run --local`, Python 3.11, explicit paths, 2026-12-23, on `origin/dev` `09151ef3ab47` (the module and its tests reached `dev` in the harvest snapshot `a782ab9f`; this lane's last edits are the dedupe test and these documents).

- **Tests, the 11 files of this layer:** 76 passed in 1.85s.
- **Latency (spec: p95 under 200 ms):** external_memory latency, 1679484 byte body: cold p95 33.9 ms, warm p95 0.28 ms.
- **Mutation check:** caught 40 survived 0 of 40. Single-line breaks in a scratch copy, the control green first. Survivors: none.
- **Not run:** the rest of the gateway suite, CI, any real provider call, any real traffic through the layer.

**The real store** (`scripts/memory_economics.py`, `~/.cheaper/events`, run 2026-12-21): 137749 calls in 264 sessions, list-price spend [amount omitted], trigger 100,000 tokens, T = 40,000. C, M and T are scenario inputs: the store holds tokens, never content. Every call is priced as a cache hit, which flatters the clear.

| C cleared | M block | sessions net-positive | net $ | net, share of spend | memory $ | rewrite $ |
|---|---|---|---|---|---|---|
| 10000 | 0 | 178 of 263 | [amount omitted] | 1.74% | 0.00 | [amount omitted] |
| 10000 | 500 | 162 of 263 | [amount omitted] | 0.70% | [amount omitted] | [amount omitted] |
| 10000 | 1000 | 0 of 263 | [amount omitted] | -0.35% | [amount omitted] | [amount omitted] |
| 10000 | 2000 | 0 of 263 | [amount omitted] | -2.44% | [amount omitted] | [amount omitted] |
| 20000 | 0 | 187 of 263 | [amount omitted] | 3.74% | 0.00 | [amount omitted] |
| 20000 | 500 | 176 of 263 | [amount omitted] | 2.69% | [amount omitted] | [amount omitted] |
| 20000 | 1000 | 173 of 263 | [amount omitted] | 1.65% | [amount omitted] | [amount omitted] |
| 20000 | 2000 | 0 of 263 | [amount omitted] | -0.44% | [amount omitted] | [amount omitted] |
| 50000 | 0 | 205 of 263 | [amount omitted] | 9.64% | 0.00 | [amount omitted] |
| 50000 | 500 | 198 of 263 | [amount omitted] | 8.59% | [amount omitted] | [amount omitted] |
| 50000 | 1000 | 186 of 263 | [amount omitted] | 7.55% | [amount omitted] | [amount omitted] |
| 50000 | 2000 | 181 of 263 | [amount omitted] | 5.46% | [amount omitted] | [amount omitted] |

A Haiku extractor on every call would cost [amount omitted], 1.03% of spend.

**What the table says (read, not a forecast).**

- **A clear alone pays on this traffic**, under the scenario's assumptions. With C = 20,000 and no block, 187 of 263
  sessions come out ahead and the total is [amount omitted], 3.74% of list-price spend. The rewrite the clear forces costs
  [amount omitted] in all ([amount omitted] a session): sessions are long (the median is 203 calls), so one rewrite is small beside
  hundreds of cheaper reads.
- **A memory block takes back a large share of that.** 500 tokens a call cost [amount omitted] across the sessions: 26% of the
  20,000-token clear's gross ([amount omitted]), 52% of the 10,000-token one's ([amount omitted]). At 1,000 tokens the block costs
  more than the whole 10,000-token clear; at 2,000 it costs more than the 20,000-token one (net [amount omitted], no session
  ahead).
- **The break-even sits where section 4 puts it.** On Opus and Sonnet the per-call margin is zero at
  M = 0.05 x C: no session is ahead at C = 10,000 with M = 1,000, nor at C = 20,000 with M = 2,000. The table and the
  arithmetic agree; that is a consistency check, not independent proof.
- **A Haiku extractor on every call costs [amount omitted], 1.03% of spend**: about a quarter of a 20,000-token clear's gross,
  half of a 10,000-token one's, a tenth of a 50,000-token one's, and it is paid whether or not a clear happens.

**What it cannot say.** The real size of a clear, of the tail, and of a useful block (the store holds no content);
that a clear is as safe for answer quality with or without the block; that every cache entry was live (a 5-minute
expiry would turn some reads into writes and shrink every gross above); and any effect on the traffic of a client
that sets its own breakpoints. The figures are list-price equivalents.

**Verdict for the spec's question.** Clearing old tool results saves money after cache pricing on long sessions, and
that saving belongs to the trim layer. This layer is a cost that makes a clear safe to take, bounded by
`affordable_block_tokens`. It stays off, and it should stay a cost the owner chooses, not a saving anyone books.

## 8. Owner decisions, and how it is adopted

Nothing here is decided. Defaults are the safe ones.

- **D1, derived records on disk.** The open decision from `2026-12-21-six-layer-feasibility.md` section 8 item 4,
  now for this layer: may records derived from prompts (decisions, paths, error lines, a user's own rules) be written
  to disk at all? Default: **no**. They live in process memory only. The disk copy is built, tested (0600, lazy,
  switch off) and inert until the owner answers. Process memory is also storage of prompt-derived text; it is
  bounded, expires in 24 hours and is lost on restart.
- **D2, a session identity.** `on` needs a client-sent `x-session-id`; none of today's clients sends one (section 2,
  row 4). Without it the layer can only run in `shadow`. Does the owner want clients asked to send one, or a
  harness-specific identity read from the request body? A body field was **not** verified for any real client.
- **D3, the Haiku extractor.** It bills the caller's own key, needs an async hook (the decide-path owner's ground)
  and sends every turn's new text to a second call. Its measured price is in section 7. Build it only if the owner
  wants records richer than rules give.
- **Adoption.** Registration and wiring are now one move in the all-layers catalog (`layer_catalog.py`): the name
  in `layer_kit.LAYERS`, and a move from `HELD_ROWS` to `ADOPTED_DIRECT`. The held reason on `dev` ("no mode switch")
  is stale: the layer has had a standard `pre_forward` and `post_usage` since its first version. It needs **no
  `app.py` hunk**. `2026-12-21-external-memory-seam-for-the-decide-path-owner.md` lists what the generic stage does
  not yet give this layer: the raw usage with `applied_edits`, a spend row, and a session id from a client.

## 9. Phase two, not built

- The Haiku extractor and a response-capture hook, so extraction can run after the reply instead of on the next
  request (an async call on the caller's key; D3).
- Embedding match (needs a runtime the product does not ship).
- A client session identity (D2) and per-harness adapters.
- Modelling repeated clears in one session (section 4 prices one clear per session).
- Folding the layer into the Features tab as `wired=True` once the stage lands.

## 10. Not verified

- Any behaviour against real traffic: no layer event exists on this machine, and `on` is inert without a session id.
- That a user turn whose last block is a text block after `tool_result` blocks is accepted by the provider in every
  case (the shape is the one `output_budget` and the other layers already produce; no live call was made).
- Whether the injected block improves or harms answers. Nothing here measures quality.
- The cleared share a real clear attributes to memory, and the real C, T and M: the event store holds no content.
- A lead for the budget layer's owner, not tested: `output_budget.plan_budget` appends its hint to the last user
  turn of tool-free requests and does not check for thinking blocks in the history; the next resend then lacks the
  hint after a thinking block was produced. Read from the code, not run against the provider.

## 11. Task-support lock-step status

Application code, so the full lock-step applies. A phase marked N/A or not run is not done.

| Phase | State | Evidence or reason |
|---|---|---|
| issue-reporter | done | sections 1 and 2 |
| backlog-groomer | done | the board row and the decisions in section 8 |
| sprint-planner | done | scope fixed before code: library only, no `app.py`, no `layers.py`, no `delta_context.py` edit |
| dev-implementer | done | `external_memory.py`, `scripts/memory_economics.py`, the tests, this document |
| reviewer | **not run** | author and one advisor consult only; the advisor's read of the design changed three things (the thinking stand-down, the visibility rule, the session key) but is not an independent code review |
| qa-runner | done, scoped | section 7 |
| reviewer-qa | **not run** | no independent review of the test selection or the mutants |
| uat-releaser | N/A | nothing is wired, deployed or user-visible; the layer is off and unregistered |
| auditor | partial | documentation lane: every claim names its source or says unverified; no separate audit pass |
| sprint-reporter | this table | the only record that the lock-step ran, including what did not |

Not run: the account team manifesto read and the two AI plan sub-agents (requirements, teams). A skipped phase, not
a completed one. Spec Kit (`rules/spec-kit-for-large-work.md`, set 2026-12-22) was not run either: this lane was
built before that rule existed, and its brief, spec and survey are the documents it was built from.
