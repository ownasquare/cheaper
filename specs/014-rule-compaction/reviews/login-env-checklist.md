# Review checklist: login and environment of an automatic model call (FR-027)

- **Reviewer:** Opus 5.6, 2026-12-30. **Reviewed:** `80bd7a49` as it stands at `8b6bb1a6`, `cli/src/rule_writer.js`.
- **Read against:** the program's pages on authentication, environment variables, settings, managed settings and the
  command line, and the federation reference, all read 2026-12-30.
- `probe` means run in a temporary home, `reading` means read only, `unverified` means neither.

- [ ] E1 The variables a call is given (`PASSED`): can one of them choose an account or an address
- [ ] E2 The folder a call runs in: which settings files the program reads there
- [ ] E3 The names refused in a settings file (`OTHER_IN_SETTINGS`): which documented names are missing
- [ ] E4 Settings keys beside `env` and `apiKeyHelper`
- [ ] E5 Managed settings: which sources exist and which are read
- [ ] E6 Anthropic profiles: an active federation profile (Fable F1, what stayed open)
- [ ] E7 Provider switches in the shell (`OTHER_IN_SHELL`)
- [ ] E8 `isSet()`: values taken for "not set"
- [ ] E9 When it is asked: once a run, or before each call
- [ ] E10 Fable F8: an uninstall beside an install by hand
- [ ] E11 Fable F8: an `off` typed during an install when an `off` was stored before
- [ ] E12 Tests and planted faults of `80bd7a49`: can each fail
