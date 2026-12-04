// A usable example, to be used carefully. See README.md beside the lib directory.
//
// Calls between tempus nodes (owner's rulings of 2026-11-30: OQ-26, NQ-24 to NQ-29; development-plan/tempus-design.md
// sections 7, 9 and 17.8). Serving: a tempus node started with TempusNode.serve takes `call` and `cast` from tempus
// nodes, with the per-peer table, the order of checks and the audit lines of the Silica table actor
// (src/tempus/bees_tempus_bridge.silica, tbr and trq), which a Silica bridge and a Silica tempus node that serves
// (src/tempus/bees_tempus_serve.part) both run. Its audit events keep their `bridge_` names on a tempus node (ruling
// NQ-29): they are the events of the one table, whichever node keeps it. Calling: TempusNode.call (Node.kt), the
// Silica node's tempus_node_call. Everything here runs on the node's own thread but the worker of a request.
package bees.tempus

import java.util.concurrent.atomic.AtomicBoolean

/**
 * One function a tempus node exports: what bees_trust_mfa (tools/bees_trust_gen.py mfa) is in a Silica program.
 * module, function, arity  the name callers give (m:f/arity)
 * checkArgs   the type check of the arguments (bees_trust_mfa@check_args): null when they have the declared types,
 *             else the reason, an atom's spelling such as "bad_variant"; it must return soon and must not fail
 * run         the function itself (bees_trust_mfa@run), in a worker of its own: its value is a call's result; it fails
 *             by throwing, which fails only that worker (D2), and the caller learns only that the connection closed
 * atoms       atoms the arguments may hold, beside the module's and the function's names: a node refuses a frame that
 *             names an atom it does not hold (unknown_atom), as a Silica program refuses one outside its atoms files
 */
class ExportedFunction(val module: String, val function: String, val arity: Int, val checkArgs: (List<Term>) -> String?,
                       val run: (List<Term>) -> Term, val atoms: Set<String> = emptySet()) {
    init {
        require(module.isNotEmpty() && function.isNotEmpty()) { "a module and a function are atoms" }
        require(arity in 0..255) { "an arity is 0 to 255" }
    }

    val mfa: String get() = "$module:$function/$arity"
}

/**
 * The bounds of a node that serves calls: the record a bridge's application passes (ruling NQ-29, as OQ-25 for a
 * bridge), the application's values with no defaults, each refused above its literal ceiling (design 17.5).
 */
class ServeLimits(val scoreLimit: Long, val tableSize: Int, val rate: Long, val rateIntervalMs: Long, val inflightPerPeer: Int,
                  val inflightTotal: Int, val callTimeoutMs: Long) {
    /** Why the start is refused, or null: bees_tempus_bridge@lim_why, the same checks in the same order and words. */
    fun refusal(): String? = when {
        scoreLimit < 0 -> "score_limit is below 0"
        tableSize < 1 || tableSize > 4096 -> "table_size is not 1 to 4096"
        rate < 1 || rate > 1000000 -> "rate is not 1 to 1000000"
        rateIntervalMs < 1 || rateIntervalMs > 3600000 -> "rate_interval_ms is not 1 to 3600000"
        inflightPerPeer < 1 || inflightPerPeer > 64 -> "inflight_per_peer is not 1 to 64"
        inflightTotal < 1 || inflightTotal > 64 -> "inflight_total is not 1 to 64"
        callTimeoutMs < 1 || callTimeoutMs > 3600000 -> "call_timeout_ms is not 1 to 3600000"
        else -> null
    }
}

/** The start of a node that serves calls was refused. why is the text after "serve: boot refused: ". */
class ServeRefused(val why: String) : Exception("serve: boot refused: $why")

/**
 * The application of a node that serves calls is told every admitted call or cast (the Silica op 90), on the node's own
 * thread, and answers it exactly once with result, fail or run. It must return soon; it may answer later, from any thread.
 */
fun interface CallHandler {
    fun onCall(node: TempusNode, request: ServedCall)
}

/**
 * One admitted call or cast (the Silica request actor trq). Exactly one answer counts; a second is ignored:
 * result(value)  a call's result (a cast's end): a value the application computed, or one a call of its own brought back
 * fail(why)      the function failed: the connection closes with no reply (no error body crosses)
 * run()          the node runs the exported function in a worker of its own (bees_trust_work@twork)
 * There is no fourth answer: a tempus node has no TRUST side. Whatever the answer, the call timeout bounds it.
 */
class ServedCall internal constructor(private val table: ServeTable, internal val id: String, internal val reqId: ByteArray,
                                      val kind: String, val function: ExportedFunction, val args: List<Term>, internal val cid: Int,
                                      private val caller: ByteArray, val peerType: String, internal val reply: (ByteArray?) -> Unit) {
    /** m:f/arity, as the audit lines write it */
    val mfa: String get() = function.mfa
    /**
     * The admitted caller's peer id: the SHA-512 of the Ed25519 key it proved in the TLS handshake (64 bytes; a copy).
     * It is the id admission established, never an id a frame or an advert claims. peerType is the caller's type as
     * its token states it: "tempus_edge", "tempus_bridge" or "tempus_sentinel".
     */
    val peerId: ByteArray get() = caller.copyOf()
    private val answered = AtomicBoolean(false)
    internal var told = false

    /**
     * The result. For a call it is written as TRUST's result frame in the TRUST profile, before the answer counts: a
     * value that profile cannot carry throws IllegalArgumentException and the application may still answer otherwise.
     * For a cast the value is not sent: a cast has no reply.
     */
    fun result(value: Term) {
        val body = if (kind == "call") resultFrame(reqId, value) else ByteArray(0)
        if (!answered.compareAndSet(false, true)) return
        table.told(this, 0, body)
    }

    fun fail(why: String) {
        if (!answered.compareAndSet(false, true)) return
        table.told(this, 1, ByteArray(0))
    }

    fun run() {
        if (!answered.compareAndSet(false, true)) return
        Thread.ofVirtual().name("tempus-work-a$cid").start {
            val (how, body) = try {
                val value = function.run(args)
                0 to (if (kind == "call") resultFrame(reqId, value) else ByteArray(0))
            } catch (e: Exception) {
                1 to ByteArray(0)
            }
            table.told(this, how, body)
        }
    }
}

/** What a call this node made came to (the Silica node's 88 and 89). */
sealed class CallOutcome {
    /** The callee answered with a result within this node's term_depth_max: its body (readResult reads it). */
    class Answered(val body: ByteArray) : CallOutcome()

    /**
     * Anything else. No error body crosses, so `why` is this node's own word: the connection's event, or why the call
     * was not made. removed: the callee could not be dialed, failed the handshake or admission, or timed out, and its
     * entry was dropped from the store as a dead partner's is (ruling NQ-24). Nothing is repeated.
     */
    class Closed(val why: String, val removed: Boolean) : CallOutcome()
}

/**
 * The entry draw mod n of a sample's n entries, null when there is none: how an application picks a callee from
 * TempusNode.sample with no policy of its own (bees_tempus_client@pick_peer). The draw is the application's.
 */
fun pickPeer(entries: List<Entry>, draw: Long): Descriptor? {
    if (entries.isEmpty()) return null
    var k = (if (draw < 0) -draw else draw) % entries.size
    if (k < 0) k += entries.size
    return entries[k.toInt()].d
}

// ---------------------------------------------------------------- the forbidden guard (bees_trust_guard@forbidden)
private val BANNED_MODULES = setOf(
    "unicode", "erl_parse", "erl_scan", "erl_eval", "epp", "compile", "code", "rpc", "erpc", "trpc", "erl_ddll", "os", "file", "filelib",
    "filename", "disk_log", "dets", "mnesia", "gen_tcp", "gen_udp", "ssl", "inet", "inet_tcp", "inet_udp", "ssh", "inets", "httpd", "httpc",
    "socket", "http_uri", "init", "persistent_term", "global", "net_adm", "net_kernel", "pg", "sys", "dbg", "logger", "gen_server", "gen_statem",
    "gen_fsm", "gen_event", "supervisor", "supervisor_bridge", "application", "ets", "prim_file", "prim_inet", "erl_prim_loader", "zip", "erl_tar",
    "zlib", "re", "io", "io_lib", "timer")
private val BANNED_ERLANG = setOf(
    "list_to_atom", "list_to_existing_atom", "binary_to_atom", "binary_to_existing_atom", "binary_to_term", "load_nif", "open_port", "port_command",
    "ports", "port_info", "port_control", "halt", "system_flag", "garbage_collect", "apply", "spawn", "spawn_link", "spawn_monitor", "spawn_opt",
    "send", "exit", "trace", "trace_pattern", "system_monitor", "system_profile", "loaded", "preloaded", "process_flag", "group_leader",
    "process_info", "processes", "register", "unregister", "registered", "whereis", "set_cookie", "system_info", "statistics", "send_after",
    "start_timer", "cancel_timer")

/**
 * Whether m:f is forbidden whatever a spec says: SEMP's default deny map, BEES's own namespaces and the trust_, semp_,
 * tempus_, bees_ and trpc prefixes, every arity (src/trust/bees_trust_guard.silica, the same lists).
 */
fun forbiddenMfa(module: String, function: String): Boolean =
    module.startsWith("trust_") || module.startsWith("semp_") || module.startsWith("tempus_") || module.startsWith("bees_") || module.startsWith("trpc") ||
        module in BANNED_MODULES || (module == "erlang" && function in BANNED_ERLANG)

// ---------------------------------------------------------------- the per-peer table (design 17.5; tbr)
/** One peer of the table: its id (hex), its token's expiry, its score, its rate window and its requests in flight. */
private class PeerEntry(val id: String, var exp: Long, var sc: Long, var w0: Long, var wn: Long, var inf: Int)

/**
 * The table of a node that serves calls, kept on the node's thread. The checks of an admitted call or cast, in the
 * table actor's order, each refusal closing with no reply and writing one audit line: the score above the limit (no
 * change), the node's requests in flight at their bound (no change), the peer's in flight (+1), the peer's rate (+1),
 * TRUST's request frame (+1), the forbidden guard (+1), the spec of the peer's type (+1), the function in the table
 * (+1), its arguments' types (+1). The score follows TRUST's rule: +1 on a refusal, a failure or a timeout, -1 on
 * success, floor 0. An entry lives until its token expires (pruned at each request); when the table is full the entry
 * whose token expires first is dropped.
 */
internal class ServeTable(private val node: TempusNode, private val config: TempusConfig, private val functions: List<ExportedFunction>,
                          private val lim: ServeLimits, private val handler: CallHandler, private val say: (String) -> Unit,
                          private val after: (Long, String, () -> Unit) -> Unit, private val post: (() -> Unit) -> Unit) {
    private val tab = ArrayList<PeerEntry>()
    private var tot = 0

    private fun audit(id: String, event: String, what: String, cid: Int) = say("[tempus audit] $event peer=${id.take(16)} $what a$cid")

    private fun nowMs(): Long = System.nanoTime() / 1_000_000

    private fun find(id: String): PeerEntry? = tab.firstOrNull { it.id == id }

    /** The entries whose token has expired leave, one line each (the Silica list is pruned from its end). */
    private fun prune(now: Long, cid: Int) {
        for (e in tab.reversed()) if (now >= e.exp && e.inf == 0) {
            audit(e.id, "bridge_forgot", "its token has expired", cid)
            tab.remove(e)
        }
    }

    /** The request's entry: found (its expiry the later of the two), or new (the table full: the one that expires first goes). */
    private fun entryOf(id: String, exp: Long, ms: Long, cid: Int): PeerEntry {
        find(id)?.let { p -> if (exp > p.exp) p.exp = exp; return p }
        if (tab.size >= lim.tableSize) {
            var o: PeerEntry? = null
            for (h in tab) if (o == null || h.exp < o.exp) o = h
            audit(o!!.id, "bridge_table_full", "dropped: its token expires first", cid)
            tab.remove(o)
        }
        return PeerEntry(id, exp, 0, ms, 0, 0).also { tab.add(it) }
    }

    private fun refuse(p: PeerEntry, event: String, what: String, up: Int, cid: Int, reply: (ByteArray?) -> Unit) {
        p.sc += up
        audit(p.id, event, what, cid)
        if (up > 0) audit(p.id, "bridge_score", "raised to ${p.sc} by $event", cid)
        reply(null)
    }

    /** An admitted peer's call or cast (82): body, the peer and its type, the connection, the node's clock. */
    fun request(body: ByteArray, peer: Descriptor, typ: String, cid: Int, now: Long, atoms: Set<String>, reply: (ByteArray?) -> Unit) {
        val id = hex(peer.id)
        val exp = try { readToken(peer.token).exp } catch (e: Refused) { 0L }
        val ms = nowMs()
        prune(now, cid)
        val p = entryOf(id, exp, ms, cid)
        if (p.sc > lim.scoreLimit) return refuse(p, "bridge_refused", "score ${p.sc} is above the limit ${lim.scoreLimit}", 0, cid, reply)
        if (tot >= lim.inflightTotal) return refuse(p, "bridge_busy", "the bridge's requests in flight are at their bound", 0, cid, reply)
        if (p.inf >= lim.inflightPerPeer) return refuse(p, "bridge_inflight", "the peer's requests in flight are at their bound", 1, cid, reply)
        if (ms - p.w0 >= lim.rateIntervalMs) { p.w0 = ms; p.wn = 0 }
        if (p.wn >= lim.rate) return refuse(p, "bridge_rate", "more than ${lim.rate} requests in ${lim.rateIntervalMs} ms", 1, cid, reply)
        p.wn += 1
        // the node walked the frame with its term_depth_max before it came here (ruling NQ-28): the ceiling here
        val r = parseRequest(body, TERM_DEPTH_CEILING, atoms)
        if (r.what.isNotEmpty()) return refuse(p, "protocol_error", r.what, 1, cid, reply)
        if (forbiddenMfa(r.m, r.f)) return refuse(p, "forbidden_mfa", r.mfa, 1, cid, reply)
        if (!config.spec(typ).permits(r.m, r.f, r.a)) return refuse(p, "permission_denied", r.mfa, 1, cid, reply)
        val fn = functions.firstOrNull { it.module == r.m && it.function == r.f && it.arity == r.a }
            ?: return refuse(p, "permission_denied", "${r.mfa} is not in the program", 1, cid, reply)
        // the arguments: the MFA table's decode (as deep as the walk allows; the walk is in front), then its type check
        val args = try {
            (etfDecode(byteArrayOf(131.toByte()) + r.args, depthMax = config.depth + 1, profile = EtfProfile.TRUST) as TList).items
        } catch (e: Refused) {
            return refuse(p, "protocol_error", "${r.mfa}: args refused ${e.why}", 1, cid, reply)
        }
        val bad = try { fn.checkArgs(args) } catch (e: Exception) { "the type check failed" }
        if (bad != null) return refuse(p, "protocol_error", "${r.mfa}: args refused $bad", 1, cid, reply)
        // admitted
        p.inf += 1
        tot += 1
        audit(p.id, "bridge_admitted", "${r.kind} ${r.mfa}", cid)
        val rq = ServedCall(this, id, r.reqId, r.kind, fn, args, cid, peer.id.copyOf(), typ, reply)
        after(lim.callTimeoutMs, "call timeout") { post { outcome(rq, 2, ByteArray(0)) } }
        try { handler.onCall(node, rq) } catch (e: Exception) { say("internal error: the application's call handler failed: ${e.javaClass.simpleName}: ${e.message}") }
    }

    /** An answer of the application or of a worker, from any thread: handed to the node's thread. */
    fun told(rq: ServedCall, how: Int, body: ByteArray) = post { outcome(rq, how, body) }

    /** A request's outcome (93), once: 0 success (body: the result frame, empty for a cast), 1 failed, 2 timeout. */
    private fun outcome(rq: ServedCall, how: Int, body: ByteArray) {
        if (rq.told) return
        rq.told = true
        val p = find(rq.id)
        val old = p?.sc ?: 0
        val sc = if (how == 0) maxOf(old - 1, 0) else old + 1
        val event = when (how) { 0 -> "bridge_done"; 1 -> "user_code_error"; else -> "timeout" }
        val what = when (how) {
            0 -> if (body.isNotEmpty()) "answered" else "the cast ran"
            1 -> "the function failed"
            else -> "the call took longer than call_timeout_ms"
        }
        audit(rq.id, event, what, rq.cid)
        if (sc != old) audit(rq.id, "bridge_score", (if (how == 0) "lowered to " else "raised to ") + sc, rq.cid)
        rq.reply(if (body.isNotEmpty()) body else null)
        if (p != null) { p.sc = sc; p.inf = maxOf(p.inf - 1, 0) }
        tot = maxOf(tot - 1, 0)
    }

    /**
     * The connection refused this accepted peer (ruling NQ-19; the Silica node's 83): its score rises by one. proven:
     * the peer's descriptor once its token's signature verified; otherwise only its id (the SHA-512 of its certificate's
     * key) is known, and a peer the table does not hold gets no entry from it.
     */
    fun connRefused(event: String, proven: Descriptor?, id: ByteArray, cid: Int, now: Long) {
        val key = hex(proven?.id ?: id)
        prune(now, cid)
        if (key.isEmpty() || (find(key) == null && proven == null)) return
        val p = if (proven != null) entryOf(key, try { readToken(proven.token).exp } catch (e: Refused) { 0L }, nowMs(), cid) else find(key)!!
        p.sc += 1
        audit(key, "bridge_score", "raised to ${p.sc} by $event", cid)
    }
}
