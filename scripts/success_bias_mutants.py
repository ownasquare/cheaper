#!/usr/bin/env python3
"""Negative controls for the success_bias LIBRARY (docs/infra-savings/2026-12-20-success-bias.md).

The seam's guards are broken by `scripts/success_bias_seam_mutants.py`; this script does the same for the
library's own: the outcome label, the arm filter, the replay rules (margin, horizon, cap, decay, reset,
staleness), the inert-without-tau guard and the ledger. Each guard line is changed in a SCRATCH COPY of
the gateway (the tree is never edited), the named test in tests/test_success_bias.py must go red, and the
unmutated copy must be green first. Exit 0 only when every mutant is killed and every anchor matched once.

Usage: python3 scripts/success_bias_mutants.py [<gateway-dir>]   (run it through heavy-run --local)"""
import os
import shutil
import subprocess
import sys
import tempfile

GW = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else
                     os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cli", "assets", "gateway"))
T = "tests/test_success_bias.py"
S = "app/success_bias.py"

MUTANTS = [
    ("outcome: no validated tau still labels", S,
     "    if tau is None:\n        return None\n    try:\n        s = int(status)",
     "    try:\n        s = int(status)", "test_outcome_labels"),
    ("outcome: a non-2xx turn is not a failure", S,
     "    if s is not None and not (200 <= s < 300):\n        return False\n",
     "    if False:\n        return False\n", "test_outcome_labels"),
    ("outcome: tau itself counts as moved on", S, "    return v < tau\n", "    return v <= tau\n",
     "test_outcome_labels"),
    ("outcome: a NaN similarity is not censored", S, "    if v is None or v != v:\n", "    if v is None:\n",
     "test_outcome_labels"),
    ("to_obs: a row served another model is evidence", S,
     "    if served is not None and served != (cheap if kind == \"bias\" else base):\n        return None\n",
     "", "test_to_obs_keeps_only_labelled_rows_whose_model_matches_the_arm"),
    ("to_obs: a censored row is evidence", S, "    if ok is None:\n        return None\n    try:\n        return Obs(",
     "    try:\n        return Obs(", "test_to_obs_keeps_only_labelled_rows_whose_model_matches_the_arm"),
    ("parse_arm: any kind is accepted", S, "    if kind not in (\"bias\", \"ctrl\") or", "    if False or",
     "test_arm_label_round_trips_and_foreign_labels_parse_to_none"),
    ("dedupe: every turn of a conversation counts", S, "        if k in seen:\n            continue\n",
     "        if False:\n            continue\n", "test_dedupe_keeps_the_first_labelled_turn_per_conversation_and_arm"),
    ("fold: old evidence never ages out", S, "        while len(q) > params.horizon:\n",
     "        while False:\n", "test_old_evidence_ages_out_of_the_horizon"),
    ("fold: a look with too little evidence still decides", S,
     "        if nb < params.min_n or nc < params.min_n:\n", "        if False:\n",
     "test_too_little_evidence_changes_nothing"),
    ("fold: the pass bound is twice as lenient", S,
     "verdict = (\"pass\" if lo >= -params.margin", "verdict = (\"pass\" if lo >= -2 * params.margin",
     "test_shipped_defaults_need_about_a_thousand_per_arm_at_equal_rates"),
    ("fold: bias passes the cap", S, "            st.bias = min(params.cap, round(old + params.step, 10))\n",
     "            st.bias = round(old + params.step, 10)\n",
     "test_bias_steps_up_one_step_per_passing_look_and_never_past_the_cap"),
    ("fold: a diverged cheap tier only decays", S, "        elif look.verdict == \"diverged\":\n            st.bias = 0.0\n",
     "        elif look.verdict == \"diverged\":\n            st.bias = max(0.0, round(old - params.decay, 10))\n",
     "test_a_cheap_tier_that_gets_worse_is_reset_to_zero_not_decayed"),
    ("fold: an inconclusive look does not decay", S,
     "        elif look.verdict == \"inconclusive\":\n            st.bias = max(0.0, round(old - params.decay, 10))\n",
     "        elif look.verdict == \"inconclusive\":\n            st.bias = old\n",
     "test_an_inconclusive_look_decays_the_bias_by_the_decay_step"),
    ("effective: stale evidence still counts", S,
     "        if now - cs.last_pass_ts > params.stale_days * 86400.0:\n            return 0.0\n", "",
     "test_effective_bias_is_zero_once_no_look_has_passed_for_stale_days"),
    ("effective: no cap on read", S, "        return min(params.cap, max(0.0, cs.bias))\n", "        return cs.bias\n",
     "test_effective_bias_is_zero_once_no_look_has_passed_for_stale_days"),
    ("replay: no inert-without-tau guard", S, "    if params.tau is None:\n        return st\n    obs = dedupe(",
     "    obs = dedupe(", "test_without_a_validated_tau_the_state_is_empty_even_if_every_label_were_positive"),
    ("route: armed without the learning store", S,
     "    armed = params.tau is not None and store is not None\n", "    armed = params.tau is not None\n",
     "test_on_without_the_learning_store_serves_the_base"),
    ("get_state: the cache never expires", S, "        if ent is not None and 0 <= t - ent.built_at < ttl:\n",
     "        if ent is not None:\n", "test_get_state_caches_rebuilds_and_survives_an_unreadable_store"),
    ("emit_changes: a change is logged twice", S, "        if rid in _emitted:\n            continue\n", "",
     "test_changes_are_logged_once_with_stable_ids"),
    ("price_delta: an estimate counts as provider usage", S,
     "    if not isinstance(usage, Mapping) or usage.get(\"usage_source\") != \"body\":\n",
     "    if not isinstance(usage, Mapping):\n", "test_price_delta_is_none_without_provider_usage_or_a_price"),
    ("post_usage: the dollar estimate is not marked as inside routing savings", S,
     "            detail[\"in_routing_savings\"] = True\n", "",
     "test_an_applied_request_writes_one_row_with_no_token_saving_and_a_labelled_dollar_estimate"),
    ("post_usage: claims a token saving", S, "        record_event(LAYER, tokens_avoided=0, tokens_spent=0, model=plan.served_model,",
     "        record_event(LAYER, tokens_avoided=1, tokens_spent=0, model=plan.served_model,",
     "test_an_applied_request_writes_one_row_with_no_token_saving_and_a_labelled_dollar_estimate"),
]


def run(root, k):
    env = dict(os.environ, CHEAPER_FEATURES_FILE="/nonexistent/cheaper-features.json")
    p = subprocess.run([sys.executable, "-m", "pytest", T, "-q", "-p", "no:cacheprovider", "--no-header",
                        "-k", k, "-x"], cwd=root, env=env, capture_output=True, text=True)
    last = [l for l in p.stdout.splitlines() if l.strip()][-1] if p.stdout.strip() else p.stderr[-200:]
    return p.returncode, last


def main():
    tmp = tempfile.mkdtemp(prefix="sbmut-", dir=os.environ.get("TMPDIR"))
    try:
        root = os.path.join(tmp, "gw")
        shutil.copytree(GW, root, ignore=shutil.ignore_patterns("__pycache__", "*.db", ".pytest_cache"))
        bad = 0
        for name, rel, old, new, k in MUTANTS:
            path = os.path.join(root, rel)
            src = open(path).read()
            n = src.count(old)
            if n != 1:
                print(f"ANCHOR {n}x  {name}")
                bad += 1
                continue
            rc0, l0 = run(root, k)
            open(path, "w").write(src.replace(old, new))
            rc1, l1 = run(root, k)
            open(path, "w").write(src)
            ok = rc0 == 0 and rc1 != 0
            bad += 0 if ok else 1
            print(f"{'RED ' if ok else 'FAIL'}  {name}  [{k}]\n      clean: {l0}\n      mutant: {l1}")
        print(f"mutants: {len(MUTANTS)}, not killed or bad anchor: {bad}")
        return 1 if bad else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
