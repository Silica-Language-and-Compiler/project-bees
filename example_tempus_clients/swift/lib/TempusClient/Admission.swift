// Identities, the verifier (development-plan/semp-pqnoise.md 14.12; tempus-design.md section 4) and outcomes.
// A usable example, to be used with care (README.md says what care means).

/// One peer's TEMPUS identity: its ML-KEM-1024 key (pub is its public key, 1568 bytes; the peer id is the SHA-512 of
/// pub), its token exactly as the producer gave it, and the listen address text "host:port" it advertises.
public final class Identity: Sendable {
    public let key: IdentityKey
    public let token: Bytes
    public let addr: String?

    public var pub: Bytes { key.pub }
    public var peerId: Bytes { sha512(key.pub) }

    /// `key`: the identity key (IdentityKey(pemFile:) reads a key file, IdentityKey() makes a new one).
    public init(key: IdentityKey, token: Bytes, addr: String? = nil) {
        self.key = key
        self.token = token
        self.addr = addr
    }

    /// The identity of a key file (PEM, PKCS#8, not encrypted). A key that is not ML-KEM-1024 is refused.
    public convenience init(keyFile: String, token: Bytes, addr: String? = nil) throws {
        self.init(key: try IdentityKey(pemFile: keyFile), token: token, addr: addr)
    }

    public func descriptor(addr other: String? = nil) throws -> Descriptor {
        guard let a = other ?? addr else {
            throw Unencodable("this identity has no listen address (design OQ-15: every node has one)")
        }
        return Descriptor(id: peerId, pub: pub, addr: a, token: token)
    }

    public func advert(addr other: String? = nil) throws -> Bytes { try TempusClient.advert(try descriptor(addr: other)) }

    public func entry(age: Int64 = 0, addr other: String? = nil) throws -> Entry {
        Entry(age: age, d: try descriptor(addr: other))
    }
}

/// The tempus whitelist rule (rulings OQ-3 and NQ-4), both ways: "" or why the peer is refused. `listed` says whether
/// the peer's id (the SHA-512 of the key of the handshake) is in the whitelist.
public func whitelistWhy(typ: String, listed: Bool) -> String {
    if typ == "tempus_edge" {
        return listed ? "a peer id of the tempus whitelist with a token whose typ is not tempus_bridge or tempus_sentinel" : ""
    }
    return listed ? "" : "a tempus_bridge or tempus_sentinel token with a peer id that is not in the tempus whitelist"
}

/// What this peer needs to check another: the producer's current public key (ML-DSA-87, 2592 raw bytes) and its kid,
/// the clock in whole seconds since 1970 (a function, so that the caller decides where the time comes from), the skew
/// in seconds, the token types it admits, and the `tempus` whitelist.
public struct Verifier {
    public var producerPub: Bytes
    public var kid: Bytes
    public var clock: () -> Int64
    public var skew: Int64
    public var types: [String]
    /// The tempus whitelist: the peer ids (64 bytes each, the SHA-512 of a public key) of the bridges and sentinels
    /// this client accepts. On a connection the rule is applied both ways: a peer whose token says tempus_bridge or
    /// tempus_sentinel must have a peer id of the list, and a peer whose id is in the list must present such a token.
    /// An empty set accepts no bridge and no sentinel. nil: the rule is not applied at all, which is only for a
    /// program that never treats a peer as a bridge or a sentinel, because without the rule any holder of such a
    /// token is believed.
    public var whitelist: Set<Bytes>?

    public init(producerPub: Bytes, kid: Bytes, clock: @escaping () -> Int64, skew: Int64, types: [String] = peerTypes,
                whitelist: Set<Bytes>? = nil) {
        self.producerPub = producerPub
        self.kid = kid
        self.clock = clock
        self.skew = skew
        self.types = types
        self.whitelist = whitelist
    }

    /// The token's fields when the descriptor verifies; Refused(reason) otherwise, in the order a BEES node checks an
    /// advert: the descriptor's bounds; the channel binding; the token's structure; its kid (reason "key_rotated": a
    /// token under another kid is answered so whatever else is wrong with it); the time, nbf - skew <= now <
    /// exp + skew; sub; the types this verifier admits and, for an entry, the store's type; the whitelist rule; then
    /// the two key operations, the id as the SHA-512 of pub and the producer's signature (ML-DSA-87, with the
    /// context "tempus/2 token", over the payload bytes as received).
    /// `peerKey`, when given, is the key of the handshake: the 1568 bytes the peer proved it holds. The descriptor's
    /// `pub` must be that key (the channel binding: without it a peer that holds one key could present the descriptor
    /// and the token of another), and the whitelist rule is applied to its SHA-512. An entry of a reply has no
    /// connection, so it is checked without a key; `store` is then the store the frame names.
    @discardableResult
    public func checkDescriptor(_ d: Descriptor, peerKey: Bytes? = nil, store: String? = nil) throws -> TokenFields {
        try TempusClient.checkDescriptor(d)
        if let peerKey, d.pub != peerKey { throw Refused("the advert's pub is not the key of the handshake") }
        let (fields, payload, sig) = try readToken(d.token)
        let now = clock()
        if fields.kid != kid { throw Refused("key_rotated") }
        if now < fields.nbf - skew { throw Refused("the token is not valid yet") }
        if now >= fields.exp + skew { throw Refused("the token has expired") }
        if fields.sub != d.pub { throw Refused("sub is not the peer's key") }
        if let store, fields.typ != store { throw Refused("typ is not the store's type") }
        if !types.contains(fields.typ) { throw Refused("typ is not allowed") }
        if let whitelist, let peerKey {
            let why = whitelistWhy(typ: fields.typ, listed: whitelist.contains(sha512(peerKey)))
            if !why.isEmpty { throw Refused(why) }
        }
        if sha512(d.pub) != d.id { throw Refused("id is not the SHA-512 of pub") }
        if !mldsa87Verify(pub: producerPub, message: payload, sig: sig, context: tokenContext) {
            throw Refused("the signature does not verify")
        }
        return fields
    }

    /// An entry of a shuffle or sample frame for `store`: the descriptor verifies and its token's type is the store's.
    public func checkEntry(_ e: Entry, store: String) throws {
        try checkDescriptor(e.d, store: store)
    }

    /// Every entry of a frame; one that does not verify refuses the whole frame (design section 10). The reason
    /// names the entry: "entry K: WHY".
    public func checkEntries(store: String, _ entries: [Entry]) throws {
        for (k, e) in entries.enumerated() {
            do {
                try checkEntry(e, store: store)
            } catch let why as Refused {
                throw Refused("entry \(k): \(why.reason)")
            }
        }
    }
}

// ---------------------------------------------------------------- outcomes
func show(_ t: Term) -> String {
    switch t {
    case .atom(let s): return s
    case .int(let n): return String(n)
    case .bigInt(let negative, let magnitude):
        return (negative ? "-" : "") + "0x" + hex(Bytes(magnitude.reversed()))
    case .float(let f): return String(f)
    case .binary(let b): return hex(b)
    case .bitString(let b, let bits): return hex(b) + ":\(bits)"
    case .tuple(let items): return "(" + items.map(show).joined(separator: ",") + ")"
    case .list(let l): return "[" + l.map(show).joined(separator: ",") + "]"
    case .improperList(let l, let tail): return "[" + l.map(show).joined(separator: ",") + "|" + show(tail) + "]"
    case .map(let m):
        if case .binary(let id)? = m["id"] { return hex(Bytes(id.prefix(8))) }
        return "{" + m.keys.sorted(by: keyOrder).map { "\($0)=\(show(m[$0]!))" }.joined(separator: ",") + "}"
    case .pairs(let ps): return "{" + ps.map { show($0.key) + "=" + show($0.value) }.joined(separator: ",") + "}"
    case .opaque(let b): return "#" + hex(b)
    }
}

func show(_ d: Descriptor) -> String { hex(Bytes(d.id.prefix(8))) }

func show(_ entries: [Entry]) -> String {
    "[" + entries.map { "\($0.age):\(show($0.d))" }.joined(separator: ",") + "]"
}

/// The fields of a frame as `name=value` texts, in name order.
func shownFields(_ f: Frame) -> [String] {
    var m: [String: String] = [:]
    switch f {
    case .advert(let d): m["d"] = show(d)
    case .keyRotated(let kid): m["kid"] = hex(kid)
    case .shuffle(let store, let entries), .shuffleReply(let store, let entries), .sampleReply(let store, let entries):
        m["store"] = store
        m["entries"] = show(entries)
    case .sample(let store, let n):
        m["store"] = store
        m["n"] = String(n)
    case .done: break
    case .other(_, let fields):
        for (k, v) in fields { m[k] = show(v) }
    }
    return m.keys.sorted(by: keyOrder).map { "\($0)=\(m[$0]!)" }
}

/// What happened on one connection, as plain values. Expected behaviour of a peer is never an error thrown.
///
///     what   "reply"        dialing: a reply frame arrived and is the reply of the request (frame, body)
///            "served"       listening: the peer was admitted and its request read (frame, body); `sent` says what
///                           went back: "reply" or "close"
///            "key_rotated"  the peer answered this side's advert with key_rotated; `kid` is the kid it named
///            "refused"      THIS side refused the peer or its frame; `reason` says why ("key_rotated": this side
///                           sent the frame)
///            "closed"       the connection closed before the exchange was complete
///            "timeout"      nothing came within the time allowed
///            "handshake_failed"  no tempus/2 session: the PQNoise handshake failed (dialing: the peer is not the
///                           holder of the key dialed), or the first sealed message did not open
///            "unreachable"  dialing: no TCP connection, or a value that cannot be used (the reason says which)
///     stage  where it ended: "handshake", "advert", "request", "reply", "done"
///     advert the peer's descriptor, once its advert was read (also when it was then refused)
///     typ    the type in the peer's token, once the advert verified
public struct Outcome {
    public var what: String
    public var stage: String
    public var reason = ""
    public var frame: Frame?
    public var body: Bytes = []
    public var advert: Descriptor?
    public var typ = ""
    public var kid: Bytes?
    public var sent = ""

    public init(_ what: String, _ stage: String, reason: String = "") {
        self.what = what
        self.stage = stage
        self.reason = reason
    }

    /// One deterministic line, in the form of the Python example's: nothing of the wall clock.
    public var line: String {
        var parts = [what]
        if what != "reply" && what != "served" { parts.append("at=" + stage) }
        if let frame {
            parts.append(frame.kind)
            parts += shownFields(frame)
        }
        if !sent.isEmpty { parts.append("sent=" + sent) }
        if let kid { parts.append("kid=" + hex(kid)) }
        if let advert { parts.append("peer=" + show(advert)) }
        if !typ.isEmpty { parts.append("typ=" + typ) }
        if !reason.isEmpty { parts.append("reason=\"\(reason)\"") }
        return parts.joined(separator: " ")
    }
}
