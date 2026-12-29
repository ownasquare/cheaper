"""attribution_classes: how each feature books its value, whether it acts or only observes, and how risky it is (design 5.6).

Everything here is DERIVED from `features.FEATURES` and `layer_catalog`, with one small table of reviewed exceptions
(`OVERRIDES`, each with the file and line of its emitter) for the layers that write their own ledger rows. A test fails when
a registered feature has no class, when a class contradicts a probe of the layer stage, when an override or a clamp names a
missing id or a marker the module no longer contains, and the counts it prints are recomputed, never pinned.

PUBLIC API (never raises)
  feature_traits(fid)  -> {"books", "trait", "risk"}      an unknown id is {"unregistered", "acting", "param_change"}
  token_class(fid)     -> "in_tok" | "out_tok" | "cache_read"   the rate class its estimates are valued at (default in_tok)
  skip_class(reason, layer=None) -> "plumbing" | "workload" | "error" | "unclassified"
  normalize_reason(reason)       -> the reason as stored: the codec form if it is listed in skip_reasons.json, else "other"

BOOKS (what reaches `layer_events`)
  row_on_apply    books a row only when it applied and the call succeeded (every catalog `code` layer that really rewrites,
                  `layer_catalog.BOOKED_NAMES`, hoist, delta, nonllm_compress, resize, trim, tool_diet)
  row_shadow_est  also books shadow rows that carry a hypothetical estimate (ast_diff, incremental_inject)
  row_observation books zero-token observation rows and claims no value (midstream_cap, quota, ...)
  row_blocked     designed to book but cannot through the generic stage today: its post-usage step returns early unless
                  `usage_source == "body"`, which the stage's normalised usage never carries (loop_unroll, partial_eval,
                  substring_hoist, pre_inject; READ at the guards, see OVERRIDES)
  counters_only   process-local counters only (every other wired layer, and a `code` layer that only measures)
  not_wired       a registry row with `wired = False`
  routing_switch  not a layer: its environment name is not `CHEAPER_LAYER_*` (grok_effort, meta_fallback)

TRAIT: `observer` when the layer cannot change a request in `on`: catalog kind plan or advise, no `on` state, class
row_observation, a summary that says it only observes, measures or advises, a measure-only `code` layer, or an `on` that its own
module clamps to shadow (CLAMPED_ON, each with the marker its module contains). Everything else is `acting`.
RISK: observer, routing, output_shaping, lossless_rewrite, lossy_rewrite (the default for an acting rewrite), param_change.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

import features
import layer_catalog

BOOKS = ("row_on_apply", "row_shadow_est", "row_observation", "row_blocked", "counters_only", "not_wired", "routing_switch")
TRAITS = ("acting", "observer")
RISKS = ("observer", "param_change", "lossless_rewrite", "lossy_rewrite", "output_shaping", "routing")
TOKEN_CLASSES = ("in_tok", "out_tok", "cache_read")
SKIP_CLASSES = ("plumbing", "workload", "error", "unclassified")
UNREGISTERED = {"books": "unregistered", "trait": "acting", "risk": "param_change"}
SKIP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "skip_reasons.json")
_ENV_LAYER = "CHEAPER_LAYER_"

# Layers that write their own ledger rows or are written by their own seam. Each entry: id -> (class, evidence). Evidence is
# the emitter that was READ (file:line at the commit this table was written); `scripts` and tests re-check the files.
OVERRIDES = {
    "hoist": ("row_on_apply", ("more_layers.py:88 _ROW_LAYERS", "cache_prefix.py:356 est only when applied")),
    "delta": ("row_on_apply", ("more_layers.py:88 _ROW_LAYERS", "cache_prefix.py:356 est only when applied")),
    "nonllm_compress": ("row_on_apply", ("more_layers.py:88 _ROW_LAYERS", "nonllm_compress.py:420")),
    "resize": ("row_on_apply", ("more_layers.py:117 _record_resize",)),
    "trim": ("row_on_apply", ("layers.py:463 record_event(LAYER_TRIM, token_class=cache_read)",)),
    "tool_diet": ("row_on_apply", ("tool_diet.py:508 record_event net rows, token_class in_tok",
                                   "tool_diet.py:483 post_usage takes record_event, model and request_id, which call_post passes")),
    "ast_diff": ("row_shadow_est", ("ast_diff.py:722 ctx.record_event, token_class cache_read",
                                "ast_diff.py:645 pre_forward takes record_event and model, so the ctx holds the writer",
                                "ast_diff.py:711 the guard accepts usage_source None, which is what the stage passes")),
    "incremental_inject": ("row_shadow_est", ("incremental_inject.py:987 record_event first row (in_tok); the resent row 994 is a second layer id, incremental_inject_resent, that is not registered",
                                         "incremental_inject.py:953 post_usage takes record_event, model and request_id",
                                         "incremental_inject.py:969 the guard accepts usage_source None")),
    "loop_unroll": ("row_blocked", ("loop_unroll.py:599 usage_source guard", "loop_unroll.py:608")),
    "partial_eval": ("row_blocked", ("partial_eval.py:591 usage_source guard", "partial_eval.py:603")),
    "substring_hoist": ("row_blocked", ("substring_hoist.py:657 usage_source guard", "substring_hoist.py:662,673")),
    "pre_inject": ("row_blocked", ("pre_inject.py:564 record_event(...) is guarded by `record_event is not None`",
                                   "pre_inject.py:592 module-level pre_forward(**kw) is given only headers, env, session, "
                                   "sink (layer_catalog._VAR_KW_SAFE), so record_event stays None")),
    "midstream_cap": ("row_observation", ("midstream_cap.py:119 tokens_avoided=0",)),
    "quota": ("row_observation", ("quota_scheduler.py:736 tokens_avoided=0",)),
    "session_tool_share": ("row_observation", ("session_tool_share.py:315 tokens_avoided=0",)),
    "constrain": ("row_observation", ("constrained_decode.py:441 tokens_avoided=0",)),
    "success_bias": ("row_observation", ("success_bias.py:424,619 tokens_avoided=0",)),
    "terminate_shadow": ("row_observation", ("layers.py:497 tokens_avoided=0 on purpose",)),
}
# Layers whose `on` is clamped to shadow by their own module, and the marker text that module contains (the critic's rule).
CLAMPED_ON = {
    "block_merge": ("block_merge.py", "on is measured as shadow"),
    "depth_limit": ("depth_limit.py", "on_is_shadow"),
    "early_exit": ("early_exit.py", "on_is_shadow"),
    "prefix_fork": ("prefix_fork.py", "on_unsupported"),
    "pattern": ("pattern_cache.py", "on_clamped"),
    "cluster": ("cluster_reuse.py", "on_is_shadow"),
    "max_tokens_adapt": ("max_tokens_adapt.py", "on_is_shadow"),
    "prune": ("importance_prune.py", "on_ignored"),
    "tool_subset": ("tool_subset.py", "on_ignored"),
    "session_tool_share": ("session_tool_share.py", "on_unsupported"),
    "pre_inject": ("pre_inject.py", "on_not_built"),
    "prefetch": ("prefetch.py", "no_managed_key"),
    "midstream_cap": ("midstream_cap.py", "\"watch\" if plan.eligible"),       # no mode branch at all: on reads as shadow
}
_RISK_OVERRIDES = {"hoist": "lossless_rewrite", "delta": "lossless_rewrite", "budget": "output_shaping",
                   "structured_output": "output_shaping", "cascade": "routing", "decompose": "routing"}
# success_bias books zero-token observation rows (so the design calls its TRAIT observer: it claims no value), but in `on`
# it serves a share of requests a cheaper MODEL, so its RISK is routing whatever its trait.
_RISK_ALWAYS = {"success_bias": "routing"}
# Non-default rate classes, each with the module whose `record_event(...)` call states `token_class="..."` (READ). The ledger
# writer's own default is `cache_read`, so a self-booking layer is `in_tok` only where its site or the stage's writer says so:
# tool_diet.py:509, incremental_inject.py:988 (the first-appearance row) and more_layers.py (hoist, delta, resize, every
# stage-booked rewrite) all name `in_tok`.
TOKEN_OVERRIDES = {"trim": ("cache_read", "layers.py"), "substring_hoist": ("cache_read", "substring_hoist.py"),
                   "ast_diff": ("cache_read", "ast_diff.py"), "loop_unroll": ("cache_read", "loop_unroll.py"),
                   "partial_eval": ("cache_read", "partial_eval.py")}
_OBSERVER_WORDING = re.compile(
    r"^(?:observer(?:\s+and\s+advice)?\s+only|observe-only|measurement\s+only|measure\s+only|advisory|advises|advice\s+only"
    r"|shadow-only|library\s+\+\s+shadow)|\bon\s+(?:behaves|is\s+treated|is\s+measured|is\s+read)\b[^.]{0,40}\bshadow"
    r"|\btreated\s+as\s+shadow|\bmeasured\s+as\s+shadow|\bbehaves\s+exactly\s+like\s+shadow", re.I)
_LOSSLESS = re.compile(r"\blossless\b", re.I)
_MEASURE_ONLY = re.compile(r"^MEASURE ONLY", re.I)


def _catalog_kinds() -> dict:
    return {r["id"]: r.get("kind", "code") for r in list(layer_catalog.ROWS) + list(layer_catalog.NEW_ROWS)}


def _catalog_summaries() -> dict:
    return {r["id"]: r.get("summary", "") for r in list(layer_catalog.ROWS) + list(layer_catalog.NEW_ROWS)}


def measure_only_ids() -> tuple:
    """Catalog `code` layers whose own summary says they only measure (they never rewrite, so they never book)."""
    kinds, summ = _catalog_kinds(), _catalog_summaries()
    return tuple(i for i, k in kinds.items() if k == "code" and _MEASURE_ONLY.match(summ.get(i, "")))


def _stage_booked() -> frozenset:
    """Layers whose apply event the generic stage books (`more_layers._BOOKED`), minus the measure-only ones."""
    return (frozenset(layer_catalog.CODE_NAMES) | frozenset(layer_catalog.BOOKED_NAMES)) - frozenset(measure_only_ids())


def _derive_books(f: Any, booked: frozenset) -> str:
    if not f.wired:
        return "not_wired"
    if not str(f.env).startswith(_ENV_LAYER):
        return "routing_switch"
    if f.id in OVERRIDES:
        return OVERRIDES[f.id][0]
    return "row_on_apply" if f.id in booked else "counters_only"


def _derive_trait(f: Any, books: str, kinds: dict, measure_only: tuple) -> str:
    kind = kinds.get(f.id)
    if kind in ("plan", "advise") or "on" not in f.states or books == "row_observation":
        return "observer"
    if f.id in measure_only or f.id in CLAMPED_ON or _OBSERVER_WORDING.search(f.summary or ""):
        return "observer"
    return "acting"


def _derive_risk(f: Any, books: str, trait: str, kinds: dict) -> str:
    if books == "routing_switch":
        return "routing"
    if f.id in _RISK_ALWAYS:
        return _RISK_ALWAYS[f.id]
    if f.id in _RISK_OVERRIDES and trait == "acting":
        return _RISK_OVERRIDES[f.id]
    if trait == "observer":
        return "observer"
    if _LOSSLESS.search(f.summary or ""):
        return "lossless_rewrite"
    return "lossy_rewrite"


def _derive_token_class(f: Any, risk: str) -> str:
    if f.id in TOKEN_OVERRIDES:
        return TOKEN_OVERRIDES[f.id][0]
    if risk == "output_shaping" or str(f.group) == "Output length":
        return "out_tok"
    return "in_tok"


def _build() -> dict:
    kinds, mo, booked = _catalog_kinds(), measure_only_ids(), _stage_booked()
    out: dict = {}
    for f in features.FEATURES:
        if f.id in features.CLIENT_SIDE:          # no gateway request passes through it: nothing to attribute
            continue
        books = _derive_books(f, booked)
        trait = _derive_trait(f, books, kinds, mo)
        risk = _derive_risk(f, books, trait, kinds)
        out[f.id] = {"books": books, "trait": trait, "risk": risk, "token_class": _derive_token_class(f, risk)}
    return out


_TABLE: dict = {}


def _table() -> dict:
    global _TABLE
    if not _TABLE:
        _TABLE = _build()
    return _TABLE


def all_traits() -> dict:
    """`{id: {books, trait, risk, token_class}}` for every registered feature (a copy; recomputed from the registry once)."""
    return {k: dict(v) for k, v in _table().items()}


def feature_traits(fid: Any) -> dict:
    """`{"books", "trait", "risk"}` for a feature id; an id that is not registered is `UNREGISTERED`. Never raises."""
    try:
        row = _table().get(fid) if isinstance(fid, str) else None
        if row is None:
            return dict(UNREGISTERED)
        return {"books": row["books"], "trait": row["trait"], "risk": row["risk"]}
    except Exception:
        return dict(UNREGISTERED)


def token_class(fid: Any) -> str:
    """The rate class `fid`'s estimates are valued at: `out_tok` for output-shaping layers (the tokens avoided were never
    written), `cache_read` for the layers that clear or point at cached text, else `in_tok`. Never raises."""
    try:
        row = _table().get(fid) if isinstance(fid, str) else None
        return row["token_class"] if row else "in_tok"
    except Exception:
        return "in_tok"


# ---------------------------------------------------------------------------------------------- skip reasons
_NOT_CODEC = re.compile(r"[^a-z0-9_]")


def codec_form(reason: Any) -> str:
    """A reason as the per-call codec stores it: lowercase, anything outside `[a-z0-9_]` becomes `_`, at most 24 characters.
    `error:<Type>` collapses to `error`. A non-string is the empty string."""
    if not isinstance(reason, str):
        return ""
    text = reason.strip().lower()
    if text.startswith("error:"):
        return "error"
    return _NOT_CODEC.sub("_", text)[:24]


def load_skip_reasons(path: str | None = None) -> dict:
    """Read `skip_reasons.json`: `{reasons: {key: class}, layers: {layer: {key: class}}, evidence: {key: [...]}, problems}`.
    Never raises; a bad entry is skipped and named in `problems` (an entry whose key is not already in codec form, whose
    class is unknown, or that names more than 24 characters)."""
    out: dict = {"reasons": {}, "layers": {}, "evidence": {}, "problems": []}
    try:
        with open(path or SKIP_FILE, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
        if not isinstance(doc, dict) or doc.get("schema") != 1:
            raise ValueError("schema")
    except (OSError, ValueError):
        out["problems"].append("unreadable_file")
        return out

    def ok(key: Any, cls: Any) -> bool:
        return isinstance(key, str) and key == codec_form(key) and 1 <= len(key) <= 24 and cls in SKIP_CLASSES

    for key, entry in (doc.get("reasons") if isinstance(doc.get("reasons"), dict) else {}).items():
        cls = entry.get("class") if isinstance(entry, dict) else None
        if not ok(key, cls):
            out["problems"].append("bad_entry")
            continue
        out["reasons"][key] = cls
        ev = entry.get("emitters")
        out["evidence"][key] = [e for e in ev if isinstance(e, str)] if isinstance(ev, list) else []
    for layer, rows in (doc.get("layer_overrides") if isinstance(doc.get("layer_overrides"), dict) else {}).items():
        for key, cls in (rows.items() if isinstance(rows, dict) else []):
            if isinstance(layer, str) and ok(key, cls):
                out["layers"].setdefault(layer, {})[key] = cls
            else:
                out["problems"].append("bad_entry")
    return out


_SKIP = load_skip_reasons()


def skip_problems() -> list:
    return list(_SKIP["problems"])


def listed_reasons() -> dict:
    """`{reason: class}` as shipped (a copy)."""
    return dict(_SKIP["reasons"])


def skip_class(reason: Any, layer: Any = None) -> str:
    """`plumbing` (Cheaper can fix it), `workload` (the request offered nothing to act on), `error`, or `unclassified`. A
    reason that is missing, not a string or not listed is `unclassified`: it can block a verdict but never counts as "the
    traffic offered nothing". `layer` selects a per-layer reading when the same word means different things."""
    try:
        key = codec_form(reason)
        if not key:
            return "unclassified"
        if isinstance(layer, str):
            hit = _SKIP["layers"].get(layer, {}).get(key)
            if hit:
                return hit
        return _SKIP["reasons"].get(key, "unclassified")
    except Exception:
        return "unclassified"


def normalize_reason(reason: Any) -> str:
    """The reason as it may be STORED: its codec form when it is listed in `skip_reasons.json`, otherwise `other`."""
    key = codec_form(reason)
    return key if key and (key in _SKIP["reasons"]) else "other"
