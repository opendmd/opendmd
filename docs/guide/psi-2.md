# Make a Formula, 2: motion

A Formula moves when its colour reads the time. By the end of this page the sky from page 1 is rolling, and you've given a Formula a slider.

```psi
name "Slide"
loop 4
hsv(x + t/4, 1, 1)
```

This is page 1's rainbow with two things added: a `loop 4` line, and `+ t/4` in the hue.

## Time and the loop

`t` is the time in seconds. `loop 4` makes the loop 4 seconds long, so `t` counts from 0 to 4 and then starts again. Over those 4 seconds `t/4` goes from 0 to 1, which takes the hue once round the colour wheel, and when the loop starts again every colour is back where it began.

Try `t/2`. The colours go round twice a loop, and it is still seamless. Now try `t/3` and watch for the jump every 4 seconds: the hue has gone round one and a third times when `t` drops back to 0. A loop closes when whatever reads `t` has gone round a whole number of times.

Without a `loop` line the loop is 8 seconds, and it can be anything from 0.1 to 3,600. The loop is also what a playlist plays and what **Save as GIF…** saves: [Time and loops](psi.md#time-and-loops) has the details.

## Waves

```psi
name "Breathe"
loop 2
hsv(0.6, 1, 0.5 + 0.5*sin(t/2))
```

`sin` makes a smooth wave between −1 and 1, and `0.5 + 0.5*sin(…)` moves that to between 0 and 1, which is what a brightness wants. The panel brightens and dims once a loop.

Psi measures angles in turns. The wave goes round once as the value inside `sin` goes from 0 to 1, where other languages would want 360 or 2π, so `t/2` in a 2-second loop is exactly one breath.

Try `tri` in place of `sin` for straight ramps up and down, and `sqr` for a hard blink. `cos` and `saw` (a sawtooth) keep the same timing.

## Giving a value a name

```psi
name "Swell"
loop 4
wave = sin(x*2 - t/4)
hsv(0.55, 1, wave/2 + 0.5)
```

The new line works out a value and calls it `wave`, and the colour uses it by name. With `x` and `t` both inside, the wave rolls across the panel: `x*2` puts two waves side by side, and `- t/4` moves them to the right, one wave further each loop.

Named values go above the colour, which has to be the last line. A name can be any word that isn't one of Psi's own (`loop`, `layer`, `draw`, `fn` and a few others).

Try `x*5` for narrower waves, and `+ t/4` to send them left.

## The sky, rolling

```psi
name "Sunrise"
loop 8
roll = 0.04*sin(x*2 + t/8)
hsv(0.7 + y*0.4 + roll, 1, 0.3 + 0.7*y)
```

This is the sky from page 1 with a small wave added to its hue, so the bands of colour rise and fall as the wave passes. Try 0.1 in place of 0.04 for a heavier swell.

`t/8` in an 8-second loop has a name of its own, `phase`: where the frame is in the loop, from 0 at its start to 1 at its end. Put `phase` where `t/8` is and nothing changes. Then change `loop 8` to `loop 3`, and the sky still closes its loop, which `t/8` wouldn't have. (`phase` needs OpenDMD 1.1 or later. An older display says the name is unknown.)

## A wave as a line

```psi
name "Ribbon"
loop 4
hsv(x, 1, abs(y - 0.5 - 0.4*sin(x*2 + t/4)) < 0.06)
```

`0.5 + 0.4*sin(…)` is the height of a wavy line at each column. `abs(y - …)` is how far the pixel is from that line, and `< 0.06` lights only the pixels close to it.

Try 0.2 in place of 0.06 for a fat ribbon.

## The clock

```psi
name "Seconds bar"
gray(x < second/60)
```

`hour` (0 to 23), `minute` and `second` read the display's clock, so this bar grows across the panel during each minute. On these pages they read your computer's clock. On the display, all three read 0 until its clock has been set.

## A slider

```psi
name "Speed dial"
control speed 0..2 = 1 "Speed"
loop 4
pal(ice, frac(x - t*speed/4))
```

The `control` line makes a slider called `speed` that goes from 0 to 2, starts at 1 and is labelled "Speed". You move it in the editor, or on the Formula's card in the web app, without touching the code. The examples on these pages play with each slider where it starts, so open this one in the editor and drag it.

`frac` keeps only the part of a number after the decimal point. The value climbs from 0 to 1 and drops back, and the ramp slides along as `t` grows.

A Formula can have three controls.

## Smoother motion

```psi
name "Fast sweep"
smooth
loop 1
gray(abs(x - phase) < 0.02)
```

The display redraws the panel about 100 to 125 times a second, and it draws a Formula on every 2nd of those. A `smooth` line asks for every one. The line here crosses the panel in the same one second either way, because `t` is the real time of each frame, but with `smooth` it takes smaller steps.

The display only does this for a Formula that is quick to draw, and only with **Phosphor glow** (Settings › Panel) off. The editor rates every Formula under its picture as "light for the panel", "medium for the panel" or "heavy for the panel", and a heavy one is drawn less often, so it moves less smoothly. [What makes a Formula heavy](psi.md#what-makes-a-formula-heavy) has the numbers. (`smooth` needs OpenDMD 1.1 or later.)

## A Formula that doesn't repeat

```psi
name "Drift"
loop forever
hsv(frac(x + t/10), 1, 1)
```

With `loop forever` there is no loop, and `t` keeps growing for as long as the Formula plays. A number that grows without end can't go straight into a colour, so it goes through something that keeps it in a range: `frac` here, or `%`, `sin`, `noise` or a comparison.

```psi-bad
name "Oops"
loop forever
gray(t*x)
```

For this one the editor says "`t` grows without end in `loop forever`, and this can't take it", and lists what to use.

A `loop forever` Formula can also read `seed`, a number from 0 to 1 that is new each time it starts playing.

Next: [Make a Formula, 3: shapes](psi-3.md).
