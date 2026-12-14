//! Run natively by `cargo test` and compiled to wasm under node by
//! `wasm-pack test --node`. The tests of the `#[wasm_bindgen]` exports that
//! build JS values only exist on wasm (`js-sys` has no host implementation).

use super::*;
use gif::{DisposalMethod, Encoder, Frame, Repeat};
use opendmd_core::canvas::{Rgb, HEIGHT, WIDTH};
use std::borrow::Cow;

#[cfg(target_arch = "wasm32")]
use wasm_bindgen_test::wasm_bindgen_test as test;

/// The page's defaults.
const LOOK: Look = Look {
    gamma: 2.2,
    gain: 1.0,
    bloom: BLOOM_STRENGTH,
    flat: false,
};

/// `fx::set_frame_floor` is one value for the process (the page has one
/// glow), and `Player::set_display` sets it: a virtual file's frame delay
/// (`boot::frame_delay`) is 10 ms or 20 ms by whichever test set it last.
/// The tests that set it or depend on it hold this, so tests on other
/// threads don't change it under them.
fn fx_floor() -> std::sync::MutexGuard<'static, ()> {
    static FLOOR: std::sync::Mutex<()> = std::sync::Mutex::new(());
    FLOOR.lock().unwrap_or_else(|e| e.into_inner())
}

/// A 128x32 GIF of `frames` frames, each a single white pixel at (4, 2)
/// shown for 50 ms.
fn white_pixel_gif(frames: usize) -> Vec<u8> {
    let mut out = Vec::new();
    {
        let mut enc = Encoder::new(&mut out, WIDTH as u16, HEIGHT as u16, &[]).unwrap();
        enc.set_repeat(Repeat::Infinite).unwrap();
        for _ in 0..frames {
            let mut f = Frame {
                left: 4,
                top: 2,
                width: 1,
                height: 1,
                buffer: Cow::Owned(vec![1u8]),
                dispose: DisposalMethod::Keep,
                delay: 5,
                ..Default::default()
            };
            f.palette = Some(vec![0, 0, 0, 255, 255, 255]);
            enc.write_frame(&f).unwrap();
        }
    }
    out
}

fn ms(n: u64) -> Duration {
    Duration::from_millis(n)
}

#[test]
fn card_paths_are_reconstructed_from_what_the_browser_gives_us() {
    assert_eq!(
        card_path("dmdcard/gifs/Consoles/SNES_Plok_08.gif"),
        "/gifs/Consoles/SNES_Plok_08.gif"
    );
    assert_eq!(
        card_path("gifs/NEW 2021/MD_Sonic3.gif"),
        "/gifs/NEW 2021/MD_Sonic3.gif"
    );
    assert_eq!(
        card_path("Arcade/ARCADE_Pac-Man_01.gif"),
        "/gifs/Arcade/ARCADE_Pac-Man_01.gif"
    );
    assert_eq!(
        card_path("NES_Gradius.gif"),
        "/gifs/Unknown/NES_Gradius.gif"
    );
    assert_eq!(
        card_path("gifs/NES_Gradius.gif"),
        "/gifs/Unknown/NES_Gradius.gif"
    );
}

/// The page's whole path, headless: bytes in, a lit pixel in the rendered
/// RGBA buffer out. Same `Engine` and `LedRenderer` the browser drives; only
/// `ImageData` is missing.
#[test]
fn a_gif_plays_through_the_engine_and_lights_a_pixel() {
    let scale = 10;
    let mut player = Player::new(scale, LOOK);
    assert_eq!(
        player.size(),
        ((WIDTH * scale) as u32, (HEIGHT * scale) as u32)
    );
    assert_eq!(player.tick(ms(0)), Ok(Tick::Idle), "nothing loaded yet");
    player.load("/gifs/Consoles/SNES_Plok_08.gif", white_pixel_gif(1), ms(0));
    assert_eq!(player.path(), "/gifs/Consoles/SNES_Plok_08.gif");
    assert_eq!(player.tick(ms(0)), Ok(Tick::Frame));

    // The LED renderer puts the emitter's peak at the centre of the cell.
    let w = WIDTH * scale;
    let centre = ((2 * scale + scale / 2) * w + 4 * scale + scale / 2) * 4;
    let rgba = player.rgba();
    assert_eq!(
        &rgba[centre..centre + 4],
        &[255, 255, 255, 255],
        "the lit LED did not reach the framebuffer"
    );
    // Its neighbour a pitch and a half away is still dark.
    let far = ((2 * scale + scale / 2) * w + 4 * scale + 2 * scale) * 4;
    assert!(rgba[far] < 20, "bloom reaches too far: {}", rgba[far]);
}

/// Four 50 ms frames, frame `i` lighting (i, 0) on top of the ones before:
/// the lit pixels on row 0 are the frame's number within the loop.
fn counting_gif() -> Vec<u8> {
    let mut out = Vec::new();
    {
        let mut enc = Encoder::new(&mut out, WIDTH as u16, HEIGHT as u16, &[]).unwrap();
        enc.set_repeat(Repeat::Infinite).unwrap();
        for x in 0..4u16 {
            let mut f = Frame {
                left: x,
                width: 1,
                height: 1,
                buffer: Cow::Owned(vec![1u8]),
                dispose: DisposalMethod::Keep,
                delay: 5,
                ..Default::default()
            };
            f.palette = Some(vec![0, 0, 0, 255, 255, 255]);
            enc.write_frame(&f).unwrap();
        }
    }
    out
}

fn lit_in_row0(p: &Player) -> usize {
    (0..WIDTH)
        .filter(|&x| p.canvas().get(x, 0) != Rgb::BLACK)
        .count()
}

/// The Now view's preview: told where the panel is, it shows the panel's
/// frame, ignores sub-frame noise, holds when a little ahead, starts over
/// when far ahead, follows the panel's rate, and holds the panel's frame
/// while paused.
#[test]
fn a_synced_preview_shows_the_panels_frame() {
    let mut p = Player::new(1, Look { flat: true, ..LOOK });
    p.load("/gifs/X/A.gif", counting_gif(), ms(0));
    assert!(!p.is_synced());
    // The panel is 520 ms in (third loop, 400..600: frame 3 of it is
    // 500..550) as of page time 1000; nothing was shown here yet.
    assert_eq!(p.sync_to(ms(520), 1000.0, 1.0, 1000.0), Some(-520.0));
    assert!(p.is_synced());
    assert_eq!(p.tick(ms(1000)), Ok(Tick::Frame));
    assert_eq!(lit_in_row0(&p), 3);
    assert_eq!(p.tick(ms(1010)), Ok(Tick::Idle), "same frame until 550");
    assert_eq!(p.tick(ms(1030)), Ok(Tick::Frame));
    assert_eq!(lit_in_row0(&p), 4);

    // 3 ms of request noise: under a frame, nothing moves.
    assert_eq!(p.sync_to(ms(557), 1040.0, 1.0, 1040.0), Some(3.0));
    // 170 ms ahead (the panel ran late): hold the frame until it catches up
    // rather than start over.
    assert_eq!(p.sync_to(ms(400), 1050.0, 1.0, 1050.0), Some(170.0));
    assert_eq!(p.tick(ms(1050)), Ok(Tick::Idle));
    assert_eq!(p.tick(ms(1240)), Ok(Tick::Idle), "the panel is at 590");
    assert_eq!(lit_in_row0(&p), 4);
    assert_eq!(p.tick(ms(1250)), Ok(Tick::Frame), "600: the next loop");
    assert_eq!(lit_in_row0(&p), 1);
    // Far ahead (the panel started the file again): start over and seek.
    assert_eq!(
        p.tick(ms(3000)),
        Ok(Tick::Frame),
        "2350: 4th frame of a loop"
    );
    assert_eq!(lit_in_row0(&p), 4);
    assert_eq!(p.sync_to(ms(100), 3000.0, 1.0, 3000.0), Some(2250.0));
    assert_eq!(p.tick(ms(3000)), Ok(Tick::Frame));
    assert_eq!(lit_in_row0(&p), 3);

    // Paused: the frame is held however long, and a report while paused
    // moves it to the panel's.
    p.set_paused(true, ms(3010));
    assert_eq!(p.tick(ms(5000)), Ok(Tick::Idle));
    assert_eq!(lit_in_row0(&p), 3);
    assert_eq!(p.sync_to(ms(180), 5000.0, 1.0, 5000.0), Some(110.0 - 180.0));
    assert_eq!(p.tick(ms(5001)), Ok(Tick::Frame));
    assert_eq!(lit_in_row0(&p), 4);
    // Resumed, it carries on from the held position.
    p.set_paused(false, ms(6000));
    assert_eq!(p.tick(ms(6020)), Ok(Tick::Frame));
    assert_eq!(lit_in_row0(&p), 1);

    // A panel whose position runs at 0.9x wall time: at 1000 ms of page
    // time past a report of 0 it is at 900, the fourth loop's third frame.
    p.load("/gifs/X/B.gif", counting_gif(), ms(7000));
    assert!(
        !p.is_synced(),
        "a new file is free-running until it is synced"
    );
    p.sync_to(ms(0), 7000.0, 0.9, 7000.0);
    assert_eq!(p.tick(ms(8000)), Ok(Tick::Frame));
    assert_eq!(lit_in_row0(&p), 3);
}

#[test]
fn a_preview_loops_forever_and_a_dwell_reports_its_end() {
    let mut player = Player::new(2, LOOK);
    player.load("/gifs/X/A.gif", white_pixel_gif(2), ms(0));
    // Loop forever: a minute of 50 ms frames, never a dwell end.
    let mut t = 0;
    while t < 60_000 {
        assert_ne!(player.tick(ms(t)), Ok(Tick::DwellEnded), "at {t} ms");
        t += 50;
    }
    // With a 1 s dwell the engine re-opens its only entry after ~1 s.
    player.set_dwell(Some((ms(1000), ms(5000))));
    player.load("/gifs/X/A.gif", white_pixel_gif(2), ms(t));
    let start = t;
    loop {
        if player.tick(ms(t)) == Ok(Tick::DwellEnded) {
            break;
        }
        t += 50;
        assert!(t - start < 3000, "dwell never ended");
    }
    assert!(t - start >= 1000);
}

#[test]
fn swapping_files_transitions_from_the_old_frame() {
    use opendmd_core::compositor::{Kind, Transition};
    let mut player = Player::new(2, Look { flat: true, ..LOOK });
    player.set_transition(Transition::new(Kind::Fade, ms(200)));
    player.load("/gifs/X/A.gif", white_pixel_gif(1), ms(0));
    player.tick(ms(0)).unwrap();
    assert!(!player.is_transitioning(), "the first file cuts in");
    assert_eq!(player.shown().get(4, 2), Rgb::new(255, 255, 255));
    // B has nothing at (4, 2): the old pixel fades out, then B is up.
    player.load("/gifs/X/B.gif", counting_gif(), ms(10));
    assert_eq!(player.tick(ms(10)), Ok(Tick::Frame));
    assert!(player.is_transitioning());
    assert_eq!(
        player.shown().get(4, 2),
        Rgb::new(255, 255, 255),
        "t = 0: the old frame"
    );
    assert_eq!(player.tick(ms(35)), Ok(Tick::Frame));
    assert_eq!(player.tick(ms(60)), Ok(Tick::Frame));
    assert_eq!(
        player.shown().get(4, 2),
        Rgb::new(127, 127, 127),
        "halfway down"
    );
    let mut t = 60;
    while player.is_transitioning() {
        t += 10;
        player.tick(ms(t)).unwrap();
        assert!(t <= 210, "the fade did not end");
    }
    assert_eq!(t, 210);
    assert_eq!(player.shown(), player.canvas());
    assert_eq!(player.shown().get(4, 2), Rgb::BLACK);
    // replay() starts the file again, transitioning from what is shown.
    player.replay(ms(300));
    player.tick(ms(300)).unwrap();
    assert!(player.is_transitioning());
    // A bad file is reported and dropped.
    player.load("/gifs/X/C.gif", b"not a gif".to_vec(), ms(1000));
    let err = player.tick(ms(1000)).unwrap_err();
    assert!(err.contains("/gifs/X/C.gif"), "{err}");
    assert_eq!(player.path(), "", "a bad file is dropped");
    assert_eq!(player.tick(ms(1020)), Ok(Tick::Idle));
    // After unload the next file cuts in again.
    player.unload();
    player.load("/gifs/X/A.gif", white_pixel_gif(1), ms(2000));
    player.tick(ms(2000)).unwrap();
    assert!(!player.is_transitioning());
}

#[test]
fn show_rgb_replaces_the_file() {
    // A formula's frame (drawn by the Psi module) in place of a file, flat
    // at scale 1: the bytes as they are, the file gone.
    let mut player = Player::new(1, Look { flat: true, ..LOOK });
    player.load("/gifs/X/A.gif", white_pixel_gif(1), ms(0));
    player.tick(ms(0)).unwrap();
    let mut rgb = vec![0u8; WIDTH * HEIGHT * 3];
    rgb[3..6].copy_from_slice(&[10, 20, 30]);
    player.show_rgb(&rgb, ms(10));
    assert_eq!(player.path(), "");
    assert_eq!(player.canvas().get(1, 0), Rgb::new(10, 20, 30));
    assert_eq!(&player.rgba()[4..8], &[10, 20, 30, 255]);
    assert_eq!(player.tick(ms(20)), Ok(Tick::Idle), "no file to tick");
}

#[test]
fn raw_is_the_leds_before_the_look() {
    let _floor = fx_floor();
    // The desk scene's frame: one pixel an LED, tinted, whatever the LED
    // look draws at its scale; nothing kept until asked for.
    let mut player = Player::new(4, LOOK);
    assert!(player.raw().is_none());
    player.keep_raw(true);
    let mut rgb = vec![0u8; WIDTH * HEIGHT * 3];
    rgb[3..6].copy_from_slice(&[10, 20, 30]);
    player.show_rgb(&rgb, ms(10));
    let raw = player.raw().unwrap();
    assert_eq!(raw.len(), WIDTH * HEIGHT * 4);
    assert_eq!(&raw[4..8], &[10, 20, 30, 255]);
    assert_eq!(&raw[..4], &[0, 0, 0, 255]);
    player.set_display(Tint::Red, GlowLevel::Off);
    player.draw();
    let raw = player.raw().unwrap();
    assert_eq!(raw[5], 0, "tinted red: no green left");
    player.keep_raw(false);
    assert!(player.raw().is_none());
}

/// Synced and held for the panel to catch up, what is drawn over the
/// preview is told the position of the frame on the canvas, not the
/// panel's (a GIF's own Formula keeps step with the frame shown).
#[test]
fn over_is_told_where_the_frame_shown_is() {
    let mut p = Player::new(1, Look { flat: true, ..LOOK });
    p.load("/gifs/X/A.gif", counting_gif(), ms(0));
    p.sync_to(ms(560), 1000.0, 1.0, 1000.0);
    p.tick(ms(1000)).unwrap();
    assert_eq!(lit_in_row0(&p), 4, "550..600");
    let at = std::rc::Rc::new(std::cell::Cell::new(f64::NAN));
    let a = at.clone();
    p.set_over(Some(Box::new(move |_: &mut [u8], pos: f64| a.set(pos))));
    // 150 ms ahead: the frame is held while the panel is at 410.
    p.sync_to(ms(410), 1000.0, 1.0, 1000.0);
    p.tick(ms(1000)).unwrap();
    p.draw();
    assert_eq!(lit_in_row0(&p), 4);
    assert!((550.0..600.0).contains(&at.get()), "in the frame shown: {}", at.get());
}

#[test]
fn over_draws_on_every_tick_before_the_look() {
    // The Formula look (the web demo's, drawn with Psi): the frame handed
    // over as RGB888 and drawn as changed, on every tick (a still picture
    // too); the canvas itself is left alone; off again, the file as it is.
    let mut player = Player::new(1, Look { flat: true, ..LOOK });
    player.load("/gifs/X/A.gif", white_pixel_gif(1), ms(0));
    player.tick(ms(0)).unwrap();
    let calls = std::rc::Rc::new(std::cell::Cell::new(0));
    let n = calls.clone();
    player.set_over(Some(Box::new(move |px: &mut [u8], pos: f64| {
        assert_eq!(px.len(), WIDTH * HEIGHT * 3);
        assert!(pos >= 0.0, "where the frame is: {pos}");
        px[3..6].copy_from_slice(&[1, 2, 3]);
        n.set(n.get() + 1);
    })));
    assert_eq!(&player.rgba()[4..8], &[1, 2, 3, 255]);
    assert_eq!(
        player.tick(ms(5000)),
        Ok(Tick::Frame),
        "drawn though the file is still"
    );
    assert_eq!(calls.get(), 2);
    assert_ne!(player.canvas().get(1, 0), Rgb::new(1, 2, 3));
    player.set_over(None);
    assert_ne!(&player.rgba()[4..8], &[1, 2, 3, 255]);
    player.tick(ms(6000)).unwrap();
    assert_eq!(calls.get(), 2, "not drawn with once off");
}

#[test]
fn pause_holds_the_frame_across_a_load() {
    let mut player = Player::new(2, LOOK);
    player.set_paused(true, ms(0));
    player.load("/gifs/X/A.gif", white_pixel_gif(1), ms(0));
    assert_eq!(player.tick(ms(100)), Ok(Tick::Idle));
    player.set_paused(false, ms(200));
    assert_eq!(player.tick(ms(200)), Ok(Tick::Frame));
}

#[test]
fn a_prepared_copy_plays_like_its_gif() {
    let gif = white_pixel_gif(3);
    let mut copy = Vec::new();
    opendmd_core::gifslim::recode_gif(&gif[..], &mut copy, &opendmd_core::gifslim::PREPARED)
        .unwrap();
    let mut a = Player::new(1, Look { flat: true, ..LOOK });
    let mut b = Player::new(1, Look { flat: true, ..LOOK });
    a.load("/gifs/X/A.gif", gif, ms(0));
    b.load("/cache/X/00/A.gif", copy, ms(0));
    for t in (0..500).step_by(50) {
        assert_eq!(a.tick(ms(t)), b.tick(ms(t)));
        assert_eq!(a.rgba(), b.rgba(), "at {t} ms");
    }
}

#[test]
fn the_flat_renderer_blits_the_raw_canvas() {
    let scale = 10;
    let mut player = Player::new(scale, Look { flat: true, ..LOOK });
    player.load("/gifs/X/SNES_Plok_08.gif", white_pixel_gif(1), ms(0));
    player.tick(ms(0)).unwrap();
    let w = WIDTH * scale;
    let corner = ((2 * scale) * w + 4 * scale) * 4;
    assert_eq!(&player.rgba()[corner..corner + 3], &[255, 255, 255]);
    assert_eq!(player.canvas().get(4, 2), Rgb::new(255, 255, 255));
}

#[test]
fn bucket_for_is_the_pack_rule() {
    assert_eq!(bucket_for("MD_Sonic3_spritefox11.gif"), "8f");
    assert_eq!(bucket_for("SNES_Plok_08.gif"), "68");
    assert_eq!(
        cache_path_for("/gifs/Spectrum_Slide/Exolon2.gif").as_deref(),
        Some("/cache/Spectrum_Slide/c8/Exolon2.gif")
    );
    assert_eq!(cache_path_for("/cache/X/00/A.gif"), None);
    assert_eq!(cache_path_for("/gifs/X/A.png"), None);
}

#[test]
fn normalize_title_is_the_cores() {
    assert_eq!(
        normalize_title("Donkey Kong-Country 2!"),
        "donkeykongcountry2"
    );
}

// --- The JS-value exports: wasm only --------------------------------------

#[cfg(target_arch = "wasm32")]
mod js {
    use super::*;
    use wasm_bindgen_test::wasm_bindgen_test as test;

    fn s(v: &JsValue, k: &str) -> JsValue {
        get(v, k)
    }

    #[test]
    fn parse_path_returns_the_entry_as_an_object() {
        let e = parse_path("/gifs/Consoles/HALLOWEEN_ARCADE_GoldenAxe_16.gif");
        assert_eq!(s(&e, "category").as_string().as_deref(), Some("Consoles"));
        assert_eq!(s(&e, "platform").as_string().as_deref(), Some("ARCADE"));
        assert_eq!(s(&e, "title").as_string().as_deref(), Some("GoldenAxe"));
        assert_eq!(s(&e, "variant").as_f64(), Some(16.0));
        let flags = Array::from(&s(&e, "flags"));
        assert_eq!(flags.get(0).as_string().as_deref(), Some("HALLOWEEN"));
        // Absent fields are null, not missing.
        let e = parse_path("/gifs/Other/THE_End.gif");
        assert!(s(&e, "platform").is_null());
        assert!(s(&e, "variant").is_null());
        // A prepared copy has its GIF's tags, bucket skipped.
        let e = parse_path("/cache/NEW 2021/68/SNES_Plok_08.gif");
        assert_eq!(s(&e, "category").as_string().as_deref(), Some("NEW 2021"));
        assert_eq!(s(&e, "platform").as_string().as_deref(), Some("SNES"));
        assert_eq!(
            parse_manifest("/gifs/A/MD_X.gif\n\n/gifs/B/SNES_Y.gif\n").length(),
            2
        );
    }

    #[test]
    fn filter_manifest_takes_json() {
        let text = "/gifs/Consoles/SNES_Plok_08.gif\n/gifs/Consoles/MD_Sonic3_spritefox11.gif\n/gifs/Arcade/ARCADE_Pac-Man_01.gif\n";
        let got = filter_manifest(text, r#"{"platforms":["MD","SNES"]}"#).unwrap();
        assert_eq!(got.length(), 2);
        let got = filter_manifest(text, r#"{"platforms":"arcade","title":"pac man"}"#).unwrap();
        assert_eq!(got.length(), 1);
        assert_eq!(
            got.get(0).as_string().as_deref(),
            Some("/gifs/Arcade/ARCADE_Pac-Man_01.gif")
        );
        let all = filter_manifest(text, "").unwrap();
        assert_eq!(all.length(), 3);
        let shuffled = filter_manifest(text, r#"{"shuffle":true,"seed":3,"limit":2}"#).unwrap();
        assert_eq!(shuffled.length(), 2);
        assert!(filter_manifest(text, "{nope").is_err());
    }

    #[test]
    fn overrides_round_trip_through_js_objects() {
        let text = "/gifs/Consoles/SNES_Plok_08.gif\tw=3\n\
                    /gifs/NEW 2021/X.gif\tw=0\n\
                    /gifs/A/Y.gif\tdwell=45\tloops=3\n\
                    /gifs/A/Z.gif\tw=0.5\tdwell=2x\n";
        let list = parse_overrides(text);
        assert_eq!(list.length(), 4);
        let fav = list.get(0);
        assert_eq!(s(&fav, "w").as_f64(), Some(3.0));
        assert!(s(&fav, "dwell").is_undefined());
        assert_eq!(s(&list.get(1), "w").as_f64(), Some(0.0));
        assert_eq!(s(&list.get(2), "dwell").as_f64(), Some(45.0));
        assert_eq!(s(&list.get(2), "loops").as_f64(), Some(3.0));
        assert_eq!(s(&list.get(3), "dwell_x").as_f64(), Some(2.0));
        assert_eq!(render_overrides(list.clone()), text);
        // Nothing valid to say: dropped. Out of range: dropped.
        let o = Object::new();
        set(&o, "path", "/gifs/A/W.gif");
        list.push(&o);
        let bad = Object::new();
        set(&bad, "path", "/gifs/A/V.gif");
        set(&bad, "loops", 0);
        list.push(&bad);
        assert_eq!(render_overrides(list), text);
    }
}

#[test]
fn a_virtual_file_plays_with_no_bytes_and_the_panel_look_applies() {
    let _floor = fx_floor();
    // Flat at scale 1: the RGBA is the canvas as the panel shows it.
    let mut p = Player::new(1, Look { flat: true, ..LOOK });
    p.set_transition(Transition::new(
        opendmd_core::compositor::Kind::None,
        ms(400),
    ));
    p.load("@card:Hi|", Vec::new(), ms(0));
    assert_eq!(p.tick(ms(0)).unwrap(), Tick::Frame);
    let lit = |p: &Player| {
        p.rgba()
            .chunks(4)
            .filter(|c| c[0] != 0 || c[1] != 0 || c[2] != 0)
            .count()
    };
    let n = lit(&p);
    assert!(n > 10, "{n} lit");
    // Amber: every lit pixel is the tint's hue.
    p.set_display(
        opendmd_core::look::Look::Amber,
        opendmd_core::look::GlowLevel::Off,
    );
    let px: Vec<&[u8]> = p.rgba().chunks(4).filter(|c| c[0] != 0).collect();
    assert_eq!(px.len(), n);
    assert!(px.iter().all(|c| c[0] > c[1] && c[1] > c[2]));
    // Glow: going to a blank file, the text fades rather than vanishing,
    // and has gone within 110 ms (short).
    p.set_display(
        opendmd_core::look::Look::Colour,
        opendmd_core::look::GlowLevel::Short,
    );
    p.load("@card:|", Vec::new(), ms(1000));
    assert_eq!(p.tick(ms(1000)).unwrap(), Tick::Frame);
    assert_eq!(lit(&p), n, "held on the first frame");
    let mut t = 1000;
    while lit(&p) > 0 {
        t += 10;
        assert!(t <= 1120, "still lit at {t} ms");
        p.tick(ms(t)).unwrap();
    }
    assert!(t >= 1060);
}

/// `frames` frames of `delay_cs` centiseconds each, a pixel moving.
fn timed_gif(frames: usize, delay_cs: u16) -> Vec<u8> {
    let mut out = Vec::new();
    {
        let mut enc = Encoder::new(&mut out, WIDTH as u16, HEIGHT as u16, &[]).unwrap();
        enc.set_repeat(Repeat::Infinite).unwrap();
        for i in 0..frames {
            let mut f = Frame {
                left: i as u16,
                width: 1,
                height: 1,
                buffer: Cow::Owned(vec![1u8]),
                dispose: DisposalMethod::Background,
                delay: delay_cs,
                ..Default::default()
            };
            f.palette = Some(vec![0, 0, 0, 255, 255, 255]);
            enc.write_frame(&f).unwrap();
        }
    }
    out
}

/// The page's ticks: `hz` with every `drop`th missing (0: none), and from
/// `stall.0` for `stall.1` one a second (a tab in the background).
fn page_clock(hz: f64, drop: u64, stall: (f64, f64), until_ms: f64) -> Vec<f64> {
    let mut out = Vec::new();
    let (mut t, mut i) = (0.0, 0u64);
    while t < until_ms {
        i += 1;
        // (rAF's timestamps jitter a little: ±0.2 ms.)
        let jitter = ((i * 7919) % 5) as f64 * 0.1 - 0.2;
        if t >= stall.0 && t < stall.0 + stall.1 {
            t += 1000.0;
        } else {
            t += 1000.0 / hz;
        }
        if drop == 0 || i % drop != 0 {
            out.push((t + jitter).max(0.0));
        }
    }
    out
}

/// Plays a 10-frame GIF of `cs` centiseconds a frame on `ticks`; returns
/// (page time, the preview's position) after each tick.
fn play_on(cs: u16, ticks: &[f64]) -> Vec<(f64, f64)> {
    let mut p = Player::new(1, Look { flat: true, ..LOOK });
    p.load("/gifs/Consoles/NES_Timing_01.gif", timed_gif(10, cs), ms(0));
    let mut out = Vec::new();
    for &t in ticks {
        let at = Duration::from_secs_f64(t / 1000.0);
        p.tick(at).unwrap();
        out.push((t, p.position_at(t).unwrap()));
    }
    out
}

/// Content over wall time between page times `from` and `to`.
fn speed_of(run: &[(f64, f64)], from: f64, to: f64) -> f64 {
    let a = run.iter().find(|r| r.0 >= from).unwrap();
    let b = run.iter().rev().find(|r| r.0 <= to).unwrap();
    (b.1 - a.1) / (b.0 - a.0)
}

/// The content never gets further ahead of the page's clock than a frame
/// and a tick: nothing is caught up in a burst.
fn assert_no_burst(run: &[(f64, f64)], delay: f64, tick: f64, what: &str) {
    let mut lead_min = f64::MAX;
    for &(t, pos) in run {
        let lead = pos - t;
        assert!(lead - lead_min <= delay + tick + 0.5, "{what}: {lead_min} -> {lead} at {t} ms");
        lead_min = lead_min.min(lead);
    }
}

#[test]
fn a_gif_keeps_its_speed_whatever_the_page_refresh() {
    for cs in [2u16, 3, 4, 7, 10] {
        let delay = f64::from(cs) * 10.0;
        let until = delay * 10.0 * 30.0;
        for (hz, drop, what) in [
            (60.0, 0, "60 Hz"),
            (30.0, 0, "30 Hz"),
            (50.0, 0, "50 Hz"),
            (120.0, 0, "120 Hz"),
            (144.0, 0, "144 Hz"),
            (60.0, 23, "60 Hz, a frame in 23 missed"),
            (30.0, 7, "30 Hz, a frame in 7 missed"),
        ] {
            let run = play_on(cs, &page_clock(hz, drop, (f64::MAX, 0.0), until));
            let s = speed_of(&run, 500.0, until);
            eprintln!("{:>3} ms frames, {what:<28} speed {s:.4} ({:+.2} %)", cs * 10, (s - 1.0) * 100.0);
            assert!((s - 1.0).abs() < 0.005, "{} ms frames at {what}: speed {s:.4}", cs * 10);
            assert_no_burst(&run, delay, 2000.0 / hz, what);
        }
    }
}

#[test]
fn a_gif_in_a_background_tab_is_not_caught_up_after() {
    for cs in [2u16, 4, 10] {
        let delay = f64::from(cs) * 10.0;
        let (from, for_) = (2000.0, 10_000.0);
        let until = from + for_ + delay * 10.0 * 20.0;
        let run = play_on(cs, &page_clock(60.0, 0, (from, for_), until));
        // A frame a second while hidden, then its speed again from the
        // next tick: no burst of the frames the second skipped.
        assert_no_burst(&run, delay, 1000.0, "throttled");
        let back: Vec<_> = run.iter().copied().filter(|r| r.0 >= from + for_).collect();
        assert_no_burst(&back, delay, 17.0, "back");
        let s = speed_of(&run, from + for_ + 100.0, until);
        assert!((s - 1.0).abs() < 0.005, "{} ms frames after the throttle: speed {s:.4}", cs * 10);
    }
}

#[test]
fn only_a_gif_catches_up_its_frames() {
    use crate::player::catches_up;
    for p in ["/gifs/Consoles/NES_A_01.gif", "/cache/ab/cd.gif"] {
        assert!(catches_up(p), "{p}");
    }
    for p in ["@formula:starfield", "@formula?src=x", "@boot?v=1", "@card:A|B", "/formulas/x.psi", "/formulas/x.psi?a=1"] {
        assert!(!catches_up(p), "{p}");
    }
    // A virtual file (the boot animation, drawn live like a Formula) at
    // 30 Hz, with a 90 ms hitch: one engine frame a tick, never a run of
    // them — its position moves a frame at most from one tick to the next.
    // (No glow: 10 ms frames, held so no other test changes them meanwhile.)
    let _floor = fx_floor();
    opendmd_core::fx::set_frame_floor(0);
    let delay = opendmd_core::boot::frame_delay().as_secs_f64() * 1000.0;
    assert_eq!(delay, 10.0);
    let mut p = Player::new(1, Look { flat: true, ..LOOK });
    p.load("@boot?v=1", Vec::new(), ms(0));
    let (mut t, mut last, mut most) = (0.0, 0.0, 0.0f64);
    for i in 0..60 {
        t += if i == 30 { 90.0 } else { 1000.0 / 30.0 };
        p.tick(Duration::from_secs_f64(t / 1000.0)).unwrap();
        let pos = p.position_at(t).unwrap();
        most = most.max(pos - last);
        last = pos;
    }
    assert!(last > 0.0 && most <= delay + 0.01, "a tick moved {most} ms ({delay} ms frames)");
}
