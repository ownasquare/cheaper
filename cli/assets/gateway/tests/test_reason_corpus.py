"""The list of real routing reasons (spec 009, FR-037, plan contract C4, task T010).

WHAT THIS IS. `cli/test/fixtures/reason_corpus.json` holds one entry for every branch of every
writer of a routing reason, made by CALLING the real functions with made-up requests, plus the
codes and labels a person can meet next to a reason: the "no price" codes, the stand-down classes,
the ranking codes and the period labels. `cli/test/plain_reasons.test.js` runs every entry through
`cli/src/plain_reasons.js` and checks that each gets its own plain sentence, that no sentence names
a size of model other than the one the call really got (the entry's `tier`), and that no internal
word is left.

WHAT IT DOES NOT TOUCH. The writers (router.py, the fingerprints_*, store.py, metrics.py,
reporting.py, task_class.py, skip_reasons.json, attribution_*.py) are imported and read, never
edited. `app.py` cannot be imported without its server, so the texts it writes are typed in this
file as `"from": "source"` entries and a second check reads `app.py` with `ast` to make sure that
each text it can write has an entry.

HOW A NEW BRANCH IS CAUGHT. `fragments_of(path)` reads a writer's source with `ast` and collects every
string that can reach a reason. The test fails when one of them is in no entry. A test plants a
new branch in a copy of a source text and checks that it is reported.

WHAT STORAGE DOES TO A REASON. The gateway stores `reason[:300]` (`metrics.py`). An entry therefore
holds the reason AS STORED, and `full_len` says how long it was. Where the cut removed the outcome of
a call (the text that says what Cheaper did) the entry has `cut: true` and the sentence for it comes
from the entry's `tier`, never from the text.

Regenerate the file with `python3 -I test_reason_corpus.py --write`. Nothing else writes it.
Every "never" below has a non-empty companion: the check also asserts that the thing it guards
against could be reached at all.
"""

import ast
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent / "app"
CLI = HERE.parents[2]
FIXTURE = CLI / "test" / "fixtures" / "reason_corpus.json"

sys.path.insert(0, str(APP))

import fingerprints_gemini as G  # noqa: E402
import fingerprints_kimi as K  # noqa: E402
import fingerprints_qwen as Q  # noqa: E402
import metrics  # noqa: E402
import router as R  # noqa: E402
import store  # noqa: E402

CFG = R.RouterConfig()
AT = "2026-12-20"
MAX_STORED = 300          # metrics.py: reason[:300]

# ------------------------------------------------------------------------------------------
# Made-up requests. None of these is a real prompt.
# ------------------------------------------------------------------------------------------
T_EASY = "Rename this variable."
T_HARD = "Find the race condition and the deadlock in this lock free queue and prove that the fix is correct."
T_WEAK2 = "Review the authentication and the legal liability of this contract."
T_MODERATE = "Refactor this module, write tests for it and then integrate it with the endpoint."
T_PLAN = "Design the architecture and weigh the trade-offs for the new billing service."
T_REPO = "Rename this helper across the entire codebase and update every call site."
T_LONG = ("filler " * 700) + "rename it"
T_SANITIZE = ("Sanitize the user input against the SQL injection, then prove that the fix is "
              "correct and formally verify the distributed system.")


def body(text, model, **extra):
    b = {"model": model, "messages": [{"role": "user", "content": text}]}
    b.update(extra)
    return b


def stored(full):
    return full[:MAX_STORED]


def entry(eid, writer, full, tier, source="call", note=None):
    """One entry. `tier` is what the call got: a size, or "passthrough" when the model was kept
    (the gateway stores None as "passthrough")."""
    e = {"id": eid, "writer": writer, "from": source, "tier": tier or "passthrough",
         "reason": stored(full), "full_len": len(full)}
    if len(full) > MAX_STORED:
        e["cut"] = True
    if note:
        e["note"] = note
    e["_full"] = full
    return e


def of(d):
    return d.tier, d.reason


# ------------------------------------------------------------------------------------------
# Scenarios: each returns a list of (id, writer, full_reason, tier, source, note)
# ------------------------------------------------------------------------------------------
def claude_scenarios():
    out = []

    def add(eid, text, model, cfg=CFG, writer="router.decide", **kw):
        d = R.decide(body(text, model), cfg, **kw)
        out.append((eid, writer, d.reason, d.tier, "call", None))
        return d

    add("claude-hard", T_HARD, "claude-opus-5")
    add("claude-hard-three-signals", T_SANITIZE, "claude-opus-5")
    add("claude-hard-capped-sonnet", T_HARD, "claude-sonnet-5")
    add("claude-hard-cheap-request-kept", T_HARD, "claude-haiku-5")
    add("claude-two-domains", T_WEAK2, "claude-opus-5")
    add("claude-moderate", T_MODERATE, "claude-sonnet-5")
    add("claude-easy", T_EASY, "claude-opus-5")
    add("claude-long-request", T_LONG, "claude-opus-5")
    add("claude-triage-verdict", T_EASY, "claude-opus-5", triage_tier="sonnet")
    add("claude-triage-opus", T_EASY, "claude-opus-5", triage_tier="opus")
    add("claude-min-tier", T_EASY, "claude-opus-5", cfg=R.RouterConfig(min_tier="sonnet"))
    add("claude-success-bias", T_MODERATE, "claude-opus-5", bias_tier="haiku")
    add("claude-upgrade-allowed", T_HARD, "claude-haiku-5",
        cfg=R.RouterConfig(allow_upgrade_above_requested=True))
    # The dollar ceiling: the configured model of the middle size costs more than the one asked for.
    pricey = {"haiku": "claude-haiku-5-5", "sonnet": "claude-opus-5-5", "opus": "claude-opus-5-5"}
    add("claude-dollar-ceiling", T_MODERATE, "claude-sonnet-5", models=pricey)
    all_dear = {"haiku": "claude-opus-5-5", "sonnet": "claude-opus-5-5", "opus": "claude-opus-5-5"}
    add("claude-no-model-both-cheaper", T_EASY, "claude-haiku-5", models=all_dear)
    add("claude-vendor-guard", T_EASY, "gpt-5-mini")
    return out


def meta_scenarios():
    out = []

    def add(eid, text, model, cfg=CFG, **kw):
        r = R.decide_meta(body(text, model), cfg, **kw)
        out.append((eid, "router.decide_meta", r.decision.reason, r.decision.tier, "call", None))

    add("meta-easy", T_EASY, "llama-4-maverick", cfg=R.RouterConfig(allow_upgrade_above_requested=True))
    add("meta-hard-capped", T_HARD, "llama-4-maverick")
    add("meta-hard-allowed", T_HARD, "llama-3.3-70b", cfg=R.RouterConfig(allow_upgrade_above_requested=True))
    add("meta-min-tier", T_EASY, "llama-4-maverick", cfg=R.RouterConfig(min_tier="sonnet", allow_upgrade_above_requested=True))
    add("meta-other-vendor", T_EASY, "claude-opus-5")
    add("meta-unknown-model", T_EASY, "not-a-meta-model-9")
    add("meta-triage", T_EASY, "llama-4-maverick", triage_tier="sonnet")
    add("meta-no-route-both-cheaper", T_EASY, "llama-3.3-70b", cfg=R.RouterConfig(min_tier="opus"))
    add("meta-no-usable-provider", T_EASY, "llama-4-maverick", usable=lambda provider, model: False,
        cfg=R.RouterConfig(allow_upgrade_above_requested=True))

    def fb(eid, model, text=T_EASY, **kw):
        r = R.meta_fallback_route(body(text, model), CFG, log=lambda rec: None, **kw)
        out.append((eid, "router.meta_fallback_route", r.decision.reason, r.decision.tier, "call", None))

    fb("meta-fallback-off", "claude-opus-5")
    fb("meta-fallback-on-no-quota", "claude-opus-5", meta_fallback=True)
    fb("meta-fallback-already-meta", "llama-4-maverick", meta_fallback=True, quota_exhausted=True)
    fb("meta-fallback-unknown-tier", "not-a-known-model-9", meta_fallback=True, quota_exhausted=True)
    fb("meta-fallback-substituted", "claude-opus-5", meta_fallback=True, quota_exhausted=True)
    fb("meta-fallback-declined", "claude-haiku-5", meta_fallback=True, quota_exhausted=True,
       usable=lambda provider, model: False)
    return out


def qwen_scenarios():
    out = []

    def add(eid, text, model, cfg=CFG, **kw):
        r = R.decide_qwen(body(text, model), cfg, **kw)
        out.append((eid, "router.decide_qwen", r.decision.reason, r.decision.tier, "call", None))

    allow = R.RouterConfig(allow_upgrade_above_requested=True)
    add("qwen-easy", T_EASY, "qwen4-max", cfg=allow)
    add("qwen-hard", T_HARD, "qwen4-max", cfg=allow)
    add("qwen-hard-capped", T_HARD, "qwen3.8-27b")
    add("qwen-open-weight", T_EASY, "qwen3.8-27b", cfg=allow)
    add("qwen-never-selected", T_EASY, "qwen3-coder-480b-a35b", cfg=allow)
    add("qwen-triage", T_EASY, "qwen4-max", triage_tier="sonnet", cfg=allow)
    add("qwen-min-tier", T_EASY, "qwen3.8-27b", cfg=R.RouterConfig(min_tier="sonnet", allow_upgrade_above_requested=True))
    add("qwen-not-qwen", T_EASY, "totally-unknown-model")
    add("qwen-other-vendor", T_EASY, "claude-opus-5")
    add("qwen-unknown-qwen-id", T_EASY, "qwen9-max")
    live = {("sail", "qwen4-max"): (0.1, 0.2), ("fast", "qwen4-max"): (0.2, 0.3)}
    add("qwen-providers-compared", T_HARD, "qwen4-max", cfg=allow, quotes=live)
    add("qwen-bad-quote", T_EASY, "qwen4-max", cfg=allow, quotes={"junk": "x"})
    add("qwen-retry", T_HARD, "qwen4-max", cfg=allow, attempt=2)
    add("qwen-harness-note", T_EASY, "qwen3.8-27b", cfg=allow, harness="qwen-code")
    add("qwen-plan-refused", T_EASY, "qwen4-max", cfg=allow, plan=Q.CodingPlan(harness="other", used_five_hour=99999))
    add("qwen-plan-ok", T_EASY, "qwen3.8-27b", cfg=allow, plan=Q.CodingPlan(harness="claude-code"))
    add("qwen-no-reasoning", T_EASY, "qwen3.8-27b", cfg=allow, task_kind="bulk")
    add("qwen-never-selected-closed", T_HARD, "qwen3.8-max-0902", cfg=allow)
    add("qwen-no-route-both-cheaper", T_EASY, "qwen3.8-flash", cfg=R.RouterConfig(min_tier="sonnet"))
    for eid, eff, model, text in (
            ("qwen-effort-none", "none", "qwen3.8-27b", T_EASY),
            ("qwen-effort-none-no-preset", "none", "qwen4-max", T_HARD),
            ("qwen-effort-capped-by-caller", "low", "qwen4-max", T_HARD)):
        r = R.decide_qwen(body(text, model, reasoning_effort=eff), allow)
        out.append((eid, "router.decide_qwen", r.decision.reason, r.decision.tier, "call", None))
    return out


def gemini_scenarios():
    out = []

    def add(eid, text, model, ctx=None, cfg=CFG, **extra):
        d = G.decide_gemini(body(text, model, **extra), cfg, ctx or G.GeminiContext(at=AT))
        out.append((eid, "fingerprints_gemini.decide_gemini", d.reason, d.tier, "call", None))
        return d

    allow = R.RouterConfig(allow_upgrade_above_requested=True)
    pro = G.GeminiContext(credential="antigravity", plan="pro", at=AT)
    ultra = G.GeminiContext(credential="antigravity", plan="ultra", at=AT)
    add("gemini-hard", T_HARD, G.NEON)
    add("gemini-hard-allowed", T_HARD, G.NEON, cfg=allow)
    add("gemini-hard-weak-only", T_WEAK2, G.NEON, cfg=allow)
    add("gemini-plan", T_PLAN, G.NEON, cfg=allow)
    add("gemini-repo", T_REPO, G.NEON, cfg=allow)
    add("gemini-triage", T_EASY, G.NEON, cfg=allow)
    add("gemini-implement", T_MODERATE, G.NEON, cfg=allow)
    add("gemini-caller-class", T_EASY, G.NEON, ctx=G.GeminiContext(at=AT, task_class=G.TRIAGE), cfg=allow)
    add("gemini-flash-solver", T_EASY, G.NEON, ctx=G.GeminiContext(at=AT, flash_solver=True), cfg=allow)
    add("gemini-effort-capped", T_HARD, G.NEON, cfg=CFG, reasoning_effort="low")
    add("gemini-effort-none-default", T_HARD, "gemini-unknown-9", cfg=allow)
    add("gemini-cross-family", T_EASY, "claude-opus-5")
    add("gemini-unknown-credential", T_EASY, G.NEON, ctx=G.GeminiContext(credential="x", at=AT))
    add("gemini-antigravity-no-plan", T_EASY, G.NEON, ctx=G.GeminiContext(credential="antigravity", at=AT))
    add("gemini-no-provable-price", T_EASY, "gemini-unknown-9")
    add("gemini-plan-not-reaching", T_HARD, G.NEON, ctx=G.GeminiContext(credential="antigravity", plan="free", at=AT), cfg=allow)
    add("gemini-cheaper-requested", T_HARD, G.HYDROGEN)
    add("gemini-orchestrator", "Plan and then build the whole thing.", G.ORCHESTRATOR, ctx=ultra)
    add("gemini-orchestrator-no-plan", "Plan and then build the whole thing.", G.ORCHESTRATOR)
    add("gemini-orchestrator-sequential", "Plan and then build the whole thing.", G.ORCHESTRATOR,
        ctx=G.GeminiContext(credential="antigravity", plan="ultra", at=AT,
                            state=G.AccountState(orchestrator_handoff_failed=True)))
    add("gemini-context-cap-fallback", T_HARD, G.NEON,
        ctx=G.GeminiContext(credential="antigravity", plan="pro", at=AT, est_input_tokens=9_000_000,
                            api_fallback_available=True), cfg=allow)
    add("gemini-context-cap-no-fallback", T_HARD, G.NEON,
        ctx=G.GeminiContext(credential="antigravity", plan="pro", at=AT, est_input_tokens=9_000_000), cfg=allow)
    add("gemini-plan-serves-nothing", T_PLAN, G.NEON,
        ctx=G.GeminiContext(credential="antigravity", plan="plus", at=AT), cfg=allow)
    add("gemini-plan-serves-nothing-free", T_REPO, G.NEON,
        ctx=G.GeminiContext(credential="antigravity", plan="free", at=AT), cfg=allow)
    add("gemini-carbon-guard", T_PLAN, G.NEON,
        ctx=G.GeminiContext(credential="antigravity", plan="pro", at=AT, carbon_weekly_used_frac=0.99), cfg=allow)
    add("gemini-retired-alias", T_EASY, "gemini-argon", cfg=allow)
    state = G.AccountState()
    state.xhigh_demoted.add(G.NEON)
    add("gemini-xhigh-demoted", T_HARD, G.NEON, ctx=G.GeminiContext(at=AT, state=state), cfg=allow)
    # A 400 for an xhigh call: the retry's reason carries the note, then the demotion note.
    st2 = G.AccountState(demote_after=1)
    first = G.decide_gemini(body(T_HARD, G.NEON, reasoning_effort="xhigh"), allow, G.GeminiContext(at=AT, state=st2))
    if first.effort == "xhigh":
        retry = G.retry_without_xhigh(first, 400, st2)
        out.append(("gemini-xhigh-retry", "fingerprints_gemini.retry_without_xhigh", retry.reason, retry.tier, "call", None))
    return out


def kimi_scenarios():
    out = []

    def add(eid, text, model, ctx=None, **extra):
        d = K.decide_kimi(body(text, model, **extra), CFG, ctx)
        out.append((eid, "fingerprints_kimi.decide_kimi", d.reason, d.tier, "call", None))

    add("kimi-default", T_EASY, "kimi-k3.1-pro")
    add("kimi-no-model", T_EASY, "")
    add("kimi-k3-named", T_EASY, "kimi-k3")
    add("kimi-max-effort", T_EASY, "kimi-k3.1-pro", reasoning_effort="max")
    add("kimi-max-effort-k3", T_EASY, "kimi-k3", reasoning_effort="max")
    add("kimi-odd-effort", T_EASY, "kimi-k3.1-pro", reasoning_effort="turbo")
    add("kimi-medium-effort", T_EASY, "kimi-k3.1-pro", reasoning_effort="medium")
    add("kimi-big-context", T_EASY, "kimi-k3.1-pro", ctx=K.KimiContext(context_tokens=300_000))
    add("kimi-big-context-low-membership", T_EASY, "kimi-k3.1-pro",
        ctx=K.KimiContext(context_tokens=300_000, membership="moderato"))
    add("kimi-big-context-full-membership", T_EASY, "kimi-k3.1-pro",
        ctx=K.KimiContext(context_tokens=300_000, membership="allegretto"), reasoning_effort="max")
    add("kimi-other-vendor", T_EASY, "claude-opus-5")
    add("kimi-unknown-kimi", T_EASY, "kimi-k3.1-pro-highspeed")
    try:
        K.decide_kimi(body(T_EASY, "kimi-k2.7-code"), CFG)
    except K.DeprecationError as err:
        # app.py records this row with the size "passthrough" and the text of the error.
        out.append(("kimi-k2-retired", "fingerprints_kimi.DeprecationError", str(err), "passthrough", "call", None))
    return out


# What app.py writes. It cannot be imported without its server, so each text is typed from the
# line named in `note`, with made-up values. A second check reads app.py with `ast`.
def app_source_entries():
    S = "source"
    rows = [
        ("app-namespace-passthrough", "app._namespace_passthrough", "passthrough",
         "model id names a provider namespace; this endpoint holds no same-namespace route map -- passthrough",
         "app.py: _namespace_passthrough"),
        ("app-hf-pinned", "app._provider_decision", "passthrough",
         "hf: pinned to the cheapest live provider 'sail' in today's price sheet -- no saving claimed",
         "app.py: _provider_decision, hf branch"),
        ("app-provider-not-routed", "app._provider_decision", "passthrough",
         "tgi: Cheaper does not route on this provider -- passthrough", "app.py: _provider_decision, through()"),
        ("app-vendor-not-enabled", "app._provider_decision", "passthrough",
         "openrouter: routing not enabled for vendor 'acme' (CHEAPER_OPENROUTER_ROUTE_VENDORS) -- passthrough",
         "app.py: _provider_decision, through()"),
        ("app-variant-sku", "app._provider_decision", "passthrough",
         "openrouter: variant SKU is never substituted -- passthrough", "app.py: _provider_decision, through()"),
        ("app-no-route-map", "app._provider_decision", "passthrough",
         "openrouter: no reviewed route map for vendor 'acme' -- passthrough", "app.py: _provider_decision, through()"),
        ("app-not-in-catalog", "app._provider_decision", "passthrough",
         "openrouter: requested model is not in the reviewed catalog -- passthrough", "app.py: _provider_decision, through()"),
        ("app-no-slug", "app._provider_decision", "passthrough",
         "openrouter: target 'claude-haiku-5-5' has no OpenRouter slug in today's price sheet -- passthrough",
         "app.py: _provider_decision, through()"),
        ("app-not-provably-cheaper", "app._provider_decision", "passthrough",
         "openrouter: target 'anthropic/claude-haiku-5-5' is not provably cheaper on the reviewed catalog -- passthrough",
         "app.py: _provider_decision, through()"),
        ("app-openrouter-wraps-passthrough", "app._provider_decision", "passthrough",
         "openrouter: no escalation signal matched (0/2 moderate); capped to requested 'haiku' (upgrades disabled)",
         "app.py: _provider_decision, `openrouter: {d.reason}`"),
        ("app-openrouter-slug", "app._provider_decision", "haiku",
         "no escalation signal matched (0/2 moderate); openrouter slug anthropic/claude-haiku-5-5",
         "app.py: _provider_decision, last line"),
        ("app-low-stakes", "app._low_stakes_decision", "haiku",
         "low-stakes request (no escalation or moderate signal); operator-chosen low-stakes model acme/small-1",
         "app.py: _low_stakes_decision"),
        # Not reachable by a call: every plan that exists reaches the cheapest Gemini model, and no
        # candidate asks for more effort than its model publishes. Typed from fingerprints_gemini.py.
        ("gemini-source-nothing-on-plan", "fingerprints_gemini.decide_gemini", "passthrough",
         "plan: planning cue /design/; nothing on plan 'free' serves this class (gemini-4-carbon not on plan "
         "'free'; gemini-4-neon not on plan 'free') -- passthrough",
         "fingerprints_gemini.py: decide_gemini, last return"),
        ("gemini-source-effort-not-published", "fingerprints_gemini.clamp_effort", "haiku",
         "triage: no risk/planning/repo-wide cue (no escalation signal matched (0/2 moderate)); effort 'high' "
         "clamped to 'low': gemini-3.8-flash publishes no 'high'",
         "fingerprints_gemini.py: clamp_effort"),
    ]
    return [(eid, w, text, tier, S, note) for eid, w, tier, text, note in rows]


def cut_scenarios(heads):
    """Reasons whose outcome the 300 character cut removed. The head is a REAL reason that is already
    longer than the cut (a Qwen call that compared three providers, 340 characters); the tail is the text a
    writer adds after it, taken from the writer's own f-string, so the tail lies wholly beyond the cut. They
    are composed because no real call that long ends in one of these tails, so each is labelled
    `from: source` and the way it was made is in `note`."""
    head = heads["qwen-providers-compared"]
    tails = [
        ("cut-capped-to-requested", "capped to requested", "; capped to requested 'sonnet' (upgrades disabled)", "sonnet",
         "router.py decide: `{reason}; capped to requested '{req}' (upgrades disabled)`"),
        ("cut-raised-to-min-tier", "raised to min_tier", "; raised to min_tier 'sonnet'", "sonnet",
         "router.py decide: `{reason}; raised to min_tier '{min_tier}'`"),
        ("cut-dollar-ceiling", "dollar ceiling", "; dollar ceiling: claude-haiku-5-5 costs <= requested", "haiku",
         "router.py decide: `{reason}; dollar ceiling: {model} costs <= requested`"),
        ("cut-success-bias", "success_bias", "; success_bias advice: one step down to 'haiku'", "haiku",
         "router.py decide: `{reason}; success_bias advice: one step down to '{bias_tier}'`"),
        ("cut-no-model-both-cheaper", "both cheaper", "; no configured model is both cheaper than requested and at/above the 'opus' quality floor -- passthrough", "passthrough",
         "router.py decide: `{reason}; no configured model is both cheaper than requested and at/above the '{floor}' quality floor -- passthrough`"),
        ("cut-passthrough-only-by-size", "passthrough", "; capped to requested 'haiku' (upgrades disabled)", "passthrough",
         "a kept call whose reason ended before the text that says so: only the size marks it"),
        ("cut-quota-fallback", "meta_fallback", "; meta_fallback: quota exhausted on anthropic, substituted meta/llama-4-maverick", "haiku",
         "router.py meta_fallback_route: `{route.reason}; meta_fallback: quota exhausted on {fam}, substituted {route.model}`"),
        ("cut-plan-refused", "refused", "; refused: Coding Plan bans direct API calls: harness 'other' is not one of claude-code, codex, cline", "passthrough",
         "router.py decide_qwen: `{reason}; refused: ` + refusals"),
    ]
    out = []
    for eid, _m, tail, tier, note in tails:
        out.append((eid, "composed", head + tail, tier, "source", "a real Qwen reason of 340 characters, then " + note))
    return out


def reasons_entries():
    groups = []
    heads = {}
    for fn in (claude_scenarios, meta_scenarios, qwen_scenarios, gemini_scenarios, kimi_scenarios):
        groups.extend(fn())
    for eid, _w, reason, _t, _s, _n in groups:
        heads[eid] = reason
    groups.extend(app_source_entries())
    groups.extend(cut_scenarios(heads))
    seen = set()
    out = []
    for eid, w, reason, tier, source, note in groups:
        assert eid not in seen, eid
        seen.add(eid)
        out.append(entry(eid, w, reason, tier, source, note))
    return out


# ------------------------------------------------------------------------------------------
# Codes and labels
# ------------------------------------------------------------------------------------------
def unpriced_codes():
    """store.REASONS (seven, repeated in derive.js) and the five of metrics.py."""
    codes = sorted(set(store.REASONS.values()))
    five = ["estimated_usage", "non_2xx", "undatable", "model_not_in_catalog", "cache_state_indeterminate"]
    # The first two come out of the real function; the others are the strings metrics.py writes.
    assert metrics.row_is_priceable(200, "estimate") == (False, "estimated_usage")
    assert metrics.row_is_priceable(500, "body") == (False, "non_2xx")
    return {"store": codes, "metrics": five}


def stand_down():
    path = APP / "skip_reasons.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"classes": data["classes"],
            "reasons": [{"code": k, "class": v["class"]} for k, v in sorted(data["reasons"].items())]}


RANK_CODES = ["not_ranked_state", "overhead_unmeasured", "overhead_too_high", "quality_not_measured", "not_a_row"]
PERIOD_LABELS = ["store_newer_than_reader", "state_unreadable", "not_covered", "dollars_suppressed",
                 "partial_coverage", "incomplete", "provisional", "tombstoned", "dated_by_frozen_day"]
ROW_IDS = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "9a", "9b", "9c", "9d", "10", "11", "12", "12a",
           "13", "14", "14a", "15", "16"]

# Row markers, only to prove coverage from this side. cli/test/plain_reasons.test.js proves it again with the
# real rows of plain_reasons.js.
ROW_MARKERS = {
    "1": ["cross-vendor substitution refused", "family, not Google"],
    "2": ["is a Kimi K2-series model"],
    "3": ["; refused: "],
    "4": ["is both cheaper", "is not provably cheaper", " > requested"],
    "5": ["meta_fallback: quota exhausted on"],
    "6": ["pinned to the cheapest live provider"],
    "7": ["falling back to sequential"],
    "8": ["passthrough", "nothing to substitute", "kept as requested", "upgrades are disabled -- kept"],
    "9": ["request names the Orchestrator"],
    "9a": ["raised to min_tier"],
    "9b": ["dollar ceiling: "],
    "9c": ["success_bias advice"],
    "9d": ["operator-chosen low-stakes model"],
    "10": ["caller-supplied task class"],
    "11": ["capped to requested"],
    "12": ["auto-escalate:", "risk vocabulary"],
    "12a": ["planning cue /"],
    "13": ["no escalation signal matched", "simple/short request", "low-stakes request", "no risk/planning/repo-wide cue"],
    "14": ["moderate task signals", "moderate signals ("],
    "14a": ["repo-wide cue /"],
    "15": ["cheap-model triage verdict"],
    "16": ["kimi-k3"],
}
CUT_ROWS = ["3", "4", "5", "8", "9a", "9b", "9c", "11"]


def build():
    entries = reasons_entries()
    doc = {
        "about": "Generated by cli/assets/gateway/tests/test_reason_corpus.py (--write). One entry per branch of each writer of a "
                 "routing reason, made by calling the real functions with made-up requests; entries marked from=source are "
                 "typed from the source because they cannot be reached by a call here. `reason` is as stored (cut at 300 "
                 "characters); `tier` is the size the call got, or passthrough when the model was kept.",
        "max_stored": MAX_STORED,
        "reasons": [{k: v for k, v in e.items() if not k.startswith("_")} for e in entries],
        "unpriced": unpriced_codes(),
        "stand_down": stand_down(),
        "rank": RANK_CODES,
        "periods": PERIOD_LABELS,
    }
    return doc, entries


# ------------------------------------------------------------------------------------------
# Reading the writers
# ------------------------------------------------------------------------------------------
WRITER_FILES = ["router.py", "fingerprints_gemini.py", "fingerprints_kimi.py", "fingerprints_qwen.py"]
APP_FILE = "app.py"
TARGET_NAMES = {"reason", "why", "note", "base", "notes", "reasons", "skipped", "corrections"}
CALL_NAMES = {"_passthrough", "_meta_passthrough", "through", "passthrough", "Selection"}
APPEND_OWNERS = {"reasons", "notes", "skipped", "corrections"}
APP_FUNCTIONS = {"_namespace_passthrough", "_provider_decision", "_low_stakes_decision"}


def _strings(node):
    out = []
    for sub in ast.walk(node):
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            out.append(sub.value)
    return out


def _is_name(node, names):
    return isinstance(node, ast.Name) and node.id in names


def _target_has(target, names):
    return any(_is_name(n, names) for n in ast.walk(target))


def fragments_of(source, only_functions=None):
    """Every piece of text that can reach a reason in `source`: constant strings and the constant parts
    of f-strings, in a call of `reason=`, in an assignment to one of TARGET_NAMES, in the arguments of a
    passthrough helper and in `reasons.append(...)` and its kin. Pieces shorter than 8 characters are
    punctuation and glue."""
    tree = ast.parse(source)
    parts = []

    def take(node):
        for s in _strings(node):
            t = s.strip()
            if len(t) >= 8 and any(ch.isalpha() for ch in t):
                parts.append(s)

    scopes = [tree]
    if only_functions is not None:
        scopes = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                  and n.name in only_functions]
    for scope in scopes:
        for node in ast.walk(scope):
            if isinstance(node, ast.Call):
                for kw in node.keywords:
                    if kw.arg == "reason":
                        take(kw.value)
                fn = node.func
                name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
                if name in CALL_NAMES:
                    for a in node.args:
                        take(a)
                if name == "append" and isinstance(fn, ast.Attribute) and _is_name(fn.value, APPEND_OWNERS):
                    for a in node.args:
                        take(a)
            elif isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                if any(_target_has(t, TARGET_NAMES) for t in targets) and node.value is not None:
                    take(node.value)
            elif isinstance(node, ast.FunctionDef) and node.name == "_content_tier":
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Return) and sub.value is not None:
                        take(sub.value)
    return parts


def constant_parts(frag):
    return frag


def uncovered(fragments, fulls):
    """Fragments that appear in no entry's full text."""
    blob = "\n".join(fulls)
    return sorted({f for f in fragments if f not in blob})


# ------------------------------------------------------------------------------------------
# Tests
# ------------------------------------------------------------------------------------------
def _fulls(entries):
    return [e["_full"] for e in entries]


def test_the_committed_list_is_current():
    doc, _ = build()
    assert FIXTURE.exists(), f"missing {FIXTURE}; run: python3 -I {Path(__file__).name} --write"
    committed = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert committed == doc, "reason_corpus.json is out of date: rerun with --write and read the diff"


def test_every_entry_is_real_and_not_empty():
    _, entries = build()
    assert len(entries) >= 100, len(entries)
    calls = [e for e in entries if e["from"] == "call"]
    assert len(calls) >= 80, len(calls)
    ids = [e["id"] for e in entries]
    assert len(ids) == len(set(ids))
    for e in entries:
        assert e["reason"], e["id"]
        assert len(e["reason"]) <= MAX_STORED, e["id"]
        assert e["tier"] in ("haiku", "sonnet", "opus", "passthrough"), (e["id"], e["tier"])


def test_every_writer_fragment_has_an_entry():
    _, entries = build()
    fulls = _fulls(entries)
    for name in WRITER_FILES:
        frags = fragments_of((APP / name).read_text(encoding="utf-8"))
        assert len(frags) >= 3, (name, "the reader found almost nothing; the check would pass over an empty set")
        missing = uncovered(frags, fulls)
        assert not missing, f"{name}: text that can reach a reason has no entry: {missing}"
    frags = fragments_of((APP / APP_FILE).read_text(encoding="utf-8"), only_functions=APP_FUNCTIONS)
    assert len(frags) >= 8, len(frags)
    missing = uncovered(frags, fulls)
    assert not missing, f"app.py: text that can reach a reason has no entry: {missing}"


def test_a_branch_planted_in_a_copied_source_is_caught():
    _, entries = build()
    fulls = _fulls(entries)
    src = (APP / "router.py").read_text(encoding="utf-8")
    anchor = "reason = f\"{reason}; raised to min_tier '{min_tier}'\""
    assert src.count(anchor) >= 1, "the anchor of the plant is gone: the test cannot plant"
    planted = src.replace(anchor, anchor + "\n        reason = f\"{reason}; a brand new branch the list has never seen\"", 1)
    assert planted != src
    assert uncovered(fragments_of(src), fulls) == [], "the untouched source must be fully covered"
    missing = uncovered(fragments_of(planted), fulls)
    assert any("brand new branch" in m for m in missing), missing


def test_every_row_of_the_sentence_table_has_an_entry():
    _, entries = build()
    for row in ROW_IDS:
        marks = ROW_MARKERS[row]
        hit = [e for e in entries if any(m in e["reason"] for m in marks) or (row == "8" and e["tier"] == "passthrough")]
        assert hit, f"row {row} has no entry"


def test_a_cut_reason_exists_for_each_row_that_loses_its_outcome():
    _, entries = build()
    for row in CUT_ROWS:
        marks = ROW_MARKERS[row]
        hit = [e for e in entries if e.get("cut") and any(m in e["_full"] and m not in e["reason"] for m in marks)]
        assert hit, f"row {row}: no entry whose cut removed its text"


def test_the_cut_entries_are_really_cut():
    _, entries = build()
    cut = [e for e in entries if e.get("cut")]
    assert len(cut) >= len(CUT_ROWS), len(cut)
    for e in cut:
        assert e["full_len"] > MAX_STORED and len(e["reason"]) == MAX_STORED, e["id"]


def test_every_code_and_label_is_listed():
    codes = unpriced_codes()
    assert len(codes["store"]) == 7, codes["store"]
    assert set(codes["store"]) == {"non_2xx", "undated", "served_not_in_catalog", "baseline_not_in_catalog",
                                   "no_baseline", "cost_unavailable", "cache_state_indeterminate"}
    assert len(codes["metrics"]) == 5
    sd = stand_down()
    assert set(sd["classes"]) == {"plumbing", "workload", "error", "unclassified"}
    assert len(sd["reasons"]) >= 90, len(sd["reasons"])
    assert {r["class"] for r in sd["reasons"]} <= set(sd["classes"])
    assert len(RANK_CODES) == 5 and len(PERIOD_LABELS) == 9


def test_the_period_labels_are_the_ones_reporting_py_writes():
    tree = ast.parse((APP / "reporting.py").read_text(encoding="utf-8"))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "append" \
                and _is_name(node.func.value, {"labels"}):
            for a in node.args:
                if isinstance(a, ast.Constant) and isinstance(a.value, str):
                    found.add(a.value)
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value == "labels" and isinstance(v, ast.List):
                    for el in v.elts:
                        if isinstance(el, ast.Constant) and isinstance(el.value, str):
                            found.add(el.value)
    assert len(found) >= 5, found
    assert found <= set(PERIOD_LABELS), f"reporting.py writes a label this list lacks: {sorted(found - set(PERIOD_LABELS))}"
    missing = set(PERIOD_LABELS) - found
    assert not missing, f"the list holds labels reporting.py no longer writes: {sorted(missing)}"


if __name__ == "__main__":
    doc, entries = build()
    if "--write" in sys.argv:
        FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        FIXTURE.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print("wrote", FIXTURE, len(entries), "entries")
    fromsrc = [e for e in entries if e["from"] == "source"]
    print(f"entries: {len(entries)} (calls {len(entries) - len(fromsrc)}, from source {len(fromsrc)}, cut {sum(1 for e in entries if e.get('cut'))})")
    print("from source:", ", ".join(e["id"] for e in fromsrc))
    if "--list" in sys.argv:
        for e in entries:
            print(f"{e['id']:40s} {e['tier']:12s} {e['full_len']:4d} | {e['reason']}")
        fulls = _fulls(entries)
        for name in WRITER_FILES:
            m = uncovered(fragments_of((APP / name).read_text(encoding="utf-8")), fulls)
            print("UNCOVERED", name, m)
        m = uncovered(fragments_of((APP / APP_FILE).read_text(encoding="utf-8"), only_functions=APP_FUNCTIONS), fulls)
        print("UNCOVERED app.py", m)
