#!/usr/bin/env python3
"""Mutation check for the tool diet: break each safety rule on purpose, in a COPY, and require the
test that guards it to go red.

  python3 scripts/tool_diet_mutations.py [--only P11,N3] [--json]

Why: a green test proves nothing unless it can fail (docs/tool-diet/2026-12-21-tool-diet-design.md,
sec 8). Each mutant below names the rule it breaks and the test fragment that must fail. A mutant
that survives (every test still green) or whose anchor no longer matches is a failure of THIS check.

Python mutants run `pytest tests/test_tool_diet.py` in a copy of cli/assets/gateway; Node mutants run
`node --test test/tool_diet.test.js` in a copy of the pieces of cli/ it needs. The repository is never
written. Needs pytest (the gateway's own Python) and node. Costs about a minute: run it ONCE, under
heavy-run, not per mutant.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
GW = os.path.join(REPO, "cli", "assets", "gateway")
CLI = os.path.join(REPO, "cli")
TD = "app/tool_diet.py"
LC = "app/layer_catalog.py"
ML = "app/more_layers.py"

# (id, rule it breaks, file, old text, new text, test-name fragment that must fail)
PY = [
    ("P1", "a tool the client defers is never a candidate", TD,
     'if t.get("defer_loading") or "cache_control" in t:', 'if "cache_control" in t:', "defers"),
    ("P2", "the cache-breakpoint tool is never a candidate", TD,
     'if t.get("defer_loading") or "cache_control" in t:', 'if t.get("defer_loading"):', "cache_breakpoint"),
    ("P3", "a provider-typed tool is never a candidate", TD,
     '    if t.get("type") not in (None, "custom"):\n        return False\n', "", "cache_breakpoint"),
    ("P4", "a forced tool_choice keeps its family", TD,
     "    if forced:\n        names.add(forced)\n", "    if False:\n        names.add(forced)\n", "forced_tool_choice"),
    ("P5", "the always header keeps a family by registry id", TD,
     "keep |= {a for a in always if a in ids}", "keep |= set()", "always_header"),
    ("P6", "a tool_use in history keeps its family", TD,
     'if ty == "tool_use" and', 'if ty == "tool_use_x" and', "tool_use_in_history"),
    ("P7", "a tool_reference keeps its family", TD,
     'elif ty == "tool_reference" and', 'elif ty == "tool_reference_x" and', "tool_reference"),
    ("P8", "a system-reminder mention keeps nothing", TD,
     't = _SYSTEM_REMINDER.sub(" ", lk.content_text(m.get("content")))', 't = lk.content_text(m.get("content"))',
     "system_reminder"),
    ("P9", "assistant text is not read for mentions", TD,
     'if isinstance(m, dict) and m.get("role") == "user":\n            t = _SYSTEM',
     'if isinstance(m, dict) and m.get("role") in ("user", "assistant"):\n            t = _SYSTEM', "system_reminder"),
    ("P10", "a family is matched by prefix, not substring", TD,
     "if name.startswith(p):", "if p in name:", "prefix_match"),
    ("P11", "on stands down when thinking is requested", TD,
     'if lk.has_thinking(body):\n        blocked.append("thinking_requested")',
     'if False:\n        blocked.append("thinking_requested")', "thinking_is_requested"),
    ("P12", "on stands down when thinking is in history", TD,
     "if has_thinking_history(msgs):", "if False:", "thinking_block_is_in_history"),
    ("P13", "on never empties the tool list", TD,
     "if len(drop_tools) >= len(tools):", "if False:", "no_tools_at_all"),
    ("P14", "small drops are left alone", TD, "if drop_tok < min_drop:", "if False:", "size_gate"),
    ("P15", "a widening request is detected", TD,
     "widened = bool(dropped_prev - dropped)", "widened = False", "widened_is_true"),
    ("P16", "the caller's body is never mutated", TD,
     'out = dict(body)\n    out["tools"] = [t for t in body["tools"] if _name(t) not in gone]\n    return out',
     'body["tools"] = [t for t in body["tools"] if _name(t) not in gone]\n    return body', "never_mutates"),
    ("P17", "shadow never changes the request", TD,
     'if mode == "on" and d.reason == "ok" and not d.blocked:', 'if d.reason == "ok" and not d.blocked:',
     "shadow_and_off"),
    ("P18", "a widening request is charged the cache rewrite", TD,
     "loss = (w - 0.1) * (cr + c5 + c1) if widened else 0.0", "loss = 0.0", "widening_request_claims"),
    ("P19", "a fault in the decision never reaches the request", TD,
     "except Exception as exc:                       # a layer fault never reaches the request",
     "except ZeroDivisionError as exc:", "fault_in_the_decision"),
    ("P20", "unknown cache split is unknown, not a guess", TD,
     "    if cr is None or inn is None:\n        return None\n", "    if False:\n        return None\n",
     "unreported_cache_split"),
    ("P21", "the layer runs through the catalog adoption path", LC,
     '"incremental_inject", "tool_diet")', '"incremental_inject")', "registered_as_an_adopted"),
    ("P23", "a ledger writer that raises never reaches the request", TD,
     '        except Exception:\n            sums["record_errors"] = 1', '        except ZeroDivisionError:\n            sums["record_errors"] = 1',
     "ledger_writer_that_raises"),
    ("P33", "the default is watch-only", LC,
     "     'default': 'shadow',\n", "     'default': 'on',\n", "every_profile_send_every_tool"),
    ("P26", "an unread history is reported as truncated", TD,
     "        budget[1] = True\n        return", "        budget[1] = False\n        return", "could_not_read"),
    ("P27", "an unread history counts as holding thinking", TD,
     "                if budget <= 0:\n                    return True", "                if budget <= 0:\n                    return False",
     "could_not_read"),
    ("P28", "text past the scan bound is reported as truncated", TD,
     "    return joined[:MAX_TEXT_CHARS], cut or len(joined) > MAX_TEXT_CHARS",
     "    return joined[:MAX_TEXT_CHARS], False", "scan_bound"),
    ("P29", "a history nested past the depth bound is reported", TD,
     "if budget[0] <= 0 or depth > 6:", "if budget[0] <= 0 or depth > 60:", "deeply_nested"),
    ("P24", "a later stage failing keeps the diet's edit", ML,
     "cur, ctx_h, ctx_d = after_resize, None, None", "cur, ctx_h, ctx_d = body, None, None", "cache_stage"),
    ("P25", "a shadow request writes no ledger row", TD,
     "est = net_estimate(d.drop_tokens_est, d.widened, usage) if ctx.applied else None",
     "est = net_estimate(d.drop_tokens_est, d.widened, usage)", "shadow_writes_none"),
    ("P30", "on books its own net-estimate row", TD,
     "if est is not None and callable(record_event):", "if False:", "hand_computed_net"),
    ("P31", "a net loss is a spent row, never a negative avoided one", TD,
     "tokens_avoided=max(net, 0), tokens_spent=max(-net, 0)", "tokens_avoided=net, tokens_spent=0",
     "widening_request_through_the_seam"),
    ("P32", "a request with no helper tool is served as if the layer were off", ML,
     "if callable(_applies) and not _applies(body):", "if False:", "costs_one_look"),
]

TJ = "src/tool_diet.js"
IN = "src/install.js"
UN = "src/uninstall.js"

# (id, rule it breaks, file, old, new, test-name fragment that must fail)
JS = [
    ("N1", "a key that is not on is never written", TJ,
     "if (ep[cc.key] === true) changes.push", "if (ep[cc.key] !== false) changes.push", "left_alone"),
    ("N2", "the original is backed up before the first write", TJ,
     "const backupFile = backup(p, p.settings, settings.text);", "const backupFile = null;", "copied_to_a_backup"),
    ("N3", "restore never overwrites a value changed since", TJ,
     "if (ep[a.key] === false) {", "if (true) {", "never_overwrites"),
    ("N4", "opt-out stops apply", TJ, "if (st.optOut) return", "if (false) return", "opt_out_restores"),
    ("N5", "CHEAPER_TOOL_DIET=off stops apply", TJ,
     "if (envOff(o.env)) return { ok: true, skipped: 'CHEAPER_TOOL_DIET', changes: [] };", "", "is_honoured"),
    ("N6", "app-managed servers are never written", TJ,
     "if (!cc || cc.kind !== 'enabledPlugins' || !cc.key) continue;", "if (!cc || !cc.key) continue;",
     "desktop_app_managed"),
    ("N7", "the file's indent is kept", TJ,
     "  if (!m) return 2;\n  return m[1][0] === '\\t' ? '\\t' : m[1].length;", "  return 2;", "tab_indented"),
    ("N8", "an unparsable settings file is left alone", TJ,
     "if (!settings.ok) return { ok: false,", "if (false) return { ok: false,", "not_valid_json"),
    ("N9", "a file the user made is never deleted", TJ,
     "if (entry.createdFile && !Object.keys(r.data).length)", "if (!Object.keys(r.data).length)", "already_existed_as_an_empty"),
    ("N10", "a server already off is not claimed as a saving", TJ,
     "byCheaper: !!(applied && state === 'off'),", "byCheaper: state === 'off',", "already_off_before_cheaper"),
    ("N11", "the process counter does not guess zero", TJ,
     "return e && e.status === 1 ? 0 : null;", "return 0;", "process_counter"),
    ("N13", "uninstall undoes what apply switched off", UN,
     "const r = require('./tool_diet').undoAll({});", "const r = { results: [], pending: 0 };", "uninstall_restores"),
    ("N14", "tool-diet is in the default install set", IN,
     "const DEFAULT_KEYS = ['skill', 'agents', 'hook', 'gateway', 'cli', 'stop-trippin', 'tool-diet'];",
     "const DEFAULT_KEYS = ['skill', 'agents', 'hook', 'gateway', 'cli', 'stop-trippin'];", "default_install_set"),
    ("N24", "an install with no yes switches nothing off", IN,
     "apply({ keepUserChoice: true, dryRun: !yes });", "apply({ keepUserChoice: true });", "no_terminal"),
    ("N25", "Enter at the question is no", IN,
     "return /^y(es)?$/i.test(", "return /^(y(es)?)?$/i.test(", "only_y_or_yes"),
    ("N23", "an install does not switch off what the user switched back on", TJ,
     "if (o.keepUserChoice && st.applied.some(", "if (false && st.applied.some(", "switched_back_on"),
    ("N16", "a symlinked settings file stays a symlink", TJ,
     "try { target = fs.realpathSync(file); } catch", "try { target = file; } catch", "stays_a_symlink"),
    ("N17", "the tagline segment follows the referral ask", "src/peek/tagline.js",
     "  if (out) out += toolDietSegment();\n", "", "wires_it_after_the_referral"),
    ("N18", "a Stop hook never forks a process counter", "src/peek/tagline.js",
     "Object.assign({ countProcesses: () => null }, opts || {})", "Object.assign({}, opts || {})",
     "wires_it_after_the_referral"),
    ("N15", "apply is not run twice for a value already off", TJ,
     "st.applied = st.applied.filter((a) => !(a.key === ch.key && a.file === p.settings));", "", "one_entry"),
    ("N19", "restore keeps the record of an edit it could not undo", TJ,
     "results.push({ key: a.key, action: 'unreadable', file }); keep.push(a); }",
     "results.push({ key: a.key, action: 'unreadable', file }); }", "keeps_the_record"),
    ("N20", "a scoped uninstall --purge undoes the diet before deleting its record", UN,
     "if (td.recordCount({})) {", "if (false) {", "undoes_the_tool_diet_before"),
    ("N21", "restore with nothing on record writes no file", TJ,
     "if (!st.applied.length && !st.corrupt) return { ok: true, results: [], pending: 0 };", "",
     "writes_nothing_at_all"),
    ("N22", "undoAll reverts every per-project on", TJ,
     "  for (const entry of loadState(p).projectOn.slice()) {", "  for (const entry of []) {", "undoall_reverts"),
]


def run(cmd, cwd, env=None, timeout=300):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=env, timeout=timeout)


def copy_tree(src, dst, ignore=("__pycache__", "node_modules", ".pytest_cache")):
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*ignore))


def mutate(root, rel, old, new):
    if old is None:                       # the unmutated control
        return None
    p = os.path.join(root, rel)
    s = open(p, encoding="utf-8").read()
    n = s.count(old)
    if n != 1:
        return f"anchor matched {n} times"
    open(p, "w", encoding="utf-8").write(s.replace(old, new))
    return None


def failing_names(out):
    names = []
    for line in out.splitlines():
        # pytest's "FAILED", node's spec reporter "✖", and node's TAP reporter "not ok N - name" (the default
        # when stdout is not a terminal, as under heavy-run; without it every Node mutant read as "WRONG TEST").
        s = line.strip()
        if line.startswith("FAILED ") or s.startswith("\u2716 ") or (s.startswith("not ok ") and " - " in s):
            names.append(s)
    return names


def check(mid, rule, kind, rel, old, new, frag, tmp):
    root = os.path.join(tmp, mid)
    if kind == "py":
        # Keep the repository layout: the registry test runs cli/src/tool_diet.js through node, and the
        # feature test checks the doc path, so the copy carries both beside the gateway.
        copy_tree(os.path.join(CLI, "src"), os.path.join(root, "cli", "src"))
        copy_tree(os.path.join(REPO, "docs", "tool-diet"), os.path.join(root, "docs", "tool-diet"))
        root = os.path.join(root, "cli", "assets", "gateway")
        copy_tree(GW, root)
        err = mutate(root, rel, old, new)
        if err:
            return mid, rule, "BROKEN CHECK", err
        env = dict(os.environ, CHEAPER_FEATURES_FILE="/nonexistent/f.json", PYTHONDONTWRITEBYTECODE="1")
        r = run([sys.executable, "-m", "pytest", "tests/test_tool_diet.py", "-q", "-p", "no:cacheprovider"], root, env)
        out = r.stdout + r.stderr
        fails = failing_names(out)
    else:
        os.makedirs(root)
        copy_tree(os.path.join(CLI, "src"), os.path.join(root, "src"))
        copy_tree(os.path.join(CLI, "bin"), os.path.join(root, "bin"))
        os.makedirs(os.path.join(root, "test"))
        shutil.copy(os.path.join(CLI, "test", "tool_diet.test.js"), os.path.join(root, "test"))
        shutil.copy(os.path.join(CLI, "package.json"), root)
        os.makedirs(os.path.join(root, "assets", "gateway", "app"))
        shutil.copy(os.path.join(GW, "app", "tool_diet_registry.json"), os.path.join(root, "assets", "gateway", "app"))
        err = mutate(root, rel, old, new)
        if err:
            return mid, rule, "BROKEN CHECK", err
        r = run(["node", "--test", "test/tool_diet.test.js"], root)
        out = r.stdout + r.stderr
        fails = failing_names(out)
    if old is None:
        return (mid, rule, "control green", "") if r.returncode == 0 else (mid, rule, "CONTROL RED", out[-400:])
    if r.returncode == 0:
        return mid, rule, "SURVIVED", "every test stayed green"
    hit = [f for f in fails if frag.lower() in f.lower().replace(" ", "_").replace("-", "_")]
    if not hit:
        return mid, rule, "WRONG TEST", f"red, but not the guarding test ({frag}): {fails[:2]}"
    return mid, rule, "killed", hit[0][:110]


def main(argv):
    only = None
    if "--only" in argv:
        only = set(argv[argv.index("--only") + 1].split(","))
    rows = []
    with tempfile.TemporaryDirectory(prefix="tool-diet-mut-") as tmp:
        # The controls come first: a mutant is only "killed" if the same tests pass on the same copy
        # without it. A red control means the check itself is broken, whatever the mutants say.
        if only is None or "C-py" in only:
            rows.append(check("C-py", "the unmutated Python copy passes", "py", TD, None, None, "", tmp))
        if only is None or "C-js" in only:
            rows.append(check("C-js", "the unmutated Node copy passes", "js", TJ, None, None, "", tmp))
        for mid, rule, rel, old, new, frag in PY:
            if only is None or mid in only:
                rows.append(check(mid, rule, "py", rel, old, new, frag, tmp))
        for mid, rule, rel, old, new, frag in JS:
            if only is None or mid in only:
                rows.append(check(mid, rule, "js", rel, old, new, frag, tmp))
    bad = [r for r in rows if r[2] not in ("killed", "control green")]
    if "--json" in argv:
        print(json.dumps([dict(id=a, rule=b, result=c, detail=d) for a, b, c, d in rows], indent=1))
    else:
        for a, b, c, d in rows:
            print(f"{a:4} {c:12} {b}\n       {d}")
        mutants = [r for r in rows if not r[0].startswith("C-")]
        print(f"\n{sum(1 for r in mutants if r[2] == 'killed')} of {len(mutants)} mutants killed by the named test; "
              f"{sum(1 for r in rows if r[2] == 'control green')} of {len(rows) - len(mutants)} controls green")
    return 1 if bad or not rows else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
