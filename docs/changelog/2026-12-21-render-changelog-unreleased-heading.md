# `render-changelog.js` skips the `## Unreleased` section

2026-12-21. Files: `scripts/render-changelog.js`, `cli/test/render_changelog.test.js`.

## What changed

`scripts/render-changelog.js` renders `CHANGELOG.md` into the public page
`cheaper-web/web/changelog.html`. It now skips one heading by name, `## Unreleased`:
exactly that text, once, and only ahead of the first release. The section's notes are not
rendered. Every other heading that is not `## <semver> — <YYYY-MM-DD>` is still exit 2.

New failure messages, all exit 2: a second `## Unreleased` ("a second ... heading"), and an
`## Unreleased` after a release ("must come before the first release entry"). The generic
heading error now also names the one allowed exception.

## Why

`CHANGELOG.md` has carried `## Unreleased` since `db7be20` (2026-12-15). The renderer
required every `## ` heading to be a release heading, so from that commit on
`node scripts/render-changelog.js --check` exited 2 with `release heading does not match`,
and a check that always exits 2 cannot tell a stale page from a fresh one. The alignment
board recorded it as "fails identically before and after this lane, not ours" with no owner.

Evidence for the cause, observed on `origin/dev` at `9d021f4`, real `CHANGELOG.md` and the
real `cheaper-web/web/changelog.html` (via `--page`):

- Real file: exit 2, `CHANGELOG.md:10: release heading does not match ... ## Unreleased`.
- The same file with only the Unreleased section removed (a temp copy through
  `--changelog`): exit 0, `up to date ... (cheaper@0.4.2)`.

So the heading was the only thing wrong. The published page is already current and shows
no unreleased notes, so nothing on the site changes: the page rendered with and without the
section is byte-identical (a test asserts it). After the change the real check exits 0.

The strictness is deliberate and is kept: skipping an unrecognised heading would silently
drop a release from the public page, which looks the same as that release never having
existed. That is why the exception is by exact name, once, and positional.

## What it affects

- Only the script. No page, CHANGELOG or package file is edited. `cheaper-web` is untouched.
- Nothing calls the script from CI (`.github/workflows` has no reference), and it reads the
  sibling repository `../cheaper-web`, which a CI checkout does not have. In a worktree
  without that sibling the default `--page` path does not exist and the script exits 2 with
  `could not read changelog.html`; pass `--page <path>` there.
- `cli/package.json` `test` runs `node --test test/`, so the new test file runs with the
  rest of the CLI suite on Linux and Windows CI. It uses only temp files and the script's
  own `--changelog` and `--page` hooks.

## Tests

`cli/test/render_changelog.test.js`, 7 tests:

1. an Unreleased section is skipped, the page renders, the notes are absent, `--check` passes;
2. the page is byte-identical with and without the section;
3. a second `## Unreleased` is exit 2;
4. `## Unreleased` after a release is exit 2;
5. other bad headings (`## Notes`, `## unreleased`, `## Unreleased soon`, a hyphen instead
   of the em dash) are still exit 2;
6. a stale page is still exit 1 while an Unreleased section is present;
7. an Unreleased section with no release entry is still "no release entries found".

Run through heavy-run on `fmp-2022-1`. With the fix: 7 pass, 0 fail (run
`20261220T194451-4695`). Against the pre-fix script restored from `HEAD`: 6 fail, 1 pass
(run `20261220T194532-6253`); the one that passes is test 5, the guard that the strictness
was not weakened, which is meant to pass both ways. The fixed script was put back and a
`grep -c UNRELEASED_HEADING` read back 2.

## Not verified, and open

- Windows and Linux CI have not run this test file yet.
- Whether unreleased notes should ever appear on the public page is a product call. This
  change keeps today's behaviour (they do not); a "coming soon" section would be a separate
  change to the page's design.
