# Block handover (plugin 0.5.12)

**What:** switch `block_handover` (Features tab, or `CHEAPER_BLOCK_HANDOVER`), off by default. When on, the Claude
Code plugin tells the model to finish a block, write a brief under 2 KB to `~/.cheaper/handover/<title-slug>.md`,
start a fresh session with the same title that reads it, then tell you the old chat can be archived (0.5.15; 0.5.12
asked it to archive itself, which auto mode refused).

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

## Verification (2026-12-29, spec 012 open items)

### 1. Installed hook sends the rule: verified

Installed `thrift.js` of plugin 0.5.12, byte-identical to `cli/assets/plugin/hooks/thrift.js` (`cmp`). Each run used
a temporary `HOME`, `CHEAPER_HOOK_STATE` and `CHEAPER_FEATURES_FILE`, with `CHEAPER_BLOCK_HANDOVER` empty:

```
echo '<event json>' | CHEAPER_BLOCK_HANDOVER= HOME=<tmp> CHEAPER_HOOK_STATE=<tmp> CHEAPER_FEATURES_FILE=<tmp> node <installed>/hooks/thrift.js <event>
on   SessionStart     switch=on     exit=0 bytes=2728 handover_matches=1
off  SessionStart     switch=off    exit=0 bytes=2059 handover_matches=0
none SessionStart     switch=absent exit=0 bytes=2059 handover_matches=0
late SessionStart     switch=off    exit=0 bytes=2059 handover_matches=0
late UserPromptSubmit switch=on     exit=0 bytes=669  handover_matches=1
late UserPromptSubmit switch=on     exit=0 bytes=0    handover_matches=0
```

This proves the installed script emits the rule, not that the app shows it to the model. A store without
`"version":1` and `"overrides"` is silently read as off.

### 2. A real handover in the desktop app: not verified (blocked)

A probe brief was written to `~/.cheaper/handover/` (removed afterwards), then one `start_session` call was made
(`initiation: user_asked`, fresh context, no worktree, asked to read the brief, reply one line and archive itself).
It was made on a turn begun by another session's message. The app session's auto mode refused it:

```
Permission for this action was denied by the Claude Code auto mode classifier. Reason: [No rule named]
No rule or reason came with this block.
```

It was not retried another way. So none of these is shown: a start from such a turn (the refusal is auto mode's
check, not a turn-origin rule, and gives no reason), the new session appearing in the list, or a session archiving
itself. The `archive_session` tool description documents `"self"`; that is not a test. **What it means for the
switch:** in auto mode the start that `BLOCK_RULE` asks for can be refused, and the model then has to take the
`HANDOVER <path>` route.

### 4. The toggle shows in the Features UI: verified (gateway dashboard only)

The running gateway on port 8787 was left alone. A second one ran from the installed `~/.cheaper/gateway/app` files
on port 8873 with a temporary `HOME`, database, token and `CHEAPER_FEATURES_FILE`, then was stopped.

```
GET /api/v1/features -> 200; row {"id":"block_handover","title":"Block handover","state":"off","default":"off"}
```

In the built-in browser, the Features tab searched for "block handover" showed one row under Observation with
Off selected (screenshot inspected). Clicking On wrote `version 1, block_handover: on` to the temporary store. The
real `~/.cheaper/features.json` hash was the same before and after. The desktop and web UIs were not checked.

**0.5.15 (2026-12-29):** the chat no longer archives itself. The probe started a successor, which read its brief, and
auto mode refused the archive step. Now the old chat tells you it can be archived. Tests after merging dev: the handover,
tagline, loss-text and gateway feature tests pass; two hook tests fail identically on dev `a4d12cec` without this change
(`off with nothing on record ...` and `no network or write-outside code ...`, from the spec 013 merge).
