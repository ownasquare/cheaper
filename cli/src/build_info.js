'use strict';
// Which build is this (spec 002 T007, contracts/profile-and-build.md "Identity"). `content` is the gateway's
// `code_sha` for the packaged gateway files, so a gateway and a package built from the same files agree.
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');
const { gatewayCodeHash } = require('./freshness');

const PKG = path.join(__dirname, '..');

// A commit only when it is this package's own: npm's `gitHead`, or the checkout that holds it as `cli/`.
// An installed copy inside someone's repository must not report that repository's commit.
function commitOf(root, pkg) {
  if (typeof pkg.gitHead === 'string' && /^[0-9a-f]{40}$/.test(pkg.gitHead)) return pkg.gitHead;
  const git = (args) => execFileSync('git', ['-C', root, ...args], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: 3000 }).trim();
  try {
    const top = git(['rev-parse', '--show-toplevel']);
    if (fs.realpathSync(path.join(top, 'cli')) !== fs.realpathSync(root)) return null;
    return git(['rev-parse', 'HEAD']);
  } catch { return null; }
}

function info(root = PKG) {
  const pkg = JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8'));
  return { version: pkg.version, commit: commitOf(root, pkg), content: gatewayCodeHash(path.join(root, 'assets', 'gateway')) };
}

module.exports = { info, commitOf };
