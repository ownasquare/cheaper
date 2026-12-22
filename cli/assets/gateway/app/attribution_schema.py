"""attribution_schema: the additive tables behind the per-feature evidence (nothing else in the gateway imports this).

`ensure(conn)` is called from `Metrics._init` with the connection that creates `decisions` and `layer_events`.
Everything is `CREATE ... IF NOT EXISTS` or a guarded ADD COLUMN, so it is idempotent and a second gateway start
changes nothing. It never drops, rewrites or reads a row of an existing table, and it never touches `decisions`.

Tables (design: docs/attribution/2026-12-21-feature-evidence.md section 5):

  call_attr          one compact, content-free row per proxied call: timing, harness, a salted chat hash,
                     models, effort, tokens, and a packed string of what every non-off feature did.
  feature_state_log  every Off/Shadow/On transition we saw, and where we saw it from.
  cfg_dict           the interned configuration hashes (which features were on together, from when).
  coverage_daily     how many calls the funnel saw, skipped or could not parse, per local day.

`layer_events` gains three nullable columns (`mode`, `token_class`, `gw_req`): the valuation class and the mode
are otherwise lost after the dollars are written. Old rows keep NULL, which is the honest value.

NOT stored, on purpose: user agent, raw session id, prompt or response text, any header value except the
sanitised arm label, tool or parameter names, the router reason, any hash of content. See section 14.
"""
from __future__ import annotations

CALL_ATTR_COLUMNS = (
    "gw_req", "request_id", "ts", "tzo", "api", "status", "stream", "t_headers_ms", "t_first_ms", "t_total_ms",
    "t_layers_ms", "fallback", "harness", "harness_src", "chat", "chat_src", "model_req", "model_srv",
    "usage_source", "in_tok", "out_tok", "cache_read", "cache_c5", "cache_c1", "effort", "effort_raw", "effort_src",
    "effort_applied", "cfg", "layers", "nlayers", "ov_ms", "arm", "code_sha", "v")

_DDL = (
    """CREATE TABLE IF NOT EXISTS call_attr (
        gw_req TEXT PRIMARY KEY, request_id TEXT, ts REAL NOT NULL, tzo INTEGER,
        api TEXT NOT NULL, status INTEGER, stream INTEGER NOT NULL DEFAULT 0,
        t_headers_ms INTEGER, t_first_ms INTEGER, t_total_ms INTEGER, t_layers_ms INTEGER,
        fallback INTEGER NOT NULL DEFAULT 0,
        harness TEXT NOT NULL DEFAULT 'unknown', harness_src TEXT NOT NULL DEFAULT 'unknown',
        chat TEXT, chat_src TEXT, model_req TEXT, model_srv TEXT, usage_source TEXT,
        in_tok INTEGER, out_tok INTEGER, cache_read INTEGER, cache_c5 INTEGER, cache_c1 INTEGER,
        effort TEXT, effort_raw TEXT, effort_src TEXT, effort_applied TEXT, cfg TEXT, layers TEXT,
        nlayers INTEGER NOT NULL DEFAULT 0, ov_ms REAL, arm TEXT, code_sha TEXT,
        v INTEGER NOT NULL DEFAULT 1)""",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_call_attr_rid ON call_attr(request_id) WHERE request_id IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS idx_call_attr_ts ON call_attr(ts DESC)",
    "CREATE INDEX IF NOT EXISTS idx_call_attr_cfg ON call_attr(cfg, ts)",
    "CREATE INDEX IF NOT EXISTS idx_call_attr_chat ON call_attr(chat, ts)",
    """CREATE TABLE IF NOT EXISTS feature_state_log (
        ts REAL NOT NULL, tzo INTEGER, feature TEXT NOT NULL, state TEXT NOT NULL, prev TEXT,
        source TEXT NOT NULL, client TEXT, code_sha TEXT)""",
    "CREATE INDEX IF NOT EXISTS idx_fsl_feature ON feature_state_log(feature, ts)",
    """CREATE TABLE IF NOT EXISTS cfg_dict (
        cfg TEXT PRIMARY KEY, modes TEXT NOT NULL, first_ts REAL NOT NULL, code_sha TEXT)""",
    """CREATE TABLE IF NOT EXISTS coverage_daily (
        day TEXT PRIMARY KEY, seen INTEGER NOT NULL DEFAULT 0, facts INTEGER NOT NULL DEFAULT 0,
        bypass INTEGER NOT NULL DEFAULT 0, unparsed INTEGER NOT NULL DEFAULT 0,
        other_path INTEGER NOT NULL DEFAULT 0, fallback INTEGER NOT NULL DEFAULT 0,
        truncated INTEGER NOT NULL DEFAULT 0, write_failures INTEGER NOT NULL DEFAULT 0,
        dropped INTEGER NOT NULL DEFAULT 0)""",
)
_LAYER_COLUMNS = (("mode", "TEXT"), ("token_class", "TEXT"), ("gw_req", "TEXT"))


def _columns(c, table: str) -> set:
    return {r[1] for r in c.execute("PRAGMA table_info(%s)" % table).fetchall()}


def ensure(c) -> dict:
    """Create what is missing. Returns {"layer_columns": bool, "error": str|None}; never raises.

    `layer_columns` is True only when `layer_events` really has all three new columns afterwards, so the
    writer in metrics.py falls back to its original INSERT when an ALTER was refused (a read-only copy, a
    locked file): the financial write path must never depend on this module succeeding."""
    out = {"layer_columns": False, "error": None}
    try:
        for stmt in _DDL:
            c.execute(stmt)
        have = _columns(c, "layer_events")
        if have:
            for name, typ in _LAYER_COLUMNS:
                if name not in have:
                    c.execute("ALTER TABLE layer_events ADD COLUMN %s %s" % (name, typ))
            c.execute("CREATE INDEX IF NOT EXISTS idx_layer_events_gwreq ON layer_events(gw_req)")
            out["layer_columns"] = {n for n, _ in _LAYER_COLUMNS} <= _columns(c, "layer_events")
        c.commit()
    except Exception as e:                       # noqa: BLE001 - counted and reported, never raised
        out["error"] = ("%s: %s" % (type(e).__name__, e))[:200]
    return out
