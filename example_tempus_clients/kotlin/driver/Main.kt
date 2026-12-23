// A usable example, to be used carefully. See README.md beside the lib directory.
//
// The driver application of the extension: a thin program over the library in ../lib. It reads its values from
// the command line and from the files the command line names, hands them to the library, and prints what the library
// reports, one line each.
package bees.tempus

import java.nio.file.Files
import java.nio.file.Path
import java.security.SecureRandom
import java.util.LinkedHashMap
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.system.exitProcess

private const val USAGE = """bees-tempus-client: the driver of the Kotlin extension for TEMPUS. A usable example: use it carefully.

  gossip OPTIONS                      be a node of a TEMPUS network (an edge or a sentinel, as the token says): listen,
                                      join through the sentinels, shuffle the three stores on their timers, answer
                                      the peers that dial. Prints the node's own lines and, for every peer it comes
                                      to know, `learned STORE ID16 HOST:PORT`.
                                      Runs until it is interrupted or ended, or for --run-ms; then prints, per store,
                                      `known STORE: ID16 ...` (every peer it ever learned of, sorted).
  dial HOST:PORT OPTIONS REQUEST      connect to the holder of --peer-key, be admitted, send one request, print the
                                      outcome as one line
      REQUEST: sample STORE N
               shuffle STORE                        offers this client's own entry at age 0
               call REQ_ID MODULE FUNCTION [INT]...  to a bridge; the arguments are integers
               cast REQ_ID MODULE FUNCTION [INT]...  to a bridge; there is no reply
  listen HOST:PORT OPTIONS --count N  accept N connections; answer a sample or a shuffle of this client's own type
                                      with its own entry at age 0, and of another type with no entries; print each
                                      outcome as one line
  read-hex HEX SHUFFLE_LENGTH         read one frame body given as hex digits and print what it is

  OPTIONS, all required unless marked:
      --key FILE             this client's identity key: ML-KEM-1024, PEM (PKCS#8, not encrypted)
      --token FILE           its token from the producer, as hex digits in a file
      --addr HOST:PORT       the listen address this client advertises
      --producer-pub FILE    the producer's current public key (ML-DSA-87, 2592 bytes) as 5184 hex digits in a file
      --kid TEXT             the identifier of that key
      --skew SECONDS         the clock difference this client allows
      --timeout-ms MS        the time bound of a whole connection
      --shuffle-length N     dial and listen: the shuffle length of the network
      --whitelist-key FILE   optional, may be repeated: the public key of a bridge or sentinel this client accepts
                             (ML-KEM-1024, 1568 bytes, as 3136 hex digits in a file: the form a node's provisioning
                             run prints)
      --now SECONDS          optional: the time for token checks, in seconds since 1970 UTC, in place of the system clock
    dial only:
      --peer-key FILE        the public key of the peer dialed, in a file as above: a connection is dialed to a key
    gossip only (in place of --shuffle-length; --addr is also where the node listens; --now, when given, is the
    node's clock):
      --store-edge CAP:LEN:TICK_MS      capacity, shuffle length and tick of the edge store
      --store-bridge CAP:LEN:TICK_MS    the same of the bridge store
      --store-sentinel CAP:LEN:TICK_MS  the same of the sentinel store
      --join-retry-ms FIRST:MAX         the join's first and greatest retry delay
      --sentinel HOST:PORT=KEYFILE      may be repeated; none for a first sentinel. A sentinel is an address AND its
                             public key (a file as for --whitelist-key); a sentinel named is accepted without
                             --whitelist-key
      --run-ms MS            optional: stop after that long
  STORE is tempus_edge, tempus_bridge or tempus_sentinel.
"""

private class Options(args: List<String>) {
    val values = HashMap<String, MutableList<String>>()
    val rest = ArrayList<String>()

    init {
        var i = 0
        while (i < args.size) {
            val a = args[i]
            if (a.startsWith("--")) {
                if (i + 1 >= args.size) fail("the option $a needs a value")
                values.getOrPut(a) { ArrayList() }.add(args[i + 1])
                i += 2
            } else {
                rest.add(a)
                i += 1
            }
        }
    }

    fun one(name: String): String {
        val v = values[name] ?: fail("the option $name is required")
        if (v.size != 1) fail("the option $name is given once")
        return v[0]
    }

    fun maybe(name: String): String? = values[name]?.let { if (it.size != 1) fail("the option $name is given once") else it[0] }

    fun many(name: String): List<String> = values[name] ?: emptyList()
}

private fun fail(text: String): Nothing {
    System.err.println("bees-tempus-client: $text")
    exitProcess(2)
}

private fun identity(o: Options): Identity = Identity.load(Path.of(o.one("--key")),
    unhex(String(Files.readAllBytes(Path.of(o.one("--token"))), Charsets.US_ASCII).trim()), o.one("--addr"))

private fun producerPub(o: Options): ByteArray = readHexFile(Path.of(o.one("--producer-pub")), PRODUCER_PUB_BYTES, "the producer's ML-DSA-87 public key")

private class Setup(o: Options) {
    val me = identity(o)
    val now: () -> Long = o.maybe("--now")?.toLong()?.let { fixed -> { fixed } } ?: { System.currentTimeMillis() / 1000 }
    val verifier = Verifier(producerPub(o), o.one("--kid").toByteArray(Charsets.UTF_8), now, o.one("--skew").toLong(),
        o.many("--whitelist-key").map { peerId(readPublicKeyFile(Path.of(it))) })
    val timeoutMs = o.one("--timeout-ms").toLong()
    val settings = Settings(timeoutMs, o.one("--shuffle-length").toInt())
}

private fun storeConfig(text: String): StoreConfig {
    val p = text.split(":")
    if (p.size != 3) fail("a store is CAP:LEN:TICK_MS")
    return StoreConfig(p[0].toInt(), p[1].toInt(), p[2].toLong())
}

// What a node's configuration requires and the command line of `gossip` does not carry. The library has no defaults,
// so the driver states them here. They are the driver's choices for the gossip example, not recommendations: an
// application decides each of them for its own network.
private const val GOSSIP_INFLIGHT_MAX = 16            // accepted connections at once
private const val GOSSIP_CLOCK_BACK = "follow"        // a clock that goes back is followed
private val GOSSIP_CLOCK_BACK_LIMIT_S: Long? = null   // used under "stop" only
private const val GOSSIP_CLOCK_FAIL = "continue"      // a failed reading leaves the last good time in use (the Python and Swift drivers choose the same)
private const val GOSSIP_CLOCK_READ_MS = 1000L        // how often the clock is read

private val out = Object()

private fun say(line: String) {
    synchronized(out) {
        println(line)
        System.out.flush()
    }
}

private fun gossip(o: Options) {
    if (o.rest.isNotEmpty()) fail("gossip OPTIONS")
    val me = identity(o)
    val retry = o.one("--join-retry-ms").split(":")
    if (retry.size != 2) fail("--join-retry-ms is FIRST:MAX")
    val at = me.addr.lastIndexOf(':')
    if (at <= 0) fail("an address is host:port")
    // The node's configuration takes its whitelist as named public keys and names one of them for each sentinel. The
    // entries are named by their place: first each sentinel's key (a sentinel named is accepted), then the keys of
    // --whitelist-key.
    val whitelist = LinkedHashMap<String, ByteArray>()
    val sentinels = o.many("--sentinel").mapIndexed { k, text ->
        val eq = text.indexOf('=')
        val colon = if (eq > 0) text.lastIndexOf(':', eq) else -1
        if (eq <= 0 || colon <= 0) fail("a --sentinel is HOST:PORT=KEYFILE: a sentinel is an address and its public key")
        whitelist["sentinel${k + 1}"] = readPublicKeyFile(Path.of(text.substring(eq + 1)))
        SentinelAddress(text.substring(0, colon), text.substring(colon + 1, eq).toInt(), "sentinel${k + 1}")
    }
    o.many("--whitelist-key").forEachIndexed { k, file -> whitelist["key${k + 1}"] = readPublicKeyFile(Path.of(file)) }
    val config = TempusConfig(
        role = readToken(me.token).typ.removePrefix("tempus_"), listenAddress = me.addr.substring(0, at), port = me.addr.substring(at + 1).toInt(),
        sentinels = sentinels, edge = storeConfig(o.one("--store-edge")), bridge = storeConfig(o.one("--store-bridge")),
        sentinel = storeConfig(o.one("--store-sentinel")), producerKid = o.one("--kid").toByteArray(Charsets.UTF_8),
        producerKey = producerPub(o), whitelist = whitelist, shuffleTimeoutMs = o.one("--timeout-ms").toLong(),
        inflightMax = GOSSIP_INFLIGHT_MAX, clockSkewMs = o.one("--skew").toLong() * 1000, clockBack = GOSSIP_CLOCK_BACK,
        clockBackLimitS = GOSSIP_CLOCK_BACK_LIMIT_S, clockFail = GOSSIP_CLOCK_FAIL, clockReadMs = GOSSIP_CLOCK_READ_MS,
        joinRetryInitialMs = retry[0].toLong(), joinRetryMaxMs = retry[1].toLong())
    // the node's clock: the machine's, or the fixed time of --now
    val clock = o.maybe("--now")?.toLong()?.let { fixed -> WallClock { fixed } } ?: SystemWallClock
    val environment = NodeEnvironment(clock, SystemTimers(), SecureDraws(SecureRandom()), ::say)
    // every peer this node ever held in a store, from the views the node reports; the listener runs on the node's thread
    val known = PEER_TYPES.associateWith { java.util.TreeSet<String>() }
    val listener = NodeListener { _, event ->
        when (event) {
            is NodeEvent.ViewChanged -> for (e in event.entries) {
                val isNew = synchronized(known) { known.getValue(event.store).add(e.d.id8()) }
                if (isNew) say("learned ${event.store} ${e.d.id8()} ${e.d.addrText()}")
            }
            is NodeEvent.ListenFailed -> say("the node could not listen: ${event.why}")
            // a driver has no producer to ask for a new token: the node's own lines say what happened
            is NodeEvent.OwnTokenInvalid, is NodeEvent.KeyRotated, is NodeEvent.ClockUnreadable, is NodeEvent.Stopped -> {}
        }
    }
    val ended = CountDownLatch(1)
    val finished = CountDownLatch(1)
    Runtime.getRuntime().addShutdownHook(Thread {
        ended.countDown()
        finished.await(10, TimeUnit.SECONDS)
    })
    val node = try { TempusNode.start(config, me, listener, environment) } catch (e: ConfigRefused) { finished.countDown(); exitProcess(2) }
    val runMs = o.maybe("--run-ms")?.toLong()
    if (runMs == null) ended.await() else ended.await(runMs, TimeUnit.MILLISECONDS)
    node.close()
    synchronized(known) {
        for (t in PEER_TYPES) say("known $t: " + known.getValue(t).joinToString(" ").ifEmpty { "(none)" })
    }
    finished.countDown()
}

private fun ints(words: List<String>): List<Term> = words.map { TInt(it.toLong()) }

fun main(argv: Array<String>) {
    if (argv.isEmpty()) { print(USAGE); exitProcess(2) }
    // every command but read-hex verifies tokens, which needs OpenSSL's libcrypto (lib/OpenSsl.kt says why)
    if (argv[0] in setOf("gossip", "dial", "listen")) OpenSsl.missing().let { if (it.isNotEmpty()) fail(it) }
    try {
        when (argv[0]) {
            "read-hex" -> {
                if (argv.size != 3) fail("read-hex HEX SHUFFLE_LENGTH")
                try {
                    val b = readBody(unhex(argv[1]), argv[2].toInt())
                    println(Outcome("reply", "done", body = b).line().removePrefix("reply "))
                } catch (e: Refused) {
                    println("refused: ${e.why}")
                }
            }
            "gossip" -> gossip(Options(argv.drop(1)))
            "dial" -> {
                val o = Options(argv.drop(1))
                if (o.rest.size < 2) fail("dial HOST:PORT OPTIONS REQUEST")
                val s = Setup(o)
                val r = o.rest.drop(1)
                val request = when {
                    r[0] == "sample" && r.size == 3 -> Request.Sample(r[1], r[2].toInt())
                    r[0] == "shuffle" && r.size == 2 -> Request.Shuffle(r[1], listOf(s.me.entry(0)))
                    r[0] == "call" && r.size >= 4 -> Request.Call(r[1].toByteArray(Charsets.UTF_8), r[2], r[3], ints(r.drop(4)))
                    r[0] == "cast" && r.size >= 4 -> Request.Cast(r[1].toByteArray(Charsets.UTF_8), r[2], r[3], ints(r.drop(4)))
                    else -> fail("the request is: sample STORE N | shuffle STORE | call REQ_ID MODULE FUNCTION [INT]... | cast ...")
                }
                println(dial(o.rest[0], readPublicKeyFile(Path.of(o.one("--peer-key"))), s.me, s.verifier, request, s.settings).line())
            }
            "listen" -> {
                val o = Options(argv.drop(1))
                if (o.rest.size != 1) fail("listen HOST:PORT OPTIONS --count N")
                val s = Setup(o)
                val count = o.one("--count").toInt()
                val at = o.rest[0].lastIndexOf(':')
                if (at <= 0) fail("an address is host:port")
                val mine = readToken(s.me.token).typ
                Listener(s.me, s.verifier, s.settings, o.rest[0].substring(0, at), o.rest[0].substring(at + 1).toInt()) { rq ->
                    val store = when (val b = rq.body) { is Body.Sample -> b.store; is Body.Entries -> b.store; else -> "" }
                    if (store == mine) listOf(s.me.entry(0)) else emptyList()
                }.use { lis ->
                    System.err.println("listening on ${lis.address}")
                    var seen = 0
                    while (seen < count) {
                        val outs = lis.outcomes(seen + 1, 1000)
                        while (seen < outs.size) { println(outs[seen].line()); seen += 1 }
                    }
                }
            }
            else -> { print(USAGE); exitProcess(2) }
        }
    } catch (e: IllegalArgumentException) {
        fail(e.message ?: "a wrong argument")
    }
}
