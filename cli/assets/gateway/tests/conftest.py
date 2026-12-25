"""Test isolation for the gateway suite.

Two module-level side effects in ``app.py`` decide what the whole suite touches:
``METRICS = Metrics()`` opens ``~/.cheaper/metrics.db`` and ``auth.ensure_token()``
mints ``~/.cheaper/dash.token``. Both run at IMPORT time, so the environment has to
be redirected before any test module imports ``app`` -- a fixture would be too late.

conftest.py is imported during collection, ahead of every test module, which makes
this the only correct place for it. Without it the suite would read and mutate the
developer's real usage database and could overwrite their live dashboard token.
"""

from __future__ import annotations

import itertools
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

_TMP = Path(tempfile.mkdtemp(prefix="cheaper-gwtest-"))

# Redirect BOTH stores. `setdefault` so a caller that already pinned them (CI matrix,
# a focused debugging run) keeps their choice.
os.environ.setdefault("CHEAPER_DB", str(_TMP / "metrics.db"))
os.environ.setdefault("CHEAPER_TOKEN_FILE", str(_TMP / "dash.token"))
os.environ.setdefault("CHEAPER_EVENTS_DIR", str(_TMP / "events"))
os.environ.setdefault("CHEAPER_CATALOG_FILE", str(_TMP / "catalog" / "current.json"))
os.environ.setdefault("CHEAPER_PROVIDER_PRICES_DIR", str(_TMP / "provider-prices"))
os.environ.setdefault("CHEAPER_CATALOG_DISABLE_REFRESH", "true")
# The phase-A learning store is OFF unless ROUTER_LEARNING=record, but if a test ever turns it
# on without choosing a path it must still never reach the developer's real ~/.cheaper.
os.environ.setdefault("CHEAPER_LEARNING_DB", str(_TMP / "learning.db"))
# Every other store that resolves a default under the real ~/.cheaper (readiness gap G23). Each of
# these modules reads the variable on first use, so a test that reaches the default path would
# otherwise write the developer's real files (the rewrite memo and the cluster/memory databases) or
# read the real feature switchboard (`features.json` with a layer forced on makes
# test_layers_endpoint fail at origin/dev). `tests/test_test_isolation.py` fails when a new store
# module appears here without a redirect.
os.environ.setdefault("CHEAPER_CLUSTER_DB", str(_TMP / "clusters.db"))
os.environ.setdefault("CHEAPER_MEMORY_DB", str(_TMP / "memory.db"))
os.environ.setdefault("CHEAPER_FEATURES_FILE", str(_TMP / "features.json"))
os.environ.setdefault("CHEAPER_REWRITE_MEMO", str(_TMP / "rewrite_memo"))
# Provider price sheets (provider_prices.py): an isolated directory, and no network
# fetch of the public OpenRouter/HF lists from inside the suite.
os.environ.setdefault("CHEAPER_PROVIDER_PRICES_DIR", str(_TMP / "provider-prices"))
os.environ.setdefault("CHEAPER_PROVIDER_PRICES_DISABLE_REFRESH", "true")

import gc  # noqa: E402
import inspect  # noqa: E402
import re  # noqa: E402

import pytest  # noqa: E402

_TIMES_SOMETHING = re.compile(r"LATENCY_BUDGET|latency_budget|p95|perf_counter|timed\(|timed_cold|overhead_ms|\.ms\b")


@pytest.fixture(autouse=True)
def _latency_tests_do_not_time_the_suites_heap(request):
    """A full garbage collection scans every object the earlier tests left alive, 50 ms to over 200 ms late in
    the suite, and lands inside whichever sample triggers it. For a test that times something, those objects are
    set aside (`gc.freeze`, constant time) so a collection only scans what the test itself allocates. Collections
    stay on and every limit is unchanged. Doc: docs/infra-savings/2026-12-24-layer-gc-pause.md."""
    fn = getattr(request.node, "function", None)
    try:
        timing = bool(fn and _TIMES_SOMETHING.search(inspect.getsource(fn)))
    except (OSError, TypeError):
        timing = False
    if not timing:
        yield
        return
    gc.freeze()
    try:
        yield
    finally:
        gc.unfreeze()


@pytest.fixture(autouse=True)
def _fresh_layer_timing():
    """The latency tally and the per-layer breaker are process-wide (readiness gaps G15 and G22): without
    this a layer that three earlier tests happened to run slowly would be switched off for the next one."""
    import layer_timing
    layer_timing.TIMING.reset()
    yield


_PLAN_DIR = tempfile.mkdtemp(prefix="cheaper-test-plans-")
_PLAN_FILES = itertools.count()


@pytest.fixture(autouse=True)
def _fresh_conversation_plans(monkeypatch):
    """A conversation's plan outlives a request, in memory and on disk, and test requests look alike: without this a
    test gets the edits (or none) of an earlier test's conversation (spec 002 T019)."""
    plans = sys.modules.get("conversation_plan")          # not imported for tests that have no use for it
    if plans is not None:
        plans.reset()
        monkeypatch.setattr(plans, "PATH", os.path.join(_PLAN_DIR, "%d.db" % next(_PLAN_FILES)))
    yield


@pytest.fixture()
def gw_token() -> str:
    """The token the test gateway is enforcing. Tests attach it as the
    ``x-cheaper-token`` header; the query-string form is covered explicitly by the
    auth tests, because a browser navigating to /dashboard cannot set a header."""
    import auth  # noqa: WPS433 - deliberately late, after the env is redirected
    return auth.ensure_token()


@pytest.fixture()
def auth_headers(gw_token) -> dict:
    return {"x-cheaper-token": gw_token}
