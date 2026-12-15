//! The committed gallery signatures, checked by the firmware's own verifier
//! (`crate::gallery_sig::check`, `Trust::panel`): every project
//! Formula (`opendmd-web/formulas/*.psi`) has a current signature by every
//! key the firmware trusts, over its source as sent (the file without its
//! gallery header, what `opendmd-gallery check --out` writes) and its
//! compiled file as this tree's compiler makes it, at a revision the
//! firmware takes, **for every compiled format it has bytes for**: this
//! player's ([`opendmd_psi::psb::ABI`]) and, unless it uses a cue or a
//! `gif.` key, ABI 4's (`psb::for_abi`: what a 1.1.0 panel plays, so one not
//! yet updated can still add it), each checked as a panel of that format
//! checks it. A Formula changed, added or removed since `make gallery-sign`,
//! a format missing or one it has no bytes for, or a signature by any other
//! key, fails.
//!
//! **No gallery key committed yet** is a state of its own, never mistaken
//! for signed: `GALLERY_KEYS` empty, no `firmware/keys/gallery*.pub` and no
//! `opendmd-web/formulas/signatures.json`; the check says UNSIGNED and
//! passes (the firmware then refuses every add). Any mix of the three
//! fails.
//!
//! With `GALLERY_OUT` set (`make gallery-check`), the gallery tool's output
//! is held to the same bytes: what the site publishes is what was signed.

use std::path::{Path, PathBuf};

use crate::gallery_sig::{self as gallery_sig, Formula, Trust, GALLERY_KEYS, KEY_LEN};
use serde_json::Value;
use sha2::{Digest, Sha256};

fn repo() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("..")
}

fn sha256(b: &[u8]) -> [u8; 32] {
    Sha256::digest(b).into()
}

fn hex(b: &[u8]) -> String {
    b.iter().map(|x| format!("{x:02x}")).collect()
}

fn unhex(s: &str) -> Option<Vec<u8>> {
    if !s.len().is_multiple_of(2) || !s.bytes().all(|c| c.is_ascii_digit() || (b'a'..=b'f').contains(&c)) {
        return None;
    }
    Some((0..s.len()).step_by(2).map(|i| u8::from_str_radix(&s[i..i + 2], 16).unwrap()).collect())
}

/// A project Formula as the gallery sends it: its stem, its source without
/// the gallery header (`-- author:`, `-- licence:`, and `-- bundle` when
/// the third line says so: `opendmd-gallery`'s rule), its compiled files by
/// format (this player's first, then ABI 4's when it has one).
struct Published {
    stem: String,
    src: Vec<u8>,
    psbs: Vec<(u8, Vec<u8>)>,
}

impl Published {
    fn new(stem: &str, src: &str) -> Published {
        let psb = opendmd_psi::build(src).unwrap_or_else(|e| panic!("{stem}: {}", e.msg));
        let mut psbs = vec![(opendmd_psi::psb::ABI, psb.clone())];
        match opendmd_psi::psb::for_abi(&psb, opendmd_psi::psb::OLDEST_ABI) {
            Ok(old) => psbs.push((opendmd_psi::psb::OLDEST_ABI, old)),
            Err(r) => assert_eq!(r, opendmd_psi::psb::NEEDS_NEWER, "{stem}: ABI {}", opendmd_psi::psb::OLDEST_ABI),
        }
        Published { stem: stem.to_string(), src: src.as_bytes().to_vec(), psbs }
    }

    /// The compiled file for this player.
    fn psb(&self) -> &[u8] {
        &self.psbs[0].1
    }
}

/// The gallery tool's name for a Formula's compiled file of format `abi`
/// (`opendmd-gallery check --out`): `<stem>.psb` for this player's,
/// `<stem>.abi<N>.psb` for an older one's.
fn psb_name(stem: &str, abi: u8) -> String {
    if abi == opendmd_psi::psb::ABI {
        format!("{stem}.psb")
    } else {
        format!("{stem}.abi{abi}.psb")
    }
}

fn strip_header(text: &str) -> &str {
    let bundle = text.split('\n').nth(2).is_some_and(|l| l.trim_end() == "-- bundle");
    let skip = if bundle { 3 } else { 2 };
    let offset: usize = text.split_inclusive('\n').take(skip).map(str::len).sum();
    &text[offset.min(text.len())..]
}

fn project_formulas() -> Vec<Published> {
    let dir = repo().join("opendmd-web/formulas");
    let mut out: Vec<Published> = std::fs::read_dir(&dir)
        .unwrap()
        .flatten()
        .filter_map(|e| {
            let p = e.path();
            let stem = p.file_name()?.to_str()?.strip_suffix(".psi")?.to_string();
            let text = std::fs::read_to_string(&p).unwrap();
            Some(Published::new(&stem, strip_header(&text)))
        })
        .collect();
    out.sort_by(|a, b| a.stem.cmp(&b.stem));
    out
}

/// `firmware/keys/gallery.pub` (id 0) and `gallery-<id>.pub`.
fn keys_on_disk() -> Vec<(u8, [u8; KEY_LEN])> {
    let mut out = Vec::new();
    for e in std::fs::read_dir(repo().join("firmware/keys")).unwrap().flatten() {
        let name = e.file_name().to_string_lossy().into_owned();
        let id = match name.strip_prefix("gallery").and_then(|r| r.strip_suffix(".pub")) {
            Some("") => 0,
            Some(n) => n.strip_prefix('-').and_then(|n| n.parse::<u8>().ok()).unwrap_or_else(|| panic!("firmware/keys/{name}: not gallery.pub or gallery-<id>.pub")),
            None => continue,
        };
        let k = std::fs::read(e.path()).unwrap();
        out.push((id, k.try_into().unwrap_or_else(|_| panic!("firmware/keys/{name} is not a 32-byte key"))));
    }
    out.sort();
    out
}

/// What the check found: a line for the log.
#[derive(Debug, PartialEq, Eq)]
enum Outcome {
    Unsigned(usize),
    Signed { formulas: usize, signatures: usize, keys: usize, older: usize },
}

/// The set check (see the module docs): `sigs` the signatures file, if
/// there is one; `pubs_on_disk` whether any `gallery*.pub` is committed.
fn check_set(t: &Trust, formulas: &[Published], sigs: Option<&Value>, pubs_on_disk: bool) -> Result<Outcome, Vec<String>> {
    let mut bad = Vec::new();
    if t.keys.is_empty() {
        if sigs.is_some() || pubs_on_disk {
            return Err(vec![format!(
                "no gallery key is compiled in (GALLERY_KEYS is empty), but {}: commit the key and its table entry together with the signatures",
                if pubs_on_disk { "a firmware/keys/gallery*.pub is committed" } else { "opendmd-web/formulas/signatures.json is" }
            )]);
        }
        return Ok(Outcome::Unsigned(formulas.len()));
    }
    let Some(sigs) = sigs else {
        return Err(vec!["a gallery key is compiled in but there is no opendmd-web/formulas/signatures.json: make gallery-sign".into()]);
    };
    let Some(table) = sigs.get("formulas").and_then(Value::as_object) else {
        return Err(vec!["signatures.json has no `formulas` object".into()]);
    };
    for stem in table.keys() {
        if !formulas.iter().any(|f| &f.stem == stem) {
            bad.push(format!("{stem}: signed, but no such project Formula (stale: make gallery-sign)"));
        }
    }
    let mut n = 0;
    for f in formulas {
        let Some(list) = table.get(&f.stem).and_then(Value::as_array) else {
            bad.push(format!("{}: no signature (make gallery-sign)", f.stem));
            continue;
        };
        let mut by: Vec<(u8, u8)> = Vec::new();
        for s in list {
            n += 1;
            match one(t, f, s) {
                Ok(got) => by.push(got),
                Err(e) => bad.push(format!("{}: {e}", f.stem)),
            }
        }
        for (kid, _) in t.keys {
            for (abi, _) in &f.psbs {
                if !by.contains(&(*kid, *abi)) {
                    bad.push(format!("{}: no current signature by gallery key {kid} for compiled format {abi} (make gallery-sign)", f.stem));
                }
            }
        }
    }
    let older = formulas.iter().filter(|f| f.psbs.len() > 1).count();
    if bad.is_empty() {
        Ok(Outcome::Signed { formulas: formulas.len(), signatures: n, keys: t.keys.len(), older })
    } else {
        Err(bad)
    }
}

/// One signature entry against the Formula as published: its fields are
/// this source's and its compiled file's for the entry's format, and the
/// firmware's check takes it as a panel playing that format would (`t`'s
/// keys and floor, the file's format): (kid, format).
fn one(t: &Trust, f: &Published, s: &Value) -> Result<(u8, u8), String> {
    let num = |k: &str| s.get(k).and_then(Value::as_u64).ok_or(format!("`{k}` missing"));
    let bytes = |k: &str, n: usize| s.get(k).and_then(Value::as_str).and_then(unhex).filter(|b| b.len() == n).ok_or(format!("`{k}` is not {n} bytes of hex"));
    let kid = u8::try_from(num("kid")?).map_err(|_| "kid past 255")?;
    let fields = Formula {
        kid,
        abi: u8::try_from(num("abi")?).map_err(|_| "abi past 255")?,
        rev: u32::try_from(num("rev")?).map_err(|_| "rev past 2^32")?,
        stem: &f.stem,
        src_len: u32::try_from(num("src_len")?).map_err(|_| "src_len past 2^32")?,
        src_sha256: bytes("src_sha256", 32)?.try_into().unwrap(),
        psb_len: u32::try_from(num("psb_len")?).map_err(|_| "psb_len past 2^32")?,
        psb_sha256: bytes("psb_sha256", 32)?.try_into().unwrap(),
    };
    let sig: [u8; 64] = bytes("sig", 64)?.try_into().unwrap();
    if fields.src_len as usize != f.src.len() || fields.src_sha256 != sha256(&f.src) {
        return Err(format!("key {kid}'s signature is for another source (stale: make gallery-sign)"));
    }
    let Some((_, psb)) = f.psbs.iter().find(|(a, _)| *a == fields.abi) else {
        let has: Vec<u8> = f.psbs.iter().map(|(a, _)| *a).collect();
        return Err(format!("key {kid}'s signature is for compiled format {}, which this Formula has no file for (it has {has:?}: make gallery-sign)", fields.abi));
    };
    if fields.psb_len as usize != psb.len() || fields.psb_sha256 != sha256(psb) {
        return Err(format!("key {kid}'s signature is for another compiled file of format {} (the compiler or ABI changed: make gallery-sign)", fields.abi));
    }
    let as_panel = Trust { abi: psb[3], ..*t };
    let w = gallery_sig::check(&as_panel, &fields, &sig).map_err(|r| format!("key {kid}'s ABI {} signature refused by the firmware's check: {r:?}", fields.abi))?;
    assert_eq!(w.stem(), f.stem);
    Ok((kid, w.abi()))
}

fn signatures_file() -> Option<Value> {
    let p = repo().join("opendmd-web/formulas/signatures.json");
    let text = std::fs::read_to_string(&p).ok()?;
    Some(serde_json::from_str(&text).unwrap_or_else(|e| panic!("{}: {e}", p.display())))
}

// THE PINNED GALLERY KEYS (id, firmware/keys/gallery.pub as hex). The
// signing commit edits the next line by hand to `&[(0, "<the 64 hex
// digits>")]`, with the table and the signatures. Once set the gallery must
// stay GALLERY SIGNED by exactly that key: deleting the key file, the table
// entry or the signatures, or a different key, fails. Empty: no key yet.
const PINNED: &[(u8, &str)] = &[(0, "6094459a742c8a4040292f86a7513ae20c257dfb6bff25ea6c42c7cdf77b79a7")];

/// The table the firmware compiles in is the committed key files and the
/// pinned hex, id for id, and none of them is a test vector's throwaway key.
#[test]
fn the_table_is_the_committed_keys() {
    let table: Vec<(u8, [u8; KEY_LEN])> = GALLERY_KEYS.iter().map(|&(id, k)| (id, *k)).collect();
    let mut table = table;
    table.sort();
    assert_eq!(table, keys_on_disk(), "gallery_sig::GALLERY_KEYS and firmware/keys/gallery*.pub disagree");
    let mut pinned: Vec<(u8, String)> = PINNED.iter().map(|&(id, h)| (id, h.to_string())).collect();
    pinned.sort();
    assert_eq!(table.iter().map(|(id, k)| (*id, hex(k))).collect::<Vec<_>>(), pinned, "GALLERY_KEYS and the pinned gallery key (PINNED) disagree");
    let throwaway: Vec<[u8; 32]> = ["A", "B"]
        .iter()
        .map(|n| {
            let s = sha256(format!("opendmd-gallery throwaway test key, never a real one: {n}").as_bytes());
            ed25519_dalek::SigningKey::from_bytes(&s).verifying_key().to_bytes()
        })
        .collect();
    for (id, k) in &table {
        assert!(!throwaway.contains(k), "gallery key {id} is a test vector's throwaway key");
    }
}

/// Every committed signature, by the firmware's verifier, against the
/// project's Formulas as this tree builds them.
#[test]
fn committed_signatures_hold() {
    let formulas = project_formulas();
    assert!(formulas.len() >= 30, "the project's Formulas: {}", formulas.len());
    if let Some(out) = std::env::var_os("GALLERY_OUT") {
        let out = PathBuf::from(out);
        let mut psbs = 0;
        for f in &formulas {
            let src = std::fs::read(out.join(format!("{}.psi", f.stem))).unwrap_or_else(|e| panic!("{}: {e} (the gallery tool's --out)", f.stem));
            assert!(src == f.src, "{}: the gallery tool's source is not what is signed", f.stem);
            for (abi, want) in &f.psbs {
                let name = psb_name(&f.stem, *abi);
                let psb = std::fs::read(out.join(&name)).unwrap_or_else(|e| panic!("{name}: {e} (the gallery tool's --out)"));
                assert!(psb == *want, "{name}: the gallery tool's compiled file is not what is signed");
                psbs += 1;
            }
        }
        let count = |ext: &str| std::fs::read_dir(&out).unwrap().flatten().filter(|e| e.path().extension().is_some_and(|x| x == ext)).count();
        assert_eq!(count("psi"), formulas.len(), "the gallery tool wrote other Formulas than the project's");
        assert_eq!(count("psb"), psbs, "the gallery tool wrote other compiled files than the project's (an ABI 4 file for a Formula with a cue?)");
    }
    let t = Trust::panel(opendmd_psi::psb::ABI);
    match check_set(&t, &formulas, signatures_file().as_ref(), !keys_on_disk().is_empty()) {
        Ok(Outcome::Unsigned(_)) if !PINNED.is_empty() => panic!("a gallery key is pinned (PINNED): the gallery must be GALLERY SIGNED, not unsigned"),
        Ok(Outcome::Unsigned(n)) => {
            eprintln!("GALLERY UNSIGNED: no gallery key committed yet (GALLERY_KEYS empty, no firmware/keys/gallery.pub, no signatures.json): {n} project Formulas, none signed; a panel refuses every add");
        }
        Ok(Outcome::Signed { formulas, signatures, keys, older }) => {
            eprintln!(
                "GALLERY SIGNED: {formulas} project Formulas, {signatures} signatures by {keys} gallery key(s), each current and taken by the firmware's check: ABI {} for every one, ABI {} for {older} (the rest use a cue or a gif. key)",
                opendmd_psi::psb::ABI,
                opendmd_psi::psb::OLDEST_ABI
            );
        }
        Err(bad) => panic!("gallery signatures:\n  {}", bad.join("\n  ")),
    }
}

/// Every project Formula fits what a panel takes in a remote add (5.7:
/// `connect::fadd`'s stem rule, source and compiled sizes): a signed
/// Formula a panel would refuse `too-big` or `bad-arg` fails here, not on
/// a panel. `make gallery-check` runs this with the add's code and
/// requires its line.
#[cfg(feature = "connect-formula-add")]
#[test]
fn every_project_formula_fits_a_panels_add() {
    use crate::connect::fadd;
    let formulas = project_formulas();
    let mut bad = Vec::new();
    for f in &formulas {
        if !fadd::stem_ok(&f.stem) {
            bad.push(format!("{}: its stem is not one an add may name ([a-z0-9-], 1 to {})", f.stem, fadd::MAX_STEM));
        }
        if f.src.is_empty() || f.src.len() > fadd::MAX_SOURCE as usize {
            bad.push(format!("{}: its source is {} B (an add takes 1 to {})", f.stem, f.src.len(), fadd::MAX_SOURCE));
        }
        for (abi, psb) in &f.psbs {
            if !(fadd::MIN_PSB as usize..=fadd::MAX_PSB as usize).contains(&psb.len()) {
                bad.push(format!("{}: its ABI {abi} compiled file is {} B (an add takes {} to {})", f.stem, psb.len(), fadd::MIN_PSB, fadd::MAX_PSB));
            }
        }
    }
    assert!(bad.is_empty(), "gallery Formulas a panel's add would refuse:\n  {}", bad.join("\n  "));
    let (src, psb) = formulas.iter().fold((0, 0), |(s, p), f| (s.max(f.src.len()), p.max(f.psbs.iter().map(|(_, b)| b.len()).max().unwrap_or(0))));
    eprintln!(
        "GALLERY FITS: {} project Formulas within a panel's add limits (largest source {src} B of {}, compiled {psb} B of {})",
        formulas.len(),
        fadd::MAX_SOURCE,
        fadd::MAX_PSB
    );
}

// --- The set check's own red tests, with a throwaway key --------------------------

mod red {
    use super::*;
    use ed25519_dalek::{Signer, SigningKey};
    use serde_json::json;

    fn key(n: &str) -> SigningKey {
        SigningKey::from_bytes(&sha256(format!("opendmd-gallery set-check test key: {n}").as_bytes()))
    }

    /// Two Formulas with ABI 4 bytes too, and one with a cue (ABI 5 only).
    fn set() -> Vec<Published> {
        let mut fs: Vec<Published> = ["plasma", "fire"].iter().map(|s| Published::new(s, &format!("name \"{s}\"\ngray(x)\n"))).collect();
        fs.push(Published::new("strike", "name \"strike\"\ncue hit = 2\ngray(since(hit))\n"));
        assert_eq!(fs.iter().map(|f| f.psbs.len()).collect::<Vec<_>>(), [2, 2, 1]);
        fs
    }

    /// `f`'s signature by `k` for format `abi` over `psb`.
    fn signed_as(k: &SigningKey, kid: u8, f: &Published, abi: u8, psb: &[u8], rev: u32) -> Value {
        let fields = Formula {
            kid,
            abi,
            rev,
            stem: &f.stem,
            src_len: f.src.len() as u32,
            src_sha256: sha256(&f.src),
            psb_len: psb.len() as u32,
            psb_sha256: sha256(psb),
        };
        let sig = k.sign(gallery_sig::message(&fields).unwrap().as_bytes()).to_bytes();
        json!({"kid": kid, "abi": fields.abi, "rev": rev, "src_len": fields.src_len, "src_sha256": hex(&fields.src_sha256),
               "psb_len": fields.psb_len, "psb_sha256": hex(&fields.psb_sha256), "sig": hex(&sig)})
    }

    /// `f`'s signatures by `k`, one for each format it has bytes for.
    fn signed(k: &SigningKey, kid: u8, f: &Published, rev: u32) -> Vec<Value> {
        f.psbs.iter().map(|(abi, psb)| signed_as(k, kid, f, *abi, psb, rev)).collect()
    }

    fn file(k: &SigningKey, fs: &[Published]) -> Value {
        let mut m = serde_json::Map::new();
        for f in fs {
            m.insert(f.stem.clone(), json!(signed(k, 0, f, 1)));
        }
        json!({"formulas": m})
    }

    fn trust<'a>(keys: &'a [(u8, &'a [u8; KEY_LEN])]) -> Trust<'a> {
        Trust::for_tests(keys, 1, opendmd_psi::psb::ABI)
    }

    #[test]
    fn a_whole_current_set_passes() {
        let k = key("ok");
        let pk = k.verifying_key().to_bytes();
        let keys = [(0u8, &pk)];
        let fs = set();
        assert_eq!(check_set(&trust(&keys), &fs, Some(&file(&k, &fs)), true), Ok(Outcome::Signed { formulas: 3, signatures: 5, keys: 1, older: 2 }));
    }

    /// A 1.1.0 panel (ABI 4) can add every gallery Formula without a cue:
    /// a set signed for this player's format alone (as 1.2.0's first
    /// signing was) fails, and so does an ABI 4 signature a 1.1.0 panel
    /// would take for the wrong bytes, or one for a Formula with a cue.
    #[test]
    fn every_format_a_formula_has_bytes_for_is_signed() {
        let k = key("ok");
        let pk = k.verifying_key().to_bytes();
        let keys = [(0u8, &pk)];
        let t = trust(&keys);
        let fs = set();
        let fails = |v: &Value, what: &str| {
            let r = check_set(&t, &fs, Some(v), true);
            assert!(r.is_err(), "{what}: {r:?}");
            r.unwrap_err()
        };
        let old = opendmd_psi::psb::OLDEST_ABI;
        assert_eq!(fs[0].psbs[1].0, old);
        // This player's format alone.
        let mut v = file(&k, &fs);
        for f in &fs {
            v["formulas"][&f.stem].as_array_mut().unwrap().retain(|e| e["abi"] == json!(opendmd_psi::psb::ABI));
        }
        let bad = fails(&v, "signed for ABI 5 alone");
        assert_eq!(bad.len(), 2, "{bad:?}");
        assert!(bad.iter().all(|b| b.contains(&format!("for compiled format {old}"))), "{bad:?}");
        // ABI 4 alone.
        let mut v = file(&k, &fs);
        v["formulas"]["plasma"].as_array_mut().unwrap().retain(|e| e["abi"] == json!(old));
        fails(&v, "plasma signed for ABI 4 alone");
        // An ABI 4 signature over the ABI 5 file (a 1.1.0 panel would refuse to play it).
        let mut v = file(&k, &fs);
        v["formulas"]["fire"][1] = signed_as(&k, 0, &fs[1], old, fs[1].psb(), 1);
        fails(&v, "an ABI 4 signature over the ABI 5 bytes");
        // An ABI 5 signature over the ABI 4 file.
        let mut v = file(&k, &fs);
        v["formulas"]["fire"][0] = signed_as(&k, 0, &fs[1], opendmd_psi::psb::ABI, &fs[1].psbs[1].1, 1);
        fails(&v, "an ABI 5 signature over the ABI 4 bytes");
        // A Formula with a cue has no ABI 4 bytes: a signature for them is stale.
        let mut marked = fs[2].psb().to_vec();
        marked[3] = old;
        let mut v = file(&k, &fs);
        v["formulas"]["strike"].as_array_mut().unwrap().push(signed_as(&k, 0, &fs[2], old, &marked, 1));
        let bad = fails(&v, "an ABI 4 signature for a Formula with a cue");
        assert!(bad.iter().any(|b| b.contains("no file for")), "{bad:?}");
        // A format no panel of this tree plays.
        let mut v = file(&k, &fs);
        v["formulas"]["plasma"].as_array_mut().unwrap().push(signed_as(&k, 0, &fs[0], 3, fs[0].psb(), 1));
        fails(&v, "an ABI 3 signature");
        // The tool's file names: this player's plain, an older one's marked.
        assert_eq!((psb_name("plasma", opendmd_psi::psb::ABI).as_str(), psb_name("plasma", old).as_str()), ("plasma.psb", "plasma.abi4.psb"));
    }

    #[test]
    fn stale_missing_extra_and_foreign_signatures_fail() {
        let k = key("ok");
        let pk = k.verifying_key().to_bytes();
        let keys = [(0u8, &pk)];
        let t = trust(&keys);
        let fs = set();
        let good = file(&k, &fs);
        let fails = |v: &Value, fs: &[Published], what: &str| {
            let r = check_set(&t, fs, Some(v), true);
            assert!(r.is_err(), "{what}: {r:?}");
        };
        // A source changed since it was signed.
        let mut changed = set();
        changed[0] = Published::new("plasma", "name \"plasma\"\ngray(y)\n");
        fails(&good, &changed, "a stale signature (the source changed)");
        // A compiled file changed (a compiler or ABI change) with the same source.
        for which in 0..2 {
            let mut recompiled = set();
            recompiled[1].psbs[which].1.push(0);
            fails(&good, &recompiled, "a stale signature (a compiled file changed)");
        }
        // A Formula with no signature.
        let mut more = set();
        more.push(Published::new("new-one", "gray(t)\n"));
        fails(&good, &more, "a missing signature");
        // A signature for a Formula that is gone.
        fails(&good, &fs[..2], "a signature with no Formula");
        // Signed by a throwaway key: never passes a check against the committed one.
        fails(&file(&key("throwaway"), &fs), &fs, "a throwaway key's signatures");
        // Under the floor (either format), an unknown id.
        for at in 0..2 {
            let mut v = good.clone();
            v["formulas"]["plasma"][at] = signed(&k, 0, &fs[0], 0).remove(at);
            fails(&v, &fs, "a revision under the floor");
        }
        let mut v = good.clone();
        v["formulas"]["plasma"][1]["kid"] = json!(5);
        fails(&v, &fs, "an unknown key id");
        for at in 0..2 {
            let mut v = good.clone();
            v["formulas"]["fire"][at]["sig"] = json!("00".repeat(64));
            fails(&v, &fs, "a bad signature");
        }
        let mut v = good.clone();
        v["formulas"]["fire"] = json!([]);
        fails(&v, &fs, "an empty list");
        // A second key trusted: each Formula needs its signatures too, every format.
        let k2 = key("two");
        let pk2 = k2.verifying_key().to_bytes();
        let keys2 = [(0u8, &pk), (1u8, &pk2)];
        let t2 = trust(&keys2);
        assert!(check_set(&t2, &fs, Some(&good), true).is_err(), "a changeover: key 1's signatures missing");
        let mut both = good.clone();
        for f in &fs {
            both["formulas"][&f.stem].as_array_mut().unwrap().extend(signed(&k2, 1, f, 1));
        }
        assert!(check_set(&t2, &fs, Some(&both), true).is_ok());
        both["formulas"]["plasma"].as_array_mut().unwrap().pop();
        assert!(check_set(&t2, &fs, Some(&both), true).is_err(), "a changeover: key 1's ABI 4 signature missing");
        // No signatures file with a key compiled in.
        assert!(check_set(&t, &fs, None, true).is_err(), "a key but no signatures");
    }

    /// The no-key state passes only whole: no key compiled in, none
    /// committed, no signatures; it is reported as unsigned, never signed.
    #[test]
    fn no_key_committed_is_its_own_state() {
        let t = Trust::for_tests(&[], 1, opendmd_psi::psb::ABI);
        let fs = set();
        assert_eq!(check_set(&t, &fs, None, false), Ok(Outcome::Unsigned(3)));
        assert!(check_set(&t, &fs, None, true).is_err(), "a key file committed, the table empty");
        assert!(check_set(&t, &fs, Some(&file(&key("ok"), &fs)), false).is_err(), "signatures with no key compiled in");
    }

    #[test]
    fn the_header_comes_off_as_the_gallery_takes_it() {
        assert_eq!(strip_header("-- author: OpenDMD\n-- licence: CC0-1.0\nname \"X\"\ngray(x)\n"), "name \"X\"\ngray(x)\n");
        assert_eq!(strip_header("-- author: OpenDMD\n-- licence: CC0-1.0\n-- bundle\nname \"X\"\n"), "name \"X\"\n");
    }
}
