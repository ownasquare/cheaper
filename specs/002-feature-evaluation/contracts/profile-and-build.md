# Contract: profile switch and local build

Covers FR-057 to FR-059, FR-063 to FR-067 and the profile side of FR-073. Entity: `FinishedWork`.

**What** is named above; **where** is the file named in each part; **how** is this file; the **acceptance criteria** are under "Must be tested".
**Who**, **when**, **why**, **current state**, the wording of the **requirements** and the **definition of done**: [spec.md](../spec.md).

**Corrected 2026-12-24** for newer decisions of the owner: switches for single features are for the paid plan only (spec.md, FR-059).

## Profile switch (lanes G and D, desktop, website)

**Store**: `features.json` gains two top-level keys, `profile_off` (bool) and `last_profile` (id). Older builds keep unknown keys unchanged, so
going back loses nothing.

| Request to `PUT /api/v1/features/profile` | Effect |
|---|---|
| `{"profile": "speed"}` | As today, and `last_profile` becomes `speed`, `profile_off` false |
| `{"enabled": false}` | The profile stops applying. `last_profile` stays |
| `{"enabled": true}` | Applies `last_profile`, or `balanced` when there is none |
| `{"profile": null}` | As today: forgets the choice, now also `last_profile`. No screen uses it any more |
| Both keys, or another type | 400, nothing written |

`GET /api/v1/features` adds to `profile`: `enabled` (bool), `last` (id or null), `switched_on` (how many features it switches on now), `why_none`
(text when that is 0), `not_fitting` (names of accepted features beyond the 12 a profile holds) and `by_hand` (names of features the user switched
on). Existing fields keep their meaning.

Changes apply to new conversations (`contracts/request-scope.md`). On the paid plan single switches set by hand still win over a profile, as today. They stay
on when the profile is off. On the free plan they can only hold a feature back (008 FR-098), so `by_hand` is empty there. The screen then names them, and names the one action that stops every feature at once: `cheaper resources --level 3`. It
says what that costs (`machine.md`, "Back-off").

**What a profile switches on**: features whose facts row says `measured_real_traffic`, at most 12. The row changes only through an accepted "keep"
(`scorecard.md`, "Output").

**Command**: `cheaper profile on`, `cheaper profile off`, `cheaper profile show`. Exit 0 when the state is already right.

**Screens** (dashboard and website): one switch labelled "Use a savings profile" above Speed, Balanced and Quality. Off: the three are dimmed by
colour tokens, not by transparency, and show the last choice. Under it one line: "Switches on N features. Changes apply to new conversations." With
`by_hand` not empty: "Still on, because you switched them on yourself: ...". With `not_fitting` not empty: "Kept, but over the limit of 12: ...". When
N is 0: "No feature has enough evidence yet, so nothing is switched on." The switch works by keyboard, has a name and a state for screen readers, and
shows an error and returns to its old place if saving fails.

**Desktop app**: its window shows the gateway's own dashboard (`main.js`, `loadURLWithToken(win.webContents, dashUrl(tab))`), so it gets the switch, the
resource view and the scorecard with the dashboard. The files in its `renderer/` folder are not loaded by any window; nothing is built there. What is
left to do is a test that this stays true, and a picture.

This builds on the switch committed in `wt/replay-features` (`e969f59f`, not merged on 2026-12-22). That switch sends `{"profile": null}`; the change
is to send `{"enabled": false}`. The command `cheaper profile clear` stays and keeps its meaning.

## Local build

| Command | Does |
|---|---|
| **`node scripts/local-build/up.mjs --root <folder>`** | The one command of FR-063: build, run and check, in this order, with the same options. Stops at the first that fails, and says which |
| `node scripts/local-build/build.mjs --root <folder> [--ref origin/dev] [--allow-behind]` | Makes three clean copies in one folder, installs and builds |
| `node scripts/local-build/run.mjs --root <folder>` | Starts all with their own home and ports, waits until healthy, prints addresses |
| `node scripts/local-build/check.mjs --root <folder>` | Compares identities and the finished-work list, writes the report |
| `node scripts/local-build/stop.mjs --root <folder>` | Stops everything it started, frees the ports; `--remove` deletes the folder |

**Build**

1. `<root>` must be on an external volume chosen by the caller and must not be inside a repository. The script holds no personal path.
2. Fetch each repository, then `git worktree add --detach <root>/<name> <ref>` for `cheaper-app`, `cheaper-desktop`, `cheaper-web`. The names
   matter: the desktop app depends on `file:../cheaper-app/cli`. The `cheaper-app` copy needs `cli/`, `scripts/`, `tests/` and
   `docs/local-build/`.
3. Without `--allow-behind`: stop if `<ref>` is not the remote's newest commit, or a given `--from <folder>` has local changes.
4. `cheaper-app`: `npm pack` in `cli/`, install that file under `<root>/sandbox/prefix`. This is what a user gets, not the source folder. The npm
   cache is inside `<root>` too.
5. `cheaper-desktop`: `npm ci`, then `npm run verify:bundle`. Packaging (`npm run dist:mac`) only with `--package`; it never publishes.
6. `cheaper-web`: `npm ci`. It is served locally with `npm run dev`. It is never deployed.
7. Write `<root>/build.json`: three commits, content identity, tool versions, warnings.

**Identity**: `build_info.js` gives `{version, commit, content}`; `content` is the same digest as the gateway's `code_sha` over the packaged
files. `cheaper version --json`, `/healthz`, the foot of the dashboard, the desktop About window and the website admin page show it. The website
may only call the two features routes of a local gateway (`admin_cors.py`), so it reads `code_sha` from `GET /api/v1/features`, and so does the
dashboard. Two builds with version 0.4.2 and different content are different.

**Run**: `HOME`, `CLAUDE_CONFIG_DIR` and every variable in `stores.json` point inside `<root>/sandbox`. Free ports. The desktop app runs with
`npm start`, its own user-data folder and `CHEAPER_SANDBOX=1`. That variable stops it from registering the `cheaper://` address and the login item,
which would otherwise change the user's own Mac. `CHEAPER_ADMIN_ORIGINS` of the sandbox gateway lists the local website. No Claude setting outside
`<root>` is read or written.

**Check**

1. All three report the same `cheaper-app` identity as `build.json`.
2. For each `FinishedWork`: its commit is an ancestor of the built commit, and its `proof` is found on the running surface (`route`: status and
   text; `command`: exit code and text; `text`: in the packed file; `element`: a visible element by role and name).
3. Pictures of the dashboard, desktop window and website admin page, for a person to look at.
4. Report `<root>/report.md`: one line per item, "there" or "missing" with thread and commit. Then every thread meant for this build that is not in
   it, with the reason, its owner and the next step. Exit 1 if a finished one is missing.

**The list** starts from every thread, branch and pull request that was meant for this build, in all three repositories: the recovery and alignment
records in `docs/`, remote branches with commits that `dev` does not hold, and open pull requests. Each gets one line with a `state`:

| `state` | Means | In the report |
|---|---|---|
| `landed` | On `dev`, with a proof that can be seen | Checked. Missing fails the build |
| `landed_not_visible` | On `dev`, nothing on a surface shows it | Named, with its commit |
| `unfinished` | Not on `dev`. It is finished and landed first; only if that cannot be done now does it stay here | Named with the reason, the owner and the next step |
| `dropped` | Replaced or no longer wanted | Named with the reason and who decided |

A line without reason, owner and next step in the last two states fails the list's own test. No thread is left out in silence.

## Must be tested

Profile: every row of the table; off, restart, on; hand-set switches survive and are named; thirteen kept features give twelve and one name; older
store files; both keys. Screens: keyboard, failed save, reload. Desktop: the window's address is the dashboard's. Build: `up` stops at the first
failure and leaves nothing half started; a behind copy, a changed copy, a missing item, an unfinished thread without a reason, a wrong identity, stop
with nothing left (ports, processes, files), the real home folder unchanged (listing before and after, names and times only), and no new `cheaper://`
handler or login item.
