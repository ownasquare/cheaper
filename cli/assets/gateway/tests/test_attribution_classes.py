"""Tests for attribution_classes: how each feature books, whether it acts or observes, and the skip-reason classes.

Counts are RECOMPUTED from the registry, never pinned. The derivation is compared with the survey's per-feature table by id
(`attribution_classification_survey.tsv`, taken at an older base); ids that are new or gone since the survey are reported
separately and are never a failure, a real disagreement always is.
"""
from __future__ import annotations

import collections
import csv
import importlib
import importlib.util
import json
import os
import re
import sys

import pytest

import features
import layer_catalog as lc
import layer_kit as lk


def _load(name):
    """The module under test: the shipped one, or the mutated copy the mutation driver points at."""
    path = os.environ.get("CHEAPER_UNDER_TEST_" + name.upper())
    if not path:
        return importlib.import_module(name)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _identity(mod, name):
    want = os.environ.get("CHEAPER_UNDER_TEST_" + name.upper())
    if want:
        assert os.path.samefile(mod.__file__, want)
    else:
        assert os.path.basename(mod.__file__) == name + ".py"


ac = _load("attribution_classes")


def test_module_under_test_is_the_expected_file():
    _identity(ac, "attribution_classes")


APP = os.path.dirname(os.path.abspath(features.__file__))
SURVEY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "attribution_classification_survey.tsv")
BUCKET = {"A": "row_on_apply", "B": "row_shadow_est", "C": "row_observation", "D": "counters_only", "E": "not_wired",
          "G": "row_blocked", "R": "routing_switch"}
TABLE = ac.all_traits()
FEATS = {f.id: f for f in features.FEATURES}


def _src(name):
    return open(os.path.join(APP, name), encoding="utf-8").read()


def test_every_registered_feature_has_a_class_a_trait_a_risk_and_a_token_class():
    assert len(TABLE) == len(features.FEATURES) - len(features.CLIENT_SIDE) >= 300
    for fid, row in TABLE.items():
        assert row["books"] in ac.BOOKS and row["trait"] in ac.TRAITS and row["risk"] in ac.RISKS, fid
        assert row["token_class"] in ac.TOKEN_CLASSES, fid
        assert ac.feature_traits(fid) == {k: row[k] for k in ("books", "trait", "risk")}
        assert ac.token_class(fid) == row["token_class"]
    counts = collections.Counter(r["books"] for r in TABLE.values())
    assert sum(counts.values()) == len(TABLE)
    assert counts["not_wired"] == sum(1 for f in features.FEATURES if not f.wired)
    assert counts["routing_switch"] == sum(1 for f in features.FEATURES if f.wired and not f.env.startswith("CHEAPER_LAYER_") and f.id not in features.CLIENT_SIDE)
    assert counts["row_on_apply"] > 100 and counts["counters_only"] > 50      # both big classes really exist


def test_the_derivation_agrees_with_the_survey_table_by_id():
    rows = list(csv.DictReader(open(SURVEY, encoding="utf-8"), delimiter="\t"))
    assert len(rows) >= 300 and {r["bucket"][0] for r in rows} == set(BUCKET)
    survey = {r["id"]: BUCKET[r["bucket"][0]] for r in rows}
    new_since_survey = sorted(set(TABLE) - set(survey))
    gone_since_survey = sorted(set(survey) - set(TABLE))
    disagree = [(i, survey[i], TABLE[i]["books"]) for i in sorted(set(survey) & set(TABLE)) if survey[i] != TABLE[i]["books"]]
    assert disagree == [], ("real disagreements (read the layer's module, never pin)", disagree,
                            "new ids", new_since_survey, "gone ids", gone_since_survey)
    assert len(set(survey) & set(TABLE)) >= 300


def test_routing_switches_are_exactly_the_registry_rows_that_are_not_layers():
    routing = sorted(i for i, r in TABLE.items() if r["books"] == "routing_switch")
    assert routing and all(FEATS[i].env.startswith("ROUTER_") for i in routing), routing
    assert all(TABLE[i]["risk"] == "routing" for i in routing)
    assert all(FEATS[i].env.startswith("CHEAPER_LAYER_") for i in TABLE if i not in routing and FEATS[i].wired)


def test_an_unregistered_or_garbage_id_is_a_safe_default_and_nothing_raises():
    want = {"books": "unregistered", "trait": "acting", "risk": "param_change"}
    for bad in ("no_such_feature", "", None, 5, [], {}, b"hoist", object(), "HOIST"):
        assert ac.feature_traits(bad) == want
        assert ac.token_class(bad) == "in_tok"
    assert ac.feature_traits("hoist")["books"] == "row_on_apply"


def test_stage_probe_a_synthetic_apply_books_exactly_the_layers_the_class_says():
    import more_layers

    def rows(layer, action, est=120, basis="probe", observed=None, applied=None):
        out = []
        sink = more_layers._Sink(lambda lid, **kw: out.append((lid, kw)), "claude-opus-5", "s1")
        sink.request_id = "rid-1"
        sink.record(lk.LayerEvent(layer, "on", action, action == "apply" if applied is None else applied, session="s1",
                                  est_tokens_avoided=est, est_basis=basis))
        sink.flush_code()
        return out

    measure_only = set(ac.measure_only_ids())
    booked = [i for i, r in TABLE.items() if r["books"] == "row_on_apply" and i in more_layers._BOOKED]
    unbooked = [i for i, r in TABLE.items() if r["books"] == "counters_only" and i not in measure_only
                and FEATS[i].wired and i not in more_layers._ROW_LAYERS]
    assert len(booked) > 100 and len(unbooked) > 50 and measure_only
    for i in booked:
        assert len(rows(i, "apply")) == 1, i                     # an applied rewrite books one row ...
        assert rows(i, "shadow") == [], i                        # ... and a shadow would-save books none
    for i in unbooked:
        assert rows(i, "apply") == [], i                         # a counters-only layer's apply event reaches no ledger
    for i in ("hoist", "delta", "nonllm_compress"):               # booked from the post-usage `observe` event, with an estimate
        assert TABLE[i]["books"] == "row_on_apply"
        assert len(rows(i, "observe", applied=True)) == 1 and rows(i, "observe", est=None) == [], i
        assert rows(i, "shadow") == [], i
    for i in ("tool_subset", "prune", "budget"):                  # observers the stage returns for before any booking
        assert TABLE[i]["books"] == "counters_only" and rows(i, "observe") == [], i


def test_row_blocked_layers_really_cannot_book_through_the_stage():
    import more_layers
    assert "usage_source" not in more_layers._USAGE_KEYS         # the stage hands post_usage a norm without usage_source
    for i, mod in (("loop_unroll", "loop_unroll.py"), ("partial_eval", "partial_eval.py"), ("substring_hoist", "substring_hoist.py")):
        assert TABLE[i]["books"] == "row_blocked"
        assert re.search(r'usage_source"\)\s*!=\s*"body"', _src(mod)), mod      # the guard that is always true under the stage
    import pre_inject
    kw = dict(record_event=1, model="m", provider="anthropic", headers={}, env={}, session="s", sink=None)
    assert set(lc._pick(pre_inject.pre_forward, kw)) == {"headers", "env", "session", "sink"}   # no record_event reaches it
    assert TABLE["pre_inject"]["books"] == "row_blocked"
    assert [i for i, r in TABLE.items() if r["books"] == "row_blocked"] == [
        i for i in TABLE if TABLE[i]["books"] == "row_blocked" and i in ac.OVERRIDES]


def test_token_class_is_what_the_emitting_site_states_never_the_ledger_default():
    """The ledger writer's default is cache_read: a site that omits the kwarg is valued at the cache-read rate."""
    for fid, (cls, mod) in ac.TOKEN_OVERRIDES.items():
        assert fid in FEATS and cls in ac.TOKEN_CLASSES and TABLE[fid]["token_class"] == cls, fid
        assert 'token_class="%s"' % cls in _src(mod), (fid, mod)
    for fid, mod in (("tool_diet", "tool_diet.py"), ("incremental_inject", "incremental_inject.py")):
        assert fid not in ac.TOKEN_OVERRIDES and 'token_class="in_tok"' in _src(mod), fid
    src = _src("metrics.py")
    assert 'token_class="cache_read"' in src.split("def record_layer_event", 1)[1].split(")", 1)[0] + ")"   # the writer's default


def test_self_booking_layers_are_reached_by_the_stage_and_pass_its_usage_guard():
    import ast_diff
    import incremental_inject
    import more_layers
    import tool_diet
    rec = lambda *a, **k: None
    pre = dict(provider="anthropic", headers={}, session="s", sink=None, env={}, model="m", record_event=rec)
    post = dict(sink=None, record_event=rec, model="m", request_id="r")
    assert {"record_event", "model"} <= set(lc._pick(ast_diff.pre_forward, pre))        # the ctx holds the writer
    assert "request_id" in lc._pick(ast_diff.post_usage, post)
    for mod in (tool_diet, incremental_inject):
        assert {"record_event", "model", "request_id"} <= set(lc._pick(mod.post_usage, post)), mod.__name__
    for fid in ("ast_diff", "tool_diet", "incremental_inject"):
        assert fid in lc.ADOPTED and fid not in lc.POST_ALWAYS and TABLE[fid]["books"] != "row_blocked", fid
    assert "usage_source" not in more_layers._USAGE_KEYS
    for mod in ("ast_diff.py", "incremental_inject.py"):                    # the guard these layers use ACCEPTS the stage's norm
        assert re.search(r'usage_source"\) not in \(None, "body"\)', _src(mod)), mod
        assert not re.search(r'usage_source"\)\s*!=\s*"body"', _src(mod)), mod
    assert "post_usage(ctx_s, u" in _src("more_layers.py") and "norm = {k: u.get(k) for k in _USAGE_KEYS}" in _src("more_layers.py")


def test_overrides_and_clamps_name_real_ids_files_and_markers():
    assert len(ac.OVERRIDES) >= 15 and len(ac.CLAMPED_ON) >= 10
    for fid, (cls, evidence) in ac.OVERRIDES.items():
        assert fid in FEATS and cls in ac.BOOKS and evidence, fid
        assert FEATS[fid].wired, fid
        if cls.startswith("row_"):
            files = {e.split(":")[0] for e in evidence if re.match(r"[a-z_0-9]+\.py:\d+", e)}
            assert files and all(os.path.isfile(os.path.join(APP, f)) for f in files), (fid, evidence)
            assert any("record_event" in _src(f) or "_ROW_LAYERS" in _src(f) for f in files), fid
            for e in evidence:                                     # the cited line must still exist
                m = re.match(r"([a-z_0-9]+\.py):(\d+)", e)
                if m:
                    assert int(m.group(2)) <= len(_src(m.group(1)).split("\n")), e
        assert TABLE[fid]["books"] == cls, fid
    for fid, (mod, marker) in ac.CLAMPED_ON.items():
        assert fid in FEATS and FEATS[fid].wired and TABLE[fid]["trait"] == "observer", fid
        assert marker in _src(mod), (fid, mod, marker)            # the module still clamps `on`, as read


# ------------------------------------------------------------------------------------------------- trait and risk
# The observers that are neither structural (catalog kind plan or advise, no `on` state, class row_observation, measure-only)
# nor impossible to review: derived from the summary wording or from a module that clamps `on` to shadow. Each was read.
REVIEWED_WORDING_OR_CLAMP_OBSERVERS = {
    "prefetch": "Observer only; on needs a managed key the gateway never holds (prefetch.py no_managed_key)",
    "topp_adapt": "Shadow-only planner; on is gated by write_disabled",
    "model_switch": "Advises only; never changes a request",
    "block_merge": "Measurement only; on is measured as shadow (block_merge.py)",
    "depth_limit": "Observer only; on_is_shadow counter",
    "early_exit": "Observer only; on_is_shadow counter",
    "prefix_fork": "Observer only; on_unsupported behaves as shadow",
    "effort_downgrade": "Advises only",
    "cluster": "Observer only; on_is_shadow reason",
    "parallelism_throttle": "Observer and advice only",
    "pre_inject": "Observer only; on_not_built behaves as shadow",
    "pattern": "Counts in memory only; on_clamped counter (pattern_cache.py)",
}


def test_observers_by_structure_wording_and_clamp_are_listed_and_reviewed():
    kinds, mo = ac._catalog_kinds(), set(ac.measure_only_ids())
    observers = {i for i, r in TABLE.items() if r["trait"] == "observer"}
    structural = {i for i in observers if kinds.get(i) in ("plan", "advise") or "on" not in FEATS[i].states
                  or TABLE[i]["books"] == "row_observation" or i in mo}
    rest = observers - structural
    assert len(structural) > 50 and mo, (len(structural), mo)
    assert rest == set(REVIEWED_WORDING_OR_CLAMP_OBSERVERS), (
        "a layer became an observer by wording or clamp and nobody read its module", sorted(rest ^ set(REVIEWED_WORDING_OR_CLAMP_OBSERVERS)))
    for fid in REVIEWED_WORDING_OR_CLAMP_OBSERVERS:
        assert fid in FEATS and FEATS[fid].wired
    # an `on` that really rewrites is acting: the positive controls
    for fid in ("hoist", "delta", "budget", "trim", "resize", "comment_strip", "nonllm_compress", "dup_line"):
        assert TABLE[fid]["trait"] == "acting", fid
    # every catalog code layer that is not measure-only is acting, every measure-only one is an observer
    code_layers = [i for i, k in kinds.items() if k == "code" and i in FEATS and FEATS[i].wired and "on" in FEATS[i].states]
    assert len(code_layers) > 100
    assert all(TABLE[i]["trait"] == ("observer" if i in mo else "acting") for i in code_layers)


def test_measure_only_code_layers_never_apply_while_a_real_rewriter_does():
    PY = "```python\n" + "".join("x%d = %d  # comment number %d that explains it at length\n" % (i, i, i) for i in range(30)) \
        + "async def f():\n    return await 1\nassert x1 == 1\nassert False\n```\n"        # long enough for a 280-character block floor
    body = {"model": "claude-opus-5", "max_tokens": 10, "system": "s " + PY,
            "messages": [{"role": "user", "content": "explain\n" + PY}]}

    def actions(name, mode):
        sink = lk.MemorySink()
        lc.call_layer(lc.load(name), json.loads(json.dumps(body)), provider="anthropic", headers={}, session="s1", sink=sink,
                      env={lk.ENV_PREFIX + name.upper(): mode}, model="claude-opus-5")
        return [e.action for e in sink.events]

    assert "apply" in actions("comment_strip", "on")                           # the probe can see an apply
    assert "apply" not in actions("comment_strip", "shadow")
    for name in ac.measure_only_ids():
        for mode in ("shadow", "on"):
            got = actions(name, mode)
            assert got and "apply" not in got, (name, mode, got)


def test_risk_and_token_class_rules():
    t = TABLE
    assert t["hoist"]["risk"] == t["delta"]["risk"] == "lossless_rewrite"
    assert t["budget"]["risk"] == t["structured_output"]["risk"] == "output_shaping"
    assert t["success_bias"]["trait"] == "observer" and t["success_bias"]["risk"] == "routing"    # it changes the MODEL in `on`
    assert t["grok_effort"]["risk"] == t["meta_fallback"]["risk"] == "routing"
    assert all(r["risk"] == "observer" for r in t.values() if r["trait"] == "observer" and r["books"] != "routing_switch"
               and r is not t["success_bias"])
    assert t["comment_strip"]["risk"] == "lossy_rewrite" and t["trim"]["risk"] == "lossy_rewrite"
    assert {r["risk"] for r in t.values()} <= set(ac.RISKS)
    assert t["budget"]["token_class"] == t["structured_output"]["token_class"] == "out_tok"
    assert {t[i]["token_class"] for i in ("trim", "substring_hoist", "ast_diff", "loop_unroll", "partial_eval")} == {"cache_read"}
    assert t["tool_diet"]["token_class"] == t["incremental_inject"]["token_class"] == "in_tok"
    assert t["hoist"]["token_class"] == t["comment_strip"]["token_class"] == "in_tok"
    out_tok = {i for i, r in t.items() if r["token_class"] == "out_tok"}
    assert out_tok and all(FEATS[i].group == "Output length" or t[i]["risk"] == "output_shaping" for i in out_tok)


# ------------------------------------------------------------------------------------------------------ skip reasons
def _doc():
    return json.load(open(ac.SKIP_FILE, encoding="utf-8"))


def test_skip_reasons_file_loads_clean_and_classifies_the_required_reasons():
    assert ac.skip_problems() == [] and len(ac.listed_reasons()) >= 60
    assert set(ac.listed_reasons().values()) == set(ac.SKIP_CLASSES)
    want = {"trim_active": "plumbing", "usage_unreported": "plumbing", "on_unsupported": "plumbing", "disable": "plumbing",
            "upstream_status": "plumbing", "learning": "unclassified", "no_session": "plumbing", "provider_or_shape": "plumbing",
            "not_anthropic_messages": "plumbing", "model_changed": "plumbing", "no_candidate": "workload",
            "nothing_to_strip": "workload", "below_threshold": "workload", "has_tools": "workload", "error": "error"}
    for reason, cls in want.items():
        assert ac.skip_class(reason) == cls, reason
        assert ac.skip_class(reason.upper() + " ") == cls                   # the codec form
    for bad in (None, "", 5, [], "no_such_reason", "x" * 100, "no_history", "api_version", "none"):
        assert ac.skip_class(bad) == "unclassified", bad                    # an unlisted reason is NEVER workload
    assert ac.skip_class("error:ValueError") == "error"
    assert [ac.normalize_reason(r) for r in ("no_session", "error:KeyError", "mystery", None, "TRIM_ACTIVE")] == [
        "no_session", "error", "other", "other", "trim_active"]


def test_every_listed_reason_names_the_line_that_emits_it():
    doc, empty = _doc(), []
    checked = 0
    for key, entry in doc["reasons"].items():
        assert key == ac.codec_form(key) and len(key) <= 24 and entry["class"] in ac.SKIP_CLASSES, key
        if not entry["emitters"]:
            empty.append(key)
        for e in entry["emitters"]:
            mod, line = e.split(":")
            lines = _src(mod).split("\n")
            window = "\n".join(lines[max(int(line) - 5, 0):int(line) + 4])
            assert int(line) <= len(lines) and key in window, (key, e)
            checked += 1
    assert sorted(empty) == ["disable", "learning"]                         # the only two that come from the critic's list
    assert checked >= 90


def test_per_layer_override_beats_the_global_reading_and_a_bad_entry_is_skipped(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"schema": 1, "reasons": {"no_history": {"class": "workload", "emitters": []},
                                                      "Bad Key": {"class": "workload"}, "x": {"class": "nope"}},
                             "layer_overrides": {"freq_adapt": {"no_history": "plumbing"}, "L": {"BAD": "workload"}}}))
    got = ac.load_skip_reasons(str(p))
    assert got["reasons"] == {"no_history": "workload"} and got["layers"] == {"freq_adapt": {"no_history": "plumbing"}}
    assert len(got["problems"]) == 3
    p.write_text("{nope")
    assert ac.load_skip_reasons(str(p))["problems"] == ["unreadable_file"]
    assert ac.skip_class("no_history", layer="freq_adapt") == "unclassified"     # the shipped file has no override for it


def test_a_positive_control_run_emits_no_reason_that_is_neither_classified_nor_declared_unclassified():
    PY = "```python\nimport os\nx = 1  # a comment\nfor i in range(3):\n    print(i)\n```\n"

    def body(text, tools=False, thinking=False):
        b = {"model": "claude-opus-5", "max_tokens": 100, "system": "You are helpful. " + PY,
             "messages": [{"role": "user", "content": text}]}
        if tools:
            b["tools"] = [{"name": "Read", "description": "d", "input_schema": {"type": "object", "properties": {}}}]
        if thinking:
            b["thinking"] = {"type": "enabled", "budget_tokens": 1000}
        return b

    bodies = [body("hello"), body("explain\n" + PY * 3), body("hi", tools=True), body("hi", thinking=True),
              {"model": "claude-opus-5", "max_tokens": 10, "messages": [
                  {"role": "user", "content": "a"}, {"role": "assistant", "content": [{"type": "text", "text": "b"}]},
                  {"role": "user", "content": "c"}]}]
    emitted, layers_run = collections.defaultdict(set), 0
    for name in lc.RUN_NAMES:
        mod = lc.load(name)
        if mod is None:
            continue
        layers_run += 1
        for b in bodies:
            for provider in ("anthropic", "openai"):
                for mode in ("shadow", "on"):
                    sink = lk.MemorySink()
                    try:
                        lc.call_layer(mod, json.loads(json.dumps(b)), provider=provider, headers={}, session="s1", sink=sink,
                                      env={lk.ENV_PREFIX + name.upper(): mode}, model="claude-opus-5")
                    except Exception:
                        continue
                    for ev in sink.events:
                        if isinstance(ev.action, str) and ev.action.startswith("skip:"):
                            emitted[ac.codec_form(ev.action[5:])].add(name)
    declared = set(_doc()["not_listed_on_purpose"])
    assert layers_run > 250 and len(emitted) > 30, (layers_run, len(emitted))
    unknown = sorted(r for r in emitted if r not in ac.listed_reasons() and r not in declared)
    assert unknown == [], ("a layer now emits a stand-down reason nobody classified: add it to skip_reasons.json "
                           "(after reading its emitter) or to not_listed_on_purpose", unknown)
    assert emitted["provider_or_shape"] and ac.skip_class("provider_or_shape") == "plumbing"
    assert ac.skip_class("none") == "unclassified"


def test_module_is_pure_and_never_builds_a_home_path():
    src = _src("attribution_classes.py")
    assert not re.search(r"Path\.home\(\)|expanduser\(\s*[\"']~|[\"']\.cheaper[\"']|/\.cheaper|os\.environ", src)
    assert "import metrics" not in src and "import app\n" not in src
