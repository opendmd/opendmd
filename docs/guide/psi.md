# How Formulas work

A Formula is a short program that draws an animation on the panel. Plasma is eight lines of it. The drive down a neon road that comes with OpenDMD is about 170.

You never write a loop over the pixels, or a loop over time. You write how to colour one pixel, given where it is and what time it is, and the panel runs that for all 4,096 pixels, as often as 125 times a second.

```psi
name "Sunrise"
loop 8
hsv(0.7 + y*0.4 + 0.04*sin(x*2 + t/8), 1, 0.3 + 0.7*y)
```

`x` and `y` say where the pixel is, `t` is the time in seconds, and the last line is its colour. Everything else in the language is a way to make that line more interesting.

If you haven't written one yet, start with [Make a Formula](psi-1.md). [The language reference](../psi-spec.md) lists every name and function.

## The colour line

The last line of a Formula is its colour line: a colour, such as `hsv(x, 1, 1)` or `#f80 * y`, with no `name =` in front. The lines above it give names to values for it to use. A number works as a colour line too, and gives that shade of grey.

```psi-bad
name "Oops"
gray(x)
v = 1
```

For this one the editor says "the colour has to be the last line (move this to the end)".

## How often each line is worked out

```psi
name "Levels"
loop 4
-- once a frame: reads only t
glow = 0.5 + 0.5*sin(t/4)
-- once a row: reads y
band = floor(y*4)/4
-- every pixel: reads x
hsv(band + x/4, 1, glow)
```

The display doesn't run every line for every pixel. It looks at what each value reads and works it out only as often as that can change. Here that is once a frame for `glow`, 32 times for `band`, and 4,096 times for the last line alone.

A value made only of numbers is worked out once, when the Formula is compiled. One that reads the time, the clock or a control is worked out once a frame, one that reads `y`, `py` or `cy` once a row, and one that reads `x`, `px` or the picture under the Formula for every pixel. A value that uses another is worked out as often as that one.

A value that reads the pixel's position but nothing that changes with time, such as `sin(x*3) + sin(y*2)`, is worked out once for each pixel and kept for the frames that follow, as long as the display has the memory.

The picture is the same as if every line ran for every pixel. What changes is how long a frame takes, and [What makes a Formula heavy](#what-makes-a-formula-heavy) puts that to use.

## Angles are in turns

A full circle in Psi is 1, where other languages have 360 or 6.28. `sin`, `cos`, `tri`, `saw` and `sqr` repeat each time their value goes up by 1, the hue in `hsv` goes round the colour wheel the same way, and `atan2` and `angle` give directions in turns. So `sin(0.25)` is 1, and `sin(x)` is one wave across the panel. Write `sin(x*6.28)` out of habit and you get six waves and a bit.

```psi
name "Turns"
loop 4
pal(ice, sin(x + t/4)/2 + 0.5)
```

Turns make a loop easy to close. In a `loop 4` Formula, `t/4` goes from 0 to 1 over the loop, so a wave or a hue that reads it ends the loop where it began, and nothing jumps.

## Numbers

Psi has one kind of number, from −32,768 to 32,767.99998 in steps of 1/65,536. A result past either end is held there, and doesn't wrap round to the other.

Dividing by zero isn't an error. You get the largest number, or the most negative one if the number you divided was negative, and `0/0` is 0.

A comparison such as `x < 0.5` gives 1 when it is true and 0 when it is false. Any number but 0 counts as true.

## Colours and palettes

`rgb`, `hsv` and `gray` make a colour from values between 0 and 1. Anything below 0 counts as 0 and anything above 1 as 1, except a hue, which goes round.

A colour such as `#f80` isn't a number, and a name can't hold one.

```psi-bad
name "Oops"
v = #f80
gray(v)
```

Colours belong on the colour line. There you can dim one (`#f80 * k`) or mix two (`mix(#000, #f80, k)`).

A palette is a row of colours with a name, and `pal(P, v)` picks one of them. It doesn't blend between neighbours, so a palette of three colours gives three bands:

```psi
name "Three bands"
palette sea = #024, #08c, #fff
pal(sea, y)
```

For a fade from one colour to another, use `mix`:

```psi
name "Smooth"
mix(#024, #fff, y)
```

The built-in palettes `fire`, `ice`, `chrono`, `amber` and `rainbow` have 32 colours each, which passes for a fade on a panel 32 rows high. `pal(gray, v)` is the same as `gray(v)`, with no bands at all.

### Turning a palette

`cycle(P, v, s)` reads palette `P` at `v` moved on by `s`, going round from the last colour to the first. Change `s` over time and the colours travel through a picture that otherwise stays still.

```psi
name "Copper"
loop 6
palette sunset = #102, #315, #a24, #f62, #fb4, #fe8, #fb4, #f62, #a24, #315
cycle(sunset, 0, t/6 + py/40)
```

`s` can read the time or the row. It can't read `x`.

### Tables

A `table` is a list of numbers that you look up by position. `height[0]` is the first, and reading past the end gives 0.

```psi
name "Skyline"
table height = 0.3, 0.7, 0.5, 0.9, 0.4, 0.8, 0.6, 0.35
mix(#103, #fa3, y) * (1 - y > height[floor(x*8)])
```

## Time and loops

`t` is the time in seconds since the loop began, and when the loop ends it starts again from 0. The loop is 8 seconds long unless a `loop` line says otherwise: `loop 4`, or anything from 0.1 to 3,600.

`phase` is `t` divided by the loop's length, so `sin(phase)` goes round once a loop however long the loop is.

With `loop forever` there is no loop, no `phase`, and `t` keeps growing. The compiler refuses a Formula that puts a number growing without end straight into a colour. Put it through `frac`, `%`, `sin`, `noise`, `min`, `max`, `smoothstep` or a comparison first.

A Formula keeps nothing from one frame to the next and can't count frames. It has to be that way, because the display [draws more or fewer frames](#how-often-a-frame-is-drawn) as it has time to, and the picture at time `t` must come out the same either way. So write where a thing is at time `t`, such as `64 + 40*sin(t/4)`, and never how far it moves each frame.

`hour`, `minute` and `second` are the display's clock, as whole numbers. All three read 0 until the clock has been set.

In a playlist, a Formula plays whole loops, as a GIF does, and a `loop forever` one stays for the playlist's longest time. Anything you put on the panel yourself stays until you change it. [Settings › Playback](web-app.md#playback) has the rule, and [**Save as GIF…**](formulas.md#saving-as-a-gif) saves one loop.

## How often a frame is drawn

The display redraws the panel about 100 to 125 times a second, depending on the panel. Each of these is called a refresh, and a Formula is drawn on every 2nd one. With a `smooth` line at the top it is drawn on every refresh, as long as it is [light for the panel](#what-makes-a-formula-heavy) and **Phosphor glow** (Settings › Panel) is off.

The display times each frame. If frames take too long it drops to every 4th or every 8th refresh, and goes back when they get quicker. Things move at the same speed at any of these rates, in bigger steps at the lower ones, because `t` is the real time of each frame.

`smooth` and `phase` need OpenDMD 1.1 or later. Older Formulas ask for every refresh with the line `fps 100`, which still works.

## Layers

Layers let one Formula stack several pictures. Each is written as `layer { … }`, with its own names and its own colour line at the end, and the first in the text is at the bottom.

```psi
name "Searchlight"
loop 6
layer {
  hsv(0.6 + y/8, 0.8, 0.3 + 0.2*sin(x*3 + y))
}
layer add {
  #ffd * smoothstep(14, 4, abs(px - 64 - 50*sin(t/6)))
}
```

The word after `layer` says how it is combined with what is under it. Here `add` lightens the blue wherever the beam is. The others are `over` (which you get with no word), `multiply`, `screen`, `max` and `min`.

A colour can take one more value at the end, from 0 to 1, for how much of the pixel it covers. `rgb(1, 0.5, 0, 0.25)` is orange covering a quarter, so three quarters of what is under it shows. If an `over` layer covers every pixel completely, the compiler drops the layers below it, and they take no time.

Once a Formula has one layer, every colour line has to be inside a layer.

Under the bottom layer is the GIF the Formula is drawn over, or black when it plays alone. This Formula draws its own picture in the bottom layer, then darkens every other row of it with a `multiply` layer:

```psi
name "Rows"
layer {
  hsv(0.55 + y*0.3, 0.7, 1)
}
layer multiply {
  gray(py % 2 ? 0.4 : 1)
}
```

### A layer drawn less often

`layer rate N { … }` is for a bottom layer that is slow to work out. The display redraws a band of its rows each frame and gets through them all every N frames, while the layers above it are drawn in full every frame. Here the clouds are redrawn every 4th frame and the orange line every frame:

```psi
name "Slow clouds"
loop 4
layer rate 4 {
  mix(#013, #9cf, noise(x*6, y*2, t))
}
layer {
  rgb(1, 0.5, 0, abs(x - frac(t/4)) < 0.01)
}
```

## Drawing

A `draw { … }` block is for things that are easier to draw than to work out pixel by pixel: lines, circles, sprites, text.

```psi
name "Hello"
draw {
  cls(#102)
  print("HELLO", 4, 4, #ff0)
  print(minute, 90, 20, #0ff)
}
```

The block runs once a frame, before the pixels, so it can't read `x`, `y`, `px`, `py` or anything else that differs between them. Its positions are in pixels: column 0 to 127 from the left, row 0 to 31 from the top. Inside it you can set names, repeat lines with `for k < N { … }` (one `for` inside another at most, and 2,048 turns a frame in all) and choose with `if c { … } else { … }`.

There are two kinds of drawing, paint and ink.

Paint is colour that goes on top of every layer, later paint covering earlier. `cls`, `pset`, `rect`, `rectfill`, `circ`, `circfill`, `trifill`, `spr` and `print` paint, and so do `line` and `dot` when their last value is a colour. That colour has to be `#…`, `pal(…)` or `gray(…)`. A Formula that only paints, like the one above, needs no colour line.

Ink has no colour of its own. `line` and `dot` with a brightness from 0 to 1 (or none, which means 1) draw into it, and the colour line reads it as `ink`, 0 where nothing was drawn, and decides the colour. Where two marks cross, the brighter one is kept.

## Functions

`fn` gives a name to a calculation, so you can use it again with other values.

```psi
name "Ring"
loop 4
fn ring(cx, r) = abs(len(px - cx, py - 15.5) - r) < 1
hsv(0.1 + x/3, 1, ring(64 + sin(t/4)*30, 8) + ring(64, 12))
```

Inside `ring`, `cx` and `r` are the two values of each call, and they replace the built-in `cx` and `r` there. The compiler copies a function's lines into each place it is called, so every call adds that much work, and a function can't call itself.

A function written with `{ … }` in place of `= …` can hold several lines. If its last line is a colour, a call to it can be the colour line. If its lines draw, you call it on a line of its own inside `draw`.

Naming a function's values `x` and `y` does something more. The other position names inside it (`px`, `py`, `cx`, `cy`, `r`, `angle`) are then worked out from those two, so calling it with changed values draws its picture moved, stretched or mirrored:

```psi
name "Mirror"
loop 8
fn p(x, y) {
  wave = sin(x*2 + t/8) + sin(y*1.5 - t/4)
  hsv(wave/4 + t/8, 0.9, r < 0.6)
}
p(abs(x - 0.5)*2, y)
```

In the editor, a line such as `use Plasma as p` [brings in a whole Formula as a function](editor.md#typing).

## Controls

A `control` line at the top gives the Formula a slider or a row of buttons, in the editor and on the Formula's card in the web app.

`control size 0..1 = 0.5 "Size"` is a slider: `size` is its name in the Formula, `0..1` its range, `0.5` where it starts and `"Size"` its label. `control mode = calm, wild` is a row of buttons, and `mode` reads 0 when the first is chosen, 1 for the second, and so on.

A Formula can have three controls. They can also be read as `a`, `b` and `c`, in order, and reading one of those without a `control` line gives a slider from 0 to 1 that starts at 0.

## Over a GIF

A Formula can read the picture under it, which is how scanlines, colour grades and the other looks are made.

```psi
name "Sepia"
look
mix(rgb(ur, ug, ub), rgb(ul*1.1 + 0.08, ul*0.92 + 0.04, ul*0.65), 0.8)
```

`ur`, `ug` and `ub` are the red, green and blue of that picture at this pixel, from 0 to 1, and `ul` is its brightness. `under(px + 2, py)` reads it at another pixel, and a position outside the panel reads the nearest pixel on it.

When a Formula plays on its own there is no picture under it, and all of these read 0. That is the case on this page too, so the example shows black; in the editor, **Pick a GIF…** draws it over one of yours.

The `look` line says the Formula can be used as [the panel's look](formulas.md#the-panels-look), which is drawn over every GIF. `look screen 40` would start it with the `screen` blend at 40 %. A Formula with layers can only say `look` or `look over N`.

A look is held to tighter rules than a Formula playing alone. The display won't use one that covers the GIF completely, or one estimated at more than 12 ms a frame, where a Formula playing alone is allowed 40. It draws a look on every 2nd refresh, about 50 times a second, or on every 4th when it takes more than 8 ms, and `smooth` has no effect.

## Values from the display

A Formula can also read a few things about the world around the panel.

```psi
name "Dusk"
mix(#081030, #70b0ff, daylight) * (1 - y*0.5)
```

`daylight` is 0 at night and 1 by day, with twilight between. It needs the display's location (Settings) and reads 1 without it. `night` is 1 while night mode is dimming the panel, and `bright` is the panel's brightness from 0 to 1.

`replay.playing` is 1 while a game is playing on a RePlayOS box the display follows, and `replay.game` is a number from 0 to 1 that is the same each time the same game plays.

The reference lists the rest: `sun.alt`, `moon.phase`, `season`, `yearday` and `replay.platform`.

## What makes a Formula heavy

The editor estimates how long the display takes to draw one frame of your Formula, and shows a rating under the picture:

| rating | estimate | drawn |
| --- | --- | --- |
| light for the panel | 5 ms or less | every refresh if it asks with `smooth`, otherwise every 2nd |
| medium for the panel | 8 ms or less | every 2nd refresh |
| heavy for the panel | more than 8 ms | every 4th or 8th refresh |

Close to the next rating up, the editor says so, as in "light for the panel, close to medium". A Formula estimated at more than 40 ms a frame isn't played at all, and one of more than 768 steps doesn't compile.

Nearly all the time goes on values worked out for every pixel, because a step there runs 4,096 times a frame, against 32 for one worked out once a row. So to make a Formula lighter, look along its per-pixel lines for the parts that read only `t`, or only `y`, and give them names of their own on earlier lines. The editor's warning lists the steps that take longest: "noise, len, sqrt, atan2 and dividing by a changing value".

`c ? a : b` won't save any work: it gives `a` when `c` is not 0 and `b` otherwise, but both are worked out every time. To skip work, put it in a `scene`, whose lines are worked out only while its condition is not 0. While it is 0, the names set in it read 0.

```psi
name "Blink"
loop 4
on = frac(t/4) > 0.5
scene s when on {
  w = sin(x*9 + t*3)*0.5 + 0.5
}
pal(fire, w)
```

For half of each loop `on` is 0, `w` reads 0 and the sine isn't worked out. The condition of a `scene` can read the time, a control or the row. It can't read `x`.
