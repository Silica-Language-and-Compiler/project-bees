//! Admission as the node judges it (design section 4), with the order and the reason texts of
//! src/tempus/bees_tempus_admit.silica and of the connection actor (src/tempus/dangerous_bees_tempus_conn.silica), so
//! that a node of this extension and a Silica node write the same audit line for the same refusal.
use super::config::PeerType;
use crate::crypto::{ed25519_verify, sha512};
use crate::etf::{etf_decode_within_as, Profile, Term, FRAME_MAX};
use crate::frames::{read_body, read_token, Descriptor, Frame, TokenFields};

pub const ROTATED: &str = "key_rotated";

/// What `pre` found: `why` is "" when every check passed.
pub struct Pre {
    pub why: String,
    pub fields: Option<TokenFields>,
    pub payload: Vec<u8>,
    pub sig: Vec<u8>,
}

/// The checks that need no key operation, in the node's order: the descriptor's lengths, the token's structure,
/// the kid (a token under another kid is "key_rotated" whatever else is wrong with it), the window
/// nbf - skew <= now < exp + skew, sub, and, when `want` is given, the token's type.
pub fn pre(d: &Descriptor, kid: &[u8], now: i64, skew: i64, want: Option<PeerType>) -> Pre {
    let no = |why: &str, fields: Option<TokenFields>| Pre { why: why.to_string(), fields, payload: Vec::new(), sig: Vec::new() };
    if d.id.len() != 64 || d.public_key.len() != 32 || d.addr.len() < 3 || d.addr.len() > 261 || d.token.len() < 65 || d.token.len() > 1024 {
        return no("a field of the descriptor has a wrong length", None);
    }
    let t = match read_token(&d.token) {
        Ok(t) => t,
        Err(why) => return no(&why.0, None),
    };
    let f = t.fields.clone();
    if f.kid != kid {
        return no(ROTATED, Some(f));
    }
    if now < f.nbf - skew {
        return no("the token is not valid yet", Some(f));
    }
    if now >= f.exp + skew {
        return no("the token has expired", Some(f));
    }
    if f.sub != d.public_key {
        return no("sub is not the peer's key", Some(f));
    }
    if let Some(w) = want {
        if f.typ != w.name() {
            return no("typ is not the store's type", Some(f));
        }
    }
    Pre { why: String::new(), fields: Some(f), payload: t.payload, sig: t.sig }
}

/// The two key operations that follow pre(): the id is the SHA-512 of pub, and the producer's signature over the
/// token's payload as received. "" when both pass.
pub fn keys(d: &Descriptor, payload: &[u8], sig: &[u8], producer_key: &[u8]) -> &'static str {
    if sha512(&d.public_key) != d.id {
        return "id is not the SHA-512 of pub";
    }
    if !ed25519_verify(producer_key, payload, sig) {
        return "the signature does not verify";
    }
    ""
}

/// A descriptor admitted to a store without contact (an entry of a shuffle or sample frame; ruling OQ-4). "" when it is.
pub fn entry(d: &Descriptor, kid: &[u8], producer_key: &[u8], now: i64, skew: i64, want: Option<PeerType>) -> String {
    let p = pre(d, kid, now, skew, want);
    if p.why.is_empty() { keys(d, &p.payload, &p.sig, producer_key).to_string() } else { p.why }
}

/// The whitelist rule (rulings OQ-3, NQ-4), both sides: `listed` says whether the peer's certificate is in the
/// tempus whitelist. "" when it holds.
pub fn whitelist(typ: &str, listed: bool) -> &'static str {
    if typ == PeerType::Edge.name() {
        return if listed { "a certificate of the tempus whitelist with a token whose typ is not tempus_bridge or tempus_sentinel" } else { "" };
    }
    if listed { "" } else { "a tempus_bridge or tempus_sentinel token under a certificate that is not in the tempus whitelist" }
}

/// True when `sig` is the peer's signature over nonce || token.
pub fn proof(public_key: &[u8], nonce: &[u8], token: &[u8], sig: &[u8]) -> bool {
    let mut message = nonce.to_vec();
    message.extend_from_slice(token);
    ed25519_verify(public_key, &message, sig)
}

// ---------------------------------------------------------------- what a body is, as the node's connection reads it
const REQUEST_KINDS: [&str; 12] = ["advert", "pop_challenge", "pop_response", "key_rotated", "shuffle", "shuffle_reply", "sample",
                                   "sample_reply", "done", "call", "cast", "result"];
/// Every atom a production BEES node holds: the lines of src/tempus/bees_tempus.atoms and of src/trust/bees_trust.atoms
/// (the frame keys and kinds, the peer types, the language's rejection atoms and the results of a TRUST call). A body
/// that names any other atom is refused as `unknown_atom` before its kind is looked at, which is what a Silica node
/// says of the test-only tick and clock frames, and of a call that names a module it holds no atom for. The tests
/// read the two files and require this list to be their union.
pub const WIRE_ATOMS: [&str; 68] = [
    "a", "addr", "advert", "age", "args", "bad_tag", "bad_variant", "bad_version", "call", "cast", "closed", "connect_failed", "d", "deadline_ms",
    "dns_error", "done", "duplicate_field", "entries", "erlang", "error", "exp", "f", "goaway", "hello", "id", "key_rotated", "kid", "m",
    "missing_field", "n", "nbf", "nonce", "ok", "opts", "out_of_range", "pop_challenge", "pop_response", "protocol_error", "pub", "req_id", "result",
    "sample", "sample_reply", "server_not_pinned", "shuffle", "shuffle_reply", "sig", "store", "sub", "t", "tempus_bridge", "tempus_edge",
    "tempus_sentinel", "timeout", "token", "token_issue", "token_present", "too_deep", "too_large", "too_long", "trailing_bytes", "truncated", "typ",
    "unknown_atom", "unknown_field", "unsupported", "value", "ver"];

// ---------------------------------------------------------------- the structure check of a node
// Every frame a node receives is walked before its kind is looked at, as the Silica node walks it: src/tempus/
// bees_tempus_frame.silica (kind, kind_at, why_refused_at) runs bees_trust_frame@check(body, dmax, 131072) of
// src/trust/bees_trust_frame.silica on every body. The walk accepts integers (97, 98, 110), floats (70), atoms of the
// four atom tags that name an atom the node holds (WIRE_ATOMS, and the atoms its application gave it; else
// unknown_atom), binaries (109), byte lists (107), proper lists (108 ending in 106, else bad_tag), tuples (104, 105) and
// maps (116); every other tag is unsupported. At the top: one map of at most 16 pairs with atom keys, none of the keys
// of ONCE twice, nested at most dmax deep, with no trailing bytes. The same walk as structure_reason of the Python
// extension (bees_tempus_codec.py), check by check and in the same order. (check also bounds args at 131072 bytes; a
// body is at most 131072 bytes, so no args is ever longer.)
//
// The nesting limit (ruling NQ-28 of 2026-11-30; design section 8). A frame of tempus/1 is nested at most 6
// (DEPTH_TEMPUS), a literal. TRUST's frames (call, cast, result) are nested at most the node's term_depth_max, whose
// literal ceiling is DEPTH_CEILING (128). Depth is counted as check counts it: a value of the frame's map is at depth
// 1, each list, tuple or map adds one for its elements. The walk runs before `t` is known, so the kind of a body is
// found as bees_tempus_frame@kind_at finds it: walk with 6; if that passes and `t` is call, cast or result and the
// limit is below 6, walk again with the limit; if it fails with too_deep and the limit is above 6, walk again with the
// limit (at most the ceiling) and take the frame only when that passes and `t` is call, cast or result; in every other
// case the first walk's verdict stands. The connection takes a request with the ceiling (body_kind); the node then
// walks a call or cast with its own term_depth_max (body_kind_at) before anything is decoded, and a result its own
// call brought back likewise.

/// The keys the walk refuses twice (key_bit of src/trust/bees_trust_frame.silica).
const ONCE: [&str; 10] = ["t", "ver", "req_id", "m", "f", "a", "args", "opts", "value", "token"];
/// The nesting limit of every frame of tempus/1, a literal.
pub const DEPTH_TEMPUS: usize = 6;
/// The literal ceiling of the nesting limit of a call, cast or result frame: TRUST's ceiling of term_depth_max
/// (bees_tempus_frame@depth_max).
pub const DEPTH_CEILING: usize = 128;
/// The depth a span is found with after a walk passed (bees_trust_frame@find walks with 1000).
const DEPTH_FIND: usize = 1000;

fn is_atom_tag(tag: u8) -> bool {
    matches!(tag, 119 | 115 | 118 | 100)
}

/// The header length of an atom: 2 for the tags with a one-byte length (119, 115), 3 for those with two (118, 100).
fn atom_header(tag: u8) -> usize {
    if tag == 119 || tag == 115 { 2 } else { 3 }
}

fn u16_at(s: &[u8], p: usize) -> usize {
    (s[p] as usize) << 8 | s[p + 1] as usize
}

fn u32_at(s: &[u8], p: usize) -> usize {
    (s[p] as usize) << 24 | (s[p + 1] as usize) << 16 | (s[p + 2] as usize) << 8 | s[p + 3] as usize
}

fn need(s: &[u8], end: usize) -> Result<usize, &'static str> {
    if end > s.len() { Err("truncated") } else { Ok(end) }
}

/// What one walk holds a body to: the nesting limit, and the atoms the program holds beyond WIRE_ATOMS.
#[derive(Clone, Copy)]
struct Walk<'a> {
    dmax: usize,
    extra: &'a [String],
}

impl<'a> Walk<'a> {
    fn held(&self, name: &[u8]) -> bool {
        WIRE_ATOMS.iter().any(|a| a.as_bytes() == name) || self.extra.iter().any(|a| a.as_bytes() == name)
    }

    /// k terms from start, each at least one byte: refused before any is read if they cannot fit.
    fn count(&self, s: &[u8], start: usize, k: usize, depth: usize) -> Result<usize, &'static str> {
        if k > s.len() - start {
            return Err("truncated");
        }
        let mut p = start;
        for _ in 0..k {
            p = self.skip(s, p, depth)?;
        }
        Ok(p)
    }

    /// The position after the term at pos, nested `depth` deep.
    fn skip(&self, s: &[u8], pos: usize, depth: usize) -> Result<usize, &'static str> {
        if depth > self.dmax {
            return Err("too_deep");
        }
        if pos >= s.len() {
            return Err("truncated");
        }
        let tag = s[pos];
        match tag {
            97 => need(s, pos + 2),
            98 => need(s, pos + 5),
            70 => need(s, pos + 9),
            106 => Ok(pos + 1),
            110 => {
                need(s, pos + 2)?;
                need(s, pos + 3 + s[pos + 1] as usize)
            }
            119 | 115 | 118 | 100 => {
                let hdr = atom_header(tag);
                need(s, pos + hdr)?;
                let size = if hdr == 2 { s[pos + 1] as usize } else { u16_at(s, pos + 1) };
                let end = need(s, pos + hdr + size)?;
                if !self.held(&s[pos + hdr..end]) {
                    return Err("unknown_atom");
                }
                Ok(end)
            }
            109 => {
                need(s, pos + 5)?;
                need(s, pos + 5 + u32_at(s, pos + 1))
            }
            107 => {
                need(s, pos + 3)?;
                need(s, pos + 3 + u16_at(s, pos + 1))
            }
            108 => {
                need(s, pos + 5)?;
                let end = self.count(s, pos + 5, u32_at(s, pos + 1), depth + 1)?;
                if end >= s.len() {
                    return Err("truncated");
                }
                if s[end] != 106 {
                    return Err("bad_tag");
                }
                Ok(end + 1)
            }
            104 => {
                need(s, pos + 2)?;
                self.count(s, pos + 2, s[pos + 1] as usize, depth + 1)
            }
            105 => {
                need(s, pos + 5)?;
                self.count(s, pos + 5, u32_at(s, pos + 1), depth + 1)
            }
            116 => {
                need(s, pos + 5)?;
                self.count(s, pos + 5, 2 * u32_at(s, pos + 1), depth + 1)
            }
            _ => Err("unsupported"),
        }
    }

    /// The structure check (bees_trust_frame@check): "" when the body passes, else the reason.
    fn reason(&self, body: &[u8]) -> &'static str {
        let n = body.len();
        if n < 6 {
            return if n >= 1 && body[0] != 131 { "bad_version" } else { "truncated" };
        }
        if body[0] != 131 {
            return "bad_version";
        }
        if body[1] != 116 {
            return "bad_tag";
        }
        let pairs = u32_at(body, 2);
        if pairs > 16 {
            return "too_long";
        }
        let mut pos = 6;
        let mut seen: Vec<&[u8]> = Vec::new();
        for _ in 0..pairs {
            if pos >= n {
                return "truncated";
            }
            if !is_atom_tag(body[pos]) {
                return "bad_tag";
            }
            let end = match self.skip(body, pos, 1) {
                Ok(e) => e,
                Err(why) => return why,
            };
            let key = &body[pos + atom_header(body[pos])..end];
            pos = match self.skip(body, end, 1) {
                Ok(e) => e,
                Err(why) => return why,
            };
            if ONCE.iter().any(|k| k.as_bytes() == key) {
                if seen.contains(&key) {
                    return "duplicate_field";
                }
                seen.push(key);
            }
        }
        if pos == n { "" } else { "trailing_bytes" }
    }
}

/// The structure check a node makes on every frame before it looks at its kind, with the literal 6 of tempus/1, in
/// the Silica node's order and with its reasons: "" when the body passes, else the reason.
pub fn structure_reason(body: &[u8]) -> &'static str {
    structure_reason_at(body, DEPTH_TEMPUS)
}

/// The structure check with the nesting limit `dmax`, holding the atoms of WIRE_ATOMS only.
pub fn structure_reason_at(body: &[u8], dmax: usize) -> &'static str {
    Walk { dmax, extra: &[] }.reason(body)
}

/// The value of key `k` of a body that passed the walk (bees_trust_frame@span): None when it has no such key.
fn span<'b>(body: &'b [u8], k: &str, extra: &[String]) -> Option<&'b [u8]> {
    if body.len() < 6 {
        return None;
    }
    let w = Walk { dmax: DEPTH_FIND, extra };
    let mut pos = 6;
    for _ in 0..u32_at(body, 2) {
        if pos >= body.len() {
            return None;
        }
        let ke = w.skip(body, pos, 1).ok()?;
        let ve = w.skip(body, ke, 1).ok()?;
        if is_atom_tag(body[pos]) && &body[pos + atom_header(body[pos])..ke] == k.as_bytes() {
            return Some(&body[ke..ve]);
        }
        pos = ve;
    }
    None
}

/// One value span decoded in TRUST's subset (bees_trust_frame's dec_atom, dec_int, dec_str): None when it does not read.
fn value_of(sp: &[u8]) -> Option<Term> {
    let mut whole = vec![131u8];
    whole.extend_from_slice(sp);
    etf_decode_within_as(&whole, 2, FRAME_MAX, Profile::Trust).ok()
}

fn atom_value(sp: Option<&[u8]>) -> Option<String> {
    match sp.and_then(value_of) {
        Some(Term::Atom(a)) => Some(a),
        _ => None,
    }
}

fn int_value(sp: Option<&[u8]>) -> Option<i64> {
    match sp.and_then(value_of) {
        Some(Term::Int(n)) => Some(n),
        _ => None,
    }
}

/// The kind `t` names, for a body that passed a walk; None when it has no `t`, its `t` is no atom or names no kind (the
/// Silica node's kind() answers 0 for all three).
fn t_kind(body: &[u8], extra: &[String]) -> Option<String> {
    atom_value(span(body, "t", extra)).filter(|k| REQUEST_KINDS.contains(&k.as_str()))
}

fn rpc(k: &str) -> bool {
    k == "call" || k == "cast" || k == "result"
}

/// bees_tempus_frame@kind_at: the kind, or None.
fn kind_with(body: &[u8], dmax: usize, extra: &[String]) -> Option<String> {
    let c = Walk { dmax: DEPTH_TEMPUS, extra }.reason(body);
    if c.is_empty() {
        let k = t_kind(body, extra)?;
        if rpc(&k) && dmax < DEPTH_TEMPUS && !(Walk { dmax, extra }).reason(body).is_empty() {
            return None;
        }
        return Some(k);
    }
    if c == "too_deep" && dmax > DEPTH_TEMPUS && (Walk { dmax: dmax.min(DEPTH_CEILING), extra }).reason(body).is_empty() {
        return t_kind(body, extra).filter(|k| rpc(k));
    }
    None
}

/// bees_tempus_frame@why_refused_at: why kind_with answered None, in words: the walk's reason, or "unknown kind". A frame
/// of tempus/1 nested deeper than 6, and a call, cast or result nested deeper than dmax, are too_deep.
fn why_with(body: &[u8], dmax: usize, extra: &[String]) -> String {
    let c = Walk { dmax: DEPTH_TEMPUS, extra }.reason(body);
    if c.is_empty() {
        if dmax < DEPTH_TEMPUS && t_kind(body, extra).map(|k| rpc(&k)).unwrap_or(false) {
            let w = Walk { dmax, extra }.reason(body);
            if !w.is_empty() {
                return w.to_string();
            }
        }
        return "unknown kind".to_string();
    }
    if c == "too_deep" && dmax > DEPTH_TEMPUS {
        let w = Walk { dmax: dmax.min(DEPTH_CEILING), extra }.reason(body);
        return if w.is_empty() { "too_deep".to_string() } else { w.to_string() };
    }
    c.to_string()
}

/// The kind of a body (the atom of its `t`), or the reason its structure is refused or its `t` is no kind, as the
/// node's connection takes a frame: a frame of tempus/1 nested at most 6, a call, cast or result nested at most the
/// ceiling 128 (the node then holds a call or cast to its own term_depth_max: body_kind_at). The reason is the walk's
/// word, or "unknown kind" for a body that passes it. Every frame is walked first, whatever its kind: a call or a cast
/// whose args hold tuples or floats is a call or a cast; a tempus/1 frame that passes the walk is then read by its
/// kind's decoder (read_frame), which reads tempus/1's subset only and says what it refuses.
pub fn body_kind(body: &[u8]) -> Result<String, String> {
    body_kind_with(body, DEPTH_CEILING, &[])
}

/// body_kind with the nesting limit `dmax` for call, cast and result frames (bees_tempus_frame@kind_at).
pub fn body_kind_at(body: &[u8], dmax: usize) -> Result<String, String> {
    body_kind_with(body, dmax, &[])
}

/// body_kind_at for a node whose application holds atoms beyond WIRE_ATOMS (`extra`).
pub fn body_kind_with(body: &[u8], dmax: usize, extra: &[String]) -> Result<String, String> {
    match kind_with(body, dmax, extra) {
        Some(k) => Ok(k),
        None => Err(why_with(body, dmax, extra)),
    }
}

/// Why a body is no request of the node's connection (bees_tempus_frame@why_refused): the walk's reason, too_deep for a
/// frame nested deeper than its kind allows, or "unknown kind" (a sound frame whose kind is no request, such as a
/// result or an advert where a request is due).
pub fn why_refused_with(body: &[u8], dmax: usize, extra: &[String]) -> String {
    why_with(body, dmax, extra)
}

// ---------------------------------------------------------------- TRUST's request, as a node reads it
/// A call or a cast as bees_trust_frame@parse_req reads it. `args` is the ETF span of the argument list (no 131).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TrustRequest {
    pub cast: bool,
    pub req_id: Vec<u8>,
    pub module: String,
    pub function: String,
    pub arity: usize,
    pub args: Vec<u8>,
}

impl TrustRequest {
    /// The text of the audit lines: `m:f/arity`, the atoms' spellings and the arity in decimal.
    pub fn mfa(&self) -> String {
        format!("{}:{}/{}", self.module, self.function, self.arity)
    }
}

/// The elements of a list span (nil, a list, or a string ext, which is a list of small integers); None if not a list.
fn list_len(sp: Option<&[u8]>) -> Option<usize> {
    let sp = sp?;
    match *sp.first()? {
        106 => Some(0),
        108 if sp.len() >= 5 => Some(u32_at(sp, 1)),
        107 if sp.len() >= 3 => Some(u16_at(sp, 1)),
        _ => None,
    }
}

/// TRUST's request check with TRUST's words, in bees_trust_frame@parse_req's order: the walk with `dmax` (its reason),
/// then `t is not call or cast, or ver is not 1`, `req_id missing or not 1 to 16 bytes`, `m or f is not an atom`,
/// `a is not an arity`, `args is not a list of a elements`, `opts is not a map`.
pub fn parse_request(body: &[u8], dmax: usize, extra: &[String]) -> Result<TrustRequest, String> {
    let why = Walk { dmax, extra }.reason(body);
    if !why.is_empty() {
        return Err(why.to_string());
    }
    let cast = match atom_value(span(body, "t", extra)).as_deref() {
        Some("call") => false,
        Some("cast") => true,
        _ => return Err("t is not call or cast, or ver is not 1".into()),
    };
    if int_value(span(body, "ver", extra)) != Some(1) {
        return Err("t is not call or cast, or ver is not 1".into());
    }
    let req_id = match span(body, "req_id", extra).and_then(value_of) {
        Some(Term::Binary(r)) if !r.is_empty() && r.len() <= 16 => r,
        _ => return Err("req_id missing or not 1 to 16 bytes".into()),
    };
    let (module, function) = match (atom_value(span(body, "m", extra)), atom_value(span(body, "f", extra))) {
        (Some(m), Some(f)) => (m, f),
        _ => return Err("m or f is not an atom".into()),
    };
    let arity = match int_value(span(body, "a", extra)) {
        Some(a) if (0..=255).contains(&a) => a as usize,
        _ => return Err("a is not an arity".into()),
    };
    let args = span(body, "args", extra);
    if list_len(args) != Some(arity) {
        return Err("args is not a list of a elements".into());
    }
    if let Some(opts) = span(body, "opts", extra) {
        if opts.first() != Some(&116) {
            return Err("opts is not a map".into());
        }
    }
    Ok(TrustRequest { cast, req_id, module, function, arity, args: args.unwrap_or(&[]).to_vec() })
}

/// A typed frame, or the node's word for what is wrong with it.
pub fn read_frame(body: &[u8], count: usize) -> Result<Frame, String> {
    read_body(body, count).map_err(|e| e.0)
}
