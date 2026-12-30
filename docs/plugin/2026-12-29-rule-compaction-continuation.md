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
