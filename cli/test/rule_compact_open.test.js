'use strict';
// 014, points left open after the two reviews: M17, M19, M21. Temporary home, invented rules, a stand-in `claude`.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const stores = require('../src/stores');
const { world, put, cleanup } = require('./helpers/rule_models');

test.after(cleanup);

const DAY = 24 * 3600 * 1000;

test('a work folder goes as a whole, judged by its newest file (M21)', () => {
  const w = world([]);
  const now = Date.now();
  const aged = (folder, name, days) => {
    const f = put(path.join(w.dir, folder, name), 'invented\n');
    const at = new Date(now - days * DAY);
    fs.utimesSync(f, at, at);
    return f;
  };
  const used = [aged('20260101-aaaaaa', 'source.md', 20), aged('20260101-aaaaaa', 'meta.json', 20), aged('20260101-aaaaaa', 'judgement.json', 1)];
  const left = [aged('20260102-bbbbbb', 'source.md', 20), aged('20260102-bbbbbb', 'meta.json', 15)];
  const roots = { cheaper: path.join(w.home, '.cheaper'), claude_config: w.claude, hook_state: null };
  const got = stores.prune('rule_compact_work', now, { roots, env: {} });
  assert.deepStrictEqual(got.removed.sort(), left.sort());
  assert.ok(used.every((f) => fs.existsSync(f)), 'a folder in use keeps its old files');
});
