#!/usr/bin/env python3
"""The committed manifest register: `docs/attribution/baseline-manifests.json`.

Every manifest hash is committed to the repo BEFORE the first real call. The runner refuses a real (non-loopback) run unless the
manifest hash is listed in the register AS COMMITTED at HEAD (`git show HEAD:<file>`; an entry that exists only in the working
copy does not count). Verified with git, not by trusting the file. The report lists every manifest started and its spend.

  python3 baseline_register.py entry --plan <PATH-TO-PLAN-JSON>     # prints the entry to commit; it writes nothing
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import baseline_fences as F  # noqa: E402

DEFAULT_REGISTER = Path(__file__).resolve().parents[2] / "docs" / "attribution" / "baseline-manifests.json"
SHA_RE = re.compile(r"[0-9a-f]{64}")


def _git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=30)


def check_register(manifest_sha: str, register_path=None) -> None:
    """Raises F.Refused unless `manifest_sha` is listed in the register file as COMMITTED at HEAD (`git show HEAD:<file>`); an entry that exists only in the working copy does not count."""
    p = Path(register_path or DEFAULT_REGISTER)
    if not SHA_RE.fullmatch(manifest_sha or ""):
        raise F.Refused("the manifest hash is not a sha256")
    if not p.is_file():
        raise F.Refused("the manifest register %s does not exist; a real run needs its hash committed there first" % p.name)
    top = _git(p.parent, "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        raise F.Refused("the manifest register is not inside a git repository")
    root = Path(top.stdout.strip()).resolve()
    rel = str(p.resolve().relative_to(root))
    if _git(root, "ls-files", "--error-unmatch", rel).returncode != 0:
        raise F.Refused("the manifest register is not tracked by git")
    shown = _git(root, "show", "HEAD:" + rel)
    try:
        listed = {e.get("manifest_sha") for e in json.loads(shown.stdout).get("manifests", [])}
    except (ValueError, AttributeError):
        raise F.Refused("the committed manifest register is not valid JSON")
    if manifest_sha not in listed:
        raise F.Refused("manifest %s is not in the committed register: commit its entry before the first call" % manifest_sha[:12])


def entry_from_plan(plan: dict, now: float = None) -> dict:
    """The entry the analysis reads: manifest_sha, registered_at (epoch seconds), label, status and spend_usd (null until a run is analysed)."""
    return {"manifest_sha": plan["manifest_sha"], "registered_at": round(time.time() if now is None else now, 3), "label": "%s %s" % (plan["tier"], plan["model_id"]),
            "status": "registered", "spend_usd": None, "proposed_cap_usd": plan["proposed_cap_usd"], "runs": plan["runs"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["entry"])
    ap.add_argument("--plan", required=True)
    a = ap.parse_args(argv)
    print(json.dumps(entry_from_plan(json.loads(Path(a.plan).read_text())), indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
