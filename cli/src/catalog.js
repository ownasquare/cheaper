'use strict';

const fs = require('fs');
const https = require('https');
const path = require('path');
const {
  BUNDLED_CATALOG,
  BUNDLED_CATALOG_AS_OF,
  CATALOG_MAX_BYTES,
  runtimeCatalogPath,
  validateCatalogDocument,
} = require('./peek/models');

const DEFAULT_CATALOG_URL =
  'https://raw.githubusercontent.com/ownasquare/cheaper/main/cli/assets/gateway/app/model_prices.json';
const REFRESH_INTERVAL_MS = 24 * 60 * 60 * 1000;
const RETRY_INTERVAL_MS = 60 * 60 * 1000;
const REQUEST_TIMEOUT_MS = 5000;

function statePath(env = process.env) {
  return path.join(path.dirname(runtimeCatalogPath(env)), 'refresh-state.json');
}

function readState(env = process.env) {
  try { return JSON.parse(fs.readFileSync(statePath(env), 'utf8')); }
  catch { return {}; }
}

function writeAtomic(file, data, mode = 0o600) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = file + '.tmp-' + process.pid + '-' + Date.now();
  try {
    fs.writeFileSync(tmp, data, { mode });
    fs.renameSync(tmp, file);
  } finally {
    try { fs.unlinkSync(tmp); }
    catch (error) { if (error.code !== 'ENOENT') throw error; }
  }
}

function writeState(next, env = process.env) {
  writeAtomic(statePath(env), JSON.stringify(next, null, 2) + '\n');
}

function downloadCatalog(url, redirects = 0) {
  return new Promise((resolve, reject) => {
    let parsed;
    try { parsed = new URL(url); }
    catch (error) { reject(new Error('invalid catalog URL: ' + error.message)); return; }
    if (parsed.protocol !== 'https:') {
      reject(new Error('catalog URL must use HTTPS'));
      return;
    }
    const req = https.get(parsed, {
      headers: { Accept: 'application/json', 'User-Agent': 'cheaper-catalog/' + require('../package.json').version },
    }, (res) => {
      if ([301, 302, 303, 307, 308].includes(res.statusCode) && res.headers.location) {
        res.resume();
        if (redirects >= 3) { reject(new Error('too many catalog redirects')); return; }
        const next = new URL(res.headers.location, parsed).toString();
        downloadCatalog(next, redirects + 1).then(resolve, reject);
        return;
      }
      if (res.statusCode < 200 || res.statusCode >= 300) {
        res.resume();
        reject(new Error('catalog server returned HTTP ' + res.statusCode));
        return;
      }
      const chunks = [];
      let size = 0;
      res.on('data', (chunk) => {
        size += chunk.length;
        if (size > CATALOG_MAX_BYTES) {
          req.destroy(new Error('catalog exceeds ' + CATALOG_MAX_BYTES + ' bytes'));
          return;
        }
        chunks.push(chunk);
      });
      res.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')));
    });
    req.setTimeout(REQUEST_TIMEOUT_MS, () => req.destroy(new Error('catalog request timed out')));
    req.on('error', reject);
  });
}

function parseCatalog(raw) {
  let doc;
  try { doc = JSON.parse(raw); }
  catch (error) { throw new Error('catalog is not valid JSON: ' + error.message); }
  const checked = validateCatalogDocument(doc);
  if (!checked.ok) throw new Error('catalog validation failed: ' + checked.errors.join('; '));
  if (doc.as_of < BUNDLED_CATALOG_AS_OF) {
    throw new Error('catalog ' + doc.as_of + ' is older than bundled floor ' + BUNDLED_CATALOG_AS_OF);
  }
  return doc;
}

function installDocument(raw, env = process.env) {
  const doc = parseCatalog(raw);
  const dest = runtimeCatalogPath(env);
  let current = null;
  let currentRaw = null;
  try {
    currentRaw = fs.readFileSync(dest, 'utf8');
    current = parseCatalog(currentRaw);
  }
  catch { current = null; }
  if (current && doc.as_of < current.as_of) {
    throw new Error('catalog ' + doc.as_of + ' is older than installed catalog ' + current.as_of);
  }
  const normalized = raw.endsWith('\n') ? raw : raw + '\n';
  if (current && doc.as_of === current.as_of && normalized === currentRaw) {
    return { changed: false, document: doc, path: dest };
  }
  if (current) writeAtomic(path.join(path.dirname(dest), 'last-good.json'), currentRaw);
  writeAtomic(dest, normalized);
  return { changed: true, document: doc, path: dest };
}

async function refresh(options = {}) {
  const env = options.env || process.env;
  const url = options.url || env.CHEAPER_CATALOG_URL || DEFAULT_CATALOG_URL;
  const fetcher = options.download || downloadCatalog;
  try {
    const result = installDocument(await fetcher(url), env);
    writeState({
      last_attempt_at: new Date().toISOString(),
      last_success_at: new Date().toISOString(),
      next_attempt_at: new Date(Date.now() + REFRESH_INTERVAL_MS).toISOString(),
      as_of: result.document.as_of,
      source: url,
      error: null,
    }, env);
    return result;
  } catch (error) {
    const previous = readState(env);
    writeState(Object.assign({}, previous, {
      last_attempt_at: new Date().toISOString(),
      next_attempt_at: new Date(Date.now() + RETRY_INTERVAL_MS).toISOString(),
      error: String(error && error.message || error),
    }), env);
    throw error;
  }
}

function status(env = process.env) {
  const file = runtimeCatalogPath(env);
  let installed = null;
  let error = null;
  try { installed = parseCatalog(fs.readFileSync(file, 'utf8')); }
  catch (err) { if (fs.existsSync(file)) error = String(err && err.message || err); }
  const models = installed ? installed.models : BUNDLED_CATALOG;
  const routingEligible = models.filter((entry) => entry.routingEligible === true).length;
  const quarantinedModels = models.filter((entry) => entry.routingEligible === false)
    .map((entry) => entry.id);
  return {
    path: file,
    source: installed ? 'runtime' : 'bundled',
    as_of: installed ? installed.as_of : BUNDLED_CATALOG_AS_OF,
    bundled_as_of: BUNDLED_CATALOG_AS_OF,
    valid: !error,
    error,
    model_count: models.length,
    routing_eligible_count: routingEligible,
    quarantined_count: models.length - routingEligible,
    quarantined_models: quarantinedModels,
    refresh: readState(env),
  };
}

async function run(argv, options = {}) {
  const args = [...argv];
  const subcommand = args.shift();
  let quiet = false;
  let json = false;
  let url = null;
  for (let i = 0; i < args.length; i++) {
    if (args[i] === '--quiet') { quiet = true; continue; }
    if (args[i] === '--json') { json = true; continue; }
    if (args[i] === '--url' && args[i + 1]) { url = args[++i]; continue; }
    console.error('Unknown catalog option: ' + args[i]);
    process.exitCode = 1;
    return;
  }
  if (subcommand === 'refresh') {
    const result = await refresh({ url, env: options.env, download: options.download });
    if (!quiet) console.log('Catalog ' + (result.changed ? 'updated' : 'already current')
      + ': ' + result.document.as_of + ' (' + result.path + ')');
    return;
  }
  if (subcommand === 'status') {
    const current = status(options.env || process.env);
    if (json) console.log(JSON.stringify(current, null, 2));
    else {
      console.log('Catalog: ' + current.source + ' ' + current.as_of);
      console.log('Models: ' + current.model_count + ' (' + current.routing_eligible_count
        + ' approved for automatic routing, ' + current.quarantined_count + ' quarantined)');
      if (current.quarantined_models.length) {
        console.log('Quarantined: ' + current.quarantined_models.join(', '));
      }
      console.log('Path: ' + current.path);
      if (current.error) console.log('Last runtime error: ' + current.error);
    }
    return;
  }
  console.error('usage: cheaper catalog refresh [--url URL] | status [--json]');
  process.exitCode = 1;
}

module.exports = {
  DEFAULT_CATALOG_URL, REFRESH_INTERVAL_MS, REQUEST_TIMEOUT_MS,
  statePath, readState, parseCatalog, installDocument, downloadCatalog,
  refresh, status, run,
};
