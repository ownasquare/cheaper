# Plain words in the terminal

Date: 2026-12-26. Spec: `specs/009-ui-clutter-fixes` (FR-036, FR-040 to FR-043, FR-082, FR-089), lane B.
The sentences come from `cli/src/plain_reasons.js`; see `docs/ui/2026-12-26-plain-reasons.md` for how they are
made and checked. Display only: `--json`, CSV and files keep the raw text, byte for byte.

## `cheaper features` and `cheaper features explain <id>` (T013)

Files: `cli/src/attribution_render.js`, `cli/src/attribution_detail.js`. The command `cheaper attribution`
does not exist; these are the commands (`cheaper features`, `cheaper features explain`, `cheaper chats`).

| Was | Is |
|---|---|
| The verdict chip printed the code (`silent_inert`, `blocked_plumbing`, `never_on`) | The chip prints the title of the verdict's family: Contributing, Needs a decision, Fix first, Cannot be measured, Waiting for data, Off or not wired (or "warming up" before a verdict exists). `--verdict <code>` still takes the code. |
| `explain` printed `code (family)`, `action: turn_off`, `confidence: candidate`, `blocked by: min_days` | `Needs a decision [silent_inert] · what to do: turn it off · confidence: confirmed` and `held back by: too few days observed`. The code is printed once, in brackets, because `--verdict` takes it. Action, confidence and blockers are read from tables in `attribution_detail.js`; a value that is not in a table is printed with its underscores turned into spaces. |
| `explain` printed a line with trait, risk class and books, and the 27 limits of the verdict policy | Both are left out of the text and stay in `--json`. |
| `skipped by class: plumbing 143 · workload 0 · unclassified 0` and `top skip reasons: no_session (plumbing) 143` | One line: `stood down on: Cheaper could not use it on this kind of request 143 · Nothing in the request for it to work on 5 · Other reason 2`. The 98 codes of `skip_reasons.json` give four texts (plumbing, workload, error, and everything else); the counts of one class are added. The totals the gateway sends are used; an error stand-down, which the totals do not carry, is added from the top list. |
| `Left out of the ranking: id (overhead unmeasured)` made from the code with spaces | The five ranking codes read: no result to rank yet, its delay is not measured, it adds too much delay, its effect on answers is not measured, not readable. |
| The header named `instrumentation v1`; `ranked by: low_risk` | `(policy v1)`; `ranked by: low risk`. |
| `lab record ... positive control:` | `lab result ... lab check that the feature fires:` |

Feature ids keep their underscores because they are what one types. The test
`cli/test/plain_cli_output.test.js` reads all the output of rows of every shape and requires that no word with an
underscore is left apart from feature ids and that one bracket, and none of the words of spec FR-089.

Tests: `cli/test/attribution_render.test.js`, `attribution_cli.test.js`, `attribution.test.js` (updated to the
new words), `plain_cli_output.test.js` (new). The mutation script `cli/scripts/attribution_cli_mutation_check.js`
anchors on lines of `attribution_render.js` that were kept as they were.

## `cheaper logs`, `cheaper monitor` (T012) and the start messages (T014)

Not written yet; they follow in this page when those tasks land.
