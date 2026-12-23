// Tests of the node part of the Kotlin extension, run by a plain main function:
//
//   make -C example_tempus_clients/kotlin test
//
// Group 1, the view and the store against the two independent Python models and the goldens of trials/t0_tempus_view
// and trials/t1_tempus_store: test/model_cases.py records every call of a model function behind every line of those
// goldens, and the same kinds of call on generated views and stores; each call is made again here and must give the
// same answer. Group 2, the clock: every line of the golden of trials/t0_tempus_clock is computed again. Group 3, the
// configuration: the refusals of tools/test_bees_tempus_conf.py that a value can show, and the start refusals of
// trials/c4_tempus_boot with their texts. Group 4, the node's own judgement of an entry on the cases of
// trials/t4_tempus_admission (made anew by the Python extension for every run: test/fixture_cases.py), and the walk every frame goes through before its kind is read, with the nesting limit of
// call, cast and result frames (term_depth_max), TRUST's request check, the forbidden guard and the permission spec.
// Group 3b, the configuration of calls (specs, term_depth_max) and the bounds of a node that serves calls. Group 5, three nodes of
// this extension in one process, over PQNoise sessions (tempus/2) on 127.0.0.1: a sentinel and two edges that are given
// the sentinel's address and public key only, with test clocks, timers the test runs and literal draws; each edge must come to hold the
// other. Group 6, calls between tempus nodes of this extension: a sentinel, a tempus node that serves calls, one that
// serves none and one that calls them both, with the lines of each checked. No Silica program runs. Every line
// printed is the same on every run.
package bees.tempus.test

import bees.tempus.*
import java.net.ServerSocket
import java.net.Socket
import java.nio.file.Files
import java.nio.file.Path
import kotlin.system.exitProcess

private var passed = 0
private var failed = 0

private fun check(name: String, block: () -> Unit) {
    try {
        block()
        passed += 1
        println("ok    $name")
    } catch (e: Throwable) {
        failed += 1
        println("FAIL  $name: ${e.javaClass.simpleName}: ${e.message}")
    }
}

private fun eq(a: Any?, b: Any?, what: String = "") {
    if (a != b) throw AssertionError("$what: got $a, wanted $b")
}

// ---------------------------------------------------------------- group 1: the models
private fun ent(s: String): Held<String>? = if (s == "-") null else s.split('~').let { Held(it[0], it[1], it[2].toInt()) }
private fun view(s: String): List<Held<String>> = if (s == "-") emptyList() else s.split(',').map { ent(it)!! }
private fun draws(s: String): List<Long>? = when (s) { "N" -> null; "-" -> emptyList(); else -> s.split(',').map { it.toLong() } }
private fun show(e: Held<String>?): String = if (e == null) "-" else "${e.id}~${e.d}~${e.age}"
private fun show(v: List<Held<String>>): String = if (v.isEmpty()) "-" else v.joinToString(",") { show(it) }
private fun showDraws(d: List<Long>?): String = if (d == null) "N" else if (d.isEmpty()) "-" else d.joinToString(",")

private fun viewCase(f: List<String>): Pair<String, String> = when (f[1]) {
    "ageAll" -> show(View.ageAll(view(f[2]))) to f[3]
    "select" -> View.select(view(f[2]), f[3].toInt(), draws(f[4])!!).let { "${if (it.partner != null) 1 else 0}|${show(it.partner)}|${show(it.sent)}|${show(it.rest)}" } to f.drop(5).joinToString("|")
    "outgoing" -> show(View.outgoing(f[2], f[3], view(f[4]))) to f[5]
    "replySelect" -> View.replySelect(view(f[2]), f[3].toInt(), f[4], draws(f[5])!!).let { "${show(it.first)}|${show(it.second)}" } to "${f[6]}|${f[7]}"
    "merge" -> show(View.merge(view(f[2]), view(f[3]), f[4], f[5].toInt())) to f[6]
    "preferSent" -> show(View.preferSent(view(f[2]), view(f[3]))) to f[4]
    "backfill" -> show(View.backfill(view(f[2]), view(f[3]), f[4].toInt())) to f[5]
    "insert" -> show(View.insert(view(f[2]), ent(f[3])!!, f[4], f[5].toInt())) to f[6]
    "sample" -> show(View.sample(view(f[2]), f[3].toInt(), draws(f[4])!!)) to f[5]
    "valid" -> (if (View.valid(view(f[2]), f[3], f[4].toInt())) "1" else "0") to f[5]
    else -> throw AssertionError("no such view function: ${f[1]}")
}

private fun state(s: Store<String>): String =
    listOf(s.selfId, s.selfD, if (s.own) "1" else "0", s.cap.toString(), s.count.toString(), show(s.view), show(s.sent), show(s.partner), showDraws(s.tickDraws),
        showDraws(s.replyDraws)).joinToString("|")

private fun storeCase(f: List<String>): Pair<String, String> {
    val s = Store(f[1], f[2], f[3] == "1", f[4].toInt(), f[5].toInt())
    s.view = view(f[6]); s.sent = view(f[7]); s.partner = ent(f[8]); s.tickDraws = draws(f[9]); s.replyDraws = draws(f[10])
    val arg = f[12]
    val out = when (f[11]) {
        "insert" -> { s.insert(ent(arg)!!); "" }
        "drop" -> { s.drop(arg); "" }
        "tick" -> when (val t = s.tick()) {
            is Tick.Skipped -> "skipped"
            is Tick.Aged -> "aged"
            is Tick.Empty -> "empty"
            is Tick.Shuffle -> "shuffle;${show(t.partner)};${show(t.buffer)}"
        }
        "failed" -> { s.failed(); "" }
        "reply" -> { if (s.inFlight) s.reply(view(arg)); "" }
        "request" -> arg.split(';').let { a -> s.request(a[0], view(a[1]))?.let { show(it) } ?: "N" }
        "sample" -> s.sample(arg.toInt())?.let { show(it) } ?: "N"
        else -> throw AssertionError("no such step: ${f[11]}")
    }
    return "$out|${state(s)}" to f.drop(13).joinToString("|")
}

private fun models(cases: Path) {
    val lines = Files.readAllLines(cases)
    val fromGoldens = lines[1].substringAfterLast(' ').toInt()
    val body = lines.drop(2)
    fun run(what: String, part: List<String>, kind: Char) = check("$what: ${part.count { it[0] == kind }} calls give the model's answers") {
        for (line in part) {
            if (line[0] != kind) continue
            val f = line.split('|')
            val (mine, want) = if (kind == 'V') viewCase(f) else storeCase(f)
            if (mine != want) throw AssertionError("$line\n      got $mine")
        }
    }
    check("models: the model's lines are the goldens of trials/t0_tempus_view and trials/t1_tempus_store (${lines[0].substringAfterLast(' ')} files)") {
        eq(lines[0].startsWith("# goldens "), true)
    }
    run("view, the calls behind the goldens", body.take(fromGoldens), 'V')
    run("store, the steps behind the goldens", body.take(fromGoldens), 'S')
    run("view, generated cases", body.drop(fromGoldens), 'V')
    run("store, generated cases", body.drop(fromGoldens), 'S')
}

// ---------------------------------------------------------------- group 2: the clock
private fun clockGolden(root: Path) {
    val leaf = root.resolve("trials/t0_tempus_clock")
    val goldens = Files.list(leaf).use { s -> s.filter { it.fileName.toString().matches(Regex("""clock\..*\.scout""")) }.sorted().toList() }
    check("clock: there is a recorded output to compare with") { eq(goldens.isNotEmpty(), true) }
    val one = Regex("""^(follow|hold|stop limit (\d+)): time (\d+), reading (\d+) -> .*$""")
    val head = Regex("""^clock_back (follow|hold|stop)(?: limit (\d+))?, clock_fail (continue|pause)$""")
    val reading = Regex("""^  reading (no time|\d+) -> .*$""")
    val states = mapOf(0 to "no reading yet", 3 to "no reading yet, application told", 1 to "good", 2 to "paused, waits for the clock",
        6 to "goes on with its last reading", 5 to "holds its time", 4 to "stopped")
    val says = mapOf(0 to "nothing", 1 to "first reading: one line, listen", 2 to "no time at start: one line, application told",
        3 to "no time, pause: one line, application told", 4 to "no time, continue: one line, application told", 6 to "step back followed: one line",
        7 to "step back, hold begins: one line", 8 to "the held time is reached: one line", 9 to "step back above the limit: one line, application told, stop")
    for (path in goldens) check("clock ${path.fileName}: every line of the golden is computed again") {
        var back = ""; var limit = 0L; var fail = ""; var ck = 0; var now = 0L; var lines = 0
        for (line in Files.readAllLines(path)) {
            val m1 = one.find(line); val m2 = head.find(line); val m3 = reading.find(line)
            val mine = when {
                m1 != null -> {
                    val b = clockBack(m1.groupValues[3].toLong(), m1.groupValues[4].toLong(), m1.groupValues[1].substringBefore(' '), m1.groupValues[2].ifEmpty { "0" }.toLong())
                    "${m1.groupValues[1]}: time ${m1.groupValues[3]}, reading ${m1.groupValues[4]} -> time ${b.now}, " +
                        listOf("not earlier", "earlier, followed", "earlier, held", "earlier, the node stops")[b.act]
                }
                m2 != null -> { back = m2.groupValues[1]; limit = m2.groupValues[2].ifEmpty { "0" }.toLong(); fail = m2.groupValues[3]; ck = 0; now = 0; line }
                m3 != null -> {
                    val t = clockTurn(ck, now, m3.groupValues[1].toLongOrNull(), back, limit, fail)
                    ck = t.ck; now = t.now
                    val accepts = when {
                        ck == 0 || ck == 3 -> "does not listen yet"
                        ClockState.closes(ck) == "clock_refused" -> "closes accepted connections (role 4, clock_refused)"
                        ClockState.closes(ck) == "clock_stopped" -> "closes accepted connections (role 5, clock_stopped)"
                        else -> "accepts"
                    }
                    "  reading ${m3.groupValues[1]} -> time $now; ${states[ck]}; ${if (ClockState.ticks(ck)) "ticks" else "no ticks"}; $accepts; does: " +
                        (if (t.again) "read again: one line; then " else "") + says[t.say]
                }
                else -> line
            }
            eq(mine, line)
            if (m1 != null || m3 != null) lines += 1
        }
        if (lines < 70) throw AssertionError("only $lines lines were computed")
    }
}

// ---------------------------------------------------------------- group 3: the configuration
private fun configuration(root: Path) {
    val certs = Ids()
    val store = StoreConfig(4, 3, 1000)
    val small = StoreConfig(4, 2, 1000)
    val sentinelKey = certs.pub("sentinel")
    fun conf(role: String = "edge", addr: String = "127.0.0.1", port: Int = 24300, sentinels: List<SentinelAddress> = listOf(SentinelAddress("127.0.0.1", 24301, "s1")),
             edge: StoreConfig = store, key: ByteArray = ByteArray(2592), kid: String = "k1", timeout: Long = 2000, inflight: Int = 2, skew: Long = 10000,
             back: String = "follow", limit: Long? = null, fail: String = "pause", read: Long = 1000, jinit: Long = 200, jmax: Long = 800,
             whitelist: Map<String, ByteArray> = mapOf("s1" to sentinelKey)) =
        TempusConfig(role, addr, port, sentinels, edge, small, small, kid.toByteArray(), key, whitelist, timeout, inflight, skew, back, limit,
            fail, read, jinit, jmax)
    fun refused(c: TempusConfig, part: String) {
        val why = c.refusal() ?: throw AssertionError("not refused, wanted \"$part\"")
        if (!why.contains(part)) throw AssertionError("refused with \"$why\", wanted \"$part\"")
    }
    check("configuration: a good value is accepted, for an edge and for a first sentinel") {
        eq(conf().refusal(), null)
        eq(conf(role = "sentinel", sentinels = emptyList()).refusal(), null)
        eq(conf(back = "stop", limit = 0).refusal(), null); eq(conf(back = "stop", limit = 86400).refusal(), null)
        eq(conf(back = "hold", fail = "continue").refusal(), null)
        eq(conf(read = 100).refusal(), null); eq(conf(read = 60000).refusal(), null)
    }
    check("configuration: the bounds of tools/test_bees_tempus_conf.py, with its words") {
        refused(conf(edge = StoreConfig(257, 3, 1000)), "257 is above 256")
        refused(conf(edge = StoreConfig(4, 5, 1000)), "above the capacity 4")
        refused(conf(key = ByteArray(32)), "tempus.producer_key: the public key is not 2592 bytes")
        refused(conf(whitelist = mapOf("s1" to ByteArray(32))), "a public key is an ML-KEM-1024 public key (1568 bytes)")
        refused(conf(jmax = 150), "below join_retry_initial_ms")
        refused(conf(edge = StoreConfig(4, 3, 99)), "tempus.edge.tick_ms: 99 is below 100 (bounds 100 to 3600000; never clamped)")
        refused(conf(timeout = 60001), "tempus.shuffle_timeout_ms: 60001 is above 60000")
        refused(conf(inflight = 65), "tempus.inflight_max"); refused(conf(skew = 300001), "tempus.clock_skew_ms"); refused(conf(port = 0), "tempus.port")
    }
    check("configuration: sentinels are required unless the node is the first sentinel") {
        refused(conf(sentinels = emptyList()), "required unless the node is the first sentinel")
        refused(conf(sentinels = List(17) { SentinelAddress("127.0.0.1", 24301, "s1") }), "1 to 16")
        refused(conf(sentinels = listOf(SentinelAddress("127.0.0.1", 24301, "nobody"))), "names no entry of the tempus whitelist")
    }
    check("configuration: the clock's choices are closed sets, and the limit belongs to stop alone") {
        refused(conf(back = "ignore"), "expected one of follow, hold, stop"); refused(conf(back = "1"), "expected one of follow, hold, stop")
        refused(conf(fail = "stop"), "expected one of continue, pause"); refused(conf(fail = "true"), "expected one of continue, pause")
        refused(conf(back = "stop"), "tempus.clock_back_limit_s: required when clock_back is stop")
        refused(conf(back = "follow", limit = 30), "remove clock_back_limit_s"); refused(conf(back = "hold", limit = 30), "remove clock_back_limit_s")
        refused(conf(back = "stop", limit = -1), "clock_back_limit_s"); refused(conf(back = "stop", limit = 86401), "clock_back_limit_s")
        refused(conf(read = 99), "clock_read_ms"); refused(conf(read = 60001), "clock_read_ms")
    }
    check("configuration: the bridge role is refused, and a role outside the set") {
        refused(conf(role = "bridge"), "bridge needs mode tempus-trust")
        refused(conf(role = "client"), "expected one of edge, bridge, sentinel")
    }
    // the start refusals of the Silica node (trials/c4_tempus_boot): the same fault gives the same line
    val leaf = root.resolve("trials/c4_tempus_boot")
    val me = certs.identity("node", "tempus_edge", 1000, 2000, "127.0.0.1:24300")
    val three = listOf(store, small, small)
    fun boot(typ: Int = 1, token: ByteArray = me.token, key: Int = 2592, stores: List<StoreConfig> = three, back: Int = 1, pub: ByteArray = me.pub, handle: Int = 1) =
        bootWhy(typ, 64, pub, handle, token, 2, key, 2, 2000, 200, 800, 10, 128, stores, back, 0, 2, 1000, 6)
    val faults = linkedMapOf(
        "capacity" to boot(stores = listOf(StoreConfig(257, 3, 1000), small, small)),
        "shuffle" to boot(stores = listOf(StoreConfig(4, 5, 1000), small, small)),
        "producer" to boot(key = 32),
        "pub" to boot(pub = me.pub.copyOf(1567)),
        "handle" to boot(handle = 0),
        "clockback" to boot(back = 4),
        "token" to boot(token = certs.identity("node", "tempus_bridge", 1000, 2000, "127.0.0.1:24300").token))
    check("start refusals: a good set of values is not refused") { eq(boot(), null) }
    for ((name, mine) in faults) {
        val goldens = Files.list(leaf).use { s -> s.filter { it.fileName.toString().matches(Regex("""boot\.$name\..*\.scout""")) }.sorted().toList() }
        check("start refusals: the fault of trials/c4_tempus_boot boot.$name is refused with the Silica node's line (${goldens.size} goldens)") {
            eq(goldens.isNotEmpty(), true)
            for (g in goldens) eq("tempus: boot refused: $mine", Files.readAllLines(g)[0])
        }
    }
    check("start refusals: a node's own token must read, be of the node's type and name the node's key") {
        eq(startRefusal(conf(), me), null)
        eq(startRefusal(conf(role = "sentinel", sentinels = emptyList()), me), "the node's token is for another peer type than the node's")
        eq(startRefusal(conf(), me.withToken(certs.identity("other", "tempus_edge", 1000, 2000, "127.0.0.1:1").token)), "the node's token names another key")
        eq(startRefusal(conf(), me.withToken(ByteArray(4700))), "the node's token does not read: bad_version")
        try { TempusNode.start(conf(role = "bridge"), me, { _, _ -> }, testEnvironment(TestClock(1500), ManualTimers(), emptyList(), Lines())); throw AssertionError("started") }
        catch (e: ConfigRefused) { eq(e.why.contains("cannot be a bridge"), true) }
    }
}

// ---------------------------------------------------------------- group 3b: the configuration of calls
private fun callConfiguration() {
    val certs = Ids()
    val small = StoreConfig(4, 2, 1000)
    fun conf(role: String = "edge", depth: Int? = null, edge: PermissionSpec = PermissionSpec.NONE, bridge: PermissionSpec = PermissionSpec.NONE,
             sentinel: PermissionSpec = PermissionSpec.NONE) =
        TempusConfig(role, "127.0.0.1", 24300, if (role == "sentinel") emptyList() else listOf(SentinelAddress("127.0.0.1", 24301, "s1")),
            StoreConfig(4, 3, 1000), small, small, "k1".toByteArray(), ByteArray(2592), mapOf("s1" to certs.pub("sentinel")), 2000, 2, 10000,
            "follow", null, "pause", 1000, 200, 800, depth, edge, bridge, sentinel)
    val demo = PermissionSpec.modules(mapOf("demo" to listOf("add" to 2)))
    check("calls' configuration: term_depth_max is 1 to 128, required when a spec is not none, else 6") {
        eq(conf().refusal(), null); eq(conf().depth, 6)
        eq(conf(depth = 12).refusal(), null); eq(conf(depth = 12).depth, 12)
        eq(conf(depth = 1, edge = demo).refusal(), null); eq(conf(depth = 128, edge = PermissionSpec.ANY).refusal(), null)
        eq(conf(edge = demo).refusal(), "tempus.term_depth_max: required when the node serves calls (edge_spec, bridge_spec or sentinel_spec is not none; no default)")
        eq(conf(edge = PermissionSpec.modules(emptyMap())).refusal()?.startsWith("tempus.term_depth_max: required"), true, "an empty list is not none")
        eq(conf(depth = 0).refusal(), "tempus.term_depth_max: 0 is below 1 (bounds 1 to 128; never clamped)")
        eq(conf(depth = 129, edge = demo).refusal(), "tempus.term_depth_max: 129 is above 128 (bounds 1 to 128; never clamped)")
    }
    check("calls' configuration: bridge_spec and sentinel_spec only none on a tempus node, every spec on a sentinel (NQ-26, NQ-27)") {
        eq(conf(depth = 6, bridge = PermissionSpec.ANY).refusal(),
            "tempus.bridge_spec: on a tempus node (role edge) only none: a bridge or a sentinel calls nothing on a tempus node (ruling NQ-26)")
        eq(conf(depth = 6, sentinel = demo).refusal(),
            "tempus.sentinel_spec: on a tempus node (role edge) only none: a bridge or a sentinel calls nothing on a tempus node (ruling NQ-26)")
        eq(conf(role = "sentinel", depth = 6, edge = demo).refusal(), "tempus.edge_spec: on a sentinel only none: a sentinel serves no call (ruling NQ-27)")
        eq(conf(role = "sentinel", depth = 6, bridge = demo).refusal(), "tempus.bridge_spec: on a sentinel only none: a sentinel serves no call (ruling NQ-27)")
        eq(conf(role = "sentinel", depth = 9).refusal(), null)
    }
    check("calls' configuration: the Silica node's start refusal of term_depth_max") {
        val me = certs.identity("node", "tempus_edge", 1000, 2000, "127.0.0.1:24300")
        val three = listOf(StoreConfig(4, 3, 1000), small, small)
        fun boot(depth: Int) = bootWhy(1, 64, me.pub, 1, me.token, 2, 2592, 2, 2000, 200, 800, 10, 128, three, 1, 0, 2, 1000, depth)
        eq(boot(1), null); eq(boot(128), null)
        eq(boot(0), "term_depth_max is not 1 to 128"); eq(boot(129), "term_depth_max is not 1 to 128")
    }
    check("serving: the bounds a node that serves calls is given, with bees_tempus_bridge@lim_why's words") {
        fun lim(slim: Long = 3, size: Int = 8, rate: Long = 10, ivl: Long = 1000, pin: Int = 2, tin: Int = 4, cms: Long = 2000) =
            ServeLimits(slim, size, rate, ivl, pin, tin, cms).refusal()
        eq(lim(), null); eq(lim(slim = 0, size = 4096, rate = 1000000, ivl = 3600000, pin = 64, tin = 64, cms = 3600000), null)
        eq(lim(slim = -1), "score_limit is below 0"); eq(lim(size = 0), "table_size is not 1 to 4096"); eq(lim(size = 4097), "table_size is not 1 to 4096")
        eq(lim(rate = 0), "rate is not 1 to 1000000"); eq(lim(ivl = 3600001), "rate_interval_ms is not 1 to 3600000")
        eq(lim(pin = 65), "inflight_per_peer is not 1 to 64"); eq(lim(tin = 0), "inflight_total is not 1 to 64"); eq(lim(cms = 0), "call_timeout_ms is not 1 to 3600000")
    }
    check("serving: a sentinel is refused, and refused limits, with the line serve: boot refused") {
        val lines = Lines()
        val sent = certs.identity("sentinel", "tempus_sentinel", 1000, 2000, "127.0.0.1:24300")
        try {
            TempusNode.serve(conf(role = "sentinel"), sent, { _, _ -> }, emptyList(), ServeLimits(3, 8, 10, 1000, 2, 4, 2000), { _, rq -> rq.run() },
                testEnvironment(TestClock(1500), ManualTimers(), emptyList(), lines))
            throw AssertionError("started")
        } catch (e: ServeRefused) { eq(e.why, "the TEMPUS identity's type is not edge") }
        val me = certs.identity("node", "tempus_edge", 1000, 2000, "127.0.0.1:24300")
        try {
            TempusNode.serve(conf(depth = 6, edge = demo), me, { _, _ -> }, emptyList(), ServeLimits(3, 0, 10, 1000, 2, 4, 2000), { _, rq -> rq.run() },
                testEnvironment(TestClock(1500), ManualTimers(), emptyList(), lines))
            throw AssertionError("started")
        } catch (e: ServeRefused) { eq(e.why, "table_size is not 1 to 4096") }
        eq(lines.snapshot(), listOf("serve: boot refused: the TEMPUS identity's type is not edge", "serve: boot refused: table_size is not 1 to 4096"))
    }
}

// ---------------------------------------------------------------- group 4: the node's judgement of an entry
private fun admission(root: Path, cases: FixtureCases) {
    val leaf = root.resolve("trials/t4_tempus_admission")
    val goldens = Files.list(leaf).use { s -> s.filter { it.fileName.toString().matches(Regex("""dangerous_admit\..*\.scout""")) }.sorted().toList() }
    val stores = mapOf("1" to "tempus_edge", "2" to "tempus_bridge", "3" to "tempus_sentinel")
    val me = Ids().identity("node", "tempus_edge", 1000, 2000, "127.0.0.1:1")
    val (kid, now, skew, addr, producerPub) = cases.one("values")
    val v = ConnValues(me, kid.toByteArray(), unhex(producerPub), now.toLong(), skew.toLong(), emptyList(), 3, 1000)
    val all = cases.all("admit")
    for (path in goldens) {
        val said = Files.readAllLines(path).filter { it.contains(": ") }.associate { it.substringBefore(": ") to it.substringAfter(": ") }
        check("the node's entry check, ${path.fileName}: the verdict and the reason the Silica node gave, on every descriptor case (${all.size})") {
            if (all.size < 18) throw AssertionError("only ${all.size} cases")
            for ((name, want, id, pub, token) in all) {
                val mine = try {
                    val d = readDescriptor(Descriptor(unhex(id), unhex(pub), addr.toByteArray(), unhex(token)).term())
                    entryWhy(d, stores.getValue(want), v)?.let { "refused: $it" } ?: "admitted"
                } catch (e: Refused) { "refused: ${e.why}" }
                eq(mine, said[name], name)
            }
        }
    }
}

// ---------------------------------------------------------------- group 4b: the structure check, frame by frame
// The walk every frame goes through before its kind is looked at (bees_trust_frame@check, as structure_reason of the
// Python extension copies it). The bodies are literal bytes, the same in the four extensions' node tests; each verdict
// is the one the Python extension's structure_reason gives for the same bytes.
private fun walk() {
    check("the node's walk: every frame is walked before its kind is read, with the Silica node's reasons") {
        fun kind(h: String): String = kindOf(unhex(h)).let { (k, why) -> if (k == null) "refused: $why" else k }
        // #{t => call | cast, args => [{1, 1.5}]}: a tuple and a float pass the walk; the node then refuses the request
        eq(kind("837400000002770174770463616c6c7704617267736c0000000168026101463ff80000000000006a"), "call", "a call whose args hold a tuple and a float")
        eq(kind("8374000000027701747704636173747704617267736c0000000168026101463ff80000000000006a"), "cast", "a cast whose args hold a tuple and a float")
        // #{t => call, args => [{nosuch}]}
        eq(kind("837400000002770174770463616c6c7704617267736c00000001680177066e6f737563686a"), "refused: unknown_atom", "an atom no node holds, inside a tuple")
        // #{t => call, args => [Pid]}
        eq(kind("837400000002770174770463616c6c7704617267736c0000000158770d6e6f6e6f6465406e6f686f73740000000000000000000000006a"),
            "refused: unsupported", "a pid")
        // #{t => call, args => [1 | 2]}
        eq(kind("837400000002770174770463616c6c7704617267736c0000000161016102"), "refused: bad_tag", "an improper list")
        // #{t => [[[[[[1]]]]]]}: the integer is nested 7 deep
        eq(kind("8374000000017701746c000000016c000000016c000000016c000000016c000000016c0000000161016a6a6a6a6a6a"), "refused: too_deep", "nesting 7")
        eq(kind("837400000001770174770474696d65"), "refused: unknown_atom", "a t that names an atom no node holds")
        eq(kind("837400000001770174770a7a7a7a7a7a7a7a7a7a"), "refused: truncated", "an atom that runs past the body")
        // #{t => sample, store => tempus_edge, n => 2.0}: it passes the walk and is a sample; its decoder reads TEMPUS's
        // subset only and refuses the float as bad_tag, the word the node then writes (as the Python node does)
        val sampleFloat = unhex("837400000003770174770673616d706c65770573746f7265770b74656d7075735f6564676577016e464000000000000000")
        eq(structureReason(sampleFloat), "", "a sample whose n is a float passes the walk")
        eq(kind("837400000003770174770673616d706c65770573746f7265770b74656d7075735f6564676577016e464000000000000000"), "sample", "a sample whose n is a float")
        eq(try { readBody(sampleFloat, 3); "read" } catch (e: Refused) { e.why }, "bad_tag", "the sample decoder's word for a float")
    }
    // a term whose deepest part is nested k deep when it is a value of the frame's map (an atom inside k - 1 lists)
    fun nest(k: Int): Term = if (k == 1) TAtom("ok") else TList(listOf(nest(k - 1)))
    fun frame(fields: Map<String, Term>): ByteArray = etfEncode(TMap(fields), EtfProfile.TRUST)
    val base = mapOf("t" to TAtom("call"), "ver" to TInt(1), "req_id" to TBin("r1".toByteArray()), "m" to TAtom("erlang"), "f" to TAtom("ok"),
        "a" to TInt(1), "args" to TList(listOf(TInt(1))), "opts" to TMap(emptyMap()))
    fun deepCall(k: Int, t: String = "call"): ByteArray = frame(base + mapOf("t" to TAtom(t), "args" to nest(k)))
    check("the nesting limit (NQ-28): tempus/2 frames 6, call, cast and result frames term_depth_max under the ceiling 128") {
        fun at(b: ByteArray, d: Int): String = kindAt(b, d).let { (k, why) -> if (k == null) "refused: $why" else k }
        eq(at(deepCall(6), 6), "call", "a call nested 6 under 6")
        eq(at(deepCall(7), 6), "refused: too_deep", "a call nested 7 under 6")
        eq(at(deepCall(7), TERM_DEPTH_CEILING), "call", "a call nested 7 under the ceiling (the connection's walk)")
        eq(kindOf(deepCall(7)).first, "call", "kindOf is the ceiling")
        eq(at(deepCall(12), 12), "call"); eq(at(deepCall(13), 12), "refused: too_deep")
        eq(at(deepCall(12, "cast"), 12), "cast"); eq(at(deepCall(12, "result"), 12), "result")
        eq(at(deepCall(4), 4), "call"); eq(at(deepCall(5), 4), "refused: too_deep", "a limit below 6 bounds a call below 6")
        // nested beyond what this extension's writer nests (64): the bytes by hand, #{t => call, args => [[...[ok]...]]}
        fun raw(k: Int): ByteArray {
            fun atom(a: String) = byteArrayOf(119, a.length.toByte()) + a.toByteArray()
            val open = ByteArray(5 * (k - 1)).also { b -> for (i in 0 until k - 1) { b[5 * i] = 108; b[5 * i + 4] = 1 } }
            return byteArrayOf(131.toByte(), 116, 0, 0, 0, 2) + atom("t") + atom("call") + atom("args") + open + atom("ok") + ByteArray(k - 1) { 106.toByte() }
        }
        eq(at(raw(7), 6), "refused: too_deep"); eq(at(raw(7), 7), "call", "the bytes by hand agree with the writer's")
        eq(at(raw(128), 128), "call"); eq(at(raw(129), 128), "refused: too_deep"); eq(at(raw(129), 500), "refused: too_deep", "the ceiling bounds the limit")
        eq(at(frame(mapOf("t" to TAtom("sample"), "store" to TAtom("tempus_edge"), "n" to nest(7))), TERM_DEPTH_CEILING), "refused: too_deep",
            "a sample nested 7 stays refused under the ceiling")
        eq(at(frame(mapOf("t" to TAtom("sample"), "store" to TAtom("tempus_edge"), "n" to nest(5))), 4), "sample", "a limit below 6 is not a sample's")
        // a reason found deeper than 6 is the deeper walk's
        eq(at(frame(base + mapOf("args" to TList(listOf(TList(listOf(TList(listOf(TList(listOf(TList(listOf(TList(listOf(TList(listOf(TAtom("nosuch"))))))))))))))))), 64),
            "refused: unknown_atom", "an atom no node holds at depth 8")
    }
    check("TRUST's request check (bees_trust_frame@parse_req): its order and its words") {
        fun what(fields: Map<String, Term>, d: Int = 6): String = parseRequest(frame(base + fields), d).let { if (it.what.isEmpty()) "ok ${it.kind} ${it.mfa}" else it.what }
        eq(what(emptyMap()), "ok call erlang:ok/1")
        eq(what(mapOf("t" to TAtom("cast"), "a" to TInt(0), "args" to TList(emptyList()))), "ok cast erlang:ok/0")
        eq(parseRequest(frame(base - "opts"), 6).what, "", "opts may be absent")
        eq(what(mapOf("ver" to TInt(2))), "t is not call or cast, or ver is not 1")
        eq(parseRequest(frame(base - "ver"), 6).what, "t is not call or cast, or ver is not 1")
        eq(what(mapOf("t" to TAtom("result"))), "t is not call or cast, or ver is not 1")
        eq(what(mapOf("req_id" to TBin(ByteArray(17)))), "req_id missing or not 1 to 16 bytes")
        eq(what(mapOf("req_id" to TBin(ByteArray(0)))), "req_id missing or not 1 to 16 bytes")
        eq(what(mapOf("req_id" to TInt(1))), "req_id missing or not 1 to 16 bytes")
        eq(what(mapOf("m" to TBin("erlang".toByteArray()))), "m or f is not an atom")
        eq(what(mapOf("a" to TInt(256))), "a is not an arity"); eq(what(mapOf("a" to TInt(-1))), "a is not an arity")
        eq(parseRequest(frame(base - "a"), 6).what, "a is not an arity")
        eq(what(mapOf("a" to TInt(2))), "args is not a list of a elements")
        eq(what(mapOf("args" to TAtom("ok"))), "args is not a list of a elements")
        eq(what(mapOf("opts" to TInt(1))), "opts is not a map")
        eq(what(mapOf("args" to nest(7))), "too_deep"); eq(what(mapOf("args" to nest(7)), 7), "ok call erlang:ok/1")
    }
    check("the forbidden guard (bees_trust_guard), the permission spec and pickPeer") {
        for ((m, f) in listOf("os" to "cmd", "erlang" to "halt", "erlang" to "binary_to_term", "tempus_edge" to "ok", "bees_x" to "y", "trust_x" to "y",
                "semp_x" to "y", "trpc" to "call", "gen_server" to "call", "timer" to "sleep")) eq(forbiddenMfa(m, f), true, "$m:$f")
        for ((m, f) in listOf("erlang" to "ok", "demo" to "add", "lists" to "reverse", "erlangx" to "halt")) eq(forbiddenMfa(m, f), false, "$m:$f")
        val spec = PermissionSpec.modules(mapOf("demo" to listOf("add" to 2), "calc" to null))
        eq(spec.permits("demo", "add", 2), true); eq(spec.permits("demo", "add", 1), false); eq(spec.permits("demo", "sub", 2), false)
        eq(spec.permits("calc", "anything", 9), true); eq(spec.permits("other", "add", 2), false)
        eq(PermissionSpec.NONE.permits("demo", "add", 2), false); eq(PermissionSpec.ANY.permits("demo", "add", 2), true)
        eq(pickPeer(emptyList(), 3), null)
        val es = listOf(Entry(0, Descriptor(ByteArray(64) { 1.toByte() }, ByteArray(1568), "a:1".toByteArray(), NO_TOKEN)),
            Entry(0, Descriptor(ByteArray(64) { 2.toByte() }, ByteArray(1568), "a:1".toByteArray(), NO_TOKEN)))
        eq(pickPeer(es, 3)?.id?.get(0), 2.toByte()); eq(pickPeer(es, -4)?.id?.get(0), 1.toByte()); eq(pickPeer(es, Long.MIN_VALUE)?.id?.get(0), 1.toByte())
    }
}

// ---------------------------------------------------------------- group 5: nodes of this extension together
private fun network() {
    val certs = Ids()
    val names = listOf("sentinel", "node", "other")
    val ports = names.map { ServerSocket(0).use { s -> s.localPort } }
    val ids = names.mapIndexed { k, n -> certs.identity(n, if (k == 0) "tempus_sentinel" else "tempus_edge", 1000, 3000, "127.0.0.1:${ports[k]}") }
    val idHex = ids.map { hex(it.peerId) }
    val producerPub = fixtureKey(0).pub
    val lines = names.map { Lines() }
    val timers = names.map { ManualTimers() }
    // the last view each node reported of each store
    val views = names.map { HashMap<String, List<Entry>>() }
    val nodes = ArrayList<TempusNode>()
    fun holds(k: Int, store: String, other: Int) = synchronized(views) { views[k][store].orEmpty().any { hex(it.d.id) == idHex[other] } }
    check("network: two edges that know only the sentinel's address and public key come to hold each other") {
        try {
            for (k in names.indices) {
                val config = TempusConfig(if (k == 0) "sentinel" else "edge", "127.0.0.1", ports[k],
                    if (k == 0) emptyList() else listOf(SentinelAddress("127.0.0.1", ports[0], "s")), StoreConfig(4, 3, 1000), StoreConfig(4, 2, 1000),
                    StoreConfig(4, 2, 1000), "k1".toByteArray(), producerPub, mapOf("s" to certs.pub("sentinel")), 3000, 4, 10000, "follow", null, "pause",
                    1000, 200, 800)
                nodes.add(TempusNode.start(config, ids[k], { _, e -> if (e is NodeEvent.ViewChanged) synchronized(views) { views[k][e.store] = e.entries } },
                    testEnvironment(TestClock(1500), timers[k], listOf(0L, 1L, 2L, 3L), lines[k])))
                // the node reads its clock at once, then listens and joins
                val ready = if (k == 0) "^join: no sentinel is configured$" else "^join: done$"
                lines[k].await(Regex(ready)) ?: throw AssertionError("${names[k]} did not write /$ready/: ${lines[k].snapshot()}")
            }
            // the second edge joined after the first and was given it by the sentinel; the first holds nobody yet
            eq(holds(2, "tempus_edge", 1), true, "the second edge holds the first after its join")
            eq(holds(1, "tempus_edge", 2), false, "the first edge holds the second after the joins")
            // the second edge's edge store ticks: it shuffles with the first, which so learns of it
            eq(timers[2].fire("tick tempus_edge"), true, "the second edge's tick was armed")
            eq(lines[2].await(Regex("^tick tempus_edge: shuffle (merged|failed)$")), "tick tempus_edge: shuffle merged")
            // the first edge took the second into its view before it answered
            eq(holds(1, "tempus_edge", 2), true, "the first edge holds the second")
            for (k in 1..2) eq(holds(k, "tempus_sentinel", 0), true, "${names[k]} holds the sentinel")
            eq(holds(0, "tempus_edge", 1) && holds(0, "tempus_edge", 2), true, "the sentinel holds both edges")
            for (k in names.indices) for ((store, v) in synchronized(views) { HashMap(views[k]) }) {
                val vid = v.map { hex(it.d.id) }
                eq(v.size <= 4 && vid.toSet().size == v.size && idHex[k] !in vid, true, "the view of $store at ${names[k]}")
            }
        } finally {
            for (n in nodes) n.close()
        }
    }
}

// ---------------------------------------------------------------- group 6: calls between tempus nodes
private fun calls() {
    val certs = Ids()
    // S a sentinel; B a tempus node that serves calls (term_depth_max 12); N one that serves none; A the caller
    val names = listOf("sentinel", "node", "other", "x1")
    val (S, B, N, A) = listOf(0, 1, 2, 3)
    val ports = names.map { ServerSocket(0).use { s -> s.localPort } }
    val ids = names.mapIndexed { k, n -> certs.identity(n, if (k == S) "tempus_sentinel" else "tempus_edge", 1000, 3000, "127.0.0.1:${ports[k]}") }
    val producerPub = fixtureKey(0).pub
    val lines = names.map { Lines() }
    val timers = names.map { ManualTimers() }
    val views = names.map { HashMap<String, List<Entry>>() }
    val nodes = arrayOfNulls<TempusNode>(names.size)
    fun holds(k: Int, other: Int) = synchronized(views) { views[k]["tempus_edge"].orEmpty().any { it.d.id.contentEquals(ids[other].peerId) } }
    val a16 = hex(ids[A].peerId).take(16)
    val b8 = hex(ids[B].peerId).take(8)
    val n8 = hex(ids[N].peerId).take(8)
    fun nest(k: Int): Term = if (k == 1) TAtom("ok") else TList(listOf(nest(k - 1)))
    val demo = listOf(
        ExportedFunction("demo", "add", 2, { a -> if (a.all { it is TInt }) null else "bad_variant" }, { a -> TInt((a[0] as TInt).value + (a[1] as TInt).value) }),
        ExportedFunction("demo", "note", 1, { null }, { TAtom("ok") }),
        ExportedFunction("demo", "wait", 0, { null }, { TAtom("ok") }),
        ExportedFunction("demo", "fail", 0, { null }, { TAtom("ok") }))
    val handler = CallHandler { _, rq -> when (rq.mfa) { "demo:wait/0" -> {}; "demo:fail/0" -> rq.fail("no"); else -> rq.run() } }
    fun config(k: Int): TempusConfig = TempusConfig(if (k == S) "sentinel" else "edge", "127.0.0.1", ports[k],
        if (k == S) emptyList() else listOf(SentinelAddress("127.0.0.1", ports[S], "s")), StoreConfig(4, 3, 1000), StoreConfig(4, 2, 1000),
        StoreConfig(4, 2, 1000), "k1".toByteArray(), producerPub, mapOf("s" to certs.pub("sentinel")), 3000, 4, 10000, "follow", null, "pause",
        1000, 200, 800, termDepthMax = if (k == B) 12 else null,
        edgeSpec = if (k == B) PermissionSpec.modules(mapOf("demo" to null)) else PermissionSpec.NONE)
    fun req(kind: String, rid: String, m: String, f: String, args: List<Term>) = termRequestFrame(kind, rid.toByteArray(), m, f, args)
    fun call(to: Int, body: ByteArray): CallOutcome = nodes[A]!!.call("tempus_edge", ids[to].descriptor(), body).get(20, java.util.concurrent.TimeUnit.SECONDS)
    fun closed(o: CallOutcome, why: String, removed: Boolean = false) {
        if (o !is CallOutcome.Closed) throw AssertionError("answered, wanted closed $why")
        eq(o.why, why, "the outcome's word"); eq(o.removed, removed, "removed")
    }
    fun line(k: Int, pattern: String) = lines[k].await(Regex(pattern)) ?: throw AssertionError("${names[k]} did not write /$pattern/: ${lines[k].snapshot().takeLast(6)}")
    fun bLine(event: String, what: String) = line(B, "^\\[tempus audit\\] $event peer=$a16 ${Regex.escape(what)} a\\d+$")
    try {
        check("calls: a sentinel, a tempus node that serves calls, one that serves none and a caller start and join; the caller holds both") {
            for (k in names.indices) {
                val env = testEnvironment(TestClock(1500), timers[k], listOf(0L, 1L, 2L, 3L), lines[k])
                val listener = NodeListener { _, e -> if (e is NodeEvent.ViewChanged) synchronized(views) { views[k][e.store] = e.entries } }
                nodes[k] = if (k == B) TempusNode.serve(config(k), ids[k], listener, demo, ServeLimits(100, 16, 1000, 60000, 4, 8, 2000), handler, env)
                    else TempusNode.start(config(k), ids[k], listener, env)
                line(k, if (k == S) "^join: no sentinel is configured$" else "^join: done$")
            }
            eq(holds(A, B) && holds(A, N), true)
        }
        check("calls: a call served by a tempus node: admitted, run, answered (bridge_ events, NQ-29)") {
            val o = call(B, req("call", "r1", "demo", "add", listOf(TInt(2), TInt(3))))
            if (o !is CallOutcome.Answered) throw AssertionError("not answered: ${(o as CallOutcome.Closed).why}")
            eq(readResult(o.body).value, TInt(5)); eq(String(readResult(o.body).reqId), "r1")
            line(A, "^call: to $b8 at 127\\.0\\.0\\.1:${ports[B]} d\\d+$"); line(A, "^call: $b8 answered d\\d+$")
            bLine("bridge_admitted", "call demo:add/2"); bLine("bridge_done", "answered")
        }
        check("calls: a cast is closed when it has run; the callee stays") {
            closed(call(B, req("cast", "r2", "demo", "note", listOf(TInt(7)))), "closed_by_peer")
            line(A, "^call: $b8 closed, closed_by_peer d\\d+$")
            bLine("bridge_admitted", "cast demo:note/1"); bLine("bridge_done", "the cast ran")
        }
        check("calls: the table's refusals in order, each raising the caller's score") {
            closed(call(B, req("call", "r3", "tempus_edge", "ok", emptyList())), "closed_by_peer")
            bLine("forbidden_mfa", "tempus_edge:ok/0"); bLine("bridge_score", "raised to 1 by forbidden_mfa")
            closed(call(B, req("call", "r4", "erlang", "ok", emptyList())), "closed_by_peer")
            bLine("permission_denied", "erlang:ok/0"); bLine("bridge_score", "raised to 2 by permission_denied")
            closed(call(B, req("call", "r5", "demo", "ok", emptyList())), "closed_by_peer")
            bLine("permission_denied", "demo:ok/0 is not in the program"); bLine("bridge_score", "raised to 3 by permission_denied")
            closed(call(B, req("call", "r6", "demo", "add", listOf(TBin(byteArrayOf(1)), TInt(3)))), "closed_by_peer")
            bLine("protocol_error", "demo:add/2: args refused bad_variant"); bLine("bridge_score", "raised to 4 by protocol_error")
        }
        check("calls: term_depth_max 12 on the callee: 12 passes, 13 is refused before anything is decoded (NQ-28)") {
            closed(call(B, req("call", "r7", "demo", "note", listOf(nest(12)))), "closed_by_peer")
            bLine("protocol_error", "not a request: too_deep"); bLine("bridge_score", "raised to 5 by protocol_error")
            eq(call(B, req("call", "r8", "demo", "note", listOf(nest(11)))) is CallOutcome.Answered, true, "nested 12")
            bLine("bridge_admitted", "call demo:note/1"); bLine("bridge_done", "answered"); bLine("bridge_score", "lowered to 4")
        }
        check("calls: a failed function and the call timeout close with no reply and raise the score") {
            closed(call(B, req("call", "r9", "demo", "fail", emptyList())), "closed_by_peer")
            bLine("user_code_error", "the function failed"); bLine("bridge_score", "raised to 5")
            val f = nodes[A]!!.call("tempus_edge", ids[B].descriptor(), req("call", "r10", "demo", "wait", emptyList()))
            bLine("bridge_admitted", "call demo:wait/0")
            while (timers[B].fire("call timeout")) { }
            closed(f.get(20, java.util.concurrent.TimeUnit.SECONDS), "closed_by_peer")
            bLine("timeout", "the call took longer than call_timeout_ms"); bLine("bridge_score", "raised to 6")
        }
        check("calls: a tempus node that serves no call: permission_denied m:f/arity, TRUST's words, the walk at 6 (NQ-25)") {
            closed(call(N, req("call", "r1", "erlang", "ok", listOf(TInt(1)))), "closed_by_peer")
            line(N, "^\\[tempus audit\\] permission_denied peer=$a16 erlang:ok/1 a\\d+$")
            line(A, "^call: $n8 closed, closed_by_peer d\\d+$")
            val bad = etfEncode(TMap(mapOf("t" to TAtom("cast"), "ver" to TInt(2), "req_id" to TBin("r2".toByteArray()), "m" to TAtom("erlang"),
                "f" to TAtom("ok"), "a" to TInt(0), "args" to TList(emptyList()))), EtfProfile.TRUST)
            closed(call(N, bad), "closed_by_peer")
            line(N, "^\\[tempus audit\\] protocol_error peer=$a16 t is not call or cast, or ver is not 1 a\\d+$")
            closed(call(N, req("call", "r3", "erlang", "ok", listOf(nest(6)))), "closed_by_peer")
            line(N, "^\\[tempus audit\\] protocol_error peer=$a16 not a request: too_deep a\\d+$")
            eq(lines[N].snapshot().none { it.contains("bridge_") }, true, "nothing is scored")
        }
        check("calls: a call not made, with the Silica node's words") {
            fun notMade(o: CallOutcome, why: String) { closed(o, why); line(A, "^call: not made: ${Regex.escape(why)}$") }
            val d = ids[B].descriptor()
            notMade(nodes[A]!!.call("tempus_sentinel", d, req("call", "r1", "erlang", "ok", emptyList())).get(), "a call goes to a tempus node or a bridge")
            notMade(nodes[A]!!.call("tempus_edge", Descriptor(d.id.copyOf(10), d.pub, d.addr, d.token), req("call", "r1", "erlang", "ok", emptyList())).get(),
                "the callee's descriptor does not read")
            notMade(nodes[A]!!.call("tempus_edge", Descriptor(d.id, d.pub, "localhost:1".toByteArray(), d.token), req("call", "r1", "erlang", "ok", emptyList())).get(),
                "the callee's address is not one this build dials")
            val o = nodes[S]!!.call("tempus_edge", d, req("call", "r1", "erlang", "ok", emptyList())).get()
            closed(o, "only a tempus node calls"); line(S, "^call: not made: only a tempus node calls$")
        }
        check("calls: a callee that cannot be dialed is removed from the store, and the call returns closed (NQ-24)") {
            nodes[B]!!.close()
            closed(call(B, req("call", "r11", "demo", "add", listOf(TInt(1), TInt(1)))), "connect_failed", true)
            line(A, "^call: $b8 closed, connect_failed d\\d+$"); line(A, "^call: $b8 is removed from the tempus_edge store$")
            eq(holds(A, B), false, "the view no longer holds it"); eq(holds(A, N), true, "the other stays")
            eq(nodes[A]!!.sample("tempus_edge", 3).get().none { it.d.id.contentEquals(ids[B].peerId) }, true, "a sample does not give it")
        }
    } finally {
        for (n in nodes) n?.close()
    }
}

// ---------------------------------------------------------------- group 7: who called (ServedCall.peerId, peerType)
/**
 * TEST ONLY: dial the node at port (whose key is nodeKey) as `me` and send an advert whose id is `claimed` (with me's own pub, token and
 * address), then `request`, as no client would. The kind of what came back after the node's own advert, or "closed".
 */
private fun forgedAdvert(port: Int, me: Identity, nodeKey: ByteArray, claimed: ByteArray, request: ByteArray): String {
    val socket = Socket()
    socket.connect(hostPort("127.0.0.1:$port"), 5000)
    val deadline = System.nanoTime() + 5_000_000_000L
    val conn = Conn(pqOpen(socket, me, deadline, nodeKey), deadline)
    try {
        val d = me.descriptor()
        conn.send(frame(advert(Descriptor(claimed, d.pub, d.addr, d.token))))
        val theirs = conn.read()
        if (theirs !is Read.Frame || kindOf(theirs.body).first != "advert") return "no advert from the node"
        conn.send(frame(request))
        return when (val r = conn.read()) { is Read.Frame -> "a frame: " + kindOf(r.body).first; else -> "closed" }
    } finally {
        conn.close()
    }
}

private fun whoCalled() {
    val certs = Ids()
    // B a tempus node that serves calls, whose application keeps every request it is handed; A and C call it
    val names = listOf("node", "x1", "other")
    val (B, A, C) = listOf(0, 1, 2)
    val ports = names.map { ServerSocket(0).use { s -> s.localPort } }
    val ids = names.mapIndexed { k, n -> certs.identity(n, "tempus_edge", 1000, 3000, "127.0.0.1:${ports[k]}") }
    val producerPub = fixtureKey(0).pub
    val lines = Lines()
    val handed = java.util.Collections.synchronizedList(ArrayList<ServedCall>())
    val add = ExportedFunction("demo", "add", 2, { a -> if (a.all { it is TInt }) null else "bad_variant" }, { a -> TInt((a[0] as TInt).value + (a[1] as TInt).value) })
    val config = TempusConfig("edge", "127.0.0.1", ports[B], listOf(SentinelAddress("127.0.0.1", ServerSocket(0).use { it.localPort }, "s")),
        StoreConfig(4, 3, 1000), StoreConfig(4, 2, 1000), StoreConfig(4, 2, 1000), "k1".toByteArray(), producerPub, mapOf("s" to certs.pub("sentinel")),
        3000, 4, 10000, "follow", null, "pause", 1000, 200, 800, termDepthMax = 6, edgeSpec = PermissionSpec.modules(mapOf("demo" to null)))
    val verifier = Verifier(producerPub, "k1".toByteArray(), { 1500L }, 10, emptyList())
    fun send(k: Int, rq: Request) = dial("127.0.0.1:${ports[B]}", ids[B].pub, ids[k], verifier, rq, Settings(5000, 3))
    fun call(k: Int, rid: String) = send(k, Request.Call(rid.toByteArray(), "demo", "add", listOf(TInt(1), TInt(2)), EtfProfile.TRUST))
    var b: TempusNode? = null
    try {
        check("who called: each ServedCall carries the admitted caller's peer id (SHA-512 of its key, 64 bytes) and its token's type") {
            b = TempusNode.serve(config, ids[B], NodeListener { _, _ -> }, listOf(add), ServeLimits(100, 16, 1000, 60000, 4, 8, 2000),
                CallHandler { _, rq -> handed.add(rq); rq.run() }, testEnvironment(TestClock(1500), ManualTimers(), listOf(0L, 1L, 2L, 3L), lines))
            lines.await(Regex("listening on")) ?: throw AssertionError("B did not listen: ${lines.snapshot()}")
            eq(call(A, "r1").what, "reply", "A's first call")
            eq(call(A, "r2").what, "reply", "A's second call")
            eq(call(C, "r3").what, "reply", "C's call")
            eq(send(A, Request.Cast("r4".toByteArray(), "demo", "add", listOf(TInt(1), TInt(2)), EtfProfile.TRUST)).what, "closed", "A's cast")
            lines.await(Regex("bridge_done .* the cast ran")) ?: throw AssertionError("the cast did not run")
            val h = synchronized(handed) { ArrayList(handed) }
            eq(h.size, 4, "requests handed")
            eq(hex(h[0].peerId), hex(sha512(ids[A].pub)), "the peer id is the SHA-512 of the caller's public key")
            eq(h[0].peerId.size, 64, "64 bytes")
            eq(hex(h[1].peerId), hex(h[0].peerId), "the same peer, the same id")
            eq(hex(h[2].peerId), hex(ids[C].peerId), "the other peer's id")
            eq(h[2].peerId.contentEquals(h[0].peerId), false, "another peer, another id")
            eq(h.map { it.peerType }.toSet(), setOf("tempus_edge"), "the type is the token's type")
            eq(listOf(h[3].kind, hex(h[3].peerId), h[3].peerType), listOf("cast", hex(ids[A].peerId), "tempus_edge"), "a cast carries them too")
        }
        check("who called: a peer whose advert claims another's id is refused at admission and never reaches the application") {
            val body = termRequestFrame("call", "r5".toByteArray(), "demo", "add", listOf(TInt(1), TInt(1)))
            eq(forgedAdvert(ports[B], ids[C], ids[B].pub, ids[A].peerId, body), "closed", "the forger is closed on")
            // the audit line names the PROVEN caller (the SHA-512 of the key of its handshake), never the id it claimed
            val forger = hex(ids[C].peerId.copyOf(8))
            val claimed = hex(ids[A].peerId.copyOf(8))
            lines.await(Regex("^\\[tempus audit\\] admission_refused peer=$forger id is not the SHA-512 of pub a\\d+$"))
                ?: throw AssertionError("no admission refusal that names the forger's proven id: ${lines.snapshot().takeLast(4)}")
            Thread.sleep(200)
            eq(lines.snapshot().none { it.contains("admission_refused peer=$claimed") }, true, "no line names the claimed id")
            eq(handed.size, 4, "nothing more was handed to the application")
        }
    } finally {
        b?.close()
    }
}

// ---------------------------------------------------------------- group 8: the callee is checked before the request is sent
private fun expectedPeer() {
    val certs = Ids()
    // S a sentinel; D a tempus node that serves calls; B a tempus node that advertises D's address; A the caller
    val names = listOf("sentinel", "node", "x1", "other")
    val (S, D, B, A) = listOf(0, 1, 2, 3)
    val ports = names.map { ServerSocket(0).use { s -> s.localPort } }
    val advertised = listOf(ports[S], ports[D], ports[D], ports[A])
    val ids = names.mapIndexed { k, n -> certs.identity(n, if (k == S) "tempus_sentinel" else "tempus_edge", 1000, 3000, "127.0.0.1:${advertised[k]}") }
    val producerPub = fixtureKey(0).pub
    val lines = names.map { Lines() }
    val handed = java.util.Collections.synchronizedList(ArrayList<ServedCall>())
    val add = ExportedFunction("demo", "add", 2, { a -> if (a.all { it is TInt }) null else "bad_variant" }, { a -> TInt((a[0] as TInt).value + (a[1] as TInt).value) })
    fun config(k: Int): TempusConfig = TempusConfig(if (k == S) "sentinel" else "edge", "127.0.0.1", ports[k],
        if (k == S) emptyList() else listOf(SentinelAddress("127.0.0.1", ports[S], "s")), StoreConfig(4, 3, 1000), StoreConfig(4, 2, 1000),
        StoreConfig(4, 2, 1000), "k1".toByteArray(), producerPub, mapOf("s" to certs.pub("sentinel")), 3000, 4, 10000, "follow", null, "pause",
        1000, 200, 800, termDepthMax = if (k == D) 6 else null,
        edgeSpec = if (k == D) PermissionSpec.modules(mapOf("demo" to null)) else PermissionSpec.NONE)
    val nodes = arrayOfNulls<TempusNode>(names.size)
    val b8 = hex(ids[B].peerId).take(8)
    val d8 = hex(ids[D].peerId).take(8)
    fun body(rid: String) = termRequestFrame("call", rid.toByteArray(), "demo", "add", listOf(TInt(1), TInt(2)))
    try {
        check("expected peer: a callee whose descriptor names another node's address is not reached: no session, the callee removed, the other node handed nothing") {
            for (k in names.indices) {
                val env = testEnvironment(TestClock(1500), ManualTimers(), listOf(0L, 1L, 2L, 3L), lines[k])
                nodes[k] = if (k == D) TempusNode.serve(config(k), ids[k], NodeListener { _, _ -> }, listOf(add), ServeLimits(100, 16, 1000, 60000, 4, 8, 2000),
                    CallHandler { _, rq -> handed.add(rq); rq.run() }, env)
                    else TempusNode.start(config(k), ids[k], NodeListener { _, _ -> }, env)
                val ready = if (k == S) "^join: no sentinel is configured$" else "^join: done$"
                lines[k].await(Regex(ready)) ?: throw AssertionError("${names[k]} did not write /$ready/: ${lines[k].snapshot()}")
            }
            val held = nodes[A]!!.sample("tempus_edge", 3).get().map { it.d }
            val b = held.firstOrNull { it.id.contentEquals(ids[B].peerId) } ?: throw AssertionError("A does not hold B")
            eq(String(b.addr), "127.0.0.1:${ports[D]}", "B's descriptor names D's address")
            // A dials D's address with B's key: only the holder of the key dialed completes the handshake, and D is not it
            val o = nodes[A]!!.call("tempus_edge", b, body("x1")).get(20, java.util.concurrent.TimeUnit.SECONDS)
            if (o !is CallOutcome.Closed) throw AssertionError("answered, wanted closed")
            eq(o.why to o.removed, "connect_failed" to true, "the outcome")
            lines[A].await(Regex("^\\[tempus audit\\] (pq_refused|closed_by_peer) peer=- .* d\\d+$|^call: $b8 closed, connect_failed d\\d+$"))
                ?: throw AssertionError("no line of the failed call: ${lines[A].snapshot().takeLast(4)}")
            lines[A].await(Regex("^call: $b8 is removed from the tempus_edge store$")) ?: throw AssertionError("no removal line")
            eq(nodes[A]!!.sample("tempus_edge", 3).get().none { it.d.id.contentEquals(ids[B].peerId) }, true, "B is gone from A's store")
            lines[D].await(Regex("^\\[tempus audit\\] pq_refused peer=- the session engine refused a handshake message or a transport message; the connection is closed a\\d+$"))
                ?: throw AssertionError("D wrote no pq_refused: ${lines[D].snapshot().takeLast(4)}")
            eq(handed.size, 0, "D's application was handed nothing")
            eq(lines[D].snapshot().none { it.contains("bridge_") }, true, "D's table saw nothing, no score")
        }
        check("expected peer: a descriptor whose id is not its key's is dialed by its key, and the node that answers is not the callee: closed before the request, nothing sent") {
            // D's key and address under B's id: the handshake completes with D, whose id admission establishes
            val d = ids[D].descriptor()
            val forged = Descriptor(ids[B].peerId, d.pub, d.addr, d.token)
            val o = nodes[A]!!.call("tempus_edge", forged, body("x3")).get(20, java.util.concurrent.TimeUnit.SECONDS)
            if (o !is CallOutcome.Closed) throw AssertionError("answered, wanted closed")
            eq(o.why to o.removed, "not the expected peer" to true, "the outcome")
            lines[A].await(Regex("^call: to $b8 at 127\\.0\\.0\\.1:${ports[D]} d\\d+: not the expected peer \\(answered by $d8\\)$"))
                ?: throw AssertionError("no line naming both ids: ${lines[A].snapshot().takeLast(4)}")
            Thread.sleep(200)
            eq(handed.size, 0, "D's application was handed nothing")
        }
        check("expected peer: a call to the node at its own address is answered as before") {
            val o = nodes[A]!!.call("tempus_edge", ids[D].descriptor(), body("x2")).get(20, java.util.concurrent.TimeUnit.SECONDS)
            if (o !is CallOutcome.Answered) throw AssertionError("not answered: ${(o as CallOutcome.Closed).why}")
            eq(readResult(o.body).value, TInt(3))
            eq(handed.size, 1, "D's application was handed the call")
        }
    } finally {
        for (n in nodes) n?.close()
    }
}

fun main(argv: Array<String>) {
    val root = Path.of(argv.getOrElse(0) { "." })
    if (argv.size < 3) { println("FAIL  usage: NodeTestMainKt BEES_ROOT MODEL_CASES FIXTURE_CASES"); exitProcess(1) }
    val missing = OpenSsl.missing()
    if (missing.isNotEmpty()) { println("FAIL  $missing"); exitProcess(1) }
    val cases = FixtureCases(Path.of(argv[2]))
    models(Path.of(argv[1]))
    clockGolden(root)
    configuration(root)
    admission(root, cases)
    walk()
    network()
    callConfiguration()
    calls()
    whoCalled()
    expectedPeer()
    println("$passed passed, $failed failed")
    exitProcess(if (failed == 0) 0 else 1)
}
