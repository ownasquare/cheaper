'use strict';
// Scratch directories for the account tests, removed when the test file ends (`test.after(cleanup)`), so a run leaves
// nothing in the temp folder (heavy-run copies the run's temp folder back, and a leftover file with odd permissions
// breaks that copy).

const fs = require('fs');
const os = require('os');
const path = require('path');

const made = [];

function tmpdir(prefix) {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), prefix));
  made.push(d);
  return d;
}
// A path beside a scratch dir (a shim dir, a log file) that cleanup also removes.
function track(p) { made.push(p); return p; }

function cleanup() {
  while (made.length) {
    const p = made.pop();
    try { fs.rmSync(p, { recursive: true, force: true }); } catch (e) { /* best effort */ }
  }
}

module.exports = { tmpdir, track, cleanup };
