# Local install of the current `origin/dev` on the owner's Mac (2026-12-26)

Two other sessions asked for "built, deployed and running locally". This records what was done, what was read back, what it
changed besides what was asked, and how to go back. No production deploy, npm publish or change to how Claude is routed.

## What the running gateway actually runs

Observed: `cheaper gateway start` and `cheaper gateway serve` start uvicorn with `--app-dir ~/.cheaper/gateway/app`
(`cli/src/gateway.js`, function `uvicornArgs`). The gateway therefore runs the **installed copy** under `~/.cheaper`, put there
by `cheaper install`, and not the files of the shared `cheaper-app` checkout. The checkout was only the working folder of the
running process (pid 53316 had it as its cwd, so someone started it by hand from there; the login agent
`com.beladed.cheaper.gateway` would use `~/.cheaper`). Fast-forwarding the checkout alone changes nothing that runs. The two
peer messages assumed the opposite; they were wrong on this point.

## What was done

| Step | Result |
| --- | --- |
| Source | a sparse worktree pinned to `origin/dev` `c9427553` (code identical to `247da5bb`; the commits between are docs) |
| Proof on that exact tree | `tests/e2e/acceptance` through heavy-run: 9 passed, 15 skipped by design, heavy-run exit 0 |
| Before | gateway pid 53316, `code_sha` `4439cb77cce47742`, catalog as of 2026-12-15 (108 models, 81 routable), `doctor` 0 failing, 2 warnings |
| Backup | code-only copy of `~/.cheaper/cli` and `~/.cheaper/gateway` in the session scratch folder (not kept in git; removed at cleanup) |
| Requirements | `requirements.txt` identical before and after, so no dependency install |
| Install | `cheaper install cli gateway` run from the pinned tree: writes `~/.cheaper/cli`, `~/.cheaper/gateway` and the `~/.local/bin/cheaper` shim |
| Restart | `cheaper gateway restart`: old pid stopped, new pid 17966 on port 8787 |
| After | `code_sha` `029c590fc233e997`, catalog as of 2026-12-24 (128 models, 54 routable, 74 quarantined), front door `engine_state` up, `provider_ok` true, `GET /dashboard` 200 (451,365 bytes, has the audit register and the basis line), `doctor` 0 failing, 4 warnings |

`cheaper --version` still prints 0.4.2 (the package version on `dev`).

## What the install changed besides the two components (not expected, found afterwards)

`cheaper install <components>` always continues into the "savings tagline" wiring for every harness it detects. It rewrote the
Cheaper block in `~/.codex/AGENTS.md`, `~/.grok/AGENTS.md`, `~/.copilot/AGENTS.md`, `~/.pi/AGENTS.md` and
`~/.cursor/rules/cheaper-tagline.mdc`. Each file holds one Cheaper block afterwards (counted), so nothing was duplicated. Whether
the text of those blocks changed from before is **unverified**: no copy was taken first. Claude Code's own files were not
touched by it. Undo with `cheaper taglines --remove`.
Lesson for the next person: read `install.js` past the component loop before saying what an install touches.

## Warnings after the install

- Two new `doctor` warnings: "Plugin (marketplace): stale" and "Plugin (Claude Code cache): stale" (fix offered by `doctor`:
  `cheaper install --all`). **Not run**: `--all` rewrites Claude Code's skill, agents and hook settings, which run in every
  Claude Code session. Left for the owner.
- The two older warnings remain (five plain-text month segments, six stored prompt snippets from an older build); `cheaper
  maintenance --run` does both. Not run, because it rewrites the 513 MB event store.
- `refresh_error: ValueError` in the catalog block was there before and after; its cause was not looked at.
- The routable count fell from 81 to 54 with the newer catalog (older model ids are listed as quarantined). Whether that is the
  intended effect of the 2026-12-24 catalog was not checked.

## Not verified

A real Claude conversation through the gateway (nothing is pointed at it: `ANTHROPIC_BASE_URL` points at the provider),
the login agent after a reboot, other harnesses' use of port 8787, the desktop app (none installed), Windows and Linux.

## Second install, the same evening (origin/dev `4f76fbbf`)

Reinstalled after the screen fixes of the day landed, so the running gateway serves them. Same procedure, same standing rule
(installing a local app needs no owner approval; nothing is published or deployed).

| Step | Result |
| --- | --- |
| Source | a sparse worktree at `origin/dev` `4f76fbbf` (page fixes `c125eab1`, terminal text `548aeac1`, `gateway status` health probe `1f45732c`) |
| Proof | GitHub's full Linux run on `f1379787` (page files identical to the tip): every step green, **Playwright included, for the first time**. On the tip's own run, the CLI and gateway pytest steps were green and Playwright was still running when the install started. |
| **Not run** | the clean-install acceptance proof (`tests/e2e/acceptance`): this Mac's heavy-run local lane was held by another project's job with 12 runs queued behind it, so it was not queued; the same exit-75 situation as earlier in the day. The two proofs above stand in for it, and they do not test an install into a throwaway HOME. |
| Before | pid 17966, `code_sha` `029c590fc233e997`, `doctor` 0 failing, 4 warnings; code-only backup of `~/.cheaper/cli` (16 MB) and `~/.cheaper/gateway` (13 MB) in the session scratch folder |
| Requirements | `requirements.txt` identical to the installed copy: no dependency install |
| Install | `cheaper install cli gateway`, exit 0; again it refreshed the savings-line block in the Codex, Grok, Copilot, PI and Cursor instruction files (undo: `cheaper taglines --remove`) |
| Restart | `cheaper gateway restart`: pid 17966 stopped, pid 61143 started on port 8787 |
| After | `code_sha` `9391c938ec8bf718`, catalog as of 2026-12-24 (128 models), `GET /dashboard` 200 (490,728 bytes) holding each of five strings that exist only in the new page (one of each), `GET /report` 200 (203,341 bytes), `gateway status` "running (pid 61143, port 8787)", `doctor` 0 failing, 4 warnings, 8 ok |

Not verified: the report page's own new sentences in the served bytes, a real Claude conversation through the gateway (nothing is
pointed at it), the login agent after a reboot, Windows and Linux. The two "Plugin stale" warnings remain; `cheaper install
--all` was not run.

## Rollback

The build installed before the second install (from `c9427553`) is kept as a code-only copy in the session scratch folder. It is
temporary and the only exact copy. The copy of the build before that one (built on 2026-12-23) was deleted when the session cleaned up. Without it,
reinstall a published version with `npx cheaper@0.4.2 install cli gateway`; that this equals the 2026-12-23 copy is
**unverified**. The install code only copies the two code folders (read in `install.js` and `clilink.js`); it does not open the
data stores. `~/.cheaper` grew from 536 MB to 540 MB between the two `doctor` runs, from writes after the restart whose cause was
not examined. No storage code changed between the two builds (only a comment and fixture edit, commit `915f9fa7`).
