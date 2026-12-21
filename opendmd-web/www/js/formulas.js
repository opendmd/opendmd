// The Formulas view (`#formulas`; `#gallery=`/`#remix` from the site): maths that draws on
// the panel, in Psi (Ψ). The bundled ones (formulas.json: `[{src}]`, written
// by make web from opendmd-web/formulas/'s `-- bundle` files; each says its
// own name and about), a link to the site's gallery for the rest, the ones saved here,
// details, and the editor (`#formulas/edit`). Drawn by pkg-psi (the
// firmware's crate: the panel's frames byte for byte) through the LED
// preview (`Preview.showRgb`); on a device, Show on panel (js/psishow.js).
// A formula that reads what is under it (`ur ug ub ul`, layers that let it
// show through) is drawn over a GIF picked from the Library or a file
// (decoded by pkg-art), else over black, as the panel plays one on its own; on a device it can be shown
// over the panel's GIF. A Formula's settings (js/fsheet.js: its name, about,
// controls and look, as edits of its declaration lines) make it one that
// can be the panel's look (js/looks.js). The site's Formula page (/f/)
// mounts the editor alone (`editorPage`), with its own actions. A GIF's own
// Formula (js/gifpsi.js) opens in the editor on its GIF (`app.psiGif`): drawn
// in step with it, a strip of its frames, and Save writes it to the GIF; Put
// on a GIF… copies a see-through one onto a GIF, and On a GIF lists them.

import { app } from './state.js';
import { PanelPreview } from './preview.js';
import { h, clear, on, store, toast, debounce, saver, base, SITE, drawn, CODE } from './util.js';
import { popup, closeMenu, actions } from './overrides.js';
import { controls, control, fit, Q, about, TIP, est, refused, TOO_HEAVY, marks, declText, fetchFormula, READY, REMIX, MAX_NAME, MAX_PATH, MAX_SRC, compiler } from './psikit.js';
import * as S from './fstore.js';
import { load } from './wasm.js';

let P = null, mod = null, gen = 0;
// GIFs' own Formulas (js/gifpsi.js), once the view is up on a card.
let G = null;
// The site's Formula page's options (`editorPage`), else null: the web app.
let PAGE = null;
// The site whose gallery and reference these are: the demo's and /f/'s
// own, else opendmd.dev.
const ROOT = () => (app.demo || PAGE ? new URL('../', location.href).href : SITE);
const psi = () => (mod ??= load('pkg-psi', gen || '').then(([m, x]) => { P = { ...m, mem: x.memory }; compiler(P); })
  .catch((e) => { mod = null; throw e; }));
// A trap (a bug) leaves the module unusable: a fresh instance takes over.
function restart() {
  P = mod = held = null;
  over = false;
  gen++;
  psi().then(() => { toast('Formulas restarted'); B?.ed.again(); for (const v of views) v.dirty = true; kick(); });
}
function T(fn, d) {
  try { return P ? fn() : d; } catch (e) {
    if (!(e instanceof WebAssembly.RuntimeError)) throw e;
    restart();
    return d;
  }
}

// The frame grid its rate line asks (info()[10]: 10, 20 or 40 ms; 20 without one), as the panel's loop is cut
// to (whole frames of it) and a saved GIF's frames. Over a GIF it is the GIF's: a look doesn't follow its line.
const D = 20;
const grid = (i) => (i[5] & 32 ? 0 : i[10]) || D;
// The refreshes a second of a connected panel's scan (its status: the refresh measured off the scan, else the
// driver's figure), else none (js/psikit.js `tier`).
const HZ = () => (app.device && (app.status?.refresh_us > 0 ? 1e6 / app.status.refresh_us : app.status?.refresh_hz)) || 0;
// How often the preview draws, ms: as the panel does (opendmd-core scan.rs beam_frames), a refresh (~8 ms; the
// panel's own when it reports one) or 2 or 4 of them, the most that fit the grid; the times quantised from now,
// as the panel's `t` is its clock's at the refresh (fx_psi: ms % the loop), so far as the monitor's frames allow.
function period(g) {
  const c = HZ() ? 1000 / HZ() : 8;
  let n = 1;
  while (2 * n * c <= g && n < 4) n *= 2;
  return n * c;
}
// What the module holds: compiling is cheap (tens of µs), so whoever draws compiles first.
// `over`: it draws over what is under it.
let held = null, over = false;
const hold = (src) => { held = src; over = src != null && !!(P.info()[5] & 32); return true; };
const take = (src) => T(() => src != null && (src === held || (P.compile(src.slice(0, MAX_SRC)) && hold(src))), false);
// `still`: a thumbnail, drawn at 10:09:30 like the site's gallery (opendmd-gallery's
// preview clock), so one that follows the clock doesn't come out dark at night.
// `gms`: where the GIF under it is (its own clock: ms since the preview started).
// The built-in inputs are their defaults but in the editor's preview while its
// controls are in use (`f.w`, js/fconds.js: the world and the clock it sets).
// A GIF's own Formula over its GIF (`f.gif`): `t` and the `gif.` values are
// the GIF's, from `gms` (js/gifpsi.js `clock`, as the panel's).
let wd = 0, gw = 0;
function draw(f, ms, still, gms = ms) {
  if (!take(f.src)) return null;
  const d = new Date(), w = !still && f.w?.on && f.w, g = f.gif && U?.d && G;
  return T(() => {
    // (Reset once a world stops being set: every frame would wipe since() and was().)
    if ((wd && !w) || (gw && !g)) P.worldReset();
    if (w) w.apply(P);
    wd = !!w;
    gw = !!g;
    // (Its cues too, `cue strike = 4, 12`: as the panel holds them there.)
    if (g) { const c = G.clock(U.d, gms); P.gifAt(c.k, c.t - c.laps * c.T, c.laps, c.into, c.was); P.cuesAt(U.du, c.t); ms = c.t; }
    const [hh, mm, ss] = still ? [10, 9, 30] : w?.hms || [d.getHours(), d.getMinutes(), d.getSeconds()];
    if (over) new Uint8Array(P.mem.buffer, P.under(), 12288).set(underAt(gms));
    P[over ? 'frameOver' : 'frame'](ms, hh, mm, ss, Q(f.a), Q(f.b), Q(f.c));
    return new Uint8Array(P.mem.buffer, P.pixels(), 12288);
  }, null);
}
const info = (src) => (take(src) && T(() => P.info(), null)) || [];
// A scratch formula's top row, RGB (js/fsprite.js's palette strip: the panel's own colours), then what was held compiled again.
const row = (src) => T(() => { const was = held; held = null; const r = P.compile(src) ? (P.frame(0, 10, 9, 30, Q(), Q(), Q()), new Uint8Array(P.mem.buffer, P.pixels(), 384).slice()) : null; take(was); return r; }, null);
// A scratch formula compiled (js/fimport.js: a picture's sprite alone, the Formula with it): its info() and,
// `pic`, its first frame, RGB, `{i, rgb}`, else the compiler's sentence, `{err}`; then what was held compiled again.
const still = (src, pic) => T(() => { const was = held; held = null; const r = P.compile(src) ? { i: P.info(), rgb: pic && (P.frame(0, 10, 9, 30, Q(), Q(), Q()), new Uint8Array(P.mem.buffer, P.pixels(), 12288).slice()) } : { err: P.error() }; take(was); return r; }, null);
// What it declares (pkg-psi controls(): its name, about, look, controls).
const ctlOf = (f) => T(() => controls(P, f.src), null);
// Its name and line about it: its own lines, else the record's.
const nameOf = (f) => ctlOf(f)?.name || f.name || '';
const isOver = (f) => !!(info(f.src)[5] & 32);
// Whether `src` reads `t` or `phase` itself (not gif.t): its comments and texts aside.
const readsT = (src) => /(^|[^.\w])(t|phase)\b/m.test(src.replace(/--.*$/gm, '').replace(/"[^"\n]*"/g, ''));
// `src` with its loop line saying `ms` (put in at the top when it has none).
// A `cue` line (`cue strike = 4, 12  -- …`): its start to the `=`, its name, its frames (js/formulas.js cueTap).
// (At a line's start or after a `;`, as the compiler reads a header.)
const CUE = /(?<=^|;)([ \t]*cue[ \t]+([A-Za-z_]\w*)[ \t]*=)((?:[^\n;/-]|-(?!-)|\/(?!\/))*?)(?=[ \t]*(?:--|\/\/|;|$))/gm;
const loopTo = (src, ms) => { const l = `loop ${+(ms / 1000).toFixed(3)}`, re = /^[ \t]*loop\b.*$/m; return re.test(src) ? src.replace(re, l) : l + '\n' + src; };

// --- What is under: the GIF picked (`U`: its name, RGB frames and when each
// ends), else black, as on the panel when it plays one by itself (fx_psi: nothing
// under it). Never a picture the user didn't pick.
let U = null;
const BLACK = new Uint8Array(12288);
function underAt(ms) {
  if (!U) return BLACK;
  const t = ms % U.total;
  let k = 0;
  while (U.end[k] <= t) k++;
  return U.f[k];
}
const underSet = [];
function setUnder(u) {
  U = u;
  const g = gifNext;
  gifNext = null;
  if (u && g) setTimeout(() => toGif(...g));
  for (const v of views) v.dirty = true;
  for (const fn of underSet) fn();
  kick();
}
// A GIF's frames, by pkg-art (its decoder: the frames the Library's preview shows).
// (`quiet`: the editor opening a GIF's own Formula reads its GIF itself, unasked.)
async function loadGif(name, bytes, path, quiet) {
  if (!quiet) toast(`Reading “${name}”…`);
  try {
    const m = await (await import('./artmod.js')).art();
    const st = m.Studio.fromGif(bytes);
    while (!st.decode(24)) await new Promise((r) => setTimeout(r));
    const d = st.delays(), f = [], end = [];
    let t = 0;
    for (let i = 0; i < d.length; i++) {
      const a = st.thumb(i), b = new Uint8Array(12288);
      for (let p = 0, q = 0; q < 12288; p += 4, q += 3) { b[q] = a[p]; b[q + 1] = a[p + 1]; b[q + 2] = a[p + 2]; }
      f.push(b);
      end.push(t += Math.max(20, d[i] || 100));
    }
    st.free();
    const dd = end.map((e, i) => e - (end[i - 1] || 0));
    setUnder({ name, f, end, total: t, d: dd, du: Uint32Array.from(dd), path });
  } catch (e) { gifNext = null; toast(`Couldn’t read that GIF: ${e.message || e}`, 'bad'); }
}
// Which GIF: one of the playlist's (the Library's titles), a file, or none (black).
// `then(path, title)`: a GIF of the card's picked for something else (Put on a GIF…).
async function pickGif(btn, then) {
  const r = btn.getBoundingClientRect();
  const q = h('input', { type: 'search', id: 'psi-gq', placeholder: 'Find a GIF', 'aria-label': 'Find a GIF' });
  const list = h('div', { id: 'psi-glist', style: 'max-height:40vh;overflow:auto' });
  // (Closed with nothing picked: a Save as GIF waiting on it is let go.)
  let chosen = false;
  const file = h('input', { type: 'file', accept: '.gif,image/gif', hidden: true, onchange: () => { const x = file.files[0]; if (x) { chosen = true; closeMenu(); x.arrayBuffer().then((b) => loadGif(x.name.replace(/\.gif$/i, ''), new Uint8Array(b))); } } });
  let all = [];
  const show = () => {
    const t = q.value.trim().toLowerCase();
    clear(list, all.filter((e) => e.t.toLowerCase().includes(t)).slice(0, 40).map((e) => h('button.mi', { onclick: () => { chosen = true; closeMenu(); if (then) return then(e.p, e.t); app.previewBytes(e.p).then((b) => loadGif(e.t, b, e.p), (er) => { gifNext = null; toast(`Couldn’t read that GIF: ${er.message}`, 'bad'); }); } }, e.t)));
  };
  q.oninput = show;
  const head = then ? 'Put it on a GIF' : 'Draw it over a GIF';
  const el = h('div.menu.wide', { id: 'psi-gif-pick', role: 'dialog', 'aria-label': head }, h('div.mh', head), app.src && q, app.src && list,
    !then && [h('button.mi', { id: 'psi-gif-file', onclick: () => file.click() }, 'A GIF from this computer…'), file,
      U && h('button.mi', { id: 'psi-gif-none', onclick: () => { closeMenu(); setUnder(null); } }, 'No GIF')]);
  el.onclose = () => { if (!chosen) gifNext = null; };
  popup(el, r.left, r.bottom + 4);
  if (app.src) {
    const text = await app.text(app.activePath).catch(() => '');
    all = (text ? app.wasm.parseManifest(text) : []).filter((e) => !drawn(e.path)).map((e) => ({ t: e.title || base(e.path), p: e.path }));
    show();
  }
}
// A see-through Formula's picture with no GIF picked (over black, what it draws itself): a quiet label in its
// corner, so a dark one reads as meant. Layers glyph, no emoji.
const goes = () => {
  const g = h('span.psi-goes');
  g.innerHTML = '<svg viewBox="0 0 12 12" width="11" height="11" aria-hidden="true"><path d="M6 1.5 11 4 6 6.5 1 4z M1 7 6 9.5 11 7" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round"/></svg>';
  g.append('Goes over a GIF');
  return g;
};
// The row under a see-through formula's preview (it reads what is under it, or lets it show through):
// what it is drawn over, with the picker; with no GIF picked, why it looks as it does.
function overRow(id) {
  const say = h('span', { id: id + '-say' }), name = h('b', { id: id + '-name' });
  const clr = h('button.sm', { id: id + '-clear', 'aria-label': 'Draw it over black again', title: 'No GIF', onclick: () => setUnder(null) }, '✕');
  const el = h('div.row.cap.psi-under', { id, hidden: true }, say, h('button.sm', { id: id + '-pick', onclick: (e) => pickGif(e.currentTarget) }, PAGE && !app.src ? 'Pick a GIF from this computer…' : 'Pick a GIF…'), clr);
  const upd = () => {
    if (U) { name.textContent = U.name; clear(say, B?.draft?.gif && B.editing ? 'Its own Formula, in step with ' : 'Drawn over ', name); } else say.textContent = 'Part of this Formula is see-through. On the panel a GIF shows through; pick one to see it here.';
    clr.hidden = !U;
  };
  underSet.push(upd);
  upd();
  el.upd = upd;
  return el;
}

// On a device (or the demo's player): a Formula that declares `look` kept
// as the panel's look (Settings › Panel), over every GIF (js/looks.js).
const setLook = (f, keep) => import('./looks.js').then((L) => L.useSaid(f, keep));
// On a device: a Formula as what the panel shows while it starts
// (boot_formula; Settings › Panel › Start-up), as light as the show needs.
const setBoot = (f, keep) => import('./looks.js').then((L) => L.startUp(f, keep));
const BOOT = () => app.device && !!app.src.config;
const light = (i) => i.length && i[6] <= 12000;

// Add to playlist: a line in one of the card's playlists (a player's, the
// demo's, a card folder's) naming the Formula (js/fstore.js `line`): a
// bundled one by name, one of yours on the panel by its file (the editor
// saves it first: `keep`), with the values that differ from its defaults;
// else (local mode, no card) its inline path (js/psishow.js `fpath`),
// and `&name=` for one without a `name` line, all in the player's 6,144 B.
async function toList(f, btn, keep) {
  if (!info(f.src).length) { toast('Fix the formula first: it doesn’t work yet', 'bad'); return; }
  if (keep && S.onCard()) f = await keep().catch(() => null);
  if (!f) return;
  const c = ctlOf(f), p = (await import('./psishow.js')).fpath(f, c), q = f.name && !c?.name ? p + '&' + new URLSearchParams({ name: f.name.slice(0, MAX_NAME) }) : p;
  const l = S.line(f, c, q.length > MAX_PATH ? p : q);
  // (Without a card a playlist names a Formula by its whole compiled self, a
  // `@formula?psb=…` line of 6,144 B at most; with one, by its file.)
  if (l.length > MAX_PATH) { toast('This formula is too long to name in a playlist without a card: save it to the card first', 'bad'); return; }
  const lists = await app.playlists().catch(() => []);
  if (!lists.length) lists.push({ path: '/filelist.txt', label: 'All GIFs' });
  const { appendTo } = await import('./gifs.js');
  actions(btn, 'psi-pl-menu', lists.map((x) => [{ 'data-path': x.path }, x.label, () => appendTo(x.path, [l])]), 'Add to');
}
const plBtn = (id, f, keep) => app.src && h('button', { id, onclick: (e) => toList(f(), e.currentTarget, keep) }, 'Add to playlist…');
// Put on a GIF… (a see-through one, on a device): copied onto a GIF of the card's, its own from then on
// (js/gifpsi.js); changing it there changes that GIF only.
const putBtn = (id, f) => app.device && h('button', { id, hidden: true, onclick: (e) => { const b = e.currentTarget, x = f(); if (G && x?.src) pickGif(b, (p, t) => putOn(x, p, t, b)); } }, 'Put on a GIF…');
async function putOn(f, p, t, at) {
  if (G.has(p) && !(await choose(`“${t}” has a Formula of its own. Replace it?`, ['Replace it', 'Keep it'], at) === 0)) return;
  try { await G.write(p, f.src); toast(`“${nameOf(f) || 'The Formula'}” is on “${t}” now: it plays over it wherever it plays`, 'ok'); } catch (e) { toast(`Couldn’t put it on “${t}”: ${e.message || e}`, 'bad'); }
}

const NOTE = () => (app.device ? 'Show on panel keeps it on the panel until something else plays (one that draws over a GIF: over the panel’s GIF, until the next one).' : 'Formulas play here in the browser. Save one as a GIF to play it on an OpenDMD panel.');

let PS = null;
// An error's code and the reference's entry for it (js/psierr.js, imported
// at the first error); the demo's reference is its own site's.
const errRef = (msg) => import('./psierr.js').then((m) => m.refOf(msg, ROOT()), () => null);
// The errors whose sentence carries a fix (by code, js/psierr.js): which `…` in it is the fix, for Fix it.
// (E218's is the text the `…` after it quotes; E201/E202 only as "did you
// mean": a habit from another language, `lerp`, names a whole call.)
const FIX = { 5: 1, 201: 1, 202: 1, 205: 1, 206: 1, 207: 1, 218: 0 };
// Use as the look: a player's, or the demo's (js/demo.js).
const LOOK = () => app.device || !!app.demo;
const HEAVY = 'Heavy for the panel: noise, len, sqrt, atan2 and dividing by a changing value cost the most';
const shows = [], showBtn = (id, f) => app.device && shows[shows.push([h('button', { id, onclick: () => PS?.show(f()) }, 'Show on panel'), f]) - 1][0];

// A preview: the LED canvas, the formula it plays and its own clock.
const views = new Set();
let raf = 0;
function loop(now) {
  let on = false;
  for (const v of views) {
    if (!v.f || v.canvas.offsetParent === null) continue;
    on = true;
    // (A formula that never repeats, loop 0: its time since the preview began.
    // `hold`: paused there, ms; the editor's time row.)
    // (The loop as the panel plays it racing its scan: `t` wrapped at exactly its length.)
    const g = v.d || D, p = v.over ? g : period(g), lp = v.loopMs === 0 ? Infinity : v.loopMs || 8000, e = v.hold ?? now - v.t0, k = Math.floor(e / p), ms = v.hold ?? Math.floor(k * p) % lp;
    // Over a GIF the picture changes with the GIF too.
    const key = v.over && U ? k : v.hold ?? Math.floor(ms / p);
    if (key === v.i && !v.dirty && !v.f.w?.on) continue;
    v.i = key; v.dirty = false;
    const rgb = draw(v.f, v.hold == null ? ms : ms % lp, false, e);
    if (rgb) { v.pv.p.showRgb(rgb); v.canvas.dataset.frames = -~v.canvas.dataset.frames; v.tick?.(); }
  }
  // Nothing on screen: stop (kick() starts it again).
  raf = on ? requestAnimationFrame(loop) : 0;
}
export const kick = () => { raf ||= requestAnimationFrame(loop); };
function view(canvas) {
  const v = { canvas, pv: new PanelPreview(canvas), f: null, t0: performance.now(), i: -1, dirty: true };
  v.pv.p.setTransition('none', 0);
  views.add(v);
  return v;
}
function play(v, f, i) {
  if (v.f?.src !== f.src) v.t0 = performance.now();
  v.f = f; v.loopMs = i[4]; v.over = i[5] & 32; v.d = grid(i); v.dirty = true;
  kick();
}

// The controls a formula declares (its `control` lines, and a 0..1 slider for
// a, b or c read without one), in `box`; `set` on a change.
function sliders(box, f, set) {
  const ctl = ctlOf(f);
  clear(box, (ctl?.controls || []).map((c) => control(c, f, set, `${box.id}-${c.slot}`)));
}

// --- Saving and sharing
// Yours: on the panel (a device with a card) or in this browser (js/fstore.js).
const mine = () => S.list();
// Once per card the ones saved in this browser went onto the panel (as the
// view loaded: S.copyUp): said once.
const copied = (n) => n && toast(`${n} Formula${n > 1 ? 's' : ''} saved in this browser ${n > 1 ? 'are' : 'is'} on the panel now`, 'ok');
const stored = () => { const d = store.get('psi.draft', null); return typeof d?.src == 'string' ? d : null; };
// A draft with changes not saved: its text or name differs from where it started.
const sig = (f) => f.src + '\n\0' + (f.name || '');
const dirty = (d) => d?.base != null && sig(d) !== d.base;
// Earlier versions (js/fhist.js), by a key per Formula: yours by its id, one
// from the gallery by its name, a new one its own; the site's page's its own.
const hist = (fn) => import('./fhist.js').then(fn, () => {});
const hkey = (f) => (PAGE ? PAGE.key : f.id != null ? 'm' + f.id : (f.hk ??= 'n' + Date.now().toString(36)));

// A Formula as `{name, src, a, b, c}` ready for the editor: its values held
// to its controls, its `name` line its name.
function opened(x) {
  const f = { name: (x.name || '').slice(0, MAX_NAME), src: (x.src || '').slice(0, MAX_SRC) }, c = P && controls(P, f.src);
  for (const k of 'abc') if (x[k] != null) f[k] = x[k];
  fit(c, f);
  if (c?.name) f.name = c.name;
  f.base = sig(f);
  return f;
}
async function copy(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* not a secure context: the old way */ }
  const t = h('textarea', { value: text, readOnly: true, style: 'position:fixed;opacity:0' });
  document.body.append(t);
  t.select();
  const ok = document.execCommand('copy');
  t.remove();
  return ok;
}
// The online gallery: every Formula OpenDMD has made (the panel bundles ten)
// and the ones people share.
const GALLERY = () => ROOT() + 'formulas/';
// Copy code: the text, as it is.
const copyCode = async (f) => { const ok = await copy(f.src); toast(ok ? 'Code copied' : 'Couldn’t copy it: select the code and copy it', ok ? 'ok' : 'bad'); };
// Submit to the gallery (js/fsubmit.js, the site's page's own form): in a sheet.
async function submit(btn, f) {
  const r = btn.getBoundingClientRect(), x = () => ({ ...f, ok: !!info(f.src).length, info: info(f.src), ctl: ctlOf(f) });
  const m = await import('./fsubmit.js');
  const s = m.form(P, x);
  popup(h('div.menu.wide', { id: 'psi-submit-sheet', role: 'dialog', 'aria-label': 'Submit to the gallery' }, h('div.mh', 'Submit to the gallery'), s.el), r.left, r.bottom + 4);
}

// "Save as GIF…": one loop as a GIF (js/fit.js writes it), then the
// Library's Add GIFs with its title, platform FX and category Demoscene
// filled in (as the demo card's recordings are named); with no device, a
// download. 20 ms frames (a GIF can't do 10: `fps 100` saves at 50), 40
// with `fps 25` or past 240, cut at 240.
// Over a GIF: the GIF's length, or the formula's loop if that is longer and it moves.
// One that never repeats (loop 0): its first FOREVER ms, and a toast says so.
const FOREVER = 10000;
// A see-through one with no GIF picked: asked first (a GIF to save it with, picked, carries on by itself;
// or over black, said so), never a black GIF without a word. `at`: the button, for the question.
let gifNext = null;
async function toGif(f, at, black) {
  const i = info(f.src), lp = i[4];
  if (!i.length) { toast('Fix the formula first: it doesn’t work yet', 'bad'); return; }
  if (i[5] & 32 && !U && !black) {
    ask('This Formula goes over a GIF. Pick one to save it with.', ['Pick a GIF…', () => { gifNext = [f, at]; pickGif(at || document.body); }],
      ['Save it over black', () => toGif(f, at, true)], at, '.pri');
    return;
  }
  if (black) toast('Saving it over black: on the panel a GIF shows through it');
  const ms = lp || FOREVER;
  if (!lp) toast(`This formula goes on without repeating: saved as its first ${FOREVER / 1000} s`);
  const o = i[5] & 32, len = !o ? ms : i[5] & 24 ? Math.max(ms, U?.total || 0) : U?.total || D;
  let d = Math.max(D, grid(i));
  if (len / d > 240) d = 40;
  const all = Math.max(1, Math.floor(len / d)), n = Math.min(all, 240);
  const title = (f.name || 'Formula') + (o && U ? ' over ' + U.name : '');
  let gif;
  try {
    gif = await (await import('./fit.js')).framesGif({ n, delay: d, cut: all > n, frame: (k) => draw(f, lp ? k * d % lp : k * d, false, k * d) });
  } catch (e) { toast(`Save as GIF: ${e.message || e}`, 'bad'); return; }
  const file = new File([gif], title.replace(/[^A-Za-z0-9]+/g, '_').replace(/^_|_$/g, '') + '.gif', { type: 'image/gif' });
  if (!app.device) {
    const a = h('a', { href: URL.createObjectURL(file), download: file.name });
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    toast(`Downloaded ${file.name}`, 'ok');
    return;
  }
  app.gifIn = Promise.resolve({ file, init: { title, platform: 'FX', category: 'Demoscene' } });
  app.go('library');
}

// --- The tab: the gallery, the details, the editor
const STARTER = `-- x: 0-1 across, y: 0-1 down
-- phase: 0-1 through the loop. Drag numbers!
loop 8
v = sin(x*2 - phase)
hsv(x/2 + phase, 1, v/2 + 0.5)
`;
let B = null; // the built elements and state
let EX = [];

export async function mount(el) {
  build(el);
  await B.ready;
  return {
    show() { if (!B.editing) B.tiles(); kick(); remixed(); },
    sub(s) {
      if (s !== 'edit') { if (B.editing) close(false); } else if (!B.editing || app.psiOpen || app.psiEdit || app.psiGif) edit();
      kick();
      remixed();
    },
  };
}

// `#gallery=<slug>` or `#remix` (the site's Open on my panel, app.js keeps
// it in app.remix): into the editor, to change it, show it, add it to a
// playlist. A gallery one by name (a bundled one is here already; else
// fetched from the site) opens as a draft not saved yet: a link anyone can
// craft writes nothing to the card, Save does. An edited one sent by the
// site's page that opened this one (postMessage: its origin opendmd.dev, or
// this page's own for the demo and the tests), never in the link, is saved
// under Your formulas as it arrives (js/fstore.js: on the panel, else this
// browser): its person pressed Open on my panel there. One that doesn't
// work isn't saved: said, and kept as a draft not saved yet.
async function remixed() {
  const r = app.remix;
  if (!r) return;
  app.remix = null;
  location.replace('#formulas');
  const ex = r.gallery && EX.find((x) => x.stem === r.gallery);
  let f;
  try { f = ex ? { name: ex.name, src: ex.src } : r.gallery ? await fetchFormula(ROOT(), r.gallery) : await sent(); } catch (e) { toast(`Couldn’t open that Formula: ${e.message || e}`, 'bad'); return; }
  f = { ...f, ...r.f };
  if (r.gallery) { f.hk = 'g' + r.gallery; hist((m) => m.keep(f.hk, f, 'g')); }
  if (r.gallery && !ex) {
    await psi();
    f.name = ctlOf(f)?.name || f.name;
    f.unsaved = true;
    toast(`“${f.name || 'This formula'}” is open. Save keeps it under Your formulas`, 'ok');
  } else if (!ex) {
    try { f = await arrived(f); hist((m) => m.keep(hkey(f), f, 'r')); } catch (e) { toast(`“${f.name || 'This formula'}” isn’t saved: ${e.message || e}`, 'bad'); f.unsaved = true; }
  }
  app.psiOpen = f;
  app.go('formulas/edit');
}
// A Formula from the site, saved under Your formulas (once: the same text
// already there is opened instead), its name written in as its `name` line
// as the editor's Save does. The record, as saved.
async function arrived(f) {
  if (!info(f.src).length) throw new Error(`it doesn’t work yet: ${T(() => P.error(), '').replace(/`/g, '')}`);
  const c = ctlOf(f), name = c?.name || f.name.trim() || `My formula ${mine().length + 1}`;
  const src = (c?.name ? f.src : T(() => P.declare(f.src, 'name', 0, `name "${declText(name, MAX_NAME)}"`), '') || f.src).slice(0, MAX_SRC);
  const vals = {};
  for (const k of 'abc') if (f[k] != null) vals[k] = f[k];
  const had = mine().find((x) => x.src === src || x.src === f.src);
  if (had) { toast(`“${name}” is already under Your formulas`, 'ok'); return { ...had, ...vals }; }
  // (Another text with a name one of yours has: numbered, its name line to match, never two of one name.)
  const nm = freeName(name, namesBut(null)), ns = nm !== name && T(() => P.declare(src, 'name', 0, `name "${declText(nm, MAX_NAME)}"`), '');
  if (ns && ctlOf({ src: ns })?.name === declText(nm, MAX_NAME)) return arrived({ ...f, name: nm, src: ns });
  const rec = await S.put({ name, src, ...vals });
  toast(`“${name}” is saved ${S.onCard() ? 'on your panel' : 'in this browser'}, under Your formulas`, 'ok');
  return rec;
}
// The edited Formula from the page that opened this one: READY to it, then
// its answer, `{type: REMIX, name, src, a, b, c}`, from opendmd.dev only.
function sent() {
  const from = [new URL(SITE).origin, location.origin], o = window.opener;
  if (!o) return Promise.reject(new Error('open it again from opendmd.dev'));
  return new Promise((res, rej) => {
    const t = setTimeout(() => { removeEventListener('message', on); rej(new Error('opendmd.dev didn’t send it: open it again from there')); }, 10000);
    function on(e) {
      const d = e.data;
      if (e.source !== o || !from.includes(e.origin) || d?.type !== REMIX || typeof d.src != 'string' || (d.name != null && typeof d.name != 'string')) return;
      clearTimeout(t);
      removeEventListener('message', on);
      const f = { name: (d.name || '').slice(0, MAX_NAME), src: d.src.slice(0, MAX_SRC) };
      for (const k of 'abc') if (typeof d[k] == 'number' && Number.isFinite(d[k]) && Math.abs(d[k]) < 32768) f[k] = d[k];
      res(f);
    }
    addEventListener('message', on);
    // (`feat`: this app's compiler level, a number that only grows (`opendmd_psi::Info::level`): none or 0
    // OpenDMD 1.0's, 1 OpenDMD 1.1's (the built-in `phase`, a `smooth` line, the header in any order), 2 a sprite's frames
    // (`sprite walk[3] {`, psb ABI 4), 3 cues (`cue strike = 4, 12`, psb ABI 5). The site sends a Formula only to an app whose level is at least the one it needs,
    // and asks for the panel's update otherwise.)
    for (const f of from) o.postMessage({ type: READY, feat: 3 }, f);
  });
}

// An in-page question (a sheet on a phone): `yes` or `no`, Escape is neither.
function ask(text, [y, yes], [n, no], at, cls = '.danger') {
  const r = at?.getBoundingClientRect?.() || { left: innerWidth / 2 - 125, bottom: 120 };
  const b = (t, fn, c = '') => h('button.mi' + c, { onclick: () => { closeMenu(); fn(); } }, t);
  popup(h('div.menu', { id: 'psi-ask', role: 'alertdialog', 'aria-label': text }, h('p', { style: 'margin:4px 8px' }, text), b(y, yes, cls), b(n, no)), r.left, r.bottom + 4);
}
const unsaved = () => { const d = B.draft || stored(); return dirty(d) && d; };
// A choice asked by `at` (a small prompt, announced; its first button focused): the button's index, or -1 when
// it closes with none (Escape, a tap elsewhere).
function choose(text, opts, at) {
  return new Promise((res) => {
    const r = at?.getBoundingClientRect?.() || { left: innerWidth / 2 - 125, bottom: 120 };
    let k = -1;
    const bs = opts.map((t, i) => h('button.mi' + (i ? '' : '.pri'), { id: 'psi-choose-' + i, onclick: () => { k = i; closeMenu(); } }, t));
    // (Tab stays in it; the last button is Cancel where there is one.)
    const el = h('div.menu', { id: 'psi-choose', role: 'alertdialog', 'aria-modal': 'true', 'aria-label': text,
      onkeydown: (e) => { if (e.key !== 'Tab') return; const i = bs.indexOf(document.activeElement), n = e.shiftKey ? (i <= 0 ? bs.length - 1 : i - 1) : (i + 1) % bs.length; e.preventDefault(); bs[n].focus(); } },
    h('p', { style: 'margin:4px 8px' }, text), bs);
    // (A "Saved ✓" from before is not news beside the question.)
    for (const t of document.querySelectorAll('#psi-ed .tick')) t.textContent = '';
    el.onclose = () => res(k);
    popup(el, r.left, r.bottom + 4);
    bs[0].focus({ preventScroll: true });
  });
}
// Your Formulas' names, as compared (case aside), but `self`'s (its id).
const namesBut = (self) => new Set(mine().filter((x) => self == null || x.id !== self).map((x) => (x.name || '').trim().toLowerCase()));
// `name`, numbered to be free of `taken` (lower-cased names): `Dusk` -> `Dusk 2`, `Dusk 2` -> `Dusk 3`.
function freeName(name, taken, always) {
  if (!always && !taken.has(name.trim().toLowerCase())) return name;
  const m = /^(.*?)(?:\s+(\d+))?\s*$/.exec(name), stem = m[1] || 'My formula';
  for (let n = m[2] ? +m[2] + 1 : 2; ; n++) {
    const t = `${Array.from(stem).slice(0, MAX_NAME - String(n).length - 1).join('')} ${n}`;
    if (!taken.has(t.toLowerCase())) return t;
  }
}
// One of yours as a copy, saved beside it (js/fstore.js: a name of its own on the panel, its `name` line to
// match): what referred to the original keeps to it. The copy's record.
async function duplicate(f, name) {
  const src = T(() => P.declare(f.src, 'name', 0, `name "${declText(name, MAX_NAME)}"`), '');
  // (Never a copy that still says the original's name.)
  if (!src || ctlOf({ src })?.name !== declText(name, MAX_NAME)) throw new Error('its name couldn’t be written into the copy');
  const rec = await S.put({ name, src, a: f.a, b: f.b, c: f.c });
  hist((m) => m.keep(hkey(rec), rec, 's'));
  return rec;
}

function build(root) {
  const gal = h('div', { id: 'psi-gal' });
  const canvas = h('canvas.panel', { id: 'psi-panel' });
  const dgoes = goes();
  dgoes.id = 'psi-goes';
  const cap = h('div.cap', { id: 'psi-cap' });
  const title = h('h2', { id: 'psi-d-title' }), desc = h('p.cap', { id: 'psi-d-desc' });
  const sl = h('div.psi-sls', { id: 'psi-sl' });
  const main = h('button.pri', { id: 'psi-edit' }), gifBtn = h('button', { id: 'psi-gif' }, 'Save as GIF…');
  const codeBtn = h('button', { id: 'psi-code-btn' }, 'Copy code'), del = h('button.danger', { id: 'psi-del' }, 'Delete…');
  const dup = h('button', { id: 'psi-dup', title: 'Make a copy of it under Your formulas, with a name of its own' }, 'Duplicate');
  let cur = null;
  const show = showBtn('psi-show', () => cur);
  const look = LOOK() && h('button', { id: 'psi-look', onclick: () => setLook({ ...cur, name: nameOf(cur) }) }, 'Set as the panel’s look');
  const boot = BOOT() && h('button', { id: 'psi-boot', onclick: () => setBoot({ ...cur, name: nameOf(cur) }) }, 'Use at start-up');
  const sets = h('button', { id: 'psi-settings' }, 'Settings…');
  const pl = plBtn('psi-pl', () => cur);
  const put = putBtn('psi-put', () => cur);
  const under = overRow('psi-under');
  const side = h('div.side', { id: 'psi-side' }, h('div.card', { id: 'psi-detail' },
    h('button.sm.close', { 'aria-label': 'Close', onclick: () => side.classList.remove('open') }, '✕'),
    h('div.psi-pic', canvas, dgoes), cap, under, h('div.dhead', h('div.grow', title, desc)), sl,
    h('div.row.acts', show, main, dup, gifBtn),
    h('div.row.acts', pl, look, put, boot, sets, codeBtn, del), h('p.cap', NOTE())));
  const ed = editor();
  root.append(h('h1.ptitle', 'Formulas'), h('div.libgrid', gal, side), ed.el);
  addEventListener('keydown', (e) => { if (e.key === 'Escape' && side.classList.contains('open') && !document.querySelector('.menu')) side.classList.remove('open'); });
  const pv = view(canvas);
  // A GIF picked or let go: the tiles drawn over it again, the label with them.
  underSet.push(() => { tiles(); if (cur) dgoes.hidden = !isOver(cur) || !!U; });
  function pick(f, mineToo) {
    cur = f;
    side.classList.add('open');
    const i = info(f.src), c = ctlOf(f);
    title.textContent = nameOf(f);
    desc.textContent = c?.about || f.desc || '';
    cap.textContent = i.length ? about(i, HZ(), !!c?.look) : `This formula doesn’t work any more: ${T(() => P.error(), '')}`;
    cap.title = i.length ? TIP(i) : '';
    sliders(sl, f, () => { pv.dirty = true; PS?.follow(f); });
    if (show) show.disabled = !i.length;
    under.hidden = !(i[5] & 32);
    dgoes.hidden = !(i[5] & 32) || !!U;
    if (look) look.hidden = !i.length || !c?.look;
    if (put) put.hidden = !(i[5] & 32);
    if (boot) boot.hidden = !light(i);
    if (pl) pl.hidden = !i.length;
    PS?.mark();
    main.textContent = mineToo ? 'Edit' : 'Remix';
    const mk = () => (mineToo ? { ...f } : { name: nameOf(f) + ' remix', src: c?.name ? P.declare(f.src, 'name', 0, `name "${Array.from(c.name + ' remix').slice(0, MAX_NAME).join('')}"`) : f.src, a: f.a, b: f.b, c: f.c });
    main.onclick = (e) => go(mk(), e.currentTarget);
    // Its settings: in the editor (an example's on a remix).
    sets.onclick = (e) => go(mk(), e.currentTarget, 1);
    sets.hidden = !i.length;
    gifBtn.onclick = (e) => toGif(f, e.currentTarget);
    codeBtn.onclick = () => copyCode(f);
    del.hidden = !mineToo;
    dup.hidden = !mineToo || !i.length;
    dup.onclick = async () => {
      const n = freeName(nameOf(f), namesBut(null), true);
      try {
        const rec = await duplicate(f, n);
        toast(`“${n}” is a copy of “${nameOf(f)}”, under Your formulas`, 'ok');
        tiles();
        pick(mine().find((x) => x.id === rec.id) || rec, true);
      } catch (e) { toast(`Couldn’t make a copy: ${e.message || e}`, 'bad'); }
    };
    // The panel's look, and its start-up show: they go with their Formula (the panel clears them).
    del.onclick = (e) => {
      const is = (k) => !!f.file && (app.config?.[k] || '').split('?')[0].toLowerCase() == f.file.toLowerCase(), lk = is('look_formula'), bk = is('boot_formula');
      const gone = [lk && 'the panel has no look now', bk && 'the panel shows OpenDMD when it starts'].filter(Boolean).join(', and ');
      ask(`Delete “${f.name}”?${lk ? ' It’s the panel’s look: the panel will have none.' : ''}${bk ? ' It plays when the panel starts: the panel will show OpenDMD instead.' : ''}`, ['Delete', () => S.drop(f).then(() => { side.classList.remove('open'); cur = null; tiles(); if (gone) { app.refreshConfig(); toast(`“${f.name}” is deleted: ${gone} (Settings › Panel picks another)`, 'ok'); } }, (x) => toast('Couldn’t delete it: ' + x.message, 'bad'))], ['Keep it', () => {}], e.currentTarget);
    };
    for (const t of gal.querySelectorAll('.psi-tile')) t.classList.toggle('cur', t._f === f);
    if (i.length) play(pv, f, i); else { pv.f = null; pv.pv.clear(); }
  }
  function tile(f, m) {
    const c = h('canvas', { width: 128, height: 32 });
    const o = !!(info(f.src)[5] & 32);
    const d = ctlOf(f), t = h('button.psi-tile', { 'data-name': nameOf(f), 'data-over': o ? '1' : null, onclick: () => pick(f, m) }, h('span.psi-pic', c, o && !U && goes()), h('b', nameOf(f)), (d?.about || f.desc) && h('span.cap', d?.about || f.desc), d?.look && h('span.psi-badge', 'look'));
    t._f = f;
    const rgb = draw(f, Math.floor((info(f.src)[4] || 8000) * 0.3 / D) * D, true);
    if (rgb) {
      const img = new ImageData(128, 32);
      for (let p = 0, q = 0; p < 12288; p += 3, q += 4) img.data.set([rgb[p], rgb[p + 1], rgb[p + 2], 255], q);
      c.getContext('2d').putImageData(img, 0, 0);
    }
    return t;
  }
  // A GIF with a Formula of its own: its picture (the Library's thumbnail of
  // the GIF, js/thumbs.js), its GIF's title, then (once in view) its
  // Formula's name. One whose GIF isn't on the card (left by a GIF deleted
  // elsewhere) isn't shown.
  const seen = new IntersectionObserver((es) => {
    for (const e of es) if (e.isIntersecting) { seen.unobserve(e.target); e.target.fill(); }
  });
  function gtile(g) {
    const c = h('canvas.th', { width: 128, height: 32 }), t = G.title(g), nb = h('b', t), cap = h('span.cap', 'Its own Formula');
    const el = h('button.psi-tile', { 'data-gif': g, onclick: () => { app.psiGif = { path: g }; app.go('formulas/edit'); } }, h('span.psi-pic', c, G.mark()), nb, cap);
    const named = (src) => { const n = G.nameIn(src); if (n) { nb.textContent = n; cap.textContent = `On “${t}”`; } };
    el.fill = async () => {
      // (A miss in the names file asked once more, of the GIF itself: a stale names file never hides one.)
      if (!(await onCard(g)) && (await app.src.stat(g).catch(() => null))?.exists === false) {
        const box = el.closest('.card');
        el.remove();
        if (box && !box.querySelector('.psi-tile')) box.hidden = true;
        return;
      }
      if (th?.thumbsOn()) th.attach(c, g);
      named(await G.read(g).catch(() => null));
    };
    if (G.cached(g) != null) named(G.cached(g));
    seen.observe(el);
    return el;
  }
  // Whether GIF `g` is on the card (its folder's names, asked again once GIFs change).
  const folders = new Map();
  on('gifs', () => folders.clear());
  const onCard = (g) => {
    const d = g.slice(0, g.lastIndexOf('/'));
    if (!folders.has(d)) folders.set(d, (app.src.names ? app.src.names(d) : Promise.reject()).then((es) => new Set(es.map((e) => e.name.toLowerCase())), () => null));
    return folders.get(d).then((n) => !n || n.has(g.slice(g.lastIndexOf('/') + 1).toLowerCase()));
  };
  function tiles() {
    const ms = mine(), d = unsaved();
    clear(gal,
      d && h('div.card.row', { id: 'psi-cont' }, h('span.grow', 'Not saved yet: “', h('b', d.name || (d.gif && G ? G.title(d.gif) + '’s Formula' : 'Untitled formula')), '”'),
        h('button.pri', { id: 'psi-cont-go', onclick: () => { B.draft = d; B.pushed = true; app.go('formulas/edit'); } }, 'Continue editing'),
        h('button.txt', { id: 'psi-cont-drop', onclick: () => { B.draft = null; store.set('psi.draft', null); tiles(); } }, 'Discard')),
      h('div.card.psi-intro', h('p', 'Formulas are a few lines of maths that draw on the panel, every pixel at once. Pick one to play with it, change a number and watch.'),
        h('div.row', h('button.pri', { id: 'psi-new', onclick: (e) => go({ name: '', src: STARTER }, e.currentTarget) }, '+ New formula'),
          h('span.cap', 'Written in Psi ', h('span.psi-mark', { title: 'Psi, the language formulas are written in' }, 'Ψ')))),
      ms.length > 0 && h('div.card', h('h3', 'Your formulas'), h('div.psi-tiles', { id: 'psi-mine' }, ms.map((f) => tile(f, true)))),
      G?.list().length > 0 && h('div.card', h('h3', 'On a GIF'), h('p.cap', 'GIFs with a Formula of their own: it plays over its GIF wherever the GIF plays.'),
        h('div.psi-tiles', { id: 'psi-ongif' }, G.list().map(gtile))),
      h('div.card', h('h3', 'Bundled'), h('p.cap', 'These come with the panel: clocks, screensavers, and looks that draw over what plays (pick a GIF to try them on).'),
        h('div.psi-tiles', { id: 'psi-ex' }, EX.map((f) => tile(f, false))),
        h('div.row', { style: 'margin-top:12px' }, h('a.btn', { id: 'psi-more', href: GALLERY(), target: app.demo ? null : '_blank', rel: 'noopener' }, 'More Formulas'),
          h('span.cap', 'In the online gallery: tunnels, plasma, fire and more. Open one there and send it to your panel.'))));
    if (cur) for (const t of gal.querySelectorAll('.psi-tile')) t.classList.toggle('cur', t._f?.src === cur.src && t._f.name === cur.name);
    // Two columns: the details are never empty (a sheet on a phone waits for a pick).
    else if (EX[0] && matchMedia('(min-width:1001px)').matches) pick(EX[0], false);
  }
  // GIFs' own Formulas (js/gifpsi.js; on a card): listed; the tiles fill in as they come into view.
  let th = null;
  const gifs = () => app.src && Promise.all([import('./gifpsi.js'), import('./thumbs.js').catch(() => null)]).then(async ([m, t]) => {
    G = m;
    th = t;
    await m.load();
    if (!B.editing) tiles();
  }).catch(() => {});
  // (Once loaded: before, there is nothing to draw them with.)
  on('gifpsi', () => { if (B?.live && !B.editing) tiles(); });
  B = { root, ed, tiles, pick, editing: false, draft: null };
  B.ready = Promise.all([psi(), app.device && import('./psishow.js').then((m) => { PS = m; m.init(shows, isOver, ctlOf); }), new Promise((res) => document.head.append(h('link', { rel: 'stylesheet', href: './formulas.css', onload: res, onerror: res }))), fetch('formulas.json').then((r) => r.json()).then((x) => { EX = Array.isArray(x) ? x.filter((f) => typeof f?.src == 'string') : []; }), S.load().then(async () => { await psi(); B.copied = await S.copyUp(); const bad = await S.prepare(() => toast('Getting your Formulas ready for the panel…')); if (bad.length) toast(`Couldn’t get ${bad.length == 1 ? '“' + bad[0] + '”' : bad.length + ' of your Formulas'} ready for the panel`, 'bad'); }, (e) => toast('Couldn’t read your Formulas on the panel: ' + (e.message || e), 'bad'))])
    // (Each says its own name: `[{src}]`.)
    .then(() => { EX = EX.map((f) => ({ ...f, name: nameOf(f) })); B.live = true; tiles(); copied(B.copied); gifs(); })
    .catch((e) => { clear(gal, h('div.card', h('p.bad', 'Formulas could not be loaded: ' + (e.message || e)))); });
}

// --- The editor (`#formulas/edit`)

// A file dropped beside the code while the editor is up: not opened by the browser in place of the page (once, for the module).
for (const k of ['dragover', 'drop']) addEventListener(k, (e) => { if (document.querySelector('#psi-src')?.offsetParent && !e.defaultPrevented && e.dataTransfer?.types.includes('Files')) e.preventDefault(); });

// Smart punctuation in Psi, straightened in the code as the compiler reads it (compile.rs): a comment is `--`
// or `//` to the line's end, outside a string, and left as written (a phone's — for `--` starts one); a string
// is `"` to the next `"` on its line, no escapes. Outside strings “ ” become " (opening or closing one), ‘ ’
// become ', — becomes -- and – becomes -. Inside one only ” is straightened (it closes it: a phone's keyboard
// closes a string with it); “ ‘ ’ – — there are its text (an apostrophe in a name stays one).
const SMART = /[\u201c\u201d\u2018\u2019\u2013\u2014]/;
const OUT = { '\u201c': '"', '\u201d': '"', '\u2018': "'", '\u2019': "'", '\u2013': '-', '\u2014': '--' };
// `d` going in after `pre` (its line's text before the caret), straightened where it is code.
export function unsmart(d, pre) {
  let q = false, rem = false, last = '', out = '';
  const walk = (c, keep) => {
    if (c === '\n') { q = rem = false; last = ''; return c; }
    if (rem) return c;
    const s = q ? (c === '\u201d' ? '"' : c) : OUT[c] || c;
    if (s === '"') q = !q;
    else if (!q && (s === '--' || ((s[0] === '-' || s[0] === '/') && last === s[0]))) rem = true;
    last = q ? '' : s.slice(-1);
    return keep ? c : s;
  };
  for (const c of pre) walk(c, true);
  for (const c of d) out += walk(c, false);
  return out;
}

// A slip that still compiles: a comma straight before a `+` (or `*`, `/`) inside a call's brackets, as in
// `hsv(0.7, + y*0.4, …)`: the `+` reads as a sign and the call gets a value more than meant. The first one:
// {at, left, right} (the comma's offset, the values either side, trimmed), else null. Comments and strings
// are skipped as the compiler reads them (compile.rs).
export function commaSlip(src) {
  const open = [];
  for (let i = 0; i < src.length; i++) {
    const c = src[i];
    if ((c === '-' || c === '/') && src[i + 1] === c) { while (i < src.length && src[i] !== '\n') i++; continue; }
    if (c === '"') { i++; while (i < src.length && src[i] !== '"' && src[i] !== '\n') i++; continue; }
    if (c === '(') open.push(i + 1);
    else if (c === ')') open.pop();
    else if (c === ',' && open.length) {
      const m = /^[ \t]*([+*/])/.exec(src.slice(i + 1));
      if (m && !(m[1] === '/' && src[i + 1 + m[0].length] === '/')) {
        // The values either side: to the comma or bracket before, and to the next one at this depth.
        let d = 0, e = i + 1;
        for (; e < src.length && src[e] !== '\n'; e++) {
          if (src[e] === '(') d++;
          else if (src[e] === ')') { if (!d--) break; } else if (src[e] === ',' && !d) break;
        }
        return { at: i, left: src.slice(open[open.length - 1], i).trim(), right: src.slice(i + 1, e).trim() };
      }
      open[open.length - 1] = i + 1;
    }
  }
  return null;
}

function editor() {
  // The name is the formula's `name` line (typed here, written there).
  const name = h('input', { type: 'text', id: 'psi-name', placeholder: 'Untitled formula', maxLength: 60, 'aria-label': 'Name', oninput: () => { B.draft.name = name.value; stash(); }, onchange: () => setTimeout(nameIn) });
  const setBtn = h('button', { id: 'psi-set-btn', 'aria-haspopup': 'dialog', title: 'Formula settings: name, about, controls, look', onclick: (e) => settings(e.currentTarget) }, '⚙ Settings');
  // (The site's page: no way back to a gallery, nothing saved there.)
  const head = h('div.card.psi-edhead', !PAGE && h('button', { id: 'psi-back', onclick: () => close(true) }, '‹ Formulas'), name, setBtn,
    !PAGE && h('button.pri', { id: 'psi-save', onclick: () => save().catch(() => {}) }, 'Save'));
  const saveB = head.querySelector('#psi-save');
  const said = saver(head);
  const ta = h('textarea', { id: 'psi-src', ...CODE, wrap: 'off', 'aria-label': 'Formula', 'aria-describedby': 'psi-err' });
  const hl = h('pre.psi-hl', { 'aria-hidden': 'true' }), gut = h('div.psi-gut', { 'aria-hidden': 'true' });
  const err = h('div.cap.bad', { id: 'psi-err', 'aria-live': 'polite' });
  const val = h('b.mono', { id: 'psi-num' });
  const pad = h('div.psi-pad', { id: 'psi-pad', role: 'slider', 'aria-label': 'Drag to change the number' }, '◀ ', val, ' ▶');
  const nudge = (k) => h('button.sm', { 'aria-label': k > 0 ? 'More' : 'Less', onpointerdown: (e) => e.preventDefault(), onclick: () => bump(k) }, k > 0 ? '+' : '−');
  const strip = h('div.psi-strip', { id: 'psi-scrub', hidden: true }, nudge(-1), pad, nudge(1));
  const help = h('button.sm', { id: 'psi-help', 'aria-haspopup': 'dialog', onclick: (e) => { const b = e.currentTarget; hint().then((m) => m.cheat(b, ta, ROOT())); } }, 'Cheat sheet');
  // The tour (the site's guide; on a panel, opendmd.dev's).
  const learn = h('a.btn.sm', { id: 'psi-learn', href: ROOT() + 'guide/psi-1.html', target: '_blank', rel: 'noopener' }, 'Learn Psi');
  const vers = h('button.sm', { id: 'psi-vers-btn', 'aria-haspopup': 'dialog', onclick: (e) => { const b = e.currentTarget; hist((m) => m.menu(b, { key: hkey(B.draft), cur: ta.value, back, site: !!PAGE })); } }, 'Earlier versions…');
  // (A tap on it leaves the caret in the code: the keyboard stays up.)
  const noFocus = (e) => { if (document.activeElement === ta) e.preventDefault(); };
  const canvas = h('canvas.panel', { id: 'psi-ed-panel', tabIndex: 0, 'aria-label': 'Preview (, and . step a frame)', onpointerdown: noFocus, onmousedown: noFocus });
  // The preview's time: paused (pv.hold, ms), a frame back or on, or dragged
  // through: the loop, or the first 10 s of one that goes on.
  const tr = h('input', { type: 'range', id: 'psi-t', min: 0, max: 0, value: 0, 'aria-label': 'Time', oninput: () => seek(Math.floor(+tr.value * grain()), +tr.value) });
  const tnow = h('span.mono', { id: 'psi-t-now' });
  // (Paused on the step on screen, as `,` and `.` step: a hold between two
  // steps would draw a picture the panel never shows, and the next `.` could
  // look like nothing. Unwrapped: over a GIF, past the first loop, a wrapped
  // step would put the GIF underneath back to its first time round.)
  const pz = h('button.sm', { id: 'psi-pause', onclick: () => { if (pv.hold != null) { seek(null); return; } const k = Math.floor(elapsed() / grain()); seek(Math.floor(k * grain()), k); } });
  const stp = (k) => h('button.sm', { id: k < 0 ? 'psi-t-back' : 'psi-t-on', 'aria-label': k < 0 ? 'A frame back' : 'A frame on', title: k < 0 ? 'A frame back (,)' : 'A frame on (.)', onclick: () => step(k) }, k < 0 ? '‹' : '›');
  // Keep the preview in view (odmd.psi.pin, this browser's; on unless turned off): formulas.css #psi-ed.pin.
  const pinB = h('button.sm', { id: 'psi-pin', 'aria-label': 'Keep the preview in view', title: 'Keep the preview in view while the code scrolls', onpointerdown: (e) => e.preventDefault(), onclick: () => pin(!el.classList.contains('pin'), 1) });
  pinB.innerHTML = '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="M10.3 1 15 5.7l-1.4 1.4-.9-.9-2.9 2.9.4 3.3-1.4 1.4-2.8-2.8L2.4 15H1v-1.4l3.6-3.6-2.8-2.8 1.4-1.4 3.3.4 2.9-2.9-.9-.9z"/></svg>';
  const trow = h('div.psi-time', pz, stp(-1), tr, stp(1), tnow, pinB);
  // (Pinned on a phone: one line, a tap for the rest, or Enter on it; formulas.css. Its tab stop and state only there.)
  const capAll = () => { cap.classList.toggle('all'); capKeys(); };
  const cap = h('div.cap', { id: 'psi-ed-cap', onclick: capAll, onkeydown: (e) => { if (cap.tabIndex >= 0 && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); capAll(); } } }), heavy = h('p.cap', { id: 'psi-heavy', hidden: true }, HEAVY);
  const sl = h('div.psi-sls', { id: 'psi-ed-sl' });
  // A formula that reads a built-in input: its controls (js/fconds.js).
  const cond = h('div', { hidden: true });
  let W = null;
  const under = overRow('psi-ed-under');
  // A GIF's own Formula (B.draft.gif): its frames, the one on screen lit, a tap holds on one; its loop against
  // the GIF's length; Play it on the panel (saved first); Save writes it to the GIF (js/gifpsi.js).
  const frames = h('div.psi-frames', { id: 'psi-frames', role: 'group', 'aria-label': 'The GIF’s frames' });
  // A frame held: the cues it can go in (`cue strike = 4, 12`), a tap puts it in or takes it out (cueTap).
  const cueRow = h('div.row.psi-cues', { id: 'psi-cues', hidden: true });
  const glSay = h('span.grow'), gloop = h('div.row.cap', { id: 'psi-ed-gloop', hidden: true }, glSay,
    h('button.sm', { id: 'psi-ed-gloop-set', onclick: () => edit(loopTo(ta.value, U.total)) }, 'Set the loop to the GIF’s length'));
  const gplay = app.device && h('button', { id: 'psi-ed-gplay', onclick: () => save().then(() => app.play(B.draft.gif), () => {}) }, 'Play it on the panel');
  const putE = putBtn('psi-ed-put', () => (ready() && good ? { ...live } : null));
  const look = LOOK() && h('button', { id: 'psi-ed-look', hidden: true, onclick: () => { if (ready()) setLook({ ...live }, () => keep()); } }, 'Set as the panel’s look');
  const boot = BOOT() && h('button', { id: 'psi-ed-boot', hidden: true, onclick: () => { if (ready()) setBoot({ ...live }, () => keep()); } }, 'Use at start-up');
  // Save a copy (one of yours): a new Formula beside it, the editor on the copy.
  const copyB = !PAGE && h('button', { id: 'psi-ed-copy', hidden: true, onclick: () => save('new').catch(() => {}) }, 'Save a copy');
  const touch = matchMedia('(pointer:coarse)').matches;
  // Colours (#rgb, #rrggbb): with the caret in one, a swatch at its line's
  // end opens the browser's colour picker; the colour picked goes in its
  // place, live while picking and one undo for the lot. `pend`, from the
  // picker opening to its change (or a click or key back in the text, or
  // focus elsewhere): the colour's range, the text it was and is now.
  // (Safari never focuses the picker: `pend` keeps the swatch up.)
  let ks = [], kt = null, pend = null;
  const hex = () => { const v = kp.value, w = pend.was, x = w.length == 4 && /^#(.)\1(.)\2(.)\3$/.test(v) ? '#' + v[1] + v[3] + v[5] : v; return /[A-F]/.test(w) ? x.toUpperCase() : x; };
  const open = () => { if (!pend && kt) { const was = ta.value.slice(kt.s, kt.e); pend = { s: kt.s, e: kt.e, was, now: was }; } };
  // The pick in, unless the text under it changed meanwhile (a `use` line pasted): then dropped.
  // (Tried with peek(): the text is left as it was until the pick lands.)
  const picked = () => { if (!pend) return; if (ta.value.slice(pend.s, pend.e) !== pend.was) { pend = null; peek(); return; } pend.now = hex(); peek(ta.value.slice(0, pend.s) + pend.now + ta.value.slice(pend.e)); };
  function done() {
    const p = pend;
    pend = null;
    if (p && p.now !== p.was && ta.value.slice(p.s, p.e) === p.was) { if (!touch) ta.focus({ preventScroll: true }); put(p, p.now); } else if (p) peek();
    swatch();
  }
  const away = () => setTimeout(() => { const f = document.activeElement; if (pend && f && f !== document.body && f !== kp && f !== ta) done(); else swatch(); });
  const kp = h('input', { type: 'color', id: 'psi-kp', hidden: true, title: 'Pick a colour', 'aria-label': 'Pick a colour',
    onpointerdown: open, onclick: open, oninput: picked, onchange: () => { picked(); done(); }, onblur: away });
  // A sprite from a picture (js/fimport.js, imported once one is chosen, dropped on the code or pasted
  // into it; never sent anywhere): a new one, or over `pto`, the sprite whose picture editor asked.
  let pto = null;
  const pic = (x, name = null) => import('./fimport.js').then((m) => m.open(x, { ta, put, peek, still, name, at: picB }), () => toast('Couldn’t open pictures here: reload the page', 'bad'));
  const pf = h('input', { type: 'file', id: 'psi-pic-file', accept: 'image/*,.svg', hidden: true, onchange: () => { const x = pf.files[0], n = pto; pf.value = ''; pto = null; if (x) pic(x, n); } });
  const pick = (name = null) => { pto = name; pf.click(); };
  const picB = h('button.sm', { id: 'psi-pic-btn', 'aria-haspopup': 'dialog', title: 'Make a sprite from a picture', onclick: () => pick() }, 'Picture…');
  const file = (d, k) => [...(d?.files || [])].find((x) => k || /^image\//.test(x.type));
  ta.addEventListener('dragover', (e) => { if (e.dataTransfer?.types.includes('Files')) e.preventDefault(); });
  ta.addEventListener('drop', (e) => { const x = file(e.dataTransfer, 1); if (x) { e.preventDefault(); pic(x); } });
  // (A picture pasted; text is pasted as ever, a picture beside it too, as a spreadsheet's copy puts one.)
  ta.addEventListener('paste', (e) => { const x = !e.clipboardData?.getData('text/plain') && file(e.clipboardData); if (x) { e.preventDefault(); pic(x); } });
  // Smart punctuation (a phone's keyboard, a paste from a document) straightened in the code as it goes in:
  // “ ” ‘ ’ to " and ', — to -- (a phone's -- comes back as one), – to -. A comment's text is left as written.
  // (A composition, as Firefox's and Android's keyboards send these, is never touched while it runs: what it
  // put in is straightened once it ends, as one edit after it, the caret where it was.)
  let comp = -1;
  ta.addEventListener('compositionstart', () => { comp = ta.selectionStart; });
  ta.addEventListener('compositionend', () => {
    const a = comp, e = ta.selectionEnd;
    comp = -1;
    if (a < 0 || e <= a) return;
    const d = ta.value.slice(a, e), v = ta.value;
    if (!SMART.test(d)) return;
    const t = unsmart(d, v.slice(v.lastIndexOf('\n', a - 1) + 1, a));
    if (t === d) return;
    // (After the composition's own input event: the browser has finished with the text.)
    setTimeout(() => {
      if (ta.value !== v || document.activeElement !== ta) return;
      ta.setSelectionRange(a, e);
      document.execCommand('insertText', false, t);
    });
  });
  ta.addEventListener('beforeinput', (e) => {
    const d = e.data ?? e.dataTransfer?.getData('text/plain');
    if (e.isComposing || !d || !SMART.test(d) || !/^insert(Text|FromPaste|FromDrop)$/.test(e.inputType)) return;
    const t = unsmart(d, ta.value.slice(ta.value.lastIndexOf('\n', ta.selectionStart - 1) + 1, ta.selectionStart));
    if (t === d) return;
    e.preventDefault();
    document.execCommand('insertText', false, t);
  });
  // One card: the preview (kept in view while pinned), the sliders, the
  // error over the code, the code, the actions.
  const top = h('div.psi-top', canvas, trow, cap, under, frames, cueRow, gloop);
  top.addEventListener('keydown', (e) => { if ((e.key === ',' || e.key === '.') && e.target !== tr && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); step(e.key === '.' ? 1 : -1); } });
  // (.psi-band: the preview and the sliders, one box only while pinned on a wide screen.)
  const band = h('div.psi-band', top, h('div.psi-sl2', sl, heavy));
  const edb = h('div.card.psi-edb', band, cond, err,
    h('div.psi-code', h('div.psi-src', { translate: 'no' }, gut, h('div.psi-wrap', hl, ta, kp)), strip,
      h('div.row.acts', help, learn, vers, picB, pf, h('span.cap', touch ? 'Tap a number, then drag the bar under the code to try other values; tap a colour to pick another' : 'Drag a number (or Alt + ↑ ↓) to try other values; click a colour to pick another · Tab indents: Esc, then Tab, leaves the code (or goes to the colour)'))),
    h('div.psi-acts', PAGE ? [h('div.row.acts', PAGE.acts), h('p.cap', { id: 'psi-ed-pnote' }, PAGE.note)] : [h('div.row.acts', showBtn('psi-ed-show', () => live), gplay, plBtn('psi-ed-pl', () => ({ ...live }), () => keep()), look, putE, boot, copyB, h('button', { id: 'psi-ed-gif', onclick: (e) => { if (ready()) toGif(B.draft, e.currentTarget); } }, 'Save as GIF…'),
      h('button', { id: 'psi-ed-code', onclick: () => copyCode({ src: ta.value }) }, 'Copy code'),
      h('button', { id: 'psi-ed-submit', onclick: (e) => { if (ready()) submit(e.currentTarget, B.draft); } }, 'Submit to the gallery…')), h('p.cap', NOTE()), h('p.cap', { id: 'psi-ed-gnote' }, 'Save keeps it with the GIF: it plays over the GIF wherever the GIF plays.')]));
  const el = h('div', { id: 'psi-ed' }, head, edb);
  // The actions: beside the preview on a wide screen (in the band, so they stay as at rest when it sticks, and
  // come before the code as they show), after the code on a narrower one.
  const acts = edb.querySelector('.psi-acts'), wide = matchMedia('(min-width:1001px)');
  const place = () => (wide.matches ? band : edb).append(acts);
  wide.addEventListener('change', place);
  place();
  // Pinned: the box that sticks (the band, else the preview; none on a short screen) tells its height
  // (--pin-h: the error line sticks under it, the page's scroll padding keeps the caret clear of both) and
  // wears a shadow while stuck. Pressed, the code stays where it was on the screen.
  const stuckBox = () => [band, top].find((x) => el.classList.contains('pin') && getComputedStyle(x).position === 'sticky');
  const pinTop = () => parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--pin-top')) || 0;
  // (The observer once formulas.css is in: its rootMargin is the header's height.)
  let io = null;
  const pinned = () => {
    const x = stuckBox(), R = document.documentElement.style;
    R.setProperty('--pin-h', (x ? x.offsetHeight : 0) + 'px');
    R.setProperty('--pin-e', (x ? err.offsetHeight : 0) + 'px');
    if (io || !getComputedStyle(document.documentElement).getPropertyValue('--pin-top')) return;
    io = new IntersectionObserver((es) => { for (const e of es) e.target.classList.toggle('stuck', e.target === stuckBox() && e.intersectionRatio > 0 && e.intersectionRatio < 1 && e.boundingClientRect.top < pinTop() + 1); },
      { rootMargin: `-${pinTop() + 1}px 0px 0px 0px`, threshold: [0, 1] });
    io.observe(band);
    io.observe(top);
  };
  const ro = new ResizeObserver(pinned);
  for (const x of [band, top, err]) ro.observe(x);
  // (A window made shorter can unstick it without changing its size.)
  addEventListener('resize', pinned);
  const narrow = matchMedia('(max-width:760px) and (min-height:420px)');
  function capKeys() {
    const k = el.classList.contains('pin') && narrow.matches;
    cap.tabIndex = k ? 0 : -1;
    if (k) { cap.setAttribute('role', 'button'); cap.setAttribute('aria-expanded', cap.classList.contains('all')); } else { cap.removeAttribute('role'); cap.removeAttribute('aria-expanded'); cap.removeAttribute('tabindex'); }
  }
  narrow.addEventListener('change', capKeys);
  function pin(on, pressed) {
    const c = el.querySelector('.psi-code'), y = c.getBoundingClientRect().top;
    el.classList.toggle('pin', on);
    pinB.setAttribute('aria-pressed', on);
    pinned();
    for (const x of [band, top]) { x.classList.remove('stuck'); io?.unobserve(x); io?.observe(x); }
    capKeys();
    if (!pressed) return;
    store.set('psi.pin', on);
    scrollBy(0, c.getBoundingClientRect().top - y);
  }
  pin(store.get('psi.pin', true));
  // The screen's top below the pinned preview (and its error line), else 0.
  const clear0 = () => { const x = stuckBox(); return x ? Math.max(0, x.getBoundingClientRect().bottom + err.offsetHeight) : 0; };
  let pv = null, toks = [], bad = null, num = null, good = null;
  // The site's What costs most and Tidy up (js/fcost.js, never on the panel): the last compile, told.
  let fc = null, fcs = [null];
  if (PAGE || app.demo) import('./fcost.js').then((m) => { fc = m.cost({ ta, gut, code: el.querySelector('.psi-code'), help, put }); fc.seen(...fcs); }, () => {});
  // What the preview plays: the last text that compiled, with the sliders as they are.
  // (`gif`: a GIF's own Formula, drawn in step with its GIF, its cues too: draw().)
  const live = { get name() { return B.draft.name; }, get gif() { return B.draft.gif; }, get src() { return good; }, get a() { return B.draft.a; }, get b() { return B.draft.b; }, get c() { return B.draft.c; }, get w() { return cond.hidden ? null : W?.w; } };

  // The draft kept in this browser (the web app's; the site's page tells its own of each change).
  const stash = PAGE ? () => PAGE.changed?.() : debounce(() => store.set('psi.draft', B.draft), 300);
  // (The steps are the preview's own, a refresh or two or four, through the loop's whole length, as played.)
  const gifOn = () => B.draft?.gif && U?.path === B.draft.gif && G;
  const grain = () => (pv.over ? pv.d || D : period(pv.d || D)), len = () => (gifOn() ? U.total : pv.loopMs === 0 ? FOREVER : pv.loopMs || 8000), elapsed = () => pv.hold ?? performance.now() - pv.t0;
  // The step shown: the one held at (`pv.hi`, kept as an index: a refresh
  // that doesn't divide 1000, 117 Hz, makes the steps fractional ms, and
  // floored ms read back as an index land on the one before), else the
  // step the time is in.
  const shownStep = () => (pv.hold != null && pv.hi != null ? pv.hi : Math.floor(elapsed() / grain()));
  // Held at `ms` (step `i` when known), or (null) playing on from where it was held.
  function seek(ms, i = null) {
    if (ms == null) { pv.t0 = performance.now() - pv.hold; pv.hold = null; } else pv.hold = Math.max(0, ms);
    pv.hi = ms == null ? null : i;
    pv.dirty = true;
    kick();
    tick();
  }
  // Held on the GIF's frame `k`, this time round (the strip's tap); its cues offered (cueMarks).
  function onFrame(k) {
    const st = (k ? U.end[k - 1] : 0) + Math.floor(elapsed() / U.total) * U.total;
    seek(st, Math.floor(st / grain()));
  }
  // The strip: the GIF's frames (at most 400).
  function frameStrip() {
    frames.lit = -1;
    clear(frames, gifOn() ? U.f.slice(0, 400).map((px, k) => {
      const c = h('canvas', { width: 128, height: 32 }), img = new ImageData(128, 32);
      for (let p = 0, q = 0; p < 12288; p += 3, q += 4) img.data.set([px[p], px[p + 1], px[p + 2], 255], q);
      c.getContext('2d').putImageData(img, 0, 0);
      return h('button', { 'data-k': k, title: `Frame ${k}: hold on it, put it in a cue`, 'aria-label': `Hold on frame ${k}`, onclick: () => onFrame(k) }, c, h('span', String(k)));
    }) : []);
    frames.hidden = !gifOn();
    shown = cueSaid = '';
    loopSay();
    cueMarks();
  }
  // The cues as written (read from the text, working or not): `[[name, [frames], line's match], …]`.
  // (`CUE`: a cue line, its frames and a comment after them apart.)
  const cuesOf = (src = ta.value) => [...src.matchAll(CUE)].map((m) => [m[2], m[3].split(',').map((f) => f.trim()).filter((f) => /^\d{1,4}$/.test(f)).map(Number), m]);
  // Each frame in a cue says so under its number (`4 strike`). Held (a frame tapped, paused, stepped): the
  // frame on screen's row, a button a cue (pressed when the frame is in it) and New cue, which asks for its
  // name in place (`naming`: the frame it was asked on), `hit` (hit2, …) to start with.
  let cueSaid = '', naming = null;
  const heldK = () => (pv?.hold != null && gifOn() ? G.clock(U.d, pv.hold).k : null);
  const cueFree = (cs) => { const used = new Set([...cs.map((x) => x[0]), ...ta.value.match(/[A-Za-z_]\w*/g) || []]); let n = 'hit'; for (let i = 2; used.has(n); i++) n = 'hit' + i; return n; };
  // Why a name won't do as a new cue's ('' when it will).
  const badName = (n, cs) => !/^[A-Za-z_]\w*$/.test(n) ? 'Letters, digits and _, not starting with a digit' : /^[abc]$/.test(n) ? 'a, b and c are the controls’ letters' : cs.some((c) => c[0] === n) || new RegExp(`(^|[^.\\w])${n}\\b`).test(ta.value.replace(/(--|\/\/).*$/gm, '')) ? `${n} is a name already` : '';
  function cueMarks() {
    const cs = gifOn() ? cuesOf() : [], k = heldK(), on = k != null;
    if (naming != null && naming !== k) naming = null;
    if (cueSaid === (cueSaid = JSON.stringify([cs, k, naming]))) return;
    for (const b of frames.children) {
      const n = +b.dataset.k, inn = cs.filter((c) => c[1].includes(n)).map((c) => c[0]);
      b.classList.toggle('cue', inn.length > 0);
      b.lastChild.textContent = inn.length ? `${n} ${inn.join(' ')}` : String(n);
      b.title = `Frame ${n}${inn.length ? ` (in ${inn.join(', ')})` : ''}: hold on it, put it in a cue`;
    }
    cueRow.hidden = !on;
    if (!on) return;
    if (naming != null) {
      const inp = h('input', { id: 'psi-cue-name', value: cueFree(cs), 'aria-label': `The new cue’s name (frame ${k} in it)`, maxlength: 24, size: 10, spellcheck: false, autocapitalize: 'off',
        oninput: () => { const w = badName(inp.value.trim(), cs); inp.setCustomValidity(w); inp.title = w; ok.disabled = !!w; },
        // (Its own keys: `,` and `.` step the preview elsewhere in it.)
        onkeydown: (e) => { e.stopPropagation(); if (e.key === 'Enter') { e.preventDefault(); if (!ok.disabled) ok.click(); } else if (e.key === 'Escape') { e.preventDefault(); naming = null; cueMarks(); } } });
      const ok = h('button.sm', { id: 'psi-cue-add', onclick: () => { const n = inp.value.trim(); naming = null; cueTap(n, k); } }, 'Add');
      clear(cueRow, h('span.cap', `Frame ${k}: a new cue`), inp, ok, h('button.sm', { id: 'psi-cue-cancel', onclick: () => { naming = null; cueMarks(); } }, 'Cancel'));
      inp.focus({ preventScroll: true });
      inp.select();
      return;
    }
    const full = (c) => c[1].length >= 8, inAny = cs.some((c) => c[1].includes(k));
    clear(cueRow, h('span.cap', `Frame ${k}:`), cs.map((c) => {
      const inIt = c[1].includes(k);
      return h('button.sm', { 'data-cue': c[0], 'aria-pressed': String(inIt), disabled: !inIt && full(c), title: inIt ? `Take frame ${k} out of ${c[0]}` : full(c) ? `${c[0]} has 8 frames, the most a cue has` : `Put frame ${k} in ${c[0]}: since(${c[0]}) starts again when it goes up`, onclick: () => cueTap(c[0], k) }, inIt ? '✓ ' + c[0] : (cs.length > 1 || inAny ? '+ ' : 'Add to ') + c[0]);
    }), cs.length < 4 && h('button.sm', { id: 'psi-cue-new', title: `A new cue with frame ${k} in it`, onclick: () => { naming = k; cueMarks(); } }, cs.length ? 'New cue' : 'Add to a cue'));
  }
  // Frame `k` into cue `name` (out, when it is in; a cue of its own when there is none of that name).
  function cueTap(name, k) {
    const cs = cuesOf(), c = cs.find((x) => x[0] === name);
    const fs = c ? (c[1].includes(k) ? c[1].filter((x) => x !== k) : [...c[1], k]) : [k];
    // (A cue's frames in its line, the comment after them kept; a new one, or one with none left, by P.declare: in among the declarations.)
    const v = ta.value, m = c?.[2], line = `cue ${name} = ${fs.join(', ')}`;
    edit(c && fs.length ? v.slice(0, m.index) + m[1] + ' ' + fs.join(', ') + v.slice(m.index + m[1].length + m[3].length) : T(() => P.declare(v, 'cue', c ? cs.indexOf(c) : 1e9, c ? '' : line), v));
    cueMarks();
  }
  // Its loop against the GIF's length (a loop of the GIF's length keeps `t` and the GIF together).
  // Only for one timed by `t` or `phase` (gif.t is the GIF's own whatever its loop).
  function loopSay() {
    const i = good && gifOn() ? info(good) : [];
    gloop.hidden = !(i[4] > 0 && i[4] !== U.total && readsT(good)) || !!PAGE?.keepLoop;
    if (!gloop.hidden) glSay.textContent = `Its loop is ${i[4] / 1000} s; the GIF’s is ${U.total / 1000} s.`;
  }
  underSet.push(() => { if (pv && B.draft?.gif) frameStrip(); });
  function step(k) {
    const g = grain(), n = Math.max(1, Math.floor(len() / g));
    let i = shownStep() + k;
    // (Over a GIF, unwrapped: the GIF under it has a length of its own.)
    if (pv.loopMs !== 0 && !pv.over) i = (i % n + n) % n;
    i = Math.max(0, i);
    seek(Math.floor(i * g), i);
  }
  let shown = '';
  function tick() {
    const g = grain(), n = Math.max(1, Math.floor(len() / g)), k = shownStep(), i = pv.loopMs === 0 ? k : k % n, held = pv.hold != null;
    // (Only what changed: it runs every frame.)
    if (shown === (shown = `${n} ${i} ${g} ${held}`)) return;
    cueMarks();
    tr.max = n - 1;
    tr.value = Math.min(i, n - 1);
    const c = gifOn() && G.clock(U.d, elapsed());
    // (On its GIF: where the GIF is, gif.t into its loop, its frame and which time round.)
    tnow.textContent = c ? `${((c.t - c.laps * c.T) / 1000).toFixed(2)} s · frame ${c.k} · loop ${c.laps + 1}` : `t = ${(Math.floor(i * g) / 1000).toFixed(2)} s`;
    if (c && frames.lit !== c.k) {
      frames.children[frames.lit]?.classList.remove('on');
      const b = frames.children[(frames.lit = c.k)];
      b?.classList.add('on');
      // (The strip itself scrolled, never the page: the lit frame in view.)
      if (b && (b.offsetLeft < frames.scrollLeft || b.offsetLeft + b.offsetWidth > frames.scrollLeft + frames.clientWidth)) frames.scrollLeft = b.offsetLeft - (frames.clientWidth - b.offsetWidth) / 2;
    }
    pz.textContent = held ? '▶' : '❚❚';
    pz.setAttribute('aria-label', held ? 'Play' : 'Pause');
    top.classList.toggle('held', held);
  }
  // Back to an earlier version (js/fhist.js; the site's page's draft): only
  // the lines that differ, as typed, so undo takes it away again (true when it can).
  function back(v) {
    for (const k of 'abc') if (typeof v[k] == 'number') B.draft[k] = v[k];
    const s = ta.value, [a, e] = span(s, v.src);
    ta.focus({ preventScroll: true });
    const typed = document.activeElement === ta;
    if (a < s.length - e || a < v.src.length - e) put({ s: a, e: s.length - e }, v.src.slice(a, v.src.length - e));
    if (v.name && !ctlOf({ src: v.src })?.name) { B.draft.name = name.value = v.name; }
    paint();
    compile();
    return typed;
  }
  // Numbers (a unary minus included), comments and the error, drawn under the (transparent) text.
  function paint() {
    const s = ta.value, m = marks(s, bad);
    toks = m.toks;
    ks = m.cols;
    hl.innerHTML = m.html + '\n';
    const n = s.split('\n').length, el = bad && s.slice(0, bad[0]).split('\n').length;
    gut.innerHTML = Array.from({ length: n }, (_, k) => (k + 1 === el ? `<b>${k + 1}</b>` : k + 1)).join('\n');
    fc?.paint(n);
    ta.style.height = `calc(${Math.max(8, n + 1) * 1.5}em + 18px)`;
  }
  const build = debounce(() => compile(), 150);
  // `use Plasma as p`: one of yours or an example put in as a function,
  // `fn p(x, y) { … }` (pkg-psi asFunction; the shared text stands alone),
  // once the caret is off the line — every one (`all`) before saving or
  // sharing. Never the formula itself; at most 16 a time. One it can't put
  // in: {s, e, why}.
  function paste(all) {
    for (let k = 0; ; k++) {
      const s = ta.value, cl = s.slice(0, ta.selectionStart).split('\n').length, me = name.value.trim().toLowerCase();
      const m = [...s.matchAll(/^([ \t]*)use[ \t]+(.+?)[ \t]+as[ \t]+([A-Za-z_]\w*)[ \t]*$/gm)]
        .find((m) => all || document.activeElement !== ta || s.slice(0, m.index).split('\n').length !== cl);
      if (!m) return;
      const n = m[2].trim(), at = { s: m.index, e: m.index + m[0].length }, i = m[1];
      const f = [...mine(), ...EX].find((x) => x.name.toLowerCase() === n.toLowerCase() && (x.id == null || x.id !== B.draft.id) && x.name.toLowerCase() !== me);
      if (!f || k > 15) return { ...at, why: k > 15 ? 'too many formulas put in at once' : n.toLowerCase() === me ? 'a formula can’t be put inside itself' : `there’s no formula called “${n}” in yours or the bundled ones` };
      const fn = T(() => P.asFunction(f.src, m[3]), '');
      if (!fn) return { ...at, why: `“${f.name}” can’t be put in as a function: only a formula with one colour line can (no layers, drawing, tables, sprites or palettes)` };
      const t = `${i}-- ${f.name}\n${fn.replace(/^/gm, i)}`, c = ta.selectionStart;
      // Before saving or sharing: focused, so one undo takes it back. Not on
      // opening a draft or a link (no phone keyboard, the name keeps focus).
      if (all) ta.focus({ preventScroll: true });
      put(at, t);
      // The caret stays where it was (one undo takes the paste back).
      const q = c > m.index ? c + t.length - m[0].length : c;
      ta.setSelectionRange(q, q);
      const lp = (x) => +(x.match(/^loop\s+([\d.]+)/m) || [0, 8])[1];
      toast(`“${f.name}” is in as ${m[3]}(x, y): draw it with ${m[3]}(x, y) as a last line` + (lp(f.src) > lp(s) ? `; its loop (${lp(f.src)} s) is longer than this formula’s — try loop ${lp(f.src)}` : ''));
    }
  }
  // A use line it couldn't paste: said, and returned (nothing is saved or shared).
  function compile(all) {
    const f = B.draft, miss = paste(all);
    f.src = ta.value;
    // (A frame's cues, from the text as it is now.)
    cueMarks();
    // (The module restarting: the next compile catches up.)
    const ok = miss ? false : T(() => P.compile(f.src), null);
    if (ok == null) return;
    if (ok) hold(f.src); else held = null;
    if (ok) {
      bad = null;
      err.textContent = '';
      // (It compiles: a slip that reads as something else, as a hint, never in the compiler's way.)
      const slip = commaSlip(f.src);
      err.classList.toggle('bad', !slip);
      err.classList.toggle('hint', !!slip);
      if (slip) {
        const line = f.src.slice(0, slip.at).split('\n').length;
        clear(err, h('button.txt', { id: 'psi-hint-line', onclick: () => goLine(slip.at) }, `Line ${line}`), ': A comma starts a new value. Did you mean ',
          h('code', `${slip.left} ${slip.right}`), '? ', h('button.sm', { id: 'psi-hint-fix', onclick: () => put({ s: slip.at, e: slip.at + 1 }, '') }, 'Fix it'));
      }
      const i = info(f.src);
      cap.textContent = about(i, HZ(), !!ctlOf(f)?.look);
      cap.title = TIP(i);
      heavy.hidden = est(i) <= 8000 && !refused(i);
      heavy.textContent = refused(i) ? TOO_HEAVY(i) + '. Simplify it: noise, len, sqrt, atan2 and dividing by a changing value cost the most' : HEAVY;
      heavy.classList.toggle('bad', refused(i));
      under.hidden = !(i[5] & 32);
      if (putE) putE.hidden = !(i[5] & 32);
      const c = ctlOf(f);
      if (look) look.hidden = !c?.look;
      if (boot) boot.hidden = !light(i);
      // Its `name` line, typed in the text: the name.
      if (c?.name != null) f.name = c.name;
      if (document.activeElement !== name) name.value = f.name || '';
      el.dataset.steps = i[0];
      delete el.dataset.err;
      good = f.src;
      top.classList.remove('stale');
      sliders(sl, f, () => { stash(); pv.dirty = true; PS?.follow(live); });
      // (What it reads, while the module holds it.)
      // (A GIF's own, on its GIF: gif.* are the GIF's, not tried out.)
      const bi = i[5] & 128 && JSON.parse(T(() => P.builtins(), '[]')).filter((k) => !(B.draft?.gif && k.name.startsWith('gif.')));
      cond.hidden = !bi?.length;
      if (bi?.length) import('./fconds.js').then((m) => { (W ??= m.conditions(P, cond)).keys(bi, i[5] & 16); });
      play(pv, live, i);
      PS?.follow(live);
      loopSay();
      fcs = [f.src, est(i)];
      fc?.seen(...fcs);
    } else {
      fcs = [null];
      fc?.seen(null);
      bad = miss ? [miss.s, miss.e] : T(() => P.errorAt(), [0, 0]);
      top.classList.toggle('stale', good != null);
      const line = ta.value.slice(0, bad[0]).split('\n').length, at = bad, was = ta.value;
      el.dataset.err = line;
      const msg = miss ? miss.why : T(() => P.error(), '');
      // "Line N" takes the caret there; Fix it (only on the text it was for).
      err.classList.add('bad');
      err.classList.remove('hint');
      clear(err, h('button.txt', { id: 'psi-err-line', onclick: () => goLine(at[0]) }, `Line ${line}`), ': ', msg.split('`').map((t, k) => (k % 2 ? h('code', t) : t)));
      // Its code, linked to the language reference's entry (the editor's
      // own messages, `miss`, have none); one with a suggestion, Fix it.
      const shown = err.textContent;
      if (!miss) errRef(msg).then((r) => {
        if (!r || err.textContent !== shown) return;
        const c = +r.code.slice(1), q = msg.split('`'), x = (c != 201 && c != 202 || /did you mean/.test(msg)) && q[2 * FIX[c] + 1], o = c == 218 && q[3], k = o ? ta.value.lastIndexOf(o, at[1]) : 0, to = o ? [k, k + o.length] : at;
        if (x && k >= 0) err.append(' ', h('button.sm', { id: 'psi-fix', title: `Write ${x.replace('…', '')}`, onclick: () => { if (ta.value === was) fix(to, x, c); } }, 'Fix it'));
        err.append(' ', h('a.ecode', { href: r.href, target: '_blank', rel: 'noopener', title: 'What this error means' }, r.code));
      });
      paint();
    }
    stash();
    return miss;
  }
  // Before saving or sharing: every use line pasted, or nothing happens.
  const ready = () => { const m = compile(true); if (m) toast(`First fix line ${ta.value.slice(0, m.s).split('\n').length}: ${m.why}`, 'bad'); return !m; };
  ta.addEventListener('input', () => { paint(); scrubbable(); build(); HN?.update(true); });
  ta.addEventListener('blur', () => HN?.close());
  // The names at the caret and the cheat sheet (js/fhint.js), from the first key.
  let HN = null, hm = null;
  const hint = () => (hm ??= import('./fhint.js').then((m) => { HN = m.hint({ ta, put, measure, after: strip, touch }); HN.update(true); return m; }));
  // A suggestion put in (`…` where the caret goes, a placeholder chosen).
  function fix(at, x, c) {
    const k = x.indexOf('…'), t = x.replace('…', ''), q = k >= 0 ? [k, k] : c == 206 ? [t.length - 2, t.length - 1] : c == 207 ? [6, 7] : [t.length, t.length];
    ta.focus({ preventScroll: true });
    put({ s: at[0], e: at[1] }, t);
    ta.setSelectionRange(at[0] + q[0], at[0] + q[1]);
  }
  function goLine(p) {
    ta.focus({ preventScroll: true });
    ta.setSelectionRange(p, p);
    const r = ta.getBoundingClientRect(), y = r.top + parseFloat(getComputedStyle(ta).lineHeight) * (ta.value.slice(0, p).split('\n').length - 1);
    scrollBy({ top: y - (clear0() + innerHeight) / 2, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  }
  ta.addEventListener('scroll', () => { hl.scrollLeft = ta.scrollLeft; swatch(); });

  // Draggable numbers: under the pointer (a mouse or pen, straight in the
  // text), Alt+↑↓ at the caret, and on touch the strip under the code.
  // Edits go through insertText so the browser's undo has them.
  const at = (pos) => toks.find((t) => t.s <= pos && pos <= t.e);
  // Always as typed (the browser's undo keeps it: setRangeText would wipe
  // its history). Not focused (a phone's strip, a picker): focused for it
  // with no keyboard (inputmode none), then back where focus was.
  // (The focus moved for it blurs a field, whose change may ask for this
  // same edit again meanwhile: `putting`, that one is dropped.)
  let putting = false;
  function put(t, text) {
    if (putting) return;
    putting = true;
    const f = document.activeElement, away = f !== ta;
    try {
      if (away) { ta.inputMode = 'none'; ta.focus({ preventScroll: true }); }
      ta.setSelectionRange(t.s, t.e);
      document.execCommand('insertText', false, text);
      t.e = t.s + text.length;
      ta.setSelectionRange(t.e, t.e);
      if (away) { if (f && f !== document.body) f.focus({ preventScroll: true }); else ta.blur(); ta.inputMode = ''; }
    } finally { putting = false; }
  }
  // A text tried without touching the textarea (a number dragged, a colour
  // or a stroke picked: each lands once, with put()): drawn in the code and
  // played (Show on panel follows when it lands). peek() goes back to the
  // text as it is: the last version that worked, else nothing playing.
  function peek(src) {
    if (src == null) { paint(); if (good) play(pv, live, info(good)); else if (pv) pv.f = null; return; }
    hl.innerHTML = marks(src).html + '\n';
    if (T(() => P.compile(src), false)) { hold(src); play(pv, { ...live, src }, info(src)); }
  }
  // Below zero is fine (a minus that would make `--`, a comment, gets brackets).
  function fmt(t, v, d) {
    const x = (Math.abs(v) < 10 ** -d / 2 ? 0 : v).toFixed(d);
    return x[0] === '-' && ta.value[t.s - 1] === '-' ? `(${x})` : x;
  }
  const decs = (t) => (ta.value.slice(t.s, t.e).split('.')[1] || '').replace(/\D/g, '').length;
  const num0 = (t) => parseFloat(ta.value.slice(t.s, t.e).replace(/[()]/g, ''));
  function bump(k, t = num) {
    if (!t) return;
    const d = decs(t), step = d ? 10 ** -d : 1;
    put(t, fmt(t, num0(t) + k * step, d));
    paint();
    num = at(t.s) || at(t.s + 1);
    scrubbable();
  }
  function scrubbable() {
    num = ta.selectionStart === ta.selectionEnd || document.activeElement !== ta ? at(ta.selectionStart) : null;
    strip.hidden = !num || !touch;
    if (num) pad.setAttribute('aria-valuenow', val.textContent = ta.value.slice(num.s, num.e));
    swatch();
  }
  // The colour swatch: beside the colour the caret is in, or hidden; left
  // as it is while the picker is open.
  function swatch() {
    blocks();
    const f = document.activeElement, p = ta.selectionStart;
    if (pend) return;
    if (f !== ta) { if (f !== kp) kp.hidden = true; return; }
    kt = p === ta.selectionEnd ? ks.find((t) => t.s <= p && p <= t.e) : null;
    if ((kp.hidden = !kt)) return;
    const v = ta.value.slice(kt.s, kt.e), row = ta.value.slice(0, kt.s).split('\n').length - 1, s = getComputedStyle(ta), lh = parseFloat(s.lineHeight);
    let col = 0;
    for (const c of ta.value.split('\n')[row]) col += c === '\t' ? 2 - (col % 2) : 1;
    kp.value = v.length == 4 ? '#' + [...v.slice(1)].map((c) => c + c).join('') : v;
    // Past the line's end (held inside the box), so it covers no text there is room for.
    kp.style.left = `${Math.max(0, Math.min(ta.clientLeft + parseFloat(s.paddingLeft) + (col + 1) * measure() - ta.scrollLeft, ta.clientWidth - kp.offsetWidth))}px`;
    kp.style.top = `${ta.clientTop + parseFloat(s.paddingTop) + (row + 0.5) * lh - kp.offsetHeight / 2}px`;
  }
  // Sprites' pictures and palettes (js/fsprite.js, imported for a formula with one): a button at the one the caret is in.
  let SP = null;
  function blocks() {
    if (SP) return SP.caret?.();
    if (/^[ \t]*(sprite[ \t]+\w+(?:[ \t]*\[[^\]\n]*\])?[ \t]*\{|palette[ \t]+\w+[ \t]*=)/m.test(ta.value)) SP = import('./fsprite.js').then((m) => { SP = m.blocks({ ta, put, peek, measure, row, picture: pick }); SP.caret(); }, () => { SP = null; });
  }
  ta.addEventListener('blur', away);
  // Back in the text: the pick so far goes in as one undo step.
  ta.addEventListener('pointerdown', () => { if (pend) done(); });
  ta.addEventListener('keydown', () => { if (pend) done(); });
  ta.addEventListener('focus', () => { if (pend) done(); });
  document.addEventListener('selectionchange', () => { if (document.activeElement === ta) { scrubbable(); HN?.update(); if (/^\s*use\s/m.test(ta.value)) build(); } });
  ta.addEventListener('keydown', (e) => {
    hint();
    // (Esc arms leaving by Tab, the list's Esc too.)
    const was = esc;
    esc = e.key === 'Escape';
    if (HN?.key(e)) return;
    if (e.altKey && (e.key === 'ArrowUp' || e.key === 'ArrowDown') && at(ta.selectionStart)) {
      e.preventDefault();
      bump((e.key === 'ArrowUp' ? 1 : -1) * (e.shiftKey ? 10 : 1), at(ta.selectionStart));
    } else keys(e, was);
  });
  // Typing code: Enter keeps the line's indent (after `{`, a line further in
  // and the `}` under it), `}` on an indent steps back, Tab and Shift+Tab
  // put two spaces in or take them out (Esc, then Tab, leaves the field);
  // Ctrl/Cmd+S saves, Ctrl/Cmd+Enter shows it on the panel. As typed
  // (insertText), so undo has them.
  let esc = false;
  function keys(e, was) {
    const s = ta.value, a = ta.selectionStart, z = ta.selectionEnd, l0 = s.lastIndexOf('\n', a - 1) + 1, ind = /^[ \t]*/.exec(s.slice(l0, a))[0], k = e.key, mod = e.ctrlKey || e.metaKey;
    const ins = (t, from = a, to = z) => { e.preventDefault(); ta.setSelectionRange(from, to); document.execCommand('insertText', false, t); };
    // (The site's page saves nothing: Ctrl+S there is the browser's.)
    if (mod && k.toLowerCase() === 's' && !PAGE) { e.preventDefault(); save().catch(() => {}); } else if (mod && k === 'Enter') { const b = el.querySelector('#psi-ed-show'); if (b) { e.preventDefault(); b.click(); } } else if (mod || e.altKey || e.isComposing) return;
    else if (k === 'Enter' && !e.shiftKey) {
      const end = s.indexOf('\n', z), rest = s.slice(z, end < 0 ? s.length : end), shut = /^\s*\}/.test(rest);
      if (!/\{[ \t]*$/.test(s.slice(l0, a))) return ins('\n' + ind);
      ins(`\n${ind}  ` + (shut ? '\n' + ind : (s.match(/\{/g) || []).length > (s.match(/\}/g) || []).length ? `\n${ind}}` : ''));
      ta.setSelectionRange(a + ind.length + 3, a + ind.length + 3);
    } else if (k === '}' && a === z && a > l0 && ind.length === a - l0) {
      // (On the line over a `}` already there, as Enter after `{` leaves: onto it.)
      const n = s.slice(a).match(/^\n([ \t]*)\}/);
      if (n && l0 && n[1] === ind.slice(0, -2) && (s.match(/\{/g) || []).length <= (s.match(/\}/g) || []).length) ins(`\n${n[1]}}`, l0 - 1, a + n[0].length);
      else ins(ind.slice(0, -2) + '}', l0);
    }
    else if (k === 'Tab' && !was) {
      if (a === z && !e.shiftKey) return ins('  ');
      const end = s.indexOf('\n', z > a && s[z - 1] === '\n' ? z - 1 : z), e1 = end < 0 ? s.length : end, b = s.slice(l0, e1), t = e.shiftKey ? b.replace(/^( {1,2}|\t)/gm, '') : b.replace(/^/gm, '  ');
      e.preventDefault();
      if (t === b) return;
      ins(t, l0, e1);
      if (a === z) { const q = Math.max(l0, a - b.length + t.length); ta.setSelectionRange(q, q); } else ta.setSelectionRange(l0, l0 + t.length);
    }
  }
  // Where a pointer is in the text (monospace, no wrapping, tabs of 2).
  function posAt(e) {
    const r = ta.getBoundingClientRect(), s = getComputedStyle(ta);
    const cw = measure(), lh = parseFloat(s.lineHeight);
    const x = (e.clientX - r.left - parseFloat(s.paddingLeft) - ta.clientLeft + ta.scrollLeft) / cw;
    const y = e.clientY - r.top - parseFloat(s.paddingTop) - ta.clientTop + ta.scrollTop;
    const lines = ta.value.split('\n'), row = Math.floor(y / lh);
    if (row < 0 || row >= lines.length || x < 0) return -1;
    let col = 0, k = 0;
    for (const l = lines[row]; k < l.length; k++) {
      const w = l[k] === '\t' ? 2 - (col % 2) : 1;
      if (x < col + w) break;
      col += w;
    }
    return k < lines[row].length ? lines.slice(0, row).reduce((a, l) => a + l.length + 1, 0) + k : -1;
  }
  let cw = 0, cwFont = '';
  function measure() {
    const f = getComputedStyle(ta).fontSize;
    if (f !== cwFont) {
      const m = h('span', { style: 'position:absolute;visibility:hidden;white-space:pre' }, '0'.repeat(20));
      hl.append(m);
      cw = m.getBoundingClientRect().width / 20;
      m.remove();
      cwFont = f;
    }
    return cw;
  }
  // A drag starts once the pointer has moved 4 px sideways: a click or a
  // selection is the browser's as usual.
  let drag = null;
  function dragFrom(t, e) {
    drag = { t, x0: e.clientX, was: ta.value.slice(t.s, t.e), v0: num0(t), d: decs(t), moved: false, id: e.pointerId, el: e.currentTarget };
    drag.now = drag.was;
  }
  function dragMove(e) {
    if (!drag || e.pointerId !== drag.id) return false;
    const dx = e.clientX - drag.x0;
    if (!drag.moved) {
      if (Math.abs(dx) < 4) return true;
      drag.moved = true;
      drag.el.setPointerCapture(e.pointerId);
    }
    const step = (drag.d ? 10 ** -drag.d : 1) * (e.shiftKey ? 10 : 1);
    const text = fmt(drag.t, drag.v0 + Math.round(dx / 4) * step, drag.d);
    if (text !== drag.now) { drag.now = text; peek(ta.value.slice(0, drag.t.s) + text + ta.value.slice(drag.t.e)); }
    if (drag.el === pad) pad.setAttribute('aria-valuenow', val.textContent = text);
    return true;
  }
  ta.addEventListener('pointermove', (e) => {
    if (dragMove(e)) return;
    if (e.pointerType !== 'touch') { const p = posAt(e); ta.style.cursor = p >= 0 && at(p) ? 'ew-resize' : ''; }
  });
  ta.addEventListener('pointerdown', (e) => {
    if (e.pointerType === 'touch' || e.button) return;
    const p = posAt(e), t = p >= 0 && at(p);
    if (t) dragFrom(t, e);
  });
  const end = (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    // One undo step for the whole drag: what it came to, typed in once.
    if (drag.moved) { if (drag.now !== drag.was) { if (drag.el !== pad) ta.focus({ preventScroll: true }); put(drag.t, drag.now); } else peek(); }
    drag = null;
    scrubbable();
  };
  ta.addEventListener('pointerup', end);
  // (A number in the selection, as an undo leaves it: dragged, it is the number's drag, not the text's.)
  ta.addEventListener('dragstart', (e) => { if (drag) e.preventDefault(); });
  ta.addEventListener('pointercancel', end);
  // (Or the capture lost, or the window left mid-drag: it ends where it got to.)
  ta.addEventListener('lostpointercapture', end);
  pad.addEventListener('lostpointercapture', end);
  addEventListener('blur', () => { if (drag) end({ pointerId: drag.id }); });
  pad.addEventListener('pointerdown', (e) => { if (num) { e.preventDefault(); dragFrom(num, e); } });
  pad.addEventListener('pointermove', dragMove);
  pad.addEventListener('pointerup', end);
  pad.addEventListener('pointercancel', end);

  // The text replaced by `t`: only the part that changed, typed in (put():
  // one undo step, the history kept), the caret where it was (moved along
  // when the change is before it); then compiled at once.
  function edit(t) {
    if (putting) return;
    const s = ta.value, [a, e] = span(s, t), b = s.length - e, d = t.length - s.length, c = [ta.selectionStart, ta.selectionEnd];
    if (a >= b && a >= t.length - e) { paint(); compile(); return; }
    put({ s: a, e: b }, t.slice(a, t.length - e));
    const at = (k) => (k <= a ? k : k >= b ? k + d : t.length - e);
    ta.setSelectionRange(at(c[0]), at(c[1]));
    paint();
    compile();
  }
  // How much of `s` and `t` is the same at the start and at the end.
  function span(s, t) {
    let a = 0, e = 0;
    while (a < s.length && a < t.length && s[a] === t[a]) a++;
    while (e < s.length - a && e < t.length - a && s[s.length - 1 - e] === t[t.length - 1 - e]) e++;
    return [a, e];
  }
  // The name field's text as the `name` line, unless it is that already.
  const nameIn = () => { if (P && (ctlOf({ src: ta.value })?.name || '') !== declText(name.value, MAX_NAME)) named(name.value); };
  // The `name` line set to `v` (taken out when empty).
  function named(v) {
    const t = declText(v, MAX_NAME);
    if (P) edit(P.declare(ta.value, 'name', 0, t ? `name "${t}"` : ''));
  }
  // The settings sheet (js/fsheet.js), over this text: edits go in as typed.
  async function settings(btn) {
    if (!good) { toast('Fix the formula first: it doesn’t work yet', 'bad'); return; }
    const back = () => { if (good) play(pv, live, info(good)); };
    (await import('./fsheet.js')).sheet({
      P, f: B.draft, look: LOOK() && !B.draft?.gif, own: !!B.draft?.gif, get: () => ta.value, put: edit, keep,
      moved: () => { stash(); pv.dirty = true; sliders(sl, B.draft, () => { stash(); pv.dirty = true; PS?.follow(live); }); PS?.follow(live); },
      preview: (src) => (src ? play(pv, { ...live, src }, info(src)) : back()),
    }, btn);
  }

  // Saved where yours live (js/fstore.js): on the panel, a file it plays. One of yours whose name was changed
  // asks first: a new Formula (the original left as it was) or the same one renamed (what refers to it follows).
  // `how`: 'new' (Save a copy, or Save as new: a new one, the editor on it), 'rename', else as it comes.
  // A name another of yours has is never taken silently: a numbered one is offered.
  // (One save at a time: Save, Save a copy and the saves before a playlist line, the look or the start-up show
  // are off while one runs and a moment after (a double tap is one tap), and one asked for meanwhile is dropped.)
  let saving = false;
  async function save(how) {
    if (saving) throw new Error('not saved');
    if (!ready()) throw new Error('it doesn’t work yet');
    saving = true;
    for (const b of [saveB, copyB]) if (b) b.disabled = true;
    try { return await (B.draft.gif ? saveGif() : saving1(how)); } finally {
      setTimeout(() => {
        saving = false;
        for (const b of [saveB, copyB]) if (b) b.disabled = false;
      }, 600);
    }
  }
  // The prompt by what the user pressed: that button if it is on screen (an implicit save: a playlist line, the
  // look, the start-up show), else Save, brought into view.
  function anchor() {
    const a = document.activeElement?.closest?.('button');
    if (a && a !== saveB && a.isConnected && a.offsetParent && el.contains(a)) return a;
    saveB.scrollIntoView({ block: 'nearest' });
    return saveB;
  }
  // A GIF's own: its two files, by the GIF's name (js/gifpsi.js); its name, if any, its `name` line.
  async function saveGif() {
    const f = B.draft;
    nameIn();
    const src = ta.value;
    let r;
    await said(async () => {
      // (Its GIF still there: one deleted, or moved, while this was open is never written to.)
      const st = await app.src.stat(f.gif).catch(() => null);
      if (st && !st.exists) throw new Error(`“${G.title(f.gif)}” isn’t on the card any more`);
      await G.write(f.gif, src);
      hist((m) => m.keep(hkey(f), { ...f, src }, 's'));
      f.src = src;
      f.base = sig(f);
      stash();
      r = { ...live };
    });
    if (!r) throw new Error('not saved');
    return r;
  }
  async function saving1(how) {
    const f = B.draft, n0 = name.value, src0 = ta.value;
    f.name = name.value.trim() || `My formula ${mine().length + 1}`;
    const was = f.id != null ? (f.was ?? f.name) : null;
    if (!how && was != null && f.name !== was) {
      const k = await choose(`Save as a new Formula, or rename “${was}”?`, ['Save as new', `Rename “${was}”`, 'Cancel'], anchor());
      if (k < 0 || k > 1) { f.name = n0.trim() || f.name; throw new Error('not saved'); }
      how = k ? 'rename' : 'new';
    }
    const fresh = how === 'new' || f.id == null;
    // (A copy with the name it had: the next free number. Another of yours with this name: asked.)
    let nm = how === 'new' && f.name === was ? freeName(f.name, namesBut(null), true) : f.name;
    const n2 = freeName(nm, namesBut(fresh ? null : f.id));
    if (n2 !== nm) {
      const k = await choose(`Another of your Formulas is called “${nm}”.`, [`Save it as “${n2}”`, 'Cancel'], anchor());
      if (k !== 0) throw new Error('not saved');
      nm = n2;
    }
    f.name = nm;
    name.value = f.name;
    // The name is its `name` line (written on the field's change: here too, in case none came).
    nameIn();
    const src = ta.value, k0 = hkey(f);
    // The text as it was opened (or last saved), kept first, so what is replaced can be had back.
    const opened = f.id != null && !fresh && f.base ? f.base.slice(0, f.base.lastIndexOf('\n\0')) : null;
    let r;
    const done = said(async () => {
      let rec;
      try {
        rec = await S.put(fresh ? { name: f.name, src, a: f.a, b: f.b, c: f.c } : { id: f.id, file: f.file, name: f.name, src, a: f.a, b: f.b, c: f.c });
      } catch (e) {
        // Nothing half made (js/fstore.js takes a new one's source away again): the name and text as they were,
        // so trying again asks the same and numbers the same.
        f.name = n0.trim();
        name.value = n0;
        if (ta.value !== src0) edit(src0);
        throw e;
      }
      if (fresh && f.id != null) {
        // A new one from one of yours: its own Earlier versions from here (the original keeps its own).
        f.id = rec.id;
        delete f.file;
        delete f.hk;
        toast(`“${f.name}” is saved as a new Formula; “${was}” is as it was`, 'ok');
        hist((m) => m.keep(hkey(f), { ...f, src }, 's'));
      } else {
        f.id = rec.id;
        hist((m) => {
          m.move(k0, hkey(f));
          if (opened != null && opened !== src) m.keep(hkey(f), { ...f, name: was ?? f.name, src: opened }, 'o');
          m.keep(hkey(f), { ...f, src }, 's');
        });
      }
      f.was = f.name;
      if (copyB) copyB.hidden = false;
      if (rec.file) f.file = rec.file;
      f.src = src;
      f.base = sig({ src, name: f.name });
      stash();
      r = { ...live, file: f.file };
    });
    return done.then(() => { if (!r) throw new Error('not saved'); return r; });
  }
  // The Formula as saved (its file, on the panel), for a playlist line or
  // the look: saved first when it changed or never was.
  const keep = () => (B.draft.file && !dirty(B.draft) && B.draft.src === good ? Promise.resolve({ ...live, file: B.draft.file }) : save());


  return {
    el,
    open(f) {
      PS?.drop(live);
      B.draft = f;
      f.base ??= sig(f);
      // (One of yours: the name it was saved with, to tell a rename; a draft kept before there was one, its record's.)
      if (f.id != null) f.was ??= mine().find((x) => x.id === f.id)?.name ?? f.name;
      if (copyB) copyB.hidden = f.id == null;
      // A GIF's own (js/gifpsi.js): over its GIF, in step; formulas.css hides what doesn't apply to one.
      el.classList.toggle('gifmode', !!f.gif);
      // (On the site's page, whose own styles win over formulas.css: its GIF stays, no other picked over it.)
      if (PAGE) for (const b of el.querySelectorAll('#psi-ed-under-pick, #psi-ed-under-clear')) b.style.display = f.gif ? 'none' : '';
      const bk = el.querySelector('#psi-back');
      if (bk) bk.textContent = f.gif ? '‹ Back' : '‹ Formulas';
      name.placeholder = f.gif ? 'Its name (optional)' : 'Untitled formula';
      if (f.gif && G && U?.path !== f.gif) app.previewBytes(f.gif).then((b) => loadGif(G.title(f.gif), b, f.gif, true), (e) => toast(`Couldn’t read the GIF: ${e.message || e}`, 'bad'));
      name.value = f.name || '';
      ta.value = f.src;
      bad = null;
      good = null;
      W?.reset();
      paint();
      if (!pv) { pv = view(canvas); pv.tick = tick; }
      pv.hold = pv.hi = null;
      compile();
      frameStrip();
      under.upd();
      tick();
      scrubbable();
      if (matchMedia('(pointer:fine)').matches) ta.focus({ preventScroll: true });
    },
    // After a restart: the module is new, compile the text again.
    again() { if (B.editing) compile(); },
    // The site's page: the text as typed (`paste`: every `use` line pasted
    // first, null when one can't be), whether it works, its info() and controls().
    now(paste) { if (paste && !ready()) return null; const src = ta.value, ok = good === src; return { name: B.draft.name, src, a: B.draft.a, b: B.draft.b, c: B.draft.c, ok, info: ok ? info(src) : [], ctl: ok ? ctlOf({ src }) : null }; },
    // The name field's change, if it hasn't landed (leaving the editor).
    flush: () => nameIn(),
    // Its settings sheet (Settings › Panel's Change…).
    settings: () => settings(setBtn),
    back,
  };
}

// The site's Formula page (/f/): the editor alone, on the demo's files,
// with `f` in it. `o`: {acts (its buttons), note (the line under them),
// key (its Earlier versions'), changed() (on every edit)}. Returns {P,
// now(paste), back(v)} (pkg-psi; the text now; a draft or version put back).
// `f.gif` ({name, bytes}: the Studio's Add a Formula, a gallery GIF with its
// Formula): `f` is that GIF's own Formula, drawn over it in step; the page's
// own buttons save it (nothing is written to a card).
export async function editorPage(el, f, o) {
  PAGE = o;
  await psi();
  let gif = null;
  if (f.gif?.bytes) {
    G ??= await import('./gifpsi.js');
    const name = String(f.gif.name || 'GIF').replace(/\.gif$/i, '');
    gif = `/gifs/${name.replace(/[^\w-]+/g, '_')}.gif`;
    await loadGif(name.replace(/_/g, ' '), f.gif.bytes, gif, true);
    if (U?.path !== gif) gif = null;
  }
  EX = await fetch(new URL('../demo/formulas.json', location.href)).then((r) => r.json()).then((x) => (Array.isArray(x) ? x.filter((e) => typeof e?.src == 'string') : []), () => []);
  B = { root: el, editing: true, tiles() {}, draft: null };
  B.ed = editor();
  el.append(B.ed.el);
  el.classList.add('psied');
  B.ed.open(B.draft = gif ? { ...opened(f), gif } : opened(f));
  return { P, now: (paste) => B.ed.now(paste), back: B.ed.back };
}

// Into the editor from the gallery (the way back is the browser's); a
// draft not saved yet is only replaced when the user says so.
function go(f, at, sheet) {
  const d = unsaved(), to = (x) => () => { B.draft = x; B.pushed = true; B.sheet = sheet && x === f; app.go('formulas/edit'); };
  f.base = sig(f);
  if (d) ask(`Replace “${d.name || 'Untitled formula'}”? It isn’t saved yet.`, ['Replace it', to(f)], ['Keep editing it', to(d)], at);
  else to(f)();
}
function edit() {
  if (!P) return; // the module didn't load: the gallery says so; a link waits for a reload
  const pg = app.psiGif;
  app.psiGif = null;
  if (pg) { gifEdit(pg); return; }
  B.draft ??= stored() || { name: '', src: STARTER };
  let later;
  // From Settings › Panel's Change…: that Formula (yours as saved), its settings open.
  const pe = app.psiEdit, m = pe?.f.mine && mine().find((x) => x.id === pe.f.id);
  app.psiEdit = null;
  if (pe) B.sheet = 1;
  const ext = app.psiOpen;
  app.psiOpen = null;
  if (ext || pe) {
    const f = m ? { ...m } : opened(ext || pe.f), d = unsaved();
    f.base ??= sig(f);
    // Yours as saved (the site's, saved as it arrived): Save keeps to its file.
    if (ext?.id != null) { f.id = ext.id; if (ext.file) f.file = ext.file; }
    if (ext?.hk) f.hk = ext.hk;
    // Not saved (it doesn't work yet): a draft not saved yet, kept over a reload.
    if (ext?.unsaved) f.base = '';
    B.pushed = !!pe;
    if (d && sig(d) !== sig(f)) later = () => ask(`Open “${f.name}”? “${d.name || 'Untitled formula'}” isn’t saved yet and will be replaced.`, ['Open it', () => { B.ed.open(f); if (pe) B.ed.settings(); }], ['Keep mine', () => {}]);
    else B.draft = f;
    if (later) B.sheet = 0;
    else if (ext?.unsaved) store.set('psi.draft', f);
  }
  B.editing = true;
  B.root.classList.add('psied');
  B.ed.open(B.draft);
  scrollTo(0, 0);
  later?.();
  if (B.sheet) { B.sheet = 0; setTimeout(() => B.ed.settings(), 0); }
}
// Its GIF renamed, moved or deleted (js/gifpsi.js follow, which keeps the
// stored draft too): the draft follows, or, its GIF gone, is a Formula
// of no GIF's, still not saved.
on('gifsmoved', (done) => {
  const d = B?.draft, p = d?.gif && done.find((x) => x.from.toLowerCase() === d.gif.toLowerCase());
  if (!p) return;
  if (p.to) {
    Object.assign(d, { gif: p.to, hk: 'G' + p.to.toLowerCase() });
    if (U?.path === p.from) { U.path = p.to; U.name = G?.title(p.to) ?? U.name; for (const fn of underSet) fn(); }
  } else {
    delete d.gif;
    delete d.hk;
    if (B.editing) { toast(`“${G?.title(p.from) ?? 'Its GIF'}” was deleted: its Formula wasn’t saved, and is a draft of its own now`, 'bad'); B.ed.open(d); }
  }
});
// A GIF's own Formula in the editor (`app.psiGif`, {path, fresh}: the
// Library's Edit its Formula or Add a Formula › Write a new one, Formulas' On a
// GIF): its text, or the starter with the GIF's length for a new one, as a
// draft on that GIF. Save writes it to the GIF.
async function gifEdit({ path, fresh }) {
  G ??= await import('./gifpsi.js');
  const t = G.title(path);
  // (Only none, a 404, means a new one: a read that failed opens nothing, and so never writes over it.)
  let src = null;
  if (!fresh) {
    try { src = await G.read(path); } catch (e) {
      toast(`Couldn’t read “${t}”’s Formula: ${e.message || e}`, 'bad');
      B.pushed = true;
      close(true);
      return;
    }
  }
  B.editing = true;
  B.root.classList.add('psied');
  B.pushed = true;
  if (src == null) {
    if (U?.path !== path) await app.previewBytes(path).then((b) => loadGif(t, b, path, true), () => {});
    src = G.starter(U?.path === path ? U.total : 1000);
  }
  const f = { name: G.nameIn(src), src, gif: path, hk: 'G' + path.toLowerCase() };
  // (A new one is a draft not saved yet: Continue editing has it.)
  f.base = src === G.cached(path) ? sig(f) : '';
  const d = unsaved(), go = () => { B.draft = f; B.ed.open(f); scrollTo(0, 0); };
  if (d && sig(d) !== sig(f) && d.gif !== path) ask(`Open “${t}”’s Formula? “${d.name || (d.gif ? G.title(d.gif) + '’s Formula' : 'Untitled formula')}” isn’t saved yet and will be replaced.`, ['Open it', go], ['Keep mine', () => { B.ed.open(B.draft = d); }]);
  else if (d?.gif === path) { B.draft = d; B.ed.open(d); } else go();
}
function close(nav) {
  B.ed.flush();
  B.editing = false;
  B.root.classList.remove('psied');
  closeMenu();
  B.tiles();
  if (nav) { if (B.pushed) history.back(); else location.replace('#formulas'); }
  B.pushed = false;
}
