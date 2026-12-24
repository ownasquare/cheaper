"""limits.json and its Python reader. cli/test/limits.test.js reads the same cases through the Node reader."""

import json
from pathlib import Path

import pytest

import limits

CASES = json.loads((Path(__file__).parent / "fixtures" / "limits_broken.json").read_text(encoding="utf-8"))

# id: (warn, hard, status, max_level) -- the spec's limit table, then the feature limits.
SHIPPED = {
    "wait_p95_ms": (100, 200, "policy", 2),
    "wait_one_ms": (None, 1000, "design", 0),
    "wait_s_per_usd": (60, 120, "proposed", 0),
    "mem_total_mb": (300, 500, "proposed", 3),
    "mem_growth_mb_per_1k": (1, 5, "proposed", 3),
    "cpu_idle_pct": (1, 3, "proposed", 3),
    "cpu_busy_pct": (15, 40, "proposed", 3),
    "disk_work_mb": (100, 200, "proposed", 1),
    "disk_temp_growth_mb_per_1k": (0, 1, "proposed", 1),
    "proc_count": (4, 6, "design", 1),
    "proc_orphans": (None, 1, "design", 0),
    "hook_p95_ms": (100, 250, "proposed", 1),
    "hook_one_ms": (None, 3000, "proposed", 0),
    "engine_restarts_10m": (3, 5, "design", 3),
    "f_wait_p95_ms": (None, 100, "policy", 0),
    "f_cpu_ms": (None, 20, "proposed", 0),
    "f_mem_kept_mb": (None, 10, "proposed", 0),
    "f_mem_growth_mb_per_1k": (None, 0.5, "proposed", 0),
    "light_wait_ms": (None, 20, "proposed", 0),
    "light_cpu_ms": (None, 5, "proposed", 0),
    "light_mem_mb": (None, 1, "proposed", 0),
}


def test_shipped_file_has_every_limit_of_the_spec():
    got = limits.load()
    assert got["error"] is None
    assert set(got["limits"]) == set(SHIPPED)
    for key, (warn, hard, status, level) in SHIPPED.items():
        row = got["limits"][key]
        assert (row["warn"], row["hard"], row["status"], row["max_level"]) == (warn, hard, status, level), key
        assert row["unit"] and row["window"] and row["source"], key
        assert row["measured"] is None, key
        assert limits.acts(row) is (status != "proposed"), key


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_broken_files_warn_only(case, tmp_path):
    path = tmp_path / "limits.json"
    if case["text"] is not None:
        path.write_text(case["text"], encoding="utf-8")
    got = limits.load(str(path))
    assert got["error"] == case["error"]
    assert set(got["limits"]) == set(case["expect"])
    for key, want in case["expect"].items():
        row = got["limits"][key]
        have = {"acts": limits.acts(row), "status": row["status"], "warn": row["warn"], "hard": row["hard"],
                "max_level": row["max_level"]}
        assert have == want


def test_a_limit_that_is_not_there_does_not_act():
    assert limits.acts(None) is False
