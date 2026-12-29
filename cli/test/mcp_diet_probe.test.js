'use strict';
// The reader of the probe's init event and its comparison (spec 015 T001). Recorded, invented events only.

const test = require('node:test');
const assert = require('node:assert');
const { readInit, compare } = require('../../scripts/mcp_diet_probe');

const init = (tools, servers) => JSON.stringify({ type: 'system', subtype: 'init', tools: ['Read', ...tools], mcp_servers: servers });
const PREFIX = 'mcp__parcel-tracker__';
const read = (text, started) => Object.assign(readInit(text), { started });
const base = () => read(init([PREFIX + 'find_parcel'], [{ name: 'parcel-tracker', status: 'connected' }]), true);

test('a server still listed with its tools gone, and one gone altogether', () => {
  const denied = read('{"type":"system","subtype":"hook"}\n' + init([], [{ name: 'parcel-tracker', status: 'connected' }]), true);
  assert.deepEqual(compare(base(), denied, PREFIX, 'parcel-tracker'), { tools: 'yes', listed: 'no', connection: 'no' });
  const gone = read(init([], []), false);
  assert.deepEqual(compare(base(), gone, PREFIX, 'parcel-tracker'), { tools: 'yes', listed: 'yes', connection: 'yes' });
});

test('no init event, or a baseline without the tool, is not measured and never gone', () => {
  const none = read('{"type":"result"}\nnot json\n', false);
  assert.equal(none.measured, false);
  for (const [a, b] of [[base(), none], [read(init([], []), false), read(init([], []), false)]]) {
    assert.deepEqual(compare(a, b, PREFIX, 'parcel-tracker'), { tools: 'not measured', listed: 'not measured', connection: 'not measured' });
  }
});
