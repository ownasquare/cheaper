# Feature toggles: the Features tab and `/api/v1/features`

Owner request, 2026-12-20 (voice): every feature that adds token savings should have an on/off control
in admin settings, on the desktop app and the web app. Labels: **observed** (a command was run and read),
**inferred**, **unverified**.

## What exists now

- `cli/assets/gateway/app/features.py`: a registry of the 10 token-saving features, and a small override
  store (`~/.cheaper/features.json`, mode 0600, replaced atomically, path overridable with
  `CHEAPER_FEATURES_FILE`). Pure: imports nothing from `app`, `router` or `store`; nothing on the routing
  decide path reads it.
- `layer_kit.py`: **one hook**. `layer_mode()`'s default environment is now `features.effective_env()`
  (the process environment with the overrides on top, falling back to the plain environment on any error).
  The "more" layers already read their mode on every request, so a switch changes the next request.
- `app.py`: `GET /api/v1/features` and `PUT /api/v1/features/{id}`, both token-gated; the PUT also
  needs the custom header `x-cheaper-admin: 1` (a custom header cannot be sent cross-origin without a CORS
  preflight this gateway never grants, so another origin cannot flip a switch with the dashboard cookie).
  Body `{"state": "off|shadow|on"}`, or `{"state": null}` to return to the environment.
- `dashboard.html`: a **Features** tab: one row per feature, grouped, a segmented control, an info popover
  (what it does, how well it is proven, its environment variable and doc), and "Use environment setting".
  The desktop app shows this page, so it gets the tab with no desktop change.

## What can be switched, and what cannot (observed in the code, not assumed)

| Feature | Switchable here | Why |
| --- | --- | --- |
| hoist, delta, budget, prefetch (off / shadow / on) | **yes, takes effect on the next request** | `layer_kit.layer_mode` reads its environment per request and the gateway calls it |
| cascade, decompose, pre_inject | no: "Not wired" | libraries with no caller in the gateway; a switch would do nothing |
| cascade, decompose, model_switch, multi_probe | no: "Not wired" | libraries with no caller in the gateway; a switch would do nothing |
| trim, terminate sentinel, Grok effort routing, Meta fallback (off / on) | no: "Needs restart" | read once at gateway start (`LAYER_TRIM_CFG`, `GROK_EFFORT_ROUTING`, the Meta gateway). Making one live means rebuilding its configuration per request in `app.py`, the decide-path owner's ground (board rule 1); not done here |
| any layer while `CHEAPER_LAYERS_DISABLE` is set | no: "Locked" | the environment kill switch always wins; an override cannot defeat it |

## Deliberately not decided here

- **Free versus paid.** The billing contract belongs to `cheaper-web` (board hard rule 3) and the desktop
  paid-tier branch is frozen. `tier` is `null` on every feature, the tab quotes no price, and a test
  asserts the pane contains none.
- **`cheaper-web`.** It is a static marketing site with no authenticated admin surface, so there is no page
  there to host a toggle. The only admin UI is the gateway dashboard, which the desktop app embeds. A web
  admin would need an account backend that does not exist yet (the pricing-spec thread owns that).
- **Who may change a switch.** Today any holder of the dashboard token plus the admin header. A separate
  admin token is an owner decision.
- **Defaults.** Every feature defaults off; whether a fresh install should start some in shadow is an
  owner decision. **Update 2026-12-22:** the Features tab now also carries a savings-profile radio group
  (Speed, Balanced, Quality) with Balanced selected by default. Selecting it is behaviour-neutral: the shipped
  evidence floor admits no layer, so every profile switches 0 features and every feature still defaults off. A
  profile sits below the environment and below every explicit choice made in this tab. See
  `2026-12-22-savings-profiles.md`.

## Evidence

- **observed:** `test_features.py` (registry cannot drift from `layer_kit`, wiring, doc paths; override
  beats environment; kill switch and kill header win; bad store means no overrides; invalid entries
  dropped; private atomic file; concurrent writers; the hook never raises) and `test_features_api.py`
  (answered locally, token and admin header, refusals with codes, the next `layer_mode` and
  `/api/v1/layers` change): 104 passed with `test_auth.py`. 11 single-line mutations each turn a named test
  red (hook removed, kill switch defeatable, no admin header, restart-only and unwired features writable,
  invalid entries obeyed, world-readable file, bad JSON raising, listing ungated, hook raising, bad state
  accepted).
- **observed:** `html.test.js` 179 of 179, including 10 new Features-tab tests; 9 mutations of the tab
  code each turn a named test red. A first draft wiped the reason for a refused change on the re-read of
  the list; the test caught it and refusals now have their own alert element.
- **observed, in a real browser** (a throwaway HTTP front over the real app, isolated token and settings
  file, since this Mac's Python has no uvicorn): the Features tab renders with groups, switches and
  "Not wired" pills; clicking Shadow on hoist wrote the store (mode 0600), `/api/v1/layers` then reported
  `hoist: shadow`, "Use environment setting" returned it to Off; a PUT without the admin header was 403 and a
  PUT of `trim` was 409 `needs_restart`; the mobile (375 px) layout is readable. The test server and its
  token were deleted.
- **unverified:** the real Electron app; a real provider seeing a hoisted request; any measured saving
  (every layer's saving is an estimate or unmeasured, and the tab says so); CI on the PR; light theme; a
  Playwright spec for the tab (none was written).
