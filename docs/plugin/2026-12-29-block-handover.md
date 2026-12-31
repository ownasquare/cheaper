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
handover in the desktop app, the switch in the three UIs, and any saving. Later checks of the same day are under
Verification below.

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

**Later the same day, another session's probe** (its record, the 0.5.15 note at the end of this file; not repeated
here): a successor started and read its brief, and auto mode refused the self-archive. So a start can also succeed.
Item 1 above was run on 0.5.12, whose rule still said to archive.

### 3. Is it cheaper, and after how much history: measured inputs, break-even calculated, no saving observed

**Method.** A one-off Node script read every top-level transcript of the two projects on the owner Mac and printed
numbers only. Per reply (deduplicated by `message.id`, sidechains excluded):
`context = input_tokens + cache_read_input_tokens + cache_creation_input_tokens`, taken from the last `message`
entry of `usage.iterations` when present. The top-level usage of an advisor turn adds two passes together (seen:
430k for a 216k context). `long` means 100 replies or more; `last-20` is the median of a session's last 20 replies.

```
cheaper sessions 483 first-reply context med 257024 min 170896 of which read med 48739 write med 211234 input med 2
cheaper long 149 first med 261092 median-of-medians 512343 last-20 med 573350 max med 662018 compacted 69 1h share of writes 1.00
npe     sessions 234 first-reply context med 234998 min 143338 of which read med 40933 write med 190643 input med 2
npe     long 60 first med 241553 median-of-medians 411497 last-20 med 495169 max med 653742 compacted 46 1h share of writes 1.00
npe seats (12 longest, 452 to 996 replies): first 239k-242k, median 484k-658k, last-20 260k-924k, 1 or 2 compactions each
```

So a fresh NPE session starts at about **235k to 241k tokens**, about 191k of it newly written to the 1-hour cache.

**Break-even (calculated).** Multipliers of base input for Sonnet 5.6 and Opus 5.6, from the
[pricing page](https://platform.claude.com/docs/en/about-claude/pricing) on 2026-12-29: 1-hour cache write 2,
cache read 0.05. Let `F` = 241k (fresh context), `W` = 191k (its new write), `H` = the old session's context minus
`F`, and `k` = 4 old-session requests spent on the handover (assumed, not measured). The handover pays once the next
block takes more than `n = (40 x W + k x F) / H + k`, about `8.6M / H + 4` requests.

| history beyond a fresh start (H) | requests needed to pay back |
| --- | --- |
| 100k | 90 |
| 250k | 38 |
| 400k | 26 |
| 700k | 16 |

The other way round: a block of 25 requests needs `H` over about 410k, 50 needs 187k, 100 needs 90k. With a model
whose cache read is 0.1 the figure is about `4.8M / H + 4`. If the old session sat idle past its cache hour, staying
rewrites the whole context, and a fresh start is cheaper at once.

**Limits.** No handover was run, so no saving was observed. Requests per block were not measured. A first reply in
a resumed or forked transcript may include copied history. Compaction holds a long session below about 967k.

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

## Inside an agent (016 max review M16, 2026-12-30)

Claude Code runs the start hook again after a compaction, also inside an agent of the session; that event carries an
`agent_id`. Such an event now gets no block rule and leaves the session's record of having been told as it was, so the
rule still reaches the session at its next prompt. Before, the agent was told to start a new session and end, and the
session counted as told. Test: `block_handover.test.js`; planted faults in
`specs/016-script-runs-cheapest/reviews/mutations.js`. Not tried in a live session.
