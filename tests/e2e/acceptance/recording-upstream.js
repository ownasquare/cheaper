'use strict';
// A stand-in for api.anthropic.com that is ALSO the acceptance test's ground truth.
//
// The existing tests/e2e/mock-anthropic-upstream.js answers every call with 3 input and 2
// output tokens. That is $0.000065 at the top tier, which the dashboard's money() renders
// as "$0.00" -- so a "the same numbers render" assertion against it would pass over
// nothing. It is left untouched (the visual baselines depend on it); this one is separate.
//
// What it does differently:
//   * the usage it returns is read from a marker the TEST put in the prompt
//     ("E2E-USAGE in=<n> out=<n>"), so every call's token counts are chosen by the test,
//     not by the product under test;
//   * it records, per call, the model it actually RECEIVED -- i.e. what Cheaper served
//     after routing -- plus the usage it returned and the x-session-id it saw. The test
//     prices those records from model_prices.json itself and compares the gateway's
//     figures against that. Nothing the gateway reports is used to compute the expected
//     values.
//
// It never contacts the network and never sees a real credential: the test sends a fake
// x-api-key, and this server ignores it.

const http = require('http');
const fs = require('fs');

const PORT = Number(process.env.E2E_UPSTREAM_PORT || 0);
const LOG = process.env.E2E_UPSTREAM_LOG;
if (!LOG) { console.error('recording-upstream: E2E_UPSTREAM_LOG is required'); process.exit(2); }

const USAGE_RE = /E2E-USAGE in=(\d+) out=(\d+)/;

function textOf(body) {
  const parts = [];
  for (const m of (body && body.messages) || []) {
    if (typeof m.content === 'string') parts.push(m.content);
    else for (const c of m.content || []) if (c && typeof c.text === 'string') parts.push(c.text);
  }
  return parts.join('\n');
}

const server = http.createServer((req, res) => {
  let raw = '';
  req.on('data', (d) => { raw += d; });
  req.on('end', () => {
    // The gateway's front door asks the provider `GET /api/hello` (no login) when it starts, to
    // check the provider can be reached directly and not only through itself (cli/src/front_door.js
    // cannotServe; cli/test/front_door.test.js expects exactly two). That is the product's own
    // handshake, not routed traffic, so it is answered and recorded as `handshake`. Anything else
    // that is not a POST to /v1/messages is still `unexpected`.
    if (req.method === 'GET' && req.url === '/api/hello') {
      fs.appendFileSync(LOG, JSON.stringify({ handshake: true, method: req.method, url: req.url }) + '\n');
      res.writeHead(200, { 'content-type': 'application/json' }).end('{}');
      return;
    }
    if (req.method !== 'POST' || !req.url.startsWith('/v1/messages')) {
      fs.appendFileSync(LOG, JSON.stringify({ unexpected: true, method: req.method, url: req.url }) + '\n');
      res.writeHead(404, { 'content-type': 'application/json' }).end('{}');
      return;
    }
    let body = {};
    try { body = JSON.parse(raw); } catch { /* recorded as model:null below */ }
    const m = USAGE_RE.exec(textOf(body));
    const usage = m
      ? { input_tokens: Number(m[1]), output_tokens: Number(m[2]) }
      : { input_tokens: 0, output_tokens: 0 };
    fs.appendFileSync(LOG, JSON.stringify({
      received_model: body.model || null,
      usage,
      session: req.headers['x-session-id'] || null,
      marker: !!m,
    }) + '\n');
    res.writeHead(200, {
      'content-type': 'application/json',
      'anthropic-request-id': 'e2e-req-' + Date.now() + '-' + Math.random().toString(36).slice(2),
    });
    res.end(JSON.stringify({
      id: 'msg_e2e_' + Date.now(),
      type: 'message',
      role: 'assistant',
      model: body.model || 'unknown',
      content: [{ type: 'text', text: 'acceptance-test fixture response' }],
      stop_reason: 'end_turn',
      usage,
    }));
  });
});

server.listen(PORT, '127.0.0.1', () => {
  // The parent reads this line to learn the port it was given.
  process.stdout.write('LISTENING ' + server.address().port + '\n');
});
