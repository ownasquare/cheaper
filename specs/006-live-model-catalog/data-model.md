# Data model and channel contract: live model catalog

**Spec**: [spec.md](./spec.md) | **Schema version**: 2 | **Date**: 2026-12-24

**The brief in short.** *Who*: the implementers and reviewers named in spec.md. *What* and *why*: installed copies learn new, retiring and retired models by themselves. *When*, *where*, *how*: [plan.md](./plan.md).
*Requirements, acceptance criteria, definition of done*: spec.md, in the sections of those names. *Current state*: research.md.

Ids and prices in the examples come from the pages in [research.md](./research.md), section 3. Fields not listed here are ignored by readers. The reader inside 0.5.0 has to live with every later list, so
read section 5, "What a reader does not know", before adding anything.

## 1. The document

| Field | Type | Rule |
|---|---|---|
| `schema_version` | integer | `2`. Any other value is refused |
| `revision` | integer | `YYYYMMDDNN`, always rising. The only thing that decides which document is newer. The publisher never uses a day later than today; a reader refuses one more than 2 days ahead of its clock |
| `as_of` | day | The oldest `vendors.*.checked_at` among tracked vendors. Stays a calendar day because the desktop account contract requires one |
| `published_at` | UTC timestamp | When this revision was built. Drives the "out of date" notice |
| `withdraws` | list of integers | Earlier revisions found to be bad. Shown to the user, and ends the hold of a user who went back from one of them (section 9) |
| `corrects` | list of `{id, field, why}` | Changes that alter the price of earlier days on purpose (FR-038) |
| `revokes` | list of key ids | Keys that count no longer. Section 9 |
| `addresses` | 0 to 3 `https` addresses, without query or login part | Where to look when the built-in address fails (FR-042) |
| `vendors` | object, by family | Section 2 |
| `models` | list, 1 to 2000 | Section 3 |
| `route_targets` | family → tier → id | As in schema 1, plus the rules in section 5. A tier may be left out: then nothing is chosen for it, and the caller's own model is used |
| `representative`, `route_candidates` | generated | Kept for existing consumers. Readers derive their own and never trust these |

## 2. A vendor

`label` (string), `tracked` (true when a collector reads its pages), `checked_at` (day of the last complete, successful read), `sources` (list of `https` URLs),
`id_prefixes` (0 to 20 literal lower-case strings of 3 to 32 letters, digits or `-`; never a pattern, so remote data cannot carry a costly expression; never the start of another vendor's prefix or id,
because an empty or short one would claim every unknown id for one vendor).

Which hosts count as a vendor's own is not in the document: it is `cli/catalog/official-hosts.json`, used by the build and the collector. A change to that file needs a review.

`id_prefixes` lets a new model line be recognised as, for example, Google's without a release. The built-in family rules run first; a prefix may add an id to a family
but not move an id from one family to another.

## 3. A model

Existing fields keep their meaning: `id`, `family`, `aliases`, `in`, `out`, `cacheRead`, `cacheWrite`, `cacheWrite1h`, `longContext`, `speed`, `routingEligible`.
A field with no value is left out. `null` is refused, in both runtimes.

| New or changed | Rule |
|---|---|
| `apiIds` | 0 to 20 exact ids the vendor's API accepts, when they differ from `id` (`mistral-large-2512`), dated versions included. Matched like aliases. The first one is what the gateway sends upstream when **Cheaper** chose the model; an id that the caller wrote goes out as written |
| `in`, `out` | Both absent when there is no official price (FR-036). Then `routingEligible` must be false and every cost is unknown, never zero |
| `cacheRead`, `cacheWrite`, `cacheWrite1h` | Absent only when the vendor's page was read and names no separate price: then the input price applies. Not read is not the same: that is `unknown`. A 1-hour write without `cacheWrite1h` has no price |
| `tier` | May be absent when nobody has judged it. Then `routingEligible` must be false |
| `tierBasis` | `reviewed` or `name_rule`. Needed when `tier` is present |
| **price sheet** | `{in, out, cacheRead?, cacheWrite?, cacheWrite1h?, longContext?, unknown?}`. The row itself, a window, `speed.fast` and each service tier are such sheets. `unknown` lists the parts whose price was not read (such as `cacheRead` on earlier days): a call that uses one has no price. Every number is the vendor's own. `build.js` writes out what a vendor states as a factor ("50 percent for batches"), so readers multiply nothing except `regionFactor` |
| `longContext` | `{over, in, out, cacheRead?, cacheWrite?, cacheWrite1h?}`, for the whole request. Today's reader works out its cache prices by ratio; that ends |
| `speed` | `{fast: price sheet}`. Absent: a fast call has no price |
| `serviceTiers` | `{batch?, flex?, priority?, …: price sheet}`. Absent: a call of that kind has no price. The fixed 0.5 and 1.8 of today go, and `flex` no longer counts as normal. `standard`, `default`, `auto` and nothing mean the row's own price |
| `offPeak` | `{in, out, cacheRead?, peak: {days: [1..7], hours: [[1,4],[6,10]]}, exceptDays?, knownUntil?}` in UTC. The row's own price is the **peak** price. `exceptDays` are public holidays from an official list, with evidence, never from memory; `knownUntil` is the last day that list covers. Later, a weekday call in peak hours has no price |
| `regionFactor` | `{us: 1.1}`, where the vendor states it as a factor. Applied last, when the call says so |
| `windows` | 0 to 12 dated price sheets, each `{from?, until?, …}`, not overlapping. Replaces the single `window`. On its days a window replaces **every** price block of the row, `speed`, `serviceTiers`, `offPeak` and `regionFactor` included. What it leaves out is unknown on those days, not taken from the row |
| `servedAs` | `{id, from, billed}`. From that day the vendor answers with the other model. `billed` is true when the vendor says that it charges the other model's price; otherwise the row has no price from then on. `from` is never earlier than the first day the redirect was read, unless it is a correction |
| `priceNeeds` | 0 to 5 names of price rules that a reader must know to price this row. A reader that does not know one shows "price unknown". Empty for everything in this table |
| `purpose` | Section 6 |
| `lifecycle` | Section 4 |
| `capabilities` | Section 7 |
| `access` | `general` (default), `limited` (approved customers), `existing_customers` |
| `evidence` | 1 to 16 of `{field, url, read_at}`. `field` is one of `price` (the row's own sheet), `longContext`, `speed`, `serviceTiers`, `offPeak`, `regionFactor`, `windows`, `lifecycle`, `ids`, `purpose`, `capabilities`. Every price block in the row has its own entry. `url` is on the vendor's host list, or an archived copy whose inner address is |
| `unverified` | List of field names whose value has no official source. **Never a price**: a price without evidence is left out by the build, and the number stays in the source file's `note` |

### Which price applies to a call

One function per runtime, `priceFor(call)`, gives a figure with its page and day, or the reason why there is none. In this order:

1. An id that names a reseller (`openrouter:`): the reseller's own dated sheet, or `seller_not_priced`. Today the vendor's list price is used first; on 2026-12-24 that was 2.5 times the reseller's price for two Mistral models (research.md, F32).
   An id in a partner cloud's form (section 4): `seller_not_priced`.
2. No row, or no price in it: `no_official_price`. A name in `priceNeeds` that the reader does not know: `needs_newer_reader`.
3. `servedAs`, from its day on: the other row.
4. The window for the call's day; else the row's own blocks.
5. `speed` or service tier, when the call has one: that sheet, or `kind_not_priced`. Both at once: `kind_not_priced`.
6. Without either, `offPeak` by the time of the call. Only the day is known: `time_unknown`.
7. `longContext` of the sheet chosen, by all input tokens, cache reads and writes included.
8. A call for one region only: times `regionFactor`, or `kind_not_priced` when the row has none.

`resolveModel` / `resolve_model` keep the meaning that 21 other files rely on: **a row is returned only when it has a price**. Facts of a row without one (tier, vendor, lifecycle, purpose) come from a new function, `catalogRow` /
`catalog_row`.

## 4. Lifecycle

Stored facts, all optional: `announced_on`, `available_from`, `deprecated_on`, `retires_on`, `retires_on_kind` (`exact` or `earliest`), `not_before` (the vendor promises
no retirement before this day), `successor` (an id), `preview` (true or false), `withdrawn` (true when the row itself was a publishing mistake).

The **state** is worked out when read, for a given day. First match wins:

| State | When | Priced | Chosen automatically | A caller names it |
|---|---|---|---|---|
| `withdrawn` | `withdrawn` is true | no | no | passed through as an unknown model |
| `redirected` | `servedAs.from` is today or earlier | at the other model's price if the vendor says that it bills so, else unknown | no | passed through; history before `from` keeps the old price |
| `retired` | `retires_on` is today or earlier, kind `exact` | yes, for history | no | passed through, so the vendor's own error reaches the caller; a notice is recorded |
| `upcoming` | `available_from` is later than today, or `announced_on` with no `available_from` | if known | no | passed through |
| `deprecated` | `deprecated_on` is today or earlier, or `retires_on` is known | yes | only if approved, and not from `retires_on` onward, whatever its kind | works, with a notice giving date and successor |
| `preview` | `preview` is true | yes | only if approved | works |
| `current` | none of the above | yes | only if approved | works |

- The retirement day itself counts as retired.
- "Earliest possible" dates (Google) stop automatic choice on that day but do not claim that the model is gone.
- Anthropic calls its dates tentative, and says that a past date on a deprecated model means overdue, not gone. So the notice says "was due to retire on <day>", never "is gone", unless the provider's own list or answer says so.
- Dates and prices are for the vendor's own API. `partnerForm(id)` tells ids in the form of a partner cloud: `anthropic.` in front, with or without a region (`us.`, `apac.`, `us-gov.`, `global.`), an `@` version, or the
  ending `-v1:0`. For such an id Cheaper shows no retirement notice and no price, and leaves the request as it is. (Those sellers set their own; their regional endpoints cost 10% more.)
- One function per runtime, `lifecycleState(entry, day)`, and one shared table of cases.

### Who stands in for a target

`usableTargets(family, day, available)` gives tier → id. It is the **only** reader of `route_targets`; today at least eight places read them directly. `available` is the account's model list, or nothing when it is unknown.

1. The target itself, when its state allows automatic choice on that day and, if `available` is known, it is in it.
2. Else the approved, priced, usable rows of the same vendor and of the tier that the target's row has: `current` before `preview` before `deprecated`, then the cheapest first on the router's basket (`_RANK_BASKET`).
3. Else the tier is **left out** of the answer. Never `None`, never an empty text, never the unusable target.

A model counts as in `available` when its `id`, an alias or an API id is, in the readers' common spelling. The id sent to the provider is `apiIds[0]`, or the `id` when there is none. Operator pins win over all of this.
Until the router can take a map with a tier left out (tasks.md, T030), step 3 keeps the target, and nothing else may call this function.

## 5. Checks on a whole document

Both validators apply all of these, and give the same verdict on every file in the shared case folder.

1. Types, lengths and number ranges as today. `NaN`, `Infinity`, `null` and duplicate JSON keys are refused, and so is everything in the table below. Every text is printable: no control characters and no marks that turn
   the writing direction, because it is printed in terminals; `label` and `summary` hold no `<` or `>`.
2. No id, alias or API id belongs to two rows, compared in the readers' common spelling (vendor prefix, `-preview`, `-latest`, an eight-digit date and dots taken out). So a preview and its final version are one row. `servedAs.id` and `successor` name a
   row in the document, and `servedAs` does not chain.
3. Dates are real; `deprecated_on` ≤ `retires_on`; windows do not overlap.
4. A route target, where a tier has one, exists, has a price, is approved, is of the same family, matches its tier (today's "gap falls down, never up" exception stays), and is not `withdrawn` or
   `upcoming`. A target that is `retired` or `redirected` on `as_of` is a **warning** (`target_unusable`), not a refusal: otherwise one passed date would block every later revision for all vendors. Readers replace such a target
   by themselves (FR-015).
5. An approved row has a reviewed tier and a price.
6. Compared with the document in use: `revision` is higher and not more than 2 days ahead of the clock, and **no id, alias or API id has disappeared**. A mistake is marked `withdrawn`, not removed. An id may move to another row.
7. The same `revision` with different bytes is refused and reported: it means a publishing error or tampering.

Only the build (once tasks.md, T015, has switched the rule on) and the publisher (always) check these. An installed copy cannot judge them, and must not refuse a whole list over them: every price block has its evidence, on the vendor's host list;
the price of every earlier day is unchanged unless `corrects` names it; no word is unknown.

**Where the two JSON readers differ today, or both let something wrong through** (each line was run on 2026-12-24, Node 20 and Python 3.11). Each is a shared case:

| In the file | Node | Python | Both must |
|---|---|---|---|
| The same key twice | keeps the last | keeps the last | refuse. Python has `object_pairs_hook`; **Node has no hook**, so the checker scans the text for it |
| `1e400` | `Infinity` | `inf` | refuse |
| `2026122401.0` where a whole number is needed | whole | not whole | refuse |
| A whole number above 2^53 | rounded | exact | refuse |
| Bytes that are not UTF-8 | replaced in silence | an error | refuse: Node needs a decoder set to `fatal` |
| Half a character pair, `"\ud800"` | kept | kept | refuse |
| 100,000 nested lists | read | `RecursionError`, which is **not** a `ValueError` | refuse beyond 20 levels, and treat any error of the parser as a refusal |
| Length of a text with an emoji | counts 2 | counts 1 | count characters, not halves |

**What a reader does not know.** A reader refuses the document for a fault in a field it uses for money or for choosing a model. A word it does not know in `purpose`, `access`, `capabilities`, `evidence`, `sources` or as a name
in `speed` or `serviceTiers` is dropped and the rest is used. A name in `priceNeeds` that it does not know takes the price away from that row only. The publisher refuses all unknown words, and tries each document on every
published reader first (FR-025).

## 6. Purpose

`{summary, bestFor}`. `summary`: at most 140 characters, in our own words, not the vendor's. `bestFor`: 1 to 4 of `deep_reasoning`, `agentic_coding`, `general`, `high_volume`,
`fast`, `long_context`, `vision`, `security_research`, `chat`. Both rest on an `evidence` entry. A claim that only the vendor makes is worded as such or left out.

## 7. Capabilities

`contextTokens`, `maxOutputTokens`, `efforts` (ordered list), `defaultEffort`, `cacheMinTokens`, `tools`, `vision` (true or false), `betas` (0 to 30 exact names of trial functions that the vendor's page lists for this model). Each is optional. **Absent means unknown**, and a feature
that needs an unknown value does nothing for that model. Spec 007 (FR-018) allows a swap only to a model that can do what the request uses, and counts unknown as cannot: so without `contextTokens`, `maxOutputTokens`, `efforts`,
`tools` and `betas` in the target's row there is no swap, whatever its record says.

`tokenFactor` (number): how many tokens the vendor says this model counts where its earlier models count one. Anthropic: about 1.3 from Claude 4.7 on. Absent means the vendor says nothing, and counts as 1. The router compares
`price × tokenFactor`; a swap between two factors makes no dollar claim (FR-039).

## 8. Example

```json
{
  "id": "mistral-large-3", "apiIds": ["mistral-large-2512"], "family": "mistral",
  "tier": "opus", "tierBasis": "reviewed", "in": 0.5, "out": 1.5, "routingEligible": false,
  "lifecycle": {"deprecated_on": "2026-10-31", "retires_on": "2027-04-30", "retires_on_kind": "exact", "successor": "mistral-large-4"},
  "evidence": [{"field": "price", "url": "https://docs.mistral.ai/inference/pricing.md", "read_at": "2026-12-24"},
               {"field": "lifecycle", "url": "https://docs.mistral.ai/models.md", "read_at": "2026-12-24"}]
}
```

(`routingEligible: false` here is an example, not a decision. Without its `price` entry, `in` and `out` would not be in the shipped row.)

## 9. Channel contract

**Address**: `https://raw.githubusercontent.com/ownasquare/cheaper/catalog/v2/catalog.signed.json`

**Envelope**, one file so that a cache can never pair new data with an old signature:

```json
{
  "envelope": 1,
  "payload": "<base64 of the exact document bytes>",
  "signatures": [{"kid": "cheaper-catalog-1", "alg": "RS256", "sig": "<base64>"}]
}
```

- `RS256` is RSA with PKCS#1 v1.5 and SHA-256. Keys are 3072 bits, exponent 65537. The signature is over the decoded payload bytes; nothing is re-serialised before checking.
- A reader accepts the file when at least one signature by a key it holds is valid. It ignores unknown `kid` values. The accepted `alg` is fixed in the code and never taken from the file. More than 4 signatures: `bad_envelope`.
- Python builds the full expected padded block and compares all of it. It does not parse the block out of the signature. It first refuses a signature that is not exactly 384 bytes or whose number is not below the modulus: Node
  refuses the signature plus the modulus, plain `pow` accepts it (run).
- Base64 is the standard alphabet with padding and nothing else, checked by a pattern before decoding. Node's decoder accepts line breaks, stray characters, the URL form and missing padding; Python's default skips stray characters (run).
- The envelope is read **before** anything is trusted. Any fault in reading it, of any error type, is `bad_envelope`.
- Packages carry the public halves of **two** keys: `cheaper-catalog-1`, in use, and `cheaper-catalog-2`, whose private half stays offline with the owner.
- **Ending a key**: a list that carries `revokes: ["cheaper-catalog-1"]` and is signed by key 2 makes the reader refuse key 1 from then on. The reader keeps that in `refresh-state.json`, and later lists repeat it. Key 1 can never end key 2;
  such a line is ignored and reported.
- `v2/catalog.json`, plain and readable, is published beside it for people. No program reads it. `state/sightings.json` on the same branch is the watch job's own memory (plan.md, Phase 4); no client reads it.
- A later incompatible schema gets its own folder, `v3/`. `v2/` keeps being published for at least 12 months after the first release that reads `v3/`.

**Request**: `GET`, headers `Accept: application/json`, `User-Agent: cheaper-catalog`, `Accept-Encoding: identity`. No query string, cookie, token, version, machine id or user data. At most 3 redirects, `https` only, the
same in both runtimes (today Node follows them and Python does not). A packed answer is refused, because a small one can unpack to more than any limit. 2 MB limit applied while reading. 5 s to connect and 10 s in all,
by one clock over the whole download. The gateway uses a client of its own, not the one that carries users' requests. Answer 429 counts as `http` and waits like any failure.

**Installed files** in `~/.cheaper/catalog/`, folder 0700, files 0600:

| File | Content |
|---|---|
| `current.json` | The signed envelope in use |
| `last-good.json` | The one before it |
| `refresh-state.json` | Last attempt, last success, next attempt, failure code, count of failures in a row, keys that were ended |
| `settings.json` | `auto` (true or false) and `pin` (`{revision, until, left}`; `left` is the revision a `rollback` went away from) |
| `seen.json` | Up to 200 model ids seen here with no row: id, first and last day, count. Never sent |
| `refresh.lock` | Held during an install; ignored after 30 s |

**Which document is used**, in this order: `CHEAPER_CATALOG_FILE` (operator's own file, plain or signed, schema 2, never fetched over) → a pinned revision that has not expired → the highest `revision`
among `current.json`, `last-good.json` and the bundled one that passes signature and checks. The bundled document needs no signature: it arrives inside the package. To save time `last-good.json` is opened only when
`current.json` fails or a pin asks for it.

- **Installing**: under the lock, read `current.json` again, compare revisions again, copy it to `last-good.json` **only if it is itself a valid signed file and the new list does not withdraw it**, then rename the new file into place. A
  withdrawn revision is never the goal of a `rollback`.
- **While a hold is on**, new lists are still fetched and checked. One that names `left` in `withdraws` ends the hold and is installed; every other is refused with `pinned`.
- **A running gateway** looks at the dates of `current.json` and `settings.json` (today only the first), so `rollback`, `pin` and `auto off` reach it within a minute. It loads beside the requests and swaps one finished object:
  rows, index, targets and revision together.
- **Files from before this work**: a plain `current.json` or `last-good.json` is not an envelope. It is ignored without a warning that repeats, and the next install replaces it. The published 0.4.2 never wrote this folder.

**Failure codes**: `offline`, `http`, `too_large`, `bad_envelope`, `bad_signature`, `unknown_key`, `revoked_key`, `bad_schema`, `older`, `future`, `same_revision_differs`, `ids_removed`, `disabled`, `pinned`.
Every one leaves the catalog in use unchanged.

## 10. An approval

One small file in `cli/catalog/approvals/` for each decision, `<day>-<short name>.json`:

```json
{
  "changes": [{"id": "claude-opus-5-6", "field": "routingEligible", "from": false, "to": true}],
  "digest": "sha256:<of the canonical JSON of changes>",
  "author": "<who made the change>", "reviewer": "<who checked it, someone else>",
  "evidence": [{"url": "https://…", "read_at": "2026-12-24"}], "quality": "<spec 007 record, for a target or an approval>",
  "why": "<one or two sentences>", "until": "2027-01-23"
}
```

- `changes` holds only the changes that need a review, sorted by id and field; `from` and `to` are the exact values. The digest covers `changes` and nothing else, so a safe revision published in between does not make it void.
- It counts until `until`, at most 30 days after its own commit, so that an old approval cannot let the same change in again months later.
- The check refuses an approval whose reviewer is its author, that arrives in the same commit as the change, or whose commit was made by the watch job.
- **What this cannot prove**: every agent here pushes with the owner's account, so GitHub cannot show who reviewed. The file makes the decision visible and deliberate. It is not a lock, and the runbook says so.
