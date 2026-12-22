"""profiles.py and scripts/gen_layer_class.py: the rule that decides which layer belongs to which savings profile.

What these pin (every one has a known answer worked out by hand, and a negative control that flips ONE field):
  * the 19-row known-answer fixture, cell by cell, with the first failing gate named (T1);
  * the evidence floors move exactly the rows the spec says they move (T2) and Quality is a subset of Balanced (T3);
  * DRIFT: a member is never in a state the registry or the classifier does not allow, over the real facts under
    every owner variant, with a non-empty inspected count, and a synthetic row that would turn red if the
    `states_lack_on` gate were removed (T4);
  * the registry and the facts cannot drift apart: every classified id is a registry id, no profile can carry the
    kill switch, `profile` is never a feature id (T5);
  * the two self-contradicting real rows are refused (T6), a layer added later is left alone and counted (T7), the
    shipped table switches nothing and a golden file says so (T8), the schema's top evidence value is accepted and
    the misspelling is not (T9), and the order of the registry cannot change the answer (T10);
  * the generator writes nothing on bad input, drops prose, sorts by id, and reproduces the committed
    `layer_class.py` byte for byte from the committed facts (G1 to G6).
The facts are the classifier's, so today the shipped floors admit nothing: the real-data checks that need members use
the owner's variants (A to D) from docs/feature-toggles/2026-12-22-savings-profiles.md.
"""

import copy
import importlib.util
import json
import os
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "app"))

import pytest  # noqa: E402

import features as F  # noqa: E402
import layer_class  # noqa: E402
import profiles as P  # noqa: E402

REPO = HERE.parents[3]
FIXTURE = json.loads((HERE / "fixtures" / "profile_known_answer.json").read_text())
FACTS = HERE / "fixtures" / "layer_class_facts.json"
GOLDEN = json.loads((HERE / "golden" / "profile_on_sets.json").read_text())

VARIANT_A = {"E_LOSSLESS": "estimate_only", "E_LOSSY": "measured_real_traffic"}
VARIANT_B = {"E_LOSSLESS": "measured_synthetic", "E_LOSSY": "measured_real_traffic"}
VARIANT_C = {"E_LOSSLESS": "estimate_only", "E_LOSSY": "estimate_only"}
VARIANT_D = {"E_LOSSLESS": "measured_synthetic", "E_LOSSY": "measured_synthetic"}
VARIANTS = {"A": VARIANT_A, "B": VARIANT_B, "C": VARIANT_C, "D": VARIANT_D}


@pytest.fixture(autouse=True)
def isolated_store(tmp_path, monkeypatch):
    monkeypatch.setenv(F.STORE_ENV, str(tmp_path / "home" / "features.json"))
    for k in list(os.environ):
        if k.startswith("CHEAPER_LAYER") or k == F.KILL_ENV:
            monkeypatch.delenv(k, raising=False)


def feat_of(row):
    return {"id": row["id"], **row["registry"]}


def cells_of(expected):
    return {p: (None if expected[p] in (None, "-") else expected[p]) for p in P.PROFILE_IDS}


def real_features():
    return [{"id": f.id, "live": f.live, "wired": f.wired, "states": f.states} for f in F.FEATURES]


def ok_row(**over):
    """A usable, lossless, risk-none, real-traffic row that every Balanced and Quality gate admits."""
    row = copy.deepcopy(FIXTURE[0]["classification"])
    row.update(over)
    return row


REG = {"live": True, "wired": True, "states": ["off", "shadow", "on"]}


# --- T1: the known-answer fixture --------------------------------------------------------------

@pytest.mark.parametrize("row", FIXTURE, ids=[r["id"] for r in FIXTURE])
def test_t1_the_known_answer_row_derives_exactly_what_was_worked_out_by_hand(row):
    cells, reason, why = P.derive(feat_of(row), row["classification"])
    assert cells == cells_of(row["expected"]), row["id"]
    assert reason == row["class_reason"], row["id"]
    assert why == row["why_not"], row["id"]


def test_t1_the_fixture_is_not_empty_and_covers_both_directions():
    assert len(FIXTURE) >= 19
    cells = [cells_of(r["expected"])[p] for r in FIXTURE for p in P.PROFILE_IDS]
    assert {"on", "off", None} <= set(cells)          # a member, a judged non-member, a left-alone cell


# negative controls: flip the ONE field the rule reads and the named expectation changes
FLIPS = [
    ("k1_safe_real", {"evidence": "estimate_only"}, {"balanced": "off", "quality": "off"}),
    ("k3_lossy_low", {"quality_risk": "high"}, {"balanced": "off"}),
    ("k3_lossy_low", {"recommended": {"speed": "on", "balanced": "shadow", "quality": "on"}}, {"balanced": "off"}),
    ("k4_lossy_med_reducer", {"latency": "neutral"}, {"speed": "off"}),
    ("k4_lossy_med_reducer", {"quality_risk": "low", "evidence": "measured_real_traffic"}, {"balanced": "on"}),
    ("k10_ceiling_veto", {"recommended": {"speed": "off", "balanced": "on", "quality": "on"}}, {"balanced": "on"}),
    ("k15_step_saver", {"can_save_steps": False, "latency": "adds_ms", "saving_kind": "input_tokens"}, {"speed": "off"}),
    ("k1_safe_real", {"states_allowed": ["off", "shadow"]}, {"balanced": "off", "quality": "off"}),
]


@pytest.mark.parametrize("rid,change,expect", FLIPS, ids=[f"{r}-{list(c)[0]}" for r, c, _ in FLIPS])
def test_t1_negative_control_flipping_one_field_changes_the_named_cell(rid, change, expect):
    row = next(r for r in FIXTURE if r["id"] == rid)
    before, _, _ = P.derive(feat_of(row), row["classification"])
    flipped = copy.deepcopy(row["classification"])
    flipped.update(change)
    after, reason, _ = P.derive(feat_of(row), flipped)
    assert reason == "ok", (rid, reason)
    for profile, cell in expect.items():
        assert after[profile] == cell, (rid, profile)
        assert before[profile] != cell, (rid, profile, "the flip changed nothing")


def test_t1_a_layer_that_adds_a_call_without_a_serial_step_is_still_refused():
    # k5 trips `serial_steps` first, so it cannot tell the `adds_call` gate from the step gate: this row can.
    row = ok_row(latency="adds_call", serial_steps_added=0)
    cells, reason, why = P.derive({"id": "x1", **REG}, row)
    assert reason == "ok" and cells == {p: "off" for p in P.PROFILE_IDS}
    assert set(why.values()) == {"adds_call"}


def test_t1_the_why_not_is_the_first_gate_in_the_documented_order():
    # states_lack_on, serial_steps, adds_call, risk_high, kind, evidence_below_floor, reviewer_ceiling
    both = ok_row(lossless=False, quality_risk="high", latency="adds_call", serial_steps_added=2)
    assert set(P.derive({"id": "x", **REG}, both)[2].values()) == {"serial_steps"}
    risky = ok_row(quality_risk="high", lossless=False, latency="reduces")
    assert set(P.derive({"id": "x", **REG}, risky)[2].values()) == {"risk_high"}
    lossy = ok_row(lossless=False, quality_risk="medium", evidence="none")
    assert P.derive({"id": "x", **REG}, lossy)[2]["quality"] == "kind"          # kind comes before evidence
    assert P.derive({"id": "x", **REG}, lossy)[2]["balanced"] == "kind"


# --- T2: the owner's evidence variants ---------------------------------------------------------

def test_t2_variant_a_admits_a_lossless_estimate_only_layer_for_balanced_and_quality_only():
    row = next(r for r in FIXTURE if r["id"] == "k2_safe_est")
    shipped, _, _ = P.derive(feat_of(row), row["classification"])
    a, _, _ = P.derive(feat_of(row), row["classification"], VARIANT_A)
    assert shipped == {"speed": "off", "balanced": "off", "quality": "off"}
    assert a == {"speed": "off", "balanced": "on", "quality": "on"}      # speed: not a time lever


def test_t2_synthetic_evidence_moves_a_row_only_under_the_variants_that_name_it():
    safe = next(r for r in FIXTURE if r["id"] == "k18_safe_synthetic")
    lossy = next(r for r in FIXTURE if r["id"] == "k19_lossy_low_synthetic")
    on = lambda row, floors: P.derive(feat_of(row), row["classification"], floors)[0]      # noqa: E731
    assert on(safe, None) == {"speed": "off", "balanced": "off", "quality": "off"}
    assert on(safe, VARIANT_B) == {"speed": "off", "balanced": "on", "quality": "on"}
    assert on(lossy, VARIANT_B) == {"speed": "off", "balanced": "off", "quality": "off"}    # lossy still needs real
    assert on(lossy, VARIANT_D) == {"speed": "off", "balanced": "on", "quality": "off"}


# --- T3: Quality is a subset of Balanced ---------------------------------------------------------

def test_t3_quality_is_a_subset_of_balanced_on_the_fixture_and_on_the_real_facts():
    neutral = {i: dict(r, recommended={p: "on" for p in P.PROFILE_IDS}) for i, r in layer_class.CLASS.items()}
    for floors in [None] + list(VARIANTS.values()):
        for row in FIXTURE:
            cls = row["classification"]
            if cls is None:
                continue
            cells, _, _ = P.derive(feat_of(row), dict(cls, recommended={p: "on" for p in P.PROFILE_IDS}), floors)
            if cells["quality"] == "on":
                assert cells["balanced"] == "on", (row["id"], floors)
        t = P.build(real_features(), neutral, floors)
        assert set(t.members["quality"]) <= set(t.members["balanced"]), floors


# --- T4: the drift test --------------------------------------------------------------------------

def test_t4_no_member_is_ever_outside_the_states_the_registry_and_the_classifier_allow():
    feats = real_features()
    inspected_rows = inspected_members = 0
    for floors in [None] + list(VARIANTS.values()):
        t = P.build(feats, layer_class.CLASS, floors)
        for fid, reason in t.reasons.items():
            if fid in layer_class.CLASS:
                inspected_rows += 1
        for profile in P.PROFILE_IDS:
            for fid, state in t.members[profile].items():
                feat, row = F.BY_ID[fid], layer_class.CLASS[fid]
                inspected_members += 1
                assert state in P.MEMBER_STATES, (fid, state)
                assert state in feat.states, (fid, state, feat.states)
                assert state in row["states_allowed"], (fid, state, row["states_allowed"])
                assert feat.live and feat.wired and fid not in P.RESTART_ONLY, fid
                assert row["observe_only"] is False, fid
    assert inspected_rows >= 5 * 50, "the drift test looked at almost nothing"
    assert inspected_members >= 4, "no variant produced a member, so the state checks above proved nothing"


@pytest.mark.parametrize("registry_states,allowed", [
    (["off", "shadow"], ["off", "shadow", "on"]),            # the registry cannot be switched on
    (["off", "shadow", "on"], ["off", "shadow"]),            # the classifier does not allow on
    (["off", "on"], ["off", "shadow"]),                      # they share nothing but off
])
def test_t4_a_state_outside_either_list_is_never_a_member(registry_states, allowed):
    cells, reason, why = P.derive({"id": "x", "live": True, "wired": True, "states": registry_states},
                                  ok_row(states_allowed=allowed))
    assert reason == "ok"
    assert cells == {p: "off" for p in P.PROFILE_IDS} and set(why.values()) == {"states_lack_on"}


def test_t4_a_layer_with_no_off_state_is_left_alone_not_judged():
    cells, reason, _ = P.derive({"id": "x", "live": True, "wired": True, "states": ["on"]}, ok_row())
    assert reason == "unmanaged:no_off_state" and set(cells.values()) == {None}


# --- T5: registry-derived invariants -------------------------------------------------------------

def test_t5_every_classified_id_is_a_registry_id_and_the_kill_switch_can_never_be_a_profile_key():
    assert set(layer_class.CLASS) <= set(F.BY_ID), sorted(set(layer_class.CLASS) - set(F.BY_ID))
    assert "profile" not in F.BY_ID                         # PUT /api/v1/features/profile is the profile route
    assert all(f.env != F.KILL_ENV for f in F.FEATURES)     # a profile overlay could otherwise carry the kill key
    t = P.build(real_features(), layer_class.CLASS)
    assert set(t.cells) == set(F.BY_ID)
    assert set(P.RESTART_ONLY) <= set(F.BY_ID)


def test_t5_the_restart_only_ids_are_the_registry_features_that_are_not_live():
    assert {f.id for f in F.FEATURES if f.wired and not f.live} == set(P.RESTART_ONLY)


def test_t5_the_generated_facts_carry_only_the_mechanical_fields_and_a_matching_count():
    assert layer_class.ROW_COUNT == len(layer_class.CLASS) >= 50
    assert list(layer_class.CLASS) == sorted(layer_class.CLASS)
    assert all(set(r) <= set(P.ROW_KEYS) for r in layer_class.CLASS.values())
    assert len(layer_class.SOURCE_SHA256) == 64 and layer_class.ORIGIN_DEV_SHA


# --- T6, T7: left alone and reported -------------------------------------------------------------

def test_t6_the_real_self_contradicting_rows_are_refused_not_judged():
    t = P.build(real_features(), layer_class.CLASS)
    for fid in ("docstring_compress", "tokenizer_norm"):
        assert t.reasons[fid].startswith("unclassified:inconsistent"), (fid, t.reasons[fid])
        assert set(t.cells[fid].values()) == {None}
    assert t.unclassified["reasons"]["inconsistent"] >= 2


def test_t6_each_inconsistency_rule_has_a_row_that_trips_it():
    base = ok_row(saving_kind="input_tokens")
    cases = {
        "inconsistent:observe_only_vs_saving_kind": dict(observe_only=True, saving_kind="input_tokens"),
        "inconsistent:observer_with_risk": dict(observe_only=True, saving_kind="observe_only", quality_risk="low"),
        "inconsistent:lossless_with_risk": dict(quality_risk="low"),
        "inconsistent:lossy_with_risk_none": dict(lossless=False),
        "inconsistent:can_save_vs_kind": dict(can_save_steps=True),
        "inconsistent:steps_vs_latency": dict(serial_steps_added=1),
    }
    for code, change in cases.items():
        assert code in P.problems(dict(base, **change)), code
    assert P.problems(base) == []


def test_t7_a_layer_that_lands_after_the_facts_is_left_alone_counted_and_breaks_nothing():
    feats = real_features() + [{"id": "brand_new_layer", "live": True, "wired": True, "states": ["off", "shadow", "on"]}]
    t0 = P.build(real_features(), layer_class.CLASS)
    t1 = P.build(feats, layer_class.CLASS)
    assert t1.reasons["brand_new_layer"] == "unclassified:no_record"
    assert set(t1.cells["brand_new_layer"].values()) == {None}
    assert all("brand_new_layer" not in m for m in t1.members.values())
    assert t1.unclassified["count"] == t0.unclassified["count"] + 1
    assert t1.unclassified["reasons"]["no_record"] == t0.unclassified["reasons"]["no_record"] + 1
    assert t1.members == t0.members and t1.waiting == t0.waiting


# --- T8: the shipped table, and the golden file -----------------------------------------------------

def test_t8_the_shipped_floors_are_real_traffic_with_no_exception_and_nothing_is_applied_by_default():
    assert P.E_LOSSLESS == P.E_LOSSY == "measured_real_traffic"
    assert dict(P.FLOOR_EXCEPTIONS) == {}
    assert P.AUTO_APPLY_DEFAULT_BALANCED is False
    assert P.ADMITTED == ("on",) and P.DEFAULT_PROFILE == "balanced"


def test_t8_the_on_sets_equal_the_golden_file_so_promoting_evidence_is_a_visible_diff():
    t = P.build(real_features(), layer_class.CLASS)
    assert {p: sorted(t.members[p]) for p in P.PROFILE_IDS} == GOLDEN
    assert set(GOLDEN) == set(P.PROFILE_IDS)


def test_t8_what_each_profile_is_waiting_for_is_named_and_comes_from_the_data():
    t = P.build(real_features(), layer_class.CLASS)
    assert set(t.waiting["balanced"]) == set(t.waiting["quality"]) and t.waiting["balanced"]
    for profile in P.PROFILE_IDS:                      # waiting = passes every gate but the evidence floor
        for fid in t.waiting[profile]:
            assert t.why_not[fid][profile] == "evidence_below_floor"
            assert layer_class.CLASS[fid]["recommended"][profile] == "on"
    assert set(t.waiting["speed"]) == {"budget", "structured_output"}
    assert t.step_savers == ()                         # no wired layer is flagged as cutting agent steps


def test_t8_variant_c_would_put_exactly_the_four_waiting_layers_in_and_the_golden_file_would_turn_red():
    t = P.build(real_features(), layer_class.CLASS, VARIANT_C)
    assert set(t.members["speed"]) == {"budget", "structured_output"}
    assert set(t.members["balanced"]) == {"hoist", "delta"} == set(t.members["quality"])
    assert {p: sorted(t.members[p]) for p in P.PROFILE_IDS} != GOLDEN


# --- T9: the schema spelling ---------------------------------------------------------------------

def test_t9_the_schemas_top_evidence_value_is_accepted_and_the_misspelling_is_not():
    assert "measured_real_traffic" in P.EVIDENCE and "measured_real" not in P.EVIDENCE
    assert P.problems(ok_row(evidence="measured_real_traffic")) == []
    assert P.problems(ok_row(evidence="measured_real")) == ["enum:evidence"]
    cells, _, _ = P.derive({"id": "x", **REG}, ok_row(evidence="measured_real_traffic"))
    assert cells["balanced"] == "on" and cells["quality"] == "on"


# --- T10: order independence ---------------------------------------------------------------------

def test_t10_the_order_of_the_registry_cannot_change_the_table():
    feats = real_features()
    want = P.build(feats, layer_class.CLASS)
    shuffled = list(feats)
    random.Random(7).shuffle(shuffled)
    for order in (list(reversed(feats)), shuffled):
        got = P.build(order, layer_class.CLASS)
        assert json.dumps(got.members, sort_keys=True) == json.dumps(want.members, sort_keys=True)
        assert got.reasons == want.reasons and got.why_not == want.why_not and got.waiting == want.waiting
        assert got.unclassified == want.unclassified and got.cells == want.cells


# --- copy and the payload builder ------------------------------------------------------------------

def test_the_copy_never_mentions_a_plan_a_price_or_a_checkout():
    import re
    text = " ".join(str(v) for v in P.COPY.values()) + " ".join(P.CAPTION.values()) + " ".join(P.LABEL.values())
    assert not re.search(r"\$\d|Saver|Pro\b|per month|/mo\b|upgrade|billing|checkout|price|plan\b", text, re.I)


def view(table=None, **over):
    table = table or P.build(real_features(), layer_class.CLASS)
    args = dict(stored=None, effective={}, rows={}, kill=False)
    args.update(over)
    return P.build_view(table, layer_class.CLASS, **args)


def test_the_default_view_is_balanced_and_applies_nothing():
    v = view()
    assert v["selected"] == {"id": "balanced", "source": "default", "applied_at": None}
    assert v["status"]["kind"] == "default" and v["status"]["action"] is None
    assert v["applied"] == {"on": 0, "shadow": 0} and v["pending"] == {"add": 0, "change": 0, "remove": 0}
    assert [o["id"] for o in v["options"]] == ["speed", "balanced", "quality"]
    assert v["identical"] is True and v["held_total"] == v["outside_total"] == 0
    assert v["unclassified"]["count"] == sum(v["unclassified"]["reasons"].values()) > 0


def test_the_identical_sentence_is_the_servers_and_says_only_what_is_true():
    shipped = view()
    assert shipped["identical"] is True and shipped["note"].startswith(P.COPY["identical_none"])
    base = P.build(real_features(), layer_class.CLASS)
    same = P.Table(**{**base.__dict__, "members": {p: {"hoist": "on"} for p in P.PROFILE_IDS}})
    v = view(same)                                  # identical, but NOT empty: "none has been measured" would be false
    assert v["identical"] is True and v["note"].startswith(P.COPY["identical_same"])
    assert "measured" not in v["note"].split(P.COPY["note"])[0]
    differ = view(P.build(real_features(), layer_class.CLASS, VARIANT_C))
    assert differ["identical"] is False and "Today all three" not in differ["note"]


def test_a_table_that_grows_after_the_choice_shows_ready_to_apply_and_never_applies_itself():
    grown = P.build(real_features(), layer_class.CLASS, VARIANT_C)
    stored = {"id": "balanced", "applied_at": 1, "table_rev": "x", "members": {}}
    v = view(grown, stored=stored)
    assert v["pending"] == {"add": 2, "change": 0, "remove": 0}
    assert v["status"]["action"] == {"kind": "apply", "profile": "balanced", "label": "Apply"}
    assert "2 changes ready to apply" in v["status"]["text"] and v["applied"] == {"on": 0, "shadow": 0}
    assert v["identical"] is False                       # speed's members differ from balanced's


def test_the_kill_switch_pauses_the_status_and_removes_the_apply_action():
    grown = P.build(real_features(), layer_class.CLASS, VARIANT_C)
    v = view(grown, stored={"id": "balanced", "applied_at": 1, "table_rev": "x", "members": {}}, kill=True)
    assert v["status"]["kind"] == "paused" and v["status"]["action"] is None and v["kill_switch"] is True


def test_a_held_member_makes_the_profile_custom_and_an_equal_override_does_not():
    grown = P.build(real_features(), layer_class.CLASS, VARIANT_C)
    mem = {"hoist": "on", "delta": "on"}
    stored = {"id": "balanced", "applied_at": 1, "table_rev": P.table_rev(mem), "members": mem}
    rows = {"hoist": {"label": "Hoist", "state": "off", "by": "override"}, "delta": {"label": "Delta", "state": "on", "by": "override"}}
    v = view(grown, stored=stored, effective=mem, rows=rows)
    assert v["status"]["kind"] == "custom" and [h["id"] for h in v["held"]] == ["hoist"] and v["held_total"] == 1
    assert v["held"][0]["by"] == "override" and "1 of your settings differs" in v["status"]["text"]
    rows["hoist"]["state"] = "on"                          # an override equal to what the profile asks is not held
    assert view(grown, stored=stored, effective=mem, rows=rows)["status"]["kind"] == "exact"


def test_the_default_state_is_never_custom_even_when_a_layer_was_switched_on_by_hand():
    rows = {"budget": {"label": "Budget", "state": "on", "by": "env"}}
    assert view(rows=rows)["status"]["kind"] == "default"


def test_a_lossy_layer_switched_on_by_hand_makes_quality_custom_and_a_lossless_one_does_not():
    quality = {"id": "quality", "applied_at": 1, "table_rev": "x", "members": {}}
    lossy = view(stored=quality, rows={"budget": {"label": "Budget", "state": "on", "by": "env"}})
    assert lossy["status"]["kind"] == "custom" and [o["id"] for o in lossy["outside"]] == ["budget"]
    lossless = view(stored=quality, rows={"hoist": {"label": "Hoist", "state": "on", "by": "override"}})
    assert lossless["outside_total"] == 0 and lossless["status"]["kind"] == "exact"


# --- the generator -----------------------------------------------------------------------------------

def load_generator():
    spec = importlib.util.spec_from_file_location("gen_layer_class", REPO / "scripts" / "gen_layer_class.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GEN = load_generator()


def test_g1_the_committed_module_is_exactly_what_the_generator_writes_from_the_committed_facts(tmp_path):
    out = tmp_path / "layer_class.py"
    assert GEN.main([str(FACTS), "--out", str(out), "--origin-sha", layer_class.ORIGIN_DEV_SHA]) == 0
    committed = (HERE.parent / "app" / "layer_class.py").read_text()
    assert out.read_text() == committed


@pytest.mark.parametrize("content,code", [
    ("{not json", 2),
    ("[]", 2),
    ('{"layers": {}}', 2),
    ('{"layers": [{"id": "a"}, {"id": "a"}]}', 2),
    ('{"layers": [{"nope": 1}]}', 2),
    ('{"layers": {"Bad Id": {"quality_risk": "none"}}}', 2),
    ('{"layers": {"a": ["not", "an", "object"]}}', 2),
])
def test_g2_bad_input_exits_non_zero_and_writes_nothing(tmp_path, content, code):
    src = tmp_path / "in.json"
    src.write_text(content)
    out = tmp_path / "out.py"
    assert GEN.main([str(src), "--out", str(out)]) == code
    assert not out.exists() and [p.name for p in tmp_path.iterdir()] == ["in.json"]


def test_g3_prose_is_dropped_ids_are_sorted_and_the_header_names_the_source(tmp_path):
    row = dict(FIXTURE[0]["classification"], notes="a long reviewer paragraph", evidence_basis="docs/x.md")
    src = tmp_path / "facts.json"
    src.write_text(json.dumps({"layers": {"zeta": row, "alpha": row}}))
    out = tmp_path / "layer_class.py"
    assert GEN.main([str(src), "--out", str(out), "--origin-sha", "abc123"]) == 0
    ns = {}
    exec(compile(out.read_text(), "layer_class", "exec"), ns)
    assert list(ns["CLASS"]) == ["alpha", "zeta"] and ns["ROW_COUNT"] == 2 and ns["ORIGIN_DEV_SHA"] == "abc123"
    assert set(ns["CLASS"]["alpha"]) <= set(P.ROW_KEYS) and "notes" not in ns["CLASS"]["alpha"]
    assert ns["SOURCE_NAME"] == "facts.json" and len(ns["SOURCE_SHA256"]) == 64


def test_g4_strict_refuses_an_unusable_row_and_the_default_keeps_it_for_the_runtime_to_flag(tmp_path):
    src = tmp_path / "facts.json"
    src.write_text(json.dumps({"layers": {"half": {"quality_risk": "none", "recommended": {}}}}))
    out = tmp_path / "layer_class.py"
    assert GEN.main([str(src), "--out", str(out), "--strict"]) == 3 and not out.exists()
    assert GEN.main([str(src), "--out", str(out)]) == 0 and out.exists()


@pytest.mark.parametrize("shape", ["layers_dict", "layers_list", "bare_list", "bare_dict"])
def test_g5_all_four_accepted_shapes_produce_the_same_module(tmp_path, shape):
    row = FIXTURE[0]["classification"]
    docs = {"layers_dict": {"layers": {"a": row}}, "layers_list": {"layers": [dict(row, id="a")]},
            "bare_list": [dict(row, id="a")], "bare_dict": {"a": row}}
    src = tmp_path / "facts.json"
    src.write_text(json.dumps(docs[shape]))
    text, rows = GEN.generate(src, "sha")
    assert list(rows) == ["a"] and rows["a"] == GEN.keep(row)
    assert "'a': " in text


def test_g6_the_layers_dict_shape_is_not_mistaken_for_an_id_to_row_object(tmp_path):
    # The spec's own loader unwrapped only a LIST under "layers", so it would have read the real facts file as
    # three rows named layers, provenance and registry and marked every layer unclassified. The real facts file is
    # the dict shape: the generated module must hold its real rows.
    assert layer_class.ROW_COUNT >= 50 and "layers" not in layer_class.CLASS and "provenance" not in layer_class.CLASS
    assert json.loads(FACTS.read_text())["layers"].keys() == layer_class.CLASS.keys()
