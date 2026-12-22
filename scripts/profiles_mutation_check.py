#!/usr/bin/env python3
"""Mutation check for the savings profiles: break the exact line a test reads and require the NAMED test to go red.

WHY. A new test or guard that has never failed has never been shown to work (a green result is evidence about the object it
inspected). For each mutation below this script changes ONE line of the source, runs the one test file that is supposed to
notice, and requires that file to FAIL and the named test to be among the failures. It first runs every test file unmutated and
requires it green, so a red result can only come from the mutation. It never touches the working tree: it copies the files it
needs into a scratch directory and mutates the copy, so a queued test run in the real tree cannot read a half-mutated file.

USAGE (one heavy-run job; it starts pytest and node itself):

  HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run /Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py \\
    --local --reason profiles-mutation-check -- python3 scripts/profiles_mutation_check.py

Exit 0 when every unmutated run is green and every mutation is caught by its named test; 1 otherwise. A mutation whose old text
does not occur exactly once is an error (the source moved: update the mutation), never a pass.
"""
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
GW = "cli/assets/gateway"
COPY = ["cli/assets/gateway", "cli/test/profile_dashboard.test.js", "scripts/gen_layer_class.py"]
T_PURE = f"{GW}/tests/test_profiles.py"
T_STORE = f"{GW}/tests/test_profiles_store.py"
T_API = f"{GW}/tests/test_profiles_api.py"
T_CONTRAST = f"{GW}/tests/test_dashboard_contrast.py"
T_NODE = "cli/test/profile_dashboard.test.js"
PROFILES, FEATURES, APP, GEN = f"{GW}/app/profiles.py", f"{GW}/app/features.py", f"{GW}/app/app.py", "scripts/gen_layer_class.py"
DASH = f"{GW}/app/dashboard.html"

# (id, file, old text that must occur exactly once, replacement, test file that must go red, a test name that must fail)
MUTATIONS = [
    ("states_gate_removed", PROFILES, 'if "on" not in states:', "if False:", T_PURE, "k14_states_no_on"),
    ("states_gate_removed_synthetic", PROFILES, 'if "on" not in states:', "if False:", T_PURE,
     "test_t4_a_state_outside_either_list_is_never_a_member"),
    ("lossy_floor_lowered", PROFILES, 'E_LOSSY = "measured_real_traffic"', 'E_LOSSY = "estimate_only"', T_PURE,
     "test_t8_the_shipped_floors_are_real_traffic"),
    ("reviewer_veto_removed", PROFILES, 'elif row["recommended"][p] != "on":', "elif False:", T_PURE, "k10_ceiling_veto"),
    ("adds_call_gate_removed", PROFILES, 'elif row["latency"] == "adds_call":', "elif False:", T_PURE,
     "test_t1_a_layer_that_adds_a_call_without_a_serial_step_is_still_refused"),
    ("top_evidence_misspelt", PROFILES, '"measured_real_traffic": 3}', '"measured_real": 3}', T_PURE,
     "test_t9_the_schemas_top_evidence_value_is_accepted_and_the_misspelling_is_not"),
    ("consistency_rule_removed", PROFILES, 'inc.append("inconsistent:observe_only_vs_saving_kind")', "pass", T_PURE,
     "test_t6_each_inconsistency_rule_has_a_row_that_trips_it"),
    ("auto_apply_on", PROFILES, "AUTO_APPLY_DEFAULT_BALANCED = False", "AUTO_APPLY_DEFAULT_BALANCED = True", T_PURE,
     "test_t8_the_shipped_floors_are_real_traffic_with_no_exception_and_nothing_is_applied_by_default"),
    ("identical_sentence_always_none", PROFILES, 'COPY["identical_same"] if any(table.members[p] for p in PROFILE_IDS)', 'COPY["identical_same"] if False',
     T_PURE, "test_the_identical_sentence_is_the_servers_and_says_only_what_is_true"),
    ("profile_above_environment", FEATURES, "ChainMap(explicit, base, profile_overlay)", "ChainMap(explicit, profile_overlay, base)", T_STORE,
     "test_s2_the_environment_beats_the_profile_even_when_empty_or_garbage"),
    ("write_drops_profile", FEATURES, '        doc["profile"] = profile', "        pass", T_STORE,
     "test_s5_set_state_and_clear_state_keep_the_profile_and_unknown_top_level_keys"),
    ("write_drops_unknown_keys", FEATURES, "doc = dict(extras or {})", "doc = {}", T_STORE,
     "test_s5_set_state_and_clear_state_keep_the_profile_and_unknown_top_level_keys"),
    ("members_not_validated", FEATURES, "and _valid(fid, state))", "and True)", T_STORE,
     "test_s9_restart_only_unwired_and_unknown_ids_never_become_members_even_if_the_table_lists_them"),
    ("identity_path_removed", FEATURES, "if not overrides and not profile_overlay:", "if False:", T_STORE,
     "test_s1_with_no_store_effective_env_is_the_process_environment_itself"),
    ("snapshot_not_intersected", FEATURES, "if now.get(i) == s and _member_ok(i, s)}", "if _member_ok(i, s)}", T_STORE,
     "test_s4_a_table_that_shrinks_drops_the_member_silently_and_reports_it"),
    ("profile_branch_disabled", APP, 'if feature_id == "profile":', 'if feature_id == "profile" and False:', T_API,
     "test_a2_success_answers_the_profile_what_changed_and_what_was_there_before"),
    ("generator_accepts_empty", GEN,
     '    if not rows:\n        raise GenError("no rows")\n    if not [i for i, r in rows.items() if not profiles.problems(r)]:',
     '    if False:\n        raise GenError("no rows")\n    if False:', T_PURE, "test_g2_bad_input_exits_non_zero_and_writes_nothing"),
    ("generator_accepts_all_unusable", GEN, "if not [i for i, r in rows.items() if not profiles.problems(r)]:", "if False:", T_PURE,
     "test_g2_bad_input_exits_non_zero_and_writes_nothing"),
    # the critic pass: the rule's own gates, each with the fixture row or test that must notice
    ("speed_ignores_step_savers", PROFILES, 'if not (row["latency"] == "reduces" or row["can_save_steps"]):',
     'if not (row["latency"] == "reduces"):', T_PURE, "x2_step_saver_adds_ms"),     # k15 is also a `reduces` row: only x2 can tell
    ("boolean_type_unchecked", PROFILES, "if not isinstance(row[k], bool):", "if False:", T_PURE, "x3_string_boolean"),
    ("quality_risk_enum_unchecked", PROFILES, 'if not _in(row["quality_risk"], RISK):', "if False:", T_PURE, "x4_enum_quality_risk"),
    ("latency_enum_unchecked", PROFILES, 'if not _in(row["latency"], LATENCY):', "if False:", T_PURE, "x5_enum_latency"),
    ("recommended_not_required", PROFILES, '"observe_only", "states_allowed", "recommended")', '"observe_only", "states_allowed")', T_PURE,
     "x6_missing_recommended"),
    ("no_off_state_judged", PROFILES, 'if "off" not in states:', "if False:", T_PURE, "x7_no_off_state"),
    ("routing_may_be_a_member", PROFILES, 'if feat.get("seam") or row.get("saving_kind") == ROUTING_KIND:', "if False:", T_PURE,
     "test_t12_a_routing_or_seam_layer_is_never_a_member_even_with_every_gate_passed"),
    ("registry_observer_ignored", PROFILES, 'if row["observe_only"] or feat.get("observer"):', 'if row["observe_only"]:', T_PURE,
     "x10_registry_observer"),
    ("exception_escapes_derive", PROFILES, '        return _left_alone("unclassified:exception:" + type(e).__name__)\n\n\ndef _derive',
     "        raise\n\n\ndef _derive", T_PURE, "x13_registry_states_none"),
    ("member_cap_removed", PROFILES, "keep, drop = ids[:MAX_MEMBERS], sorted(ids[MAX_MEMBERS:])", "keep, drop = ids, []", T_PURE,
     "test_t13_a_profile_never_switches_on_more_than_the_cap_and_names_what_it_held_back"),
    ("cap_ignores_lossless_first", PROFILES, "key=lambda i: (not _row_safe(classes, i), i))", "key=lambda i: i)", T_PURE,
     "test_t13_the_cap_keeps_lossless_layers_before_lossy_ones_so_quality_stays_inside_balanced"),
    ("singular_cap_text_unformatted", PROFILES, "return (one if n == 1 else many).format(n=n, **kw)",
     "return one if n == 1 else many.format(n=n, **kw)", T_PURE,
     "test_t13_one_over_the_cap_is_named_in_the_singular_with_the_limit_filled_in"),
    ("conflicts_never_true", PROFILES,
     'return (not ok) or row["serial_steps_added"] > 0 or row["latency"] == "adds_call" or row["quality_risk"] == "high"',
     "return False", T_PURE, "test_t14_a_medium_risk_layer_on_by_hand_makes_balanced_custom_and_a_low_risk_one_does_not"),
    ("unclassified_not_outside_quality", PROFILES, 'if selected == "quality":', "if False:", T_PURE,
     "test_t14_an_unclassified_layer_on_by_hand_is_outside_quality_and_only_a_note_for_the_others"),
    ("breaker_skips_every_layer", PROFILES, "for i, s in sorted(breaker_off.items()) if i in effective]",
     "for i, s in sorted(breaker_off.items()) if True]", T_PURE,
     "test_t13_a_member_the_latency_breaker_has_switched_off_is_shown_as_skipped_never_as_running"),
    ("note_scope_dropped", PROFILES, 'note = COPY["note"] + " " + COPY["note_scope"] + " " + COPY["note_acts"]',
     'note = COPY["note"]', T_PURE, "test_the_note_carries_the_scope_and_the_acts_sentences_and_fits_the_clients_clip"),
    ("waiting_status_says_nothing", PROFILES, 'text = (COPY["status_exact_waiting_one"] if waiting_total == 1 else COPY["status_exact_waiting"]).format(',
     'text = (COPY["status_exact_empty"] if True else COPY["status_exact_waiting"]).format(', T_PURE,
     "test_a_chosen_profile_that_switches_nothing_says_it_is_waiting_never_that_it_saves"),
    ("seam_flag_dropped", FEATURES, '"seam": f.id in _catalog.SEAM_NAMES,', '"seam": False,', T_PURE,
     "test_t12_a_routing_or_seam_layer_is_never_a_member_even_with_every_gate_passed"),
    ("observer_words_ignored", FEATURES, "return str(f.summary or \"\").lstrip().lower().startswith(_OBSERVER_WORDS)",
     "return False", T_PURE, "test_t12_the_registry_and_the_classifier_disagree_about_exactly_one_observer_today"),
    ("facts_import_unguarded", FEATURES, "except Exception as _e:                   # a hand-edited facts file",
     "except ZeroDivisionError as _e:                   # a hand-edited facts file", T_PURE,
     "test_t11_features_still_imports_when_the_facts_module_is_missing"),
    ("table_build_unguarded", FEATURES, "except Exception as e:                # fail closed: no member, and the payload says why",
     "except ZeroDivisionError as e:                # fail closed: no member, and the payload says why", T_PURE,
     "test_t11_features_still_imports_when_the_facts_are_not_a_mapping"),
    ("view_failure_fails_listing", FEATURES, "except Exception as e:      # the listing must never fail because of the profile",
     "except ZeroDivisionError as e:      # the listing must never fail because of the profile", T_STORE,
     "test_t11_a_view_that_raises_never_fails_the_listing"),
    ("breaker_not_passed_to_view", FEATURES, "breaker_off=_breaker_off(members))", "breaker_off=None)", T_STORE,
     "test_t13_the_listing_shows_a_member_the_breaker_switched_off_as_skipped"),
    ("dashboard_note_clip_700", DASH, "esc(spClip(p.note, 1400))", "esc(spClip(p.note, 700))", T_NODE,
     "profile dashboard: the server note prints in full up to 1400 characters"),
    ("focus_ring_inside_the_face", DASH, ".sp-in:focus-visible + .sp-face{outline:2px solid var(--text);outline-offset:2px;}",
     ".sp-in:focus-visible + .sp-face{outline:2px solid var(--green);outline-offset:-2px;}", T_CONTRAST,
     "test_the_focus_ring_is_outside_the_face_in_the_text_colour_so_it_shows_on_the_selected_option"),
    ("selected_face_fixed_colour", DASH, "border-color:var(--green);color:var(--on-green);}", "border-color:var(--green);color:#052e1b;}", T_CONTRAST,
     "test_the_selected_profile_face_and_its_caption_read_the_role_token_in_every_layer"),
    ("no_debounce", DASH, "spS.timer = setTimeout(spFlush, SP_DEBOUNCE_MS);", "spFlush();", T_NODE,
     "profile dashboard: three quick changes send exactly one PUT"),
    ("radios_not_frozen", DASH, "var frozen = !!(spS.pending || spS.busy);", "var frozen = false;", T_NODE,
     "profile dashboard: the radios are frozen while a choice is on its way"),
    ("no_admin_header", DASH, "headers: {'content-type': 'application/json', 'x-cheaper-admin': '1'},\n      body: JSON.stringify({profile: id})",
     "headers: {'content-type': 'application/json'},\n      body: JSON.stringify({profile: id})", T_NODE,
     "profile dashboard: three quick changes send exactly one PUT"),
    ("spRender_not_called", DASH, "if (typeof spRender === 'function') spRender(data && data.profile);", "", T_NODE,
     "profile dashboard: renderFeatures paints the control"),
]


def run(scratch: pathlib.Path, test: str) -> tuple:
    if test.endswith(".js"):
        cmd = ["node", "--test", "--test-reporter=tap", test]
        names = lambda out: re.findall(r"^\s*not ok \d+ - (.+?)\s*(?:#.*)?$", out, flags=re.M)      # noqa: E731
        cwd = scratch
    else:
        cmd = [sys.executable, "-m", "pytest", test.replace(GW + "/", ""), "-q", "-p", "no:cacheprovider", "--no-header", "-rf"]
        names = lambda out: re.findall(r"^FAILED \S+?::(\S+?)(?: |$)", out, flags=re.M)               # noqa: E731
        cwd = scratch / GW
    env = {k: v for k, v in __import__("os").environ.items()}
    env["CHEAPER_FEATURES_FILE"] = str(scratch / "no-such-features.json")
    p = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=900)
    out = p.stdout + p.stderr
    return p.returncode, names(out), out


def main() -> int:
    scratch = pathlib.Path(tempfile.mkdtemp(prefix="profiles-mutation-"))
    try:
        for rel in COPY:
            src, dst = ROOT / rel, scratch / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "node_modules", "*.pyc", ".pytest_cache"))
            else:
                shutil.copy2(src, dst)
        bad = 0
        for test in sorted({m[4] for m in MUTATIONS}):
            code, failed, out = run(scratch, test)
            tail = (out.strip().splitlines() or [""])[-1]
            print(f"CONTROL {test}: exit {code}; {tail}")
            if code != 0 or failed:
                print("   the unmutated file is not green: nothing below can be trusted")
                print(out[-3000:])
                return 1
        for mid, rel, old, new, test, must in MUTATIONS:
            path = scratch / rel
            text = path.read_text(encoding="utf-8")
            if text.count(old) != 1:
                print(f"MUTANT {mid}: ERROR the old text occurs {text.count(old)} time(s) in {rel}; the source moved")
                bad += 1
                continue
            path.write_text(text.replace(old, new), encoding="utf-8")
            try:
                code, failed, out = run(scratch, test)
            finally:
                path.write_text(text, encoding="utf-8")
            caught = code != 0 and any(must == f or must in f for f in failed)
            print(f"MUTANT {mid}: {'KILLED' if caught else 'SURVIVED'} by {must!r}; exit {code}; {len(failed)} failing: {failed[:4]}")
            if not caught:
                bad += 1
        print(f"{len(MUTATIONS) - bad} of {len(MUTATIONS)} mutations killed by their named test")
        return 0 if bad == 0 else 1
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
