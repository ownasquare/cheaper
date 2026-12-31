#!/usr/bin/env node
'use strict';
const { c } = require('../src/util');

const VERSION = require('../package.json').version;
// '' unless an account base is in force (src/account/config.js): the HELP below is then byte-identical to a build
// that never heard of accounts, and login/logout/whoami are not listed.
const ACCOUNT_HELP = require('../src/account/help').helpText();

const HELP = `
  ${c.amber('Cheaper')} ${c.dim('v' + VERSION)} — adaptive Claude model routing

  ${c.bold('Usage')}
    cheaper <command> [options]

  ${c.bold('Commands')}
    install [skill agents hook gateway plugin cli stop-trippin autostart tool-diet] [--all]
                        Install components into your Claude environment.
                        The default set is exactly: skill+agents+hook+gateway+cli+stop-trippin+tool-diet.
                        --all selects it; Enter selects it in the interactive picker.
                        "cli" puts a 'cheaper' command on your
                        PATH and is in the default set because everything else
                        installed here — including the savings taglines written
                        into other harnesses — invokes 'cheaper' by name.
                        "plugin" is a managed bundle of
                        skill+agents+hook — install it instead of those three.
                        "autostart" is NOT in --all and never will be: a login
                        daemon is opt-in only. Name it, or use "autostart enable".
                        "tool-diet" is in the default set: it names heavy MCP
                        servers and asks before switching them off; no terminal,
                        no change. Never ask: "tools opt-out".
    uninstall [components] [--purge]
                        Remove installed components (default: all). --purge
                        also deletes ~/.cheaper (including gateway metrics).
    gateway start       Start the routing gateway (proxy + monitor).  --port N
    gateway stop        Stop the gateway.
    gateway restart     Stop it, WAIT for the port to actually come free, then start
                        a fresh process. The fix for a stale running build. Exits
                        non-zero saying why rather than reporting a start it could
                        not make.  --port N
    gateway status      Is the gateway running?
    gateway serve       Run it in the FOREGROUND and exit with its status — this is
                        what launchd/systemd supervise. Installs no deps.  --port N
                        --service           how the start-up entry runs it: take the
                                            port over from a gateway the service
                                            manager does not run
    gateway prepare     Install the gateway's Python deps and refresh its files,
                        once, before "serve". Never run this from a service unit.
    catalog refresh     Fetch and atomically install the latest reviewed model,
                        pricing, tier, and route catalog. --url URL
    catalog status      Show the active catalog date/source and approved versus
                        quarantined model counts. --json
    autostart enable    OPT IN: register a per-user login entry that runs
                        "cheaper gateway serve" and restarts it if it crashes.
                        Never enabled by "cheaper install" or --all. Prints the
                        exact file it writes and the exact command to remove it.
                        --port N
    autostart disable   Deregister that entry AND delete the file it wrote.
    autostart status    Registered? Switched off by you in Login Items? Do the
                        node/python paths baked in at enable time still exist?
    desktop | menubar   Install (from a local build) and launch the Cheaper menu bar
                        app from the cheaper-desktop repo: the amount saved next to
                        the clock, read from the gateway. Nothing is downloaded.
                        --from PATH  --autostart  --no-autostart  --open  --print
    dashboard           Open the live localhost dashboard in your browser
                        (starts the gateway if needed). launch = Dashboard.
                        --json              the same data, for scripts
                        No --terminal view yet — asking for one prints a pointer
                        to --json instead of silently opening the browser.
    reports | logs | monitor
                        Open that tab of the same localhost dashboard in your
                        browser (starts the gateway if needed). Every one also
                        PRINTS, so nothing is browser-only:
                        --terminal          render the same view in the terminal
                        --json              the same data, for scripts
                        monitor --json [--watch]  raw /metrics, single-shot or streamed
    features [explain <id>]
                        What each token-saving feature did on your traffic: its
                        verdict, how often it fired, and its value as an ESTIMATED
                        range of spend, per feature, never summed. Reads the running
                        gateway's evidence ledger; with no gateway there is nothing
                        to show and no local fallback.
                        explain <id>        the reasons, thresholds and numbers
                                            behind one feature's verdict
                        open                open the Features tab in your browser
                        (no flag)           a short summary: how many features there
                                            are, how many are on, which need a
                                            look, and only the features that are
                                            on or have something to report
                        --all               the complete list, including every
                                            feature that is off or not connected
                        --json              the gateway's payload, unchanged
                        --window all|30d|7d|today   --harness H   --model M
                        --effort none|low|medium|high   --effort-raw E
                        --verdict <code|family>   --sunset
                        --rank-by value|speed|cost|low_risk   (re-sorts the list;
                                            never changes a feature)
    chats [--from D] [--to D]
                        Chat start, end, duration, first response and call count,
                        from the gateway's per-call records. Never any chat text.
                        --from/--to YYYY-MM-DD   --json
    profile [command]   The savings profile: Speed, Balanced or Quality. With no
                        command it shows the chosen one, what each would switch
                        on and what still waits for evidence, in the gateway's own
                        words. Not a flag of "features": that reports what each
                        feature did, this chooses a group of them.
                        speed | balanced | quality   apply that profile
                        clear               forget the choice (the default again)
                        on | off            use the last choice (Balanced if none),
                                            or stop using a profile and keep it
                        show --json         the gateway's profile object, as sent
                        Needs a running, current gateway.
    connect [claude]    Route Claude's calls through Cheaper, only when you ask. Not
                        available in this build yet. --observe | --save
                        [--trials | --no-trials] --dry-run --yes --no-autostart
                        --json. "connect status" shows coverage.
    disconnect [claude] Turn that routing off for good. Not available in this build
                        yet. --json
    resources           What Cheaper costs this machine against what it saved. Not
                        available in this build yet. --period today|7d|30d
                        --level 0|1|2|3|auto  --keep-watching  --json
    scorecard [feature] Each feature's judgement: keep, fix, remove or hold. Not
                        available in this build yet.
                        --decision keep|fix|remove|hold  --json
    savings             Realized savings by period, bucketed on WHEN THE CALLS
                        HAPPENED. Disjoint windows that add up to lifetime.
                        --json for machines.
    report [options]    Printable terminal report: spend, spend without Cheaper,
                        savings and in/out/cache tokens, broken down by model,
                        tier, harness and day, with ASCII bar charts.
                        -p today|7d|30d|month|all  --from/--to YYYY-MM-DD
                        --plain (no colour, pipe-safe)  --json  --width N  --tz IANA
                        Also: costliest calls, harnesses compared (spend per call,
                        cache hit rate), prefix churn, cost jumps, and tips.
                        --weekly            the last 7 days (same as -p 7d)
    estimate --tokens N What a job would cost before it runs, at each tier's
                        route target. --out N  --model ID  --json
                        N accepts 400k / 1.2M.
    export [options]    Stream the full audit register to a file.
                        --format csv|tsv|json|ndjson   --out FILE
                        --from/--to YYYY-MM-DD  --tz IANA  --basis measured|estimated
                        --guard safe|raw   (safe blocks spreadsheet formula execution
                                            and is therefore not byte-reversible)
    import --since D    Backfill per-call events from your existing transcripts.
                        Walks every file with no cap, timestamps each call at its OWN
                        event time, and marks backfilled rows permanently ESTIMATED.
                        --dry-run first.  --harness <key>  --json
    forget --session I  Exclude one chat from every total, leaving a tombstone so the
                        drop is stated rather than silent.
    compact             Seal finished months: merge, dedupe, verify, gzip. Explicit
                        only — never runs from a hook. --dry-run  --json
    plan-score <dir>    Score a Spec Kit plan (spec.md, plan.md, tasks.md) from 0 to
                        1 and list every finding. Reads only; it shows that things
                        are written down, not that they are right.
                        --min 0.80  --json
    doctor              Is anything about to hurt you? Build freshness, whether your
                        base URL points at a gateway that is there, how much Cheaper
                        keeps on disk, log sizes, who can read it. Sizes and modes
                        only, never contents. --json  --strict
    maintenance         Is the automatic housekeeping due, and when did it last run?
                        The supervised gateway (autostart) seals finished months and
                        trims oversized logs on its own; CHEAPER_AUTO_COMPACT=0
                        turns that off. --run does one pass now.  --json
    peek [options]      Scan your existing harness chat logs (.claude, .codex,
                        …) and estimate the tokens + real $ adaptive routing
                        would have saved — 100% local, nothing is sent anywhere.
                        Options: --days N  --harness <key>  --limit N  --json
                        --tagline           Print the one-line, Cheaper.app-branded
                                            savings summary for a single chat (what
                                            each harness appends at end of chat).
                        --transcript <file> | --session <id> | --current
                                            Scope --tagline to one conversation.
    stop-trippin | stop-strippin | stop-tripping | trippin
                        Install anti-assumption rules in detected agent harnesses.
                        --harness <key> targets one; --all-harnesses writes every
                        known target; --remove uninstalls. --thrift also asks
                        those tools for less, which can lower quality (--no-thrift
                        removes it). scan [--json] mines
                        local correction history explicitly; install never scans.
    tools [command]     Tool diet, only on your yes: switches heavy MCP servers (Chrome
                        DevTools) off in Claude Code's settings so new sessions do
                        not launch them, or have their tools. Default command: status (--json, --line). Commands:
                        apply [--dry-run], restore (puts every value back), on <id>
                        [--project DIR] and off <id> (one project needs a server),
                        opt-out, opt-in. Desktop Commander is switched in the Claude
                        desktop app; this prints where. uninstall undoes all of it.
    rules [command]     Rule diet: which global rule files this project's history shows
                        no sign of, and (switch on) keeps them out of its new
                        sessions. Off by default (CHEAPER_RULE_DIET). Default command:
                        status [--json]; sync reads more history; restore, keep <name>,
                        unkeep <name>. --project DIR.
                        rules compact [status] lists the instruction files the newest
                        session loaded and what a shorter copy could replace; compare
                        <session> <session> [--answers FILE] sets two sessions side by
                        side; prepare <file> and check <folder> prove a shorter copy.
                        Status and compare change nothing. --json --project DIR.
                        rules compact build [file] has two runs of your own claude
                        program shorten and check rules (--dry-run: estimate only);
                        skip <file> leaves one out (--undo takes it back); sync looks now.
    mcp [command]       MCP diet: which MCP servers this project's history never calls
                        or names, and (switch on) leaves them out of its new sessions.
                        Off by default (CHEAPER_MCP_DIET). Default command: status
                        [--json]; sync, restore, keep <name>, unkeep <name>. --project DIR.
    taglines [options]  Wire the Cheaper.app end-of-chat savings line into every
                        supported harness (Codex, Cursor, Copilot, Grok, Gemini,
                        OpenCode, PI.dev). Claude Code is handled by the plugin.
                        Options: --all  --harness <key>  --remove  --dry-run${ACCOUNT_HELP}
    compaction [options]
                        Show each harness's auto-compaction threshold; set one for
                        all with --at <pct> (Claude Code, Gemini CLI, OpenCode).
                        Options: --at <1-99>  --harness <key>  --all  --remove
                        --dry-run  --json
    status              Show what's installed and running.
    help, --help        This help.
    version, --version  Print version. --json: version, commit and content.

  ${c.bold('Quickstart')}
    npx cheaper peek          ${c.dim('# see what you WOULD have saved, from your logs')}
    npx cheaper install --all
    cheaper gateway start
    export ANTHROPIC_BASE_URL=http://localhost:8787
    cheaper monitor
`;

// Per-subcommand help, SLICED OUT OF `HELP` rather than duplicated.
//
// `cheaper <cmd> --help` used to fall straight through to the subcommand, which at
// best ignored the flag and at worst acted on it: `cheaper install --help` dropped
// into the interactive component picker and sat there waiting for a keystroke, so
// the single most reflexive way to ask a CLI what it does was the one way to hang it.
//
// The text is EXTRACTED from the same string `cheaper --help` prints, deliberately.
// A second hand-maintained copy is a guaranteed future drift — the help would then
// disagree with itself depending on which way you asked.
//
// An entry in the Commands block starts at exactly 4 spaces; its continuation lines
// are indented deeper. The entry's "head" is everything before the first run of 2+
// spaces — that gap is what separates a name from its description in this layout.
//
// A head containing `|` is an ALIAS LIST and every branch of it is a command name
// (`reports | logs | monitor` → all three). Otherwise only the FIRST token
// names the command, and the rest is argument syntax: `import --since D` declares
// `import`, `install [skill …]` declares `install`, and `gateway start` declares
// `gateway` — not `start`, and not `status` for `gateway status`, which would
// otherwise have made `cheaper status --help` print an unrelated second entry.
function commandHelp(cmd) {
  const lines = HELP.split('\n');
  const from = lines.findIndex((l) => l.includes('Commands'));
  if (from === -1) return null;
  let to = lines.findIndex((l, i) => i > from && l.includes('Quickstart'));
  if (to === -1) to = lines.length;

  const namesOf = (entry) => {
    const head = entry.slice(4).split(/ {2,}/)[0];
    const toks = head.split(/[\s|,]+/).filter(Boolean).map((t) => t.toLowerCase());
    return head.includes('|') ? toks : toks.slice(0, 1);
  };

  const out = [];
  let capturing = false;
  for (const line of lines.slice(from + 1, to)) {
    if (/^ {4}\S/.test(line)) capturing = namesOf(line).includes(cmd);
    else if (!/^ {5,}\S/.test(line)) capturing = false;   // blank or dedented → entry over
    if (capturing) out.push(line);
  }
  return out.length ? out.join('\n') : null;
}

async function main() {
  const [, , cmd, ...rest] = process.argv;

  // Intercept BEFORE dispatch. Only the exact flags — a bare `help` is left alone in
  // case a subcommand ever takes it as a positional argument.
  if (cmd && (rest.includes('--help') || rest.includes('-h'))) {
    const section = commandHelp(cmd);
    if (section) {
      console.log('\n  ' + c.bold('cheaper ' + cmd) + '\n');
      console.log(section);
      console.log('');
    } else {
      // No entry of its own (an alias like `launch`/`init`, or an unknown command):
      // show everything rather than nothing.
      console.log(HELP);
    }
    return;
  }

  switch (cmd) {
    case 'install':
      return require('../src/install').run(rest);
    case 'uninstall':
      return require('../src/uninstall').run(rest);
    case 'gateway':
      return require('../src/gateway').run(rest);
    case 'catalog':
      return require('../src/catalog').run(rest);
    // A top-level command, not a `gateway` subcommand, deliberately: `gateway <x>` acts
    // on a process that exists right now, while `autostart <x>` edits a persistent
    // registration that outlives every process here. Filing "register a login daemon"
    // under the same verb as "stop the server" is how someone runs it by accident.
    case 'autostart':
      return require('../src/autostart').run(rest);
    // Every localhost view has a print equivalent. The NO-FLAG default is unchanged in
    // all four cases — it opens the browser, which is muscle memory — and `--terminal`
    // / `--json` are strictly additive.
    case 'monitor':
      if (rest.includes('--terminal') || rest.includes('--tty') || rest.includes('--json'))
        return require('../src/monitor').run(rest);
      return require('../src/launch').run(rest, { tab: 'monitor' });
    case 'reports':
      return require('../src/reports').run(rest);
    case 'logs':
      return require('../src/logs').run(rest);
    // Feature evidence is read from the gateway's ledger and printed; `features open` is the
    // browser form. Neither falls back to local files (they hold no layer data).
    case 'features':
      return require('../src/attribution').run(rest);
    case 'chats':
      return require('../src/attribution').runChats(rest);
    // The savings profile (Speed / Balanced / Quality). A command of its own: `features` reads the evidence
    // ledger, a different route, and its --profile flag is the old --rank-by message, unchanged.
    case 'profile':
      return require('../src/profile').run(rest);
    // `dashboard` is the ONE alias with no in-terminal renderer (see dashboard.js: only
    // `collect()`'s three panels exist, never composed into a terminal view). Routing
    // `--terminal`/`--tty` here too — rather than falling through to the browser-opening
    // branch below — matters because it used to be a SILENT no-op: a user who typed
    // `dashboard --terminal` out of habit from the other three got the browser instead,
    // with no indication their flag was ignored. dashboard.run() now notices the flag
    // and says so explicitly instead of guessing what they meant.
    case 'desktop':
    case 'menubar':
      return require('../src/desktop').run(rest).then((code) => { if (code) process.exitCode = code; });
    case 'dashboard':
      if (rest.includes('--json') || rest.includes('--terminal') || rest.includes('--tty'))
        return require('../src/dashboard').run(rest);
      return require('../src/launch').run(rest, { tab: 'dashboard' });
    case 'launch':
    case 'init':
      return require('../src/launch').run(rest, { tab: 'dashboard' });
    case 'peek':
      return require('../src/peek').run(rest);
    case 'report':
      return require('../src/report').run(rest);
    case 'estimate':
      return require('../src/estimate').run(rest);
    case 'savings':
      return require('../src/savings').run(rest);
    case 'export':
      return require('../src/export').run(rest);
    case 'import':
      return require('../src/import').run(rest);
    case 'forget':
      return require('../src/forget').forget(rest);
    case 'compact':
      return require('../src/forget').compact(rest);
    case 'maintenance':
      return require('../src/maintenance').run(rest);
    case 'doctor':
      return require('../src/doctor').run(rest);
    case 'plan-score':
      process.exitCode = require('../src/plan_score').run(rest);
      return;
    case 'stop-trippin':
    case 'stop-strippin':
    case 'stop-tripping':
    case 'trippin': {
      // `stop-trippin scan` mines this machine's own agent history for new
      // patterns; anything else writes the rules. Scanning is explicit only,
      // never part of `install --all`.
      const st = require('../src/stop_trippin');
      if (rest[0] === 'scan') return st.scan(rest.slice(1), null);
      return st.run(rest);
    }
    case 'taglines':
      return require('../src/tagline_install').run(rest);
    case 'tools':
      return require('../src/tool_diet').run(rest);
    case 'rules':
      if (rest[0] === 'compact') {
        const own = ['build', 'skip', 'sync'].includes(rest[1]);
        return require(own ? '../src/rule_watch' : '../src/rule_compact').run(rest.slice(1));
      }
      return withCompact(rest, require('../src/rule_diet').run(rest));
    case 'mcp':
      return withCompact(rest, require('../src/mcp_diet').run(rest));
    case 'diets':       // internal: the plugin hook's one pass for the rule and MCP diets
      return withCompact(rest, require('../src/mcp_diet').runBoth(rest));
    case 'login':
    case 'logout':
    case 'whoami':
      return require('../src/account').run(cmd, rest);
    case 'compaction':
      return require('../src/compaction').run(rest);
    case 'status': {
      const s = require('../src/install').status();
      const yn = (b) => (b ? c.green('installed') : c.dim('not installed'));
      console.log('');
      // Label column widened from 9 to 10 so `autostart` — the longest name here — still
      // has a gap before its value instead of being glued to it.
      console.log('  skill     ' + yn(s.skill));
      console.log('  agents    ' + yn(s.agents));
      console.log('  hook      ' + yn(s.hook));
      console.log('  plugin    ' + (s.plugin ? c.green('registered + enabled') : c.dim('not installed')));
      console.log('  gateway   ' + yn(s.gateway));
      console.log('  stop-trippin ' + yn(s.stopTrippin));
      // Filesystem evidence only (install.js::status explains why). It says an ENTRY
      // EXISTS — not that launchd/systemd has it loaded, and not that the user has left
      // it switched on — so it names the command that can answer that instead of
      // implying this line already did.
      console.log('  autostart ' + (s.autostartOnDisk
        ? c.green('entry present') + c.dim('  (`cheaper autostart status` for whether it is actually live)')
        : c.dim('not enabled')));
      require('../src/gateway').status();
      // Existence is not freshness. Installed-but-stale and running-but-stale both
      // look identical to the checks above, and both silently produce wrong numbers.
      await require('../src/freshness_report').print({ verbose: rest.includes('--verbose') });
      console.log('');
      return;
    }
    case 'connect':
      return require('../src/connect').run(rest);
    case 'disconnect':
      return require('../src/connect').runDisconnect(rest);
    case 'resources':
      return require('../src/resources').run(rest);
    case 'scorecard':
      return require('../src/scorecard').run(rest);
    case 'version':
    case '--version':
    case '-v':
      if (rest.includes('--json')) return console.log(JSON.stringify(require('../src/build_info').info()));
      return console.log('cheaper ' + VERSION);
    case 'help':
    case '--help':
    case '-h':
    case undefined:
      return console.log(HELP);
    default:
      console.log(c.red(`  Unknown command: ${cmd}`));
      console.log(HELP);
      process.exitCode = 1;
  }
}

// 014: the plugin hook starts one process at most, so a due compaction look goes with a diet run (`--compact`).
function withCompact(rest, result) {
  return rest.includes('--compact') ? require('../src/rule_watch').alongside(rest) : result;
}

// 014: after a command, at most once an hour, a detached look for new or changed rule files. Silent on any fault.
function lookAfter() {
  try { require('../src/rule_watch').afterCommand(process.argv[2]); } catch { /* the command already ran */ }
}

main().then(lookAfter, (e) => { console.error(e); process.exitCode = 1; });
