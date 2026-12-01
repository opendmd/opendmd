# Make a Formula, 3: shapes

There are two ways to put a shape on the panel. You can light the pixels that are near a point, or you can draw with lines and circles. This page does both, and ends with a sun in the sky from page 2.

```psi
name "Disc"
hsv(0.12, 1, len(px - 64, py - 16) < 10)
```

## A shape by distance

`len(dx, dy)` is the distance across `dx` and down `dy`. Every pixel works out how far it is from column 64, row 16, and the ones closer than 10 pixels are lit.

Try 4 in place of 10 for a small disc, and 20 in place of 64 to move it left.

## A soft edge

```psi
name "Soft disc"
d = len(px - 64, py - 16)
#ffa040 * smoothstep(12, 8, d)
```

`smoothstep(12, 8, d)` is 0 when `d` is 12 or more, 1 when it is 8 or less, and eases between the two, so the disc fades out over its last 4 pixels.

`#ffa040` is a colour in hex, as in web pages, and `#f80` is short for `#ff8800`. A colour times a number is that colour dimmed.

Try `smoothstep(30, 0, d)` for a glow with no edge at all.

## Moving it

```psi
name "Orbit"
loop 4
bx = 64 + 40*sin(t/4)
d = len(px - bx, py - 16)
pal(fire, 1 - d/12)
```

`bx` is where the ball is across the panel, and it swings between 24 and 104 and back once a loop. A Formula always says where a thing is at time `t`. It never says how far to move it each frame.

Try `py - 16 - 8*cos(t/4)` as the second value of `len`, and the ball goes round in an oval.

## The draw block

```psi
name "Ball"
loop 4
draw {
  circfill(64 + 40*sin(t/4), 16, 8, #f80)
}
```

A `draw { … }` block draws shapes directly. `circfill(x, y, r, colour)` paints a filled circle, with its position in pixels counted from the top left.

Paint goes on top of everything else, so this Formula has no colour line at all. Around the ball is whatever is under the Formula: black, or the GIF it is drawn over.

Try adding `cls(#102)` as the first line of the block, to fill the panel with dark purple before the ball goes on. There are also `circ` for a ring, `rect` and `rectfill` for boxes, `trifill` for triangles, `pset` for one pixel and `print` for text.

The block runs once a frame, before any pixel is worked out, so it can't use `x`, which is different for every pixel.

```psi-bad
name "Oops"
draw {
  dot(x, 1)
}
gray(ink)
```

## Ink

```psi
name "Sweep"
loop 4
draw {
  line(64, 16, 64 + 40*cos(t/4), 16 + 15*sin(t/4), 0.3, 1)
}
pal(fire, ink)
```

`line` and `dot` can draw with a brightness instead of a colour. Their marks go into a picture called the ink, which the colour line reads as `ink`, from 0 to 1, and colours as it likes. This line runs from the middle of the panel to a point going round it, with ink of 0.3 at one end and 1 at the other, and `pal(fire, ink)` turns that into dull red at the middle and white at the tip. Where two marks cross, the brighter one wins.

Try `ice` in place of `fire`. Then take out the `, 0.3, 1`: with no ink given the whole line is at 1, the top of the palette.

## Repeating with `for`

```psi
name "Snow"
loop 4
draw {
  for k < 64 {
    dot(hash(k, 1)*128, frac(hash(k, 2) + t/4)*32)
  }
}
gray(ink)
```

`for k < 64 { … }` repeats its lines 64 times, with `k` counting from 0 up to 63. Each turn draws one flake.

`hash(a, b)` gives a number between 0 and 1 that looks random but is always the same for the same `a` and `b`. That gives each flake its own place across and its own start down, and `frac(… + t/4)` makes it fall the height of the panel once a loop.

Try 300 in place of 64 for a blizzard. A frame can run 2,048 turns of `for` loops in all.

## Sprites

```psi
name "Heart"
sprite heart {
  key . 0, R #e24
  .R.R.
  RRRRR
  .RRR.
  ..R..
}
draw {
  spr(heart, 61, 14)
}
```

A sprite is a little picture typed in characters. Its `key` line says what each character stands for: here `.` is nothing and `R` is a red. `spr(heart, 61, 14)` paints it with its top left corner at column 61, row 14.

Try `61 + 30*sin(t/8)` in place of 61 to send it from side to side. A fourth value flips the sprite: 1 left to right, 2 upside down, 3 both.

To start from a picture instead of typing one, press **Picture…** under the code. [A sprite from a picture](editor.md#a-sprite-from-a-picture) has the details.

A sprite can hold several pictures of one size, its frames, for something that moves:

```psi
name "Beating heart"
sprite heart[2] {
  key . 0, R #e24
  .R.R.
  RRRRR
  .RRR.
  ..R..

  .....
  .R.R.
  .RRR.
  ..R..
}
draw {
  spr(heart[t*2], 61, 14)
}
```

`sprite heart[2]` says it has 2 frames: one key, then each frame's rows in turn. `spr(heart[t*2], 61, 14)` paints frame `t*2` without its fraction. Past the last frame it goes round to the first again, so the heart beats twice a second for as long as it plays.

## Layers

```psi
name "Sunrise"
loop 8
layer {
  roll = 0.04*sin(x*2 + t/8)
  hsv(0.7 + y*0.4 + roll, 1, 0.3 + 0.7*y)
}
layer {
  d = len(px - 64, py - 20)
  rgb(1, 0.9, 0.6, smoothstep(9, 7, d))
}
```

Each `layer { … }` is a picture of its own, with its own colour line, and layers stack with the first at the bottom. Here the bottom one is the sky from page 2 and the top one is the soft disc from the start of this page.

The sun's colour has a fourth value, which is how much of the pixel it covers, from 0 to 1. Where it is 0, the sky shows through.

Try `layer add {` for the second layer. The sun's light is then added to the sky's, and it glows.

Then try `py - 20 + 6*sin(t/8)` as the second value of `len`, so the sun rises and sinks. The line under the picture in the editor now rates the Formula medium for the panel, where it was light: a sun that stays put is worked out once and kept, and one that moves is worked out again for every pixel of every frame. Medium is fine. [What makes a Formula heavy](psi.md#what-makes-a-formula-heavy) is for the day one of yours isn't.

That is a whole Formula, built from nothing. Change its name and press **Open on my panel** to keep it.

## Where next

The [gallery](/formulas/) has finished Formulas to open in the editor and take apart. [How Formulas work](psi.md) explains what the display does with one and what makes one slow, and [the language reference](../psi-spec.md) lists every name and function.
