"""attribution_features: one feature's evidence row (design 9.3), assembled from the fold, the ledger and the verdict.

Three things per feature, three denominators, never blended: EXPOSURE (calls it was on or shadow for), ACTION (what it
did on them) and EFFECT (the tokens and the estimated value it is credited with). Nothing here sums across features
and nothing here prints the word "saved" next to an estimate; value is an interval (lower bound for headlines, upper
bound for retirement decisions) because the dollar value of an estimated token depends on a cache state nobody
recorded (design 7.1).
"""
from __future__ import annotations

import dataclasses
import math
import time

import attribution_classes as ac
import attribution_fold as fold
import attribution_value as av
import feature_verdict as fv
import pricing

INSTR_V = 1            # the evidence build's level: booking fix, trim_active outcome and header probe (docs/attribution)
CODEC_V = 1            # the packed-record version the verdict counts were folded from
MIN_DAY_CALLS = 5      # a day with fewer considered calls than this is not an active day
CACHE_BREAK_MIN_APPLIED, CACHE_BREAK_MIN_OTHER, CACHE_BREAK_DIFF = 50, 20, 0.2
LABEL_RANGE = "price range (estimator error not included)"
FAMILY_ORDER = ("fix_first", "decide", "contributing", "working", "unmeasured", "waiting", "inactive")


def wilson(k: int, n: int, z: float = 1.96):
    """Wilson score interval for k of n (None when n is 0). Hand-checked in tests."""
    if n <= 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def _val(cells, mode_letter):
    """Sum the estimate interval and the billed spend over the feature's cells of one mode.
    Returns (lo, hi, spend, unpriced_cells, est_tokens)."""
    lo = hi = spend = 0.0
    unpriced = 0
    est_tokens = 0
    for (fid, mode, harness, model, effort, day), c in cells.items():
        if mode != mode_letter or c.n_ok == 0:
            continue
        sp = pricing.cost_of_model(model, in_tok=c.in_tok, out_tok=c.out_tok, cache_read=c.cache_read,
                                   cache_create_5m=c.cache_c5, cache_create_1h=c.cache_c1, at=day)
        if sp is None:
            unpriced += 1
            continue
        spend += sp
        est = c.est_on if mode_letter == "o" else c.est_sh
        for tclass, tokens in est.items():
            if not tokens:
                continue
            est_tokens += tokens
            v = av.value_interval(model, day, tclass, tokens)
            if v.get("status") == "ok" and v.get("lo") is not None and v.get("hi") is not None:
                lo += v["lo"]
                hi += v["hi"]
            else:
                unpriced += 1
    return lo, hi, spend, unpriced, est_tokens


def _frac(lo, hi, spend):
    if spend <= 0:
        return None, None
    return round(lo / spend, 6), round(hi / spend, 6)


def build_row(fid, meta, cells, eff, hist, *, now=None, window_days=None) -> dict:
    """`cells` are the feature's cells (any mode); `eff` the ledger aggregate for it (or None); `hist` its state log."""
    now = now or time.time()
    traits = ac.feature_traits(fid)
    books, trait, risk = traits["books"], traits["trait"], traits["risk"]
    code_ts = max([ts for ts, st, src in hist if src == "code"], default=None)
    code_day = fold.local_day(code_ts, 0) if code_ts else None
    use = {k: c for k, c in cells.items() if (code_day is None or k[5] >= code_day)}
    tot = fold.Cell()
    for c in use.values():
        tot.merge(c)
    state_now = meta.get("state_now") or "off"
    entry = max([ts for ts, st, src in hist if st == state_now], default=None)
    if entry is None and tot.first_ts is not None:
        entry = tot.first_ts
    age_ts = max(x for x in (entry, code_ts) if x is not None) if (entry or code_ts) else None
    age_days = int(max(0.0, now - age_ts) // 86400) if age_ts else 0
    days = len({k[5] for k, c in use.items() if c.seen > 0})
    eligible = tot.seen - tot.S_plumb - tot.S_unclass - tot.E - tot.M
    observer = trait == "observer" or books == "row_observation"
    fired = tot.A + tot.O_est + (tot.O_zero if observer else 0)
    lo_on, hi_on, sp_on, unp_on, est_on_tok = _val(use, "o")
    lo_sh, hi_sh, sp_sh, unp_sh, est_sh_tok = _val(use, "s")
    use_on = tot.seen_on > 0
    s_lo, s_hi = _frac(lo_on, hi_on, sp_on) if use_on else _frac(lo_sh, hi_sh, sp_sh)
    p95 = fold.overhead_quantile(tot.ov_hist, 0.95)
    p50 = fold.overhead_quantile(tot.ov_hist, 0.5)
    ledger = eff or {}
    avoided, spent = int(ledger.get("tokens_avoided") or 0), int(ledger.get("tokens_spent") or 0)
    guard = _guardrail(tot)
    fire_chats = (tot.fired_chats | (tot.obs_chats if observer else set()))
    wanted = dict(
        cls=books, trait=trait, state_now=state_now, ledger_rows=int(ledger.get("events") or 0),
        seen_on=tot.seen_on, seen_shadow=tot.seen_shadow, A=tot.A, A_est=tot.A_est, booked_A=tot.booked_A,
        O_est=tot.O_est, O_zero=tot.O_zero, N=tot.N, S_plumb=tot.S_plumb, S_work=tot.S_work, S_unclass=tot.S_unclass,
        E=tot.E, M=tot.M, est_would=est_sh_tok, tok_avoided=avoided, tok_spent=spent,
        loss_rows=int(ledger.get("loss_rows") or 0), days=days, age_days=age_days, n_ok=tot.n_ok,
        s_lo=s_lo, s_hi=s_hi, p95_ms=p95, guardrail_breach=bool(guard and guard["breach"]), lab=None,
        instr_v=INSTR_V, codec_v=CODEC_V, elig_chats=len(tot.elig_chats), fired_chats=len(fire_chats),
        active_days=fold.days_with_calls(use, fid, min_calls=MIN_DAY_CALLS), calibrated=False,
        unknown_actions=tot.U)
    names = {f.name for f in dataclasses.fields(fv.VerdictInputs)}
    v = fv.verdict(fv.VerdictInputs(**{k: x for k, x in wanted.items() if k in names}))
    first, last = tot.first_ts, tot.last_ts
    dayfmt = lambda ts: fold.local_day(ts, 0) if ts else None      # noqa: E731
    skip_top = sorted(tot.skip.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    has_value = bool(tot.est_on["in_tok"] or tot.est_on["out_tok"] or tot.est_on["cache_read"] or avoided or spent)
    effect = None
    if ledger or has_value or est_sh_tok:
        tclass = ledger.get("token_class") or "in_tok"
        effect = {
            "booked_rows": int(ledger.get("events") or 0),
            "tokens_avoided": {"in_tok": avoided if tclass == "in_tok" else 0,
                               "out_tok": avoided if tclass == "out_tok" else 0,
                               "cache_read": avoided if tclass == "cache_read" else 0},
            "tokens_spent": spent, "net_tokens": avoided - spent, "est_applied_tokens": est_on_tok,
            "est_would_tokens": est_sh_tok,
            "value_usd": {"lo": round(lo_on, 6), "hi": round(hi_on, 6),
                          "stored": (round(ledger["dollars_avoided"], 6) if ledger.get("dollars_avoided") is not None
                                     else None),
                          "unpriced_events": int(ledger.get("events_unpriced") or 0) + unp_on,
                          "basis": list(ledger.get("bases") or []), "label": LABEL_RANGE},
            "spend_fraction": {"lo": s_lo, "hi": s_hi, "n_ok": tot.n_ok, "of": "billed spend of the same calls",
                               "unit": "API-equivalent"},
            "confidence": "estimate"}
    n_ov = tot.ov_n
    tok_ms = round((avoided - spent) / tot.ov_sum, 1) if (n_ov and tot.ov_sum > 0 and avoided - spent > 0) else None
    return {
        "id": fid, "label": meta.get("label") or fid, "group": meta.get("group") or "Other",
        "origin": "learner" if fid.startswith("learn_") else "builtin", "books": books, "trait": trait, "risk": risk,
        "state_now": state_now, "source": meta.get("source") or "unknown",
        "verdict": {**{k: v[k] for k in ("code", "family", "label", "action", "confidence", "sunset_candidate",
                                         "sunset_blockers", "reasons", "progress")},
                    "since": dayfmt(age_ts), "caveats": _caveats(effect, books)},
        "grade": {"apply": "counted" if tot.seen else "none",
                  "value": "estimated" if (effect and (est_on_tok or est_sh_tok or avoided)) else "none",
                  "overhead": "counted" if n_ov else "none", "quality": "none"},
        "exposure": {"seen_on": tot.seen_on, "seen_shadow": tot.seen_shadow, "eligible": eligible,
                     "chats": len(tot.chats), "eligible_chats": len(tot.elig_chats), "days_observed": days,
                     "active_days": fold.days_with_calls(use, fid, min_calls=MIN_DAY_CALLS),
                     "days_on": len({k[5] for k, c in use.items() if c.seen_on > 0}),
                     "first_seen": dayfmt(first), "last_seen": dayfmt(last),
                     "ever_on": bool(tot.seen or ledger or any(st in ("on", "shadow") for _t, st, _s in hist)),
                     "age_days_in_mode": age_days if age_ts else None},
        "action": None if not tot.seen else {
            "applied": tot.A, "would_apply": tot.O_est, "observed": tot.O_zero, "no_change": tot.N,
            "skipped": {"plumbing": tot.S_plumb, "workload": tot.S_work, "unclassified": tot.S_unclass},
            "skip_top": [{"reason": k.split(":", 1)[1], "class": k.split(":", 1)[0], "n": n} for k, n in skip_top],
            "errors": tot.E, "silent": tot.M,
            "fire_rate": {"point": round(fired / eligible, 4) if eligible > 0 else None,
                          "wilson95": wilson(fired, eligible)},
            "zero_upper95": round(fv.cp_zero_upper(eligible), 4) if (fired == 0 and eligible > 0) else None},
        "effect": effect,
        "cost": None if not n_ov else {"overhead_ms": {"mean": round(tot.ov_sum / n_ov, 2), "p95": p95, "p50": p50,
                                                        "n": n_ov, "coverage": round(n_ov / tot.seen, 3)},
                                       "tok_per_ms": tok_ms},
        "guardrails": guard,
        "lab": {"evidence": None, "stale": False, "positive_control": "none"},
        "progress": v.get("progress"), "policy_v": fv.POLICY_V}


def _guardrail(tot):
    """The cache-break check (observational, never causal): a rewrite of a cached prefix can turn cache reads into
    writes. Compare the cache-read share of input tokens on this feature's applied calls with its other calls."""
    if tot.ap_n == 0 and tot.ot_n == 0:
        return None
    ap = round(tot.ap_cr / tot.ap_in, 4) if tot.ap_in else None
    ot = round(tot.ot_cr / tot.ot_in, 4) if tot.ot_in else None
    diff = round(ot - ap, 4) if (ap is not None and ot is not None) else None
    breach = bool(diff is not None and tot.ap_n >= CACHE_BREAK_MIN_APPLIED and tot.ot_n >= CACHE_BREAK_MIN_OTHER
                  and diff >= CACHE_BREAK_DIFF)
    return {"kind": "cache_read_share", "n_applied": tot.ap_n, "n_other": tot.ot_n, "applied_share": ap,
            "other_share": ot, "diff": diff, "breach": breach, "grade": "observational"}


def _caveats(effect, books) -> list:
    out = []
    if effect and (effect["est_applied_tokens"] or effect["est_would_tokens"] or effect["net_tokens"]):
        out.append("Value is an estimate shown as a " + LABEL_RANGE + ", in API-equivalent terms.")
    if books == "counters_only":
        out.append("Keeps only counters since the gateway started; no per-call value record exists.")
    out.append("Answer quality is not measured (lab only).")
    return out
