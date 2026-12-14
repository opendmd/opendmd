# A GIF's own Formula

A GIF's own Formula is a [Formula](formulas.md) written for one GIF and drawn over it every time that GIF plays. Take a blacksmith hammering at an anvil: his own Formula can throw a burst of sparks at the moment the hammer lands and let the glow of the forge flicker on the wall, loop after loop, in step with the picture. The GIF itself isn't changed; the Formula belongs to it, and goes wherever it goes.

What makes it different from a look over every GIF is that it knows where its GIF is: which frame is on screen, how far into its loop the GIF is, and how many times it has played.

## Adding one

In the **Library**, pick the GIF, then **…** › **Add a Formula…**. There are two ways to start.

- **Write a new one** opens the editor on the GIF, with a short starting point: the GIF as it is, brightening and dimming gently once a loop, and a few comments naming what you can use. Nothing is saved until you press **Save**.
- Or pick one of the Formulas that go over a GIF, yours or the bundled ones, such as **Scanlines** or **Old TV**. It is copied onto the GIF at once. The copy is the GIF's own from then on: change it later and only this GIF changes.

From **Formulas** it works the other way round. Open a Formula that goes over a GIF and press **Put on a GIF…**, then pick one of the GIFs in the playlist that is playing. If that GIF already has a Formula, the app asks before it replaces it.

## The editor, on its GIF

When you edit a GIF's own Formula, the preview is the GIF itself with the Formula drawn over it, as the panel will show it. Under it, the line says *Its own Formula, in step with Blacksmith*, and beside it you can see where the GIF is: `0.40 s · frame 5 · loop 2` is 0.4 seconds into its second time round, on frame 5.

Below that is a strip of the GIF's frames, numbered, with the one on screen lit. Tap one and the preview holds on that frame, so you can see exactly what your Formula draws there. Press ▶ to play on.

![The editor on Blacksmith: the preview, the time line and the strip of its frames](../images/gif-formula-editor.png)

Here is a Formula that turns the picture red while frame 4, the hammer landing, is on screen:

```
loop 1.28
k = max(0, 1 - since(gif.frame)*4)
rgb(ur + k*(gif.frame == 4), ug, ub)
```

`ur`, `ug` and `ub` are the GIF's own colour under each pixel. `since(gif.frame)` is how long the frame on screen has been up, so the red starts full and dims a little until the next frame takes over. Three names tell the Formula where its GIF is:

- `gif.frame` is the frame on screen, counting from 0.
- `gif.t` is the time into the GIF's loop, in seconds.
- `gif.loop` is how many times the GIF has played through.

`t` counts from the GIF's first frame too. A Formula timed with `t` or `phase` keeps step with the picture only when its `loop` is the GIF's length; for one of those, the editor says when the two differ and offers **Set the loop to the GIF's length**. A Formula timed by `gif.frame` or `gif.t` follows the GIF whatever its `loop` says. [Drawing over a GIF](../psi-spec.md#drawing-over-a-gif) has the rest of the language.

## Cues: the moments that matter

A cue is a name for the frames where something happens in the GIF. In Blacksmith the hammer lands twice a loop: a heavy blow on frame 0 and a lighter tap on frame 4. Name them, and the Formula can throw sparks on exactly those moments:

```
cue strike = 0, 4
k = max(0, 1 - since(strike)*6)
rgb(ur + k, ug + k*(1 - strike)*0.6, ub)
```

`since(strike)` is how long ago the hammer last landed, in seconds: 0 on the frame it lands, growing until it lands again. So `k` is a flash that starts at full and is gone a sixth of a second later. `strike` on its own says which of the frames it was, in the order you listed them: 0 for the heavy blow on frame 0, 1 for the tap on frame 4. Here the blow flashes yellow and the tap red.

The panel starts the clock on the very refresh it shows the frame, so a flash or a spark leaves as the hammer lands, never a frame late.

You don't have to type the frame numbers. In the editor, tap a frame in the strip: the preview holds on it, and a row under the strip offers **Add to a cue**. It asks for the cue's name, `hit` to start with, and adds a line such as `cue hit = 3`. With a cue already there, the row has a button for it: tap it to put the frame in that cue, tap it again to take it out. Frames in a cue have the cue's name under their number. The row is always for the frame on screen, so you can step through the GIF with ‹ and › and add frames as you go. The hints under the code know your cue names as you type.

A few things to know:

- A Formula can have four cues, each of up to eight frames.
- Before any of its frames has been on screen, `since` of a cue is very large (32767), so nothing flashes when the GIF comes on.
- On the panel, a cue counts from the first of its frames the Formula sees. If you put a Formula on a GIF that is already playing, the first flash comes when the hammer next lands. The editor's preview shows the cue from the start.
- `was(strike)` is the one before the last, should you need it.
- Cues need an OpenDMD newer than 1.1.0; an older panel plays the GIF without its Formula.

The [language reference](../psi-spec.md#cues) has the details.

**Save** keeps it with the GIF. **Play it on the panel** saves it and plays the GIF on your display. **‹ Back** returns to where you came from.

## Seeing which GIFs have one

- In the Library and in a playlist's list, such a GIF has a small **ƒ** beside its title.

  ![The Library: Blacksmith with its ƒ, its details saying it has its own Formula](../images/gif-formula-library.png)

- Its details say **Has its own Formula**, with the Formula's name if it has one, and the preview plays the two together.
- **Formulas** lists them all under **On a GIF**, each with its GIF's picture. Pick one to edit it.

  ![Formulas: On a GIF, with Blacksmith's Formula](../images/gif-formula-list.png)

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
