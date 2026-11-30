# Formulas

![Formulas: the bundled ones, and one playing in its details](../images/formulas.png)

A Formula is a few lines of text that the display turns into a moving
picture. The lines say what colour a pixel is, from where it is on the
panel and what the time is, and the display works that out for every pixel
of every frame. Formulas are written in a small language called **Psi**
(Ψ). You can play and change the ones that come with OpenDMD without
learning it: in the editor, the picture changes as you edit a number.

Open **Formulas** (Ψ) in the web app's menu. Formulas work in the
[online demo](https://opendmd.dev/demo/) too, with no display at all.

To write your own, start with [Make a Formula](psi-1.md). [How a Formula
is run](psi.md) explains what the display does with one, and [The
editor](editor.md) covers every button and key.

## The Formulas view

Formulas opens on the **Bundled** ones, the ten that come with OpenDMD,
and the Formulas you've saved. Pick one to see it playing, with its
sliders if it has any. The bundled ten are these.

- **Big clock**, the real time in big rainbow digits, with a bar along
  the bottom that fills once a minute.
- Four screensavers, **Matrix**, **Starfield**, **Endless road** and
  **Time gate**. Endless road is a synthwave drive through a day and a
  night, and Time gate a swirling portal.
- Five looks, which draw over whatever GIF plays: **Scanlines**, **Old
  TV**, **Vignette**, **Old photo** and **Glitter**. They are marked
  *look*. See [Over a GIF](#over-a-gif).

**More Formulas** opens the online [formula gallery](#the-formula-gallery).
It has every Formula OpenDMD has made, among them the demo-scene classics
such as Tunnel, Rotozoom and Plasma, and the ones people have shared.
Press **Open on my panel** on one to open it in your web app's editor (see
[Open on my panel](#open-on-my-panel)).

From a Formula's details:

- **Remix** (a bundled one) or **Edit** (one of yours) opens it in the
  editor.
- **Save as GIF…** makes a GIF of it to add to your card ([Saving as a GIF](#saving-as-a-gif)).
- **Settings…** opens it in the editor with its settings: its name, its
  controls and whether it can be the panel's look.
- **Duplicate** makes a copy of one of yours beside it, numbered ("Dusk
  2"). Changing a Formula's name in the editor asks whether you want a new
  one or the same one renamed.
- **Delete…** takes away one of yours.
- **+ New formula** starts a fresh one.

If you leave the editor without saving, the Formulas view offers
**Continue editing** at the top, and the web app asks before anything
replaces it.

## On the panel

**Show on panel** plays a Formula on your display and keeps it there,
looping, until you change it. Now says it is being kept, and **Back to the
playlist** ends it. So do Skip, Previous, playing something else and
choosing another playlist. Playing a Formula from Remote control does the
same.

**Add to playlist…** puts a Formula in one of your playlists. There the
display draws it itself. It follows the clock, loops for as long as it
plays, and takes one line of the playlist instead of the space of a GIF.
It plays as long as a GIF would (whole loops, within the playlist's
shortest and longest times); one that goes on without repeating stays for
the longest time.
The playlist shows it by its name, marked *Formula*. Now shows its name
while it plays.

A bundled Formula goes into a playlist by its name. One of yours is saved
first, and the playlist plays it with the sliders as they were when you
added it. Save a change and the playlist plays the change.

To have Tunnel or another Formula on the Follow RePlayOS menus, make a
playlist of it and choose that as the attract playlist.

**Your formulas** are kept on the display when it has a card, so every
browser that opens the web app sees them. Formulas you had saved in this
browser before go onto the display the first time you open Formulas
there. In the online demo, or on a display without a card, they are kept
in the browser. The demo's Now preview skips Formulas in a playlist,
because only a display draws them there.

## Over a GIF

A Formula can draw over a GIF instead of replacing it, with scanlines, a
colour grade or a clock in the corner. The bundled looks are made this
way, and the gallery has more. [Over a GIF](psi.md#over-a-gif) shows how
to write one.

In the editor and in a Formula's details, such a Formula is drawn over
black, with a line that says part of it is see-through. **Pick a GIF…**
draws it over one of the GIFs in your
playlist, or a GIF file from your computer, moving as the GIF does.
**Save as GIF…** then saves the Formula over that GIF; with no GIF picked
it asks for one first (or saves it over black, if you say so). In the
list, such a Formula's picture says **Goes over a GIF**. Played on its own,
it has black under it.

On your display:

- **Show over the panel's GIF** draws it over whatever the panel is
  playing, until the playlist moves on. Changes you make follow it there.
  Press it again to take it off.
- **Set as the panel's look** keeps it over every GIF the panel plays,
  under the colour and the phosphor glow. Settings › Panel shows which
  Formula it is under **Formula over every GIF**, changes it, or turns it
  off with **None**.
- **Use at start-up** plays it while the panel starts, in place of the
  OpenDMD name, from the next start. The panel writes the network to join,
  a card problem or its address over it when there's something to say.
  Settings › Panel › Start-up shows which Formula it is, or goes back to
  **OpenDMD (built in)**. A Formula that would take more than about 12 ms
  a frame is too heavy for the start-up show, and the button isn't
  offered. Delete the Formula and the panel shows OpenDMD at start-up
  again: the app says so before you delete it.

Any Formula can be the look once its settings say so. In the editor,
**⚙ Settings** (or **Settings…** in a Formula's details) has **Can be the
panel's look**. Turned on, the look has a **Blend** and an **Amount**.

- The blend says how the Formula goes onto the GIF. **Over** covers it,
  **Screen** lightens it, so the GIF's bright parts stay and the Formula
  shows in its dark ones. **Add** lightens more, **Multiply** darkens and
  tints, and **Lighten** and **Darken** keep the brighter or the darker of
  the two.
- The amount is how much of the Formula shows, from 0 to 100 %.

A Formula that draws over a GIF starts at Over, 100 %. One that covers
the whole panel, like Plasma, starts at Screen, 40 %, or Over, 30 % when
that is lighter for the panel. The preview shows the choice as you move
it. A Formula with layers goes Over only, because its layers keep their
own blends.

Settings › Panel lists your Formulas and the bundled ones that can be a
look, and **Change…** opens the chosen one's settings. Over at 100 % of a
Formula that covers the whole panel would hide the GIF, and the sheet
says so. A Formula that would take more than about 12 ms a frame over
every GIF is listed as too heavy. The sheet also says how fast the look
moves, about 50 times a second, or 25 for a heavy one that takes more than
8 ms a frame. The GIFs play at their own speed either way.

The look is one of your saved Formulas, read from the display's card. A
change you save reaches the look on the panel a moment later. Delete the
Formula and the look goes with it: the app says so before you delete it,
and Settings › Panel shows None until you pick another. When the
display is short of memory, such as
during several uploads at once, it shows the GIFs without the look for a
while.

## Open on my panel

**Open on my panel** is on every tile in the [formula
gallery](#the-formula-gallery) and on every Formula's page there. Press it
and the Formula opens in your web app's editor, not saved yet. **Save**
keeps it under **Your formulas**. From there you can change it, show it on
the panel, add it to a playlist or use it as the look.

A Formula you have changed on the site's editor is saved as it arrives,
once, however often you send it. One that doesn't work isn't saved, and
the web app says why and keeps it in the editor.

The first time, the site asks for your display's address. It suggests
`opendmd.local`, and the name or IP address is also in the web app under
Settings › About. After that one press is enough. Your phone or computer
must be on the same network as the display. Your browser may ask you to
allow pop-ups for opendmd.dev the first time.

## Sharing

To share a Formula, submit it to the [gallery](#the-formula-gallery).
**Submit to the gallery…** is in the editor, in your web app, in the demo
and on every Formula's page on this site. A link never carries a
Formula's text, so no one can put code in front of you by sending you a
link.

## The formula gallery

The [formula gallery](https://opendmd.dev/formulas/) on this site has
every Formula OpenDMD has made, and the ones people have shared. The ones
marked *on the panel* are the bundled ten. Each tile shows the Formula's
name, its line about it, its controls and whether it can be a look.

**Open on my panel** opens it in your web app's editor. **Open** opens it
in the editor on this site, live, with its sliders, its errors and the
cheat sheet. Your changes there are kept in this browser. Come back to
the Formula and **Continue where you left off** puts them back, and
**Earlier versions…** has it as it came and as it went to your panel.

To add yours, press **Submit to the gallery…** in the editor. Give it a
name and a line about it, which become its `name` and `about` lines. Add
your name or GitHub handle and a licence, either CC0 for anyone to use or
CC BY 4.0 with credit, then press **Open on GitHub**. GitHub opens with the
file ready. Commit it there and GitHub offers the pull request. You need a free GitHub
account.

A check says if anything needs fixing, a maintainer looks at it, and once
it is merged it appears in the gallery within a few minutes. The gallery
takes a Formula that the editor estimates at 10 ms a frame or less, that
is at most 4,500 bytes once compiled for the panel, in a file of up to 36
KB. Comments cost nothing. The details are in the gallery's
[README](https://github.com/opendmd/opendmd.github.io/tree/main/gallery).

## Saving as a GIF

**Save as GIF…** draws one loop of the Formula as a GIF and opens the
Library's **Add GIFs** with it, titled with its name, platform FX and
category Demoscene: change any of them, then press **Add GIF**. With no
display (the demo), it downloads the GIF. It saves frames of 20 ms (50
a second), or of 40 ms for a loop longer than about 5 seconds, and at most
240 frames. A GIF can't hold faster frames, so a `smooth` Formula saves at
20 ms too. A Formula drawn every 4th refresh (`fps 25`, from before
`smooth`) saves 40 ms frames.

It plays on the panel like any other GIF and goes in playlists. A Formula with a long loop, or one that follows the clock,
keeps only those few seconds, as they look when you save. One that goes
on without repeating keeps its first 10 seconds.
