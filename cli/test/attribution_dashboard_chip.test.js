'use strict';
// Feature evidence on the dashboard (design 10.1): the verdict chip, its wording, the summary sentence and the
// progress meter. Like layer_savings_panel.test.js, these execute the page's own functions (lifted out of
// dashboard.html by name), so renaming or deleting one fails here loudly. Every expected string is derived by hand
// from the fixture (cli/test/fixtures/attribution-features-dashboard.json), never from the page's own output.

const test = require('node:test');
const assert = require('node:assert');
const D = require('./helpers/attr_dashboard_driver');

const FAMILIES = [
  ['contributing', 'Contributing', '\u2713', 'blue'], ['decide', 'Needs a decision', '?', 'amber'], ['fix_first', 'Fix first', '!', 'red'],
  ['unmeasured', 'Cannot measure', '\u2205', 'grey'], ['waiting', 'Waiting for data', '\u2026', 'grey'], ['inactive', 'Off', '\u25CB', 'grey'],
];
const GRADES = ['none', 'counted', 'estimated', 'observational', 'measured', 'lab'];
const text = (h) => String(h).replace(/<[^>]*>/g, '');

function rowOf(p, over) {
  const f = D.clone(D.FIXTURE.features[0]);
  Object.assign(f.verdict, { family: over.family || f.verdict.family, code: over.code || f.verdict.code });
  if (over.grade) f.grade.value = over.grade;
  return p.fn.attrNormalize({ features: [f] }).rows[0];
}

test('chip: every family is an icon plus words, never colour alone', () => {
  const p = D.attrPage();
  for (const [fam, label, icon] of FAMILIES) {
    const h = p.fn.attrChipHtml(rowOf(p, { family: fam, code: 'blocked_plumbing' }));
    assert.ok(h.includes('<span class="ev-ic" aria-hidden="true">' + icon + '</span>' + label + '<span class="ev-code">'), fam);
    assert.ok(text(h).includes(label) && text(h).includes('blocked plumbing'), `${fam}: the state is spelled in words`);
    assert.ok(h.includes(`data-family="${fam}"`));
  }
});

test('chip: green only for a contributing feature whose value grade is measured or lab (estimates are never green)', () => {
  const p = D.attrPage();
  let greens = 0;
  for (const [fam] of FAMILIES) for (const g of GRADES) {
    const h = p.fn.attrChipHtml(rowOf(p, { family: fam, code: 'c', grade: g }));
    const green = fam === 'contributing' && (g === 'measured' || g === 'lab');
    assert.strictEqual(/ev-t-green/.test(h), green, `${fam}/${g}`);
    if (green) greens++;
  }
  assert.strictEqual(greens, 2, 'both green cells were exercised');
});

test('chip: tones are blue, amber, red; waiting, unmeasured and off are neutral grey even when the grade is measured', () => {
  const p = D.attrPage();
  for (const [fam, , , tone] of FAMILIES) {
    assert.ok(p.fn.attrChipHtml(rowOf(p, { family: fam, code: 'c', grade: 'estimated' })).includes(`ev-t-${tone}`), fam);
  }
  assert.ok(p.fn.attrChipHtml(rowOf(p, { family: 'waiting', code: 'collecting', grade: 'measured' })).includes('ev-t-grey'));
  assert.ok(!/\.ev-t-grey/.test(D.cssBlock()), 'grey is the unstyled default: no rule colours it');
});

test('chip: no verdict yet is "Calculating"; an unknown family is "Unclassified"; a hostile code is dropped', () => {
  const p = D.attrPage();
  const rows = p.fn.attrNormalize({ features: [{ id: 'a', verdict: null }, { id: 'b', verdict: { code: 'c', family: 'martian' } },
    { id: 'c', verdict: { code: '<img src=x onerror=alert(1)>', family: 'decide' } }] }).rows;
  assert.match(p.fn.attrChipHtml(rows[0]), /data-family="pending">.*Calculating/);
  assert.match(p.fn.attrChipHtml(rows[1]), /ev-t-grey.*Unclassified/);
  const h = p.fn.attrChipHtml(rows[2]);
  assert.ok(/Calculating/.test(h) && !/<img/.test(h));
});

test('wording: a range says estimated and API-equivalent spend; a single measured figure says measured; never "saved"', () => {
  const p = D.attrPage();
  const f = D.clone(D.FIXTURE.features[0]);
  const spend = (mut) => { const g = D.clone(f); mut(g); return p.fn.attrSpendText(p.fn.attrNormalize({ features: [g] }).rows[0]); };
  assert.strictEqual(spend(() => {}), 'estimated 0.4% to 4.9% of API-equivalent spend');
  assert.strictEqual(spend((g) => { g.effect.spend_fraction = { lo: 0.02, hi: 0.02 }; g.grade.value = 'measured'; }), 'measured 2.0% of API-equivalent spend');
  assert.strictEqual(spend((g) => { g.effect.spend_fraction = { lo: 0.02, hi: 0.02 }; }), 'estimated 2.0% of API-equivalent spend');
  assert.strictEqual(spend((g) => { g.exposure.seen_on = 0; g.exposure.seen_shadow = 118; }), 'in shadow, would be estimated 0.4% to 4.9% of API-equivalent spend (not applied)');
  assert.strictEqual(spend((g) => { g.effect = null; }), '');
  assert.strictEqual(spend((g) => { g.effect.spend_fraction = { lo: 'x', hi: 0.05 }; }), '');
});

test('summary: counts the six families among wired features, grammar included; not_wired and lab-only are kept out of "contributing"', () => {
  const p = D.attrPage();
  const sentence = (features) => p.fn.attrCountsSentence(p.fn.attrCounts(p.fn.attrNormalize({ features }).rows));
  assert.strictEqual(sentence(D.clone(D.FIXTURE.features)),
    'Of 5 wired features: 1 contributing, 1 needs a decision, 1 needs fixing first, 0 cannot be measured, 1 waiting for data, 1 off.');
  const extra = (id, code, family) => ({ id, verdict: { code, family } });
  assert.strictEqual(sentence([extra('a', 'not_wired', 'inactive'), extra('b', 'x', 'decide'), extra('c', 'y', 'decide')]),
    'Of 2 wired features: 0 contributing, 2 need a decision, 0 need fixing first, 0 cannot be measured, 0 waiting for data, 0 off.');
  assert.match(sentence([extra('a', 'lab_effective', 'contributing'), extra('b', 'minor', 'contributing')]), /^Of 2 wired features: 1 contributing,.*1 shown by lab runs only\.$/);
});

test('progress meter: calls and days with their denominators; widths are numbers, clamped, and a non-number draws nothing', () => {
  const p = D.attrPage();
  const h = p.fn.attrProgress({ have_calls: 118, need_calls: 300, have_days: 2, need_days: 3 }, false);
  assert.ok(h.includes('Calls 118 of 300') && h.includes('Days 2 of 3'));
  assert.ok(h.includes('style="width:39%"') && h.includes('style="width:67%"'), '118/300 is 39%, 2/3 is 67%');
  assert.ok(p.fn.attrProgress({ have_calls: 500, need_calls: 300 }, true).includes('style="width:100%"'));
  assert.strictEqual(p.fn.attrProgress({ have_calls: '9;background:url(x)', need_calls: 300 }, false), '');
  assert.strictEqual(p.fn.attrProgress(null, false), '');
});
