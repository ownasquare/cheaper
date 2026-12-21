# result_fingerprint: boundary doc and key characterization (no code)

Written 2026-12-20 (Pacific) on `origin/dev`, after `8a6b2b7`. Spec: `2026-12-21-import-prune-set-spec.md` section 5.
Survey: `2026-12-21-import-prune-set-survey.md` sections 1 and 4. **observed** means I read or ran it in this session;
**relayed** means a sibling doc or the board says it and I did not re-check it; **inferred** means I did not check it.

## Result

No `result_fingerprint.py` is built. Every mechanism in spec section 5 already has an owner, and the useful slice the
brief expected (the key function) already exists in the unmerged `gw-safeguards` branch, which the owner chose to reuse
as source (board row 55, decision log 2026-12-21). A second key would be a copy. The deliverable is this doc, a board
row and `LANE DONE`. Nothing is wired, no `Feature` row is added, no name is added to `layer_kit.LAYERS` and no PR is
opened.

What this doc adds beyond a verdict: I ran the branch's key against 43 property rows (section 2), read the provider's
sampling table (section 3), and list five things the response-cache port should decide.

## 1. Boundary (observed unless marked)

| Spec 5 item | Where it already lives | Verdict |
|---|---|---|
| "stable hash of the inputs that produced each result" | `request_key` in `cache.py` on `wt/gw-safeguards` (tip `0b28677`, local only): SHA-256 over a namespace, the tenant (a credential digest), the URL, the version and beta headers, and the routed body as sorted-key JSON. Called at `safeguards.py:445-448` | same mechanism; reuse as source was decided |
| "exact match: prior result injected, call skipped" | `ExactCache.get`, then `_serve_entry` (`hit-exact`). `coalesce.py` joins a duplicate that is still in flight (board row 78 covers that case) | same; the port is row 55's next step and is stalled on the owner's disk question |
| "or the tool call is skipped" | cannot be built here: `git grep -E 'subprocess\|create_subprocess'` over `cli/assets/gateway/app` on `8a6b2b7` matches nothing (positive control: `import json` matches 13 files), so the harness runs every tool | out of the gateway's reach; observation and dedupe belong to `session_tool_share`, `tool_result_cache` and `elide` |
| "only results marked pure or deterministic" | `cache_eligible`, which calls `sampling_is_deterministic`: `temperature` exactly 0, no server tool, one choice | same guardrail; section 3 shows how rarely it can be met |
| "session-scoped, cleared on session end" | the branch scopes by tenant, with a 3,600 s TTL and LRU (512 entries, 64 MB); `session` goes only to its ledger. No session-end signal exists on dev: `git grep -i -E 'session.end\|session_end\|SessionEnd\|end_session\|on_session'` matches nothing (control: `x-session-id` matches `app.py`) | differs from the spec; section 3 item 2 |
| "reuse events logged with tokens saved" | `sg.ledger.record(kind="cache_exact", usage=...)` on the branch; the port would write a `layer_events` row | same |
| "computed values" | each layer's output is a pure function of its input block (survey rule: memoize by content hash only to keep the prefix stable, and purity already gives that). A memo would save CPU and no tokens | nothing to build |
| gateway-originated results (not in the spec) | model discovery is cached at `app.py:513-577` (300 s default, keyed by family, models URL and a credential fingerprint). `_triage_tier` is decide-path (board rule 1) | already covered or not this lane's |

Siblings, read only, as of this session:

- `layer-tool-result-reuse-6d8d19` (`tool_result_cache.py`): 0 commits ahead of `origin/dev`, clean. No code yet.
- `request-collapse` (`wt/request-collapse`): 0 commits ahead, two untracked files: `scripts/request_overlap.py` (145
  lines, an offline overlap measurement over the event store) and its test (168). No code on any ref.
- `session-tool-share`: `origin/wt/session-tool-share` is one commit ahead, `336043e`, a 143-line docs file. Its doc says
  an observer is built; no code is on that ref.
- Open PRs: one, #25 (pattern cache docs). None touches a key, a cache or a coalesce module.
- `git grep -i -l` over `cli/assets/gateway/app` and `tests` on `origin/dev` for `result_fingerprint`, `request_key`,
  `tool_result_cache`, `request_collapse`, `session_tool`, `single_flight` and `class ResponseCache` matched nothing.
  Control: `stop_reason` matched in `cascade.py`, `decompose.py` and `output_budget.py`.

## 2. The key, characterized (observed)

The brief's requirement: the key covers model, system, tools, messages and the sampling parameters, so a reuse is never
served across different sampling settings. Method: I extracted `cache.py` at `0b28677` into the session scratchpad (not
into this repo; no code from the branch is in this change) and ran the appendix script against `request_key` and
`cache_eligible` with synthetic bodies, `python3 -I`, Python 3.11.0. No repo test was run and no transcript was read.

| Group | Rows | Result |
|---|---|---|
| A. determinism (key order, nesting, JSON round trip) | 4 | 4 as expected |
| B. each change must split the key: model, system, tools order and content, messages, `temperature` (to 0.7, absent, 1), `top_p`, `top_k`, `max_tokens`, `stream`, `stop_sequences`, `tool_choice`, `thinking`, `output_config`, `service_tier`, `metadata`, an unknown extra field, tenant, URL, `anthropic-beta`, `anthropic-version` | 24 | **24 as expected**: no tested change collides |
| C. equivalent requests: `temperature` 0 vs 0.0, `system` as a string vs one text block, a `cache_control` marker | 3 | all three get different keys. That costs a hit and can never cause an unsafe reuse, so it is a lost hit, not a defect |
| D. never raise | 2 | a set value is tolerated; **`NaN` in a parsed body raises `ValueError`** (the key is dumped with `allow_nan=False`) |
| E. eligibility | 10 | `temperature` 0 and 0.0 eligible; absent, 1, 0.7 and a server tool not eligible; `false`, `"0"`, a `top_p` beside it, and `thinking` beside it are also eligible. The provider docs reject the last two with a 400 (section 3); the wrong types I presume it rejects. Only a complete 2xx is stored, so none would be. I sent none |

- **Red-green-red.** I patched the extract so the key drops `temperature` and re-ran: the three `temperature` rows in B
  went red (and the 0 vs 0.0 row in C), the other 21 B rows stayed green, and the original extract lacks the patch
  (`grep -c` 0, mutant 1). So the sensitivity rows can fail.
- **Latency.** Synthetic bodies, 15 calls each, two runs: the key took a median of 2.8 to 3.7 ms for 1 MB and 12.5 to
  17.3 ms for 4 MB, including the canonical JSON and the SHA-256, against the 200 ms budget. For scale, step one's median
  prompt is 256,116 tokens and its p99 is 931,705 (about 1 MB and 3.7 MB at four characters a token, inferred).
- **What the branch's own test pins.** `test_key_partitions_by_tenant_url_and_behaviour_headers`
  (`test_safeguards_units.py:34`) asserts tenant, URL, `anthropic-beta`, key order and `stream`. It does not assert that
  `temperature`, `top_p`, `top_k`, `max_tokens` or the model split the key. The branch's race tests mention
  `temperature` 20 times; I counted those and did not read them.

## 3. What the response-cache port should decide (row 55's thread; none of it is built here)

1. **Eligibility is almost unreachable on current models.** Provider docs, read this session (Thinking configuration,
   "Sampling parameters"): at API version `2026-10-21` no model accepts `temperature`, `top_p` or `top_k`; at `2023-06-01`
   Claude 4.7 and later accept only `temperature` 1; only Opus 4.6, Sonnet 4.6, Opus 4.5 and Haiku 4.5, without thinking,
   accept 0 to 1. A request with both `temperature` and `top_p` is a 400 on every model. So `cache_eligible` as written
   can fire only for a request that sends `temperature: 0` to one of those four models. Board row 78 reached the same
   reading. Every other request is `sampled` and skipped. `CHEAPER_CACHE_ALLOW_SAMPLED=1` makes the cache hit, but then
   it replays one sample of a stochastic answer to every later identical request. That is the owner's call, not a
   lane's.
2. **Scope.** The spec says session-scoped and cleared at session end. The branch is tenant-wide, so an answer cached in
   one session is served to another session with the same credential, and there is no session-end event to clear on
   (section 1). `request_key` already takes a `namespace` string, so a session scope needs no new mechanism: pass the
   session in it. It would give up the cross-session hits, which step one puts near 0.08% of calls once chance is
   removed, and keep the within-session ceiling below.
3. **Never raise.** `request_key` raises on `NaN`. `messages()` parses the body with plain `json.loads(raw)`
   (`app.py:1040`, and `:1512` for chat completions), which accepts a bare `NaN`, and the call sites at
   `safeguards.py:434` and `:448` sit in `handle` with no `try` around them (I read lines 386 to 470; whether the caller
   catches is unread). So a body that dev parses and forwards today could become a 500 at the key. The fix is the layers' own rule: wrap the key and treat a raise as "not eligible". Whether any real client sends
   `NaN` is unverified; the provider would answer such a body with a 400 anyway.
4. **`tool_use` turns are storable.** `buffered_is_complete` accepts any `stop_reason` that is not null and
   `stream_is_complete` any stream that reached `message_stop`; neither file mentions `tool_use`. The feasibility doc
   (section 4.6) says never to cache `tool_use` responses. Decide which holds before porting.
5. **A replay repeats the original message id** (inferred, not tested). The ledger and `store.fold` identify a call by its
   provider id (step one section 2, board row 58), so a replayed answer could merge into the original's row and a hit
   would not show up as its own call. Check before the port reports tokens avoided.

## 4. Survey section 4 checks for `result_fingerprint`

- **The gateway cannot skip a tool call:** confirmed (section 1). Skipping a model call is the response cache.
- **Do not re-measure the duplicate rate:** I did not. Step one (section 3.3, relayed) flags 0.45% of calls and 0.44%
  of spend as possible exact repeats within a session, by size, which is a ceiling and is not chance-corrected. Across
  sessions it flags 8.3% of calls, and a chance control leaves about 111 calls, 0.08%. Spec 5.2 is session-scoped, so
  the bound that applies is the within-session ceiling. Even if the cache served every flagged call free, the saving is
  at most 0.44% of spend, before section 3 item 1 removes nearly all of it.
- **A model call is not pure, so the key must include the sampling parameters:** it does (section 2, group B).
  "Never serve across different sampling settings" holds at the key; it is the eligibility rule, not the key, that
  decides whether a sampled answer may be replayed (section 3 item 1).
- **No prompt text stored:** the key is a hash. The branch's `Entry` keeps the response bytes and headers in memory, and
  `body_hash` is a hash. Nothing goes to disk. The owner's question on prompts on disk stays open.
- **Prefix stability, exact-match edit hazard:** not applicable. A hit answers before the upstream call and rewrites no
  block in any request.

## 5. Recommendation (not applied)

Fold into the response cache (six-layer layer 6) and close this lane. For the port's author, in priority order: the
eligibility decision (item 1), a never-raise wrapper (item 3), the `tool_use` decision (item 4), session scope (item 2),
and tests that assert each sampling field splits the key (the branch has none; the appendix script has the rows). Item 5
is a question to settle before any tokens-avoided figure is shown. I changed nothing of theirs.

## 6. Not verified

- **Real traffic.** Nothing is wired and no shadow number exists. I read no session transcript.
- **What harnesses send.** Which sampling fields Claude Code and Codex put in a request, and what the non-Anthropic
  families (xai, mistral, deepseek) accept. I read the Anthropic docs only.
- **The branch beyond what I read.** I read all of `cache.py` and `safeguards.py` lines 386 to 470. I ran no repo test, and
  the branch is 83 or more commits behind `dev`. The extract is pure Python, so drift in `dev` should not change it, but I
  did not re-check that.
- **The siblings.** Their contents were read from worktrees and refs as of this session and can change. I did not read an
  `elide` worktree; none was in the worktree list.
- **Whether any client sends `NaN`** (item 3), and **whether a replay merges into the original's ledger row** (item 5).
- **Dollars.** No dollar figure is computed; with no hit rate there is nothing to price.

## Appendix: the property script

Stdlib only. Run as `python3 -I key_properties.py <DIR>`, where `<DIR>` holds `cache.py` extracted with
`git show wt/gw-safeguards:cli/assets/gateway/app/cache.py`. It prints one line per row and a per-group tally.

```python
"""Property checks for a response-cache key (`request_key`) and its eligibility rule
(`cache_eligible`). Synthetic bodies only; reads no transcript. Stdlib only.

Usage:  python3 -I key_properties.py <DIR-HOLDING-cache.py>
The module under test is the one extracted from the unmerged branch wt/gw-safeguards.
"""
import copy
import json
import statistics
import sys
import time

sys.path.insert(0, sys.argv[1])
import cache as C  # noqa: E402

BASE = {
    "model": "claude-sonnet-4-6", "max_tokens": 64, "temperature": 0,
    "system": "be brief",
    "tools": [{"name": "a", "input_schema": {"type": "object"}},
              {"name": "b", "input_schema": {"type": "object"}}],
    "messages": [{"role": "user", "content": "hello there friend"}],
}
HDR = {"anthropic-version": "2023-06-01"}


def k(body=None, tenant=b"T", url="https://x/v1/messages", headers=None):
    return C.request_key(tenant=tenant, url=url, headers=HDR if headers is None else headers,
                         body=BASE if body is None else body)


def mut(**kw):
    b = copy.deepcopy(BASE)
    for key, v in kw.items():
        if v is KeyError:
            b.pop(key, None)
        else:
            b[key] = v
    return b


rows = []


def row(group, name, ok, note=""):
    rows.append((group, name, ok, note))


# A. determinism: the same request always gets the same key
row("A", "same body twice", k() == k())
row("A", "top-level key order irrelevant", k(dict(reversed(list(BASE.items())))) == k())
nested = copy.deepcopy(BASE)
nested["tools"][0] = dict(reversed(list(nested["tools"][0].items())))
row("A", "nested key order irrelevant", k(nested) == k())
row("A", "JSON round trip", k(json.loads(json.dumps(BASE))) == k())

# B. sensitivity: each change MUST change the key (a collision here is an unsafe reuse)
must_differ = {
    "model": mut(model="claude-opus-4-6"),
    "system text": mut(system="be verbose"),
    "tools order": mut(tools=list(reversed(BASE["tools"]))),
    "tools extra": mut(tools=BASE["tools"] + [{"name": "c", "input_schema": {}}]),
    "message text": mut(messages=[{"role": "user", "content": "hello there friend!"}]),
    "message extra turn": mut(messages=BASE["messages"] + [{"role": "assistant", "content": "x"}]),
    "temperature 0 -> 0.7": mut(temperature=0.7),
    "temperature 0 -> absent": mut(temperature=KeyError),
    "temperature 0 -> 1": mut(temperature=1),
    "top_p set": mut(top_p=0.9),
    "top_k set": mut(top_k=5),
    "max_tokens": mut(max_tokens=65),
    "stream": mut(stream=True),
    "stop_sequences": mut(stop_sequences=["END"]),
    "tool_choice": mut(tool_choice={"type": "any"}),
    "thinking": mut(thinking={"type": "enabled", "budget_tokens": 1024}),
    "output_config effort": mut(output_config={"effort": "high"}),
    "service_tier": mut(service_tier="auto"),
    "metadata user_id": mut(metadata={"user_id": "u1"}),
    "unknown future field": mut(some_new_sampling_knob=3),
}
for name, body in must_differ.items():
    row("B", f"{name} splits the key", k(body) != k())
row("B", "tenant splits the key", k(tenant=b"U") != k())
row("B", "url splits the key", k(url="https://y/v1/messages") != k())
row("B", "anthropic-beta splits the key", k(headers={**HDR, "anthropic-beta": "x"}) != k())
row("B", "anthropic-version splits the key", k(headers={"anthropic-version": "2099"}) != k())

# C. equivalent requests that still get different keys: a lost hit, never an unsafe reuse
row("C", "temperature 0 vs 0.0 split", k(mut(temperature=0.0)) != k(), "lost hit only")
row("C", "system str vs one text block split",
    k(mut(system=[{"type": "text", "text": "be brief"}])) != k(), "lost hit only")
cc = copy.deepcopy(BASE)
cc["messages"][0]["content"] = [{"type": "text", "text": "hello there friend",
                                 "cache_control": {"type": "ephemeral"}}]
plain = copy.deepcopy(BASE)
plain["messages"][0]["content"] = [{"type": "text", "text": "hello there friend"}]
row("C", "cache_control marker splits", k(cc) != k(plain), "lost hit only")

# D. a key function must not raise on a body the gateway already parses and forwards
try:
    nan_body = json.loads('{"model":"m","temperature":NaN,"messages":[]}')
    k(nan_body)
    row("D", "NaN in a parsed body: key computed", True)
except Exception as e:  # noqa: BLE001
    row("D", "NaN in a parsed body: key computed", False, "raises " + type(e).__name__)
try:
    k(mut(x={1, 2}))
    row("D", "non-JSON value (a set) tolerated", True)
except Exception as e:  # noqa: BLE001
    row("D", "non-JSON value (a set) tolerated", False, "raises " + type(e).__name__)

# E. eligibility matrix (observed only; `want` None means no expectation)
cfg = C.CacheConfig()
elig = {
    "temperature 0": (mut(), True),
    "temperature 0.0": (mut(temperature=0.0), True),
    "temperature absent": (mut(temperature=KeyError), False),
    "temperature 1": (mut(temperature=1), False),
    "temperature 0.7": (mut(temperature=0.7), False),
    "temperature false": (mut(temperature=False), None),
    "temperature '0' (string)": (mut(temperature="0"), None),
    "server tool": (mut(tools=[{"type": "web_search_20250305", "name": "w"}]), False),
    "temperature 0 + top_p 0.5": (mut(top_p=0.5), None),
    "temperature 0 + thinking": (mut(thinking={"type": "enabled", "budget_tokens": 1024}), None),
}
for name, (body, want) in elig.items():
    got = C.cache_eligible(body, cfg)[0]
    row("E", f"eligible[{name}] = {got}", True if want is None else got == want,
        "observed only" if want is None else "")


# F. key latency on large synthetic bodies (the layers' p95 budget is 200 ms)
def big(n_chars):
    blk = "lorem ipsum dolor sit amet " * 40
    msgs, total, i = [], 0, 0
    while total < n_chars:
        t = f"{i} {blk}"
        msgs.append({"role": "user" if i % 2 == 0 else "assistant", "content": t})
        total += len(t)
        i += 1
    b = copy.deepcopy(BASE)
    b["messages"] = msgs
    return b


lat = {}
for label, n in (("1 MB", 1_000_000), ("4 MB", 4_000_000)):
    body = big(n)
    xs = []
    for _ in range(15):
        t0 = time.perf_counter()
        k(body)
        xs.append((time.perf_counter() - t0) * 1000)
    xs.sort()
    lat[label] = (round(statistics.median(xs), 1), round(xs[-2], 1))

print(f"python {sys.version.split()[0]}")
for group, name, ok, note in rows:
    print(f"{'ok  ' if ok else 'NO  '} {group} {name}" + (f"   [{note}]" if note else ""))
by = {}
for group, _, ok, _ in rows:
    n, p = by.get(group, (0, 0))
    by[group] = (n + 1, p + (1 if ok else 0))
print("per group (rows, as expected):", {g: f"{p}/{n}" for g, (n, p) in sorted(by.items())})
for label, (med, p) in lat.items():
    print(f"key latency {label}: median {med} ms, second-worst of 15 {p} ms")
```
