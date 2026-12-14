# Formulas

![Formulas: the bundled ones, and one playing in its details](../images/formulas.png)

A Formula is a short program that draws an animation on the panel: plasma, a starfield, a clock, scanlines over your GIFs. OpenDMD comes with ten and the online gallery has many more. You can play them, change them and put them in playlists without writing any code, and when you do change a number in one, the picture changes as you type.

Open **Formulas** (Ψ) in the web app's menu. Formulas work in the [online demo](https://opendmd.dev/demo/) too, with no display at all.

To write your own, start with [Make a Formula](psi-1.md). [How Formulas work](psi.md) explains the language they are written in, which is called Psi, and [The editor](editor.md) covers every button and key.

## The Formulas view

Formulas opens on the ten that come with OpenDMD, under **Bundled**, and the ones you've saved. Pick one to see it playing, with its sliders if it has any. The bundled ten are these.

- **Big clock** shows the time in big rainbow digits.
- **Matrix**, **Starfield**, **Endless road** and **Time gate** are screensavers. Endless road is a synthwave drive through a day and a night, and Time gate a swirling portal.
- **Scanlines**, **Old TV**, **Vignette**, **Old photo** and **Glitter** are looks, which [draw over whatever GIF is playing](#over-a-gif). They are marked *look*.

**More Formulas** opens the online [formula gallery](#the-formula-gallery).

From a Formula's details:

- **Remix** (a bundled one) or **Edit** (one of yours) opens it in the editor.
- **Save as GIF…** makes a GIF of it to add to your card ([Saving as a GIF](#saving-as-a-gif)).
- **Settings…** opens it in the editor with its settings: its name, its controls and whether it can be the panel's look.
- **Duplicate** makes a copy of one of yours beside it, numbered ("Dusk 2").
- **Delete…** takes away one of yours.

**+ New formula** starts a fresh one. If you leave the editor without saving, the Formulas view offers **Continue editing** at the top.

**Your formulas** are kept on the display when it has a card, so every browser that opens the web app sees them. Formulas you had saved in a browser before go onto the display the first time you open Formulas there. In the online demo, or on a display without a card, they are kept in the browser.

## On the panel

**Show on panel** plays a Formula on your display and keeps it there, looping, until you change it. Now says it is being kept, and **Back to the playlist** ends it. So do Skip, Previous, playing something else and choosing another playlist. A Formula played from Remote control is kept the same way.

**Add to playlist…** puts a Formula in one of your playlists, where it takes its turn among the GIFs. The playlist shows it by its name, marked *Formula*. The display draws it afresh each time, so a clock in a playlist tells the right time. (The demo's Now preview skips Formulas in a playlist, because only a display draws them there.)

A bundled Formula goes into a playlist by its name. One of yours is saved first, and the playlist plays it with the sliders as they were when you added it. Save a change and the playlist plays the change.

In a playlist a Formula plays whole loops, as a GIF does, for at least the playlist's shortest time, and one that never repeats stays for the longest. **Each GIF or Formula stays** in [Settings › Playback](web-app.md#playback) sets both times, and **Play longer or loop…** on the Formula in the playlist changes them for that one.

To have Tunnel or another Formula on the Follow RePlayOS menus, make a playlist of it and choose that as the attract playlist.

## Over a GIF

A Formula can draw over a GIF instead of replacing it, with scanlines, a colour grade or a clock in the corner. The bundled looks are made this way, and the gallery has more. [Over a GIF](psi.md#over-a-gif) shows how to write one.

In the editor and in a Formula's details, such a Formula is drawn over black, with a line saying part of it is see-through. **Pick a GIF…** draws it over one of the GIFs in your playlist, or a GIF file from your computer, moving as the GIF does. **Save as GIF…** then saves the two together; with no GIF picked it asks for one first. In the list, such a Formula's picture is labelled **Goes over a GIF**. Played on its own, the Formula has black under it.

There are three ways to use one on your display.

- **Show over the panel's GIF** draws it over whatever the panel is playing, until the playlist moves on. Changes you make follow it there. Press it again to take it off.
- **Set as the panel's look** keeps it over every GIF the panel plays, under the colour and the phosphor glow.
- **Use at start-up** plays it while the panel starts, in place of the OpenDMD name. The button isn't offered for a Formula that would take more than about 12 ms a frame. [Settings › Panel](web-app.md#panel) has the rest, under Start-up.

### The panel's look

Any Formula can be the look once **Can be the panel's look** is turned on in its settings (**⚙ Settings** in the editor, or **Settings…** in its details). The look then has a **Blend** and an **Amount**.

- The blend says how the Formula goes onto the GIF. **Over** covers it. **Screen** lightens it, so the GIF's bright parts stay and the Formula shows in its dark ones. **Add** lightens more, **Multiply** darkens and tints, and **Lighten** and **Darken** keep the brighter or the darker of the two.
- The amount is how much of the Formula shows, from 0 to 100 %.

A Formula that draws over a GIF starts at Over, 100 %. One that covers the whole panel, like Plasma, would hide the GIF at that setting, so it starts at Screen, 40 %, or Over, 30 % when that is lighter for the panel. A Formula with layers goes Over only, because its layers keep their own blends.

Settings › Panel has the look under **Formula over every GIF**: your Formulas and the bundled ones that can be a look, **Change…** for the chosen one's settings, and **None** to turn it off. A Formula that would take more than about 12 ms a frame over every GIF is listed as too heavy. The look moves about 50 times a second, or 25 if it takes more than 8 ms a frame, and the GIFs under it play at their own speed.

The look is read from your saved Formulas, so a change you save reaches the panel a moment later. Delete the Formula and the look goes with it, as the app warns before you do. While you upload files, and for 10 to 12 seconds after, the panel shows the GIFs without the look: the upload needs the memory. It does the same if memory runs short for another reason.

### A GIF's own Formula

A GIF can have a Formula of its own, written for that one GIF and played over it every time it comes on. A blacksmith hammering at an anvil can throw a fan of sparks at each blow, with the light of his fire flickering across the wall. The Formula knows which of the GIF's frames is on screen and how far into its loop the GIF is, so the sparks fly at the moment the hammer lands, loop after loop. [Drawing over a GIF](../psi-spec.md#drawing-over-a-gif) shows how to write one.

It is kept on the card beside the GIF's name: the GIF `gifs/Originals/Blacksmith.gif` has its Formula in `formulas/gifs/Originals/Blacksmith.psi`, with the compiled `Blacksmith.psb` next to it. The GIF itself is not changed. While that GIF plays, its Formula takes the place of the panel's look; the look comes back with the next file. Move, rename or delete the GIF in the app and its Formula goes with it. These Formulas aren't in the Formulas list.

For now the files are put on the card by hand or over the [API](../api.md#a-gifs-own-formula); the app will make and edit them later.

## Open on my panel

**Open on my panel** is on every tile in the [formula gallery](#the-formula-gallery) and on every Formula's page there. Press it and the Formula opens in your web app's editor, not saved yet. **Save** keeps it under **Your formulas**.

A Formula you have changed in the site's editor is saved as it arrives, once, however often you send it. One that doesn't work isn't saved: the web app says why and keeps it in the editor.

The first time, the site asks for your display's address. It suggests `opendmd.local`, and the name or IP address is in the web app under Settings › About. Your phone or computer must be on the same network as the display, and your browser may ask you to allow pop-ups for opendmd.dev.

## Sharing

To share a Formula, submit it to the [gallery](#the-formula-gallery). **Submit to the gallery…** is in the editor, in your web app, in the demo and on every Formula's page on this site. A link never carries a Formula's text, so no one can put code in front of you by sending you a link.

## The formula gallery

The [formula gallery](https://opendmd.dev/formulas/) has every Formula OpenDMD has made, among them demo-scene classics such as Tunnel, Rotozoom and Plasma, and the ones people have shared. The bundled ten are marked *on the panel*. Each tile shows the Formula's name, its line about it, its controls and whether it can be a look.

**Open** on a tile opens the Formula in the editor on this site. Your changes there are kept in the browser: come back to the Formula and **Continue where you left off** puts them back, and **Earlier versions…** has it as it came and as it went to your panel.

To add yours, press **Submit to the gallery…** in the editor. Give it a name and a line about it, add your name or GitHub handle, and choose a licence: CC0 for anyone to use, or CC BY 4.0 with credit. **Open on GitHub** then opens GitHub with the file ready, and you need a free account there to commit it and open the pull request it offers. A check says if anything needs fixing, a maintainer looks at it, and once it is merged it appears in the gallery within a few minutes.

 The gallery takes a Formula that the editor estimates at 10 ms a frame or less, that is at most 8,192 bytes once compiled for the panel, in a file of up to 36 KB. The details are in the gallery's [README](https://github.com/opendmd/opendmd.github.io/tree/main/gallery).

## Saving as a GIF

**Save as GIF…** draws one loop of the Formula as a GIF, which then plays on the panel like any other GIF and goes in playlists. It opens the Library's **Add GIFs** with the GIF titled with the Formula's name, platform FX and category Demoscene. Change any of them, then press **Add GIF**. With no display (the demo), it downloads the GIF.

The GIF has frames of 20 ms (50 a second), or of 40 ms for a loop longer than about 5 seconds, and at most 240 of them. A GIF can't hold faster frames, so a `smooth` Formula saves at 20 ms too, and a loop that isn't a whole number of frames comes out up to one frame short.

A Formula with a long loop, or one that follows the clock, keeps only those few seconds, as they look when you save. One that goes on without repeating keeps its first 10 seconds.
