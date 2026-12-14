//! A small GIF reader for `psi check --over G.gif`: each frame as the panel
//! shows it (128 × 32 RGB, the frames laid one over the other by their
//! disposal, a transparent pixel showing what is under it) with its delay
//! by the player's rules (0 → 100 ms, else at least 20 ms). No
//! dependencies, like the rest of `psi`: LZW, palettes, interlace and
//! disposal, nothing else (no extensions but the Graphic Control one).

use opendmd_psi::{H, W};

/// A GIF's frames: each the picture on screen (RGB, `W * H * 3`) and how
/// long it stays (ms).
pub struct Gif {
    pub frames: Vec<(Vec<u8>, u32)>,
}

impl Gif {
    /// Its loop's length (ms).
    pub fn loop_ms(&self) -> u64 {
        self.frames.iter().map(|f| u64::from(f.1)).sum()
    }

    /// Where position `ms` (from frame 0, counted on across loops) is:
    /// `(frame, its start in the loop, loops before)`.
    pub fn at(&self, ms: u64) -> (usize, u64, u64) {
        let lp = self.loop_ms().max(1);
        let (laps, mut rest) = (ms / lp, ms % lp);
        let mut start = 0;
        for (k, f) in self.frames.iter().enumerate() {
            if rest < u64::from(f.1) {
                return (k, start, laps);
            }
            rest -= u64::from(f.1);
            start += u64::from(f.1);
        }
        (self.frames.len() - 1, start, laps)
    }
}

pub fn read(b: &[u8]) -> Result<Gif, String> {
    if b.len() < 13 || &b[..3] != b"GIF" {
        return Err("not a GIF".into());
    }
    let sw = u16::from_le_bytes([b[6], b[7]]) as usize;
    let sh = u16::from_le_bytes([b[8], b[9]]) as usize;
    if (sw, sh) != (W, H) {
        return Err(format!("{sw} × {sh}: the panel's GIFs are {W} × {H}"));
    }
    let flags = b[10];
    let mut i = 13;
    let global = if flags & 0x80 != 0 {
        let n = 3 * (2usize << (flags & 7));
        let p = b.get(i..i + n).ok_or("cut short in its palette")?.to_vec();
        i += n;
        p
    } else {
        Vec::new()
    };
    // The screen (None: transparent, nothing drawn), and the frame's control.
    let mut screen: Vec<Option<[u8; 3]>> = vec![None; W * H];
    let (mut delay, mut transparent, mut disposal) = (0u32, None::<u8>, 0u8);
    let mut frames = Vec::new();
    let byte = |i: usize| b.get(i).copied().ok_or_else(|| "cut short".to_string());
    loop {
        match byte(i)? {
            0x3B => break,
            0x21 => {
                let label = byte(i + 1)?;
                i += 2;
                if label == 0xF9 && byte(i)? >= 4 {
                    let pf = byte(i + 1)?;
                    delay = u32::from(u16::from_le_bytes([byte(i + 2)?, byte(i + 3)?])) * 10;
                    transparent = (pf & 1 != 0).then_some(byte(i + 4)?);
                    disposal = (pf >> 2) & 7;
                }
                i = skip(b, i)?;
            }
            0x2C => {
                let d = b.get(i + 1..i + 10).ok_or("cut short in a frame's header")?;
                let (fx, fy) = (u16::from_le_bytes([d[0], d[1]]) as usize, u16::from_le_bytes([d[2], d[3]]) as usize);
                let (fw, fh) = (u16::from_le_bytes([d[4], d[5]]) as usize, u16::from_le_bytes([d[6], d[7]]) as usize);
                let lf = d[8];
                i += 10;
                let local = if lf & 0x80 != 0 {
                    let n = 3 * (2usize << (lf & 7));
                    let p = b.get(i..i + n).ok_or("cut short in a palette")?.to_vec();
                    i += n;
                    Some(p)
                } else {
                    None
                };
                let pal = local.as_deref().unwrap_or(&global);
                let min = byte(i)?;
                i += 1;
                let mut data = Vec::new();
                loop {
                    let n = byte(i)? as usize;
                    i += 1;
                    if n == 0 {
                        break;
                    }
                    data.extend_from_slice(b.get(i..i + n).ok_or("cut short in a frame")?);
                    i += n;
                }
                let idx = lzw(&data, min, fw * fh)?;
                let before = (disposal == 3).then(|| screen.clone());
                let rows: Vec<usize> = if lf & 0x40 != 0 {
                    [(0, 8), (4, 8), (2, 4), (1, 2)]
                        .iter()
                        .flat_map(|&(s, st)| (s..fh).step_by(st))
                        .collect()
                } else {
                    (0..fh).collect()
                };
                for (r, &y) in rows.iter().enumerate() {
                    for x in 0..fw {
                        let Some(&c) = idx.get(r * fw + x) else { continue };
                        let (px, py) = (fx + x, fy + y);
                        if Some(c) == transparent || px >= W || py >= H {
                            continue;
                        }
                        let k = c as usize * 3;
                        if let Some(rgb) = pal.get(k..k + 3) {
                            screen[py * W + px] = Some([rgb[0], rgb[1], rgb[2]]);
                        }
                    }
                }
                let mut rgb = vec![0u8; W * H * 3];
                for (k, p) in screen.iter().enumerate() {
                    rgb[k * 3..k * 3 + 3].copy_from_slice(&p.unwrap_or([0, 0, 0]));
                }
                frames.push((rgb, if delay == 0 { 100 } else { delay.max(20) }));
                match disposal {
                    2 => {
                        for y in fy..(fy + fh).min(H) {
                            for x in fx..(fx + fw).min(W) {
                                screen[y * W + x] = None;
                            }
                        }
                    }
                    3 => screen = before.unwrap_or(screen),
                    _ => {}
                }
                (delay, transparent, disposal) = (0, None, 0);
            }
            other => return Err(format!("an unknown block 0x{other:02x}")),
        }
    }
    if frames.is_empty() {
        return Err("no frames".into());
    }
    Ok(Gif { frames })
}

/// Past a run of sub-blocks starting at `i`.
fn skip(b: &[u8], mut i: usize) -> Result<usize, String> {
    loop {
        let n = *b.get(i).ok_or("cut short")? as usize;
        i += 1 + n;
        if n == 0 {
            return Ok(i);
        }
    }
}

/// GIF's LZW: `min` the starting code size, at most `want` indices.
fn lzw(data: &[u8], min: u8, want: usize) -> Result<Vec<u8>, String> {
    if !(1..=11).contains(&min) {
        return Err(format!("an LZW code size of {min}"));
    }
    let clear = 1usize << min;
    let end = clear + 1;
    let mut prefix = vec![0u16; 4096];
    let mut suffix = vec![0u8; 4096];
    let mut first = vec![0u8; 4096];
    for c in 0..clear {
        suffix[c] = c as u8;
        first[c] = c as u8;
    }
    let (mut size, mut next) = (min as u32 + 1, end + 1);
    let mut old: Option<usize> = None;
    let mut out = Vec::with_capacity(want);
    let mut stack = Vec::with_capacity(4096);
    let (mut acc, mut bits) = (0u32, 0u32);
    for &byte in data {
        acc |= u32::from(byte) << bits;
        bits += 8;
        while bits >= size {
            let code = (acc & ((1 << size) - 1)) as usize;
            acc >>= size;
            bits -= size;
            if code == clear {
                size = min as u32 + 1;
                next = end + 1;
                old = None;
                continue;
            }
            if code == end {
                return Ok(out);
            }
            let Some(prev) = old else {
                if code >= clear {
                    return Err("a bad first LZW code".into());
                }
                out.push(code as u8);
                old = Some(code);
                continue;
            };
            let known = code < next;
            if code > next {
                return Err("a bad LZW code".into());
            }
            let mut c = if known { code } else { prev };
            stack.clear();
            if !known {
                stack.push(first[prev]);
            }
            while c >= clear {
                stack.push(suffix[c]);
                c = prefix[c] as usize;
            }
            stack.push(c as u8);
            let head = c as u8;
            out.extend(stack.iter().rev());
            if next < 4096 {
                prefix[next] = prev as u16;
                suffix[next] = head;
                first[next] = first[prev];
                next += 1;
                if next == 1 << size && size < 12 {
                    size += 1;
                }
            }
            old = Some(code);
            if out.len() >= want {
                out.truncate(want);
                return Ok(out);
            }
        }
    }
    Ok(out)
}
