// A GIF's own Formula (docs/guide/gif-formulas.md): a Formula that belongs
// to one GIF and is drawn over it wherever it plays, in step with it. For the
// user it is still a GIF, with a small ƒ mark; the Formula is two files found
// from the GIF's name (opendmd_core::layout::gif_formula): `/gifs/A/x.gif` has
// `/formulas/gifs/A/x.psi` and its compiled `.psb`. The panel's move and
// delete carry them. Imported by the Library, the playlist editor, Now (only
// when the panel draws one) and Formulas.
//
// Here: which GIFs have one (one listing of /formulas/gifs a session), their
// text, writes (both files) and removal, the previews drawn in step with the
// GIF (pkg-psi over the main module's Preview, `setOver`), the Library's Add
// a Formula… picker, and the one-file Download: the Formula's text inside the
// GIF in an `OPENDMD1PSI` application extension, which the panel never reads
// and Add GIFs takes out again.

import { app, listOr } from './state.js';
import { load as wasm } from './wasm.js';
import { h, emit, toast, label, store } from './util.js';
import { compiler, hasCompiler, program, abi, Q, MAX_SRC } from './psikit.js';

export const DIR = '/formulas/gifs';
const lc = (s) => s.toLowerCase();
// The rule, both ways (opendmd_core::layout::gif_formula / formula_gif): a
// `.gif` anywhere under /gifs (the first folder in any case), no empty, `.`
// or `..` part; null for anything else.
export function psiOf(g) {
  const m = /^\/?gifs\/(.+)$/i.exec(g || '');
  const rest = m?.[1];
  if (!rest || !/.\.gif$/i.test(rest.slice(rest.lastIndexOf('/') + 1)) || rest.split('/').some((p) => !p || p == '.' || p == '..')) return null;
  return `${DIR}/${rest.slice(0, -4)}.psi`;
}
const psbOf = (g) => psiOf(g).slice(0, -4) + '.psb';
const gifOf = (f) => '/gifs' + f.slice(DIR.length, -4) + '.gif';
// A GIF's title, as the Library lists it.
export const title = (g) => label(app.wasm.parsePath(g));
// A Formula's name, from its `name` line (no compile), or ''.
export const nameIn = (src) => /^\s*name\s+"([^"\n]*)"/m.exec(src || '')?.[1] || '';

// --- Which GIFs have one ----------------------------------------------------

// lc(GIF path) -> the GIF's path as its Formula's file names it; null until listed.
let known = null, listing = null;
const texts = new Map();
export const has = (g) => !!known?.has(lc(g));
// Its text if it has been read.
export const cached = (g) => texts.get(lc(g));
export const list = () => (known ? [...known.values()] : []);
// As the panel walks it at a start (card_formulas.rs): the files in
// /formulas/gifs and its folders, 4 deep, 64 folders, none whose name starts
// with a dot. Listed once a session (`fresh`: again); `emit('gifpsi')` when it changes.
export function load(fresh) {
  if (known && !fresh) return Promise.resolve(list());
  return (listing ??= (async () => {
    const m = new Map();
    // (Asked first: a listing of a folder that isn't there is a 404.)
    // (In the panel's order, card_formulas::gif_pass: a stack, each folder's folders on top.)
    const todo = (await app.src.stat(DIR).catch(() => null))?.exists ? [[DIR, 0]] : [];
    let walked = 0;
    while (todo.length) {
      const [d, depth] = todo.pop(), fs = await listOr(d);
      walked++;
      if (depth < 4 && walked + todo.length < 64) todo.push(...fs.filter((f) => f.dir && f.name[0] != '.').map((f) => [`${d}/${f.name}`, depth + 1]));
      for (const f of fs) if (!f.dir && /.\.psi$/i.test(f.name)) { const g = gifOf(`${d}/${f.name}`); m.set(lc(g), g); }
    }
    known = m;
    emit('gifpsi');
    // (The panel compiles these only at a start: any it couldn't are written here.)
    // (Not awaited: the list is ready meanwhile.)
    if (app.status?.card_formulas?.gifs?.unprepared) prepare().catch(() => {});
    return list();
  })().finally(() => { listing = null; }));
}

// Its text (kept), or null when it has none (a 404); a failed read throws.
export async function read(g) {
  if (texts.has(lc(g))) return texts.get(lc(g));
  const t = await app.src.readText(psiOf(g));
  if (typeof t == 'string') texts.set(lc(g), t);
  return typeof t == 'string' ? t : null;
}

// --- Writing ----------------------------------------------------------------

// pkg-psi, an instance of its own (`k`: the text it holds compiled).
let M = null, gen = 0;
export const psi = () => (M ??= wasm('pkg-psi', 'gif' + gen).then(([m, x]) => {
  const P = { ...m, mem: x.memory, k: null };
  if (!hasCompiler()) compiler(P);
  return P;
}).catch((e) => { M = null; throw e; }));
const otherVersion = () => app.status?.psi_abi != null && app.status.psi_abi !== abi();
const full = () => { const x = app.status?.card_formulas?.gifs; return !!x && (x.full || x.known >= 256); };

// Both files: the text, then the panel's compiled form of it. The text is
// the Formula: once it is written, the GIF has it; a compiled file that
// couldn't be written is made by the panel at its next start.
export async function write(g, src) {
  await psi();
  if (otherVersion()) throw new Error('this page is a different version from the panel: reload it, then save again');
  const b = program(src);
  if (!b.length) throw new Error('it doesn’t work yet');
  const was = has(g);
  await app.src.writeFile(psiOf(g), src);
  texts.set(lc(g), src);
  (known ??= new Map()).set(lc(g), g);
  emit('gifpsi');
  try { await app.src.writeFile(psbOf(g), new Blob([b])); } catch {
    await app.src.deleteFile(psbOf(g)).catch(() => {});
    toast(`“${title(g)}”’s Formula is saved; the panel gets it ready the next time it starts`, 'bad');
  }
  // (The panel keeps a list of the GIFs with one, and it has room for so many.)
  if (!was && full()) toast(`The panel already plays as many GIFs’ Formulas as it has room for: “${title(g)}”’s is kept, but plays only once another GIF’s is removed and this one saved again`, 'bad');
}

// Both files gone (the compiled one first: never a compiled one left alone).
export async function remove(g) {
  for (const f of [psbOf(g), psiOf(g)]) await app.src.deleteFile(f).catch((e) => { if (e?.status !== 404) throw e; });
  texts.delete(lc(g));
  known?.delete(lc(g));
  emit('gifpsi');
}

// GIFs moved or deleted (js/refs.js awaits this, with the panel's word on
// each, `formula`): `moved` (the files went with it), `removed`, `none`
// (it had none: one at the new name is a Formula left by a GIF deleted
// elsewhere, and is not this GIF's: removed), or `left` (the panel was busy
// with it: moved here, the text first, compiled again if it can be). What
// is known follows; the editor's draft too (`gifsmoved`).
export async function follow(done) {
  await load().catch(() => {});
  for (const p of done) {
    const src = texts.get(lc(p.from)), how = p.formula ?? (has(p.from) ? 'left' : 'none');
    try {
      if (how == 'left') {
        // (Only the case changed: the same file on the card, nothing to move.)
        if (p.to && lc(p.to) == lc(p.from)) {
          known?.delete(lc(p.from));
          known?.set(lc(p.to), p.to);
          continue;
        }
        const t = src ?? await app.src.readText(psiOf(p.from));
        if (t != null && p.to) {
          await app.src.writeFile(psiOf(p.to), t);
          const b = await psi().then(() => (otherVersion() ? [] : program(t)), () => []);
          if (b.length) await app.src.writeFile(psbOf(p.to), new Blob([b])).catch(() => {});
          known?.set(lc(p.to), p.to);
          texts.set(lc(p.to), t);
        }
        await remove(p.from);
      } else if (how == 'moved') {
        known?.delete(lc(p.from));
        texts.delete(lc(p.from));
        if (p.to) { known?.set(lc(p.to), p.to); if (src != null) texts.set(lc(p.to), src); }
      } else {
        known?.delete(lc(p.from));
        texts.delete(lc(p.from));
        if (p.to && has(p.to)) await remove(p.to);
      }
    } catch (e) { toast(`“${title(p.to || p.from)}” lost its Formula on the way: ${e.message || e}`, 'bad'); }
  }
  // (A draft kept in this browser for a GIF that moved: it follows, or loses its GIF.)
  const d = store.get('psi.draft', null), p = d?.gif && done.find((x) => lc(x.from) == lc(d.gif));
  if (p) store.set('psi.draft', p.to ? { ...d, gif: p.to, hk: 'G' + lc(p.to) } : { ...d, gif: undefined, hk: undefined });
  emit('gifsmoved', done);
  emit('gifpsi');
}
// A GIF just added (Add GIFs): a Formula already at its name belongs to a
// GIF deleted elsewhere, not to this one.
export async function adopt(g) {
  await load().catch(() => {});
  if (has(g)) await remove(g).catch(() => {});
}

// The compiled files the panel couldn't make (it compiles only at a start,
// and only with room): those missing or not of the text as it is written, once
// for each start of the panel (this browser's tab remembers).
async function prepare() {
  const s = app.status, key = `odmd.gifprep.${s?.id}.${Math.round((Date.now() / 1000 - (s?.uptime_secs || 0)) / 600)}`;
  try {
    if (!app.device || sessionStorage.getItem(key)) return;
    sessionStorage.setItem(key, 1);
    await psi();
    if (otherVersion()) return;
    for (const g of list()) {
      // (Compiled here; written when the panel's differs: missing, of another
      // version, or of a text since changed. Never an empty one.)
      const t = await read(g).catch(() => null), c = t ? program(t) : [];
      if (!c.length) continue;
      // (Asked first: reading one that isn't there is a 404.)
      const b = (await app.src.stat(psbOf(g)).catch(() => null))?.exists ? await app.src.readBytes(psbOf(g)).catch(() => null) : null;
      if (b && b.length == c.length && b.every((x, i) => x === c[i])) continue;
      await app.src.writeFile(psbOf(g), new Blob([c])).catch(() => {});
    }
  } catch { try { sessionStorage.removeItem(key); } catch {} }
}

// --- Its mark ----------------------------------------------------------------

export const mark = () => h('span.gfx', { title: 'Has a Formula of its own', 'aria-label': 'Has a Formula' }, 'ƒ');

// --- Drawn in step with the GIF ----------------------------------------------

// The frames' delays in ms, as the player times them (0 or none: 100 ms;
// floored at 20), from the GIF's own blocks.
export function delays(b) {
  const out = [];
  let d = null;
  walk(b, (t, s) => {
    if (t == 0x21 && b[s + 1] == 0xf9) d = b[s + 4] | (b[s + 5] << 8);
    else if (t == 0x2c) { out.push(!d ? 100 : Math.max(20, d * 10)); d = null; }
  });
  return out;
}
// Each block after the header: fn(type, start, end) (0x21 an extension,
// 0x2c an image); false when the bytes are not a GIF.
function walk(b, fn) {
  if (b.length < 13 || b[0] != 0x47 || b[1] != 0x49 || b[2] != 0x46) return false;
  let i = 13 + (b[10] & 0x80 ? 3 << ((b[10] & 7) + 1) : 0);
  while (i < b.length && b[i] != 0x3b) {
    const s = i, t = b[i];
    if (t == 0x21) i += 2;
    else if (t == 0x2c) i += 11 + (b[i + 9] & 0x80 ? 3 << ((b[i + 9] & 7) + 1) : 0);
    else return false;
    while (i < b.length && b[i]) i += b[i] + 1;
    fn(t, s, ++i);
  }
  return true;
}

// Where a GIF of frames `d` (delays, ms) is at `pos` ms since its first frame
// went up, as the panel tells the GIF's own Formula (fx_psi.rs gif_clock): the
// frame on screen and its start, the loops so far, and `t`, the frame's start
// plus its time up on the Formula's 20 ms grid (held to the frame's delay).
export function clock(d, pos) {
  const n = d.length, T = d.reduce((a, x) => a + x, 0) || 1;
  const laps = Math.floor(pos / T);
  let s = laps * T, k = 0;
  while (k < n - 1 && s + d[k] <= pos) s += d[k++];
  const into = Math.min(d[k] || 0, Math.floor((pos - s) / 20) * 20);
  return { k, laps, s, into, t: s + into, was: k ? k - 1 : laps ? n - 1 : 0, T };
}
// Draws the Formula `P` holds over `rgb` (the GIF's frame, 128 × 32 RGB) at
// `c` (clock()), in place; its cues (`cue strike = 4, 12`) as the panel holds
// them there in a GIF of delays `d` (a Uint32Array).
export function drawOver(P, rgb, c, d) {
  const now = new Date();
  new Uint8Array(P.mem.buffer, P.under(), 12288).set(rgb);
  P.gifAt(c.k, c.t - c.laps * c.T, c.laps, c.into, c.was);
  if (d) P.cuesAt(d, c.t);
  P.frameOver(c.t, now.getHours(), now.getMinutes(), now.getSeconds(), Q(), Q(), Q());
  rgb.set(new Uint8Array(P.mem.buffer, P.pixels(), 12288));
}

// The Formula of GIF `g` drawn over a PanelPreview playing it (`bytes`, what
// it loaded), in step: the preview's own position each frame. Resolves to
// stop(), or null when it has none, it doesn't compile, or another was
// asked for on that preview since (the last one asked for is drawn;
// `pv.gfx`: the one asked for, `pv.gfxOn`: the one drawing).
export async function over(pv, g, bytes, src) {
  const me = {};
  pv.gfx = me;
  src ??= await read(g);
  const P = await psi(), d = Uint32Array.from(delays(bytes));
  if (pv.gfx !== me || !src || !d.length || !P.compile(src)) return null;
  P.k = src;
  const ds = pv.canvas.dataset;
  let on = true;
  // (`pos`: where the frame being drawn is in the file.)
  pv.p.setOver((rgb, pos) => {
    if (!on) return;
    try {
      // (One instance: anything compiled since puts this one back.)
      if (P.k !== src) { if (!P.compile(src)) throw 0; P.k = src; }
      const c = clock(d, Math.max(0, pos || 0)), inp = rgb.slice();
      drawOver(P, rgb, c, d);
      // (For tools/web-smoke.py: the frame, what was under it, what was drawn.)
      ds.gfx = -~ds.gfx;
      pv.canvas._gfx = { c, inp, out: rgb.slice() };
    } catch { on = false; queueMicrotask(stop); M = null; gen++; }
  });
  ds.gfx = 0;
  pv.gfxOn = me;
  // (Only its own: one installed since has the preview now.)
  const stop = () => { on = false; if (pv.gfxOn !== me) return; pv.gfxOn = null; pv.p.setOver(undefined); P.worldReset(); delete ds.gfx; };
  return stop;
}

// --- One file for sharing ------------------------------------------------------

const ID = [...'OPENDMD1PSI'].map((c) => c.charCodeAt(0));
const isOurs = (b, s) => b[s + 1] == 0xff && b[s + 2] == 11 && ID.every((c, i) => b[s + 3 + i] == c);
// The GIF with its Formula's text in it, before the first frame (any such
// block it had taken out first).
export function wrap(b, src) {
  b = unwrap(b)?.gif || b;
  const t = new TextEncoder().encode(src), blk = [0x21, 0xff, 11, ...ID];
  for (let i = 0; i < t.length; i += 255) { const n = Math.min(255, t.length - i); blk.push(n, ...t.subarray(i, i + n)); }
  blk.push(0);
  const at = 13 + (b[10] & 0x80 ? 3 << ((b[10] & 7) + 1) : 0), out = new Uint8Array(b.length + blk.length);
  out.set(b.subarray(0, at));
  out.set(blk, at);
  out.set(b.subarray(at), at + blk.length);
  return out;
}
// {gif: the bytes without the block, src: its text}, or null when it has none.
export function unwrap(b) {
  let at = null;
  walk(b, (t, s, e) => { if (t == 0x21 && !at && isOurs(b, s)) at = [s, e]; });
  if (!at) return null;
  // (No more than a Formula can be: the compiler's own limit.)
  const t = new Uint8Array(Math.min(at[1] - at[0], MAX_SRC * 4));
  let n = 0;
  for (let i = at[0] + 14; b[i] && n + b[i] <= t.length; i += b[i] + 1) { t.set(b.subarray(i + 1, i + 1 + b[i]), n); n += b[i]; }
  const src = new TextDecoder().decode(t.subarray(0, n)).slice(0, MAX_SRC);
  const gif = new Uint8Array(b.length - (at[1] - at[0]));
  gif.set(b.subarray(0, at[0]));
  gif.set(b.subarray(at[1]), at[0]);
  return { gif, src };
}
// Download: the GIF itself (not its prepared copy) with its Formula in it.
export async function download(g) {
  const [b, src] = await Promise.all([app.src.readBytes(g), read(g)]);
  const a = h('a', { href: URL.createObjectURL(new Blob([src ? wrap(b, src) : b], { type: 'image/gif' })), download: g.slice(g.lastIndexOf('/') + 1) });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

// --- Add a Formula… ------------------------------------------------------------

// A small start for one written for this GIF: the GIF as it is, a gentle
// pulse once a loop, and the names that read the GIF, in comments; its loop
// the GIF's length (`ms`), so `t` and the GIF keep together.
export const starter = (ms) => `-- This GIF's own Formula: it draws over the GIF whenever it plays.
-- ur ug ub: the GIF's colour under each pixel, 0 to 1.
-- t: seconds since the GIF's first frame, in step with it.
-- gif.frame: the frame on screen, from 0. gif.loop: its loops so far.
loop ${+(ms / 1000).toFixed(2) || 1}
pulse = 0.85 + 0.15*cos(phase*6.2832)   -- brighter, then dimmer, once a loop
rgb(ur*pulse, ug*pulse, ub*pulse)
`;

// The picker (the Library's More ▾ › Add a Formula…): Write a new one (the
// editor on the GIF, `edit()`), or one of yours or the bundled ones that go
// over a GIF, copied onto it (`done()` after).
export async function pick(btn, g, edit, done) {
  const { popup, closeMenu } = await import('./overrides.js');
  const P = await psi().catch(() => null), S = await import('./fstore.js').catch(() => null);
  if (!P || !S) { toast('Couldn’t load Formulas: reload the page and try again', 'bad'); return; }
  const mine = await S.loaded().catch(() => []);
  const ex = await fetch('formulas.json').then((r) => r.json()).catch(() => []);
  // (See-through ones only: an opaque one would hide the GIF.)
  const goes = (f) => typeof f?.src == 'string' && P.compile(f.src) && !!(P.info()[5] & 32);
  P.k = null;
  const item = (f) => h('button.mi', { onclick: async () => {
    closeMenu();
    try { await write(g, f.src); toast(`“${nameIn(f.src) || f.name || 'The Formula'}” is on “${title(g)}” now`, 'ok'); done(); } catch (e) { toast(`Couldn’t add it: ${e.message || e}`, 'bad'); }
  } }, nameIn(f.src) || f.name || 'Untitled');
  const ours = mine.filter(goes), theirs = (Array.isArray(ex) ? ex : []).filter(goes);
  const r = btn.getBoundingClientRect();
  popup(h('div.menu.wide', { id: 'gfx-pick', role: 'dialog', 'aria-label': 'Add a Formula' }, h('div.mh', 'Add a Formula to this GIF'),
    h('button.mi.pri', { id: 'gfx-new', onclick: () => { closeMenu(); edit(); } }, 'Write a new one'),
    h('p.cap', { style: 'margin:4px 8px' }, 'Or a copy of one that goes over a GIF: changing it later changes this GIF only.'),
    ours.length > 0 && [h('div.gh', 'Your formulas'), ours.map(item)],
    theirs.length > 0 && [h('div.gh', 'Bundled'), theirs.map(item)]), r.right - 250, r.bottom + 4);
}
