// Admission as the node judges it (design section 4), with the order and the reason texts of
// src/tempus/bees_tempus_admit.silica and of the connection actor (src/tempus/dangerous_bees_tempus_conn.silica), so
// that a node of this extension and a Silica node write the same audit line for the same refusal.
import TempusClient

public enum Admission {
    public static let rotated = "key_rotated"

    /// The checks that need no key operation, in the node's order: the descriptor's lengths, the token's structure,
    /// the kid (a token under another kid is "key_rotated" whatever else is wrong with it), the window
    /// nbf - skew <= now < exp + skew, sub, and, when `want` is given, the token's type. "" when all pass.
    public static func pre(_ d: Descriptor, kid: Bytes, now: Int64, skew: Int64, want: PeerType?)
        -> (why: String, fields: TokenFields?, payload: Bytes, sig: Bytes) {
        guard d.id.count == 64, d.pub.count == 32, d.addr.count >= 3, d.addr.count <= 261,
              d.token.count >= 65, d.token.count <= 1024 else {
            return ("a field of the descriptor has a wrong length", nil, [], [])
        }
        let t: (fields: TokenFields, payload: Bytes, sig: Bytes)
        do {
            t = try readToken(d.token)
        } catch {
            return ("\(error)", nil, [], [])
        }
        let f = t.fields
        if f.kid != kid { return (rotated, f, [], []) }
        if now < f.nbf - skew { return ("the token is not valid yet", f, [], []) }
        if now >= f.exp + skew { return ("the token has expired", f, [], []) }
        if f.sub != d.pub { return ("sub is not the peer's key", f, [], []) }
        if let want, f.typ != want.rawValue { return ("typ is not the store's type", f, [], []) }
        return ("", f, t.payload, t.sig)
    }

    /// The two key operations that follow pre(): the id is the SHA-512 of pub, and the producer's signature over the
    /// token's payload as received. "" when both pass.
    public static func keys(_ d: Descriptor, payload: Bytes, sig: Bytes, producerKey: Bytes) -> String {
        if sha512(d.pub) != d.id { return "id is not the SHA-512 of pub" }
        if !ed25519Verify(pub: producerKey, message: payload, sig: sig) { return "the signature does not verify" }
        return ""
    }

    /// A descriptor admitted to a store without contact (an entry of a shuffle or sample frame; ruling OQ-4).
    public static func entry(_ d: Descriptor, kid: Bytes, producerKey: Bytes, now: Int64, skew: Int64, want: PeerType?) -> String {
        let p = pre(d, kid: kid, now: now, skew: skew, want: want)
        return p.why.isEmpty ? keys(d, payload: p.payload, sig: p.sig, producerKey: producerKey) : p.why
    }

    /// The whitelist rule (rulings OQ-3, NQ-4), both sides: `listed` says whether the peer's certificate is in the
    /// tempus whitelist. "" when it holds.
    public static func whitelist(typ: String, listed: Bool) -> String {
        if typ == PeerType.edge.rawValue {
            return listed ? "a certificate of the tempus whitelist with a token whose typ is not tempus_bridge or tempus_sentinel" : ""
        }
        return listed ? "" : "a tempus_bridge or tempus_sentinel token under a certificate that is not in the tempus whitelist"
    }

    /// True when `sig` is the peer's signature over nonce || token.
    public static func proof(pub: Bytes, nonce: Bytes, token: Bytes, sig: Bytes) -> Bool {
        ed25519Verify(pub: pub, message: nonce + token, sig: sig)
    }
}

// ---------------------------------------------------------------- what a body is, as the node's connection reads it
let requestKinds = ["advert", "pop_challenge", "pop_response", "key_rotated", "shuffle", "shuffle_reply", "sample",
                    "sample_reply", "done", "call", "cast", "result"]
/// Every atom a production BEES node holds: exactly the union of src/tempus/bees_tempus.atoms and
/// src/trust/bees_trust.atoms (a Silica node is built with both files). A body with any other atom is refused as
/// `unknown_atom`, which is what a Silica node says of the test-only tick and clock frames. tempus-node-tests reads the
/// two files and requires this list to equal their union, so the list cannot drift from them.
package let knownAtoms: Set<String> = [
    // src/tempus/bees_tempus.atoms: message kinds, peer types, keys of the frames and of the token
    "advert", "pop_challenge", "pop_response", "key_rotated", "shuffle", "shuffle_reply", "sample", "sample_reply", "done",
    "tempus_edge", "tempus_bridge", "tempus_sentinel",
    "d", "id", "pub", "addr", "nonce", "sig", "kid", "store", "entries", "age", "n", "sub", "typ", "nbf", "exp",
    // src/trust/bees_trust.atoms: frame keys and frame kinds
    "t", "ver", "req_id", "m", "f", "a", "args", "opts", "value", "token", "deadline_ms", "hello", "token_present",
    "token_issue", "call", "cast", "result", "goaway", "erlang",
    // src/trust/bees_trust.atoms: the language's rejection atoms
    "bad_version", "truncated", "trailing_bytes", "bad_tag", "too_large", "too_deep", "too_long", "out_of_range",
    "unknown_atom", "bad_variant", "missing_field", "duplicate_field", "unknown_field", "unsupported",
    // src/trust/bees_trust.atoms: trpc results
    "ok", "error", "dns_error", "connect_failed", "closed", "timeout", "protocol_error", "server_not_pinned",
]

// ---------------------------------------------------------------- the structure check of a node
// Every frame a node receives is walked before its kind is looked at, as the Silica node walks it: src/tempus/
// bees_tempus_frame.silica (kind, why_refused) runs bees_trust_frame@check(body, 6, 131072) of
// src/trust/bees_trust_frame.silica on every body. The walk accepts integers (97, 98, 110), floats (70), atoms of the
// four atom tags that name an atom of knownAtoms (else unknown_atom), binaries (109), byte lists (107), proper lists
// (108 ending in 106, else bad_tag), tuples (104, 105) and maps (116); every other tag is unsupported. At the top: one
// map of at most 16 pairs with atom keys, none of the keys of onceKeys twice, nested at most 6 deep, with no trailing
// bytes. The same walk as structure_reason of the Python extension (bees_tempus_codec.py), check by check and in the
// same order. (check also bounds args at 131072 bytes; a body is at most 131072 bytes, so no args is ever longer.)

/// The keys the walk refuses twice (key_bit of src/trust/bees_trust_frame.silica).
private let onceKeys: Set<String> = ["t", "ver", "req_id", "m", "f", "a", "args", "opts", "value", "token"]
/// knownAtoms as bytes: an atom is held when its bytes are those of a held atom's spelling. A node whose application
/// names atoms of its own (TempusConfig.programAtoms) holds these and those (TempusNode.atoms).
package let knownAtomBytes: Set<Bytes> = Set(knownAtoms.map { Bytes($0.utf8) })

private struct WalkRefused: Error {
    let why: String
}

private func isAtomTag(_ tag: UInt8) -> Bool { tag == 119 || tag == 115 || tag == 118 || tag == 100 }
/// The header length of an atom: 2 for the tags with a one-byte length (119, 115), 3 for those with two (118, 100).
private func atomHeader(_ tag: UInt8) -> Int { tag == 119 || tag == 115 ? 2 : 3 }

private struct Walk {
    let s: Bytes
    let dmax: Int
    var atoms: Set<Bytes> = knownAtomBytes
    /// False: any atom is taken (to find a value in a body that already passed the walk).
    var checkAtoms = true

    func u16(_ p: Int) -> Int { Int(s[p]) << 8 | Int(s[p + 1]) }
    func u32(_ p: Int) -> Int { Int(s[p]) << 24 | Int(s[p + 1]) << 16 | Int(s[p + 2]) << 8 | Int(s[p + 3]) }

    func need(_ end: Int) throws -> Int {
        if end > s.count { throw WalkRefused(why: "truncated") }
        return end
    }

    /// k terms from start, each at least one byte: refused before any is read if they cannot fit.
    func count(_ start: Int, _ k: Int, _ depth: Int) throws -> Int {
        if k > s.count - start { throw WalkRefused(why: "truncated") }
        var p = start
        for _ in 0..<k { p = try skip(p, depth) }
        return p
    }

    /// The position after the term at pos, nested `depth` deep.
    func skip(_ pos: Int, _ depth: Int) throws -> Int {
        if depth > dmax { throw WalkRefused(why: "too_deep") }
        if pos >= s.count { throw WalkRefused(why: "truncated") }
        let tag = s[pos]
        switch tag {
        case 97: return try need(pos + 2)
        case 98: return try need(pos + 5)
        case 70: return try need(pos + 9)
        case 106: return pos + 1
        case 110:
            _ = try need(pos + 2)
            return try need(pos + 3 + Int(s[pos + 1]))
        case 119, 115, 118, 100:
            let hdr = atomHeader(tag)
            _ = try need(pos + hdr)
            let end = try need(pos + hdr + (hdr == 2 ? Int(s[pos + 1]) : u16(pos + 1)))
            if checkAtoms && !atoms.contains(Bytes(s[(pos + hdr)..<end])) { throw WalkRefused(why: "unknown_atom") }
            return end
        case 109:
            _ = try need(pos + 5)
            return try need(pos + 5 + u32(pos + 1))
        case 107:
            _ = try need(pos + 3)
            return try need(pos + 3 + u16(pos + 1))
        case 108:
            _ = try need(pos + 5)
            let end = try count(pos + 5, u32(pos + 1), depth + 1)
            if end >= s.count { throw WalkRefused(why: "truncated") }
            if s[end] != 106 { throw WalkRefused(why: "bad_tag") }
            return end + 1
        case 104:
            _ = try need(pos + 2)
            return try count(pos + 2, Int(s[pos + 1]), depth + 1)
        case 105:
            _ = try need(pos + 5)
            return try count(pos + 5, u32(pos + 1), depth + 1)
        case 116:
            _ = try need(pos + 5)
            return try count(pos + 5, 2 * u32(pos + 1), depth + 1)
        default:
            throw WalkRefused(why: "unsupported")
        }
    }
}

/// The structure check a node makes on every frame before it looks at its kind, in the Silica node's order and with
/// its reasons: "" when the body passes, else the reason. `depth` is the nesting limit of the whole frame (the frame's
/// map is at depth 0); `atoms` the atoms the node holds.
package func structureReason(_ body: Bytes, depth: Int = 6, atoms: Set<Bytes> = knownAtomBytes) -> String {
    let n = body.count
    if n < 6 { return n >= 1 && body[0] != 131 ? "bad_version" : "truncated" }
    if body[0] != 131 { return "bad_version" }
    if body[1] != 116 { return "bad_tag" }
    let w = Walk(s: body, dmax: depth, atoms: atoms)
    let pairs = w.u32(2)
    if pairs > 16 { return "too_long" }
    var pos = 6
    var seen = Set<String>()
    do {
        for _ in 0..<pairs {
            if pos >= n { return "truncated" }
            if !isAtomTag(body[pos]) { return "bad_tag" }
            let end = try w.skip(pos, 1)
            let key = String(decoding: body[(pos + atomHeader(body[pos]))..<end], as: UTF8.self)
            pos = try w.skip(end, 1)
            if onceKeys.contains(key) {
                if seen.contains(key) { return "duplicate_field" }
                seen.insert(key)
            }
        }
    } catch let refused as WalkRefused {
        return refused.why
    } catch {
        return "\(error)"
    }
    return pos == n ? "" : "trailing_bytes"
}

/// The value of the top-level key `key` of a body that passed the walk, as its own ETF bytes (no version byte); empty
/// when the body has no such key (bees_trust_frame@span: the first pair with that key).
package func span(_ body: Bytes, _ key: String) -> Bytes {
    guard body.count >= 6 else { return [] }
    let w = Walk(s: body, dmax: Int.max, atoms: [], checkAtoms: false)
    let want = Bytes(key.utf8)
    var pos = 6
    for _ in 0..<w.u32(2) {
        guard pos < body.count, isAtomTag(body[pos]) else { return [] }
        let hdr = atomHeader(body[pos])
        guard pos + hdr <= body.count else { return [] }
        let end = pos + hdr + (hdr == 2 ? Int(body[pos + 1]) : w.u16(pos + 1))
        guard end <= body.count, let next = try? w.skip(end, 1) else { return [] }
        if Bytes(body[(pos + hdr)..<end]) == want { return Bytes(body[end..<next]) }
        pos = next
    }
    return []
}

/// The atom of a body's `t`, for a body that passed structureReason; nil when it has no `t` or its `t` is no atom
/// (the Silica node's kind() answers 0 for both).
private func tAtom(_ body: Bytes) -> String? {
    let t = span(body, "t")
    guard let first = t.first, isAtomTag(first) else { return nil }
    return String(decoding: t[atomHeader(first)...], as: UTF8.self)
}

/// The literal ceiling of the nesting of a call, cast or result frame (TRUST's term_depth_max ceiling; ruling NQ-28),
/// bees_tempus_frame@depth_max.
package let depthCeiling = 128
private func rpc(_ k: String?) -> Bool { k == "call" || k == "cast" || k == "result" }
/// The kind `t` names, after a walk passed: nil when it is no kind (kind_of answers 0).
private func tKind(_ body: Bytes) -> String? {
    guard let k = tAtom(body), requestKinds.contains(k) else { return nil }
    return k
}

/// The kind of a body under the nesting limit `depth` for TRUST's frames (call, cast, result) and the literal 6 for
/// every other frame, or nil with the reason: bees_tempus_frame@kind_at and why_refused_at, exactly. The walk runs
/// before `t` is known, so it walks with 6; a call, cast or result that passed is walked again with a limit below 6;
/// a frame refused as too deep is walked again with the limit (at most the ceiling 128) when it is above 6, and taken
/// only when that walk passes and its `t` is call, cast or result. The reason is the walk's word, or "unknown kind"
/// for a body that passes it.
package func kindAt(_ body: Bytes, depth: Int, atoms: Set<Bytes> = knownAtomBytes) -> (kind: String?, why: String) {
    let first = structureReason(body, depth: 6, atoms: atoms)
    if first.isEmpty {
        let k = tKind(body)
        guard let k else { return (nil, "unknown kind") }
        if rpc(k) && depth < 6 {
            let again = structureReason(body, depth: depth, atoms: atoms)
            if !again.isEmpty { return (nil, again) }
        }
        return (k, "")
    }
    guard first == "too_deep" && depth > 6 else { return (nil, first) }
    let deep = structureReason(body, depth: min(depth, depthCeiling), atoms: atoms)
    guard deep.isEmpty else { return (nil, deep) }
    let k = tKind(body)
    return rpc(k) ? (k, "") : (nil, "too_deep")
}

/// The kind of a body (the atom of its `t`), or nil with the reason when its structure is refused or its `t` is no
/// kind: bees_tempus_frame@kind and why_refused, the connection actor's reading of every frame, which takes TRUST's
/// frames up to the ceiling (a node then walks a call or cast with its own term_depth_max: kindAt). Every frame is
/// walked first, whatever its kind: a call or a cast whose args hold tuples or floats is a call or a cast, which the
/// node then judges as a request; a tempus/1 frame that passes the walk is then read by its kind's decoder
/// (readFrame), which reads tempus/1's subset only and says what it refuses.
package func bodyKind(_ body: Bytes, atoms: Set<Bytes> = knownAtomBytes) -> (kind: String?, why: String) {
    kindAt(body, depth: depthCeiling, atoms: atoms)
}

// ---------------------------------------------------------------- TRUST's request check (bees_trust_frame@parse_req)
/// A call or cast frame as TRUST reads it: `what` is "" when it is a request, else TRUST's words for what is wrong.
package struct RequestCheck: Equatable, Sendable {
    package var what: String
    package var isCall = false
    package var reqId: Bytes = []
    package var m = "", f = ""
    package var a = 0
    /// The args value's own ETF bytes (no version byte).
    package var args: Bytes = []
    package var mfa: String { "\(m):\(f)/\(a)" }
}

/// One value of a frame, decoded by itself (the language's decode of one span: bees_trust_frame's dec_atom, dec_int,
/// dec_str); nil when the span is empty or does not decode.
private func one(_ sp: Bytes) -> Term? {
    sp.isEmpty ? nil : try? etfDecode([131] + sp, profile: .trust)
}

/// bees_trust_frame@parse_req: the walk with `depth`, then in this order `t` (call or cast) and `ver` (1), `req_id`
/// (a binary of 1 to 16 bytes), `m` and `f` (atoms), `a` (0 to 255), `args` (a list of `a` elements), `opts` (a map
/// when present), each with TRUST's words.
package func parseRequest(_ body: Bytes, depth: Int, atoms: Set<Bytes> = knownAtomBytes) -> RequestCheck {
    let walk = structureReason(body, depth: depth, atoms: atoms)
    if !walk.isEmpty { return RequestCheck(what: walk) }
    let t = one(span(body, "t"))?.atomName
    guard t == "call" || t == "cast", one(span(body, "ver"))?.intValue == 1 else {
        return RequestCheck(what: "t is not call or cast, or ver is not 1")
    }
    guard let rid = one(span(body, "req_id"))?.bytes, rid.count >= 1, rid.count <= 16 else {
        return RequestCheck(what: "req_id missing or not 1 to 16 bytes")
    }
    guard let m = one(span(body, "m"))?.atomName, let f = one(span(body, "f"))?.atomName else {
        return RequestCheck(what: "m or f is not an atom")
    }
    let a = one(span(body, "a"))?.intValue ?? -1
    guard a >= 0, a <= 255 else { return RequestCheck(what: "a is not an arity") }
    let args = span(body, "args")
    guard listLength(args) == Int(a) else { return RequestCheck(what: "args is not a list of a elements") }
    let opts = span(body, "opts")
    guard opts.isEmpty || opts[0] == 116 else { return RequestCheck(what: "opts is not a map") }
    return RequestCheck(what: "", isCall: t == "call", reqId: rid, m: m, f: f, a: Int(a), args: args)
}

/// The element count of a list span (nil, a list, or a string ext); -1 when it is no list (bees_trust_frame@list_len).
private func listLength(_ sp: Bytes) -> Int {
    guard let tag = sp.first else { return -1 }
    switch tag {
    case 106: return 0
    case 108 where sp.count >= 5: return Int(sp[1]) << 24 | Int(sp[2]) << 16 | Int(sp[3]) << 8 | Int(sp[4])
    case 107 where sp.count >= 3: return Int(sp[1]) << 8 | Int(sp[2])
    default: return -1
    }
}

// ---------------------------------------------------------------- the forbidden guard (src/trust/bees_trust_guard.silica)
private let bannedModules: Set<String> = [
    "unicode", "erl_parse", "erl_scan", "erl_eval", "epp", "compile", "code", "rpc", "erpc", "trpc", "erl_ddll", "os",
    "file", "filelib", "filename", "disk_log",
    "dets", "mnesia", "gen_tcp", "gen_udp", "ssl", "inet", "inet_tcp", "inet_udp", "ssh", "inets", "httpd", "httpc",
    "socket", "http_uri", "init", "persistent_term",
    "global", "net_adm", "net_kernel", "pg", "sys", "dbg", "logger", "gen_server", "gen_statem", "gen_fsm", "gen_event",
    "supervisor", "supervisor_bridge", "application", "ets", "prim_file",
    "prim_inet", "erl_prim_loader", "zip", "erl_tar", "zlib", "re", "io", "io_lib", "timer",
]
private let bannedErlang: Set<String> = [
    "list_to_atom", "list_to_existing_atom", "binary_to_atom", "binary_to_existing_atom", "binary_to_term", "load_nif",
    "open_port", "port_command", "ports", "port_info", "port_control", "halt", "system_flag", "garbage_collect", "apply",
    "spawn",
    "spawn_link", "spawn_monitor", "spawn_opt", "send", "exit", "trace", "trace_pattern", "system_monitor",
    "system_profile", "loaded", "preloaded", "process_flag", "group_leader", "process_info", "processes", "register",
    "unregister", "registered", "whereis", "set_cookie", "system_info", "statistics", "send_after", "start_timer",
    "cancel_timer",
]

/// The forbidden guard, applied to every call and cast a node serves before its spec: SEMP's default deny map and
/// BEES's own namespaces (the trust_, semp_, tempus_, bees_ and trpc prefixes), whatever the arity.
package func forbidden(_ m: String, _ f: String) -> Bool {
    m.hasPrefix("trust_") || m.hasPrefix("semp_") || m.hasPrefix("tempus_") || m.hasPrefix("bees_") || m.hasPrefix("trpc")
        || bannedModules.contains(m) || (m == "erlang" && bannedErlang.contains(f))
}

/// A typed frame, or the node's word for what is wrong with it.
func readFrame(_ body: Bytes, count: Int) -> (frame: Frame?, why: String) {
    do {
        return (try readBody(body, shuffleLength: count), "")
    } catch {
        return (nil, "\(error)")
    }
}
