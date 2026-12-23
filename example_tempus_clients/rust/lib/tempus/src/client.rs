//! The order of a connection (design sections 4 and 5; development-plan/semp-pqnoise.md 14.12): the handshake, the
//! dialer's advert, the listener's advert, one request, one reply; and `dial`.
//!
//! WHAT A DIALER MUST KNOW. pqIK is dialed to a KEY: the handshake cannot begin without the 1568-byte public key of the
//! peer, and it succeeds only with the holder of that key. So an address alone reaches nobody. A sentinel's key comes
//! from the application's configuration; every other peer's from its descriptor (`pub`).
use crate::admission::{Identity, Outcome, Verifier};
use crate::crypto::KEM_PUBLIC_BYTES;
use crate::etf::FRAME_MAX;
use crate::frames::{self, frame, read_any, read_body, Descriptor, Frame, ENTRIES_MAX};
use crate::pqnoise::Failed;
use crate::wire::{Conn, ReadResult};
use crate::Refused;
use std::net::{TcpStream, ToSocketAddrs};
use std::time::{Duration, Instant};

pub(crate) fn split_address(text: &str) -> Option<(String, u16)> {
    let i = text.rfind(':')?;
    let (host, port) = (&text[..i], &text[i + 1..]);
    if host.is_empty() {
        return None;
    }
    Some((host.to_string(), port.parse::<u16>().ok()?))
}

#[derive(Default)]
pub(crate) struct State {
    pub(crate) advert: Option<Descriptor>,
    pub(crate) typ: String,
}

pub(crate) fn end(conn: &mut Conn, what: &str, stage: &str, state: &State, reason: &str) -> Outcome {
    conn.close();
    let mut out = Outcome::new(what, stage, reason);
    out.advert = state.advert.clone();
    out.typ = state.typ.clone();
    out
}

pub(crate) fn end_read(conn: &mut Conn, result: ReadResult, stage: &str, state: &State) -> Outcome {
    match result {
        ReadResult::Oversize => end(conn, "refused", stage, state, "a frame above the ceiling"),
        ReadResult::Closed(why) => end(conn, "closed", stage, state, &why),
        ReadResult::Timeout => end(conn, "timeout", stage, state, ""),
        ReadResult::HandshakeFailed(why) => end(conn, "handshake_failed", stage, state, &why),
        ReadResult::Frame(_) => end(conn, "closed", stage, state, ""),
    }
}

/// The Outcome of a handshake that did not give a session.
pub(crate) fn no_session(why: Failed) -> Outcome {
    match why {
        Failed::Timeout => Outcome::new("timeout", "handshake", ""),
        Failed::Closed(text) | Failed::Refused(text) => Outcome::new("handshake_failed", "handshake", &text),
    }
}

/// Admission, the same at both ends (design sections 4 and 5; semp-pqnoise.md 14.12): this side's advert at once (a
/// dialer's is the first sealed message of the session; a listener has read that message by now, see Conn::open);
/// then the peer's advert, checked against the key of the handshake. A token under another kid is answered with the
/// one key_rotated frame, and what the peer still sends is then read and dropped until it closes. There is no
/// challenge and no response: the session is the proof of possession. Ok when the peer is admitted, else the Outcome.
/// `claim`: the advert to send in place of this peer's own (dial_with_advert, TEST ONLY); None sends its own.
pub(crate) fn admit(conn: &mut Conn, me: &Identity, addr: Option<&str>, verifier: &Verifier, state: &mut State, shuffle_length: usize,
                    claim: Option<&Descriptor>) -> Result<(), Outcome> {
    let mine = match claim.map(frames::advert).unwrap_or_else(|| me.advert(addr)).and_then(|b| frame(&b)) {
        Ok(b) => b,
        Err(e) => return Err(end(conn, "closed", "advert", state, &format!("internal error: {}", e.0))),
    };
    conn.send(&mine);
    let body = match conn.read() {
        ReadResult::Frame(body) => body,
        other => return Err(end_read(conn, other, "advert", state)),
    };
    let theirs = match read_body(&body, shuffle_length) {
        Ok(Frame::Advert(d)) => d,
        Ok(f) => return Err(end(conn, "refused", "advert", state, &format!("{} where advert was due", f.kind()))),
        Err(why) => return Err(end(conn, "refused", "advert", state, &why.0)),
    };
    state.advert = Some(theirs.clone());
    let peer_key = conn.peer_key().to_vec();
    match verifier.check_descriptor(&theirs, Some(&peer_key)) {
        Ok(fields) => state.typ = fields.typ,
        Err(why) => {
            if why.0 == "key_rotated" {
                // the one exception to silence (ruling OQ-10): one frame. What the peer still sends is then read and
                // dropped until it closes or this connection's bound passes: closing with its bytes unread could
                // reset the connection and destroy the frame before the peer has read it
                if let Ok(b) = frames::key_rotated(&verifier.kid).and_then(|b| frame(&b)) {
                    conn.send(&b);
                    conn.drain();
                }
            }
            return Err(end(conn, "refused", "advert", state, &why.0));
        }
    }
    Ok(())
}

/// The body read after admission, unless it is the peer's key_rotated frame: then the Outcome "key_rotated" at
/// `stage`, with the kid the peer named. A peer that refuses THIS side's token under another kid says so where its
/// next frame is read: a dialer reads it in place of the reply, a listener in place of the request.
pub(crate) fn rotated_or(conn: &mut Conn, body: Vec<u8>, stage: &str, state: &State) -> Result<Vec<u8>, Outcome> {
    if let Ok(Frame::KeyRotated { kid }) = read_body(&body, ENTRIES_MAX) {
        let mut out = end(conn, "key_rotated", stage, state, "");
        out.kid = Some(kid);
        return Err(out);
    }
    Ok(body)
}

/// Every entry of a shuffle or sample frame must verify before any of them is used; one that does not refuses the frame.
pub(crate) fn check_entries(f: &Frame, verifier: &Verifier) -> Result<(), Refused> {
    if let (Some(store), Some(entries)) = (f.store(), f.entries()) {
        for e in entries {
            verifier.check_entry(e, store).map_err(|why| Refused(format!("an entry does not verify: {}", why.0)))?;
        }
    }
    Ok(())
}

/// What a reply must be to be the reply of `request` (writing-a-tempus-client.md section 8): a sample is answered by a
/// sample_reply for the same store with at most the `n` asked for; a shuffle by a shuffle_reply for the same store; a
/// call by a result with the call's req_id. A request this function does not know (bytes another program wrote) is
/// not judged.
pub fn check_reply(request: &[u8], reply: &Frame) -> Result<(), Refused> {
    let rq = match read_any(request, ENTRIES_MAX) {
        Ok(f) => f,
        Err(_) => return Ok(()),
    };
    let due = |kind: &str| Refused(format!("{} where {} was due", reply.kind(), kind));
    match &rq {
        Frame::Sample { store, n } => match reply {
            Frame::SampleReply { store: s, entries } => {
                if s != store {
                    return Err(Refused::new("the reply is for another store than the request"));
                }
                if entries.len() as i64 > *n {
                    return Err(Refused::new("more entries than the sample asked for"));
                }
                Ok(())
            }
            _ => Err(due("sample_reply")),
        },
        Frame::Shuffle { store, .. } => match reply {
            Frame::ShuffleReply { store: s, .. } => {
                if s != store {
                    return Err(Refused::new("the reply is for another store than the request"));
                }
                Ok(())
            }
            _ => Err(due("shuffle_reply")),
        },
        Frame::Other { kind, fields } if kind == "call" => match fields.get("req_id") {
            Some(crate::etf::Term::Binary(id)) => frames::result_value(reply, id).map(|_| ()),
            _ => Ok(()),
        },
        _ => Ok(()),
    }
}

/// What `dial` takes beside the peer, its key, the identity and the verifier.
pub struct DialOptions {
    /// One bound for the whole connection. No default: the caller says.
    pub timeout: Duration,
    /// The shuffle length of the network this client joined.
    pub shuffle_length: usize,
    /// false leaves the entries of a reply unjudged; the caller must then check each with Verifier::check_entry.
    pub verify_entries: bool,
}

/// Connect to the TEMPUS peer at "host:port" whose public key is `key` (1568 bytes: a sentinel's from the
/// configuration, any other peer's from its descriptor), be admitted, send ONE request body and read one reply.
///
/// `request` is a body from frames::shuffle, frames::sample or frames::call_frame. `identity.addr` is the listen
/// address this peer advertises. The reply is checked against its request (check_reply) and every entry of it is
/// verified before the outcome says "reply". When `request` is a cast, no reply comes: the outcome is "closed" at
/// stage "reply".
///
/// Only the holder of `key` can complete the handshake, so the peer reached is the peer meant: its id is the SHA-512
/// of `key`. When another program listens at the address, the outcome is "handshake_failed" at "handshake". A key that
/// is not 1568 bytes is refused before anything is dialed: "unreachable" at "handshake".
pub fn dial(addr: &str, key: &[u8], identity: &Identity, verifier: &Verifier, request: &[u8], options: DialOptions) -> Outcome {
    dial_as(addr, key, identity, None, verifier, request, options)
}

/// TEST ONLY: `dial` under `identity`'s key, sending `advert` in place of the identity's own advert: a peer that
/// claims an id, a key or a token that is not its own. A node refuses such a peer at admission (an id that is not the
/// SHA-512 of pub, a pub that is not the key of the handshake); this exists so that a test can show it. A client
/// never sends an advert that is not its own.
#[doc(hidden)]
pub fn dial_with_advert(addr: &str, key: &[u8], identity: &Identity, advert: &Descriptor, verifier: &Verifier, request: &[u8],
                        options: DialOptions) -> Outcome {
    dial_as(addr, key, identity, Some(advert), verifier, request, options)
}

fn dial_as(addr: &str, key: &[u8], identity: &Identity, claim: Option<&Descriptor>, verifier: &Verifier, request: &[u8], options: DialOptions)
           -> Outcome {
    if key.len() != KEM_PUBLIC_BYTES {
        return Outcome::new("unreachable", "handshake", "the peer's key is not 1568 bytes");
    }
    let deadline = Instant::now() + options.timeout;
    let mut state = State::default();
    let unusable = || Outcome::new("unreachable", "handshake", "the address, the identity or the request cannot be used");
    let (host, port) = match split_address(addr) {
        Some(x) => x,
        None => return unusable(),
    };
    if identity.addr.as_deref().and_then(split_address).is_none() || request.len() > FRAME_MAX {
        return unusable();
    }
    let target = match (host.as_str(), port).to_socket_addrs().ok().and_then(|mut a| a.next()) {
        Some(a) => a,
        None => return Outcome::new("unreachable", "handshake", ""),
    };
    let stream = match TcpStream::connect_timeout(&target, options.timeout) {
        Ok(s) => s,
        Err(e) if e.kind() == std::io::ErrorKind::TimedOut => return Outcome::new("timeout", "handshake", ""),
        Err(_) => return Outcome::new("unreachable", "handshake", ""),
    };
    let mut conn = match Conn::open(stream, &identity.key, &identity.token, false, deadline, Some(key)) {
        Ok(c) => c,
        Err(why) => return no_session(why),
    };
    // the listener answers nothing before it has opened this side's first sealed message, the advert: a listener that
    // does not accept the session shows as a close where its advert was due
    if let Err(out) = admit(&mut conn, identity, None, verifier, &mut state, options.shuffle_length, claim) {
        return out;
    }
    match frame(request) {
        Ok(b) => conn.send(&b),
        Err(_) => return end(&mut conn, "closed", "request", &state, "internal error"),
    };
    let body = match conn.read() {
        ReadResult::Frame(body) => body,
        other => return end_read(&mut conn, other, "reply", &state),
    };
    let body = match rotated_or(&mut conn, body, "reply", &state) {
        Ok(b) => b,
        Err(out) => return out,
    };
    let judged = read_any(&body, options.shuffle_length).and_then(|f| {
        check_reply(request, &f)?;
        if options.verify_entries {
            check_entries(&f, verifier)?;
        }
        Ok(f)
    });
    let mut out = match judged {
        Ok(f) => {
            let mut out = end(&mut conn, "reply", "done", &state, "");
            out.frame = Some(f);
            out
        }
        Err(why) => end(&mut conn, "refused", "reply", &state, &why.0),
    };
    out.body = body;
    out
}
