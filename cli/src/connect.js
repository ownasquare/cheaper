'use strict';
// First version (spec 002 T002): the command is registered, the behaviour is not built. Contract: specs/002-feature-evaluation/contracts/connect.md.
function run() {
  console.error('Not available in this build yet.');
  process.exitCode = 2;
}
const runDisconnect = run;

module.exports = { run, runDisconnect };
