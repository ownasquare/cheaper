# Reliability, storage and regression-gate fixes (2026-12-21)

Thread: reliability-gc (branch `claude/reliability-gc-2dc7cb`). Scope and gap ids come from the
readiness audit `gaps.md` (30 gaps, G01 to G30). Each section below says what changed, why,
what else it affects, the tests that prove it and what is still unverified. Evidence tags: **observed**
means I ran or read it at the commit named; **inferred** means not run.

Out of scope here and listed in the final report instead: owner decisions (signing and
notarisation, crash reporting, telemetry consent, hosted resources), the local learning model,
real model calls, spend, hosted deploys and `router.decide`.

## G23 - the gateway suite no longer reaches the real `~/.cheaper`

**What changed.** `cli/assets/gateway/tests/conftest.py` now redirects four more stores to the
scratch directory: `CHEAPER_CLUSTER_DB`, `CHEAPER_MEMORY_DB`, `CHEAPER_FEATURES_FILE` and
`CHEAPER_REWRITE_MEMO`. A new `tests/test_test_isolation.py` fails when a module builds a path under
the real home without being listed with its redirect.

**Why.** Observed at `bde2922`: `conftest.py` redirected five variables while ten modules build a
default path under `~/.cheaper`. A test that reaches the default `rewrite_memo`, `clusters.db` or
`memory.db` path can write the developer's real files (inferred from the code; I did not trace a
specific test). Another lane observed that a real `features.json` with a layer forced on makes
`test_layers_endpoint.py::test_the_body_shape_and_defaults` fail at `origin/dev`, and worked around it
by exporting `CHEAPER_FEATURES_FILE=/nonexistent` by hand.

**Affects.** Every gateway test run (the redirect is `setdefault`, so a caller that pins a variable
keeps its choice). No product code changed.

**Tests.** `tests/test_test_isolation.py`: three guards (every home-path module accounted for; every
listed variable points at scratch; every listed variable is read by its module).

## G01 - the event store is read and sealed in bounded pieces

**What changed.**
- `cli/src/peek/events.js::readSegment` streams a plain segment in chunks (4 MiB by default,
  `CHEAPER_SEGMENT_CHUNK_BYTES` overrides) and cuts it on the 0x0A byte; every line is decoded on its
  own. A gzip member is inflated into a Buffer and walked the same way. A line past 16 MiB is one `bad`
  line and is skipped. A read that fails part-way sets `unreadable` instead of returning a short month.
  The result object (`rows`, `bad`, `partialTail`, `futureSchema`, `bytes`, `unreadable`, `corrupt`) has the
  same meaning as before. `opts.gz` forces the gzip path for a file not named `.gz`.
- `cli/src/forget.js::sealTo` no longer joins the month into one string. `gzipChunks` cuts the rows into
  members of about 8 MiB (`CHEAPER_SEAL_CHUNK_BYTES` overrides) and appends them to the one file; the
  read-back before the unlink goes through `readSegment`. The syscall order the durability test pins
  (write, fsync file, rename, fsync directory, unlink) is unchanged.

**Why.** V8 refuses a string past 536,870,888 characters. The old reader decoded a whole file with
one `toString` outside any try block, and the old sealer built the whole month as one string, so a
segment past that size would fail in every report AND in `cheaper compact`, the tool that shrinks it
(inferred from the code and from the documented V8 cap; I did not build a 537 MB file). Observed on the
audited machine: the largest segment was 224 MB, 41.8% of the cap, with no sealed segments.

**Affects.** Every caller of `events.readAll` (savings, logs, reports, the tagline, import, forget) and
`compact`. Rows, counters and the sealed file format are unchanged for any input the old code could
read; concatenated gzip members inflate as one stream through `gunzipSync`.

**Tests.** `cli/test/segment_stream.test.js` (new): a decode cap stands in for the string ceiling (a
plain file and a `.gz` far past it read fully); chunk sizes 1 to 4 MiB give identical rows and counters
over a file with multi-byte characters, a CRLF row, a torn tail, two bad lines and a newer-schema row; an
over-long line costs one `bad` and the rows after it still read; a failing read is `unreadable`;
`gzipChunks` members inflate to the single-string text; `compact` seals a 120-row month with a cap on
each gzip call. The existing `compact.test.js`, `events.test.js` and `store.test.js` pin the unchanged
behaviour (corrupt seal, unreadable source, durability order, digest gate).

**Not verified.** A real segment past 512 MB (not built); peak heap of `compact` on a month of that size
(it still holds the month's rows in memory).

## G01 and G24 - the housekeeping that needs no human

**What changed.**
- New `cli/src/maintenance.js`. The supervised gateway (`gateway serve`, the process launchd and
  systemd run) now starts it two minutes after the gateway child is up and every hour after. A pass
  (1) trims a log past 5 MiB in place (copy to `<log>.1`, truncate; the gateway log and the autostart
  log) and (2) when a finished month still holds plain segments written by this install, spawns
  `node cheaper.js compact --json` as a separate low-priority process (`--max-old-space-size=4096`,
  nice 10), at most once a day after a clean run and once every six hours after a failed one. The
  outcome (counts only) goes to `~/.cheaper/maintenance.json` at mode 0600.
- `CHEAPER_AUTO_COMPACT=0` switches the automatic seal off. `cheaper maintenance` prints whether a pass
  is due and what the last one did; `cheaper maintenance --run` does one pass now and ignores the gap and
  the off switch (the entry for a machine that is not on autostart, for the desktop app and for cron).
- `cli/src/tool_diet.js`: each edit's timestamped backup of the user's Claude settings is now pruned to
  the newest 20 per file (it was one more file per edit, never removed).

**Why.** Observed on the audited machine: 448,152 KB of 460,772 KB in `~/.cheaper` was the event store,
six plain segments, no sealed one, and `compact` ran only when someone typed it. Compaction is lossless
(count, six token sums and an id digest are verified before a source is removed) and resumable after a
crash, so sealing is a change of format, not of retention. Raw events are still kept.

**Decision recorded, not made by the owner.** The automatic seal is ON by default for the supervised
gateway because the audit asked for storage that cleans itself. It is the one operation that unlinks
files, so `forget.js` documents that it must never be lazily triggered from a CLI run or a hook. This
pass is neither: it is a separate process started by the supervisor, with the hook flag stripped from its
environment. A machine that starts the gateway with plain `cheaper gateway start` leaves no supervisor
behind and relies on `cheaper maintenance --run` or `cheaper compact`.

**Affects.** `gateway.js` (`serve` only), `bin/cheaper.js` (one command and its help text),
`tool_diet.js` (`backup`), a new state file `~/.cheaper/maintenance.json`.

**Tests.** `cli/test/maintenance.test.js` (decision table; in-place rotation with a held O_APPEND
descriptor; an injected child gets the right argv, no hook flag, and its outcome is recorded; failures
retry after six hours; a still-open month and the off switch spawn nothing; a real compactor child seals
a scratch month and every event still reads back; one pass at a time; status), the two new `serve` tests
in `cli/test/gateway.test.js` (started with the gateway, stopped with it, and a broken module never stops
the gateway), `cli/test/tool_diet_backups.test.js`.

**Not verified.** In-place trimming assumes the process that writes the log opens it for append: the
systemd unit `autostart.js` writes uses `append:` (observed in the source) and the gateway child writes
through the supervisor's inherited descriptor, but I did not confirm that launchd opens `StandardOutPath`
with `O_APPEND`. If it does not, the file keeps a hole after the truncate and the next hourly pass copies
it again (wasteful, not harmful). No real launchd pass was run, and no real supervisor ran a pass; the
real compactor child ran only against a scratch store in the test.

**Not done.** Trimming `~/.cheaper/events/.hw` cursor files (817 small files, about 3 MB): deleting a
session's cursor changes how its next events are restated, and I could not prove that harmless. Deleting
rows from `metrics.db`: that is the user's cost ledger, so a retention window is the owner's call.

## G05 - uninstall no longer leaves Cheaper's text in other tools' files

**What changed.** `cli/src/uninstall.js`:
- A new `taglines` component (run by a plain `cheaper uninstall`, before the `cli` row) removes the
  savings-line block `cheaper taglines` wrote into Codex, Grok, Pi, Copilot, Gemini, OpenCode and Cursor.
  Only the block between Cheaper's own markers is removed; the user's text stays, and a file that held
  nothing but the block (so the installer created it) is deleted instead of left empty
  (`tagline_install.js::removeTarget`).
- `plugin` and `hook` remove the `<file>.bak` copies of the user's Claude settings and plugin registries
  that still name Cheaper, but only when the live file no longer mentions Cheaper and the copy does.
  `util.writeJSON` overwrites its `.bak` on every write, so the one left by the last write still carried
  the wiring just removed; the comment that called it "one-time" is corrected.
- The closing line of a non-purge uninstall now says what it kept, with sizes, in the form
  `~/.cheaper (<total>: events <n>, metrics.db <n>)`; it named only `metrics.db`, while the event store
  was 448,152 KB of the 460,772 KB folder on the audited machine.

**Why.** Observed in the source at `bde2922`: `uninstall.js` had no reference to the tagline installer,
and `cheaper taglines --remove` disappears with the CLI, so after an uninstall every chat in those seven
tools was still told to run `cheaper peek --tagline`. The desktop app's Uninstall button runs the plain
`cheaper uninstall` (reported by the audit, not re-read here).

**Affects.** `cheaper uninstall` and the desktop Uninstall button; `tagline_install.removeTarget` (also
used by `cheaper taglines --remove`, which now also deletes a file it empties); the README command table
gains the `maintenance` row the help text added.

**Tests.** `cli/test/uninstall_residue.test.js` (new): component order; all seven blocks removed with the
user's own Codex text kept and the file the installer created deleted; a scoped uninstall of another
component leaves the blocks; a stale `.bak` is removed while a user's own and an unprovable one are kept;
the kept-data line names the event store and sizes.

**Verified.** See "Verification" at the end of this file.

**Not done.** The Python packages `pip install -r requirements.txt` put into the user's interpreter are
not removed: they may be shared with the user's own projects, and `pip uninstall` of a shared package is
not a decision an uninstaller can make for them. The desktop app's own `pip --break-system-packages` call
is a separate gap (G06) in the desktop repo.

## G04 - an unreachable provider is a typed error, not a bare 500

**What changed.** `cli/assets/gateway/app/app.py::_forward` wraps both upstream calls (the streamed
`send` and the buffered `post`) and answers `httpx.HTTPError` (connection refused, DNS, TLS, a timeout, a
drop before the first response byte) through the new `_upstream_unavailable`: a JSON error
`{"type":"error","error":{"type":"api_error","message":...}}` with status 502 for a failed connection and 504
for a timeout (both 5xx, which the Anthropic and OpenAI SDKs retry), the `x-router-*` headers the caller
would have received, an `x-cheaper-upstream-error: connect|timeout` header, and one ledger row with that
status (counted, never priced, no token counts). The message names only the kind of failure and tells the
user how to bypass the gateway; the exception text, the upstream host and the caller's headers are never
echoed. One edit covers `/v1/messages`, `/v1/chat/completions` and the `x-router-bypass` raw path.

**Why.** Observed in the source at `bde2922`: `_forward` did `upstream = await _client.send(req, stream=True)`
with no `try`, so a connect error escaped the handler (inferred from the code that the harness then saw a
plain 500 with no body; I did not run it before the change). The Meta route already caught
`httpx.HTTPError` and degrades; the main path did not.

**Affects.** Every proxied call when the provider is down. `app.py` is shared with other lanes and this is
the only function touched; the decide path (`decide`, the model assignment, the handlers' routing) is not
edited. A mid-stream failure after the response has started cannot change its status and is unchanged.

**Tests.** `cli/assets/gateway/tests/test_upstream_failure.py` (new): streamed and buffered Messages calls,
a timeout, the OpenAI-shaped route and the bypass path all get the typed error with the right status and
header and no echoed secret; the ledger holds exactly one row with that status and no token counts; a
healthy upstream is untouched; the gateway answers 200 again the moment the upstream does.

**Correction, caught by the blast-radius run.** The first version (`77f4fca1`, already on `origin/dev`) made
`_forward` swallow the transport error for EVERY caller. `_forward_meta` reads that error: it marks the
provider failed and re-raises, so the quota fallback can decline and the caller keeps the original 429.
With the error swallowed the Meta fallback's own failure came back as a 502 and
`tests/test_app_meta_wiring.py::test_a_failing_fallback_costs_the_caller_nothing` failed on the branch and
passed at the control (FMP pytest, 20 failures on the branch against 26 at the control, that one the only
name unique to the branch). `_forward` now takes `fail_open=True`; `_forward_meta` passes `False` and sees
the exception exactly as before, and `test_upstream_failure.py` pins that. The branch was red on that one
test from `77f4fca1` until this fix.

**Not done / not claimed.** This does not make the user's harness survive a DEAD GATEWAY: nothing in the
codebase sets `ANTHROPIC_BASE_URL` (the user exports it), so when the gateway process itself is down the
harness still gets connection refused. The remedies are a supervised gateway (autostart, which restarts it)
and the bypass message above; an un-wire or health-checked launcher command is not built. What now
exists is detection: `cheaper doctor` (next section) fails when `ANTHROPIC_BASE_URL` in the current shell
points at a loopback port where no Cheaper gateway answers.

## G26 - `cheaper doctor`

**What changed.** New `cli/src/doctor.js` and the `cheaper doctor [--json] [--strict]` command (help
text and README row added; `bytesUnder` moved from `uninstall.js` to `util.js` so both use one copy). One
read-only report, each finding with the command that fixes it: build freshness (folded in from the
existing `freshness.report()` that `cheaper status` prints, so it is not a second opinion); whether
`ANTHROPIC_BASE_URL` / `OPENAI_BASE_URL` in this shell points at a loopback port where no Cheaper
gateway answers (a FAILURE: every call from a harness started in that shell fails), printed as host:port
only; how much `~/.cheaper` holds and how much of the event store is plain finished-month segments
waiting to be sealed; log sizes; the last automatic seal; and who can read the folder, the token, the
database, `peek.json` and `install.json`. Exit 1 on a failure, and on a warning with `--strict`.

**Why.** Observed: `grep doctor cli/src cli/bin` matched one comment in `gateway.js` that already told
people to run a command that did not exist, and nothing reported storage size, log size, file modes or a
base URL aimed at nothing.

**Affects.** A new command only; `cheaper status` is unchanged. It reads sizes, modes and counts and probes
the loopback gateway's `/healthz` identity route (the same probe `status` uses).

**Tests.** `cli/test/doctor.test.js` (new): the verdicts for known inputs (dead base URL FAIL, a squatter
that answers but is not ours FAIL, remote/unset/invalid URLs, stale and broken build states, plain
segments warn or info by threshold, oversized log, a 0644 token FAIL), the credentials in a base URL never
appear in the output, and a spy proves no token, database or event segment is opened (`peek.json` is parsed only to count
prompt-bearing keys, see "G07, second half").

## G07 - prompt snippets in `peek.json` are redacted, and the file is private

**What changed.** `cli/src/peek/scan.js::snippet` (the one-line prompt example the report carries) now
also passes through `stop_trippin.redact`, the credential redactor `stop-trippin scan` already uses (PEM,
JWT, vendor/cloud/SCM tokens, `password=...` style assignments, connection-string credentials, emails),
after the existing 28-character blob mask and before the 90-character cap. `cli/src/launch.js::refreshPeek`
writes `~/.cheaper/peek.json` with mode 0600 and tightens an older 0644 copy (the mode argument only
applies when a file is created).

**Why.** Observed in the source at `bde2922`: `snippet()` masked only 28+ character blobs, so a short
secret in a prompt was written verbatim, and both writers (`launch.js`, and `cheaper-desktop/main.js`
every 180 s) called `writeFileSync` with no mode. The gateway's `_harden_perms` tightens `peek.json` only
once, at gateway start.

**Affects.** The snippet text of an example, which is what `cheaper peek` and the desktop window print from the
live scan: credential-shaped text and emails now show as `[redacted-...]` there. (Corrected by the second half
below: this section first said the dashboard's peek panel shows the text. It does not; it reads each example's
route, saving, source and reason only.) Counts, dollars and everything else in the report are unchanged. The desktop
writer is a separate repo (see the desktop section).

**Tests.** `cli/test/peek_privacy.test.js` (new): short secrets, emails and vendor keys are redacted; long
blobs are still elided, prose is untouched, the 90-character cap holds; a fresh `peek.json` is 0600 and a
0644 one is tightened.

**Not done.** Dropping prompt text from the report altogether: the dashboard's examples list shows it, so
that is a product decision (it is also what the README means by "classifies prompt text only").

## G07, second half - `peek.json` keeps no prompt text

**What changed.** A new module, `cli/src/peek/persist.js`, is the one gate between a peek report and the file.
`forDisk` copies the report without every `text`, `prompt` and `snippet` key at any depth (the names emit.js
already refuses to send to analytics) and never mutates its input; `writeReport` writes that copy through a
0600 temp file renamed into place. `launch.js::refreshPeek` uses it, and so does `cheaper-desktop`'s
`refreshPeek` through its own mirror, `src/peek-disk.js`. For files an older build wrote:
`maintenance.runDue` (the supervised gateway's pass, and `cheaper maintenance --run`) calls `scrubFile`, which
strips a parseable file in place, leaves a clean one untouched, leaves an unparseable one modified in the last
minute alone (a writer may be mid-way) and deletes an older unparseable one (it is a regenerable cache and
cannot be proved clean). `cheaper doctor` reports `peek.json still holds N stored prompt snippet(s)` with the
fix. `uninstall` of the gateway component (so also a plain `cheaper uninstall`) removes `peek.json`; `--purge`
already removed the whole folder.

**Why.** Observed in the source at `a4232021`: `scan.js` puts `text: snippet(r.text)` on every example row,
`refreshPeek` in both repos serialised the report as it was, and `app.py`'s `/peek` serves the file to the
dashboard. The readers of an example's text are `render.js` (the terminal, from the live scan) and the desktop
window (from the `peek:scan` IPC, also live). `dashboard.html` reads `from`, `to`, `saved`, `source` and
`reason` only. So the file kept 90 characters of the user's prompt per example for nobody, while product copy
says Cheaper "classifies prompt text only". On the audited machine the file is 12,074 bytes (size only; it
was not opened).

**Decisions.** The snippet is removed, not hashed: no reader needs a hash, and an unsalted hash of a short
prompt can be guessed from a dictionary. `reason` stays: it is a fixed vocabulary from `classify.js`
(`simple/short request`, `moderate task signals: ...`, `auto-escalate: ...` plus signal names), not prompt
text. The live scan still carries `text`, so the terminal view and the desktop window are unchanged. The scrub
deletes an unparseable old file instead of keeping it: keeping a file that cannot be shown clean is the worse
failure, and the next refresh (every 2 to 3 minutes while the monitor or the desktop runs) rebuilds it.

**Affects.** `cheaper doctor` now opens `peek.json` (the only file it parses) to count keys; it prints the
count and never a value, and `doctor.test.js`'s "no token, database or segment is opened" test was narrowed to
say so. `cheaper maintenance --run --json` gains a `peek` object (`state`, `removed`). `cheaper peek --json`
still prints snippets to stdout: that is the user asking for the report, not persistence.

**Tests.** `cli/test/peek_no_prompt_on_disk.test.js` (new, 10 tests): the live scan carries the canary prompts
(so a clean file is not an empty scan); after `refreshPeek` neither canary appears in `peek.json`, in any
other file under `~/.cheaper`, or in any gzip member there, and the example rows keep `from`, `to`, `saved`,
`source`, `reason` and the totals; `forDisk` removes the keys at any depth and keeps `0`, `''`, `null` and
arrays; the maintenance pass strips an old 0644 file to 0600 with the other fields equal; a clean file keeps
its mtime; a missing file is not an error; a fresh corrupt file survives and an older one is deleted; doctor
warns with the count, the report never repeats the canary, and turns ok once stripped; uninstall of the
gateway removes the file; `--purge` removes the folder. Desktop: `scripts/test-peek-disk.js` (new) with the
same canary and a check that `main.js` writes through the module.

**Not done / not verified.** (1) A CLI or desktop build older than this change keeps writing snippets until it
is updated; a current CLI's maintenance pass strips what it left, but only while a current CLI runs it.
(2) The `--purge` and uninstall tests stub `autostart` because `autostart.disable` calls `launchctl bootout`
by a label that is global to the user, not to the test's HOME; the real deregistration path was not run.
(3) The canary walk covers what a refresh and a scan write into a sandbox `~/.cheaper`; it does not cover
`gateway.log`, `metrics.db` or the event store of a real gateway run. (4) Whether the audited machine's
`peek.json` holds snippets was not read (only its size was); the survey's "6 of 6 examples" is relayed.

## G15 and G22 (part) - what a layer costs is measured, and a slow one is switched off

**What changed.** New `cli/assets/gateway/app/layer_timing.py` (it imports nothing from the gateway: `layer_kit`
imports `layer_catalog`, which now imports it). `layer_catalog.call_layer`, the one door every catalog layer goes
through, times each call with `time.perf_counter`; `more_layers.apply_more` is wrapped so the whole stage is timed on
every request, layers on or off. Per name it keeps the call count, the mean, the p95 of the last 256, the max and how
many calls went over the budget. The budget is 200 ms (the figure `layer_kit.LATENCY_BUDGET_MS` already names;
`CHEAPER_LAYER_BUDGET_MS` overrides it). Three over-budget calls within a minute switch THAT layer off for five
minutes: `call_layer` hands the request on untouched (counted as `more.layer_budget_skip`), the same outcome as the layer
being off. `CHEAPER_LAYER_BREAKER=off` measures without ever switching a layer off; the whole-stage entry is never
switched off. New `GET /api/v1/layers/timing` (token-gated, read-only, next to `/api/v1/layers/net`) returns it.
`tests/conftest.py` resets the tally between tests.

**Why.** Observed in the source at `a4232021`: `layer_kit.timed()` and `LayerEvent.overhead_ms` existed and `apply_more`
never used them; `LATENCY_BUDGET_MS` was read in one module (`elision.py`); the "time saved" figures are a constant
table. So nothing could say what turning a layer on costs every request, and a layer that took a second was only
noticed by a user.

**What it does not do (open).** (1) It cannot interrupt a layer that is already running: the layers are plain
synchronous functions and Python cannot stop one, so a slow layer costs at most three slow requests, not none. Running
`apply_more` off the event loop would remove that and is not done here: it would run the layers' in-memory memos on
worker threads, and none of the layer modules was written for that, so it needs the owner of the request handler.
(2) The named stages inside `apply_more` (hoist, delta, budget, quota, and the rest) are not individually timed,
only the whole stage and the catalog layers; instrumenting each `try` block means a dozen hunks in the one function
every layer lane patches. (3) Nothing is persisted: the tally resets on restart, like the counters beside it, and
`overhead_ms` is not written to `layer_events` (a `metrics.py` migration), nor request duration or time to first
byte (a hook in `_forward`, the handler's ground). (4) `json.loads` and `json.dumps` of the body still run inline on
the event loop, as the audit found. A measurement of what they cost on a large body was not made.

**Affects.** `call_layer` gains a timing call and an early return for a tripped layer; every layer lane that calls
it (the whole catalog) now has its calls counted. With every layer off the added cost is one lock and a few
additions in `apply_more` per request; the figure was not measured.

**Tests.** `tests/test_layer_timing.py` (new, 15 tests): the default budget equals `layer_kit.LATENCY_BUDGET_MS`;
known answers for count, mean, p95 and max over 1..20 ms; the ring keeps 256 samples but every call is counted; three
strikes inside a minute switch a layer off for 300 s, it comes back at 300 s with its strikes forgotten, strikes more
than a minute apart do not add up, a layer under budget is never switched off, the breaker can be turned off, the
whole stage is never switched off, a bad budget value falls back; through `call_layer` with a fake clock: a layer is
timed under its module name, a layer that keeps breaking the budget is skipped (its `pre_forward` is not called) and
returns after the window, a layer that raises is still timed and still fails open, a fault in the timing never
reaches the request; `apply_more` records the whole stage with every layer off; the route is token-gated.

## G35 - a failed model discovery is remembered (superseded by patch A3 below; never applied)

**What it is.** `_account_model_map` in `app.py` asks the provider which models the caller's own credential can use, with
a 2 s timeout, and caches only a success. Observed in the source: the `except` leaves `available = None` and stores
nothing, so a caller whose credential cannot list models (an OAuth bearer that needs a beta header, a key with no list
permission) pays up to 2 s on every request. The patch, `docs/reliability/2026-12-21-g35-model-discovery-negative-cache.patch`,
remembers a failure (and an empty list, which is not an answer) for `CHEAPER_MODEL_DISCOVERY_FAIL_TTL` seconds (default 30;
0 restores today's behaviour), keeps a success for the full TTL as before, and bounds the table at 256 entries by dropping
expired ones first. `select_model_map` already treats `None` and an empty set the same (`if not available: return
defaults`), so the answer a caller gets is unchanged; only the repeat requests go.

**Why it is a patch.** The function sits in the router's request path and board rule 1 gives `decide` and its callers
one owner. The patch applies cleanly to this branch (`git apply --check`), carries its own test file
(`tests/test_model_discovery_negative_cache.py`, 8 tests: ten calls on a 401 make one discovery request; a transport error
the same; an expired failure is asked again; a success is kept for the full TTL; an empty list is kept briefly; a second
credential has its own discovery; TTL 0 is the old behaviour; the table stays bounded), and was run both ways. With the
patch on the six files that touch discovery (`test_app`, `test_app_meta_wiring`, `test_model_discovery`, the new file,
`test_no_account_in_gateway`, `test_upstream_failure`): 78 passed. Without it, on this branch: the 8 new tests fail and the
other 70 pass.

**Not done.** The audit's second suggestion, forwarding the beta headers or skipping discovery for OAuth callers, changes
which models a credential can see and was not attempted. The latency itself (an added 2 s per request) was read from the
code and not measured against a real provider.

## Patch A3 (spec 002 T018): model discovery off the request path

`docs/routing/app-seams-a3.patch`, **applied to `app.py` 2026-12-24** on the owner's yes (board, decision log). It
starts from the G35 patch above and replaces it: that one must not be applied.

| Case | Behaviour |
|---|---|
| Login is a subscription or unknown | No discovery. The installed defaults are used (FR-071) |
| First ask for a key | The discovery starts in the background; the request waits at most 40 ms, then uses the defaults |
| Another request while it runs | Waits for nothing |
| Success | Kept for `CHEAPER_MODEL_DISCOVERY_TTL` (300 s). When old, it is still used while it is asked for again |
| Failure or empty list | Remembered for `CHEAPER_MODEL_DISCOVERY_FAIL_TTL` (30 s; 0 switches it off). A list already known is kept |
| Table | At most 256 keys |

The background task runs in an empty context, so its `GET` ends no request's turn (`room.py`).

**What a user can notice.** A real provider seldom answers in 40 ms, so the first request for a key usually uses the
defaults: an account without the default model can get one provider error there. A login counts as a key only in the
forms `request_scope` knows (`sk-ant-api...`, or `sk-...` that is not `sk-ant-`), so providers whose keys look otherwise
are no longer asked. With `CHEAPER_MODEL_DISCOVERY_TTL=0` nothing is kept, so discovery seldom has an effect.

**Tests** (`test_model_discovery.py`; they skip on a tree without the patch. Three tests in `test_app.py` now log in
with a made-up API key): a provider that never answers costs the
first request under the 50 ms limit and the second nothing; a failure is asked once and again only after it expires,
without waiting; an old list outlives a failed refresh; the table is bounded; through the app, only a key leads to a
discovery and it runs outside the request's scope.

## G02 - a layer that costs more than it saves can now be flagged

**What changed.** New `cli/assets/gateway/app/net_report.py` and a token-gated, read-only
`GET /api/v1/layers/net` (`?since=` epoch seconds) in `app.py`, declared beside `/api/v1/layers` and
nowhere near the decide path. For each layer it joins the calls the layer fired on (`layer_events`, joined
to `decisions` by the provider request id, body-reported usage and a 2xx status only) against the calls
no layer touched, on the same model, and compares the cost per input token (cache reads, writes and
fresh input weighted by the model's own rates from the price catalog; nothing is hard-coded). The
excess, valued at the model's fresh input rate, is set against the dollars the layer booked as saved.
Verdicts: `net_negative_suspect` (enough calls on both sides and net below zero), `ok`,
`insufficient_data` (fewer than 30 applied or 30 untouched calls). Rows with no price, no usage report or a
failed call are left out and counted, never guessed. A layer that improves reuse is never credited negative
collateral.

**Why.** Observed in the source at `bde2922`: `record_layer_event` books only what a layer says it
saved (`tokens_avoided`, `dollars_avoided`) and clamps both at zero; its docstring says "Nothing here nets
that out", and `layer_catalog.py` says dropping tools "invalidates the whole cache". A layer that edits the
cached prefix could therefore show a positive saving while the provider bill rose, and nothing could notice.

**What it is not.** Observational: the two groups are not randomised, so a flag is a reason to switch that
layer to shadow and look, not proof; a shadow-mode event on an unchanged request dilutes a layer's group.
It does not stop a layer by itself (a self-disabling guard in `more_layers.apply_more` is the next step and
touches code other lanes own). Tokens and dollars are the ledger's own; no prompt text is read.

**Affects.** One new route and module. `layer_events` and `decisions` are read through a read-only
connection and never written (asserted).

**Tests.** `cli/assets/gateway/tests/test_net_report.py` (new): the arithmetic derived by hand in the file
header (collateral $1.3662 against $0.004 booked, net -$1.3622, relative cost 1.2475 against 0.109) and
asserted number by number; the baseline never contains a call a layer fired on; failed, estimated, unpriced
and unjoinable rows change nothing; `since` scopes both sides; an unreadable ledger is a reason, not an
exception; the ledger is not modified; the route is token-gated and passes `since` through.

**Not verified.** Real traffic: no measurement was run against the audited machine's ledger (the running
gateway there does not have the layer tables). The detector's thresholds (30 and 30 calls, 5 per model) are
a judgment, not a measurement.

## G10 (detection only) and G38 (rotation) - additions to `cheaper doctor` and `cheaper maintenance`

**What changed.** `doctor` now compares the gateway code in the staged CLI copy a login item runs
(`~/.cheaper/cli`) with the CLI executing the command, and warns with `cheaper install cli`, then
`cheaper gateway restart`, when they differ. `maintenance.logFiles` (used by the in-place trim and by doctor)
also names `desktop-gateway.log`, the file the desktop app's gateway now writes (cheaper-desktop, same date).

**Why.** The skeptic pass (`gaps-verified.md`, G10 REWRITTEN) found the root cause is a staged CLI that is only
refreshed when a newer CLI runs the `cli` install component, plus a version string that does not change when
400+ modules do (0.4.2 against old contents): `serve` comparing the gateway folder with the CLI's own assets
would compare old with old, and `cheaper status` is blind to it for the same reason. Comparing the staged copy
with the running CLI is the check that can see it.

**Not done (G10 proper).** A content-derived build id shown in `status`, `/healthz` and the desktop, and an
explicit `cheaper update` that refreshes the staged CLI, the gateway and restarts the supervised process. They
cross the desktop and the supervisor; this change only makes the condition visible, with the exact fix command.

**Tests.** `cli/test/doctor.test.js`: a differing staged copy warns with both commands; an identical one is ok;
no staged copy, or running the staged copy itself, is silent; the watched logs include `desktop-gateway.log`.

## Verification

Every run below went through `heavy-run.py` on the FMP with explicit paths (no whole suite, no Cypress). The
control is the same commit with the change reversed (or its parent) plus the new test files; failures are
compared by test name, never by count.

| Surface | Branch | Control | Control-only failures |
| --- | --- | --- | --- |
| G01 node blast radius (13 files) | 463 / 463 | 458 / 463 | the 5 new `segment_stream` tests |
| Housekeeping, gateway, tool_diet, autostart (12 files) | 350 / 351, the one failure was the README row check for `maintenance` (fixed in the G05 commit) | 324 / 344 | the new tests, plus watchdog tests that fail only in a sparse control |
| G05 uninstall (11 files) | 329 / 329 | 323 / 329 | the 4 new `uninstall_residue` tests, the README check, one watchdog test |
| G26 doctor (8 files) | 159 / 159 | 151 / 152 | `doctor.test.js` fails to load |
| G07 peek privacy (7 files) | 306 / 306 | 304 / 306 | the 2 new `peek_privacy` tests |
| G10 / G38 (8 files: doctor, maintenance, cli_help, gateway, tool_diet_backups, uninstall_residue, segment_stream, peek_privacy) | 127 / 127 | 124 / 127 | the 3 new doctor tests (staged copy differs, identical staged copy, desktop log watched) |
| G07 second half (15 files: `peek_no_prompt_on_disk`, `peek_privacy`, `doctor`, `maintenance`, `uninstall_residue`, `account-uninstall`, `autostart`, `freshness`, `install`, `tool_diet`, `html`, `cli_help`, `gateway`, `peek`, `tagline`) | 559 / 559 | 553 / 559 | 6 of the 10 new tests, the ones that exercise the wiring: no canary after a refresh, the whole-folder walk, the in-place scrub, a clean file left alone, the doctor count, uninstall removing the file (the module's own unit tests pass at the control because the module is copied in) |
| G07 second half, desktop (`ffda572`, merged as `3e47842`) | every script passes except `test-analytics`, `test-brand`, `test-account-removal` | the same three fail; `test-peek-disk.js` fails only its `main.js` wiring check | the wiring check |
| G15 and G22, gateway (45 files that import `more_layers`, `apply_more`, `layer_catalog` or `call_layer`, plus `test_app` and `test_test_isolation`), FMP, Python 3.9.6 | 77 failed, 3679 passed | 79 failed, 3673 passed, 4 errors | none only on the branch; control-only are 6 of the 15 new tests (4 setup errors because `layer_catalog.time` does not exist there, 2 failures). The 77 common failures are 42 in `test_b4_constants`, 16 in `test_expr_fold_layers`, 16 in `test_text_norm_layers`, 2 in `test_repeat_hoist_layers`, 1 in `test_nonllm_compress_seam`, identical by name on both sides; their cause on this interpreter was not investigated |
| G35 patch (6 files) | 78 passed with the patch | 8 failed, 70 passed on this branch without it | the 8 new tests |
| G25 and G36, desktop (`d927c34`) | every script passes except `test-analytics` and `test-brand` | the same two fail; `test-peek-refresh` and `test-gateway-external` fail with the new files copied into `origin/dev` | the two new scripts (the failing pair is the missing `node_modules/cheaper` link on the remote stage, read for `test-analytics` only) |
| Gateway pytest (76 files: G23, G04, G02 and every module they import) | 19 failed, 5984 passed, 1 skipped | 28 failed or errored, 5967 passed | isolation 1, `test_upstream_failure` 8, `test_net_report` (collection error); no name fails on the branch that passes at the control |
| Desktop `npm test` (cheaper-desktop, merge `0d1cff3`) | exit 0, all 13 scripts | `test-gateway-deps.js` and `test-gateway-log.js` stop with `Cannot find module` | the two new scripts |

The 19 gateway failures common to both sides are `test_app.py::test_gateway_lifespan_starts_catalog_refresh_without_blocking`,
two `test_repeat_hoist_layers.py` lambda-to-def tests and 16 `test_text_norm_layers.py` tests. They fail
identically at the control on the FMP's Python 3.9.6; that they also fail on the local interpreter is
**unverified**.

Two things that looked like failures and were not code: the desktop worktree was sparse and lacked
`.github/workflows`, so `check-workflows` reported "found no workflow files" and two `test-account-removal`
checks that run it failed; adding `.github` to the sparse folder list made all 13 desktop scripts pass. The
first gateway control run aborted on collection because `net_report` did not exist there, so it was rerun with
`--continue-on-collection-errors`.

**Not verified:** a real segment past 512 MB, launchd `O_APPEND` behaviour for the trimmed logs, the real
`~/.cheaper` of the audited machine (nothing on this machine was opened), and the local Python interpreter for
the 19 common gateway failures.
