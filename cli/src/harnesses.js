'use strict';
// Shared harness-DETECTION registry for `cheaper install`. Builds directly on
// the canonical HARNESSES / isInstalled / historyDirFor already defined in
// ./peek/adapters.js (the module `cheaper peek` uses for token accounting),
// so "is this AI-coding tool present on this machine" lives in one underlying
// check (isInstalled: home dir exists OR CLI resolves on PATH), extended here
// only by a list of extra candidate directories (`dirs`).
// This module never writes anything — detection only, fail-soft throughout.

const os = require('os');
const path = require('path');
const fs = require('fs');
const { HARNESSES: BASE_HARNESSES, isInstalled, historyDirFor } = require('./peek/adapters');

// Harnesses peek/adapters.js doesn't track for token accounting, but that
// `cheaper install` should still DETECT so it can report them honestly.
//
// Deliberately not called "routing": detecting a harness here does not route any
// of its calls, and neither does installing into it. Nothing in this codebase
// ever SETS ANTHROPIC_BASE_URL — every occurrence of that name is a print
// statement telling the user to export it themselves.
//
// status here is 'detect-only': there is no `collect` parser, so these entries
// never affect `cheaper peek`'s savings math. They used to say 'experimental',
// which read as "partly supported" when nothing reads their usage at all.
//
// Paths and binaries come from CodeBurn's provider docs where it covers the tool, from
// observation on the owner's Mac where noted, and otherwise from recall (unverified);
// see docs/harnesses/2026-12-15-harness-coverage-matrix.md.
// Three earlier entries were wrong and are corrected here:
//   * 'agent' (bin `agent`) — on the owner's Mac `agent` is a symlink to the Grok CLI
//     binary, so it reported a second, nonexistent harness. Cursor's terminal agent is
//     detected by its own binary name, `cursor-agent`, instead.
//   * Cline had `bin: null` and only `~/.cline`, so the installed `cline` CLI and the
//     VS Code extension were both missed.
//   * Amazon Q used bin `q`, a name other tools also use (kdb+). Its config dir is enough.
// Bolt, v0 and Replit are browser products with no local client: they keep a row
// (support: 'cloud-only') so the matrix and installer can say why, but no guessed
// directory that could make them "detected".
const APP_SUPPORT = path.join('~', 'Library', 'Application Support');
const VSCODE_GLOBAL = path.join(APP_SUPPORT, 'Code', 'User', 'globalStorage');

const EXTRA_HARNESSES = [
  { key: 'cursor-agent', label: 'Cursor Agent', status: 'detect-only', dir: null, bin: 'cursor-agent' },
  { key: 'windsurf', label: 'Windsurf', status: 'detect-only', dir: '~/.codeium/windsurf', bin: 'windsurf' },
  { key: 'continue', label: 'Continue', status: 'detect-only', dir: '~/.continue', bin: 'cn' },
  { key: 'aider', label: 'Aider', status: 'detect-only', dir: '~/.aider', bin: 'aider' },
  { key: 'zed', label: 'Zed', status: 'detect-only', dir: '~/.config/zed', dirs: [path.join(APP_SUPPORT, 'Zed'), '~/.local/share/zed'], bin: 'zed' },
  { key: 'warp', label: 'Warp', status: 'detect-only', dir: '~/.warp', dirs: [path.join('~', 'Library', 'Group Containers', '2BBY89MBSN.dev.warp')], bin: null },
  { key: 'cline', label: 'Cline', status: 'detect-only', dir: '~/.cline', dirs: [path.join(VSCODE_GLOBAL, 'saoudrizwan.claude-dev')], bin: 'cline' },
  { key: 'goose', label: 'Goose', status: 'detect-only', dir: '~/.local/share/goose', dirs: ['~/.config/goose'], bin: 'goose' },
  { key: 'qwen-code', label: 'Qwen Code', status: 'detect-only', dir: '~/.qwen', bin: 'qwen' },
  { key: 'amazonq', label: 'Amazon Q', status: 'detect-only', dir: '~/.aws/amazonq', bin: null },
  { key: 'tabnine', label: 'Tabnine', status: 'detect-only', dir: '~/.tabnine', bin: null },
  { key: 'cody', label: 'Sourcegraph Cody', status: 'detect-only', dir: null, dirs: [path.join(VSCODE_GLOBAL, 'sourcegraph.cody-ai')], bin: 'cody' },
  { key: 'replit', label: 'Replit', status: 'detect-only', support: 'cloud-only', dir: null, bin: null },
  { key: 'bolt', label: 'Bolt', status: 'detect-only', support: 'cloud-only', dir: null, bin: null },
  { key: 'v0', label: 'v0', status: 'detect-only', support: 'cloud-only', dir: null, bin: null },
];

// Merge, de-duped by key. peek/adapters.js's own entries win when a key
// collides (they may carry a real `collect` parser); EXTRA_HARNESSES only
// fills in keys peek doesn't already define.
const seen = new Set(BASE_HARNESSES.map((h) => h.key));
const HARNESSES = BASE_HARNESSES.concat(EXTRA_HARNESSES.filter((h) => !seen.has(h.key)));

// Which wire format a harness can be pointed at, and how. The gateway serves exactly
// two: POST /v1/messages (Anthropic) and POST /v1/chat/completions (OpenAI). Any other
// path falls through to a passthrough that forwards to the ANTHROPIC upstream, so a
// tool speaking OpenAI /v1/responses or Gemini generateContent cannot route — it would
// reach the wrong provider. `wire: null` means no local override exists at all.
// `how` is what the user sets; nothing here sets it for them. `source` says where the
// fact came from: 'docs' (the tool's own docs, read 2026-12-15), 'recall' (not checked
// against docs), 'unconfirmed' (the docs could not be reached). None of these rows has
// been run against the gateway with that tool's real client.
const ROUTES = {
  'claude-code': { wire: 'anthropic', how: 'env ANTHROPIC_BASE_URL', source: 'docs' },
  codex: { wire: 'openai-responses', how: 'config.toml model_providers.<id>.base_url; wire_api "responses" is the only supported value', source: 'docs' },
  gemini: { wire: 'gemini', how: 'GOOGLE_GEMINI_BASE_URL (Gemini API shape)', source: 'docs' },
  grok: { wire: null, how: 'unconfirmed: the Grok CLI docs page was not reachable on 2026-12-15', source: 'unconfirmed' },
  opencode: { wire: 'openai-chat', how: 'opencode.json providers.<id>.settings.baseURL (anthropic package speaks /v1/messages)', source: 'docs' },
  copilot: { wire: 'anthropic', how: 'COPILOT_PROVIDER_BASE_URL with COPILOT_PROVIDER_TYPE=anthropic (or openai)', source: 'docs' },
  pi: { wire: 'anthropic', how: 'models.json providers.<id>.baseUrl with api "anthropic-messages" (or "openai-completions")', source: 'docs' },
  cursor: { wire: null, how: 'OpenAI base-URL override is called from Cursor\'s servers, which cannot reach localhost', source: 'recall' },
  'cursor-agent': { wire: null, how: 'unconfirmed: cursor.com/docs/cli redirected off-site on 2026-12-15', source: 'unconfirmed' },
  windsurf: { wire: null, how: 'requests go to Codeium; no override known', source: 'recall' },
  continue: { wire: 'openai-chat', how: 'config.yaml models[].apiBase', source: 'docs' },
  aider: { wire: 'openai-chat', how: 'OPENAI_API_BASE with --model openai/<name>', source: 'docs' },
  zed: { wire: 'openai-chat', how: 'settings.json language_models.openai_compatible.<name>.api_url (or anthropic_compatible)', source: 'docs' },
  warp: { wire: null, how: 'requests go to Warp; no override known', source: 'recall' },
  cline: { wire: 'anthropic', how: 'Anthropic provider "Use custom base URL" (UI), or OpenAI Compatible "Base URL"', source: 'docs' },
  goose: { wire: null, how: 'unconfirmed: Goose provider docs returned 404 on 2026-12-15', source: 'unconfirmed' },
  'qwen-code': { wire: 'openai-chat', how: 'OPENAI_BASE_URL / --openai-base-url, or modelProviders.<p>[].baseUrl', source: 'docs' },
  amazonq: { wire: null, how: 'requests go to AWS; no override known', source: 'recall' },
  tabnine: { wire: null, how: 'requests go to Tabnine (self-hosted enterprise only)', source: 'recall' },
  cody: { wire: null, how: 'requests go to Sourcegraph (enterprise instance only)', source: 'recall' },
  replit: { wire: null, how: 'cloud product, no local client', source: 'recall' },
  bolt: { wire: null, how: 'cloud product, no local client', source: 'recall' },
  v0: { wire: null, how: 'cloud product, no local client', source: 'recall' },
};

// The two wire formats the gateway serves. cli/test/harness_coverage.test.js pins this
// against the gateway source, so a harness can never be listed as routable through an
// endpoint that does not exist.
const GATEWAY_WIRES = { anthropic: '/v1/messages', 'openai-chat': '/v1/chat/completions' };

function routeFor(key) {
  const r = ROUTES[key] || { wire: null, how: 'unknown' };
  return { ...r, gateway: r.wire ? !!GATEWAY_WIRES[r.wire] : false };
}

function expandHome(p) {
  if (!p) return p;
  if (p === '~') return os.homedir();
  if (p.startsWith('~/') || p.startsWith('~' + path.sep)) return path.join(os.homedir(), p.slice(2));
  return p;
}

// isInstalled() plus the extra candidate dirs. Cloud-only rows are never "installed".
function isDetected(def) {
  if (def.support === 'cloud-only') return false;
  try { if (isInstalled(def)) return true; } catch { /* fall through */ }
  for (const d of def.dirs || []) {
    try { if (fs.existsSync(expandHome(d))) return true; } catch { /* next */ }
  }
  return false;
}

// Read-only, fail-soft: every known harness definition plus whether it was
// found on this machine. Never throws — one def's check failing reports
// `installed: false` for just that entry, it never aborts detection for the rest.
function detectHarnesses() {
  const out = [];
  for (const def of HARNESSES) {
    let installed = false;
    try { installed = !!isDetected(def); } catch { installed = false; }
    out.push({
      key: def.key, label: def.label || def.key, status: def.status,
      support: def.support || 'local', installed, route: routeFor(def.key),
    });
  }
  return out;
}

module.exports = { HARNESSES, EXTRA_HARNESSES, ROUTES, GATEWAY_WIRES, routeFor, detectHarnesses, isDetected, isInstalled, historyDirFor };
