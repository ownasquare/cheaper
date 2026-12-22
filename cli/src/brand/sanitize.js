'use strict';
// Strict SVG intake for brand marks. A mark is DATA, never markup: this module parses a
// logo file with a deliberately tiny grammar and returns only validated numbers and path
// strings. Nothing the file says is ever copied through as markup, so a hostile or merely
// sloppy file cannot smuggle a script, a style, an external reference or an id into a page.
//
// Grammar accepted (anything else throws, naming the reason):
//   <svg xmlns viewBox [fill=currentColor] [fill-rule] [width] [height] [style] [role] [class-free]>
//     [<title>plain text</title>]
//     <path d="..." [fill=currentColor] [fill-rule] [clip-rule] />   (one or more)
//   </svg>
// No comments, no DOCTYPE, no entities, no processing instruction other than a leading
// <?xml ...?>, no other element (script, style, foreignObject, image, use, mask, clipPath,
// defs, gradients, filters, g), no id/class/href/xlink/on* attribute, no url(), no data:.
//
// `parseMark` is the intake direction (it drops presentational noise such as width, height
// and style, the way the logo packs ship them). `parseCanonical` is the compile direction:
// the committed marks/<id>.svg files are already canonical, and it refuses anything that
// intake would have had to clean up.

const MAX_BYTES = 8192; // per mark file, the design's cap
const MAX_D = 6000; // one path's data
const MAX_PATHS = 12;
const SVG_NS = 'http://www.w3.org/2000/svg';
const PATH_RE = /^[MmLlHhVvCcSsQqTtAaZz0-9eE.,+\- \t\r\n]*$/;
const TITLE_RE = /^[A-Za-z0-9 .+_()-]{1,40}$/;
const VIEWBOX_RE = /^\s*(-?\d+(?:\.\d+)?)[\s,]+(-?\d+(?:\.\d+)?)[\s,]+(\d+(?:\.\d+)?)[\s,]+(\d+(?:\.\d+)?)\s*$/;

class MarkError extends Error {
  constructor(msg) { super(msg); this.name = 'MarkError'; }
}
const fail = (msg) => { throw new MarkError(msg); };

function parseAttrs(src, where) {
  const attrs = {};
  const re = /([A-Za-z_:][\w:.-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')/g;
  let rest = src;
  let m;
  while ((m = re.exec(src)) !== null) {
    const name = m[1];
    const val = m[2] !== undefined ? m[2] : m[3];
    if (Object.prototype.hasOwnProperty.call(attrs, name)) fail(`${where}: duplicate attribute ${name}`);
    attrs[name] = val;
    rest = rest.replace(m[0], ' ');
  }
  if (rest.replace(/\//g, ' ').trim() !== '') fail(`${where}: unparsable attribute text`);
  return attrs;
}

function tokenise(text) {
  if (typeof text !== 'string') fail('not text');
  if (Buffer.byteLength(text, 'utf8') > MAX_BYTES) fail(`larger than ${MAX_BYTES} bytes`);
  if (/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(text)) fail('control character');
  let body = text.replace(/^\uFEFF/, '').trim();
  if (/<!DOCTYPE|<!ENTITY|<!\[CDATA\[|<!--/i.test(body)) fail('DOCTYPE, entity, CDATA or comment');
  if (/&[#A-Za-z]/.test(body)) fail('entity reference');
  const decl = /^<\?xml[^>]*\?>\s*/.exec(body);
  if (decl) body = body.slice(decl[0].length);
  if (/<\?/.test(body)) fail('processing instruction');
  if (/javascript:|data:|url\s*\(|@import|xlink:|\son\w+\s*=/i.test(body)) fail('script, data, url(), import or event-handler text');
  const tokens = [];
  const re = /<(\/?)([A-Za-z][\w:-]*)([^<>]*?)(\/?)>|([^<]+)/g;
  let last = 0;
  let m;
  while ((m = re.exec(body)) !== null) {
    if (m.index !== last) fail('stray markup');
    last = re.lastIndex;
    if (m[5] !== undefined) { if (m[5].trim() !== '') tokens.push({ t: 'text', v: m[5].trim() }); continue; }
    tokens.push({ t: m[1] ? 'close' : (m[4] ? 'selfclose' : 'open'), name: m[2], attrs: m[1] ? '' : m[3] });
  }
  if (last !== body.length) fail('stray markup');
  return tokens;
}

function checkViewBox(v) {
  const m = VIEWBOX_RE.exec(v || '');
  if (!m) fail('missing or malformed viewBox');
  const nums = [m[1], m[2], m[3], m[4]].map(Number);
  if (nums[2] <= 0 || nums[3] <= 0 || nums.some((n) => !Number.isFinite(n) || Math.abs(n) > 1000)) fail('viewBox out of range');
  return nums.join(' ');
}

const RULES = new Set(['evenodd', 'nonzero']);

function walk(text, { intake }) {
  const tokens = tokenise(text);
  if (!tokens.length || tokens[0].t !== 'open' || tokens[0].name !== 'svg') fail('root element must be <svg>');
  const rootAttrs = parseAttrs(tokens[0].attrs, 'svg');
  const out = { viewBox: null, evenodd: false, title: null, paths: [] };
  const okRoot = ['xmlns', 'viewBox', 'fill', 'fill-rule', 'clip-rule'];
  const dropRoot = ['width', 'height', 'style', 'role', 'aria-hidden', 'focusable', 'version'];
  for (const k of Object.keys(rootAttrs)) {
    if (okRoot.includes(k)) continue;
    if (intake && dropRoot.includes(k)) continue;
    fail(`svg attribute not allowed: ${k}`);
  }
  if (rootAttrs.xmlns !== undefined && rootAttrs.xmlns !== SVG_NS) fail('svg xmlns is not the SVG namespace');
  if (!intake && rootAttrs.xmlns !== SVG_NS) fail('svg xmlns missing');
  if (rootAttrs.fill !== undefined && rootAttrs.fill !== 'currentColor') fail('svg fill must be currentColor');
  if (rootAttrs['fill-rule'] !== undefined && !RULES.has(rootAttrs['fill-rule'])) fail('bad fill-rule');
  if (rootAttrs['clip-rule'] !== undefined && !RULES.has(rootAttrs['clip-rule'])) fail('bad clip-rule');
  out.viewBox = checkViewBox(rootAttrs.viewBox);
  out.evenodd = rootAttrs['fill-rule'] === 'evenodd';
  let i = 1;
  let closed = false;
  for (; i < tokens.length; i++) {
    const tk = tokens[i];
    if (tk.t === 'close' && tk.name === 'svg') { closed = true; i++; break; }
    if (tk.t === 'open' && tk.name === 'title') {
      if (out.title !== null) fail('more than one <title>');
      const body = tokens[i + 1];
      const end = tokens[i + 2];
      if (!body || body.t !== 'text' || !end || end.t !== 'close' || end.name !== 'title') fail('<title> must hold plain text only');
      if (!TITLE_RE.test(body.v)) fail('title text not plain');
      out.title = body.v;
      i += 2;
      continue;
    }
    if ((tk.t === 'selfclose' || tk.t === 'open') && tk.name === 'path') {
      if (tk.t === 'open') {
        const nx = tokens[i + 1];
        if (!nx || nx.t !== 'close' || nx.name !== 'path') fail('<path> must be empty');
        i += 1;
      }
      const a = parseAttrs(tk.attrs, 'path');
      for (const k of Object.keys(a)) if (!['d', 'fill', 'fill-rule', 'clip-rule'].includes(k)) fail(`path attribute not allowed: ${k}`);
      if (typeof a.d !== 'string' || !a.d.trim()) fail('path without data');
      if (a.d.length > MAX_D) fail('path data too long');
      if (!PATH_RE.test(a.d)) fail('path data has characters outside the path grammar');
      if (a.fill !== undefined && a.fill !== 'currentColor') fail('path fill must be currentColor');
      if (a['fill-rule'] !== undefined && !RULES.has(a['fill-rule'])) fail('bad fill-rule');
      out.paths.push(a.d.replace(/\s+/g, ' ').trim());
      continue;
    }
    if (tk.t === 'text') fail('text outside <title>');
    fail(`element not allowed: <${tk.name}>`);
  }
  if (!closed) fail('svg not closed');
  if (i !== tokens.length) fail('content after </svg>');
  if (!out.paths.length) fail('no <path>');
  if (out.paths.length > MAX_PATHS) fail('too many paths');
  return out;
}

const parseMark = (text) => walk(text, { intake: true });
const parseCanonical = (text) => walk(text, { intake: false });

// The canonical file text: what is committed under marks/<id>.svg. Deterministic, so a hash
// of it is the mark's identity.
function toCanonical(m) {
  const paths = m.paths.map((d) => `<path d="${d}"/>`).join('');
  const title = m.title ? `<title>${m.title}</title>` : '';
  return `<svg xmlns="${SVG_NS}" viewBox="${m.viewBox}" fill="currentColor"${m.evenodd ? ' fill-rule="evenodd"' : ''}>${title}${paths}</svg>\n`;
}

// The wire form a page draws: numbers and path strings only, no markup.
function toWire(m) {
  const w = { vb: m.viewBox, d: m.paths };
  if (m.evenodd) w.eo = 1;
  return w;
}

module.exports = { parseMark, parseCanonical, toCanonical, toWire, MarkError, MAX_BYTES, PATH_RE };
