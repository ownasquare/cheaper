# Rule compaction: the continuation check (spec 014 T011, FR-023, SC-007)

Question: does a new thread that starts with the shorter rule text answer the same rule questions, and take the same
next step, as one that starts with the originals? It is a small sample and is never proof D (spec).

Files: `cli/test/fixtures/rule-compact/continuation/` (`brief.md`, under 2 KB, 12 questions and a next step;
`answers.json`, a fixed string for each, 3 each of number, command, exception and prohibition). The rules are the
invented `billing-steps` and `tone-notes` fixtures and their `.copy.md`. Test: `cli/test/rule_compact_continuation.test.js`.
Scoring is `compare --answers` (`cli/src/rule_compact.js`).

## How to run it by hand

1. A scratch config folder with a login, and the two fixture rules in its `rules/`. Copies are loaded by
   `cheaper rules compact build` (or `install` of a passed work folder), originals by `cheaper rules compact off`
   and then deleting `rules/cheaper-compact/cheaper-restored-note.md` (with that note loaded, `compare` refuses the
   pair: a file came or went).
2. Originals first: a new session in an empty project, the whole of `brief.md` as its first prompt. Then load the
   copies and do the same. The first prompt, model, program version and project must be the same.
3. `cheaper rules compact compare <originals session> <copies session> --answers <path of answers.json>`.
4. A single run can differ by chance: repeat a failure 3 times per arm before calling it one, and report a pass as
   "one run".

## Results (2026-12-29)

- **SC-007: `unverified`.** No model ran: the throwaway config folder had no login (`claude auth status`: not logged
  in), and no credential was copied into it.
- The test uses sessions written by hand, where an arm answers a question exactly when its loaded text holds the fixed
  string. So it shows that the brief gives no answer away, that all 12 strings and the next step stand in both the
  originals and the copies, and that the scoring names a lost one. It shows nothing about what a model answers.
- Run of the test: 3 of 3 passed (heavy-run). Planted fault: the line "Refunds final unless manager reverses." removed
  from `billing-steps.copy.md`, 1 of 3 red; file restored.

## Real-model attempt (2026-12-29, after `79b641ea`)

- **Blocked: SC-005, SC-006 and SC-007 stay `unverified`.** The user's `claude` 2.1.346 answered the first writer
  call with HTTP 429, "You've hit your weekly limit" (reset shown: Jan 3 2027, 3pm America/Los_Angeles), for the
  `opus` alias (`claude-opus-5-5`) and again for `sonnet` (`claude-sonnet-5-5`). 0 tokens. No compaction ratio, loss,
  planted-loss count or reply format was measured.
- Seen with the real program: `rule_work.prepare` and `rule_writer.build` run with every folder temporary and the
  existing login (`apiKeySource` none), and the limit reply ends as `unavailable` with 0 tokens. The real
  `settings.json` size and time were the same before and after, and no real work folder was made.
- A throwaway `CLAUDE_CONFIG_DIR` is still not logged in, so the by-hand steps above cannot run without settings
  changes in the real folder.

## Second attempt (2026-12-30)

- The script below was run with the six fixture rules and every folder temporary. The first writer call was refused:
  HTTP 429, "You've hit your weekly limit · resets Jan 3, 2027 at 3pm (America/Los_Angeles)" (`claude` 2.1.346,
  `claude-opus-5-5`). The run stopped there. 0 tokens. **SC-005, SC-006 and SC-007 stay `unverified`.**

## Re-running the build after the reset (SC-005)

A scratch script, outside the repository: copy the six fixture rules to `<temp>/config/rules/`; call
`prepare({root, configDir, projectDir, sourcePath})` with all four temporary; set the script's own `HOME` to a temp
folder; call `build(dir, {program, env, cwd, configDir, over})` with `env` the untouched environment (real `HOME`, for
the login), `cwd` an empty folder and `over` holding the 2,000,000 token total. Point `program` at a wrapper that tees
the program's output to a file: `build` keeps neither the usage split nor the reply. Count planted losses from each
`judgement*.json` (source lines 3, 7, 12, 16, 18), and count a reviewer's verdicts apart from the program's `missing`.
Line 1 of a copy holds the source path, so a long temp path raises the ratio; report it with and without that line.
