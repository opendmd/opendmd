// Settings › Schedule › Location (imported by settings.js with the tab, on a
// player whose /api/config has `lat`/`lon`; its own size line): latitude and
// longitude in one box, as a map app copies them ("51.50330, -0.11954"), kept
// to 0.01°, "Use this browser's location" (asked only on the
// click, rounded here before it is sent; browsers answer only a secure
// page, which the panel's http:// page is not, so there it says to type
// it in) and Clear. PUT /api/config
// `{"lat", "lon"}` both numbers or both null. Formulas' `daylight`, `sun.alt`
// and `season` follow it (the panel works out the sky); never on the card.

import { app } from './state.js';
import { h, toast, saver } from './util.js';

const r2 = (v) => Math.round(v * 100) / 100;

// "51.50329961234567, -0.119543012345678" (Google Maps), "51.5 -0.12",
// "(51.5, -0.12)" or "51.5° N, 0.12° W" -> [51.5, -0.12]; else null.
const PAIR = /^\(?([-+]?\d+(?:\.\d+)?)\s*°?\s*([NS]?)(?:\s*,\s*|\s+)([-+]?\d+(?:\.\d+)?)\s*°?\s*([EW]?)\)?$/i;
export function parsePlace(text) {
  const m = PAIR.exec(text.trim().replace(/−/g, '-'));
  if (!m) return null;
  const x = r2(/s/i.test(m[2]) ? -Math.abs(m[1]) : +m[1]), y = r2(/w/i.test(m[4]) ? -Math.abs(m[3]) : +m[3]);
  return Math.abs(x) <= 90 && Math.abs(y) <= 180 ? [x, y] : null;
}

export function locationCard(el) {
  const box = h('input', { type: 'text', id: 'loc-at', style: 'width:240px;max-width:100%', placeholder: '51.51, -0.13', autocomplete: 'off', spellcheck: false });
  const head = h('h3', 'Location'), run = saver(head);
  const now = h('p.cap', { id: 'loc-now' });
  function fill() {
    const c = app.config || {}, set = c.lat != null;
    box.value = set ? `${c.lat}, ${c.lon}` : '';
    clr.hidden = !set;
    now.textContent = set ? `Set: ${Math.abs(c.lat)}°${c.lat < 0 ? 'S' : 'N'}, ${Math.abs(c.lon)}°${c.lon < 0 ? 'W' : 'E'}` : 'Not set: Formulas that follow the sun see a sunny midday.';
  }
  const put = (a, b) => run(async () => {
    await app.src.putConfig({ lat: a, lon: b });
    await app.refreshConfig();
    fill();
  });
  // Saved as soon as a pair is pasted; typed, on Enter or on leaving the box.
  function save(pasted) {
    const at = parsePlace(box.value), c = app.config || {};
    if (at) {
      if (at[0] !== c.lat || at[1] !== c.lon) put(...at); else fill();
    } else if (!pasted && box.value.trim()) toast('Latitude (−90 to 90), a comma, then longitude (−180 to 180), such as 51.51, -0.13', 'bad');
  }
  box.onchange = () => save();
  // A pasted pair takes the place of what the box holds, wherever the cursor is.
  box.onpaste = (e) => {
    const t = e.clipboardData?.getData('text') || '';
    if (parsePlace(t)) { e.preventDefault(); box.value = t.trim(); save(true); }
  };
  // Dropped, or put in by a phone keyboard's own clipboard (no paste event).
  box.oninput = (e) => { if (e.inputType === 'insertFromDrop' || e.data?.length > 5) save(true); };
  const here = h('button', {
    id: 'loc-here', hidden: !navigator.geolocation,
    onclick: () => navigator.geolocation.getCurrentPosition((p) => put(r2(p.coords.latitude), r2(p.coords.longitude)),
      () => toast(isSecureContext ? 'Couldn’t get this browser’s location: paste it in instead' : 'Browsers share their location only with secure (https) pages, and the panel’s isn’t one: paste it in from a map app', 'bad'), { timeout: 15000, maximumAge: 600000 }),
  }, 'Use this browser’s location');
  const clr = h('button.txt', { id: 'loc-clear', onclick: () => put(null, null) }, 'Clear');
  el.append(head,
    h('p.cap', 'Where the panel is, roughly (to about a kilometre), so Formulas can follow the real sun: daylight, dawn and dusk, the seasons. It stays on your panel: it isn’t written to the card or shared.'),
    h('label.stack', 'Latitude, longitude', box),
    h('p.cap', { style: 'margin-top:6px' }, 'In Google Maps, right-click your spot and click the two numbers to copy them (on a phone, press and hold the spot to drop a pin, then tap the numbers in its details). Paste them here.'),
    h('div.row', { style: 'margin-top:12px' }, here, clr), now);
  fill();
}
