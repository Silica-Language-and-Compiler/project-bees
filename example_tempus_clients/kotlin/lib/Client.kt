// A usable example, to be used carefully. See README.md beside the lib directory.
//
// The active part: an ordinary TEMPUS peer over TCP and a PQNoise session (PqNoise.kt: Noise_pqIK_MLKEM1024_AESGCM_SHA512
// with the prologue "tempus/2"), in both positions. dial() connects to a peer whose public key the caller knows, is
// admitted, sends ONE request and reads its reply. Listener accepts, is admitted, reads one request and answers it.
// What happened on a connection is an Outcome, a plain value; nothing a peer does throws.
//
// WHAT A DIALER MUST KNOW. pqIK is dialed to a KEY: the handshake cannot begin without the 1568-byte public key of the
// peer, and it succeeds only with the holder of that key. So an address alone reaches nobody. A sentinel's key comes
// from the application's configuration; every other peer's from its descriptor (`pub`).
//
// WHAT A LISTENER LEARNS. The dialer's key, inside the handshake's first message. It is a claim until the dialer's
// first sealed message opens: this file reads that message before it treats the key as the peer's, and before it sends
// anything. There is no TLS, no certificate and no proof-of-possession frame: the session is the proof.
package bees.tempus

import java.io.IOException
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketTimeoutException

// How long a closing side keeps reading after it has ended its own sending, so that its last frame is not destroyed by
// a connection reset. The value is the Python example's.
const val LINGER_MS = 500L

/**
 * What happened on one connection.
 *
 * what    "reply"        dialing: the reply arrived and passed every check (body, bytes)
 *         "served"       listening: the peer was admitted and its request read; `sent` says what went back: "reply" or
 *                        "close"
 *         "key_rotated"  the peer answered this side's advert with key_rotated, where its reply (dialing) or its request
 *                        (listening) was due; `kid` is the kid it named
 *         "refused"      THIS side refused the peer or a frame of it; `reason` says why ("key_rotated": this side sent
 *                        that frame)
 *         "closed"       the connection closed before the exchange was complete. This is all a refusal by the peer
 *                        shows. It is also the ordinary end of a cast, which has no reply.
 *         "timeout"      nothing came within the time allowed for the whole connection
 *         "handshake_failed"  no tempus/2 session: the PQNoise handshake failed (dialing: the peer is not the holder
 *                        of the key dialed), or the first sealed message did not open
 *         "unreachable"  dialing: no TCP connection, or a key to dial that is not 1568 bytes
 * stage   where it ended: "handshake", "advert", "request", "reply", "done"
 * advert  the peer's descriptor, once its advert was read (also when the peer was then refused)
 * typ     the type in the peer's token, once the advert verified
 */
class Outcome(val what: String, val stage: String, val reason: String = "", val body: Body? = null, val bytes: ByteArray = ByteArray(0),
              val advert: Descriptor? = null, val typ: String = "", val kid: ByteArray? = null, val sent: String = "") {
    /** One line with nothing of the wall clock in it. */
    fun line(): String {
        val parts = ArrayList<String>()
        parts.add(what)
        if (what != "reply" && what != "served") parts.add("at=$stage")
        when (val b = body) {
            is Body.Entries -> parts.add("${b.kind} entries=[${b.entries.joinToString(",") { "${it.age}:${it.d.id8()}" }}] store=${b.store}")
            is Body.Sample -> parts.add("sample n=${b.n} store=${b.store}")
            is Body.Result -> parts.add("result req_id=${hex(b.reqId)} value=${show(b.value)}")
            null -> {}
            else -> parts.add(b.kind())
        }
        if (sent.isNotEmpty()) parts.add("sent=$sent")
        if (kid != null) parts.add("kid=${hex(kid)}")
        if (advert != null) parts.add("peer=${advert.id8()}")
        if (typ.isNotEmpty()) parts.add("typ=$typ")
        if (reason.isNotEmpty()) parts.add("reason=\"$reason\"")
        return parts.joinToString(" ")
    }

    override fun toString() = line()
}

fun show(t: Term): String = when (t) {
    is TAtom -> t.name
    is TInt -> t.value.toString()
    is TBigInt -> (if (t.negative) "-" else "") + "0x" + hex(t.magnitude.reversedArray())
    is TFloat -> t.value.toString()
    is TBin -> hex(t.bytes)
    is TBitString -> hex(t.bytes) + ":" + t.bits
    is TTuple -> "(" + t.items.joinToString(",") { show(it) } + ")"
    is TList -> "[" + t.items.joinToString(",") { show(it) } + "]"
    is TImproperList -> "[" + t.items.joinToString(",") { show(it) } + "|" + show(t.tail) + "]"
    is TMap -> "{" + t.fields.keys.sorted().joinToString(",") { "$it=${show(t.fields.getValue(it))}" } + "}"
    is TPairs -> "{" + t.pairs.joinToString(",") { show(it.key) + "=" + show(it.value) } + "}"
    is TOpaque -> "#" + hex(t.bytes)
}

/** One request of a client. */
sealed class Request {
    /** asks for up to n entries of the named store */
    class Sample(val store: String, val n: Int) : Request()
    /** offers entries of the named store and asks for some in return */
    class Shuffle(val store: String, val entries: List<Entry>) : Request()
    /**
     * asks a bridge, or a tempus node that serves calls, to run a function and return its value. profile TEMPUS (the
     * default) writes the arguments in TEMPUS's subset (requestFrame); TRUST writes any term of TRUST's subset, as
     * term_to_binary writes it (termRequestFrame): tuples, floats, maps with any keys, nesting to the callee's
     * term_depth_max (at most 128, the ceiling, which this extension's TRUST writer allows)
     */
    class Call(val reqId: ByteArray, val module: String, val function: String, val args: List<Term>, val profile: EtfProfile = EtfProfile.TEMPUS) : Request()
    /** asks a bridge, or a tempus node that serves calls, to run a function; there is no reply. profile as for Call */
    class Cast(val reqId: ByteArray, val module: String, val function: String, val args: List<Term>, val profile: EtfProfile = EtfProfile.TEMPUS) : Request()

    fun body(): ByteArray = when (this) {
        is Sample -> sample(store, n)
        is Shuffle -> shuffle(store, entries)
        is Call -> if (profile == EtfProfile.TRUST) termRequestFrame("call", reqId, module, function, args) else requestFrame("call", reqId, module, function, args)
        is Cast -> if (profile == EtfProfile.TRUST) termRequestFrame("cast", reqId, module, function, args) else requestFrame("cast", reqId, module, function, args)
    }
}

// ---------------------------------------------------------------- the session of one connection
/** No tempus/2 session. event and what are the node's audit event and text for it. */
internal class LinkRefused(val event: String, val what: String) : Exception(what)

internal const val PQ_REFUSED = "the session engine refused a handshake message or a transport message; the connection is closed"
internal const val PQ_TIMEOUT = "the handshake was not finished in time; the connection is closed"

/** The text of a node's pq_established audit line. */
internal fun pqEstablished(server: Boolean): String =
    "$PQ_PROTOCOL, prologue $PQ_PROLOGUE, mutual, as " + if (server) "responder: the initiator's first message opened" else "initiator"

/**
 * The PQNoise handshake of a tempus/2 connection on a connected TCP socket, with one deadline (System.nanoTime) for
 * all of it. Dialing (peerKey given): to the holder of peerKey, with this peer's token as the payload of message 1.
 * Listening (peerKey null): the handshake, and then the dialer's first sealed message is read (it stays in the session
 * for the first frame read), so that the key of message 1 is the peer's. Returns the session, whose `peer` is the key
 * the peer has proved it holds; throws LinkRefused (the socket is then closed). why: the session's own word for a
 * refusal, for an Outcome.
 */
internal fun pqOpen(socket: Socket, me: Identity, deadline: Long, peerKey: ByteArray?, prologue: ByteArray = PQ_PROLOGUE.toByteArray(Charsets.US_ASCII),
                    why: (String) -> Unit = {}): PqSession {
    val arm = {
        val left = (deadline - System.nanoTime()) / 1_000_000
        if (left <= 0) throw SocketTimeoutException()
        socket.soTimeout = left.toInt().coerceAtLeast(1)
    }
    fun refused(event: String, text: String): LinkRefused {
        try { socket.close() } catch (e: IOException) { }
        return LinkRefused(event, text)
    }
    try {
        arm()
        if (peerKey == null) {
            val session = PqSession.respond(socket, me.key, me.pub, arm, prologue = prologue)
            session.confirm()
            return session
        }
        return PqSession.initiate(socket, me.key, me.pub, peerKey, me.token, arm, prologue)
    } catch (e: SocketTimeoutException) {
        throw refused("pq_handshake_timeout", PQ_TIMEOUT)
    } catch (e: PqClosed) {
        throw refused("closed_by_peer", "stage handshake")
    } catch (e: PqFailed) {
        why(e.why)
        throw refused("pq_refused", PQ_REFUSED)
    } catch (e: IOException) {
        throw refused("closed_by_peer", "stage handshake")
    }
}

/**
 * The Outcome of a connection that got no session: "timeout" when the connection's bound passed, else
 * "handshake_failed" with the session's own word for what was not accepted (why), or "closed during the handshake".
 */
private fun noSession(e: LinkRefused, why: String): Outcome = when (e.event) {
    "pq_handshake_timeout" -> Outcome("timeout", "handshake")
    "pq_refused" -> Outcome("handshake_failed", "handshake", why)
    else -> Outcome("handshake_failed", "handshake", "closed during the handshake")
}

// ---------------------------------------------------------------- one connection
internal sealed class Read {
    class Frame(val body: ByteArray) : Read()
    object Oversize : Read()
    class Ended(val what: String, val why: String) : Read()        // closed, timeout, handshake_failed
}

/** A session with ONE deadline for all of it. */
internal class Conn(val session: PqSession, var deadline: Long) {
    private val socket: Socket = session.socket
    var framesRead = 0
    var open = true
    var advert: Descriptor? = null
    var typ = ""
    private var until = Long.MAX_VALUE

    init { session.before = { arm() } }

    private fun arm() {
        val left = (minOf(until, deadline) - System.nanoTime()) / 1_000_000
        if (left <= 0) throw SocketTimeoutException()
        socket.soTimeout = left.toInt().coerceAtLeast(1)
    }

    /**
     * A new deadline, ms from now. A node calls it when it has answered an admitted request: while the node worked on
     * it the bound was the node's (a call's timeout can be longer than the connection's), and the answer and the
     * close then get a bound of their own, as the Silica connection actor sends the node's answer whenever it comes.
     */
    fun extend(ms: Long) { deadline = System.nanoTime() + ms * 1_000_000 }

    fun send(data: ByteArray) {
        try {
            arm()
            session.write(data)
        } catch (e: IOException) {
            // not reported here: the next read says what happened
        } catch (e: PqFailed) {
        }
    }

    fun read(): Read {
        try {
            val h = session.read(4)
            val size = ((h[0].toLong() and 0xff) shl 24) or ((h[1].toLong() and 0xff) shl 16) or ((h[2].toLong() and 0xff) shl 8) or (h[3].toLong() and 0xff)
            if (size > FRAME_MAX) return Read.Oversize      // refused from the length alone, before any of the body is read
            val body = session.read(size.toInt())
            framesRead += 1
            return Read.Frame(body)
        } catch (e: SocketTimeoutException) {
            return Read.Ended("timeout", "")
        } catch (e: PqClosed) {
            return Read.Ended("closed", "")
        } catch (e: PqFailed) {
            return if (framesRead == 0) Read.Ended("handshake_failed", e.why) else Read.Ended("closed", e.why)
        } catch (e: IOException) {
            return Read.Ended("closed", "")
        }
    }

    /**
     * Read and drop what the peer still sends, until it closes or the connection's bound passes (after a key_rotated
     * frame: closing with the peer's bytes unread could reset the connection and destroy the frame).
     */
    fun drain() {
        try {
            while (true) session.readSome()
        } catch (e: IOException) {
        } catch (e: PqFailed) {
        }
    }

    /**
     * Close so that what was last written arrives: end this side's sending (the TCP end of writing), read to the
     * peer's end for at most LINGER_MS, then close. Closing with unread bytes can reset the connection, and a reset
     * can destroy a frame the peer has not read yet. A tempus/2 frame carries its length, so a stream cut short is
     * seen as one: the session has no closing message of its own.
     */
    fun close() {
        if (!open) return
        open = false
        try {
            socket.shutdownOutput()
            until = System.nanoTime() + LINGER_MS * 1_000_000
            val input = socket.getInputStream()
            val sink = ByteArray(4096)
            while (true) {
                arm()
                if (input.read(sink) < 0) break
            }
        } catch (e: IOException) {
        }
        try {
            socket.close()
        } catch (e: IOException) {
        }
    }

    fun end(what: String, stage: String, reason: String = "", body: Body? = null, bytes: ByteArray = ByteArray(0), kid: ByteArray? = null,
            sent: String = ""): Outcome {
        close()
        return Outcome(what, stage, reason, body, bytes, advert, typ, kid, sent)
    }
}

/** The next frame, which must be one of the kinds wanted: the body, or the Outcome that ended the connection. */
private fun next(conn: Conn, stage: String, shuffleLength: Int, vararg want: String): Pair<Body?, Outcome?> {
    when (val r = conn.read()) {
        is Read.Oversize -> return null to conn.end("refused", stage, "a frame above the ceiling")
        is Read.Ended -> return null to conn.end(r.what, stage, r.why)
        is Read.Frame -> {
            val body = try {
                readBody(r.body, shuffleLength)
            } catch (e: Refused) {
                return null to conn.end("refused", stage, e.why, bytes = r.body)
            }
            if (body.kind() !in want) return null to conn.end("refused", stage, "${body.kind()} where ${want.joinToString(" or ")} was due", bytes = r.body)
            return body to null
        }
    }
}

/**
 * Admission, the same at both ends (semp-pqnoise.md 14.12; design sections 4 and 5): this side's advert at once (a
 * dialer's is the first sealed message of the session; a listener has read that message by now, see pqOpen); the
 * peer's advert, checked against the key of the handshake. There is no challenge and no response: the session is the
 * proof of possession. null when the peer is admitted, else the Outcome.
 *
 * A peer that refuses THIS side's token under another kid says so with a key_rotated frame where its next frame is
 * read: a dialer reads it in place of the reply, a listener in place of the request.
 */
private fun admit(conn: Conn, me: Identity, verifier: Verifier, shuffleLength: Int): Outcome? {
    conn.send(frame(advert(me.descriptor())))
    val (first, out1) = next(conn, "advert", shuffleLength, "advert")
    if (out1 != null) return out1
    val theirs = (first as Body.Advert).d
    conn.advert = theirs
    try {
        conn.typ = verifier.checkPeer(theirs, conn.session.peer).typ
    } catch (e: Refused) {
        // the one exception to silence: a token under another kid is answered with one key_rotated frame; what the
        // peer still sends is then read and dropped until it closes or the connection's bound passes
        if (e.why == "key_rotated") {
            conn.send(frame(keyRotated(verifier.kid)))
            conn.drain()
        }
        return conn.end("refused", "advert", e.why)
    }
    return null
}

internal fun hostPort(text: String): InetSocketAddress {
    val at = text.lastIndexOf(':')
    require(at > 0) { "an address is host:port" }
    return InetSocketAddress(text.substring(0, at), text.substring(at + 1).toInt())
}

/**
 * Settings every connection of a client needs. None has a default: the time bound for a whole connection and the
 * shuffle length are properties of the network the client joins.
 */
class Settings(val timeoutMs: Long, val shuffleLength: Int) {
    init {
        require(timeoutMs > 0) { "the time bound of a connection is positive" }
        require(shuffleLength in 1..ENTRIES_MAX) { "the shuffle length is 1 to $ENTRIES_MAX" }
    }
}

/**
 * Connect to the TEMPUS peer at "host:port" whose public key is `key` (1568 bytes: a sentinel's from the application's
 * configuration, any other peer's from its descriptor), be admitted, send ONE request and read its reply. The reply
 * must be the one the request calls for: a sample_reply or shuffle_reply for the same store, whose every entry verifies
 * for that store, or a result with the request's req_id. A cast has no reply: its ordinary end is "closed" at stage
 * "reply".
 *
 * Only the holder of `key` can complete the handshake, so the peer reached is the peer meant: its id is the SHA-512 of
 * `key`. When another program listens at the address the outcome is "handshake_failed" at "handshake". A key that is
 * not 1568 bytes is refused before anything is dialed: "unreachable" at "handshake", "the peer's key is not 1568 bytes".
 */
fun dial(addr: String, key: ByteArray, me: Identity, verifier: Verifier, request: Request, settings: Settings): Outcome {
    if (key.size != PUB_BYTES) return Outcome("unreachable", "handshake", "the peer's key is not 1568 bytes")
    val requestBody = when (request) {       // built before anything is sent: a request this client cannot make is the caller's fault
        is Request.Sample -> { require(request.n in 1..settings.shuffleLength) { "n is 1 to the shuffle length" }; request.body() }
        is Request.Shuffle -> { require(request.entries.size <= settings.shuffleLength) { "more entries than the shuffle length" }; request.body() }
        else -> request.body()
    }
    val deadline = System.nanoTime() + settings.timeoutMs * 1_000_000
    val socket = Socket()
    try {
        socket.connect(hostPort(addr), settings.timeoutMs.toInt())
    } catch (e: SocketTimeoutException) {
        socket.close()
        return Outcome("timeout", "handshake")
    } catch (e: IOException) {
        socket.close()
        return Outcome("unreachable", "handshake")
    }
    var why = ""
    val session = try {
        pqOpen(socket, me, deadline, key) { why = it }
    } catch (e: LinkRefused) {
        return noSession(e, why)
    }
    val conn = Conn(session, deadline)
    admit(conn, me, verifier, settings.shuffleLength)?.let { return it }
    // a call or a cast goes to a bridge or a tempus node, never to a sentinel (design sections 7 and 17.8, NQ-27): a
    // sentinel serves no call. A tempus node that serves no call closes (permission_denied, NQ-25).
    if ((request is Request.Call || request is Request.Cast) && conn.typ == "tempus_sentinel") return conn.end("refused", "request", "a sentinel serves no call")
    conn.send(frame(requestBody))
    val read = conn.read()
    if (read is Read.Oversize) return conn.end("refused", "reply", "a frame above the ceiling")
    if (read is Read.Ended) return conn.end(read.what, "reply", read.why)
    val bytes = (read as Read.Frame).body
    val body = try {
        val b = readBody(bytes, settings.shuffleLength)
        // where the reply was due the peer may say that this side's token is under another kid than its current one
        if (b is Body.KeyRotated) return conn.end("key_rotated", "reply", kid = b.kid)
        checkReply(request, b, verifier)
        b
    } catch (e: Refused) {
        return conn.end("refused", "reply", e.why, bytes = bytes)
    }
    return conn.end("reply", "done", body = body, bytes = bytes)
}

private fun checkReply(request: Request, b: Body, verifier: Verifier) {
    fun entries(kind: String, store: String, most: Int) {
        if (b !is Body.Entries || b.kind != kind) throw Refused("${b.kind()} where $kind was due")
        if (b.store != store) throw Refused("the reply names another store")
        if (b.entries.size > most) throw Refused("more entries than were asked for")
        b.entries.forEachIndexed { i, e ->
            try {
                verifier.checkEntry(e.d, store)
            } catch (why: Refused) {
                // one entry that does not verify refuses the whole frame: nothing of it may be used
                throw Refused("entry $i does not verify: ${why.why}")
            }
        }
    }
    when (request) {
        is Request.Sample -> entries("sample_reply", request.store, request.n)
        is Request.Shuffle -> entries("shuffle_reply", request.store, ENTRIES_MAX)
        is Request.Call -> {
            if (b !is Body.Result) throw Refused("${b.kind()} where result was due")
            if (!b.reqId.contentEquals(request.reqId)) throw Refused("the result names another req_id")
        }
        is Request.Cast -> throw Refused("${b.kind()} where no reply was due")
    }
}

/** What a Listener's handler is given: the verified request of an admitted peer. */
class Incoming(val body: Body, val peer: Descriptor, val typ: String, val index: Int)

/**
 * The listening position: a thread accepts connections on host:port, and each connection, in its own thread, is
 * admitted and has ONE request read. A shuffle (every entry verified for its store first) and a sample are given to
 * the handler, which returns the entries of the reply, or null to close with no reply. Any other request is closed
 * with no reply. Every connection ends as one Outcome, kept in accept order.
 */
class Listener(val identity: Identity, val verifier: Verifier, val settings: Settings, host: String, port: Int,
               val handler: (Incoming) -> List<Entry>?) : AutoCloseable {
    private val server: ServerSocket = ServerSocket()
    private val done = HashMap<Int, Outcome>()
    private val lock = Object()
    private val threads = ArrayList<Thread>()
    @Volatile private var stopping = false
    val address: String
    private val acceptor: Thread

    init {
        server.reuseAddress = true
        server.bind(InetSocketAddress(host, port), 64)
        server.soTimeout = 50
        address = "$host:${server.localPort}"
        acceptor = Thread { accept() }
        acceptor.isDaemon = true
        acceptor.start()
    }

    private fun accept() {
        var index = 0
        while (!stopping) {
            val raw = try {
                server.accept()
            } catch (e: SocketTimeoutException) {
                continue
            } catch (e: IOException) {
                break
            }
            val i = index++
            val t = Thread {
                val out = try {
                    serve(raw, i)
                } catch (e: Exception) {        // a fault of this program or of the handler, never the peer's doing: say so
                    try { raw.close() } catch (x: IOException) {}
                    Outcome("closed", "handshake", "internal error: ${e.javaClass.simpleName}: ${e.message}")
                }
                synchronized(lock) { done[i] = out; lock.notifyAll() }
            }
            t.isDaemon = true
            synchronized(threads) { threads.add(t) }
            t.start()
        }
    }

    private fun serve(raw: Socket, index: Int): Outcome {
        val deadline = System.nanoTime() + settings.timeoutMs * 1_000_000
        var why = ""
        val session = try {
            pqOpen(raw, identity, deadline, null) { why = it }
        } catch (e: LinkRefused) {
            return noSession(e, why)
        }
        val conn = Conn(session, deadline)
        admit(conn, identity, verifier, settings.shuffleLength)?.let { return it }
        val read = conn.read()
        if (read is Read.Oversize) return conn.end("refused", "request", "a frame above the ceiling")
        if (read is Read.Ended) return conn.end(read.what, "request", read.why)
        val bytes = (read as Read.Frame).body
        val body = try {
            val b = readBody(bytes, settings.shuffleLength)
            when (b) {
                // where the request was due the peer may say that this side's token is under another kid than its current one
                is Body.KeyRotated -> return conn.end("key_rotated", "request", kid = b.kid)
                is Body.Sample -> {}
                is Body.Entries -> {
                    if (b.kind != "shuffle") throw Refused("${b.kind} where a request was due")
                    b.entries.forEachIndexed { i, e ->
                        try {
                            verifier.checkEntry(e.d, b.store)
                        } catch (why: Refused) {
                            throw Refused("entry $i does not verify: ${why.why}")
                        }
                    }
                }
                else -> throw Refused("${b.kind()} where a request was due")
            }
            b
        } catch (e: Refused) {
            return conn.end("refused", "request", e.why, bytes = bytes)
        }
        val answer = handler(Incoming(body, conn.advert!!, conn.typ, index))
            ?: return conn.end("served", "done", body = body, bytes = bytes, sent = "close")
        val reply = when (body) {
            is Body.Sample -> { require(answer.size <= body.n) { "the handler answered a sample with more entries than were asked for" }; sampleReply(body.store, answer) }
            is Body.Entries -> { require(answer.size <= settings.shuffleLength) { "the handler answered with more entries than the shuffle length" }; shuffleReply(body.store, answer) }
            else -> throw IllegalStateException()
        }
        conn.send(frame(reply))
        return conn.end("served", "done", body = body, bytes = bytes, sent = "reply")
    }

    /**
     * The Outcomes of the first `count` connections in accept order, waiting up to waitMs for them (fewer when they
     * did not all end in time).
     */
    fun outcomes(count: Int, waitMs: Long): List<Outcome> {
        val until = System.nanoTime() + waitMs * 1_000_000
        synchronized(lock) {
            while (!(0 until count).all { it in done }) {
                val left = (until - System.nanoTime()) / 1_000_000
                if (left <= 0) break
                lock.wait(left)
            }
            return done.keys.sorted().filter { it < count }.map { done.getValue(it) }
        }
    }

    /** Stops accepting and waits for the connections in hand to end (each is bounded by the settings' time bound). */
    override fun close() {
        stopping = true
        acceptor.join()
        val all = synchronized(threads) { ArrayList(threads) }
        for (t in all) t.join()
        server.close()
    }
}
