# `cheaper desktop` (alias `cheaper menubar`)

Ported 2026-12-22 from the old `wt/desktop-app` lane. It installs and launches the menu bar app
from the `cheaper-desktop` repository, from a local build only. Nothing is downloaded, and this
repository holds no desktop app of its own.

- Code: `cli/src/desktop.js`; test: `cli/test/desktop.test.js` (`--print` plan and parsing).
- Writes `~/.cheaper/desktop.json` (port, node path, CLI path). The app reads `port`;
  see `docs/desktop/2026-12-22-cli-launch-hand-off.md` in cheaper-desktop.
- `--autostart` passes `--login-item=on` to the app and registers the gateway's login entry
  through `cli/src/autostart.js`.
- The old lane's `--open` flag was dropped: the app opens its window on every start and ignores
  that flag.

Not verified: an install from a real build, the login item, and Windows.
