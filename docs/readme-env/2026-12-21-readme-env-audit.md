# README environment-variable table: 17 undocumented settings added

Nobody owned this. Labels: **observed** (a command was run and read), **unverified**.

## Finding (observed, on `origin/dev` `e46d0e6`)

The README's two environment tables ("Routing & gateway" and "peek") are the operator-facing configuration reference.
Auditing every project-prefixed variable (`ROUTER_`, `CHEAPER_`, `OPENAI_`, `ANTHROPIC_`, `META`, `GROK`) that the gateway
(`cli/assets/gateway/app/*.py`) and CLI (`cli/src/**/*.js`, hook scripts excluded) read, against the README text:

- before: 32 variables read, **17 not mentioned in the README** (an earlier, narrower pass found 15; two Meta timing settings
  are read through a helper, `num("ROUTER_META_...")`, which the first pattern did not match);
- after: **32 of 32 mentioned**.

The audit is a regex over source text, so it **undercounts**: a variable whose name is built at run time, or read through
another helper, is invisible to it. 32 is a floor. The audit asserts it found at least 30, so it cannot "pass" over an empty
scan.

## What was added (README only; +17 lines, 0 removed)

Routing & gateway table: `CHEAPER_HOST`, `CHEAPER_ALLOWED_HOSTS`, `CHEAPER_TOKEN_FILE`, `CHEAPER_CATALOG_DISABLE_REFRESH`,
`CHEAPER_CATALOG_DISABLE_RUNTIME`, `ROUTER_GROK_EFFORT_ROUTING`, `ROUTER_META_UPSTREAMS`, `ROUTER_META_FALLBACK`,
`ROUTER_META_UNHEALTHY_TTL_S`, `ROUTER_META_FALLBACK_MIN_RETRY_AFTER_S`.
peek table: `CHEAPER_EVENTS_DIR`, `CHEAPER_LEDGER_FILE`, `CHEAPER_LEGACY_FILE`, `CHEAPER_DASHBOARD_URL`, `CHEAPER_QUIET`,
`CHEAPER_FROM_HOOK`, `GROK_HOME`.

Each row was written from the code that reads the variable, not from memory. Two facts worth knowing: `CHEAPER_HOST` defaults
to `127.0.0.1` so the per-call log is not readable by other devices on the network; `CHEAPER_FROM_HOOK=1` is set by the Stop
hook and also makes `cheaper compact` refuse to run (destructive work never runs on the hot path), which is more than the
warning it suppresses.

## Proof

- The three test files that read `README.md` (`cli_help`, `plugin_model_ids`, `inject_tagline`): **60 of 60** with the edit and
  **60 of 60** with it removed (control), so the edit changes none of them.
- Re-running the audit against the edited README: 0 missing.

## Not done, on purpose

- **No test that fails when a variable is undocumented.** It would be a new gate on every thread's PR (open PRs add variables:
  `ROUTER_LEARNING`, `CHEAPER_LAYER_*`), which is a policy decision for the owner, not a side effect of a docs change.
- Variables read only by test code, and the open PRs' variables, are not covered.
- Whether each documented default is what a given deployment actually runs was not checked beyond the code's own defaults.
