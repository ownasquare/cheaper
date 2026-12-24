# Layer 5, v1: the deterministic pattern counter (memory only, shadow only)

Module `cli/assets/gateway/app/pattern_cache.py`, tests `cli/assets/gateway/tests/test_pattern_cache.py`.
Spec section 5 of `docs/infra-savings/2026-12-20-net-new-layers-spec.md`. Privacy design and the case for the
shape built here: `docs/infra-savings/2026-12-20-pattern-cache-privacy-design.md` (PR #25).
Layer name `pattern`, switch `CHEAPER_LAYER_PATTERN` (`off`, `shadow`, `on`), default `off`. **Not wired:** no
caller exists yet, so switching it does nothing (`Feature(... wired=False)`).

## What the owner decided, and how I read it

The design doc asked for a verdict: no-go, Stage A (a measurement that stores salted hashes in a 0600 file), or
Stage A and B. The owner's reply, verbatim: "pick the best one or a hybrid approach based on deterministic
patterns". I read that as a delegation of the choice and as a request for rules, not a model. I built a **hybrid**
that is stricter than Stage A on privacy: **nothing is written anywhere**. The table lives in the gateway's memory and
is gone at a restart. If that reading is wrong, the owner can veto it here: close PR #25 or ask for the no-go.
Anything persistent, any template text and any `on` mode are NOT built and need a new sign-off, after the counters
below show the ceiling is not near zero.

## What it does

For each human turn it builds a skeleton with fixed rules: politeness and articles are **filler**; words that can
flip an intent (negations, quantifiers, directions, relational prepositions, `and`, `or`, the question mark) are
**guards**; a shipped list of verbs and generic nouns is **content**; every other word, path, id, number, quoted
string, URL, code span and error line becomes a placeholder. The skeleton minus its filler is the turn's **core**.
Two turns with the same core differ only in filler, so swapping one for the other cannot change an intent or drop a
private detail. Per core and per gateway process the layer counts how often it recurs (and across how many
conversations), how many tokens of each turn are removable filler, how many the shortest filler seen for that core
would save, and how each turn ended. It never changes a request.

## Why a counter and not a stored template cache

Under this rule the only text a stored template could change is filler, so "instantiate a stored template with the
current details" collapses into "delete the filler", which is layer 1's rule-based rewrite. What a cache could add is
a learned phrasing, and a learned phrasing cannot be proven to keep the intent. So v1 does not instantiate. It
measures the two numbers the cost ceiling needs and the ledger cannot give: the filler share of typed tokens and how
often a core recurs.

## What the code enforces (each is a test)

* **Allowlist.** `strip()` returns only shipped vocabulary words, the nine placeholders and `?`, for any input
  (600 seeded random texts, 11 planted canaries). Private details leave as lengths and are never kept.
* **Deterministic.** No model, no embedding, no learned weight. Table keys are blake2b over a per-process random salt,
  never builtin `hash()`. The same text gives the same skeleton in every process.
* **Counted once.** A turn is counted the first time its (conversation, index) pair is seen; the client re-sends the
  same turns every call, so only the last two turns of a request are examined and a bounded seen-map remembers them.
* **Bounded.** 2,000 cores, 20,000 remembered turns, 16 conversation hashes per core, 7-day TTL, input cut at 2,000
  characters before any regex runs, core cut at 64 tokens.
* **Nothing leaves memory.** The module imports no database, socket, HTTP, pickle or subprocess module, calls no
  `open`, and no identifier or string in it names sharing, uploading, syncing or exporting (an AST test). A run in an
  empty home directory creates no file, with the mode `on` too.
* **Fixed counter names.** A fault is counted by exception class from a fixed list, and its message is dropped.
* **Advisory only.** The model, tier and effort labels (fixed words, or `other`) are read by `report()` and by no
  other function, and the module imports nothing from the router, fingerprints, `app` or the store.
* **Request untouched.** `observe()` returns only a callback; the body and headers come back unchanged in `off`,
  `shadow` and `on`. `on` is counted as `on_clamped` and acts as `shadow`. `x-cheaper-literal` skips the layer.
* **No ledger rows.** Nothing is written to `layer_events`, so no would-be saving can be read as a saving.

## How to read it

`pattern_cache.summary()` returns the counters and four derived numbers: `filler_fraction_of_typed_tokens`,
`zero_filler_saving_tokens_per_turn`, `known_shorter_saving_tokens_per_turn` and `latency_ms_p95`.
`pattern_cache.report()` lists per-core counts with no key, hash or text. Tokens are characters divided by 3.5,
floored, an estimate and never a provider count.

The number that decides whether to go on is `zero_filler_saving_tokens_per_turn` times the share of calls that
carry a typed turn: the design doc's formula gives 1% of spend for about 7,600 tokens removed from the average
main-thread call and 0.1% for about 760. Multiply it by the turns a main-thread call has behind it, not by one turn.

## Limits, stated plainly

* **This change measures nothing yet.** It is a library with no caller. Numbers need the separate wiring change
  and real traffic through the gateway. `metrics.db` holds 94 rows, 60 of them from a test client, so there is
  no real gateway traffic on this machine to read.
* **A restart clears the table.** The gateway is long-lived, but the usable threshold (5 conversations that moved
  on) may never be reached in one run, and cross-restart recurrence is invisible. That is the price of writing
  nothing. A file is the next step and needs the owner's sign-off.
* **Sub-agent calls cannot be told from main-thread calls** here (no `app.py` code names them). Their first turn is
  written by a model, not typed, and is counted like a human turn. Counts are therefore an upper bound on typed turns.
* **The guard set is broad on purpose.** `in`, `on`, `of`, `for`, `with`, `and` and the other relational words are
  guards, so two turns share a core only when their wording is the same up to filler. That makes hits rarer and
  every hit safe. The design doc's worked example ("could you please take a look at ... and fix the ...") does not
  match a terse variant under these rules, because `and` and the word order differ; the known-answer test pins that.
* **Harness-written text is skipped, not read.** Blocks that start with `<system-reminder>`, a command wrapper or
  hook output are not human turns. A harness marker not on the list would be counted as typed text.
* **Overlap.** `rewrite` (layer 1), `template_select` and `cluster_reuse` measure nearby things. This module holds
  the only recurrence table; they may read its `summary()` and must not build a second one.

## Wiring (a separate change, not in this PR)

One stage in `more_layers.apply_more` after the body stages: `on_done = pattern_cache.observe(body, session=...,
family=..., model=..., req_headers=req_headers, env=env)`, chained into the returned `on_complete`. It does not
rebind `body`. `GET /api/v1/layers` can then expose `pattern_cache.summary()`. Both touch the decide-path owner's
files (board rule 1), so they go as a patch with a cover note.
<!--END-->
