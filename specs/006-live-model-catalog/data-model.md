# Data model and channel contract: live model catalog

**Spec**: [spec.md](./spec.md) | **Schema version**: 2 | **Date**: 2026-12-24

**The brief in short.** *Who*: the implementers and reviewers named in spec.md. *What* and *why*: installed copies learn new, retiring and retired models by themselves. *When*, *where*, *how*: [plan.md](./plan.md).
*Requirements, acceptance criteria, definition of done*: spec.md, in the sections of those names. *Current state*: research.md.

Ids and prices in the examples come from the pages in [research.md](./research.md), section 3. Fields not listed here are ignored by readers.

## 1. The document

| Field | Type | Rule |
|---|---|---|
| `schema_version` | integer | `2`. Any other value is refused |
| `revision` | integer | `YYYYMMDDNN`, always rising. The only thing that decides which document is newer |
| `as_of` | day | The oldest `vendors.*.checked_at` among tracked vendors. Stays a calendar day because the desktop account contract requires one |
| `published_at` | UTC timestamp | When this revision was built. Drives the "out of date" notice |
| `withdraws` | list of integers | Earlier revisions found to be bad. Shown to the user, not needed for safety |
| `vendors` | object, by family | Section 2 |
| `models` | list, 1 to 2000 | Section 3 |
| `route_targets` | family → tier → id | As in schema 1, plus the rules in section 5 |
| `representative`, `route_candidates` | generated | Kept for existing consumers. Readers derive their own and never trust these |

## 2. A vendor

`label` (string), `tracked` (true when a collector reads its pages), `checked_at` (day of the last complete, successful read), `sources` (list of `https` URLs),
`id_prefixes` (0 to 20 literal lower-case strings; never a pattern, so remote data cannot carry a costly expression).

`id_prefixes` lets a new model line be recognised as, for example, Google's without a release. The built-in family rules run first; a prefix may add an id to a family
but not move an id from one family to another.

## 3. A model

Existing fields keep their meaning: `id`, `family`, `aliases`, `in`, `out`, `cacheRead`, `cacheWrite`, `cacheWrite1h`, `longContext`, `speed`, `routingEligible`.
A field with no value is left out. `null` is refused, in both runtimes.

| New or changed | Rule |
|---|---|
| `apiIds` | 0 to 20 exact ids the vendor's API accepts, when they differ from `id` (`mistral-large-2512`). Matched like aliases. The first one is what the gateway sends upstream |
| `in`, `out` | May both be absent (known model, no trustworthy price). Then `routingEligible` must be false and every cost is "no price", never zero |
| `tier` | May be absent when nobody has judged it. Then `routingEligible` must be false |
| `tierBasis` | `reviewed` or `name_rule`. Needed when `tier` is present |
| `windows` | 0 to 8 dated price sheets, each `{from?, until?, in, out, ...}`, not overlapping. Replaces the single `window` |
| `offPeak` | `{in, out, cacheRead?, peak: {days: [1..7], hours: [[1,4],[6,10]]}, exceptDays?}` in UTC. The base price is the **peak** price |
| `serviceTiers` | `{priority?: {in, out, cacheRead?}, ...}`. Absent: today's flat 1.8 stays and the figure is marked an estimate |
| `servedAs` | `{id, from}`. From that day the vendor answers and bills with the other model |
| `purpose` | Section 6 |
| `lifecycle` | Section 4 |
| `capabilities` | Section 7 |
| `access` | `general` (default), `limited` (approved customers), `existing_customers` |
| `evidence` | 1 to 10 of `{field, url, read_at}`. `field` is one of `price`, `lifecycle`, `ids`, `purpose`, `capabilities` |
| `unverified` | List of field names whose value has no official source. A price listed here is shown as "unverified" and is never a route target |

## 4. Lifecycle

Stored facts, all optional: `announced_on`, `available_from`, `deprecated_on`, `retires_on`, `retires_on_kind` (`exact` or `earliest`), `not_before` (the vendor promises
no retirement before this day), `successor` (an id), `preview` (true or false), `withdrawn` (true when the row itself was a publishing mistake).

The **state** is worked out when read, for a given day. First match wins:

| State | When | Priced | Chosen automatically | A caller names it |
|---|---|---|---|---|
| `withdrawn` | `withdrawn` is true | no | no | passed through as an unknown model |
| `redirected` | `servedAs.from` is today or earlier | at the other model's price | no | passed through; history before `from` keeps the old price |
| `retired` | `retires_on` is today or earlier, kind `exact` | yes, for history | no | passed through, so the vendor's own error reaches the caller; a notice is recorded |
| `upcoming` | `available_from` is later than today, or `announced_on` with no `available_from` | if known | no | passed through |
| `deprecated` | `deprecated_on` is today or earlier, or `retires_on` is known | yes | only if approved, and not from `retires_on` onward, whatever its kind | works, with a notice giving date and successor |
| `preview` | `preview` is true | yes | only if approved | works |
| `current` | none of the above | yes | only if approved | works |

- The retirement day itself counts as retired.
- "Earliest possible" dates (Google) stop automatic choice on that day but do not claim that the model is gone.
- Dates are for the vendor's own API. Ids with a Bedrock, Vertex or Foundry form keep state `current` unless a row says otherwise, because those platforms use their own dates.
- One function per runtime, `lifecycleState(entry, day)`, and one shared table of cases.

## 5. Checks on a whole document

Both validators apply all of these, and give the same verdict on every file in the shared case folder.

1. Types, lengths and number ranges as today. `NaN`, `Infinity`, `null` and duplicate JSON keys are refused.
2. No id, alias or API id belongs to two rows. `servedAs.id` and `successor` name a row in the document, and `servedAs` does not chain.
3. Dates are real; `deprecated_on` ≤ `retires_on`; windows do not overlap.
4. A route target exists, has a price that is not `unverified`, is approved, is of the same family, matches its tier (today's "gap falls down, never up" exception stays), and is not `withdrawn` or
   `upcoming`. A target that is `retired` or `redirected` on `as_of` is a **warning** (`target_unusable`), not a refusal: otherwise one passed date would block every later revision for all vendors. Readers replace such a target
   by themselves (FR-015).
5. An approved row has a reviewed tier and a price.
6. Compared with the document in use: `revision` is higher, and **no id, alias or API id has disappeared**. A mistake is marked `withdrawn`, not removed.
7. The same `revision` with different bytes is refused and reported: it means a publishing error or tampering.

## 6. Purpose

`{summary, bestFor}`. `summary`: at most 140 characters, in our own words, not the vendor's. `bestFor`: 1 to 4 of `deep_reasoning`, `agentic_coding`, `general`, `high_volume`,
`fast`, `long_context`, `vision`, `security_research`, `chat`. Both rest on an `evidence` entry. A claim that only the vendor makes is worded as such or left out.

## 7. Capabilities

`contextTokens`, `maxOutputTokens`, `efforts` (ordered list), `defaultEffort`, `cacheMinTokens`, `tools`, `vision` (true or false). Each is optional. **Absent means unknown**, and a feature
that needs an unknown value does nothing for that model.

## 8. Example

```json
{
  "id": "mistral-large-3", "apiIds": ["mistral-large-2512"], "family": "mistral",
  "tier": "opus", "tierBasis": "reviewed", "in": 0.5, "out": 1.5, "routingEligible": false,
  "lifecycle": {"deprecated_on": "2026-10-31", "retires_on": "2027-04-30", "retires_on_kind": "exact", "successor": "mistral-large-4"},
  "evidence": [{"field": "lifecycle", "url": "https://docs.mistral.ai/models.md", "read_at": "2026-12-24"}]
}
```

(`routingEligible: false` here is an example, not a decision.)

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
- A reader accepts the file when at least one signature by a key it holds is valid. It ignores unknown `kid` values. The accepted `alg` is fixed in the code and never taken from the file.
- Python builds the full expected padded block and compares all of it. It does not parse the block out of the signature.
- Packages carry the public halves of **two** keys: the one in use and the next one, whose private half stays offline with the owner.
- `v2/catalog.json`, plain and readable, is published beside it for people. No program reads it.
- A later incompatible schema gets its own folder, `v3/`. `v2/` keeps being published for at least 12 months after the first release that reads `v3/`.

**Request**: `GET`, header `Accept: application/json`, `User-Agent: cheaper-catalog`. No query string, cookie, token, version, machine id or user data. At most 3 redirects, `https` only.
2 MB limit applied while reading. 5 s to connect and 10 s in all.

**Installed files** in `~/.cheaper/catalog/`, folder 0700, files 0600:

| File | Content |
|---|---|
| `current.json` | The signed envelope in use |
| `last-good.json` | The one before it |
| `refresh-state.json` | Last attempt, last success, next attempt, failure code, count of failures in a row |
| `settings.json` | `auto` (true or false) and `pin` (`{revision, until}`) |
| `seen.json` | Up to 200 model ids seen here with no row: id, first and last day, count. Never sent |
| `refresh.lock` | Held during an install; ignored after 30 s |

**Which document is used**, in this order: `CHEAPER_CATALOG_FILE` (operator's own file, plain or signed, never fetched over) → a pinned revision that has not expired → the highest `revision`
among `current.json`, `last-good.json` and the bundled one that passes signature and checks. The bundled document needs no signature: it arrives inside the package.

**Failure codes**: `offline`, `http`, `too_large`, `bad_envelope`, `bad_signature`, `unknown_key`, `bad_schema`, `older`, `same_revision_differs`, `ids_removed`, `disabled`, `pinned`.
Every one leaves the catalog in use unchanged.
