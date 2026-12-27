'use strict';
// Spec 009 T026 and T066: the readers the sweep tests share. Every function here runs INSIDE the page (page.evaluate), so
// what it counts is what a person could read. Each one returns how many texts it looked at, so a test can refuse an empty look.
//
// The word list is cli/test/fixtures/internal_words.json (lane B); FREE_PLACES names, one by one, the places where those words
// may stand (spec FR-089). A word that cannot go is entered in the spec's list G11 with its owner, never added here quietly.

const { words: WORDS } = require('../../cli/test/fixtures/internal_words.json');

const TABS = ['dashboard', 'reports', 'logs', 'monitor', 'features'];

// Free for the WORD LIST and the underscore rule, each with the reason the spec gives.
const FREE_PLACES = [
  ['code, .mono', 'text in <code> and commands to type'],
  ['.feat-name', 'feature names (G11, owner 008 T021)'],
  ['.feat-row .info-pop', 'what a feature does and how well it is proven: summaries and proofs written in features.py (G11)'],
  ['details.tech', 'the parts called Technical details (G11): the gateway\'s own method text, kept word for word under a closed disclosure; the plain sentences above it are swept'],
  ['#logsBody td.mdl, #logsBody .model, #logsBody .srccell', 'names of models, tools and chats (data)'],
];

// Runs in the page. arg: { root, words, free, long }. Reads every visible text node under `root`.
function readTexts(arg) {
  const root = document.querySelector(arg.root);
  const out = { texts: 0, long: [], hits: [], under: [], longest: 0, looked: 0 };
  if (!root) return out;
  const visible = (e) => {
    for (let x = e; x && x !== document.body; x = x.parentElement) {
      const cs = getComputedStyle(x);
      if (cs.display === 'none' || cs.visibility === 'hidden' || x.hidden) return false;
    }
    return e.getClientRects().length > 0;
  };
  const free = (e) => arg.free.some((sel) => e.closest(sel));
  const re = arg.words.map((w) => [w, new RegExp('(^|[^A-Za-z0-9])' + w.replace(/[-.*+?^${}()|[\]\\]/g, '\\$&') + '([^A-Za-z0-9]|$)', 'i')]);
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const t = n.nodeValue.replace(/\s+/g, ' ').trim();
    const e = n.parentElement;
    if (!t || !e || e.closest('script,style,noscript') || !visible(e)) continue;
    out.texts++;
    if (free(e)) continue;
    for (const [w, r] of re) if (r.test(t)) out.hits.push(`${w}: ${t.slice(0, 90)}`);
    if (/[A-Za-z]+_[A-Za-z_]+/.test(t)) out.under.push(t.slice(0, 80));
  }
  // The 160-character rule: the text of every visible block (a cell, a paragraph, a note row), whole, outside an info panel.
  if (arg.long) {
    const inline = (k) => /^inline/.test(getComputedStyle(k).display);
    for (const e of root.querySelectorAll('*')) {
      if (e.closest('.info-pop') || !visible(e)) continue;
      if (Array.from(e.children).some((k) => !inline(k))) continue;          // a container: its leaves are read instead
      const t = (e.innerText || '').replace(/\s+/g, ' ').trim();
      if (!t) continue;
      out.looked++;
      if (t.length > out.longest) out.longest = t.length;
      if (t.length > 160) out.long.push(`${t.length}: ${t.slice(0, 80)}`);
    }
  }
  return out;
}

// Opens every closed section and every info panel of a tab (a visible icon's panel), the way a reader who opens everything would.
async function openEverything(page, tab) {
  for (let pass = 0; pass < 3; pass++) {
    await page.locator(`#tab-${tab} button.acc-t[aria-expanded="false"]`).evaluateAll((bs) => bs.forEach((b) => b.click()));
    await page.waitForTimeout(150);
  }
  await page.locator(`#tab-${tab} .info-pop[hidden]`).evaluateAll((ps) => ps.forEach((p) => {
    const b = document.querySelector(`button[aria-controls="${p.id}"]`);
    if (b && b.offsetParent) { p.hidden = false; b.setAttribute('aria-expanded', 'true'); }
  }));
}

// Rows with more than two text buttons. A choice between values (a segmented group) is not counted (FR-004); each is named.
const CHOICE_GROUPS = ['#baselineToggle', '#dimToggle', '#bucketToggle', '.feat-ctl', '#tabNav'];
function crowdedRows(arg) {
  const root = document.querySelector(arg.root);
  const rows = [];
  let looked = 0;
  const by = new Map();
  for (const b of root.querySelectorAll('button')) {
    if (!b.offsetParent || b.classList.contains('info-btn') || b.classList.contains('acc-t')) continue;
    if (arg.choices.some((sel) => b.closest(sel))) continue;
    const t = b.innerText.trim();
    if (t.length < 2) continue;
    looked++;
    const p = b.parentElement;
    if (!by.has(p)) by.set(p, []);
    by.get(p).push(t);
  }
  for (const [p, a] of by) if (a.length > 2) rows.push(`${p.id || p.className || p.tagName}: ${a.join(' | ')}`);
  return { rows, looked };
}

async function read(page, tab, opts = {}) {
  return page.evaluate(readTexts, { root: `#tab-${tab}`, words: WORDS, free: FREE_PLACES.map((f) => f[0]), long: opts.long !== false });
}

module.exports = { WORDS, TABS, FREE_PLACES, CHOICE_GROUPS, readTexts, crowdedRows, openEverything, read };
