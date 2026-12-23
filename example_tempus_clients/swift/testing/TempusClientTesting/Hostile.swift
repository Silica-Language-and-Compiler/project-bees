// TEST ONLY: peers that misbehave on purpose, for the unit tests: a dialer and a one-connection listener that can do
// what no library target does: another prologue, bytes that are no handshake message, a first sealed message with a
// bit changed, somebody else's advert, a close or silence where a frame is due, raw bytes for a request. They report
// whatever the peer sent, checked or not. No application links this target.
import Darwin
import Foundation
import TempusClient

/// TEST ONLY: what a dialer does wrong on purpose. Everything left as it is makes an ordinary dial that reports the
/// reply unchecked.
public struct DialFault {
    /// The handshake's prologue: both ends must hold the same one.
    public var prologue: Bytes = sessionPrologue
    /// These bytes as the first link frame, in place of message 1 (they are given their 2-byte length).
    public var message1: Bytes?
    /// A good handshake, then a first sealed message with one bit changed: it does not open at the peer.
    public var tamper = false
    /// This advert body in place of the identity's own (another identity's, for the channel binding).
    public var advert: Bytes?
    /// "advert" or "request": where that frame is due, send nothing; close at once, or after `silence` seconds.
    public var stopAt: String?
    public var silence: Double?
    /// These bytes as they are (no length added) in place of the framed request.
    public var rawRequest: Bytes?

    public init() {}
}

/// TEST ONLY: dial "host:port" to the key `key` as `identity`, doing what `fault` says, and report what came back.
/// A reply is reported as read (readAny), not checked against the request, and its entries are not verified.
public func hostileDial(_ addr: String, key: Bytes, identity: Identity, verifier: Verifier, request: Bytes,
                        timeout: Double = 5.0, fault: DialFault = DialFault()) -> Outcome {
    let deadline = monotonic() + timeout
    guard var (host, port) = splitAddress(addr) else { return Outcome("unreachable", "handshake") }
    if fault.tamper {
        // through a relay of this file's own, which changes the first sealed message on its way: no library has a
        // switch for that
        guard let relay = TamperRelay(host: host, port: port, timeout: timeout) else { return Outcome("unreachable", "handshake") }
        (host, port) = ("127.0.0.1", String(relay.port))
    }
    guard let fd = tcpConnect(host, port, deadline: deadline).fd else { return Outcome("unreachable", "handshake") }
    if let raw = fault.message1 {
        let socket = Socket(fd: fd, deadline: deadline)
        defer { socket.shut() }
        do {
            try socket.writeFrame(raw)
            _ = try socket.readFrame()           // the peer answers nothing that can be read: it closes
            return Outcome("handshake_failed", "handshake", reason: "the peer answered bytes that are no handshake message")
        } catch SessionFailure.timeout {
            return Outcome("timeout", "handshake")
        } catch {
            return Outcome("handshake_failed", "handshake", reason: "closed during the handshake")
        }
    }
    let conn: Conn
    switch pqOpen(fd: fd, key: identity.key, token: identity.token, server: false, deadline: deadline, peerKey: key,
                  prologue: fault.prologue) {
    case .success(let c): conn = c
    case .failure(let why):
        return why.event == "pq_handshake_timeout" ? Outcome("timeout", "handshake") : Outcome("handshake_failed", "handshake", reason: why.detail)
    }
    var out = Outcome("closed", "advert")
    func ended(_ what: String, _ stage: String, _ reason: String = "") -> Outcome {
        conn.close()
        out.what = what
        out.stage = stage
        out.reason = reason
        return out
    }
    func stop(_ stage: String) -> Outcome? {
        guard fault.stopAt == stage else { return nil }
        guard let seconds = fault.silence else { return ended("closed", stage, "closed by this side on purpose") }
        return ended(conn.watch(seconds) ? "closed" : "timeout", stage, "silent on purpose")
    }
    func read(_ stage: String) -> (Bytes?, Outcome?) {
        switch conn.read() {
        case .frame(let body): return (body, nil)
        case .oversize: return (nil, ended("refused", stage, "a frame above the ceiling"))
        case .closed(let why): return (nil, ended("closed", stage, why))
        case .timeout: return (nil, ended("timeout", stage))
        case .handshakeFailed(let why): return (nil, ended("handshake_failed", stage, why))
        }
    }
    if let o = stop("advert") { return o }
    guard let mine = fault.advert ?? (try? identity.advert()) else { return ended("closed", "advert", "no advert") }
    conn.send(be32(mine.count) + mine)
    let (theirs, gone) = read("advert")
    guard let theirs else { return gone! }
    guard case .advert(let d)? = try? readBody(theirs, shuffleLength: entriesMax) else { return ended("refused", "advert", "no advert") }
    out.advert = d
    do {
        out.typ = try verifier.checkDescriptor(d, peerKey: conn.peerKey).typ
    } catch {
        return ended("refused", "advert", "\(error)")
    }
    if let o = stop("request") { return o }
    conn.send(fault.rawRequest ?? (be32(request.count) + request))
    let (reply, lost) = read("reply")
    guard let reply else { return lost! }
    out.body = reply
    guard let f = try? readAny(reply) else { return ended("refused", "reply", "undecoded") }
    out.frame = f
    if case .keyRotated(let kid) = f {
        out.kid = kid
        return ended("key_rotated", "reply")
    }
    return ended("reply", "done")
}

/// Exactly n bytes of a blocking socket, or nil when it ended first.
private func take(_ fd: Int32, _ n: Int) -> Bytes? {
    var data = Bytes(repeating: 0, count: n)
    var got = 0
    while got < n {
        let r = data.withUnsafeMutableBytes { recv(fd, $0.baseAddress! + got, n - got, 0) }
        if r <= 0 { return nil }
        got += r
    }
    return data
}
/// All of the bytes to a blocking socket; false when it could not take them.
private func give(_ fd: Int32, _ data: Bytes) -> Bool {
    var sent = 0
    while sent < data.count {
        let r = data.withUnsafeBytes { send(fd, $0.baseAddress! + sent, data.count - sent, 0) }
        if r <= 0 { return false }
        sent += r
    }
    return true
}

/// TEST ONLY: a TCP relay on 127.0.0.1 for ONE connection to `host:port`. It passes every byte both ways as it is,
/// except one: the last byte of the dialer's second link frame, which is the first sealed message of the session, has
/// one bit changed. So a good handshake is followed by a first sealed message that does not open at the peer.
final class TamperRelay: @unchecked Sendable {
    let port: Int

    init?(host: String, port target: String, timeout: Double) {
        let listening = socket(AF_INET, SOCK_STREAM, 0)
        var sa = sockaddr_in()
        sa.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        sa.sin_family = sa_family_t(AF_INET)
        sa.sin_addr.s_addr = inet_addr("127.0.0.1")
        var len = socklen_t(MemoryLayout<sockaddr_in>.size)
        let bound = withUnsafeMutablePointer(to: &sa) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(listening, $0, len) == 0 && listen(listening, 1) == 0 && getsockname(listening, $0, &len) == 0 }
        }
        guard listening >= 0, bound else { return nil }
        port = Int(UInt16(bigEndian: sa.sin_port))
        Thread.detachNewThread {
            defer { close(listening) }
            var p = pollfd(fd: listening, events: Int16(POLLIN), revents: 0)
            guard poll(&p, 1, Int32(timeout * 1000)) > 0 else { return }
            let near = accept(listening, nil, nil)
            guard near >= 0 else { return }
            guard let far = tcpConnect(host, target, deadline: monotonic() + timeout).fd else {
                close(near)
                return
            }
            var one: Int32 = 1
            for fd in [near, far] {
                _ = fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) & ~O_NONBLOCK)
                setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, socklen_t(MemoryLayout<Int32>.size))
            }
            let back = DispatchSemaphore(value: 0)
            Thread.detachNewThread {                 // what the peer sends goes back as it is
                var buf = Bytes(repeating: 0, count: 65536)
                while true {
                    let r = recv(far, &buf, buf.count, 0)
                    if r <= 0 || !give(near, Bytes(buf[..<r])) { break }
                }
                shutdown(near, SHUT_WR)
                back.signal()
            }
            var frames = 0                           // the dialer's link frames: a 2-byte length and that many bytes
            while let head = take(near, 2) {
                let n = Int(head[0]) << 8 | Int(head[1])
                guard var body = n == 0 ? [] : take(near, n) else { break }
                if frames == 1, n > 0 { body[n - 1] ^= 1 }
                frames += 1
                if !give(far, head + body) { break }
            }
            shutdown(far, SHUT_WR)
            back.wait()
            close(near)
            close(far)
        }
    }
}

/// TEST ONLY: a listener for ONE connection that can hold another prologue and present another advert. It answers the
/// dialer's request with `reply` (framed), or closes. `ended()` waits for the connection and says how it went:
/// "served", or what stopped it.
public final class HostilePeer: @unchecked Sendable {
    public let port: Int
    public var address: String { "127.0.0.1:\(port)" }
    private let fd: Int32
    private let done = DispatchSemaphore(value: 0)
    private let lock = NSLock()
    private var how = "nothing was accepted"

    public init(identity: Identity, prologue: Bytes = sessionPrologue, advert: Bytes? = nil,
                reply: Bytes? = nil, timeout: Double = 5.0) throws {
        let sock = socket(AF_INET, SOCK_STREAM, 0)
        var one: Int32 = 1
        setsockopt(sock, SOL_SOCKET, SO_REUSEADDR, &one, socklen_t(MemoryLayout<Int32>.size))
        var sa = sockaddr_in()
        sa.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        sa.sin_family = sa_family_t(AF_INET)
        sa.sin_addr.s_addr = inet_addr("127.0.0.1")
        var len = socklen_t(MemoryLayout<sockaddr_in>.size)
        let bound = withUnsafeMutablePointer(to: &sa) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(sock, $0, len) == 0 && listen(sock, 4) == 0 && getsockname(sock, $0, &len) == 0 }
        }
        guard sock >= 0, bound else { throw Unencodable("the test peer cannot listen") }
        fd = sock
        port = Int(UInt16(bigEndian: sa.sin_port))
        let listening = fd
        Thread.detachNewThread { [self] in
            let said = Self.serve(listening, identity, prologue, advert, reply, timeout)
            lock.lock()
            how = said
            lock.unlock()
            done.signal()
        }
    }

    private static func serve(_ listening: Int32, _ identity: Identity, _ prologue: Bytes, _ advert: Bytes?, _ reply: Bytes?,
                              _ timeout: Double) -> String {
        var p = pollfd(fd: listening, events: Int16(POLLIN), revents: 0)
        guard poll(&p, 1, Int32(timeout * 1000)) > 0 else { return "nothing was accepted" }
        let peer = accept(listening, nil, nil)
        guard peer >= 0 else { return "nothing was accepted" }
        let conn: Conn
        switch pqOpen(fd: peer, key: identity.key, token: identity.token, server: true, deadline: monotonic() + timeout, prologue: prologue) {
        case .success(let c): conn = c
        case .failure(let why): return "handshake_failed: " + why.detail
        }
        defer { conn.close() }
        guard let mine = advert ?? (try? identity.advert()) else { return "no advert" }
        conn.send(be32(mine.count) + mine)
        guard case .frame = conn.read() else { return "no advert from the dialer" }
        guard case .frame = conn.read() else { return "no request" }
        if let reply { conn.send(be32(reply.count) + reply) }
        return "served"
    }

    /// How the one connection went; waits for it.
    public func ended(wait seconds: Double = 10.0) -> String {
        _ = done.wait(timeout: .now() + seconds)
        close(fd)
        lock.lock()
        defer { lock.unlock() }
        return how
    }
}
