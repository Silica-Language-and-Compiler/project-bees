//! One tempus/2 connection of a node (design sections 4, 5, 8 and 10; development-plan/semp-pqnoise.md 14.12), dialed
//! or accepted: the same until the request. The order, the checks, the audit events and their texts are those of
//! src/tempus/dangerous_bees_tempus_conn.silica and of the session link under it (src/trust/bees_pq_link.silica), as
//! the Python extension's node writes them (bees_tempus_node.py, bees_tempus_peer.py). Any violation closes with no reply (the
//! one exception is key_rotated) and writes one audit line. An audit line about a connection names the PROVEN peer: from
//! the moment the pqIK handshake has completed, `peer=` is the first 16 hex digits of the SHA-512 of the ML-KEM-1024
//! key the handshake proved for the other side (accepted: the initiator's static key; dialed: the key that was
//! dialed), never the id of an advert, a descriptor or a frame: a caller could otherwise write another peer's id into
//! this node's log (the owner's decision of 2026-12-22). `peer=-` stays on the lines of the handshake itself
//! (pq_established, pq_refused, pq_handshake_timeout) and on inflight_refused, clock_refused and clock_stopped, which
//! the Silica node writes before it has the key of the handshake. A connection runs on a thread of its own, with the values
//! of ConnValues, and blocks only on its own connection, which has ONE time bound from the dial or the accept to the
//! close (ruling NQ-14). It reaches the node only by sending messages to the node's thread.
use super::admit::{self, body_kind_with, read_frame, why_refused_with, DEPTH_CEILING};
use super::config::PeerType;
use super::{Answer, Msg, NodeEvent, Shared};
use crate::crypto::{hex, sha512};
use crate::frames::{self, frame, read_token, Descriptor, Frame, ENTRIES_MAX, PUB_BYTES};
use crate::pqnoise::Failed;
use crate::wire::{established, Conn, ReadResult, PQ_REFUSED, PQ_TIMEOUT};
use std::net::{SocketAddr, TcpStream};
use std::sync::mpsc::{channel, Sender};
use std::sync::Arc;
use std::time::Instant;

/// What a connection works with: copied from the node when the connection was dialed or accepted.
pub(crate) struct ConnValues {
    pub(crate) cid: usize,
    pub(crate) dialed: bool,
    pub(crate) advert: Vec<u8>,
    pub(crate) token: Vec<u8>,
    pub(crate) kid: Vec<u8>,
    pub(crate) producer_key: Vec<u8>,
    pub(crate) now: i64,
    pub(crate) skew: i64,
    /// The most entries a frame may hold: the store's shuffle length when dialed, the greatest of the three when accepted.
    pub(crate) count: usize,
    /// When shuffle_timeout_ms has passed, on the machine's monotonic clock.
    pub(crate) deadline: Instant,
}

pub(crate) enum DialOutcome {
    /// The reply (None for a reply frame that is not of tempus/2's own kinds: done, result), the admitted peer, its
    /// token's type, and the reply's body as received.
    Reply(Option<Frame>, Descriptor, String, Vec<u8>),
    /// The audit event that ended it, or connect_failed.
    Failed(String),
    KeyRotated(Vec<u8>),
    /// Admitted, but the admitted peer's id is not the callee's: closed before the request, nothing sent. The peer
    /// that answered.
    UnexpectedPeer(Descriptor),
}

pub(crate) struct NodeConn {
    shared: Arc<Shared>,
    tx: Sender<Msg>,
    v: ConnValues,
    conn: Option<Conn>,
    peer: Option<Descriptor>,
    /// The key of the handshake: the 1568 bytes the peer proved it holds.
    peer_key: Vec<u8>,
    /// The peer as this connection's audit lines name it: the first 8 bytes of the SHA-512 of `peer_key`, in hex. None
    /// ("-") until the handshake's own line is written, and on a connection closed at once after its handshake.
    proven: Option<String>,
    listed: Option<usize>,
    token_verified: bool,
    /// True while the node counts this accepted connection as served.
    counted: bool,
    /// A dialed connection: true once its request was sent (a callee that fails after this is not lost: ruling NQ-24).
    sent: bool,
}

impl NodeConn {
    pub(crate) fn new(shared: Arc<Shared>, tx: Sender<Msg>, v: ConnValues) -> NodeConn {
        NodeConn { shared, tx, v, conn: None, peer: None, peer_key: Vec::new(), proven: None, listed: None, token_verified: false, counted: false, sent: false }
    }

    fn tag(&self) -> String {
        format!("{}{}", if self.v.dialed { "d" } else { "a" }, self.v.cid)
    }

    fn audit(&self, event: &str, what: &str) {
        let p = self.proven.as_deref().unwrap_or("-");
        self.shared.say(&format!("[tempus audit] {} peer={} {} {}", event, p, what, self.tag()));
    }

    /// The count of accepted connections in hand falls when the connection ends, before its close is complete.
    fn finish(&mut self) {
        if self.counted {
            self.counted = false;
            let _ = self.tx.send(Msg::ConnEnded);
        }
        if let Some(mut c) = self.conn.take() {
            c.close();
        }
    }

    /// A refusal that is the peer's doing: one audit line, the close, and for an accepted peer (the key of its
    /// handshake is known) the node is told (ruling NQ-19).
    fn refuse(&mut self, event: &str, what: &str) -> DialOutcome {
        self.audit(event, what);
        self.finish();
        if !self.v.dialed && self.peer_key.len() == PUB_BYTES {
            // the descriptor goes with it only when the token verified: a node that serves calls may then give the peer
            // an entry in its table (bees_tempus_bridge's conn_refused)
            let peer = if self.token_verified { self.peer.clone() } else { None };
            let _ = self.tx.send(Msg::PeerRefused { event: event.to_string(), peer_id: sha512(&self.peer_key), peer, cid: self.v.cid });
        }
        DialOutcome::Failed(event.to_string())
    }

    /// The next frame's body, or how the connection ended while it was waited for.
    fn next(&mut self, stage: &str) -> Result<Vec<u8>, DialOutcome> {
        let got = match self.conn.as_mut() {
            Some(c) => c.read(),
            None => ReadResult::Closed(String::new()),
        };
        match got {
            ReadResult::Frame(body) => Ok(body),
            ReadResult::Oversize => Err(self.refuse("protocol_error", "frame refused before decoding: too_large")),
            ReadResult::Timeout => Err(self.refuse("timeout", &format!("stage {}", stage))),
            ReadResult::Closed(_) | ReadResult::HandshakeFailed(_) => {
                self.audit("closed_by_peer", &format!("stage {}", stage));
                self.finish();
                Err(DialOutcome::Failed("closed_by_peer".into()))
            }
        }
    }

    /// The kind of a body as the connection takes it: a frame of tempus/2 nested at most 6, a call, cast or result at
    /// most the ceiling 128 (the node holds a call or cast to its own term_depth_max), naming atoms the node holds.
    fn kind(&self, body: &[u8]) -> Result<String, String> {
        body_kind_with(body, DEPTH_CEILING, &self.shared.atoms)
    }

    fn send(&mut self, body: &[u8]) {
        if let (Some(c), Ok(b)) = (self.conn.as_mut(), frame(body)) {
            c.send(&b);
        }
    }

    // ---------------------------------------------------------------- the session
    /// The PQNoise handshake, with its audit line. False when no session came about (the line, if any, is written). A
    /// connection that ends before its first sealed message leaves no line, as on the Silica node: until then nothing
    /// says who the peer is, and anyone can open and close a connection.
    fn handshake(&mut self, stream: TcpStream, key: Option<&[u8]>) -> bool {
        match Conn::open(stream, &self.shared.key, &self.v.token, !self.v.dialed, self.v.deadline, key) {
            Ok(c) => {
                self.peer_key = c.peer_key().to_vec();
                let pid = sha512(&self.peer_key);
                self.listed = self.shared.whitelist.iter().position(|w| *w == pid);
                self.conn = Some(c);
                self.audit("pq_established", &established(!self.v.dialed));
                true
            }
            Err(why) => {
                match why {
                    Failed::Timeout => self.audit("pq_handshake_timeout", PQ_TIMEOUT),
                    Failed::Refused(_) => self.audit("pq_refused", PQ_REFUSED),
                    Failed::Closed(_) => {}
                }
                self.finish();
                false
            }
        }
    }

    /// From here on every audit line of the connection names the proven peer, whatever its advert claims. Called once
    /// the handshake's own line is written and before the peer's advert is read.
    fn prove(&mut self) {
        self.proven = Some(hex(&sha512(&self.peer_key)[..8]));
    }

    // ---------------------------------------------------------------- admission, the same at both ends
    /// Ok when the peer is admitted; else how the connection ended. This side's advert goes at once (a dialer's is the
    /// first sealed message of the session; a listener has read that message by now, see Conn::open). There is no
    /// challenge and no response: the session is the proof of possession.
    fn admit(&mut self) -> Result<(), DialOutcome> {
        let mine = self.v.advert.clone();
        self.send(&mine);
        let first = self.next("advert")?;
        if self.kind(&first).ok().as_deref() != Some("advert") {
            return Err(self.refuse("protocol_error", "the first frame is not an advert"));
        }
        let d = match read_frame(&first, self.v.count) {
            Ok(Frame::Advert(d)) => d,
            Ok(_) => return Err(self.refuse("protocol_error", "the first frame is not an advert")),
            Err(why) => return Err(self.refuse("protocol_error", &why)),
        };
        self.peer = Some(d.clone());
        // the channel binding: without it a peer that holds one key could present the descriptor and the token of another
        if d.public_key != self.peer_key {
            return Err(self.refuse("binding_refused", "the advert's pub is not the key of the handshake"));
        }
        let p = admit::pre(&d, &self.v.kid, self.v.now, self.v.skew, None);
        if p.why == admit::ROTATED {
            // the one exception to silence (ruling OQ-10). What the peer still sends is read and dropped until it closes
            // or the bound passes: closing with its bytes unread would reset the connection and could destroy the frame
            if let Ok(body) = frames::key_rotated(&self.v.kid) {
                self.send(&body);
            }
            self.audit("key_rotated", "the peer's token is under another kid; it was told the current one");
            if let Some(c) = self.conn.as_mut() {
                c.drain();
            }
            self.finish();
            return Err(DialOutcome::Failed("key_rotated_sent".into()));
        }
        if !p.why.is_empty() {
            return Err(self.refuse("admission_refused", &p.why));
        }
        let typ = p.fields.as_ref().map(|f| f.typ.clone()).unwrap_or_default();
        let wl = admit::whitelist(&typ, self.listed.is_some());
        if !wl.is_empty() {
            return Err(self.refuse("whitelist_reject", wl));
        }
        let keys = admit::keys(&d, &p.payload, &p.sig, &self.v.producer_key);
        if !keys.is_empty() {
            return Err(self.refuse("admission_refused", keys));
        }
        self.token_verified = true;
        let how = match self.listed {
            Some(k) => format!(", tempus whitelist entry {}", k),
            None => ", token and handshake".to_string(),
        };
        self.audit("admitted", &format!("{}{}", typ, how));
        Ok(())
    }

    /// The body read after admission, unless it is the peer's key_rotated frame: a peer that refuses THIS node's token
    /// under another kid says so where its next frame is read (a dialer reads it in place of the reply, a listener in
    /// place of the request).
    fn rotated_or(&mut self, body: Vec<u8>) -> Result<Vec<u8>, DialOutcome> {
        if self.kind(&body).ok().as_deref() != Some("key_rotated") {
            return Ok(body);
        }
        let named = match read_frame(&body, self.v.count) {
            Ok(Frame::KeyRotated { kid }) => kid,
            Ok(_) => return Err(self.refuse("protocol_error", "not a key_rotated frame")),
            Err(why) => return Err(self.refuse("protocol_error", &why)),
        };
        self.audit("key_rotated", "the peer says this node's token is under another kid than its current one");
        self.finish();
        if !self.v.dialed {
            let _ = self.tx.send(Msg::Report(NodeEvent::KeyRotated { kid: named.clone(), dialed: false }));
        }
        Err(DialOutcome::KeyRotated(named))
    }

    /// Every entry of a received frame is verified without contact before the node sees the frame (ruling OQ-4): one
    /// that does not verify refuses the whole frame.
    fn entries(&mut self, body: &[u8]) -> Result<Frame, DialOutcome> {
        let f = match read_frame(body, self.v.count) {
            Ok(f) => f,
            Err(why) => return Err(self.refuse("protocol_error", &why)),
        };
        let store = f.store().and_then(PeerType::from_name);
        let list: Vec<Descriptor> = f.entries().map(|l| l.iter().map(|e| e.d.clone()).collect()).unwrap_or_default();
        for (k, d) in list.iter().enumerate() {
            let why = admit::entry(d, &self.v.kid, &self.v.producer_key, self.v.now, self.v.skew, store);
            if !why.is_empty() {
                return Err(self.refuse("entry_refused", &format!("entry {}: {}", k, why)));
            }
        }
        Ok(f)
    }

    // ---------------------------------------------------------------- an accepted connection
    /// `close_with`: the audit event with which the connection is closed at once after its handshake (the node is at
    /// inflight_max, waits for its clock, or has stopped). Otherwise the node counts the connection as served.
    pub(crate) fn accepted(mut self, stream: TcpStream, close_with: Option<&'static str>) {
        self.counted = close_with.is_none();
        if !self.handshake(stream, None) {
            return;
        }
        if let Some(event) = close_with {
            let what = match event {
                "inflight_refused" => "more accepted connections than inflight_max: closed at once",
                "clock_refused" => "the system clock cannot be read: closed at once",
                _ => "the node stopped after its system clock went back: closed at once",
            };
            // peer=-, as on the Silica node, which closes such a connection before it has the key of the handshake
            self.audit(event, what);
            self.finish();
            return;
        }
        self.prove();
        if self.admit().is_err() {
            return;
        }
        let body = match self.next("request").and_then(|b| self.rotated_or(b)) {
            Ok(b) => b,
            Err(_) => return,
        };
        let d = match self.peer.clone() {
            Some(d) => d,
            None => return self.finish(),
        };
        let typ = read_token(&d.token).map(|t| t.fields.typ).unwrap_or_default();
        let kind = self.kind(&body);
        let request = match kind.as_deref() {
            Ok("shuffle") => match self.entries(&body) {
                Ok(f) => Some(f),
                Err(_) => return,
            },
            Ok("sample") => match read_frame(&body, ENTRIES_MAX) {
                Ok(f) => Some(f),
                Err(why) => {
                    self.refuse("protocol_error", &why);
                    return;
                }
            },
            Ok("call") | Ok("cast") => None,
            _ => {
                // a frame of no request kind: the test-only tick and clock frames are refused here like any other; a
                // result, an advert and the like are sound and no request (unknown kind), or too deep for their kind
                let why = why_refused_with(&body, DEPTH_CEILING, &self.shared.atoms);
                self.refuse("protocol_error", &format!("not a request: {}", why));
                return;
            }
        };
        // a served call waits here for the node, which always answers: by the call timeout at the latest
        let (reply_tx, reply_rx) = channel();
        let asked = self.tx.send(Msg::Request { frame: request, body, peer: d, typ, cid: self.v.cid, reply: reply_tx });
        if asked.is_ok() {
            if let Ok(Answer::Reply(reply)) = reply_rx.recv() {
                self.send(&reply);
            }
        }
        self.finish();
    }

    // ---------------------------------------------------------------- a dialed connection
    /// The outcome, and whether the request had been sent when it ended. `key`: the public key of the peer dialed (a
    /// tempus/2 connection is dialed to a key: a sentinel's is in the configuration, any other peer's in its
    /// descriptor). `expect`: the callee's id for a call (the request goes to that peer or to no one), None for
    /// gossip's own dials.
    pub(crate) fn dial(mut self, addr: &str, key: &[u8], request: &[u8], expect: Option<&[u8]>) -> (DialOutcome, bool) {
        let out = self.dial_request(addr, key, request, expect);
        (out, self.sent)
    }

    fn dial_request(&mut self, addr: &str, key: &[u8], request: &[u8], expect: Option<&[u8]>) -> DialOutcome {
        let failed = || DialOutcome::Failed("connect_failed".into());
        let target: SocketAddr = match addr.parse() {
            Ok(a) => a,
            Err(_) => return failed(),
        };
        let left = self.v.deadline.saturating_duration_since(Instant::now());
        if left.is_zero() {
            return failed();
        }
        let stream = match TcpStream::connect_timeout(&target, left) {
            Ok(s) => s,
            Err(_) => return failed(),
        };
        if !self.handshake(stream, Some(key)) {
            return failed();
        }
        self.prove();
        if let Err(ended) = self.admit() {
            return ended;
        }
        let d = match self.peer.clone() {
            Some(d) => d,
            None => return DialOutcome::Failed("closed".into()),
        };
        // the id admission established (SHA-512 of the handshake's key, checked against the advert), never one a frame claims
        if expect.is_some_and(|want| d.id != want) {
            self.finish();
            return DialOutcome::UnexpectedPeer(d);
        }
        let typ = read_token(&d.token).map(|t| t.fields.typ).unwrap_or_default();
        self.send(request);
        self.sent = true;
        let body = match self.next("reply").and_then(|b| self.rotated_or(b)) {
            Ok(b) => b,
            Err(how) => return how,
        };
        match self.kind(&body).ok().as_deref() {
            Some("shuffle_reply") | Some("sample_reply") => match self.entries(&body) {
                Ok(f) => {
                    self.finish();
                    DialOutcome::Reply(Some(f), d, typ, body)
                }
                Err(refused) => refused,
            },
            Some("done") | Some("result") => {
                self.finish();
                DialOutcome::Reply(None, d, typ, body)
            }
            _ => self.refuse("protocol_error", "the reply is not a reply frame"),
        }
    }
}
