# Review checklist: login and environment of an automatic model call (FR-027)

- **Reviewer:** Opus 5.6, 2026-12-30. **Reviewed:** `80bd7a49` as it stands at `8b6bb1a6`, `cli/src/rule_writer.js`.
- **Read against:** the program's pages on authentication, environment variables, settings, managed settings and the
  command line, and the federation reference, all read 2026-12-30.
- `probe` means run in a temporary home, `reading` means read only, `unverified` means neither.

- [x] E1 The variables a call is given (`PASSED`): can one of them choose an account or an address
  - No finding in the list itself (reading). Proxy and certificate variables are passed on by design. `CLAUDE_CONFIG_DIR` picks the
    same folder whose settings are read. A `claude` that is a script of the user's can set what it likes: `unverified`.
- [x] E2 The folder a call runs in: which settings files the program reads there
  - **High** (probe, real program 2.1.346, local server, invented values). A call runs in the system's temporary folder, and
    settings found there chose its address and token, `--safe-mode` or not. Shared with other users on Linux. Fixed:
    `--setting-sources user`; the same probe then sent nothing there.
- [x] E3 The names refused in a settings file (`OTHER_IN_SETTINGS`): which documented names are missing
  - **Medium** (reading). A list of names again: newer provider, sign-in and descriptor names were missing. Fixed: every
    `ANTHROPIC_*` name but the model and log ones, and the sign-in names of `CLAUDE_*`, `HOME` and another `CLAUDE_CONFIG_DIR`.
- [x] E4 Settings keys beside `env` and `apiKeyHelper`
  - **Medium** (reading). `customHeadersHelper`, `forceLoginGatewayUrl`, `forceLoginMethod: gateway` and `inferenceIdpOidc` were
    not looked at. Fixed.
- [x] E5 Managed settings: which sources exist and which are read
  - **Medium** (reading). One managed file of four sources was read. Fixed: `managed-settings.d/*.json`, the Mac's device
    profile, and `remote-settings.json` (name taken from the program, where it stands `unverified`: in the probe, without a
    login, the program did not apply it). Open: settings the server sends for the first time during a call.
- [x] E6 Anthropic profiles: an active federation profile (Fable F1, what stayed open)
  - **High** (probe, same setup). A federation profile, as `default` or made active, exchanged its token and sent the request
    with no login present; per the program's page it also ranks above a login. Fixed: refused, as is one that cannot be judged.
    Open for the owner: a `user_oauth` profile is let through. It is used once the login has ended and may belong to another
    organization, but the files do not tell the user's own sign-in from another tool's.
- [x] E7 Provider switches in the shell (`OTHER_IN_SHELL`)
  - **Low** (reading). Three switches of six. The call never got them; only the refusal was missing. Fixed.
- [x] E8 `isSet()`: values taken for "not set"
  - **Low** (probe of the function). A profile named `off`, `no` or `0` counted as not set. Fixed: only switches have off words.
- [x] E9 When it is asked: once a run, or before each call
  - **Medium** (reading). Asked once, before a run of up to 20 minutes. Fixed: before each call; the run ends `unfinished`, the
    written copy is kept.
- [x] E10 Fable F8: an uninstall beside an install by hand
  - Reading. Closed: the uninstall removes the install's mark before it asks for the lock, so whichever takes the lock second
    sees the other.
- [x] E11 Fable F8: an `off` typed during an install when an `off` was stored before
  - Reading. Closed: the store file is compared at the start and under the lock. Any write of the store in those seconds counts,
    since it does not say which switch was written.
- [x] E12 Tests and planted faults of `80bd7a49`: can each fail
  - Reading. Both tests can fail, and both faults stand in lines still there. Neither covered E2 to E9; `rule_login_env.test.js`
    and eight faults (E2 to E9 in `mutations.js`) do. The suites and the fault run were left to the separate runner.
