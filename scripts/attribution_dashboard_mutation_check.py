#!/usr/bin/env python3
"""Red-green-red for the feature-evidence dashboard tests (cli/test/attribution_dashboard_*.test.js).

A test that was never red proves nothing. This driver copies dashboard.html, plants one defect at a time in the
ATTRIBUTION code (or in the three seams), points the tests at the copy with ATTR_DASHBOARD_HTML, and requires the NAMED
test to go red. The unmutated page must be green first (the control). The real page is never touched.

Run from the repository root, through heavy-run:  python3 scripts/attribution_dashboard_mutation_check.py
Exit 0 only when the control is green and every planted defect turned its named test red.
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGE = ROOT / 'cli' / 'assets' / 'gateway' / 'app' / 'dashboard.html'
TESTS = ['attribution_dashboard_chip', 'attribution_dashboard_gating', 'attribution_dashboard_markup',
         'attribution_dashboard_surfaces', 'attribution_dashboard_theme']

# (what is planted, text that must occur exactly once in the page, its replacement, substring of the test that must go red)
MUTATIONS = [
    ('a green chip on an estimate', "return (g === 'measured' || g === 'lab') ? 'green' : 'blue';", "return 'green';",
     'chip: green only for a contributing feature'),
    ('the waiting family gets a colour', '.ev-t-green{border-color:var(--green);}', '.ev-t-grey{border-color:var(--green);} .ev-t-green{border-color:var(--green);}',
     'chip: tones are blue, amber, red'),
    ('esc() dropped from the one-line reason', """'<span class="ev-reason">' + esc(reason) + '</span>'""", """'<span class="ev-reason">' + reason + '</span>'""",
     'hostile server strings never become markup'),
    ('the flag check dropped from the layer link', 'if (attrOn && ATTR_ID_RE.test(String(name)))', 'if (ATTR_ID_RE.test(String(name)))',
     'flag off (with the evidence block in scope)'),
    ('the flag check dropped from the features fetch', "    if (!attrOn) return Promise.resolve();\n    if (attrBusy) return attrBusy;", '    if (attrBusy) return attrBusy;',
     'a gateway without the flag is never asked'),
    ('the capability read stops requiring a strict true', 'attrOn = !!(j && j.attribution === true);', 'attrOn = !!j;',
     'a gateway without the flag is never asked'),
    ('a total row in the impact card', "+ tb + '</tbody></table></div>'", "+ tb + '<tr><td>Total</td></tr></tbody></table></div>'",
     'S5: the impact card has no total'),
    ('a failed refresh forgets it is stale', '}).catch(function(){ attrStale = !!attrData; }).then(function(){\n      attrLoading = false;',
     '}).catch(function(){ attrStale = false; }).then(function(){\n      attrLoading = false;', 'a failed refresh keeps the last good figures'),
    ('the unattributed row dropped from the breakdown', "+ rows + un + '</tbody></table></div>'", "+ rows + '</tbody></table></div>'",
     'drawer sections 3 to 7'),
    ('an unrounded width reaches a style attribute', 'attrPct100(100 * have / need)', '(100 * have / need)', 'progress meter'),
    ('the hash is no longer cut at ? and /', ".replace(/^#/, '').split(/[?\\/]/)[0];", ".replace(/^#/, '');", 'S1 hash'),
    ('opacity dims a row', '.ev-skel{display:inline-block;width:150px;height:24px;border-radius:99px;background:var(--line);}',
     '.ev-skel{display:inline-block;width:150px;height:24px;border-radius:99px;background:var(--line);opacity:0.5;}', 'the css block uses the page'),
    ('the summary is rewritten on every repaint', 'if (h !== attrSummaryPrev){ el.innerHTML = h; attrSummaryPrev = h; }', 'if (true){ el.innerHTML = h; attrSummaryPrev = h; }',
     'markup is replaced only when it changed'),
    ('"savings" beside an estimate', "'What it is worth, estimated'", "'Estimated savings'", 'no evidence sentence in the block pairs the stem'),
    ('the list built before the flag is never rebuilt', 'if (attrOn){ attrEnsureStrips(); attrOnTab(currentTab()); }', 'if (attrOn){ attrOnTab(currentTab()); }',
     'a list built before /healthz answered'),
    ('the summary takes no space until the answer lands', 'if (attrLoading){ attrRenderSummary(); attrPaintStrips(); }', 'if (attrLoading){ attrPaintStrips(); }',
     'the summary above the list holds its height'),
    ('the answer drops the sizer, so its counts decide the height', 'attrSayHtml(attrCountsSentence(attrCounts(attrData.rows)))',
     "'<span>' + esc(attrCountsSentence(attrCounts(attrData.rows))) + '</span>'", 'the summary above the list holds its height'),
    ('the held summary can be read and focused', '.ev-wait{position:relative;visibility:hidden;}', '.ev-wait{position:relative;}', 'the summary above the list holds its height'),
    ('the skeleton waits for the answer', 'if (attrLoading){ attrRenderSummary(); attrPaintStrips(); }', 'if (attrLoading){ attrRenderSummary(); }',
     'the skeleton shows as soon as the first fetch starts'),
    ('the filter hides nothing', 'items[i].hidden = !visible[id];', 'items[i].hidden = false;', 'S2 filter and sort'),
    ('every drawer section opens by default', 'return attrHas(attrSecOpen, k) ? !!attrSecOpen[k] : n === 1;', 'return attrHas(attrSecOpen, k) ? !!attrSecOpen[k] : true;',
     'drawer: seven sections, only the first open'),
    ('an estimate range is called measured', "var word = (lo === hi && (g === 'measured' || g === 'lab')) ? 'measured' : 'estimated';",
     "var word = (lo === hi && (g === 'measured' || g === 'lab')) ? 'measured' : 'measured';", 'wording: a range says estimated'),
]

def run_tests(html):
    env = dict(os.environ, ATTR_DASHBOARD_HTML=str(html))
    cmd = ['node', '--test', '--test-reporter=tap'] + ['test/%s.test.js' % t for t in TESTS]
    p = subprocess.run(cmd, cwd=str(ROOT / 'cli'), env=env, capture_output=True, text=True)
    ok = re.findall(r'^\s*ok \d+ - (.*?)(?: # .*)?$', p.stdout, re.M)
    bad = re.findall(r'^\s*not ok \d+ - (.*?)(?: # .*)?$', p.stdout, re.M)
    return p.returncode, ok, bad


def main():
    src = PAGE.read_text()
    assert src.count('/* ATTRIBUTION:BEGIN */') == 2, 'dashboard.html has no ATTRIBUTION blocks to mutate'
    code, ok, bad = run_tests(PAGE)
    print('control (unmutated page): exit %d, %d ok, %d not ok' % (code, len(ok), len(bad)))
    if code != 0 or bad or len(ok) < 30:
        print('CONTROL IS NOT GREEN: %s' % bad[:8])
        return 2
    survived = []
    with tempfile.TemporaryDirectory(prefix='attr-mut-') as tmp:
        for what, old, new, expect in MUTATIONS:
            n = src.count(old)
            assert n == 1, 'mutation "%s": the anchor occurs %d times, expected exactly once' % (what, n)
            path = pathlib.Path(tmp) / 'dashboard.html'
            path.write_text(src.replace(old, new))
            code, ok, bad = run_tests(path)
            named = [b for b in bad if expect in b]
            print('%-58s %s' % (what, ('RED  <- ' + named[0][:70]) if named else 'SURVIVED (red tests: %s)' % [b[:40] for b in bad[:3]]))
            if not named:
                survived.append(what)
    print('planted %d, turned their named test red %d' % (len(MUTATIONS), len(MUTATIONS) - len(survived)))
    return 1 if survived else 0


if __name__ == '__main__':
    sys.exit(main())
