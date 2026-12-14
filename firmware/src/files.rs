//! Serving and receiving files on the shared card.
//!
//! The card is shared between the player (main task, CPU1) and the HTTP server
//! (the stream task, CPU0, which sends files and listings and receives
//! uploads; the httpd task, CPU0, for the rest). FATFS itself is reentrant, so that is allowed, but the
//! rules that keep the display honest live here:
//!
//! - Everything moves in [`config::IO_CHUNK`] pieces with a `yield_now()`
//!   between them, so the FAT lock is never held across a long transfer and the
//!   player's next `open`/`read` is at most one chunk behind.
//! - An upload is streamed to `<dest>.part` and renamed into place, so a file
//!   the player might open is never half-written. FAT has no atomic replace, so
//!   the old file is removed first — which is exactly why a manifest swap is
//!   not done here but handed to the main task (see [`crate::state::Command`]).
//! - `..` is rejected rather than normalised, and paths are percent-decoded
//!   before that check, not after.

use anyhow::{bail, Result};
use std::fs;
use std::io::{Read, Write};
use std::path::Path;
use std::thread;
use std::time::Duration;

use crate::config;
use crate::httpd::{json_string, BodyError, Req, Respond, Upload, UploadAborted};
use crate::probe;
use crate::state::free_heap;

/// Refuse to start a transfer that the player cannot afford.
///
/// Returns `Ok(false)` having already sent a 503 (`Retry-After: 2`, before
/// any body) if the heap is below [`config::STREAM_START_HEAP`] — the
/// reserve plus one transfer's worth. Checked when a request arrives and
/// again when the stream task starts it: a response that begins has room to
/// finish, and one that would not is refused whole rather than cut short.
pub fn affordable(req: &mut Req) -> Result<bool> {
    // Queued transfers run one after another: none counts against another
    // (`transfers: 0`); the block is the chunk buffer's.
    let free = free_heap();
    let largest = crate::state::largest_free_block() as u32;
    let heap = opendmd_core::admit::Heap {
        free,
        largest,
        transfers: 0,
    };
    let ask = opendmd_core::admit::Ask::transfer(config::IO_CHUNK as u32);
    let Err(r) = opendmd_core::admit::admit(ask, heap) else {
        return Ok(true);
    };
    // The formula look gives way (`opendmd_core::heap_hold`).
    crate::stream::note_refused();
    log::warn!(
        "refusing {}: {} ({free} B free, largest block {largest} B; a response needs {} B to start)",
        req.path(),
        r.why(),
        config::STREAM_START_HEAP
    );
    req.header("Retry-After", "2")?;
    req.error(
        503,
        "503 Service Unavailable",
        "the display is short of memory right now; retry shortly",
    )?;
    Ok(false)
}

/// A zeroed [`config::IO_CHUNK`] buffer, or `None` if the heap has no block
/// that size. `vec![0; n]` would abort the board instead: seen with a GIF
/// just opened (13 KB free, the largest block 1.6 KB) as an upload began.
pub fn chunk_buffer() -> Option<Vec<u8>> {
    let mut buf = Vec::new();
    buf.try_reserve_exact(config::IO_CHUNK).ok()?;
    buf.resize(config::IO_CHUNK, 0);
    Some(buf)
}

/// Wait between chunks while the heap is below the player's reserve.
///
/// Gives up after [`config::HEAP_WAIT`] so a wedged transfer cannot hold a
/// socket forever. The error cuts the response short; the request wrapper
/// logs that with the path, the bytes sent of the total and the free heap,
/// and counts it (`httpd::streams_aborted`). Every streamed responder calls
/// this between chunks, and uploads between writes.
pub fn wait_for_heap() -> Result<()> {
    let deadline = std::time::Instant::now() + config::HEAP_WAIT;
    while free_heap() < config::HEAP_RESERVE {
        if std::time::Instant::now() >= deadline {
            bail!(
                "the heap stayed under the {} B reserve for {} s",
                config::HEAP_RESERVE,
                config::HEAP_WAIT.as_secs()
            );
        }
        thread::sleep(Duration::from_millis(20));
    }
    Ok(())
}

/// Map a card-absolute request path onto the filesystem, refusing anything
/// that tries to leave `root`.
///
/// `rel` is the already-percent-decoded path fragment.
pub fn card_path(root: &str, rel: &str) -> Option<String> {
    let rel = rel.trim_start_matches('/');
    if rel.contains('\0') || rel.contains('\\') {
        return None;
    }
    // One spelling per file (`fatread::OpenSet` compares paths): no `..`,
    // no empty or `.` component (`gifs//x.gif`), none ending in a dot or a
    // space (FatFs drops those). A trailing `/` (a directory) is allowed.
    let body = rel.trim_end_matches('/');
    for component in body.split('/') {
        if body.is_empty() {
            break;
        }
        if component == ".." || component == "." || component.is_empty() || component.ends_with('.') || component.ends_with(' ') {
            return None;
        }
    }
    if rel.is_empty() {
        Some(root.to_string())
    } else {
        Some(format!("{root}/{rel}"))
    }
}

/// Why a write's path was refused ([`card_path_for_write`]).
pub const BAD_WRITE_PATH: &str = "path not allowed: it must stay on the card, with no empty, '.' or '..' part, none ending in a dot or a space, and no 8.3 short name (NAME~1.GIF): use the file's long name";

/// [`card_path`] for a write (PUT, DELETE, move, forget): an 8.3 alias
/// component (`NES_MA~1.GIF`) is refused too. It names a file whose long
/// name is something else, so the prepared copy worked out from it, and
/// the player's open files compared with it (`fatidx::holds`), would be
/// the wrong ones. Reads by path take it as FatFs does.
pub fn card_path_for_write(root: &str, rel: &str) -> Option<String> {
    let p = card_path(root, rel)?;
    opendmd_core::fatread::is_canonical(rel.trim_end_matches('/')).then_some(p)
}

/// Content type by extension. Everything the web app ships (served from the
/// www pack, `www.rs`, by its logical name), plus the card's own files;
/// anything unknown is an octet stream rather than a guess.
pub fn mime_for(path: &str) -> &'static str {
    // Root manifests have whatever extension their owner chose
    // (`filelist.hall`, `filelist.xmas`); they are all text.
    if is_root_manifest_name(path) {
        return "text/plain; charset=utf-8";
    }
    let ext = Path::new(path)
        .extension()
        .and_then(|e| e.to_str())
        .unwrap_or("")
        .to_ascii_lowercase();
    match ext.as_str() {
        "html" | "htm" => "text/html; charset=utf-8",
        "js" | "mjs" => "text/javascript; charset=utf-8",
        "wasm" => "application/wasm",
        "css" => "text/css; charset=utf-8",
        "json" | "map" => "application/json",
        "png" => "image/png",
        "gif" => "image/gif",
        "jpg" | "jpeg" => "image/jpeg",
        "svg" => "image/svg+xml",
        "woff2" => "font/woff2",
        "ico" => "image/x-icon",
        "txt" | "meta" => "text/plain; charset=utf-8",
        _ => "application/octet-stream",
    }
}

/// Cache policy for a card file, by path. (The web app is not on the card:
/// `www::serve` sends every one of its files `no-cache` with an ETag, see
/// [`crate::www::not_modified`].)
pub fn cache_for(path: &str) -> &'static str {
    // A manifest is replaced in place by the install path; never let a
    // browser keep an old copy for an hour.
    if is_root_manifest_name(path) {
        return "no-cache";
    }
    match Path::new(path)
        .extension()
        .and_then(|e| e.to_str())
        .unwrap_or("")
    {
        "html" | "htm" | "js" | "mjs" | "json" | "meta" | "txt" => "no-cache",
        _ => "max-age=3600",
    }
}

/// Send a file from the card, [`config::IO_CHUNK`] at a time, with a
/// `Content-Length` (its size from `fstat`): a body cut short is visible to
/// the client as such, and always logged here (see [`wait_for_heap`]).
///
/// Returns false if no file is there, leaving the response untouched so the
/// caller can 404 or fall through. (The web app is not on the card: it is
/// served from flash by `www.rs`.)
///
/// **Every path lookup is a linear scan of the FAT directory** — ~0.65 ms per
/// 512 B directory sector, 330-550 ms in the 3,781-entry `gifs/Consoles` —
/// and it holds the FATFS lock the player needs for its own reads. So the
/// file is opened straight away (one scan) and sized with `fstat` on the open
/// handle (no scan), never `stat`ed first: one scan per request, where it
/// used to be three.
pub fn serve(req: &mut Req, path: &str) -> Result<bool> {
    let t_all = probe::http_stamp();
    let t = probe::http_stamp();
    let (mut file, actual) = match crate::fatidx::open(path) {
        Ok(f) => (f, path),
        Err(e) => {
            // A card error counts towards the card's health (`sdhealth`);
            // it is still answered as a miss, as before.
            crate::sdhealth::open_failed(crate::sdhealth::Kind::Serve, path, &e);
            probe::http_log("open-miss", t_all, path);
            return Ok(false);
        }
    };
    crate::sdhealth::opened(path);
    let open_us = probe::elapsed_us(t);
    // `fstat` on the handle: FATFS answers it from the open file object.
    let Some(total) = file
        .metadata()
        .ok()
        .filter(|m| m.is_file())
        .map(|m| m.len())
    else {
        return Ok(false);
    };
    if probe::HTTP_LOG {
        probe::http_log("open", t_all, &format!("(open={open_us}) {actual}"));
    }
    // The queue may have held this a while: is there still room to start?
    if !affordable(req)? {
        return Ok(true);
    }
    let Some(mut buf) = chunk_buffer() else {
        log::warn!("refusing {path}: no {} B block free", config::IO_CHUNK);
        req.header("Retry-After", "2")?;
        req.error(
            503,
            "503 Service Unavailable",
            "the display is short of memory right now; retry shortly",
        )?;
        return Ok(true);
    };
    let (mut reads, mut rd_tot, mut rd_max) = (0u32, 0u32, 0u32);
    req.header("Cache-Control", cache_for(path))?;
    // Inert bytes, never a page of the panel's (docs/api.md "Security"): an
    // image as itself, anything else a download in a sandbox.
    let media = opendmd_core::access::card_media_type(path);
    req.card_headers(media.is_some())?;
    req.begin_sized("200 OK", media.unwrap_or("application/octet-stream"), total)?;

    let mut left = total;
    while left > 0 {
        let t = probe::http_stamp();
        let want = (left as usize).min(buf.len());
        let n = match file.read(&mut buf[..want]) {
            Ok(n) => n,
            Err(e) => {
                // Proven (the card, not the file) once this file has read.
                crate::sdhealth::read_failed(crate::sdhealth::Kind::Serve, left < total, path, &e);
                return Err(e.into());
            }
        };
        if probe::HTTP_LOG {
            let us = probe::elapsed_us(t);
            reads += 1;
            rd_tot += us;
            rd_max = rd_max.max(us);
        }
        if n == 0 {
            bail!("the file ended early (it was {total} B when opened)");
        }
        req.chunk(&buf[..n])?;
        left -= n as u64;
        if left == 0 {
            break;
        }
        // Hand the scheduler a turn between chunks: the player is on the other
        // core but it shares the FAT lock and the SPI bus with us. And if the
        // heap has fallen into the player's reserve, stop until it recovers.
        thread::yield_now();
        wait_for_heap()?;
    }
    if probe::HTTP_LOG {
        probe::http_log(
            "served",
            t_all,
            &format!("(reads={reads} rd_tot={rd_tot} rd_max={rd_max}) {actual}"),
        );
    }
    Ok(true)
}

/// Stream a directory listing as JSON.
///
/// Streamed rather than built, because `/gifs/Consoles` on the stock card has
/// 3,781 entries and the assembled string would be ~200 KB against a heap with
/// under 20 KB free while playing. The buffer is flushed every few KB and the
/// task yields as it goes.
///
/// **Sizes are opt-in (`?sizes=1`) and this is not a stylistic choice.** The
/// directory flag comes free from `readdir`'s `d_type`, but a size means
/// `stat`, and FAT's `f_stat` re-walks the directory from its first entry every
/// time: listing that same directory with sizes is quadratic and took **108 s**
/// on a test panel, against well under a second without. Worse, it is 3,781
/// directory scans over the same SPI bus the player is reading GIFs through —
/// measured, it starved the display loop into an out-of-memory abort. Without
/// sizes, `"size"` is `null`.
pub fn stream_dir_json(req: &mut Req, card_dir: &str, fs_dir: &str, sizes: bool) -> Result<()> {
    let t_all = probe::http_stamp();
    let opened = fs::read_dir(fs_dir);
    probe::http_log("opendir", t_all, fs_dir);
    let mut rd_max = 0u32;
    let entries = match opened {
        Ok(e) => e,
        Err(e) => {
            req.not_found(&format!("{card_dir}: {e}"))?;
            return Ok(());
        }
    };

    req.header("Cache-Control", "no-cache")?;
    req.begin_chunked("200 OK", "application/json")?;

    let mut out = String::with_capacity(4096);
    out.push_str(&format!(r#"{{"dir":{},"entries":["#, json_string(card_dir)));
    let mut first = true;
    let mut count: usize = 0;

    let mut entries = entries;
    loop {
        let t = probe::http_stamp();
        let next = entries.next();
        if probe::HTTP_LOG {
            rd_max = rd_max.max(probe::elapsed_us(t));
        }
        let Some(next) = next else { break };
        let Ok(entry) = next else { continue };
        let name = entry.file_name().to_string_lossy().into_owned();
        // `file_type` reads `d_type` straight out of the dirent; `metadata`
        // would be a fresh `stat` per entry. See the note above.
        let is_dir = entry.file_type().map(|t| t.is_dir()).unwrap_or(false);
        let size = if sizes {
            entry
                .metadata()
                .map(|m| m.len().to_string())
                .unwrap_or_else(|_| "null".into())
        } else {
            "null".to_string()
        };
        if !first {
            out.push(',');
        }
        first = false;
        out.push_str(&format!(
            r#"{{"name":{},"size":{size},"dir":{is_dir}}}"#,
            json_string(&name),
        ));

        count += 1;
        if out.len() >= 2048 {
            req.chunk(out.as_bytes())?;
            out.clear();
            thread::yield_now();
            wait_for_heap()?;
        }
        if count.is_multiple_of(64) {
            thread::yield_now();
        }
    }

    out.push_str(&format!(r#"],"count":{count},"sizes":{sizes}}}"#));
    req.chunk(out.as_bytes())?;
    req.finish()?;
    if probe::HTTP_LOG {
        probe::http_log(
            "listing",
            t_all,
            &format!("(entries={count} readdir_max={rd_max} sizes={sizes}) {fs_dir}"),
        );
    }
    Ok(())
}

/// Stream a request body to `dest`, via a temp file in the same directory.
///
/// Returns the byte count. Parent directories are created. The caller is
/// responsible for making sure the player is not reading `dest`.
pub fn receive_upload(up: &mut Upload, dest: &str) -> Result<u64> {
    let temp = format!("{dest}.part");
    stream_body_to(up, &temp)?;
    replace(&temp, dest)?;
    Ok(up.received())
}

/// The on-card playlist index that belongs to a manifest: `<manifest>.idx`.
/// Derived data, rebuilt by the main task whenever it is missing or stale.
pub fn index_path(manifest: &str) -> String {
    format!("{manifest}.idx")
}

/// Is `path` (filesystem, `/sdcard/...`) something the player could use as a
/// manifest — the card's `filelist.*` or anything in `sets/` whose name does
/// not start with a dot? Only these have an `.idx` sidecar worth looking for;
/// checking every upload would cost a directory scan per GIF, and FAT
/// directories here run to 3,781 entries. A dot-file in `sets/` (the web
/// app's `.smooth`, `.tags`, `.smart`) is a plain file: never a playlist.
pub fn is_manifest_path(path: &str) -> bool {
    if path.ends_with(".idx")
        || path.ends_with(".tmp")
        || path.ends_with(".part")
        || path.ends_with(".meta")
    {
        return false;
    }
    let p = Path::new(path);
    let in_root = p.parent().is_some_and(|d| d == Path::new(config::SD_MOUNT));
    let in_sets = p.parent().is_some_and(|d| d == Path::new(config::SETS_DIR));
    let name = p.file_name().and_then(|n| n.to_str()).unwrap_or("");
    (in_root && name.starts_with("filelist.")) || (in_sets && !name.starts_with('.'))
}

/// Is `path` (filesystem) a playlist's overrides file — `/filelist*.meta`
/// at the root or `/sets/<name>.meta`? Returns the manifest it belongs to
/// (`opendmd_core::overrides::manifest_for_meta`).
pub fn meta_manifest(path: &str) -> Option<String> {
    let p = Path::new(path);
    let name = p.file_name().and_then(|n| n.to_str()).unwrap_or("");
    let in_root = p.parent().is_some_and(|d| d == Path::new(config::SD_MOUNT));
    let in_sets = p.parent().is_some_and(|d| d == Path::new(config::SETS_DIR));
    if !name.ends_with(".meta") || !(in_sets || (in_root && name.starts_with("filelist"))) {
        return None;
    }
    opendmd_core::overrides::manifest_for_meta(path)
}

/// Remove the directory `dir` and everything under it, deepest first, for
/// at most `budget`: `(entries removed, done)`. A directory's names are
/// read [`config::RECURSIVE_DELETE_BATCH`] at a time before those are
/// removed (FATFS must not be iterating a directory while its entries go),
/// then read again until it is empty (`opendmd_core::tree`, host-tested):
/// a folder of thousands (the retired `odm/` tree's) is never held whole.
/// The task yields between entries so the player's reads get the FAT lock
/// in between. `NotFound` if `dir` is not there; `OutOfMemory` if a
/// batch's room could not be taken.
pub fn remove_tree(dir: &str, budget: std::time::Duration) -> std::io::Result<(u32, bool)> {
    let until = std::time::Instant::now() + budget;
    opendmd_core::tree::remove_tree(
        &mut opendmd_core::tree::StdFs,
        dir,
        config::RECURSIVE_DELETE_BATCH,
        &mut || std::time::Instant::now() >= until,
        &mut || std::thread::yield_now(),
    )
}

/// Is filesystem path `path` inside directory `dir` (case-insensitively, as
/// FAT compares)?
pub fn under(path: &str, dir: &str) -> bool {
    path.len() > dir.len()
        && path.as_bytes()[dir.len()] == b'/'
        && path
            .get(..dir.len())
            .is_some_and(|p| p.eq_ignore_ascii_case(dir))
}

/// Do two filesystem paths name the same file on the card? FAT compares
/// names case-insensitively, so `/sets/A.TXT` *is* `/sets/a.txt`: a guard
/// that compares with `==` can be walked around by changing the case.
pub fn same_card_path(a: &str, b: &str) -> bool {
    a.eq_ignore_ascii_case(b)
}

/// Does this path's file name look like a root manifest (`filelist.*`, but not
/// its `.idx` or a temp file)? Name only; where it lives is the caller's check.
fn is_root_manifest_name(path: &str) -> bool {
    let name = path.rsplit('/').next().unwrap_or(path);
    name.starts_with("filelist.")
        && !name.ends_with(".idx")
        && !name.ends_with(".tmp")
        && !name.ends_with(".part")
}

/// Delete the `.idx` beside a manifest that is about to be replaced or removed.
///
/// The index header's staleness check (manifest length + filter fingerprint)
/// would catch most replacements on its own, but not a new manifest of exactly
/// the same length, and not a crash between two writes. So the order is fixed:
/// **delete the index first, then write the manifest.** A crash in between
/// leaves an old manifest with no index, which just costs a rebuild; the other
/// order could leave a new manifest beside an index of the old one. A missing
/// index is not an error.
pub fn remove_index_beside(manifest: &str) -> Result<()> {
    let idx = index_path(manifest);
    match fs::remove_file(&idx) {
        Ok(()) => {
            log::info!("removed stale {idx}");
            Ok(())
        }
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(e) => bail!("removing {idx}: {e}"),
    }
}

/// Stream a request body to `temp`, creating parent directories.
///
/// If it cannot all be received and written — no data for
/// [`config::UPLOAD_IDLE_TIMEOUT`], the [`config::UPLOAD_MAX_TIME`] cap, the
/// client gone, the heap that did not come back, a card write that failed —
/// the temp file is removed, one warn line says how far it got (`PUT <path>:
/// upload aborted at <received> of <Content-Length> B after <s> s: <why>`),
/// and the error is an [`UploadAborted`] carrying what to answer.
pub fn stream_body_to(up: &mut Upload, temp: &str) -> Result<()> {
    stream_body_after(up, temp, &[])
}

/// [`stream_body_to`], with `prefix` written to the file first (bytes of the
/// body the caller has already read: `www::receive`'s pack header).
pub fn stream_body_after(up: &mut Upload, temp: &str, prefix: &[u8]) -> Result<()> {
    if let Some(parent) = Path::new(temp).parent() {
        fs::create_dir_all(parent)?;
    }
    let Some(mut buf) = chunk_buffer() else {
        log::warn!(
            "{} {}: refused, no {} B block free",
            up.method(),
            up.path(),
            config::IO_CHUNK
        );
        up.header("Retry-After", "2");
        return Err(UploadAborted {
            status: Some((503, "503 Service Unavailable")),
        }
        .into());
    };
    let mut file = fs::File::create(temp)?;
    if let Err(e) = file.write_all(prefix) {
        drop(file);
        let _ = fs::remove_file(temp);
        log::warn!("{} {}: {temp}: {e}", up.method(), up.path());
        return Err(UploadAborted {
            status: Some((500, "500 Internal Server Error")),
        }
        .into());
    }
    let mut pace_debt = 0u64;
    let outcome = loop {
        let n = match up.read(&mut buf) {
            Ok(0) => {
                break file
                    .flush()
                    .map_err(|e| (e.into(), Some((500, "500 Internal Server Error"))))
            }
            Ok(n) => n,
            Err(e) => {
                let status = e.downcast_ref::<BodyError>().and_then(|b| b.status);
                break Err((e, status));
            }
        };
        crate::netstat::sample(crate::netstat::At::Upload);
        if let Err(e) = wait_for_heap() {
            break Err((e, Some((503, "503 Service Unavailable"))));
        }
        // A Formula near its frame budget: the upload slows (`pace`).
        crate::pace::after_read(n, &mut pace_debt);
        if let Err(e) = file.write_all(&buf[..n]) {
            break Err((
                anyhow::Error::from(e).context("writing to the card"),
                Some((500, "500 Internal Server Error")),
            ));
        }
        thread::yield_now();
    };
    drop(file);
    let Err((e, status)) = outcome else {
        return Ok(());
    };
    let _ = fs::remove_file(temp);
    log::warn!(
        "{} {}: upload aborted at {} of {} B after {:.1} s: {e:#}",
        up.method(),
        up.path(),
        up.received(),
        up.content_len(),
        up.elapsed().as_secs_f32()
    );
    Err(UploadAborted { status }.into())
}

/// Move `temp` over `dest`. FAT's `rename` refuses an existing destination, so
/// the old file goes first; there is no atomic replace to be had here.
pub fn replace(temp: &str, dest: &str) -> Result<()> {
    crate::fatidx::touched(dest);
    if fs::metadata(dest).is_ok() {
        fs::remove_file(dest)?;
    }
    if let Err(e) = fs::rename(temp, dest) {
        let _ = fs::remove_file(temp);
        bail!("rename {temp} -> {dest}: {e}");
    }
    Ok(())
}

/// Move a prepared copy from `old` to `new` (filesystem paths) when its GIF
/// was renamed: `"moved"`; `"removed"` if it could not be moved (it is
/// deleted instead: a copy for a name that no longer exists would never be
/// found again); `"none"` if there was none. A copy already at `new` is
/// stale — made for an earlier GIF of that name — and goes first either
/// way, since the player would play it for the renamed GIF.
pub fn move_copy(old: &str, new: &str) -> &'static str {
    let same = same_card_path(old, new);
    if !same && fs::metadata(new).is_ok() {
        if let Err(e) = fs::remove_file(new) {
            log::warn!("move: a stale copy at {new}: {e}");
        }
    }
    if fs::metadata(old).is_err() {
        return "none";
    }
    let moved = Path::new(new)
        .parent()
        .map_or(Ok(()), fs::create_dir_all)
        .and_then(|()| fs::rename(old, new));
    match moved {
        Ok(()) => "moved",
        Err(e) => {
            log::warn!("move: {old} -> {new}: {e}; removing the copy");
            let _ = fs::remove_file(old);
            "removed"
        }
    }
}

/// A GIF moved (card-absolute `from` → `to`): its own Formula's files
/// (`layout::gif_formula`: the text and its compiled file) follow it.
/// `"moved"`; `"none"` when it has none (nothing at `to`'s place is
/// touched then); `"left"` when the text could not be moved (it stays
/// where it was, never removed: it is the user's; a compiled file moved
/// without it goes back). A Formula already at `to`'s place (a GIF of that
/// name deleted on a computer) is replaced. The list the player keeps
/// follows (`gif_formulas`).
#[optimize(size)]
#[inline(never)]
pub fn move_formula(from: &str, to: &str) -> &'static str {
    use opendmd_core::layout::{gif_formula, gif_formula_psb};
    let fs_of = |p: Option<String>| p.map(|p| format!("{}{p}", crate::config::SD_MOUNT));
    let (Some(old), Some(new), Some(old_b), Some(new_b)) = (
        fs_of(gif_formula(from)),
        fs_of(gif_formula(to)),
        fs_of(gif_formula_psb(from)),
        fs_of(gif_formula_psb(to)),
    ) else {
        return "none";
    };
    // (The list first: most GIFs have none, and the card is not asked.)
    if !crate::gif_formulas::may_have(from) || fs::metadata(&old).is_err() {
        return "none";
    }
    // (Not while the display writes its compiled file: `card_formulas`.)
    #[cfg(feature = "psi")]
    if !crate::card_formulas::wait_not_writing(&old) || !crate::card_formulas::wait_not_writing(&new) {
        log::warn!("move: {old}: the display is preparing it; the Formula stays where it was");
        return "left";
    }
    if !same_card_path(&old, &new) {
        for p in [&new, &new_b] {
            if fs::metadata(p).is_ok() {
                log::info!("move: {p}: a Formula with no GIF, replaced by the moved GIF's");
                let _ = fs::remove_file(p);
            }
        }
    }
    let _ = Path::new(&new).parent().map(fs::create_dir_all);
    if let Err(e) = fs::rename(&old, &new) {
        log::warn!("move: {old} -> {new}: {e}; the Formula stays where it was");
        return "left";
    }
    crate::fatidx::note_gone(&old);
    crate::fatidx::note_written(&new);
    if fs::metadata(&old_b).is_ok() {
        match fs::rename(&old_b, &new_b) {
            Ok(()) => {
                crate::fatidx::note_gone(&old_b);
                crate::fatidx::note_written(&new_b);
            }
            // (Compiled again from the text at the next start.)
            Err(e) => {
                log::warn!("move: {old_b} -> {new_b}: {e}; removed (prepared again from its text)");
                let _ = fs::remove_file(&old_b);
            }
        }
    }
    let card = |p: &str| p.strip_prefix(crate::config::SD_MOUNT).unwrap_or(p).to_string();
    crate::gif_formulas::file_changed(&card(&old), true);
    crate::gif_formulas::file_changed(&card(&new), false);
    "moved"
}

/// A GIF deleted (card-absolute `gif`): its own Formula's files go with
/// it. `"removed"`, `"none"` when it had none, or `"left"` when the display
/// was preparing it just then (the files stay; a Formula with no GIF is
/// never played).
#[optimize(size)]
#[inline(never)]
pub fn remove_formula(gif: &str) -> &'static str {
    use opendmd_core::layout::{gif_formula, gif_formula_psb};
    if !crate::gif_formulas::may_have(gif) {
        return "none";
    }
    #[cfg(feature = "psi")]
    if let Some(p) = gif_formula(gif) {
        if !crate::card_formulas::wait_not_writing(&format!("{}{p}", crate::config::SD_MOUNT)) {
            log::warn!("delete {gif}: the display is preparing its Formula; left");
            return "left";
        }
    }
    let mut gone = false;
    for p in [gif_formula_psb(gif), gif_formula(gif)].into_iter().flatten() {
        let f = format!("{}{p}", crate::config::SD_MOUNT);
        if fs::remove_file(&f).is_ok() {
            crate::fatidx::note_gone(&f);
            crate::gif_formulas::file_changed(&p, true);
            gone = true;
        }
    }
    if gone {
        "removed"
    } else {
        "none"
    }
}

/// Rename the line for GIF `from` to `to` in a one-path-a-line file (the
/// part before a tab is the path; what follows is kept): Smooth motion's
/// list, the cache builder's failure list. `to` `None` drops the line.
/// `Ok(false)` if the file or the
/// line is not there. Read once to look, then written to `<file>.part` a
/// line at a time and swapped in: nothing bigger than a line is held.
#[optimize(size)] // (CPU0 / boot / config: no frame runs it — console-c)
#[inline(never)]
pub fn rename_line(file: &str, from: &str, to: Option<&str>) -> std::io::Result<bool> {
    use std::io::BufRead;
    let key = |line: &[u8]| -> bool {
        let path = line.split(|&b| b == b'\t').next().unwrap_or(&[]);
        path.trim_ascii().eq_ignore_ascii_case(from.as_bytes())
    };
    let open = |p: &str| fs::File::open(p).map(|f| std::io::BufReader::with_capacity(512, f));
    let mut reader = match open(file) {
        Ok(r) => r,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(false),
        Err(e) => return Err(e),
    };
    let mut line = Vec::with_capacity(128);
    let mut found = false;
    while !found {
        line.clear();
        if reader.read_until(b'\n', &mut line)? == 0 {
            break;
        }
        found = key(&line);
    }
    if !found {
        return Ok(false);
    }
    let mut reader = open(file)?;
    let temp = format!("{file}.part");
    let mut out = std::io::BufWriter::with_capacity(512, fs::File::create(&temp)?);
    let written = (|| -> std::io::Result<()> {
        loop {
            line.clear();
            if reader.read_until(b'\n', &mut line)? == 0 {
                break;
            }
            if key(&line) {
                let Some(to) = to else { continue };
                let rest = line.iter().position(|&b| b == b'\t').map_or_else(
                    || {
                        if line.ends_with(b"\n") {
                            &b"\n"[..]
                        } else {
                            &b""[..]
                        }
                    },
                    |i| &line[i..],
                );
                out.write_all(to.as_bytes())?;
                out.write_all(rest)?;
            } else {
                out.write_all(&line)?;
            }
        }
        out.flush()
    })();
    drop(out);
    drop(reader);
    if let Err(e) = written.and_then(|()| {
        fs::remove_file(file)?;
        fs::rename(&temp, file)
    }) {
        let _ = fs::remove_file(&temp);
        return Err(e);
    }
    Ok(true)
}
