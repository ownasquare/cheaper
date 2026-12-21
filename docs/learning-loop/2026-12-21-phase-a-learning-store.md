# Learning loop, phase A: the record-only store (2026-12-21)

Branch `feat/learning-loop-phase-a`, cut from `origin/dev` at `83465a4`. Implements phase A of
`docs/learning-loop/2026-12-20-retry-rate-learning-loop-design.md` (PR #6): record only. **Nothing here
influences a routing decision, and nothing is wired into `app.py`.**

## What ships in this PR

| File | What |
|---|---|
| `cli/assets/gateway/app/learning_store.py` | The store: turn identity, MinHash sketch, SQLite table, `observe_request()` entry point, `report`/`purge` CLI. |
| `cli/assets/gateway/tests/test_learning_store.py` | 68 tests. |
| `cli/assets/gateway/tests/conftest.py` | One added line: `CHEAPER_LEARNING_DB` defaults into the per-run temp dir, so no test can reach a real `~/.cheaper/learning.db`. |
| `docs/learning-loop/2026-12-21-learning-seam.patch` | The call site, **for the decide-path owner** (below). |
| this document | |

## Why the call site is a patch and not an edit

Board hard rule 1: the decide-path owner owns `decide()` **and its callers**, and `messages()` and
`chat_completions()` are the callers. Recording needs a call in both. So `app.py` is untouched here and
the call site travels as `2026-12-21-learning-seam.patch` (14 added lines in `app.py` plus
`tests/test_learning_seam.py`, 7 tests), the same protocol the Kimi and infra-layer threads used.

```
git apply --3way docs/learning-loop/2026-12-21-learning-seam.patch
```

`--3way` is the recommended invocation: `dev`'s import block changes often. The patch is also generated
with one line of context (`git diff -U1`) so ordinary churn in that block does not break a plain
`git apply`.

The call sits after `layers.apply_request` and the chained `more_layers.apply_more`, and reads `body` (the
conversation), never `up_body`, so a layer's edit cannot change what counts as the human turn. It is one
call per handler plus one line in each `_record`, and it cannot raise.

## Review findings (decide-path review on PR #13, 2026-12-21) and what was done

| # | Finding | Response |
|---|---|---|
| 1 | The patch no longer applied (`dev` gained `import fingerprints_qwen`). | Regenerated against `origin/dev` `92b2eb9`. Plain `git apply --check` is clean on a pristine copy; it **also** applies after a simulated extra import added beside the existing ones (the exact failure that broke the previous patch). Generated with `-U1` so it breaks less often. It will still need re-making when `dev` changes the lines it touches. |
| 2 | "Reads `body`, not `up_body`" was not pinned: swapping in `up_body` kept all 6 seam tests green, because with the layers off they are the same object. | New seam test `test_the_store_reads_the_conversation_not_the_layer_edited_body`: trim layer on, a request carrying `tools`, asserts the forwarded body gained `context_management` and the recorder was handed a body without it. **The reviewer's own mutant is now caught by it.** |
| 3 | The conversation key was an unsalted hash of the first human message. | Mixed with a random per-install salt (16 bytes, kept in the same database file, kept across `purge`). **What this buys, stated plainly:** two installs or two copies of the file cannot be matched, and no precomputed table of first messages applies. **What it does not:** someone who holds this file also holds its salt and can still test a guessed first message against it, so the file stays protected like `metrics.db` (0600) and is not described as anonymous. A key kept in a separate file would not change that while both sit in `~/.cheaper`. |

Not tested, as the reviewer noted: a store that raises mid-request through the real handlers beyond the
patched-method case already covered.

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

* `tests/test_learning_store.py`: 68 passed (65, plus 3 for the salt: persistence and per-install
  uniqueness, the key differing between installs, the limit being stated in the docstring).
* Mutation checks on scratch copies: the original 9 breaks (a typo of the mode opens recording; the key is
  raw text; silence in a rate's denominator; another hop not updating its row; a world-readable file; a
  request-path failure propagating; a closed turn re-closed; `off` still opening the store; the session
  ignored) **and 4 more for the review**: the reviewer's `up_body` mutant, the salt ignored, and each
  handler's completion callback dropped. All caught by a named test. (One of the original 9 first
  survived because a later hop recomputes the same similarity; it corrupts `ts_next`, so that test was
  rewritten to pin `ts_next`.)
* Full gateway suite on a pristine copy of `origin/dev` `92b2eb9` + this PR's files + the patch applied:
  **1935 passed, 7 xfailed**. Seam tests cover: default off creates no database; recording through the real
  handlers with the served tier, model and status; the second turn closing the first; routing headers and
  body identical with recording on and off; a failing store not failing the request; the OpenAI front end
  recording under its own family; and the layer-on `body` vs `up_body` case.
* Not run: the Node suites and parity gates (no JS changed), CI on this branch since the review changes.

## Limits, stated

* **No real traffic has run through it.** Every check is synthetic or a mocked upstream. Whether re-asks
  actually show up as high `sim_next` is the question phase B exists to answer, and the design's gate says
  it may answer "no".
* **Two conversations that open with identical words collide** when the client sends no session id: they
  share a key (the per-install salt does not change that). The `x-session-id` header is mixed into the hash
  when present (tested), but how many clients send it is unmeasured. Phase B should count rows whose hop
  counts look merged.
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
