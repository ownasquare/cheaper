"""The held libraries: every layer module has a toggle row, and a layer with no caller can never claim an effect.

`layer_catalog.HELD_ROWS` lists libraries with no sound entry in the request path (docs/infra-savings/2026-12-21-adoption-table.md).
Each must be listed by the Features API, be unwired and never editable, say why, and point at a doc that exists."""
from __future__ import annotations

import os

import features as F
import layer_catalog as C

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))


def test_every_held_library_has_exactly_one_unwired_row_that_says_why():
    ids = [r["id"] for r in C.HELD_ROWS]
    assert len(ids) == len(set(ids)) >= 13
    for i in ids:
        f = F.BY_ID[i]
        assert f.wired is False and f.live is False and f.states == ("off", "on")
        assert f.env == C.env_name(i) and "Held, not wired" in f.proof and len(f.summary) > 30


def test_a_held_row_is_listed_but_never_editable_and_its_doc_exists():
    rows = {r["id"]: r for r in F.describe({})["features"]}
    for r in C.HELD_ROWS:
        row = rows[r["id"]]
        assert row["editable"] is False and row["wired"] is False
        assert os.path.exists(os.path.join(ROOT, row["docs"])), row["docs"]


def test_a_held_id_is_never_also_a_catalog_or_adopted_layer():
    held = {r["id"] for r in C.HELD_ROWS}
    assert not held & set(C.NAMES) and not held & set(C.ADOPTED)


def test_feature_ids_stay_unique_across_the_hand_rows_the_catalog_and_the_held_rows():
    ids = [f.id for f in F.FEATURES]
    assert len(ids) == len(set(ids))
