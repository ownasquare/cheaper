# Block handover (plugin 0.5.12)

**What:** switch `block_handover` (Features tab, or `CHEAPER_BLOCK_HANDOVER`), off by default. When on, the Claude
Code plugin tells the model to finish a block, write a brief under 2 KB to `~/.cheaper/handover/<title-slug>.md`,
start a fresh session with the same title that reads it, then archive the old session.

**Why:** owner, 2026-12-29: long-running sub-threads get dearer block after block because each turn re-sends the
history. Each new block should start in a clean chat with the same name, reading a short brief.

**How:** `BLOCK_RULE` in `cli/assets/plugin/hooks/thrift.js` is added to the SessionStart policy; a session already
running when the switch is turned on gets it once, at its next prompt. The registry row is in
`cli/assets/gateway/app/features.py` (client side). Spec: `specs/012-block-handover/spec.md`.

**Limits:** a hook cannot start or archive sessions, so nothing is enforced. A turn started by another session's
message may be refused a new session; the model then replies `HANDOVER <path>` and ends. A fresh session still loads
its system prompt and project instructions, so a handover after a very small block can cost about the same or more.
No saving is measured or recorded, which is why it is off by default.

**Affects:** `switches()` now returns `block_handover`; the Features payload has one more row.

**Tests:** `cli/test/block_handover.test.js`, `test_spend_notice_features.py`, `test_profiles_api.py` (fixture).

**State (2026-12-29):** on `origin/dev`. Node and gateway tests listed above, plus `stores`, `loss_policy_text` and
`test_stores_listed`, passed through heavy-run on FMP. Plugin 0.5.12 installed on the owner Mac and read back; the
installed CLI and gateway files carry the switch, and the running gateway was not restarted. Not verified: a real
handover in the desktop app, the switch in the three UIs, and any saving.
