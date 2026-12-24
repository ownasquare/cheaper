'use strict';
// Readiness gap G24: the tool diet wrote one timestamped copy of the user's Claude settings per
// edit and nothing ever removed one. The newest BACKUP_KEEP copies of each file are kept.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

const TD = require('../src/tool_diet');

function withHome(fn) {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-tdbak-'));
  try { return fn(home, TD.resolvePaths({ home, projectDir: home })); }
  finally { fs.rmSync(home, { recursive: true, force: true }); }
}

const stamp = (i) => `2026-01-01T00-00-00-${String(i).padStart(3, '0')}Z`;

test('backup keeps the newest 20 copies of the file it backs up, and touches no other file', () => {
  withHome((home, p) => {
    fs.mkdirSync(p.backups, { recursive: true });
    for (let i = 0; i < 25; i++) fs.writeFileSync(path.join(p.backups, `settings.json.${stamp(i)}`), 'old ' + i);
    for (let i = 0; i < 3; i++) fs.writeFileSync(path.join(p.backups, `settings.local.json.${stamp(i)}`), 'local ' + i);
    fs.writeFileSync(path.join(p.backups, 'README.txt'), 'not a backup');

    const made = TD.backup(p, path.join(home, '.claude', 'settings.json'), '{"fresh":true}');

    const names = fs.readdirSync(p.backups).sort();
    const mine = names.filter((n) => n.startsWith('settings.json.'));
    assert.strictEqual(mine.length, TD.BACKUP_KEEP, mine.join(','));
    assert.ok(fs.existsSync(made), 'the copy just made must survive its own prune');
    assert.strictEqual(fs.readFileSync(made, 'utf8'), '{"fresh":true}');
    // 25 old + 1 new = 26; the 6 oldest go, so the oldest survivor is index 6.
    assert.strictEqual(mine[0], `settings.json.${stamp(6)}`);
    assert.strictEqual(names.filter((n) => n.startsWith('settings.local.json.')).length, 3,
      'a different file\'s backups share the folder and must not be pruned');
    assert.ok(names.includes('README.txt'));
  });
});

test('under the cap nothing is removed, and a missing folder never throws', () => {
  withHome((home, p) => {
    fs.mkdirSync(p.backups, { recursive: true });
    for (let i = 0; i < 5; i++) fs.writeFileSync(path.join(p.backups, `settings.json.${stamp(i)}`), 'x');
    TD.backup(p, path.join(home, '.claude', 'settings.json'), 'y');
    assert.strictEqual(fs.readdirSync(p.backups).length, 6);
    assert.doesNotThrow(() => TD.pruneBackups({ backups: path.join(home, 'nope') }, 'settings.json'));
  });
});
