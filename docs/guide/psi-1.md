# Make a Formula, 1: colour

A Formula is a short program that draws an animation on the panel. Over these three pages you'll write one from nothing: a dusk sky on this page, which starts to move on the second and gets a sun on the third.

Here is a whole Formula.

```psi
name "First light"
hsv(0.6, 1, 1)
```

It paints every pixel the same blue. Press **Open in editor** under it and drag the 0.6 down towards 0. The blue turns cyan, then green, yellow and red as you go. The picture is drawn in your browser, by the same rules the display uses.

## One colour

The first line gives the Formula its name and the second says what colour to paint. `hsv` takes three numbers, each from 0 to 1. The first is the hue, the colour's place round the colour wheel. The second is the saturation, from grey to full colour, and the third is the value, from black to full brightness.

Try 0.4 for the second number and the blue pales. Try 0.3 for the third and it goes dark. A hue of 0 and a hue of 1 are the same red, because the wheel comes round to where it started.

## Across the panel

```psi
name "Rainbow"
hsv(x, 1, 1)
```

Now the hue is `x`, which is where the pixel is across the panel: 0 at the left edge, 1 at the right. Each column gets its own hue, and the whole wheel is spread out once.

Every Formula works this way. The panel has 4,096 pixels, 128 across and 32 down, and the colour is worked out for each of them separately.

Try `x*2` for two rainbows, or `x/4` for a quarter of one.

## Down the panel

```psi
name "Corners"
rgb(x, y, 0.5)
```

`y` is the same thing from top to bottom: 0 on the top row, 1 on the bottom. `rgb` is another way to write a colour, as red, green and blue from 0 to 1. Here red grows to the right, green grows downwards and blue stays at half.

Try swapping `x` and `y`. Then try `gray(x)` as the whole line: `gray` takes one number, 0 for black and 1 for white.

## A sky

```psi
name "Dusk"
hsv(0.7 + y*0.4, 1, 0.3 + 0.7*y)
```

You can do sums with `x` and `y`. This hue runs from 0.7 on the top row, a deep blue, to 1.1 on the bottom, and since the wheel comes round, 1.1 is the same orange as 0.1. The brightness climbs from 0.3 to 1 on the way down.

Try 0.2 in place of 0.4, and the sky stops at pink. Try 0.9 in place of 0.3 for a much brighter top. Brightness doesn't go round the way hue does: anything past 1 stays at full, and anything under 0 at black.

This is the sky the next two pages build on.

## Palettes

```psi
name "Embers"
pal(fire, 1 - y)
```

A palette is a ready-made run of colours, and `pal` picks from one with a number from 0 to 1. `fire` runs from black through red, orange and yellow to white. `1 - y` is 1 at the top and 0 at the bottom, so the white is on the top row.

Try `y` on its own to turn it over. Try the other palettes: `ice` (also called `ocean`), `chrono`, `amber`, `rainbow` and `gray`.

## Whole pixels

```psi
name "Grid"
hsv(0.85, 1, px % 8 == 0 or py % 8 == 0)
```

`px` and `py` count whole pixels, which suits sharp patterns: `px` is the column, from 0 to 127, and `py` the row, from 0 to 31.

`%` gives the remainder, so `px % 8` counts 0 to 7 over and over. A comparison such as `==` or `<` gives 1 when it is true and 0 when it is false, and `or` joins two of them. The brightness here is 1 on every eighth column and every eighth row, and 0 between.

Try 16 in place of both 8s for a wider grid. Try `and` in place of `or`, which leaves only the dots where the lines crossed.

## When it goes wrong

```psi-bad
name "Oops"
gray(2x)
```

Multiplying needs a `*`, and the editor's message for this one is "`2x` is not a number or a name (to multiply, write `2 * x`)".

An error shows above the code as **Line N:** and a message, and the picture carries on showing the last version that worked. Some errors come with a **Fix it** button that makes the change for you.

## Keeping it

Change the `name "…"` line to call the Formula what you like, in up to 60 characters, then press **Open on my panel**. The first time, it asks for your display's address. It saves the Formula on your display, under **Your formulas**, and opens it in the web app there.

The web app on your display has the same editor, under **Formulas**, then **+ New formula**. There **Save** keeps the Formula on the display (in the browser, on a display with no card) and **Show on panel** plays it. [The editor](editor.md) covers the rest.

Two more lines turn up in other people's Formulas. `about "…"`, under the name, is one line of description. A line that starts with `--` is a comment, a note for people that the display ignores.

Next: [Make a Formula, 2: motion](psi-2.md).
