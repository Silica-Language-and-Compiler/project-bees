// The unit tests of the node part of the Swift TEMPUS extension. A plain program (no XCTest is needed):
//   tempus-node-tests BEES_ROOT     the clock, configuration and admission tests; they read recorded outputs of BEES trials
//   tempus-node-tests model         answers the cases test/model_check.py writes to its standard input, one line each
// Keys and tokens are TEST ONLY, from fixed seeds (TempusClientTesting).
import Foundation
import TempusClient
import TempusNode
import TempusClientTesting

nonisolated(unsafe) var passed = 0
nonisolated(unsafe) var failed = 0

func check(_ ok: Bool, _ what: String) {
    if ok { passed += 1 } else {
        failed += 1
        print("FAILED: " + what)
    }
}

func same(_ got: String, _ want: String, _ what: String) { check(got == want, "\(what)\n   got:  \(got)\n   want: \(want)") }

// ---------------------------------------------------------------- the model cases (test/model_check.py)
typealias E = ViewEntry<String>

func entries(_ any: Any?) -> [E] {
    ((any as? [[Any]]) ?? []).map { E(id: Array(($0[0] as! String).utf8), d: $0[1] as! String, age: $0[2] as! Int) }
}

func show(_ v: [E]) -> String {
    v.isEmpty ? "(empty)" : v.map { "\(String(decoding: $0.id, as: UTF8.self)):\($0.age)/\($0.d)" }.joined(separator: " ")
}

func model() {
    var store: Store<String>?
    while let line = readLine() {
        guard let c = try? JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any], let op = c["op"] as? String else {
            print("bad case")
            continue
        }
        let view = entries(c["view"]), draws = c["draws"] as? [Int], n = c["n"] as? Int ?? 0
        let me = Array((c["self"] as? String ?? "").utf8), cap = c["cap"] as? Int ?? 0
        switch op {
        case "age_all": print(show(View.ageAll(view)))
        case "select":
            if let s = View.select(view, count: n, draws: draws ?? []) {
                print("partner \(show([s.partner])) | sent \(show(s.sent)) | rest \(show(s.rest))")
            } else {
                print("none")
            }
        case "reply_select":
            let r = View.replySelect(view, count: n, asker: Array((c["asker"] as! String).utf8), draws: draws ?? [])
            print("sent \(show(r.sent)) | rest \(show(r.rest))")
        case "merge": print(show(View.merge(view, entries(c["received"]), selfId: me, cap: cap)))
        case "prefer_sent": print(show(View.preferSent(entries(c["received"]), entries(c["sent"]))))
        case "backfill": print(show(View.backfill(view, entries(c["sent"]), cap: cap)))
        case "insert": print(show(View.insert(view, entries(c["received"])[0], selfId: me, cap: cap)))
        case "sample": print(show(View.sample(view, n, draws: draws ?? [])))
        case "valid": print(View.valid(view, selfId: me, cap: cap) ? "yes" : "no")
        case "store.new":
            store = Store(selfId: me, selfD: "@" + (c["self"] as! String), own: c["own"] as! Bool, cap: cap, count: n)
            print("new")
        case "store.tick":
            switch store!.tick(draws: draws) {
            case .skipped: print("skipped | \(show(store!.view))")
            case .aged: print("aged | \(show(store!.view))")
            case .empty: print("empty | \(show(store!.view))")
            case .shuffle(let p, let out): print("shuffle \(show([p])) | out \(show(out)) | \(show(store!.view))")
            }
        case "store.failed":
            store!.failed()
            print(show(store!.view))
        case "store.reply":
            store!.reply(entries(c["received"]))
            print(show(store!.view))
        case "store.request":
            let out = store!.request(asker: Array((c["asker"] as! String).utf8), received: entries(c["received"]), draws: draws)
            print("\(out.map(show) ?? "refused") | \(show(store!.view))")
        case "store.sample":
            print("\(store!.sample(n, draws: draws).map(show) ?? "refused") | \(show(store!.view))")
        case "store.insert":
            store!.insert(entries(c["received"])[0])
            print(show(store!.view))
        case "store.drop":
            store!.drop(Array((c["id"] as! String).utf8))
            print(show(store!.view))
        default: print("unknown op")
        }
    }
}

// ---------------------------------------------------------------- the clock, against trials/t0_tempus_clock
func choices(_ text: Substring) -> ClockChoices? {
    // "follow" | "hold" | "stop limit N", then optionally ", clock_fail X"
    let parts = text.components(separatedBy: ", clock_fail ")
    let words = parts[0].split(separator: " ")
    guard let back = ClockBack(rawValue: String(words[0])) else { return nil }
    let fail = parts.count > 1 ? ClockFail(rawValue: parts[1]) : .pause
    guard let fail else { return nil }
    return ClockChoices(back: back, limit: words.count == 3 ? Int64(words[2])! : 0, fail: fail)
}

func stateText(_ ck: ClockState) -> String {
    switch ck {
    case .none: return "no reading yet"
    case .noneTold: return "no reading yet, application told"
    case .good: return "good"
    case .paused: return "paused, waits for the clock"
    case .continuing: return "goes on with its last reading"
    case .holding: return "holds its time"
    case .stopped: return "stopped"
    }
}

func sayText(_ s: ClockSay) -> String {
    switch s {
    case .nothing: return "nothing"
    case .first: return "first reading: one line, listen"
    case .noTimeAtStart: return "no time at start: one line, application told"
    case .noTimePause: return "no time, pause: one line, application told"
    case .noTimeContinue: return "no time, continue: one line, application told"
    case .followed: return "step back followed: one line"
    case .holdBegins: return "step back, hold begins: one line"
    case .holdEnds: return "the held time is reached: one line"
    case .stop: return "step back above the limit: one line, application told, stop"
    }
}

func clockTests(_ root: String) {
    let path = root + "/trials/t0_tempus_clock/clock.macos_applesilicon.scout"
    guard let text = try? String(contentsOfFile: path, encoding: .utf8) else {
        check(false, "cannot read " + path)
        return
    }
    var z: ClockChoices?, ck = ClockState.none, now: Int64 = 0, lines = 0
    for line in text.split(separator: "\n") {
        if line.hasPrefix("part ") || line.hasPrefix("exit=") { continue }
        if line.hasPrefix("clock_back ") {
            z = choices(line.dropFirst(11))
            ck = .none
            now = 0
            check(z != nil, "the choices of: \(line)")
        } else if line.hasPrefix("  reading "), let z {
            let reading = line.dropFirst(10).components(separatedBy: " -> ")[0]
            let t = clockTurn(ck, last: now, reading: Int64(reading), z)
            now = t.now
            ck = t.ck
            let accepts = ck == .none || ck == .noneTold ? "does not listen yet"
                : ck == .paused ? "closes accepted connections (role 4, clock_refused)"
                : ck == .stopped ? "closes accepted connections (role 5, clock_stopped)" : "accepts"
            same("  reading \(reading) -> time \(now); \(stateText(ck)); \(ck.ticks ? "ticks" : "no ticks"); \(accepts); does: "
                 + (t.again ? "read again: one line; then " : "") + sayText(t.say), String(line), "clock_turn")
            check((ck.closesWith == nil) == (accepts == "accepts" || accepts == "does not listen yet"), "closesWith of \(ck)")
            lines += 1
        } else if let colon = line.range(of: ": time "), let z1 = choices(line[..<colon.lowerBound]) {
            let nums = line[colon.upperBound...].components(separatedBy: " -> ")[0].components(separatedBy: ", reading ")
            let b = clockBack(last: Int64(nums[0])!, reading: Int64(nums[1])!, z1)
            let what = ["not earlier", "earlier, followed", "earlier, held", "earlier, the node stops"][b.act]
            same("\(line[..<colon.lowerBound]): time \(nums[0]), reading \(nums[1]) -> time \(b.now), \(what)", String(line), "clock_back")
            lines += 1
        } else {
            check(false, "a line of the clock trial this test does not read: \(line)")
        }
    }
    check(lines == 71, "the clock trial's recorded output has 71 case lines; read \(lines)")
}

// ---------------------------------------------------------------- configuration and boot refusals
func goodConfig() -> TempusConfig {
    let s = StoreConfig(capacity: 4, shuffleLength: 2, tickMs: 1000)
    let sentinelKey = Bytes(repeating: 7, count: 1568)
    return TempusConfig(role: .edge, listenAddress: "127.0.0.1", port: 24300, sentinels: [Sentinel(host: "127.0.0.1", port: 24310, key: sentinelKey)],
                        edge: StoreConfig(capacity: 4, shuffleLength: 3, tickMs: 1000), bridge: s, sentinel: s,
                        producerKid: Array("k1".utf8), producerKey: Bytes(repeating: 0, count: 2592), whitelist: [sentinelKey],
                        shuffleTimeoutMs: 2000, inflightMax: 4, clockSkewMs: 10000, clockBack: .follow, clockBackLimitS: nil,
                        clockFail: .pause, clockReadMs: 1000, joinRetryInitialMs: 200, joinRetryMaxMs: 800)
}

func refused(_ what: String, _ part: String, _ change: (inout TempusConfig) -> Void) {
    var c = goodConfig()
    change(&c)
    let why = c.refusal() ?? "(accepted)"
    check(why.contains(part), "\(what): wanted a refusal with \"\(part)\", got: \(why)")
}

func configTests() {
    check(goodConfig().refusal() == nil, "the good configuration: \(goodConfig().refusal() ?? "")")
    // the cases of tools/test_bees_tempus_conf.py that concern values (the file's syntax and the mode are not this extension's)
    refused("role bridge", "bridge needs mode tempus-trust") { $0.role = .bridge }
    refused("capacity 257", "tempus.edge.capacity: 257 is above 256 (bounds 1 to 256; never clamped)") { $0.edge.capacity = 257 }
    refused("shuffle length 5 of capacity 4", "tempus.edge.shuffle_length: 5 is above the capacity 4") { $0.edge.shuffleLength = 5 }
    refused("a producer key of 2591 bytes", "tempus.producer_key: the public key is not 2592 bytes") { $0.producerKey = Bytes(repeating: 0, count: 2591) }
    refused("a producer key of 32 bytes (tempus/1's)", "tempus.producer_key: the public key is not 2592 bytes") { $0.producerKey = Bytes(repeating: 0, count: 32) }
    refused("a whitelist entry of 1567 bytes", "tempus.whitelist: entry 1 is not an ML-KEM-1024 public key (1568 bytes)") {
        $0.whitelist.append(Bytes(repeating: 1, count: 1567))
    }
    refused("a sentinel with no key", "tempus.sentinels: the public key of \"127.0.0.1:24310\" is not 1568 bytes (a sentinel is an address and a key)") {
        $0.sentinels = [Sentinel(host: "127.0.0.1", port: 24310, key: [])]
    }
    refused("join maximum below the initial", "tempus.join_retry_max_ms: below join_retry_initial_ms") { $0.joinRetryMaxMs = 150 }
    refused("no sentinels, an edge", "tempus.sentinels: required unless the node is the first sentinel") { $0.sentinels = [] }
    var first = goodConfig()
    first.role = .sentinel
    first.sentinels = []
    check(first.refusal() == nil, "a first sentinel needs no sentinels: \(first.refusal() ?? "")")
    refused("stop with no limit", "tempus.clock_back_limit_s: required when clock_back is stop") { $0.clockBack = .stop }
    for back in [ClockBack.follow, .hold] {
        refused("a limit under \(back)", "remove clock_back_limit_s") { $0.clockBack = back; $0.clockBackLimitS = 30 }
        for fail in ClockFail.allCases {
            var c = goodConfig()
            c.clockBack = back
            c.clockFail = fail
            check(c.refusal() == nil, "\(back) with \(fail)")
        }
    }
    for limit in [0, 86400] {
        var c = goodConfig()
        c.clockBack = .stop
        c.clockBackLimitS = limit
        check(c.refusal() == nil, "stop with the limit \(limit)")
    }
    refused("a limit of -1", "tempus.clock_back_limit_s: -1 is below 0") { $0.clockBack = .stop; $0.clockBackLimitS = -1 }
    refused("a limit of 86401", "tempus.clock_back_limit_s: 86401 is above 86400") { $0.clockBack = .stop; $0.clockBackLimitS = 86401 }
    for ms in [100, 60000] {
        var c = goodConfig()
        c.clockReadMs = ms
        check(c.refusal() == nil, "clock_read_ms \(ms)")
    }
    refused("clock_read_ms 99", "tempus.clock_read_ms: 99 is below 100") { $0.clockReadMs = 99 }
    refused("clock_read_ms 60001", "tempus.clock_read_ms: 60001 is above 60000") { $0.clockReadMs = 60001 }
    // the other bounds of design section 11
    refused("port 0", "tempus.port: 0 is below 1") { $0.port = 0 }
    refused("shuffle_timeout_ms 99", "tempus.shuffle_timeout_ms: 99 is below 100") { $0.shuffleTimeoutMs = 99 }
    refused("shuffle_timeout_ms 60001", "tempus.shuffle_timeout_ms: 60001 is above 60000") { $0.shuffleTimeoutMs = 60001 }
    refused("inflight_max 0", "tempus.inflight_max: 0 is below 1") { $0.inflightMax = 0 }
    refused("inflight_max 65", "tempus.inflight_max: 65 is above 64") { $0.inflightMax = 65 }
    refused("clock_skew_ms 300001", "tempus.clock_skew_ms: 300001 is above 300000") { $0.clockSkewMs = 300001 }
    refused("clock_skew_ms -1", "tempus.clock_skew_ms: -1 is below 0") { $0.clockSkewMs = -1 }
    refused("join_retry_initial_ms 99", "tempus.join_retry_initial_ms: 99 is below 100") { $0.joinRetryInitialMs = 99 }
    refused("tick_ms 99", "tempus.bridge.tick_ms: 99 is below 100") { $0.bridge.tickMs = 99 }
    refused("tick_ms 3600001", "tempus.sentinel.tick_ms: 3600001 is above 3600000") { $0.sentinel.tickMs = 3600001 }
    refused("shuffle_length 65", "tempus.edge.shuffle_length: 65 is above 64") { $0.edge.capacity = 256; $0.edge.shuffleLength = 65 }
    refused("capacity 0", "tempus.sentinel.capacity: 0 is below 1") { $0.sentinel.capacity = 0 }
    refused("an empty kid", "tempus.producer_key: the kid is not 1 to 64 bytes") { $0.producerKid = [] }
    refused("17 sentinels", "1 to 16") { $0.sentinels = Array(repeating: Sentinel(host: "127.0.0.1", port: 1, key: Bytes(repeating: 7, count: 1568)), count: 17) }
    refused("a sentinel by name", "is not an IPv4 literal") { $0.sentinels = [Sentinel(host: "s.example", port: 1, key: Bytes(repeating: 7, count: 1568))] }
    refused("an IPv6 listen address", "tempus.listen_address") { $0.listenAddress = "::1" }

    // the boot refusals a node writes (trials/c4_tempus_boot shows the Silica node's): the line and the error
    func boot(_ what: String, _ want: String, sources: NodeSources? = nil, token: (typ: String, nbf: Int64, exp: Int64) = ("tempus_edge", 1000, 2000),
              sub: UInt8 = 32, _ change: (inout TempusConfig) -> Void = { _ in }) {
        var c = goodConfig()
        change(&c)
        let lines = Lines()
        do {
            let who = try fixtureIdentity(sub, typ: token.typ, nbf: token.nbf, exp: token.exp, addr: "127.0.0.1:24300")
            let idn = NodeIdentity(key: try fixtureIdentityKey(seed: fixtureSeed(32)), token: who.token, address: "127.0.0.1:24300")
            if let sources {
                _ = try TempusNode(config: c, identity: idn, sources: sources, lines: { lines.add($0) }, events: { _ in })
            } else {
                _ = try TempusNode(config: c, identity: idn, lines: { lines.add($0) }, events: { _ in })
            }
            check(want.isEmpty, "\(what): the node was made, wanted the refusal: \(want)")
        } catch let e as ConfigRefused {
            same(e.reason, want, what)
            same(lines.all.joined(separator: "|"), "tempus: boot refused: " + want, what + ", the line")
        } catch {
            check(false, "\(what): \(error)")
        }
    }
    boot("a good start", "")
    boot("capacity", "tempus.edge.capacity: 0 is below 1 (bounds 1 to 256; never clamped)") { $0.edge.capacity = 0 }
    boot("producer", "tempus.producer_key: the public key is not 2592 bytes") { $0.producerKey = [1, 2, 3] }
    boot("token of another type", "the node's token is for another peer type than the node's", token: ("tempus_sentinel", 1000, 2000))
    boot("token of another key", "the node's token names another key", sub: 64)
    let manual = NodeSources(clock: ManualClock(1500), timers: ManualTimers(), random: ListRandom([0]))
    boot("a test node on loopback", "", sources: manual)
    boot("a test node off loopback", "a node with a clock, timers or random numbers of its caller's on a listen address that is not loopback",
         sources: manual) { $0.listenAddress = "0.0.0.0" }
}

final class Lines: @unchecked Sendable {
    private let lock = NSLock()
    private var lines: [String] = []
    func add(_ s: String) {
        lock.lock()
        lines.append(s)
        lock.unlock()
    }
    var all: [String] {
        lock.lock()
        defer { lock.unlock() }
        return lines
    }
}

// ---------------------------------------------------------------- admission, against trials/t4_tempus_admission
func admissionTests(_ root: String) {
    let path = root + "/trials/t4_tempus_admission/dangerous_admit.macos_applesilicon.scout"
    var want: [String: String] = [:]
    for line in ((try? String(contentsOfFile: path, encoding: .utf8)) ?? "").split(separator: "\n") {
        if let r = line.range(of: ": ") { want[String(line[..<r.lowerBound])] = String(line[r.upperBound...]) }
    }
    check(want.count == 18, "the admission trial's recorded output has 18 cases; read \(want.count)")
    var seen = 0
    do {
        let producer = try fixtureProducer(0), other = try fixtureProducer(96)
        let node = try fixtureIdentityKey(seed: fixtureSeed(32)), otherKey = try fixtureIdentityKey(seed: fixtureSeed(96))
        let kid = Array("k1".utf8)
        func desc(_ token: Bytes, id: Bytes? = nil) -> Descriptor {
            Descriptor(id: id ?? sha512(node.pub), pub: node.pub, addr: "127.0.0.1:1", token: token)
        }
        func tok(_ typ: String = "tempus_edge", _ nbf: Int64 = 1000, _ exp: Int64 = 2000, kid k: String = "k1", by: ProducerKey? = nil,
                 sub: Bytes? = nil) throws -> Bytes {
            try makeTestToken(producer: by ?? producer, kid: k, sub: sub ?? node.pub, typ: typ, nbf: nbf, exp: exp)
        }
        // the node's verdict in the words of the trial: "admitted" or "refused: WHY"
        func verdict(_ d: Descriptor, now: Int64 = 1500, want w: PeerType? = .edge) -> String {
            let why = Admission.entry(d, kid: kid, producerKey: producer.pub, now: now, skew: 10, want: w)
            return why.isEmpty ? "admitted" : "refused: " + why
        }
        func said(_ label: String, _ got: String) {
            seen += 1
            same(got, want[label] ?? "(no such case in the trial)", "admission, " + label)
        }
        said("a good edge token", verdict(desc(try tok())))
        said("expired", verdict(desc(try tok("tempus_edge", 1000, 1400))))
        said("not valid yet", verdict(desc(try tok("tempus_edge", 1800, 2000))))
        said("expired, inside the skew", verdict(desc(try tok("tempus_edge", 1000, 1495))))
        said("not valid yet, inside the skew", verdict(desc(try tok("tempus_edge", 1505, 2000))))
        said("expired at exactly exp plus skew", verdict(desc(try tok("tempus_edge", 1000, 1490))))
        said("under another kid", verdict(desc(try tok(kid: "k0", by: other))))
        said("under another kid and expired too", verdict(desc(try tok("tempus_edge", 1000, 1400, kid: "k0", by: other))))
        said("signed by a key that is not the producer's", verdict(desc(try tok(by: other))))
        said("sub is another key", verdict(desc(try tok(sub: otherKey.pub))))
        said("a bridge token where an edge is wanted", verdict(desc(try tok("tempus_bridge"))))
        said("a bridge token where a bridge is wanted", verdict(desc(try tok("tempus_bridge")), want: .bridge))
        said("id is not the hash of pub", verdict(desc(try tok(), id: sha512(otherKey.pub))))
        var changed = try tok()
        // nbf 1000 becomes 1001 after the signature was made: the atom nbf, the tag 98 and four bytes
        let nbfAt = (0..<(changed.count - 3)).first { Array(changed[$0..<($0 + 3)]) == Array("nbf".utf8) }!
        changed[nbfAt + 7] ^= 1
        said("payload changed after signing", verdict(desc(changed)))
        var resigned = try tok()
        resigned[70] ^= 1                    // a byte of the signature
        said("signature changed after signing", verdict(desc(resigned)))
        // the producer's own key, but not the context "tempus/2 token": no context, and another one
        let payload = try tokenPayload(kid: kid, sub: node.pub, typ: "tempus_edge", nbf: 1000, exp: 2000)
        said("signed by the producer without the context", verdict(desc(try producer.sign(payload, context: nil) + payload)))
        said("signed by the producer with another context", verdict(desc(try producer.sign(payload, context: Array("tempus/1 token".utf8)) + payload)))
        said("token cut short", verdict(desc(Array(try tok().dropLast(3)))))
        check(seen == 18, "the trial's 18 cases are judged here; judged \(seen)")
        // the whitelist rule, both sides (rulings OQ-3, NQ-4), with the connection actor's texts
        same(Admission.whitelist(typ: "tempus_edge", listed: false), "", "an edge that is not listed")
        same(Admission.whitelist(typ: "tempus_sentinel", listed: true), "", "a listed sentinel")
        same(Admission.whitelist(typ: "tempus_bridge", listed: false),
             "a tempus_bridge or tempus_sentinel token with a peer id that is not in the tempus whitelist", "a bridge that is not listed")
        same(Admission.whitelist(typ: "tempus_edge", listed: true),
             "a peer id of the tempus whitelist with a token whose typ is not tempus_bridge or tempus_sentinel", "a listed edge")
    } catch {
        check(false, "admission tests: \(error)")
    }
}

// ---------------------------------------------------------------- the atoms a node holds
func atomTests(_ root: String) {
    var union = Set<String>()
    for path in ["/src/tempus/bees_tempus.atoms", "/src/trust/bees_trust.atoms"] {
        guard let text = try? String(contentsOfFile: root + path, encoding: .utf8) else {
            check(false, "the atoms file \(path) cannot be read")
            return
        }
        for line in text.split(separator: "\n") {
            let name = line.trimmingCharacters(in: .whitespaces)
            if !name.isEmpty && !name.hasPrefix("#") { union.insert(name) }
        }
    }
    same("missing: \(union.subtracting(knownAtoms).sorted()) extra: \(knownAtoms.subtracting(union).sorted())", "missing: [] extra: []",
         "knownAtoms is the union of src/tempus/bees_tempus.atoms and src/trust/bees_trust.atoms")
    // the node's word for a frame, as a Silica node says it (the three frames were sent to a Silica node on 2026-11-23)
    func word(_ t: Term) -> String { (try? etfEncode(t)).map { bodyKind($0).why } ?? "not encoded" }
    same(word(.map(["t": .atom("truncated")])), "unknown kind", "a frame whose t is an atom of the rejection list")
    same(word(.map(["t": .atom("server_not_pinned")])), "unknown kind", "a frame whose t is an atom of TRUST's results")
    same(word(.map(["t": .atom("tick")])), "unknown_atom", "a frame whose t is an atom no production node holds")
    same(word(.map(["t": .atom("sample"), "store": .atom("no_such_atom"), "n": .int(1)])), "unknown_atom", "a value that is an atom no node holds")
}

// ---------------------------------------------------------------- the structure check, frame by frame
/// The walk every frame goes through before its kind is looked at (bees_trust_frame@check, as structure_reason of the
/// Python extension copies it). The bodies are literal bytes, the same in the four extensions' node tests; each
/// verdict is the one the Python extension's structure_reason gives for the same bytes.
func walkTests() {
    func kind(_ hex: String) -> String {
        guard let b = unhex(hex) else { return "not hex" }
        let k = bodyKind(b)
        return k.kind ?? "refused: " + k.why
    }
    // #{t => call | cast, args => [{1, 1.5}]}: a tuple and a float pass the walk; the node then refuses the request
    same(kind("837400000002770174770463616c6c7704617267736c0000000168026101463ff80000000000006a"), "call", "a call whose args hold a tuple and a float")
    same(kind("8374000000027701747704636173747704617267736c0000000168026101463ff80000000000006a"), "cast", "a cast whose args hold a tuple and a float")
    // #{t => call, args => [{nosuch}]}
    same(kind("837400000002770174770463616c6c7704617267736c00000001680177066e6f737563686a"), "refused: unknown_atom", "an atom no node holds, inside a tuple")
    // #{t => call, args => [Pid]}
    same(kind("837400000002770174770463616c6c7704617267736c0000000158770d6e6f6e6f6465406e6f686f73740000000000000000000000006a"),
         "refused: unsupported", "a pid")
    // #{t => call, args => [1 | 2]}
    same(kind("837400000002770174770463616c6c7704617267736c0000000161016102"), "refused: bad_tag", "an improper list")
    // #{t => [[[[[[1]]]]]]}: the integer is nested 7 deep
    same(kind("8374000000017701746c000000016c000000016c000000016c000000016c000000016c0000000161016a6a6a6a6a6a"), "refused: too_deep", "nesting 7")
    same(kind("837400000001770174770474696d65"), "refused: unknown_atom", "a t that names an atom no node holds")
    same(kind("837400000001770174770a7a7a7a7a7a7a7a7a7a"), "refused: truncated", "an atom that runs past the body")
    // #{t => sample, store => tempus_edge, n => 2.0}: it passes the walk and is a sample; its decoder reads tempus/2's
    // subset only and refuses the float as bad_tag, the word the node then writes (as the Python node does)
    let sampleFloat = unhex("837400000003770174770673616d706c65770573746f7265770b74656d7075735f6564676577016e464000000000000000") ?? []
    same(structureReason(sampleFloat), "", "a sample whose n is a float passes the walk")
    same(kind("837400000003770174770673616d706c65770573746f7265770b74656d7075735f6564676577016e464000000000000000"), "sample", "a sample whose n is a float")
    var said = "read"
    do { _ = try readBody(sampleFloat, shuffleLength: 3) } catch { said = "\(error)" }
    same(said, "bad_tag", "the sample decoder's word for a float")
}

// ---------------------------------------------------------------- three nodes of this library as one network
/// What each node of the network below was told of its views: every identity seen per store, and whether every view
/// was sound (within its capacity, no peer twice, never the node itself).
final class Seen: @unchecked Sendable {
    private let lock = NSLock()
    private var ids: [[PeerType: Set<Bytes>]] = [[:], [:], [:]]
    private var sound = true

    func view(_ k: Int, _ store: PeerType, _ entries: [ViewEntry<Descriptor>], me: Bytes, capacity: Int) {
        lock.lock()
        ids[k][store, default: []].formUnion(entries.map(\.id))
        if entries.count > capacity || Set(entries.map(\.id)).count != entries.count || entries.contains(where: { $0.id == me }) { sound = false }
        lock.unlock()
    }

    func has(_ k: Int, _ store: PeerType, _ id: Bytes) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        return ids[k][store]?.contains(id) ?? false
    }

    var allSound: Bool {
        lock.lock()
        defer { lock.unlock() }
        return sound
    }
}

/// A sentinel and two edges of this library in one process, over PQNoise sessions (tempus/2) on 127.0.0.1, with the machine's clock,
/// real timers and the system's random source: the edges are given the sentinel's address and public key only, and each must come to
/// hold the other. Tokens are valid from 1000 to 4000000000. The ports are ones the system had free.
func networkTests() {
    do {
        let far: Int64 = 4_000_000_000
        let producer = try fixtureProducer(0)
        let probe = try fixtureIdentity(96, typ: "tempus_edge", nbf: 1000, exp: far, addr: "127.0.0.1:1")
        let ports = try (0..<3).map { _ -> Int in
            let l = try Listener(identity: probe, verifier: Verifier(producerPub: producer.pub, kid: Array("k1".utf8), clock: { 1500 }, skew: 10),
                                 timeout: 1.0) { _ in .close }
            defer { l.start().stop() }
            return l.port
        }
        let firsts: [UInt8] = [128, 32, 64]
        let ids = try (0..<3).map { k in
            try fixtureIdentity(firsts[k], typ: k == 0 ? "tempus_sentinel" : "tempus_edge", nbf: 1000, exp: far, addr: "127.0.0.1:\(ports[k])")
        }
        let store = StoreConfig(capacity: 4, shuffleLength: 3, tickMs: 150)
        let seen = Seen()
        var nodes: [TempusNode] = []
        for k in 0..<3 {
            let config = TempusConfig(role: k == 0 ? .sentinel : .edge, listenAddress: "127.0.0.1", port: ports[k],
                                      sentinels: k == 0 ? [] : [Sentinel(host: "127.0.0.1", port: ports[0], key: ids[0].pub)],
                                      edge: store, bridge: store, sentinel: store,
                                      producerKid: Array("k1".utf8), producerKey: producer.pub, whitelist: [ids[0].pub],
                                      shuffleTimeoutMs: 3000, inflightMax: 8, clockSkewMs: 10000, clockBack: .follow, clockBackLimitS: nil,
                                      clockFail: .continue, clockReadMs: 1000, joinRetryInitialMs: 200, joinRetryMaxMs: 800)
            let idn = NodeIdentity(key: ids[k].key, token: ids[k].token, address: "127.0.0.1:\(ports[k])")
            let me = ids[k].peerId
            let node = try TempusNode(config: config, identity: idn, lines: { _ in }, events: { event in
                if case .view(let st, let entries) = event { seen.view(k, st, entries, me: me, capacity: 4) }
            })
            node.start()
            nodes.append(node)
        }
        let id = ids.map(\.peerId)
        func complete() -> Bool {
            seen.has(1, .edge, id[2]) && seen.has(2, .edge, id[1]) && seen.has(1, .sentinel, id[0]) && seen.has(2, .sentinel, id[0])
                && seen.has(0, .edge, id[1]) && seen.has(0, .edge, id[2])
        }
        let until = Date().addingTimeInterval(20)
        while !complete() && Date() < until { usleep(50_000) }
        check(complete(), "network: two edges that know only the sentinel's address come to hold each other, and the sentinel both")
        check(seen.allSound, "network: every view is within its capacity, holds no peer twice and never the node itself")
        for n in nodes { n.stop() }
    } catch {
        check(false, "network tests: \(error)")
    }
}

// ---------------------------------------------------------------- calls (T9: rulings NQ-24 to NQ-29 of 2026-11-30)
/// A call frame whose one argument holds an integer nested `depth` deep in the whole frame (the frame's map is 0).
func nestedCall(_ depth: Int, kind: String = "call", m: String = "m", f: String = "f") -> Bytes {
    var t = Term.int(1000)                  // not a byte: a list of it is no string ext
    for _ in 0..<max(depth - 2, 0) { t = .list([t]) }
    return (try? callFrame(kind: kind, reqId: [1], module: m, function: f, terms: [t])) ?? []
}

/// The nesting limit of call, cast and result frames (NQ-28), bees_tempus_frame@kind_at and why_refused_at.
func depthTests() {
    func k(_ b: Bytes, _ d: Int) -> String { let r = kindAt(b, depth: d); return r.kind ?? "refused: " + r.why }
    same(k(nestedCall(6), 6), "call", "a call nested 6 under the limit 6")
    same(k(nestedCall(7), 6), "refused: too_deep", "a call nested 7 under the limit 6")
    same(k(nestedCall(7), 12), "call", "a call nested 7 under the limit 12")
    same(k(nestedCall(12), 12), "call", "a call nested 12 under the limit 12")
    same(k(nestedCall(13), 12), "refused: too_deep", "a call nested 13 under the limit 12")
    same(k(nestedCall(4, kind: "cast"), 3), "refused: too_deep", "a cast nested 4 under the limit 3")
    same(k(nestedCall(3, kind: "cast"), 3), "cast", "a cast nested 3 under the limit 3")
    same(k(nestedCall(41), 40), "refused: too_deep", "a call nested 41 under the limit 40")
    // the connection's reading takes TRUST's frames up to the ceiling, tempus/2's frames at 6
    same(bodyKind(nestedCall(40)).kind ?? "refused", "call", "the connection passes a call nested 40")
    let deepSample = (try? etfEncode(.map(["t": .atom("sample"), "store": .atom("tempus_edge"),
                                           "n": .list([.list([.list([.list([.list([.list([.int(1)])])])])])])]))) ?? []
    same(k(deepSample, 128), "refused: too_deep", "a sample nested 7 stays refused under any limit")
    same(bodyKind(deepSample).why, "too_deep", "the connection's word for a sample nested 7")
    // a result is held to the limit as a call is (the caller's reading of its answer)
    let deepResult = (try? resultFrame(reqId: [1], value: .list([.list([.list([.list([.list([.list([.int(1000)])])])])])]))) ?? []
    same(k(deepResult, 6), "refused: too_deep", "a result nested 7 under the limit 6")
    same(k(deepResult, 7), "result", "a result nested 7 under the limit 7")
}

/// TRUST's request check (bees_trust_frame@parse_req), its words in its order, and the forbidden guard.
func requestTests() {
    func what(_ m: [String: Term]) -> String {
        guard let b = try? etfEncode(.map(m), profile: .trust) else { return "not encoded" }
        let r = parseRequest(b, depth: 6)
        return r.what.isEmpty ? "request " + r.mfa : r.what
    }
    let good: [String: Term] = ["t": .atom("call"), "ver": .int(1), "req_id": .binary([1]), "m": .atom("erlang"),
                                "f": .atom("ok"), "a": .int(1), "args": .list([.int(1)]), "opts": .map([:])]
    func with(_ k: String, _ v: Term?) -> [String: Term] { var m = good; m[k] = v; return m }
    same(what(good), "request erlang:ok/1", "a good call")
    same(what(with("t", .atom("cast"))), "request erlang:ok/1", "a good cast")
    same(what(with("opts", nil)), "request erlang:ok/1", "a call with no opts")
    same(what(with("t", .atom("result"))), "t is not call or cast, or ver is not 1", "t result")
    same(what(with("ver", .int(2))), "t is not call or cast, or ver is not 1", "ver 2")
    same(what(with("ver", nil)), "t is not call or cast, or ver is not 1", "no ver")
    same(what(with("req_id", .binary([]))), "req_id missing or not 1 to 16 bytes", "an empty req_id")
    same(what(with("req_id", .binary(Bytes(repeating: 1, count: 17)))), "req_id missing or not 1 to 16 bytes", "a req_id of 17 bytes")
    same(what(with("m", .binary([1]))), "m or f is not an atom", "m a binary")
    same(what(with("a", .int(256))), "a is not an arity", "a 256")
    same(what(with("a", nil)), "a is not an arity", "no a")
    same(what(with("a", .int(2))), "args is not a list of a elements", "a 2 with one argument")
    same(what(with("args", .int(1))), "args is not a list of a elements", "args no list")
    same(what(with("opts", .list([]))), "opts is not a map", "opts a list")
    same(parseRequest(nestedCall(7), depth: 6).what, "too_deep", "the walk comes first")
    check(forbidden("erlang", "apply") && forbidden("os", "cmd") && forbidden("bees_x", "f") && forbidden("tempus_y", "g")
          && forbidden("trpc", "call") && !forbidden("erlang", "ok") && !forbidden("demo", "echo"), "the forbidden guard")
    let spec = PermissionSpec.list([ModulePermission(module: "demo", functions: [FunctionArity("echo", 1)]),
                                    ModulePermission(module: "all", functions: nil)])
    check(spec.permits("demo", "echo", 1) && !spec.permits("demo", "echo", 2) && spec.permits("all", "x", 9)
          && !PermissionSpec.nothing.permits("demo", "echo", 1) && PermissionSpec.anything.permits("a", "b", 0), "the spec")
}

func callConfigTests() {
    refused("an edge spec on a sentinel", "tempus.edge_spec: on a sentinel only none: a sentinel serves no call (ruling NQ-27)") {
        $0.role = .sentinel; $0.edgeSpec = .anything; $0.termDepthMax = 6
    }
    refused("a bridge spec on a tempus node",
            "tempus.bridge_spec: on a tempus node (role edge) only none: a bridge or a sentinel calls nothing on a tempus node (ruling NQ-26)") {
        $0.bridgeSpec = .anything; $0.termDepthMax = 6
    }
    refused("a sentinel spec on a tempus node", "tempus.sentinel_spec: on a tempus node (role edge) only none") {
        $0.sentinelSpec = .anything; $0.termDepthMax = 6
    }
    refused("a spec with no term_depth_max",
            "tempus.term_depth_max: required when the node serves calls (edge_spec, bridge_spec or sentinel_spec is not none; no default)") {
        $0.edgeSpec = .anything
    }
    refused("term_depth_max 0", "tempus.term_depth_max: 0 is below 1 (bounds 1 to 128; never clamped)") { $0.termDepthMax = 0 }
    refused("term_depth_max 129", "tempus.term_depth_max: 129 is above 128 (bounds 1 to 128; never clamped)") { $0.termDepthMax = 129 }
    var c = goodConfig()
    c.edgeSpec = .anything
    c.termDepthMax = 128
    check(c.refusal() == nil, "an edge spec with term_depth_max 128 on a tempus node")
    check(goodConfig().depth == 6, "no term_depth_max: the limit is 6")
    // the serving start's refusals, before the configuration's (tempus_node_serve)
    let lim = ServeLimits(scoreLimit: 3, tableSize: 4, rate: 10, rateIntervalMs: 1000, inflightPerPeer: 2, inflightTotal: 4, callTimeoutMs: 500)
    func serve(_ what: String, _ want: String, limits: ServeLimits = lim, role: PeerType = .edge, fns: [ExportedFunction] = []) {
        var c = goodConfig()
        c.role = role
        if role == .sentinel { c.sentinels = [] }
        let lines = Lines()
        do {
            let me = try fixtureIdentity(32, typ: role.rawValue, nbf: 1000, exp: 2000, addr: "127.0.0.1:24300")
            let idn = NodeIdentity(key: me.key, token: me.token, address: "127.0.0.1:24300")
            _ = try TempusNode(config: c, identity: idn, serving: Serving(limits: limits, functions: fns, requests: { _ in }),
                               lines: { lines.add($0) }, events: { _ in })
            check(want.isEmpty, "\(what): the node was made, wanted: \(want)")
        } catch let e as ConfigRefused {
            same(e.reason, want, what)
            same(lines.all.joined(separator: "|"), "serve: boot refused: " + want, what + ", the line")
        } catch {
            check(false, "\(what): \(error)")
        }
    }
    serve("a good serving start", "")
    var l = lim
    l.tableSize = 0
    serve("table_size 0", "table_size is not 1 to 4096", limits: l)
    l = lim
    l.callTimeoutMs = 3600001
    serve("call_timeout_ms 3600001", "call_timeout_ms is not 1 to 3600000", limits: l)
    serve("a serving sentinel", "the TEMPUS identity's type is not edge", role: .sentinel)
    let echo = ExportedFunction(module: "demo", function: "echo", arity: 1, check: { _ in nil }, run: { $0[0] })
    serve("a function twice", "demo:echo/1 listed twice", fns: [echo, echo])
}

/// The per-peer table and the order of its checks (bees_tempus_bridge.silica, tbr), line by line.
func tableTests() {
    let atoms = knownAtomBytes.union(["demo", "echo", "nope", "apply"].map { Bytes($0.utf8) })
    let echo = ExportedFunction(module: "demo", function: "echo", arity: 1,
                                check: { if case .int = $0[0] { return nil } else { return "bad_variant" } }, run: { $0[0] })
    let spec = PermissionSpec.list([ModulePermission(module: "demo", functions: nil)])
    let lim = ServeLimits(scoreLimit: 2, tableSize: 2, rate: 3, rateIntervalMs: 1_000_000, inflightPerPeer: 1, inflightTotal: 2, callTimeoutMs: 500)
    var t = ServeTable(limits: lim)
    let a = Bytes(repeating: 0xaa, count: 64), b = Bytes(repeating: 0xbb, count: 64), c = Bytes(repeating: 0xcc, count: 64)
    let pa = "aaaaaaaaaaaaaaaa", pb = "bbbbbbbbbbbbbbbb", pc = "cccccccccccccccc"
    var lines: [String] = []
    func call(_ id: Bytes, _ m: String, _ f: String, _ args: [Term], exp: Int64 = 2000, now: Int64 = 1500, cid: Int = 1,
              permits: PermissionSpec = spec) -> String {
        let body = (try? callFrame(reqId: [7], module: m, function: f, terms: args)) ?? []
        let v = t.request(body, peerId: id, exp: exp, now: now, ms: 0, cid: cid, atoms: atoms, depth: 6,
                          permits: { permits.permits($0, $1, $2) }, functions: [echo]) { lines.append($0) }
        if case .admitted(_, let slot, let got) = v { return "admitted \(slot) \(got.count)" }
        return "refused"
    }
    func said(_ want: [String], _ what: String) {
        same(lines.joined(separator: " | "), want.joined(separator: " | "), what)
        lines = []
    }
    same(call(a, "demo", "echo", [.int(5)]), "admitted 0 1", "a good call")
    said(["[tempus audit] bridge_admitted peer=\(pa) call demo:echo/1 a1"], "a good call, its line")
    _ = call(a, "demo", "echo", [.int(5)], cid: 2)
    said(["[tempus audit] bridge_inflight peer=\(pa) the peer's requests in flight are at their bound a2",
          "[tempus audit] bridge_score peer=\(pa) raised to 1 by bridge_inflight a2"], "the peer's in-flight bound")
    t.outcome(peerId: a, how: 0, answered: true, cid: 1) { lines.append($0) }
    said(["[tempus audit] bridge_done peer=\(pa) answered a1", "[tempus audit] bridge_score peer=\(pa) lowered to 0 a1"], "the outcome")
    _ = call(a, "erlang", "apply", [.int(1)], cid: 3)
    said(["[tempus audit] forbidden_mfa peer=\(pa) erlang:apply/1 a3", "[tempus audit] bridge_score peer=\(pa) raised to 1 by forbidden_mfa a3"],
         "the forbidden guard")
    _ = call(b, "demo", "echo", [.int(1)], cid: 4, permits: .nothing)
    said(["[tempus audit] permission_denied peer=\(pb) demo:echo/1 a4", "[tempus audit] bridge_score peer=\(pb) raised to 1 by permission_denied a4"],
         "the spec")
    _ = call(b, "demo", "nope", [], cid: 5)
    said(["[tempus audit] permission_denied peer=\(pb) demo:nope/0 is not in the program a5",
          "[tempus audit] bridge_score peer=\(pb) raised to 2 by permission_denied a5"], "not in the program")
    _ = call(b, "demo", "echo", [.atom("demo")], cid: 6)
    said(["[tempus audit] protocol_error peer=\(pb) demo:echo/1: args refused bad_variant a6",
          "[tempus audit] bridge_score peer=\(pb) raised to 3 by protocol_error a6"], "the arguments' types")
    _ = call(b, "demo", "echo", [.int(1)], cid: 7)
    said(["[tempus audit] bridge_refused peer=\(pb) score 3 is above the limit 2 a7"], "the score above the limit")
    _ = call(a, "demo", "echo", [.int(1)], cid: 8)
    said(["[tempus audit] bridge_admitted peer=\(pa) call demo:echo/1 a8"], "the third request of a")
    t.outcome(peerId: a, how: 1, answered: false, cid: 8) { lines.append($0) }
    said(["[tempus audit] user_code_error peer=\(pa) the function failed a8", "[tempus audit] bridge_score peer=\(pa) raised to 2 a8"],
         "a failed function")
    _ = call(a, "demo", "echo", [.int(1)], cid: 9)
    said(["[tempus audit] bridge_rate peer=\(pa) more than 3 requests in 1000000 ms a9",
          "[tempus audit] bridge_score peer=\(pa) raised to 3 by bridge_rate a9"], "the rate")
    // the table is full (a and b, both exp 2000): a new peer drops the entry whose token expires first, the first of equals
    _ = call(c, "demo", "echo", [.int(1)], exp: 3000, cid: 10)
    said(["[tempus audit] bridge_table_full peer=\(pa) dropped: its token expires first a10",
          "[tempus audit] bridge_admitted peer=\(pc) call demo:echo/1 a10"], "the table full")
    t.outcome(peerId: c, how: 2, answered: false, cid: 10) { lines.append($0) }
    said(["[tempus audit] timeout peer=\(pc) the call took longer than call_timeout_ms a10",
          "[tempus audit] bridge_score peer=\(pc) raised to 1 a10"], "the call timeout")
    t.connRefused(event: "entry_refused", peerId: c, exp: 3000, now: 1500, ms: 0, cid: 11) { lines.append($0) }
    said(["[tempus audit] bridge_score peer=\(pc) raised to 2 by entry_refused a11"], "a connection's refusal of a held peer")
    t.connRefused(event: "admission_refused", peerId: a, exp: nil, now: 1500, ms: 0, cid: 12) { lines.append($0) }
    said([], "an unverified peer the table does not hold gets no entry")
    t.connRefused(event: "admission_refused", peerId: a, exp: nil, now: 2500, ms: 0, cid: 13) { lines.append($0) }
    said(["[tempus audit] bridge_forgot peer=\(pb) its token has expired a13"], "an expired entry leaves")
}

final class Outcomes: @unchecked Sendable {
    private let lock = NSLock()
    private var list: [CallOutcome] = []
    private let sem = DispatchSemaphore(value: 0)
    func add(_ o: CallOutcome) {
        lock.lock()
        list.append(o)
        lock.unlock()
        sem.signal()
    }
    func next(_ seconds: Double = 10) -> CallOutcome? {
        guard sem.wait(timeout: .now() + seconds) == .success else { return nil }
        lock.lock()
        defer { lock.unlock() }
        return list.removeFirst()
    }
}

/// Three tempus nodes of this library over PQNoise sessions (tempus/2) on 127.0.0.1: B serves demo:echo/1 and demo:fail/0, N
/// serves nothing, A calls both (rulings NQ-24 and NQ-25). The sentinel they name does not exist (their joins fail,
/// which does not touch a call).
func callNetworkTests() {
    do {
        let far: Int64 = 4_000_000_000
        let producer = try fixtureProducer(0)
        let probe = try fixtureIdentity(96, typ: "tempus_edge", nbf: 1000, exp: far, addr: "127.0.0.1:1")
        let ports = try (0..<4).map { _ -> Int in
            let l = try Listener(identity: probe, verifier: Verifier(producerPub: producer.pub, kid: Array("k1".utf8), clock: { 1500 }, skew: 10),
                                 timeout: 1.0) { _ in .close }
            defer { l.start().stop() }
            return l.port
        }
        let firsts: [UInt8] = [32, 64, 160]          // A, B, N
        let ids = try (0..<3).map { k in try fixtureIdentity(firsts[k], typ: "tempus_edge", nbf: 1000, exp: far, addr: "127.0.0.1:\(ports[k])") }
        let store = StoreConfig(capacity: 4, shuffleLength: 3, tickMs: 3_600_000)
        let logs = [Lines(), Lines(), Lines()]
        let echo = ExportedFunction(module: "demo", function: "echo", arity: 1, check: { _ in nil }, run: { $0[0] })
        struct Failed: Error {}
        let fail = ExportedFunction(module: "demo", function: "fail", arity: 0, check: { _ in nil }, run: { _ in throw Failed() })
        let lim = ServeLimits(scoreLimit: 10, tableSize: 16, rate: 100, rateIntervalMs: 1000, inflightPerPeer: 4, inflightTotal: 8, callTimeoutMs: 2000)
        var nodes: [TempusNode] = []
        for k in 0..<3 {
            let config = TempusConfig(role: .edge, listenAddress: "127.0.0.1", port: ports[k], sentinels: [Sentinel(host: "127.0.0.1", port: ports[3], key: probe.pub)],
                                      edge: store, bridge: store, sentinel: store, producerKid: Array("k1".utf8), producerKey: producer.pub,
                                      whitelist: [probe.pub], shuffleTimeoutMs: 4000, inflightMax: 8, clockSkewMs: 10000, clockBack: .follow,
                                      clockBackLimitS: nil, clockFail: .continue, clockReadMs: 1000, joinRetryInitialMs: 60000,
                                      joinRetryMaxMs: 60000, edgeSpec: k == 1 ? .list([ModulePermission(module: "demo", functions: nil)]) : .nothing,
                                      termDepthMax: k == 1 ? 12 : nil, programAtoms: ["demo", "echo", "fail"])
            let idn = NodeIdentity(key: ids[k].key, token: ids[k].token, address: "127.0.0.1:\(ports[k])")
            let log = logs[k]
            let node: TempusNode
            if k == 1 {
                node = try TempusNode(config: config, identity: idn, serving: Serving(limits: lim, functions: [echo, fail], requests: { $0.run() }),
                                      lines: { log.add($0) }, events: { _ in })
            } else {
                node = try TempusNode(config: config, identity: idn, lines: { log.add($0) }, events: { _ in })
            }
            node.start()
            nodes.append(node)
        }
        let a = nodes[0], got = Outcomes()
        let b = try ids[1].descriptor(), n = try ids[2].descriptor()
        func has(_ k: Int, _ part: String) -> Bool { logs[k].all.contains { $0.contains(part) } }
        usleep(300_000)                                 // the first clock readings
        a.call(store: .edge, callee: b, request: try callFrame(reqId: [1], module: "demo", function: "echo", terms: [.tuple([.int(7), .float(1.5)])])) { got.add($0) }
        if case .result(let body)? = got.next(), case .other("result", let f)? = try? readAny(body) {
            check(f["value"] == .tuple([.int(7), .float(1.5)]) && f["req_id"] == .binary([1]), "call: the result carries the value and the req_id")
        } else {
            check(false, "call: a result from the serving node")
        }
        check(has(1, "bridge_admitted peer=") && has(1, "call demo:echo/1") && has(1, "bridge_done peer="), "call: the serving node's lines")
        check(has(0, "call: \(hex(Array(b.id.prefix(4)))) answered d"), "call: the caller's line")
        a.call(store: .edge, callee: b, request: try callFrame(kind: "cast", reqId: [2], module: "demo", function: "echo", terms: [.int(1)])) { got.add($0) }
        if case .closed(_, let removed)? = got.next() { check(!removed, "cast: closed, the callee stays") } else { check(false, "cast: closed") }
        a.call(store: .edge, callee: b, request: try callFrame(reqId: [3], module: "demo", function: "fail", terms: [])) { got.add($0) }
        if case .closed(_, let removed)? = got.next() { check(!removed, "a failed function: closed, the callee stays") } else { check(false, "a failed function: closed") }
        check(has(1, "user_code_error peer=") && has(1, "the function failed"), "a failed function: the serving node's line")
        a.call(store: .edge, callee: b, request: nestedCall(13, m: "demo", f: "echo")) { got.add($0) }
        _ = got.next()
        check(has(1, "not a request: too_deep") && has(1, "raised to"), "a call nested 13 at a node whose limit is 12: refused and scored")
        a.call(store: .edge, callee: n, request: try callFrame(reqId: [4], module: "m", function: "f", terms: [.int(2), .int(40)])) { got.add($0) }
        if case .closed(_, let removed)? = got.next() { check(!removed, "a node that serves no call: closed, it stays") } else { check(false, "unserved: closed") }
        check(has(2, "] permission_denied peer=\(hex(Array(ids[0].peerId.prefix(8)))) m:f/2 a"), "a node that serves no call: permission_denied m:f/2")
        check(!has(2, "request_refused"), "the old words are gone")
        a.call(store: .sentinel, callee: b, request: []) { got.add($0) }
        same("\(got.next().map { "\($0)" } ?? "none")", "\(CallOutcome.closed(why: "a call goes to a tempus node or a bridge", removed: false))", "no call to a sentinel")
        nodes[1].stop()
        usleep(200_000)
        a.call(store: .edge, callee: b, request: try callFrame(reqId: [5], module: "demo", function: "echo", terms: [.int(1)])) { got.add($0) }
        if case .closed(_, let removed)? = got.next() { check(removed, "a callee that cannot be dialed is removed") } else { check(false, "lost: closed") }
        check(has(0, "is removed from the tempus_edge store"), "lost: the caller's line")
        for x in nodes { x.stop() }
    } catch {
        check(false, "call network tests: \(error)")
    }
}

// ---------------------------------------------------------------- who called: ServedRequest.peerId and peerType
/// The requests a serving node's application was handed, in order.
final class Handed: @unchecked Sendable {
    private let lock = NSLock()
    private var list: [ServedRequest] = []
    func add(_ r: ServedRequest) {
        lock.lock()
        list.append(r)
        lock.unlock()
    }
    var all: [ServedRequest] {
        lock.lock()
        defer { lock.unlock() }
        return list
    }
}

/// TEST ONLY: dial 127.0.0.1:port to the key `key` as `who`, and send an advert whose id is `claimed` (with `who`'s own
/// pub, token and address), then the request frame `request`, as no library would (the test support's dial). The words
/// of how it ended: "closed" when the node closed with nothing more than its own advert, else what was read.
func forgedAdvert(port: Int, key: Bytes, who: Identity, claimed: Bytes, request: Bytes) -> String {
    guard let d = try? who.descriptor(), let ad = try? advert(Descriptor(id: claimed, pub: d.pub, addr: d.addr, token: d.token)),
          let producer = try? fixtureProducer(0) else { return "not encoded" }
    var fault = DialFault()
    fault.advert = ad
    let v = Verifier(producerPub: producer.pub, kid: Array("k1".utf8), clock: { Int64(Date().timeIntervalSince1970) }, skew: 10)
    let out = hostileDial("127.0.0.1:\(port)", key: key, identity: who, verifier: v, request: request, fault: fault)
    if out.what == "reply" { return "a frame: " + (out.frame?.kind ?? "unreadable") }
    return out.advert == nil ? "no advert from the node: \(out.line)" : out.what
}

/// Node B of this library serves demo:echo/1 and hands every admitted request to its application, which keeps it and
/// answers run(); the tempus nodes A and C call it (the sentinel they name does not exist). Each ServedRequest carries
/// the admitted caller's peer id (SHA-512 of the key it proved in the handshake) and its token's type. A peer whose advert claims
/// another peer's id is refused at admission and never reaches the application.
func servedPeerTests() {
    do {
        let far: Int64 = 4_000_000_000
        let producer = try fixtureProducer(0)
        let probe = try fixtureIdentity(96, typ: "tempus_edge", nbf: 1000, exp: far, addr: "127.0.0.1:1")
        let ports = try (0..<4).map { _ -> Int in
            let l = try Listener(identity: probe, verifier: Verifier(producerPub: producer.pub, kid: Array("k1".utf8), clock: { 1500 }, skew: 10),
                                 timeout: 1.0) { _ in .close }
            defer { l.start().stop() }
            return l.port
        }
        let firsts: [UInt8] = [32, 64, 160]          // A, B, C
        let ids = try (0..<3).map { k in try fixtureIdentity(firsts[k], typ: "tempus_edge", nbf: 1000, exp: far, addr: "127.0.0.1:\(ports[k])") }
        let store = StoreConfig(capacity: 4, shuffleLength: 3, tickMs: 3_600_000)
        let logB = Lines(), handed = Handed()
        let echo = ExportedFunction(module: "demo", function: "echo", arity: 1, check: { _ in nil }, run: { $0[0] })
        let lim = ServeLimits(scoreLimit: 10, tableSize: 16, rate: 100, rateIntervalMs: 1000, inflightPerPeer: 4, inflightTotal: 8, callTimeoutMs: 2000)
        var nodes: [TempusNode] = []
        for k in 0..<3 {
            let config = TempusConfig(role: .edge, listenAddress: "127.0.0.1", port: ports[k], sentinels: [Sentinel(host: "127.0.0.1", port: ports[3], key: probe.pub)],
                                      edge: store, bridge: store, sentinel: store, producerKid: Array("k1".utf8), producerKey: producer.pub,
                                      whitelist: [probe.pub], shuffleTimeoutMs: 4000, inflightMax: 8, clockSkewMs: 10000, clockBack: .follow,
                                      clockBackLimitS: nil, clockFail: .continue, clockReadMs: 1000, joinRetryInitialMs: 60000,
                                      joinRetryMaxMs: 60000, edgeSpec: k == 1 ? .list([ModulePermission(module: "demo", functions: nil)]) : .nothing,
                                      termDepthMax: k == 1 ? 12 : nil, programAtoms: ["demo", "echo"])
            let idn = NodeIdentity(key: ids[k].key, token: ids[k].token, address: "127.0.0.1:\(ports[k])")
            let node: TempusNode
            if k == 1 {
                node = try TempusNode(config: config, identity: idn,
                                      serving: Serving(limits: lim, functions: [echo], requests: { handed.add($0); $0.run() }),
                                      lines: { logB.add($0) }, events: { _ in })
            } else {
                node = try TempusNode(config: config, identity: idn, lines: { _ in }, events: { _ in })
            }
            node.start()
            nodes.append(node)
        }
        let a = nodes[0], c = nodes[2], got = Outcomes()
        let b = try ids[1].descriptor()
        usleep(300_000)                                 // the first clock readings
        func echoed(_ from: TempusNode, _ kind: String, _ id: UInt8) throws {
            from.call(store: .edge, callee: b, request: try callFrame(kind: kind, reqId: [id], module: "demo", function: "echo", terms: [.int(Int64(id))])) { got.add($0) }
            _ = got.next()
        }
        try echoed(a, "call", 1)
        try echoed(a, "call", 2)
        try echoed(c, "call", 3)
        try echoed(a, "cast", 4)
        let h = handed.all
        check(h.count == 4, "who called: the application was handed the four requests; it was handed \(h.count)")
        if h.count == 4 {
            let aPub = try fixtureIdentityKey(seed: fixtureSeed(32)).pub
            check(h[0].peerId == sha512(aPub) && h[0].peerId.count == 64,
                  "who called: peerId is the SHA-512 of the caller's public key, 64 bytes; got \(hex(h[0].peerId))")
            check(h[0].peerId == h[1].peerId, "who called: two calls from the same peer carry the same peerId")
            check(h[2].peerId == ids[2].peerId && h[2].peerId != h[0].peerId, "who called: a call from another peer carries its own peerId")
            check(h[0].peerType == "tempus_edge" && h[2].peerType == "tempus_edge", "who called: peerType is the caller's token type, tempus_edge")
            check(!h[3].isCall && h[3].peerId == ids[0].peerId && h[3].peerType == "tempus_edge", "who called: a cast carries peerId and peerType too")
        }
        // C dials B with an advert that claims A's id: admission refuses it, and the application is handed nothing
        let ended = forgedAdvert(port: ports[1], key: ids[1].pub, who: ids[2], claimed: ids[0].peerId,
                                 request: try callFrame(reqId: [5], module: "demo", function: "echo", terms: [.int(5)]))
        usleep(200_000)
        same(ended, "closed", "who called: a peer whose advert claims another's id is closed on")
        check(logB.all.contains { $0.contains("admission_refused") && $0.contains("id is not the SHA-512 of pub") },
              "who called: a peer whose advert claims another's id is refused at admission")
        check(handed.all.count == 4, "who called: a peer whose advert claims another's id never reaches the application")
        // the audit line names the forger's PROVEN id (the SHA-512 of the key of its handshake), never the id it claimed
        let forger16 = hex(Array(sha512(ids[2].pub).prefix(8))), claimed16 = hex(Array(ids[0].peerId.prefix(8)))
        let refusal = logB.all.filter { $0.contains("] admission_refused ") }
        check(refusal.count == 1 && refusal[0].hasPrefix("[tempus audit] admission_refused peer=\(forger16) id is not the SHA-512 of pub a"),
              "who called: the refusal's line names the forger's proven id \(forger16)\n   lines: \(refusal)")
        check(forger16 != claimed16 && !refusal.contains { $0.contains("peer=\(claimed16)") },
              "who called: the refusal's line does not name the id the advert claimed")
        for x in nodes { x.stop() }
    } catch {
        check(false, "who called tests: \(error)")
    }
}

// ---------------------------------------------------------------- the callee is checked before the request is sent
/// The descriptors a node's store holds now (peers(of:count:)).
func held(_ node: TempusNode, _ store: PeerType) -> [Descriptor] {
    let sem = DispatchSemaphore(value: 0)
    final class Box: @unchecked Sendable { var list: [Descriptor] = [] }
    let box = Box()
    node.peers(of: store, count: 16) { box.list = $0; sem.signal() }
    _ = sem.wait(timeout: .now() + 5)
    return box.list
}

/// A sentinel S, and tempus nodes A, B and D. B advertises D's address: B joins through S, A joins through S and holds
/// B's descriptor, whose address is where D listens. A call is dialed to the callee's KEY: D answers the TCP connection
/// but does not hold B's key, so the handshake fails. No session, no advert, no request: D learns nothing of the call
/// (its application is handed nothing, its table scores nothing; it writes pq_refused). The outcome is closed,
/// connect_failed, and B, which cannot be reached, is removed from A's store. A's call to D itself is answered as before.
func expectedPeerTests() {
    do {
        let far: Int64 = 4_000_000_000
        let producer = try fixtureProducer(0)
        let probe = try fixtureIdentity(96, typ: "tempus_edge", nbf: 1000, exp: far, addr: "127.0.0.1:1")
        let ports = try (0..<4).map { _ -> Int in
            let l = try Listener(identity: probe, verifier: Verifier(producerPub: producer.pub, kid: Array("k1".utf8), clock: { 1500 }, skew: 10),
                                 timeout: 1.0) { _ in .close }
            defer { l.start().stop() }
            return l.port
        }
        let firsts: [UInt8] = [128, 32, 64, 160]        // S, A, B, D
        let advertised = [ports[0], ports[1], ports[3], ports[3]]   // B advertises D's address
        let ids = try (0..<4).map { k in
            try fixtureIdentity(firsts[k], typ: k == 0 ? "tempus_sentinel" : "tempus_edge", nbf: 1000, exp: far, addr: "127.0.0.1:\(advertised[k])")
        }
        let store = StoreConfig(capacity: 4, shuffleLength: 3, tickMs: 3_600_000)
        let logA = Lines(), logD = Lines(), handed = Handed()
        let echo = ExportedFunction(module: "demo", function: "echo", arity: 1, check: { _ in nil }, run: { $0[0] })
        let lim = ServeLimits(scoreLimit: 10, tableSize: 16, rate: 100, rateIntervalMs: 1000, inflightPerPeer: 4, inflightTotal: 8, callTimeoutMs: 2000)
        func make(_ k: Int) throws -> TempusNode {
            let config = TempusConfig(role: k == 0 ? .sentinel : .edge, listenAddress: "127.0.0.1", port: ports[k],
                                      sentinels: k == 0 ? [] : [Sentinel(host: "127.0.0.1", port: ports[0], key: ids[0].pub)],
                                      edge: store, bridge: store, sentinel: store, producerKid: Array("k1".utf8), producerKey: producer.pub,
                                      whitelist: [ids[0].pub], shuffleTimeoutMs: 4000, inflightMax: 8, clockSkewMs: 10000, clockBack: .follow,
                                      clockBackLimitS: nil, clockFail: .continue, clockReadMs: 1000, joinRetryInitialMs: 200,
                                      joinRetryMaxMs: 800, edgeSpec: k == 3 ? .list([ModulePermission(module: "demo", functions: nil)]) : .nothing,
                                      termDepthMax: k == 3 ? 12 : nil, programAtoms: ["demo", "echo"])
            let idn = NodeIdentity(key: ids[k].key, token: ids[k].token, address: "127.0.0.1:\(advertised[k])")
            let node: TempusNode
            if k == 3 {
                node = try TempusNode(config: config, identity: idn,
                                      serving: Serving(limits: lim, functions: [echo], requests: { handed.add($0); $0.run() }),
                                      lines: { logD.add($0) }, events: { _ in })
            } else {
                node = try TempusNode(config: config, identity: idn, lines: { k == 1 ? logA.add($0) : () }, events: { _ in })
            }
            node.start()
            return node
        }
        func until(_ ok: () -> Bool) -> Bool {
            let end = Date().addingTimeInterval(15)
            while !ok() && Date() < end { usleep(50_000) }
            return ok()
        }
        let sNode = try make(0), dNode = try make(3), bNode = try make(2)
        let bId = ids[2].peerId, dId = ids[3].peerId
        check(until { held(sNode, .edge).contains { $0.id == bId } }, "expected peer: the sentinel holds B")
        let a = try make(1)
        check(until { held(a, .edge).contains { $0.id == bId } }, "expected peer: A holds B, at D's address")
        let got = Outcomes()
        if let b = held(a, .edge).first(where: { $0.id == bId }) {
            same(String(decoding: b.addr, as: UTF8.self), "127.0.0.1:\(ports[3])", "expected peer: B's descriptor names D's address")
            a.call(store: .edge, callee: b, request: try callFrame(reqId: [1], module: "demo", function: "echo", terms: [.int(1)])) { got.add($0) }
            same("\(got.next().map { "\($0)" } ?? "none")", "\(CallOutcome.closed(why: "connect_failed", removed: true))",
                 "expected peer: a call dialed to another node's address reaches nobody, and the callee is removed")
            check(!held(a, .edge).contains { $0.id == bId }, "expected peer: B is gone from A's store")
            usleep(200_000)
            check(handed.all.isEmpty, "expected peer: the node that answered is handed no request")
            let line = "call: \(hex(Array(bId.prefix(4)))) closed, connect_failed d"
            check(logA.all.filter { $0.hasPrefix(line) }.count == 1,
                  "expected peer: the caller's line\n   lines: \(logA.all.filter { $0.hasPrefix("call:") })")
            check(logD.all.contains { $0.contains("[tempus audit] pq_refused peer=- ") }, "expected peer: the node at that address writes pq_refused\n   lines: \(logD.all)")
            check(!logD.all.contains { $0.contains("admitted peer=\(hex(Array(ids[1].peerId.prefix(8))))") || $0.contains("bridge_") },
                  "expected peer: the node at that address admitted nobody and scored nothing")
            _ = dId
        }
        // the call to the node that is there is unchanged
        a.call(store: .edge, callee: try ids[3].descriptor(), request: try callFrame(reqId: [2], module: "demo", function: "echo", terms: [.int(2)])) { got.add($0) }
        if case .result(let body)? = got.next(), case .other("result", let f)? = try? readAny(body) {
            check(f["value"] == .int(2), "expected peer: a call to the node at its own address is answered")
        } else {
            check(false, "expected peer: a call to the node at its own address is answered")
        }
        check(handed.all.count == 1, "expected peer: the right node's application is handed the call")
        for x in [a, bNode, dNode, sNode] { x.stop() }
    } catch {
        check(false, "expected peer tests: \(error)")
    }
}

let args = CommandLine.arguments
if args.count == 2 && args[1] == "model" {
    model()
} else if args.count == 2 {
    clockTests(args[1])
    configTests()
    admissionTests(args[1])
    atomTests(args[1])
    walkTests()
    depthTests()
    requestTests()
    callConfigTests()
    tableTests()
    networkTests()
    callNetworkTests()
    servedPeerTests()
    expectedPeerTests()
    print("tempus-node-tests: \(passed) passed, \(failed) failed")
    exit(failed == 0 ? 0 : 1)
} else {
    print("usage: tempus-node-tests BEES_ROOT | tempus-node-tests model")
    exit(2)
}
