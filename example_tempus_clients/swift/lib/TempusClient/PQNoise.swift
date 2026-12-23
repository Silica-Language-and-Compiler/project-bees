// The PQNoise session of tempus/2 (development-plan/semp-pqnoise.md sections 3.3, 12.5 and 14.12;
// example_tempus_clients/writing-a-tempus-client.md section 3):
//
//     Noise_pqIK_MLKEM1024_AESGCM_SHA512, prologue "tempus/2"
//
// Written from the two documents the session is defined by, and beside the Python extension's
// lib/bees_tempus_pqnoise.py, which it follows step for step:
//   - The Noise Protocol Framework, revision 34: the SymmetricState and CipherState of section 5, AESGCM and SHA512 of
//     section 12, Split.
//   - Post Quantum Noise (Angel, Dowling, Huelsing, Schwabe, Weber, ACM CCS 2022): the pattern pqIK and the rules for
//     the tokens e, s, ekem and skem.
//
//     pqIK:   <- s
//             -> skem, e, s      (+ payload: the initiator's producer token)
//             <- ekem, skem      (+ payload: empty)
//
// ML-KEM-1024, AES-256-GCM, SHA-512 and HMAC are OpenSSL's (Crypto.swift). The paper's SEEC step (mixing a long-term
// secret into the randomness of an encapsulation) is a local hardening that changes nothing on the wire; this file
// does not do it and takes its randomness from the library.
//
// THE WIRE. A link frame is a 2-byte length, most significant byte first, and that many bytes. Frame 1: message 1.
// Frame 2: message 2. Then one sealed transport message in each frame; a transport message's plaintext is at most
// 65519 bytes, and the plaintexts of one direction, in order, are one byte stream (TEMPUS's own frames are cut from it).
//
// WHEN THE PEER IS KNOWN. The initiator: when message 2 has been read; only the holder of the key it dialed can have
// written it. The responder: NOT when message 1 has been read. Message 1 carries the initiator's key, but anyone who
// knows this peer's public key can write a message 1 that carries any key; only the holder of that key can seal a
// transport message. So a responder reads the initiator's first transport message before it treats the key as the
// peer's, and before it sends anything that matters: Session.confirmed says whether that has happened, and
// Session.confirm() does it.
// A usable example, to be used with care (README.md says what care means).
import Darwin

public let sessionName = "Noise_pqIK_MLKEM1024_AESGCM_SHA512"
/// The prologue of tempus/2: both ends must hold the same one.
public let sessionPrologue = Bytes("tempus/2".utf8)
private let hashLen = 64, keyLen = 32, tagLen = 16
/// The most bytes of one link frame, and of the plaintext of one sealed message.
package let linkFrameMax = 65535
package let pieceMax = 65535 - 16

/// How a session, or the connection under it, ended. `failed`: the handshake or a sealed message was not accepted;
/// the text says which. `closed`: the connection ended where bytes were expected. `timeout`: the deadline passed.
package enum SessionFailure: Error, Equatable {
    case failed(String)
    case closed(String)
    case timeout
}

package func monotonic() -> Double { Double(clock_gettime_nsec_np(CLOCK_UPTIME_RAW)) / 1e9 }

/// A connected TCP socket with one deadline for everything read from it and written to it. The descriptor is
/// non-blocking; a read or a write waits (poll) until the deadline and no longer.
package final class Socket {
    package let fd: Int32
    package let deadline: Double
    /// An earlier bound for reads, while one is set (Conn.watch).
    package var until: Double?
    private var open = true

    package init(fd: Int32, deadline: Double) {
        self.fd = fd
        self.deadline = deadline
        _ = fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) | O_NONBLOCK)
        var one: Int32 = 1
        setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, socklen_t(MemoryLayout<Int32>.size))
    }

    deinit { shut() }

    private func wait(_ events: Int16, _ bound: Double) -> Bool {
        while true {
            let left = bound - monotonic()
            if left <= 0 { return false }
            var p = pollfd(fd: fd, events: events, revents: 0)
            let r = poll(&p, 1, Int32(max(1, min(left * 1000, 1_000_000))))
            if r > 0 { return true }
            if r < 0 && errno != EINTR { return true }      // the next read or write says what happened
        }
    }

    package func readExact(_ n: Int) throws -> Bytes {
        var data = Bytes(repeating: 0, count: n)
        var got = 0
        while got < n {
            let r = data.withUnsafeMutableBytes { recv(fd, $0.baseAddress! + got, n - got, 0) }
            if r > 0 {
                got += r
            } else if r == 0 {
                throw SessionFailure.closed("the connection was closed")
            } else if errno == EAGAIN || errno == EWOULDBLOCK {
                if !wait(Int16(POLLIN), min(until ?? deadline, deadline)) { throw SessionFailure.timeout }
            } else if errno != EINTR {
                throw SessionFailure.closed("the connection failed")
            }
        }
        return data
    }

    package func writeAll(_ data: Bytes) throws {
        var sent = 0
        while sent < data.count {
            let r = data.withUnsafeBytes { send(fd, $0.baseAddress! + sent, data.count - sent, 0) }
            if r > 0 {
                sent += r
            } else if r < 0 && (errno == EAGAIN || errno == EWOULDBLOCK) {
                if !wait(Int16(POLLOUT), deadline) { throw SessionFailure.timeout }
            } else if r < 0 && errno != EINTR {
                throw SessionFailure.closed("the connection failed")
            }
        }
    }

    package func readFrame() throws -> Bytes {
        let head = try readExact(2)
        let n = Int(head[0]) << 8 | Int(head[1])
        return n == 0 ? [] : try readExact(n)
    }

    package func writeFrame(_ body: Bytes) throws {
        precondition(body.count <= linkFrameMax, "a link frame is at most 65535 bytes")
        try writeAll([UInt8(body.count >> 8), UInt8(body.count & 0xFF)] + body)
    }

    /// Close so that what was last written arrives: TCP end of writing, then read to the peer's end (at most
    /// `seconds`). Closing with unread bytes would send a TCP reset, which can destroy a frame (a key_rotated, a
    /// reply) the peer has not yet read. A tempus/2 frame carries its length, so a stream cut short is seen as one:
    /// the session needs no closing message of its own.
    package func close(lingering seconds: Double) {
        guard open else { return }
        shutdown(fd, SHUT_WR)
        let end = monotonic() + seconds
        var buf = Bytes(repeating: 0, count: 65536)
        while wait(Int16(POLLIN), end) {
            let n = recv(fd, &buf, buf.count, 0)
            if n == 0 || (n < 0 && errno != EINTR && errno != EAGAIN) { break }
        }
        shut()
    }

    /// Close at once.
    package func shut() {
        guard open else { return }
        open = false
        Darwin.close(fd)
    }
}

// ---------------------------------------------------------------- Noise section 5
/// Noise section 5.1, with AES-256-GCM: the nonce is 32 bits of zeros and the 64-bit counter, most significant byte
/// first. With no key (before the first MixKey) a message travels as it is.
private struct CipherState {
    var aead: AESGCM?
    var n: UInt64 = 0

    private var nonce: Bytes { [0, 0, 0, 0] + (0..<8).map { UInt8(truncatingIfNeeded: n >> UInt64(8 * (7 - $0))) } }

    mutating func seal(ad: Bytes, _ plaintext: Bytes) throws -> Bytes {
        guard let aead else { return plaintext }
        if n == UInt64.max { throw SessionFailure.failed("the session's counter is used up") }      // reserved by Noise
        let out = try aead.seal(nonce: nonce, plaintext, ad: ad)
        n += 1
        return out
    }

    mutating func open(ad: Bytes, _ sealed: Bytes) throws -> Bytes {
        guard let aead else { return sealed }
        if n == UInt64.max { throw SessionFailure.failed("the session's counter is used up") }
        guard let out = aead.open(nonce: nonce, sealed, ad: ad) else { throw SessionFailure.failed("a sealed message did not open") }
        n += 1
        return out
    }
}

/// Noise's HKDF over HMAC-SHA-512: `outputs` values of 64 bytes.
private func hkdf(_ ck: Bytes, _ ikm: Bytes, _ outputs: Int) -> [Bytes] {
    let temp = hmacSHA512(key: ck, ikm)
    var out: [Bytes] = [], last: Bytes = []
    for i in 1...outputs {
        last = hmacSHA512(key: temp, last + [UInt8(i)])
        out.append(last)
    }
    return out
}

/// Noise section 5.2.
private struct SymmetricState {
    var h: Bytes
    var ck: Bytes
    var cipher = CipherState()

    init() {
        let name = Bytes(sessionName.utf8)
        h = name + Bytes(repeating: 0, count: hashLen - name.count)
        ck = h
    }

    mutating func mixHash(_ data: Bytes) { h = sha512(h + data) }

    mutating func mixKey(_ ikm: Bytes) {
        let o = hkdf(ck, ikm, 2)
        ck = o[0]
        cipher = CipherState(aead: AESGCM(key: Bytes(o[1][..<keyLen])))
    }

    mutating func mixKeyAndHash(_ ikm: Bytes) {
        let o = hkdf(ck, ikm, 3)
        ck = o[0]
        mixHash(o[1])
        cipher = CipherState(aead: AESGCM(key: Bytes(o[2][..<keyLen])))
    }

    mutating func seal(_ plaintext: Bytes) throws -> Bytes {
        let out = try cipher.seal(ad: h, plaintext)
        mixHash(out)
        return out
    }

    mutating func open(_ sealed: Bytes) throws -> Bytes {
        let out = try cipher.open(ad: h, sealed)
        mixHash(sealed)
        return out
    }

    /// The length of n bytes once sealed.
    func sealed(_ n: Int) -> Int { cipher.aead == nil ? n : n + tagLen }

    func split() -> (CipherState, CipherState) {
        let o = hkdf(ck, [], 2)
        return (CipherState(aead: AESGCM(key: Bytes(o[0][..<keyLen]))), CipherState(aead: AESGCM(key: Bytes(o[1][..<keyLen]))))
    }
}

private func start(_ responderPub: Bytes, _ prologue: Bytes) -> SymmetricState {
    var st = SymmetricState()
    st.mixHash(prologue)
    st.mixHash(responderPub)        // <- s
    return st
}

private func take(_ message: Bytes, _ at: inout Int, _ n: Int) throws -> Bytes {
    guard at + n <= message.count else { throw SessionFailure.failed("a handshake message is too short") }
    defer { at += n }
    return Bytes(message[at..<(at + n)])
}

// ---------------------------------------------------------------- the session
/// An established session over a connected socket. `peer` is the peer's 1568-byte key; for a responder it is a claim
/// until `confirmed` (see the text at the top). write(_:) seals data, in pieces; read(_:) gives exactly n bytes of the
/// peer's stream. `payload` is what the peer's handshake message carried.
package final class Session {
    package let socket: Socket
    package let peer: Bytes
    package let payload: Bytes
    package private(set) var confirmed: Bool
    private var tx: CipherState
    private var rx: CipherState
    private var buf: Bytes = []
    private var at = 0

    fileprivate init(socket: Socket, tx: CipherState, rx: CipherState, peer: Bytes, payload: Bytes, confirmed: Bool) {
        self.socket = socket
        self.tx = tx
        self.rx = rx
        self.peer = peer
        self.payload = payload
        self.confirmed = confirmed
    }

    private func next() throws {
        let plain = try rx.open(ad: [], try socket.readFrame())
        if at > 0 {
            buf.removeFirst(at)
            at = 0
        }
        buf += plain
        confirmed = true
    }

    /// A responder: read the initiator's first transport message (kept for the next read), which makes the key of
    /// message 1 the peer's. Nothing when the peer is confirmed already.
    package func confirm() throws {
        if !confirmed { try next() }
    }

    package func write(_ data: Bytes) throws {
        var i = 0
        repeat {
            let end = min(i + pieceMax, data.count)
            try socket.writeFrame(try tx.seal(ad: [], Bytes(data[i..<end])))
            i = end
        } while i < data.count
    }

    package func read(_ n: Int) throws -> Bytes {
        while buf.count - at < n { try next() }
        defer { at += n }
        return Bytes(buf[at..<(at + n)])
    }

    /// The plaintext of the next transport message (empty for an empty one), or what is already buffered.
    package func readSome() throws -> Bytes {
        if buf.count == at { try next() }
        defer {
            buf = []
            at = 0
        }
        return Bytes(buf[at...])
    }
}

/// Dial side: the handshake over a connected socket, to the holder of `responderPub` (1568 bytes). `payload` goes in
/// message 1 (the producer token). The Session's peer is confirmed. `prologue` is tempus/2's; both ends must hold the
/// same one, and only a test gives another.
package func initiate(_ socket: Socket, identity: IdentityKey, responderPub: Bytes, payload: Bytes,
                      prologue: Bytes = sessionPrologue) throws -> Session {
    guard responderPub.count == publicKeyBytes else { throw SessionFailure.failed("not an ML-KEM-1024 encapsulation key") }
    var st = start(responderPub, prologue)
    // -> skem, e, s
    let first = try encapsulate(to: responderPub)
    var out = try st.seal(first.ct)
    st.mixKeyAndHash(first.secret)
    let e: IdentityKey
    do {
        e = try IdentityKey()
    } catch {
        throw SessionFailure.failed("no key for the handshake could be made")
    }
    st.mixHash(e.pub)
    out += e.pub
    out += try st.seal(identity.pub)
    out += try st.seal(payload)
    try socket.writeFrame(out)
    // <- ekem, skem
    let msg = try socket.readFrame()
    var at = 0
    let ct = try take(msg, &at, ciphertextBytes)
    st.mixHash(ct)
    st.mixKey(try e.decapsulate(ct))
    let ct2 = try st.open(try take(msg, &at, st.sealed(ciphertextBytes)))
    st.mixKeyAndHash(try identity.decapsulate(ct2))
    let got = try st.open(Bytes(msg[at...]))
    let (c1, c2) = st.split()
    return Session(socket: socket, tx: c1, rx: c2, peer: responderPub, payload: got, confirmed: true)
}

/// Listen side: the handshake over an accepted socket. The Session's peer (the key message 1 carried) is NOT yet
/// confirmed, and its payload is message 1's. `check(peerKey, payload)`, when given, is called before any answer is
/// written and may throw: the early filter of semp-pqnoise.md section 12.5 (it sees only a claim).
package func respond(_ socket: Socket, identity: IdentityKey, payload: Bytes = [], check: ((Bytes, Bytes) throws -> Void)? = nil,
                     prologue: Bytes = sessionPrologue) throws -> Session {
    var st = start(identity.pub, prologue)
    let msg = try socket.readFrame()
    // -> skem, e, s
    var at = 0
    let ct = try st.open(try take(msg, &at, st.sealed(ciphertextBytes)))
    st.mixKeyAndHash(try identity.decapsulate(ct))
    let re = try take(msg, &at, publicKeyBytes)
    st.mixHash(re)
    let rs = try st.open(try take(msg, &at, st.sealed(publicKeyBytes)))
    let got = try st.open(Bytes(msg[at...]))
    try check?(rs, got)
    // <- ekem, skem
    let toE = try encapsulate(to: re)
    st.mixHash(toE.ct)
    st.mixKey(toE.secret)
    var out = toE.ct
    let toS = try encapsulate(to: rs)
    out += try st.seal(toS.ct)
    st.mixKeyAndHash(toS.secret)
    out += try st.seal(payload)
    try socket.writeFrame(out)
    let (c1, c2) = st.split()
    return Session(socket: socket, tx: c2, rx: c1, peer: rs, payload: got, confirmed: false)
}
