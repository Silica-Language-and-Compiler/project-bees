// A usable example, to be used carefully. See README.md beside the lib directory.
//
// A TEMPUS node: an edge or a sentinel (never a bridge, which is also a TRUST node). It does what the Silica node of
// src/tempus does (development-plan/tempus-design.md sections 3 to 6 and 8 to 11): it reads the clock, listens, joins
// through its sentinels, ticks its three stores on their timers, starts shuffles and answers shuffles and samples,
// admits peers with every check of section 4, and tells its application what the Silica node tells its own. The
// lines it writes are the Silica node's lines, word for word, so an operator can compare the two.
//
// Calls (owner's rulings of 2026-11-30, OQ-26 and NQ-24 to NQ-29; design sections 7 and 17.8). A tempus node started
// with TempusNode.serve serves call and cast from tempus nodes with the Silica table actor's checks and audit lines
// (Serve.kt); a node started with TempusNode.start serves none and closes each with one line, permission_denied and
// the m:f/arity text (NQ-25). Every call or cast is walked with the node's term_depth_max (NQ-28). A tempus node calls
// another tempus node or a bridge with TempusNode.call (NQ-24), the Silica node's tempus_node_call.
//
// Who owns what. All of the node's state (the three stores, the clock state, the node's token and producer key, the
// counts of connections, the join) belongs to ONE thread, the node thread. Everything else posts a message to it:
// the timers, the clock reader, the acceptor, each connection, and the application's calls. A connection runs on a
// thread of its own (a virtual thread) with a copy of the values it needs, taken on the node thread when the
// connection begins; it never touches a store. The application's listener is called on the node thread, in order.
//
// The clock, the timers and the draws come from a NodeEnvironment. NodeEnvironment.system() is the machine's clock,
// real timers and the platform's secure random source: an application passes nothing. A test passes its own.
package bees.tempus

import java.io.IOException
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketTimeoutException
import java.security.SecureRandom
import java.security.cert.X509Certificate
import java.util.concurrent.CompletableFuture
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.ScheduledThreadPoolExecutor
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLException
import javax.net.ssl.SSLSocket

/** What a node tells its application. */
sealed class NodeEvent {
    /** The node's own token is not valid any more and ticking has stopped, until the application passes a new one. */
    class OwnTokenInvalid(val why: String) : NodeEvent()
    /** A peer answered this node's advert with key_rotated; kid is the kid it named. The application fetches a new token. */
    class KeyRotated(val kid: ByteArray) : NodeEvent()
    /** The system clock could not be read; what says what that means for the node. Told once per failure. */
    class ClockUnreadable(val what: String) : NodeEvent()
    /** The node has stopped for good after its clock went back by more than clock_back_limit_s. Only a new node ends this. */
    class Stopped(val why: String) : NodeEvent()
    /** The node could not listen on its address. */
    class ListenFailed(val why: String) : NodeEvent()
    /** The view of one store after a step that may have changed it, in the view's order. */
    class ViewChanged(val store: String, val entries: List<Entry>) : NodeEvent()
}

fun interface NodeListener {
    /** Called on the node's own thread, in order. It must return soon; it may call the node's methods. */
    fun onEvent(node: TempusNode, event: NodeEvent)
}

/** Runs an action once, later. name says what the timer is for: "clock", "tick tempus_edge", "join tempus_edge". */
fun interface NodeTimers {
    fun after(ms: Long, name: String, action: () -> Unit)
}

/** The draws of one choice of one store: count numbers, each 0 or more; null when the random source gave none. */
fun interface DrawSource {
    fun draws(store: String, count: Int): List<Long>?
}

/** Real timers: one thread that only starts the actions. */
class SystemTimers : NodeTimers, AutoCloseable {
    private val pool = ScheduledThreadPoolExecutor(1) { r -> Thread(r, "tempus-timers").also { it.isDaemon = true } }
    override fun after(ms: Long, name: String, action: () -> Unit) {
        try { pool.schedule(action, ms, TimeUnit.MILLISECONDS) } catch (e: RejectedExecutionException) { }
    }
    override fun close() { pool.shutdownNow() }
}

/** Draws from the platform's secure random source, seven bytes each (design 3.5). */
class SecureDraws(private val random: SecureRandom) : DrawSource {
    override fun draws(store: String, count: Int): List<Long>? {
        val raw = ByteArray(7 * count)
        random.nextBytes(raw)
        return List(count) { i -> (0 until 7).fold(0L) { acc, k -> (acc shl 8) or (raw[7 * i + k].toLong() and 0xff) } }
    }
}

/**
 * Where a node takes the time, its timers, its draws, its nonces, and where its lines go. system() is what an
 * application uses. The other constructor is for a test, which supplies its own clock, timers and draws.
 */
class NodeEnvironment(val clock: WallClock, val timers: NodeTimers, val draws: DrawSource, val random: SecureRandom, val log: (String) -> Unit) {
    companion object {
        /** The machine's clock, real timers, the platform's secure random source; lines go to the standard output. */
        fun system(log: (String) -> Unit = { println(it) }): NodeEnvironment {
            val random = SecureRandom()
            return NodeEnvironment(SystemWallClock, SystemTimers(), SecureDraws(random), random, log)
        }
    }
}

/**
 * The values one connection needs, copied on the node thread when the connection begins. atoms: the atoms the node
 * holds (WIRE_ATOMS, and on a node that serves calls the names its exported functions use).
 */
internal class ConnValues(val me: Identity, val kid: ByteArray, val producerKey: ByteArray, val now: Long, val skew: Long,
                          val whitelist: List<String>, val count: Int, val timeoutMs: Long, val atoms: Set<String> = WIRE_ATOMS)

/** An admitted peer's request, handed to the node thread, which completes `answer` with the reply body, or null to close. */
internal class PeerRequest(val cid: Int, val kind: String, val bytes: ByteArray, val body: Body?, val why: String, val peer: Descriptor, val typ: String,
                           val answer: CompletableFuture<ByteArray?>)

internal sealed class Dialed {
    /** bytes: the reply's body as it came */
    class Reply(val body: Body, val peer: Descriptor, val typ: String, val bytes: ByteArray) : Dialed()
    /** sent: the peer was admitted and the request sent before the connection failed (the Silica connection's 61, m 1) */
    class Failed(val event: String, val sent: Boolean = false) : Dialed()
    class Rotated(val kid: ByteArray) : Dialed()
    /** Admitted, but the admitted peer's id is not the callee's: closed before the request, nothing sent. peer: who answered. */
    class Unexpected(val peer: Descriptor) : Dialed()
}

private class Ended(val event: String, val kid: ByteArray? = null) : Exception()

/** The answer of a request the node completes later (a call or cast its table took). */
private val LATER = ByteArray(0)

/** The first eight hex digits of an identifier: how the node's own lines name a peer (an audit line shows sixteen). */
private fun peer8(id: ByteArray): String = hex(id.copyOf(4))

/** Why a descriptor's token is refused before any key operation, in the Silica node's order and words; null when it passes. */
internal fun preWhy(d: Descriptor, kid: ByteArray, now: Long, skew: Long, want: String?): Pair<String?, Token?> {
    val t = try { readToken(d.token) } catch (e: Refused) { return e.why to null }
    if (!t.kid.contentEquals(kid)) return "key_rotated" to t
    if (now < t.nbf - skew) return "the token is not valid yet" to t
    if (now >= t.exp + skew) return "the token has expired" to t
    if (!t.sub.contentEquals(d.pub)) return "sub is not the peer's key" to t
    if (want != null && t.typ != want) return "typ is not the store's type" to t
    return null to t
}

/** Why a gossiped entry of the named store does not verify without contact; null when it does. */
internal fun entryWhy(d: Descriptor, store: String, v: ConnValues): String? {
    val (why, t) = preWhy(d, v.kid, v.now, v.skew, store)
    if (why != null) return why
    if (!peerId(d.pub).contentEquals(d.id)) return "id is not the SHA-512 of pub"
    if (!ed25519Verify(v.producerKey, t!!.payload, t.sig)) return "the signature does not verify"
    return null
}

// The atoms a program that is a Silica TEMPUS node holds for the wire: every atom of src/tempus/bees_tempus.atoms and
// every atom of src/trust/bees_trust.atoms (frame keys and kinds, `erlang`, the language's rejection atoms and the
// results of a TRUST call), in the order of those two files. The Silica reader refuses a map that names any other atom
// as unknown_atom, which is what a production node says of the test unit's tick and clock frames; this set lets this
// node say the same, and lets it read a call such as erlang:ok/0 as a call, which it then refuses as a request.
internal val WIRE_ATOMS = setOf(
    "advert", "pop_challenge", "pop_response", "key_rotated", "shuffle", "shuffle_reply", "sample", "sample_reply", "done", "tempus_edge",
    "tempus_bridge", "tempus_sentinel", "d", "id", "pub", "addr", "nonce", "sig", "kid", "store", "entries", "age", "n", "sub", "typ", "nbf", "exp",
    "t", "ver", "req_id", "m", "f", "a", "args", "opts", "value", "token", "deadline_ms", "hello", "token_present", "token_issue", "call", "cast",
    "result", "goaway", "erlang", "bad_version", "truncated", "trailing_bytes", "bad_tag", "too_large", "too_deep", "too_long", "out_of_range",
    "unknown_atom", "bad_variant", "missing_field", "duplicate_field", "unknown_field", "unsupported", "ok", "error", "dns_error", "connect_failed",
    "closed", "timeout", "protocol_error", "server_not_pinned")

// The structure check of a node. Every frame a node receives is walked before its kind is looked at, as the Silica
// node walks it: src/tempus/bees_tempus_frame.silica (kind_at, why_refused_at) runs bees_trust_frame@check(body, D, 131072)
// of src/trust/bees_trust_frame.silica on every body, D 6 for every frame and, for TRUST's call, cast and result frames
// only, the node's term_depth_max under the literal ceiling 128 (ruling NQ-28; kindAt below). The walk accepts integers (97, 98, 110), floats (70), atoms of the
// four atom tags that name an atom of WIRE_ATOMS (else unknown_atom), binaries (109), byte lists (107), proper lists
// (108 ending in 106, else bad_tag), tuples (104, 105) and maps (116); every other tag is unsupported. At the top: one
// map of at most 16 pairs with atom keys, none of the keys of ONCE_KEYS twice, nested at most D deep, with no trailing
// bytes. The same walk as structure_reason of the Python extension (bees_tempus_codec.py), check by check and in the
// same order. (check also bounds args at 131072 bytes; a body is at most 131072 bytes, so no args is ever longer.)

/** The keys the walk refuses twice (key_bit of src/trust/bees_trust_frame.silica). */
private val ONCE_KEYS = setOf("t", "ver", "req_id", "m", "f", "a", "args", "opts", "value", "token")
private class WalkRefused(val why: String) : Exception(why)

private fun isAtomTag(tag: Int): Boolean = tag == 119 || tag == 115 || tag == 118 || tag == 100

/** The header length of an atom: 2 for the tags with a one-byte length (119, 115), 3 for those with two (118, 100). */
private fun atomHeader(tag: Int): Int = if (tag == 119 || tag == 115) 2 else 3

/** The bytes of an atom's name, one character per byte: a name is held when its bytes spell a held atom. */
private fun atomName(s: ByteArray, start: Int, end: Int): String = String(s, start, end - start, Charsets.ISO_8859_1)

/** limit: the deepest a term may be nested (a value of the frame's map is at depth 1); atoms: the atoms held, null for any. */
private class Walk(val s: ByteArray, val limit: Int = TERM_DEPTH_TEMPUS, val atoms: Set<String>? = WIRE_ATOMS) {
    val n: Long = s.size.toLong()

    fun at(p: Long): Int = s[p.toInt()].toInt() and 0xff
    fun u16(p: Long): Long = (at(p).toLong() shl 8) or at(p + 1).toLong()
    fun u32(p: Long): Long = (at(p).toLong() shl 24) or (at(p + 1).toLong() shl 16) or (at(p + 2).toLong() shl 8) or at(p + 3).toLong()

    fun need(end: Long): Long {
        if (end > n) throw WalkRefused("truncated")
        return end
    }

    /** k terms from start, each at least one byte: refused before any is read if they cannot fit. */
    fun count(start: Long, k: Long, depth: Int): Long {
        if (k > n - start) throw WalkRefused("truncated")
        var p = start
        for (i in 0 until k) p = skip(p, depth)
        return p
    }

    /** The position after the term at pos, nested `depth` deep. */
    fun skip(pos: Long, depth: Int): Long {
        if (depth > limit) throw WalkRefused("too_deep")
        if (pos >= n) throw WalkRefused("truncated")
        return when (val tag = at(pos)) {
            97 -> need(pos + 2)
            98 -> need(pos + 5)
            70 -> need(pos + 9)
            106 -> pos + 1
            110 -> {
                need(pos + 2)
                need(pos + 3 + at(pos + 1))
            }
            119, 115, 118, 100 -> {
                val hdr = atomHeader(tag)
                need(pos + hdr)
                val end = need(pos + hdr + (if (hdr == 2) at(pos + 1).toLong() else u16(pos + 1)))
                if (atoms != null && atomName(s, (pos + hdr).toInt(), end.toInt()) !in atoms) throw WalkRefused("unknown_atom")
                end
            }
            109 -> {
                need(pos + 5)
                need(pos + 5 + u32(pos + 1))
            }
            107 -> {
                need(pos + 3)
                need(pos + 3 + u16(pos + 1))
            }
            108 -> {
                need(pos + 5)
                val end = count(pos + 5, u32(pos + 1), depth + 1)
                if (end >= n) throw WalkRefused("truncated")
                if (at(end) != 106) throw WalkRefused("bad_tag")
                end + 1
            }
            104 -> {
                need(pos + 2)
                count(pos + 2, at(pos + 1).toLong(), depth + 1)
            }
            105 -> {
                need(pos + 5)
                count(pos + 5, u32(pos + 1), depth + 1)
            }
            116 -> {
                need(pos + 5)
                count(pos + 5, 2 * u32(pos + 1), depth + 1)
            }
            else -> throw WalkRefused("unsupported")
        }
    }
}

/**
 * The structure check a node makes on every frame before it looks at its kind, in the Silica node's order and with
 * its reasons: "" when the body passes, else the reason. dmax: the nesting limit; atoms: the atoms the node holds.
 */
internal fun structureReason(body: ByteArray, dmax: Int = TERM_DEPTH_TEMPUS, atoms: Set<String> = WIRE_ATOMS): String {
    val n = body.size
    if (n < 6) return if (n >= 1 && body[0] != 131.toByte()) "bad_version" else "truncated"
    if (body[0] != 131.toByte()) return "bad_version"
    if (body[1] != 116.toByte()) return "bad_tag"
    val w = Walk(body)
    val pairs = w.u32(2)
    if (pairs > 16) return "too_long"
    val w2 = Walk(body, dmax, atoms)
    var pos = 6L
    val seen = HashSet<String>()
    try {
        for (i in 0 until pairs) {
            if (pos >= n) return "truncated"
            if (!isAtomTag(w.at(pos))) return "bad_tag"
            val end = w2.skip(pos, 1)
            val key = atomName(body, (pos + atomHeader(w.at(pos))).toInt(), end.toInt())
            pos = w2.skip(end, 1)
            if (key in ONCE_KEYS && !seen.add(key)) return "duplicate_field"
        }
    } catch (e: WalkRefused) {
        return e.why
    }
    return if (pos == n.toLong()) "" else "trailing_bytes"
}

/** The atom of a body's `t`, for a body that passed structureReason; null when it has no `t` or its `t` is no atom. */
private fun tAtom(body: ByteArray): String? {
    val w = Walk(body, TERM_DEPTH_CEILING, null)
    var pos = 6L
    for (i in 0 until w.u32(2)) {
        val end = w.skip(pos, 1)
        val next = w.skip(end, 1)
        if (atomName(body, (pos + atomHeader(w.at(pos))).toInt(), end.toInt()) == "t") {
            if (!isAtomTag(w.at(end))) return null
            return atomName(body, (end + atomHeader(w.at(end))).toInt(), next.toInt())
        }
        pos = next
    }
    return null
}

/** TRUST's frames: the kinds whose nesting limit is the node's term_depth_max instead of tempus/1's literal 6. */
private val RPC_KINDS = setOf("call", "cast", "result")

/**
 * The name of a frame's kind (the atom under `t`), or null when the body is refused by the structure check, under the
 * nesting limit dmax for TRUST's frames (call, cast, result) and 6 for every other frame: bees_tempus_frame@kind_at.
 * The walk runs before `t` is known, so the body is walked with 6; a call, cast or result that passes is walked again
 * with dmax when dmax is below 6; a body that fails that walk as too_deep is walked again with dmax (at most 128) when
 * dmax is above 6, and is taken only when that passes and its `t` is call, cast or result. The second value is why such
 * a body is no request, in the Silica node's words (why_refused_at): the reason of the walk that decided, too_deep for a
 * tempus/1 frame nested deeper than 6, or "unknown kind" for a body that passes. Every frame is walked first, whatever
 * its kind: a call or a cast whose args hold tuples or floats is a call or a cast; a tempus/1 frame that passes the
 * walk is then read by its kind's decoder (readBody), which reads tempus/1's subset only and says what it refuses.
 */
internal fun kindAt(bytes: ByteArray, dmax: Int, atoms: Set<String> = WIRE_ATOMS): Pair<String?, String> {
    val first = structureReason(bytes, TERM_DEPTH_TEMPUS, atoms)
    if (first.isEmpty()) {
        val t = tAtom(bytes)
        if (t in RPC_KINDS && dmax < TERM_DEPTH_TEMPUS) {
            val w = structureReason(bytes, dmax, atoms)
            if (w.isNotEmpty()) return null to w
        }
        return t to "unknown kind"
    }
    if (first == "too_deep" && dmax > TERM_DEPTH_TEMPUS) {
        val w = structureReason(bytes, minOf(dmax, TERM_DEPTH_CEILING), atoms)
        if (w.isNotEmpty()) return null to w
        val t = tAtom(bytes)
        return if (t in RPC_KINDS) t to "unknown kind" else null to "too_deep"
    }
    return null to first
}

/**
 * kindAt under the literal ceiling 128 (bees_tempus_frame@kind): what a connection takes a frame to be. A call or a
 * cast nested deeper than the node's own term_depth_max is then refused by the node (TempusNode: the call's walk).
 */
internal fun kindOf(bytes: ByteArray, atoms: Set<String> = WIRE_ATOMS): Pair<String?, String> = kindAt(bytes, TERM_DEPTH_CEILING, atoms)

// ---------------------------------------------------------------- TRUST's request frame (bees_trust_frame@parse_req)
/** A request as bees_trust_frame@parse_req reads it. what: "" when it is a well-formed request, else TRUST's words. */
internal class ParsedRequest(val what: String, val kind: String = "", val reqId: ByteArray = ByteArray(0), val m: String = "", val f: String = "",
                             val a: Int = 0, val args: ByteArray = ByteArray(0)) {
    /** m:f/arity, as the audit lines write it */
    val mfa: String get() = "$m:$f/$a"
}

/** The bytes of the value of `key` in a body that passed the walk (bees_trust_frame@span), or null when it has none. */
private fun span(body: ByteArray, key: String): ByteArray? {
    val w = Walk(body, TERM_DEPTH_CEILING, null)
    var pos = 6L
    for (i in 0 until w.u32(2)) {
        val end = w.skip(pos, 1)
        val next = w.skip(end, 1)
        if (atomName(body, (pos + atomHeader(w.at(pos))).toInt(), end.toInt()) == key) return body.copyOfRange(end.toInt(), next.toInt())
        pos = next
    }
    return null
}

/** An atom's name from its span (dec_atom), or null when the span is no atom. */
private fun spanAtom(sp: ByteArray?): String? {
    if (sp == null || sp.isEmpty() || !isAtomTag(sp[0].toInt() and 0xff)) return null
    val hdr = atomHeader(sp[0].toInt() and 0xff)
    return atomName(sp, hdr, sp.size)
}

/** An integer of 64 signed bits from its span (dec_int: 97, 98, 110), or null when the span is no such integer. */
private fun spanInt(sp: ByteArray?): Long? {
    if (sp == null || sp.isEmpty()) return null
    val w = Walk(sp, TERM_DEPTH_CEILING, null)
    return when (w.at(0)) {
        97 -> w.at(1).toLong()
        98 -> w.u32(1).toInt().toLong()
        110 -> {
            val n = w.at(1)
            if (n > 8) return null
            var mag = 0L
            for (i in 0 until n) mag = mag or (w.at(3L + i).toLong() shl (8 * i))
            if (n == 8 && mag < 0) return if (w.at(2) == 1 && mag == Long.MIN_VALUE) Long.MIN_VALUE else null
            if (w.at(2) == 1) -mag else mag
        }
        else -> null
    }
}

/** A binary from its span (dec_str: BINARY_EXT), or null when the span is no binary. */
private fun spanBin(sp: ByteArray?): ByteArray? {
    if (sp == null || sp.size < 5 || (sp[0].toInt() and 0xff) != 109) return null
    return sp.copyOfRange(5, sp.size)
}

/** The element count of a list span (list_len: nil, a list, a byte list), -1 when it is no list. */
private fun spanListLen(sp: ByteArray?): Long {
    if (sp == null || sp.isEmpty()) return -1
    val w = Walk(sp, TERM_DEPTH_CEILING, null)
    return when (w.at(0)) { 106 -> 0; 108 -> w.u32(1); 107 -> w.u16(1); else -> -1 }
}

/**
 * TRUST's request check, in bees_trust_frame@parse_req's order and words: the walk with dmax; `t` call or cast and
 * `ver` 1; `req_id` 1 to 16 bytes; `m` and `f` atoms; `a` an arity; `args` a list of `a` elements; `opts`, when
 * present, a map.
 */
internal fun parseRequest(body: ByteArray, dmax: Int, atoms: Set<String> = WIRE_ATOMS): ParsedRequest {
    val walk = structureReason(body, dmax, atoms)
    if (walk.isNotEmpty()) return ParsedRequest(walk)
    val t = spanAtom(span(body, "t"))
    if ((t != "call" && t != "cast") || spanInt(span(body, "ver")) != 1L) return ParsedRequest("t is not call or cast, or ver is not 1")
    val rid = spanBin(span(body, "req_id"))
    if (rid == null || rid.size !in 1..REQ_ID_MAX) return ParsedRequest("req_id missing or not 1 to 16 bytes")
    val m = spanAtom(span(body, "m"))
    val f = spanAtom(span(body, "f"))
    if (m == null || f == null) return ParsedRequest("m or f is not an atom")
    val a = spanInt(span(body, "a")) ?: -1
    if (a < 0 || a > 255) return ParsedRequest("a is not an arity")
    val args = span(body, "args")
    if (spanListLen(args) != a) return ParsedRequest("args is not a list of a elements")
    val opts = span(body, "opts")
    if (opts != null && opts.isNotEmpty() && (opts[0].toInt() and 0xff) != 116) return ParsedRequest("opts is not a map")
    return ParsedRequest("", t!!, rid, m, f, a.toInt(), args!!)
}

/** What a node that serves calls was given by its application (TempusNode.serve). */
internal class Serving(val functions: List<ExportedFunction>, val limits: ServeLimits, val handler: CallHandler)

class TempusNode private constructor(private val config: TempusConfig, identity: Identity, private val listener: NodeListener,
                                     private val env: NodeEnvironment, serving: Serving? = null) : AutoCloseable {
    companion object {
        /**
         * Starts a node. ConfigRefused when the configuration or the identity is refused: the line "tempus: boot
         * refused: WHY" is written and nothing is started. The node reads its clock at once and listens when the
         * first reading has come.
         */
        fun start(config: TempusConfig, identity: Identity, listener: NodeListener, environment: NodeEnvironment = NodeEnvironment.system()): TempusNode {
            startRefusal(config, identity)?.let { why ->
                environment.log("tempus: boot refused: $why")
                (environment.timers as? AutoCloseable)?.close()
                throw ConfigRefused(why)
            }
            val node = TempusNode(config, identity, listener, environment)
            node.post { node.readClock() }
            return node
        }

        /**
         * Starts a tempus node that serves call and cast from tempus nodes (rulings OQ-26 and NQ-29 of 2026-11-30; the
         * Silica node's tempus_node_serve). functions: what it exports (the Silica program's MFA table); limits: the
         * bounds a bridge's application passes, no defaults; handler: told every admitted call or cast. What a peer of
         * each type may call is the configuration's spec of that type (on a tempus node only edgeSpec may permit
         * anything), and a call or cast is nested at most config.termDepthMax. ServeRefused, with the line "serve: boot
         * refused: WHY", when the limits are refused or the node's role is not edge; then the start refusals of start.
         */
        fun serve(config: TempusConfig, identity: Identity, listener: NodeListener, functions: List<ExportedFunction>, limits: ServeLimits,
                  handler: CallHandler, environment: NodeEnvironment = NodeEnvironment.system()): TempusNode {
            val names = functions.map { it.mfa }
            require(names.size == names.toSet().size) { "a function is exported once" }
            (limits.refusal() ?: if (config.role != "edge") "the TEMPUS identity's type is not edge" else null)?.let { why ->
                environment.log("serve: boot refused: $why")
                (environment.timers as? AutoCloseable)?.close()
                throw ServeRefused(why)
            }
            startRefusal(config, identity)?.let { why ->
                environment.log("tempus: boot refused: $why")
                (environment.timers as? AutoCloseable)?.close()
                throw ConfigRefused(why)
            }
            val node = TempusNode(config, identity, listener, environment, Serving(functions, limits, handler))
            node.post { node.readClock() }
            return node
        }
    }

    private val exec = Executors.newSingleThreadExecutor { r -> Thread(r, "tempus-node").also { it.isDaemon = true } }
    private val types = PEER_TYPES
    private val whitelist: List<String> = config.whitelist.values.map { fingerprint(it) }
    private val sentinels: List<String> = config.sentinels.map { it.address }
    private val myId = hex(identity.peerId)
    // the atoms the node holds: the wire's, and the names its exported functions use
    private val held: Set<String> = WIRE_ATOMS + (serving?.functions.orEmpty().flatMap { listOf(it.module, it.function) + it.atoms })

    // ---- the node's state: read and written on the node thread only
    private var me: Identity = identity
    private var kid: ByteArray = config.producerKid
    private var producerKey: ByteArray = config.producerKey
    private val stores: Map<String, Store<Descriptor>> = types.associateWith { t ->
        Store(myId, identity.descriptor(), t == config.typ, config.store(t).capacity, config.store(t).shuffleLength)
    }
    private var now = 0L
    private var ck = ClockState.NO_READING
    private var live = 0                    // accepted connections in hand
    private var accepted = 0                // the number of the last accepted connection
    private var dialed = 0                  // the number of the last dialed connection
    private var tokenStop = false           // ticking has stopped for the node's own token
    private var joinStore = 0               // 0 not begun; 1 to 3 the store the join is at; 4 done; 10 + store: it waits for the clock
    private var joinDelay = config.joinRetryInitialMs
    private val joinInFlight = HashSet<String>()
    private var server: ServerSocket? = null
    @Volatile private var closed = false

    private fun say(line: String) = env.log(line)

    // the table of a node that serves calls (null: it serves none), on the node thread
    private val table: ServeTable? = serving?.let { sv ->
        ServeTable(this, config, sv.functions, sv.limits, sv.handler, { say(it) }, { ms, name, action -> env.timers.after(ms, name, action) }, { post(it) })
    }

    private fun post(action: () -> Unit) {
        try {
            exec.execute {
                if (closed) return@execute
                try { action() } catch (e: Exception) { say("internal error: ${e.javaClass.simpleName}: ${e.message}") }
            }
        } catch (e: RejectedExecutionException) { }
    }

    private fun tell(event: NodeEvent) {
        try { listener.onEvent(this, event) } catch (e: Exception) { say("internal error: the application's listener failed: ${e.javaClass.simpleName}: ${e.message}") }
    }

    // ---------------------------------------------------------------- what the application may call
    /** A new token from the producer. The node's own entry carries it from the next shuffle on, and ticking starts again. */
    fun setToken(token: ByteArray) = post {
        me = me.withToken(token)
        tokenStop = false
        say("own token replaced")
        for (s in stores.values) s.selfD = me.descriptor()
    }

    /** A new producer key (ruling NQ-5): its kid and the 32 raw bytes of the key. */
    fun setProducerKey(newKid: ByteArray, key: ByteArray) {
        require(newKid.size in 1..64 && key.size == 32) { "a producer key is a kid of 1 to 64 bytes and a 32-byte key" }
        post {
            kid = newKid; producerKey = key
            say("producer key replaced, kid ${String(newKid, Charsets.UTF_8)}")
        }
    }

    /**
     * Up to n entries of one of the node's stores, drawn at random (at most the store's shuffle length): how an
     * application finds a bridge to call. The view is not changed. Completes with an empty list when there is none.
     */
    fun sample(store: String, n: Int): CompletableFuture<List<Entry>> {
        require(store in types) { "a store is one of $types" }
        val out = CompletableFuture<List<Entry>>()
        post {
            val s = stores.getValue(store)
            refill(store)
            out.complete(s.sample(n)?.map { Entry(it.age, it.d) } ?: emptyList())
            refill(store)
        }
        return out
    }

    /**
     * One call or cast to a peer of this node's tempus store ("tempus_edge") or bridge store ("tempus_bridge"): the
     * Silica node's tempus_node_call (ruling NQ-24). callee: an entry's descriptor, as sample() gives it (pickPeer
     * picks one); request: TRUST's call or cast frame (termRequestFrame, or Request.Call(...).body()); atoms: atoms the
     * result may hold beyond those the node holds. The node dials the callee under its own identity, sends the one
     * frame, and completes with the outcome. A callee that could not be dialed, failed the handshake or admission, or
     * timed out is removed from that store. Nothing is repeated. Only a tempus node calls (ruling NQ-26), and never a
     * sentinel (ruling NQ-27). The whole call is bounded by shuffleTimeoutMs, so set it above the callee's call timeout.
     */
    fun call(store: String, callee: Descriptor, request: ByteArray, atoms: Set<String> = emptySet()): CompletableFuture<CallOutcome> {
        require(request.size <= FRAME_MAX) { "a body above the frame ceiling" }
        val out = CompletableFuture<CallOutcome>()
        post { callNow(store, callee, request, atoms, out) }
        return out
    }

    /** Stops the node: it listens no more, its timers do nothing more, and connections in hand end by their bound. */
    override fun close() {
        closed = true
        try { server?.close() } catch (e: IOException) { }
        (env.timers as? AutoCloseable)?.close()
        exec.shutdown()
    }

    // ---------------------------------------------------------------- the stores
    private fun refill(typ: String) {
        val s = stores.getValue(typ)
        if (s.tickDraws == null) s.tickDraws = env.draws.draws(typ, s.count + 1)
        if (s.replyDraws == null) s.replyDraws = env.draws.draws(typ, s.count + 1)
    }

    private fun held(e: Entry) = Held(hex(e.d.id), e.d, e.age)

    private fun show(typ: String) = tell(NodeEvent.ViewChanged(typ, stores.getValue(typ).view.map { Entry(it.age, it.d) }))

    private fun values(count: Int, extra: Set<String> = emptySet()) =
        ConnValues(me, kid, producerKey, now, config.skewSeconds, whitelist, count, config.shuffleTimeoutMs, if (extra.isEmpty()) held else held + extra)

    private fun maxCount() = types.maxOf { config.store(it).shuffleLength }

    // ---------------------------------------------------------------- the clock
    private fun readClock() {
        val n = try { env.clock.seconds() } catch (e: Exception) { null }
        env.timers.after(config.clockReadMs, "clock") { post { readClock() } }
        reading(n)
    }

    private fun reading(n: Long?) {
        val limit = config.clockBackLimitS ?: 0
        val t = clockTurn(ck, now, n, config.clockBack, limit, config.clockFail)
        if (t.again) say("clock: the system clock is read again")
        val back = "the system clock went back by ${now - (n ?: 0)} s"
        val stop = "$back, more than clock_back_limit_s $limit: the node has stopped; it admits no connection and does not tick until its application starts it again"
        fun unreadable(what: String) { say("clock: $what"); tell(NodeEvent.ClockUnreadable(what)) }
        var listen = false
        when (t.say) {
            ClockSay.FIRST -> { say("clock: the system clock is read"); listen = true }
            ClockSay.NONE_AT_START -> unreadable("the system clock could not be read: the node has not started")
            ClockSay.FAILED_PAUSE -> unreadable("the system clock could not be read: the node admits no connection and does not tick until it is read again")
            ClockSay.FAILED_CONTINUE -> unreadable("the system clock could not be read: the node goes on with its last reading")
            ClockSay.BACK_FOLLOWED -> say("clock: $back; the node follows it")
            ClockSay.BACK_HELD -> say("clock: $back; the node holds its time until the system clock has reached it")
            ClockSay.HOLD_ENDED -> say("clock: the system clock has reached the held time; the node follows it again")
            ClockSay.BACK_STOP -> { say("clock: $stop"); tell(NodeEvent.Stopped(stop)) }
        }
        now = t.now; ck = t.ck
        if (listen) listen()
        // the join request that waited for the clock is made at once when the clock is read again (ruling 1.d)
        if (t.again && joinStore > 10) { joinStore -= 10; join(types[joinStore - 1], 0, true) }
    }

    // ---------------------------------------------------------------- listening
    private fun listen() {
        val s = ServerSocket()
        try {
            s.reuseAddress = true
            s.bind(InetSocketAddress(config.listenAddress, config.port), 64)
        } catch (e: IOException) {
            say("the listening link has gone down")
            tell(NodeEvent.ListenFailed(e.message ?: "the address could not be bound"))
            return
        }
        server = s
        Thread.ofVirtual().name("tempus-accept").start {
            while (!closed) {
                val raw = try { s.accept() } catch (e: IOException) { break }
                val at = System.nanoTime()
                post { onAccepted(raw, at) }
            }
            if (!closed) post { say("the listening link has gone down"); tell(NodeEvent.ListenFailed("the listener closed")) }
        }
        say("${config.typ} node ${peer8(me.peerId)} listening on ${me.addr}")
        for (t in types) say("store $t: capacity ${config.store(t).capacity}, shuffle length ${config.store(t).shuffleLength}")
        for (t in types) refill(t)
        for (t in types) armTick(t)
        if (sentinels.isEmpty()) {
            say("join: no sentinel is configured"); joinStore = 4
        } else {
            joinStore = 1; join(types[0], 0, true)
        }
    }

    private fun onAccepted(raw: Socket, at: Long) {
        accepted += 1
        val cid = accepted
        val closes = ClockState.closes(ck)
        val role = closes ?: if (live >= config.inflightMax) "inflight_refused" else null
        if (role == null) live += 1
        val v = values(maxCount())
        Thread.ofVirtual().name("tempus-a$cid").start {
            try {
                NodeConn(this, v, "a$cid").accepted(raw, at, role, cid)
            } catch (e: Exception) {
                say("internal error: connection a$cid: ${e.javaClass.simpleName}: ${e.message}")
                try { raw.close() } catch (x: IOException) { }
            } finally {
                if (role == null) post { live -= 1 }
            }
        }
    }

    // ---------------------------------------------------------------- the join (section 6)
    /** index: which sentinel; start: part of the join at start (it goes on to the next store and retries). */
    private fun join(typ: String, index: Int, start: Boolean) {
        if (ck == ClockState.PAUSED) {
            say("join: the request for $typ waits until the system clock is read again")
            joinStore = 10 + types.indexOf(typ) + 1
            return
        }
        if (ck == ClockState.STOPPED) return
        dialed += 1
        val cid = dialed
        val addr = sentinels[index]
        val count = config.store(typ).shuffleLength
        say("join: asking the sentinel at $addr for $typ d$cid")
        joinInFlight.add(typ)
        dial(addr, bees.tempus.sample(typ, count), cid, values(count)) { out -> joined(typ, index, start, cid, out) }
    }

    private fun joined(typ: String, index: Int, start: Boolean, cid: Int, out: Dialed) {
        joinInFlight.remove(typ)
        val body = (out as? Dialed.Reply)?.body
        if (out is Dialed.Reply && body is Body.Entries && body.kind == "sample_reply") {
            say("join: the sentinel answered for $typ d$cid")
            val s = stores.getValue(typ)
            if (body.store == typ && body.entries.size <= s.count) for (e in body.entries) s.insert(held(e))
            show(typ)
            if (out.typ == "tempus_sentinel") {
                // ruling NQ-12: a joiner keeps the sentinel it joined through, at age 0, after the sample's entries
                stores.getValue("tempus_sentinel").insert(Held(hex(out.peer.id), out.peer, 0))
                show("tempus_sentinel")
            }
            if (!start) return
            val at = types.indexOf(typ)
            joinDelay = config.joinRetryInitialMs
            if (at < 2) { joinStore = at + 2; join(types[at + 1], 0, true) } else { say("join: done"); joinStore = 4 }
            return
        }
        val what = when (out) {
            is Dialed.Failed -> out.event
            is Dialed.Rotated -> "key_rotated"
            is Dialed.Unexpected -> "unexpected_peer"
            is Dialed.Reply -> "the reply is not a sample_reply"
        }
        say("join: the sentinel did not answer for $typ, $what d$cid")
        if (index + 1 < sentinels.size) { join(typ, index + 1, start); return }
        if (!start) { say("join: no sentinel answered for $typ"); return }
        say("join: no sentinel answered for $typ; waiting to try again")
        val store = types.indexOf(typ) + 1
        env.timers.after(joinDelay, "join $typ") { post { if (ck != ClockState.STOPPED) join(typ, 0, true) } }
        joinStore = store
        joinDelay = minOf(joinDelay * 2, config.joinRetryMaxMs)
    }

    // ---------------------------------------------------------------- ticks
    private fun armTick(typ: String): Unit = env.timers.after(config.store(typ).tickMs, "tick $typ") { post { armTick(typ); tick(typ) } }

    private fun tick(typ: String) {
        // no tick before the first reading, none while the node waits for its clock, none after it stopped
        if (!ClockState.ticks(ck)) return
        val (why, _) = preWhy(me.descriptor(), kid, now, config.skewSeconds, null)
        if (why != null) {
            if (!tokenStop) { say("own token: $why; ticking has stopped"); tell(NodeEvent.OwnTokenInvalid(why)) }
            tokenStop = true
            return
        }
        val s = stores.getValue(typ)
        // entries whose token has expired leave the view first (ruling OQ-4; the window is admission's)
        val gone = s.view.filter { e -> (try { readToken(e.d.token).exp } catch (x: Refused) { 0L }).let { now >= it + config.skewSeconds } }
        for (e in gone) s.drop(e.id)
        if (gone.isNotEmpty()) say("expired in $typ:" + gone.joinToString("") { " " + peer8(it.d.id) })
        refill(typ)
        val t = s.tick()
        refill(typ)
        show(typ)
        when (t) {
            is Tick.Skipped -> say("tick $typ: skipped (no draws)")
            is Tick.Aged -> say("tick $typ: aged only (a shuffle is in flight)")
            is Tick.Empty -> {
                say("tick $typ: the view is empty")
                // an empty view: the node asks a sentinel again
                if (joinStore == 4 && typ !in joinInFlight && sentinels.isNotEmpty()) join(typ, 0, false)
            }
            is Tick.Shuffle -> {
                val d = t.partner.d
                val head = "tick $typ: shuffle with ${peer8(d.id)}"
                if (!dialable(d.addrText())) {
                    say("$head: its address is not one this build dials")
                    endShuffle(typ, null)
                    return
                }
                dialed += 1
                val cid = dialed
                say("$head at ${d.addrText()} d$cid")
                dial(d.addrText(), shuffle(typ, t.buffer.map { Entry(it.age, it.d) }), cid, values(s.count)) { out ->
                    val body = (out as? Dialed.Reply)?.body
                    if (out is Dialed.Reply) {
                        endShuffle(typ, (body as? Body.Entries)?.takeIf { it.kind == "shuffle_reply" && it.store == typ })
                    } else {
                        say("tick $typ: the partner did not answer, ${(out as? Dialed.Failed)?.event ?: "key_rotated"} d$cid")
                        endShuffle(typ, null)
                    }
                }
            }
        }
    }

    /** The shuffle this store started has ended: with the partner's entries, or failed (reply null). */
    private fun endShuffle(typ: String, reply: Body.Entries?) {
        val s = stores.getValue(typ)
        if (!s.inFlight) return
        val merged = reply != null && s.reply(reply.entries.map { held(it) })
        if (reply == null) s.failed()
        show(typ)
        say("tick $typ: " + if (merged) "shuffle merged" else "shuffle failed")
    }

    // ---------------------------------------------------------------- dialing
    /** expect: the callee's id for a call; null for gossip's own dials (a shuffle or a join takes any admitted peer). */
    private fun dial(addr: String, request: ByteArray, cid: Int, v: ConnValues, expect: ByteArray? = null, then: (Dialed) -> Unit) {
        Thread.ofVirtual().name("tempus-d$cid").start {
            val out = try {
                NodeConn(this, v, "d$cid").dial(addr, request, expect)
            } catch (e: Exception) {
                say("internal error: connection d$cid: ${e.javaClass.simpleName}: ${e.message}")
                Dialed.Failed("internal_error")
            }
            post {
                if (out is Dialed.Rotated) tell(NodeEvent.KeyRotated(out.kid))
                then(out)
            }
        }
    }

    // ---------------------------------------------------------------- a call this node makes (ruling NQ-24)
    private fun callNow(store: String, callee: Descriptor, request: ByteArray, atoms: Set<String>, out: CompletableFuture<CallOutcome>) {
        val reads = try { readDescriptor(callee.term()); true } catch (e: Refused) { false }
        val why = when {
            config.role != "edge" -> "only a tempus node calls"
            store != "tempus_edge" && store != "tempus_bridge" -> "a call goes to a tempus node or a bridge"
            !ClockState.ticks(ck) -> "the node has no clock reading"
            !reads -> "the callee's descriptor does not read"
            !dialable(callee.addrText()) -> "the callee's address is not one this build dials"
            else -> null
        }
        if (why != null) {
            say("call: not made: $why")
            out.complete(CallOutcome.Closed(why, false))
            return
        }
        dialed += 1
        val cid = dialed
        say("call: to ${peer8(callee.id)} at ${callee.addrText()} d$cid")
        dial(callee.addrText(), request, cid, values(config.store(store).shuffleLength, atoms), callee.id) { o -> called(store, callee, cid, atoms, o, out) }
    }

    private fun called(store: String, callee: Descriptor, cid: Int, atoms: Set<String>, o: Dialed, out: CompletableFuture<CallOutcome>) {
        val who8 = peer8(callee.id)
        fun closed(what: String, lost: Boolean, line: String = "call: $who8 closed, $what d$cid") {
            say(line)
            if (lost) {
                say("call: $who8 is removed from the $store store")
                stores.getValue(store).drop(hex(callee.id))
                show(store)
            }
            out.complete(CallOutcome.Closed(what, lost))
        }
        when (o) {
            is Dialed.Reply -> when {
                // the reply: a result within this node's term_depth_max, from a peer whose token has the store's type
                o.typ != store -> closed("the peer that answered is not a $store", false)
                kindAt(o.bytes, config.depth, held + atoms).first != "result" -> closed("the reply is not a result within term_depth_max", false)
                else -> {
                    say("call: $who8 answered d$cid")
                    out.complete(CallOutcome.Answered(o.bytes))
                }
            }
            // lost: not dialed, TLS, advert, token, proof (the request not sent; not this node's own failure), or a
            // timeout at any stage. A close after the request was sent is a refusal, a failed function or a cast's end
            is Dialed.Failed -> closed(o.event, o.event == "timeout" || (!o.sent && o.event != "internal_error"))
            is Dialed.Rotated -> closed("key_rotated", false)
            // another admitted peer answered at the callee's address: nothing was sent to it and nothing of it changes;
            // the callee is removed, its descriptor no longer leads to its key
            is Dialed.Unexpected -> closed("not the expected peer", true,
                "call: to $who8 at ${callee.addrText()} d$cid: not the expected peer (answered by ${peer8(o.peer.id)})")
        }
    }

    // ---------------------------------------------------------------- an admitted peer's request
    internal fun request(r: PeerRequest) = post {
        val out = answer(r)
        if (out !== LATER) r.answer.complete(out)
    }

    /**
     * The connection refused an accepted peer whose identity it knows (ruling NQ-19): a node that serves calls raises
     * that peer's score; any other node keeps no score and drops it.
     */
    internal fun peerRefused(event: String, proven: Descriptor?, id: ByteArray, cid: Int) = post { table?.connRefused(event, proven, id, cid, now) }

    /** The peer of an accepted connection answered this node's advert with key_rotated. */
    internal fun rotated(kid: ByteArray) = post { tell(NodeEvent.KeyRotated(kid)) }

    private fun refuse(r: PeerRequest, event: String, what: String): ByteArray? {
        say("[tempus audit] $event peer=${r.peer.id8()} $what a${r.cid}")
        return null
    }

    private fun answer(r: PeerRequest): ByteArray? {
        when (r.kind) {
            "shuffle" -> {
                val b = r.body as Body.Entries
                val s = stores.getValue(b.store)
                refill(b.store)
                val out = s.request(hex(r.peer.id), b.entries.map { held(it) })
                refill(b.store)
                if (out == null) {
                    say("[tempus audit] shuffle_refused peer=- the store refused the frame a${r.cid}")
                    return null
                }
                show(b.store)
                return shuffleReply(b.store, out.map { Entry(it.age, it.d) })
            }
            "sample" -> {
                val b = r.body as? Body.Sample ?: return refuse(r, "protocol_error", r.why)
                val s = stores.getValue(b.store)
                if (b.n > s.count) return refuse(r, "protocol_error", "n is not 1 to the shuffle length")
                refill(b.store)
                val out = s.sample(b.n)
                refill(b.store)
                // a sentinel inserts the peer that asks into its store of the peer's type, after the sample was taken
                // (ruling NQ-13), so a joiner is never answered with itself
                if (config.role == "sentinel") {
                    stores.getValue(r.typ).insert(Held(hex(r.peer.id), r.peer, 0))
                    show(r.typ)
                }
                return out?.let { sampleReply(b.store, it.map { e -> Entry(e.age, e.d) }) }
            }
            else -> return requestCall(r)
        }
    }

    /**
     * A call or a cast (the Silica node's tn_rq_call). First the frame is walked with the node's term_depth_max (ruling
     * NQ-28): the connection let it through under the ceiling only. One nested deeper is refused as a frame that is not
     * a request, and a node that serves calls scores it as the connection's refusals. Then a node that serves calls
     * hands it to its table, which answers the connection later; one that serves none refuses it (ruling NQ-25): TRUST's
     * request check with TRUST's words, else permission_denied with the m:f/arity text. Nothing is scored there.
     */
    private fun requestCall(r: PeerRequest): ByteArray? {
        val (k, why) = kindAt(r.bytes, config.depth, held)
        if (k == null) {
            refuse(r, "protocol_error", "not a request: $why")
            table?.connRefused("protocol_error", r.peer, r.peer.id, r.cid, now)
            return null
        }
        val t = table
        if (t == null) {
            val q = parseRequest(r.bytes, config.depth, held)
            return if (q.what.isNotEmpty()) refuse(r, "protocol_error", q.what) else refuse(r, "permission_denied", q.mfa)
        }
        t.request(r.bytes, r.peer, r.typ, r.cid, now, held) { reply -> r.answer.complete(reply) }
        return LATER
    }

    internal fun line(text: String) = say(text)
    internal val random: SecureRandom get() = env.random
}

/** One connection of a node, on its own thread. It holds copies only; what it learns goes to the node thread. */
internal class NodeConn(private val node: TempusNode, private val v: ConnValues, private val tag: String) {
    private var peer: Descriptor? = null
    // ruling NQ-19, an accepted connection only: the peer's id once the handshake proved its certificate's key (the
    // SHA-512 of that key), and its descriptor once its token's signature verified. A refusal from then on is told to
    // the node, which raises the peer's score when it serves calls (the Silica connection's report and 67).
    private var scoreId: ByteArray? = null
    private var proven: Descriptor? = null
    private var cid = 0

    private fun audit(event: String, what: String) = node.line("[tempus audit] $event peer=${peer?.id8() ?: "-"} $what $tag")

    private fun refuse(event: String, what: String): Nothing {
        audit(event, what)
        // closed_by_peer is no refusal of the peer's doing; a timeout here is always one while the peer is waited for
        val id = scoreId
        if (id != null && event != "closed_by_peer") node.peerRefused(event, proven, id, cid)
        throw Ended(event)
    }

    /** TLS on a connected socket: the peer's certificate, or Ended after the audit line. */
    private fun handshake(socket: SSLSocket, trust: SelfSignedEd25519, client: Boolean, deadline: Long): X509Certificate {
        val side = if (client) "client" else "server"
        fun text(why: String): Pair<String, String> = when {
            why.contains("no certificate") -> "tls_verify_failed" to "the peer presented no certificate"
            why.contains("not Ed25519") -> "tempus_cert_key" to "the peer certificate's key is not Ed25519"
            why.contains("not self-signed") -> "tls_verify_failed" to "the peer certificate did not pass the engine's check"
            why.contains("ALPN") -> "alpn_mismatch" to "the peer did not agree on ALPN tempus/1"
            else -> "tls_handshake_failed" to "the TLS 1.3 handshake failed (alert, version, group, suite or signature outside the tempus/1 profile)"
        }
        try {
            socket.useClientMode = client
            restrict(socket)
            socket.soTimeout = ((deadline - System.nanoTime()) / 1_000_000).toInt().coerceAtLeast(1)
            socket.startHandshake()
            val cert = tlsChecks(socket)
            audit("tls_established", "$TLS_VERSION $TLS_GROUP ${socket.session.cipherSuite} alpn $ALPN, mutual, as $side")
            return cert
        } catch (e: Exception) {
            try { socket.close() } catch (x: IOException) { }
            val (event, what) = when {
                e is SocketTimeoutException -> "timeout" to "stage tls_handshake"
                e is Refused -> text(e.why)
                trust.refused != null -> text(trust.refused!!)
                e is SSLException && (e.message ?: "").contains("application", ignoreCase = true) -> text("ALPN")
                e is SSLException && (e.message ?: "").contains("certificate chain", ignoreCase = true) -> text("no certificate")
                e is SSLException -> text("")
                else -> "closed_by_peer" to "stage tls_handshake"
            }
            refuse(event, "$what, as $side")
        }
    }

    private fun next(conn: Conn, stage: String): ByteArray = when (val r = conn.read()) {
        is Read.Frame -> r.body
        is Read.Oversize -> refuse("protocol_error", "frame refused before decoding: too_large")
        is Read.Ended -> if (r.what == "timeout") refuse("timeout", "stage $stage") else refuse("closed_by_peer", "stage $stage")
    }

    private fun <T> read(event: String, block: () -> T): T = try { block() } catch (e: Refused) { refuse(event, e.why) }

    /** Admission, the same at both ends (design sections 4 and 5). Returns the type in the peer's token. */
    private fun admit(conn: Conn, certificate: X509Certificate): String {
        conn.send(frame(advert(v.me.descriptor())))
        val first = next(conn, "advert")
        if (kindOf(first, v.atoms).first != "advert") refuse("protocol_error", "the first frame is not an advert")
        val d = read("protocol_error") { (readBody(first, ENTRIES_MAX) as Body.Advert).d }
        peer = d
        // the channel binding: the advert's pub must be the key of the certificate the handshake proved the peer holds
        if (!certificateKey(certificate).contentEquals(d.pub)) refuse("binding_refused", "the advert's pub is not the key of the peer's TLS certificate")
        val (why, token) = preWhy(d, v.kid, v.now, v.skew, null)
        if (why == "key_rotated") {
            // the one exception to silence: one key_rotated frame, then what the peer still sends is read and dropped
            // until it closes or the connection's bound passes, so that a reset cannot destroy the frame
            conn.send(frame(keyRotated(v.kid)))
            audit("key_rotated", "the peer's token is under another kid; it was told the current one")
            while (conn.read() is Read.Frame) { }
            throw Ended("key_rotated_sent")
        }
        if (why != null) refuse("admission_refused", why)
        val typ = token!!.typ
        val listed = v.whitelist.indexOf(fingerprint(certificate))
        if (typ == "tempus_edge" && listed >= 0) refuse("whitelist_reject", "a certificate of the tempus whitelist with a token whose typ is not tempus_bridge or tempus_sentinel")
        if (typ != "tempus_edge" && listed < 0) refuse("whitelist_reject", "a tempus_bridge or tempus_sentinel token under a certificate that is not in the tempus whitelist")
        if (!peerId(d.pub).contentEquals(d.id)) refuse("admission_refused", "id is not the SHA-512 of pub")
        if (!ed25519Verify(v.producerKey, token.payload, token.sig)) refuse("admission_refused", "the signature does not verify")
        proven = d
        val nonce = ByteArray(32)
        node.random.nextBytes(nonce)
        conn.send(frame(challenge(nonce)))
        val second = next(conn, "challenge")
        when (kindOf(second, v.atoms).first) {
            "key_rotated" -> {
                val named = read("protocol_error") { (readBody(second, ENTRIES_MAX) as Body.KeyRotated).kid }
                audit("key_rotated", "the peer says this node's token is under another kid than its current one")
                throw Ended("key_rotated", named)
            }
            "pop_challenge" -> {}
            else -> refuse("protocol_error", "a challenge was expected")
        }
        val theirs = read("protocol_error") { (readBody(second, ENTRIES_MAX) as Body.Challenge).nonce }
        conn.send(frame(response(v.me.prove(theirs))))
        val third = next(conn, "response")
        if (kindOf(third, v.atoms).first != "pop_response") refuse("pop_failed", "a response was expected")
        val sig = read("pop_failed") { (readBody(third, ENTRIES_MAX) as Body.Response).sig }
        if (!ed25519Verify(d.pub, nonce + d.token, sig)) refuse("pop_failed", "the proof of possession does not verify")
        audit("admitted", typ + if (listed >= 0) ", tempus whitelist entry $listed" else ", token and proof of possession")
        return typ
    }

    /** A frame of entries: its bounds, then every entry verified without contact. One bad entry refuses the whole frame. */
    private fun entries(bytes: ByteArray): Body.Entries {
        val b = read("protocol_error") { readBody(bytes, v.count) as Body.Entries }
        b.entries.forEachIndexed { i, e -> entryWhy(e.d, b.store, v)?.let { refuse("entry_refused", "entry $i: $it") } }
        return b
    }

    /** expect: the callee's id for a call (the request goes to that peer or to no one), null for gossip's own dials. */
    fun dial(addr: String, request: ByteArray, expect: ByteArray? = null): Dialed {
        val deadline = System.nanoTime() + v.timeoutMs * 1_000_000
        val trust = SelfSignedEd25519()
        val socket = context(v.me, trust).socketFactory.createSocket() as SSLSocket
        try {
            socket.connect(hostPort(addr), v.timeoutMs.toInt())
        } catch (e: Exception) {
            try { socket.close() } catch (x: IOException) { }
            return Dialed.Failed("connect_failed")
        }
        var conn: Conn? = null
        var sent = false
        try {
            val certificate = handshake(socket, trust, true, deadline)
            conn = Conn(socket, deadline)
            val typ = admit(conn, certificate)
            // the id admission established (SHA-512 of the TLS key, checked against the advert), never one a frame claims
            if (expect != null && !peer!!.id.contentEquals(expect)) return Dialed.Unexpected(peer!!)
            conn.send(frame(request))
            sent = true
            val reply = next(conn, "reply")
            // under the literal ceiling: a result nested deeper than 6 comes up, and a node's call walks it with its own
            // term_depth_max (TempusNode.called)
            return when (kindOf(reply, v.atoms).first) {
                "shuffle_reply", "sample_reply" -> Dialed.Reply(entries(reply), peer!!, typ, reply)
                "done", "result" -> Dialed.Reply(Body.KeyRotated(ByteArray(1)), peer!!, typ, reply)    // a reply of another kind: no entries
                else -> refuse("protocol_error", "the reply is not a reply frame")
            }
        } catch (e: Ended) {
            // key_rotated_sent counts as sent, as the Silica connection's phase after it does (ruling NQ-24: the peer is alive)
            return if (e.kid != null) Dialed.Rotated(e.kid) else Dialed.Failed(e.event, sent || e.event == "key_rotated_sent")
        } finally {
            conn?.close()
        }
    }

    /** refusal: why the node closes this connection at once (its inflight limit, or its clock), or null to serve it. */
    fun accepted(raw: Socket, at: Long, refusal: String?, cid: Int) {
        val deadline = at + v.timeoutMs * 1_000_000
        val trust = SelfSignedEd25519()
        val socket = context(v.me, trust).socketFactory.createSocket(raw, null, true) as SSLSocket
        var conn: Conn? = null
        this.cid = cid
        try {
            val certificate = handshake(socket, trust, false, deadline)
            conn = Conn(socket, deadline)
            when (refusal) {
                "inflight_refused" -> refuse(refusal, "more accepted connections than inflight_max: closed at once")
                "clock_refused" -> refuse(refusal, "the system clock cannot be read: closed at once")
                "clock_stopped" -> refuse(refusal, "the node stopped after its system clock went back: closed at once")
            }
            scoreId = peerId(certificateKey(certificate))
            val typ = admit(conn, certificate)
            val bytes = next(conn, "request")
            // under the literal ceiling: a call or a cast nested deeper than 6 goes on to the node, which walks it with
            // its own term_depth_max
            val (kind, why) = kindOf(bytes, v.atoms)
            val rq = when (kind) {
                "shuffle" -> PeerRequest(cid, kind, bytes, entries(bytes), "", peer!!, typ, CompletableFuture())
                "sample" -> {
                    var body: Body? = null
                    var bad = ""
                    try { body = readBody(bytes, ENTRIES_MAX) } catch (e: Refused) { bad = e.why }
                    PeerRequest(cid, kind, bytes, body, bad, peer!!, typ, CompletableFuture())
                }
                "call", "cast" -> PeerRequest(cid, kind, bytes, null, "", peer!!, typ, CompletableFuture())
                // a frame of no kind of tempus/1, the test unit's tick and clock among them: refused like any frame
                // that is not a request. This extension holds no code that could do otherwise.
                else -> refuse("protocol_error", "not a request: $why")
            }
            node.request(rq)
            // while the node works on the request the bound is the node's: it always answers (a call within its call
            // timeout); the answer and the close then get a bound of their own
            val reply = rq.answer.get()
            conn.extend(v.timeoutMs)
            if (reply != null) conn.send(frame(reply))
        } catch (e: Ended) {
            if (e.kid != null) node.rotated(e.kid)
        } finally {
            conn?.close()
        }
    }
}
