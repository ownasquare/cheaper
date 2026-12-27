# The generated changelog page: one section per version

Date: 2026-12-26. Spec: `specs/009-ui-clutter-fixes` (FR-055), lane B, task T015.

## What changed

`scripts/render-changelog.js` renders `CHANGELOG.md` into the region between the two GENERATED markers of the
website's `changelog.html`. The page used to be 3,035 words with an `<h2>` per release and no way to fold them.
Each release is now:

```html
<details class="ver" id="0.4.2" open>
<summary><h2>0.4.2 <span class="verpill">current</span></h2> <span class="verdate">2026-08-19</span></summary>
<p class="lead">...</p>
<ul>...</ul>
</details>
```

- One `<details>` per version; **only the newest is open**; the version and its date are in the header.
- It works without script. The `<h2>` stays inside the `<summary>`, so the page keeps its heading outline.
- The id is the version, so a link to `#0.4.2` has a target. Opening a closed section for such a link is the
  page's own script (cheaper-web, task T034, `web/js/info.js`).
- `## Unreleased` is still left out, by name. The intro paragraph stays outside the sections. Escaping, the
  `cheaper@<version>` check against `cli/package.json`, and the exit codes (0, 1 stale, 2 unreadable) are unchanged.

## Why

The owner's complaint was about screens that show too much at once; the changelog was one of 34 places found in
the interface review (W7). Folding it needs markup the generator must write, because the page is regenerated and a
hand edit would be lost at the next release.

## What this does not do

The generator is **not** run against the website here. By default it writes to `../cheaper-web/web/changelog.html`,
which is a shared checkout on another branch; always pass `--page <path in your own worktree>`. The page's styles
for `.ver` and the script that opens a section for a link are lane C (T034), which runs
`node scripts/render-changelog.js --page <worktree>/web/changelog.html` and then `--check --page`. Until T034, the
published page is as before (the newest entry stays 0.4.2 until 005 T050).

## Files and proof

- `scripts/render-changelog.js` (source), `cli/test/render_changelog.test.js` (tests).
- New tests: four releases give four sections with exactly one open, the newest; the header of each holds its
  version and date; each release's text is in its own section and the order is kept; only the newest says
  "current"; opening another section by hand, or closing the newest, makes `--check` exit 1 and a rewrite
  restores the page; the Unreleased text is in no section. The existing tests (Unreleased skipped, strict headings,
  stale page, no release) are unchanged; the old assertion `<h2>VERSION` still holds.
- Affects: cheaper-web `web/changelog.html` (T034, T032 for neighbouring pages).
