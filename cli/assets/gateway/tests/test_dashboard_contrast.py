"""The dashboard's colour tokens in every theme layer: the label on the selected Features switch, and the text pairs the page relies on.

dashboard.html defines its tokens four times (the dark default, the OS-light media query, an explicit light choice and an explicit dark choice). A real
check found the selected switch label (a fixed dark green) at 2.71:1 on the light theme's green while the dark theme was fine, so the pairs below are checked
in EVERY layer, computed from the file, not copied. Pure file reads: no server, no browser."""
from __future__ import annotations

import re
from pathlib import Path

HTML = (Path(__file__).resolve().parent.parent / "app" / "dashboard.html").read_text(encoding="utf-8")
LAYERS = ("dark default", "OS light", "explicit light", "explicit dark")


def _lum(hexcolor: str) -> float:
    h = hexcolor.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _ratio(a: str, b: str) -> float:
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _tokens(name: str) -> list:
    return re.findall(r"(?<![\w-])--%s:\s*(#[0-9a-fA-F]{3,6})" % re.escape(name), HTML)


def test_every_token_layer_defines_every_colour_the_pairs_need():
    for name in ("bg", "card", "text", "muted", "green", "red-fg", "on-green"):
        found = _tokens(name)
        assert len(found) >= 4, f"--{name} is defined {len(found)} time(s); the four layers need one each: {found}"


def test_the_selected_switch_label_is_readable_in_every_layer():
    greens, ons = _tokens("green")[:4], _tokens("on-green")[:4]
    assert len(greens) == len(ons) == 4
    for layer, g, o in zip(LAYERS, greens, ons):
        assert _ratio(o, g) >= 4.5, f"{layer}: --on-green {o} on --green {g} is {_ratio(o, g):.2f}:1"


def test_the_selected_switch_reads_the_role_token_not_a_fixed_colour():
    rule = re.search(r'\.seg-btn\[aria-pressed="true"\]\{([^}]*)\}', HTML)
    assert rule, "the selected-switch rule is missing"
    assert "color:var(--on-green)" in rule.group(1), rule.group(1)
    assert "#052e1b" not in rule.group(1), "a fixed dark green on the light theme's green is 2.71:1"


def test_the_text_pairs_the_page_relies_on_meet_4_5_in_every_layer():
    cols = {n: _tokens(n)[:4] for n in ("bg", "card", "text", "muted", "green", "red-fg")}
    checked = 0
    for i, layer in enumerate(LAYERS):
        for fg, bg in (("text", "card"), ("muted", "card"), ("muted", "bg"), ("green", "card"), ("red-fg", "card")):
            r = _ratio(cols[fg][i], cols[bg][i])
            assert r >= 4.5, f"{layer}: --{fg} {cols[fg][i]} on --{bg} {cols[bg][i]} is {r:.2f}:1"
            checked += 1
    assert checked == 20


def test_the_switch_has_a_keyboard_focus_state():
    assert ".seg-btn:focus-visible" in HTML


# --- the savings-profile control (docs/feature-toggles/2026-12-22-savings-profiles.md) ---------------------------------

def _sp_rules() -> list:
    """(selector, declarations) for every rule between the PROFILES markers of the stylesheet."""
    a, b = HTML.index("/* PROFILES:BEGIN"), HTML.index("/* PROFILES:END */")
    css = re.sub(r"/\*.*?\*/", "", HTML[a:b], flags=re.S)
    return [(sel.strip(), body) for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)]


def _sp(selector: str) -> str:
    hits = [body for sel, body in _sp_rules() if sel == selector]
    assert len(hits) == 1, f"expected one rule for {selector!r}, found {len(hits)}"
    return hits[0]


def test_the_profile_rules_were_found_and_are_not_vacuous():
    rules = _sp_rules()
    assert len(rules) >= 12, [s for s, _ in rules]
    assert all(".sp" in sel for sel, _ in rules), "a rule between the markers is not about the profile control"


def test_the_selected_profile_face_and_its_caption_read_the_role_token_in_every_layer():
    face = _sp(".sp-in:checked + .sp-face")
    assert "background:var(--green)" in face and "color:var(--on-green)" in face, face
    assert "color:var(--on-green)" in _sp(".sp-in:checked + .sp-face .sp-cap")
    greens, ons = _tokens("green")[:4], _tokens("on-green")[:4]
    assert len(greens) == len(ons) == 4
    for layer, g, o in zip(LAYERS, greens, ons):
        assert _ratio(o, g) >= 4.5, f"{layer}: selected face label {o} on {g} is {_ratio(o, g):.2f}:1"


def test_no_profile_rule_puts_the_green_background_on_a_label_that_does_not_name_its_foreground():
    # Any rule under .sp that paints the green background must also set the role foreground (a fixed colour is 2.71:1 in light).
    for sel, body in _sp_rules():
        if "background:var(--green)" in body:
            assert "color:var(--on-green)" in body, f"{sel}: {body}"
    assert any("background:var(--green)" in body for _, body in _sp_rules()), "no rule paints the selected face: the check above proved nothing"


def test_the_unselected_caption_and_the_status_line_are_readable_on_the_card_in_every_layer():
    assert "color:var(--muted)" in _sp(".sp-cap") and "color:var(--muted)" in _sp(".sp-status")
    assert "background:var(--card)" in _sp(".sp-face") and "background:var(--card)" in _sp(".sp")
    mutes, cards = _tokens("muted")[:4], _tokens("card")[:4]
    for layer, m, c in zip(LAYERS, mutes, cards):
        assert _ratio(m, c) >= 4.5, f"{layer}: --muted {m} on --card {c} is {_ratio(m, c):.2f}:1"


def test_the_focus_ring_is_outside_the_face_in_the_text_colour_so_it_shows_on_the_selected_option():
    # Arrow keys move the selection and the focus together, so the focused radio is always the selected one and its face is
    # --green: a ring in --green drawn inside the face would be invisible exactly when it matters.
    ring = _sp(".sp-in:focus-visible + .sp-face")
    assert "outline:2px solid var(--text)" in ring and "var(--green)" not in ring, ring
    offset = re.search(r"outline-offset:\s*(-?\d+)px", ring)
    assert offset and int(offset.group(1)) > 0, f"the ring must sit outside the face: {ring}"
    texts, cards, greens = _tokens("text")[:4], _tokens("card")[:4], _tokens("green")[:4]
    for layer, t, c, g in zip(LAYERS, texts, cards, greens):
        assert _ratio(t, c) >= 3.0, f"{layer}: ring {t} on card {c} is {_ratio(t, c):.2f}:1"
        assert t.lower() != g.lower(), f"{layer}: the ring colour equals the selected face colour"


def test_the_switched_off_faces_are_dimmed_by_tokens_and_stay_readable_in_every_layer():
    for sel in ('.sp[data-sp-on="false"] .sp-face', '.sp[data-sp-on="false"] .sp-in:checked + .sp-face'):
        body = _sp(sel)
        assert "color:var(--muted)" in body and "background:var(--bg)" in body, f"{sel}: {body}"
    mutes, grounds = _tokens("muted")[:4], _tokens("bg")[:4]
    assert len(mutes) == len(grounds) == 4
    for layer, m, g in zip(LAYERS, mutes, grounds):
        assert _ratio(m, g) >= 4.5, f"{layer}: --muted {m} on --bg {g} is {_ratio(m, g):.2f}:1"


def test_the_profile_control_never_dims_with_opacity_and_never_transitions_a_colour():
    for sel, body in _sp_rules():
        assert "opacity" not in body, f"{sel}: a dimmed control drops its text below 4.5:1"
        assert "transition" not in body, f"{sel}: a colour transition breaks the one-repaint theme flip"
