// One tempus/2 connection of a node (design sections 4, 5, 8 and 10; development-plan/semp-pqnoise.md 14.12), dialed or
// accepted: the same until the request. The order, the checks, the audit events and their texts are those of
// src/tempus/dangerous_bees_tempus_conn.silica and of the session link under it (src/trust/bees_pq_link.silica), as
// the Python extension's node writes them (example_tempus_clients/python/lib/bees_tempus_node.py). Any violation
// closes with no reply (the one exception is key_rotated) and writes one audit line. A connection that ends before
// its first sealed message has opened leaves no line unless it ends as pq_refused or pq_handshake_timeout: until then
// nothing says who the peer is. It runs on a thread of its own, with the values of ConnValues, and blocks only on its
// own connection, which has ONE time bound from the dial or the accept to the close (ruling NQ-14).
// The peer an audit line names is the PROVEN one: the first 16 hex digits of the SHA-512 of the ML-KEM-1024 key the
// handshake proved for the other side (accepted: the initiator's static key; dialed: the key that was dialed). It is
// had before the peer's advert is read, and it is never read from an advert, a descriptor or a frame: a caller cannot
// put another peer's id into this node's lines. `peer=-` stays where no handshake has completed (pq_refused,
// pq_handshake_timeout), on pq_established, and on the three lines of a connection closed at once when its session is
// up (inflight_refused, clock_refused, clock_stopped), as on the Silica node and the Python node.
import Darwin
import TempusClient

/// What a connection works with: copied from the node when the connection was dialed or accepted.
struct ConnValues: Sendable {
    let cid: Int
    let dialed: Bool
    let advert: Bytes
    let token: Bytes
    let kid: Bytes
    let producerKey: Bytes
    let now: Int64
    let skew: Int64
    /// The most entries a frame may hold: the store's shuffle length when dialed, the greatest of the three when accepted.
    let count: Int
    /// The value of the monotonic clock at which shuffle_timeout_ms has passed.
    let deadline: Double
}

enum DialOutcome: Sendable {
    /// The reply (nil for a reply frame that is not of tempus/2's own kinds: done, result), its body as received, the
    /// admitted peer and its token's type.
    case reply(Frame?, body: Bytes, peer: Descriptor, typ: String)
    /// The audit event that ended it, or connect_failed. `sent`: the connection had come as far as the request (the
    /// request was sent, or this node had answered the peer's advert with key_rotated), the connection actor's m of 61.
    case failed(String, sent: Bool)
    case keyRotated(kid: Bytes)
    /// Admitted, but the admitted peer's id is not the callee's: closed before the request, nothing sent. The peer that
    /// answered.
    case unexpectedPeer(Descriptor)
}

final class NodeConnection {
    let node: TempusNode
    let v: ConnValues
    private var conn: Conn?
    private var peer: Descriptor?
    /// The key of the handshake: the 1568 bytes the peer proved it holds. Empty until the session is established.
    private var peerKey: Bytes = []
    /// The proven peer: the SHA-512 of `peerKey`. nil until the session is established and the connection goes on to
    /// admission; every audit line from then on names it.
    private var proven: Bytes?
    private var listed: Int?
    private var tokenVerified = false
    /// Phase 10 or later of the connection actor: the request was sent, or key_rotated was (ruling NQ-24's "before an
    /// answer": a callee lost before this is removed, after it is not).
    private var late = false
    private var onClose: (() -> Void)?

    init(node: TempusNode, v: ConnValues) {
        self.node = node
        self.v = v
    }

    private var tag: String { (v.dialed ? "d" : "a") + String(v.cid) }
    /// The kind of a frame as the connection actor reads it, with the atoms this node holds.
    private func kind(_ body: Bytes) -> (kind: String?, why: String) { bodyKind(body, atoms: node.atoms) }

    private func audit(_ event: String, _ what: String) {
        let p = proven.map { hex(Array($0.prefix(8))) } ?? "-"
        node.say("[tempus audit] \(event) peer=\(p) \(what) \(tag)")
    }

    private func finish() {
        onClose?()
        onClose = nil
        conn?.close()
        conn = nil
    }

    /// A refusal that is the peer's doing: one audit line, the close, and for an accepted peer (its key is the
    /// handshake's) the node is told (ruling NQ-19).
    private func refuse(_ event: String, _ what: String) -> DialOutcome {
        audit(event, what)
        finish()
        if !v.dialed && peerKey.count == publicKeyBytes {
            let exp = tokenVerified ? peer.flatMap { try? readToken($0.token).fields.exp } : nil
            node.refusedPeer(event: event, peerId: proven ?? sha512(peerKey), tokenExp: exp, cid: v.cid)
        }
        return .failed(event, sent: late)
    }

    private enum Next { case body(Bytes), ended(DialOutcome) }

    /// The next frame's body, or how the connection ended while it was waited for.
    private func next(_ stage: String) -> Next {
        switch conn!.read() {
        case .frame(let body): return .body(body)
        case .oversize: return .ended(refuse("protocol_error", "frame refused before decoding: too_large"))
        case .timeout: return .ended(refuse("timeout", "stage " + stage))
        case .closed, .handshakeFailed:
            audit("closed_by_peer", "stage " + stage)
            finish()
            return .ended(.failed("closed_by_peer", sent: late))
        }
    }

    private func send(_ body: Bytes) { conn?.send(be32(body.count) + body) }

    // ---------------------------------------------------------------- the session
    /// The PQNoise handshake with its audit line. False when no session came about (the line, if any, is written).
    /// `key`: the public key of the peer dialed; empty for an accepted connection.
    private func handshake(_ fd: Int32, key: Bytes) -> Bool {
        switch pqOpen(fd: fd, key: node.key, token: v.token, server: !v.dialed, deadline: v.deadline, peerKey: key) {
        case .success(let c):
            conn = c
            peerKey = c.peerKey
            listed = node.whitelist.firstIndex(of: sha512(peerKey))
            audit("pq_established", establishedText(server: !v.dialed))
            return true
        case .failure(let why):
            // a connection that ends before its first sealed message leaves no line, as on the Silica node
            if why.event != "closed_by_peer" { audit(why.event, why.what) }
            onClose?()
            onClose = nil
            return false
        }
    }

    // ---------------------------------------------------------------- admission, the same at both ends
    /// nil when the peer is admitted; else how the connection ended. This side's advert goes at once (a dialer's is
    /// the first sealed message of the session; a listener has read that message by now); then the peer's advert is
    /// read and checked against the key of the handshake. There is no challenge and no response: the session is the
    /// proof of possession.
    private func admit() -> DialOutcome? {
        // the proven peer, before its advert is read: every line from here names it
        proven = sha512(peerKey)
        send(v.advert)
        let first: Bytes
        switch next("advert") {
        case .body(let b): first = b
        case .ended(let how): return how
        }
        guard kind(first).kind == "advert" else { return refuse("protocol_error", "the first frame is not an advert") }
        guard case .advert(let d)? = readFrame(first, count: v.count).frame else {
            return refuse("protocol_error", readFrame(first, count: v.count).why)
        }
        peer = d
        // the channel binding: without it a peer that holds one key could present the descriptor and the token of another
        guard d.pub == peerKey else { return refuse("binding_refused", "the advert's pub is not the key of the handshake") }
        let p = Admission.pre(d, kid: v.kid, now: v.now, skew: v.skew, want: nil)
        if p.why == Admission.rotated {
            // the one exception to silence (ruling OQ-10). What the peer still sends is read and dropped until it closes or
            // the bound passes: closing with its bytes unread would reset the connection and could destroy the frame
            if let body = try? keyRotated(kid: v.kid) { send(body) }
            late = true
            audit("key_rotated", "the peer's token is under another kid; it was told the current one")
            conn?.drain()
            finish()
            return .failed("key_rotated_sent", sent: late)
        }
        if !p.why.isEmpty { return refuse("admission_refused", p.why) }
        let wl = Admission.whitelist(typ: p.fields!.typ, listed: listed != nil)
        if !wl.isEmpty { return refuse("whitelist_reject", wl) }
        let keys = Admission.keys(d, payload: p.payload, sig: p.sig, producerKey: v.producerKey)
        if !keys.isEmpty { return refuse("admission_refused", keys) }
        tokenVerified = true
        audit("admitted", p.fields!.typ + (listed.map { ", tempus whitelist entry \($0)" } ?? ", token and handshake"))
        return nil
    }

    /// The frame read after admission, unless it is the peer's key_rotated frame (it refuses THIS node's token under
    /// another kid: a dialer reads it in place of the reply, a listener in place of the request): then the audit line,
    /// the application is told, and the connection has ended.
    private func rotated(_ body: Bytes) -> DialOutcome? {
        guard kind(body).kind == "key_rotated" else { return nil }
        guard case .keyRotated(let named)? = readFrame(body, count: v.count).frame else {
            return refuse("protocol_error", readFrame(body, count: v.count).why)
        }
        audit("key_rotated", "the peer says this node's token is under another kid than its current one")
        finish()
        if !v.dialed { node.report(.keyRotated(kid: named, dialed: false)) }
        return .keyRotated(kid: named)
    }

    /// Every entry of a received frame is verified without contact before the node sees the frame (ruling OQ-4): one
    /// that does not verify refuses the whole frame. nil when all verify.
    private func entries(_ body: Bytes) -> (frame: Frame?, refused: DialOutcome?) {
        let r = readFrame(body, count: v.count)
        guard let f = r.frame, let store = f.store, let list = f.entries else { return (nil, refuse("protocol_error", r.why)) }
        for (k, e) in list.enumerated() {
            let why = Admission.entry(e.d, kid: v.kid, producerKey: v.producerKey, now: v.now, skew: v.skew, want: PeerType(rawValue: store))
            if !why.isEmpty { return (nil, refuse("entry_refused", "entry \(k): \(why)")) }
        }
        return (f, nil)
    }

    // ---------------------------------------------------------------- an accepted connection
    /// `closeWith`: the audit event with which the connection is closed at once after its session is established (the
    /// node is at inflight_max, waits for its clock, or has stopped).
    func accepted(_ fd: Int32, closeWith: String?, onClose: @escaping () -> Void) {
        self.onClose = onClose
        guard handshake(fd, key: []) else { return }
        if let closeWith {
            switch closeWith {
            case "inflight_refused": audit(closeWith, "more accepted connections than inflight_max: closed at once")
            case "clock_refused": audit(closeWith, "the system clock cannot be read: closed at once")
            default: audit(closeWith, "the node stopped after its system clock went back: closed at once")
            }
            finish()
            return
        }
        if admit() != nil { return }
        guard case .body(let body) = next("request"), let d = peer else { return }
        if rotated(body) != nil { return }
        let typ = (try? readToken(d.token).fields.typ) ?? ""
        let k = kind(body)
        var frame: Frame?
        switch k.kind {
        case "shuffle":
            let e = entries(body)
            if e.refused != nil { return }
            frame = e.frame
        case "sample":
            let r = readFrame(body, count: entriesMax)
            guard r.frame != nil else {
                _ = refuse("protocol_error", r.why)
                return
            }
            frame = r.frame
        case "call", "cast":
            break
        default:
            // a frame of no request kind: the test-only tick and clock frames are refused here like any other
            _ = refuse("protocol_error", "not a request: " + (k.kind == nil ? k.why : "unknown kind"))
            return
        }
        // the node answers at once, or, for a call or cast it serves, when the request's outcome is known (the bound is
        // then the node's call timeout, not the connection's: the connection actor's phase 16)
        switch node.request(frame, body: body, kind: k.kind!, peer: d, typ: typ, cid: v.cid) {
        case .reply(let reply): send(reply)
        case .close: break
        case .wait(let w): if let reply = w.wait() { send(reply) }
        }
        finish()
    }

    // ---------------------------------------------------------------- a dialed connection
    /// `key`: the public key of the peer dialed (a tempus/2 connection is dialed to a key: a sentinel's is in the
    /// configuration, any other peer's in its descriptor). `expect`: the callee's id for a call (the request goes to
    /// that peer or to no one), nil for gossip's own dials.
    func dial(_ addr: String, key: Bytes, request: Bytes, expect: Bytes?) -> DialOutcome {
        switch dialed(addr, key: key, request: request, expect: expect) {
        case .failed(let event, _): return .failed(event, sent: late)
        case let out: return out
        }
    }

    private func dialed(_ addr: String, key: Bytes, request: Bytes, expect: Bytes?) -> DialOutcome {
        guard let (host, port) = splitAddress(addr), UInt16(port) != nil, key.count == publicKeyBytes,
              let fd = tcpConnect(host, port, deadline: v.deadline).fd else { return .failed("connect_failed", sent: false) }
        guard handshake(fd, key: key) else { return .failed("connect_failed", sent: false) }
        if let ended = admit() { return ended }
        guard let d = peer else { return .failed("closed", sent: false) }
        // the id admission established (SHA-512 of the handshake's key, checked against the advert), never one a frame claims
        if let want = expect, d.id != want {
            finish()
            return .unexpectedPeer(d)
        }
        let typ = (try? readToken(d.token).fields.typ) ?? ""
        send(request)
        late = true
        let body: Bytes
        switch next("reply") {
        case .body(let b): body = b
        case .ended(let how): return how
        }
        if let how = rotated(body) { return how }
        switch kind(body).kind {
        case "shuffle_reply", "sample_reply":
            let e = entries(body)
            if let refused = e.refused { return refused }
            finish()
            return .reply(e.frame, body: body, peer: d, typ: typ)
        case "done", "result":
            finish()
            return .reply(nil, body: body, peer: d, typ: typ)
        default:
            return refuse("protocol_error", "the reply is not a reply frame")
        }
    }
}
