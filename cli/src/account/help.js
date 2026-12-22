'use strict';
// The three account entries in `cheaper --help`: present only while an account base is in force. With an empty base
// this returns '' so bin/cheaper.js's HELP string is byte-identical to a build that never heard of accounts, and
// `cheaper --help` for login/logout/whoami falls back to the full help like any unlisted command.
//
// Shape matters: bin/cheaper.js slices per-command help out of HELP, so each entry starts at exactly four spaces and
// its continuation lines are indented deeper (cli/test/cli_help.test.js parses the same layout).

const { resolveBase } = require('./config');

const ENTRIES = [
  '    login [--no-browser]',
  '                        Optional: sign in with an email account in your browser. Cheaper works fully',
  '                        without one. The password is typed on the web page, never here. --no-browser',
  '                        prints the address instead of opening it.',
  '    logout              Sign out on this computer: revoke it, then delete the saved sign-in.',
  '    whoami [--verify]   Show the signed-in email. --verify asks the account service.',
];

function helpText(env) {
  return resolveBase(env) ? '\n' + ENTRIES.join('\n') : '';
}

module.exports = { helpText, ENTRIES };
