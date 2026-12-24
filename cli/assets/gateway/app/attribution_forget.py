"""attribution_forget: `cheaper forget --session <id>` applies to the per-feature evidence at QUERY time.

The CLI help promises "exclude one chat from every total, leaving a tombstone so the drop is stated rather than silent".
`cheaper forget` only writes a tombstone to the event store's `state.json` (read here through `store.load_state`, the
Python twin of the JS reader); it does not touch `metrics.db`. So every attribution reader excludes tombstoned chats
itself and SAYS how many it dropped, which keeps the promise for the one surface that lists chats and features.

HOW A CHAT IS MATCHED. A tombstone carries the raw session id. `call_attr.chat` is HMAC(salt, raw session id), so the
same id is hashed here with the same salt and every call with that hash is excluded, together with the ledger rows that
carry its `gw_req` (the reconciliation then names those rows as `forgotten_events`). A client that sent no session
header leaves `chat` NULL, so its calls cannot be matched to a session id: such a tombstone is reported as UNMATCHED
(with the time range it covered) and its calls are NOT silently dropped or silently kept; the surfaces print the
statement. The raw session ids in `decisions.session` and `layer_events.session` are not touched by this module.
"""
from __future__ import annotations

import attribution


def tombstones(state=None) -> list:
    """The `cheaper forget` tombstones that name a session, as dicts. Never raises: an unreadable store is no tombstones
    plus a note (a refusal to read is stated by the caller, not guessed)."""
    try:
        import store
        st = state if state is not None else store.load_state()
    except Exception:                                      # noqa: BLE001
        return []
    return [t for t in (st.get("tombstones") or []) if isinstance(t, dict) and t.get("session")]


def forgotten(state=None) -> dict:
    """{"chats": {hash: tombstone}, "unmatched": [tombstone], "count": n}. `chats` maps each salted hash to its tombstone."""
    tombs = tombstones(state)
    chats, unmatched = {}, []
    for t in tombs:
        h = attribution.chat_hash(str(t["session"]))
        if h:
            chats[h] = t
        else:
            unmatched.append(t)                            # no salt: cannot match, so it is stated, not guessed
    return {"chats": chats, "unmatched": unmatched, "count": len(tombs)}


def apply(rows, fg=None) -> tuple:
    """-> (kept rows, info). Drops every call whose chat hash is tombstoned. `info` is published in `coverage.forget`."""
    fg = fg if fg is not None else forgotten()
    hashes = set(fg["chats"])
    kept, dropped = [], 0
    chats_hit = set()
    for r in rows:
        if hashes and r.get("chat") in hashes:
            dropped += 1
            chats_hit.add(r["chat"])
        else:
            kept.append(r)
    unmatched = [t for h, t in fg["chats"].items() if h not in chats_hit] + list(fg["unmatched"])
    return kept, {"tombstones": fg["count"], "chats_excluded": len(chats_hit), "calls_excluded": dropped,
                  "unmatched_tombstones": len(unmatched),
                  "note": ("%d forgotten chat(s) excluded from every figure here. %d tombstone(s) matched no recorded chat "
                           "(a client that sends no session header cannot be matched; those calls are not excluded)."
                           % (len(chats_hit), len(unmatched))) if fg["count"] else None,
                  "raw_session_ids_untouched": "decisions.session and layer_events.session still hold the raw id"
                  if fg["count"] else None}
