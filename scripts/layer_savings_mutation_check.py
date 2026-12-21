#!/usr/bin/env python3
"""Mutation check for the per-layer savings change (tagline clause, dashboard panel, gateway lookup).

A green test only means something if it can go red. This breaks the code one rule at a time, in a
private copy of `cli/`, and requires the NAMED test to fail each time. A mutant the tests do not catch
is reported and makes the run exit 1.

  python3 scripts/layer_savings_mutation_check.py [<repo root> [<mutant id prefix> ...]]

With ids (for example `T11 G4`) only those mutants run, after the same control.

Environment: PYTHON (an interpreter with pytest, httpx and fastapi; default
/Library/Frameworks/Python.framework/Versions/3.11/bin/python3), NODE (default `node`).

Per mutant it asserts, in the same step as the edit: the anchor text occurs exactly once, and after
the write the new text is in the file and the old text is not. The control (no mutation) must pass
first, or every "caught" would only mean "the suite was already red".
"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.abspath(
    os.path.join(os.path.dirname(__file__), ".."))
PYTHON = os.environ.get("PYTHON", "/Library/Frameworks/Python.framework/Versions/3.11/bin/python3")
NODE = os.environ.get("NODE", "node")

TAG = "cli/src/peek/tagline.js"
MET = "cli/assets/gateway/app/metrics.py"
APP = "cli/assets/gateway/app/app.py"
DASH = "cli/assets/gateway/app/dashboard.html"

T_TAG = ["cli/test/tagline_layers.test.js"]
T_PANEL = ["cli/test/layer_savings_panel.test.js"]
T_GW = ["cli/assets/gateway/tests/test_layer_lookup.py"]

# (id, file, old, new, kind, test files, substring of the test that must fail)
MUTANTS = [
    ("T1 posts without the capability check", TAG, "probe.layerLookup !== true || ", "", "node", T_TAG,
     "an OLDER gateway"),
    ("T2 prices a layer that also spent tokens", TAG, "known && spent === 0 && nn(", "known && nn(", "node", T_TAG,
     "dollars are withheld when tokens were also SPENT"),
    ("T3 adds spent tokens instead of netting them", TAG, "net: avoided - spent,", "net: avoided + spent,", "node", T_TAG,
     "dollars are withheld when tokens were also SPENT"),
    ("T4 an unknown basis reads as measured", TAG, "estimate: known ? known.estimate : true,",
     "estimate: known ? known.estimate : false,", "node", T_TAG, "a basis this build does not know"),
    ("T5 oldest ids first", TAG, "rows.sort((a, b) => b[0] - a[0]);", "rows.sort((a, b) => a[0] - b[0]);", "node", T_TAG,
     "chatRequestIds: newest first"),
    ("T6 inherited keys read as a known basis", TAG, "Object.prototype.hasOwnProperty.call(LAYER_BASES, bases[0])",
     "(bases[0] in LAYER_BASES)", "node", T_TAG, "a basis this build does not know"),
    ("T7 prints any layer name", TAG, "if (!/^[a-z0-9_]{1,40}$/.test(name)) continue;", "", "node", T_TAG,
     "layer name that is not a plain identifier"),
    ("T8 a cut id list is not reported", TAG, "ls.truncated = ls.truncated || all.length > sent.length;",
     "ls.truncated = ls.truncated;", "node", T_TAG, "more than 5000 ids"),
    ("T9 layer tokens leak into the lifetime ledger", TAG,
     "(result && result.tokensCredited) || 0, !!(result && result.exact), span);",
     "((result && result.tokensCredited) || 0) + ((layerSavings && layerSavings.layers[0].avoided) || 0), "
     "!!(result && result.exact), span);", "node", T_TAG, "routing figure is untouched"),
    ("T10 layers are summed in the sentence", TAG, "`${joinAnd(shown)}.${cover}`",
     "`${joinAnd(shown)} (${fmtTokens(ls.layers.reduce((s, l) => s + l.net, 0))} in all).${cover}`", "node", T_TAG,
     "layers are never summed"),
    # Both defences against the 1 MB hang are removed together: the promise settling before the destroy,
    # and the response's own 'error' handler. Either alone is enough, so removing one is an equivalent mutant.
    ("T11 an oversized answer hangs the run", TAG,
     "res.on('data', (d) => { data += d; if (data.length > 1e6) { finish(null); req.destroy(); } });\n"
     "        res.on('end', () => { try { finish(JSON.parse(data)); } catch { finish(null); } });\n"
     "        res.on('error', () => finish(null));",
     "res.on('data', (d) => { data += d; if (data.length > 1e6) req.destroy(); });\n"
     "        res.on('end', () => { try { finish(JSON.parse(data)); } catch { finish(null); } });",
     "node", T_TAG, "over 1 MB"),
    ("T12 the POST ignores the probed port", TAG, "fetchLayerSavings(sent, probe.port)", "fetchLayerSavings(sent)",
     "node", T_TAG, "layerSavingsFor: more than 5000"),
    ("G1 only the first SQL chunk is read", MET, "for i in range(0, len(read), chunk):",
     "for i in range(0, min(len(read), chunk), chunk):", "pytest", T_GW, "chunk_boundary"),
    ("G2 a repeated id is counted again", MET, "if isinstance(rid, str) and rid and rid not in seen:",
     "if isinstance(rid, str) and rid:", "pytest", T_GW, "repeated_id"),
    ("G3 a cut list is not reported", MET, '"truncated": asked > len(read)}', '"truncated": False}', "pytest", T_GW,
     "cut_list"),
    ("G4 bases are dropped", MET, 'cur["bases"] = sorted(set(cur["bases"]) | set((bases or "").split(",")))',
     'cur["bases"] = []', "pytest", T_GW, "bases_name"),
    ("G5 the capability is not advertised", MET, '"capabilities": {"layer_lookup": True},',
     '"capabilities": {"layer_lookup": False},', "pytest", T_GW, "advertises_the_lookup"),
    ("G6 unknown dollars become zero", MET, 'if dollars is not None:\n                cur["dollars_avoided"] = (cur["dollars_avoided"] or 0.0) + dollars',
     'cur["dollars_avoided"] = (cur["dollars_avoided"] or 0.0) + (dollars or 0.0)', "pytest", T_GW,
     "unknown_dollars"),
    ("G7 the route accepts any body", APP, "if not isinstance(ids, list):", "if False:", "pytest", T_GW,
     "not_a_list_of_ids"),
    ("G8 the route is not token-gated", APP, '@app.post("/api/v1/layers/lookup", dependencies=[Depends(require_token)])',
     '@app.post("/api/v1/layers/lookup")', "pytest", T_GW, "token_gated"),
    ("G9 reads every row except the named ones", MET, '" WHERE request_id IN (%s)"', '" WHERE request_id NOT IN (%s)"',
     "pytest", T_GW, "only_the_named_requests"),
    ("G10 the id list is never cut", MET, "read = ids[:max(0, int(max_ids))]", "read = ids", "pytest", T_GW, "cut_list"),
    ("G11 an unlabelled event is dropped from bases", MET, 'set((bases or "").split(","))',
     '{b for b in (bases or "").split(",") if b}', "pytest", T_GW, "unlabelled_event"),
    ("D1 prices a layer that also spent tokens", DASH,
     "else if (spent > 0) why = 'This layer also spent tokens, so valuing only the avoided ones would overstate it.';",
     "", "node", T_PANEL, "dollars only when trustworthy"),
    ("D2 inherited keys read as a known basis", DASH, "Object.prototype.hasOwnProperty.call(LS_BASES, bases[0])",
     "(bases[0] in LS_BASES)", "node", T_PANEL, "dollars only when trustworthy"),
    ("D3 the click handler is bound on every render", DASH, "if (!lsBound){", "if (true){", "node", T_PANEL,
     "binds its click once"),
    ("D4 a failed refresh is not marked stale", DASH, "if (!r || !r.ok){ lsStale = !!lsLast; return null; }",
     "if (!r || !r.ok){ lsStale = false; return null; }", "node", T_PANEL, "says they are stale"),
    ("D5 a total row is added", DASH, "norm.rows.map(lsRowHtml).join('') + '</tbody></table></div>'",
     "norm.rows.map(lsRowHtml).join('') + '<tr><td>Total</td></tr></tbody></table></div>'", "node", T_PANEL,
     "no total row"),
    ("D7 an unchanged refresh rebuilds the markup", DASH,
     "if (html !== lsPrevHtml){ el.innerHTML = html; lsPrevHtml = html; }", "el.innerHTML = html; lsPrevHtml = html;",
     "node", T_PANEL, "a refresh that changed nothing"),
    ("D8 the first layer fetch does not wait for analytics", DASH,
     "Promise.resolve(anFirstFetch).then(fetchLayerSavingsPanel, fetchLayerSavingsPanel);", "fetchLayerSavingsPanel();",
     "node", T_PANEL, "AFTER the analytics block"),
    ("D6 a net loss is not marked", DASH, "'<td class=\"num' + (neg ? ' money-neg' : '') + '\"", "'<td class=\"num\"",
     "node", T_PANEL, "a net loss is red"),
]


def run(kind, files, workdir):
    env = dict(os.environ, CHEAPER_FEATURES_FILE="/nonexistent/cheaper-features.json")
    if kind == "node":
        # A per-test timeout, so a mutant that makes a promise never settle is reported as a failure
        # of the named test and not as a hung run.
        cmd = [NODE, "--test", "--test-timeout=45000"] + files
    else:
        cmd = [PYTHON, "-m", "pytest"] + files + ["-q", "-p", "no:cacheprovider"]
    try:
        p = subprocess.run(cmd, cwd=workdir, env=env, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired as e:
        return 124, "TIMED OUT: " + str(e)
    return p.returncode, p.stdout + p.stderr


def failed_names(kind, out):
    if kind == "node":
        return [l for l in out.splitlines() if l.startswith("not ok") or l.lstrip().startswith("not ok")]
    return [l for l in out.splitlines() if l.startswith("FAILED") or l.startswith("ERROR")]


def main():
    work = tempfile.mkdtemp(prefix="layer-savings-mutants-")
    try:
        shutil.copytree(os.path.join(ROOT, "cli"), os.path.join(work, "cli"), symlinks=True,
                        ignore=shutil.ignore_patterns("node_modules", "__pycache__", ".pytest_cache"))
        pristine = {}
        for f in {m[1] for m in MUTANTS}:
            with open(os.path.join(work, f), encoding="utf-8") as fh:
                pristine[f] = fh.read()
        # CONTROL: the unmutated copy must be green for both runners, or nothing below means anything.
        for kind, files in (("node", T_TAG + T_PANEL), ("pytest", T_GW)):
            rc, out = run(kind, files, work)
            print("control %-6s rc=%d" % (kind, rc))
            if rc != 0:
                print(out[-3000:])
                return 2
        survivors = []
        only = tuple(sys.argv[2:])
        for ident, f, old, new, kind, files, needle in MUTANTS:
            if only and not ident.startswith(only):
                continue
            src = pristine[f]
            n = src.count(old)
            if n != 1:
                print("%-52s ANCHOR COUNT %d (must be 1): the mutant was not applied" % (ident, n))
                survivors.append(ident + " (anchor)")
                continue
            path = os.path.join(work, f)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(src.replace(old, new))
            with open(path, encoding="utf-8") as fh:
                after = fh.read()
            landed = (old not in after) and (new in after if new else True)
            try:
                if not landed:
                    print("%-52s EDIT DID NOT LAND" % ident)
                    survivors.append(ident + " (edit)")
                    continue
                rc, out = run(kind, files, work)
                names = failed_names(kind, out)
                hit = any(needle.replace(" ", "_").lower() in l.replace(" ", "_").lower()
                          or needle.lower() in l.lower() for l in names)
                if rc != 0 and hit:
                    print("%-52s caught by: %s" % (ident, needle))
                else:
                    print("%-52s SURVIVED (rc=%d, expected a failure naming %r; failures: %s)" % (
                        ident, rc, needle, [l[:90] for l in names][:4]))
                    survivors.append(ident)
            finally:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(src)
        print("\n%d mutants, %d survived" % (len(MUTANTS), len(survivors)))
        for s in survivors:
            print("  SURVIVOR:", s)
        return 1 if survivors else 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
