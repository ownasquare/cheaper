# Close the open threads (2026-12-23)

Written by hand like `specs/001`. Plan, clarify, checklist and analyze were folded into this file and `tasks.md`; they
were not run as separate steps. Code read at `origin/dev` `04875a22`. No source changed, no test suite run.

## Who, why, when
- **Owner's words (voice, 2026-12-23):** find which sibling threads can be archived, which still have work, and "we need
  to get to work to make sure we get these implemented quickly".
- **Who:** the parent session dispatches; one implementer per lane; another session reviews lane 1 as board rule 1's
  decide-path reviewer. **Users affected:** nobody until a switch is turned on; lane 3 also corrects an estimate.
- **When:** all four lanes start now. Overlap: the uncommitted `cheap_validate` seam (worktree `validate-seam`, session
  `9b6bed50`) edits the same `_SseUsageSniffer` and `_forward` lines as T1. Neither waits; whichever lands second rebases.

## Current state (observed unless marked)

| Item | Verdict | Evidence |
|---|---|---|
| A. session header (`07a5167d`, `2c086a4e`) | **Build**, off by default | `app.py:1226`, `1824`, `2185` read only `x-session-id`. The live ledger has 96 `decisions` rows, 0 with a session; all 3 `call_attr` rows came from `x-claude-code-session-id`. So session-keyed layers stand down (`no_session`). |
| B. quota feed (`be409256`) | **Build** | The patch passes `git apply --check`. `note_response`, `new_waste_watch`, `watch_event`, `finish_waste_watch` exist in `quota_scheduler.py`; nothing calls them. |
| C. success-bias patch (`07fdaec4`) | **Done, drop** | Landed as `6759b51b`. All 4 worktree files equal snapshot `482ee63c` (local ref `refs/harvest/pr-dirty-success-bias-patch`). |
| D. incremental tools seam (`3332ae42`) | **Superseded, drop** | `dd86e1c6` runs it as `incremental_inject` in the generic stage, with no `app.py` call. All 9 worktree files are in `ee2a7a9d` (local ref `refs/harvest/pr-dirty-layer-incremental-tools-add073`). |
| E. `template_select` (`04be30f2`) | **Owner first** | Both patches fail to apply. No variant is approved, so even shadow would record only `no_variants`; its cover note says landing "changes no request". |
| F. `preflight_budget` calibration (`c94ae174`) | **Build** | The layer is wired as advice. Nothing pairs its estimate with provider tokens: `AdviceLayer.post_usage` returns `None`, and the ledger holds no content to re-estimate from. The old script was not found on any ref. |
| Output-token price class (`63c943dd`) | **Done, drop** | `record_layer_event(token_class="out_tok")`, `test_layer_events_out_tok.py`. |
| `dead_code` strips `yield` | **Build** | Reproduced: `return` or `raise` then `yield`, and `if False: yield`, are all planned for removal. That turns a generator into a function. `dead_branch._BAD` already guards this. |
| Cache-read rate | **Build** | `relevance_decay.py:37` and `cache_prefix.py:348` assume 0.1. The catalog says 0.05 for Opus/Sonnet 5.6 and 0.025 for Fable 5.2. |
| Five failing CI tests | **Done, drop** | Per the ticked T0 in `specs/001`; not re-checked. |
| `presence_adapt` patch (`5821758c`) | **Not scheduled** | Its allow list is empty and its doc counts eligible traffic as 0; the patch no longer applies. |

## Requirements (what and how)

**R1 quota feed.** Apply the stored patch. Response rate headers and a stream verdict reach `usage`; the layer keeps its own
off/shadow/on switch. Relayed bytes never change. It does not touch `decide()` or a caller of it.

**R2 session key.** New `attribution.session_key(headers, env=None) -> str`:
1. A non-empty `x-session-id` is returned unchanged, whatever the flag says.
2. Otherwise return `""` unless `CHEAPER_CLAUDE_SESSION_KEY` is truthy (default off).
3. Otherwise return `"cc:" + chat_hash(<x-claude-code-session-id> + "\0" + <x-claude-code-agent-id or "">)`. Return `""` when
   the session header is absent or `chat_hash` returns `None`. It never raises.

The agent id is in the key because whether a sub-agent reuses its parent's session id is `unverified`; without it two
conversations could share one layer state.

- In `messages()`, `layer_session` goes to every layer and learning call. `chat_completions()` uses it for the learning store
  only. The site at 2185 only writes the ledger, so it stays as it is.
- `session` (raw `x-session-id` only) still goes to `METRICS.record`, `_forward_meta` and `_meta_fallback_for`.
- Layers get a `record_event` wrapper that swaps `layer_session` back to `session`, so nothing new is written to disk and the
  tagline's `/metrics?session=` answer does not change.
- `decide()` and its arguments do not change. `success_bias.seam`, which calls `decide`, gets a different `session` value only
  with the flag on. It must equal the learning store's, because both hash it into one conversation id.

**R3 calibration.** `preflight_budget.post_usage` compares its estimate with the provider's whole prompt (`input_tokens` +
`cache_read` + both cache writes) and emits integer sums only, by model family and ratio bucket. A script prints the table.

**R4 generators.** `dead_code` never removes a run holding `yield`, `yield from`, `await`, `global` or `nonlocal`.

**R5 cache rates.** Both modules take the read and write ratios from the catalog for the served model. An unknown model
keeps 0.1 / 1.25 / 2.0.

**Edge cases:** missing or non-integer usage records nothing; a request with an image or document is not calibrated (the
estimate skips those); a non-200 is not calibrated; a stale quota patch is regenerated, never force-applied.

## Where
Only `cli/assets/gateway/app/` and its tests, `scripts/`, and the docs named in `tasks.md`. **Do not touch:** `router.py`,
`fingerprints_*`, `cheap_validate`, tool diet, tagline, dashboard, or the two uncommitted worktrees.

## Acceptance criteria
- AC1 Quota off: `usage` gains no key and the client gets every upstream byte. Shadow: only allow-listed headers are copied.
- AC2 Flag off: with only the Claude Code headers, layers receive `session=""`, as today.
- AC3 Flag on, `hoist` on, no client breakpoints: the second identical call no longer reports `no_session`; two agent ids give
  two keys; `x-session-id` still wins.
- AC4 Flag on: neither the raw id nor the `cc:` key appears in any byte of the metrics database or its WAL.
- AC5 Calibration sums match hand-computed values, and the request body is the same object.
- AC6 A generator is still a generator after `dead_code`; a plain dead statement is still removed.
- AC7 10,000 cache-read tokens on `claude-opus-5-6` estimate 9,500 saved, and on an unknown model 9,000.

## Backend pillars
- **Speed:** R2 adds one salted hash per request and R3 one integer sum; the p95 layer budget stays 200 ms. Unmeasured.
- **Reliability:** every new path fails open to today's behaviour.
- **Consistency:** one key function; ledger meaning unchanged.
- **Redundancy:** N/A, a single local process.
- **UI pillars:** N/A, no UI change.

## Risks and rollback
Turning R2 on makes switched-on layers start acting on Claude Code traffic. On this Mac `hoist` is `on` and `delta` is
`shadow`; Claude Code reportedly sets its own cache breakpoints, so they would probably stand down (`unverified`). Rollback:
unset the flag, set the layer to `off`, or revert the task's commit. No migration.

## Owner decides
1. Turn on `CHEAPER_CLAUDE_SESSION_KEY`, so layers you switched on start working for Claude Code?
2. Approve a shorter prompt template and say what counts as success, or should `template_select` stay parked?
3. May any text derived from prompts be stored on disk? (`bdd501d8`, `5821758c`, `aab056c2`, `external_memory`)
4. May Cheaper answer simple test-writing requests itself, without calling the provider? (`9d8b8a57`)
5. Which one layer may write sampling settings, and in what order do the overlapping layers run? (`bdd501d8`, `5821758c`)
6. Delete the two finished worktrees and the branch `backup-pop-prerebase-rewritten`? Each needs a forced delete; the two
   worktrees' files are kept in local refs only (`git ls-remote origin 'refs/harvest/*'` lists none).
7. May a counts-only pass read past chat transcripts? (`68efda1e`)
8. Pay for a small-model extractor for `external_memory` (its doc estimates 1.03% of spend)?
9. Watchdog and Desktop Commander permissions. (`b2b07f1b`)

## Threads
- **Archive now:** `63c943dd`; `aa92aba1` (its transcript is gone; per the audit the layer ledger
  lists no missing layer, not re-checked).
- **Archive after question 6:** `07fdaec4`, `3332ae42`, `76047597`. Archiving may clean up a worktree, so settle it first.
- **Archive when its task lands:** `be409256` (T1), `07a5167d` and `2c086a4e` (T2), `c94ae174` (T4).
- **Dispatchers** `f13dfe02`, `890913b7`, `1c85dd37`, `9755c9e7`: archive each when its last child is archived.
- **Keep for an answer:** `04be30f2`, `bdd501d8`, `5821758c`, `aab056c2`, `9d8b8a57`, `68efda1e`, `b2b07f1b`, `6db01878`.
- **Still working, not mine:** `9b6bed50` and `69ec9303` (`cheap_validate`), `95d03b10` (tool diet).

## Definition of done
T1 to T5 are on `origin/dev` and read back, each commit carrying source, test and doc. Each named test was seen failing before
the change and passing after. The board and audit rows are updated, and worktrees are removed without force. The report lists
what was not verified: real provider traffic, sub-agent session ids, the calibration on real requests (it needs shadow turned
on), and any CI run not read back.
