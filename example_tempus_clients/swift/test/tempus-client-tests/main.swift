// Unit tests of the Swift example TEMPUS client, as a plain program: Apple's Command Line Tools without Xcode have
// neither XCTest nor a Testing module that the package manager finds.
//
//     tempus-client-tests BEES_ROOT
//
// Part A, against the Silica frame unit: trials/t2_tempus_frames prints, for every frame and token it writes or
// mutates, a line `NAME hex HEX` and a line `NAME read: ...`. This program builds the same frames and tokens from the
// same inputs and requires the same bytes, and reads every HEX of every recorded golden and requires the library's
// verdict. The test-only tick and clock frames are no part of a client: this client builds none, and must refuse each
// as a frame of no kind, which is what the golden says the library does.
// Part B, on its own: round trips, key order, integers, TRUST's call, cast and result frames against bytes the Python
// example wrote; the cryptography (a key file written and read back, a real token of the TEST producer, the context
// string of its signature, SHA-512, HMAC and the cipher against values computed with Python's hashlib and hmac and
// the `cryptography` package); the verifier, check by check; the reply of a request.
// Part C, the active part: this client against itself over PQNoise sessions (tempus/2) on 127.0.0.1, ports the system
// assigns: admission both ways and every request kind, each refusal cause, key_rotated both ways, the channel binding,
// the whitelist rule, misbehaviour and the handshake's refusals (testing/TempusClientTesting/Hostile.swift).
// Keys and tokens are TEST ONLY, from fixed seeds. The clock is the number 1500, never the machine's.
import Foundation
import TempusClient
import TempusClientTesting

var passed = 0
var failed = 0

func check(_ what: String, _ ok: Bool, _ detail: @autoclosure () -> String = "") {
    if ok {
        passed += 1
    } else {
        failed += 1
        print("FAIL: \(what)" + (detail().isEmpty ? "" : ": " + detail()))
    }
}

func equal<T: Equatable>(_ what: String, _ got: T, _ want: T) {
    check(what, got == want, "got \(got), wanted \(want)")
}

func refusal(_ body: () throws -> Void) -> String? {
    do {
        try body()
        return nil
    } catch let why as Refused {
        return why.reason
    } catch {
        return "another error: \(error)"
    }
}

func bytes(_ s: String) -> Bytes { Array(s.utf8) }
func rep(_ ch: String, _ n: Int) -> Bytes { Bytes(repeating: bytes(ch)[0], count: n) }

guard CommandLine.arguments.count == 2 else {
    print("usage: tempus-client-tests BEES_ROOT")
    exit(2)
}
let root = CommandLine.arguments[1]

// ---------------------------------------------------------------- A: against the Silica frame unit
let shuffleLength = 3
let addr = "127.0.0.1:22801"          // a value in the frames only: nothing listens there
let sig = rep("S", 4627)
let pub = rep("p", 1568)
func tok(_ kid: String, _ sub: Bytes, _ typ: String, _ nbf: Int64, _ exp: Int64) -> Bytes {
    sig + (try! tokenPayload(kid: bytes(kid), sub: sub, typ: typ, nbf: nbf, exp: exp))
}
let token = tok("k1", pub, "tempus_edge", 1000, 2000)
func desc(_ id: Bytes, _ p: Bytes = pub, _ a: String = addr, _ t: Bytes = token) -> Descriptor {
    Descriptor(id: id, pub: p, addr: a, token: t)
}
func peer(_ ch: String, _ age: Int64) -> Entry { Entry(age: age, d: desc(rep(ch, 64))) }

func built() throws -> [String: Bytes] {
    let three = [peer("A", 0), peer("B", 7), peer("C", 65535)]
    let four = [peer("D", 1)] + three
    func one(_ d: Descriptor) throws -> Bytes { try shuffle(store: "tempus_edge", entries: [Entry(age: 0, d: d)]) }
    return [
        "advert": try advert(desc(rep("A", 64))),
        "key_rotated": try keyRotated(kid: bytes("k2")),
        "shuffle": try shuffle(store: "tempus_edge", entries: three),
        "shuffle_reply": try shuffleReply(store: "tempus_bridge", entries: []),
        "sample": try sample(store: "tempus_sentinel", n: 2),
        "sample_reply": try sampleReply(store: "tempus_sentinel", entries: [peer("B", 7)]),
        "done": try done(),
        "token": token,
        "token of a bridge": tok("producer-key-2026", rep("q", 1568), "tempus_bridge", 0, 1763424300),
        "token whose exp is not after nbf": tok("k1", pub, "tempus_edge", 2000, 2000),
        "token with a 1567-byte sub": tok("k1", rep("p", 1567), "tempus_edge", 1000, 2000),
        "token with an empty kid": tok("", pub, "tempus_edge", 1000, 2000),
        "token with a 65-byte kid": tok(String(repeating: "k", count: 65), pub, "tempus_edge", 1000, 2000),
        "shuffle of four entries, shuffle length three": try shuffle(store: "tempus_edge", entries: four),
        "entry of age 65536": try shuffle(store: "tempus_edge", entries: [peer("A", 65536)]),
        "entry with a 63-byte id": try one(desc(rep("A", 63))),
        "entry with a 1567-byte pub": try one(desc(rep("A", 64), rep("p", 1567))),
        "entry with a 2-byte addr": try one(desc(rep("A", 64), pub, "a:")),
        "entry with a 262-byte addr": try one(desc(rep("A", 64), pub, String(repeating: "a", count: 262))),
        "entry with a 4627-byte token": try one(desc(rep("A", 64), pub, addr, sig)),
        "advert with a 65-byte id": try advert(desc(rep("A", 65))),
        "sample of 0": try sample(store: "tempus_edge", n: 0),
        "sample of 4, shuffle length three": try sample(store: "tempus_edge", n: 4),
        "kid of no bytes": try keyRotated(kid: []),
    ]
}

/// The bytes of a golden's hex text: a run of 8 or more equal bytes is written [N*HH]
/// (trials/t2_tempus_frames/frames.silica).
func unhexRuns(_ text: String) -> Bytes {
    var out = Bytes()
    var rest = Substring(text)
    while !rest.isEmpty {
        if rest.hasPrefix("["), let close = rest.firstIndex(of: "]"), let star = rest[..<close].firstIndex(of: "*"),
           let n = Int(rest[rest.index(after: rest.startIndex)..<star]), let b = unhex(String(rest[rest.index(after: star)..<close])), b.count == 1 {
            out += Bytes(repeating: b[0], count: n)
            rest = rest[rest.index(after: close)...]
        } else {
            let end = rest.firstIndex(of: "[") ?? rest.endIndex
            out += unhex(String(rest[..<end])) ?? []
            rest = rest[end...]
        }
    }
    return out
}

/// name -> (the bytes, the Silica reader's text) from one output of the trial
func parse(_ path: String) -> [String: (Bytes, String)] {
    var hexes: [String: Bytes] = [:], reads: [String: String] = [:]
    let text = (try? String(contentsOfFile: path, encoding: .utf8)) ?? ""
    for line in text.split(separator: "\n").map(String.init) {
        if let r = line.range(of: " hex ") {
            hexes[String(line[..<r.lowerBound])] = unhexRuns(String(line[r.upperBound...]))
        } else if line.hasSuffix(" hex") {
            hexes[String(line.dropLast(4))] = []
        } else if let r = line.range(of: " read: ") {
            reads[String(line[..<r.lowerBound])] = String(line[r.upperBound...])
        }
    }
    var out: [String: (Bytes, String)] = [:]
    for (name, data) in hexes { out[name] = (data, reads[name] ?? "") }
    return out
}

let leaf = root + "/trials/t2_tempus_frames"
let goldens = ((try? FileManager.default.contentsOfDirectory(atPath: leaf)) ?? [])
    .filter { $0.hasPrefix("frames.") && $0.hasSuffix(".scout") }.sorted().map { leaf + "/" + $0 }
check("there is a golden of trials/t2_tempus_frames to compare with", !goldens.isEmpty)
let testOnly = "the library refuses it (unknown kind)"
var testOnlySeen = 0
for path in goldens {
    let seen = parse(path)
    let name = (path as NSString).lastPathComponent
    check("\(name): at least 42 frames and tokens", seen.count >= 42, "\(seen.count)")
    // the same bytes from the same inputs
    for (what, data) in try built() {
        guard let theirs = seen[what] else {
            check("\(name): a line for \(what)", false)
            continue
        }
        check("\(name): same bytes: \(what)", theirs.0 == data, "Silica \(theirs.0.count) bytes, Swift \(data.count) bytes")
    }
    // the same verdict on every frame
    for (what, (data, text)) in seen {
        let why = refusal {
            if what.hasPrefix("token") { _ = try readToken(data) } else { _ = try readBody(data, shuffleLength: shuffleLength) }
        }
        if text.hasPrefix(testOnly) {
            testOnlySeen += 1
            equal("\(name): the test-only frame `\(what)` is a frame of no kind", why, "unknown kind")
        } else {
            let silicaAccepts = !text.contains("refused")
            check("\(name): same verdict: \(what)", (why == nil) == silicaAccepts,
                  "Silica says \"\(text)\", Swift says \(why ?? "accepted")")
        }
    }
    // the same fields read
    if let f = try? readBody(seen["shuffle"]?.0 ?? [], shuffleLength: shuffleLength), case .shuffle(let store, let entries) = f {
        equal("\(name): the shuffle's store", store, "tempus_edge")
        equal("\(name): the shuffle's entries", entries.map { "\(String(decoding: $0.d.id.prefix(4), as: UTF8.self))/\($0.d.id.count):\($0.age)" }.joined(separator: " "),
              "AAAA/64:0 BBBB/64:7 CCCC/64:65535")
        check("\(name): Silica read the same entries", (seen["shuffle"]?.1 ?? "").contains("AAAA/64:0 BBBB/64:7 CCCC/64:65535"))
    } else {
        check("\(name): the shuffle is read", false)
    }
    if let t = try? readToken(seen["token"]?.0 ?? []) {
        check("\(name): the token's fields", t.fields == (try! readToken(token)).fields && t.fields.kid == bytes("k1")
              && t.fields.typ == "tempus_edge" && t.fields.nbf == 1000 && t.fields.exp == 2000 && t.payload.count == 1634 && t.sig.count == 4627)
        check("\(name): Silica read the same token", (seen["token"]?.1 ?? "").contains("kid k1 sub pppp/1568 typ 1 nbf 1000 exp 2000 payload of 1634 bytes"))
    } else {
        check("\(name): the token is read", false)
    }
    // the two frames tempus/1 had for a proof of possession are refused by both readers
    for old in ["a pop_challenge of tempus/1", "a pop_response of tempus/1"] {
        check("\(name): Silica refuses \(old)", (seen[old]?.1 ?? "").contains("refused"))
        equal("\(name): this reader refuses \(old)", refusal { _ = try readBody(seen[old]?.0 ?? [], shuffleLength: shuffleLength) }, "unknown kind")
    }
}
check("the goldens hold the test-only frames this client must refuse", goldens.isEmpty || testOnlySeen >= 6 * goldens.count, "\(testOnlySeen)")

// ---------------------------------------------------------------- B: on its own
for (what, data) in try built() where !what.hasPrefix("token") {
    equal("round trip: \(what)", try etfEncode(try etfDecode(data)), data)
}
do {
    let body = try sample(store: "tempus_edge", n: 1)
    func at(_ needle: Bytes) -> Int {
        (0...(body.count - needle.count)).first { Array(body[$0..<($0 + needle.count)]) == needle } ?? -1
    }
    let n = at([0x77, 1] + bytes("n")), s = at([0x77, 5] + bytes("store")), t = at([0x77, 1] + bytes("t"))
    check("keys are written in name order", n >= 0 && n < s && s < t, "\(n) \(s) \(t)")
    equal("the frame prefix", Array(try frame(try done()).prefix(4)), [0, 0, 0, 15])
    // integers, against bytes the Python example wrote
    for (n, want) in [(Int64(0), "836100"), (255, "8361ff"), (256, "836200000100"), (-1, "8362ffffffff"),
                      (2147483647, "83627fffffff"), (-2147483648, "836280000000"), (2147483648, "836e040000000080"),
                      (-2147483649, "836e040101000080"), (9007199254740992, "836e070000000000000020"),
                      (1763424000000, "836e060000d842949a01")] {
        equal("the integer \(n)", hex(try etfEncode(.int(n))), want)
        equal("the integer \(n) read back", try etfDecode(unhex(want)!), .int(n))
    }
    // TRUST's frames, against bytes the Python example wrote (call_frame("1", "bees_c3", "add", [2, 40]), a cast, a result)
    equal("a call", hex(try callFrame(reqId: bytes("1"), module: "bees_c3", function: "add", args: [2, 40])),
          "83740000000877016161027704617267736c00000002610261286a770166770361646477016d7707626565735f633377046f707473740000000077067265715f69646d0000000131770174770463616c6c77037665726101")
    equal("a cast", hex(try callFrame(kind: "cast", reqId: bytes("r9"), module: "m", function: "f", args: [])),
          "83740000000877016161007704617267736a77016677016677016d77016d77046f707473740000000077067265715f69646d00000002723977017477046361737477037665726101")
    let result = try readAny(unhex("83740000000477067265715f69646d00000001317701747706726573756c74770576616c7565612a77037665726101")!)
    equal("a result", result, .other(kind: "result", fields: ["req_id": .binary(bytes("1")), "value": .int(42), "ver": .int(1)]))
    equal("a result is no tempus/2 kind for the strict reader",
          refusal { _ = try readBody(unhex("83740000000477067265715f69646d00000001317701747706726573756c74770576616c7565612a77037665726101")!, shuffleLength: 3) }, "unknown kind")
    check("a request id above 16 bytes is not written", (try? callFrame(reqId: rep("r", 17), module: "m", function: "f", args: [])) == nil)
    // byte-string arguments (requirement 5.10): the bytes of call_frame("r2", demo, add, 2, [<<"hi">>, <<0,255>>]) as
    // trials/n3_trust_frames writes them with the Silica builder
    equal("a call with byte-string arguments", hex(try callFrame(reqId: bytes("r2"), module: "demo", function: "add",
                                                                 terms: [.binary(bytes("hi")), .binary([0, 255])])),
          "83740000000877016161027704617267736c000000026d0000000268696d0000000200ff6a770166770361646477016d770464656d6f77046f707473740000000077067265715f69646d000000027232770174770463616c6c77037665726101")
    // tuples (OI-19): a result whose value is {ok, 42} is read; a tempus/2 frame still refuses a tuple
    let tupled = unhex("83740000000477067265715f69646d00000001317701747706726573756c74770576616c7565680277026f6b612a77037665726101")!
    equal("a result carrying a tuple", try readAny(tupled),
          .other(kind: "result", fields: ["req_id": .binary(bytes("1")), "value": .tuple([.atom("ok"), .int(42)]), "ver": .int(1)]))
    equal("the strict reader still refuses a tuple", refusal { _ = try etfDecode([0x83, 0x68, 0x02, 0x61, 1, 0x61, 2]) }, "bad_tag")
    for (t, want) in [(Term.tuple([.atom("ok"), .int(42)]), "83680277026f6b612a"), (.tuple([]), "836800"),
                      (.tuple(Array(repeating: .int(0), count: 256)), "836900000100" + String(repeating: "6100", count: 256))] as [(Term, String)] {
        equal("the tuple \(want.prefix(16)) written", hex(try etfEncode(t, profile: .trust)), want)
        equal("the tuple \(want.prefix(16)) read back", try etfDecode(unhex(want)!, profile: .trust), t)
    }
    // refusals of the reader
    for (bad, why) in [([], "truncated"), ([0x82], "bad_version"), (try done() + [0], "trailing_bytes"),
                       ([0x83, 0x68, 0x00], "bad_tag"), ([0x83, 0x74, 0, 0, 0, 1, 0x61, 1, 0x61, 1], "bad_tag")] as [(Bytes, String)] {
        equal("the reader refuses \(hex(bad))", refusal { _ = try readBody(bad, shuffleLength: 3) }, why)
    }
    let twice: Bytes = [0x83, 0x74, 0, 0, 0, 2] + [0x77, 1] + bytes("t") + [0x77, 4] + bytes("done") + [0x77, 1] + bytes("t") + [0x77, 4] + bytes("done")
    equal("a key twice", refusal { _ = try readBody(twice, shuffleLength: 3) }, "duplicate_field")
    equal("a map nested too deep", refusal { _ = try etfDecode([0x83] + Array(repeating: [0x6c, 0, 0, 0, 1], count: 8).flatMap { $0 } + Bytes(repeating: 0x6a, count: 9)) }, "too_deep")
    equal("a body above the ceiling", refusal { _ = try etfDecode(Bytes(repeating: 0x83, count: frameMax + 1)) }, "too_large")
    check("a body above the ceiling is not framed", (try? frame(Bytes(repeating: 0, count: frameMax + 1))) == nil)
}

// ---------------------------------------------------------------- B: the .term profile (the Silica codec's terms)
do {
    // each term against the bytes term_to_binary/1 writes for it, both ways
    let terms: [(String, Term, String)] = [
        ("{1,true}", .tuple([.int(1), .atom("true")]), "8368026101770474727565"),
        ("{}", .tuple([]), "836800"),
        ("1.5", .float(1.5), "83463ff8000000000000"),
        ("-0.25", .float(-0.25), "8346bfd0000000000000"),
        ("[1,2,3]", .list([.int(1), .int(2), .int(3)]), "836b0003010203"),
        ("[1,256]", .list([.int(1), .int(256)]), "836c00000002610162000001006a"),
        ("[1|2]", .improperList([.int(1)], tail: .int(2)), "836c0000000161016102"),
        ("#{1 => a}", .pairs([Pair(.int(1), .atom("a"))]), "8374000000016101770161"),
        ("#{a => 1}", .map(["a": .int(1)]), "8374000000017701616101"),
        ("1 bsl 64", .bigInt(negative: false, magnitude: [0, 0, 0, 0, 0, 0, 0, 0, 1]), "836e0900000000000000000001"),
        ("-(1 bsl 64)", .bigInt(negative: true, magnitude: [0, 0, 0, 0, 0, 0, 0, 0, 1]), "836e0901000000000000000001"),
        ("<<1:3>>", .bitString([0x20], bits: 3), "834d000000010320"),
        ("<<\"hi\">>", .binary(bytes("hi")), "836d000000026869"),
        ("{ok,[{x,2.0}]}", .tuple([.atom("ok"), .list([.tuple([.atom("x"), .float(2.0)])])]),
         "83680277026f6b6c000000016802770178464000000000000000" + "6a"),
    ]
    for (what, t, want) in terms {
        equal("the term \(what)", hex(try etfEncode(t, profile: .term)), want)
        equal("the term \(what) read back", try etfDecode(unhex(want)!, profile: .term), t)
    }
    // other encodings of the same value are read as that value
    equal("a Latin-1 atom", try etfDecode([0x83, 0x64, 0, 2] + bytes("ab"), profile: .term), .atom("ab"))
    equal("a small Latin-1 atom", try etfDecode([0x83, 0x73, 1, 0xE9], profile: .term), .atom("\u{E9}"))
    equal("a list of bytes as LIST_EXT", try etfDecode(unhex("836c00000002610161026a")!, profile: .term), .list([.int(1), .int(2)]))
    equal("STRING_EXT of length 0 is nil", try etfDecode([0x83, 0x6b, 0, 0], profile: .term), .list([]))
    equal("a big integer that fits is an integer", try etfDecode(unhex("836e02000001")!, profile: .term), .int(256))
    equal("LARGE_BIG_EXT", try etfDecode(unhex("836f0000000900000000000000000001")!, profile: .term),
          .bigInt(negative: false, magnitude: [0, 0, 0, 0, 0, 0, 0, 0, 1]))
    equal("a bit string of 8 bits is a binary", try etfDecode(unhex("834d0000000108ff")!, profile: .term), .binary([0xFF]))
    equal("the unused bits of a bit string are cleared", try etfDecode(unhex("834d00000001033f")!, profile: .term),
          .bitString([0x20], bits: 3))
    equal("LARGE_TUPLE_EXT", try etfDecode(unhex("83690000000261016102")!, profile: .term),
          .tuple([.int(1), .int(2)]))
    let big = Term.tuple((0..<256).map { _ in .int(0) })
    equal("a tuple of 256 is LARGE_TUPLE_EXT", Array(try etfEncode(big, profile: .term).prefix(6)), [0x83, 0x69, 0, 0, 1, 0])
    // pids, references, ports and funs are carried as their own bytes
    let pid = unhex("8358" + "7703614062" + "00000001" + "00000000" + "00000000")!
    equal("a pid is carried", try etfDecode(pid, profile: .term), .opaque(Array(pid.dropFirst())))
    equal("a carried pid is written unchanged", try etfEncode(.opaque(Array(pid.dropFirst())), profile: .term), pid)
    let ref = unhex("835a000177036140620000000100000002")!
    equal("a reference is carried", try etfDecode(ref, profile: .term), .opaque(Array(ref.dropFirst())))
    let export = unhex("837177016d7701666102")!
    equal("an export fun is carried", try etfDecode(export, profile: .term), .opaque(Array(export.dropFirst())))
    check("bytes that are not one carried term are not written", (try? etfEncode(.opaque([0x58, 0x77]), profile: .term)) == nil)
    // refusals
    for (bad, why) in [(unhex("8374000000026101610161016102")!, "duplicate_field"),
                       (unhex("83740000000268016101610168016101" + "6102")!, "duplicate_field"),
                       (unhex("83467ff0000000000000")!, "bad_tag"),
                       (unhex("8363")!, "unsupported"), (unhex("8350")!, "unsupported"),
                       (unhex("834d000000010920")!, "out_of_range"), (unhex("836e010201")!, "bad_tag"),
                       (unhex("836802")!, "truncated")] as [(Bytes, String)] {
        equal("the .term reader refuses \(hex(bad))", refusal { _ = try etfDecode(bad, profile: .term) }, why)
    }
    equal("nested deeper than 64", refusal { _ = try etfDecode([0x83] + [Bytes](repeating: [0x68, 1], count: 65).flatMap { $0 } + [0x6a], profile: .term) }, "too_deep")
    // the .trust profile nests a frame to 128 (ruling NQ-28; depths as term_depth_max counts them: the frame's map at
    // 0), the .term profile keeps 64: a call and a result nested 100 deep are written and read back in the .trust
    // profile; 65 is refused in the .term profile, both ways
    do {
        func nested(_ levels: Int) -> Term {
            var t = Term.int(7)
            for _ in 0..<levels { t = .list([.atom("x"), t]) }
            return t
        }
        let deepValue = nested(99)  // the frame's map at 0, its value's 99 lists at 1 to 99: the 7 at 100
        let deepResult = try resultFrame(reqId: bytes("9"), value: deepValue)
        if case .other(let kind, let fields) = try readAny(deepResult) {
            equal("a result nested 100 deep is read back", kind, "result")
            equal("its value is the one written", fields["value"], deepValue)
        } else {
            check("a result nested 100 deep is read back", false)
        }
        let deepArg = nested(98)  // the map at 0, args at 1, the argument's 98 lists at 2 to 99: the 7 at 100
        let deepCall = try callFrame(reqId: bytes("9"), module: "m", function: "f", terms: [deepArg])
        if case .other(let kind, let fields) = try readAny(deepCall) {
            equal("a call nested 100 deep is read back", kind, "call")
            equal("its arguments are the ones written", fields["args"], Term.list([deepArg]))
        } else {
            check("a call nested 100 deep is read back", false)
        }
        // at the ceiling: a result nested 128 deep as term_depth_max counts (its map at 0, the 7 at 128) goes both ways
        let ceilingValue = nested(127)
        if case .other(_, let fields) = try readAny(try resultFrame(reqId: bytes("9"), value: ceilingValue)) {
            equal("a result nested 128 deep is read back", fields["value"], ceilingValue)
        } else {
            check("a result nested 128 deep is read back", false)
        }
        check("a result nested 129 deep is not written", (try? resultFrame(reqId: bytes("9"), value: nested(128))) == nil)
        func frameBytes(_ lists: Int) -> Bytes {  // {v => [[...[7]...]]}: its map at 0, the 7 at lists + 1
            var b: Bytes = [0x83, 0x74, 0, 0, 0, 1, 0x77, 1, 0x76]
            for _ in 0..<lists { b += [0x6c, 0, 0, 0, 1] }
            b += [0x61, 7]
            b += Bytes(repeating: 0x6a, count: lists)
            return b
        }
        check("the .trust reader takes a frame nested 128 deep", (try? etfDecode(frameBytes(127), profile: .trust)) != nil)
        equal("the .trust reader refuses a frame nested 129 deep", refusal { _ = try etfDecode(frameBytes(128), profile: .trust) }, "too_deep")
        check("the .term writer refuses 65 levels", (try? etfEncode(nested(64), profile: .term)) == nil)
        check("the .term writer takes 64 levels", (try? etfEncode(nested(63), profile: .term)) != nil)
        equal("the .term reader refuses 65 levels", refusal { _ = try etfDecode(etfEncode(nested(64), profile: .trust), profile: .term) }, "too_deep")
    } catch {
        check("TRUST frames nested 100 deep", false, "\(error)")
    }
    check("a key twice is not written", (try? etfEncode(.pairs([Pair(.int(1), .int(1)), Pair(.int(1), .int(2))]), profile: .term)) == nil)
    check("a float that is not finite is not written", (try? etfEncode(.float(.infinity), profile: .term)) == nil)
    check("an improper list with a list tail is not written", (try? etfEncode(.improperList([.int(1)], tail: .list([.int(2)])), profile: .term)) == nil)
    // the .tempus profile is unchanged: it neither writes nor reads the terms outside tempus/2
    check("a tuple has no tempus/2 form", (try? etfEncode(.tuple([.int(1), .int(2)]))) == nil)
    check("a float has no tempus/2 form", (try? etfEncode(.float(1.5))) == nil)
    equal("the tempus/2 reader refuses a float", refusal { _ = try etfDecode(unhex("83463ff8000000000000")!) }, "bad_tag")
    equal("the tempus/2 reader refuses STRING_EXT", refusal { _ = try etfDecode(unhex("836b0003010203")!) }, "bad_tag")
    equal("the tempus/2 reader refuses a pid", refusal { _ = try etfDecode(pid) }, "unsupported")
    // TRUST's frames with arguments and values of any shape
    equal("a call with byte arguments in the .trust profile",
          hex(try callFrame(reqId: bytes("1"), module: "bees_c3", function: "add", terms: [.int(2), .int(40)])),
          "83740000000877016161027704617267736b00020228770166770361646477016d7707626565735f633377046f707473740000000077067265715f69646d0000000131770174770463616c6c77037665726101")
    let call = try callFrame(reqId: bytes("2"), module: "m", function: "f", terms: [.tuple([.atom("pt"), .float(1.5), .int(-3)])])
    let other = try readAny(call)
    if case .other(let kind, let fields) = other {
        equal("a call with a tuple argument: its kind", kind, "call")
        equal("a call with a tuple argument: its args", fields["args"], .list([.tuple([.atom("pt"), .float(1.5), .int(-3)])]))
    } else {
        check("a call with a tuple argument is read", false)
    }
    let res = try resultFrame(reqId: bytes("2"), value: .tuple([.atom("ok"), .float(0.5)]))
    equal("a result with a tuple value", try readAny(res),
          .other(kind: "result", fields: ["req_id": .binary(bytes("2")), "value": .tuple([.atom("ok"), .float(0.5)]), "ver": .int(1)]))
    equal("a result with a tuple value is still no tempus/2 frame", refusal { _ = try readBody(res, shuffleLength: 3) }, "bad_tag")
}

// ---------------------------------------------------------------- B: the .trust profile (TRUST's subset, bees_trust_frame)
do {
    let pid = unhex("8358" + "7703614062" + "00000001" + "00000000" + "00000000")!
    let pidTerm = Term.opaque(Array(pid.dropFirst()))
    let bits = Term.bitString([0x20], bits: 3)
    let improper = Term.improperList([.int(1)], tail: .int(2))
    let huge = Term.bigInt(negative: false, magnitude: Bytes(repeating: 0, count: 255) + [1])     // 256 bytes
    let widest = Term.bigInt(negative: false, magnitude: Bytes(repeating: 0, count: 254) + [1])   // 255 bytes
    // TRUST's frame writers refuse what TRUST does not carry, as arguments and as values
    for (what, t) in [("a pid", pidTerm), ("a bit string", bits), ("an improper list", improper),
                      ("an integer of 256 bytes", huge)] as [(String, Term)] {
        check("a call with \(what) is not written",
              (try? callFrame(reqId: bytes("1"), module: "m", function: "f", terms: [t])) == nil)
        check("a result with \(what) is not written", (try? resultFrame(reqId: bytes("1"), value: t)) == nil)
        check("a result with \(what) inside a map key is not written",
              (try? resultFrame(reqId: bytes("1"), value: .pairs([Pair(.tuple([t]), .int(1))]))) == nil)
        check("\(what) is not written in the .trust profile", (try? etfEncode(t, profile: .trust)) == nil)
    }
    check("a bit string of 8 bits is written as a binary in the .trust profile",
          (try? etfEncode(.bitString(bytes("hi"), bits: 8), profile: .trust)) == unhex("836d000000026869")!)
    let wide = try resultFrame(reqId: bytes("1"), value: widest)
    equal("an integer of 255 bytes goes through a result", try readAny(wide),
          .other(kind: "result", fields: ["req_id": .binary(bytes("1")), "value": widest, "ver": .int(1)]))
    // the .trust reader refuses them with the Silica bridge's reasons
    for (bad, why) in [(pid, "unsupported"), (unhex("834d000000010320")!, "unsupported"),
                       (unhex("836c0000000161016102")!, "bad_tag"), (unhex("8368016c0000000161016102")!, "bad_tag"),
                       (unhex("836f0000000900000000000000000001")!, "unsupported"), (unhex("8363")!, "unsupported"),
                       (unhex("8350")!, "unsupported"), (unhex("835a000177036140620000000100000002")!, "unsupported"),
                       (unhex("837177016d7701666102")!, "unsupported"), (unhex("836c000000016101")!, "truncated")]
            as [(Bytes, String)] {
        equal("the .trust reader refuses \(hex(bad))", refusal { _ = try etfDecode(bad, profile: .trust) }, why)
    }
    // ... and otherwise reads as the .term profile
    equal("the .trust reader reads a map with a key that is not an atom",
          try etfDecode(unhex("8374000000016101770161")!, profile: .trust), .pairs([Pair(.int(1), .atom("a"))]))
    equal("the .trust reader reads STRING_EXT", try etfDecode(unhex("836b0003010203")!, profile: .trust),
          .list([.int(1), .int(2), .int(3)]))
    equal("the .trust reader refuses a key twice", refusal { _ = try etfDecode(unhex("8374000000026101610161016102")!, profile: .trust) },
          "duplicate_field")
    // a result carrying a pid, written in the .term profile, is not read as a TRUST frame
    let resPid = try etfEncode(.map(["t": .atom("result"), "ver": .int(1), "req_id": .binary(bytes("2")), "value": pidTerm]),
                               profile: .term)
    equal("a result with a pid is refused by the .trust reader", refusal { _ = try etfDecode(resPid, profile: .trust) },
          "unsupported")
    check("a result with a pid is not read by readAny", (try? readAny(resPid)) == nil)
    // a tuple and a float still go through
    let res = try resultFrame(reqId: bytes("2"), value: .tuple([.atom("ok"), .float(0.5)]))
    equal("a result with a tuple value, in the .trust profile", hex(res),
          "83740000000477067265715f69646d00000001327701747706726573756c74770576616c7565680277026f6b463fe000000000000077037665726101")
    let call = try callFrame(reqId: bytes("3"), module: "m", function: "f", terms: [.tuple([.atom("pt"), .float(1.5)])])
    if case .other(let kind, let fields) = try readAny(call) {
        equal("a call with a tuple and a float, in the .trust profile: its kind", kind, "call")
        equal("a call with a tuple and a float, in the .trust profile: its args", fields["args"],
              .list([.tuple([.atom("pt"), .float(1.5)])]))
    } else {
        check("a call with a tuple and a float is read", false)
    }
}

// ---------------------------------------------------------------- B: the cryptography
// SHA-512, HMAC with SHA-512 and AES-256-GCM against values computed with Python's hashlib and hmac and the
// `cryptography` package (2026-12-22)
do {
    equal("SHA-512 of abc", hex(sha512(bytes("abc"))),
          "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f")
    equal("HMAC-SHA-512", hex(hmacSHA512(key: bytes("key"), bytes("The quick brown fox jumps over the lazy dog"))),
          "b42af09057bac1e2d41708e48a902e09b5ff7f12ab428a4fe86653c73dd248fb82f948a549f7b791a5b41915ee4d1ec3935357e4e2317250d0372afa2ebeeb3a")
    let gcm = AESGCM(key: Bytes(0..<32)), nonce: Bytes = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 5]
    let sealed = try gcm.seal(nonce: nonce, bytes("tempus"), ad: bytes("ad"))
    equal("AES-256-GCM seals as the Python package does", hex(sealed), "ecc4af12b6cd3ac89793eb5f49efa772bf1d6a85c580")
    equal("AES-256-GCM of nothing is a tag", hex(try gcm.seal(nonce: nonce, [], ad: [])), "c8d3b5d38abf03e3051fed3e7512242b")
    equal("a sealed message opens", gcm.open(nonce: nonce, sealed, ad: bytes("ad")), bytes("tempus"))
    equal("a tag alone opens to nothing", gcm.open(nonce: nonce, unhex("c8d3b5d38abf03e3051fed3e7512242b")!, ad: []), [])
    var changed = sealed
    changed[0] ^= 1
    check("a changed message does not open", gcm.open(nonce: nonce, changed, ad: bytes("ad")) == nil)
    check("other associated data do not open", gcm.open(nonce: nonce, sealed, ad: bytes("ae")) == nil)
    check("another nonce does not open", gcm.open(nonce: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 6], sealed, ad: bytes("ad")) == nil)
    check("another key does not open", AESGCM(key: Bytes(1..<33)).open(nonce: nonce, sealed, ad: bytes("ad")) == nil)
}

// identity keys: ML-KEM-1024
do {
    let a = try fixtureIdentityKey(seed: fixtureSeed(32)), again = try fixtureIdentityKey(seed: fixtureSeed(32))
    equal("a key from a seed is the same key on every run", a.pub, again.pub)
    equal("a public key is 1568 bytes", a.pub.count, 1568)
    equal("the peer id is the SHA-512 of the public key", a.peerId, sha512(a.pub))
    check("another seed is another key", try fixtureIdentityKey(seed: fixtureSeed(64)).pub != a.pub)
    let made = try IdentityKey(), other = try IdentityKey()
    check("a new key is new every time", made.pub != other.pub && made.pub.count == 1568)
    let (ct, secret) = try encapsulate(to: made.pub)
    equal("a ciphertext is 1568 bytes and a secret 32", [ct.count, secret.count], [1568, 32])
    equal("the holder of the key gets the same secret", try made.decapsulate(ct), secret)
    check("another key gets another secret", try other.decapsulate(ct) != secret)
    check("a ciphertext of 1567 bytes is refused", (try? made.decapsulate(Bytes(ct.dropLast()))) == nil)
    check("a key of 1567 bytes is no encapsulation key", (try? encapsulate(to: Bytes(made.pub.dropLast()))) == nil)
    // a key file: written with mode 0600, read back as the same key
    let dir = NSTemporaryDirectory() + "tempus-client-tests-\(getpid())"
    try FileManager.default.createDirectory(atPath: dir, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(atPath: dir) }
    try a.write(pemFile: dir + "/key.pem")
    var st = stat()
    stat(dir + "/key.pem", &st)
    equal("a key file is readable by its owner only", st.st_mode & 0o777, 0o600)
    equal("a key file read back is the same key", try IdentityKey(pemFile: dir + "/key.pem").pub, a.pub)
    equal("an identity from a key file", try Identity(keyFile: dir + "/key.pem", token: [], addr: addr).peerId, a.peerId)
    check("the key file is PEM, PKCS#8", (try String(contentsOfFile: dir + "/key.pem", encoding: .utf8)).hasPrefix("-----BEGIN PRIVATE KEY-----"))
    check("a file that is no key is refused", (try? IdentityKey(pemFile: root + "/README.md")) == nil)
    check("a file that is not there is refused", (try? IdentityKey(pemFile: dir + "/none.pem")) == nil)
}

// a real token of the TEST producer (ML-DSA-87), and the verifier, check by check
func v(_ now: Int64, _ skew: Int64 = 0, kid: String = "k1", producer p: ProducerKey) -> Verifier {
    Verifier(producerPub: p.pub, kid: bytes(kid), clock: { now }, skew: skew)
}
do {
    let producer = try fixtureProducer(0), otherProducer = try fixtureProducer(1)
    let node = try fixtureIdentityKey(seed: fixtureSeed(32))
    equal("a producer key from a seed is the same key on every run", producer.pub, try fixtureProducer(0).pub)
    equal("a producer's public key is 2592 bytes", producer.pub.count, 2592)
    let payload = try tokenPayload(kid: bytes("k1"), sub: node.pub, typ: "tempus_edge", nbf: 1000, exp: 2000)
    let t = try makeTestToken(producer: producer, kid: "k1", sub: node.pub, typ: "tempus_edge", nbf: 1000, exp: 2000)
    equal("a token is the 4627-byte signature and the payload", t.count, 4627 + payload.count)
    equal("the payload travels as it was signed", Bytes(t[4627...]), payload)
    check("two tokens for one payload are not the same bytes (ML-DSA signs with fresh randomness)",
          t != (try makeTestToken(producer: producer, kid: "k1", sub: node.pub, typ: "tempus_edge", nbf: 1000, exp: 2000)))
    let s = Bytes(t[..<4627])
    check("the producer's signature verifies with the context", mldsa87Verify(pub: producer.pub, message: payload, sig: s, context: tokenContext))
    check("it does not verify with another context", !mldsa87Verify(pub: producer.pub, message: payload, sig: s, context: bytes("tempus/2 tokeX")))
    check("it does not verify with no context", !mldsa87Verify(pub: producer.pub, message: payload, sig: s, context: []))
    check("it does not verify under another key", !mldsa87Verify(pub: otherProducer.pub, message: payload, sig: s, context: tokenContext))
    check("a signature made without the context does not verify",
          !mldsa87Verify(pub: producer.pub, message: payload, sig: try producer.sign(payload, context: nil), context: tokenContext))
    check("a signature made with another context does not verify",
          !mldsa87Verify(pub: producer.pub, message: payload, sig: try producer.sign(payload, context: bytes("x")), context: tokenContext))
    check("a key of 2591 bytes verifies nothing", !mldsa87Verify(pub: Bytes(producer.pub.dropLast()), message: payload, sig: s, context: tokenContext))

    let me = Identity(key: node, token: t, addr: addr)
    let d = try me.descriptor()
    equal("the descriptor's id", d.id, sha512(node.pub))
    equal("a good token verifies", refusal { try v(1500, producer: producer).checkDescriptor(d) }, nil)
    for (now, skew, ok) in [(999, 0, false), (999, 1, true), (2000, 0, false), (2000, 1, true), (2001, 1, false)] as [(Int64, Int64, Bool)] {
        check("the window at \(now) with skew \(skew)", (refusal { try v(now, skew, producer: producer).checkDescriptor(d) } == nil) == ok)
    }
    equal("before nbf", refusal { try v(989, 10, producer: producer).checkDescriptor(d) }, "the token is not valid yet")
    equal("at exp plus skew", refusal { try v(2010, 10, producer: producer).checkDescriptor(d) }, "the token has expired")
    equal("another kid", refusal { try v(1500, kid: "k2", producer: producer).checkDescriptor(d) }, "key_rotated")
    equal("another kid comes before every other fault", refusal { try v(5000, kid: "k2", producer: otherProducer).checkDescriptor(d) }, "key_rotated")
    equal("another producer key", refusal { try v(1500, producer: otherProducer).checkDescriptor(d) }, "the signature does not verify")
    for at in [70, 4700] {                  // a bit of the signature, a bit of the payload
        var flipped = d
        flipped.token[at] ^= 1
        check("a token changed at byte \(at)", refusal { try v(1500, producer: producer).checkDescriptor(flipped) } != nil)
    }
    var otherId = d
    otherId.id = sha512(producer.pub)
    equal("an id that is not the key's hash", refusal { try v(1500, producer: producer).checkDescriptor(otherId) }, "id is not the SHA-512 of pub")
    let third = try fixtureIdentity(128, typ: "tempus_edge", nbf: 1000, exp: 2000, addr: addr)
    var otherSub = d
    otherSub.token = third.token
    equal("a token for another key", refusal { try v(1500, producer: producer).checkDescriptor(otherSub) }, "sub is not the peer's key")
    var onlyBridges = v(1500, producer: producer)
    onlyBridges.types = ["tempus_bridge", "tempus_sentinel"]
    equal("a type this verifier does not admit", refusal { try onlyBridges.checkDescriptor(d) }, "typ is not allowed")
    var cut = d
    cut.token.removeLast()
    equal("a token cut short", refusal { try v(1500, producer: producer).checkDescriptor(cut) }, "truncated")
    // the channel binding: every field of the descriptor verifies, and the key of the handshake is another
    let binding = "the advert's pub is not the key of the handshake"
    equal("the binding holds for the peer's own key", refusal { try v(1500, producer: producer).checkDescriptor(d, peerKey: me.pub) }, nil)
    equal("the binding refuses another key", refusal { try v(1500, producer: producer).checkDescriptor(d, peerKey: third.pub) }, binding)
    // the binding is judged before anything of the token: an expired token under another kid, by a key that is not the
    // producer's, presented on a session with another key, is a binding refusal
    let worst = try fixtureIdentity(32, typ: "tempus_edge", nbf: 1000, exp: 1400, addr: addr, kid: "k0", producer: otherProducer)
    equal("the binding comes first", refusal { try v(1500, producer: producer).checkDescriptor(try worst.descriptor(), peerKey: third.pub) }, binding)
    equal("then the kid, before the time", refusal { try v(1500, producer: producer).checkDescriptor(try worst.descriptor(), peerKey: worst.pub) }, "key_rotated")
    let late = try fixtureIdentity(32, typ: "tempus_edge", nbf: 1000, exp: 1400, addr: addr, sub: third.pub)
    equal("then the time, before sub", refusal { try v(1500, producer: producer).checkDescriptor(try late.descriptor(), peerKey: late.pub) }, "the token has expired")
    // the whitelist rule, both ways: the whitelist holds peer ids, and the peer's id is the SHA-512 of the key of the handshake
    let sentinel = try fixtureIdentity(64, typ: "tempus_sentinel", nbf: 1000, exp: 2000, addr: addr)
    let bridge = try fixtureIdentity(64, typ: "tempus_bridge", nbf: 1000, exp: 2000, addr: addr)
    let edge = try fixtureIdentity(64, typ: "tempus_edge", nbf: 1000, exp: 2000, addr: addr)
    let notListed = "a tempus_bridge or tempus_sentinel token with a peer id that is not in the tempus whitelist"
    let listedEdge = "a peer id of the tempus whitelist with a token whose typ is not tempus_bridge or tempus_sentinel"
    var listed = v(1500, producer: producer)
    listed.whitelist = [third.peerId]
    equal("a sentinel whose peer id is not listed", refusal { try listed.checkDescriptor(try sentinel.descriptor(), peerKey: sentinel.pub) }, notListed)
    equal("a bridge whose peer id is not listed", refusal { try listed.checkDescriptor(try bridge.descriptor(), peerKey: bridge.pub) }, notListed)
    equal("an edge needs no entry in the whitelist", refusal { try listed.checkDescriptor(try edge.descriptor(), peerKey: edge.pub) }, nil)
    listed.whitelist = [third.peerId, sentinel.peerId]
    equal("a sentinel whose peer id is listed", refusal { try listed.checkDescriptor(try sentinel.descriptor(), peerKey: sentinel.pub) }, nil)
    equal("a bridge whose peer id is listed", refusal { try listed.checkDescriptor(try bridge.descriptor(), peerKey: bridge.pub) }, nil)
    equal("a listed peer id with an edge token", refusal { try listed.checkDescriptor(try edge.descriptor(), peerKey: edge.pub) }, listedEdge)
    listed.whitelist = []
    equal("an empty whitelist accepts no sentinel", refusal { try listed.checkDescriptor(try sentinel.descriptor(), peerKey: sentinel.pub) }, notListed)
    // the whitelist comes before the two key operations: a sentinel token another key signed, not listed
    let forgedSentinel = try fixtureIdentity(64, typ: "tempus_sentinel", nbf: 1000, exp: 2000, addr: addr, producer: otherProducer)
    equal("the whitelist comes before the signature", refusal { try listed.checkDescriptor(try forgedSentinel.descriptor(), peerKey: forgedSentinel.pub) }, notListed)
    listed.whitelist = nil
    equal("no whitelist: the rule is not applied", refusal { try listed.checkDescriptor(try sentinel.descriptor(), peerKey: sentinel.pub) }, nil)
    equal("one key, one peer id", sentinel.peerId, sha512(try fixtureIdentityKey(seed: fixtureSeed(64)).pub))
    // entries
    equal("an entry of its store", refusal { try v(1500, producer: producer).checkEntry(try me.entry(age: 3), store: "tempus_edge") }, nil)
    equal("an entry of another store", refusal { try v(1500, producer: producer).checkEntry(try me.entry(age: 3), store: "tempus_bridge") },
          "typ is not the store's type")
    equal("entries name the one that fails",
          refusal { try v(1500, producer: producer).checkEntries(store: "tempus_edge", [try me.entry(age: 0), try bridge.entry(age: 1)]) },
          "entry 1: typ is not the store's type")
}

// ---------------------------------------------------------------- C: the active part, this client against itself
let now: Int64 = 1500, skew: Int64 = 10
let advertised = "127.0.0.1:22899"     // the dialer's advertised listen address; nothing dials it in these tests
let testProducer = try fixtureProducer(0)
let producerPub = testProducer.pub
let oldProducer = try fixtureProducer(96)

func who(_ first: UInt8, _ typ: String = "tempus_edge", nbf: Int64 = 1000, exp: Int64 = 2000, addr: String? = advertised,
         kid: String = "k1", producer: ProducerKey? = nil, sub: Bytes? = nil) -> Identity {
    try! fixtureIdentity(first, typ: typ, nbf: nbf, exp: exp, addr: addr, kid: kid, producer: producer, sub: sub)
}
func verifier(at time: Int64 = now, kid: String = "k1", types: [String] = peerTypes, whitelist: Set<Bytes>? = nil) -> Verifier {
    Verifier(producerPub: producerPub, kid: bytes(kid), clock: { time }, skew: skew, types: types, whitelist: whitelist)
}
let dialer = who(32)
let listenerId = who(64, "tempus_sentinel", addr: nil)
let third = who(128)
let binding = "the advert's pub is not the key of the handshake"

/// One connection: (the dialer's Outcome, the listener's Outcome). `key`: the key dialed (default the listener's).
/// `fault`: the dialer is the test support's, doing that on purpose.
func exchange(_ request: Bytes, dialer d: Identity = dialer, listener l: Identity = listenerId, key: Bytes? = nil,
              dialVerifier: Verifier = verifier(), listenVerifier: Verifier = verifier(), shuffleLength n: Int = entriesMax,
              dialTimeout: Double = 5.0, listenTimeout: Double = 5.0, fault: DialFault? = nil,
              handler: @escaping (Request) -> Answer) -> (Outcome, Outcome) {
    let lis = try! Listener(identity: l, verifier: listenVerifier, timeout: listenTimeout, shuffleLength: n, handler: handler).start()
    let out: Outcome
    if let fault {
        out = hostileDial(lis.address, key: key ?? l.pub, identity: d, verifier: dialVerifier, request: request, timeout: dialTimeout, fault: fault)
    } else {
        out = dial(lis.address, key: key ?? l.pub, identity: d, verifier: dialVerifier, request: request, timeout: dialTimeout, shuffleLength: n)
    }
    let served = lis.outcomes(count: 1).first ?? Outcome("timeout", "handshake", reason: "the listener reported nothing")
    lis.stop()
    return (out, served)
}

do {
    let l8 = hex(Array(listenerId.peerId.prefix(8))), d8 = hex(Array(dialer.peerId.prefix(8))), t8 = hex(Array(third.peerId.prefix(8)))
    let smp = try sample(store: "tempus_edge", n: 1)
    // admission both ways and every request kind
    let entries = [try third.entry(age: 4), try dialer.entry(age: 0)]
    var (out, served) = exchange(try sample(store: "tempus_edge", n: 2)) { rq in
        standardAnswer(rq) { _ in [try! third.entry(age: 3), try! dialer.entry(age: 9), try! third.entry(age: 5)] }
    }
    equal("sample: the dialer's line", out.line, "reply sample_reply entries=[3:\(t8),9:\(d8)] store=tempus_edge peer=\(l8) typ=tempus_sentinel")
    equal("sample: the listener's line", served.line, "served sample n=2 store=tempus_edge sent=reply peer=\(d8) typ=tempus_edge")
    check("a listener with no address of its own advertises the one it bound", String(decoding: out.advert?.addr ?? [], as: UTF8.self).hasPrefix("127.0.0.1:"))
    equal("the listener read the dialer's advert", served.advert, try dialer.descriptor())
    equal("the dialer read the listener's advert", out.advert?.id, listenerId.peerId)
    // the lines are the same on every run
    let (again, servedAgain) = exchange(try sample(store: "tempus_edge", n: 2)) { rq in
        standardAnswer(rq) { _ in [try! third.entry(age: 3), try! dialer.entry(age: 9), try! third.entry(age: 5)] }
    }
    equal("the lines are deterministic", [again.line, servedAgain.line], [out.line, served.line])

    (out, served) = exchange(try shuffle(store: "tempus_edge", entries: entries)) { rq in
        .reply(try! shuffleReply(store: "tempus_edge", entries: rq.frame.entries ?? []))
    }
    equal("shuffle: the reply", out.frame, .shuffleReply(store: "tempus_edge", entries: entries))
    equal("shuffle: the listener's line", served.line, "served shuffle entries=[4:\(t8),0:\(d8)] store=tempus_edge sent=reply peer=\(d8) typ=tempus_edge")

    // a frame larger than one sealed message: 64 entries of about 8 KiB each are cut into several sealed messages and
    // put together again
    let many = try (0..<64).map { try third.entry(age: Int64($0)) }
    (out, served) = exchange(try shuffle(store: "tempus_edge", entries: many)) { rq in
        .reply(try! shuffleReply(store: "tempus_edge", entries: rq.frame.entries ?? []))
    }
    check("a frame of several sealed messages: its size", out.body.count > 4 * 65535, "\(out.body.count)")
    equal("a frame of several sealed messages: the reply", out.frame, .shuffleReply(store: "tempus_edge", entries: many))

    let call = try callFrame(reqId: bytes("7"), module: "m", function: "ping", args: [1, 2])
    let result = try etfEncode(.map(["t": .atom("result"), "ver": .int(1), "req_id": .binary(bytes("7")), "value": .int(42)]))
    (out, served) = exchange(call) { _ in .reply(result) }
    equal("call: the dialer's line", out.line, "reply result req_id=37 value=42 ver=1 peer=\(l8) typ=tempus_sentinel")
    equal("call: the reply's bytes", out.body, result)
    equal("call: the request's bytes", served.body, call)
    equal("call: the listener's kind", served.frame?.kind, "call")
    // OI-12: an identity made without an address dials when the caller gives the address to advertise
    do {
        let bare = who(32, addr: nil)
        let lis = try! Listener(identity: listenerId, verifier: verifier(), timeout: 5.0, shuffleLength: entriesMax) { _ in .reply(result) }.start()
        let given = dial(lis.address, key: listenerId.pub, identity: bare, verifier: verifier(), request: call, timeout: 5.0, advertise: "127.0.0.1:22898")
        let heard = lis.outcomes(count: 1).first
        lis.stop()
        equal("advertise given: the dialer's line", given.line, "reply result req_id=37 value=42 ver=1 peer=\(l8) typ=tempus_sentinel")
        equal("advertise given: the address the listener saw", heard?.advert?.addr, bytes("127.0.0.1:22898"))
        let none = dial("127.0.0.1:1", key: listenerId.pub, identity: bare, verifier: verifier(), request: call, timeout: 2.0)
        equal("no address at all", [none.what, none.stage, none.reason],
              ["unreachable", "handshake", "no listen address to advertise: give advertise or an identity with addr"])
    }
    // a cast has no reply: the listener closes
    (out, served) = exchange(try callFrame(kind: "cast", reqId: bytes("8"), module: "m", function: "ping", args: [])) { rq in standardAnswer(rq) { _ in [] } }
    equal("cast: the dialer's line", out.line, "closed at=reply peer=\(l8) typ=tempus_sentinel")
    equal("cast: the listener", [served.what, served.frame?.kind ?? "", served.sent], ["served", "cast", "close"])
    // a test-only frame is to a listening client a frame of no tempus/2 kind: closed with no reply
    let tick = try etfEncode(.map(["t": .atom("tick"), "store": .atom("tempus_edge")]))
    (out, served) = exchange(tick) { rq in standardAnswer(rq) { _ in [] } }
    equal("a tick: the dialer", [out.what, out.stage], ["closed", "reply"])
    equal("a tick: the listener", [served.what, served.frame?.kind ?? "", served.sent], ["served", "tick", "close"])

    // each refusal cause a token can carry, detected by the listening verifier; all the dialer sees is a close
    let otherId = try advert(Descriptor(id: third.peerId, pub: dialer.pub, addr: advertised, token: dialer.token))
    let cutToken = try advert(Descriptor(id: dialer.peerId, pub: dialer.pub, addr: advertised, token: Bytes(dialer.token.dropLast())))
    func wrongAdvert(_ body: Bytes) -> DialFault {
        var f = DialFault()
        f.advert = body
        return f
    }
    let cases: [(String, Identity, DialFault?, [String], String)] = [
        ("a token another key signed", who(32, producer: try fixtureProducer(64)), nil, peerTypes, "the signature does not verify"),
        ("expired", who(32, exp: 1400), nil, peerTypes, "the token has expired"),
        ("expired at exactly exp plus skew", who(32, exp: 1490), nil, peerTypes, "the token has expired"),
        ("not yet valid", who(32, nbf: 1600), nil, peerTypes, "the token is not valid yet"),
        ("sub is another key", who(32, sub: third.pub), nil, peerTypes, "sub is not the peer's key"),
        ("typ not allowed", dialer, nil, ["tempus_bridge", "tempus_sentinel"], "typ is not allowed"),
        ("id is not the key's hash", dialer, wrongAdvert(otherId), peerTypes, "id is not the SHA-512 of pub"),
        ("token cut short", dialer, wrongAdvert(cutToken), peerTypes, "truncated"),
    ]
    for (name, d, fault, types, reason) in cases {
        var asked = 0
        (out, served) = exchange(smp, dialer: d, listenVerifier: verifier(types: types), fault: fault) { _ in
            asked += 1
            return .close
        }
        equal("\(name): the listener", [served.what, served.stage, served.reason], ["refused", "advert", reason])
        equal("\(name): the dialer", out.what, "closed")
        equal("\(name): no request was read", asked, 0)
    }
    for d in [who(32, exp: 1495), who(32, nbf: 1505)] {
        (out, served) = exchange(smp, dialer: d) { rq in standardAnswer(rq) { _ in [] } }
        equal("inside the skew a token is good", [out.what, served.what], ["reply", "served"])
    }
    // the dialing verifier refuses a bad listener, and still reports its advert
    for (l, reason) in [(who(64, "tempus_sentinel", exp: 1400, addr: nil), "the token has expired"),
                        (who(64, "tempus_sentinel", addr: nil, producer: try fixtureProducer(128)), "the signature does not verify")] {
        (out, served) = exchange(smp, listener: l) { _ in .close }
        equal("a bad listener (\(reason)): the dialer", [out.what, out.stage, out.reason], ["refused", "advert", reason])
        equal("a bad listener (\(reason)): its advert is reported", out.advert?.id, l.peerId)
        equal("a bad listener (\(reason)): the listener", served.what, "closed")
    }
    // key_rotated, both ways. The listener answers the dialer's old token where the dialer reads its reply: the
    // request has gone by then
    (out, served) = exchange(smp, dialer: who(32, kid: "k0", producer: oldProducer)) { _ in .close }
    equal("key_rotated: the dialer's line", out.line, "key_rotated at=reply kid=6b31 peer=\(l8) typ=tempus_sentinel")
    equal("key_rotated: the listener", [served.what, served.reason], ["refused", "key_rotated"])
    (out, served) = exchange(smp, dialer: who(32, exp: 1400, kid: "k0", producer: oldProducer)) { _ in .close }
    equal("another kid comes before an expired token", [out.what, hex(out.kid ?? [])], ["key_rotated", "6b31"])
    (out, served) = exchange(smp, listener: who(64, "tempus_sentinel", addr: nil, kid: "k0", producer: oldProducer)) { _ in .close }
    equal("key_rotated the other way: the dialer", [out.what, out.reason], ["refused", "key_rotated"])
    equal("key_rotated the other way: the listener", [served.what, served.stage, hex(served.kid ?? [])], ["key_rotated", "request", "6b31"])
    // the channel binding: THIRD holds a good key and a good token of its own, and presents the DIALER's advert: every
    // field of that advert verifies, so only the binding to the key of the handshake refuses it
    do {
        var asked = 0
        (out, served) = exchange(smp, dialer: third, fault: wrongAdvert(try dialer.advert())) { _ in
            asked += 1
            return .close
        }
        equal("the binding: the listener", [served.what, served.stage, served.reason], ["refused", "advert", binding])
        equal("the binding: the advert that was refused is reported", served.advert, try dialer.descriptor())
        equal("the binding: the dialer sees a close, and no request was read", [out.what, String(asked)], ["closed", "0"])
        // and a listener presenting somebody else's advert is refused by the dialer
        let peer = try HostilePeer(identity: listenerId, advert: try third.advert())
        let refused = dial(peer.address, key: listenerId.pub, identity: dialer, verifier: verifier(), request: smp, timeout: 5.0)
        _ = peer.ended()
        equal("the binding: a listener with another's advert", [refused.what, refused.stage, refused.reason], ["refused", "advert", binding])
    }
    // the whitelist rule on a connection (the whitelist holds peer ids)
    (out, served) = exchange(smp, dialVerifier: verifier(whitelist: [])) { _ in .close }
    equal("a sentinel that is not listed", [out.what, out.stage, out.reason],
          ["refused", "advert", "a tempus_bridge or tempus_sentinel token with a peer id that is not in the tempus whitelist"])
    (out, served) = exchange(smp, dialVerifier: verifier(whitelist: [listenerId.peerId])) { rq in standardAnswer(rq) { _ in [] } }
    equal("a sentinel that is listed", out.what, "reply")
    (out, served) = exchange(smp, listenVerifier: verifier(whitelist: [dialer.peerId])) { _ in .close }
    equal("a listed peer with an edge token", [served.what, served.stage, served.reason],
          ["refused", "advert", "a peer id of the tempus whitelist with a token whose typ is not tempus_bridge or tempus_sentinel"])
    // replies the dialer refuses
    let forged = who(128, producer: oldProducer)
    let replies: [(String, Bytes, String)] = [
        ("more entries than the shuffle length", try sampleReply(store: "tempus_edge", entries: try (0..<4).map { try third.entry(age: $0) }), "more entries than the shuffle length"),
        ("more entries than were asked for", try sampleReply(store: "tempus_edge", entries: [try third.entry(age: 1), try dialer.entry(age: 2)]), "more entries than were asked for"),
        ("an age above 65535", try sampleReply(store: "tempus_edge", entries: [try third.entry(age: 65536)]), "age is not 0 to 65535"),
        ("bytes that are no term", bytes("hello"), "bad_version"),
        ("an entry another key signed", try sampleReply(store: "tempus_edge", entries: [try forged.entry(age: 2)]), "entry 0: the signature does not verify"),
        ("an entry of another store's type", try sampleReply(store: "tempus_edge", entries: [try listenerId.entry(age: 1, addr: advertised)]), "entry 0: typ is not the store's type"),
        ("a reply for another store", try sampleReply(store: "tempus_bridge", entries: []), "the reply is for another store"),
        ("a shuffle reply to a sample", try shuffleReply(store: "tempus_edge", entries: []), "the reply is not the reply of the request"),
        ("the test unit's done frame", try done(), "the reply is not the reply of the request"),
    ]
    for (name, reply, reason) in replies {
        (out, served) = exchange(smp, shuffleLength: 3) { _ in .reply(reply) }
        equal("a reply with \(name)", [out.what, out.stage, out.reason], ["refused", "reply", reason])
        equal("a reply with \(name): its bytes are kept", out.body, reply)
    }
    // a shuffle the listener refuses: an entry that does not verify refuses the whole frame, with no reply
    var asked = 0
    (out, served) = exchange(try shuffle(store: "tempus_edge", entries: [try dialer.entry(age: 0), try forged.entry(age: 2)])) { _ in
        asked += 1
        return .close
    }
    equal("a shuffle with a forged entry: the listener", [served.what, served.stage, served.reason], ["refused", "request", "entry 1: the signature does not verify"])
    equal("a shuffle with a forged entry: the dialer", [out.what, out.stage, String(asked)], ["closed", "reply", "0"])
    // an oversize reply is refused from its length
    (out, served) = exchange(smp) { _ in .reply(Bytes(repeating: 0, count: frameMax + 1)) }
    equal("an oversize reply", [out.what, out.stage, out.reason], ["refused", "reply", "a frame above the ceiling"])
    // a listener that closes instead of replying; a listener that is silent past the dialer's bound
    (out, served) = exchange(smp) { _ in .close }
    equal("a close instead of a reply", [out.what, out.stage], ["closed", "reply"])
    (out, served) = exchange(smp, dialTimeout: 0.4) { _ in
        Thread.sleep(forTimeInterval: 1.0)
        return .close
    }
    equal("silence instead of a reply", [out.what, out.stage], ["timeout", "reply"])
    // a listener serves several connections, in order
    let lis = try Listener(identity: listenerId, verifier: verifier(), timeout: 5.0) { rq in standardAnswer(rq) { _ in [] } }.start()
    var lines: [String] = []
    lis.onOutcome = { _, o in lines.append(o.line) }
    for n in [1, 2, 3] as [Int64] {
        equal("connection \(n) is answered", dial(lis.address, key: listenerId.pub, identity: dialer, verifier: verifier(), request: try sample(store: "tempus_edge", n: n), timeout: 5.0).what, "reply")
    }
    equal("three connections in accept order", lis.outcomes(count: 3).map { $0.frame }, [.sample(store: "tempus_edge", n: 1), .sample(store: "tempus_edge", n: 2), .sample(store: "tempus_edge", n: 3)])
    let port = lis.port
    lis.stop()
    equal("each outcome was told once, in order", lines.count, 3)
    // nothing listens there now
    equal("unreachable", dial("127.0.0.1:\(port)", key: listenerId.pub, identity: dialer, verifier: verifier(), request: smp, timeout: 2.0).line, "unreachable at=handshake")

    // a connection is dialed to a key: the request goes to the holder of that key or to no one
    do {
        var requests = 0
        let lis = try Listener(identity: listenerId, verifier: verifier(), timeout: 5.0) { rq in
            requests += 1
            return .reply(result)
        }.start()
        let right = dial(lis.address, key: listenerId.pub, identity: dialer, verifier: verifier(), request: call, timeout: 5.0)
        equal("the listener's key: the reply", right.line, "reply result req_id=37 value=42 ver=1 peer=\(l8) typ=tempus_sentinel")
        // the same address, another peer's key: no session, so no advert of this side and no request reach anyone
        let wrong = dial(lis.address, key: third.pub, identity: dialer, verifier: verifier(), request: call, timeout: 5.0)
        equal("another peer's key: no session", [wrong.what, wrong.stage], ["handshake_failed", "handshake"])
        check("another peer's key: no advert was read", wrong.advert == nil)
        let short = dial(lis.address, key: Bytes(listenerId.pub.prefix(1567)), identity: dialer, verifier: verifier(), request: call, timeout: 5.0)
        equal("a 1567-byte key: refused before connecting", [short.what, short.stage, short.reason],
              ["unreachable", "handshake", "the peer's key is not 1568 bytes"])
        let heard = lis.outcomes(count: 2)
        lis.stop()
        equal("the right key was served, the wrong one had no session", heard.map { $0.what }, ["served", "handshake_failed"])
        equal("the wrong key: the listener says where", heard.last?.stage, "handshake")
        equal("a 1567-byte key: the listener accepted only the two others", lis.outcomes(count: 3, wait: 0.1).count, 2)
        equal("the wrong key: the listener read no request", requests, 1)
    }

    // the handshake's refusals: nothing of these reaches admission
    do {
        func fault(_ change: (inout DialFault) -> Void) -> DialFault {
            var f = DialFault()
            change(&f)
            return f
        }
        let refusals: [(String, DialFault, Bytes?, String)] = [
            ("another prologue (tempus/1)", fault { $0.prologue = bytes("tempus/1") }, nil, "a sealed message did not open"),
            ("the name with one more byte", fault { $0.prologue = bytes("tempus/2 ") }, nil, "a sealed message did not open"),
            ("bytes that are no message 1", fault { $0.message1 = Bytes(repeating: 0x68, count: 40) }, nil, "a handshake message is too short"),
            ("a message 1 of the right size, all zeros", fault { $0.message1 = Bytes(repeating: 0, count: 10000) }, nil, "a sealed message did not open"),
            ("the listener's address dialed with another peer's key", DialFault(), third.pub, "a sealed message did not open"),
            ("a first sealed message with one bit changed", fault { $0.tamper = true }, nil, "a sealed message did not open"),
        ]
        for (name, f, key, reason) in refusals {
            var asked = 0
            (out, served) = exchange(smp, key: key, fault: f) { _ in
                asked += 1
                return .close
            }
            equal("\(name): the listener", [served.what, served.stage, served.reason], ["handshake_failed", "handshake", reason])
            check("\(name): the dialer has no reply", out.what != "reply", out.line)
            check("\(name): no advert reached the listener", served.advert == nil)
            equal("\(name): no request was read", asked, 0)
        }
        // a listener with another prologue: the dialer cannot read message 2
        let peer = try HostilePeer(identity: listenerId, prologue: bytes("tempus/1"))
        let refused = dial(peer.address, key: listenerId.pub, identity: dialer, verifier: verifier(), request: smp, timeout: 5.0)
        _ = peer.ended()
        equal("a listener with another prologue", [refused.what, refused.stage], ["handshake_failed", "handshake"])
    }

    // misbehaviour of the dialer
    do {
        func fault(_ change: (inout DialFault) -> Void) -> DialFault {
            var f = DialFault()
            change(&f)
            return f
        }
        let unknownKey = try etfEncode(.map(["t": .atom("sample"), "store": .atom("tempus_edge"), "n": .int(1), "x": .int(1)]))
        let wrong: [(String, DialFault, [String])] = [
            ("closes instead of the request", fault { $0.stopAt = "request" }, ["closed", "request", ""]),
            ("an unknown key in the request", fault { $0.rawRequest = be32(unknownKey.count) + unknownKey }, ["refused", "request", "unknown_field"]),
            ("an oversize request", fault { $0.rawRequest = be32(frameMax + 1) + Bytes(repeating: 0, count: 64) }, ["refused", "request", "a frame above the ceiling"]),
            ("an oversize advert", fault { $0.advert = Bytes(repeating: 0, count: frameMax + 1) }, ["refused", "advert", "a frame above the ceiling"]),
            ("bytes that are no term for the advert", fault { $0.advert = bytes("hello") }, ["refused", "advert", "bad_version"]),
            ("a sample where the advert is due", fault { $0.advert = smp }, ["refused", "advert", "sample where advert was due"]),
            ("an advert of version 1 (tempus/1's)", fault { $0.advert = try! etfEncode(.map(["t": .atom("advert"), "ver": .int(1), "d": try! dialer.descriptor().term])) },
             ["refused", "advert", "ver is not 2"]),
            ("half a frame, then nothing more", fault { $0.rawRequest = [0, 0, 0, 16, 97, 98, 99] }, ["timeout", "request", ""]),
        ]
        for (name, f, want) in wrong {
            (out, served) = exchange(smp, listenTimeout: 0.6, fault: f) { _ in .close }
            equal("a dialer that sends \(name): the listener", [served.what, served.stage, served.reason], want)
            check("a dialer that sends \(name): no reply", out.what != "reply", out.line)
        }
        // a dialer that closes straight after the handshake has sealed nothing: its key was never more than a claim
        (out, served) = exchange(smp, fault: fault { $0.stopAt = "advert" }) { _ in .close }
        equal("a dialer that seals nothing and closes", [served.what, served.stage], ["handshake_failed", "handshake"])
        check("a dialer that seals nothing and closes: no advert", served.advert == nil)
        // a dialer that completes the handshake and then seals nothing: the listener's bound covers that wait too
        (out, served) = exchange(smp, dialTimeout: 8.0, listenTimeout: 0.3, fault: fault { $0.stopAt = "advert"; $0.silence = 5 }) { _ in .close }
        equal("a dialer that seals nothing, past the listener's bound", [served.what, served.stage], ["timeout", "handshake"])
        // a silent dialer where its request is due: the listener gives up at its bound and closes, which the dialer sees
        (out, served) = exchange(smp, dialTimeout: 8.0, listenTimeout: 0.3, fault: fault { $0.stopAt = "request"; $0.silence = 5 }) { _ in .close }
        equal("a silent dialer: the listener", [served.what, served.stage], ["timeout", "request"])
        equal("a silent dialer: it sees the close", [out.what, out.stage, out.reason], ["closed", "request", "silent on purpose"])
    }
}

// the reply of a request (writing-a-tempus-client.md section 8), with no connection
do {
    let x = who(64, addr: "127.0.0.1:1"), y = who(96, addr: "127.0.0.1:2"), z = who(128, addr: "127.0.0.1:3")
    let ver = verifier()
    func said(_ request: Bytes, _ reply: Bytes, _ count: Int = 3) -> String {
        refusal { _ = try checkReply(ver, request: request, reply: reply, shuffleLength: count) } ?? "accepted"
    }
    let smp = try sample(store: "tempus_edge", n: 2), shf = try shuffle(store: "tempus_edge", entries: [try x.entry(age: 0)])
    equal("a sample reply to a sample", said(smp, try sampleReply(store: "tempus_edge", entries: [try y.entry(age: 1)])), "accepted")
    equal("a shuffle reply to a shuffle", said(shf, try shuffleReply(store: "tempus_edge", entries: [try y.entry(age: 1), try z.entry(age: 2)])), "accepted")
    equal("a shuffle reply to a sample", said(smp, try shuffleReply(store: "tempus_edge", entries: [])), "the reply is not the reply of the request")
    equal("a sample reply to a shuffle", said(shf, try sampleReply(store: "tempus_edge", entries: [])), "the reply is not the reply of the request")
    equal("a done frame to a sample", said(smp, try done()), "the reply is not the reply of the request")
    equal("a reply for another store", said(smp, try sampleReply(store: "tempus_bridge", entries: [])), "the reply is for another store")
    let three = [try x.entry(age: 0), try y.entry(age: 0), try z.entry(age: 0)]
    equal("three entries to a sample of two", said(smp, try sampleReply(store: "tempus_edge", entries: three)), "more entries than were asked for")
    equal("three entries where the shuffle length is two", said(shf, try shuffleReply(store: "tempus_edge", entries: three), 2), "more entries than the shuffle length")
    func result(_ rid: String) -> Bytes { try! etfEncode(.map(["t": .atom("result"), "ver": .int(1), "req_id": .binary(bytes(rid)), "value": .int(5)])) }
    let call = try callFrame(reqId: bytes("r1"), module: "m", function: "f", args: [1])
    equal("a result with the call's req_id", said(call, result("r1")), "accepted")
    equal("a result with another req_id", said(call, result("zz")), "the result is for another req_id")
    equal("a sample reply to a call", said(call, try sampleReply(store: "tempus_edge", entries: [])), "the reply is not the reply of the request")
    equal("a result to a cast", said(try callFrame(kind: "cast", reqId: bytes("r1"), module: "m", function: "f", args: [1]), result("r1")), "the request has no reply")
    equal("a reply to a request that is no request", said(bytes("hello"), result("r1")), "the request has no reply")
    equal("a reply whose atom is not UTF-8", said(smp, [0x83, 0x74, 0, 0, 0, 1, 0x77, 1, 0x74, 0x77, 2, 0xff, 0xfe]) != "accepted", true)
    // every entry of a reply is verified
    let forged = who(96, addr: "127.0.0.1:2", producer: oldProducer)
    equal("an entry another key signed", said(smp, try sampleReply(store: "tempus_edge", entries: [try x.entry(age: 0), try forged.entry(age: 0)])),
          "entry 1: the signature does not verify")
    equal("an entry whose token has expired", said(smp, try sampleReply(store: "tempus_edge", entries: [try who(96, exp: 1400).entry(age: 0)])),
          "entry 0: the token has expired")
    equal("an entry of a bridge in the edge store", said(smp, try sampleReply(store: "tempus_edge", entries: [try who(96, "tempus_bridge").entry(age: 0)])),
          "entry 0: typ is not the store's type")
}

print("tempus-client-tests: \(passed) passed, \(failed) failed")
exit(failed == 0 ? 0 : 1)
