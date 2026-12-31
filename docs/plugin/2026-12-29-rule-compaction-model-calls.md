# Rule compaction: model calls and the watch (spec 014, T013)

Source: `cli/src/rule_writer.js`, `cli/src/rule_watch.js`, `cli/bin/cheaper.js`, `stores.json`.
Tests: `cli/test/rule_writer.test.js`, `cli/test/rule_watch.test.js`, `cli/test/rule_login_env.test.js` (stand-in `claude` in
`cli/test/helpers/rule_models.js`; temporary homes; no real model call).

## Why

The switch must keep rule files compacted without a command: new and changed files are found, two
runs of the user's own `claude` shorten and judge them, and the install of T004 loads what passed.
Until then the original loads in full.

## The calls (FR-006)

`-p --safe-mode --setting-sources user --tools "" --no-session-persistence --system-prompt ... --model ... --session-id <new>
--output-format stream-json --verbose --json-schema ...`, input on stdin, `CHEAPER_RULE_COMPACT_CHILD=1` in the
environment. The writer gets `writer.md`, `numbered.txt` and `word-for-word.json`; the reviewer gets
`reviewer.md` only. The program sets each run's id, model and the judged copy's digest. A second
reviewer runs only when something was put back after the first.

A call is void (not built) when there is no result line, it holds no object answer, or any assistant
message names another model than the one asked (or none does). A non-zero exit, an error reply or a
timeout (10 minutes) counts as the service being unavailable. A switch turned off ends the call's
process group.

The reply as the real program prints it (2.1.346 and 2.1.358, against a local stand-in model, T009):
the structured answer is `structured_output` of the result line, `usage` there is in `input_tokens` /
`output_tokens` form, and `modelUsage` is keyed by the model that was **asked for** even when the
response named another. Only the assistant messages of `stream-json` carry the response's model, so
the call uses that format. Until T009 the code read `modelUsage`, and an answer from another model
passed. The program has also stayed alive for 30 to more than 100 seconds after printing its result
(seen repeatedly in a new throwaway config folder; cause `unverified`), so 5 seconds after the result
line the call ends the program and keeps the answer. Before, it waited out the 10 minutes and dropped
a complete reply.

A build by hand inherits the user's environment as typed. An automatic run uses only the user's own claude login
(FR-027), see "Whose login a run by itself uses" below. No key is ever added.

## Whose login a run by itself uses (2026-12-30, max review)

- The call's environment holds only what finds the program and the stored login: `PATH`, `HOME`, `USER`, `LOGNAME`,
  `SHELL`, the temporary folder, `TERM`, the locale, `CLAUDE_CONFIG_DIR` (the stored login is keyed to it), the proxy
  variables and the certificate variables (`ownLoginEnv()` in `rule_writer.js`). Every other variable is left out, so a
  token or provider variable of a name nobody listed cannot choose the account. Before the Fable review three name
  families were left out, and a token variable of another family went with the call. A login that exists only as a
  variable, as on a build server, is left out too: the run ends as `unavailable`, waits and pays nothing.
- No call is made (`another_account`; `status` says why, naming the file and the key, never a value) when
  (`otherAccount()`):
  - the shell names another address or switches the provider;
  - a settings file gives `claude` another address, key, token, profile or provider in `env`. Of the `ANTHROPIC_*` names
    only those that choose a model or a log are let through, so a leftover provider variable stops automatic builds too;
  - a settings file has `apiKeyHelper`, `customHeadersHelper`, `forceLoginGatewayUrl`, `inferenceIdpOidc`, or
    `forceLoginMethod` set to `gateway`;
  - a federation profile is active in the user's Anthropic folder (`~/.config/anthropic`: the name in `active_config`, else
    `default`), or that profile cannot be judged: unreadable, another type, another address. Only those two files are read,
    never `credentials/`. The caller's `ANTHROPIC_PROFILE` and `ANTHROPIC_CONFIG_DIR` do not count: the call does not get them;
  - or one of these files cannot be read.
- The settings files asked: the user's, `remote-settings.json` beside it (what the account's server sent; the name is read
  from the program, not from its documentation), the managed file, `managed-settings.d/*.json` beside that, and on a Mac
  the device profile of the machine and of the user (read through `plutil`).
- It is asked before the run and again before each call. A setup that changed in between ends the run as `unfinished`: the
  written copy is kept and nothing more is paid.
- `--setting-sources user`: a call runs in the system's temporary folder, and the program applies a `.claude/settings.json`
  or `settings.local.json` it finds in its folder, with `--safe-mode` too. That folder can be shared with other users.
- Allowed as an address: none, the provider's, and `127.0.0.1` or `localhost` with a port that Cheaper recorded for
  its own gateway (`cheaper connect` writes that address into the settings file).
- `cheaper rules compact build` is not held back: typing it is the choice of that setup.
- Not closed: a `user_oauth` profile. It ranks below a login that works, but per the program's page a request can use it
  once that login has ended, and it can belong to another organization. The two files do not say whether the user's own
  sign-in or another tool wrote it, so refusing it would also stop users whose only sign-in it is. A sign-in at a company
  gateway made in the program itself is not seen either: it is kept with the credentials, which are not read.
- `unverified`: a login held in the system's key store, a sign-in that exists in the desktop app only, settings the server
  sends for the first time during a call, a `claude` on the `PATH` that is a script of the user's, and a Cheaper gateway
  that was itself configured to forward to another host. The proxy and certificate variables are passed on by design.
- Seen with the real program (2.1.346, invented values, throwaway homes, a local server, no way out): settings in the folder
  of a call sent the request to the other host, and with `--setting-sources user` did not; a federation profile, as
  `default` or made active, exchanged its token and sent the request to its own address; an `active_config` that names a
  missing profile used none.
- Seen with the real program (2.1.346 and 2.1.358, invented logins, throwaway homes, nothing left the machine): before
  the change a run started as the automatic one is made requests to the other host; after it, none.
- Tests: `rule_watch.test.js`, "another address or key" and "Cheaper's own gateway"; "no API key or token" and "no variable it does not
  need". `rule_login_env.test.js`: profiles, the other settings files and keys, a change during a run.

## The look and the run (FR-026 to FR-028)

- Started by `cheaper rules compact sync` (`--auto` keeps the hour between looks) and, detached and at
  most once an hour, after any other `cheaper` command except `rules` and `uninstall`. T007 adds the session start.
- Watched: user `CLAUDE.md`, user rules, the project's four files, and the user files of Codex, Grok,
  Pi, Copilot, Gemini and OpenCode. Project and harness files are reported only.
- A file is built when it can be swapped, is not installed at its present digest, has rested 10
  minutes, was not rejected or dropped at that digest, was not built in 24 hours and is not skipped.
- Automatic limits: 10,000 estimated tokens of swappable text, 300,000 tokens in 24 hours, one run at a
  time, 20 minutes; no further call once the day's total is reached (one call can end past it). Unavailable: wait 1, 4, then 24 hours, then pause 7 days.
- A call is started only while a whole call's time (10 minutes) is left of the run. A build that stops between two
  calls, for the run's time or the day's tokens, is `unfinished`: its work folder keeps the written copy and a mark, the
  run ends, and a later look goes on at the call that was not made. It does not count as the file's build of the day.
  Before the Fable review such a call was started and cut, and the writer was paid again at every look. Test:
  `rule_watch.test.js`, "pays the writer once".
- Before the first notice nothing is built (`noteNotice()` is T007's to call). The run comes a day
  after it, or at once if the user chose `on` (store or variable). A build or install by hand covers its own files
  and stores no `on`.
- A stored `off` with a set installed restores it; an entry removed by hand does too (`settle()`).
- `build` by hand ignores the floor, the waits and the day's limit, not the lock or the switch.
- `build` and `install` by hand are refused while the switch is off by a variable or the Quality profile (and `build`
  while it is off by choice), with how to switch it on. `install` removes a stored `off`, and is refused, keeping it, if
  the feature would still be off. Their last line says what happens to the other files (`byItself()`). Before the Fable
  review a command for one file stored `on` there, and every other file followed with no notice.
- An automatic install stores no choice, so the variable and the default keep deciding (FR-001).

State in `~/.cheaper/rule-compact/`: `watch.json` (stamps, digests, waits, skipped files), `runs.json`
(200 rows: path, digest, result, tokens, put-backs, sizes; no rule text), `watch.lock`.

## Not built here

- `status` does not yet show runs or skipped files: `report()` gives them (FR-028), `rule_compact.js`
  is not one of T013's files.
- Since built: a source that is deleted, gets `paths:` or is skipped is dropped from the set (`rule_compact.drop`), and
  the notice (T007) is shown by the plugin hook. `cheaper rules compact skip --undo <file>` takes a skip back; a run
  going on at that moment can write the skip again.
- A stored `off` that arrives during the install's self-check is undone by a restore afterwards; the
  self-check itself runs to its end.

## The plugin hook (T007)

`thrift.js` at `SessionStart` with source `startup`, only for the user (`systemMessage`), at most once a day:

- before the first run, when the switch is on and the user `CLAUDE.md` and rules that load hold 10,000 estimated tokens
  or more: the total and the largest files, when the first run comes, the settings file and keys, and the way to stop it.
  It starts `cheaper rules compact sync --auto --noticed`, and that command records the notice (`noteNotice()`). The hook
  cannot do it itself: an installed plugin has no CLI source beside it and writes only in its own data folder. Until a
  command has recorded it, the notice comes again the next day and nothing is looked at without it;
- after automatic runs: each file with bytes before and after or why not, and the tokens.

The look is started at most once an hour (`lookAt` in `watch.json`). When a diet run is due the hook adds `--compact`
(and `--noticed`) to it, so one session start starts one process. With a set loaded the look is started whatever the
switch says, by the hook and after a `cheaper` command, and the command does so before any notice too: it restores after
a stored `off` or with hooks switched off and finishes a stopped install, and it builds nothing while the switch or the
notice says no. Before the Fable review a set built by hand had no look, and `status` promised one. Tests:
`rule_watch.test.js`, "starts the look for a loaded set"; `rule_compact_hook.test.js`, "with the switch off a loaded set".
Nothing is started at a prompt or in a child of our own model calls. Not said in notices yet: files of other
harnesses (FR-020). The switch table of T007 covers the hook, the guard and the CLI; the Features listing
(`describe()`) got its `rule_compact` row in T008 (`test_rule_compact_feature.py`). Test: `cli/test/rule_compact_hook.test.js`.

### Proof and open points (T007, 2026-12-29, heavy-run)

- At `4a26ba17`: 526/526 in 30 files, the hook, watch, install, uninstall, diet, thrift and other callers' tests (run
  `20261229T161415-42994`).
- Planted faults: hourly stamp dropped, "one look an hour" red; look started without the first notice, 2 tests red (run
  `20261229T160440-77460`). Not shown red against the code before T007; the memory-total case pins behaviour that
  already existed.
- eslint is not installed in this checkout, so it was not run.
- Open for T008: an empty `CHEAPER_RULE_COMPACT` read as off in the guard; since T008 it counts as unset.
- Open: the hook counts files the CLI refuses (an `@` import, over 256 KB, a link, not the user's). Such a user gets the
  notice, nothing is built, and a look starts hourly.


## Four fixes after review (2026-12-30)

Tests: the last four cases of `cli/test/rule_watch.test.js`. Blind spots: `specs/014-rule-compaction/blind-spots.md`.

- FR-002: a run stopped by a profile, a variable, the kill switch or an unreadable store no longer stores `off` or
  restores. Only a stored `off` does.
- An uninstall during the install's self-check is no longer written over: a marker in `cheaper-rules/` has to still be
  there when the lock is taken (`rule_compact.js`, `install`).
- FR-020: on Windows the automatic run and `build` build nothing, and `status` says so. The plugin's first notice
  (`thrift.js`) was not changed for Windows.
- FR-027: calls of an automatic run do not get `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN` (widened the same day,
  see "Whose login a run by itself uses"). A build by hand does.

## Before a call is paid for (2026-12-30)

`build` and the automatic run ask `preflight()` of `rule_compact.js` first: the refusals that do not depend on the file
(platform, config folder, symlinks, the settings file, hooks switched off, the record, the kill switch, the feature
store). If one applies, no model call is made. Test: `rule_watch.test.js`, "nothing is paid for".

## Old work folders, the switch in `status`, a removed plugin (2026-12-30)

- A look, and every `cheaper` command but `rules` and `uninstall`, prunes the two temporary stores of
  `stores.json`: work folders after 14 days (per file; an emptied folder goes) and settings backups after 7 days,
  the newest of each kept. `runs.json`, `watch.json` and the lock are their own stores and stay.
- `cheaper rules compact status` prints `switch   on|off`, by the guard's rule.
- When the plugin was here and is gone (switched off in the settings, or missing from the plugin registry while the
  notice its hook showed proves it was here), the look after a command runs with `--no-build`: it still restores,
  drops and repairs a loaded set, and builds nothing. With no loaded set it is not started. `build` by hand works.

Limit: a plugin that was removed before it ever showed a notice, on a machine where the set came from a command, is
not recognised unless the settings still name it as switched off.

## Nothing is paid for that cannot be installed (max review M7, M11, 2026-12-30)

- The self-check and the check for a foreign file among the places run before the first call of a run. With an
  inconclusive self-check the run makes no call and lists `unchecked` once a day. `.DS_Store` is ignored.
- A work folder that passed for the file's present bytes and still passes the program's checks is installed by a later
  look without a call. A build by hand always writes a new copy.
- A call that is cut off or answers badly and has no usage line counts an estimate against the day's limit.
- A call that used its whole time is `too_slow`: that file rests for a day and the run goes on. No file starts with
  less time left in the run than one call may take (since the Fable review no call does, see "The look and the run").

Tests: `rule_watch.test.js`, `rule_writer.test.js`. Whether a large real file needs 10 minutes is `unverified`.

Correction (2026-12-30, found by the M4 test on its first run): the settings-file check did not match the plain name
`ANTHROPIC_BASE_URL`, only `ANTHROPIC_<NAME>_BASE_URL`. So an address set in `settings.json` or managed settings did
not stop an automatic run between the M4 commit and this one. It does now.

## A loaded source that can no longer have a copy (M17, 2026-12-30)

A source that gains an `@` import of an existing file, or passes 256 KB, leaves the set at the next look: its exclusion
and its place go, so the original loads again, alone. `cli/test/rule_compact_open.test.js` holds both cases.
