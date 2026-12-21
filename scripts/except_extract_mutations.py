"""Mutation check for except_extract: break one line at a time, in a COPY, and require the named test to go red."""
import os, re, shutil, subprocess, sys, time

W = sys.argv[1]
T = sys.argv[2]
LIB = "cli/assets/gateway/app/except_extract.py"
SCR = "scripts/except_extract_repeats.py"
TESTS = ["cli/assets/gateway/tests/test_except_extract.py", "cli/assets/gateway/tests/test_except_extract_repeats.py"]

# (id, file, old, new, test that must go red)
M = [
 ("M01 min copies 3->2", LIB, "MIN_COPIES = 3 ", "MIN_COPIES = 2 ", "test_two_copies_are_never_touched_and_neither_is_a_short_body"),
 ("M02 binding name not normalized in body", LIB, "                n.id = _PLACEHOLDER", "                n.id = n.id", "test_the_exception_name_does_not_change_a_handlers_identity"),
 ("M03 applier swallows a byte after the span", LIB, "            pos = b\n", "            pos = b + 1\n", "test_three_identical_handlers_leave_the_first_and_shorten_the_rest"),
 ("M04 offsets not bytes", LIB, "        src = text.encode(\"utf-8\")\n        if re.search", "        src = text.encode(\"latin-1\", \"ignore\")\n        if re.search", "test_offsets_are_bytes_so_multibyte_text_before_a_handler_is_safe"),
 ("M05 scan_request returns a copy", LIB, "    return body, s\n", "    return dict(body), s\n", "test_shadow_and_on_both_return_the_callers_own_untouched_body"),
 ("M06 default mode shadow", LIB, "lk.ENV_PREFIX + LAYER.upper(), \"off\"", "lk.ENV_PREFIX + LAYER.upper(), \"shadow\"", "test_the_layer_is_off_by_default_and_a_typo_is_off"),
 ("M07 header ignores own name", LIB, "{\"all\", \"1\", \"true\", \"yes\", LAYER}", "{\"all\", \"1\", \"true\", \"yes\"}", "test_the_three_kill_switches"),
 ("M08 global kill ignored", LIB, "ENV_DISABLE_ALL, \"\")).strip().lower() in _TRUTHY", "ENV_DISABLE_ALL, \"\")).strip().lower() in ()", "test_the_three_kill_switches"),
 ("M09 quote_back always 0", LIB, "quoted = sum(1 for c in cut if c[4][:120] in joined) if joined else 0", "quoted = 0", "test_a_later_tool_use_that_quotes_a_replaced_body_is_counted"),
 ("M10 event leaks text", LIB, "\"on_is_shadow\": m == \"on\"}))", "\"on_is_shadow\": m == \"on\", \"x\": str(body)[:200]}))", "test_the_event_and_counters_carry_numbers_and_never_a_line_of_the_text"),
 ("M11 numbered views not stripped", LIB, "    return (\"\\n\".join(body), first) if first is not None else (text, None)", "    return text, None", "test_numbered_file_views_are_stripped_and_unnumbered_text_is_left_alone"),
 ("M12 assistant text scanned", LIB, "m.get(\"role\") != \"user\":", "m.get(\"role\") == \"zzz\":", "test_assistant_text_is_never_scanned_and_a_system_block_is"),
 ("M13 scan not bounded", LIB, "for b in bl[:MAX_BLOCKS]:", "for b in bl:", "test_the_scan_is_bounded_and_never_raises_on_junk"),
 ("M14 pointer longer than body still applied", LIB, "                if h.body_chars > len(ptr):", "                if True:", "test_two_copies_are_never_touched_and_neither_is_a_short_body"),
 ("M15 no syntax guard", LIB, "        ast.parse(res)\n", "        pass\n", "test_an_edit_that_would_break_the_syntax_is_refused"),
 ("M16 no-edit path parses", LIB, "        if not p.edits:\n            return text\n", "", "test_a_unique_handler_is_sent_in_full"),
 ("S01 patch instrument needs 4", SCR, "any(c >= 3 for c in hc.values())", "any(c >= 4 for c in hc.values())", "test_the_positive_is_found_by_both_instruments_and_the_negative_is_not"),
 ("S02 threshold off by 1000", SCR, "p80 = ex.plan(text, min_body_chars=MINB)", "p80 = ex.plan(text, min_body_chars=MINB + 1000)", "test_the_positive_is_found_by_both_instruments_and_the_negative_is_not"),
 ("S03 selfcheck removed", SCR, "def _measure():\n    selfcheck()", "def _measure():\n    pass", "test_the_self_check_fails_loudly_when_an_instrument_goes_blind"),
]


def fresh():
    if os.path.exists(T):
        shutil.rmtree(T)
    shutil.copytree(W + "/cli/assets/gateway", T + "/cli/assets/gateway", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(W + "/scripts", T + "/scripts", ignore=shutil.ignore_patterns("__pycache__"))


def run():
    p = subprocess.run([sys.executable, "-m", "pytest", *TESTS, "-q", "-p", "no:cacheprovider", "-rf"],
                       cwd=T, capture_output=True, text=True, timeout=600,
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    failed = set(re.findall(r"^FAILED \S+::(\w+)", p.stdout, re.M))
    last = [l for l in p.stdout.strip().splitlines() if " passed" in l or " failed" in l][-1:]
    return failed, (last[0] if last else p.stdout[-200:] + p.stderr[-200:])


fresh()
base_failed, base_line = run()
print("BASELINE:", base_line, "| failed:", sorted(base_failed))
if base_failed:
    sys.exit(2)
bad = 0
for mid, f, old, new, must in M:
    s = open(f"{T}/{f}").read()
    if s.count(old) != 1:
        print(f"{mid}: ANCHOR COUNT {s.count(old)} (not 1): mutation not applied"); bad += 1; continue
    open(f"{T}/{f}", "w").write(s.replace(old, new))
    assert open(f"{T}/{f}").read() != s, "mutation did not change the file"
    failed, line = run()
    ok = must in failed
    bad += not ok
    print(f"{mid}: {'RED as required' if ok else 'NOT RED'} -> {must} | {line} | others: {sorted(failed - {must})[:4]}")
    open(f"{T}/{f}", "w").write(s)
failed, line = run()
print("RESTORED:", line, "| failed:", sorted(failed))
print("MUTATIONS:", len(M), "unkilled or unapplied:", bad)
sys.exit(1 if bad or failed else 0)
