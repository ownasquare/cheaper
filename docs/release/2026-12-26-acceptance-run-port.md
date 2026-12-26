# The clean-install acceptance run on `dev` (ported 2026-12-26)

## What this is

`tests/e2e/acceptance/` installs the packed CLI into a throwaway HOME, starts the gateway against a
recording upstream (never the real API), sends a known mix of six calls, and checks that the gateway,
`cheaper peek --tagline` and the dashboard the product opens all show the figures priced by hand from
`cli/assets/gateway/app/model_prices.json`. It runs in light and dark at desktop and mobile widths. It has its
own config (`acceptance.config.js`, specs named `*.accept.js`), so the default Playwright config and CI do not
run it.

## Why it is here

It was written on 2026-12-15 on `wt/dashboard-proof` (commits `8da0ef87`, `1460d5f0`) to answer "how do I know
Cheaper works from a clean install". It was never run, and when that branch's other work was ported (spec 001
recovery ports; the ledger `docs/alignment/2026-12-22-recovery-ledger.md` says "Not ported: its clean-install
acceptance run") this part was left behind. The old branch is cut from the pre-rewrite `dev`, so the files were
copied, not merged.

## What changed on `dev` (2026-12-26)

| Commit | Change |
|---|---|
| `2ea96baf` | Copy of the harness and `docs/release/2026-12-15-npm-readiness.md` from `wt/dashboard-proof` |
| `fffee928` | First call 120,000 to 90,000 tokens: `claude-haiku-5-5` has a long-context rate sheet above 100,000 and the spec refuses to hand-price a call it cannot stand behind |
| `16e0fa3b` | The recording upstream answers the front door's `GET /api/hello` as a `handshake`, the spec bounds it at two; teardown retries removal |
| `21fb1d1e` | The spec asserts `x-session-id` does NOT reach the provider (`app.py` `_FWD_EXACT`, "Deliberately absent"), not that it does |
| `ff7363bf` | The routing check lists every requested and served model when it fails |
| `a4df4bb7` | "Kept" is judged by catalog tier; the two `hard` calls must keep their tier; no call may cost more than the requested model |
| `c5d62b81`, `2416edc1` | Teardown waits for the gateway port and the upstream to stop, watches the sandbox path for 3 s for a late writer, removes what reappears, and throws if the sandbox is still there |

Files touched: `tests/e2e/acceptance/{global-setup,global-teardown,install-and-prove.accept,recording-upstream}.js`,
`docs/release/2026-12-15-npm-readiness.md`, this file.

## Observed behaviour of current `dev` that the run surfaced (read from the served models, not assumed)

| Requested | Served | Prompt |
|---|---|---|
| `claude-opus-5` | `claude-haiku-5-5` | "Say hi." |
| `claude-opus-5` | `claude-haiku-5-5` | "What is 2 + 2?" |
| `claude-opus-5` | `claude-opus-5-5` | lock-free queue proof and an auth audit (hard) |
| `claude-sonnet-5` | `claude-haiku-5-5` | "Rename this variable." |
| `claude-sonnet-5` | `claude-sonnet-5-5` | intermittent deadlock diagnosis (hard) |
| `claude-haiku-4-5` | `claude-haiku-5-5` | "Format this list." |

Hard work kept its tier and no call cost more than the model asked for. A request for `claude-opus-5` can be served
by a different, newer, cheaper model on the same tier. That is consistent with "never costs more", but **where it is
documented as intended was not found**; it is for the owner to confirm.

## Evidence (all through heavy-run, `--local`, on this Mac)

- Normal run at `c5d62b81` and again at `2416edc1` (the last test change): **9 passed, 15 skipped, exit 0** both times
  (24.6 s at `2416edc1`).
- `CHEAPER_ACCEPT_MUTATE=1` at the same two commits: **7 failed, 2 passed, 15 skipped**, exit 1 both times. The failures
  are the `/metrics` saving, the tagline line and the dashboard figures in all four projects.
- After the pair at `2416edc1`, no sandbox folder was left in the output folder. After the pair at `c5d62b81` one was
  (`home/.cheaper/run/runtime.json`, recreated by the front door after the removal); that is what `2416edc1` fixes.
- Earlier runs on the way (each failure was one assumption in the test being out of date): module not found (no
  Playwright install), a pricing refusal, two unexpected upstream requests, a missing session header, a model-id
  comparison, and one mobile dark-mode Logs timeout on a loaded machine that did not repeat (cause **unverified**).

## How to run it

```bash
export HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run
export NODE_PATH=/Volumes/General-Cache/cache/packages/cheaper-app-e2e/node_modules
/Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason "acceptance needs the python user-site and a local gateway" -- node /Volumes/General-Cache/cache/packages/cheaper-app-e2e/node_modules/@playwright/test/cli.js test -c tests/e2e/acceptance/acceptance.config.js
```

Run it from a checkout of `dev` (the worktree used here is removed). The dependency folder is a regenerable cache
(`npm install --prefix <folder> @playwright/test@1.60.0`); re-create it if the cache is swept.

## Not verified

Windows and Linux; Node 16 and 18; a published package (`npm publish` was not run); a real provider; the mobile
dark-mode Logs flake above; CI (the run is not wired into CI on purpose).
