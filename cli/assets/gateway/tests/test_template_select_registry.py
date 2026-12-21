"""template_select: the registry, outcomes, reports, persistence and the pure helpers."""

import json
import os
import stat

import pytest
import template_select as ts
from template_select_fixtures import (CLS, HEAD_SHA, SHORT, cell, draw, feed, make, tmpl, trial)

# ----------------------------------------------------------------------------- outcomes


def test_a_censored_outcome_is_counted_apart_and_never_a_success():
    s = make()
    ch = draw(s)
    assert s.record_outcome(ch.ticket, None) is False
    c = cell(s)
    assert c["censored"] == 1 and c["full"]["n"] == 0 and c["full"]["ok"] == 0


def test_a_ticket_closes_once():
    s = make()
    ch = draw(s)
    assert s.record_outcome(ch.ticket, True) is True
    assert s.record_outcome(ch.ticket, False) is False
    assert (cell(s)["full"]["n"], cell(s)["full"]["ok"]) == (1, 1)


def test_an_outcome_for_an_unknown_cell_or_level_is_ignored():
    s = make()
    draw(s)
    assert s.record_outcome(ts.Ticket(("nope", CLS), "full"), True) is False
    assert s.record_outcome(ts.Ticket((tmpl(s).id, CLS), "nope"), True) is False
    assert s.record_outcome(None, True) is False


def test_the_report_gives_success_rate_deltas_per_variant_and_estimated_savings():
    s = trial(make())
    feed(s, "medium", 18, 20)
    s.note_savings(ts.Choice("medium", "adopted", cell_key=(tmpl(s).id, CLS)), 120)
    v = cell(s)["variants"]["medium"]
    assert v["n"] == 20 and v["rate"] == 0.9 and v["delta_vs_full_points"] == -10.0
    assert v["est_tokens_avoided"] == 120
    assert "estimate" in s.report()["est_basis"]
    assert cell(s)["variants"]["short"]["delta_vs_full_points"] is None     # no data yet


def test_savings_are_never_noted_for_full_or_for_an_unknown_cell():
    s = trial(make())
    s.note_savings(ts.Choice("full", "x", cell_key=(tmpl(s).id, CLS)), 50)
    s.note_savings(ts.Choice("medium", "x", cell_key=("nope", CLS)), 50)
    s.note_savings(ts.Choice("medium", "x", cell_key=(tmpl(s).id, CLS)), 0)
    assert cell(s)["variants"]["medium"]["est_tokens_avoided"] == 0


@pytest.mark.parametrize("row,want", [
    ({"status": 200, "tool_errors": 0, "sim_next": None}, None),      # silence is censored
    ({"status": 200, "tool_errors": 0, "sim_next": 0.2}, True),
    ({"status": 200, "tool_errors": 0, "sim_next": 0.8}, False),      # at tau is a re-ask
    ({"status": 200, "tool_errors": 0, "sim_next": 0.95}, False),
    ({"status": 200, "tool_errors": 2, "sim_next": 0.1}, False),
    ({"status": 429, "tool_errors": 0, "sim_next": 0.1}, None),       # not the prompt's fault
    ({"status": 529, "tool_errors": 0, "sim_next": 0.1}, None),
    ({"status": 400, "tool_errors": 0, "sim_next": 0.1}, False),      # the variant may be invalid
    ({"status": "422", "tool_errors": 0, "sim_next": 0.1}, False),
    ({"status": None, "tool_errors": 0, "sim_next": 0.3}, True),
    ({}, None),
])
def test_outcome_from_a_learning_row(row, want):
    assert ts.outcome_from_learning_row(row, tau=0.8) is want


def test_the_default_reask_threshold_matches_the_learning_stores_display_default():
    import learning_store
    assert ts.DEFAULT_REASK_SIM == learning_store.DEFAULT_REASK_SIM


# ----------------------------------------------------------------------------- statistics and policy


def test_wilson_interval_known_values():
    assert ts.wilson(0, 0, 1.645) == (0.0, 1.0)
    assert ts.wilson(9, 10, 0.0) == (0.9, 0.9)
    lo, hi = ts.wilson(52, 52, 1.645)
    assert hi == 1.0 and 0.9504 < lo < 0.9506
    lo, hi = ts.wilson(0, 10, 1.645)
    assert lo == 0.0 and 0.0 < hi < 0.25


def test_the_policy_defaults_are_the_specs_numbers():
    import task_class as tc
    p = ts.Policy()
    assert p.eligible_after == 20 and p.tolerance == ts.Fraction(1, 20)
    assert p.eligible_classes == (tc.SUMMARIZE, tc.EXPLAIN, tc.REVIEW)
    lit = ts.Policy.spec_literal()
    assert (lit.adopt_z, lit.min_trial_n, lit.retire_min_n) == (0.0, 1, 1)


# ----------------------------------------------------------------------------- registry


def reg_with(variants, template="budget_hint"):
    return ts.Registry.from_document(
        {"version": 1, "tail": [{"template": template, "variants": variants}]})


@pytest.mark.parametrize("variants", [
    {"short": {"text": "x" * 200, "approved_by": "o"}},                       # not shorter than the full
    {"short": {"text": "Keep your answer very concise and also thorough, please: aim for no more "
                       "than about {target} tokens.", "approved_by": "o"}},     # keeps {target}, still longer
    {"short": {"text": "Brief tokens.", "approved_by": "o"}},                 # drops {target}
    {"short": {"text": "Brief {target} {other}.", "approved_by": "o"}},       # adds a field
    {"short": {"text": "   ", "approved_by": "o"}},                           # empty
    {"short": {"text": "Brief {target}.", "approved_by": ""}},                # nobody approved it
    {"short": {"text": "Brief {target}."}},                                   # no approver at all
    {"full": {"text": "Brief {target}.", "approved_by": "o"}},                # full is not a variant
    {"short": "Brief {target}."},                                             # not an object
])
def test_a_malformed_tail_variant_is_dropped(variants):
    assert reg_with(variants).tail["budget_hint"].ladder() == ()


def test_a_well_formed_variant_is_kept_with_its_approver():
    t = reg_with({"short": dict(SHORT)}).tail["budget_hint"]
    assert t.ladder() == ("short",) and t.variants["short"].approved_by == "owner"


def test_bad_entries_are_rejected_by_name_and_never_cost_the_good_ones():
    ok = {"short": {"text": "ok", "approved_by": "o"}}
    doc = {"version": 1,
           "tail": ["garbage", {"template": "nope", "variants": {}},
                    {"template": "budget_hint", "variants": {"short": dict(SHORT)}}],
           "system": [{"full_sha256": "zz", "variants": ok}, {"full_sha256": HEAD_SHA, "variants": ok}],
           "tool": [{"full_sha256": HEAD_SHA, "variants": ok},
                    {"name": "t", "full_sha256": HEAD_SHA, "variants": {}}]}
    reg = ts.Registry.from_document(doc)
    assert reg.tail["budget_hint"].ladder() == ("short",)
    assert HEAD_SHA in reg.system and reg.tool == {}
    assert len(reg.rejected) == 5


@pytest.mark.parametrize("doc", [None, [], {}, {"version": 2}, "x"])
def test_a_document_that_is_not_version_one_is_an_empty_registry(doc):
    reg = ts.Registry.from_document(doc)
    assert not reg.has_variants() and reg.rejected


def test_a_missing_or_broken_file_is_an_empty_registry_not_an_error(tmp_path):
    assert not ts.Registry.from_file(None).has_variants()
    r = ts.Registry.from_file(str(tmp_path / "absent.json"))
    assert not r.has_variants() and r.rejected == ["file: FileNotFoundError"]
    p = tmp_path / "bad.json"
    p.write_text("{not json")
    assert ts.Registry.from_file(str(p)).rejected == ["file: JSONDecodeError"]


def test_a_file_loads_what_a_document_loads(tmp_path):
    p = tmp_path / "v.json"
    p.write_text(json.dumps({"version": 1, "tail": [
        {"template": "budget_hint", "variants": {"short": dict(SHORT)}}]}))
    assert ts.Registry.from_file(str(p)).has_variants(ts.SLOT_TAIL)


def test_the_builtin_tail_templates_have_no_variants_so_an_empty_registry_is_a_noop():
    r = ts.Registry()
    assert sorted(r.tail) == ["budget_hint", "cascade_confidence"] and not r.has_variants()
    hint = "x Keep your answer concise: aim for no more than about 800 tokens."
    assert r.tail_rx("budget_hint").search(hint).group("target") == "800"
    assert r.tail_rx("budget_hint").search(hint + " more") is None          # must END the text


# ----------------------------------------------------------------------------- persistence


def test_snapshot_and_restore_round_trip_counts_statuses_and_flags():
    s = make()
    draw(s)
    feed(s, "full", 97, 100)                 # successes and observations differ, so a swap shows
    feed(s, "medium", 18, 20)
    s.set_force_full(tmpl(s).id, CLS, True)
    t = make()
    assert t.restore(s.snapshot()) == 1
    assert t.report()["cells"] == s.report()["cells"]
    assert (cell(t)["full"]["n"], cell(t)["full"]["ok"]) == (100, 97)


def test_restore_skips_malformed_cells_and_foreign_versions():
    s = make()
    assert s.restore({"v": 2, "cells": []}) == 0 and s.restore("x") == 0 and s.restore(None) == 0
    good = trial(make()).snapshot()
    assert s.restore({"v": 1, "cells": [{"key": ["a"]}, "junk", good["cells"][0]]}) == 1


def test_save_is_atomic_private_and_text_free(tmp_path):
    s = trial(make())
    p = tmp_path / "sub" / "state.json"
    s.save(str(p))
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600
    assert os.listdir(p.parent) == ["state.json"]
    raw = p.read_text()
    assert "Be concise" not in raw and "Keep your answer" not in raw       # counts only
    t = make()
    assert t.load(str(p)) == 1 and t.report()["cells"] == s.report()["cells"]


def test_load_of_a_missing_or_garbage_file_is_zero_not_an_error(tmp_path):
    s = make()
    assert s.load(str(tmp_path / "none.json")) == 0
    g = tmp_path / "g.json"
    g.write_text("][")
    assert s.load(str(g)) == 0
