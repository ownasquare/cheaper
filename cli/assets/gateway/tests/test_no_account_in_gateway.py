"""G6: the gateway knows nothing about a Cheaper account (design section 10, errata D1).

The optional Cheaper account lives in the desktop app, the CLI and the cheaper-web Worker. The gateway must stay
account-free, so that skipping the account can never change what the gateway does (invariant S1) and a gateway
bug can never reach an account token (S8). Two halves:

1. A SCANNER over the gateway's own source (`cli/assets/gateway`, every `*.py` outside `tests/`) for exact,
   account-specific patterns: an import of an account module, the account host, the device-token prefix `chd_`,
   the entitlement file, the account state directory and the Worker's slug. A loose word such as "account" is
   NOT a pattern: it matches 20 files today (a Gemini account, "closed to new accounts", `_account_model_map`).
   For the served pages (`*.html`, `*.js` under `app/`) only the four literals apply; the Account tab's bridge
   identifiers (`acctBridge`, `account(`, `subscription(`, `upgrade(`) are an explicit ALLOWLIST.
2. A ROUTE check: no route registered with a decorator in the gateway has an account-shaped path.

The scanner is calibrated both ways, because a scan that can only pass proves nothing:
* a planted-violation fixture (`tests/fixtures/account_planted_violations.*.txt`) that every pattern must flag;
* a copy of the REAL `app/` tree with one violation planted into a real file, which must produce exactly one hit;
* a clean sample (`account_clean_sample.py.txt`) of the vocabulary the gateway really uses, which must produce none;
* a non-empty-scan companion: more than 300 files and more than 50,000 lines were scanned.
Match counts are asserted per pattern (expected 0), so a failure names the pattern.

The `Feature.tier` half of G6 (every feature's `tier` is None) is `tests/test_features.py::test_the_registry_makes_no_free_or_paid_claim`;
this file re-asserts it through the same module so the two cannot drift apart silently.

Pure file reads: no server, no network, no browser.
"""
from __future__ import annotations

import re
import shutil
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, NamedTuple

GATEWAY = Path(__file__).resolve().parent.parent          # cli/assets/gateway
APP = GATEWAY / "app"
FIXTURES = Path(__file__).resolve().parent / "fixtures"

# Patterns for Python source. Each is exact: a bare "account" never matches.
PY_PATTERNS: Dict[str, "re.Pattern[str]"] = {
    "import_account": re.compile(r"^\s*(?:import|from)\s+account\b"),
    "cheaper_account_module": re.compile(r"\b(?:cheaper_account|account_client)\b"),
    "account_host": re.compile(r"account\.cheaper\.app"),
    "device_token_prefix": re.compile(r"(?<![A-Za-z0-9])chd_"),
    "entitlement_file": re.compile(r"entitlement\.json"),
    "account_state_dir": re.compile(r"\.cheaper/account"),
    "account_slug": re.compile(r"cheaper-account"),
}
# Served pages: only the four literals (errata D1).
HTML_PATTERNS = {k: PY_PATTERNS[k] for k in ("account_host", "device_token_prefix", "entitlement_file", "account_state_dir")}

# The Account tab's existing bridge identifiers. Allowed; recorded so a reader sees what the scan deliberately skips.
ALLOWLIST = ("acctBridge", "account(", "subscription(", "upgrade(")

# A route decorator and the first string argument.
ROUTE_RE = re.compile(r"""^\s*@\w+\.(?:get|post|put|delete|patch|head|options|api_route|websocket|route)\(\s*['"]([^'"]*)['"]""")
# Paths an account API would use. Anchored at the front of the path or after /api/v1.
ACCOUNT_PATH_RE = re.compile(
    r"^(?:/api/v1)?/(?:login|logout|signup|signin|sign-in|authorize|account|accounts|whoami|me|token|revoke|devices?|entitlements?)(?:/|$)")


class Hit(NamedTuple):
    pattern: str
    path: str
    line: int
    text: str


def scan_text(text: str, patterns: Dict[str, "re.Pattern[str]"], path: str = "<text>") -> List[Hit]:
    hits: List[Hit] = []
    for n, line in enumerate(text.splitlines(), 1):
        for name, rx in patterns.items():
            if rx.search(line):
                hits.append(Hit(name, path, n, line.strip()[:160]))
    return hits


def _files(root: Path):
    for p in sorted(root.rglob("*")):
        if not p.is_file() or "__pycache__" in p.parts:
            continue
        rel = p.relative_to(root)
        if rel.parts and rel.parts[0] == "tests":                       # the tests (and fixtures) are out of scope
            continue
        yield p, rel


def scan_tree(root: Path):
    """Scan every gateway source file under `root`. Returns (files_scanned, lines_scanned, hits)."""
    files = lines = 0
    hits: List[Hit] = []
    for p, rel in _files(root):
        if p.suffix == ".py":
            patterns = PY_PATTERNS
        elif p.suffix in (".html", ".js"):
            patterns = HTML_PATTERNS
        else:
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        files += 1
        lines += text.count("\n") + 1
        hits.extend(scan_text(text, patterns, str(rel)))
    return files, lines, hits


def route_paths(root: Path) -> List[str]:
    out: List[str] = []
    for p, _rel in _files(root):
        if p.suffix != ".py":
            continue
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            m = ROUTE_RE.match(line)
            if m:
                out.append(m.group(1))
    return out


def counts_of(hits: Iterable[Hit], patterns) -> Dict[str, int]:
    c = Counter(h.pattern for h in hits)
    return {name: c.get(name, 0) for name in patterns}


# ----------------------------------------------------------------------------------------------------------
# The real tree
# ----------------------------------------------------------------------------------------------------------

def test_the_gateway_source_has_no_account_reference_and_the_counts_say_so():
    files, lines, hits = scan_tree(GATEWAY)
    counts = counts_of(hits, PY_PATTERNS)
    assert files > 300 and lines > 50_000, f"scan too small to mean anything: {files} files, {lines} lines"
    assert counts == {name: 0 for name in PY_PATTERNS}, (
        "the gateway references the Cheaper account: " + "; ".join(f"{h.pattern} {h.path}:{h.line} {h.text!r}" for h in hits[:10]))
    assert hits == []


def test_the_scan_is_not_vacuous_it_reads_the_python_and_the_served_pages():
    scanned = {rel.as_posix() for _p, rel in _files(GATEWAY) if _p.suffix in (".py", ".html", ".js")}
    # Non-empty companions: the files the invariant is about are in the scan, and the tests are not.
    for must in ("app/app.py", "app/features.py", "app/auth.py", "app/dashboard.html", "app/report.html"):
        assert must in scanned, f"{must} is not in the scan"
    assert not any(s.startswith("tests/") for s in scanned), "tests are out of scope"
    assert sum(1 for s in scanned if s.endswith(".py")) > 300


def test_the_allowlisted_bridge_identifiers_really_are_in_the_page_and_are_not_patterns():
    html = (APP / "dashboard.html").read_text(encoding="utf-8")
    for ident in ALLOWLIST:
        assert ident in html, f"allowlisted identifier {ident!r} is not in dashboard.html (the allowlist is stale)"
        for name, rx in PY_PATTERNS.items():
            assert not rx.search(ident), f"allowlisted {ident!r} would be flagged by {name}"
    assert scan_text(html, HTML_PATTERNS, "app/dashboard.html") == [], "the dashboard names an account literal"


def test_no_route_in_the_gateway_has_an_account_shaped_path():
    paths = route_paths(GATEWAY)
    assert len(paths) >= 10, f"only {len(paths)} routes found; the route reader is broken: {paths}"
    assert "/healthz" in paths and "/api/v1/features" in paths, "known routes are missing from the reader's output"
    bad = [p for p in paths if ACCOUNT_PATH_RE.match(p)]
    assert bad == [], f"account-shaped gateway routes: {bad}"


def test_every_feature_tier_is_none_through_the_features_module():
    import features as F
    assert len(F.FEATURES) > 20, "the feature registry is empty or the import broke"
    assert all(f.tier is None for f in F.FEATURES), "a feature carries a tier: billing belongs to cheaper-web"


# ----------------------------------------------------------------------------------------------------------
# Calibration: the scanner can fail (planted violations) and does not over-fire (clean sample)
# ----------------------------------------------------------------------------------------------------------

def _fixture(name: str) -> str:
    text = (FIXTURES / name).read_text(encoding="utf-8")
    assert len(text.splitlines()) >= 5, f"fixture {name} is empty or truncated"
    return text


def test_the_planted_python_fixture_trips_every_pattern():
    hits = scan_text(_fixture("account_planted_violations.py.txt"), PY_PATTERNS, "planted.py")
    counts = counts_of(hits, PY_PATTERNS)
    # import_account has two planted lines (import / from); every other pattern has at least one.
    assert counts["import_account"] == 2, counts
    for name in PY_PATTERNS:
        assert counts[name] >= 1, f"the scanner does not flag the planted {name}: {counts}"
    assert not [h for h in hits if h.text.startswith("#")], "comment lines in the fixture are not violations"


def test_the_planted_html_fixture_trips_exactly_the_four_literals():
    text = _fixture("account_planted_violations.html.txt")
    counts = counts_of(scan_text(text, HTML_PATTERNS, "planted.html"), HTML_PATTERNS)
    assert counts == {"account_host": 1, "device_token_prefix": 1, "entitlement_file": 1, "account_state_dir": 1}, counts
    # The python-only patterns are not applied to a served page: html mode has exactly the four keys, and the
    # fixture really contains python-only shapes that WOULD be flagged if the mode were wrong (non-empty companion).
    assert set(HTML_PATTERNS) == set(counts)
    assert "cheaper_account account_client cheaper-account" in text
    py_only = {k: PY_PATTERNS[k] for k in ("cheaper_account_module", "account_slug")}
    assert len(scan_text(text, py_only, "x")) >= 2, "the control text no longer holds the python-only module names"


def test_the_clean_sample_has_no_hit_so_no_loose_word_pattern_has_crept_in():
    text = _fixture("account_clean_sample.py.txt")
    assert scan_text(text, PY_PATTERNS, "clean.py") == []
    # Non-empty companion: the sample really contains the words a loose pattern would catch.
    for word in ("AccountState", "_account_model_map", "closed to new accounts", "LoginForm", "signup", "accounting", "touchd_x"):
        assert word in text, f"the clean sample lost {word!r}; the negative control is no longer testing it"


def test_a_violation_planted_in_a_copy_of_the_real_tree_is_flagged_exactly_once(tmp_path):
    root = tmp_path / "gateway"
    shutil.copytree(GATEWAY / "app", root / "app", ignore=shutil.ignore_patterns("__pycache__"))
    files, _lines, hits = scan_tree(root)
    assert files > 300 and hits == [], "the copy must start clean (control)"
    victim = root / "app" / "features.py"
    victim.write_text(victim.read_text(encoding="utf-8") + '\nACCOUNT_BASE = "https://account.cheaper.app"\n', encoding="utf-8")
    _f, _l, hits = scan_tree(root)
    assert [(h.pattern, h.path) for h in hits] == [("account_host", "app/features.py")], hits
    # A fresh import of an account module in a NEW file is flagged too.
    (root / "app" / "sneaky.py").write_text("import account\n", encoding="utf-8")
    _f, _l, hits = scan_tree(root)
    assert sorted((h.pattern, h.path) for h in hits) == [("account_host", "app/features.py"), ("import_account", "app/sneaky.py")]


def test_planted_violation_in_a_served_page_is_flagged(tmp_path):
    root = tmp_path / "gateway"
    shutil.copytree(GATEWAY / "app", root / "app", ignore=shutil.ignore_patterns("__pycache__"))
    page = root / "app" / "dashboard.html"
    original = page.read_text(encoding="utf-8")
    planted = original + "\n<script>var t='chd_';</script>\n"
    assert planted != original and "var t='chd_'" in planted, "the plant did not land"
    page.write_text(planted, encoding="utf-8")
    _f, _l, hits = scan_tree(root)
    assert [(h.pattern, h.path) for h in hits] == [("device_token_prefix", "app/dashboard.html")], hits


def test_tests_are_out_of_scope_so_this_file_and_its_fixtures_cannot_trip_the_scan(tmp_path):
    root = tmp_path / "gateway"
    (root / "app").mkdir(parents=True)
    (root / "tests" / "fixtures").mkdir(parents=True)
    (root / "app" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    (root / "tests" / "t.py").write_text("import account\n", encoding="utf-8")
    (root / "tests" / "fixtures" / "p.py").write_text("A = 'account.cheaper.app'\n", encoding="utf-8")
    files, _l, hits = scan_tree(root)
    assert (files, hits) == (1, [])


def test_a_planted_account_route_is_flagged_and_known_good_routes_are_not(tmp_path):
    for bad in ("/login", "/api/v1/me", "/api/v1/token", "/account", "/api/v1/account/devices", "/authorize", "/api/v1/revoke"):
        assert ACCOUNT_PATH_RE.match(bad), f"{bad} should be account-shaped"
    for good in ("/healthz", "/api/v1/features", "/api/v1/reports/trend", "/v1/messages", "/dashboard", "/metrics", "/ws",
                 "/api/v1/layers/lookup", "/{path:path}", "/analytics/v1"):
        assert not ACCOUNT_PATH_RE.match(good), f"{good} must not be flagged"
    root = tmp_path / "gateway"
    (root / "app").mkdir(parents=True)
    (root / "app" / "r.py").write_text('@app.get("/api/v1/me")\nasync def me(): ...\n@app.post("/v1/messages")\nasync def m(): ...\n', encoding="utf-8")
    assert route_paths(root) == ["/api/v1/me", "/v1/messages"]
