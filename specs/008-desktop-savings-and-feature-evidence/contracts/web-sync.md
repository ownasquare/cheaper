# Contract draft: the account on the web, synced settings, reports on the web

**Owner of the final contract**: cheaper-web (board rule 3), as `docs/account/sync-contract-v1.md` and `.json` beside the account contract. This draft says what those files must hold.
Requirements: [../spec.md](../spec.md), FR-060 to FR-097. **Nothing here exists or is deployed.** Read on 2026-12-24 at cheaper-web `ae09fc9`, cheaper-desktop `6ce4aea`, cheaper-app `4d9df89b`.

## What is there today (read, not run)

| Piece | State |
|---|---|
| Account service `workers/account/`: sign-up, log-in, devices, delete account | Code and local tests. Not deployed; the address in the desktop app and CLI is empty |
| History sync: per day calls and tokens, no money, opt-in | Written in the service and in `cheaper-desktop/src/account/sync.js`. Never used, because no service runs |
| Settings sync | **Missing.** No table, route, page or client |
| Reports on the web | **Missing.** The account page says only how many days are stored |
| Web page with feature switches, `cheaper.app/admin.html` | Exists. It talks to a gateway on the same computer with a pasted token. It cannot work from a phone and knows no account |
| Where switches live on a computer | `~/.cheaper/features.json`, written only by the gateway. Dashboard, CLI and gateway all use it |
| Gateway and account | Kept apart on purpose: the gateway never sees an account token, and a test holds that |

## Parts

```text
phone or computer browser ── account pages (session cookie) ──┐
                                                              ▼
                                       account service (cheaper-web, own database)
                                                              ▲
                              sync agent (Node, one per computer; holds the device token)
                                                              │ loopback, local token
                                                              ▼
                     gateway ── ~/.cheaper/features.json ── dashboard in the desktop window, CLI
```

- **Sync agent**: one shared module in cheaper-app, `cli/src/account/sync/`. The desktop app runs it in its main process with its own token store. Without the desktop app, `cheaper gateway serve` runs it with the CLI's
  token store. A lock file lets only one run per computer.
- **The gateway stays without account knowledge.** The agent talks to it like any local client. All proof, plan and kill-switch checks stay in the gateway.
- **Pages** live in the account service at `account.cheaper.app`, never on `cheaper.app`, as the runbook already demands. No page of another site may call it (no CORS).

## S1. Synced settings

| Key | Values | Who may change it |
|---|---|---|
| `profile` | `speed`, `balanced`, `quality` | every account |
| `profile_on` | `true`, `false` (002 FR-057, FR-058) | every account |
| `feature:<id>` | `off`, `shadow`, `on`, or null for "follow the profile" | paid plan only |

**Never synced**: the switch that turns everything off (`CHEAPER_LAYERS_DISABLE`) and all environment variables, addresses, ports, tokens, spending limits, connection to Claude, menu bar choices. They belong to one computer.

### Routes for the agent (device token)

`GET /api/v1/settings?since=<rev>` answers `{ok, rev, changed, plan_allows_features, keys: {<key>: {value, edited_at, by}}}`. With nothing new: `{ok, rev, changed: false}`. `by` is a label the server makes, such as "Cheaper Desktop
on macOS" or "the website".

`POST /api/v1/settings`:

```json
{"schema": 1, "changes": [{"id": "chg_<22 random characters>", "key": "profile", "value": "speed", "edited_ago_s": 5400}]}
```

It answers per change: `applied`, `superseded` (with the value that stands), `plan_required`, `not_proven`, `unknown_feature` or `rejected`. At most 100 changes and 32 KB. The same `id` sent twice acts once.

`PUT /api/v1/settings/applied`: `{schema, rev, version, results: {<key>: "applied" | "not_proven" | "not_in_this_version" | "kill_switch" | "environment" | "plan_required"}}`. The page shows this per computer.

### Which change wins

1. Each key is decided alone. A change to one feature on the web and to another on the desktop both stay.
2. For one key the **later edit** wins, not the later arrival. The computer sends how long ago the user made the change; the server takes that from its own clock. So a wrong clock on the computer does not matter. The value is held
   between 0 and 90 days.
3. Two edits at the same second: the stored one stays.
4. Nobody loses a choice silently. The side that lost shows: "Changed on the website on Wednesday. Yours from Tuesday was replaced." with **Use mine**, which is a new edit.
5. A computer's own change acts on that computer at once, before any network. An answer that is older than a local edit not yet sent never overwrites it.
6. First sign-in: an account without settings takes this computer's. If the account has settings, they apply here, the earlier local ones are kept for 30 days, and the app offers **Restore this computer's settings**.

### On the computer

- `features.json` gains `edits: {<key>: {at, by}}`, written in the same atomic write as the change. Older gateways keep unknown keys, so a change they make has no time. The agent sees that the value differs from the last synced one
  and uses "now".
- New local routes, same rules as `PUT /api/v1/features/<id>`: `GET /api/v1/settings/local` (values, edit times, sequence number) and `PUT /api/v1/settings/local` (a batch from the agent, all in one write, `source=sync`, refused if the
  sequence number moved). A change with `source=sync` is not sent back, so there is no loop.
- Gateway stopped: the agent keeps the newest wanted state and applies it when the gateway answers. It never writes `features.json` itself.
- The agent asks every 60 seconds, every 5 minutes on battery, at once on wake, on network return, when the window opens and after a local change. After errors it waits longer, up to 15 minutes. No request in sleep.

### Three locks against switching on something unproven (007 FR-004)

1. The page offers `on` only for features whose released record allows it. The list comes from the gateway's registry at build time, copied with its digest like the brand registry.
2. The server refuses `on` for any other id: `not_proven`.
3. The gateway decides last, against its own proof file. A synced wish that it refuses is shown as "watching: not proven yet" and changes no request. **Only this lock counts for safety**; the other two are for clear messages.

A wish that was refused does not start acting by itself after an update. It is shown as "now possible" and needs a new press.

## S2. Reports on the web

### What is sent

`PUT /api/v1/reports/days`, by the agent, only when the user turned it on for that computer. The unit is one calendar day of that computer. A later version of a day replaces the earlier one as a whole.

```json
{"schema": 1, "computer_id": "cmp_…", "client": {"kind": "desktop", "version": "0.6.0"}, "catalog": {"digest": "…", "as_of": "2026-12-15"},
 "days": [{"day": "2026-12-24", "rev": 41, "calls": [], "features": [], "keys": []}]}
```

| Part | One row per | Fields |
|---|---|---|
| `calls` | hour, tool, chosen model and level, used model, sent level, basis | `calls`, `tokens_in`, `tokens_out`, `cache_read`, `cache_write`, `spent_u`, `chosen_u`, `saved_u`, `no_claim`, `failed` |
| `features` | hour, feature, state | `acted`, `could_act`, `tokens_saved`, `tokens_added`, `worth_lo_u`, `worth_hi_u`, `verdict` |
| `keys` | call | a short keyed mark, only to avoid counting twice (below) |

`_u` is an amount of money: millionths of a US dollar as a whole number; `saved_u` may be negative; null means "price unknown". Hour is 0 to 23 on the computer's clock.

**Never sent**: machine figures (waiting, CPU, memory, disk, processes; taken out on 2026-12-24, because the owner asked for savings, usage and reports only), prompts, answers, code, file or folder names, tool output, chat titles, chat ids, request ids, computer or user name, network address, API keys, single calls with their time to the second, routing reasons. Model ids not in Cheaper's
list and tools not in its registry are sent as `other`, because a private name can say who somebody works for.

The server checks exact keys and value lists and **refuses the whole request** if anything else is in it. It never strips and stores. This replaces the older history payload, which was never used: one switch, one consent, one store.

### What each text must say

Added 2026-12-24 after the privacy review (cheaper-web `docs/legal/2026-12-24-warrior-review.md`, actions 7 to 9): the privacy page said that sync sends no money amounts and counts per day, and the consent text left out the computer id, the
marks and the recovery history. The consent text and the privacy page name every row; the test of T060 fails when a field of S2 belongs to no row, or a row is missing from a text.

| Data | Fields |
|---|---|
| Counts of calls and tokens, by the hour | `calls` to `cache_write`, `no_claim`, `failed`, `day`, `hour`, `acted`, `could_act`, `tokens_saved`, `tokens_added` |
| **Amounts of money** | `spent_u`, `chosen_u`, `saved_u`, `worth_lo_u`, `worth_hi_u` |
| Which tool, model, reasoning level and feature, and Cheaper's verdict on the feature | the columns that name a row, `basis`, `state`, `verdict` |
| **Random computer id** | `computer_id` |
| **Keyed marks of calls**, only from the second computer on. They are made from the call's id and cannot be read back as that id | `keys` |
| Versions | `schema`, `rev`, `client`, `catalog` |

### Counting each call once

- **Two programs on one computer** (desktop and CLI): one random `computer_id`, made by the agent and kept in `~/.cheaper/account/computer.json`. It is not made from hardware. Same computer, same day: the higher `rev` stands.
- **The same chat files on two computers** (copied or synced folder): as soon as an account has two computers, each day carries `keys`: the first 64 bits of HMAC-SHA-256 over the call's stable id, with a random key that belongs to the account. The server
  keeps which computer counted which key first. If a day holds keys counted elsewhere, it is not stored; the answer lists them, and the agent sends the day again without those calls.
- When a computer's reports are deleted, its keys are freed and the other computers are asked to send those days again.
- **A copied computer** has the same `computer_id`. If two sign-ins of the same kind use one id, the app asks: "Was this computer copied from another? Set it up as new." Until answered, only the first one counts.
- Amounts of several computers are added within one basis, never across bases. The server never prices and never works out a saving.

### Freshness

Each computer shows one line: "MacBook: up to date, 14:05", "last update 14:05, 3 h ago: offline or asleep", "reports are off" or "needs sign-in". A total that contains an old part says so: "2 of 3 computers up to date". The agent sends a changed day at
most every 5 minutes, and at once when the page asks for **Refresh** (it sees the request at its next settings check: within 60 seconds, or 5 minutes on battery).

### Storage

| Rule | Value |
|---|---|
| Form | One encrypted block per account, computer and day (AES-256-GCM). Each account has its own key, wrapped by a secret of the service that is not in the database |
| Honest limit | The service can read the counts, because it has to show them. This is **not** end-to-end encryption, and no text may say so |
| Hourly detail | 90 days, then folded into days (`proposed`) |
| Days and keys | 13 months, then deleted (`proposed`) |
| Limits | 256 KB per request, 7 days per request, 10 computers per account |
| Delete | One computer, or everything, at once and without contact. Deleting the account deletes all of it |
| Deletion records | A restore of the database would bring deleted reports back. So **before** each deletion a record is written outside the database, with the service's `DELETIONS` records: `reports:<account id>` for all computers, `reports:<account id>:<computer id>` for **one**. It holds these random ids and the time, nothing else, for 31 days |
| After a restore | The hourly run applies the records again: it removes the `report_days` and `report_keys` of that account, or of that one computer, that the service received up to the time of the record. Later reports and other computers' reports stay. The operator turns `REPORTS_OPEN` off before a restore and on again only after that run, so deleted reports are never shown |
| Record cannot be written | The deletion fails with `unavailable`, nothing is deleted, and the page says so. If the deletion itself fails afterwards, the next run finishes it |
| Recovery history of the hosting provider | Up to 30 days (Cloudflare D1 Time Travel, as the privacy review read it on 2026-12-24). Both texts say so |
| Logs | No body, no email, no token, no `computer_id` |

### Consent

Shown by the app or CLI on that computer, after sign-in and only when the user opens "Reports on the web". Never preselected, never repeated by itself.

> **See your reports on the web and on your phone?**
> Cheaper will send to your Cheaper account, by the hour: how many calls and tokens, amounts of money (what they cost and what you saved), and which tool, model, reasoning level and feature, with our verdict on the feature. It will not send
> prompts, answers, code, file names or chat names.
> It also sends a random id for this computer and the versions of the app and price list. If you use two or more computers, it sends a scrambled mark for each call, so that no call is counted twice.
> Cheaper can read all of this. It is kept for 13 months, and you can delete it at any time. Deleted reports can stay in our host's recovery history for up to 30 days. If we ever restore it, your deletion is applied again.
> [See exactly what is sent] · **Not now** · **Turn on**

- "See exactly what is sent" shows the real first payload.
- Then: start from today (preselected) or include the last 90 days.
- The website can turn a computer's reports **off**, but never **on**.
- Turning off asks: delete what is stored (preselected) or keep it until it expires.
- The version of the consent text and the date are stored with the choice, on the computer and in the account. The Account page shows both per computer, with a link to that version of the text. Old versions are kept. New kinds of data need a new consent.

## S3. Pages (all in the account service)

| Page | Phone, first screen | Below, or one tap away |
|---|---|---|
| **Overview** | period, saved with basis, spent, tokens used, freshness line | saved per day; used models; computers |
| **Reports** | Chosen and used, as cards | savings by period, by tool, trend, by hour; export |
| **Features** | profile choice and on/off | paid plan: features that are on or did something, search, closed groups. Free plan: only the profiles (plan rule) |
| **Account** | email, plan, computers with state | reports switch per computer, consent text, delete, log out |

Same words, colours of gain and loss, `$—`, `<$0.01` and `~` rules as the dashboard (FR-008 to FR-011).

**What the web shows less than the desktop, and says so**: single calls (it shows hours), single chats, routing reasons, machine figures.

## S4. Sign-in and safety

- Pages: the existing session cookie, `Origin` check and log-in limits. Agent: the existing device token. A device token may read and write settings and write reports; it may **not** read reports, delete them or change the account.
- Both need a confirmed email address.
- "Sign out this device" stops its settings and reports within one check. Its settings on that computer stay as they are.
- Every query is bound to the account of the session or token, never to an id in the request.
- Each write has a limit per account and per network address. Pages send `no-store` and no third-party script.
- A stolen device token can change switches of that account until it is signed out. It cannot read a report. The Account page shows the last change and who made it.

## S5. Files in cheaper-web

Migration `0004_sync.sql` (`0003` is billing in 005): `settings_head`, `settings`, `settings_applied`, `computers`, `report_days`, `report_keys`, `report_keyring`. Sources: `settings.mjs`, `reports.mjs`, `report-crypto.mjs`, `page-overview.mjs`, `page-reports.mjs`,
`page-features.mjs`, `live.mjs`. New error codes: `plan_required` (403), `not_proven` (409), `sync_closed` (403). Today's drift test compares the whole route table with the account contract, so it must read both contract files. The page policy needs
`connect-src 'self'` for the refresh script.

Two service switches, both off at first: `SETTINGS_SYNC_OPEN` and `REPORTS_OPEN`. While one is off, its routes answer `sync_closed`, its pages are not linked and the app shows nothing about it.

## Not verified

Cost of the database at real size; whether the CLI's token store can be read without a prompt from a background process on macOS; behaviour of the hosting provider's recovery history in a real restore; whether every call has the same stable id on two computers (calls without a provider id use a
weaker one).
