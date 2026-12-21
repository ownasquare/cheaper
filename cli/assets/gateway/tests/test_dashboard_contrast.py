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
