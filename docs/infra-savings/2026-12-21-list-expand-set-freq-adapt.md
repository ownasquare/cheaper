# freq_adapt: boundary doc and ceiling (no code)

Written 2026-12-20 (Pacific) on `origin/dev` `3edc980`. Spec: `2026-12-21-list-expand-set-spec.md` section 3. Survey:
`2026-12-21-list-expand-set-survey.md` sections 2 to 4. **observed** = I read or ran it this session. **by proxy** = a
fetch subagent read the page and reported back; I did not re-open it. **inferred** = not checked.

## Result

No `freq_adapt.py`, test, patch or `Feature` row is built. The deliverable is this doc, a board row and a docs-only PR.
Five findings, each enough alone to stop a build:

1. **The field does not exist on the family that carries all measured traffic.** The Anthropic Messages request has no
   `frequency_penalty` (section 1). The measured ledger is 100% Claude Code on that API, so the ceiling there is 0.
2. **On the seven OpenAI-compatible families only two are plausible targets** (OpenAI, Mistral), and the OpenAI one is
   unverified per served model. Two families answer a non-default value with an error (xAI, Moonshot), one ignores
   it (DeepSeek), two are unverified (Qwen, Google). A wrong write breaks the caller's request.
3. **No repetition signal exists gateway-side.** `on_complete(usage)` carries five counts, no text and no stop reason.
   A per-class "repetition rate" would be invented, and the survey says not to.
4. **The writer is not this lane's.** At least six layers (`freq_adapt`, `presence_adapt`, `temp_adapt`, `topp_adapt`,
   `presence_anneal`, `complexity_temp`) need one sampling-field writer. `presence_adapt`'s spec was first and none
   has code, so there is no table to extend (section 3).
5. **Nothing shows output tokens fall**, and the `budget` holdout pattern cannot show it (section 5).

## 1. Provider facts

| Route (`OPENAI_COMPAT_FAMILY`) | `frequency_penalty` | How read | For a writer |
|---|---|---|---|
| anthropic, `/v1/messages` | **not a request field** | observed: `POST /v1/messages` schema from the docs server, 4,819 lines; `penalt` matched 0 (controls: `max_tokens` 8, `stop_sequences` 3). `temperature`, `top_p`, `top_k` also match 0 (the docs say API version 2026-10-21 removed them) | never |
| openai | number or null, -2.0 to 2.0, default 0. The page also says support "can differ" for newer reasoning models and points to the reasoning guide | by proxy: first 39.9k of 74.1k characters of the Chat Completions create reference verbatim; the reasoning guide (77k) verbatim in full, it names no penalty restriction but does name an HTTP 400 for `temperature` plus `top_p` on gpt-5.4. The Responses create reference has no such field in its top-level list (neighbours read, page partly read) | unverified per served model |
| xai | not supported by current Grok models; **Chat Completions returns HTTP 400**, Responses accepts and ignores | by proxy, verbatim sentence (the guide moved to docs.grok.com by 301) | never |
| mistral | -2 to 2, default 0 | by proxy, sampling page verbatim; the chat reference came back as navigation plus a summary | candidate |
| deepseek | both penalties marked deprecated, "no longer supported", no effect; thinking mode (the default) also ignores them, no error | by proxy, both pages | no-op |
| moonshot | not in the chat reference. The model overview fixes it at 0 for K3, kimi-k2.7-code and kimi-k2.6, **any other value errors**; kimi-k2.5 is not covered | by proxy, overview in full, chat reference 39.9k of 69.9k verbatim | never |
| qwen | listed with a description only, no range, default or model note. `presence_penalty` has [-2, 2] and defaults of 0.0, 0.5 or 1.5 by model | by proxy, 39.9k of 138k characters verbatim | unverified |
| google | the Gemini API compat page (read in full) does not mention either field. Google Cloud pages reportedly reject it on newer Gemini models | compat page by proxy; the Cloud claim is a search snippet only | unverified |

Anthropic's own OpenAI-compat layer lists `frequency_penalty` as "Ignored" (observed, page read in full). The gateway
does not use it. Two of eight routes are candidates and one process serves one compat family (`app.py:227`).

## 2. Gateway facts (observed at `3edc980`)

- **No sampling field is read or written.** `git grep -i 'frequency_penalty|presence_penalty|top_p|top_k|temperature'`
  over `cli/assets/gateway/app/*.py` matched 0 files; the control `LAYERS` matched 4 lines in `layer_kit.py`.
- **`apply_more` acts for `anthropic` only** (`more_layers.py:108`) and is called only from `messages()`
  (`app.py:1084`). `chat_completions()` (`app.py:1496`) never calls it, so even `budget` does not run there.
- **The served model replaces the requested one** after `decide` (`app.py:1595`), so a writer must test the served
  model. `fingerprints_grok.inject_effort` (`:237`) is the precedent: shallow copy, caller's value never overwritten (`:262`).
- **`on_complete` carries counts.** `_USAGE_KEYS` (`more_layers.py:60`) is five integers. `budget.post_usage` takes an
  optional `stop_reason` (`output_budget.py:236`) that `apply_more` does not pass.
- **Classes:** `task_class.CLASSES` has five. `code_fix` and `code_gen` are critical and stay out, leaving summarize,
  explain, review. My grep for `repetit` under `cli/assets/gateway` matched nothing (control `output_budget`: 7 files).

## 3. Boundary

| Sibling | Field | State on `origin/dev` and in sibling worktrees |
|---|---|---|
| `presence_adapt` (set-normalization spec 3) | `presence_penalty` | spec only. Its survey: "the sampling-field writer is shared with `temp_adapt`; say who writes it" |
| `temp_adapt` (fragment spec 3) | `temperature` | spec only; `fragment-temp-adapt` worktree clean, no commits past `dev` when read |
| `topp_adapt` (multi-line spec) | `top_p` | spec only; its survey says it ends at a feasibility doc until the owner settles who owns sampling parameters |
| `presence_anneal`, `complexity_temp` (dict-update spec 3 and 5) | `presence_penalty`, `temperature` | spec and survey only (`2b8d508`). Its survey counts "at least nine layers, one field writer" and says whoever lands a writer first owns it |
| `max_tokens_adapt`, `stop_opt`, `budget` | other fields | different fields, same slot after `budget` |

On disk, 99 of the 116 worktrees `git worktree list` shows carry `layer_kit.py` (the control; the other 17 are sparse or
lack it, so they are unchecked). None of the 99 holds `presence_adapt.py`, `temp_adapt.py`, `topp_adapt.py` or
`freq_adapt.py`, or a doc named for them besides this one. `git log --all` finds no commit touching those module
paths, and no branch is named for `presence_adapt` (`wt/fragment-temp-adapt` and `wt/topp-adapt` exist). The earlier
landed spec (`presence_adapt`) owns the mechanism by the list-expand survey, and the dict-update survey gives it to the
first writer to land; neither exists. I would be that first writer with an empty allow list, which is code that changes
nothing, so I add no table and no module. This doc gives its owner the support matrix and
the rules below. The matrix also settles part of the siblings' premise: `temperature`, `top_p` and `top_k` do not exist on
the Anthropic route either, so `temp_adapt` and `topp_adapt` share finding 1.

## 4. Rules for the shared writer (for whoever builds it)

1. **Default deny.** Write only for (family, served model) pairs on an allow list, empty until a live probe per served
   model. xAI and Moonshot error instead of ignoring, and a 400 costs the caller its request.
2. **The spec's two guards collide.** "Never above 1.0" and "never lower a client's value" disagree for a client's 1.5,
   which OpenAI and Mistral accept: a clamp to 1.0 lowers it. Rule: untouched when the caller sent a value below 0 or at
   or above 1.0; otherwise `min(v + 0.2, 1.0)` rounded to two places (0.9 + 0.2 is 1.1 in floating point).
3. **Absent means the provider default (0 on both candidates),** so the write adds a field the caller never sent. Record
   it as a layer event and a response header, never silently.
4. **One pass, one shallow copy, never a passthrough** (`decision.tier is None`). Classes: summarize, explain, review,
   chosen by `task_class.classify`; no second classifier.
5. **Shadow first.** Kill switches `CHEAPER_LAYER_FREQ_ADAPT`, `CHEAPER_LAYERS_DISABLE=1`, `x-cheaper-layers-off`.
   The `app.py` call site is board hard rule 1 ground: a `git apply` patch and a cover note, written when 1 to 4 hold.

## 5. Holdout: what it must be, and why the existing one is not enough

`budget` keeps `out_n` and `out_sum` per arm and class (`more_layers.py:84-85`). Two limits: its arms follow `mode`
(`output_budget.py:212`), not a per-request random draw, so `on` and `shadow` need not run at the same time; and a count
and a sum give a mean with no variance, so no interval. A usable holdout needs a stable hash of the request id picking
the arm, a third counter `out_sumsq`, and cells of (family, served model, class). Counts only, no text.

Size: n per arm is about 15.7 c^2 / r^2 (two-sided 5%, power 80%) for a relative change r in the mean and coefficient of
variation c. The c is unmeasured. At r = 5%: c = 1 needs 6,280 per arm, c = 2 needs 25,120, per cell. The whole Claude
Code ledger is 137,749 calls over three months, none on a route where the field is live. The default moves only when
the interval for the relative change is entirely below zero. Quality is unmeasurable here (the retry-rate loop is
unbuilt), which the holdout cannot cover.

## 6. Ceiling

- **Measured traffic: 0.** The 137,749-call population is Claude Code on Anthropic Messages (relayed,
  `2026-12-21-step-one-traffic-measurement.md`). 43,148 folded Codex rows were excluded there (usage estimated). Whether
  any passed `/v1/chat/completions`, or Codex uses that wire or Responses, is unverified.
- **Bound:** tokens saved <= output tokens on openai or mistral compat traffic x share in the three classes x r.
  The first two terms have no measurement and r is unmeasured. For scale only: output was 9.82% of spend there, so
  r = 10% would be 0.98% of spend on a route with that mix. Hypothetical arithmetic, not an estimate.
- **No reason to expect r > 0.** OpenAI describes the field as lowering the chance of repeating a line verbatim, not as
  shortening an answer; forcing new tokens could lengthen one (inferred, unmeasured).

## 7. Survey section 4 checks

Provider docs: section 1. Per-class repetition rate: no source, no proxy invented, no labelled fixture exists.
Code classes: left out. Output-token fall by holdout: not shown, so no default moves. Raising a client value: rule 2.
`app.py` call site: none written, so no patch.

## 8. Not verified

The provider rows other than Anthropic's were read by fetch subagents; I did not re-open them, and several pages came back
only partly verbatim. Per-model acceptance on OpenAI, Qwen and Google. The Google Cloud claim. Which wire Codex uses, and
whether any measured call used a compat route. Real tokens, dollars and quality effect. Live traffic: none read.

## 9. Recommendation

Close the lane at this doc; add no `LAYERS` name or `Feature` row. Owner decision still open: who owns sampling
parameters. Reopen only when a writer exists, an operator runs an OpenAI or Mistral compat route, and a per-model probe
and the section 5 holdout are both possible. Process deviation: dev-implementer, reviewer, qa-runner, reviewer-qa,
uat-releaser and auditor are N/A (docs only; nothing to build, test or audit beyond this doc).
