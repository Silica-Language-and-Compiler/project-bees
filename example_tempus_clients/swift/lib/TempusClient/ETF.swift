// The Erlang external term format, in three profiles.
//
//   .tempus  the subset tempus/2 uses: maps with atom keys, atoms, binaries, integers that fit 64 signed bits, lists.
//            Every tempus/2 frame and the token are read and written in this profile. Its bytes and its refusals are
//            those of the other example clients (the Python example is the reference on the wire).
//   .term    every term BEES's Silica codec carries (src/inter_nodal/bees_term_wire.silica, the dynamic term codec,
//            and the typed codec of tools/bees_wire_gen.py, which writes a subset of the same forms): integers of any
//            size, floats, atoms, binaries, bit strings, tuples, proper and improper lists, byte lists, maps with keys
//            of any type, and pids, references, ports and funs carried as their own bytes, never interpreted. It is
//            the codec for BEAM-mode-style terms.
//   .trust   TRUST's subset (src/trust/bees_trust_frame.silica, check and skip_tag): the .term profile without what a
//            Silica bridge refuses. TRUST's call, cast and result frames are read and written in this profile.
//
// The .term profile reads what bees_term_wire reads and writes what it writes, byte for byte as term_to_binary/1 of
// OTP 26+ writes it:
//
//   integer   97, 98, 110 (and 111 beyond 255 bytes); read: 97, 98, 110, 111     float  70 (NEW_FLOAT_EXT); 99 refused
//   atom      119, or 118 above 255 bytes; read: 119, 118, 115, 100             binary 109
//   bit str   77; 8 bits used in the last byte is a binary, unused bits cleared  tuple  104, or 105 above 255 elements
//   list      108 ... tail; 107 when every element is an integer 0..255, the tail is nil and there are at most 65535
//             elements; 106 for nil; read: 107 of length 0 is nil
//   map       116, atom-keyed maps in name order, other maps in the order given
//   pid 88 103, reference 90 114 101, port 120 89 102, fun 112 113: carried; only the extent is checked
//   compressed (80), the old float (99), the distribution header (68) and the other tags are refused: unsupported
//
// The .trust profile reads tags 97, 98, 110 (up to 255 bytes of magnitude), 70, 119, 115, 118, 100, 109, 107, 106,
// 108 (a proper list only: a tail that is not 106 is bad_tag), 104, 105 and 116; every other tag is unsupported: 111
// (LARGE_BIG), 77 (bit string), the pids, references, ports and funs, 99, 80, and any tag it does not know.
// Otherwise it reads and writes as the .term profile, with its limits and reasons but nesting to a frame nested 128
// deep (a call, cast or result frame's ceiling, ruling NQ-28; trustNestingMax; the .term profile keeps 64); its writer refuses an integer of
// more than 255 bytes of magnitude, a bit string whose last byte is not whole, an improper list and a pid, reference,
// port or fun (development-plan/inter-nodal-modes.md: "TRUST accepts no pids, references, ports or funs"). Map keys
// may be of any type; that the top-level map of a frame has atom keys is the frame reader's check.
//
// Written from development-plan/tempus-design.md section 5, example_tempus_clients/writing-a-tempus-client.md and the
// header of bees_term_wire.silica. A usable example, to be used with care (README.md says what care means).

/// A body or a token this client does not accept. `reason` says why.
public struct Refused: Error, Equatable, CustomStringConvertible {
    public let reason: String
    public init(_ reason: String) { self.reason = reason }
    public var description: String { reason }
}

/// A fault of the caller: a value that has no form in the profile asked for.
public struct Unencodable: Error, CustomStringConvertible {
    public let description: String
    public init(_ text: String) { description = text }
}

public typealias Bytes = [UInt8]

/// Which part of the term format a reader accepts and a writer may write.
public enum ETFProfile: Equatable, Sendable {
    /// tempus/2's subset.
    case tempus
    /// Every term the Silica codec carries.
    case term
    /// TRUST's subset: what a Silica bridge accepts in a TRUST frame.
    case trust
}

/// The tags the .trust profile reads (bees_trust_frame's skip_tag); every other tag is unsupported.
private let trustTags: Set<UInt8> = [0x61, 0x62, 0x6e, 0x46, 0x77, 0x73, 0x76, 0x64, 0x6d, 0x6b, 0x6a, 0x6c, 0x68, 0x69,
                                     0x74]

/// One key and its value in a map whose keys are not all atoms.
public struct Pair: Equatable, Sendable {
    public var key: Term
    public var value: Term
    public init(_ key: Term, _ value: Term) {
        self.key = key
        self.value = value
    }
}

/// One term. A term has one form, so two equal values are equal Terms:
/// - an integer that fits 64 signed bits is `.int`; only one beyond them is `.bigInt` (make one with `Term.integer`);
/// - a list of integers 0..255 is a `.list` of `.int`s, however it came on the wire;
/// - a map whose keys are all atoms is `.map`; any other map is `.pairs`;
/// - a bit string with all 8 bits of its last byte used is a `.binary`.
public indirect enum Term: Equatable, Sendable {
    case atom(String)
    case int(Int64)
    /// An integer beyond 64 signed bits: its magnitude in bytes, least significant first, no zero byte at the top.
    case bigInt(negative: Bool, magnitude: Bytes)
    /// A finite float (Erlang has no NaN and no infinity).
    case float(Double)
    case binary(Bytes)
    /// A bit string: `bits` (1..7) of the last byte are used; its unused low bits are zero.
    case bitString(Bytes, bits: Int)
    case tuple([Term])
    /// A proper list.
    case list([Term])
    /// A list with one or more elements whose tail is not a list.
    case improperList([Term], tail: Term)
    /// A map whose keys are all atoms, held by name.
    case map([String: Term])
    /// A map with a key that is not an atom, in the order given (the wire order, when read).
    case pairs([Pair])
    /// A pid, a reference, a port or a fun: the term's own bytes, its tag included, not interpreted.
    case opaque(Bytes)

    public var atomName: String? { if case .atom(let s) = self { return s }; return nil }
    public var intValue: Int64? { if case .int(let n) = self { return n }; return nil }
    public var floatValue: Double? { if case .float(let f) = self { return f }; return nil }
    public var bytes: Bytes? { if case .binary(let b) = self { return b }; return nil }
    public var items: [Term]? { if case .list(let l) = self { return l }; return nil }
    public var elements: [Term]? { if case .tuple(let e) = self { return e }; return nil }
    public var fields: [String: Term]? { if case .map(let m) = self { return m }; return nil }

    /// The integer of this sign and magnitude (least significant byte first), in its one form: `.int` when it fits
    /// 64 signed bits, `.bigInt` otherwise.
    public static func integer(negative: Bool, magnitude: Bytes) -> Term {
        var mag = magnitude
        while let top = mag.last, top == 0 { mag.removeLast() }
        if mag.count <= 8 {
            var m: UInt64 = 0
            for (i, b) in mag.enumerated() { m |= UInt64(b) << UInt64(8 * i) }
            if !negative && m <= UInt64(Int64.max) { return .int(Int64(m)) }
            if negative && m <= UInt64(Int64.max) + 1 { return .int(m == UInt64(Int64.max) + 1 ? Int64.min : -Int64(m)) }
        }
        return .bigInt(negative: negative, magnitude: mag)
    }
}

/// The ceiling of a frame's body (tempus/2: an entry carries an ML-KEM-1024 key and an ML-DSA-87 signature).
public let frameMax = 1048576
/// The .term (and .trust) profile's limits, those of bees_term_wire: nesting, elements of one term, pairs of one map,
/// atom length. The .trust profile's nesting is its own, `trustNestingMax`.
public let termNestingMax = 64
/// The .trust profile's nesting limit, for reading and for writing: 128, the ceiling of a call, cast or result frame
/// (term_depth_max's ceiling, ruling NQ-28), counted as term_depth_max counts it: the frame's map at level 0, its
/// values at level 1. This codec counts the outermost term as level 1, so the .trust profile goes to level
/// `trustNestingMax + 1`: every frame a node with term_depth_max 128 accepts. The .term profile keeps
/// bees_term_wire's 64.
public let trustNestingMax = 128
public let termTokensMax = 65536
public let termPairsMax = 1024
public let atomCharsMax = 255

func be16(_ n: Int) -> Bytes { [UInt8((n >> 8) & 0xFF), UInt8(n & 0xFF)] }

package func be32(_ n: Int) -> Bytes {
    [UInt8((n >> 24) & 0xFF), UInt8((n >> 16) & 0xFF), UInt8((n >> 8) & 0xFF), UInt8(n & 0xFF)]
}

/// The order of map keys: the byte order of their names. It gives every frame exactly one byte form.
func keyOrder(_ a: String, _ b: String) -> Bool {
    Array(a.utf8).lexicographicallyPrecedes(Array(b.utf8))
}

private func isByte(_ t: Term) -> Bool {
    if case .int(let n) = t { return n >= 0 && n <= 255 }
    return false
}

/// The bytes with the unused low bits of the last byte cleared (`bits` of it are used, 1..7).
private func masked(_ b: Bytes, _ bits: Int) -> Bytes {
    var out = b
    out[out.count - 1] &= UInt8(truncatingIfNeeded: 0xFF << (8 - bits))
    return out
}

// ---------------------------------------------------------------- writing
private struct Writer {
    let profile: ETFProfile
    var out: Bytes = []

    func needTerm(_ what: String) throws {
        guard profile != .tempus else { throw Unencodable("\(what) has no tempus/2 form") }
    }

    mutating func atom(_ name: String) throws {
        let raw = Array(name.utf8)
        switch profile {
        case .tempus:
            guard raw.count <= 255 else { throw Unencodable("atom too long for tempus/2") }
        case .term, .trust:
            guard name.unicodeScalars.count <= atomCharsMax else { throw Unencodable("an atom of more than 255 characters") }
        }
        if raw.count <= 255 {
            out += [0x77, UInt8(raw.count)]
        } else {
            out.append(0x76)
            out += be16(raw.count)
        }
        out += raw
    }

    mutating func int(_ n: Int64) {
        if n >= 0 && n <= 255 {
            out += [0x61, UInt8(n)]
        } else if n >= -2147483648 && n <= 2147483647 {
            out.append(0x62)
            out += be32(Int(UInt32(bitPattern: Int32(n))))
        } else {
            var mag = n.magnitude
            var digits = Bytes()
            while mag > 0 {
                digits.append(UInt8(mag & 0xFF))
                mag >>= 8
            }
            out += [0x6e, UInt8(digits.count), n < 0 ? 1 : 0]
            out += digits
        }
    }

    mutating func term(_ t: Term, _ depth: Int) throws {
        switch profile {
        case .tempus: break
        case .term: guard depth <= termNestingMax else { throw Unencodable("nested deeper than 64") }
        case .trust: guard depth <= trustNestingMax + 1 else { throw Unencodable("nested deeper than a frame's 128") }
        }
        switch t {
        case .atom(let name):
            try atom(name)
        case .int(let n):
            int(n)
        case .bigInt(let negative, let magnitude):
            try needTerm("an integer beyond 64 bits")
            guard let top = magnitude.last, top != 0 else { throw Unencodable("a big integer with a zero top byte") }
            if case .int(let n) = Term.integer(negative: negative, magnitude: magnitude) {
                int(n)
            } else if magnitude.count <= 255 {
                out += [0x6e, UInt8(magnitude.count), negative ? 1 : 0]
                out += magnitude
            } else {
                guard profile != .trust else { throw Unencodable("an integer of more than 255 bytes has no TRUST form") }
                out.append(0x6f)
                out += be32(magnitude.count)
                out.append(negative ? 1 : 0)
                out += magnitude
            }
        case .float(let f):
            try needTerm("a float")
            guard f.isFinite else { throw Unencodable("a float that is not finite") }
            out.append(0x46)
            let bits = f.bitPattern
            for i in stride(from: 56, through: 0, by: -8) { out.append(UInt8((bits >> UInt64(i)) & 0xFF)) }
        case .binary(let b):
            out.append(0x6d)
            out += be32(b.count)
            out += b
        case .bitString(let b, let bits):
            try needTerm("a bit string")
            guard !b.isEmpty, bits >= 1, bits <= 8 else { throw Unencodable("a bit string uses 1 to 8 bits of 1 or more bytes") }
            if bits == 8 {
                out.append(0x6d)
                out += be32(b.count)
                out += b
            } else {
                guard profile != .trust else { throw Unencodable("a bit string has no TRUST form") }
                out.append(0x4d)
                out += be32(b.count)
                out.append(UInt8(bits))
                out += masked(b, bits)
            }
        case .tuple(let items):
            try needTerm("a tuple")
            if items.count <= 255 {
                out += [0x68, UInt8(items.count)]
            } else {
                out.append(0x69)
                out += be32(items.count)
            }
            for x in items { try term(x, depth + 1) }
        case .list(let items):
            if items.isEmpty {
                out.append(0x6a)
            } else if profile != .tempus && items.count <= 65535 && items.allSatisfy(isByte) {
                out.append(0x6b)
                out += be16(items.count)
                for x in items { if case .int(let n) = x { out.append(UInt8(n)) } }
            } else {
                out.append(0x6c)
                out += be32(items.count)
                for x in items { try term(x, depth + 1) }
                out.append(0x6a)
            }
        case .improperList(let items, let tail):
            try needTerm("an improper list")
            guard profile != .trust else { throw Unencodable("an improper list has no TRUST form") }
            guard !items.isEmpty else { throw Unencodable("an improper list has one or more elements") }
            switch tail {
            case .list, .improperList: throw Unencodable("the tail of an improper list is a list: write the one list")
            default: break
            }
            out.append(0x6c)
            out += be32(items.count)
            for x in items { try term(x, depth + 1) }
            try term(tail, depth + 1)
        case .map(let m):
            guard profile == .tempus || m.count <= termPairsMax else { throw Unencodable("a map of more than 1024 pairs") }
            out.append(0x74)
            out += be32(m.count)
            for key in m.keys.sorted(by: keyOrder) {
                try atom(key)
                try term(m[key]!, depth + 1)
            }
        case .pairs(let ps):
            try needTerm("a map with a key that is not an atom")
            guard ps.count <= termPairsMax else { throw Unencodable("a map of more than 1024 pairs") }
            var seen = Set<Bytes>()
            for p in ps {
                guard seen.insert(try canonical(p.key)).inserted else { throw Unencodable("a map with a key twice") }
            }
            out.append(0x74)
            out += be32(ps.count)
            for p in ps {
                try term(p.key, depth + 1)
                try term(p.value, depth + 1)
            }
        case .opaque(let b):
            try needTerm("a pid, reference, port or fun")
            guard profile != .trust else { throw Unencodable("a pid, reference, port or fun has no TRUST form") }
            // the bytes must be exactly one carried term
            var r = Reader(data: b, pos: 0, depthMax: termNestingMax, profile: .term)
            guard (try? r.term(1)) == .opaque(b), r.pos == b.count else {
                throw Unencodable("the bytes are not one pid, reference, port or fun")
            }
            out += b
        }
    }
}

/// The bytes a map key is compared by: what the .term writer writes for it, with the pairs of every map inside it in
/// the order of their own canonical bytes (so two keys that are maps with the same pairs in another order are equal).
func canonical(_ t: Term) throws -> Bytes {
    switch t {
    case .pairs(let ps):
        var parts: [Bytes] = []
        for p in ps { parts.append(try canonical(p.key) + canonical(p.value)) }
        parts.sort { $0.lexicographicallyPrecedes($1) }
        return [0x74] + be32(ps.count) + parts.flatMap { $0 }
    case .map(let m):
        var w = Writer(profile: .term)
        w.out = [0x74] + be32(m.count)
        for key in m.keys.sorted(by: keyOrder) {
            try w.atom(key)
            w.out += try canonical(m[key]!)
        }
        return w.out
    case .tuple(let items):
        let head: Bytes = items.count <= 255 ? [0x68, UInt8(items.count)] : [0x69] + be32(items.count)
        return head + (try items.flatMap { try canonical($0) })
    case .list(let items) where !(items.isEmpty || (items.count <= 65535 && items.allSatisfy(isByte))):
        return [0x6c] + be32(items.count) + (try items.flatMap { try canonical($0) }) + [0x6a]
    case .improperList(let items, let tail):
        return [0x6c] + be32(items.count) + (try items.flatMap { try canonical($0) }) + (try canonical(tail))
    default:
        var w = Writer(profile: .term)
        try w.term(t, 1)
        return w.out
    }
}

/// The bytes of a term, beginning with the version byte 131. `.tempus` (the default) writes tempus/2's subset and
/// refuses anything else; `.term` writes every term the Silica codec carries; `.trust` writes TRUST's subset and refuses
/// the rest.
public func etfEncode(_ term: Term, profile: ETFProfile = .tempus) throws -> Bytes {
    var w = Writer(profile: profile)
    w.out = [0x83]
    try w.term(term, 1)
    return w.out
}

// ---------------------------------------------------------------- reading
private struct Reader {
    let data: Bytes
    var pos: Int
    let depthMax: Int
    let profile: ETFProfile
    /// Elements read so far (the .term and .trust profiles' bound on one term).
    var tokens = 0

    mutating func take(_ n: Int) throws -> ArraySlice<UInt8> {
        guard n >= 0, pos + n <= data.count else { throw Refused("truncated") }
        defer { pos += n }
        return data[pos..<(pos + n)]
    }

    mutating func byte() throws -> UInt8 { try take(1).first! }

    mutating func u16() throws -> Int {
        try take(2).reduce(0) { ($0 << 8) | Int($1) }
    }

    mutating func u32() throws -> Int {
        try take(4).reduce(0) { ($0 << 8) | Int($1) }
    }

    /// A count of things each at least `each` bytes long, checked against the bytes that remain.
    mutating func count(_ n: Int, each: Int = 1) throws -> Int {
        guard n <= (data.count - pos) / each else { throw Refused("truncated") }
        if profile != .tempus {
            tokens += n
            guard tokens <= termTokensMax else { throw Refused("too_long") }
        }
        return n
    }

    /// An atom's name: UTF-8 (118, 119), or Latin-1 (100, 115, .term and .trust only).
    mutating func atom(_ n: Int, latin1: Bool = false) throws -> Term {
        let raw = Array(try take(n))
        let name: String
        if latin1 {
            name = String(String.UnicodeScalarView(raw.map { Unicode.Scalar($0) }))
        } else {
            guard let s = String(validating: raw, as: UTF8.self) else {
                throw Refused(profile == .tempus ? "bad_atom" : "bad_utf8")
            }
            name = s
        }
        guard profile == .tempus || name.unicodeScalars.count <= atomCharsMax else { throw Refused("too_long") }
        return .atom(name)
    }

    /// An atom in any of its four forms, as the node of a pid, a reference or a port, or a fun's module and function.
    mutating func anyAtom() throws {
        switch try byte() {
        case 0x77: _ = try atom(Int(try byte()))
        case 0x76: _ = try atom(try u16())
        case 0x73: _ = try atom(Int(try byte()), latin1: true)
        case 0x64: _ = try atom(try u16(), latin1: true)
        default: throw Refused("bad_tag")
        }
    }

    /// In the .tempus profile, the reason a tag outside it is refused with (that of the other example clients).
    func outside(_ tag: UInt8) -> Refused {
        Refused([0x68, 0x69, 0x6b, 0x46].contains(tag) ? "bad_tag" : "unsupported")
    }

    mutating func term(_ depth: Int) throws -> Term {
        guard depth <= depthMax else { throw Refused("too_deep") }
        let start = pos
        let tag = try byte()
        guard profile != .trust || trustTags.contains(tag) else { throw Refused("unsupported") }
        switch tag {
        case 0x77:
            return try atom(Int(try byte()))
        case 0x76:
            return try atom(try u16())
        case 0x73, 0x64:
            guard profile != .tempus else { throw outside(tag) }
            let n = try tag == 0x73 ? Int(byte()) : u16()
            return try atom(n, latin1: true)
        case 0x61:
            return .int(Int64(try byte()))
        case 0x62:
            return .int(Int64(Int32(bitPattern: UInt32(try u32()))))
        case 0x6e, 0x6f:
            guard profile != .tempus || tag == 0x6e else { throw outside(tag) }
            let n = try tag == 0x6e ? Int(byte()) : u32()
            let sign = try byte()
            // tempus/2 keeps integers in 64 signed bits; every number of it is far inside them
            guard profile != .tempus || n <= 8 else { throw Refused("unsupported") }
            let mag = Array(try take(n))
            switch profile {
            case .tempus:
                guard case .int(let v) = Term.integer(negative: sign != 0, magnitude: mag) else { throw Refused("unsupported") }
                return .int(v)
            case .term, .trust:
                guard sign <= 1 else { throw Refused("bad_tag") }
                return Term.integer(negative: sign == 1, magnitude: mag)
            }
        case 0x46:
            guard profile != .tempus else { throw outside(tag) }
            let bits = try take(8).reduce(UInt64(0)) { ($0 << 8) | UInt64($1) }
            let f = Double(bitPattern: bits)
            guard f.isFinite else { throw Refused("bad_tag") }
            return .float(f)
        case 0x6d:
            return .binary(Bytes(try take(try u32())))
        case 0x4d:
            guard profile != .tempus else { throw outside(tag) }
            let n = try u32()
            let bits = Int(try byte())
            let b = Bytes(try take(n))
            guard bits >= 1, bits <= 8, n >= 1 else { throw Refused("out_of_range") }
            return bits == 8 ? .binary(b) : .bitString(masked(b, bits), bits: bits)
        case 0x68, 0x69:
            guard profile != .tempus else { throw outside(tag) }
            let n = try count(tag == 0x68 ? Int(byte()) : u32())
            var items: [Term] = []
            items.reserveCapacity(n)
            for _ in 0..<n { items.append(try term(depth + 1)) }
            return .tuple(items)
        case 0x6a:
            return .list([])
        case 0x6b:
            guard profile != .tempus else { throw outside(tag) }
            let n = try u16()
            _ = try count(n)
            return .list(try take(n).map { .int(Int64($0)) })
        case 0x6c:
            let n = try count(try u32())
            var items: [Term] = []
            items.reserveCapacity(n)
            for _ in 0..<n { items.append(try term(depth + 1)) }
            if profile != .term {               // .tempus and .trust: a proper list only
                guard try byte() == 0x6a else { throw Refused("bad_tag") }
                return .list(items)
            }
            // a tail that is a list makes one list: what is written after the elements is its own term
            switch try term(depth + 1) {
            case .list(let rest): return .list(items + rest)
            case .improperList(let rest, let tail): return .improperList(items + rest, tail: tail)
            case let tail: return items.isEmpty ? tail : .improperList(items, tail: tail)
            }
        case 0x74:
            let n = try count(try u32(), each: 2)
            guard profile == .tempus || n <= termPairsMax else { throw Refused("too_long") }
            var ps: [Pair] = []
            ps.reserveCapacity(n)
            for _ in 0..<n {
                let key = try term(depth + 1)
                if profile == .tempus { guard case .atom = key else { throw Refused("bad_tag") } }
                ps.append(Pair(key, try term(depth + 1)))
            }
            if ps.allSatisfy({ $0.key.atomName != nil }) {
                var m: [String: Term] = [:]
                for p in ps {
                    let key = p.key.atomName!
                    guard m[key] == nil else { throw Refused("duplicate_field") }
                    m[key] = p.value
                }
                return .map(m)
            }
            var seen = Set<Bytes>()
            for p in ps {
                guard seen.insert(try canonical(p.key)).inserted else { throw Refused("duplicate_field") }
            }
            return .pairs(ps)
        case 0x58, 0x67, 0x5a, 0x72, 0x65, 0x78, 0x59, 0x66, 0x70, 0x71:
            guard profile != .tempus else { throw outside(tag) }
            try carried(tag)
            return .opaque(Bytes(data[start..<pos]))
        default:
            throw profile == .tempus ? outside(tag) : Refused(tag == 0x50 || tag == 0x63 || tag == 0x44
                || tag == 0x45 || tag == 0x52 || tag == 0x75 || tag == 0x79 ? "unsupported" : "bad_tag")
        }
    }

    /// The extent of a pid, a reference, a port or a fun after its tag (bees_etf_scan's spans).
    mutating func carried(_ tag: UInt8) throws {
        switch tag {
        case 0x58: try anyAtom(); _ = try take(12)                     // NEW_PID_EXT
        case 0x67: try anyAtom(); _ = try take(9)                      // PID_EXT
        case 0x5a, 0x72:                                                // NEWER_REFERENCE_EXT, NEW_REFERENCE_EXT
            let n = try u16()
            try anyAtom()
            _ = try take((tag == 0x5a ? 4 : 1) + 4 * n)
        case 0x65: try anyAtom(); _ = try take(5)                      // REFERENCE_EXT
        case 0x78: try anyAtom(); _ = try take(12)                     // V4_PORT_EXT
        case 0x59: try anyAtom(); _ = try take(8)                      // NEW_PORT_EXT
        case 0x66: try anyAtom(); _ = try take(5)                      // PORT_EXT
        case 0x70:                                                      // NEW_FUN_EXT: the size counts itself
            let size = try u32()
            guard size >= 4 else { throw Refused("truncated") }
            _ = try take(size - 4)
        case 0x71:                                                      // EXPORT_EXT: module, function, arity
            try anyAtom()
            try anyAtom()
            guard try byte() == 0x61 else { throw Refused("bad_tag") }
            _ = try byte()
        default:
            throw Refused("bad_tag")
        }
    }
}

/// One term from bytes that begin with the version byte 131 and hold nothing after the term. `.tempus` (the default)
/// reads tempus/2's subset; `.term` reads every term the Silica codec carries; `.trust` reads TRUST's subset. `depthMax`
/// defaults to 6 for .tempus, 64 for .term and, for .trust, the level of a frame nested 128 deep (`trustNestingMax + 1`).
public func etfDecode(_ data: Bytes, depthMax: Int? = nil, sizeMax: Int = frameMax,
                      profile: ETFProfile = .tempus) throws -> Term {
    guard data.count <= sizeMax else { throw Refused("too_large") }
    guard data.count >= 1 else { throw Refused("truncated") }
    guard data[0] == 0x83 else { throw Refused("bad_version") }
    var r = Reader(data: data, pos: 1, depthMax: depthMax ?? (profile == .tempus ? 6 : profile == .trust ? trustNestingMax + 1 : termNestingMax), profile: profile)
    let term = try r.term(1)
    guard r.pos == data.count else { throw Refused("trailing_bytes") }
    return term
}

public func hex(_ b: Bytes) -> String {
    let digits = Array("0123456789abcdef")
    var s = ""
    s.reserveCapacity(b.count * 2)
    for x in b {
        s.append(digits[Int(x >> 4)])
        s.append(digits[Int(x & 15)])
    }
    return s
}

public func unhex(_ s: String) -> Bytes? {
    let u = Array(s.utf8)
    guard u.count % 2 == 0 else { return nil }
    func v(_ c: UInt8) -> UInt8? {
        switch c {
        case 48...57: return c - 48
        case 97...102: return c - 87
        case 65...70: return c - 55
        default: return nil
        }
    }
    var out = Bytes()
    out.reserveCapacity(u.count / 2)
    var i = 0
    while i < u.count {
        guard let a = v(u[i]), let b = v(u[i + 1]) else { return nil }
        out.append(a << 4 | b)
        i += 2
    }
    return out
}
