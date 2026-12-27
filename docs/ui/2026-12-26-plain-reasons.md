# Plain reasons: the list of real reasons and the functions that read it

Date: 2026-12-26. Spec: `specs/009-ui-clutter-fixes` (FR-030 to FR-038, FR-082, FR-084), lane B,
tasks T010 and T011. Status: on `origin/dev`; the dashboard and printed report do not carry the copy yet
(lane A, T022 and T063).

## What changed, and why

A person who opened Logs read `classified opus (v3)`, `unambiguous risk term /\b.../`,
`no figure claimed: served not in catalog` and, in the terminal, nothing at all. The reasons the gateway
stores are written for developers: they hold search patterns, model names, tier names, up to 40 characters
of the user's own words, and they are cut after 300 characters (`metrics.py`, `reason[:300]`).

This work adds one place that turns them into plain sentences, at display time only. **Nothing the
gateway records, decides, prices or exports changes**: files, `--json`, CSV and `/api/v1/*` keep the raw text.

| File | What it is |
|---|---|
| `cli/src/plain_reasons.js` | The functions. No imports; the part between `PLAIN_BEGIN` and `PLAIN_END` is ES5 text, because the dashboard and the printed report carry a byte-for-byte copy (FR-038, lane A). |
| `cli/assets/gateway/tests/test_reason_corpus.py` | Makes the list of real reasons by calling the real writers; checks that every text a writer can produce has an entry. |
| `cli/test/fixtures/reason_corpus.json` | The list (116 entries today). Renew with `python3 -I cli/assets/gateway/tests/test_reason_corpus.py --write`, and read the diff. |
| `cli/test/plain_reasons.test.js` | Runs every entry through the functions. |

## The functions

| Function | Gives | Rule |
|---|---|---|
| `plainReason(row)` | `{short, details}` | FR-030 to FR-035. Reads `reason`, `why`, `classifier_tier`, `tier`, `decision`, `unpriced_reason`. `short` is one sentence of at most 90 characters. |
| `plainUnpriced(code)` | one sentence | FR-034: "No price: ..." (price missing) and "No comparison: ..." (price known, comparison open). |
| `plainStandDown(class)` | one of four texts | FR-036. |
| `plainRankSkip(code)` | one of five texts | FR-036. |
| `plainPeriod(labels, notes)` | `{mark, sentences}` | FR-084: the first label of the table is the mark; the others stand behind the same icon; an unknown label gives "See note" and the gateway's own note. |
| `plainStoreNotices(counts)` | list of sentences | FR-082: made from the counts, never from the old text. |
| `plainValue(text)` | the text, `kept`, or `not recorded` | FR-036: size and group values. |

## Why the outcome comes from `tier` and never from the text

A stored reason says what the router **looked for**. Only the row's `tier` says what it **chose**. The
outcome stands at the end of the reason, and storage cuts the reason after 300 characters: in the list,
17 entries are cut. A sentence "so a strong model was chosen" read off the text would, for those, name the
wrong size. So rows 12 to 14a print their second half only when the row's own `tier` is the size they
name (`opus`, `opus`, `haiku`, `sonnet`, `sonnet`), and otherwise end at the comma. `details`, the stored-class
sentences and Peek (a what-if view where nothing was chosen) always use the first half. A call whose model was
kept (`tier` `passthrough`, which the gateway stores for `None`) reads "Kept" whatever its cause, and the
cause stands in `details`.

Search patterns and the user's own words sit between two slashes after `term `, `cue `, `: ` or `; `. They are
emptied first, with the one expression of plan C4, so a pattern or a word that holds a text of the table
cannot match. Nothing else between slashes is touched (`risk/planning/repo-wide`, `simple/short`, `x/y`).

## Each sentence beside the branch that writes it

The reviewer's question for each: is it a report of what was looked for or done, in the past tense, and is it
true for every case of its branch? Rows follow the spec table in order.

| Row | Sentence | Written by | Why it is true in every case |
|---|---|---|---|
| 1 | Kept: Cheaper did not swap it for another company's model. | `router.decide` vendor guard; `decide_meta`, `decide_qwen`, `decide_gemini`, Kimi: "cross-vendor substitution refused", "family, not Google" | Every branch returns the caller's own model. |
| 2 | Not sent: the company is retiring this model. | `fingerprints_kimi.DeprecationError` (HTTP 410, `app.py`) | The gateway answers 410 and forwards nothing. |
| 3 | Not sent: your plan does not cover this request, or its limit is used up. | `decide_qwen`, "; refused: " (Coding Plan: harness, excluded model, quota) | The three refusal causes are exactly the plan's harness list, its excluded models and its quotas. |
| 4 | Kept: no model was known to be both cheaper and strong enough. | "no ... is both cheaper", "is not provably cheaper", "costs $... > requested" | Each returns the caller's model because nothing satisfied both conditions. |
| 5 | Your quota ran out, so another company's model answered, as your settings allow. | `meta_fallback_route`, "meta_fallback: quota exhausted on" | Written only when `meta_fallback` is on and the caller reported the quota. |
| 6 | Same model, sent to the company with the lowest listed price. | `app._provider_decision`, hf branch | The model is unchanged; only the serving company is pinned. |
| 7 | Google's Orchestrator was not available, so a Gemini model was used. | `decide_gemini`, "falling back to sequential" | Written only after a recorded handoff failure. |
| 8 | Kept: the model you asked for was used. | every "passthrough", "nothing to substitute", "kept as requested", "upgrades are disabled -- kept", and any call whose `tier` is `passthrough` | Each is the caller's own model. |
| 9 | Kept: you asked for Google's Orchestrator. | `decide_gemini`, "request names the Orchestrator" | The class is taken from the name only when it is the Orchestrator. |
| 9a | Your settings do not allow a model smaller than this one. | "raised to min_tier" | The minimum size in the settings raised it. |
| 9b | A smaller model was used, so the call costs no more than the one you asked for. | "dollar ceiling:" | Written only when a smaller model was found at or under the requested price. |
| 9c | A Cheaper feature that is on moved this call one size down. | "success_bias advice" | Written only when the advice was taken, one step. |
| 9d | Nothing hard was found, so the low-cost model from your settings answered. | `app._low_stakes_decision` | Written only when the classifier found no hard signal and the operator's model is listed and not dearer. |
| 10 | Your tool named the kind of task, and Cheaper chose a model for it. | `decide_gemini`, "caller-supplied task class" | The class came from the caller. |
| 11 | Signs of harder work were found, but Cheaper stayed at the size you asked for. | "capped to requested" | The cap fires only when the content size was above the requested one. |
| 12 | Words in the request point to hard or risky work[, so a strong model was chosen]. | "auto-escalate:", "risk vocabulary" | The first half says what was found. The second only when `tier` is `opus`. |
| 12a | Words about planning were found in the request[, so a strong model was chosen]. | Gemini "planning cue /" | As above. |
| 13 | Nothing hard was found in the request[, so a low-cost model was chosen]. | "no escalation signal matched", "simple/short request", "low-stakes request", "no risk/planning/repo-wide cue" | It says nothing was found, not that the task is simple. |
| 14 | Signs of a medium-size task were found[, so a mid-range model was chosen]. | "moderate task signals", "moderate signals (" | As row 12. |
| 14a | Words about the whole project were found[, so a mid-range model was chosen]. | Gemini "repo-wide cue /" | As row 12. |
| 15 | A quick check by a small model decided which size of model to use. | "cheap-model triage verdict" | The size came from the verdict. |
| 16 | Chosen by Cheaper's rules for Kimi models. | `fingerprints_kimi.select_model` | Says only whose rules chose. |

Only in `details`: "is cheapest of" gives "Prices of several companies were compared for this model."; "input tokens
exceed" gives "The request is longer than your plan with this company allows."; every text about effort,
`capped to used model`, `openrouter slug`, `served on` and `is never selected` gives nothing, because the
level is only named and the compared company is not dialled (`app.py` forwards to one upstream).

No sentence says what a task *is*, and none promises a policy ("never", "always").

## What is in the list, and what is typed

- **94 entries are calls**: `router.decide` (Claude and the vendor guard), `decide_meta`,
  `meta_fallback_route`, `decide_qwen`, `decide_gemini`, `retry_without_xhigh`, `decide_kimi` and the
  retirement error, each with made-up requests and settings.
- **22 are `from: source`**, named in the output of `test_reason_corpus.py`: twelve texts of `app.py`
  (`_namespace_passthrough`, `_provider_decision`, `_low_stakes_decision`; `app.py` cannot be imported
  without its server and has another owner), two of `fingerprints_gemini.py` that no plan or request can
  reach today, and eight cut reasons (below).
- **Cut reasons.** 17 entries are longer than 300 characters. Several are real calls (Qwen, Gemini). For the
  rows whose text sits at the end (3, 4, 5, 8, 9a, 9b, 9c, 11) one entry is **composed**: a real Qwen
  reason of 340 characters (already longer than the cut), then the text the writer adds after it, taken from
  the writer's own f-string, so the tail lies wholly beyond the cut. No real call that long ends in one of
  these tails. Each says so in `note`.
- The codes: the seven of `store.REASONS` (repeated in `derive.js`), the five of `metrics.py`, the 98 stand-down
  codes of `skip_reasons.json` with their class, the five ranking codes and the nine period labels.
- `classify.js` (Peek) cannot be read from Python. `plain_reasons.test.js` calls its `routeDecision` and
  `effectiveTier` and reads its source for every text that can feed a reason.

## What catches a new branch

`test_reason_corpus.py` reads each writer with `ast`, collects every string that can reach a reason
(`reason=`, assignments to `reason`, `why`, `note`, `base`, `reasons.append`, the passthrough helpers) and fails
when one is in no entry. A test plants a new branch in a copy of `router.py` and requires that it is reported.
`plain_reasons.test.js` then fails when an entry has no sentence of its own, when a sentence names another size
than the entry's `tier`, and when a planted fault of either kind is not seen.

## Affects

Nothing yet reads these functions: lane A copies the part between the markers into `dashboard.html` and
`report.html` (T022, T063), and lane B's `logs.js`, `monitor.js`, `attribution_*` and the start messages use
them in T012 to T014. Until then the change adds files only.

## Not verified

Whether the sentences read well to a person who does not know Cheaper (T061's reader decides). Real traffic.
Reasons of a gateway older or newer than this tree. Row 5's branch is not called by `app.py` today
(`meta_fallback_route` has no caller); the sentence is for the day it is.

## Where the dashboard shows them (lane A, T022 and T062)

The Logs tab shows the notices of FR-082 in its footer, from the counts the register sends and through the page's own copy of `plainStoreNotices`; the Why cell, the Monitor feed and Peek show `plainReason(...).short`, and the Logs dollar cells show `plainUnpriced`. See `docs/ui/2026-12-26-dashboard-plain-words-logs-reports.md` for the table of what changed.

## Outcome sentence when no reason matches (spec 009 T069, FR-092)

The first reading test found "Cheaper has no plain explanation for this call." on every row. When a reason matches none of the
22 rows of FR-032, `plainReason` now reads the row's `decision` and says what the call did, which is true for every case:

| `decision` | Short text |
|---|---|
| `kept` | Kept the model you asked for. |
| `downgrade`, `routed` (the event store's word for a downgrade) | Cheaper chose a smaller model. |
| `escalate` | Cheaper chose a larger model. |
| none, or any other value | No plain reason is available for this call. (the old general sentence, reworded) |

A reason that has a sentence of its own keeps it; the decision never overrides a cause. The list view of Monitor shows the
general sentence once and a dash on the other rows (the live feed rows carry no `decision`). The command line callers
(`logs.js`, `monitor.js`) must pass `decision` to get the outcome sentences; they are lane K's files. Text changed in
`cli/src/plain_reasons.js`, `dashboard.html` and `report.html` in one commit; `plain_reasons.test.js` compares the copies byte for byte.
