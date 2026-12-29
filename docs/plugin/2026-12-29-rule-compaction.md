# Rule compaction: status and compare (spec 014, T003)

Source: `cli/src/rule_compact.js`, routed by `cheaper rules compact` in `cli/bin/cheaper.js`. Tests:
`cli/test/rule_compact.test.js`. Checks of a shorter copy: [ledger](2026-12-29-rule-compaction-ledger.md) and the
work folder (`cli/src/rule_work.js`).

Why: the owner measures his own rules before anything is loaded by itself (spec slice 1, FR-004, FR-005, FR-021 to
FR-024). Nothing here changes what loads; `status` and `compare` write nothing and print no instruction text, prompt or
reply. `cheaper rules` without `compact` is spec 013 and is unchanged.

## `cheaper rules compact [status] [--json] [--project DIR]`

- Sizes come from the newest session of the project (30 days, as 013 reads history) that has an `instructions` record:
  `path`, `type` and the length of `content` (bytes). Without one, the files on disk are listed as "on disk, not what
  loaded".
- Each file is either "can be swapped" or has the reason it cannot (FR-005). Only a user `CLAUDE.md` and user rules
  qualify. The user's `skip` list is not read yet: nothing stores it before T013.
- A ratio appears only when the guard's manifest (`cheaper-rules/manifest.json`, slice 2) names places that the record
  holds: copy bytes from the record over source bytes from the manifest. Above 0.34 it says "target missed". The
  whole-session ratio is loaded bytes over loaded bytes with the sources in place of the copies.
- Tokens are estimated (characters / 3.5) and labelled so; bytes are measured. "Left out by the rule diet" uses the
  sizes on disk.

## `cheaper rules compact compare <session> <session> [--answers FILE]`

The first session holds the originals, the second the shorter text. A session is its id or the path of its `.jsonl`.
Billed input is `input_tokens` + `cache_creation_input_tokens` + `cache_read_input_tokens` of the first reply.

Refused: another model, program version, project or first prompt; no usage or no `instructions` record; anything else
in that record differing; a file that came or went (a place counts as its source); a changed file that is not a user
`CLAUDE.md`, a user rule or a `CLAUDE.md` / `AGENTS.md`. The list of tools, the system prompt and MCP servers are named
as not compared. No saving is recorded anywhere.

### The answers file (FR-023)

`{"questions": [{"id": "q1", "kind": "number", "expect": "<fixed string>"}], "nextStep": "<fixed string>"}`: 12
questions, 3 each of `number`, `command`, `exception`, `prohibition`; `nextStep` is optional. A question is answered when
its string stands in that session's reply text (case and spacing ignored). It fails when the shorter text's session
answers fewer, loses a question the other answered, or loses the next step. One run can differ by chance.

## Files, rules and effects

- Work folders `~/.cheaper/rule-compact/*` are the store `rule_compact_work` in `stores.json`, removed after 14 days.
- Depends on `diet_core` (project root, transcripts), `rule_diet` (013's record, the first-prompt reading) and
  `tool_diet.readJson`. FR-024: everything stays in the user's own folders.
- Not verified: the exact shape of Claude Code's `instructions` record beyond research R2 (the tests use
  `attachment.type: "instructions"` with `attachment.files`), and that two real fresh sessions differ in no other field
  of it.
