# Psi for models: writing Formulas

A reference for a language model (or a person) writing
**Formulas** in **Psi**, OpenDMD's language for a 128 × 32 LED panel. The
tests (`opendmd-psi/tests/models.rs`) compile every code block marked `psi`
below, check that each error block fails with the sentence in its first
comment, check the cost table against the compiler's estimates, and check
two frames of each worked example against golden hashes. They do not check
the prose or the comments: a description of a picture can be wrong while
its frames still match.
Users see the words *Formula* and *GIF*; Psi is the language's name.

**The feedback loop.** Write a candidate, then run

```text
make psi-check F=candidate.psi [ARGS="--out sheet.png --frames 8 --a 0.5"]
```

(or `psi check candidate.psi --out sheet.png`, with the `psi` command
installed: `make psi`).

It prints `ok: …` (steps, layers, registers, values), the loop and what it reads,
and `panel: ~N ms a frame: light|medium|heavy`, and writes a PNG contact
sheet of frames across one loop (over a sample picture — sky, sun, hills —
when the formula draws over what is under it). On a compile error it prints
`error[E###]: line L, column C: <sentence>` (the code links the language
reference's error index, `/dev/psi/errors/#E###`), the line and carets, and fails:
the tool itself exits 1 (2 for a missing file or a bad option), and
`make psi-check` then exits 2, as make does for any failed command.
Look at the sheet as well as the numbers: a formula can compile and be
light and still draw the wrong picture. Aim for **≤ 8 ms** (light or medium).

## 1. The model

A formula is written as if it were evaluated **for every pixel, every
frame**; the compiler works each value out only as often as its inputs
change (section 13). The panel draws
a frame every 2nd refresh of its scan (a refresh is about 8 ms: 100 to 125
a second, by panel), every refresh with `smooth` when the formula is light
enough, and fewer when frames take too long. It is a few lines of arithmetic ending in a colour. Per pixel there
are no loops, arrays, strings, recursion or state between frames: each frame
is a pure function of the pixel's position, the time, the clock, three
sliders, and (optionally) the picture under it. For things that are not a function
of the pixel's position (stars, wireframes, particles), a `draw { }` block
runs **once a frame** before the pixels, loops over small `table`s and draws
lines and dots into a canvas the pixels read back as `ink` (section 10).

Coordinates count from the **top left**, as on a screen, in sprites and in
fonts: `x` is 0 at the left column to 1 at the right (`x = px/127`); `y`
is 0 at the **top** row to 1 at the bottom (`y = py/31`). The panel is 4
times wider than tall, so the built-ins about the middle measure in panel
heights: `cx` is −2 at the left edge to 2 at the right, `cy` −0.5 at the
top to 0.5 at the bottom, and `r` (the distance from the middle) and
`angle` are round: `r < 0.4` is a disc, not an ellipse. Or work in pixels
(`len(px - 63.5, py - 15.5)`).

Angles and waves are in **turns**: `sin(0.25)` is 1; `sin(v)` repeats every 1.
Time `t` is the frame's time, in seconds into the loop. Which instants are
drawn depends on the display (the panel's refresh, the rate it holds the
formula to; the browser's preview and a saved GIF have their own), so
write motion as a function of `t`, never as a count of frames. On the
panel the loop wraps at exactly its length. A saved GIF, and the panel
while it plays a `rate` layer or the glow, play whole 20 ms frames, so a
loop that is not a multiple of 0.02 s comes out up to a frame short there
(`psi check` notes it). `loop N` is also
the least time the formula plays for in a playlist, and the length of a GIF
saved from it. **`phase`** is where the frame is in the loop, 0 to 1:
exactly `t / N` (the same steps, the same frames), so write `sin(phase)`,
`frac(phase*2)`, `hsv(x + phase, 1, 1)` for motion that comes round once
(or k times) a loop, and the loop's length can change without other edits.
With `loop forever` there is no loop: `t` is the seconds since the formula
started, growing without end (section 11).

## 2. Grammar

```text
formula   = { sep } { decl sep } { stmt sep } colourline { sep }   -- or layers instead of colourline
decl      = "psi" NUMBER                      -- the language version, first line only; never needed (unversioned is 1)
          | "name" TEXT                       -- what the formula is called (60 characters)
          | "about" TEXT                      -- one line about it (120 characters)
          | "control" NAME [ NUM ".." NUM ] [ "=" NUM ] [ TEXT ]   -- a slider: range (0..1), default (the low end), label
          | "control" NAME "=" WORD "," WORD { "," WORD } [ TEXT ] -- 2-6 words: buttons; the value is the word's number
          | "look" [ BLEND ] [ NUMBER ]       -- it may be the panel's look: blend (over), amount 0..100 (100)
          | "cue" NAME "=" WHOLE { "," WHOLE } -- a GIF's own Formula: frames of its GIF (0..4095, each once; 8 at most)
stmt      = "loop" NUMBER                     -- 0.1..3600 s, once, default 8
          | "loop" "forever"                  -- no loop: t grows without end (section 11)
          | "smooth"                          -- drawn every refresh, not every 2nd: once (a formula's own `smooth` aside)
          | "fps" NUMBER                      -- the older spelling: 100 (smooth), 50 (the default) or 25 (every 4th)
          | NAME "=" expr                     -- may set a name again: a read sees the latest
          | "layer" [BLEND] ["rate" NUMBER] "{" { assign | fn } colourline "}"   -- rate 2..200; fn: a "fn" line as below
          | "fn" NAME "(" [ NAME { "," NAME } ] ")" "=" expr-or-colourline   -- a function (section 9)
          | "fn" NAME "(" [ NAME { "," NAME } ] ")" "{" { assign | dstmt } last "}"
          | "draw" "{" { dstmt sep } "}"      -- once a frame, before the pixels: one per formula
          | "table" NAME "=" ["-"] NUMBER { "," ["-"] NUMBER }   -- constants; a "," may end a line
          | "palette" NAME "=" [ NAME ] COLOUR { "," [ NAME ] COLOUR }   -- 1..32 colours (section 6)
          | "palette" NAME "=" tween [ "," tween ]   -- mixed once a frame; two: the halves (section 6)
          | "scene" NAME "when" e "{" { NAME "=" expr sep } "}"   -- e once a frame or a row; its names 0 while e is 0 (section 13)
tween     = "tween" "(" psrc "," psrc "," e ")"   -- e once a frame, held to 0..1
psrc      = PALETTE | tween                    -- yours, a built-in (not gray), or another tween
dstmt     = NAME "=" expr                     -- the same for every pixel (no x, y, px, py, i, ur…, ink)
          | "for" NAME "<" NUMBER "{" { dstmt sep } "}"   -- NAME = 0 … NUMBER−1; 1..1024, two deep
          | "line" "(" e "," e "," e "," e [ "," e [ "," e ] ] ")"   -- x0, y0, x1, y1 [, v0 [, v1]]
          | "dot" "(" e "," e [ "," e ] ")"                            -- x, y [, v]
          | "print" "(" ( TEXT | e ) "," e "," e "," e [ "," FONT [ "," e ] ] ")"   -- text (32 characters) or a number, x, y, colour [, font [, digits]]
colourline= "rgb" "(" e "," e "," e [ "," cover ] ")"
          | "rgb" "(" ce [ "," cover ] ")"       -- a colour, maybe covering less
          | "hsv" "(" e "," e "," e [ "," cover ] ")"
          | "pal" "(" PALETTE "," e [ "," cover ] ")"
          | "gray" "(" e [ "," cover ] ")"
          | FN "(" args ")"                    -- a function whose last line is a colour
          | ce                                 -- a colour expression (see 6)
          | e                                  -- a bare value: gray(e)
ce        = an expr with a COLOUR or an "rgb(" e "," e "," e ")" in it, read
            once a channel
expr      = or [ "?" expr ":" expr ]           -- both arms are always evaluated
or        = and { ("or" | "||") and }
and       = not { ("and" | "&&") not }
not       = ("not" | "!") not | cmp
cmp       = sum [ ("<" | "<=" | ">" | ">=" | "==" | "!=") sum ]   -- one: E218
sum       = term { ("+" | "-") term }
term      = unary { ("*" | "/" | "%") unary }
unary     = ("-" | "+") unary | atom
atom      = NUMBER | CHAR | COLOUR | NAME | FUNC "(" args ")" | FN "(" args ")"
          | TABLE "[" expr "]" | SPRITE "[" e "," e "]" | FRAMES "[" e "]" "[" e "," e "]" | "(" expr ")"
args      = e { "," e }                        -- digit/glyph: e "," e "," e [ "," FONT ]
                                               -- pick: e "," e { "," e }
sep       = newline | ";"                      -- newlines inside ( ) and [ ] are spaces
NUMBER    = digits [ "." digits ] | "." digits -- no sign, no exponent
CHAR      = "'" one printable ASCII character "'"   -- its code: 'A' is 65
COLOUR    = "#" 6 hex digits | "#" 3 hex digits   -- #ff8800, #f80 (each digit twice); colour lines only
TEXT      = '"' characters '"'                -- on name/about/control lines and in print only; no " < > \ or tabs inside; label 24 characters
NUM       = [ "-" ] NUMBER
WORD      = NAME
FONT      = "normal" | "small" | "bold"      -- bold: digit only
NAME      = [A-Za-z_][A-Za-z0-9_]*
comment   = "--" or "//" to the end of the line
```

The **header** comes first: the declarations (`decl`), each once
(`control` up to three times), and `loop` and `smooth`, in any order among
themselves, before every other line (a declaration below another line is
E951). `loop` and `smooth` may also come later, outside layers. Section 4 says what they do.

`and`/`or` bind looser than comparisons, `not` looser than comparisons too
(`not x < 0.5` is `not (x < 0.5)`). An expression continues onto the next
line after an operator or inside brackets. The colour line must be the last
line (of the formula, of a function, or of a layer). With `layer` blocks, every
colour goes inside a layer.

## 3. Numbers

Q16.16 fixed point: −32,768 to 32,767.99998, steps of 1/65,536. Arithmetic
**saturates** (no wrap-around). `a / 0` is the largest number of `a`'s sign
(0 for 0/0); `a % 0` is 0; a character in single quotes is its ASCII code
(`'A'` is 65, `'0'` 48, `' '` 32; one character, no strings); `%` is floored (`-1 % 3` is 2; `v % 1` is
`frac(v)`). Comparisons and logic give 1 or 0; any non-zero is true;
comparisons don't chain (`0 < x < 0.5` is refused: write `0 < x and x <
0.5`). `a / b` is the exact quotient truncated towards zero to a step, at
every level: `floor(px/10)` is exact, `floor(minute/10)` is 5 from 50 to
59, and a value worked out per pixel is the same as once a frame. The same
formula gives the same bytes on the panel, in the browser and on a
computer.

## 4. Values

| name | meaning | varies per |
|---|---|---|
| `x`, `y` | 0..1 across (left→right) and down (top→bottom) | pixel / row |
| `px`, `py` | column 0..127 from the left, row 0..31 from the top (whole numbers) | pixel / row |
| `i` | pixel number 0..4095 from the top left: `py·128 + px` | pixel |
| `phase` | where the frame is in the loop, 0 to 1: `t / N` for `loop N` (8 without one), the same steps; not in `loop forever` (E908) | frame |
| `t` | the frame's time, seconds into the loop (which instants are drawn is the display's); with `loop forever`, since the formula started, growing without end (section 11) | frame |
| `seed` | `loop forever` only: 0..1, the same for a whole play, a new one each time it plays (section 11) | frame |
| `hour`, `minute`, `second` | the clock: 0..23, 0..59, 0..59 (whole) | frame |
| `a`, `b`, `c` | the controls, in the order the `control` lines declare them (`a` is the first one's value; see below); one read without a `control` line is a slider 0..1 named after it, starting at 0 (so it reads 0 unless set; `psi check` previews it at 0.5, `--a 0` shows the panel's default) | frame |
| `w`, `h` | 128 and 32 (constants) | — |
| `ur`, `ug`, `ub` | red, green, blue of the picture under the formula, 0..1 | pixel |
| `ul` | its brightness (Rec. 601: `(77R + 150G + 29B + 128)/256`), 0..1 | pixel |
| `cx` | across from the middle in panel heights, −2..2: `(x − 0.5)·4` | pixel |
| `cy` | down from the middle, −0.5..0.5: `y − 0.5` | row |
| `r` | the distance from the middle, in panel heights: `len(cx, cy)` (0.5 touches the top and bottom) | pixel |
| `angle` | the angle about the middle in turns, −½..½, 0 to the right, ¼ down (clockwise): `atan2(cy, cx)` | pixel |
| `ink` | what the `draw { }` block put at this pixel, 0..1 (section 10) | pixel |

**The panel's own values (built-in inputs).** Read by name with no line
of their own, once a frame (hoisted, no per-pixel cost), each held to its
range; with no live value (no location set, the clock not set, RePlayOS
off, and always in previews and the gallery) each reads its default:

| name | range | default | meaning |
|---|---|---|---|
| `daylight` | 0..1 | 1 | `smoothstep` of the sun from −6° to +6°: 0 night, 1 day |
| `sun.alt` | −0.25..0.25 turns | 0.1 | the sun's height: 0 the horizon, 0.25 overhead |
| `moon.phase` | 0..1 turns | 0.5 | 0 new, 0.5 full (needs only the clock) |
| `season` | 0..1 turns | 0.5 | 0 midwinter, 0.5 midsummer, for the panel's hemisphere |
| `yearday` | 0..365 whole | 172 | the day of the year, 0 on 1 January (needs only the clock) |
| `night` | 0 or 1 | 0 | night mode has the panel dimmed |
| `bright` | 0..1 | 1 | the panel's brightness over its maximum |
| `replay.playing` | 0 or 1 | 0 | RePlayOS plays a game |
| `replay.platform` | 0..127 whole | 0 | the platform's place in the panel's platform list, from 1 |
| `replay.game` | 0..1 | 0 | a hash of the game's name: the same each time it plays |
| `gif.frame` | 0..4095 whole | 0 | a GIF's own Formula: the GIF's frame on screen, from 0 in each loop |
| `gif.t` | 0..3600 s | `t` | a GIF's own Formula: seconds into the GIF's loop, moving between frames |
| `gif.loop` | 0..32767 whole | 0 | a GIF's own Formula: the loops the GIF has played since it came on |

The `gif.` keys are written only for **a GIF's own Formula** (the file
`/formulas/gifs/<the GIF's folder>/<name>.psi` beside a GIF, drawn over
that GIF whenever it plays). Then `t` is the GIF's position too: 0 when
frame 0 first goes up, counted in the GIF's own time, wrapped at the
Formula's `loop`. Write `loop` as the GIF's length (16 frames of 80 ms:
`loop 1.28`) and `t` and `gif.t` are the same value. `since(gif.frame)` is
the seconds the frame on screen has been up; `was(gif.frame)` the frame
before. Anywhere else (a look, alone, a preview) `gif.frame` and
`gif.loop` read 0 and `gif.t` reads `t`.

A GIF's own Formula can name the frames where something happens with a
**cue**, a header declaration: `cue strike = 0, 4` (up to 4 cues of up
to 8 frames, whole numbers 0..4095 written without a point, each once; E983, E984; not named a, b or c: E985). `strike`
reads which of its frames went up last (0 for frame 0, 1 for frame 4, in
list order; 0 before any), `since(strike)` the seconds since that frame
went up (counted in the GIF's own time from the frame's start, 0 on the
refresh it is shown, 32767 before any has), `was(strike)` the one before.
Outside a GIF's own Formula no cue frame ever goes up. Prefer a cue to
`gif.frame == 4` with `since(gif.frame)`: a cue keeps counting after the
frame has gone, so a spark can outlive its frame.

```psi
cue strike = 0, 4  -- the heavy blow, the tap
k = max(0, 1 - since(strike)*6)
rgb(ur + k, ug + k*(1 - strike)*0.6, ub)
```

`since(KEY)` is the seconds since `KEY` last changed (0..32766, held
there after about 9 hours; 32767 only when it never has); `was(KEY)` is its value before that change (its default when
it never changed). Both are frame values. `KEY` is written as above, dotted
names whole. A name like `daylight` may be set as your own (then it is
yours, and `since(daylight)` is refused: name yours something else); a
dotted one can't, nor `sun`, `moon`, `replay` or `gif` alone. A formula reads 24 of these at most (each
`since` and `was` one more). "The panel knows the sun" is `since(sun.alt) <
32767` (the device moves `sun.alt` every minute or so once it has a
location): a formula can follow the real sun when it can and its own cycle
otherwise.

`cx cy r angle` compile to exactly the formulas after their colons, with
the same cost. Alone (not over a GIF), `ur ug ub ul`
are 0. **Any built-in value or function name may be set as your own value**
(`b = 0.5`, `r = 3`, `len = 2`): from then on the name is yours (a call,
`len(…)`, is still the function; so are `since(…)`, `was(…)`, `under(…)`
and `ink(n)`). Only the words of the language (`loop layer part use draw
for table fn`), palette names and `sun moon replay gif` can't be names, and a
`fn` can't take a built-in function's name (`fn sin` is E215).

### What a formula says it is: the declarations

A formula may start with lines that say what it is. They are part of the
formula's text, so the panel, a playlist, a look and a share link all
read them, and the web app builds its controls from them.

```psi
name "Spin"
about "A wheel turning; its speed and spokes are controls"
control speed 0.5..4 = 1 "Speed"
control spokes = four, six, eight
look screen 40
loop 8
n = pick(spokes, 4, 6, 8)
k = abs(sin(angle*n + t*speed))
gray(smoothstep(0.8, 1, k) * (r < 0.45))
```

- **`control NAME lo..hi = default "Label"`** is a slider: `NAME` is a value
  in the formula, from `lo` to `hi` (the range is 0..1 when left out), the
  default the low end when left out, the label the name when left out (24
  characters). Wherever the formula reads it, the value is **held to the
  range** — whatever a link or a playlist line says — so the panel's cost
  estimate and its fast paths know it.
- **`control NAME = word, word, …`** (2 to 6 words) is a row of buttons:
  the value is the chosen word's number, 0 for the first (the default), so
  read it with `pick(NAME, …)`; two words make a switch (`NAME` is 0 or 1).
- The controls are the slots `a`, `b`, `c` in the order they are declared,
  three at most; the letters still read them (`a` is the first control's
  value). A link or a playlist line keeps values as `&a=…`; a slot it
  leaves out plays at the declared default.
- **`name "…"`** (60 characters) and **`about "…"`** (120): what it is
  called and one line about it. Text in quotes goes only on these three
  lines and in `print(…)` (no `"`, `<`, `>`, `\` or tabs inside).
- **`look [blend] [amount]`** says the formula may be the panel's look,
  drawn over every GIF with that blend (over, screen, add, multiply, max,
  min; over when none) and amount (0 to 100; 100 when none) — section 8.
  Played on its own (on the panel, in a playlist) the line is ignored.
- **`psi 1`**, on the first line, says the formula is written for version 1
  of the language. Never needed: a formula without it is version 1.

```psi error
-- error: `name` goes in the formula's header
loop 4
v = x
name "Late"
gray(v)
```

```psi error
-- error: a range goes from the lower number to the higher
control size 2..1 = 1
gray(size)
```

## 5. Functions

| function | result |
|---|---|
| `sin(v)`, `cos(v)` | −1..1, period 1 (turns); a 256-entry table, interpolated |
| `tri(v)` | triangle in step with sin: 0 at 0, 1 at ¼, 0 at ½, −1 at ¾ |
| `saw(v)` | −1 at 0 rising to 1 at the end of each turn |
| `sqr(v)` | 1 for the first half of each turn, −1 for the second |
| `abs(v)`, `floor(v)`, `frac(v)` (or `fract(v)`) | size; whole part (towards −∞); `v − floor(v)` |
| `sqrt(v)` | square root; 0 for v ≤ 0 |
| `min(a, b)`, `max(a, b)`, `clamp(v, lo, hi)` | limits |
| `mix(a, b, k)` | `a + (b − a)·k` (k is not clamped) |
| `step(edge, v)` | 1 when `v ≥ edge`, else 0 — note the order: edge first |
| `smoothstep(e0, e1, v)` | 0..1, smooth (3k² − 2k³); `e0 > e1` gives a falling step |
| `len(dx, dy)` | √(dx² + dy²) |
| `atan2(dy, dx)` | angle in turns, −½..½, 0 along +x, ¼ along +y |
| `noise(x, y, z)` | smooth value noise 0..1, one hill per unit: scale inputs (`x*8`) |
| `hash(a, b)` | a pseudo-random 0..1 from the exact bits of a and b (`hash(px, py)`: per pixel) |
| `select(c, a, b)`, `c ? a : b` | `a` when c ≠ 0, else `b` (both are computed) |
| `digit(n, col, row)` | 1 if pixel (col, row) of digit n is lit in the panel's font, else 0 (see below) |
| `glyph(ch, col, row)` | the same for a character code, 32..126: `glyph('A', col, row)` |
| `digit(…, small)`, `glyph(…, small)` | the same in the small font |
| `digit(…, bold)` | the same in the bold 3 × 5 digits (no `glyph`: digits only) |
| `bit(n, i)` | bit i of floor(n), 1 or 0 (two's complement); i floored, i < 0 gives 0 |
| `pick(k, a, b, …)` | `a` when floor(k) is 0, `b` when 1, …; **0** when it is below 0 or past the last (any number of values) |

**Picking.** `pick(k, a, b, c)` is the chain `k < 0 ? 0 : k < 1 ? a : k <
2 ? b : k < 3 ? c : 0`, byte for byte, but one step a pixel when `k` varies
per pixel and the values it picks from don't (numbers, characters,
per-frame values, anything per row): a digit's value from the clock, a
letter of a word (`pick(cell, 'H', 'I')`), a colour (section 6). When the
values vary per pixel it is that chain of compares and selects.

**Digits and text.** `digit` and `glyph` read the panel's own bitmap fonts
(OpenDMD's title cards and start-up show; X11 misc-fixed, printable ASCII), and
`digit` also a bold set of digits:

| font | cell (col × row) | a digit's pixels | |
|---|---|---|---|
| `normal` (the default) | 5 × 7: col 0..4, row 0..6 | cols 0..3, rows 0..5 | the clock's digits |
| `small` | 4 × 6: col 0..3, row 0..5 | cols 0..2, rows 0..4 | 3 × 5 digits |
| `bold` (`digit` only) | 4 × 6: col 0..3, row 0..5 | cols 0..2, rows 0..4 | chunky 3 × 5 digits, square 0 |

- **Coordinates** are whole columns and rows of the cell from its **top
  left** (row 0 is the top: the opposite of `py`), floored, so a glyph
  drawn `k` times the size is `glyph(ch, floor(u/k), floor(v/k))` with
  `u`, `v` the pixel's offset from the cell's top left. Outside the cell
  the result is 0, so neighbouring cells, gaps and margins need no test.
  The cell includes the gap to the next character: cells tile at 5 px
  (`small`, `bold`: 4).
- **The character** is floored: `digit` takes 0..9, `glyph` 32..126; any
  other (negative, 10, 127, …) draws nothing.
- Each is **one step** per pixel (a table read, ~100 ns), and once a frame
  or a row when its values are.

## 6. Colours and coverage

The last line is the colour:

| colour | meaning |
|---|---|
| `rgb(r, g, b)` | each 0..1, clamped, rounded to 0..255 |
| `hsv(h, s, v)` | hue in turns (wraps: `frac`), saturation and value clamped 0..1 |
| `pal(P, k)` | palette P at k (clamped 0..1), **32 steps** (bands on slow ramps; `pal(gray, k)` is smooth, as `gray(k)`) |
| `pal(P, k) * v` | the palette's colour with each channel times v (a light, a fog): one step |
| `cycle(P, v, s)` | palette cycling: entry `(floor(v·32) + floor(s·32)) mod 32` of P (wraps; P not `gray`); `s` per frame or per row |
| `gray(v)` | black to white; a bare value `v` means `gray(v)` |
| `#ff8800`, `#f80` | a colour: red, green, blue as two hex digits each (or one, doubled) |
| a colour expression | arithmetic on colours, read once a channel (below) |
| `rgb(c, k)` | colour expression `c` covering `k` of the pixel |

**Palettes of your own.** `palette sea = #001020, #0060a0, #40c0e0, #fff`
(a line at the top of the formula; 1 to 32 colours, a `,` may
end a line; up to 8 palettes, 3 of them read by `pal` and `cycle`) is used
as the built-ins are: `pal(sea, k)`,
`pal(sea, k) * v`, `pal(sea, k, cover)`. With n colours, `pal(sea,
i/(n−1))` is colour i: the first at 0, the last at 1 (`pal(sea, 1/3)` the
second of four), and k in between gives the nearest — bands, not a blend,
so a smooth ramp needs its steps written out. One step a pixel, the cost of
a built-in palette: a scene's colours by index without `pick`s. A colour
may have a name before it, `palette road = black #000, kerb #806, sky
#f48`: then `road.kerb` is exactly the k of that colour (i/(n−1)),
`road.step` is 1/(n−1) (one colour on: `road.kerb + road.step`) and
`road.n` the count — constants, no steps, and adding a colour renumbers
nothing you wrote.

```psi
palette dusk = #10082a, #4a1858, #c0306a, #ff8c40, #ffe0a0
pal(dusk, floor(y*5)/4)      -- five bands, dark at the top to light at the bottom
```

**Palette cycling.** `cycle(P, v, s)` (also `* k` and `cycle(P, v, s,
cover)`, as `pal`) is palette P turned by `s`: entry `(floor(v·32) +
floor(s·32)) mod 32`, so both wrap (where `pal` clamps). `s` may be a per-frame value
(`t/8`) or a per-row one (`py/40` turns each row differently, as in copper
bars), not a per-pixel one (E931). P is a
built-in palette or the formula's own, never `gray` (E932); each distinct
(P, s) takes one of the three palettes `pal` and `cycle` read, with the
formula's own they name (E933). The cost: the turn is a row step (a 32-entry copy,
~20 µs a frame), the pixel pays `frac(v)` and a palette look-up; with `v`
the pixel's position alone (no `t`, no slider) the panel works `frac(v)`
out once and keeps it (the still cache, section 13) and a frame is
~0.6-0.9 ms, light enough for `smooth`. Use it for plasma, rings, water
and fire that move every refresh. Put the motion in `s` and keep `v` still; keep `s` a
whole number of turns over the loop.

```psi
loop 8
smooth
palette glow = #002, #208, #80f, #f0c, #f60, #ff0, #fff, #ff0, #f60, #f0c, #80f, #208
wave = sin(x*2) + sin(y*1.5) + sin(x*1.5 + y)
cycle(glow, wave/6, t/8)
```

**Tweens.** `palette sky = tween(day, night, w)` is a palette worked out
once a frame: entry e of `day` mixed towards entry e of `night` by `w`,
each channel `a + ((b − a)·w + ½)/65536` rounded down (`w` held to 0..1:
exactly `day` at 0, `night` at 1). `w` is a value once a frame (`t`, the
clock, sliders, `seed` and what is made of them; E936 otherwise). The two
palettes are the formula's own (of colours, or other tweens declared
before), built-ins (not `gray`, E932), or `tween(…)` written inside: the
first palette of a tween inside is worked out in place, the second needs a
working palette (four at once, E939). Two tweens with a comma between are
the palette's halves: entries 0-15 from the first, 16-31 from the second,
each of palettes of the formula's own with 16 colours or fewer (E937),
spread over 16 entries as a palette is over 32 (16 colours: entry e is
colour e). Then `pal(sky, e/32)` is entry e: a per-pixel choice between
two scenes is `+ 16·mask` inside the index, not a second palette. A tween
palette has 32 colours (`sky.n` is 32, `sky.step` one entry) and no named
colours; paint can't take it (E938: its colours change every frame). It
counts as one of the three palettes `pal` and `cycle` read when they read
it; a palette only tweens read takes none of those. A formula has at
most 8 palettes of colours of its own (E923); one used only in a tween's
half counts as half. Each tween is a step once a frame (~6 µs, the
estimate counts it), so it adds nothing per pixel.

```psi
loop 8
palette dD = #f80, #fc0, #08f, #fff
palette dN = #400, #320, #002, #224
palette cD = #f0f, #0ff, #888, #ccc
palette cN = #202, #022, #111, #333
night = 0.5 + 0.5*sin(t*0.8)
p = frac(t/8)
palette scene = tween(tween(dD, dN, night), tween(cD, cN, night), p), tween(cN, dN, p)
pal(scene, (floor(x*4) + 16*(y > 0.5))/32)
```

**Colours.** `#rrggbb` names a colour by its bytes: the channel `cc` is
exactly `cc/255`, so `#ff8000` is drawn as 255, 128, 0. A colour goes only
in a colour line, never in a name (`v = #f80` is an error: colours are not
values). A colour line with a colour in it (a `#…`, or an `rgb(r, g, b)`
inside it) is a **colour expression**: it is read three times, once for
red, once for green, once for blue, with each `#…` that channel's value and
each `rgb(r, g, b)` inside it that channel's value, and the rest as usual.
So

- `#f80 * k` is `rgb(k, k*0.533, 0)`: the colour at brightness `k`;
- `mix(#102040, #ff8800, k)` goes from one colour to the other as `k`
  goes from 0 to 1 (not clamped);
- `pick(n, #f00, #0f0, #00f)` and `c ? #fff : #888` choose a colour;
- `mix(rgb(ur, ug, ub), #b08040, a)` mixes the picture under with a colour;
- `#f80*0.5 + #008*k` adds two colours, each channel clamped at the end.

Each step runs once per channel: a colour expression costs what the
three channels written out as `rgb(…)` cost (`#f80 * k` is one multiply:
a channel of 1 is free, of 0 folds away), and it holds the same values
at once (an `rgb(r, g, b)` inside reads only its channel's value in each
reading). `hsv`, `pal` and `gray` take values only: they can't go inside a
colour expression (`pal(fire, k) * #fff` is an error); `rgb(r, g, b) * k`
can. The one exception is a palette **times values** as the whole colour:
`pal(fire, k) * light` (or `* a * b`) is the palette's colour with each
channel scaled, exactly `rgb` of its channels times `light`, in one step
(not a `multiply` layer); `pal(fire, k) * light + 0.1` is still an error. Coverage goes on the outer `rgb` only:
`rgb(mix(#000, #f80, k), 0.5)`, not `mix(rgb(#f80, 0.5), …)`.

Palettes: `fire` (black, red, orange, yellow, near white), `ice` = `ocean`
(black, navy, blue, cyan, near white), `amber` (black to warm amber),
`rainbow` (**black at 0**, red, orange, yellow, green, blue, violet, magenta,
dark at 1 — not cyclic: for a seamless rainbow use `hsv`), `chrono` (black,
purple, blue, white at ~0.75, purple, dark), `gray`.

Every colour takes one more, optional value: **coverage**, how much of the
pixel it covers, 0..1 (clamped): `rgb(r, g, b, k)`, `hsv(h, s, v, k)`,
`pal(P, v, k)`, `gray(v, k)`, and for a colour expression `rgb(c, k)`
(`rgb(#ff3333, k)`). Where it covers less than all, what is below
shows through: `result = below + (colour − below)·k`, in 8-bit channels.

## 7. Layers

```psi
loop 4
layer { hsv(x + t/4, 1, 1) }
layer multiply { gray(py % 2 ? 1 : 0.6) }
```

`layer [over|add|multiply|screen|max|min] { … }` blocks stack bottom to top,
`over` by default. Per 8-bit channel, `d` below, `s` the layer's colour:
over `s`; add `min(255, d + s)`; multiply `d·s/255`; screen `d + s − d·s/255`;
max; min. Then coverage moves `d` towards that result. A layer has its own
names (two layers may both set `v`); it
sees names set before it outside the layers, but may not set them again.
`loop` and `smooth` go outside layers. Layers do not nest. A layer under an
opaque `over` layer (no coverage, or a constant ≥ 1) is dropped (free).

**Slow layers: `layer [blend] rate N { … }`** (N 2..200). The bottom
layer, or a run of layers from the bottom with the same N, is redrawn
every Nth frame the formula is drawn (at its rate), a band of rows
a frame: row r (from the top) is in band `floor(r·N/32)`, and in frame k
it shows the slow layers as at frame `k − ((k − band) mod N)`, their `t`
taken back to it (the clock, sliders and `seed` as now). A slow layer that
reads no `t` is redrawn only when what it reads changes (once a second for
a clock's `second`). The layers above are drawn over it every frame. Rules
(E941-E947): `rate` only on the bottom run, one N, at least one layer above
it, the bottom one opaque (no blend, no coverage), no `ink` or `ur ug ub
ul` in a slow layer. Cost: the slow layers' pixel steps
÷ N, plus a row copy; as a look the slow layers are drawn every frame.
Commutative blends (`multiply`, `min`, `max`, `add`, `screen`) let a
static mask sit at the bottom: Big clock's digits as `layer rate 50 {
gray(lit) }` under `layer min { hsv(…) }` draws the same frames as the
one-layer Big clock. Fast motion in a slow layer shows bands moving at
different times: use it for what changes slowly.

## 8. Over a GIF

A formula can draw over the GIF playing. The bottom of the stack is the
picture under the formula: the bottom layer, a blend other than `over`, or a
coverage below 1, let it show through, and `ur ug ub ul` read it at the
pixel. A formula that does neither replaces the GIF (and is refused as a
GIF look as it is). Alone, the picture under it is black. Looks are capped
at 12 ms (a look over 8 ms is drawn every 4th refresh, about 30 a second). **Any** formula
can be a look: a **`look screen 40`** line at its top (section 4) says how it
goes on. The compiler applies that blend and amount to the formula's
colour, so the formula itself is written as if alone. A formula with layers of its own goes over only (`look` or `look over 60`). A look is drawn about 50 times a second over a GIF (25 when it takes more than 8 ms a frame): a formula's
`smooth` line is not used there.

**Moving the picture: `under(x, y)`.** In a colour expression (the last
line, like `#f80`), `under(x, y)` is the picture under the formula at pixel
(x, y), the nearest one, held to the panel's edges; `under` alone is this
pixel's. So effects that move the GIF are one line:

```psi
look
loop 2
-- shake: the picture moved a pixel or two from side to side
under(px + floor(sin(t*2)*2), py)
```

Pixelate: `under(floor(px/4)*4 + 2, floor(py/4)*4 + 2)`; mirror:
`under(127 - px, py)`; a wave: `under(px + sin(py/16 + t/2)*3, py)`.
`rgb(under(…), k)` gives it a coverage, but a colour can't take its red from
one `under` and its blue from another: for a colour fringe write
`mix(under(px - 1, py), under(px + 1, py), 0.5)`, or read the channels at
the pixel with `ur ug ub`.

## 9. Functions

```psi
loop 8
fn wave(x, y) = sin(x*2 + t/8) + sin(y*1.5 - t/4)
fn plasma(x, y) {
  w = wave(x, y)
  hsv(w/4 + t/8, 0.9, 1)
}
-- folded: the same quarter in every corner, mirrored
plasma(abs(x - 0.5)*2, abs(y - 0.5)*2)
```

- `fn NAME(a, b) = …` is one line; `fn NAME(a, b) { … }` is lines: names
  set (`v = …`), then its value or colour on the last line. A function
  is **written out where it is called** (the compiler reads it again with
  its values in place): no cost of its own, the same steps as the line
  written out, and an unused function costs nothing.
- Its values are names inside it, hiding names outside of the same name;
  the names it sets stay inside. It sees the formula's other names (set
  above the call) and every built-in.
- **Values named `x` and `y`** move what comes from them: inside, `px`,
  `py`, `i`, `cx`, `cy`, `r` and `angle` are those of the place (x, y). So
  `p(1 - x, y)` draws `p` mirrored, `p(frac(x*4), y)` four times across.
  (The same holds at the top: `y = y + sin(x*8 + t)*0.05` bends what
  follows.) `ur ug ub ul` and `ink` stay the real pixel's.
- **What it gives**: a value (`gray(f(x))`); a colour to mix
  (`fn sky(v) = mix(#102040, #f80, v)`, then `mix(sky(y), #fff, k)`); or a
  whole colour (`hsv`, `pal`, `gray` on its last line), used alone as the
  formula's or a layer's last line.
- **Lines that draw**: a function whose lines draw (`pset`, `line`,
  `circfill`, `for`, `if`) is called on a line of its own inside `draw { }`
  (section 10).
- Functions don't call themselves; reading them again is bounded (a
  function called many times over in nested functions is refused).
- In the web editor, the line `use Plasma as p` puts the saved formula or
  example called Plasma in as `fn p(x, y) { … }` (one with a single colour
  line, no layers or draw). Anything shared or saved is the written-out
  text. A model writes `fn` directly.

A crossfade is `mix(a, b, k)` of
two colour functions, or a second layer whose coverage moves with `t`; a
mask is a coverage taken from a function's value (examples 23 and 24).

## 10. Drawing: lines and dots, once a frame

```text
draw {                      -- once a frame, before the pixels; the canvas starts empty
  for k < 192 {             -- k = 0, 1, … 191 (a whole number 1..1024, written out)
    … values of k …         -- names set in a loop are its own
    line(x0, y0, x1, y1, v0, v1)   -- or dot(x, y, v)
  }
}
pal(ice, ink)               -- the pixels read the canvas as ink, 0..1
```

- **Coordinates are pixels**, x across from the left (0..127), y **down
  from the top** (0..31), as `px` and `py`; fractions round to the nearest
  pixel (½ goes up to the next whole number). Anything off the panel is clipped; ends are held to
  −512..639 × −512..543.
- **Ink** is 0..1 (default 1; `line` with one ink uses it at both ends): a
  line's ink runs evenly from `v0` at its start to `v1` at its end in 1/255
  steps. Where shapes overlap the brighter wins (`max`), so crossing lines
  never darken and near edges beat far ones without sorting. No
  antialiasing: one pixel wide, as the Starfield and Wireframe cube examples draw.
- **Inside `draw { }`** only values that are the same for every pixel: `t`,
  the clock, the sliders, values made from those, tables, loop counters. A loop
  counts with a literal number; loops nest two deep; the loops' turns in a
  frame (each run of a body counts one, an inner loop's every run) are at
  most 2,048. A value inside a loop that doesn't use its counter is worked
  out once a frame anyway (hoisting, as everywhere). Names set in `draw` but
  outside its loops are seen after it.
- **`ink`** is what was drawn at this pixel. `ink` with no `draw { }` is an
  error; a `draw { }` that nothing shows (no `ink` in a colour that can be
  seen) is left out. One `draw { }` per formula: functions that draw are
  called inside it.
- **`ink(n)`** (n a whole number, 1 to 255) is the canvas in `n` levels, a
  whole number: what was drawn with ink `k/n` reads `k`, exactly, for every
  k ≤ n. Draw each kind of thing with its own tag and colour them with a
  `pick`: `line(…, 6/16)` for the hills, then `pal(P, pick(ink(16), …))`.
  One step a pixel (~90 ns), no `+ ½` offsets, no `floor`.
- **Tables**: `table V = -1, 1, 0.5` at the top of the formula,
  numbers only, up to 256 a table (1,024 in all tables and sprites); `V[k]` is number `floor(k)` counting from 0, and
  0 outside the table. Any level: per pixel `V[px % 3]` is one step, like
  `pick`. A comma may end a line and the numbers go on.
- **Colour comes from the pixels**: `pal(ice, ink)`, `#40c0ff * ink`,
  `hsv(x, 1, ink)`, `layer screen { gray(ink) }` over a GIF — the canvas
  holds one number a pixel, the colour is the last line's.
- **Every frame starts empty**: nothing carries over from one frame to the
  next, so a frame depends only on `t` and the other inputs. (The panel's
  glow setting can add trails when it plays.)

```psi
-- twelve spokes turning, brighter at the rim
loop 4
draw {
  for k < 12 {
    an = k/12 + t/4
    line(64, 16, 64 + cos(an)*40, 16 + sin(an)*14, 0.2, 1)
  }
}
hsv(x, 0.6, ink)
```

### Painting: colours, the last painted wins

To draw a **picture** of things with their own colours (a sun, a car, a
score), paint it. Paint calls go inside `draw { }` and end in a colour:
`#rgb`/`#rrggbb`, `pal(P, v)` or `gray(v)` (never `rgb()` or a number). The
paint canvas is laid **over** the colour line (and over every layer), and
where two things are painted on the same pixel **the later wins**: paint
back to front. Coordinates are pixels from the top left, rounded to the
nearest pixel.

| call | paints |
|---|---|
| `cls(c)` | every pixel |
| `pset(x, y, c)`, `dot(x, y, c)` | one pixel |
| `line(x0, y0, x1, y1, c)` | a line |
| `rect(x0, y0, x1, y1, c)` / `rectfill(…)` | a box's edge / the filled box, corners included |
| `circ(x, y, r, c)` / `circfill(…)` | pixels whose centre is within r + ½ (the edge / all) |
| `trifill(x0, y0, x1, y1, x2, y2, c)` | pixels whose centre is inside the triangle |
| `spr(s, x, y [, flip])` | sprite `s`, top left at x, y; flip 1 across, 2 down, 3 both; its key's numbers are colours (`key . 0, R #d22`), 0 nothing |
| `spr(s[f], x, y [, flip])` | frame `f` of a sprite with frames (`sprite s[n] {`); `f` floored and wrapping round: `spr(walk[t*8], x, y)` cycles |
| `print("TEXT", x, y, c [, font])` | text (32 characters at most), the 5×7 font, or `small` (4×6) |
| `print(v, x, y, c [, font [, digits]])` | the whole number v, at least `digits` digits; font `small`, `normal` or `bold` (chunky digits) |

- `if c { … } else { … }` inside `draw` paints (or inks) only some things.
- A formula that paints may leave out its colour line: under the paint is
  then the picture under the formula (the GIF; black alone).
- 127 colours a formula: each `#…` one, each palette used in `pal` 32.
- `line(…)` and `dot(…)` with a **number** last (or none) draw ink, as
  above; with a colour last they paint.

```psi
name "Night drive"
about "A red car on a road at dusk, the lane marks rushing past"
loop 2
sprite car {
  key . 0, R #d22, W #9cf, K #111
  ..RRRR..
  .RWWWWR.
  RRRRRRRR
  .K....K.
}
draw {
  circfill(100, 8, 6, #fc4)
  trifill(0, 25, 34, 12, 70, 25, #264)
  rectfill(0, 25, 127, 31, #333)
  for k < 9 {
    m = k*16 - frac(t/2)*16
    rectfill(m, 28, m + 7, 28, #fff)
  }
  spr(car, 56, 21)
  print("GO!", 4, 2, #fff)
}
mix(#124, #f84, y)
```

## 11. Going on without repeating: `loop forever`

`loop forever` (instead of `loop N`) is a formula with no loop: `t` is the
seconds since it started and grows without end, so a drive, a sky or a
cloud field never comes back to where it was. Each time it plays it
starts at `t = 0`, with a new `seed` (0..1, the same for the whole play):
add `seed*1000` to a distance to start somewhere else each time.

`t` here is kept exactly (to 1/65,536 s) however long it plays. A value
made from it is checked by the compiler: it must end up in one of the
forms below, which bring it back into the number range. Once a frame (`t`,
and what you make of it with values that are the same for every pixel) it
may be:

- added to, taken from, multiplied or divided by values the same all frame
  (`t*0.15 + seed*1000`, `t/8`, `t*a`): still growing;
- taken back to an ordinary number by `frac(…)`, `% n`, `sin cos tri saw
  sqr`, `noise(…)`, `hash(…)`, a comparison (`t > 20`, `step(30, t)`),
  `min`/`max`/`clamp`, `smoothstep(0, 20, t)` (a fade-in) or `floor(…)` then
  one of those. Each gives exactly what it gives for a short `t` (a `loop
  forever` formula draws the same frames as with `loop 3600` while its
  values fit a number), and carries on past it without stopping or
  jumping: `frac(t*10)` keeps ticking ten times a second after 55 minutes,
  where `loop 3600`'s `t*10` stops at 32,767.

And it may have **a part per pixel or per row added to it** (`t*0.5 + x*8`,
`u + ZH[py]`) when that goes straight into `frac`, `sin cos tri saw sqr`,
`noise` or `% n`, or is multiplied by a value the same all frame (`(t + x)*0.3`),
on the way there (the growing part's fraction is added in: exact).
Divided, it is an error (write `t/3 + x/3`); so is anything else: `t*x`, `sqrt(t)`, `t*t`, a table read at
`t`, a growing value as a coordinate in `draw { }`. A colour line held to
0..1 anyway takes it as it is (`gray(t/60)` is white from a minute on);
`hsv`'s hue takes its fraction.

```psi
loop forever
smooth
u = t*0.15 + seed*1000   -- a distance, in noise cells: grows without end
ahead = noise(u + y*0.5, 0, 0)     -- per row: the track a little further on
glow = smoothstep(0, 5, t)         -- a fade-in over the first five seconds
hsv(ahead + x*0.2, 0.8, glow*noise(x*8 + t, y*4, u))
```

A `loop forever` formula has no seam, so it needs no fade or blend where
a loop would wrap.

## 12. Limits

| limit | value | error says |
|---|---|---|
| source | 32,768 bytes, comments included (a shared link past ~1,500 may be cut by apps; the gallery takes formulas up to 8,192 bytes once compiled) | too long |
| steps | 768 in all: per frame + draw + per row + per pixel + one per layer (the column run's and the still cache's markers not counted) | too long for the panel: N steps (per frame …, draw …, per row …, per pixel …) |
| live per-pixel values at once | 12 | holds more than 12 values at once |
| constants + per-frame/per-row values held at once | 241 with the inputs, ~232 of your own (a value's slot is used again once nothing reads it any more: a per-frame value only the frame's steps read frees its slot for the rows' values, a row value the pixels don't read for the next one; constants and values the pixels read hold theirs all frame) | needs N numbers and once-a-frame values, more than the 241 it can hold (with the steps by section) |
| nesting | 48 levels of brackets, operators and function calls | nested too deeply |
| `loop` | 0.1..3600 s, or `forever` | between 0.1 and 3600 seconds |
| values that grow without end (`loop forever`: `t` and what is made of it once a frame) | 15 at once | too many values that grow without end |
| `noise` of a growing value with a part per pixel or per row | 4 different growing values | four different ones at most |
| `smooth` / `fps` | `smooth` (every refresh); `fps` 100, 50 or 25, the older spelling | `fps` is 25, 50 or 100 |
| functions read again (each call, the calls inside it included) | 65,536 tokens in all | calls its functions too many times |
| `for` count | a whole number 1..1024, written out | `for` takes a name and a count |
| loop turns a frame (every run of a loop's body) | 2,048 | draws too much a frame |
| loops inside loops | two deep | two deep at most |
| `table` numbers | 256 a table; 1,024 in all (sprites and texts share them; each table and sprite starts at a multiple of 4) | a table holds 256 numbers at most / tables and sprites hold 1024 numbers in all |
| built-in inputs read | 24 (each `since` and `was` one more) | built-in inputs at most |
| `palette` (your own) | 1 to 32 colours; 8 palettes of colours (a store of their own; one in a tween's half takes half a place); `pal` and `cycle` read 3 (with `cycle`'s turns) | a palette is 1 to 32 colours / 8 palettes of its own at most / holds 3 palettes that `pal` and `cycle` read |
| `tween` | its weight once a frame; 4 working palettes at once; a half's palettes 16 colours at most | mixes a palette once a frame / palettes worked out at once / a palette's half is a tween of palettes of your own |
| `sprite` | key: 16 characters; rows: 64 wide, 32 tall; stored in the 1,024 table numbers (a 26 × 9 picture with 4 key characters takes 23) | `X` is not in the sprite's key / as wide as its first / 1 to 32 rows / tables and sprites hold 1024 numbers in all |
| `sprite s[n]` (frames) | 1 to 64 frames, each 64 wide and 32 tall at most, all one size, one key; stored once: 1 + keys + n × a frame's numbers | a sprite's frame count is a whole number from 1 to 64 / need a number of rows that divides by / a frame has 32 at most |
| `draw { }` blocks | one | there can be one `draw { }` block |
| lines and dots drawn a frame | 2,048; and 16,384 line steps (pixels walked, on the panel or off; a line wholly off one side walks none): past either the rest are skipped, the same on every device | — |

Unused names and functions cost nothing; constants fold (`2*3` is 6; `x/8` is
a multiply).

## 13. The cost model

The panel's processor runs each step for 4,096 pixels; the estimate is
`(45 + Σ per-pixel step costs) ns × 4096` (+ each per-row step's ~0.4 µs a
row, 32 rows: ~13 µs a frame on the VM, ~10 with the JIT; + each per-frame
step's ~0.4 µs, once),
then × 1.15 for what playing it adds (the copy to the panel, the picture
under a look), where every colour costs 120 to write when it varies per
pixel (about 5 when it is one value along a row), so `gray(x)` is 165.
It is calibrated on the device (within ~12 % for layers and looks).
**The JIT's estimate is the tier where it draws**: the panel compiles the
pixel and row stages of most formulas (the JIT: its steps cost ~a third
of the VM's), and where its kernel takes the formula `psi check`, the
editor's light / medium / heavy and the gallery's 10 ms count the JIT's
estimate, the VM's shown beside it as "without the JIT" (`psi check` says
when the JIT refuses one, and why: then the VM's counts). **The panel's
refusals count the VM's**: 40 ms, and 12 ms for a look,
by the plain VM estimate with no still cache, because the panel may have
to draw any formula that way (the JIT off, short of memory, or failing
its self-check; the cache refused). A formula can rate light with the
JIT and still be refused; `psi check` then prints `refused:` and exits 1,
and the editor says "Too heavy for the panel". The JIT's estimate is
fitted to how the panel draws a Formula (−13 % to +11 % on the measured
Formulas); the frame the panel reports while it plays adds racing the
beam and the writes (~15 % more, the VM's the same).
**Hoisting is automatic**: a value is computed as rarely as its inputs
change — constants once, `t`/clock/slider-only values once a frame,
`y`/`py`-only values once per row (32 times), the rest per pixel. So
`sin(t/8)` is free and `sin(y*4)` nearly free; only per-pixel work counts.
**Ranges are automatic too**: the panel knows each value's range from
`x y px py i` (0..1, 0..127, …), `t` (0 to the loop's length), the sliders
(0..1), the clock, `min`, `floor`, `sin`, `%`, comparisons and the
constants, and a `+ − *` whose result can't leave the number range skips
its overflow check (the cheaper rows below); a multiply by 1/2ⁿ is a shift,
and a division by a number or by a value the same along a row is a few
multiplies (exactly the division: `/` gives the same at every level).
`min(near, 10)*min(near, 10)` is cheaper than an unbounded `near*near`.

| per pixel | ns | | per pixel | ns |
|---|---|---|---|---|
| + − compare min max step and or `%`2ⁿ | 50 | | `sin` `cos` | 110 |
| `*` | 86 | | `tri` `saw` `sqr` `select` `clamp` | 60 |
| + − that can't overflow | 28 | | `*` that can't overflow | 41 (37 when the product is small) |
| `*` by 1/2ⁿ (`*0.5`, `*0.125`) | 33 | | `/` by a number, or by a value the same along the row (`/3`, `/s`) | 136 (`/2ⁿ` 53; 253 by a value that can be under 1) |
| `%` (other) | 113 | | `mix` | 130 |
| neg abs floor frac not | 40 | | `smoothstep` | 214 + a division if its edges vary |
| `/` by a varying value | 360 (`1/v` 230) | | `hash` | 220 |
| `sqrt` | 229 | | `atan2` | 384 |
| `len` | 472 | | `noise` | 855 |
| `noise` of a growing value (section 11) | 870 | | | |
| colour `rgb` | 120 | | colour `hsv` | 195 |
| `ur` `ug` `ub` | 70 | | `ul` | 140 |
| `under(x, y)` (each channel; the JIT's ~75) | 275 | | | |
| `digit` `glyph` | 240 | | `bit` | 55 |
| `pick` (values the same for every pixel) | 100 | | `pick` of per-pixel values | its compares and selects |
| a sprite's pixel, `s[u, v]` | 315 | | | |
| each extra layer | its colour + 190 (multiply 245, screen 300, max/min 180; with coverage add 575, multiply 630, screen 600, max/min 450, over 390) | | showing the picture under | free |

**The draw stage** adds, a frame: ~420 ns for each step each time it runs
(a loop's body counts as often as it turns, its end too), a line ~1,100 ns +
320 a pixel walked (its longer side when that side's ends are constants, at
least 12 pixels otherwise), a dot ~400, and 10 µs to clear the canvas; per
pixel `ink` is 70 and `T[k]` 100 (measured on the device). **A loop of 32
turns or more runs as lanes**: each step of its body is worked out for
128 turns at once, at about the table's per-pixel cost a turn (`hash` 220,
`*` 86, `+` 50, `/` 685: the same functions, the same picture), then its
lines and dots are drawn turn by turn as above; so 192 streaks of ~15
steps each are ~1 ms of values (two lanes of 128) plus their lines, not
~2.5 ms. A loop inside another, or one under 32 turns, runs a turn at a
time.

**Painting** adds, a frame, for each call as often as it runs: ~1.7 µs,
then what it walks at its kind's price (measured on the device): `pset`
nothing more; `line` ~300 ns a pixel of its longer side; `rect` and
`rectfill` ~130 and ~150 ns a pixel of their box plus ~0.3 µs a row;
`circfill` ~430 ns a pixel of its box (2r + 4 square), `circ` ~330 plus
~800 for each pixel inside it (it tests the neighbours), each with ~3 µs
to start; `trifill` ~830 ns a pixel of its box plus ~0.6 µs a row (the
dearest: a triangle across the panel is ~3.4 ms); `spr` ~350 ns a cell of
the sprite; `print` ~140 ns a cell of its characters (35 a character, 24
small; a number ~4 µs more); `cls` ~5 µs. Then laying the paint over the
picture: ~0.2 ms a frame, ~0.4 ms when everything is painted (a `cls`).
So paint small things freely; a big filled shape costs by its pixels (a
128 × 16 `rectfill` ~0.3 ms, the same as a `trifill` box a sixth of it),
and a field of colour is cheaper as the colour line. The JIT does not
change the draw stage: it costs the same either way.

**Common pairs are one step** (the same picture, worked out in one pass):
a checker `(floor(u) + floor(v)) % 2` (~75 ns saved), `a*k + c` (~20),
and the colour `pal(P, c ? A : B)` (~190 saved with `* k` of a row value,
~130 with a per-pixel `k`), `pal(P, pick(m, …))` (~50), `pal(P, ink)` and
`gray(ink)` (~70). The compiler combines these by itself; write them as usual.

**Two things are worked out less often than per pixel, by themselves**
(the same pictures either way):

- **The column run.** A value of `x`/`px` and per-frame values only (`sin(x*3
  + t/8)`, `px*k + s`, a rotozoom's column wobble) is the same down a
  column: the panel works such values out on the first row of a frame and
  keeps them, so they cost a 32nd of the table's figure. Write a value that
  is a column's part plus a row's part with the brackets that say so:
  `u = (cu + cs*sc*dx) + (wob - sn*sc*dy)` is one add a pixel, not four
  steps. (It holds a register each for the whole row.)
- **The still cache.** A value of the pixel's position alone (`x y px py
  i` and constants: `len(cx, cy)`, `atan2(…)`, `1/len(…)`, `r`, `angle`) is
  the same every frame. The compiler picks the **two** such values that save
  the most (each at least ~0.4 µs a pixel), and the panel works them out
  once and keeps them (16 KB of its memory each) while it can spare the
  memory; then they and the steps only they need cost nothing a frame. It is
  for a Formula played on its own only (a look is estimated without it), and the
  panel may let it go at any time (then every step runs, slower, the same
  bytes). `psi check` prints both estimates. So a tunnel's depth and angle
  are free, but `depth*a` is not still (a slider moves): keep the sliders
  out of the values you want kept (`twist = 1 -- try 0 to 3`).
- **Ask the compiler.** `psi check` prints notes with their lines: what
  the still cache and the column run took, the heaviest value they could
  not take and what kept it out, a `pick` made per pixel by one per-pixel
  arm (`pick(m, a, b, c*px)` is ~2n+2 steps a pixel; `pick(m, a, b, c) +
  extra` is one), a left-to-right sum or product that works a frame or row
  part out per pixel (`px - 64 - X` → `px - (64 + X)`; products may round
  differently in the last bit), and a draw loop of 32+ turns run as lanes
  (costed for 128 turns a lane). `psi check --levels` gives every value's
  level and the chain to the input that set it; `psi check --same-as
  old.psi` proves a rewrite draws the same frames.
- **noise at a whole z** (`noise(x, y, 0)`, any whole constant third
  value) is ~470 ns, half the 855 of a moving one.

Ratings: **light ≤ 5 ms**, **medium ≤ 8 ms**, **heavy** beyond, each said "close to" the next within 15 % of its edge (the
estimate is the worst frame at any setting, and can read up to ~15 % under the panel) (heavy: drawn every 4th refresh or less often; `smooth` needs ≤ 5 ms
for every refresh, else it is drawn every 2nd; the panel refuses past 40 ms on the VM, 12 ms for a look). The worked
examples here are ≤ 10 ms; example 35 rates heavy. Division by a constant is a
multiply. One `noise` or `len` is fine; four are heavy. Per-pixel `px`
arithmetic costs the same as `x` arithmetic.


**Scenes.** `scene city when c { … }` holds `name = …` lines whose row and
pixel steps run only while `c` is not 0 — `c` once a frame (`t`, the
clock, sliders) or once a row (`py`, `y`, a row value: the scene is skipped
on the rows it can't touch), never per pixel (E970). After the block a
name it set reads its value while `c` is on and **0 while it is off**
(inside, the names read their values as usual). Only `name = …` lines go
in a scene (E971); 15 scenes at most (E972); a `rate` layer can't read a
scene's per-pixel values (E973). The panel tests a scene's `when` once a
row (and the JIT once a pixel: a branch), skips its steps and zeroes what
is read after; its values never share a step with the same value outside
it, and none goes in the still cache or the column run. **The estimate
counts every step outside scenes plus the two costliest scenes** (the
panel budgets for two scenes at once: a transition shows two). `psi check
--ms …` also costs each frame listed as the panel draws it: every scene by
the rows its `when` is on in that frame (a scene `when city * (py < 13)`
costs 13 rows' worth), the draw stage's arms that frame takes, and the
worst of them. To cycle through places, make each place a scene, read
all of their names in the colour line, and choose the `when` conditions so
that at most two are on at a time:

```psi
loop 8
city = frac(t/8) > 0.5
scene towers when city * (py < 20) {
  h = hash(floor(px/6), 3)
  lit = (frac(px/6) > 0.3) * (frac(py/3) > 0.4) * (h > 0.3)
}
scene sea when 1 - city {
  wave = sin(x*12 + t*2 + y*6)*0.5 + 0.5
}
rgb(lit, wave*0.3 + lit*0.5, wave)
```

## 14. Idioms

- **Without end**: `loop forever`; move by `t*k` inside `frac`, `sin`,
  `noise`; start somewhere else each play with `+ seed*1000` (section 11).
- **Fast motion**: `smooth` (a line of its own in the header, like `loop`)
  draws every refresh (about 100 to 125 a second, by panel) instead of
  every 2nd, for things that move several pixels a frame (streaks,
  wireframes): smoother, if the formula is light (≤ 5 ms; heavier ones are
  drawn every 2nd refresh). It never changes the speed: `t` is the frame's
  time either way. Most formulas need no `smooth` line. (`fps 100` is the
  older spelling of it, still read.)
- **Seamless loops**: with `loop N`, move things by `phase` (or
  `phase*k`, k whole) inside periodic functions (`sin`, `frac`, `tri`,
  hue); `phase` is `t/N` exactly. A product of `t` that passes 32,767
  within the loop holds still from there (`psi check` notes it).
- **Circles**: `r` (or `len(px - 63.5, py - 15.5)` in pixels); a disc
  `step(r, 0.3)`; soft edge in pixels: `smoothstep(rad + 0.5, rad - 0.5, d)`.
  A circle about another point: `len(cx - 1, cy)`. Spokes and sweeps:
  `angle` (`frac(angle - phase)` turns once a loop).
- **Bands and cells**: `floor(px/8)`, `px % 8`, `frac(x*4)`; checker:
  `(floor(px/8) + floor(py/8)) % 2`.
- **Random per column/row/pixel**: `hash(px, 7)`, `hash(py, 3)`,
  `hash(px, py)`; changing over time in steps: `hash(px, py + floor(t*12)*61)`.
- **Per-frame values**: a value made only from `t`, the clock and the
  controls is worked out once a frame by itself (there are no `frame { }`
  blocks).
- **Lighten/darken a GIF**: `layer multiply { gray(k) }`; tint:
  `layer multiply { rgb(…) }`; glow: `layer add { … }` or `screen`.
- **Shapes over a GIF**: `layer { rgb(r, g, b, shape) }` where `shape` is
  0..1: only the shape covers.
- **Crossfade**: `k = smoothstep(0.25, 0.75, sin(t/N)*0.5 + 0.5)`, then
  `mix(a(x, y), b(x, y), k)` of two colour functions (`#…`/`rgb` last lines).
- **Mirror / tile / zoom a function `fn p(x, y)`**: `p(abs(x - 0.5)*2, y)`, `p(frac(x*4), y)`,
  `p((x - 0.5)/2 + 0.5, (y - 0.5)/2 + 0.5)`.
- **Digits and text**: work out, from `px` and `py`, which cell the pixel
  is in, which character goes there (`pick`, character codes in quotes),
  and the column and row inside the cell; `digit`/`glyph` is the pixel, 0
  or 1, ready for `hsv`'s value, a coverage or `#…*`. Scale by dividing
  the offsets. The next block writes HELLO at twice the size in the
  middle; examples 26 and 27 put it to work.

```psi
-- 5 letters x 10 px (the 5-px cell, doubled) = 50 px, from column 39
u = px - 39; v = py - 9              -- offsets from the text's top left
ch = pick(floor(u/10), 'H', 'E', 'L', 'L', 'O')   -- which letter (0 outside)
gray(glyph(ch, floor(u/2) % 5, floor(v/2)))
```

  (`pick` gives 0 outside the word and character 0 draws nothing, so
  either side is blank; `%` is floored, so `floor(u/2) % 5` is the column
  even left of the text.)
- **Colours**: name them by their bytes and do the arithmetic on the
  colour: `#80b3ff * glow` (light blue at brightness `glow`),
  `mix(#1a1033, #ff8020, k)` (a two-colour gradient), `pick(k, #f00, #0f0)`.
  `rgb(#ff3333, k)` covers `k` of the pixel.
- **Your own patterns**: pack rows of pixels into a whole number and read
  them back with `bit(row_bits, column)`, e.g. an 8-pixel row pattern
  `bit(165, px % 8)`.
- **Particles** (stars, sparks, snow): `draw { for k < N { … } }` with each
  particle's start from `hash(k, …)` and its place from `t`: `frac(hash(k,
  1) + t/L)` cycles it once a loop. A streak is a `line` from where it was
  a moment ago to where it is, its ink fading towards the tail; a point is
  a `dot`. Hide a particle that has left the panel with ink 0 at both
  ends (`line(…, lit*shown, lit*shown)`): such a line, like one wholly off
  one side of the panel, walks no steps, but one partly on it walks all of
  them, off the panel too, and they count against the 16,384 a frame.
  Example 31.
- **A wireframe**: the corners in one `table` (x, y, z after each other),
  the edges in another (pairs of corner numbers); `for e < EDGES`, read the
  two corners (`V[E[e*2]*3 + 1]` is the first corner's y), turn them with
  per-frame `sin`/`cos` and project (`64 + x*36/(z + 128)`), then `line`
  with ink from the depth. Example 32.
- **Ranges**: keep `hsv`'s value and `rgb`'s channels in 0..1 by design
  (`*0.5 + 0.5` maps −1..1 to 0..1); a value outside 0..1 is clamped to 0
  or 1.

## 15. Common mistakes

Each block below fails to compile with the sentence in its first comment.

```psi error
-- error: grows without end in `loop forever`
loop forever
gray(frac(t*x))
```

`t*x` would be a value per pixel that grows without end. Make the growing
part a frame's and add the pixel's: `frac(t + x)`, `sin(x*3 + t/8)`.

```psi error
-- error: `seed` is for formulas that go on without repeating
gray(seed*x)
```

Only a `loop forever` formula has a `seed`.

```psi error
-- error: `Y` is not in the sprite's key
sprite s {
  key . 0, X 1
  .XY.
}
gray(s[px, py])
```

Every character of a sprite's rows needs its number in the key line.

```psi error
-- error: a palette is 1 to 32 colours
palette sea = #003, 0.5, #fff
pal(sea, y)
```

A palette holds colours only (`#…`).

```psi error
-- error: there is no power operator
gray(x ^ 2)
```

Write `x * x`. Likewise there is no `pow`, `exp`, `log`, `pi` or `tan`
(angles are turns: use `0.5` for half a turn).

```psi error
-- error: unknown function `pow`
gray(pow(x, 2))
```

```psi error
-- error: to multiply, write `2 * x`
gray(2x)
```

A value may be set again, and each use reads the latest above it: `v = x`
then `v = v * 2` is `x * 2` from there on (a layer, a function or a loop may
set a name from outside too: its own until it closes). Functions, tables, sprites, palettes and controls keep their names:

```psi error
-- error: is already the name of a table
table T = 0.5, 1
T = 2
gray(T[0])
```

```psi error
-- error: is a whole colour: it can only be the last line
v = rgb(x, y, 0)
gray(0)
```

Colours are not values: compute numbers, then end with one colour.

```psi error
-- error: the colour has to be the last line
rgb(x, 0, 0)
v = 1
```

```psi error
-- error: with layers, every colour goes inside one
layer { gray(x) }
gray(y)
```

```psi error
-- error: the last value of `digit` is a font: normal (the default), small or bold
gray(digit(3, px % 5, py, 2))
```

```psi error
-- error: a character goes in quotes, one at a time
gray(glyph('AB', px % 5, py))
```

There are no strings as values (quoted text goes only to `print`): one `glyph` per character cell (the idiom above).

```psi error
-- error: unknown palette `blue`
pal(blue, x)
```

```psi error
-- error: is a colour, not a number
glow = #ffcc00
glow * x
```

A colour has no name: write it where it is used, in the colour line
(`#ffcc00 * x`).

```psi error
-- error: is a colour, not a number
hsv(#ff8800)
```

`hsv`, `pal` and `gray` take values; a colour goes on its own or in `rgb(#ff8800, k)`.

```psi error
-- error: a colour is # and 3 or 6 hex digits
#ff880
```

```psi error
-- error: `pick` takes a number, then the values to pick from
gray(pick(x))
```

```psi error
-- error: there are no parts: write a function
part p { gray(x) }
p
```

```psi error
-- error: is a whole colour: use it alone on the colour line
fn p(v) = hsv(v, 1, 1)
gray(p(x) * 0.5)
```

To scale a function's colour, end it with `#…` or `rgb(…)` instead
(`fn p(v) = rgb(v, 0.5, 1)`, then `p(x) * 0.5`), or give the hsv coverage.

```psi error
-- error: draws: call it on a line of its own inside `draw { }`
fn tree(x0) {
  circfill(x0, 20, 4, #2a4)
}
gray(tree(10))
```

```psi error
-- error: `draw { }` runs once a frame
draw { dot(px, 16) }
gray(ink)
```

The draw block runs once a frame, not per pixel: draw at numbers worked out
from `t`, the sliders, tables and loop counters.

```psi error
-- error: `ink` needs a `draw { }` block to read from
gray(ink)
```

```psi error
-- error: `for` takes a name and a count
draw { for k < n { dot(k, 1) } }
gray(ink)
```

A loop's count is a number written out (the cost must be known): loop to
the most and leave some out (`dot(k, 1, k < n)`: ink 0 draws nothing and
costs no steps).

```psi error
-- error: is a loop counter: it can't be set
draw { for k < 4 { k = k*2
  dot(k, 1) } }
gray(ink)
```

Mistakes that compile but look wrong (the contact sheet shows them):

- Treating `y` as up: `y = 0` is the **top** row, so a sky is `y < 0.5`
  and the ground `py > 24`.
- Forgetting the 4:1 aspect: `len(x - 0.5, y - 0.5)` makes ellipses
  (`r` doesn't).
- `cx` and `cy` are in panel heights: `cx` reaches ±2, `cy` only ±0.5.
- `pick` counts from **0**: `pick(k, a, b)` is `a` for `0 <= k < 1`; and
  it is 0 past the end, not the last value.
- `step(v, edge)` instead of `step(edge, v)`: the comparison is reversed.
- A loop that jumps: something moved by `t/3` under `loop 4`.
- `pal(rainbow, frac(…))` shows a black band where it wraps; use `hsv`.
- `hash` hashes the exact number: `hash(x, y)` and `hash(px, py)` are both
  random per pixel but give different patterns, and scaling an input
  (`hash(x*2, y)`) gives a new one. For blocks, hash whole numbers
  (`hash(floor(px/4), floor(py/4))`).
- `sin` is in turns: `sin(x*6.28)` is about six waves across, not one.
- Slow `pal` ramps band (32 steps); `rgb`/`hsv` and `pal(gray, …)` are smooth.
- Bright everything: `add` and `screen` layers only lighten.
- A `draw { }` that shows nothing: no `ink` in the colour (it is then left
  out), or every line off the panel (`line` and `dot` take pixel
  coordinates, y down from the top, as `py`).
- `x`, `y`, `i` and `r` are built in: name a star's place `sx`, `hy`, …

## 16. Worked examples

Each: what it is for, then the formula. Frames are checked against golden
hashes (at 10:09:30, sliders a = 0.5, b = 0.25, c = 0.75; those that read
what is under drawn over a test picture).

### 1. Gradient

The smallest formula: a value as the last line is its gray.

```psi example=gradient
-- left to right: black to white
gray(x)
```

### 2. Still sky

A colour that depends only on `y`: computed once per row, nearly free.
As written it is orange at the top and deep blue at the bottom (y counts
down), an upside-down sunset; swap the ends (`1 - y` for `y`) for orange at
the horizon.

```psi example=sunset-sky
-- a still sky: orange at the top to deep blue at the bottom
rgb(1 - y*0.8, 0.45 - y*0.3, 0.2 + y*0.6)
```

### 3. Scrolling rainbow

Seamless motion: `t/4` with `loop 4` comes back to where it started.

```psi example=scrolling-rainbow
loop 4
-- the rainbow slides left once a loop (t/4 with loop 4: seamless)
hsv(x + t/4, 1, 1)
```

### 4. Checkerboard

Cells from whole pixels: `floor` and `%`.

```psi example=checkerboard
-- 8x8-pixel squares; floor makes whole cells, % 2 alternates them
cell = (floor(px/8) + floor(py/8)) % 2
mix(#001a4d, #e54d4d, cell)          -- navy where cell is 0, red where 1
```

### 5. Plasma

Several waves summed into a hue.

```psi example=plasma
loop 8
wave = sin(x*2 + t/8) + sin(y*1.5 - t/4) + sin(x*1.5 + y + t/8)
hsv(wave/6 + t/8, 0.9, 1)
```

### 6. Rings

`r`, the distance from the middle, is round on the 4:1 panel.

```psi example=rings
loop 4
-- r: the distance from the middle, in panel heights
pal(rainbow, frac(r*1.5 - t/2))
```

### 7. Noise fire

`noise` scaled, moving and fading with height, through a palette. As
written it is hottest at the **top** and the noise moves **down** (y counts
down, so `y*3 - t` moves features towards larger y). For fire rising from
the bottom, use `y*3 + t` and a factor that grows with `y`, such as
`(y*1.2 - 0.2)`.

```psi example=noise-fire
loop 4
-- the noise moves down (y*3 - t); hottest at the top
heat = noise(x*10, y*3 - t, t/2) * (1.4 - y*1.2)
pal(fire, clamp(heat, 0, 1))
```

### 8. Rain

Per-column randomness with `hash(px, …)`. As written the drops move
**up** the panel, each a bright head with a tail below it: `frac(y + t*…)`
grows as y shrinks. For rain falling down, use `frac(y - t*…)` and put the
bright end at the bottom of each streak.

```psi example=rain
loop 4
-- one made-up random number per column: its speed and offset
r = hash(px, 7)
drop = frac(y + t*(1 + floor(r*3))/4 + r)
glow = max(0, 1 - drop*6) * step(0.5, r)
rgb(glow*0.4, glow*0.7, glow)
```

### 9. Starfield

Per-row randomness: three speeds of streaks.

```psi example=starfield
loop 8
-- each row: no star, or a slow, medium or fast one
r = hash(py, 3)
speed = floor(r*4)
p = frac(x*2 + t*speed/4 + r*5)
gray(max(0, 1 - p*(14 - speed*3)) * speed/3)
```

### 10. Bouncing ball

A shape whose position is worked out once a frame, with a soft edge. As
written the bounce (the sharp turn of `abs(sin)`) is at `by = 4.5`, the top
of the panel, so the ball bounces off the top edge; `by = 26.5 -
22*abs(sin(t/2))` bounces it off the bottom.

```psi example=bouncing-ball
loop 2
-- the ball's centre in pixels: across and back with tri, two bounces off the top with abs(sin)
bx = 63.5 + 55*tri(t/2); by = 4.5 + 22*abs(sin(t/2))
d = len(px - bx, py - by)
-- 1 inside 3.5 px, 0 past 4.5 px: a soft-edged disc
ball = smoothstep(4.5, 3.5, d)
rgb(ball, ball*0.6, 0.15 + 0.1*y)
```

### 11. Spotlight

A soft light on a path; values kept in range with `clamp`.

```psi example=spotlight
loop 8
-- a soft disc moving along a figure of eight, over a dim floor
dx = cx - 0.35*sin(t/8)*4; dy = cy - 0.3*sin(t/4)
light = clamp(1.3 - (dx*dx + dy*dy)*4, 0.12, 1)
rgb(light, light*0.9, light*0.7)
```

### 12. Stripes with sliders

Two controls, declared by `control` lines, shaping the pattern.

```psi example=slider-stripes
control width = 0.5 "Stripe width"
control tilt = 0.25 "Tilt"
loop 4
size = 6 + width*24
band = sin((px + py*(tilt*4 - 2))/size - t/2)
rgb(1, band*0.5 + 0.5, band*0.5 + 0.5)
```

### 13. Seconds bar

Following the clock: a bar filling every minute, with ticks.

```psi example=seconds-bar
-- a bar that fills across the panel every minute; ticks every 21 px (about 10 s) along the top
s = second/60
fill = step(x, s)
tick = step(px % 21, 0.5) * step(py, 3)
rgb(fill*0.2 + tick, fill*0.8 + tick, fill + tick)
```

### 14. Dot clock

Hours as lit dots and minutes as a bar: comparisons as masks.

```psi example=dot-clock
-- top: a bar, one pixel a minute; bottom: twelve dots, the hours lit
hr = hour % 12; mn = minute
dot = step(abs(px % 10 - 4.5), 2.5) * step(abs(py - 22), 3) * step(px, 119)
lit = step(floor(px/10), hr - 0.5)
bar = step(abs(py - 8), 2) * step(px - 4, mn) * step(4, px)
rgb(dot*(0.15 + lit*0.85), dot*(0.1 + lit*0.5) + bar*0.8, bar)
```

### 15. Sky by the time of day

A whole-day cycle from `hour` and `minute`.

```psi example=day-sky
-- follows the clock: dark at night, blue by day, warm near sunrise and sunset
day = (hour + minute/60)/24; high = -cos(day)
light = clamp(high*1.5 + 0.3, 0, 1)
warm = clamp(1 - abs(high)*3, 0, 1) * (1 - y)
rgb(0.02 + light*(0.6 - 0.4*y) + warm*0.9, 0.02 + light*(0.8 - 0.35*y) + warm*0.35, 0.1 + light*(0.9 - 0.1*y))
```

### 16. Layers

A picture, scanlines multiplied on, a glow added with coverage.

```psi example=layered-glow
loop 4
-- a plasma, scanlines multiplied on, then a warm glow added in the middle
dx = x - 0.5
layer {
  wave = sin(x*2 + t/4) + sin(y*1.5 - t/2)
  hsv(wave/4 + t/4, 0.9, 1)
}
layer multiply { gray(py % 2 ? 1 : 0.6) }
layer add { rgb(#ffcc66, 0.35 - (dx*dx*4 + cy*cy)*1.2) }
```

### 17. Scanlines over a GIF

The cheapest look: a `multiply` layer that leaves white rows as they are.

```psi example=scanlines-look
-- over a GIF: every other row darker; white leaves the GIF as it is
layer multiply { gray(py % 2 ? 1 : 0.55) }
```

### 18. Old photo over a GIF

Reading the picture under: its colour and brightness, mixed by a control
(a colour expression: `mix` of two colours, each `rgb(…)` of values).

```psi example=sepia-look
control amount = 0.5 "How much"   -- 0: the GIF as it is
look
mix(rgb(ur, ug, ub), rgb(ul*1.1 + 0.08, ul*0.92 + 0.04, ul*0.65), amount)
```

### 19. Glitter over a GIF

Sparkles `screen`ed on: they only lighten.

```psi example=glitter-look
loop 2
-- over a GIF: a new handful of sparkles twelve times a second, screened on
s = hash(px, py + floor(t*12)*61)
sparkle = step(0.985, s) * (0.6 + 0.4*sin(t*6 + s*40))
layer screen { rgb(sparkle, sparkle*0.9, sparkle*0.6) }
```

### 20. A badge over a GIF

A shape with coverage: only the dot covers the GIF.

```psi example=corner-badge
loop 2
-- over a GIF: a pulsing dot in the bottom-right corner; elsewhere the GIF shows
d = len(px - 121, py - 25)
k = smoothstep(3.5, 2.5, d)
layer { rgb(#ff3333, k*(0.7 + 0.3*sin(t/2))) }
```

### 21. Kaleidoscope (a function drawn elsewhere)

A function of `x, y` drawn at folded coordinates.

```psi example=mirrored
loop 8
fn plasma(x, y) {
  wave = sin(x*2 + t/8) + sin(y*1.5 - t/4) + sin(x*1.5 + y + t/8)
  hsv(wave/6 + t/8, 0.9, 1)
}
-- folded twice: one quarter, mirrored into every corner
plasma(abs(x - 0.5)*2, abs(y - 0.5)*2)
```

### 22. Tiles (a function repeated)

`frac` repeats a function across the panel.

```psi example=tiled
loop 4
fn ring(x, y) {
  d = len((x - 0.5)*1, y - 0.5)
  pal(ice, frac(d*3 - t/4))
}
-- four square tiles across: frac repeats its 0..1 every quarter
ring(frac(x*4), y)
```

### 23. Mask (a function's value as coverage)

One function's value decides where another's colour shows.

```psi example=masked
loop 4
fn stripes() = clamp(sin((px + py)/10 - t/2)*1.5 + 0.5, 0, 1)
fn plasma(k) {
  wave = sin(x*2 + t/8) + sin(y*1.5 - t/4)
  hsv(wave/4 + t/8, 0.9, 1, k)
}
-- the plasma shows where the stripes are white, dark blue elsewhere
layer { #000033 }
layer { plasma(stripes()) }
```

### 24. Crossfade (two scenes over time)

A second layer whose coverage moves with `t`.

```psi example=crossfade
loop 16
fn bars() {
  bar = max(0, 1 - abs(cy - 0.35*sin(t/4))*5)
  bar * #ff9933
}
fn rings(k) = pal(rainbow, frac(r*1.5 - t/2), k)
-- 0 to 1 and back over the loop, resting at each end
k = smoothstep(0.25, 0.75, sin(t/16)*0.5 + 0.5)
layer { bars() }
layer { rings(k) }
```

### 25. Picture in picture

A function squeezed into a window, its `px`/`py` following.

```psi example=picture-in-picture
loop 4
fn candy(x, y, k) {
  -- px and py inside follow the place it is drawn at
  band = sin((px + py)/12 - t/2)
  s = clamp(band*1.5 + 0.5, 0, 1)
  rgb(1, s, s, k)
}
-- a dark blue background, and the candy stripes in a window on the right
inside = step(88, px) * step(px, 123) * step(4, py) * step(py, 27)
layer { #0d1433 }
layer { candy((px - 88)/35, (py - 4)/23, inside) }
```

### 26. A name in lights

Text: which letter from `px` (`pick` of character codes), its column and
row from the offsets, `glyph` for the pixel, here at twice the size. The
pick is one step a pixel however long the word (as a chain of `?:` each
letter cost a comparison and a select).

```psi example=name-sign
loop 4
-- "OpenDMD" in the panel's font at twice the size, centred: 7 letters of 10 px
u = px - 30; v = py - 9               -- the pixel from the text's top left
ch = pick(floor(u/10), 'O', 'p', 'e', 'n', 'D', 'M', 'D')   -- which letter
lit = glyph(ch, floor(u/2) % 5, floor(v/2))   -- each font pixel 2 x 2
hsv(x - t/4, 0.8, lit)                -- a rainbow sliding through, once a loop
```

### 27. Big clock

The real time in four digits that fill the panel, with a seconds bar that
crosses the top row once a minute. The digits are named once a frame (`h1 h2 m1 m2`);
per pixel, which digit comes from `px` and its value from `pick`, the
font's column and row from the pixel's offset in the digit (each font
pixel 8 × 6 px: the bold font's 3 × 5 digits make 24 × 30), and `digit`
is the pixel. In row 0 the seconds bar replaces the digits.

```psi example=big-clock
loop 60
-- Big clock: the time in four big digits, and a seconds bar along the bottom
h1 = floor(hour/10); h2 = hour % 10       -- the hours' two digits
m1 = floor(minute/10); m2 = minute % 10   -- the minutes' two digits
end = (second + 1)*128/60                 -- where the seconds bar ends
-- a digit: the bold font's 3 x 5 pixels, each 8 px wide, 6 tall (24 x 30)
q = px >= 64 ? px - 8 : px     -- the minutes sit 8 px further right
k = floor(q/32)                -- which digit: one every 32 px (0 1, then 2 3)
n = pick(k, h1, h2, m1, m2)    -- and its value
col = floor(q % 32 / 8)        -- the font's column, 0 to 2 (then the gap)
row = floor(py/6)              -- its row from the top, 0 to 4 (5: below)
bar = py < 1                   -- the top row is the seconds bar
lit = bar ? px < end : digit(n, col, row, bold)
-- a rainbow drifting through the digits, tilted by row; the bar is white
hue = py/64 + hour/24 + t/10
hsv(x + hue, bar ? 0 : 1, lit)
```

### 28. Dusk (a gradient between two colours)

Two colours named by their bytes, mixed by a value: a colour expression.

```psi example=dusk
-- orange at the top to deep blue at the bottom, a little brighter in the middle
glow = 1 - r*0.3
mix(#ff8030, #101850, y) * glow
```

### 29. Radar (the angle about the middle)

`angle` sweeps round the middle once a turn. The disc is `cx*cx + cy*cy <
0.2` (r² < 0.2): `r` alone would cost a `len` on top of the `atan2`.

```psi example=radar
loop 4
-- a beam sweeping round once a loop, fading behind it, in a disc
behind = frac(t/4 - angle)             -- 0 at the beam, growing behind it
glow = max(0, 1 - behind*3) * (cx*cx + cy*cy < 0.2)
#33ff66 * glow
```

### 30. A word in colours (pick of colours)

`pick` chooses the letter and, in the colour line, its colour.

```psi example=rgb-word
-- "RGB" at twice the size, each letter its own colour
u = px - 49; v = py - 9
cell = floor(u/10)
lit = glyph(pick(cell, 'R', 'G', 'B'), floor(u/2) % 5, floor(v/2))
pick(cell, #ff3333, #33ff55, #3377ff) * lit
```

### 31. Starfield, drawn (particles)

192 stars from `hash(k, …)`, each a streak from where it was a moment ago
to where it is, flying at the viewer through a field 4,096 deep once a
loop, drawn every refresh; the ink fades from the dark tail to the head
and in from the distance (squared, so far stars stay dark); a star whose
head has left the panel is drawn far below it, where a line is skipped
without walking a step. Written for few steps a star (every step runs 192
times): the perspective is one division each end, the off-panel test picks
one row for both ends. `psi check` prints its cost; it is light enough to be
drawn every refresh. It reads `a` with no `control` line: a slider that starts
at 0 on the panel (the frames here are checked at 0.5); a `control` line
(`control length = 0.5 "Streak length"`) would give it a name, a label and a
default.

```psi example=starfield-drawn
loop 2.4
smooth
-- Starfield: 192 stars flying at you, a pass through the field a loop,
-- each a streak from where it was a moment ago
-- a: streak length (no control line: 0 unless set)
back = 1 + 1/64 + (144 + a*240)/4096
draw {
  for k < 192 {
    sx = hash(k, 7)*32 - 16; sy = hash(k, 3)*8 - 4  -- where it is from the middle, across and down
    near = frac(t/2.4 - hash(k, 11))          -- 0 far, 1 at you
    s = 1/(65/64 - near); st = 1/(back - near)  -- perspective, now and a moment ago
    hx = sx*s; hy = sy*s                      -- the head, from the middle
    -- a head off the panel: the line moved far below it, where it is skipped
    row = abs(hx) > 64 or abs(hy) > 16 ? -999 : 16
    lit = near*near                           -- squared: far stars stay dark longer
    line(64 + sx*st, row + sy*st, 64 + hx, row + hy, lit*0.2, lit)
  }
}
pal(ice, ink)
```

### 32. Wireframe cube (tables and a projection)

The corners in one table, the edges in another; each edge reads its two
corners, turns them about y then x by per-frame angles, projects them and
draws the line, its ink from the depth (near edges brighter, crossing
handled by the max rule), drawn every refresh (`psi check` prints its
cost). The colour is set once, on the last line. Its size is `a`, a slider
with no `control` line (0 unless set).

```psi example=wire-cube
loop 4.8
smooth
-- Wireframe cube: turning about two axes and swinging across; the near
-- edges brighter. The colour is the last line's #40c0ff
-- a: size (no control line: 0 unless set)
table V = -1,-1,-1, 1,-1,-1, 1,1,-1, -1,1,-1, -1,-1,1, 1,-1,1, 1,1,1, -1,1,1
table E = 0,1, 1,2, 2,3, 3,0, 4,5, 5,6, 6,7, 7,4, 0,4, 1,5, 2,6, 3,7
sa = sin(t/4.8); ca = cos(t/4.8); sb = sin(t/4.8 + 1/6); cb = cos(t/4.8 + 1/6)
size = 34 + a*28; mid = 64 + sa*40
draw {
  for e < 12 {
    m = E[e*2]*3; n = E[e*2 + 1]*3            -- the edge's two corners
    x0 = V[m]*size; y0 = V[m + 1]*size; z0 = V[m + 2]*size
    x1 = V[n]*size; y1 = V[n + 1]*size; z1 = V[n + 2]*size
    xa = x0*ca + z0*sa; za = z0*ca - x0*sa; ya = y0*cb - za*sb; zb = y0*sb + za*cb  -- turned
    xc = x1*ca + z1*sa; zc = z1*ca - x1*sa; yc = y1*cb - zc*sb; zd = y1*sb + zc*cb
    line(mid + xa*36/(zb + 128), 16 + ya*36/(zb + 128), mid + xc*36/(zd + 128), 16 + yc*36/(zd + 128),
         clamp(0.594 - zb/148, 0.156, 1), clamp(0.594 - zd/148, 0.156, 1))
  }
}
#40c0ff * ink
```

### 33. Tunnel (the still cache)

The built-in tunnel's look: per pixel a depth (`128/len`, the tunnel twice
as tall as wide) and a place round the walls (`atan2`), a checker turning
and travelling, the palette cycling, lit by depth in eight steps with a
light going round. `near` and `round` depend on the pixel alone, so they
are the still cache's. `psi check` prints the cost with and without the
still cache; without it (as a look, or with the panel short of memory) it
is several times heavier and the panel draws it less often. The twist is a number in the source, not a slider, so
that `round` stays still; `near` (16 − depth, 0 in the black middle) makes
the fade one `min` and the black middle a comparison.

```psi example=tunnel
loop 4.8
smooth
-- Tunnel. Each loop the walls turn once, travel two
-- checker lengths, and the palette goes round once.
-- From the vanishing point, the tunnel twice as tall as wide:
dx = px - 63.5; dy = (15.5 - py)*2
-- how far each pixel is from the black middle: 0 there (where the
-- tunnel is deeper than 16), ~15 at the edges
-- (this and `round` depend on the pixel alone: worked out once, kept)
near = 16 - min(128/len(dx, dy), 16)
-- round the walls: 16 checker cells a turn, twisting with depth
twist = 1                              -- try 0 to 3
round = atan2(dy, dx)*16 + (16 - near)*twist/8
-- the checker, turning and travelling
u = round + t/0.3; v = 16 + t/0.6 - near
cell = (floor(u) + floor(v)) % 2
-- lit by depth (full near, fading as a square, black in the middle) and
-- by a light going round with the walls, in eight steps
fade = min(near, 10)                    -- 10 near, to 0 where it turns black
side = 0.0635 + 0.0159*cos(u/16)
light = floor(fade*fade*side + (near > 0))/8
pal(chrono, cell ? frac(0.711 + t/4.8) : frac(0.336 + t/4.8)) * light
```

### 34. Rotozoom (the column run, a picker)

Mode 7: each pixel's place on a turning, breathing checker is a column's
part (`cs*sc*dx`, the column wobble) plus a row's (the row wobble, the
rest), so a pixel adds, floors and looks up; the noise under it is
`noise(u, v, 0)` (a whole z: the cheaper noise). The wobble is slider
`a` with no `control` line (0 unless set), read as three choices by
`pick(floor(a*2 + 0.5), …)`; written today it would be `control wobble =
gentle, strong, off "Wobble"` and `pick(wobble, …)`. `psi check` rates it
medium (drawn every 2nd refresh). The Mode 7 floor is a separate formula,
**Rotozoom floor**: each row's scale by its distance (a per-row value, so
the column parts are gone), one layer, `pal(fire, …) * fog`, light enough
for `smooth`.

```psi example=rotozoom
loop 9.6
-- Rotozoom: Mode 7. A checker turning once a loop, its zoom breathing
-- twice, gliding two checkers across and one down; under it a noise
-- texture turning the other way twice as fast; rows and columns wobble.
-- a: wobble, 0 gentle, 0.5 strong, 1 off (no control line: 0 unless set)
sn = sin(t/9.6); cs = cos(t/9.6)                 -- the turn
s2 = -sin(t/4.8); c2 = cos(t/4.8)                -- the noise's, back twice
zoom = 2                                         -- try 1 to 4
sc = 1/((1 + sin(t/4.8)/2)*zoom*8)               -- checker cells a pixel
sc2 = sc*0.75
cu = t/0.6; cv = t/1.2                           -- the glide, in cells
amp = pick(floor(a*2 + 0.5), 3, 4.5, 0)/8        -- the wobble, in texels
dx = px - 64; dy = 15 - py
-- the wobble: rows slide sideways, columns up and down, on travelling waves
wob = sin((31 - py)/32 + t/3.2)*amp
col = sin(px*0.0234375 - t/4.8)*amp
-- where each pixel is on the checker: its column's part plus its row's
u = (cu + cs*sc*dx) + (wob - sn*sc*dy)
v = (cv + sn*sc*dx + col) + cs*sc*dy
cell = (floor(u) + floor(v)) % 2
u2 = (cv + c2*sc2*dx) + (wob - s2*sc2*dy)
v2 = (cu + s2*sc2*dx + col) + c2*sc2*dy
pal(fire, (cell ? 0.44 : 0.19) + noise(u2, v2, 0)*0.6)
```

### 35. Clouds without end (`loop forever`)

A sky that drifts for ever and is a different sky each time it plays:
two noises of a distance that grows without end, one per pixel (the clouds)
and one per row (a haze band), and `seed` to start somewhere else. It
rates heavy (`psi check`: about 8.5 ms), drawn every 4th refresh.

```psi example=clouds-forever
loop forever
-- clouds drifting for ever, a new sky each time it plays
u = t*0.05 + seed*1000        -- grows without end
puff = noise(x*6 + u, y*3, u*0.3)        -- per pixel: the clouds
haze = noise(u*2 + y, 9, 0)*0.3          -- per row: a band of haze
k = smoothstep(0.45, 0.75, puff + haze*0.5)
mix(#204080, #f0f0ff, k)
```

### 36. Invaders (a sprite with frames)

Two frames of an invader in one sprite (`inv[2]`: its 16 rows are two
frames of 8), a row of nine across the panel marching side to side, the
frame switching twice a second; the key's numbers are brightness. Frames,
not an `if` for each picture: the frame is one value, `inv[f]`, and it
wraps round, so `inv[t*2]` would switch them with no `% 2`.

```psi example=invaders
loop 4
sprite inv[2] {
  key . 0, X 1, o 0.6
  ..X.....X..
  ...X...X...
  ..XXXXXXX..
  .XXoXXXoXX.
  XXXXXXXXXXX
  X.XXXXXXX.X
  X.X.....X.X
  ...XX.XX...

  ..X.....X..
  X..X...X..X
  X.XXXXXXX.X
  XXXoXXXoXXX
  XXXXXXXXXXX
  .XXXXXXXXX.
  ..X.....X..
  .X.......X.
}
sway = floor(tri(t/4)*6)               -- side to side, a pixel at a time
f = t*2                                -- which frame (it wraps: 0, 1, 0, …)
u = px - 2 - sway
k = inv[f][u % 14, py - 10] * (u >= 0) * (u < 123)   -- nine, 14 px apart
hsv(0.33 - py/100, 0.7, k)
```

### 37. Night city (a palette of its own, a sprite for its index)

Windows lit at random in a skyline: the colours are a palette of the
formula's own, and each pixel picks its place in it (from a sprite of a
building's pattern and a hash per window) with one `pal` step instead of
`pick`s. As written it shows three of the palette's five colours: the sky
(entry 1), the walls (2) and lit windows (3). Entry 4 is never chosen, and
entry 0 (`py > 24` outside a building) never shows because every building
reaches row 22 or higher.

```psi example=night-city
loop 8
palette city = #050812, #141a2c, #2a2f44, #ffd070, #fff4c0
sprite block {
  key . 2, w 3
  .w.w.w.
  .......
}
blink = floor(t*2)
col = floor(px/7); top = 10 + hash(col, 3)*16      -- each building's height
on = hash(col*31 + floor(py/2), blink) > 0.6       -- this window lit just now
inside = py > 31 - top
k = inside ? block[px % 7, py % 2]*on + (1 - on)*2 : (py > 24 ? 0 : 1)
pal(city, k/4)
```

## 17. In the product (not built)

This reference and `psi check` are tooling only: nothing in OpenDMD calls a
model. If it is wanted later, the natural place is the Formulas
editor: a "Describe a Formula…" box whose text, with this document as the
system prompt, asks a model for a formula; the editor compiles the answer
locally (errors and cost come from the same compiler), shows it in the
preview, and could loop a few times on compile errors before showing
anything. The decision (provider, keys, cost, privacy) is still open.
