"""Test-isolation drift guard (readiness gap G23).

``conftest.py`` has to send every store the gateway would otherwise open under the real
``~/.cheaper`` to a scratch directory, because most of them resolve their default path on first
use and the suite then reads or writes the developer's real files. On 2026-12-21 the redirect
covered five stores while the code had eleven modules building a home-relative path, and the
rewrite memo, the cluster and memory databases and the feature switchboard were all reaching the
real directory.

Three guards, each of which fails on the pre-fix tree:

* every ``app/*.py`` module that builds a home-relative path is listed here with the variable
  that redirects it (or a stated reason it only reads or hardens permissions), so a new store
  cannot be added without a decision;
* every listed variable is pinned by the suite to a scratch path, not to the real directory;
* every listed variable really is read by its module, so the table cannot go stale.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"

# module -> the variable whose value replaces its default path under ~/.cheaper.
STORE_ENV = {
    "auth.py": "CHEAPER_TOKEN_FILE",
    "cluster_reuse.py": "CHEAPER_CLUSTER_DB",
    "external_memory.py": "CHEAPER_MEMORY_DB",
    "features.py": "CHEAPER_FEATURES_FILE",
    "learning_store.py": "CHEAPER_LEARNING_DB",
    "metrics.py": "CHEAPER_DB",
    "pricing.py": "CHEAPER_CATALOG_FILE",
    "provider_prices.py": "CHEAPER_PROVIDER_PRICES_DIR",
    "query_rewrite.py": "CHEAPER_REWRITE_MEMO",
    "session_tool_share.py": "CHEAPER_DB",
    "store.py": "CHEAPER_EVENTS_DIR",
}

# Modules that name the real directory but never create or modify a store file by default.
READ_ONLY = {
    # `_harden_perms` only tightens modes on files that already exist, and `_PEEK_JSON` is read.
    "app.py": "chmod of existing files and a read of peek.json",
}

_HOME_PATH = re.compile(r"""Path\.home\(\)|expanduser\(\s*["']~|["']\.cheaper["']|/\.cheaper""")


def _modules_building_a_home_path() -> list[str]:
    out = []
    for p in sorted(APP.glob("*.py")):
        if _HOME_PATH.search(p.read_text(encoding="utf-8", errors="replace")):
            out.append(p.name)
    return out


def test_every_module_with_a_home_path_is_accounted_for():
    found = _modules_building_a_home_path()
    # Non-empty companion: a scan that matched nothing would pass the next assertion over nothing.
    assert len(found) >= 10, f"scan found only {found}"
    unaccounted = [m for m in found if m not in STORE_ENV and m not in READ_ONLY]
    assert unaccounted == [], (
        "these modules build a path under the real home but are not in STORE_ENV or READ_ONLY: "
        f"{unaccounted}. Add the variable that redirects the store to tests/conftest.py and list it here.")


def test_every_listed_store_variable_points_at_scratch_not_the_real_directory():
    real = (Path(os.path.expanduser("~")) / ".cheaper").resolve()
    for module, var in sorted(STORE_ENV.items()):
        value = os.environ.get(var)
        assert value, f"{module}: {var} is not pinned by conftest.py, so its default reaches ~/.cheaper"
        target = Path(value).expanduser().resolve()
        assert real not in (target, *target.parents), f"{module}: {var} points inside {real}"


def test_every_listed_variable_is_actually_read_by_its_module():
    for module, var in sorted(STORE_ENV.items()):
        text = (APP / module).read_text(encoding="utf-8", errors="replace")
        assert var in text, f"{module} does not mention {var}: the table is stale or the module changed"
