# Idle-thread advisor (2026-12-29)

**What:** `hooks/thrift.js` warns when a session is resumed or prompted after its prompt cache expired, and tells the model at session start to prefer a fresh thread or subagent over reloading an idle one. Switch: Features tab, "Idle-thread advisor" (`idle_thread_advisor`, on by default; `CHEAPER_IDLE_ADVISOR=off`). Spec: `specs/010-idle-thread-advisor/spec.md`.

**Why:** the older notice used a fixed 60 minutes (a 5-minute cache got no warning), appeared only after the prompt was sent, and had no switch.

**How:** the lifetime comes from `usage.cache_creation.ephemeral_1h_input_tokens` / `ephemeral_5m_input_tokens` in the transcript. Cache writes bill at 2x (1 h) or 1.25x (5 min) the input rate.

**Affects:** Claude Code plugin sessions only. It is in `features.CLIENT_SIDE`, so the gateway does not run or attribute it, and it is on by default under the owner exception in `docs/release/feature-exceptions.json`. `features.py` now shows a plain on/off feature's own default when nothing sets it. The thread line costs about 270 characters of context per session while on.

**Tests:** `cli/test/thrift_hooks.test.js`, `cli/assets/gateway/tests/test_features.py`, `test_features_api.py`.

**Not measured:** whether anyone follows the advice, or what it saves. Run `cheaper install plugin` to update an installed copy.
