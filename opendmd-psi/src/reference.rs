//! The language reference's own material (docs/psi-spec.md, the site's
//! /dev/psi/): a tiny live example for every row of the editor's cheat
//! sheet ([`crate::builtins::cheat`]), and a longer word with a before and
//! after for the common error codes ([`crate::errors`]). The tests
//! (`tests/reference.rs`) compile every example and check it lights the
//! panel, check that every cheat-sheet row has one, that every `before`
//! fails with its code and every `after` compiles; `tests/builtins.rs` and
//! `tests/diagnostics.rs` write them into the reference's generated blocks.
//! The compiler never reads any of this (feature `docs`).
//!
//! Not part of the crate's API (`#[doc(hidden)]`).

/// A cheat-sheet row's example: (the row's first column, as in
/// [`crate::builtins::cheat`], a formula). One line where it can be (`;`
/// between statements); a sprite's rows need lines of their own. Drawn on
/// the reference page at their controls' defaults, over the sample picture
/// when they read it.
pub const EXAMPLES: &[(&str, &str)] = &[
    // Values
    ("x, y", "rgb(x, y, 0.5)"),
    ("px, py", "gray(px % 8 == 0 or py % 8 == 0)"),
    ("t", "loop 4; hsv(x + t/4, 1, 1)"),
    ("phase", "loop 4; hsv(x + phase, 1, 1)"),
    ("hour, minute, second", "band = floor(y*3); hsv(band/3, 0.8, x < pick(band, second/60, minute/60, hour/24))"),
    ("a, b, c", "control size 0..1 = 0.5 \"Size\"; gray(r < size*2)"),
    ("w, h", "gray(px == 0 or py == 0 or px == w - 1 or py == h - 1)"),
    ("i", "hsv(i/4096, 1, 1)"),
    ("cx, cy", "rgb(abs(cx)/2, abs(cy)*2, 0.3)"),
    ("r, angle", "loop 4; hsv(angle + t/4, 1, 1 - r/2)"),
    ("ur, ug, ub", "rgb(ub, ug, ur)"),
    ("ul", "pal(fire, ul)"),
    ("under(x, y)", "loop 2; under(floor(px/4)*4 + 2 + floor(sin(t/2)*2), floor(py/4)*4 + 2)"),
    ("daylight", "mix(#081030, #70b0ff, daylight) * (1 - y*0.5)"),
    ("sun.alt", "s = 16 - sun.alt*120; mix(#102040, #ffd060, len(px - 64, py - s) < 4)"),
    ("moon.phase, season, yearday", "hsv(season + 0.3, 0.6, (abs(px - 64) < 6) * (abs(py - 16) < 6) * step(x, moon.phase + 0.4))"),
    ("night, bright", "gray(mix(1, 0.3, night) * y)"),
    ("replay.playing, replay.platform, replay.game", "hsv(replay.game + x*0.2, replay.playing, 0.3 + 0.7*y)"),
    ("gif.frame, gif.t, gif.loop", "loop 1.28; k = max(0, 1 - since(gif.frame)*4); rgb(ur + k*(gif.frame == 4), ug, ub)"),
    // Functions and statements
    ("sin(v) cos(v)", "loop 4; gray(abs(y - 0.5 - 0.4*sin(x*2 + t/4)) < 0.06)"),
    ("tri(v) saw(v) sqr(v)", "loop 4; k = floor(y*3); v = pick(k, tri(x*2 - t/4), saw(x*2 - t/4), sqr(x*2 - t/4)); hsv(k/3, 1, 0.5 + v/2)"),
    ("abs floor frac sqrt", "loop 4; gray(frac(x*4 - t/4) * sqrt(abs(cy)*2))"),
    ("min max clamp(v, lo, hi)", "gray(clamp(sin(x*2)*2, 0, 1))"),
    ("mix(a, b, k)", "mix(#f40, #04f, x)"),
    ("step(edge, v)", "loop 4; gray(step(frac(t/4), x))"),
    ("smoothstep(e0, e1, v)", "gray(smoothstep(0.3, 0.7, x))"),
    ("len(dx, dy)", "gray(len(px - 63.5, py - 15.5) < 12)"),
    ("atan2(dy, dx)", "hsv(atan2(py - 15.5, px - 63.5), 1, 1)"),
    ("noise(x, y, z)", "loop 8; gray(noise(x*8, y*2, t/2))"),
    ("hash(a, b)", "gray(hash(px, py) > 0.9)"),
    ("select(c, a, b)", "gray(select(x < 0.5, y, 1 - y))"),
    ("pick(k, a, b, …)", "pal(rainbow, pick(floor(x*4), 0, 0.3, 0.6, 0.9))"),
    ("since(replay.game)", "k = max(0, 1 - since(replay.game)); hsv(replay.game, 1 - k, max(k, y))"),
    ("was(replay.game)", "hsv(mix(was(replay.game), replay.game, min(1, since(replay.game))), 1, y)"),
    ("digit(n, col, row)", "gray(digit(second % 10, floor(px/4) - 14, floor(py/4)))"),
    ("glyph('A', col, row)", "gray(glyph('A', floor(px/4) - 14, floor(py/4)))"),
    ("bit(n, i)", "gray(bit(px, floor(py/4)))"),
    ("< <= > >= == !=", "rgb(x < 0.5, y >= 0.5, 0.2)"),
    ("%", "gray((px % 16 < 8) != (py % 16 < 8))"),
    (";", "u = x; v = y; rgb(u, v, 0.5)"),
    ("loop 8", "loop 2; gray(frac(x - t/2))"),
    ("loop forever", "loop forever; hsv(frac(x + t/10), 1, 1)"),
    ("smooth", "smooth; loop 1; gray(abs(x - phase) < 0.02)"),
    ("layer add { … }", "layer { gray(y*0.5) }; layer add { rgb(x, 0, 0) }"),
    ("layer rate 4 { … }", "loop 4; layer rate 4 { gray(noise(x*6, y*2, t)) }; layer { rgb(1, 0.5, 0, abs(x - frac(t/4)) < 0.01) }"),
    // (`use` is the editor's: it puts the formula in as a function, as here.)
    ("fn ring(cx, r) = abs(len(px - cx, py - 16) - r) < 1", "loop 4\nfn ring(cx, r) = abs(len(px - cx, py - 15.5) - r) < 1\nfn tree(x0, s) {\n  line(x0, 31, x0, 31 - 10*s, #a62)\n  circfill(x0, 31 - 10*s, 3*s, #2a4)\n}\ndraw { for k < 4 { tree(10 + k*30, 1 + k/4) } }\npal(ice, (ring(64 + sin(t/4)*30, 8) + ring(64, 12))*0.8)"),
    ("fn p(x, y) { … }", "loop 8\nfn p(x, y) {\n  wave = sin(x*2 + t/8) + sin(y*1.5 - t/4)\n  hsv(wave/4 + t/8, 0.9, r < 0.6)\n}\np(abs(x - 0.5)*2, y)"),
    ("use Plasma as p", "fn p(x, y) = hsv(x + t/8, 1, 1)\np(1 - x, y)"),
    // Drawing
    ("draw { … }", "draw { line(0, 0, 127, 31) }; pal(fire, ink)"),
    ("for k < 12 { … }", "draw { for k < 12 { line(k*10 + 8, 4, k*10 + 8, 27, 0.2, 1) } }; gray(ink)"),
    ("line(x0, y0, x1, y1, v0, v1)", "loop 4; draw { line(64, 16, 64 + 40*cos(t/4), 16 + 15*sin(t/4), 0.2, 1) }; pal(ice, ink)"),
    ("dot(x, y, v)", "draw { for k < 64 { dot(hash(k, 1)*128, hash(k, 2)*32, hash(k, 3)) } }; gray(ink)"),
    ("cls(#102)", "draw { cls(#102); circfill(64, 16, 10, #f80) }"),
    ("pset(x, y, #f80)", "loop 4; draw { for k < 64 { pset(hash(k, 1)*128, frac(hash(k, 2) + t/4)*32, #fff) } }"),
    ("rect(x0, y0, x1, y1, c) rectfill(…)", "draw { rectfill(10, 6, 50, 25, #048); rect(10, 6, 50, 25, #fff) }"),
    ("circ(x, y, r, c) circfill(…)", "loop 4; draw { circfill(64 + 40*sin(t/4), 16, 9, #f80); circ(64, 16, 14, #0ff) }"),
    ("trifill(x0, y0, x1, y1, x2, y2, c)", "draw { trifill(40, 28, 64, 4, 88, 28, #0c4) }"),
    ("print(\"TEXT\", x, y, c)", "draw { print(\"HELLO\", 4, 4, #ff0); print(minute, 90, 20, #0ff, small, 2) }"),
    ("spr(s, x, y, flip)", "sprite heart {\n  key . 0, R #e24\n  .R.R.\n  RRRRR\n  .RRR.\n  ..R..\n}\ndraw { spr(heart, 60, 12); spr(heart, 70, 12, 2) }"),
    ("pal(fire, v), gray(v)", "draw { for k < 16 { rectfill(k*8, 0, k*8 + 7, 31, pal(fire, k/15)) } }"),
    ("if c { … } else { … }", "draw { for k < 16 { if k % 2 == 0 { rectfill(k*8, 4, k*8 + 6, 27, #f80) } else { circfill(k*8 + 3, 16, 3, #0ff) } } }"),
    ("ink", "draw { line(0, 16, 127, 16) }; #40c0ff * ink"),
    ("ink(16)", "draw { for k < 16 { line(k*8, 0, k*8 + 7, 31, k/16) } }; pal(rainbow, ink(16)/15)"),
    ("table T = 1, -2, 0.5", "table T = 0.2, 0.6, 1, 0.6; gray(T[floor(x*4)])"),
    ("T[k]", "table hue = 0, 0.1, 0.3, 0.6; hsv(hue[px % 4], 1, 1)"),
    ("sprite s { … }", "sprite s {\n  key . 0, X 1\n  .X.\n  XXX\n  .X.\n}\ngray(s[floor(px/4) - 14, floor(py/4) - 2])"),
    ("s[u, v]", "sprite heart {\n  key . 0, X 1\n  .X.X.\n  XXXXX\n  .XXX.\n  ..X..\n}\nrgb(1, 0.2, 0.3) * heart[px % 6, py % 5]"),
    ("sprite walk[3] { … }", "sprite blink[2] {\n  key . 0, X 1\n  XXX\n  X.X\n  XXX\n\n  ...\n  .X.\n  ...\n}\ngray(blink[t*2][px % 4, py % 4])"),
    ("walk[f][u, v]", "sprite ring[3] {\n  key . 0, X 1\n  .X.\n  X.X\n  .X.\n\n  X.X\n  ...\n  X.X\n\n  XXX\n  X.X\n  XXX\n}\nrgb(0.3, 1, 0.6) * ring[t*3 + px/4][px % 4, py % 4]"),
    // Colours
    ("hsv(hue, sat, val)", "hsv(x, 1, y)"),
    ("rgb(r, g, b)", "rgb(x, y, 1 - x)"),
    ("pal(fire, v)", "pal(fire, y)"),
    ("palette sea = #024, #08c, #fff", "palette sea = #024, #08c, #fff; pal(sea, y)"),
    ("palette sea = deep #024, foam #fff", "palette sea = deep #024, mid #08c, foam #fff; pal(sea, sea.mid + sea.step*(y > 0.5))"),
    ("scene s when c { v = … }", "loop 4; on = frac(t/4) > 0.5; scene s when on { w = sin(x*9 + t*3)*0.5 + 0.5 }; gray(w)"),
    ("palette sky = tween(day, night, w)", "loop 8; palette day = #48c, #adf, #ffc; palette night = #002, #124, #346; palette sky = tween(day, night, 0.5 + 0.5*sin(t*0.785)); pal(sky, y)"),
    ("pal(fire, v) * k", "pal(fire, y) * x"),
    ("cycle(fire, v, s)", "loop 4; cycle(fire, x, t/4)"),
    ("gray(v)", "gray(x)"),
    ("#ff8800", "#f80 * y"),
    ("rgb(r, g, b, k)", "layer { pal(ice, x) }; layer { rgb(1, 0.5, 0, r < 0.6) }"),
    // Declarations
    ("name \"Sunrise\"", "name \"Sunrise\"; hsv(0.08, 1, y)"),
    ("about \"…\"", "about \"A warm glow\"; pal(fire, y)"),
    ("control speed 0..1 = 0.5 \"Speed\"", "control speed 0..2 = 1 \"Speed\"; loop 4; gray(frac(x - t*speed/4))"),
    ("control mode = calm, wild", "control mode = calm, wild; hsv(x, 1, pick(mode, 0.5, 1))"),
    ("cue strike = 4, 12", "cue strike = 4, 12; k = max(0, 1 - since(strike)*3); hsv(x + strike/2, 1 - k, max(k, y))"),
    ("look screen 40", "look screen 40; pal(fire, y)"),
];

/// The example for a cheat-sheet row.
pub fn example(row: &str) -> Option<&'static str> {
    EXAMPLES.iter().find(|e| e.0 == row).map(|e| e.1)
}

/// More about a common error: why it happens, and a formula that gives it
/// (`before`) beside the same formula put right (`after`); both empty where
/// a snippet would be too long to help (E402).
pub struct Help {
    pub code: u16,
    pub why: &'static str,
    pub before: &'static str,
    pub after: &'static str,
}

/// The common errors' help, ascending.
pub const HELP: &[Help] = &[
    Help {
        code: 1,
        why: "Psi has numbers, names, a few operators and brackets; anything else, such as `^`, `$` or a double quote outside a declaration or `print(…)`, is not part of it.",
        before: "gray(x ^ 2)",
        after: "gray(x * x)",
    },
    Help {
        code: 5,
        why: "`2x` is read as one word, and it is not a number or a name. Psi has no implied multiplication, so write `*` between the number and the name.",
        before: "gray(2x)",
        after: "gray(2 * x)",
    },
    Help {
        code: 101,
        why: "Two values side by side with nothing between them: usually an operator or a comma is missing.",
        before: "v = x y\ngray(v)",
        after: "v = x * y\ngray(v)",
    },
    Help {
        code: 102,
        why: "Every `(` needs its `)`: the message points at the one left open.",
        before: "v = (x + 1\ngray(v / 2)",
        after: "v = (x + 1)\ngray(v / 2)",
    },
    Help {
        code: 103,
        why: "A block (`layer`, `draw`, `fn`, `for`, `if`, `sprite`) runs to its `}`; the formula ended first.",
        before: "layer {\n  gray(x)",
        after: "layer {\n  gray(x)\n}",
    },
    Help {
        code: 104,
        why: "The colour must be the last line of the Formula, the layer or the function. A line after it would have no effect, so it is refused. (A comment after it is fine.)",
        before: "gray(x)\nv = 1",
        after: "v = 1\ngray(x * v)",
    },
    Help {
        code: 106,
        why: "An operator, a `=` or a `,` with nothing after it.",
        before: "v =\ngray(v)",
        after: "v = x\ngray(v)",
    },
    Help {
        code: 108,
        why: "A line that is only a value, not the last line: it would be worked out and thrown away, so it is most likely a name left out.",
        before: "x + 1\ngray(x)",
        after: "v = x + 1\ngray(v / 2)",
    },
    Help {
        code: 114,
        why: "Each function takes a fixed number of values (the reference's tables say how many); colours may take one more, how much of the pixel they cover.",
        before: "gray(x, 2, 3)",
        after: "gray(x, 0.5)",
    },
    Help {
        code: 201,
        why: "A name is used before it is set, or is spelled differently where it is set.",
        before: "gray(level)",
        after: "level = x\ngray(level)",
    },
    Help {
        code: 202,
        why: "The name is not a built-in function and not a `fn` of this Formula. When a built-in function's name is close, the message suggests it.",
        before: "gray(sine(x))",
        after: "gray(sin(x))",
    },
    Help {
        code: 203,
        why: "A value may be set again (`v = v * 2` reads the `v` before it). A function, table, sprite, palette or control keeps its name for the whole Formula, so no value and no other function, table, sprite, palette or control can take it.",
        before: "table T = 0.5, 1\nT = 2\ngray(T[0])",
        after: "table T = 0.5, 1\nk = 2\ngray(T[0] * k)",
    },
    Help {
        code: 204,
        why: "`loop`, `layer`, `use`, `draw`, `for`, `table` and `fn` start lines of their own, so they can't be names. `part` is reserved as well, although Psi has no parts (E750). The name of a built-in value or function can be used for a value of your own.",
        before: "layer = 1\ngray(x * layer)",
        after: "level = 1\ngray(x * level)",
    },
    Help {
        code: 205,
        why: "A function's name alone is not a value: it needs its brackets and values.",
        before: "gray(sin)",
        after: "gray(sin(x))",
    },
    Help {
        code: 211,
        why: "The palettes are fire, ocean, ice, chrono, amber, rainbow and gray, and the ones the Formula makes with `palette`.",
        before: "pal(lava, x)",
        after: "pal(fire, x)",
    },
    Help {
        code: 301,
        why: "Psi has no `frame { }` blocks. A value that reads only `t`, the clock and the controls is already worked out once a frame, so its lines need no block around them.",
        before: "frame {\n  k = t / 8\n}\ngray(x * k)",
        after: "k = t / 8\ngray(x * k)",
    },
    Help {
        code: 302,
        why: "A colour such as `#f80` is not a number, so it can't be set as a value. Use it in the colour line, where `#f80 * k` dims it and `mix(#000, #f80, k)` mixes it with another colour.",
        before: "v = #f80\ngray(v)",
        after: "v = x\n#f80 * v",
    },
    Help {
        code: 303,
        why: "Once a Formula has a layer, every colour line has to be inside a layer.",
        before: "layer { gray(x) }\ngray(y)",
        after: "layer { gray(x) }\nlayer add { gray(y) }",
    },
    Help {
        code: 402,
        why: "The panel works out the per-pixel steps for each of the 4,096 pixels every frame, so a Formula can have 768 steps at most. A value that changes only once a row is worked out 32 times a frame, and one that changes only once a frame is worked out once, so moving what you can out of the per-pixel part costs far less.",
        before: "",
        after: "",
    },
    Help {
        code: 408,
        why: "The panel didn't have the memory to compile this Formula at that moment, because a GIF, a look or a transition was using it. Nothing is wrong with the Formula. It plays the next time it is due, and a shorter Formula needs less memory.",
        before: "",
        after: "",
    },
    Help {
        code: 704,
        why: "Every turn of every `for` loop counts, the outer loop's too. `for k < 64 { for j < 32 { … } }` is 64 + 64 × 32 = 2,112 turns, over the 2,048 allowed a frame; with `j < 31` it is 2,048 and fits.",
        before: "draw { for k < 64 { for j < 32 { dot(k, j) } } }\ngray(ink)",
        after: "draw { for k < 64 { for j < 31 { dot(k, j) } } }\ngray(ink)",
    },
    Help {
        code: 706,
        why: "`line`, `dot` and the paint calls (`pset`, `rect`, `circfill` and the rest) draw once a frame, so they go inside `draw { }`. The pixels then read what `line` and `dot` drew as `ink`.",
        before: "line(0, 0, 127, 31)\ngray(1)",
        after: "draw {\n  line(0, 0, 127, 31)\n}\ngray(ink)",
    },
    Help {
        code: 708,
        why: "`draw { }` runs once a frame, before any pixel is worked out, so `x`, `y`, `px`, `py` and the other per-pixel values can't be used there. Give places in pixels, worked out from numbers, `t`, the clock and the controls.",
        before: "draw { dot(x, 1) }\ngray(ink)",
        after: "draw { dot(t * 16, 1) }\ngray(ink)",
    },
    Help {
        code: 801,
        why: "`fps 100`, `fps 50` and `fps 25` mean every refresh of the panel, every 2nd refresh (the default) and every 4th. The panel refreshes 100 to 125 times a second, so `fps 50` is 50 to 62 frames a second. No other rate is possible. `smooth` is new in OpenDMD 1.1 and means the same as `fps 100`; on OpenDMD 1.0.1 write `fps 100`.",
        before: "fps 60\ngray(x)",
        after: "fps 50\ngray(x)",
    },
    Help {
        code: 901,
        why: "In a `loop forever` Formula `t` grows without end, and most arithmetic on it would lose precision or overflow. Keep it in range first with `frac`, `%`, `sin` or `noise`.",
        before: "loop forever\ngray(t*x)",
        after: "loop forever\ngray(frac(t/4 + x))",
    },
    Help {
        code: 905,
        why: "A colour has to be worked out from values that stay in range, and `t` in a `loop forever` Formula does not.",
        before: "loop forever\nv = t + x\ngray(v)",
        after: "loop forever\nv = frac(t/8 + x)\ngray(v)",
    },
    Help {
        code: 908,
        why: "`phase` is `t` divided by the loop's length, and a `loop forever` Formula has no length to divide by. (`phase` is new in OpenDMD 1.1.)",
        before: "loop forever\ngray(frac(x + phase))",
        after: "loop forever\ngray(frac(x + t/8))",
    },
    Help {
        code: 931,
        why: "`cycle` turns the palette by the same amount along a whole row. The amount can change with the time and from one row to the next, but not from pixel to pixel along a row.",
        before: "cycle(fire, x, x)",
        after: "loop 4\ncycle(fire, x, t/4 + y)",
    },
    Help {
        code: 944,
        why: "A `rate` layer keeps the picture it drew between frames and redraws it a band of rows at a time. So in a Formula with a `rate` layer, no layer can read the picture under the Formula (`ur`, `ug`, `ub`, `ul`), and the `rate` layer itself can't read `ink`. The layers above it may read `ink`.",
        before: "layer rate 4 { gray(x) }\nlayer { gray(ul, 0.5) }",
        after: "layer rate 4 { gray(x) }\nlayer { gray(y, 0.5) }",
    },
    Help {
        code: 951,
        why: "The `name`, `about`, `control` and `look` lines go at the top of the Formula, in any order, before any other line. `loop`, `smooth` and `fps` may go there too, but they are also accepted further down.",
        before: "loop 4\nv = x\nname \"Late\"\ngray(v)",
        after: "loop 4\nname \"Late\"\nv = x\ngray(v)",
    },
    Help {
        code: 957,
        why: "A control is a slider (`control NAME lo..hi = default \"Label\"`) or a row of buttons (`control NAME = word, word`).",
        before: "control k 1 = 2\ngray(k)",
        after: "control k 0..2 = 1 \"Level\"\ngray(k / 2)",
    },
];

/// The codes that are a bug in Psi, never a formula's fault. The reference
/// marks them as internal. (E408, the panel short of memory for a moment,
/// is not a bug: it has its own help.)
pub const INTERNAL: &[u16] = &[407];

/// The help for `code`.
pub fn help(code: u16) -> Option<&'static Help> {
    HELP.iter().find(|h| h.code == code)
}
