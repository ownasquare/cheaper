# Adopting `external_memory` into the request stage: a note for the catalog and decide-path owners

Date: 2026-12-23 (rewritten; the first version, 2026-12-21, described a patch that no longer applies). Board rule 1
gives the decide path, and its callers, one owner (`local_10d3b300`); `layer_catalog.py` and `more_layers.py` belong to
the all-layers work. This note changes none of them.

## What changed under the 12-21 patch (observed 2026-12-23)

- `docs/infra-savings/2026-12-21-external-memory-seam.patch` (on `dev`) was cut against the old `more_layers.py`. It
  **no longer applies**: `git apply --check` fails at `more_layers.py:47`. `apply_more` is now one generic stage that
  runs every catalog and adopted layer in `RUN_NAMES` order over the running body (`more_layers.py`, around line 300).
- Still true: **no `app.py` hunk is needed.** The stage already receives the session, the served model, the original
  headers and the raw usage.
- `layer_catalog.HELD_ROWS` lists `external_memory` as held, with the reason "a per-session store with its own
  ingest and no mode switch". That reason is stale. The module has had a standard
  `pre_forward(body, *, provider, headers, session, sink, env, model, ...)` and `post_usage(ctx, usage, *, sink)`
  since its first version, and its switch is `layer_kit.layer_mode("external_memory")`, which answers `off` only
  because the name is not in `layer_kit.LAYERS`. The catalog's own comment (`layer_catalog.py:166`) says a layer
  leaves HELD "when it gains a `pre_forward`".

## What adopting it needs (each point read in the code, none run)

1. **The name.** `external_memory` in `layer_kit.LAYERS` and a move from `HELD_ROWS` to `ADOPTED_DIRECT`. The
   Features row then comes from the catalog; keep it unwired until a shadow run has produced numbers.
2. **The raw usage.** For an adopted module the stage hands `post_usage` a normalised dict: the five token keys,
   `status` and `usage_source` (`more_layers.py`, in `on_complete`). It does **not** carry `applied_edits`. The layer
   learns which tool results the provider cleared from exactly that field, so its `cleared` restore path stays dead
   until the stage passes it (one more key in `norm`, or a thin adapter, which receives the whole usage dict). The
   compaction path, the one the acceptance test exercises, does not need it.
3. **The spend row.** `_Sink.record` books only code layers and `BOOKED_NAMES`. This layer's event is an `observe`
   with `detail["tokens_spent_est"]` and no `est_tokens_avoided`; as adopted it is counted and not booked. Booking it
   is `tokens_avoided=0, tokens_spent=<estimate>, token_class="in_tok"`, written only when the block was applied.
4. **A session id.** `on` needs a client-sent `x-session-id` (0 of 94 ledger rows carry one); `shadow` can key on
   the conversation anchor. Until a client sends one the layer is `shadow`-only whatever the switch says.
5. **Order.** The stage runs it on the body other layers already edited. The message fingerprint is stable across a
   string-to-block conversion and a `cache_control` marker, not across a text rewrite; a layer that rewrote the same
   message differently on each call would make memory treat its source as gone and inject a record twice. Only a
   cost, never a lost record.

## Decisions

- **Adopt, or hold.** On today's clients adoption changes nothing a user can see (point 4). It is worth doing for
  what `shadow` would measure: how often a request has hidden records and how large the block would be.
- **D1, D2, D3** (disk, session identity, a Haiku extractor): section 8 of `2026-12-21-external-memory.md`.

## Lock-step record (sprint-reporter)

| Phase | State | Evidence or reason |
|---|---|---|
| issue-reporter | done | `2026-12-21-external-memory.md` sections 1 and 2 |
| backlog-groomer | done | the decisions above |
| sprint-planner | done | scope: a library file, no handler hunk, no catalog edit |
| dev-implementer | done | this note only; the module and tests are on `dev` |
| reviewer | **not run** | author only; the catalog and decide-path owners' read is the open gate |
| qa-runner | N/A | nothing here changes code; the claims are read from `more_layers.py` and `layer_catalog.py` on `origin/dev` and were not run |
| reviewer-qa | **not run** | |
| uat-releaser | N/A | not applied, not deployed |
| auditor | partial | documentation lane only |
| sprint-reporter | this table | the only record that the lock-step ran, including what did not |
