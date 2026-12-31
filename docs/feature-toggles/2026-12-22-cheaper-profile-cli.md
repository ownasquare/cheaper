# `cheaper profile`: the savings profile from the terminal

Written 2026-12-22. Labels used below: **observed** (a command was run and its output read), **inferred** (reasoned, not run),
**unverified** (not checked). Companion to the savings profiles doc (`2026-12-22-savings-profiles.md` in this folder, written by the gateway thread and landing with
its change; it was not on `origin/dev` when this was written), which describes the gateway side (store, rule, API, dashboard control);
this file is only the CLI command. That doc lives in the same folder because the command is one
surface of that feature, and no `docs/cli` folder exists (CLI commands are documented beside their feature, for example
`docs/attribution/2026-12-21-cli.md` for `cheaper features`).

## What it does

```
cheaper profile [show] [--json]          the chosen profile, what each would switch on, what waits for evidence
cheaper profile speed|balanced|quality   apply one
cheaper profile on|off                   bring the last choice back, or stop using a profile (see the savings-profiles doc)
cheaper profile clear                    forget the choice (back to the default, nothing applied)
cheaper profile --help                   the help entry
```

- **show** (also the bare command) asks `GET /api/v1/features` and prints, from its top-level `profile` object:
  the selected profile's label (`selected.id` looked up in `options`), `status.text`, one row per option (label, `caption`, and
  `(N on, N waiting for evidence)` built from `on_total` and `waiting_total`; `N in shadow` only when `shadow_total` is above zero),
  one line naming the command when `status.action` is present (`Apply: cheaper profile balanced`, the id taken from the action),
  `N of your settings differ from this profile` when `held_total + outside_total` is above zero, then the server's `note`, and
  `Gateway notice: ...` when `error` is a non-empty string. The selected row starts with `*`. `--json` prints the raw `profile` object
  and nothing else.
- **apply** sends `PUT /api/v1/features/profile` with `{"profile": "<id>"}` and prints the server's new `profile.status.text`, then
  `switched on N, shadow N, released N` from `changed`. **clear** sends `{"profile": null}` and prints the new status text.
- The token travels in the `x-cheaper-token` header (from `cli/src/token.js`, so `CHEAPER_TOKEN_FILE` and `CHEAPER_PORT` are honoured as
  for every other command); a change also sends `x-cheaper-admin: 1`. The URL never carries the token and never has a query string.

**It computes nothing.** Every sentence and every number is the gateway's. A number is printed only when the server sent it; a key the
server did not send is skipped, never filled in; unknown keys are ignored. That keeps the three surfaces (dashboard, web admin, this
command) saying the same words. The two sentences the command does write itself are the structural words `on`, `waiting for evidence`,
`switched on`, `shadow`, `released`, and the failure sentences below. A grammatical change from the spec: the differ line says `1 of
your settings differs`, `N of your settings differ`.

Today (observed in the fixture, not on a live gateway) every profile switches 0 features, because none has been measured on real
traffic; the gateway says so in its own `note`, and so does the command, because it prints that note.

## Why it exists

The critic's finding: the CLI had no way to see or set a savings profile. `cheaper features` reads
`/api/v1/attribution/features`, the evidence ledger, which is a different route from `/api/v1/features` and carries no profile, so a
profile chosen in the dashboard (which is also the desktop app's control) was invisible from the terminal.

## Naming history, so nobody wires the wrong thing

- `cheaper features --profile` is **not** this. `cli/src/attribution_args.js` answers that flag with `--profile is now --rank-by
  value|speed|cost|low_risk: it only re-sorts the list and never changes a feature.` That message is unchanged, and a test in
  `cli/test/profile_cmd.test.js` pins it (exit 1, no request to the gateway).
- The word `speed` also appears in `--rank-by speed`. That only sorts the evidence list. `cheaper profile speed` changes state: it applies
  the Speed profile. They share a word and nothing else.

## Exit codes

| code | meaning |
|---|---|
| 0 | done (shown, applied or cleared) |
| 1 | the gateway could not do it: not running, wrong or stale token (401), 403, an older gateway, 500 `store_unwritable`, any other non-200 |
| 2 | the arguments were wrong (unknown option, stray argument, a name that is not one of the three, `--json` with apply or clear); usage is printed and **no request is sent** |

Exit 2 follows the brief for this command. The other subcommands that print usage exit 1 (observed: `gateway` in `cli_help.test.js`,
`tools` in `tool_diet.js`, `features` in `attribution_cli.test.js`), so this is the one place a usage error exits 2; a script can tell "I
typed it wrong" from "the gateway said no".

Failure sentences go to stderr (like `export`), so `show --json` never mixes a sentence into a pipe:

| situation | sentence (start) |
|---|---|
| gateway not running | `The gateway isn't answering on port N. Start it with: cheaper gateway start` (the project's own wording, `api.explain`) |
| 401, wrong or stale token | `The gateway rejected this request (missing or stale ~/.cheaper/dash.token). Fix with: cheaper gateway restart` (`api.explain`) |
| 403 | `The gateway refused this request (HTTP 403, <error>). Run: cheaper gateway restart, then try again.` |
| no `profile` key on GET, or 400 `bad_json` / 404 / 405 on PUT | `This gateway is too old for savings profiles; update Cheaper, then run: cheaper gateway restart` |
| 400 `bad_profile` | `The gateway did not accept that profile name. The names are: speed, balanced, quality.` |
| 500 `store_unwritable` | `The gateway could not save the choice: its settings file (~/.cheaper/features.json) is not writable, so nothing was changed. ...` |
| timeout | `The gateway did not answer in time. Try again in a moment.` |
| anything else | `The gateway answered HTTP N.` |

The `bad_json` reading is the gateway doc's: a gateway older than savings profiles answers the profile PUT with 400 `bad_json` and writes
nothing (the profile branch sits before the `state` check, and an older gateway has only the `state` check).

## Files

New: `cli/src/profile.js` (the command; PUT helper, argument parser, renderers), `cli/test/profile_cmd.test.js`,
`cli/test/fixtures/features_payload_profile.json` (a byte copy of the gateway's `tests/fixtures/features_payload_profile.json`, five states:
shipped_default, default, applied_exact, custom, paused; the gateway owner refreshes the original, so refresh this copy from it).
Edited: `cli/bin/cheaper.js` (one `case 'profile':` and one HELP entry; the head is `profile [command]` with the arguments on continuation
lines, because a `|` in an entry head makes every branch a command name for `cheaper <cmd> --help` and for the README-sync test),
`README.md` (the `profile` row in `## Commands`, required by `cli/test/cli_help.test.js`), `cli/test/cli_help.test.js` (one new test pinning
that `profile` is one documented command sitting between `chats` and `savings`). Not touched: `cli/src/attribution_args.js`,
`cli/src/peek/`, `CHANGELOG.md`, the gateway, `docs/alignment`.

Affects: `cheaper --help` and every `cheaper <cmd> --help` (the slice of HELP is derived, so each entry's text is unchanged),
the README commands table, and nothing at runtime for any other command.

## Tests

`cli/test/profile_cmd.test.js` starts a `node:http` stub gateway on an ephemeral port, serves the fixture states, enforces the token
(401) and the admin header (403) the way the real gateway does, records every request, and runs the real `bin/cheaper.js` as a child
process. It covers: show for each of the five states (the strings are read out of the fixture), a perturbed payload (totals that
differ from list lengths, a missing key, an unknown key, a sentinel status text), `--json`, apply for each of the three names (one PUT,
both headers, the exact body, no token in the URL), clear (`{"profile":null}`), a refused bad name with no request, an older gateway,
401 / 403 / `bad_profile` / `store_unwritable` / 500, a closed port, `features --profile` still printing the `--rank-by` message, and
`profile --help`.

See the evidence section at the end for what was run.

## Not verified

- **No real gateway was used.** Everything above was run against the stub. The real payload shapes come from the fixture and from reading
  `app.py` and `features.py` in the savings-profiles worktree; the gateway doc says the fixture will be refreshed, and `status.action`
  is an object (`{kind, label, profile}`) in the current fixture, which this command relies on only for `label` and `profile`.
- The 200 body of the PUT is not in the fixture; the stub builds `{profile, changed}` from the gateway doc's description.
- Windows and a real TTY were not exercised (the output has no colour codes at all, so `NO_COLOR` changes nothing).

## Follow-ups (not done here)

- `held` and `outside` list which of the user's settings differ and why; the command prints only their totals. A line per entry would
  need the exact wording from the server, which today has none.
- A `--json` form for apply and clear (it is refused with exit 2 today).
- `cheaper features` could print one line pointing at `cheaper profile` when a profile is chosen.
- The README row says exit 1 for an older gateway; the dashboard says "update Cheaper" in its own words. The three surfaces share the
  server's strings, but this one failure sentence is written per surface.

## Evidence: what was run (2026-12-22, all through `heavy-run --remote-only`, node 20 on the FMP host)

All runs were `node --test` on explicit files. Nothing was run against a real gateway.

- **Control, before any edit** (origin/dev `94eccd6a`): `cli/test/cli_help.test.js` and `cli/test/attribution_cli.test.js`: 29 tests,
  29 pass, 0 fail.
- **With the change, first run** (`profile_cmd`, `cli_help`, `attribution_cli`): 49 tests, 48 pass, 1 fail. The one failure was in my own new
  test: its sentinel text for an ignored key (`ignored`) collided with the sentinel text planted in `profile.error`
  (`store profile ignored: ...`). The fix was in the test (a distinct sentinel); the source was not changed.
- **With the change, second run** (ten files: `profile_cmd`, `cli_help`, `attribution_cli`, `account-bin`, `account-dashboard-gate`,
  `plugin_model_ids`, `tool_diet`, `tool_diet_backups`, `inject_tagline`, `autostart`): 204 tests, 204 pass, 0 fail. The derived list is
  every test file that spawns `bin/cheaper.js`, reads `README.md`, or asserts on the HELP text (found by `grep` over `cli/test`).
- **Red-green-red** on scratch copies (never the tree): the same test file in a copy of `bin/`, `src/` and the fixtures, one mutation per
  copy, run in one heavy-run job. The unmutated copy: 19 tests, 19 pass. Each mutant fails the named test(s), 18 or fewer pass:
  | mutation of `cli/src/profile.js` | tests that went red |
  |---|---|
  | (a1) the `on` count read from `options[i].on.length` instead of `on_total` | `show prints the server's numbers, not counts of its lists, and skips a key it was not sent` |
  | (a2) the differ count read from the lengths of `held` and `outside` instead of `held_total` and `outside_total` | the same test |
  | (b) the `x-cheaper-admin: 1` header removed | six: `apply speed, balanced, quality: ONE PUT...`, `apply accepts a capitalised name...`, `apply prints only the changed counts...`, `clear sends {"profile": null}...`, `a 403, a bad_profile 400 and a store_unwritable 500...`, `a gateway older than savings profiles...` |
  | (c) the token appended to the PUT URL as `?token=` | `apply speed, balanced, quality: ONE PUT, both headers, the exact body, the token never in the URL` (the stub accepts a query string on purpose, so the exact-URL assertion is what fails; which assertion fired is inferred from the test's order, not printed) |
  | (d) the local check of the profile name removed | `a bad name, an unknown option or a stray argument is refused with usage, exit 2, and NO request`, `parseArgs: the whole argument table` |
  | (e) a missing `profile` key treated as an empty profile instead of "too old" | `a gateway older than savings profiles...` |
- The scratch copies were deleted before the commit; `git status` was empty afterwards.

Not run: the whole `cli/test` directory (by the blast-radius rule), Cypress and Playwright, and anything against a live gateway or the
desktop app.

