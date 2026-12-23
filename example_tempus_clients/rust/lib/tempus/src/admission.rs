//! Identities, the verifier (design section 4; development-plan/semp-pqnoise.md 14.12) and outcomes: what a client
//! needs to be admitted by a peer and to admit it.
//!
//! There is no proof of possession of its own in tempus/2: the handshake is the proof. A peer that sealed a transport
//! message holds the key the handshake carried.
use crate::crypto::{hex, sha512, DsaPublicKey, KemKey};
use crate::etf::Term;
use crate::frames::{self, check_descriptor, read_token, Descriptor, Entry, Frame, TokenFields, PEER_TYPES};
use crate::{Fault, Refused};
use std::collections::BTreeMap;
use std::sync::Arc;

/// The context string of the producer's ML-DSA-87 signature on a token.
pub const TOKEN_CONTEXT: &[u8] = b"tempus/2 token";
/// The bytes of the producer's public key: ML-DSA-87.
pub const PRODUCER_KEY_BYTES: usize = 2592;

/// One peer: its ML-KEM-1024 key, its token exactly as the producer gave it, and the listen address text "host:port"
/// it advertises. The key is shared, never copied out. An application makes its key once (`KemKey::generate`), keeps
/// it (`KemKey::to_pkcs8_pem`) and reads it back (`KemKey::from_pkcs8_pem`).
#[derive(Clone)]
pub struct Identity {
    pub key: Arc<KemKey>,
    pub token: Vec<u8>,
    pub addr: Option<String>,
}

impl Identity {
    pub fn new(key: Arc<KemKey>, token: Vec<u8>, addr: Option<String>) -> Identity {
        Identity { key, token, addr }
    }

    /// The 1568-byte public key.
    pub fn public_key(&self) -> &[u8] {
        self.key.public()
    }

    pub fn peer_id(&self) -> Vec<u8> {
        sha512(self.key.public())
    }

    /// This peer's descriptor, with `other` as its address when given.
    pub fn descriptor(&self, other: Option<&str>) -> Result<Descriptor, Fault> {
        let a = other.or(self.addr.as_deref())
            .ok_or_else(|| Fault::new("this identity has no listen address (design OQ-15: every node has one)"))?;
        Ok(Descriptor { id: self.peer_id(), public_key: self.public_key().to_vec(), addr: a.as_bytes().to_vec(), token: self.token.clone() })
    }

    pub fn advert(&self, other: Option<&str>) -> Result<Vec<u8>, Fault> {
        frames::advert(&self.descriptor(other)?)
    }

    pub fn entry(&self, age: i64) -> Result<Entry, Fault> {
        Ok(Entry { age, d: self.descriptor(None)? })
    }
}

/// The tempus whitelist rule (rulings OQ-3 and NQ-4), both sides: `listed` says whether the peer's id is in the
/// tempus whitelist. "" when it holds; else why the peer is refused, in the node's words.
pub fn whitelist_why(typ: &str, listed: bool) -> &'static str {
    if typ == "tempus_edge" {
        return if listed { "a peer id of the tempus whitelist with a token whose typ is not tempus_bridge or tempus_sentinel" } else { "" };
    }
    if listed { "" } else { "a tempus_bridge or tempus_sentinel token with a peer id that is not in the tempus whitelist" }
}

/// What this peer needs to check another: the current producer key (ML-DSA-87, 2592 raw bytes) and its kid, the clock
/// in whole seconds since 1970 (a function, so that the caller decides where the time comes from), the skew in
/// seconds, the token types it admits, and the `tempus` whitelist.
#[derive(Clone)]
pub struct Verifier {
    pub producer_key: Vec<u8>,
    pub kid: Vec<u8>,
    pub clock: Arc<dyn Fn() -> i64 + Send + Sync>,
    pub skew: i64,
    pub types: Vec<String>,
    /// The peer id (the SHA-512 of the public key, 64 bytes) of every bridge and sentinel this client accepts (design
    /// sections 4 and 9: a peer whose token says tempus_bridge or tempus_sentinel must have one of these ids, and a
    /// peer that has one of them must present such a token). An empty list accepts no bridge and no sentinel. None:
    /// the rule is not applied at all, which is only for a program that never treats a peer as a bridge or a
    /// sentinel, because without the rule any holder of such a token is believed.
    pub whitelist: Option<Vec<Vec<u8>>>,
}

impl Verifier {
    pub fn new(producer_key: Vec<u8>, kid: Vec<u8>, clock: Arc<dyn Fn() -> i64 + Send + Sync>, skew: i64, whitelist: Option<Vec<Vec<u8>>>) -> Verifier {
        Verifier { producer_key, kid, clock, skew, types: PEER_TYPES.iter().map(|s| s.to_string()).collect(), whitelist }
    }

    /// The token's fields when the descriptor verifies; Refused(reason) otherwise. The checks are made in the node's
    /// order: the field bounds; the channel binding, when `peer_key` is given (the key of the handshake, the 1568
    /// bytes the peer proved it holds: it must be the descriptor's `pub`; without this check a peer that holds one key
    /// could present the descriptor and the token of another); the token's structure; the kid, with the reason
    /// "key_rotated" for a token under another one, whatever else is wrong with it (a signature under a key this
    /// verifier does not hold cannot be judged); the time window; `sub`; the whitelist rule in both directions, when a
    /// handshake key and a whitelist are given; the id hash; the producer's signature, with the context string
    /// "tempus/2 token". An entry of a reply has no connection, so it is checked without a handshake key.
    pub fn check_descriptor(&self, d: &Descriptor, peer_key: Option<&[u8]>) -> Result<TokenFields, Refused> {
        check_descriptor(d)?;
        if let Some(key) = peer_key {
            if key != d.public_key.as_slice() {
                return Err(Refused::new("the advert's pub is not the key of the handshake"));
            }
        }
        let token = read_token(&d.token)?;
        let fields = token.fields;
        let now = (self.clock)();
        if fields.kid != self.kid {
            return Err(Refused::new("key_rotated"));
        }
        if now < fields.nbf - self.skew {
            return Err(Refused::new("the token is not valid yet"));
        }
        if now >= fields.exp + self.skew {
            return Err(Refused::new("the token has expired"));
        }
        if fields.sub != d.public_key {
            return Err(Refused::new("sub is not the peer's key"));
        }
        if !self.types.contains(&fields.typ) {
            return Err(Refused::new("typ is not allowed"));
        }
        if let (Some(key), Some(list)) = (peer_key, &self.whitelist) {
            let why = whitelist_why(&fields.typ, list.contains(&sha512(key)));
            if !why.is_empty() {
                return Err(Refused::new(why));
            }
        }
        if sha512(&d.public_key) != d.id {
            return Err(Refused::new("id is not the SHA-512 of pub"));
        }
        let verified = DsaPublicKey::from_bytes(&self.producer_key).map(|k| k.verify(&token.payload, &token.sig, TOKEN_CONTEXT)).unwrap_or(false);
        if !verified {
            return Err(Refused::new("the signature does not verify"));
        }
        Ok(fields)
    }

    /// An entry of a shuffle or sample frame for `store`: the descriptor verifies and its token's type is the store's.
    pub fn check_entry(&self, e: &Entry, store: &str) -> Result<(), Refused> {
        let fields = self.check_descriptor(&e.d, None)?;
        if fields.typ != store {
            return Err(Refused::new("the entry's typ is not the store's"));
        }
        Ok(())
    }
}

// ---------------------------------------------------------------- outcomes
fn show_term(t: &Term) -> String {
    match t {
        Term::Atom(s) => s.clone(),
        Term::Int(n) => n.to_string(),
        Term::BigInt { negative, magnitude } => {
            let top_first: Vec<u8> = magnitude.iter().rev().copied().collect();
            format!("{}0x{}", if *negative { "-" } else { "" }, hex(&top_first))
        }
        Term::Float(f) => format!("{:?}", f),
        Term::Binary(b) => hex(b),
        Term::BitString { bytes, bits } => format!("{}:{}", hex(bytes), bits),
        Term::Tuple(items) => format!("({})", items.iter().map(show_term).collect::<Vec<_>>().join(",")),
        Term::List(l) => format!("[{}]", l.iter().map(show_term).collect::<Vec<_>>().join(",")),
        Term::ImproperList { items, tail } => {
            format!("[{}|{}]", items.iter().map(show_term).collect::<Vec<_>>().join(","), show_term(tail))
        }
        Term::Map(m) => {
            if let Some(Term::Binary(id)) = m.get("id") {
                return hex(&id[..id.len().min(8)]);
            }
            format!("{{{}}}", m.iter().map(|(k, v)| format!("{}={}", k, show_term(v))).collect::<Vec<_>>().join(","))
        }
        Term::Pairs(ps) => {
            format!("{{{}}}", ps.iter().map(|(k, v)| format!("{}={}", show_term(k), show_term(v))).collect::<Vec<_>>().join(","))
        }
        Term::Opaque(b) => format!("#{}", hex(b)),
    }
}

fn show_descriptor(d: &Descriptor) -> String {
    hex(&d.id[..d.id.len().min(8)])
}

fn show_entries(entries: &[Entry]) -> String {
    format!("[{}]", entries.iter().map(|e| format!("{}:{}", e.age, show_descriptor(&e.d))).collect::<Vec<_>>().join(","))
}

/// The fields of a frame as `name=value` texts, in name order.
fn shown_fields(f: &Frame) -> Vec<String> {
    let mut m: BTreeMap<String, String> = BTreeMap::new();
    match f {
        Frame::Advert(d) => {
            m.insert("d".into(), show_descriptor(d));
        }
        Frame::KeyRotated { kid } => {
            m.insert("kid".into(), hex(kid));
        }
        Frame::Shuffle { store, entries } | Frame::ShuffleReply { store, entries } | Frame::SampleReply { store, entries } => {
            m.insert("store".into(), store.clone());
            m.insert("entries".into(), show_entries(entries));
        }
        Frame::Sample { store, n } => {
            m.insert("store".into(), store.clone());
            m.insert("n".into(), n.to_string());
        }
        Frame::Done => {}
        Frame::Other { fields, .. } => {
            for (k, v) in fields {
                m.insert(k.clone(), show_term(v));
            }
        }
    }
    m.into_iter().map(|(k, v)| format!("{}={}", k, v)).collect()
}

/// What happened on one connection, as plain values. Expected behaviour of a peer is never an error.
///
/// ```text
///     what   "reply"        dialing: a reply frame arrived (frame, body)
///            "served"       listening: the peer was admitted and its request read (frame, body); `sent` says what
///                           went back: "reply" or "close"
///            "key_rotated"  the peer answered this side's advert with key_rotated, where its reply (dialing) or its
///                           request (listening) was due; `kid` is the kid it named
///            "refused"      THIS side refused the peer or its frame; `reason` says why ("key_rotated": this side
///                           sent the frame)
///            "closed"       the connection closed before the exchange was complete
///            "timeout"      nothing came within the time allowed
///            "handshake_failed"  no tempus/2 session: the PQNoise handshake failed (dialing: the peer is not the holder
///                           of the key dialed), or the first sealed message did not open
///            "unreachable"  dialing: no TCP connection, or a key that cannot be dialed
///     stage  where it ended: "handshake", "advert", "request", "reply", "done"
///     advert the peer's descriptor, once its advert was read (also when it was then refused)
///     typ    the type in the peer's token, once the advert verified
/// ```
#[derive(Debug, Clone)]
pub struct Outcome {
    pub what: String,
    pub stage: String,
    pub reason: String,
    pub frame: Option<Frame>,
    pub body: Vec<u8>,
    pub advert: Option<Descriptor>,
    pub typ: String,
    pub kid: Option<Vec<u8>>,
    pub sent: String,
}

impl Outcome {
    pub fn new(what: &str, stage: &str, reason: &str) -> Outcome {
        Outcome { what: what.into(), stage: stage.into(), reason: reason.into(), frame: None, body: Vec::new(), advert: None,
                  typ: String::new(), kid: None, sent: String::new() }
    }

    /// One deterministic line: nothing of the wall clock. It has the form of the other extensions' lines.
    pub fn line(&self) -> String {
        let mut parts = vec![self.what.clone()];
        if self.what != "reply" && self.what != "served" {
            parts.push(format!("at={}", self.stage));
        }
        if let Some(f) = &self.frame {
            parts.push(f.kind().to_string());
            parts.extend(shown_fields(f));
        }
        if !self.sent.is_empty() {
            parts.push(format!("sent={}", self.sent));
        }
        if let Some(kid) = &self.kid {
            parts.push(format!("kid={}", hex(kid)));
        }
        if let Some(d) = &self.advert {
            parts.push(format!("peer={}", show_descriptor(d)));
        }
        if !self.typ.is_empty() {
            parts.push(format!("typ={}", self.typ));
        }
        if !self.reason.is_empty() {
            parts.push(format!("reason=\"{}\"", self.reason));
        }
        parts.join(" ")
    }
}

/// The frame of a body that was read, as one line in the form of an Outcome's (for a tool that shows a frame).
pub fn frame_line(f: &Frame) -> String {
    let mut parts = vec![f.kind().to_string()];
    parts.extend(shown_fields(f));
    parts.join(" ")
}
