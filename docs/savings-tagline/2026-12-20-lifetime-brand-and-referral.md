# Lifetime-only brand and the free-tier referral line (2026-12-20)

Branch `wt/tagline-referral`, based on `origin/dev` at `ea26118`.

## What changed

1. **Lifetime-only line carries the brand.** When a chat has no per-chat line, the emitter
   prints `Cheaper.app lifetime savings: …` instead of `Lifetime savings: …`. The per-chat
   combined line is unchanged (`Lifetime savings: …` after the per-chat text). The Stop hook
   accepts the line through its `Cheaper.app` brand token, so no hook file changed.
   Test: `cli/test/tagline.test.js`, "lifetime-only branch starts with …".

2. **Referral line, free tier only.** After the savings sentence and any See logs link, the
   emitter appends ` · Share Cheaper, unlock a paid-plan feature — cheaper.app/r/<code>`.
   It prints only when all of these hold:
   - lifetime savings >= $1;
   - `~/.cheaper/config.json` has `"tier": "free"` (a missing or unreadable config is not free);
   - no referral line was shown in the last 30 days (`shown_at` in `~/.cheaper/referral`);
   - the savings line exists (an empty tagline never gets an ask).

   The code is six random lowercase base-36 characters, created once and written to
   `~/.cheaper/referral` with mode 0600. If that file cannot be written, no line prints.

   Test: `cli/test/tagline_referral.test.js` (9 cases, including the paid, untiered,
   under-$1, honest-nothing, cooldown and persisted-code cases, and a byte-identical savings
   sentence check).

## Known gaps

- Nothing writes `tier` into `config.json` yet. Until an installer or the account module does,
  the line never prints. That is the fail-closed choice, not a bug.
- The line appears after the savings text and no See logs link when the gateway is not
  listening. The spec's "after See logs" placement is kept whenever the link exists.
- No `referral_upsell_shown` event is written to the ledger (spec §4.5 is a later consumer).
- A `--json` run also marks `shown_at`, since the segment is computed for `full`.
- The web route `cheaper.app/r/<code>` does not exist yet.

## Proof

- `node --test` over `tagline_referral.test.js`, `tagline.test.js`, `inject_tagline.test.js`
  and `tagline_install.test.js`: 72 pass, 0 fail (heavy-run, before the commit).
- Mutation check of the tier gate: not completed. The run was stopped and the file restored
  from a verified copy. Unverified.
