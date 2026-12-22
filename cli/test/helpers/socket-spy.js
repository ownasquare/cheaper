'use strict';
// A socket spy, loaded into a child node process with `NODE_OPTIONS=--require <this file>`.
//
// It RECORDS, never blocks: every TCP connect (net.Socket#connect, which http and https go through), every DNS lookup,
// every UDP send and every global fetch, one JSON line per attempt appended to the file named by
// CHEAPER_SOCKET_SPY_LOG. A test then asserts what a command did NOT open. Inert unless that variable is set, so
// requiring this file from the test runner (which runs every .js file in cli/test) changes nothing.
//
// A spy that cannot fail proves nothing, so cli/test/account-no-socket.test.js first drives it through a positive
// control for each hook (connect, http, dns, fetch, udp) and requires a record for each.

const LOG = process.env.CHEAPER_SOCKET_SPY_LOG;

if (LOG) {
  const fs = require('fs');
  const net = require('net');
  const dns = require('dns');
  const dgram = require('dgram');
  const record = (kind, detail) => {
    try { fs.appendFileSync(LOG, JSON.stringify(Object.assign({ kind, pid: process.pid, argv1: process.argv[1] || '' }, detail)) + '\n'); } catch (e) { /* the spy never breaks the process */ }
  };

  const origConnect = net.Socket.prototype.connect;
  net.Socket.prototype.connect = function (...args) {
    let o = args[0];
    if (Array.isArray(o)) o = o[0];
    const d = {};
    if (o && typeof o === 'object') { d.host = o.host || o.hostname || 'localhost'; d.port = o.port; if (o.path) d.path = o.path; }
    else if (typeof o === 'number' || (typeof o === 'string' && /^\d+$/.test(o))) { d.port = Number(o); d.host = typeof args[1] === 'string' ? args[1] : 'localhost'; }
    else if (typeof o === 'string') d.path = o;
    record('connect', d);
    return origConnect.apply(this, args);
  };

  for (const name of ['lookup', 'resolve', 'resolve4', 'resolve6']) {
    const orig = dns[name];
    if (typeof orig === 'function') dns[name] = function (host, ...rest) { record('dns', { fn: name, host: String(host) }); return orig.call(this, host, ...rest); };
  }
  if (dns.promises && typeof dns.promises.lookup === 'function') {
    const orig = dns.promises.lookup;
    dns.promises.lookup = function (host, ...rest) { record('dns', { fn: 'promises.lookup', host: String(host) }); return orig.call(this, host, ...rest); };
  }

  const origCreate = dgram.createSocket;
  dgram.createSocket = function (...args) {
    const s = origCreate.apply(this, args);
    const send = s.send;
    s.send = function (...a) { record('udp', {}); return send.apply(this, a); };
    return s;
  };

  if (typeof globalThis.fetch === 'function') {
    const origFetch = globalThis.fetch;
    globalThis.fetch = function (input, ...rest) {
      let url = '';
      try { url = typeof input === 'string' ? input : (input && input.url) || String(input); } catch (e) { url = ''; }
      record('fetch', { url: url.replace(/\?.*$/, '') });
      return origFetch.call(this, input, ...rest);
    };
  }
}

module.exports = { active: !!LOG };
