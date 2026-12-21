# Learning loop, phase A: the record-only store (2026-12-21)

Branch `feat/learning-loop-phase-a`, cut from `origin/dev` at `83465a4`. Implements phase A of
`docs/learning-loop/2026-12-20-retry-rate-learning-loop-design.md` (PR #6): record only. **Nothing here
influences a routing decision, and nothing is wired into `app.py`.**

## What ships in this PR

| File | What |
|---|---|
| `cli/assets/gateway/app/learning_store.py` | The store: turn identity, MinHash sketch, SQLite table, `observe_request()` entry point, `report`/`purge` CLI. |
| `cli/assets/gateway/tests/test_learning_store.py` | 65 tests. |
| `cli/assets/gateway/tests/conftest.py` | One added line: `CHEAPER_LEARNING_DB` defaults into the per-run temp dir, so no test can reach a real `~/.cheaper/learning.db`. |
| `docs/learning-loop/2026-12-21-learning-seam.patch` | The call site, **for the decide-path owner** (below). |
| this document | |

## Why the call site is a patch and not an edit

Board hard rule 1: the decide-path owner owns `decide()` **and its callers**, and `messages()` and
`chat_completions()` are the callers. Recording needs a call in both. So `app.py` is untouched here and
the call site travels as `2026-12-21-learning-seam.patch` (13 added lines in `app.py` plus
`tests/test_learning_seam.py`, 6 tests), the same protocol the Kimi and infra-layer threads used.

```
git apply --check docs/learning-loop/2026-12-21-learning-seam.patch   # then drop --check
```

Proven on a copy of `origin/dev` plus this PR's files: `git apply --check` clean, then the full gateway
suite.

**Regenerated 2026-12-21 against `origin/dev` `58eb1f5`.** The first version stopped applying once `dev`
gained `import more_layers` and a chained `more_layers.apply_more(...)` after the first seam. The call
now sits after that chain (still reading `body`, never `up_body`) and `_learn_done(u)` follows
`_more_done(u)` in `_record`. Re-proven the same way on a pristine copy of that tip: `git apply --check`
clean, then the full gateway suite with this PR's files and the patch: **1905 passed, 7 xfailed**. `dev`
moves quickly; if it stops applying again, re-run the three edits it describes rather than forcing it. The seam sits after `layers.apply_request` and reads `body` (the conversation), not `up_body`, so a
layer's edit can never change what counts as the human turn. It is one added line in `_record` per handler
and cannot raise.

## What is recorded, and what is not

One row per **human turn** (all hops of a tool loop are one turn), keyed `(conversation hash, turn index,
family)`: served model and tier (`passthrough` when declined), the caller's effort, a coarse task class (the
existing `task_class` module), hop count, tool-error count, final HTTP status, a 16-slot MinHash sketch of the
turn, and `sim_next`: the sketch similarity to the NEXT turn of the same conversation, filled in when that
turn arrives.

* **A similarity, not a label.** `reasked` / `moved_on` is a threshold on `sim_next` and no threshold is
  validated (the design's gate, section 8, is how it will be). Phase B can re-threshold the same rows.
  `report()` shows one at 0.8 for display only and says so.
* **Silence is censored.** No successor means `sim_next IS NULL`; it is excluded from every rate and never
  counted as a success.
* **No text.** No prompt, no assistant text, no header, no key, no raw session id. A test greps the raw
  database, WAL and shm files for distinctive strings from the system prompt, both user turns, the assistant
  reply, the session id and the request id, after proving rows exist.
* **Derived from user content, so protected like `metrics.db`:** file `0600`, directory `0700`, never
  exported, 30-day retention (opportunistic every 6 hours, plus `purge`). The sketch and conversation hash
  are not described as anonymous.
* **Off by default; off means no file.** `ROUTER_LEARNING` must be exactly `record` (case and whitespace
  ignored). `recrod`, `1`, `true`, `on` and `yes` are all `off`. In `off` nothing is opened, created or
  written, not even the directory.
* **Never breaks a request.** Every request-path function catches `Exception` and degrades to a no-op.
  Tested with an unusable path, malformed bodies, and write functions made to raise.

## Validation

* `tests/test_learning_store.py`: 65 passed.
* Mutation check on a scratch copy, 9 deliberate breaks, **all caught by a named test**: a typo of the mode
  opens recording; the conversation key is raw text; silence counted in a rate's denominator; another hop
  does not update its row; the file is world-readable; a request-path failure propagates; a closed turn is
  re-closed; `off` still opens the store; the session ignored in the hash. One mutant (re-closing a turn)
  first **survived** because a later hop recomputes the same similarity; it corrupts `ts_next` instead, so
  the test was rewritten to pin `ts_next` and then caught it.
* Full gateway suite, this tree (unwired): **1697 passed, 7 xfailed**.
* Full gateway suite, `origin/dev` + this PR + the patch applied: **1703 passed, 7 xfailed** (the same plus
  the 6 seam tests). Seam tests cover: default off creates no database; recording through the real
  `/v1/messages` handler with the served tier, model and 200 status; the second turn closing the first;
  routing headers and body identical with recording on and off; a failing store not failing the request; the
  OpenAI front end recording under its own family.
* Not run: the Node suites and parity gates (no JS changed), CI on this branch.

## Limits, stated

* **No real traffic has run through it.** Every check is synthetic or a mocked upstream. Whether re-asks
  actually show up as high `sim_next` is the question phase B exists to answer, and the design's gate says
  it may answer "no".
* **Two conversations that open with identical words collide** when the client sends no session id: they
  share a key. The `x-session-id` header is mixed into the hash when present (tested), but how many clients
  send it is unmeasured. Phase B should count rows whose hop counts look merged.
* **The sketch has 16 slots**, so similarity moves in steps of 1/16. That is coarse by design (small, cheap
  on the request path) and is a reason to treat the threshold as unvalidated.
* **OpenAI-shaped bodies** are handled (text parts, `role: tool`) but tested only against hand-built bodies
  and the mock upstream, not a real client.
* **Streaming is unverified here.** Status comes from the same `on_complete` callback the routing ledger
  uses (`want_usage=True`, passed for streams too in the handlers). No streaming request was exercised, so
  what a stream that dies mid-way records is not known.
* **Approval:** "start phase A" was taken as the owner's go-ahead for the hash-only, default-off write
  (design section 12, decision 2). The holdout (decision 3) and `attention_cost` (decision 1) are phase C and
  D questions and are untouched.

## Not in phase A

The validation gate and its 100 hand labels (phase B), the randomized downward holdout (phase C), any
influence on routing (phase D). The `arm` column exists and is always `NULL`: reserved for phase C so the
table does not need a migration.
