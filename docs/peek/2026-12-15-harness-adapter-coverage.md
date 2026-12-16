# `cheaper peek` harness adapter coverage — 2026-12-15

What changed, why, and what each harness reader can and cannot see today. Read
[`../peek.md`](../peek.md) first; its "Harness support" table predates this note and is
superseded for Grok and Copilot by the table below.

## How this was measured

- Raw harness history was never read with `cat`/`grep`/`jq`. Two throwaway probes did the
  reading: one printed only key paths and value types (values only for short enum keys such as
  `type` and `model`), the other printed only counts, model ids and timings. Neither prints
  prompt text, tool output or paths.
- Each harness was probed through the real adapter (`collectHarness`) and through `scan()`,
  for `--days 1` and `--days 14`, on the owner's machine on 2026-12-15.
- Fixtures under `cli/test/fixtures/harness-adapters/` are synthetic. They copy the *shape*
  of the measured files, never their content.

## Per-harness table

| Harness | Before (14 days) | After (14 days) | Root cause | Evidence | Still unverified |
|---|---|---|---|---|---|
| Claude Code | parses (supported); **silently capped at 300 files** | parses; a capped scan now says `N older file(s) not read (cap 300)` | the 300-file cap in `findFiles` dropped the oldest files with no note | 186 transcripts in one day on this machine, so a 2-day scan crosses the cap | how many files a 2-day scan actually drops here (the count timed out) |
| Codex | 2 files, 335 records, models `gpt-5.6-sol`, `gpt-6.1-sol`, `gpt-6.2-astra` (estimated tokens) | unchanged | the parser still reads current rollout files | `CODEX_HOME/sessions` holds 2 `.jsonl`, newest 2026-12-07; nothing written since | older history: see Codex note |
| Grok | 24 files, **0 records** | fixture: 4 records (2 models, 1 sub-agent session). **Live run unverified**: the 1-day probe did not finish within 280 s or 25 min because the history volume was stalling (see Slowness) | (1) `~/.grok/sessions` is a symlink and `findFiles` never descends a symlinked directory; (2) the generic engine looks for `model`, Grok writes `model_id` and puts usage in `usage.json` | `findFiles('~/.grok')` returned 0 paths under `sessions/` against ~13k `.jsonl` on disk | turn-to-prompt pairing as a whole: one real session had 11 turns, 15 user rows (14 rows of all types carry `synthetic_reason`) and 6 `prompt_index` values, so positional pairing may misattribute prompt TEXT (classification only; tokens and model are unaffected), and `prompt_index` may be the real join key |
| Copilot CLI | 1 file, **0 records** | **242 calls** from 3 sessions (`gpt-6-luna` 219, `mai-code-2-flash` 21, `mai-code-2` 2), real tokens, 0 estimated; all 242 **unpriced** (ids not in the catalog yet); collect 8.1 s | (1) `~/.copilot/session-state` is a symlink (same walker defect); (2) usage is nested in `data.usage` of `session.usage_record` events, the generic engine reads only top-level `usage` | `findFiles('~/.copilot')` returned 0 paths under `session-state/` | cache-token inclusion (see below); sessions older than the `usage_record` event |
| Pi | 0 files | unchanged (generic engine) | no session history on this machine (`~/.pi/agent` holds settings only) | directory listing | the whole format |
| Gemini CLI | not installed | unchanged | `~/.gemini` absent | directory listing | the whole format |
| OpenCode | not installed | unchanged | `~/.local/share/opencode` absent | directory listing | the whole format |
| Cursor | not read (SQLite) | unchanged | chats live in SQLite | by design | everything |

## What the fix does

`cli/src/peek/adapters.js` gains two dedicated readers, registered as `collect` on the
existing `grok` and `copilot` entries:

- **Grok** — lists `~/.grok/sessions/<url-encoded cwd>/<session id>/` directly (path-based
  `stat` follows the symlink), filters on the mtime of `usage.json`, and emits one record per
  turn per model from `turns[].modelUsage`. Prompt text comes only from `type: "user"`
  rows of `chat_history.jsonl` without `synthetic_reason`; `tool_result` rows, which also
  carry string `content`, never reach the classifier. Sub-agent sessions are found through
  the parent's `subagents/*/meta.json` (`child_session_id`) and marked `subagent`; scoping a
  parent session includes its sub-agents. `--current` picks the newest top-level session in
  the directory named after the cwd.
- **Copilot CLI** — lists `~/.copilot/session-state/<session id>/events.jsonl` and emits one
  record per `session.usage_record`, deduplicated on `accounting.usageId` (falling back to
  `providerCallId`). Streamed `assistant.message` chunks and the cumulative
  `session.usage_checkpoint` / `accountingSnapshot` are not counted. Prompt text is
  `user.message` `data.content`; the harness-expanded `transformedContent` is not used.
- Both readers honour the existing `CAP.maxFiles` (300 sessions) and **say so** in the
  harness note when the cap leaves sessions out, instead of truncating silently.
- `sessionIdFor()` (the lifetime-ledger key used by the tagline) resolves Grok and Copilot
  session ids the same way their collectors scope, so the key matches the summed rows.
- A `--transcript` path keys a Grok or Copilot chat by its session directory, not by the
  file name (`chat_history`, `events`).
- `GROK_HOME` / `COPILOT_HOME` move the roots, mirroring `CODEX_HOME` / `CLAUDE_CONFIG_DIR`.

The generic walker in `fsutil.findFiles` was deliberately **not** changed to follow every
symlink: both homes also contain `*-home-mirror` symlinks, and one Grok session tree alone
exceeds the walker's 20,000-entry visit cap, so a symlink-following walk would still
truncate in arbitrary order.

## Token semantics

- **Grok**: in all 477 `modelUsage` rows measured, `totalTokens == inputTokens +
  outputTokens`. Cache reads and writes are therefore inside `inputTokens` and are subtracted
  to get fresh input. Whether `cachedReadTokens + cacheCreationTokens <= inputTokens` on every row was not re-checked (the probe timed out on the stalled volume); unverified.
- **Copilot**: In the 5 newest sessions, 309 of 310 `usage_record`s have `inputTokens >= cacheReadTokens + cacheWriteTokens`, and in 3 sessions the `session.shutdown` snapshot's input total equals sum(inputTokens) - sum(cacheReadTokens) exactly. So cache reads are inside `inputTokens`, as the reader assumes. Whether cache WRITES are also inside it is consistent with the data but not proven. 445 of 450 sessions on this machine date from June 2026; whether those older sessions carry `session.usage_record` at all was not measured (the census timed out).

## Codex note

The Codex reader still parses current rollout files. The same `CODEX_HOME` also holds a
`thread_history_1.sqlite` (about 16 GB) whose schema (`thread_turns`, `thread_items` with
`rollout_byte_offset`) is a projection of rollouts. A count-only query (no `item_json` read) found 13,597 turns across 2,589 threads, 2026-08-08 to 2026-11-18, while only 2 rollout files (2026-12-04 and 2026-12-07) remain on disk. So Codex history before December exists only in SQLite and peek does not see it. Peek cannot read it:
the CLI is zero-dependency and Node 20 has no built-in SQLite. It is documented here like
Cursor, not fixed.

## Slowness / "hang"

A 2-day `peek --json` produced no output in about 10 minutes. Measured:

- One day of Claude Code history on this machine is **186 transcripts, 1,963 MB**
  (largest 68 MB), all on the external `Harness-Cache` volume behind the
  `~/.claude/projects` symlink.
- `collectHarness('claude-code', { sinceDays: 1 })` was killed by a 300 s alarm having used
  **3.77 s user + 0.82 s system CPU** — over 98% of the wall time was waiting on reads.
- `dd` of a 3.7 MB transcript from that volume read at **2.2 MB/s** at the time.

During this work the same volume degraded further: a bare `ls` of its root did not return in 30 s while another external volume answered in 47 ms, and a 900 s Copilot census and the Grok acceptance probe both timed out. So it is not a hang in peek: it is roughly 2 GB/day of reading at about 2 MB/s on a
contended volume. Peek already capped per-file reads at 32 MB (tail-only) and the file count at 300, and
the file cap was SILENT: the oldest files beyond 300 were dropped with no note. That is now
reported in the harness note for Claude Code, Codex and the generic engine (`findFiles`
returns the pre-cap `total`), as it is for the new Grok and Copilot readers. No new cap was
added, because a cap undercounts money. Follow-ups: an incremental scan that skips transcripts whose
content hash is already in the event store, and a progress line on stderr for long scans.

## Tests

`cli/test/peek_adapters.test.js` (new) copies the fixtures into a temp home and recreates
both symlinks at runtime, so a fix that only works on a plain directory fails it. It asserts
record counts, model ids carried through (`grok-4.7-build`, `grok-4.7-mini`, `gpt-6-luna`,
`claude-opus-5-5`, `mai-code-2-flash`; pricing is not asserted), cache arithmetic, dedup,
sub-agent attribution, session scoping, the ledger key, and that no sentinel from tool
output, system prompts, synthetic prompts or `transformedContent` reaches record text.

Results, run directly with `node --test <file>` (heavy-run could not start: its state folder is on the same stalled volume, and a local-lane attempt produced nothing in 580 s):

- `test/peek_adapters.test.js`: 12/12 pass (10 adapter cases, plus the `--transcript` key and the cap note). The cap-note test goes red when the Claude Code note is removed; restored. For the 10 adapter cases, against origin/dev `adapters.js`: 9 fail, 1 pass (the symlink guard test). Mutating the Grok user-only prompt filter turns exactly test 4 red; restored.
- Blast radius (importers and siblings of `adapters.js`): `peek` 69/69, `peek_reconciliation` 15/15, `stop_trippin` 17/17, `tagline_install` 3/3, `install` 25/25.
- Not run: the rest of `cli/test/` and the gateway suites (outside the blast radius).

Re-run after merging origin/dev `4f08981` (the plugin-model-ids work) into the branch, at merged head `03abebc`; origin/dev `c35196e`, merged after, adds only one docs file. Run again directly with `node --test` (heavy-run exited 75: 18 runs queued ahead for 5 slots): the six files above pass with the same counts, and `plugin_model_ids` 5/5.

`inject_tagline`: 29/30. `injects the rendered savings line, never a runnable command` (`inject_tagline.test.js:78`, assertion `the rendered line is injected`) fails at the merged head **and** at origin/dev `4f08981` without this branch, in a detached baseline worktree: the same test name, line and message, 2 of 2 runs each side. The failure is not introduced by this branch and is left to the owner of the tagline hooks. The test calls the real CLI through the hook under the developer's real HOME, and both sides take 8 to 9 s, which points to the hook's time cap; that cause is inferred, not verified.

## Commits

See `git log -- docs/peek/2026-12-15-harness-adapter-coverage.md` on `dev`; branch `wt/harness-adapters`.
