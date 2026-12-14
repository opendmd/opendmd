// A GIF's details are its file name: `/gifs/<Category>/<PLATFORM>_<Title_
// Words>_<NN>[_<author>].gif` is the whole of its metadata, read by the
// core's parser everywhere (Library, playlists, the device's filters). So
// giving a GIF a title, a platform, a category or an author means naming
// it, and changing them means renaming it. This module (loaded when Add
// GIFs, Edit details or Delete is first used) holds:
//
// - addDialog(files, opts): a title, platform, category and author for
//   each picked GIF, the name they make shown as it is typed. The title is
//   guessed from the file's own name (its tags when it follows the grammar;
//   else separators to spaces, a trailing number and download noise gone),
//   and left empty — and required — when the name is a hash or a random
//   string. Resolves to [{file, category, name}] for Library's upload.
// - editDialog(path, opts): the same fields for a GIF on the card; saving a
//   change renames it (renameGif).
// - renameGif(from, to), removeGif(path, name): js/refs.js's relink — the
//   device moves the GIF, its prepared copy, its Smooth motion line and its
//   failure line (or deletes it), then every playlist that names it, every
//   playlist's overrides, the user's tags and smart playlists follow.
// - bulkMove(paths, opts), bulkRename(paths, opts), bulkDelete(paths): the
//   Library's Select › More ▾, for many GIFs at once: each name picked as
//   one GIF's is (the next free number where it lands, none alike).
//
// The name is built by the core (`NameFields`, through the art module's
// `buildName`: the main module has no room for it, and these dialogs load
// the art module anyway to prepare what they add), which refuses anything
// that would not read back as the same fields. The number is the next free
// one for that platform and title in the category. The copy says title,
// platform, category, author — the name's details. "Tag" is only ever the
// user's own (js/tags.js), never a part of the name; never bucket or a
// copy's path.

import { app, listOr, platName } from './state.js';
import { art } from './artmod.js';
import { authorOf } from './gifs.js';
import { $, h, clear, toast, base, enc, label, niceName, byNice } from './util.js';
import * as G from './gifpsi.js';

const WHY = {
  title: 'Give it a title',
  'title-char': 'A title can’t have _ " * / : < > ? \\ | or accented letters',
  platform: 'That is not a platform name',
  category: 'A folder name can’t have / " * : < > ? \\ | or accented letters',
  author: 'An author is one word of letters and digits, 3 or more, like “pixelkid42”',
  'needs-platform': 'An author needs a platform',
  'too-long': 'That name is too long: shorten the title',
};
const lc = (s) => s.toLowerCase();

// --- Guessing a title from a file's own name ---------------------------------

// Hash-like or random names (`QT6JDNGFS3Q4OO6GBKO4LBW2ZZ4MO375`, a UUID,
// hex, a long run with hardly a vowel): nothing to guess from.
export function looksRandom(s) {
  const t = s.replace(/[\s_.-]+/g, '');
  if (t.length < 10) return false;
  const letters = t.replace(/[^a-z]/gi, '');
  const vowels = letters.replace(/[^aeiouy]/gi, '').length;
  return /^[0-9a-f]{8}-?[0-9a-f]{4}-?/i.test(s)
    || (/^[A-Z0-9]+$/.test(t) && /\d/.test(t))
    || (/^[0-9a-f]+$/i.test(t) && /\d/.test(t))
    || (letters.length >= 8 && vowels / letters.length < 0.2)
    || (!/[\s_-]/.test(s) && t.length >= 16 && (t.match(/\d/g) || []).length >= 3);
}

const NOISE = /\((\d+)\)|@\dx|\b(copy|final|ezgif|giphy|downloaded|download|animated|optimi[sz]ed|compressed|resized|min|hd|\d+x\d+|\d+px)\b/gi;

// {title, platform?, author?, flags?} from a picked file's name.
export function guess(name) {
  const stem = name.replace(/\.gif$/i, '');
  if (looksRandom(stem)) return { title: '' };
  const e = app.wasm.parsePath('/gifs/x/' + name);
  if (e.platform) {
    const author = authorOf(e);
    return { title: e.title, platform: e.platform, author, flags: e.flags.filter((f) => f !== author) };
  }
  let t = stem.replace(/[_.-]+/g, ' ').replace(NOISE, ' ').replace(/\s+\d+\s*$/, '').replace(/\s+/g, ' ').trim();
  if (looksRandom(t)) t = '';
  return { title: t && t[0].toUpperCase() + t.slice(1) };
}

// --- Names on the card --------------------------------------------------------

// Per category: its file names (lowercased) and, per platform + title, the
// highest number in use. Listed once per dialog.
// `exact`: listed in full, not from the device's names file (which can
// miss a GIF added since): for moves, where a name met costs a retry.
export function listings(known, exact) {
  const got = new Map();
  return (c) => {
    if (!got.has(c)) {
      // A new category has nothing in it (and listing it would be a 404).
      got.set(c, (known.includes(c) ? ((!exact && app.src.names) || app.src.list).call(app.src, `/gifs/${c}`).catch(() => []) : Promise.resolve([])).then((files) => {
        const names = new Set(), max = new Map();
        for (const f of files) {
          if (f.dir) continue;
          names.add(lc(f.name));
          const e = app.wasm.parsePath(`/gifs/${c}/${f.name}`);
          const k = key(e.platform, e.title);
          max.set(k, Math.max(max.get(k) || 0, e.variant ?? 1));
        }
        return { names, max };
      }));
    }
    return got.get(c);
  };
}
const key = (platform, title) => `${platform || ''}|${app.wasm.normalizeTitle(title)}`;

// --- The dialog -------------------------------------------------------------

const CSS = `.dlg{position:fixed;inset:0;z-index:25;background:#000b;overflow:auto;padding:40px 16px;overscroll-behavior:contain}
.dlg>.card{width:min(820px,100%);margin:0 auto}
.dlg h2{margin-bottom:4px}
.dl-item{display:grid;grid-template-columns:128px minmax(0,1fr);gap:12px;padding:12px 0;border-top:1px solid var(--line)}
.dl-item img{width:128px;aspect-ratio:4/1;object-fit:contain;background:#000;image-rendering:pixelated;border-radius:4px}
.dl-item .form{grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:8px}
.dl-item .dl-title{width:100%}
.dl-name{margin-top:8px;word-break:break-all}
.dl-top{grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:8px;margin:12px 0}
.dl-more{margin-top:4px}.dl-more>summary{color:var(--mut);font-size:13px;cursor:pointer}.dl-more .form{grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:8px;margin:4px 0}
.dl-err{font-size:13px;margin-top:4px}
.dl-item input.bad{border-color:var(--bad)}
.dl-foot{justify-content:flex-end;margin-top:12px}
@media (max-width:600px){.dlg{padding:0}.dlg>.card{border-radius:0;min-height:100%;margin:0}.dl-item{grid-template-columns:88px minmax(0,1fr);gap:8px}.dl-item img{width:88px;margin-top:24px}}`;

let styled = false;
// The dialogs' stylesheet, once (Add GIFs' fitting step, js/fit.js, uses it too).
export function dlgStyle() { if (!styled) { document.head.append(h('style', CSS)); styled = true; } }

// One dialog, one or more items; resolves to the items' results on OK, or
// null on Cancel. `batch` (Add GIFs): one Folder for them all, at the top,
// and with more than one GIF one Platform for all as well; each GIF then
// asks only for its title, its own platform and author (and the name it
// gets on the card) folded under Details. Edit details shows every field.
async function dialog({ title, intro, files, inits, ok, opts, keep, batch }) {
  const m = await art();
  dlgStyle();
  const listing = listings(opts.categories);
  const urls = [];
  const plats = [...new Set([...m.platforms(), ...(opts.platforms || [])])].sort();
  const platOpts = () => [h('option', { value: '' }, 'None'), plats.map((p) => h('option', { value: p }, m.consoleName(p) || p))];
  let cats = [...new Set([...opts.categories, ...inits.map((i) => i.category).filter(Boolean)])].sort(byNice);
  const folder = batch && catSelect();
  const many = batch && inits.length > 1, same = new Set(inits.map((i) => i.platform || ''));
  // (Each its own: the GIFs' names say different platforms.)
  const allPlat = many && h('select', { id: 'dl-plat-all', 'aria-label': 'Platform for all' }, same.size > 1 && h('option', { value: '*' }, 'Each its own'), platOpts());
  if (allPlat) {
    allPlat.value = same.size > 1 ? '*' : [...same][0];
    allPlat.onchange = () => { if (allPlat.value !== '*') for (const it of items) it.platform.value = allPlat.value; refresh(); };
  }
  const items = inits.map((init, i) => row(init, i, files?.[i]));
  if (folder) fillCats(folder, inits[0]?.category);
  // (A GIF that came with its Formula keeps it if its box is ticked.)
  const okBtn = h('button.pri', { id: 'dl-ok', disabled: true, onclick: () => done(items.map((it) => it.out && { ...it.out, psi: it.fx?.checked ? it.init.psi : null })) }, ok);
  const el = h('div.dlg', { id: 'dl', role: 'dialog', 'aria-modal': 'true' },
    h('div.card', h('h2', title), h('p.muted', intro),
      batch && h('div.form.dl-top', h('label.stack', 'Folder', folder), allPlat && h('label.stack', 'Platform', allPlat)),
      items.map((it) => it.el),
      h('div.row.dl-foot', h('button', { id: 'dl-cancel', onclick: () => done(null) }, 'Cancel'), okBtn)));
  let done;
  const result = new Promise((res) => { done = (v) => { el.remove(); removeEventListener('keydown', esc); for (const u of urls) URL.revokeObjectURL(u); urls.length = 0; urls.gone = 1; res(v); }; });
  const esc = (e) => e.key === 'Escape' && done(null);
  addEventListener('keydown', esc);
  document.body.append(el);
  items[0]?.title.focus();
  refresh();
  return result;

  // A Folder select; New folder… asks for a name and adds it to every one.
  function catSelect() {
    const sel = h('select', { className: 'dl-cat', 'aria-label': 'Folder' });
    sel.onchange = () => {
      if (sel.value === '\n') {
        const c = (prompt('Name of the new folder') || '').trim();
        if (c && !cats.includes(c)) cats = [...cats, c].sort(byNice);
        for (const x of folder ? [folder] : items.map((it) => it.category)) fillCats(x, x === sel ? c || x.cat : x.cat);
      }
      refresh();
    };
    return sel;
  }

  function row(init, i, file) {
    const title = h('input', { type: 'text', className: 'dl-title', value: init.title || '', placeholder: 'What it shows', required: true, 'aria-label': 'Title' });
    const platform = h('select', { className: 'dl-plat', 'aria-label': 'Platform' }, platOpts());
    platform.value = init.platform || '';
    const category = folder || catSelect();
    const author = h('input', { type: 'text', className: 'dl-author', value: init.author || '', placeholder: 'optional', 'aria-label': 'Author' });
    const name = h('div.cap.mono.dl-name');
    const err = h('div.bad.dl-err');
    let src = '';
    if (file) urls.push(src = URL.createObjectURL(file));
    else if (init.path && !app.src.memory) src = enc(init.path);
    const img = src || init.path ? h('img', src ? { src, alt: '' } : { alt: '' }) : h('div');
    // (The web demo's card is in memory: the GIF's bytes, as an object URL.)
    if (!src && init.path) app.previewBytes(init.path).then((b) => { if (!urls.gone) urls.push(img.src = URL.createObjectURL(new Blob([b], { type: 'image/gif' }))); }, () => {});
    const plat = h('label.stack', 'Platform', platform), by = h('label.stack', 'Author', author);
    // Details: what a GIF rarely needs, and the name it gets on the card.
    const more = h('details.dl-more', h('summary', 'Details'), h('div.form', many && plat, batch && by), file && h('div.cap.mono', file.name), name);
    // A GIF that came with a Formula of its own (a Download from a panel): kept with it, unless unticked.
    const fx = init.psi != null && h('input', { type: 'checkbox', className: 'dl-fx', checked: true });
    const it = {
      fx,
      title, platform, category, author, init, file, out: null, more,
      el: h('div.dl-item', { 'data-i': i },
        img,
        h('div',
          h('div.form', h('label.stack', 'Title', title), !many && plat, !batch && h('label.stack', 'Folder', category), !batch && by),
          fx && h('label.cap', fx, G.nameIn(init.psi) ? [' Comes with a Formula: ', h('b', G.nameIn(init.psi))] : ' Comes with a Formula of its own'),
          err, more)),
      name, err,
    };
    if (!folder) fillCats(category, init.category);
    for (const c of [title, author]) c.addEventListener('input', refresh);
    platform.onchange = () => { if (allPlat && allPlat.value !== platform.value) allPlat.value = items.every((x) => x.platform.value === platform.value) ? platform.value : '*'; refresh(); };
    return it;
  }

  function fillCats(sel, value) {
    clear(sel, cats.map((c) => h('option', { value: c }, niceName(c))), h('option', { value: '\n' }, 'New folder…'));
    sel.value = cats.includes(value) ? value : cats.includes(opts.category) ? opts.category : cats[0] || '';
    sel.cat = sel.value;
  }

  // Every item's name: the next free number, and no two alike in the dialog.
  async function refresh() {
    const t = (refresh.t = (refresh.t || 0) + 1);
    okBtn.disabled = true;
    const taken = new Set();
    let bad = 0;
    for (const it of items) {
      const c = it.category.cat = it.category.value;
      const f = { title: it.title.value.trim(), platform: it.platform.value || null, category: c, author: it.author.value.trim() || null, flags: it.init.flags || [], ordinal: null };
      it.author.placeholder = f.platform ? 'optional' : 'optional · needs a platform';
      const l = await listing(c);
      if (t !== refresh.t) return;
      const { path = null, why = '' } = pickName(m, f, l, keep, taken);
      it.out = path && { file: it.file, category: c, name: base(path), path };
      it.title.classList.toggle('bad', !f.title);
      it.name.textContent = path ? `Its name on the card: ${base(path)}${app.device ? ` in ${niceName(c)}` : ''}` : '';
      it.err.textContent = why;
      // A problem with what Details holds (the platform, the author): open.
      if (why && why !== WHY.title && !it.opened) it.opened = it.more.open = true;
      Object.assign(it.el.dataset, { name: path ? base(path) : '', error: why ? 'yes' : '' });
      if (path) taken.add(lc(path)); else bad++;
    }
    okBtn.disabled = bad > 0;
  }
}

// What the parser would make of it: a word in the title taken for a tag.
function readsBack(f) {
  const words = f.title.split(/\s+/);
  const e = app.wasm.parsePath('/gifs/x/' + [f.platform, ...words, String(f.ordinal ?? 1).padStart(2, '0'), f.author].filter(Boolean).join('_') + '.gif');
  return `That would read back as “${e.title}”: a word in the title is taken for a tag. Try other words`;
}

// The name for fields `f` (`nameFields`' shape) in a category's listing
// `l` (from `listings`): the next free number for that platform and title
// — the one it had when `keep` (a GIF being edited) has the same platform,
// title and category —, or, with no platform, the title suffixed until
// the name is free; never one in `taken`. {path} or {why} (the reason, in
// words). Add GIFs, Edit details and the bulk Move and Rename all name
// through it (and the converter the website mounts from js/studio.js).
export function pickName(m, f, l, keep, taken = new Set()) {
  f = { ...f };
  const unchanged = keep && f.category === keep.category && f.platform === keep.platform && app.wasm.normalizeTitle(f.title) === app.wasm.normalizeTitle(keep.title);
  const self = keep && lc(keep.path);
  const free = (p) => !taken.has(lc(p)) && (p.toLowerCase() === self || !l.names.has(lc(base(p))));
  try {
    if (f.platform) {
      f.ordinal = unchanged ? keep.ordinal : (l.max.get(key(f.platform, f.title)) || 0) + 1;
      let path = m.buildName(f);
      for (; !free(path); path = m.buildName(f)) f.ordinal = (f.ordinal || 1) + 1;
      return { path };
    }
    const t0 = f.title;
    for (let n = 2, p = m.buildName(f); ; p = m.buildName({ ...f, title: `${t0} ${n++}` })) if (free(p)) return { path: p };
  } catch (c0) {
    return { why: WHY[c0] || readsBack(f) };
  }
}

export function addDialog(files, opts) {
  const n = files.length;
  return dialog({
    title: n > 1 ? `Add ${n} GIFs` : 'Add a GIF',
    intro: n > 1 ? 'Give each a title: the Library lists them by title, folder and platform.' : 'Give it a title: the Library lists it by title, folder and platform.',
    files, opts, ok: n > 1 ? `Add ${n} GIFs` : 'Add GIF', batch: true,
    // (inits: a GIF from the website's Studio, or a Formula's Save as GIF, which names its category)
    inits: files.map((f, i) => ({ ...guess(f.name), category: opts.category, ...opts.inits?.[i] })),
  });
}

export async function editDialog(path, opts) {
  const f = (await art()).nameFields(path);
  const got = await dialog({
    title: 'Edit details',
    intro: 'Renames the GIF on the card. Playlists that have it are updated.',
    opts, ok: 'Save',
    inits: [{ ...f, path }],
    keep: { ...f, path },
  });
  const to = got?.[0]?.path;
  if (!to || to === path) return null;
  try {
    await renameGif(path, to);
    toast(`Renamed to “${label(app.wasm.parsePath(to))}”`, 'ok');
    return to;
  } catch (e) { toast(`Couldn’t rename: ${e.message}`, 'bad'); return null; }
}

// --- Renaming and deleting ----------------------------------------------------

const refs = () => import('./refs.js');

// One GIF renamed: its references follow. Throws if the move failed.
export async function renameGif(from, to) {
  if (busy()) throw new Error('another batch is under way');
  const r = await (await refs()).relink([{ from, to }]);
  if (r.failed) throw r.failed.error;
  if (r.tidy) tidyFailed(r, 'Renamed');
}

// (`fx`: it has a Formula of its own, which goes with it.)
export async function removeGif(path, name, fx) {
  if (busy() || !confirm(`Delete “${name}” from the card?${fx ? ' Its Formula goes with it.' : ''} It is taken out of every playlist too. This can’t be undone.`)) return false;
  const r = await (await refs()).relink([{ from: path, to: null }]);
  if (r.failed) { toast(`Couldn’t delete “${name}”: ${r.failed.error.message}`, 'bad'); return false; }
  if (r.tidy) tidyFailed(r, 'Deleted'); else toast(`Deleted “${name}”`, 'ok');
  return true;
}

// Many at once, in order, the toast saying how far it got: "Moved 3 GIFs",
// or "Moved 1 of 3: “X” couldn't be moved (why)" when one fails (those
// done stay done, their references rewritten). -> {done, left}: `left` the
// paths not done (the one that failed and those after it), null when
// cancelled.
// While it runs, a progress line over the toasts: "Moving 3 of 6 GIFs…",
// a bar and Stop (the GIF under way finishes; those not begun stay
// selected), then "Updating playlists…" once the files are done.
// (One at a time: a second, begun while one runs, is refused.)
let running = false;
export const busy = () => running && (toast('Wait for the GIFs being moved or deleted: one batch at a time', 'bad'), true);
async function batch(pairs, verb, done) {
  if (busy()) return null;
  const N = pairs.length, n = N.toLocaleString();
  if (N > 50 && !confirm(`This ${verb === 'Deleted' ? 'deletes' : 'renames'} ${n} GIFs, one at a time; the panel may pause for a moment now and then.`)) return null;
  const ing = { Deleted: 'Deleting', Moved: 'Moving' }[verb] || 'Renaming';
  let stop = false;
  const bar = h('i'), msg = h('span.grow', `${ing} ${n} GIFs…`);
  const stopB = h('button.sm', { id: 'bulk-stop', onclick: () => { stop = true; stopB.disabled = true; stopB.textContent = 'Stopping…'; } }, 'Stop');
  const box = h('div.toast.prog', { id: 'bulk-prog', role: 'status' }, h('div.row', msg, stopB), h('div.bar', bar));
  $('#toasts').append(box);
  const step = (k, tidy) => {
    msg.textContent = tidy ? 'Updating playlists…' : `${ing} ${(k + 1 > N ? N : k + 1).toLocaleString()} of ${n} GIFs…`;
    bar.style.width = `${(100 * k) / N}%`;
    if (tidy) stopB.hidden = true;
  };
  step(0);
  let r;
  running = true;
  try { r = await (await refs()).relink(pairs, step, () => stop); } finally { box.remove(); running = false; }
  const k = r.done.length.toLocaleString(), how = verb === 'Deleted' ? 'deleted' : 'moved';
  // (A GIF that failed is named, and playlists that couldn't follow say so too.)
  if (r.tidy) tidyFailed(r, verb);
  if (r.failed) toast(`${verb} ${k} of ${n}: “${label(app.wasm.parsePath(r.failed.from))}” couldn’t be ${how} (${r.failed.error.message})`, 'bad');
  else if (r.tidy) { /* said */ } else if (r.done.length < N) toast(`Stopped: ${how} ${k} of ${n}. The rest are still selected`, 'ok');
  else toast(`${verb} ${k} GIF${r.done.length === 1 ? '' : 's'}${done || ''}`, 'ok');
  return { done: r.done, left: pairs.slice(r.done.length).map((p) => p.from) };
}

// The GIFs moved, but what names them (playlists, tags) couldn't follow:
// said, and kept up (whatever view is shown) until Retry works or it is
// dismissed: playlists left naming GIFs that have gone need it.
function tidyFailed(r, verb) {
  toast(`${verb} ${r.done.length.toLocaleString()} GIF${r.done.length === 1 ? '' : 's'}. Playlists couldn’t be updated: ${r.tidy.message}`, 'bad', ['Retry', async () => {
    try { await (await refs()).follow(r.done); toast('Playlists updated', 'ok'); } catch (e) { tidyFailed({ ...r, tidy: e }, verb); }
  }], true);
}

// The names `fields(f)` gives each of `paths` (`nameFields`' shape), picked
// against where each lands: [{from, to | null, why}] (`to` null: unchanged).
async function names(m, paths, opts, fields) {
  // (The card's folders as they are now: one may be new since the Library listed them.)
  const known = (await listOr('/gifs').catch(() => [])).filter((d) => d.dir).map((d) => d.name);
  const listing = listings(known, true), taken = new Set(), out = [];
  for (const from of paths) {
    const f = m.nameFields(from), g = fields(f, from);
    if (g === f) { out.push({ from, to: null }); continue; }
    const l = await listing(g.category);
    // Into another folder with its name free there: the same name.
    const same = g.title === f.title && g.platform === f.platform && g.author === f.author && `/gifs/${g.category}/${base(from)}`;
    if (same && !l.names.has(lc(base(from))) && !taken.has(lc(same))) { taken.add(lc(same)); out.push({ from, to: same }); continue; }
    const { path, why } = pickName(m, g, l, { ...f, path: from }, taken);
    if (path) taken.add(lc(path));
    out.push({ from, to: path && path !== from ? path : null, why });
  }
  return out;
}

// The bulk actions below resolve to batch()'s {done, left}, null when
// nothing was done (cancelled, or refused before the first).

// Move to folder…: a folder of the card's, or a new one.
export async function bulkMove(paths, opts) {
  const m = await art();
  const sel = h('select', { id: 'bm-folder' }, opts.categories.map((c) => h('option', { value: c }, niceName(c))), h('option', { value: '\n' }, 'New folder…'));
  const ok = await sheet(`Move ${paths.length.toLocaleString()} GIFs`, 'Into which folder? A name taken there gets the next free number.', h('label.stack', 'Folder', sel), 'Move');
  if (!ok) return null;
  let c = sel.value;
  if (c === '\n') c = (prompt('Name of the new folder') || '').trim();
  if (!c || /[/"*:<>?\\|]/.test(c)) { if (c) toast(WHY.category, 'bad'); return null; }
  const plan = (await names(m, paths, { ...opts, categories: opts.categories }, (f) => (f.category === c ? f : { ...f, category: c }))).filter((x) => x.to);
  const bad = plan.find((x) => x.why);
  if (bad) { toast(bad.why, 'bad'); return null; }
  return batch(plan, 'Moved', ` to ${niceName(c)}`);
}

// A GIF as the rename preview says it: its title, then its platform and author by name.
const said = (p) => { const e = app.wasm.parsePath(p), a = authorOf(e); return [label(e), platName(e.platform), a && 'by ' + a].filter(Boolean).join(' · '); };

// Rename…: a title, platform or author for all of them; each keeps what is
// left blank. A preview of the names first (50 at most shown).
export async function bulkRename(paths, opts) {
  const m = await art();
  dlgStyle();
  const title = h('input', { type: 'text', id: 'br-title', placeholder: 'keep each' });
  const plat = h('select', { id: 'br-plat' }, h('option', { value: '' }, 'Keep each'), h('option', { value: '-' }, 'None'), m.platforms().map((p) => h('option', { value: p }, m.consoleName(p) || p)));
  const author = h('input', { type: 'text', id: 'br-author', placeholder: 'keep each; - for none' });
  const list = h('div.cap.mono', { id: 'br-list' });
  let plan = [];
  const okBtn = h('button.pri', { id: 'br-ok', disabled: true, onclick: () => done(true) }, 'Rename');
  const el = h('div.dlg', { id: 'br', role: 'dialog', 'aria-modal': 'true' }, h('div.card', h('h2', `Rename ${paths.length.toLocaleString()} GIFs`),
    h('p.muted', 'What you fill in is given to all of them; the rest of each name stays. Playlists that have them are updated.'),
    h('div.form', h('label.stack', 'Title', title), h('label.stack', 'Platform', plat), h('label.stack', 'Author', author)), list,
    h('div.row.dl-foot', h('button', { id: 'br-cancel', onclick: () => done(false) }, 'Cancel'), okBtn)));
  let done;
  const result = new Promise((res) => { done = (v) => { el.remove(); res(v); }; });
  const fields = (f) => {
    const t = title.value.trim(), a = author.value.trim(), p = plat.value;
    if (!t && !a && !p) return f;
    return { ...f, title: t || f.title, platform: p === '-' ? null : p || f.platform, author: a === '-' ? null : a || f.author };
  };
  let seq = 0;
  const refresh = async () => {
    const k = ++seq, got = await names(m, paths, opts, fields);
    if (k !== seq) return;
    plan = got;
    const bad = got.find((x) => x.why), moving = got.filter((x) => x.to);
    clear(list, bad ? h('div.bad', bad.why) : moving.slice(0, 50).map((x) => h('div.br-row', `${said(x.from)} → ${said(x.to)}`)),
      !bad && moving.length > 50 && h('div', `and ${(moving.length - 50).toLocaleString()} more`));
    okBtn.disabled = !!bad || !moving.length;
  };
  for (const x of [title, author]) x.addEventListener('input', refresh);
  plat.onchange = refresh;
  document.body.append(el);
  title.focus();
  if (!(await result)) return null;
  return batch(plan.filter((x) => x.to), 'Renamed');
}

// Delete…: the confirm names what goes (a few titles, how many more, the
// folders), never only a count.
// (`opts.hidden`: how many of them the list doesn't show now; said too.)
export async function bulkDelete(paths, opts = {}) {
  if (busy()) return null;
  const n = paths.length, hid = opts.hidden ? `\n${opts.hidden.toLocaleString()} of them ${opts.hidden === 1 ? 'isn’t' : 'aren’t'} shown in the list now.` : '', few = paths.slice(0, 5).map((p) => `“${label(app.wasm.parsePath(p))}”`).join(', ');
  const dirs = [...new Set(paths.map((p) => niceName(p.split('/')[2])))], where = dirs.length > 4 ? `${dirs.slice(0, 4).join(', ')} and ${dirs.length - 4} more folders` : dirs.join(', ');
  // (Those with a Formula of their own: it goes with each.)
  const fx = paths.filter(G.has).length, fxs = fx ? ` ${fx === n ? (n === 1 ? 'Its Formula goes' : 'Their Formulas go') : `The Formulas of ${fx.toLocaleString()} of them go`} with ${n === 1 ? 'it' : 'them'}.` : '';
  if (!confirm(`Delete ${n.toLocaleString()} GIF${n === 1 ? '' : 's'} from the card?\n\n${few}${n > 5 ? ` and ${(n - 5).toLocaleString()} more` : ''}\nFrom ${dirs.length === 1 ? 'the folder' : 'the folders'} ${where}.${hid}\n\n${n === 1 ? 'It is' : 'They are'} taken out of every playlist too.${fxs} This can’t be undone.`)) return null;
  return batch(paths.map((from) => ({ from, to: null })), 'Deleted');
}

// A small sheet: a heading, a sentence, a control, OK / Cancel; true on OK.
function sheet(head, intro, body, ok) {
  dlgStyle();
  return new Promise((res) => {
    const done = (v) => { el.remove(); res(v); };
    const el = h('div.dlg', { id: 'bm', role: 'dialog', 'aria-modal': 'true' }, h('div.card', h('h2', head), h('p.muted', intro), body,
      h('div.row.dl-foot', h('button', { id: 'bm-cancel', onclick: () => done(false) }, 'Cancel'), h('button.pri', { id: 'bm-ok', onclick: () => done(true) }, ok))));
    document.body.append(el);
  });
}
