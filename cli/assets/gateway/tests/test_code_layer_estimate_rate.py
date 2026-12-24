"""The code layers' ledger row is valued at the rate its display label names.

The closing tagline and the dashboard label `chars_over_3.5_no_tokenizer` as "characters/3.5 estimate,
fresh input rate" (LAYER_BASES, LS_BASES). `record_layer_event` defaults to the cache-read rate, so the label
is only true while `more_layers._Sink.flush_code` keeps passing `token_class="in_tok"`. This drives that
writer into a real ledger and checks the dollars against both rates.
Doc: docs/infra-savings/2026-12-24-code-layer-estimate-dollars.md.
"""
import code_layer
import layer_kit as lk
import metrics
import more_layers

MODEL = "claude-sonnet-4-5"
TOKENS = 1_000_000


def test_a_booked_code_layer_row_is_valued_at_the_fresh_input_rate(tmp_path):
    ledger = metrics.Metrics(str(tmp_path / "metrics.db"))
    sink = more_layers._Sink(ledger.record_layer_event, MODEL, "s1")
    sink.record(lk.LayerEvent(
        "set_norm", "on", "apply", True, session="s1",
        est_tokens_avoided=TOKENS, est_basis=code_layer.BASIS))
    sink.request_id = "req-1"
    sink.flush_code()

    row = ledger.layer_summary()["layers"]["set_norm"]
    fresh = metrics.cost_of_model(MODEL, in_tok=TOKENS)
    cached = metrics.cost_of_model(MODEL, cache_read=TOKENS)
    assert fresh and cached and fresh > cached, "the two rates must differ or this proves nothing"
    assert row["bases"] == [code_layer.BASIS]
    assert row["tokens_avoided"] == TOKENS
    assert abs(row["dollars_avoided"] - fresh) < 1e-9
