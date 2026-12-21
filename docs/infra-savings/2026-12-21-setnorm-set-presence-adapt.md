# presence_adapt: feasibility, holdout design and an inert planner (set-normalization set, layer 3, phase two)

Written 2026-12-21 against `origin/dev` `b180b97`. Spec (owner text): section 3 of
`2026-12-21-setnorm-set-spec.md`. Survey: `2026-12-21-setnorm-set-survey.md` sections 1, 2 and 5 (item 3).
**observed** = I ran or read it in this session, named by command or page. **by proxy** = a fetch subagent read the page
and reported; I did not open it myself. **inferred** = not checked. "My grep did not match" is never written as "there is
no X": every zero below has a positive control beside it.

## Result

The layer could plausibly apply on two of the eight routes this gateway serves (OpenAI and Mistral) and on Qwen only for
models whose default is known; nothing measured travels on any of them, and its premise points the wrong way in the one
provider wording read verbatim. It stays off. Six findings, each enough
alone to stop a wiring decision:

1. **The field does not exist on the route that carries all measured traffic.** The Anthropic Messages request schema
   (4,819 lines, from the docs server; counted by a subagent and re-counted by me with `grep -c -i -F` on the saved
   output) has 0 lines containing `penalt`; controls `max_tokens` 8 and
   `stop_sequences` 3. `temperature`, `top_p` and `top_k` are also 0: API version 2026-10-21 removed them. Anthropic's
   OpenAI-compatibility layer lists `presence_penalty` as "Ignored". Ceiling on 137,749 measured calls: 0.
2. **On the compat routes a write breaks the caller's request or changes it unpredictably** (section 1): xAI Chat
   Completions and Kimi's fixed-at-0 models answer a non-default value with an error; DeepSeek ignores it; Qwen's
   default is 1.5 on many models, so "add 0.15 to the default" would *lower* the penalty there; Gemini is
   unverified. OpenAI, Mistral and Qwen list it without a stated restriction (Qwen's default varies by model), and
   OpenAI's behaviour on its reasoning models is unverified.
3. **The sign of the lever is not supported.** OpenAI's reference says a positive value raises "the model's likelihood
   to talk about new topics" (section 1). Raising it for classes that drift is, on that wording, the opposite of the
   spec's goal. No page read ties a presence penalty to staying on topic.
4. **There is no off-topic rate to read.** No label, no response text and no outcome beyond token counts reach the
   completion hook; `learning_store` keeps a re-ask similarity, which is not drift (section 4).
5. **A penalty changes the token distribution, not the count, so `tokens_avoided` is unknown** without a randomized
   holdout (section 6). With no eligible traffic today the holdout has nothing to draw from.
6. **The writer is not shared.** `temp_adapt` (PR #30) owns `temperature` only and says it did not generalize; this lane
   owns a `presence_penalty` planner and no writer (section 3).

What ships: this doc, `presence_adapt.py` (a pure planner, an arm assignment and a tally; off, unwired, writes nothing
unless a caller passes `allow_write=True`, allow list empty), its tests, and a `git apply` patch with a cover note for
the handler owner (section 8). No `layer_kit.LAYERS` name and no `Feature` row (section 9).

## 1. Provider facts (what the docs say, not what I recall)

| Route (`OPENAI_COMPAT_FAMILY`) | `presence_penalty` | How read | For a writer |
|---|---|---|---|
| anthropic, `/v1/messages` | **not a request field** | observed: the schema scan in the Result | never |
| Anthropic's OpenAI-compat layer | "Ignored" in the request-fields table | observed: whole page | not a gateway route |
| openai | -2.0 to 2.0, default 0. Positive values "penalize new tokens based on whether they appear in the text so far, increasing the model's likelihood to talk about new topics" | by proxy, then the sentence re-read by a second fetch (first 39,929 of 228,354 characters). Reasoning-model behaviour: no sentence in the reasoning guide or the gpt-5 pages | candidate per served model, unverified |
| xai | Chat Completions: not supported by `grok-3` and reasoning models, a set value returns a 400; the Responses API accepts and ignores | by proxy, two pages in full (docs.x.ai redirects to docs.grok.com) | never |
| mistral | listed, described as penalizing repeated words; range and default not read | by proxy, 100,000 of 113,242 characters; description partly from an extracted summary | candidate, unverified |
| deepseek | deprecated, no effect, no error, also in thinking mode | by proxy, two pages in full | no-op |
| moonshot | fixed at 0 on kimi-k3, k3.1-pro, k3.1-pro-highspeed, k2.7-code, k2.6 (and k2.7-code-highspeed); any other value errors | by proxy, overview in full | never on those; others unverified |
| qwen (compatible mode) | -2.0 to 2.0; **default depends on the model**: 1.5 for several non-thinking and qwen-max models, 0.5 for some qwen-plus thinking modes, 0.0 for others | by proxy, about 78,000 of 138,590 characters | unusable unless the served model's default is known |
| google (Gemini compat) | not mentioned on the compat page. Google Cloud's parameter page: a custom value is an error on Gemini 3.6 Flash and later. The AI Studio reference lists it with no limit | by proxy; the two Google pages disagree | unverified |

Two consequences. **"Absent means the provider default, which is 0" is false for Qwen** and unchecked elsewhere, so the
planner takes the default from its allow list and never assumes it. And one process serves one compat family
(`app.py:227`), so OpenAI and Mistral are the plausible routes, and Qwen only with a known per-model default; all
are unprobed per served model.

## 2. Gateway facts (observed at `b180b97`)

- **No sampling field is read or written.** `git grep -n -F presence_penalty -- .` under `cli/assets/gateway` exits 1
  (no match). The control, `temperature`, matches four test files (Gemini, Meta and Qwen wiring, `test_meta_gateway.py`)
  and no file under `app/`.
- **`chat_completions` (`app.py:1496`) forwards the caller's body unchanged except `model`.** The served model replaces
  the requested one after `decide` (`:1595`); the only other write is Grok's `inject_effort` (`:1609`), whose guards
  are the precedent (shallow copy, caller's value never overwritten, passthrough never touched). `new_raw =
  json.dumps(body)` (`:1615`) is what goes upstream. Two wiring tests pin "nothing else changes":
  `test_only_the_model_field_differs_from_what_the_caller_sent` in `test_app_qwen_wiring.py:130` and
  `test_app_gemini_wiring.py:157`; a third, `test_chat_completions_for_a_meta_model_goes_to_the_chosen_provider`
  (`test_app_meta_wiring.py:144`), asserts a caller's `temperature == 0.1` arrives (the Meta route returns before the
  point where a writer would sit). A writer that adds a field on the Qwen or Gemini route would turn the first two red,
  which is a reason for its allow list to start empty.
- **There is no stage seam on this route.** `more_layers.apply_more` returns at once when `family != "anthropic"`
  (`more_layers.py:108`) and is called only from `messages()` (`app.py:1084`). So the call site for any layer on
  `chat_completions` is handler ground (board hard rule 1): a `git apply` patch and a cover note, section 8.
- **What the completion hook sees.** `_record(u)` (`app.py:1621`) receives input, cache and output token counts, a
  status and ids. No response text, no stop reason, no label of any kind.
- **Classes.** `task_class.CLASSES` has five; `code_fix` and `code_gen` are `CRITICAL`. `classify` reads the last user
  turn through `layer_kit.content_text`, which takes a string or `text` blocks, so a Chat Completions body classifies
  as well as a Messages body (observed in the source; not run on real OpenAI traffic).
- **`learning_store`** is off unless `ROUTER_LEARNING` is exactly `record`, stores `sim_next` (a sketch similarity
  between consecutive human turns, NULL when silent) and no label, and is called from both handlers
  (`app.py:1092`, `:1617`). Its module header still says "NOT WIRED"; that sentence is stale (outside this lane).
- **Measured traffic is all Anthropic Messages.** `2026-12-21-step-one-traffic-measurement.md`: 137,749 Claude Code
  calls over three months, plus 43,148 folded Codex rows excluded because usage is estimated. Whether any Codex row
  passed `/v1/chat/completions` is unverified; `fingerprints_codex.py` says no OpenAI-route corpus exists here.

## 3. Boundary: who writes a sampling field

| Layer | Field | State read 2026-12-21 |
|---|---|---|
| `temp_adapt` (fragment set 3) | `temperature` | PR #30 on `wt/fragment-temp-adapt`: `temp_adapt.py` plans, `apply_temp` is the only writer and is off (`allow_write=False`) |
| `freq_adapt` (list-expand 3) | `frequency_penalty` | landed as a boundary doc, no code |
| `typicalp_adapt` (split-collapse 2) | `typical_p` | PR #42: boundary doc, no code |
| `topp_adapt` (multi-line 3) | `top_p` | PR #66: plan-only library (`allow_write=False`), tests, and a doc asking the owner who owns sampling (A one shared stage, B only `temp_adapt`, C neither writes) |
| `presence_anneal`, `complexity_temp` | `presence_penalty`, `temperature` | spec and survey only |
| this lane | `presence_penalty` | feasibility doc, inert planner |

**Answer to the question the survey asks.** I do not write `temperature`, and `temp_adapt` does not write
`presence_penalty`: its section 6b says it did not generalize into a `set_field(body, field, value)` because range,
accepted families and 400 behaviour differ per field. There is therefore no shared writer. `temp_adapt` owns the
`temperature` writer (if PR #30 merges); this lane owns a `presence_penalty` planner only, and `presence_anneal` (dict-update
set 3) should add a schedule to it and not a second writer, the same rule `temp_adapt` states for `complexity_temp`. If
the owner prefers one `sampling.py` for all fields, that is a refactor after at least two planners exist. `topp_adapt`'s
doc (section 6) shows why a shared stage matters for `temperature` and `top_p`: they cannot both be sent. No page read
puts `presence_penalty` in such an exclusion, so this lane needs no shared stage for correctness; if the owner picks
option A, `plan_presence` is the field-specific part to fold into it.

## 4. "Off-topic rate per task class": what it could be measured from

**It cannot be measured from anything the gateway holds today.** What exists, and why each one fails:

| Candidate source | Observed | Why it is not an off-topic rate |
|---|---|---|
| A label column | none: `layer_events`, `decisions` and the `learning_store` schema carry tier, model, class, counts and `sim_next`, no label | nothing to count |
| The response text | the completion hook gets token counts and a status only (section 2); the ledger stores no text | "off-topic" compares the answer with the request, and the answer is never read |
| `learning_store.sim_next` | a similarity between consecutive human turns, off by default, no threshold validated (its own header) | it is a re-ask signal. A user re-asks because the answer was wrong, incomplete, too long or a new thought; drift is one cause of many. It is censored when the user goes silent |
| The local database | `~/.cheaper/metrics.db` is 94 decision rows from August (`2026-12-21-step-one-traffic-measurement.md`); `layer_events` has no rows for this | no population |
| `task_class` | a keyword class of the request (summarize, explain, review, code, default) | a request class, not an outcome |

So the spec's "historical off-topic rate" has no source here. The honest options are: (1) the operator supplies the
table, with a stated origin and date, as an input the planner reads and never invents (what the library does, and its
default is empty, so no class qualifies); (2) a judge or embedding check on the response, which is a separate layer
(cheap-model validation) and needs the response text, which the gateway does not keep; (3) the re-ask rate as a
guardrail only, never as the trigger. This lane does not build a classifier for drift. A table seeded from a guess
would be the failure the survey warns about: a rate with no source that then decides a request parameter.

## 5. Direction, and what a penalty does to token count

- **The provider's own wording points the other way from the spec** (section 1: the documented effect of a positive
  `presence_penalty` is to make the model *more* likely to move to new topics). If that reading is right, raising it
  for classes that drift is the wrong sign, and the lever for "stay on topic" is a lower or zero penalty. I do not
  assert that: it is a description of a logit adjustment, and no measurement here shows a drift effect in either
  direction. It does mean the premise is unproven in the direction the spec states, and a holdout must be two-sided.
- **A penalty changes the distribution of tokens, not the count.** Nothing in the docs ties it to output length. It
  could lengthen an answer (more new material), shorten it, or leave it unchanged. Every token figure for this layer is
  therefore unknown unless a randomized holdout measures it. `tokens_avoided` is stored as unknown, never estimated;
  a net increase goes in `tokens_spent` (the net-accounting rule in the survey).
- **The spec's "all adjustments are logged" is satisfied by counts**: the class, the arm, the target value and a
  boolean. The planner stores no text and no hash of text.

## 6. The holdout that would give `tokens_avoided` a counterfactual

Without it the figure is **unknown**, not small. `budget` keeps a count and a sum per arm and class, but its arms follow
the mode (`on` hinted, `shadow` not), so the two groups need not run at the same time, and a count and a sum give a
mean with no variance and so no interval (`2026-12-21-list-expand-set-freq-adapt.md` section 5). This design fixes
both, and `presence_adapt.py` implements the parts that need no traffic.

1. **Unit and draw.** The unit is the conversation: a key the call site supplies (the same hash `learning_store`
   builds, or any stable opaque string), hashed with a per-install salt. `arm_for(key, salt)` is `treat` when
   `sha256(salt|key)` mod 10,000 is under `treat_permille * 10`, else `control` (default 500: balanced, so the smallest
   sample). It is a pure function of the key, so a conversation keeps its arm for life, and nothing stores the key.
2. **Same eligibility on both arms.** The draw happens after every other stand-down in the plan (route, allow list,
   passthrough, class, caller's own value, cap). A `control` request is exactly one that would have been treated.
3. **What is counted.** Per task class and group (`treat`, `control`, and `shadow_treat` for an assigned-treat call that was
   not written, which makes an A/A check possible): `n`, the sum and the sum of squares of the provider-reported
   `output_tokens`. The sink keys by class, not by served model, so a process serving several allow-listed models
   would pool them; the call site must use one sink per model then (section 11). Counts only; no text, no key, no hash of text. The sum of squares is what gives a variance.
4. **The decision, fixed in advance and read once at the planned size.** `compare` returns a `tokens_avoided` only when
   all of these hold, else `None`: both arms hold at least `min_n` calls; the two-sided 95% Welch interval for
   `mean(treat) - mean(control)` lies entirely below zero; and a quality guardrail passed (below). The figure is the
   interval's conservative edge times the treated calls, never the point estimate. An interval entirely above zero is a
   net loss and goes to `tokens_spent`. Anything else is unknown. `design_effect` widens the interval for calls that
   share a conversation (n is conversations, not calls).
5. **The guardrail is the quality side the token count cannot see.** The trigger is "this class drifts", so the arm that
   changes behaviour must not make the outcome worse. The outcome is the re-ask rate per conversation (`learning_store`
   `sim_next` above a threshold the design says is still unvalidated, or an operator's own judge). The guardrail passes
   when the one-sided 95% upper bound of `rate(treat) - rate(control)` is under a margin (default 2 points). A proxy
   that is not drift stays a guardrail and never a trigger (section 4).
6. **Both signs.** Because section 5's reading says the spec's sign may be inverted, the owner may add a third arm
   (a lowered value, never below the caller's own). The library does not build it; the decision is theirs.

**Sample sizes** (arithmetic from the formulas, not measurements; the coefficient of variation `c` and the baseline
re-ask rate are unmeasured). Cost, two-sided 5%, power 80%, `n = 15.698 c^2 / r^2` per arm for a relative change `r`:

| | r = 5% | r = 10% |
|---|---|---|
| c = 1 | 6,280 | 1,570 |
| c = 2 | 25,117 | 6,280 |

Guardrail, one-sided 5%, power 80%, a 10% baseline re-ask rate and a 2-point margin: 3,024 per arm. Each (served model,
class) cell needs its own sample, so one OpenAI model with three classes needs at least 3 x 2 x 6,280 = 37,680 eligible
calls at c = 1 and r = 5%. **Eligible traffic today is 0** (section 7).

## 7. Ceiling

- **Measured traffic: 0.** The 137,749 calls are Claude Code on Anthropic Messages, where the field does not exist.
  Whether any of the 43,148 excluded Codex rows used `/v1/chat/completions` is unverified, and `fingerprints_codex.py`
  says no OpenAI-route corpus exists in this repository. A coding harness would also fall mostly in `code_fix` and
  `code_gen`, which the planner leaves alone.
- **Bound:** tokens avoided <= output tokens on allow-listed compat traffic x its share in the flagged classes x r,
  where r is the relative change in mean output. The first two terms have no measurement, the third has no sign
  (section 5) and no source, so I give no number and no scale example: any figure would be arithmetic on an invented
  input.
- **What would change this:** an operator running an OpenAI or Mistral compat route, a per-model probe of the allow list,
  an owner decision on the sign, and a labelled drift outcome. All four are absent.

## 8. What ships, and the call site for the handler owner

**`cli/assets/gateway/app/presence_adapt.py`** (standard library plus `layer_kit` and `task_class`; never raises; no
network, no disk). `plan_presence` stands down in this order, each with a counted reason: off; no messages; passthrough
(`tier is None`); `(family, served model)` not on the allow list (**empty by default**, so the layer plans and counts
and writes nothing); the caller sent the field (any value, `null` included); critical class (`code_fix`, `code_gen`);
`default` class; class not flagged by the operator's table; already at the cap; then the holdout draw. The target is
`min(provider_default + 0.15, 1.0)` rounded to two places, the provider default read from the allow-list entry and never
assumed. `raise_callers_value` (default off) lets a caller's value in `[0, 1.0)` rise, because the spec says
"increased" and `freq_adapt` rule 2 would allow it; I default to `temp_adapt`'s and `inject_effort`'s stance, that a
caller's own value is never touched. `apply_presence` is a pure copy with one key. `pre_forward` writes only in `on` and
only when its caller passes `allow_write=True`; nothing does.

Kill switches: `CHEAPER_LAYER_PRESENCE_ADAPT` (`off`, `shadow`, `on`; a typo is off), `CHEAPER_LAYERS_DISABLE=1`, and the
header `x-cheaper-layers-off` naming `presence_adapt` or `all`. The module applies the same switch rules itself because
the name is not in `layer_kit.LAYERS` (section 9).

**The class table is an input.** `rates` maps a class to `(rate, n)`; a class is flagged when `n >= 200` and
`rate >= 0.25`. Both numbers are placeholders with no data behind them (section 4), named constants the owner may
change. With no table, no class is flagged.

**`arm_for`, `CountSink`, `compare`, `harm_upper`.** The draw of section 6; a sink that bumps counters
(`presence_adapt.<action>`, and per arm and class `out_n`, `out_sum`, `out_sumsq`) so a `layers.Counters` object carries
the holdout; the decision rule of section 6; and the guardrail's upper bound.

**The call site** is `app.py` handler ground (board hard rule 1), so it is a patch plus this note and not an edit:
`docs/infra-savings/2026-12-21-setnorm-set-presence-adapt.patch`, checked with `git apply --check` on `origin/dev`.
It imports the module, builds one `CountSink(more_layers.COUNTERS)`, calls `pre_forward` in `chat_completions` after
`body["model"] = decision.model` and the Grok block and before `new_raw = json.dumps(body)`, and calls `post_usage` from
`_record`. With the allow list empty and the mode off (the default) it changes no request and no counter. The holdout
unit key is the `x-session-id` header (empty means no draw, so no write); no salt is passed, the owner sets one; `rates`
and `allowed` are the module's empty defaults, so until a class table and an allow-list entry exist the shadow census can
only count stand-down reasons (`presence_adapt.skip:not_allowed` and the like, under `counters.more` in `/api/v1/layers`).

**Cover note for the decide-path owner.** Apply it only after (1) the owner decides the sign question and (2) an
allow-list entry exists for a served model that a live probe showed accepts a non-default value. Condition (3), that the
Qwen, Gemini and Meta wiring tests still pass, is checked in section 10 on scratch copies with the layer off and in
`shadow`. It does not touch `decide`, `router.py` or any
fingerprint file, and it adds no response header: the freq doc's rule 3 asks for one when a field the caller never sent
is written, and this layer never writes today.

## 9. Registration, deliberately not done

The survey's step (d) is a `layer_kit.LAYERS` name and a `Feature` row with `wired=False` in a tiny last commit. I did
not do it. A name adds an admin on/off control for a layer that cannot apply, and it breaks three pinned assertions
(`test_layer_kit.py:30-31`, `test_features.py:53`, `test_layers_endpoint.py:61`) that other lanes race to change. The
module works without the registry (section 8), so the registration is one small PR for when the owner decides the layer
should exist. This is recorded as a process deviation on the board.

## 10. Validation

**Where it ran.** On the remote host `fmp-2022-1` through `heavy-run --remote-only` (Python 3.11.0, pytest 9.0.2), not on
this Mac: the local queue held about 20 runs ahead of mine and moved by one in ten minutes, so I stopped the queued local
job unrun. Records: `20261221T022457-42419` (tests, mutation check, patch check) and `20261221T022623-48722` (the patch
check again with its second probe). "Remote hosts have no pytest" is true of `/usr/bin/python3` (3.9.6) and not of
`/Library/Frameworks/Python.framework/Versions/3.11/bin/python3`, which is what these runs used.

| Check | Result (observed) |
|---|---|
| Tests | `test_presence_adapt.py` (46 test functions, 116 cases) with `test_layer_kit.py` and `test_task_class.py`, the two unchanged files that share `layer_kit` and `task_class`: **201 passed in 0.70 s**, exit 0. No test enumerates `app/*.py`, so no other file is in the blast radius. |
| Mutation check | 32 mutants, one at a time on a scratch copy: step, cap, at-cap boundary, allow list, passthrough, caller value both ways, critical and default class, rate and n boundaries, default range, salt, control writes, the no-key draw, write flag, shadow writes, three kill switches, eligible arm, group naming, sum of squares, conservative edge, guardrail gate, loss as saving, minimum n, design effect, guardrail bound and floor, the copy, the planner fault. **32 of 32 turned the test named for them red; 0 survivors;** the unmutated control passed 116 of 116. The first draft of the planner-fault mutant survived (the handler wraps the planner too), so that test now also calls the planner directly. `post_usage` and `CountSink` both reject a bool or negative token count, so mutating one is masked by the other; no kill is claimed there. |
| p95 added latency | `pre_forward` in `shadow` on an 801-message conversation (about 1.3 million characters), 100 calls, timed with `layer_kit.timed`: **p95 0.019 ms, max 0.042 ms** against the 200 ms budget. Measured on the remote host, not this Mac. |
| Patch check | On scratch copies only. The patched `app.py` with the Qwen, Gemini and Meta wiring tests (77, unchanged) and two probes: **79 passed with the layer off and in `shadow`**; the original `app.py`: 77 passed both ways. Probe 1: a Qwen request carrying `temperature` reaches the upstream with only `model` changed; off adds no `presence_adapt.*` counter and `shadow` adds `skip:not_allowed` once. Probe 2 (allow list and class table faked by monkeypatch): an eligible call adds `observe` 1, `out_n` 1 and `out_sum` 2 (the fixture's completion tokens) and no `presence_penalty` reaches the upstream, which shows `_record(u)` carries `output_tokens` on this route. No wiring test exists for the OpenAI or Mistral families (`ls tests` shows three wiring files: Gemini, Meta, Qwen). |
| Re-run on the merged tree `899e8c9` | Same chain on the remote host: **209 passed** (the siblings' tests grew with the merge), mutation 32 of 32 killed with the unmutated control 116 of 116, p95 0.054 ms (max 0.122 ms), patch regenerated from the merged `app.py` **byte-identical** to the committed one, patch probes 79 passed with the layer off and in `shadow` (original 77). Record `20261221T030056-28353`. |
| `git apply --check` | Clean on this branch at base `b180b97` and again after merging `origin/dev` `966039d` and `a91098b` (the second also by regenerating it from the merged `app.py`). No file under `cli/`, `scripts/`, `.claude/` or `.github/` changed on `origin/dev` between the two (`git diff --name-status` listed none), so the test results above stand for the merged base. Re-run if `app.py` moves. |

## 11. Not verified

- Every provider row except Anthropic's was read by a fetch subagent; pages were partly truncated (OpenAI 39,929 of
  228,354 characters verbatim, Mistral 100,000 of 113,242, Qwen about 78,000 of 138,590). I did not open them.
- OpenAI's behaviour for a non-default `presence_penalty` on its reasoning models, Mistral's range and default, the
  Gemini compat endpoint, and every Kimi model outside the overview table.
- That a lowered or raised penalty changes output length, topic drift or re-ask rate in any direction. No live call.
- Whether any real traffic uses `/v1/chat/completions` at all. The ledger holds no bodies.
- That pooling by class is acceptable: the holdout's cell is (served model, class), and the shipped sink and patch do not
  split by model.
- The patch on a real OpenAI or Mistral route: no wiring test exists for either, and probe 2 faked the allow list and
  class table on the Qwen route. A streaming response through `post_usage` was not probed. The tests ran on the remote
  host, not this Mac.
- CI for this PR, read back at head `899e8c9` (merged with `origin/dev`, which carries `3e99040`, the watchdog fix for the
  literal-interpreter test I saw red at `1332ec4`). Windows (50785806546): success. Linux (50785806079): the CLI step now
  passes and the gateway pytest step ran: **17 failed, 4457 passed, 2 xfailed in 20.03 s**. All 17 failing ids are in
  `test_max_tokens_adapt.py`, none outside it: `test_the_cap_is_fixed_when_the_request_is_planned_and_the_turn_is_learned_afterwards`
  (`assert (120 == 120 and 30 == 31)`) and 16 cases of
  `test_layer_mode_agrees_with_layer_kit_for_every_switch_combination[budget-<env>-<value>]`, env in `None`, empty, `0`, `no`
  and value in `shadow`, `on`, ` ON `, `Shadow` (`assert 'shadow' == 'off'` or `assert 'on' == 'off'`). Control: that file run
  on scratch copies of the merged tree with and without my two files gives the identical 17 ids by name. My file is
  collected: `pytest tests --collect-only` on the merged tree finds 4,476 tests, CI's total (4457 + 17 + 2), and 116 of
  them are `test_presence_adapt.py` (4,360 without it). It has no xfail mark, so its 116 cases are among the 4,457 passed
  (derived from those totals, not read per test: the `-q` log names no passing file). CI's gateway step ran a different
  Python (3.11.18) from the remote host's (3.11.0).

## 12. Recommendation

Close the lane at this doc and the inert planner. Do not register a layer name, wire the patch, or write any
`presence_penalty` value. Reopen only when all four conditions of section 7 hold. The owner decisions still open: who owns
a shared sampling writer (my answer: nobody yet; one planner per field), the sign of the lever (section 5), and whether
a third, lowered arm joins the holdout (section 6).

Process deviation: `dev-implementer` is partly N/A (a planner, not a layer), `reviewer`, `uat-releaser` and `auditor`
are N/A as separate phases (one lane, docs and an inert module), and the survey's step (d) registration is skipped
(section 9). The two plan sub-agents were not run; the survey and the freq and temp docs carried the requirements.
