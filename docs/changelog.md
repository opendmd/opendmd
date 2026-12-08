# Changelog

What's new in each OpenDMD release, newest first. These are the highlights:
what you'd notice on the panel and in the web app. To get the newest
version, [update over WiFi](guide/updating.md) or use the
[installer](guide/install.md). Betas are early versions of the
next release, and are marked.

<!--
How this file works (docs/deploying.md, "The changelog"):

  ## <version> · <YYYY-MM-DD>     a release: one summary line, then 2 to 5 bullets
  ## <any other heading>          a group of short entries (the betas before a release)
  ### <version> · <YYYY-MM-DD>    a short entry in a group: a sentence or two

Newest first. The site adds the date's wording, the Beta and Latest labels and
each release's link to GitHub from the heading. An entry for a version newer
than the newest published release is held back until that release is out, so
it can be written ahead. Write for a panel's owner: GIFs, Formulas, playlists,
the web app. No internals.
-->

## 1.1.0-beta.6 · 2026-12-07

Sprites in Formulas can have frames, the Formulas on your card carry over an
update by themselves, and light Formulas with fast motion draw more cleanly.

- A sprite in a Formula can now hold several pictures of the same size, its
  frames: `sprite walk[3] { … }` holds three, and `spr(walk[f], x, y)` draws
  frame `f`. That is how a character walks or an explosion grows without a
  separate sprite and an `if` for every step. Rift patrol uses it: its
  explosions now run through five frames, and its drones have an eye that
  flares.
- After an update that changes how Formulas are stored, as this one does,
  the panel makes the Formulas on your card ready again itself as it starts,
  before the first one plays. If you go back to beta.5 afterwards, open
  **Formulas** once in its web app and they are made ready for it again.
- A very light Formula with fast motion (a bar or a ball crossing the panel)
  could show a row a moment late now and then. The panel now watches for
  that while the Formula plays and changes how it draws it.
- Remote control is not in this beta: it is still being finished. If you
  had switched it on in beta.5, the display stops answering your phone
  after this update. It keeps your linked devices and the setting, so when
  Remote control comes back in a later version it is on again and your
  links still work (unless the browser has cleared this site's data, as
  Safari does after 7 days without a visit). To drop the links, press
  **Forget all devices** in beta.5 before you update.
- The panel has more memory free while it runs, which leaves updates and
  uploads more room.
- A Formula in the gallery can be nearly twice as big as before.

## 1.1.0-beta.5 · 2026-11-30

What you play yourself stays on the panel until you change it, the web app
is easier to get around, and moving edges in Formulas no longer step in the
middle of the panel.

- A GIF or Formula you play yourself now stays on the panel, looping, until
  you skip it, play something else or go back to the playlist. Now says
  **Kept on the panel until you change it**, with **Back to the playlist**.
  In a playlist, a Formula that goes on without repeating (Endless road and
  others) stays for the playlist's longest time, 30 seconds unless you
  change it, instead of about a second. The setting is now called **Each
  GIF or Formula stays**, and **Keep on the panel** is gone.
- The web app: a **Play** button on every playlist and a **Playing from**
  switcher on Now; what is playing shown on every page; titles in place of
  file names; a simpler **Add GIFs**; Settings split into WiFi, Remote
  control, Updates, Advanced and About; a heart for favourites in place of
  stars. Making art has moved to the Studio on opendmd.dev.
- The Formula editor keeps the preview in view while you scroll the code
  (the pin turns that off), never shows a sample picture behind a
  see-through Formula, no longer spell-checks code, and points out a stray
  comma. Its light / medium / heavy is closer to what the panel really
  takes and says when a Formula is close to the next rating. Rift patrol is
  now too heavy to play as a look over your GIFs; it plays as before on its
  own.
- Something moving across a Formula, such as a bar or a car, no longer
  shows a step halfway down the panel when your eye follows it: Formulas
  now light the panel's two halves the way GIFs already did.
- A playlist played in order keeps its place across a restart. A setting
  changed while a Formula is on the panel is saved within a minute. Remote
  control lists the Formulas on your panel.

## 1.1.0-beta.4 · 2026-11-26

Short GIFs play once, Remote control no longer switches itself off after
power dips, and the panel copes better with WiFi drops and low memory.

- Short GIFs now play once before the next one, instead of repeating until
  3 seconds have passed: the shortest time a GIF stays is 1 second by
  default. A panel that has already saved its settings keeps its time;
  change it under **Settings › Playback** ("Each GIF stays"). While the
  panel is indexing a new card, a GIF now and then stays about 4 seconds.
- A dip in the power supply (a weak USB supply can cause one) restarts the
  panel but no longer counts as a crash, so Remote control stays on. If
  dips keep restarting the panel soon after it starts, Remote control waits
  15 minutes after each start before it connects. On the ESP32-S3 board, a
  restart from its USB port no longer counts as a crash either.
- After a WiFi drop the panel goes straight back to your network, without
  searching for it first, and waits instead of retrying while it is short
  of memory. If it can't get back onto your WiFi, it keeps trying harder,
  and after an hour restarts itself once. If you've changed your WiFi
  password, it opens its setup network after that restart.
- While you upload files to the panel, the next GIF cuts in instead of
  dissolving, so the upload has more memory, and a panel low on memory
  keeps playing where it could stop before.
- If the panel ever restarts unexpectedly, it keeps a note of what it was
  doing and its last log lines, to help find the cause.

## 1.1.0-beta.3 · 2026-11-19

Sprites from your own pictures, and Remote control to try.

- **Remote control**, new and off until you switch it on in **Settings ›
  Device**: see what's playing, skip, pause, change the brightness or the
  playlist from your phone away from home, through opendmd.dev, with no
  account. Link a phone with a link or the QR code on the panel. Sending
  GIFs from the Studio and Create Art comes later on the standard board.
  [Remote control](guide/remote.md) has the steps and what the relay sees.
- **Picture…** in the Formula editor makes a sprite from a picture you
  choose, drop or paste: crop it, size it up to 64 × 32 and pick 2, 4 or
  16 colours, with what each costs the Formula said as you go.
- A sprite's picture editor can replace it from a picture, keeping the key
  characters you gave its colours. The picture never leaves your browser.
- Updates over WiFi now also accept a second, backup signing key, kept
  offline, so if the main key is ever lost, your display can still be
  updated over WiFi instead of reinstalled over USB.
- Now's preview of a Formula that never repeats draws the same picture as
  the panel, and knows a Formula you showed on the panel from another one
  shown there since, even one with the same name.
- When no card answers after a restart, the panel and the web app now say
  that a card that is in may need the power unplugged for 10 seconds, and
  restarts no longer cut a card off part way through a write.

## 1.1.0-beta.2 · 2026-11-11

Formulas keep better time on the panel.

- A looping Formula now repeats at exactly its loop's length on the panel.
- Two new words in Psi: `smooth` asks for a Formula to be drawn on every
  refresh of the panel, and `phase` says where a frame is in the loop.
- A `smooth` Formula too heavy to draw on every refresh plays at every
  second one, where it used to be refused.
- Fixes for playlist edits that could be lost when they were made while the
  playlist was being saved or refreshed.
- A new OpenDMD mark and two-colour wordmark, in the web app and on this
  site.

## 1.1.0-beta.1 · 2026-11-10

Tools for a big library: tags, stars and smart playlists.

- Tags and stars of your own on any GIF, a search that understands them,
  and smart playlists that are built from a search and keep up with it.
- Move, rename, tag, rate or delete many GIFs at once. Playlists can be
  renamed and duplicated, and the Library adds straight to the playlist you
  choose.
- Schedule rules can have dates, with Halloween and Christmas in one press,
  and night mode can run from sunset to sunrise.
- The display can play from its card with WiFi turned off, and the
  start-up show can be one of your own Formulas.
- A display on 1.0.0 or 1.0.1 needs one install over USB from the
  [installer](guide/install.md) to move to this version. It
  keeps its WiFi details and settings.

## 1.0.1 · 2026-11-08

A better Formula editor, and a guide to writing Formulas.

- The Formula editor shows a swatch and a picker for every colour, lets you
  paint a sprite's picture and edit a palette in place, suggests names as
  you type and offers a fix for common mistakes.
- On this site the editor can also show what costs a Formula the most time,
  and tidy up its layout.
- New guide pages: Make a Formula, over three short pages, How Psi thinks,
  and The editor.
- A look made from one of your Formulas follows it: it changes when you
  save the Formula and is cleared when you delete it.
- Plainer wording across the web app, the guide and the display's own
  messages.

## 1.0.0 · 2026-11-07

The first stable release, and the first with its source public on GitHub.

- Everything from the betas below: your GIFs played without tearing, a web
  app for the Library, playlists and schedules, Formulas with their gallery
  and editor, Create Art, and updates over WiFi.
- The panel shows an Installing picture while an update installs, where it
  used to go dark.

## Road to 1.0

The betas that led up to 1.0.0, a line or two each.

### 1.0.0-beta.17 · 2026-11-06

A **Get beta updates** switch in Settings. The Now view follows the panel
as it changes, without waiting to ask. The panel says Updating while a
firmware update comes in.

### 1.0.0-beta.16 · 2026-11-06

More room for the firmware, which took one install over USB, and a
smaller web app. The display stays responsive when the network or its
memory is busy, and work or school WiFi is supported again.

### 1.0.0-beta.15 · 2026-11-05

Only GIFs and Formulas play now: the built-in clock and scrolling text are
retired, and a Formula draws the clock. Formulas can read the daylight, the
sun, the moon and the season where the panel is. Create Art on this site
takes your own GIFs and videos. A round of security hardening before 1.0.

### 1.0.0-beta.14 · 2026-11-04

Room for bigger Formulas: more steps, longer text, and scenes that switch
on and off. After an update the web app always runs its new version. A fix
for ad blockers that stopped the Formulas view from loading.

### 1.0.0-beta.13 · 2026-11-04

The Formula engine rebuilt, with the picture kept apart from card and
network work so it stays steady while files move. Create Art on this site,
with **Send to my panel**. **Add to my panel** from the gallery, and **Keep
on the panel** for a Formula you want to watch. New Formulas, among them
Neon city and Wormhole run. A fix for displays with very large libraries
restarting.

### 1.0.0-beta.12 · 2026-10-29

The built-in effects became Formulas you can open and change. Formulas got
much faster on the display, can draw lines and dots, and can run at 100
frames a second. A Formula has a settings sheet of its own, can go in a
playlist, and can be kept as a file on the card. New Formulas, among them
Endless road, Tunnel, Starfield and Wireframe cube.

### 1.0.0-beta.11 · 2026-10-26

No more tearing: the picture is drawn in step with the panel's refresh.
The Library became a folder tree, and playlists are edited by browsing,
with thumbnails. Any Formula can be the panel's look, drawn over every GIF.

### 1.0.0-beta.10 · 2026-10-26

GIFs open quickly however many are in a folder. Formulas can draw digits
and letters.

### 1.0.0-beta.9 · 2026-10-26

The card runs at a safe speed by default, with a faster one to opt into. A
Big clock Formula in the gallery.

### 1.0.0-beta.8 · 2026-10-25

One Formula can be used inside another, and there is a reference for
writing Formulas with an AI model.

### 1.0.0-beta.7 · 2026-10-25

Formulas can be drawn over the GIF that is playing, as a look, with layers
and blends. More free memory on the display.

### 1.0.0-beta.6 · 2026-10-24

Formulas play on the panel itself, with **Show on panel** and live edits.
GIFs with more than 256 colours play exactly as they are.

### 1.0.0-beta.5 · 2026-10-22

A Formula merged into the gallery appears on the site without waiting for a
release.

### 1.0.0-beta.4 · 2026-10-22

A page for each Formula on this site, and a public gallery that takes
contributions.

### 1.0.0-beta.3 · 2026-10-22

Formulas arrive: a view of their own in the web app, with a gallery, an
editor and **Save as GIF**.

### 1.0.0-beta.2 · 2026-10-22

A refreshed web app: Settings in tabs, a playlist editor on a screen of its
own, and Now and the Library reworked for phones. A display can be renamed
without a restart.

### 1.0.0-beta.1 · 2026-10-22

Library search across every GIF, favourites from the Now view, Recently
played with Previous and Play again, and a guided test for the panel's
timing.

## 0.3.0 · 2026-09-24

Where it started: the first version that could update itself over WiFi.

- Plays the display's GIFs from its microSD card, with transitions between
  them.
- A web app served by the display to manage it, with a live preview of the
  panel.
- Playlists with schedules and a night mode.
- Follow RePlayOS: the panel shows the game being played on a RePlayOS box.
