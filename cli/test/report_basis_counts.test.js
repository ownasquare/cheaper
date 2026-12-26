'use strict';
// Spec 009 T021 (FR-010 to FR-012): the counts in the basis explanation, on BOTH pages.
//
// WHY THIS EXISTS. The dashboard banner and the printed report each divided "calls that carried usage the provider reported"
// by "priced calls". But `measured_calls` counts every call the gateway examined, priced or not, so a gateway with three
// measured calls out of four recorded and only two priced printed "3 of 2 priced calls" next to "Only some of the calls"
// (N2), and a basis of "Not measured" could sit beside a number of measured calls (N26). The sentences now are, one clause
// per basis and only when every number the clause needs is there (FR-011):
//   measured    "All N priced calls carried usage the provider reported."            (priced_calls)
//   mixed       "Of all M recorded calls, N carried usage the provider reported."   (measured_calls of examined_calls)
//   unmeasured  "None of the N priced calls carried usage the provider reported."   (priced_calls, never measured_calls)
// The two pages hold separate copies of that logic (the printed report has no shared script), so this test runs BOTH against
// the same payloads and requires the same sentence, and fails when either page prints "N of N" or a clause with no count.
//
// It lifts the real function declarations out of the real files (the way html.test.js does) rather than restating them.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const APP = path.join(__dirname, '..', 'assets', 'gateway', 'app');
const DASH = fs.readFileSync(path.join(APP, 'dashboard.html'), 'utf8');
const REPORT = fs.readFileSync(path.join(APP, 'report.html'), 'utf8');

function scripts(html) {
  const re = /<script(?![^>]*\btype\s*=\s*["']application\/json["'])[^>]*>([\s\S]*?)<\/script>/gi;
  const out = [];
  let m;
  while ((m = re.exec(html)) !== null) if (m[1].trim()) out.push(m[1]);
  return out.join('\n;\n').replace('__CHART_LIB__', '').replace('__BRAND_LIB__', '');
}
function fn(js, name) {
  const needle = `function ${name}(`;
  const i = js.indexOf(needle);
  assert.ok(i >= 0, `the page no longer declares function ${name}()`);
  assert.strictEqual(js.lastIndexOf(needle), i, `function ${name}() is declared twice`);
  let depth = 0;
  for (let j = js.indexOf('{', i); j < js.length; j++) {
    if (js[j] === '{') depth++;
    else if (js[j] === '}' && --depth === 0) return js.slice(i, j + 1);
  }
  assert.fail(`function ${name}() has unbalanced braces`);
}
function v(js, name) {
  const i = js.indexOf(`var ${name} = `);
  assert.ok(i >= 0, `the page no longer declares var ${name}`);
  const m = /;[ \t]*(?:\/\/[^\n]*)?\n/.exec(js.slice(i));
  return js.slice(i, i + m.index + 1);
}

const dashJs = scripts(DASH);
const reportJs = scripts(REPORT);

// The dashboard: renderBasisLine writes the explanation into #basisInfoBody; read it back as text.
function dashboardExplanation(measurement, waiting) {
  const els = { basisLine: { className: '' }, basisText: { innerHTML: '' }, basisInfoBody: { innerHTML: '' } };
  const doc = { getElementById: (id) => els[id] || null };
  const run = new Function('document',
    v(dashJs, 'DOLLAR_BASES') + '\n' + v(dashJs, 'BASIS_LINES') + '\nvar basisPrev = { cls: null, line: null, body: null };\n'
    + ['num', 'esc', 'measuredValue', 'measurementInfo', 'basisCountClause', 'renderBasisLine'].map((n) => fn(dashJs, n)).join('\n')
    + '\nreturn function(d, w){ renderBasisLine(d, w); };')(doc);
  run(measurement === undefined ? {} : { measurement }, waiting);
  return { line: els.basisText.innerHTML, body: els.basisInfoBody.innerHTML };
}

// The printed report: measurementNarrative() reads the module variable D.
function reportNarrative(measurement) {
  const run = new Function(
    v(reportJs, 'DOLLAR_BASES') + '\nvar D = {};\n'
    + ['measurementBasis', 'measurementNarrative'].map((n) => fn(reportJs, n)).join('\n')
    + '\nvar LEGACY_BLEND_NOTE = "";\nreturn function(m){ D = { measurement: m }; return measurementNarrative(); };')();
  return run(measurement);
}
const text = (s) => String(s).replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();

const CASES = [
  // [name, measurement, the clause both pages must print, or null for none]
  ['partly measured: 3 measured of 4 recorded', { dollars_basis: 'mixed', measured_calls: 3, unmeasured_calls: 1, priced_calls: 2, examined_calls: 4 },
    'Of all 4 recorded calls, 3 carried usage the provider reported.'],
  ['measured: 8 priced calls', { dollars_basis: 'measured', measured_calls: 8, unmeasured_calls: 0, priced_calls: 8, examined_calls: 8 },
    'All 8 priced calls carried usage the provider reported.'],
  ['measured: one priced call', { dollars_basis: 'measured', measured_calls: 1, unmeasured_calls: 0, priced_calls: 1, examined_calls: 1 },
    'The 1 priced call carried usage the provider reported.'],
  ['not measured, yet 2 calls without a price were measured: the measured number is never named',
    { dollars_basis: 'unmeasured', measured_calls: 2, unmeasured_calls: 92, priced_calls: 4, examined_calls: 94 },
    'None of the 4 priced calls carried usage the provider reported.'],
  ['mixed but no count of recorded calls: no clause at all', { dollars_basis: 'mixed', measured_calls: 3, priced_calls: 2 }, null],
  ['mixed but no count of measured calls: no clause at all', { dollars_basis: 'mixed', examined_calls: 4, priced_calls: 2 }, null],
  ['measured with no priced calls: no clause (0 priced is a missing statement, not a count)',
    { dollars_basis: 'measured', measured_calls: 3, priced_calls: 0, examined_calls: 3 }, null],
  ['unmeasured with no priced count: no clause', { dollars_basis: 'unmeasured', unmeasured_calls: 94 }, null],
  ['more measured than recorded is inconsistent, so it says nothing', { dollars_basis: 'mixed', measured_calls: 9, examined_calls: 4, priced_calls: 2 }, null],
];

for (const [name, m, clause] of CASES) {
  test(`both pages, ${name}`, () => {
    const dash = text(dashboardExplanation(m).body);
    const rep = text(reportNarrative(m));
    if (clause) {
      assert.ok(dash.includes(clause), `dashboard: "${clause}" is missing from: ${dash}`);
      assert.ok(rep.includes(clause), `report: "${clause}" is missing from: ${rep}`);
    } else {
      for (const [page, t] of [['dashboard', dash], ['report', rep]]) {
        assert.ok(!/\d/.test(t), `${page}: a clause of counts was printed with no count behind it: ${t}`);
      }
    }
    // "N of N" is nowhere: the old wording divided measured calls by priced calls.
    for (const [page, t] of [['dashboard', dash], ['report', rep]]) {
      assert.ok(!/\b\d[\d,]* of \d[\d,]* priced call/.test(t), `${page}: still prints "N of N priced calls": ${t}`);
    }
  });
}

test('an unmeasured basis with measured calls names none of them, on either page', () => {
  const m = { dollars_basis: 'unmeasured', measured_calls: 2, unmeasured_calls: 92, priced_calls: 4, examined_calls: 94 };
  for (const t of [text(dashboardExplanation(m).body), text(reportNarrative(m))]) {
    assert.ok(!/\b2\b/.test(t.replace(/\$0\.00/g, '')), `a measured number stands next to "Not measured": ${t}`);
  }
});

test('before the first answer the explanation says nothing about updating, and no clause of counts', () => {
  const first = dashboardExplanation(undefined, true);
  assert.ok(!/updat|restart/i.test(text(first.line) + text(first.body)));
  assert.ok(!/\d/.test(text(first.body)));
});

test('a planted wrong clause is caught: the old divisor would print "3 of 2"', () => {
  const m = { dollars_basis: 'mixed', measured_calls: 3, priced_calls: 2, examined_calls: 4 };
  assert.ok(!/3 of 2/.test(text(dashboardExplanation(m).body)), 'the dashboard divides measured calls by priced calls');
  assert.ok(!/3 of 2/.test(text(reportNarrative(m))), 'the report divides measured calls by priced calls');
  // The instrument: the same driver sees a clause when one exists, so the checks above are not vacuous.
  assert.ok(/Of all 4 recorded calls, 3 carried/.test(text(dashboardExplanation(m).body)));
  assert.ok(/Of all 4 recorded calls, 3 carried/.test(text(reportNarrative(m))));
});
