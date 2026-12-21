"""template_select: counts belong to one wording, so a changed registry must not inherit them.

The state file outlives the process; the registry is re-read at start. These tests change the
registry between a save and a restore, which is what an owner editing an approved variant does.
"""

import template_select as ts
from template_select_fixtures import (CLS, HEAD_SHA, cell, draw, feed, hadopt, hdraw, head_selector, make,
                                       status, tail_registry, tmpl, trial)


def registry(medium_text="Be concise: about {target} tokens.", short=True):
    v = {"medium": {"text": medium_text, "approved_by": "owner"}}
    if short:
        v["short"] = {"text": "Brief: {target} tokens.", "approved_by": "owner"}
    return ts.Registry.from_document({"version": 1, "tail": [{"template": "budget_hint", "variants": v}]})


def adopted_both():
    s = trial(make(registry=registry()))
    feed(s, "medium", 52, 52)
    feed(s, "short", 52, 52)
    assert status(s, "medium") == status(s, "short") == "adopted"
    return s


def test_an_edited_variant_starts_over_and_so_does_every_rung_below_it():
    snap = adopted_both().snapshot()
    t = make(registry=registry(medium_text="Be brief, please: about {target} tokens."))
    assert t.restore(snap) == 1
    draw(t)                                                  # the first use reconciles the cell
    c = cell(t)
    assert c["phase"] == "trial" and c["full"]["n"] == 100   # the baseline is kept
    assert c["variants"]["medium"]["n"] == 0 and status(t, "medium") == "candidate"
    assert c["variants"]["short"]["n"] == 0 and status(t, "short") == "locked"


def test_an_unchanged_registry_keeps_every_count_and_status_across_a_restart():
    s = adopted_both()
    t = make(registry=registry())
    t.restore(s.snapshot())
    draw(t)                                                  # serves a rung, so only `uses` may differ
    keep = lambda c: {lv: {k: v for k, v in d.items() if k != "uses"}   # noqa: E731
                      for lv, d in c["variants"].items()}
    assert keep(cell(t)) == keep(cell(s))


def test_a_rung_the_registry_no_longer_offers_is_dropped_and_never_served():
    snap = adopted_both().snapshot()
    t = make(registry=registry(short=False))
    t.restore(snap)
    t.arm.u = 0.5
    ch = draw(t)
    assert (ch.level, ch.reason) == ("medium", "adopted")
    assert list(cell(t)["variants"]) == ["medium"]


def test_a_rung_added_after_the_one_above_is_adopted_becomes_the_next_candidate():
    s = trial(make(registry=registry(short=False)))
    feed(s, "medium", 52, 52)
    s.registry = registry()                                  # the owner approves a short variant
    draw(s)
    assert status(s, "short") == "candidate"
    s.arm.u = 0.15
    assert draw(s).level == "short"


def test_a_pin_on_a_rung_that_vanished_is_released_like_a_retired_one():
    s = head_selector()
    hadopt(s)
    assert hdraw(s, "s1").level == "medium"
    only_short = ts.Registry.from_document({"version": 1, "system": [{"full_sha256": HEAD_SHA, "variants": {
        "short": {"text": "You are careful.", "approved_by": "owner"}}}]})
    s.registry = only_short
    s.head_t = next(iter(only_short.system.values()))
    ch = hdraw(s, "s1", start=False)
    assert (ch.level, ch.reason, ch.switch) == ("full", "pin_retired", True)


def test_serving_a_level_the_cell_does_not_have_falls_back_to_full():
    s = trial(make(registry=registry(short=False)))
    c = s._cells[(tmpl(s).id, CLS)]
    ch = s._serve(tmpl(s), c, (tmpl(s).id, CLS), "short", "adopted")
    assert (ch.level, ch.reason) == ("full", "variant_gone")


def test_a_variants_fingerprint_follows_its_text_and_not_its_approver():
    a = ts.Variant("short", "Brief.", "owner")
    assert a.fp == ts.Variant("short", "Brief.", "someone else").fp and len(a.fp) == 12
    assert a.fp != ts.Variant("short", "Brief!", "owner").fp
    assert a == ts.Variant("short", "Brief.", "owner")


def test_tail_registry_and_the_cells_it_builds_agree_on_the_ladder():
    s = make(registry=tail_registry())
    draw(s)
    assert list(cell(s)["variants"]) == list(tmpl(s).ladder()) == ["medium", "short"]
