// Card Formulas the panel couldn't prepare itself, prepared by this app
// (imported by app.js when `/api/status` `card_formulas.unprepared` is more
// than 0). The panel compiles a card Formula whose compiled file is missing
// or another version's (after an update that changed the format, or one
// copied onto the card) at its start, before WiFi; one too big for its
// memory, or left over, waits. This app has the same compiler: it writes
// each such Formula's `.psb` (js/fstore.js `prepare`, as a save does), in
// the background, saying so in a line; the panel counts again a moment after
// (`card_formulas`). One run at a time; again only when the count changes.
import { app } from './state.js';
import { toast } from './util.js';
import { load } from './wasm.js';
import { compiler, hasCompiler } from './psikit.js';

let busy = false, last = '';

export async function ready(st) {
  const c = st?.card_formulas, n = c?.unprepared | 0, key = `${app.cardKey}|${c?.sources}|${n}`;
  if (!n || busy || key === last) return;
  busy = true;
  last = key;
  try {
    if (!hasCompiler()) { const [m, x] = await load('pkg-psi', ''); compiler({ ...m, mem: x.memory }); }
    const S = await import('./fstore.js');
    await S.load();
    let said = false;
    const say = () => (said = true, toast(n == 1 ? 'Getting one of your Formulas ready for the panel…' : `Getting ${n} of your Formulas ready for the panel…`));
    const bad = await S.prepare(say, true);
    if (bad) toast(`Couldn’t get ${bad} of your Formulas ready for the panel: open Formulas and save ${bad == 1 ? 'it' : 'them'} again`, 'bad', null, true);
    else if (said) toast('Your Formulas are ready for the panel', 'ok');
  } catch {
    // (Not said: the listing or a write failed, and the view that asked says
    // that; Settings › Device keeps saying they aren't ready. Tried again at
    // the next status.)
    last = '';
  } finally {
    busy = false;
  }
}
