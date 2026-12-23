// The configuration of a node: the keys of the `tempus` section of bees.config (design section 11) as one value the
// application builds, with the bounds and the refusal texts of tools/bees_tempus_conf.py and the boot refusals of
// bees_tempus_node@boot_why. Nothing has a default and nothing is clamped: a value outside its bounds refuses the start.
// A key the Silica node requires is a property without a default here, so leaving it out does not compile. The keys of
// calls (rulings OQ-26, NQ-26 to NQ-28 of 2026-11-30) are optional in bees.config, so they are optional here: the three
// specs are none when not given (bees.config's own `none`), and without term_depth_max the node is passed 6, the
// literal of tempus/2 (no default of the key: such a node takes a call frame exactly as it takes every other frame).
// tempus/2 (development-plan/semp-pqnoise.md 14.12): the producer's key is an ML-DSA-87 public key, the tempus
// whitelist is a list of ML-KEM-1024 public keys (an entry's peer id is the SHA-512 of its key), and a sentinel is an
// address AND a public key, because a connection is dialed to a key.
import TempusClient

public enum PeerType: String, Sendable, CaseIterable {
    case edge = "tempus_edge"
    case bridge = "tempus_bridge"
    case sentinel = "tempus_sentinel"

    /// The name of the role in the configuration: edge, bridge, sentinel.
    public var role: String { String(rawValue.dropFirst(7)) }
}

/// capacity, shuffle_length and tick_ms of one store.
public struct StoreConfig: Sendable {
    public var capacity: Int
    public var shuffleLength: Int
    public var tickMs: Int

    public init(capacity: Int, shuffleLength: Int, tickMs: Int) {
        self.capacity = capacity
        self.shuffleLength = shuffleLength
        self.tickMs = tickMs
    }
}

/// A sentinel the node joins through: an IPv4 literal, a port and the sentinel's public key (ML-KEM-1024, 1568 bytes).
/// A sentinel is an address AND a key: a tempus/2 connection is dialed to a key, and an address alone reaches nobody.
/// The key must also be in `whitelist`, or the node refuses the sentinel's advert (the whitelist rule).
public struct Sentinel: Sendable {
    public var host: String
    public var port: Int
    public var key: Bytes

    public init(host: String, port: Int, key: Bytes) {
        self.host = host
        self.port = port
        self.key = key
    }
}

/// A configuration, or an identity, that the node refuses to start with. `reason` is the text an operator reads.
public struct ConfigRefused: Error, Equatable, CustomStringConvertible {
    public let reason: String
    public var description: String { reason }
}

public struct TempusConfig: Sendable {
    /// The node's own type, and the `typ` its token must carry. `bridge` is refused: see refusal().
    public var role: PeerType
    /// An IPv4 literal, or "localhost". "0.0.0.0" listens on every IPv4 interface.
    public var listenAddress: String
    public var port: Int
    /// Required unless the node is the first sentinel (role sentinel): 1 to 16.
    public var sentinels: [Sentinel]
    public var edge: StoreConfig
    public var bridge: StoreConfig
    public var sentinel: StoreConfig
    /// The one current producer key: its kid (1 to 64 bytes) and the ML-DSA-87 public key, 2592 bytes.
    public var producerKid: Bytes
    public var producerKey: Bytes
    /// The `tempus` whitelist: the public keys (ML-KEM-1024, 1568 bytes each) of the bridges and sentinels this node
    /// accepts, in the order the audit lines number them. An entry's peer id is the SHA-512 of its key: one key, one
    /// peer id.
    public var whitelist: [Bytes]
    public var shuffleTimeoutMs: Int
    public var inflightMax: Int
    public var clockSkewMs: Int
    public var clockBack: ClockBack
    /// Required when clockBack is stop; refused under follow and hold.
    public var clockBackLimitS: Int?
    public var clockFail: ClockFail
    public var clockReadMs: Int
    public var joinRetryInitialMs: Int
    public var joinRetryMaxMs: Int
    /// What an admitted peer of each type may call here (bees.config edge_spec, bridge_spec, sentinel_spec). Read only
    /// by a node made with a serving table (TempusNode(config:identity:serving:...)); on a tempus node (role edge) only
    /// edgeSpec may be other than .nothing (ruling NQ-26), on a sentinel none of them (ruling NQ-27).
    public var edgeSpec: PermissionSpec
    public var bridgeSpec: PermissionSpec
    public var sentinelSpec: PermissionSpec
    /// term_depth_max (ruling NQ-28): the nesting limit of a whole call, cast or result frame, 1 to 128; required when
    /// a spec is not none. nil: the node uses 6. The frames of tempus/2 keep the literal 6.
    public var termDepthMax: Int?
    /// The atoms the application's program holds beside BEES's own (a Silica program's own .atoms file): the modules
    /// and functions it exports or calls, and every atom their arguments and results carry. A frame with an atom held
    /// by neither is refused unknown_atom, as a Silica node built without that atom refuses it.
    public var programAtoms: [String]

    public init(role: PeerType, listenAddress: String, port: Int, sentinels: [Sentinel], edge: StoreConfig,
                bridge: StoreConfig, sentinel: StoreConfig, producerKid: Bytes, producerKey: Bytes, whitelist: [Bytes],
                shuffleTimeoutMs: Int, inflightMax: Int, clockSkewMs: Int, clockBack: ClockBack, clockBackLimitS: Int?,
                clockFail: ClockFail, clockReadMs: Int, joinRetryInitialMs: Int, joinRetryMaxMs: Int,
                edgeSpec: PermissionSpec = .nothing, bridgeSpec: PermissionSpec = .nothing, sentinelSpec: PermissionSpec = .nothing,
                termDepthMax: Int? = nil, programAtoms: [String] = []) {
        self.role = role
        self.listenAddress = listenAddress
        self.port = port
        self.sentinels = sentinels
        self.edge = edge
        self.bridge = bridge
        self.sentinel = sentinel
        self.producerKid = producerKid
        self.producerKey = producerKey
        self.whitelist = whitelist
        self.shuffleTimeoutMs = shuffleTimeoutMs
        self.inflightMax = inflightMax
        self.clockSkewMs = clockSkewMs
        self.clockBack = clockBack
        self.clockBackLimitS = clockBackLimitS
        self.clockFail = clockFail
        self.clockReadMs = clockReadMs
        self.joinRetryInitialMs = joinRetryInitialMs
        self.joinRetryMaxMs = joinRetryMaxMs
        self.edgeSpec = edgeSpec
        self.bridgeSpec = bridgeSpec
        self.sentinelSpec = sentinelSpec
        self.termDepthMax = termDepthMax
        self.programAtoms = programAtoms
    }

    public func store(_ t: PeerType) -> StoreConfig { t == .edge ? edge : t == .bridge ? bridge : sentinel }

    /// The spec of an admitted peer of type `t`.
    public func spec(_ t: PeerType) -> PermissionSpec { t == .edge ? edgeSpec : t == .bridge ? bridgeSpec : sentinelSpec }

    /// The nesting limit of a call, cast or result frame: term_depth_max, or 6 when it is not given.
    public var depth: Int { termDepthMax ?? 6 }

    /// True when the listen address is a loopback address.
    public var listensOnLoopback: Bool { listenAddress == "localhost" || (isIPv4(listenAddress) && listenAddress.hasPrefix("127.")) }

    /// nil when a node may start with this configuration; else why not, as `tempus.KEY: text`, in the order and with
    /// the texts of tools/bees_tempus_conf.py.
    public func refusal() -> String? {
        func int(_ key: String, _ v: Int, _ lo: Int, _ hi: Int) -> String? {
            if v < lo { return "tempus.\(key): \(v) is below \(lo) (bounds \(lo) to \(hi); never clamped)" }
            if v > hi { return "tempus.\(key): \(v) is above \(hi) (bounds \(lo) to \(hi); never clamped)" }
            return nil
        }
        if role == .bridge {
            return "tempus.role: bridge needs mode tempus-trust (a bridge runs TRUST and TEMPUS); this extension has no TRUST side and cannot be a bridge"
        }
        if listenAddress != "localhost" && !isIPv4(listenAddress) {
            return "tempus.listen_address: \"\(listenAddress)\" is not an IPv4 literal or localhost (this extension listens on IPv4 only)"
        }
        for (key, v, lo, hi) in [("port", port, 1, 65535), ("shuffle_timeout_ms", shuffleTimeoutMs, 100, 60000),
                                 ("inflight_max", inflightMax, 1, 64), ("clock_skew_ms", clockSkewMs, 0, 300000),
                                 ("join_retry_initial_ms", joinRetryInitialMs, 100, 3600000),
                                 ("join_retry_max_ms", joinRetryMaxMs, 100, 3600000), ("clock_read_ms", clockReadMs, 100, 60000)] {
            if let why = int(key, v, lo, hi) { return why }
        }
        if joinRetryMaxMs < joinRetryInitialMs { return "tempus.join_retry_max_ms: below join_retry_initial_ms" }
        if clockBack == .stop {
            guard let limit = clockBackLimitS else {
                return "tempus.clock_back_limit_s: required when clock_back is stop (no default)"
            }
            if let why = int("clock_back_limit_s", limit, 0, 86400) { return why }
        } else if clockBackLimitS != nil {
            return "tempus.clock_back_limit_s: clock_back is \(clockBack.rawValue), so no step back stops the node: remove clock_back_limit_s (it is for clock_back stop only)"
        }
        for t in PeerType.allCases {
            let s = store(t), path = t.role
            if let why = int("\(path).capacity", s.capacity, 1, 256) ?? int("\(path).shuffle_length", s.shuffleLength, 1, 64)
                ?? int("\(path).tick_ms", s.tickMs, 100, 3600000) { return why }
            if s.shuffleLength > s.capacity {
                return "tempus.\(path).shuffle_length: \(s.shuffleLength) is above the capacity \(s.capacity)"
            }
        }
        if producerKid.count < 1 || producerKid.count > 64 { return "tempus.producer_key: the kid is not 1 to 64 bytes" }
        if producerKey.count != producerKeyBytes { return "tempus.producer_key: the public key is not 2592 bytes" }
        for (k, key) in whitelist.enumerated() where key.count != publicKeyBytes {
            return "tempus.whitelist: entry \(k) is not an ML-KEM-1024 public key (1568 bytes)"
        }
        if sentinels.isEmpty {
            if role != .sentinel { return "tempus.sentinels: required unless the node is the first sentinel (role sentinel)" }
        } else if sentinels.count > 16 {
            return "tempus.sentinels: expected a list of 1 to 16 {Host, Port, Key}"
        }
        for s in sentinels {
            if !isIPv4(s.host) { return "tempus.sentinels: \"\(s.host)\" is not an IPv4 literal (this extension resolves no host name)" }
            if let why = int("sentinels", s.port, 1, 65535) { return why }
            if s.key.count != publicKeyBytes {
                return "tempus.sentinels: the public key of \"\(s.host):\(s.port)\" is not 1568 bytes (a sentinel is an address and a key)"
            }
        }
        // rulings NQ-26 and NQ-27 of 2026-11-30: who may be given a spec other than none
        for t in PeerType.allCases where spec(t) != .nothing {
            let key = "tempus.\(t.role)_spec"
            if role == .sentinel { return key + ": on a sentinel only none: a sentinel serves no call (ruling NQ-27)" }
            if role == .edge && t != .edge {
                return key + ": on a tempus node (role edge) only none: a bridge or a sentinel calls nothing on a tempus node (ruling NQ-26)"
            }
        }
        // ruling NQ-28: the nesting limit of call, cast and result frames; required of a node that serves calls
        if let d = termDepthMax {
            if let why = int("term_depth_max", d, 1, depthCeiling) { return why }
        } else if PeerType.allCases.contains(where: { spec($0) != .nothing }) {
            return "tempus.term_depth_max: required when the node serves calls (edge_spec, bridge_spec or sentinel_spec is not none; no default)"
        }
        return nil
    }
}

/// The node's TEMPUS identity, passed by the application: its ML-KEM-1024 identity key (IdentityKey(pemFile:) reads
/// a key file, IdentityKey() makes a new key), the producer's token for that key, and the address other nodes dial
/// ("a.b.c.d:port"). The private key stays an object of the cryptographic library: the node never holds it as bytes.
public struct NodeIdentity: Sendable {
    public var key: IdentityKey
    public var token: Bytes
    public var address: String

    public init(key: IdentityKey, token: Bytes, address: String) {
        self.key = key
        self.token = token
        self.address = address
    }
}

func isIPv4(_ s: String) -> Bool {
    let parts = s.split(separator: ".", omittingEmptySubsequences: false)
    return parts.count == 4 && parts.allSatisfy { p in
        !p.isEmpty && p.count <= 3 && p.utf8.allSatisfy { $0 >= 48 && $0 <= 57 } && Int(p)! <= 255
    }
}

/// An address this node dials: a dotted quad, a colon, a port of 1 to 65535 in decimal. A name is not resolved.
func dialable(_ addr: Bytes) -> Bool {
    guard let text = String(validating: addr, as: UTF8.self), let c = text.firstIndex(of: ":") else { return false }
    let host = text[..<c], port = text[text.index(after: c)...]
    let quads = host.split(separator: ".", omittingEmptySubsequences: false)
    guard quads.count == 4, quads.allSatisfy({ !$0.isEmpty && $0.count <= 3 && $0.utf8.allSatisfy { $0 >= 48 && $0 <= 57 } }),
          !port.isEmpty, port.count <= 5, port.utf8.allSatisfy({ $0 >= 48 && $0 <= 57 }), let p = Int(port) else { return false }
    return p >= 1 && p <= 65535
}

/// What refuses a node's start from its identity (bees_tempus_node@boot_why, with its texts): nil when it may start.
func identityRefusal(role: PeerType, pub: Bytes, token: Bytes) -> String? {
    let fields: TokenFields
    do {
        fields = try readToken(token).fields
    } catch {
        return "the node's token does not read: \(error)"
    }
    if fields.typ != role.rawValue { return "the node's token is for another peer type than the node's" }
    if fields.sub != pub { return "the node's token names another key" }
    return nil
}
