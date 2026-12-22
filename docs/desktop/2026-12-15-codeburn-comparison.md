# Cheaper Bar vs CodeBurn — what we copy, what we skip (2026-12-15)

## First: Cheaper already has a desktop app, and that is where this work goes

The original brief said "Cheaper has none today". That was wrong.

- `../cheaper-desktop` (ownasquare/cheaper-desktop, v0.4.1) is an Electron tray app.
- It had no savings figure next to the clock and no popover.
- A duplicate app was briefly drafted in this repo (`desktop/`, "Cheaper Bar", commit
  `cd55db1`). The owner does not want two desktop apps, so it was removed in the next
  commit and never merged. Both commits stay in history.

**Decision (2026-12-15):** the menu bar features are built in **cheaper-desktop**
(branch `wt/tray-savings` there).

**What this repo keeps:** this comparison, and `cheaper desktop` / `cheaper menubar`,
which installs and launches cheaper-desktop's `Cheaper.app` from a local build.

**Endpoint:** the draft rolling-window endpoint `/api/v1/desktop/summary` was dropped
untested. The tray reads the existing `/api/v1/reports/periods`, and its popover offers
calendar periods (today, this week, this month) instead of rolling 7- and 30-day ones.

## CodeBurn, as read

The research was read-only (`gh api` and raw fetches of `getagentseal/codeburn`, latest
desktop-v0.9.29, 2026-12-14). I spot-checked three claims myself:

- `composeStatusTitle` and `SMAppService.mainApp.register()` are in
  `mac/Sources/CodeBurnMenubar/CodeBurnApp.swift`.
- `"electron": "^43.8.13"` is in `app/package.json`.

| Area | CodeBurn | Source read |
|---|---|---|
| macOS menu bar | Native Swift/SwiftUI with `NSStatusItem` and `NSPopover`. Flame icon followed by a monospaced-digit figure such as `$42.10`; `—` when there is no data | `mac/Sources/CodeBurnMenubar/CodeBurnApp.swift` |
| Refresh | 30 s with the popover open; 120–300 s idle depending on power | `RefreshCadence.swift` |
| Popover | Provider tabs, hero, period control (Today/7D/30D/Month/6M/Life), heatmap, activity, models, sparkline, findings; Retry and "Couldn't load" states | `Views/MenuBarContent.swift` |
| Windows/Linux tray | Tauri 2 with Rust and React | `windows/src-tauri/Cargo.toml` |
| Desktop app | Electron 43, React 19, Vite, custom SVG charts. Overview, Sessions, Spend, Models, Optimize, Compare, Periods, Plans, Plugins, Settings | `app/package.json`, `app/renderer/components/Sidebar.tsx` |
| Data | Clients shell out to the CLI (`codeburn status --format menubar-json`), or a resident `codeburn serve --stdio` | `docs/architecture.md`, `Data/ServeConnection.swift` |
| Install | `codeburn menubar` downloads the release, verifies the checksum, installs to `~/Applications` and launches | `README.md`, `docs/menubar.md` |
| Login item | `SMAppService` on macOS; an HKCU Run value on Windows | `CodeBurnApp.swift` |
| Packaging | electron-builder (dmg, zip, NSIS, AppX, AppImage, …) and electron-updater. macOS desktop is signed and notarized; Windows and Linux are unsigned | `app/package.json`, `app/DISTRIBUTION.md` |
| Extras | Budgets and quota alerts, currency picker, i18n, Capacity Dock, telemetry on by default | `SettingsView.swift`, README |

Not verified: the exact pixel layout, the contents of every window page, and whether
shipped binaries are always notarized.

## What we copy

| Feature | Why | Where in Cheaper Bar |
|---|---|---|
| Dollar figure next to the clock, monospaced digits, `—` when there is no figure | This is the core of the product, and an honest placeholder beats `$0.00` | cheaper-desktop `main.js` `refreshSavings`, `src/savings.js` `trayTitle` |
| Popover with hero figure, Today / This week / This month, sparkline, breakdowns, link to the full window | The brief asks for this, and it matches CodeBurn's layout | cheaper-desktop `renderer/popover.*`, `src/viewmodel.js` |
| Faster refresh while open, slower idle (15 s / 60 s) | Same idea as CodeBurn's cadence, and cheap | cheaper-desktop `main.js` `scheduleSavings` |
| Explicit error states with Retry | CodeBurn's "Couldn't load / Retry" | cheaper-desktop `renderer/popover.js` |
| Full window | Their Overview page | cheaper-desktop's existing window loads the gateway dashboard (Reports, Logs) |
| A CLI command that installs and launches the app | `codeburn menubar` | `cli/src/desktop.js` (`cheaper desktop` / `cheaper menubar`) |
| Login item through the OS | `SMAppService` / Run key | Electron `app.setLoginItemSettings` (the same OS mechanisms) |
| electron-builder dmg + NSIS, no chart library (hand-built SVG) | Matches their desktop app; fewer dependencies | cheaper-desktop `package.json` |

## What we skip, and why

| Feature | Why not (now) |
|---|---|
| Native Swift menu bar plus a separate Tauri tray | Three codebases for one popover. A single Electron app covers macOS and Windows (decision below). |
| Downloading the app from a release | Nothing is published (owner rule). `cheaper desktop` installs from a **local** build and says so. |
| Auto-update | No release feed exists, and an updater pointed at nothing is a liability. |
| Provider tabs, heatmap, sessions, PRs, optimize findings, plans/quota | Cheaper's job is routing savings. The gateway already has Reports/Logs; we link the full window rather than rebuild them. |
| Budgets, alerts, currency, i18n | Useful, but each needs a product decision on thresholds and rates. Listed as follow-ups. |
| Telemetry | Cheaper's promise is that usage stays on this machine. |
| Parsing session files in the app | The brief forbids computing figures in the app. Every number comes from the gateway's own fold. |

## Stack decision: Electron, not Tauri

| | Electron (chosen) | Tauri 2 |
|---|---|---|
| Toolchain on this Mac | Node only. Already in use in `cheaper-desktop` | Needs Rust and cargo plus a WebView2 story |
| Windows `.exe` built on macOS | electron-builder cross-builds NSIS with `signAndEditExecutable: false` (no wine) | Cross-compiling needs `cargo-xwin` or a Windows host; not practical here |
| End-to-end tests | Playwright `_electron` drives the real app, its windows **and** its Tray object | WebDriver via tauri-driver, which has no macOS support |
| Size | ~100 MB installers | ~10 MB |
| Precedent | `cheaper-desktop`, CodeBurn `app/` | CodeBurn `windows/` |

Size is Tauri's real win. Being able to build the Windows installer on this Mac and to
read back the tray title from a test decided it for Electron.
