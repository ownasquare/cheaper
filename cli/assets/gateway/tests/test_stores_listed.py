"""Every file the gateway writes is named in stores.json (spec 002, contracts/machine.md "Registries").

A gateway of its own, in an empty home, answers a few requests with every feature in shadow and a stand-in
provider. Whatever appears in that home must match a store; the Node reader (cli/src/stores.js) does the matching,
so there is one matcher. A file planted by the test must be reported, or the check proves nothing.
"""

import json
import os
import shutil
import site
import subprocess
import sys
from pathlib import Path

GATEWAY = Path(__file__).resolve().parents[1]
STORES_JS = GATEWAY.parents[1] / "src" / "stores.js"

SERVE = r'''
import json, os, httpx
import features
from fastapi.testclient import TestClient

path = features.store_path()
os.makedirs(os.path.dirname(path), exist_ok=True)
with open(path, "w", encoding="utf-8") as fh:
    json.dump({"version": features.STORE_VERSION, "overrides": {f.id: "shadow" for f in features.FEATURES}}, fh)

features.load_overrides(fresh=True)
on = features.load_overrides()[0]
assert len(on) > 200, "the features were not switched on: %d" % len(on)

import app

def provider(request):
    return httpx.Response(200, json={
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-4-5",
        "content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn",
        "usage": {"input_tokens": 900, "output_tokens": 5}})

app._client = httpx.AsyncClient(transport=httpx.MockTransport(provider))
messages = []
with TestClient(app.app) as client:
    for turn in range(3):
        messages.append({"role": "user", "content": "made-up question %d " % turn + "lorem ipsum dolor " * 200})
        r = client.post("/v1/messages", headers={"x-api-key": "made-up", "anthropic-version": "2023-06-01"},
                        json={"model": "claude-sonnet-4-5", "max_tokens": 64, "messages": messages})
        assert r.status_code == 200, r.text
        messages.append({"role": "assistant", "content": "ok"})
'''


def _unlisted(home: Path):
    script = ("const s=require(process.argv[1]);"
              "console.log(JSON.stringify(s.unlisted(process.argv[2],{home:process.argv[2],env:{}})))")
    node = shutil.which("node")
    assert node, "node is needed for the store matcher"
    out = subprocess.run([node, "-e", script, str(STORES_JS), str(home)], capture_output=True, text=True,
                         timeout=60, check=True)
    return json.loads(out.stdout)


def test_the_gateway_writes_no_unlisted_file(tmp_path):
    home = tmp_path.resolve() / "home"
    home.mkdir()
    env = {
        "PATH": os.environ.get("PATH", ""), "HOME": str(home), "USERPROFILE": str(home),
        "PYTHONPATH": str(GATEWAY / "app"), "PYTHONUSERBASE": site.getuserbase(),
        "ROUTER_LEARNING": "record", "PYTHONDONTWRITEBYTECODE": "1", "ANTHROPIC_UPSTREAM_URL": "http://127.0.0.1:9",
        "CHEAPER_CATALOG_DISABLE_REFRESH": "true", "CHEAPER_PROVIDER_PRICES_DISABLE_REFRESH": "true",
    }
    run = subprocess.run([sys.executable, "-c", SERVE], env=env, cwd=str(tmp_path), capture_output=True,
                         text=True, timeout=300)
    assert run.returncode == 0, run.stderr[-3000:]
    cheaper = home / ".cheaper"
    for name in ("metrics.db", "dash.token", "features.json"):
        assert (cheaper / name).is_file(), name
    assert _unlisted(home) == []

    planted = cheaper / "planted.bin"
    planted.write_text("x")
    assert _unlisted(home) == [str(planted)]
