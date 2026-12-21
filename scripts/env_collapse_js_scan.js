// Measurement only. node --expose-internals scripts/env_collapse_js_scan.js FILE...  (Node's bundled acorn; no dependency is added.)
// Per DISTINCT function: the most reads of one process.env name, and whether it also writes or lets process.env escape.
const acorn = require('internal/deps/acorn/acorn/dist/acorn');
const fs = require('fs'), crypto = require('crypto');
const FN = new Set(['FunctionDeclaration', 'FunctionExpression', 'ArrowFunctionExpression']);
const sha = s => crypto.createHash('sha1').update(s).digest('hex');
const isEnv = n => n && n.type === 'MemberExpression' && !n.computed && n.object.type === 'Identifier' &&
  n.object.name === 'process' && n.property.name === 'env';
function envName(n) {
  if (n.type !== 'MemberExpression' || !isEnv(n.object)) return null;
  if (!n.computed && n.property.type === 'Identifier') return n.property.name;
  if (n.computed && n.property.type === 'Literal' && typeof n.property.value === 'string') return n.property.value;
  return '<dynamic>';
}
const out = { files: 0, failed: 0, functions: 0, readsHist: {}, eligibleHist: {}, big: [] };
const seen = new Set(), fnSeen = new Set();
for (const f of process.argv.slice(2)) {
  const code = fs.readFileSync(f, 'utf8');
  const h = sha(code);
  if (seen.has(h)) continue;
  seen.add(h); out.files++;
  let ast = null;
  for (const sourceType of ['module', 'script']) {
    try { ast = acorn.parse(code, { ecmaVersion: 'latest', sourceType, allowHashBang: true, allowReturnOutsideFunction: true, allowAwaitOutsideFunction: true, locations: true }); break; } catch (e) { ast = null; }
  }
  if (!ast) { out.failed++; continue; }
  const visit = (node, parent, st) => {
    if (!node || typeof node.type !== 'string') return;
    if (FN.has(node.type)) {
      const sub = { reads: new Map(), writes: 0, escapes: 0 };
      for (const k of Object.keys(node)) kids(node[k], node, sub);
      const key = sha(code.slice(node.start, node.end));
      if (fnSeen.has(key)) return;
      fnSeen.add(key); out.functions++;
      const mx = Math.max(0, ...sub.reads.values());
      out.readsHist[Math.min(mx, 5)] = (out.readsHist[Math.min(mx, 5)] || 0) + 1;
      const elig = mx >= 3 && !sub.writes && !sub.escapes;
      if (mx >= 3) out.eligibleHist[elig ? 'clean' : (sub.writes ? 'writes' : 'escapes')] = (out.eligibleHist[elig ? 'clean' : (sub.writes ? 'writes' : 'escapes')] || 0) + 1;
      if (elig) out.big.push(`${f.split('/').pop()}:${node.loc.start.line} reads=${mx}`);
      return;
    }
    if (isEnv(node) && !(parent && parent.type === 'MemberExpression' && parent.object === node)) st.escapes++;
    const nm = envName(node);
    if (nm !== null) {
      const write = parent && ((parent.type === 'AssignmentExpression' && parent.left === node) || parent.type === 'UpdateExpression' ||
        (parent.type === 'UnaryExpression' && parent.operator === 'delete'));
      if (write) st.writes++; else st.reads.set(nm, (st.reads.get(nm) || 0) + 1);
    }
    for (const k of Object.keys(node)) kids(node[k], node, st);
  };
  const kids = (v, parent, st) => {
    if (Array.isArray(v)) v.forEach(x => kids(x, parent, st));
    else if (v && typeof v.type === 'string') visit(v, parent, st);
  };
  visit(ast, null, { reads: new Map(), writes: 0, escapes: 0 });
}
console.log(JSON.stringify(out));
