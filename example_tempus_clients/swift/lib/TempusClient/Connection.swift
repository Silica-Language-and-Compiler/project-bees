// One tempus/2 connection (development-plan/semp-pqnoise.md 14.12; tempus-design.md sections 4, 5 and 8;
// example_tempus_clients/writing-a-tempus-client.md sections 3 and 6): TCP, a PQNoise session on top (PQNoise.swift:
// Noise_pqIK_MLKEM1024_AESGCM_SHA512 with the prologue "tempus/2"), frames inside the session, and the order of a
// connection: the handshake, the dialer's advert, the listener's advert, one request, one reply. There is no challenge
// and no response: the session is the proof that each side holds its key.
//
// WHAT A DIALER MUST KNOW. pqIK is dialed to a KEY: the handshake cannot begin without the 1568-byte public key of the
// peer, and it succeeds only with the holder of that key. So an address alone reaches nobody. A sentinel's key comes
// from the application's configuration; every other peer's from its descriptor (`pub`).
//
// WHAT A LISTENER LEARNS. The dialer's key, inside the handshake's first message. It is a claim until the dialer's
// first sealed message opens: this file reads that message before it treats the key as the peer's, and before it
// sends anything.
// A usable example, to be used with care (README.md says what care means).
import Darwin

/// Seconds a closing side keeps reading, so that its last frame is not lost to a TCP reset.
let linger = 0.5

package enum ReadResult {
    case frame(Bytes)
    case oversize
    case closed(String)
    case timeout
    /// A sealed message did not open before any frame was read: the first sealed message of the peer, so no session
    /// has carried anything.
    case handshakeFailed(String)
}

/// Why no tempus/2 session came about. `event` and `what` are a BEES node's audit event and text for it
/// (pq_refused, pq_handshake_timeout, closed_by_peer); `detail` says what the session code refused.
package struct LinkRefused: Error {
    package let event: String
    package let what: String
    package let detail: String
}

package let pqRefusedText = "the session engine refused a handshake message or a transport message; the connection is closed"
package let pqTimeoutText = "the handshake was not finished in time; the connection is closed"

/// The text of a node's pq_established audit line.
package func establishedText(server: Bool) -> String {
    "\(sessionName), prologue tempus/2, mutual, as " + (server ? "responder: the initiator's first message opened" : "initiator")
}

/// The PQNoise handshake of a tempus/2 connection on a connected TCP socket (the descriptor is the Conn's from here
/// on, and is closed when this fails). Dialing (`server` false): to the holder of `peerKey`, with this peer's token as
/// the payload of message 1. Listening: the handshake, and then the dialer's first sealed message is read (it stays in
/// the session for the first frame read), so that the key is the peer's.
package func pqOpen(fd: Int32, key: IdentityKey, token: Bytes, server: Bool, deadline: Double, peerKey: Bytes = [],
                    prologue: Bytes = sessionPrologue) -> Result<Conn, LinkRefused> {
    let socket = Socket(fd: fd, deadline: deadline)
    do {
        let session: Session
        if server {
            session = try respond(socket, identity: key, prologue: prologue)
            try session.confirm()
        } else {
            session = try initiate(socket, identity: key, responderPub: peerKey, payload: token, prologue: prologue)
        }
        return .success(Conn(session: session, server: server))
    } catch SessionFailure.timeout {
        socket.shut()
        return .failure(LinkRefused(event: "pq_handshake_timeout", what: pqTimeoutText, detail: ""))
    } catch SessionFailure.closed {
        socket.shut()
        return .failure(LinkRefused(event: "closed_by_peer", what: "stage handshake", detail: "closed during the handshake"))
    } catch SessionFailure.failed(let why) {
        socket.shut()
        return .failure(LinkRefused(event: "pq_refused", what: pqRefusedText, detail: why))
    } catch {
        socket.shut()
        return .failure(LinkRefused(event: "pq_refused", what: pqRefusedText, detail: "\(error)"))
    }
}

/// An established tempus/2 session with one deadline for all of it; reads and writes answer with values, not errors.
/// `peerKey` is the peer's public key (1568 bytes), which the peer has proved it holds in both positions (a
/// listener's Conn exists only once the dialer's first sealed message has opened).
package final class Conn {
    package let session: Session
    package let server: Bool
    private var framesRead = 0
    private var open = true

    package init(session: Session, server: Bool) {
        self.session = session
        self.server = server
    }

    deinit { close() }

    package var peerKey: Bytes { session.peer }
    package var deadline: Double { session.socket.deadline }

    /// True when the bytes were handed to the transport. A failure is not reported here: the next read says what happened.
    @discardableResult
    package func send(_ data: Bytes) -> Bool {
        (try? session.write(data)) != nil
    }

    private func failed(_ error: Error) -> ReadResult {
        switch error {
        case SessionFailure.timeout: return .timeout
        case SessionFailure.failed(let why): return framesRead == 0 ? .handshakeFailed(why) : .closed(why)
        default: return .closed("")
        }
    }

    /// The next frame's body. A frame above the ceiling is refused from its length alone: no byte of its body is read.
    package func read() -> ReadResult {
        do {
            let size = try session.read(4).reduce(0) { ($0 << 8) | Int($1) }
            if size > frameMax { return .oversize }
            let body = try session.read(size)
            framesRead += 1
            return .frame(body)
        } catch {
            return failed(error)
        }
    }

    /// Send nothing and read for that long: true when the peer closed in that time (or the session broke), false
    /// when the time passed.
    @discardableResult
    package func watch(_ seconds: Double) -> Bool {
        session.socket.until = monotonic() + seconds
        defer { session.socket.until = nil }
        do {
            while true { _ = try session.readSome() }
        } catch SessionFailure.timeout {
            return false
        } catch {
            return true
        }
    }

    /// Read and drop what the peer still sends, until it closes or the connection's bound passes (after a key_rotated
    /// frame: closing with the peer's bytes unread could reset the connection and destroy the frame).
    package func drain() {
        watch(max(0, deadline - monotonic()))
    }

    /// Close so that what was last written arrives (Socket.close(lingering:)).
    package func close() {
        guard open else { return }
        open = false
        session.socket.close(lingering: linger)
    }
}

package func splitAddress(_ text: String) -> (host: String, port: String)? {
    guard let i = text.lastIndex(of: ":") else { return nil }
    let host = String(text[..<i]), port = String(text[text.index(after: i)...])
    guard !host.isEmpty, let n = Int(port), n >= 0, n <= 65535 else { return nil }
    return (host, port)
}

/// A TCP connection to "host:port" made before `deadline`: the descriptor, or nil with whether the time ran out.
package func tcpConnect(_ host: String, _ port: String, deadline: Double) -> (fd: Int32?, timedOut: Bool) {
    var hints = addrinfo()
    hints.ai_socktype = SOCK_STREAM
    var list: UnsafeMutablePointer<addrinfo>?
    guard getaddrinfo(host, port, &hints, &list) == 0, let first = list else { return (nil, false) }
    defer { freeaddrinfo(list) }
    let fd = socket(first.pointee.ai_family, SOCK_STREAM, 0)
    guard fd >= 0 else { return (nil, false) }
    _ = fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) | O_NONBLOCK)
    if connect(fd, first.pointee.ai_addr, first.pointee.ai_addrlen) != 0 {
        guard errno == EINPROGRESS else {
            close(fd)
            return (nil, false)
        }
        var p = pollfd(fd: fd, events: Int16(POLLOUT), revents: 0)
        var ready: Int32 = 0
        repeat {
            let left = deadline - monotonic()
            ready = left <= 0 ? 0 : poll(&p, 1, Int32(max(1, left * 1000)))
        } while ready < 0 && errno == EINTR
        var err: Int32 = 0
        var len = socklen_t(MemoryLayout<Int32>.size)
        getsockopt(fd, SOL_SOCKET, SO_ERROR, &err, &len)
        if ready <= 0 || err != 0 {
            close(fd)
            return (nil, ready == 0)
        }
    }
    return (fd, false)
}

// ---------------------------------------------------------------- the order of a connection
final class State {
    var advert: Descriptor?
    var typ = ""
}

func end(_ conn: Conn, _ what: String, _ stage: String, _ state: State, _ reason: String = "") -> Outcome {
    conn.close()
    var out = Outcome(what, stage, reason: reason)
    out.advert = state.advert
    out.typ = state.typ
    return out
}

func end(_ conn: Conn, _ result: ReadResult, _ stage: String, _ state: State) -> Outcome {
    switch result {
    case .oversize: return end(conn, "refused", stage, state, "a frame above the ceiling")
    case .closed(let why): return end(conn, "closed", stage, state, why)
    case .timeout: return end(conn, "timeout", stage, state)
    case .handshakeFailed(let why): return end(conn, "handshake_failed", stage, state, why)
    case .frame: return end(conn, "closed", stage, state)
    }
}

/// How a handshake that failed is reported.
func handshakeOutcome(_ why: LinkRefused) -> Outcome {
    why.event == "pq_handshake_timeout" ? Outcome("timeout", "handshake") : Outcome("handshake_failed", "handshake", reason: why.detail)
}

/// Admission, the same at both ends (semp-pqnoise.md 14.12; design sections 4 and 5): this side's advert at once (a
/// dialer's is the first sealed message of the session; a listener has read that message by now, see pqOpen); then
/// the peer's advert, checked against the key of the handshake. A token under another kid is answered with the one
/// key_rotated frame, and what the peer still sends is then read and dropped until it closes. nil when the peer is
/// admitted, else the Outcome.
///
/// A peer that refuses THIS side's token under another kid says so with a key_rotated frame where its next frame is
/// read: a dialer reads it in place of the reply, a listener in place of the request.
func admit(_ conn: Conn, me: Identity, addr: String?, verifier: Verifier, state: State, shuffleLength: Int) -> Outcome? {
    do {
        conn.send(try frame(try me.advert(addr: addr)))
        let result = conn.read()
        guard case .frame(let body) = result else { return end(conn, result, "advert", state) }
        let theirs: Descriptor
        do {
            let f = try readBody(body, shuffleLength: shuffleLength)
            guard case .advert(let d) = f else {
                return end(conn, "refused", "advert", state, "\(f.kind) where advert was due")
            }
            theirs = d
        } catch {
            return end(conn, "refused", "advert", state, "\(error)")
        }
        state.advert = theirs
        do {
            state.typ = try verifier.checkDescriptor(theirs, peerKey: conn.peerKey).typ
        } catch let why as Refused {
            if why.reason == "key_rotated" {       // the one exception to silence (ruling OQ-10): one frame, then close
                conn.send(try frame(try keyRotated(kid: verifier.kid)))
                conn.drain()
            }
            return end(conn, "refused", "advert", state, why.reason)
        }
        return nil
    } catch {
        return end(conn, "closed", "advert", state, "internal error: \(error)")
    }
}

/// The reply to a request this side sent, as a Frame; Refused when it is not the reply of the request
/// (writing-a-tempus-client.md section 8):
///     a shuffle        a shuffle_reply for the same store, at most `shuffleLength` entries
///     a sample of n    a sample_reply for the same store, at most n entries
///     a call           a result with the same req_id (a cast has no reply at all)
/// and every entry of it must verify (Verifier.checkEntries) before any is used. `request` is the body sent. A reply
/// that fails any of these is no reply: nothing of it is used.
public func checkReply(_ verifier: Verifier, request: Bytes, reply body: Bytes, shuffleLength: Int) throws -> Frame {
    let asked = try? readAny(request)
    let f = try readAny(body, shuffleLength: entriesMax)
    switch (asked, f) {
    case (.shuffle(let store, _)?, .shuffleReply(let got, let entries)):
        guard got == store else { throw Refused("the reply is for another store") }
        guard entries.count <= shuffleLength else { throw Refused("more entries than the shuffle length") }
        try verifier.checkEntries(store: store, entries)
    case (.sample(let store, let n)?, .sampleReply(let got, let entries)):
        guard got == store else { throw Refused("the reply is for another store") }
        guard entries.count <= shuffleLength else { throw Refused("more entries than the shuffle length") }
        guard Int64(entries.count) <= n else { throw Refused("more entries than were asked for") }
        try verifier.checkEntries(store: store, entries)
    case (.other("call", let sent)?, .other("result", let fields)):
        guard fields["req_id"] != nil, fields["req_id"] == sent["req_id"] else { throw Refused("the result is for another req_id") }
    case (.shuffle?, _), (.sample?, _), (.other("call", _)?, _):
        throw Refused("the reply is not the reply of the request")
    default:
        throw Refused("the request has no reply")
    }
    return f
}

/// Connect to the TEMPUS peer at "host:port" whose public key is `key` (1568 bytes: a sentinel's from the
/// application's configuration, any other peer's from its descriptor), be admitted, send ONE request body and read
/// its one reply, which is checked against the request and whose entries are verified (checkReply).
///
/// `request` is a body from shuffle(), sample() or callFrame(). `timeout` is one bound, in seconds, for the whole
/// connection. `advertise` is the listen address "host:port" this peer advertises in its advert; nil takes
/// `identity.addr`, so an identity made without an address can still dial when the caller gives one here (OI-12). One
/// of the two is needed: every TEMPUS peer advertises a reachable address (design OQ-15). `shuffleLength` is the
/// value of the network.
/// When `request` is a cast, no reply comes: the outcome is "closed" at stage "reply" when the peer closes, which
/// says nothing of what the peer did.
/// Only the holder of `key` can complete the handshake, so the peer reached is the peer meant: its id is the SHA-512
/// of `key`. When another program listens at the address, the outcome is "handshake_failed" at "handshake". A key
/// that is not 1568 bytes is refused before anything is dialed: "unreachable" at "handshake".
public func dial(_ addr: String, key: Bytes, identity: Identity, verifier: Verifier, request: Bytes, timeout: Double,
                 shuffleLength: Int = entriesMax, advertise: String? = nil) -> Outcome {
    guard key.count == publicKeyBytes else { return Outcome("unreachable", "handshake", reason: "the peer's key is not 1568 bytes") }
    let deadline = monotonic() + timeout
    let state = State()
    guard let advertised = advertise ?? identity.addr, splitAddress(advertised) != nil else {
        return Outcome("unreachable", "handshake", reason: "no listen address to advertise: give advertise or an identity with addr")
    }
    guard let (host, port) = splitAddress(addr), request.count <= frameMax else {
        return Outcome("unreachable", "handshake", reason: "the address or the request cannot be used")
    }
    let tcp = tcpConnect(host, port, deadline: deadline)
    guard let fd = tcp.fd else { return Outcome(tcp.timedOut ? "timeout" : "unreachable", "handshake") }
    let conn: Conn
    switch pqOpen(fd: fd, key: identity.key, token: identity.token, server: false, deadline: deadline, peerKey: key) {
    case .success(let c): conn = c
    case .failure(let why): return handshakeOutcome(why)
    }
    if let out = admit(conn, me: identity, addr: advertised, verifier: verifier, state: state, shuffleLength: shuffleLength) {
        return out
    }
    guard let framed = try? frame(request) else { return end(conn, "closed", "request", state, "internal error") }
    conn.send(framed)
    let result = conn.read()
    guard case .frame(let body) = result else { return end(conn, result, "reply", state) }
    var out: Outcome
    if case .keyRotated(let kid)? = try? readBody(body, shuffleLength: shuffleLength) {
        // the peer's answer to this side's token (ruling OQ-10): it takes another producer key as current
        out = end(conn, "key_rotated", "reply", state)
        out.kid = kid
    } else {
        do {
            let f = try checkReply(verifier, request: request, reply: body, shuffleLength: shuffleLength)
            out = end(conn, "reply", "done", state)
            out.frame = f
        } catch {
            out = end(conn, "refused", "reply", state, "\(error)")
        }
    }
    out.body = body
    return out
}
