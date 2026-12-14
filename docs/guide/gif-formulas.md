# A GIF's own Formula

A GIF's own Formula is a [Formula](formulas.md) written for one GIF and drawn over it every time that GIF plays. Take a blacksmith hammering at an anvil: his own Formula can throw a burst of sparks at the moment the hammer lands and let the glow of the forge flicker on the wall, loop after loop, in step with the picture. The GIF itself isn't changed; the Formula belongs to it, and goes wherever it goes.

What makes it different from a look over every GIF is that it knows where its GIF is: which frame is on screen, how far into its loop the GIF is, and how many times it has played.

## Adding one

In the **Library**, pick the GIF, then **…** › **Add a Formula…**. There are two ways to start.

- **Write a new one** opens the editor on the GIF, with a short starting point: the GIF as it is, brightening and dimming gently once a loop, and a few comments naming what you can use. Nothing is saved until you press **Save**.
- Or pick one of the Formulas that go over a GIF, yours or the bundled ones, such as **Scanlines** or **Old TV**. It is copied onto the GIF at once. The copy is the GIF's own from then on: change it later and only this GIF changes.

From **Formulas** it works the other way round. Open a Formula that goes over a GIF and press **Put on a GIF…**, then pick one of the GIFs in your playlist. If that GIF already has a Formula, the app asks before it replaces it.

## The editor, on its GIF

When you edit a GIF's own Formula, the preview is the GIF itself with the Formula drawn over it, as the panel will show it. Under it, the line says *Its own Formula, in step with Blacksmith*, and beside the time you can see which frame is on screen: `t = 0.40 s · frame 5`.

Below that is a strip of the GIF's frames. Tap one and the preview holds on that frame, so you can see exactly what your Formula draws there. Press ▶ to play on.

Here is a Formula that flashes the picture red for a moment each time frame 4 comes on screen, and fades it out over a quarter of a second:

```
loop 1.28
k = max(0, 1 - since(gif.frame)*4)
rgb(ur + k*(gif.frame == 4), ug, ub)
```

`ur`, `ug` and `ub` are the GIF's own colour under each pixel. Three names tell the Formula where its GIF is:

- `gif.frame` is the frame on screen, counting from 0.
- `gif.t` is the time into the GIF's loop, in seconds.
- `gif.loop` is how many times the GIF has played through.

`t` counts from the GIF's first frame too, so anything timed with `t` keeps step with the picture. A Formula's `loop` is best set to the GIF's length; when it isn't, the editor says so and offers **Set the loop to the GIF's length**. [Drawing over a GIF](../psi-spec.md#drawing-over-a-gif) has the rest of the language.

**Save** keeps it with the GIF. **Play it on the panel** saves it and plays the GIF on your display. **‹ Back** returns to where you came from.

The editor hides what doesn't apply to a GIF's own Formula: it isn't shown on the panel on its own, put in a playlist, or used as the panel's look.

## Seeing which GIFs have one

- In the Library and in a playlist's list, such a GIF has a small **ƒ** beside its title.
- Its details say **Has its own Formula**, with the Formula's name if it has one, and the preview plays the two together.
- **Formulas** lists them all under **On a GIF**, each with its GIF's picture. Pick one to edit it.
- **Now** draws it over the preview while the panel plays that GIF.

## Changing or removing it

Pick the GIF in the Library, then **…** › **Edit its Formula** to open the editor, or **Remove its Formula**. Removing it leaves the GIF as it was.

## Renaming, moving and deleting

The Formula follows its GIF. **Edit details…** (a new title or folder), **Move to folder…** and **Rename…** take it along, and **Delete…** deletes it with the GIF, as the question before it says.

## Sharing one

**…** › **Download GIF with its Formula** saves one file: the GIF, with its Formula tucked inside it. The picture is unchanged, and any other program, or a panel that doesn't know about it, plays the GIF as it always did.

Add that file to another panel with **+ Add ▾** › **Add GIFs…** and the Formula comes back out: the dialog says **Comes with a Formula** with its name, ticked. Untick it to add the GIF alone.

## On the panel

While the GIF plays, its own Formula takes the place of the panel's look; the look comes back with the next file. A playlist plays the GIF as usual, with its Formula on top.

A Formula needs memory to draw. If the panel is short of it, for example while files upload, it plays the GIF without its Formula for a moment, and Now says *Its Formula is waiting for memory*.

On the card, the Formula is kept beside the GIF's name: `gifs/Originals/Blacksmith.gif` has `formulas/gifs/Originals/Blacksmith.psi`, with a compiled copy, `Blacksmith.psb`, next to it ([The SD card](card.md)). The [API](../api.md#a-gifs-own-formula) reads and writes the same files.
