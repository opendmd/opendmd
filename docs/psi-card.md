# Psi in brief (for models)

Psi draws a 128 × 32 LED panel, a frame every 2nd refresh of its scan
(every refresh with `smooth`; a refresh is about 8 ms). A **formula** is a
few lines of maths worked out for every pixel; its **last line is the
colour**. The full reference is `docs/psi-for-models.md`; this card is
what you need for most formulas. Check with `psi check FILE`.

## The pixel, the time, the colour

- `x`, `y`: 0 to 1 across and **down** (y = 0 is the top row). `px` 0..127,
  `py` 0..31 are the same in pixels; `i` = `py*128 + px`. `cx`, `cy` are
  centred (`cx` −2..2, `cy` −0.5..0.5, square units), `r` = distance from
  the middle, `angle` its angle in turns. `w`, `h` = 128, 32.
- `t`: the frame's time, seconds into the loop (the display picks which
  instants to draw, so write motion as a function of `t`, never as a frame
  count). `loop 8` (the
  default) repeats every 8 s, and is the least time it plays. `phase` is
  where the frame is in the loop, 0 to 1 (`t/8` exactly): make motion
  repeat with it: `sin(phase)`, `frac(phase*2)`. `loop forever` never
  repeats (then `seed` is new each play).
- **Angles and waves are turns, not radians**: `sin(v)` goes round once as
  `v` goes 0 → 1. No pi: `sin(x)` is one wave across, `sin(phase)` one a loop.
  `sin cos tri saw sqr` are −1..1 waves.
- The clock: `hour`, `minute`, `second`. Sliders: `a`, `b`, `c` (or names
  from `control` lines).
- The panel's own values (once a frame, free): `daylight` 0..1 (1 without
  a location), `sun.alt` in turns (0 horizon, 0.25 overhead; 0.1 without),
  `moon.phase` (0 new, 0.5 full), `season` (0 midwinter, 0.5 midsummer),
  `yearday`, `night` (1 while dimmed), `bright`, `replay.playing`,
  `replay.platform`, `replay.game` (0..1 per game). `since(k)`: seconds
  since `k` changed (held at 32766; 32767 never); `was(k)`: its value before. Previews use
  the defaults.
- A GIF's own Formula (`/formulas/gifs/<folder>/<name>.psi`, drawn over
  that GIF): `gif.frame` (the frame on screen, from 0 each loop), `gif.t`
  (seconds into the GIF's loop), `gif.loop` (loops so far); `t` counts from
  the GIF's frame 0. Elsewhere they read 0, `t` and 0. A cue names frames
  (header: `cue strike = 0, 4`, 4 cues of 8 frames at most): `since(strike)`
  is the seconds since one of them last went up (32767 before the first),
  `strike` which (0, 1, … in list order), `was(strike)` the one before.
- Colour line, one of: `rgb(r, g, b)` (0..1 each), `hsv(h, s, v)` (h in
  turns), `gray(v)`, `pal(P, v)` (palettes `fire ice ocean chrono amber
  rainbow gray`), `cycle(P, v, speed)`, a colour expression with `#rrggbb`
  or `#rgb` in it (`#f80 * k`, `mix(#102040, #ff8800, y)`, `c ? #fff : #444`),
  or a bare value (its gray). Each colour takes one more value, how much of
  the pixel it covers: `rgb(r, g, b, k)`.
- Functions: `abs floor frac sqrt min max clamp mix step smoothstep len
  atan2 hash noise select pick bit`; `%` is the remainder; `c ? a : b`;
  comparisons give 1 or 0, with `and or not`. `noise(x, y, z)` smooth
  hills 0..1; `hash(a, b)` random 0..1; `fract` is `frac`. Text:
  `digit(n, col, row)`, `glyph('A', col, row)` (font cells 5 × 7; a last
  value `small`, or `bold` for digits; `normal` by default).
- Names: `v = …` sets a name; set it again to change it. Numbers only:
  a colour can't be kept in a name (write a function instead).

```psi
loop 8
-- plasma: three waves, hue turning with time
v = sin(x*2 + phase) + sin(y*1.5 - t/4) + sin(r*2 - phase)
hsv(v/6 + phase, 0.9, 1)
```

## Functions

`fn name(a, b) = value`, or `fn name(a, b) { … }` (names set, then its
last line: a value or a colour). Each call is written out where it is.
A function whose values are named `x, y` draws elsewhere: inside it `px`,
`py`, `r` … follow them.

```psi
loop 8
fn sky(v) = mix(#102040, #ff8040, v)
fn ring(x, y) {
  d = len((x - 0.5)*4, y - 0.5)
  pal(ice, frac(d*3 - t/4))
}
-- the ring folded into four mirrored quarters
ring(abs(x - 0.5)*2, abs(y - 0.5)*2)
```

## Drawing once a frame: `draw { }`

`draw { … }` runs once a frame, before the pixels, in **pixel
coordinates** (x 0..127, y 0..31 down). Paint in colours; the last
painted wins, and paint shows over everything:
`cls(#col)`, `pset(x, y, #col)`, `line(x0, y0, x1, y1, #col)`,
`rect(x0, y0, x1, y1, #col)`, `rectfill(…)`, `circ(x, y, r, #col)`,
`circfill(…)`, `trifill(x0, y0, x1, y1, x2, y2, #col)`,
`spr(S, x, y)` (a sprite with colours in its key), `print("TEXT", x, y, #col)`.
Colours in draw are `#…`, `pal(P, v)` or `gray(v)`.
`for k < 12 { … }` loops (a written number; two deep), `if c { … } else
{ … }`. Values in draw are the same for every pixel (no `x`, `px`).
Without a colour line, the paint goes over black (or over the GIF).
`line(…)`/`dot(…)` with a number instead of a colour draw *ink*, read by
the pixels as `ink` (0..1) for glows.

```psi
loop 4
fn palm(x0, s) {
  line(x0, 31, x0, 31 - 10*s, #a62)
  circfill(x0, 31 - 10*s, 3*s, #2a4)
}
draw {
  cls(#102040)
  circfill(100, 8, 5, #ffd040)
  for k < 4 {
    palm(12 + k*30 + sin(t/4 + k/4)*3, 1 + k/4)
  }
  rectfill(0, 29, 127, 31, #d0a060)
}
```

## Over a GIF

A formula with `look` at its top may be drawn over every GIF. The picture
under it: `ur ug ub` (0..1) and `ul` (brightness) at the pixel;
`under(x, y)` the picture at another pixel, as a colour (**only in the
colour line** or a colour function: in a name, `gray(…)` or `draw` it is
an error, "a colour, not a number"); a coverage below
1, or a `layer add { … }` / `screen` / `multiply` blend, lets it show.
`look screen 40` says how it goes on (blend, amount).

```psi
look
loop 2
-- the GIF shaken a pixel or two, a little dimmed at the edges
v = 1 - abs(cx)*0.15
under(px + floor(sin(t*2)*2), py) * v
```

## Layers, sliders, sprites

- `layer [over|add|multiply|screen|max|min] { … colour }` stack bottom to top.
- **The header comes first**: `name "Sunset"`, `about "…"`, `look`,
  `control speed 0..4 = 1 "Speed"` (a slider, read as `speed`), `loop 8`,
  `smooth`, in any order, before every other line (tables, names,
  `draw`): a declaration after any of those is error E951. Comments may
  go anywhere.
- `smooth`: drawn every refresh, for fast motion (light formulas only); `layer rate 4 { … }` a
  slow bottom layer redrawn every 4th frame.
- `table T = 0.2, 0.9, 0.5` numbers, read as `T[k]`.
- `sprite S { key . 0, R #f00, W #fff … rows }`; in draw `spr(S, x, y)`.
  Frames: `sprite W[3] { key …; each frame's rows }`, `spr(W[f], x, y)`,
  `W[f][u, v]` (f floored, wrapping round; about 4 steps a row more than a
  plain read, plus 5 a pixel only when f changes per pixel).
- `palette P = #000, #f80, #fff` your own palette for `pal(P, v)` (8 in
  all; `pal` and `cycle` read 3 of them).
- `scene NAME when c { v = … }`: values whose steps run only while `c`
  (once a frame or a row, e.g. `city * (py < 20)`) is not 0; after it each
  name reads 0 while it is off. The cost estimate counts the two costliest
  scenes, as if two are on at once (as during a crossfade).
- `palette S = tween(day, night, w)` mixes two palettes once a frame (`w`
  0..1, of `t` or sliders, not the pixel); tweens nest; `tween(a, b, w),
  tween(c, d, v)` fills the low and high 16 entries from palettes of ≤ 16
  colours (entry e of a half: `pal(S, e/32)`, upper `pal(S, (16 + e)/32)`).

```psi
name "Dusk"
loop 8
mix(#102040, #ff8040, y + sin(phase)*0.1)
```

## Cost: keep it light

Aim for ≤ 8 ms a frame (≤ 5 ms for `smooth`); the panel refuses a
formula over 40 ms by its VM estimate, a look over 12. `psi check` says
the cost (with the JIT where it takes the formula, the VM's beside it)
and names the heaviest lines. Per pixel, `noise`, `atan2`, `len`
and `/` cost most; a value of only `t`, the clock and sliders is worked out
once a frame, of `y` once a row: nearly free. Lines and dots cost by the line, not
the pixel; painted filled shapes by the pixels they cover. Prefer `draw`
for scenes (objects, sprites, text) and per-pixel maths for fields
(plasma, fire, sky). To keep a formula light:

- Lift what doesn't need the pixel out of it: `s = sin(phase)` (once a
  frame) and `row = noise(y*4, t, 0)` (once a row), then use `s` and
  `row` in the per-pixel lines.
- One `noise` a pixel, not three or four: layer it with cheap waves
  (`noise(x*6, y*3, t)*0.7 + sin(x*3 + t/4)*0.3`); a whole third value
  (`noise(x*6, y*3 - t, 0)`) costs half.

## Mistakes to avoid

- There are no parts: write a function. Radians: `sin(x*6.28)` is six waves, not one. No `pi`, `pow`, `vec3`,
  `iTime`, `fragCoord`, `uv`: use `t`, `px`/`x`, `x*x`, `rgb(…)`.
- A colour in a name or a number slot: `c = #f80` and `hsv(#f80)` are
  errors; write the colour where it is used, or a function.
- `if` outside draw: write `c ? a : b`.
- y counts **down**: the sky is `y < 0.5`, the ground `py > 24`.
- Whole colours (`hsv pal gray`) don't go into sums: `hsv(…) * 0.5` is an
  error; give it a lower value instead, or use `#…`/`rgb` to mix.

```psi error
-- error: unknown function `pow` — Psi has no `pow`
gray(pow(x, 2))
```
