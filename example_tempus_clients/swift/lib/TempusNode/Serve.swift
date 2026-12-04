// Calls between tempus nodes (milestone T9; development-plan/tempus-design.md sections 7, 9 and 17.8; owner's rulings
// OQ-26 and NQ-24 to NQ-29 of 2026-11-30): what a tempus node that serves call and cast holds, as the BEES node holds it.
//
// Serving. An application gives its node a table of the functions it exports (Serving), and the node judges every
// admitted call or cast as the table actor of src/tempus/bees_tempus_bridge.silica judges it (the one table actor a
// bridge and a serving tempus node run): the per-peer table and its score, the bounds the application passed (ruling
// NQ-29: the record a bridge's application passes, no defaults, the literal ceilings of design 17.5), TRUST's request
// check, the forbidden guard, the spec of the peer's type (TempusConfig.edgeSpec; a peer admitted as a bridge or a
// sentinel may call nothing on a tempus node, ruling NQ-26), the function in the table and its arguments' types. The
// audit events keep their bridge_ names (bridge_admitted, bridge_score, ...): they are the events of the one table
// actor (ruling NQ-29). An admitted request is handed to the application, which answers it exactly once: with a value,
// with a failure, or with "run the function" (a worker of its own). The call timeout bounds it whichever it chooses.
// No error body crosses: the caller of a refused or failed request sees only the close.
//
// ServeTable is the per-peer table and the order of the checks, kept by the node's queue (Node.swift); its lines are
// handed to `say`. Everything it writes, and the order, is the table actor's.
import Foundation
import TempusClient

// ---------------------------------------------------------------- what the application gives
/// What an admitted peer of one type may call (a TRUST whitelist entry's permission spec: inter-nodal-modes 3.3, the
/// forms of bees.config's edge_spec): `nothing` (bees.config's none), `anything` (any), or the listed modules (every
/// function of a module, or the listed functions with their arities).
public enum PermissionSpec: Sendable, Equatable {
    case nothing
    case anything
    case list([ModulePermission])

    /// True when the spec permits m:f/a (bees_tempus_spec@permitted, as tools/bees_tempus_gen.py spec writes it).
    public func permits(_ m: String, _ f: String, _ a: Int) -> Bool {
        switch self {
        case .nothing: return false
        case .anything: return true
        case .list(let mods):
            return mods.contains { p in p.module == m && (p.functions?.contains(FunctionArity(f, a)) ?? true) }
        }
    }
}

/// One module of a spec: `functions` nil permits every function of it.
public struct ModulePermission: Sendable, Equatable {
    public var module: String
    public var functions: [FunctionArity]?

    public init(module: String, functions: [FunctionArity]?) {
        self.module = module
        self.functions = functions
    }
}

public struct FunctionArity: Sendable, Equatable {
    public var name: String
    public var arity: Int

    public init(_ name: String, _ arity: Int) {
        self.name = name
        self.arity = arity
    }
}

/// The bounds a serving node is given by its application (design 17.5; ruling NQ-29: the record a bridge's application
/// passes): the score limit, the per-peer table's size, the requests per peer per interval and the interval, the
/// requests in flight per peer and in total, the call timeout. No defaults; each outside its bounds refuses the start.
public struct ServeLimits: Sendable, Equatable {
    public var scoreLimit: Int
    public var tableSize: Int
    public var rate: Int
    public var rateIntervalMs: Int
    public var inflightPerPeer: Int
    public var inflightTotal: Int
    public var callTimeoutMs: Int

    public init(scoreLimit: Int, tableSize: Int, rate: Int, rateIntervalMs: Int, inflightPerPeer: Int, inflightTotal: Int,
                callTimeoutMs: Int) {
        self.scoreLimit = scoreLimit
        self.tableSize = tableSize
        self.rate = rate
        self.rateIntervalMs = rateIntervalMs
        self.inflightPerPeer = inflightPerPeer
        self.inflightTotal = inflightTotal
        self.callTimeoutMs = callTimeoutMs
    }

    /// nil when the start may go on; else why not, in the order and with the words of bees_tempus_bridge@lim_why.
    public func refusal() -> String? {
        if scoreLimit < 0 { return "score_limit is below 0" }
        if tableSize < 1 || tableSize > 4096 { return "table_size is not 1 to 4096" }
        if rate < 1 || rate > 1000000 { return "rate is not 1 to 1000000" }
        if rateIntervalMs < 1 || rateIntervalMs > 3600000 { return "rate_interval_ms is not 1 to 3600000" }
        if inflightPerPeer < 1 || inflightPerPeer > 64 { return "inflight_per_peer is not 1 to 64" }
        if inflightTotal < 1 || inflightTotal > 64 { return "inflight_total is not 1 to 64" }
        if callTimeoutMs < 1 || callTimeoutMs > 3600000 { return "call_timeout_ms is not 1 to 3600000" }
        return nil
    }
}

/// One function a serving node exports (a line of a TRUST manifest: tools/bees_trust_gen.py mfa). A peer names it by
/// `module`, `function` and the arity. `check` is the declared types of its arguments: nil when the arguments are of
/// them, else the word of the refusal (a Silica table says the language's rejection atom, as bad_variant); it is asked
/// before the request is admitted. `run` is the function: its value is the result; a thrown error is the function
/// failing, which the caller sees as a close. Both may be called on any thread; `run` runs on a worker of its own.
public struct ExportedFunction: Sendable {
    public var module: String
    public var function: String
    public var arity: Int
    public var check: @Sendable ([Term]) -> String?
    public var run: @Sendable ([Term]) throws -> Term

    public init(module: String, function: String, arity: Int, check: @escaping @Sendable ([Term]) -> String?,
                run: @escaping @Sendable ([Term]) throws -> Term) {
        self.module = module
        self.function = function
        self.arity = arity
        self.check = check
        self.run = run
    }

    var mfa: String { "\(module):\(function)/\(arity)" }
}

/// What a serving node is given (tempus_node_serve's `lim` and the program's MFA table): the bounds, the exported
/// functions, and `requests`, which is handed every admitted call or cast on the node's queue (it must return quickly
/// and answer each request exactly once, now or later, from any thread).
public struct Serving: Sendable {
    public var limits: ServeLimits
    public var functions: [ExportedFunction]
    public var requests: @Sendable (ServedRequest) -> Void

    public init(limits: ServeLimits, functions: [ExportedFunction], requests: @escaping @Sendable (ServedRequest) -> Void) {
        self.limits = limits
        self.functions = functions
        self.requests = requests
    }

    /// nil when the start may go on; else why not (the node then writes `serve: boot refused: WHY`): the bounds
    /// (bees_tempus_bridge@lim_why), the node's type, then the table as tools/bees_trust_gen.py mfa refuses a manifest.
    func refusal(role: PeerType) -> String? {
        if let why = limits.refusal() { return why }
        if role != .edge { return "the TEMPUS identity's type is not edge" }
        for (k, f) in functions.enumerated() {
            if f.arity < 0 || f.arity > 255 { return "\(f.mfa): the arity is not 0 to 255" }
            if functions[..<k].contains(where: { $0.module == f.module && $0.function == f.function && $0.arity == f.arity }) {
                return "\(f.mfa) listed twice"
            }
        }
        return nil
    }
}

/// One admitted call or cast, as the application is handed it (message 90 of the table actor). Answer it exactly once:
/// result(_:), fail(_:) or run(). A later answer, and any answer after the call timeout, is dropped.
public final class ServedRequest: @unchecked Sendable {
    /// The arguments as decoded (TRUST's subset), and the function's text "m:f/arity".
    public let args: [Term]
    public let mfa: String
    /// The function's place in Serving.functions.
    public let slot: Int
    /// True for a call (its value goes back as a result frame), false for a cast (never answered).
    public let isCall: Bool
    /// The admitted caller's peer id: the SHA-512 of the Ed25519 key it proved in the TLS handshake (64 bytes). It
    /// is the id admission established, never an id a frame or an advert claims.
    public let peerId: Bytes
    /// The admitted caller's type, as its token states it: "tempus_edge", "tempus_bridge" or "tempus_sentinel".
    public let peerType: String
    let number: Int
    weak var node: TempusNode?

    init(args: [Term], mfa: String, slot: Int, isCall: Bool, peerId: Bytes, peerType: String, number: Int, node: TempusNode) {
        self.args = args
        self.mfa = mfa
        self.slot = slot
        self.isCall = isCall
        self.peerId = peerId
        self.peerType = peerType
        self.number = number
        self.node = node
    }

    /// The value of the call (written in TRUST's subset; a value that has none is the function failing). For a cast
    /// the value is not sent: the cast is closed.
    public func result(_ value: Term) { node?.answer(number, .value(value)) }
    /// The request failed: the peer's connection is closed with no reply; `why` is for this node only.
    public func fail(_ why: String) { node?.answer(number, .failed(why)) }
    /// The node runs the exported function itself, on a worker of its own.
    public func run() { node?.answer(number, .run) }
}

// ---------------------------------------------------------------- the per-peer table (bees_tempus_bridge.silica, tbr)
/// One peer of the table: its id, its token's expiry, its score, the start of its rate interval (monotonic ms) and the
/// requests in it, and its requests in flight.
package struct TableEntry: Equatable, Sendable {
    package var id: Bytes
    package var exp: Int64
    package var sc: Int
    package var w0: Int64
    package var wn: Int
    package var inf: Int
}

package struct ServeTable: Sendable {
    package let limits: ServeLimits
    package private(set) var tab: [TableEntry] = []
    package private(set) var tot = 0

    package init(limits: ServeLimits) { self.limits = limits }

    package static func audit(_ id: Bytes, _ event: String, _ what: String, _ cid: Int) -> String {
        "[tempus audit] \(event) peer=\(hex(Array(id.prefix(8)))) \(what) a\(cid)"
    }

    private func find(_ id: Bytes) -> TableEntry? { tab.first { $0.id == id } }

    private mutating func put(_ p: TableEntry) {
        if let i = tab.firstIndex(where: { $0.id == p.id }) { tab[i] = p } else { tab.append(p) }
    }

    /// The entries whose token has expired (now >= exp) and that have nothing in flight leave, one line each (in the
    /// order pe_prune writes them: from the end of the table).
    private mutating func prune(now: Int64, cid: Int, _ say: (String) -> Void) {
        for p in tab.reversed() where now >= p.exp && p.inf == 0 { say(Self.audit(p.id, "bridge_forgot", "its token has expired", cid)) }
        tab.removeAll { now >= $0.exp && $0.inf == 0 }
    }

    /// The request's entry: found (its expiry the later of the two), or new (the table full: the entry whose token
    /// expires first is dropped, the first of equals).
    private mutating func entry(_ id: Bytes, exp: Int64, ms: Int64, cid: Int, _ say: (String) -> Void) {
        if var p = find(id) {
            p.exp = max(exp, p.exp)
            put(p)
            return
        }
        var soonest: TableEntry?
        for h in tab where soonest == nil || h.exp < soonest!.exp { soonest = h }
        if tab.count >= limits.tableSize, let o = soonest {
            say(Self.audit(o.id, "bridge_table_full", "dropped: its token expires first", cid))
            tab.removeAll { $0.id == o.id }
        }
        tab.append(TableEntry(id: id, exp: exp, sc: 0, w0: ms, wn: 0, inf: 0))
    }

    /// A refusal: one line, the score raised by `up`, the entry kept.
    private mutating func refuse(_ p: TableEntry, _ event: String, _ what: String, _ up: Int, _ cid: Int, _ say: (String) -> Void) {
        var p2 = p
        p2.sc += up
        say(Self.audit(p.id, event, what, cid))
        if up > 0 { say(Self.audit(p.id, "bridge_score", "raised to \(p2.sc) by \(event)", cid)) }
        put(p2)
    }

    package enum Verdict: Equatable {
        /// Closed with no reply; the lines are written.
        case refused
        /// Admitted: the request, its function's place and its decoded arguments.
        case admitted(RequestCheck, slot: Int, args: [Term])
    }

    /// One call or cast of an admitted peer (82), in the table actor's order: the score above the limit, the whole
    /// node's in-flight bound, the peer's in-flight bound, its rate, TRUST's request check (with the ceiling: the node
    /// walked the frame with its term_depth_max before), the forbidden guard, the spec, the function in the table, its
    /// arguments' types. `permits` is the spec of the peer's type; `depth` the node's term_depth_max (the decode of the
    /// arguments, as the MFA table's).
    package mutating func request(_ body: Bytes, peerId id: Bytes, exp: Int64, now: Int64, ms: Int64, cid: Int,
                                  atoms: Set<Bytes>, depth: Int, permits: (String, String, Int) -> Bool,
                                  functions: [ExportedFunction], _ say: (String) -> Void) -> Verdict {
        prune(now: now, cid: cid, say)
        entry(id, exp: exp, ms: ms, cid: cid, say)
        let p0 = find(id)!
        if p0.sc > limits.scoreLimit {
            refuse(p0, "bridge_refused", "score \(p0.sc) is above the limit \(limits.scoreLimit)", 0, cid, say)
            return .refused
        }
        if tot >= limits.inflightTotal {
            refuse(p0, "bridge_busy", "the bridge's requests in flight are at their bound", 0, cid, say)
            return .refused
        }
        if p0.inf >= limits.inflightPerPeer {
            refuse(p0, "bridge_inflight", "the peer's requests in flight are at their bound", 1, cid, say)
            return .refused
        }
        var p = p0
        if ms - p0.w0 >= Int64(limits.rateIntervalMs) {
            p.w0 = ms
            p.wn = 0
        }
        if p.wn >= limits.rate {
            refuse(p, "bridge_rate", "more than \(limits.rate) requests in \(limits.rateIntervalMs) ms", 1, cid, say)
            return .refused
        }
        p.wn += 1
        let r = parseRequest(body, depth: depthCeiling, atoms: atoms)
        if !r.what.isEmpty {
            refuse(p, "protocol_error", r.what, 1, cid, say)
            return .refused
        }
        if forbidden(r.m, r.f) {
            refuse(p, "forbidden_mfa", r.mfa, 1, cid, say)
            return .refused
        }
        if !permits(r.m, r.f, r.a) {
            refuse(p, "permission_denied", r.mfa, 1, cid, say)
            return .refused
        }
        guard let slot = functions.firstIndex(where: { $0.module == r.m && $0.function == r.f && $0.arity == r.a }) else {
            refuse(p, "permission_denied", r.mfa + " is not in the program", 1, cid, say)
            return .refused
        }
        // the declared types: the arguments decoded (TRUST's subset, the node's term_depth_max), then the function's check
        var why = ""
        var args: [Term] = []
        do {
            guard case .list(let xs) = try etfDecode([131] + r.args, depthMax: depth, profile: .trust) else { throw Refused("bad_tag") }
            args = xs
            why = functions[slot].check(xs) ?? ""
        } catch {
            why = "\(error)"
        }
        if !why.isEmpty {
            refuse(p, "protocol_error", r.mfa + ": args refused " + why, 1, cid, say)
            return .refused
        }
        say(Self.audit(p.id, "bridge_admitted", (r.isCall ? "call " : "cast ") + r.mfa, cid))
        p.inf += 1
        put(p)
        tot += 1
        return .admitted(r, slot: slot, args: args)
    }

    /// A request's outcome (93): how 0 success (`answered` true when a result goes back), 1 the function failed, 2 the
    /// call timeout. The counts, the score, one or two lines.
    package mutating func outcome(peerId id: Bytes, how: Int, answered: Bool, cid: Int, _ say: (String) -> Void) {
        let found = find(id)
        let p = found ?? TableEntry(id: [], exp: 0, sc: 0, w0: 0, wn: 0, inf: 0)
        let sc = how == 0 ? max(p.sc - 1, 0) : p.sc + 1
        let ev = how == 0 ? "bridge_done" : how == 1 ? "user_code_error" : "timeout"
        let what = how == 0 ? (answered ? "answered" : "the cast ran") : how == 1 ? "the function failed" : "the call took longer than call_timeout_ms"
        say(Self.audit(id, ev, what, cid))
        if sc != p.sc { say(Self.audit(id, "bridge_score", (how == 0 ? "lowered to " : "raised to ") + "\(sc)", cid)) }
        if var q = found {
            q.sc = sc
            q.inf = max(q.inf - 1, 0)
            put(q)
        }
        tot = max(tot - 1, 0)
    }

    /// The node refused this peer before it could ask anything (ruling NQ-19: the connection's refusals, and the
    /// too-deep call frame), 83: the score rises by one. `exp` is the expiry of its token when the token was verified,
    /// nil when it was not: a peer the table does not hold gets an entry only on a verified token.
    package mutating func connRefused(event: String, peerId id: Bytes, exp: Int64?, now: Int64, ms: Int64, cid: Int,
                                      _ say: (String) -> Void) {
        prune(now: now, cid: cid, say)
        if id.isEmpty || (find(id) == nil && exp == nil) { return }
        if let exp { entry(id, exp: exp, ms: ms, cid: cid, say) }
        var p = find(id)!
        p.sc += 1
        say(Self.audit(id, "bridge_score", "raised to \(p.sc) by \(event)", cid))
        put(p)
    }
}
