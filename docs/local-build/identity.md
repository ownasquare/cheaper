# Build identity (spec 002 T007, T002)

`cheaper version --json` prints `{"version", "commit", "content"}` from `cli/src/build_info.js`.

| Field | What it is |
|---|---|
| `version` | `cli/package.json` |
| `commit` | npm's `gitHead`, else the HEAD of the checkout that holds the package as `cli/`, else `null` |
| `content` | the gateway's `code_sha` over the packaged gateway: `assets/gateway/app/*.{py,json,html}` |

Why: two builds with version 0.4.2 and different content are different, and a version number cannot show it.

Limit: `content` covers only those gateway files. A change to `cli/src`, `cli/bin` or a gateway `.js` file does not
change it (`commit` does, in a checkout). It must stay equal to `code_sha`, which the gateway computes over that set
(`_code_sha` in `app.py`, `gatewayCodeHash` in `cli/src/freshness.js`).

Not done here: the dashboard foot, the desktop About window and the website admin page (T025).

Tests: `cli/test/build_info.test.js`, `cli/test/cli_help.test.js`.

## T002, the commands registered with it

`connect`, `disconnect`, `resources` and `scorecard` are in the help and README and exit 2 with "Not available in this
build yet." (`cli/src/connect.js`, `resources.js`, `scorecard.js`). `profile on|off` print the usage until T073.
