"""Known-answer tests for `scripts/learning_report.py` (learning loop phase B).

Every expected number is computed BY HAND from the fixture, not copied from the tool's output. The
fixture databases are built by inserting rows with chosen `sim_next` values (so the similarity is
under the test's control) into the real schema created by `learning_store.LearningStore`; one test
instead fills the table through `observe_request`, so the two modules cannot drift apart unseen.
"""

import csv
import hashlib
import json
import os
import sqlite3
import sys

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "scripts"))

import pytest  # noqa: E402

import learning_report as R  # noqa: E402
import learning_store as L  # noqa: E402

NOW = 1_800_000_000.0
OLD = NOW - 3 * 86400            # settled: older than the 24 h window
RECENT = NOW - 3600              # not settled


def make_db(path, rows):
    """rows: dicts. Defaults give one labelled, settled, single-hop turn."""
    L.LearningStore(str(path))
    c = sqlite3.connect(str(path))
    for i, r in enumerate(rows):
        d = {"conv": f"c{i:04d}", "turn_idx": 0, "family": "anthropic", "model": "claude-haiku-4-5",
             "tier": "haiku", "task_class": "default", "hops": 0, "tool_errors": 0, "status": 200,
             "sim_next": None, "ts": OLD, "ts_next": None}
        d.update(r)
        if d["sim_next"] is not None and d["ts_next"] is None:
            d["ts_next"] = d["ts"] + 60
        c.execute("INSERT INTO turns (conv, turn_idx, family, model, tier, task_class, hops,"
                  " tool_errors, status, sim_next, ts, ts_next, sketch) VALUES"
                  " (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (d["conv"], d["turn_idx"], d["family"], d["model"], d["tier"], d["task_class"],
                   d["hops"], d["tool_errors"], d["status"], d["sim_next"], d["ts"],
                   d["ts_next"], b"\x00" * 64))
    c.commit()
    c.close()
    return str(path)


def rows_of(path):
    return R.load_rows(path)


# --- read-only, and honest about a missing database ----------------------------------------

def test_reporting_never_modifies_the_database(tmp_path):
    p = make_db(tmp_path / "l.db", [{"sim_next": 1.0}, {}])
    before = hashlib.sha256(open(p, "rb").read()).hexdigest()
    R.report(rows_of(p), now=NOW)
    R.make_template(rows_of(p), 10)
    assert hashlib.sha256(open(p, "rb").read()).hexdigest() == before


def test_the_database_is_opened_read_only(tmp_path):
    p = make_db(tmp_path / "l.db", [{"sim_next": 1.0}])
    c = R.open_ro(p)
    with pytest.raises(sqlite3.OperationalError):
        c.execute("DELETE FROM turns")
    c.close()
    assert len(rows_of(p)) == 1


def test_a_missing_database_is_an_error_and_is_not_created(tmp_path):
    p = str(tmp_path / "nope.db")
    with pytest.raises(SystemExit) as e:
        R.load_rows(p)
    assert "no learning database" in str(e.value)
    assert not os.path.exists(p)


# --- the interval ----------------------------------------------------------------------------

def test_wilson_known_values():
    lo, hi = R.wilson(50, 100)
    assert abs(lo - 0.4038) < 1e-3 and abs(hi - 0.5962) < 1e-3
    assert R.wilson(0, 0) is None
    lo, hi = R.wilson(0, 10)
    assert lo == 0.0 and 0.2 < hi < 0.35


# --- gate item 1: coverage --------------------------------------------------------------------

def test_coverage_counts_only_settled_turns_in_the_denominator(tmp_path):
    rows = ([{"sim_next": 1.0} for _ in range(120)] + [{} for _ in range(80)]
            + [{"ts": RECENT} for _ in range(50)])          # unsettled, unlabelled
    rep = R.report(rows_of(make_db(tmp_path / "l.db", rows)), now=NOW)
    g = rep["gate_item_1_label_coverage"]
    assert rep["turns"] == 250 and rep["settled_turns"] == 200 and rep["labelled"] == 120
    assert g["value"] == 0.6 and g["verdict"] == "PASS"


def test_coverage_below_the_bar_fails(tmp_path):
    rows = [{"sim_next": 1.0} for _ in range(80)] + [{} for _ in range(120)]
    g = R.report(rows_of(make_db(tmp_path / "l.db", rows)), now=NOW)["gate_item_1_label_coverage"]
    assert g["value"] == 0.4 and g["verdict"] == "FAIL"


def test_coverage_exactly_at_the_bar_passes(tmp_path):
    rows = [{"sim_next": 1.0} for _ in range(100)] + [{} for _ in range(100)]
    g = R.report(rows_of(make_db(tmp_path / "l.db", rows)), now=NOW)["gate_item_1_label_coverage"]
    assert g["value"] == 0.5 and g["verdict"] == "PASS"


def test_too_few_settled_turns_gives_no_verdict(tmp_path):
    rows = [{"sim_next": 1.0} for _ in range(60)] + [{} for _ in range(39)]     # 99 settled
    g = R.report(rows_of(make_db(tmp_path / "l.db", rows)), now=NOW)["gate_item_1_label_coverage"]
    assert g["verdict"] == "INSUFFICIENT_DATA" and g["value"] > 0.5


def test_an_empty_database_has_no_coverage_and_no_verdict(tmp_path):
    rep = R.report(rows_of(make_db(tmp_path / "l.db", [])), now=NOW)
    g = rep["gate_item_1_label_coverage"]
    assert rep["turns"] == 0 and g["value"] is None and g["verdict"] == "INSUFFICIENT_DATA"


def test_conversation_ends_and_single_turn_conversations_are_counted(tmp_path):
    rows = [  # conversation A: turns 0 and 1 closed, turn 2 is the last (no successor)
        {"conv": "A", "turn_idx": 0, "sim_next": 0.25}, {"conv": "A", "turn_idx": 1, "sim_next": 0.5},
        {"conv": "A", "turn_idx": 2},
        {"conv": "B", "turn_idx": 0},                      # a one-turn conversation
        {"conv": "C", "turn_idx": 0}]                      # and another
    g = R.report(rows_of(make_db(tmp_path / "l.db", rows)), now=NOW)["gate_item_1_label_coverage"]
    assert g["settled_turns_that_ended_a_conversation"] == 3      # A2, B0, C0
    assert g["single_turn_conversations"] == 2
    assert "the bar, not the proxy" in g["how_to_read"]


# --- the shape of the proxy -------------------------------------------------------------------

SIMS = [0.5, 0.75, 0.8125, 1.0]          # all exact sixteenths: 8, 12, 13 and 16 of 16


def sweep_at(rep, tau):
    return next(s for s in rep["threshold_sweep"] if abs(s["tau"] - tau) < 1e-9)


def test_threshold_sweep_counts_are_known_answers(tmp_path):
    rep = R.report(rows_of(make_db(tmp_path / "l.db", [{"sim_next": s} for s in SIMS])), now=NOW)
    assert sweep_at(rep, 0.5)["reasked"] == 4
    assert sweep_at(rep, 0.75)["reasked"] == 3            # 0.75, 0.8125, 1.0
    assert sweep_at(rep, 0.8125)["reasked"] == 2          # 0.8125 and 1.0: boundary is inclusive
    assert sweep_at(rep, 0.875)["reasked"] == 1
    assert sweep_at(rep, 1.0)["reasked"] == 1
    assert sweep_at(rep, 0.5)["rate"] == 1.0 and sweep_at(rep, 0.875)["rate"] == 0.25
    assert all(s["labelled"] == 4 for s in rep["threshold_sweep"])


def test_the_rate_swing_across_the_middle_of_the_grid(tmp_path):
    rep = R.report(rows_of(make_db(tmp_path / "l.db", [{"sim_next": s} for s in SIMS])), now=NOW)
    # tau 0.625..0.875: rates 3/4 (0.625, 0.6875, 0.75), 2/4 (0.8125), 1/4 (0.875)
    assert rep["rate_swing_between_tau_0.625_and_0.875"] == pytest.approx(0.75 - 0.25)


def test_the_histogram_is_in_sixteenths_and_complete(tmp_path):
    rows = [{"sim_next": s} for s in (0.0, 0.0, 0.5, 1.0, 1.0, 1.0)]
    h = R.report(rows_of(make_db(tmp_path / "l.db", rows)), now=NOW)[
        "similarity_histogram_by_sixteenths"]
    assert h["0"] == 2 and h["8"] == 1 and h["16"] == 3
    assert sum(h.values()) == 6 and len(h) == 17


def test_cells_flag_those_below_the_minimum_and_use_the_display_tau(tmp_path):
    rows = ([{"tier": "haiku", "task_class": "explain", "sim_next": 1.0} for _ in range(35)]
            + [{"tier": "haiku", "task_class": "explain", "sim_next": 0.25} for _ in range(5)]
            + [{"tier": "opus", "task_class": "code_fix", "sim_next": 0.8125} for _ in range(3)])
    cells = {(c["tier"], c["task_class"]): c for c in
             R.report(rows_of(make_db(tmp_path / "l.db", rows)), now=NOW)["cells"]}
    big, small = cells[("haiku", "explain")], cells[("opus", "code_fix")]
    assert (big["labelled"], big["reasked"], big["below_minimum"]) == (40, 35, False)
    assert big["rate"] == 35 / 40
    assert (small["labelled"], small["reasked"], small["below_minimum"]) == (3, 3, True)


def test_unlabelled_turns_never_enter_a_rate(tmp_path):
    rows = [{"sim_next": 1.0}] + [{} for _ in range(9)]
    rep = R.report(rows_of(make_db(tmp_path / "l.db", rows)), now=NOW)
    assert rep["labelled"] == 1 and sweep_at(rep, 0.5)["labelled"] == 1
    assert sweep_at(rep, 0.5)["rate"] == 1.0
    assert rep["cells"][0]["labelled"] == 1


def test_tool_errors_are_described_and_labelled_descriptive_only(tmp_path):
    rows = ([{"sim_next": 1.0, "tool_errors": 2} for _ in range(3)]
            + [{"sim_next": 0.0, "tool_errors": 1}]
            + [{"sim_next": 0.0} for _ in range(6)])
    e = R.report(rows_of(make_db(tmp_path / "l.db", rows)), now=NOW)[
        "descriptive_only_tool_errors_vs_reask_at_0.8"]
    assert e["with_tool_errors"] == {"labelled": 4, "reasked": 3, "rate": 0.75}
    assert e["without_tool_errors"] == {"labelled": 6, "reasked": 0, "rate": 0.0}


def test_http_status_counts(tmp_path):
    rows = [{"status": 200}, {"status": 429}, {"status": 500}, {"status": None}]
    s = R.report(rows_of(make_db(tmp_path / "l.db", rows)), now=NOW)["http_status"]
    assert s == {"recorded": 3, "non_2xx": 2}


def test_the_report_states_that_the_proxy_is_unvalidated(tmp_path):
    rep = R.report(rows_of(make_db(tmp_path / "l.db", [{"sim_next": 1.0}])), now=NOW)
    assert "NOT validated" in rep["caveat"]


# --- the blind hand-label template ------------------------------------------------------------

def population(n_high, n_low):
    return ([{"sim_next": 1.0} for _ in range(n_high)] + [{"sim_next": 0.125} for _ in range(n_low)]
            + [{} for _ in range(7)])


def test_the_template_never_shows_the_similarity(tmp_path):
    out, key = R.make_template(rows_of(make_db(tmp_path / "l.db", population(60, 60))), 40)
    assert len(out) == 40
    assert set(out[0]) == set(R.TEMPLATE_COLUMNS)
    assert not any("sim" in c.lower() for c in R.TEMPLATE_COLUMNS)
    blob = json.dumps(out)
    assert "1.0" not in blob and "0.125" not in blob
    assert all(r["label"] == "" for r in out) and all(r["when"] and r["next_turn_when"] for r in out)


def test_the_sample_is_stratified_and_the_key_holds_the_population(tmp_path):
    out, key = R.make_template(rows_of(make_db(tmp_path / "l.db", population(40, 260))), 100)
    assert key["population"] == {"high": 40, "low": 260}
    assert sum(1 for s in key["stratum"].values() if s == "high") == 40      # all of the rare one
    assert sum(1 for s in key["stratum"].values() if s == "low") == 60
    assert len(out) == 100 == len(set(r["id"] for r in out)) == key["sampled"]


def test_the_template_is_deterministic_per_seed_and_varies_across_seeds(tmp_path):
    rows = rows_of(make_db(tmp_path / "l.db", population(80, 80)))
    a1 = [r["id"] for r in R.make_template(rows, 50, seed=3)[0]]
    a2 = [r["id"] for r in R.make_template(rows, 50, seed=3)[0]]
    b = [r["id"] for r in R.make_template(rows, 50, seed=4)[0]]
    assert a1 == a2 and a1 != b


def test_unlabelled_turns_are_never_sampled(tmp_path):
    rows = rows_of(make_db(tmp_path / "l.db", population(5, 5)))
    out, _key = R.make_template(rows, 100)
    assert len(out) == 10                                    # all labelled, none of the 7 unlabelled
    sampled = {r["id"] for r in out}
    assert not sampled & {R.row_key(r) for r in rows if r["sim_next"] is None}


def test_an_empty_population_gives_an_empty_template(tmp_path):
    out, key = R.make_template(rows_of(make_db(tmp_path / "l.db", [{}, {}])), 100)
    assert out == [] and key["sampled"] == 0


# --- the labels file ----------------------------------------------------------------------------

def write_labels(path, pairs):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "when", "label", "notes"])
        for rid, lab in pairs:
            w.writerow([rid, "", lab, ""])
    return str(path)


def test_read_labels_accepts_case_and_reports_every_problem(tmp_path):
    p = write_labels(tmp_path / "x.csv", [("a:0:f", "REASK"), ("b:0:f", "Accepted"),
                                           ("c:0:f", "maybe"), ("d:0:f", ""), ("a:0:f", "reask"),
                                           ("e:0:f", "unsure")])
    labels, problems = R.read_labels(p)
    assert labels == {"a:0:f": "reask", "b:0:f": "accepted", "e:0:f": "unsure"}
    text = " | ".join(problems)
    assert "c:0:f has label 'maybe'" in text and "d:0:f has no label" in text
    assert "a:0:f appears twice" in text and len(problems) == 3


# --- gate item 2, known answers ----------------------------------------------------------------

def labelled_world(tmp_path, spec):
    """spec: [(sim, owner_label, count)] -> (rows, labels). Every row is labelled in the DB."""
    rows = [{"sim_next": s} for s, _l, n in spec for _ in range(n)]
    p = make_db(tmp_path / "l.db", rows)
    db = rows_of(p)
    labels, i = {}, 0
    for s, lab, n in spec:
        for _ in range(n):
            labels[R.row_key(db[i])] = lab
            i += 1
    return db, labels


def test_a_perfectly_agreeing_owner_passes(tmp_path):
    db, labels = labelled_world(tmp_path, [(1.0, "reask", 50), (0.0, "accepted", 50)])
    g = R.gate(db, labels)
    assert g["gate_item_2_agreement_with_owner"]["verdict"] == "PASS"
    assert g["best_in_sample"]["agreement"] == 1.0 and g["cross_fitted_agreement"] == 1.0
    assert g["owner_reask"] == 50 and g["owner_accepted"] == 50


def test_an_owner_who_disagrees_with_the_proxy_fails(tmp_path):
    # the proxy says "re-ask" for every row; the owner says half of them were accepted
    db, labels = labelled_world(tmp_path, [(1.0, "reask", 50), (1.0, "accepted", 50)])
    g = R.gate(db, labels)
    assert g["gate_item_2_agreement_with_owner"]["verdict"] == "FAIL"
    assert g["best_in_sample"]["agreement"] == 0.5
    assert g["by_tau"][0]["precision_of_proxy_reask"] == 0.5


def test_too_few_labels_is_insufficient_not_a_pass(tmp_path):
    db, labels = labelled_world(tmp_path, [(1.0, "reask", 15), (0.0, "accepted", 15)])
    g = R.gate(db, labels)
    assert g["best_in_sample"]["agreement"] == 1.0           # looks perfect...
    assert g["gate_item_2_agreement_with_owner"]["verdict"] == "INSUFFICIENT_DATA"   # ...but 30 < 100


def test_a_rare_owner_class_is_insufficient_even_with_100_labels(tmp_path):
    db, labels = labelled_world(tmp_path, [(1.0, "reask", 10), (0.0, "accepted", 90)])
    assert R.gate(db, labels)["gate_item_2_agreement_with_owner"]["verdict"] == "INSUFFICIENT_DATA"


def test_unsure_labels_are_counted_and_excluded_from_agreement(tmp_path):
    db, labels = labelled_world(tmp_path, [(1.0, "reask", 50), (0.0, "accepted", 50),
                                           (1.0, "unsure", 20)])
    g = R.gate(db, labels)
    assert g["unsure"] == 20 and g["labelled_rows_with_a_successor"] == 120
    assert g["owner_reask"] == 50 and g["best_in_sample"]["agreement"] == 1.0


def test_ids_not_in_the_database_are_reported(tmp_path):
    db, labels = labelled_world(tmp_path, [(1.0, "reask", 50), (0.0, "accepted", 50)])
    labels["zzz:9:anthropic"] = "reask"
    assert R.gate(db, labels)["ids_not_in_database"] == ["zzz:9:anthropic"]


def test_a_labelled_turn_with_no_successor_is_not_scored(tmp_path):
    p = make_db(tmp_path / "l.db", [{"sim_next": 1.0}, {}])
    db = rows_of(p)
    labels = {R.row_key(db[0]): "reask", R.row_key(db[1]): "accepted"}
    assert R.gate(db, labels)["labelled_rows_with_a_successor"] == 1


def test_stratum_weights_turn_a_sample_agreement_into_a_population_agreement(tmp_path):
    # 10 high-similarity turns (9 owner re-asks, 1 not) and 10 low (all accepted). The sample
    # over-represents the rare high stratum; the population is 100 high and 900 low.
    rows = [{"sim_next": 1.0} for _ in range(10)] + [{"sim_next": 0.0} for _ in range(10)]
    db = rows_of(make_db(tmp_path / "l.db", rows))
    labels = {R.row_key(r): ("accepted" if r["sim_next"] < 0.5 or i == 9 else "reask")
              for i, r in enumerate(db)}
    key = {"population": {"high": 100, "low": 900},
           "stratum": {R.row_key(r): ("high" if r["sim_next"] >= 0.5 else "low") for r in db}}
    at = lambda g, t: next(x for x in g["by_tau"] if abs(x["tau"] - t) < 1e-9)    # noqa: E731
    weighted = R.gate(db, labels, key)
    plain = R.gate(db, labels, None)
    # weights: high 100/10 = 10, low 900/10 = 90. Agreeing weight: 9*10 + 10*90 = 990 of 1000.
    assert at(weighted, 1.0)["agreement"] == pytest.approx(0.99)
    assert at(plain, 1.0)["agreement"] == pytest.approx(19 / 20)
    assert weighted["weighted_by_stratum"] is True and plain["weighted_by_stratum"] is False


def test_the_threshold_is_not_picked_on_the_labels_it_is_scored_on(tmp_path):
    # A proxy that is right only at tau 0.5..0.75 and wrong above: the cross-fit chooses the
    # threshold on one half and scores the other, and reports both halves.
    db, labels = labelled_world(tmp_path, [(0.8125, "reask", 50), (0.0, "accepted", 50)])
    g = R.gate(db, labels)
    assert len(g["cross_fitted"]) == 2
    assert all(h["held_out_n"] == 50 for h in g["cross_fitted"])
    assert g["cross_fitted_agreement"] == 1.0
    assert "optimistic" in g["caveat"]


def test_a_pass_needs_the_cross_fitted_figure_not_just_the_in_sample_best(tmp_path, monkeypatch):
    """In-sample the best threshold is perfect here, but if the threshold chosen on one half does
    badly on the other half the verdict must still be FAIL."""
    db, labels = labelled_world(tmp_path, [(0.8125, "reask", 50), (0.0, "accepted", 50)])
    assert R.gate(db, labels)["gate_item_2_agreement_with_owner"]["verdict"] == "PASS"
    monkeypatch.setattr(R, "_pick_tau", lambda sample: 1.0)    # 0.8125 < 1.0: proxy says "no re-ask"
    g = R.gate(db, labels)
    assert g["best_in_sample"]["agreement"] == 1.0
    assert g["cross_fitted_agreement"] == 0.5
    assert g["gate_item_2_agreement_with_owner"]["verdict"] == "FAIL"


# --- the phase gate -----------------------------------------------------------------------------

def rep_with(verdict):
    return {"gate_item_1_label_coverage": {"verdict": verdict}}


def test_phase_c_may_start_only_when_both_items_pass(tmp_path):
    ok = {"gate_item_2_agreement_with_owner": {"verdict": "PASS"}}
    bad = {"gate_item_2_agreement_with_owner": {"verdict": "FAIL"}}
    assert R.phase_gate(rep_with("PASS"), ok)["phase_c_may_start"] is True
    assert R.phase_gate(rep_with("PASS"), bad)["phase_c_may_start"] is False
    assert R.phase_gate(rep_with("FAIL"), ok)["phase_c_may_start"] is False
    assert R.phase_gate(rep_with("INSUFFICIENT_DATA"), ok)["phase_c_may_start"] is False
    none = R.phase_gate(rep_with("PASS"), None)
    assert none["item_2_agreement_with_owner"] == "NOT_RUN_NO_LABELS_FILE"
    assert none["phase_c_may_start"] is False


def test_items_three_and_four_are_never_reported_as_passing():
    pg = R.phase_gate(rep_with("PASS"), {"gate_item_2_agreement_with_owner": {"verdict": "PASS"}})
    assert pg["item_3_holdout_effect"].startswith("NOT_EVALUABLE_IN_PHASE_B")
    assert pg["item_4_offline_price_check"].startswith("NOT_EVALUABLE_IN_PHASE_B")


# --- the command line, and the real store -------------------------------------------------------

def test_cli_template_then_gate_round_trip(tmp_path, capsys):
    db = make_db(tmp_path / "l.db", population(60, 60))
    out, key = tmp_path / "t.csv", tmp_path / "key.json"
    assert R.main(["template", "--db", db, "--n", "100", "--out", str(out),
                   "--key-out", str(key)]) == 0
    assert json.loads(capsys.readouterr().out)["sampled"] == 100
    # the owner agrees with the proxy exactly: re-ask where the (hidden) similarity was high
    k = json.load(open(key))
    labelled = [(i, "reask" if s == "high" else "accepted") for i, s in k["stratum"].items()]
    labels = write_labels(tmp_path / "labels.csv", labelled)
    assert R.main(["gate", "--db", db, "--labels", labels, "--key", str(key)]) == 0
    res = json.loads(capsys.readouterr().out)
    assert res["item_2_detail"]["gate_item_2_agreement_with_owner"]["verdict"] == "PASS"
    assert res["phase_gate"]["item_3_holdout_effect"].startswith("NOT_EVALUABLE")


def test_cli_rejects_a_labels_file_with_problems(tmp_path, capsys):
    db = make_db(tmp_path / "l.db", population(10, 10))
    labels = write_labels(tmp_path / "labels.csv", [("x:0:a", "perhaps")])
    assert R.main(["gate", "--db", db, "--labels", labels]) == 2
    assert "perhaps" in capsys.readouterr().out


def test_cli_template_with_nothing_to_sample_is_an_error(tmp_path, capsys):
    db = make_db(tmp_path / "l.db", [{}, {}])
    assert R.main(["template", "--db", db, "--out", str(tmp_path / "t.csv"),
                   "--key-out", str(tmp_path / "k.json")]) == 1
    assert not (tmp_path / "t.csv").exists()


def test_the_report_reads_what_the_real_store_writes(tmp_path):
    """Schema agreement between phase A and phase B, through the real entry point."""
    env = {L.ENV_MODE: "record", L.ENV_DB: str(tmp_path / "real.db")}
    first = "please refactor the payment module so the retry logic lives in one place"
    second = "what is the capital of australia and how many people live there today"
    for texts in ([first], [first, second], [first, second, first]):
        msgs = []
        for i, t in enumerate(texts):
            msgs.append({"role": "user", "content": t})
            if i < len(texts) - 1:
                msgs.append({"role": "assistant", "content": "ok"})
        L.observe_request({"messages": msgs}, family="anthropic", model="m", tier="haiku",
                          env=env, now=OLD + len(texts))({"status": 200})
    rows = R.load_rows(env[L.ENV_DB])
    assert len(rows) == 3 and sum(1 for r in rows if r["sim_next"] is not None) == 2
    rep = R.report(rows, now=NOW)
    assert rep["labelled"] == 2 and rep["conversations"] == 1
    assert rep["gate_item_1_label_coverage"]["settled_turns_that_ended_a_conversation"] == 1
