# Pattern cache (layer 5): privacy design, ceiling and sign-off request

Written 2026-12-20 for the owner. Spec: `docs/infra-savings/2026-12-20-net-new-layers-spec.md` section 5.
Survey: `docs/infra-savings/2026-12-20-net-new-layers-survey.md` sections 3 and 4.
**No code, no storage, no `LAYERS` entry and no `features.py` row exist for this layer.** This document comes
first, and nothing is built until the owner signs off.

Labels. **Observed**: read or run in this thread, source named. **Inferred**: reasoned, not checked.
**Unverified**: not checked, or not checkable from here.

## 1. Answer first

1. **The ledger cannot measure how often a structural match exists.** Observed: it holds no text and no
   text-derived structure (section 2). The number the task asked for does not exist on this machine.
2. **The match rate is not the binding term anyway.** A hit saves tokens only when the stored skeleton is
   *shorter* than the current prompt's own skeleton, and the only text it can shorten is human-typed filler.
   Human-typed text is a thin slice of a 339,495-token average prompt (observed, section 3). Even if every turn
   matched, saving 1% of spend needs about 7,600 tokens removed from the average main-thread call, and 0.1% needs
   about 760. I think typed filler is far below that, but that part is inferred: nothing in the ledger separates
   typed text from tool output.
3. **Recommendation: no-go on storing templates.** Close the layer as "ceiling near zero on the evidence
   available", as the survey's rule 8 asks.
4. **If the owner wants the real number, the smallest honest step is Stage A** (section 6): a shadow-only
   measurement that stores salted hashes, sketches and counts, never text, and cannot instantiate anything.
   Stage B (stored template text) is a separate later sign-off, and only if Stage A shows a non-trivial rate.

**Decision requested** (section 9): no-go, or Stage A as the measurement instrument, or Stage A and B.

## 2. What the ledger can and cannot say about structural match

| Source | What it holds | Evidence (observed) |
|---|---|---|
| `~/.cheaper/events/` (transcript ingest, the "real ledger") | tokens, ids, model, tier, status; one text-derived field, `ctier`, a coarse tier enum | `cli/src/peek/emit.js` lines 42 to 43 (`FORBIDDEN_KEYS`: text, prompt, path, file, cwd, dir, snippet), line 124 (`ctier: contentTier(r.text).tier`), `assertPrivacySafe` line 150 |
| `~/.cheaper/metrics.db` (gateway ledger) | 94 rows in `decisions`, of which the retry-loop design recorded 60 as a test client's | `sqlite3 -readonly` count in this thread; `docs/learning-loop/2026-12-20-retry-rate-learning-loop-design.md` section 3 |
| `~/.cheaper/learning.db` | **does not exist** (default off, so nothing was recorded) | listing of `~/.cheaper` by name in this thread; `learning_store.py` header, "OFF MEANS NO FILE" |

A structural match needs the shape of a prompt, and no store above has it. Reading raw Claude Code transcripts to get
it would put the owner's prompts in front of an analysis script. The harness rules forbid generic readers on raw
session history, and "raw user content never leaves the machine" is this layer's own promise, so I did not. Prompt
shape has to be measured by the layer itself, in shadow, which is Stage A.

## 3. How a hit saves tokens, and the ceiling

### 3.1 The mechanism, and the only one I can name

Let the current human turn be `P`. The stripper (section 4.2) turns it into a skeleton `S_P` plus private slot
values (paths, identifiers, error text, numbers, quoted strings, code). A stored pattern is a skeleton `S_Q` from an
earlier turn. Instantiating fills `S_Q`'s placeholders with `P`'s own slot values, in order, giving `P'`.

| Case | What happens | Tokens saved |
|---|---|---|
| `S_Q` equals `S_P` | `P'` is `P` again | **zero** |
| `S_Q` is longer | `P'` is longer | negative; never applied |
| `S_Q` is a shorter, similar skeleton | `P'` keeps every slot value and swaps the filler words | `tokens(P) - tokens(P')`, at most the skeleton-word tokens of `P` |

So the saving is a **terser paraphrase of the same slots, learned from the user's own history**. That is layer 1's
rule-based rewrite (`query_rewrite.py`, branch `claude/layer-rewrite-b184ad`, no commits yet when I looked) with the
terseness learned instead of written. I could not name a second mechanism. This layer therefore overlaps layer 1, and
also the "template selection" and "cluster reuse" ideas in sibling threads (`claude/layer-template-select-6b9b8b`;
`cluster_reuse.py` in `docs/infra-savings/2026-12-21-unique-layers-spec.md` section 6). They would want one store.

Skeleton similarity does not prove intent is unchanged: "do not touch tests" and "touch tests" differ by one filler
word. An instantiation would be allowed only if **all** of these hold, and Stage A counts how many matches survive
each:

1. same multiset of placeholder types (no private detail dropped or invented);
2. same multiset of **guard words**, the words that flip intent: negations, quantifiers, modals, conditionals and
   direction words (`not never no only all any also without must should unless if to from into before after instead
   than versus`);
3. same `task_class` (`task_class.classify_text`) and same leading imperative verb;
4. `S_Q` shorter than `S_P` by at least 8 estimated tokens and at least 15%;
5. the pattern is *usable* (section 5).

These are necessary for an unchanged intent, not sufficient. That is why `on` does not exist in v1 (section 4.6):
shadow mode only compares counts.

### 3.2 Prefix stability: the cost that can exceed the saving

The client re-sends its original history on every call. If the gateway sent `P'` on call N and `P` is back on call
N+1, the provider's cached prefix stops matching from that turn on. Observed in the same run as 3.3: a cache write
costs about 13.3 times a mean input token and a read about 0.78 times one. Illustrative arithmetic at those mean
prices (inferred): one mismatch that re-writes a 200,000-token tail costs about $1.50, which is what roughly 3,000
turns of a 10-token cut save when each is re-read in about 100 later calls. So any instantiation must be
**memoised per session by the hash of the original turn and applied to every later occurrence of that turn**
(survey rule 1), proven by a test, with net `tokens_avoided` counted after any cache write or miss it causes. This is
another reason `on` is out of scope for v1.

### 3.3 The ceiling, from the ledger

Observed: `scripts/traffic_analysis.py --summary --json-out`, run in this thread through heavy-run on this Mac (local
slot, exit 0), over 137,755 Claude Code calls in 267 sessions, folded from 645,014 log lines.

| Quantity | Value |
|---|---|
| mean input tokens per call (`M`) | 339,495 (p50 prompt 256,128) |
| cache reads, share of input tokens / of input spend | 98.18% / 76.2% |
| cache writes, share of input tokens / of input spend | 1.77% / 23.5% |
| fresh input, share of input tokens / of input spend | 0.05% / 0.3% |
| input share of total spend (`I`) | 89.51% (output 10.49%) |
| sub-agent share of calls | 50.06%, so main-thread share `m` = 49.94% |
| total spend at catalog prices | [amount omitted] over the window |
| calls per session, p50 | 203 |

Sub-agent calls start from a prompt the parent model wrote, not a human turn, so they are out of scope.

Approximation, an order of magnitude and not a forecast. Let `ΔH` be the mean number of tokens the layer removes from
the context of a main-thread call (averaged over all main-thread calls, so it already includes the match rate and the
shortening). Then

    share of total spend saved  ≈  (ΔH / M) × I × m

It is slightly generous because removed tokens are mostly cache reads, which cost 0.776 of a mean input token, and
slightly stingy because the one-time write costs about 13.3 times one. I did not net them.

| `ΔH` (tokens removed per main-thread call, on average) | Share of spend | Dollars over the window |
|---|---|---|
| 250 | 0.033% | about [amount omitted] |
| 760 | 0.10% | about [amount omitted] |
| 1,000 | 0.13% | about [amount omitted] |
| 5,000 | 0.66% | about [amount omitted] |
| 7,600 | 1.0% | about [amount omitted] |
| 20,000 | 2.6% | about [amount omitted] |

Where `ΔH` plausibly sits is **inferred, not measured**: a session of 50 human turns of about 80 tokens is about 4,000
typed tokens by its end, roughly half of which is skeleton filler, and a quarter of that is removable, so `ΔH` is a
few hundred. That is on the order of 0.03% of spend. Pasted logs and code are slots and are never shortened, so they
add nothing to `ΔH`. Stage A would measure `ΔH` directly.

Worked example, synthetic text written for this document, not real traffic. Current turn: "Could you please take a look
at the failing test in `src/billing/invoice.py` and fix the `TypeError: 'NoneType' object is not subscriptable` thanks".
Skeleton: "could you please take a look at the failing test in `<PATH>` and fix the `<ERR>` thanks". A stored skeleton
"fix the failing test in `<PATH>` `<ERR>`" has the same placeholder types, no guard words and the same verb, and is
about 10 tokens shorter: 10 of 339,495 tokens, in one turn of one session.

## 4. The privacy design (applies only if the owner approves Stage A or B)

### 4.1 What a stored pattern is

A pattern is a **structural skeleton**: the tokens left after the stripper has run, each either (a) a word from a
**shipped allowlist vocabulary** or (b) one of a fixed set of placeholders: `<PATH> <ID> <ERR> <NUM> <STR> <CODE>
<URL> <EMAIL> <W>`. In Stage A only a salted hash, a sketch and counts of that skeleton are stored. In Stage B the
skeleton text is stored too. It is at most 64 tokens.

### 4.2 Stripping rules: an allowlist, not a denylist

A denylist (regexes for paths, emails, keys) fails open: any secret shape nobody wrote a regex for survives. The
stripper therefore keeps **only** what is on a shipped list and turns everything else into a placeholder, so a leak is
unrepresentable rather than merely unlikely:

1. Lower-case, collapse whitespace, cut at 2,000 characters (the cap of `learning_store._TEXT_CAP`).
2. Replace fenced and inline code with `<CODE>`; quoted strings with `<STR>`; URLs, emails, filesystem paths, UUIDs,
   hex runs of 8 or more characters, IP addresses and numbers with their placeholder. Error lines (a `Name: message`
   shape, `Name Error`, or text after "error:") become `<ERR>`. These typed placeholders exist for readability and for
   the guard in 3.1. They are **not** what protects privacy.
3. Every remaining word is looked up in the shipped vocabulary. If absent it becomes `<W>`. **This is the privacy
   guarantee.**
4. The vocabulary is a reviewed list of roughly 400 words: function words, generic imperative verbs (fix, add, remove,
   explain, review, refactor), generic nouns (test, error, file, function, bug) and the guard words. It has no proper
   nouns, no domain terms, no digits and no single letters, so a skeleton word carries nothing about the user's
   project. A word is added only by a code change that a reviewer sees.
5. Collapse runs of one placeholder; drop a turn whose skeleton has fewer than 3 vocabulary words (nothing structural
   left to match).

Property guaranteed and tested: **every token of every skeleton is in `VOCAB ∪ PLACEHOLDERS`**, for any input,
including adversarial input.

### 4.3 What is hashed

* `skel_hash`: blake2b-128 over a per-install random salt, a separator and the skeleton text. The salt lives in the
  pattern database's own `meta` table and differs from `learning.db`'s, so the two files cannot be joined. As in
  `learning_store._load_salt`, it stops cross-install matching and precomputed tables. It does **not** protect against
  someone who holds this file and guesses a skeleton, so the file is protected like `metrics.db` and is not described
  as anonymous.
* `sketch`: the existing MinHash of skeleton shingles (reuse the pure `learning_store.sketch` and
  `learning_store.similarity`: 16 slots, 64 bytes), so this layer does not depend on `ROUTER_LEARNING`.
* `conv_h`: a 32-bit salted hash of the first human turn plus the session id when there is one (the idea of
  `learning_store.turn_facts`' `conv`). Up to 16 per pattern, only to count distinct conversations; never a raw id.

**Slot values are never hashed or stored.** A hashed path or error string is still open to a dictionary attack on file
names, so slot values live in memory only.

### 4.4 What is stored, and what is never stored or sent

Stage A row, keyed by `skel_hash`: `sketch`; `skel_tokens` (estimated with `layer_kit.est_tokens`); `slots`
(placeholder type to count); `task_class`; `family`; up to 16 `conv_h`; outcome counts (`moved_on`, `reasked`,
`failed`, `censored`); `first_day` and `last_day` (a calendar day, not a timestamp); and the **advisory** columns of
4.7. Stage B adds one column, `skeleton`: the allowlist-only token string.

**Never stored, logged, exported or sent:** raw prompt text, file contents, slot values, assistant text, tool results,
headers, keys, raw session ids, paths. Concretely:

* the module opens no socket and imports no HTTP client; a test makes `socket` fail and runs every entry point;
* `GET /api/v1/layers` shows counters only; no pattern row is reachable from any route or export;
* a hit is logged as a `layer_events` row named `pattern` with counts, the estimated token delta, the guard outcome and
  the first 8 hex characters of `skel_hash`, nothing else;
* **a shared mode does not exist in v1 and must not exist in code.** A test fails if the module source contains the
  words `share`, `upload`, `remote`, `sync` or `export` outside comments. A shared mode would be a new design and a
  new sign-off.

What a provider could see because of this layer: nothing in v1, because shadow never changes a request. In a future
instantiation, `P'` holds `P`'s own slot values (bytes the client already sent) and vocabulary words from the shipped
list. Nothing from another session can enter a request, because the only text a stored pattern contributes is
allowlist words, and in Stage A it contributes none.

### 4.5 File, location, retention

* `~/.cheaper/patterns.db` (override `CHEAPER_PATTERNS_DB`), directory 0700, file 0600 created **before** SQLite writes
  into it, as `LearningStore.__init__` does. A test checks the `-wal` and `-shm` files for 0600 too.
* Local only. Not part of any export, backup route or upload path.
* Opened lazily, never at import. When the layer is off, **no file is created or opened**.
* Retention: 30 days since `last_day` (the value of `learning_store.RETENTION_DAYS`), purged on open at most every
  6 hours, hard cap 2,000 patterns (least recently seen evicted), and `python3 pattern_cache.py purge` on demand.
* A write fault, a full disk or a corrupt file degrades to a no-op and a counter. It never raises into a request.

### 4.6 The off switch

* `CHEAPER_LAYER_PATTERN` is `off | shadow | on`, default `off`, through `layer_kit.layer_mode`, so
  `CHEAPER_LAYERS_DISABLE=1` and `x-cheaper-layers-off` already win.
* `x-cheaper-literal` on a request skips the layer entirely: no observation, no read, no write. (`git grep` finds the
  name only in two planning docs, so no code defines it yet; the rewrite thread may land it first, and I reuse
  whichever lands first.) `_fwd_headers` strips `x-cheaper-*`, so it is read from `req_headers`.
* A `Feature(id="pattern", wired=False)` row gives the admin an on/off control in the Features tab, with `proof=`
  saying what is not measured.
* **`on` is clamped to `shadow` in v1** and counted as `pattern.on_clamped`, so a typo or a UI toggle cannot send an
  instantiation. Lifting the clamp is its own decision, after Stage A data.

### 4.7 "The model and effort that worked": advisory only

Stored as counts per pattern (`advisory_tier_counts`, `advisory_effort_counts`) so a human reading `report()` can see
them. They are routing input, outside this layer (spec section 0, survey section 4). A test asserts that
`pattern_cache` imports nothing from `router`, `fingerprints_*` or `app`, that no function returns a model name, and
that nothing on the request path reads those columns.

## 5. "Successful": the signal the gateway can actually see

Satisfaction is not observable (retry-loop design section 2). What is visible comes from bodies the gateway already
handles, using `learning_store.turn_facts`'s definitions of a human turn and a tool echo:

* **failed**: the final upstream status of the turn is not 2xx, or a `tool_result` flagged `is_error` follows the turn.
* **reasked**: the next human turn's sketch similarity to this turn is at or above `DEFAULT_REASK_SIM` (0.8, display
  only in `learning_store` and **not validated**: the retry-loop gate item 2 needs 100 labelled turns and has not run).
* **moved on**: the next human turn exists, is below that similarity and no failure evidence was seen. Weak evidence of
  success, as the retry-loop design section 4 says.
* **censored**: no next turn. Excluded from every rate and never counted as success.

The outcome of turn N is known only when request N+1 arrives. So the layer **recomputes turn N's skeleton from request
N+1's body** (which carries the whole history) and updates the pattern row. Nothing raw is held between the requests.

A pattern is **usable** only with at least 5 distinct conversations that each ended `moved on`, and at least 80% of its
non-censored outcomes `moved on`. Both numbers are my defaults and are unvalidated. Until the retry-loop gate passes,
"usable" is advisory, and the layer applies nothing in any case.

## 6. Stages, and what each would build

| | Stage A: measure | Stage B: template text |
|---|---|---|
| Stores | salted `skel_hash`, `sketch`, counts, `conv_h` | adds the allowlist-only skeleton string |
| Mode | shadow only; `on` clamped | shadow only until a separate decision |
| Can it change a request | no | not in v1 |
| Output | counters: turns seen, stripped, matched (any), matched and shorter, passes per guard rule, estimated `ΔH`, usable patterns, outcomes | the same, plus a readable `report()` of skeletons |
| Question it answers | the real match rate, `ΔH` and typed share; whether the ceiling is near zero | whether stored text can be instantiated safely |
| Gate to leave it | projected `ΔH` under 760 tokens after 500 human turns: close the layer | owner sign-off on Stage A numbers |

Build order after sign-off, and nothing earlier: the stripper and vocabulary with property tests, the store, `observe`
with its outcome back-fill, the counters, the `LAYERS` name and `Feature(...)` row (`wired=False`), then the layer doc.
Wiring is one stage in `more_layers.apply_more` in a **separate PR**. That seam is the decide-path owner's ground (board
rule 1), and an observe-only stage never rebinds `body`.

## 7. Tests this design commits to

* **Leakage (the core).** Plant canaries in prompts: an Anthropic-shaped key, an AWS key, a JWT, an email, a home path
  with a username, a UUID, an IPv4, a person's name, a quoted password, a base64 blob, a customer id. After running
  every entry point, assert none appears in: the database file bytes and its `-wal` and `-shm`; every `layer_events`
  row; `COUNTERS`; `report()`; captured log records; exception text. Positive control: the same scan finds a canary
  deliberately written to a scratch file, so a broken scan cannot pass.
* **Stripper properties** (seeded random generation; `hypothesis` is not installed here, observed): every output token
  is in `VOCAB ∪ PLACEHOLDERS`; output is deterministic; stripping a skeleton again is a no-op; a canary placed
  anywhere becomes a placeholder and changes no surviving vocabulary word; length is bounded; no exception for arbitrary
  unicode or a 1 MB input.
* **Matching guards:** each guard rule has a pair of prompts that differ only in that rule and must not match; swapping
  `to` and `from` never matches.

* **Never changes a request:** in `off` and `shadow` the body and headers come back as the same objects; `on` is clamped.
* **No outbound I/O and no shared mode** (4.4), **0600** on every file, **retention**, **cap**, and **fail closed** on a
  corrupt database, a read-only directory and a full disk.
* **Latency:** p95 added time measured with `layer_kit.timed` and reported against the 200 ms budget. I expect well under
  1 ms (inferred; not measured until the code exists).
* **Mutation check:** break each protection in turn (skip the allowlist lookup, make a file 0644, log the skeleton, let
  `on` through, read the advisory columns) and require its named test to go red.

## 8. Failure modes I am designing against

* A denylist that misses a secret shape: replaced by the allowlist.
* A vocabulary word that is itself revealing: the list is generic and reviewed, and Stage A stores only its hash.
* The salt copied along with the database: stated in 4.3, not hidden.
* A hash collision: 128-bit hashes, and a collision would only merge two skeletons' counts.
* Two sessions that are really one person: counts are per local conversation hash, not per person.
* Over-trusting `moved on`: it is weak evidence, stated as such, and nothing is applied on it.
* Clock jumps: days, not timestamps; a wrong day only changes retention.

## 9. Decisions requested from the owner

1. **Verdict**, my recommendation first:
   * **No-go.** Close layer 5 as "ceiling near zero on the evidence available". Nothing is built beyond this document.
   * **Stage A only.** Build the shadow measurement under sections 4 to 7, off by default. Read the counters, then decide.
   * **Stage A and B.** I do not recommend this before Stage A numbers exist.
2. If Stage A: confirm the **allowlist stripper**, the file (`~/.cheaper/patterns.db`, 0600, local only), **30-day**
   retention with the 2,000-pattern cap, `on` clamped to `shadow`, and the usable threshold (5 conversations, 80%).
3. If Stage A: who owns the one shared skeleton store, this layer, `template-select` or `cluster_reuse`. I propose this
   one, with the others reading its counters.
4. Confirm `x-cheaper-literal` as the name of the "do not touch this request" marker.

## 10. What I did and did not do

Did: read the spec, the survey, the board, `learning_store.py`, `layer_kit.py`, `features.py`, `more_layers.py`,
`cli/src/peek/emit.js`, `scripts/traffic_analysis.py`, the retry-loop design, and the second-wave spec and survey; ran
the traffic analyzer read-only through heavy-run; counted `metrics.db` rows; listed `~/.cheaper` by name.

Did not: read any prompt text, transcript or `gateway.log`; build, store or commit any layer code; touch `LAYERS`,
`features.py`, `more_layers.py`, `app.py`, `router.py` or any fingerprint file.

Not measured: the structural match rate, the human-typed share of a context, `ΔH`, the shortening a learned skeleton
really gives, whether `moved on` means success, the latency of a stripper that does not exist yet. Not verified: that the
analyzer's 137,755-call population is the population this layer would see through the gateway (it is transcript ingest,
not gateway traffic).

## 11. As decided and built (added after the owner's reply)

The owner's reply to section 9, verbatim: "pick the best one or a hybrid approach based on deterministic patterns".
I read it as a delegation of the verdict and a request for rules, not a model, and built a hybrid that is stricter
than Stage A. The reading is mine; the owner can veto it by asking for the no-go. Layer doc:
`docs/infra-savings/2026-12-21-pattern-cache.md`. What changed against sections 3 to 7:

| Section | Designed | As built |
|---|---|---|
| 4.4, 4.5 storage | 0600 `patterns.db`, 30-day retention, purge command | **Deferred.** Memory only: no file, no database, lost at a restart. Bounded by 2,000 cores, 20,000 remembered turns and a 7-day TTL |
| 4.4 what is kept | hash, sketch, counts, advisory columns | Per core: counts, the smallest filler length seen, up to 16 salted 32-bit conversation hashes, advisory label counts. No sketch of the core is kept in the table (one is kept per remembered turn, to label the previous turn) |
| 4.4 logging | a `layer_events` row per hit with 8 hex of `skel_hash` | **No ledger rows.** Fixed-name counters and a 256-entry ring of (sequence, kind, tokens). No hash is logged |
| 3.1 matching | same placeholder types, guard words, class, verb, 8 tokens and 15% shorter | A match is an **identical core**: the skeleton with filler removed, order kept. Guards include `in on of by at as for with and or`, so wording must match up to filler. The 8-token and 15% floor is kept for counting a saving |
| 3.3 worked example | "could you please ... and fix the ..." matches "fix the failing test in ..." | **It does not**: `and` and the word order differ. `test_known_answer_filler_is_removed_and_counted` pins the real result |
| 4.2 rule 4 | no single letters | One exception, the article `a` (filler). The pronoun `i` is not in the list, so it becomes `<W>` |
| 4.2 rule 5 | collapse runs of one placeholder | **Not collapsed.** Two unknown words stay two `<W>`, so a core with a different count does not match |
| 4.6 `on` | clamped to `shadow` | Same, counted as `on_clamped` |
| 4.7 advisory | read by no request path | Same, enforced by an AST test: only `note` and `report` touch it |
| 5 usable | 5 conversations and 80% moved on | Same defaults, still unvalidated; a restart resets them |
| 7 tests | listed | Built; see the layer doc for the run and the mutation result |

Consequence for the ceiling: because the only difference between two matching turns is filler, the most any
instantiation can save is the turn's filler. The counter `tok_save_zero_filler` is exactly that figure, so it is a
hard upper bound for this layer, not an estimate of a learned template.

