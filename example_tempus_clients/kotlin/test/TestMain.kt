// Tests of the Kotlin example TEMPUS client, run by a plain main function (no test library is needed):
//
//   make -C example_tempus_clients/kotlin test
//
// Group 1, the frames golden: trials/t2_tempus_frames prints, for every frame and token it writes or mutates, a line
// `NAME hex HEX` and a line `NAME read: ...` saying what the Silica reader made of it. These tests build the same
// frames and tokens from the same inputs and require the same bytes, and read every HEX and require the same verdict.
// Group 2, the codec on its own. Group 3, the TEST ONLY identities and tokens: the keys of fixed seeds against the
// Python extension's (test/fixture_cases.py), key files both ways, real ML-DSA-87 tokens with the context "tempus/2
// token", the channel binding and the whitelist rule. Group 4, the admission cases of trials/t4_tempus_admission, made
// anew by the Python extension for every run, against the verdicts the Silica node recorded. Group 5, the client
// against itself over PQNoise sessions (tempus/2) on 127.0.0.1, a port the system assigns, and the session's refusals.
// No Silica program runs. No line printed holds a token or a port.
package bees.tempus.test

import bees.tempus.*
import java.net.Socket
import java.nio.file.Files
import java.nio.file.Path
import java.security.Security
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

private fun refusedWith(why: String?, block: () -> Unit) {
    try {
        block()
    } catch (e: Refused) {
        if (why != null && !e.why.contains(why)) throw AssertionError("refused with \"${e.why}\", wanted \"$why\"")
        return
    }
    throw AssertionError("not refused" + (why?.let { ", wanted \"$it\"" } ?: ""))
}

// ---------------------------------------------------------------- group 1: the fixed values of trials/t2_tempus_frames
private const val ADDR = "127.0.0.1:22801"
private val SIG = ByteArray(4627) { 'S'.code.toByte() }
private val PUB = ByteArray(1568) { 'p'.code.toByte() }
private val TOKEN = SIG + tokenPayload("k1", PUB, "tempus_edge", 1000, 2000)
private const val SHUFFLE_LENGTH = 3
// what the Silica library does not read and this client does not either: the frames of the test unit
private val TEST_FRAMES = setOf("tick", "clock", "clock of no time", "clock with a later reading", "clock before -1", "clock whose wait is 0")

private fun rep(ch: Char, n: Int) = ByteArray(n) { ch.code.toByte() }
private fun desc(id: ByteArray, pub: ByteArray = PUB, addr: String = ADDR, token: ByteArray = TOKEN) = Descriptor(id, pub, addr.toByteArray(), token)
private fun peer(ch: Char, age: Int) = Entry(age, desc(rep(ch, 64)))

private fun built(): Map<String, ByteArray> {
    val three = listOf(peer('A', 0), peer('B', 7), peer('C', 65535))
    val four = listOf(peer('D', 1)) + three
    fun one(d: Descriptor) = listOf(Entry(0, d))
    return linkedMapOf(
        "advert" to advert(desc(rep('A', 64))),
        "key_rotated" to keyRotated("k2".toByteArray()),
        "shuffle" to shuffle("tempus_edge", three),
        "shuffle_reply" to shuffleReply("tempus_bridge", emptyList()),
        "sample" to sample("tempus_sentinel", 2),
        "sample_reply" to sampleReply("tempus_sentinel", listOf(peer('B', 7))),
        "token" to TOKEN,
        "token of a bridge" to SIG + tokenPayload("producer-key-2026", rep('q', 1568), "tempus_bridge", 0, 1763424300),
        "token whose exp is not after nbf" to SIG + tokenPayload("k1", PUB, "tempus_edge", 2000, 2000),
        "token with a 1567-byte sub" to SIG + tokenPayload("k1", rep('p', 1567), "tempus_edge", 1000, 2000),
        "token with an empty kid" to SIG + tokenPayload("", PUB, "tempus_edge", 1000, 2000),
        "token with a 65-byte kid" to SIG + tokenPayload("k".repeat(65), PUB, "tempus_edge", 1000, 2000),
        "shuffle of four entries, shuffle length three" to shuffle("tempus_edge", four),
        "entry of age 65536" to shuffle("tempus_edge", listOf(peer('A', 65536))),
        "entry with a 63-byte id" to shuffle("tempus_edge", one(desc(rep('A', 63)))),
        "entry with a 1567-byte pub" to shuffle("tempus_edge", one(desc(rep('A', 64), pub = rep('p', 1567)))),
        "entry with a 2-byte addr" to shuffle("tempus_edge", one(desc(rep('A', 64), addr = "a:"))),
        "entry with a 262-byte addr" to shuffle("tempus_edge", one(desc(rep('A', 64), addr = "a".repeat(262)))),
        "entry with a 4627-byte token" to shuffle("tempus_edge", one(desc(rep('A', 64), token = SIG))),
        "advert with a 65-byte id" to advert(desc(rep('A', 65))),
        "sample of 0" to sample("tempus_edge", 0),
        "sample of 4, shuffle length three" to sample("tempus_edge", 4),
        "kid of no bytes" to keyRotated(ByteArray(0)),
    )
}

/** name -> (bytes, the Silica reader's text) from one output of the frames trial */
private fun parse(path: Path): Map<String, Pair<ByteArray, String>> {
    val hexes = LinkedHashMap<String, ByteArray>()
    val reads = HashMap<String, String>()
    // a run of 8 or more equal bytes is written [N*HH] (trials/t2_tempus_frames/frames.silica)
    val run = Regex("""\[(\d+)\*([0-9a-f]{2})\]""")
    for (line in Files.readAllLines(path)) {
        if (line.contains(" hex ")) hexes[line.substringBefore(" hex ")] = unhex(run.replace(line.substringAfter(" hex ")) { it.groupValues[2].repeat(it.groupValues[1].toInt()) })
        else if (line.endsWith(" hex")) hexes[line.removeSuffix(" hex")] = ByteArray(0)
        else if (line.contains(" read: ")) reads[line.substringBefore(" read: ")] = line.substringAfter(" read: ")
    }
    return hexes.mapValues { (name, bytes) -> bytes to reads.getValue(name) }
}

private fun accepts(name: String, data: ByteArray): String? = try {
    if (name.startsWith("token")) readToken(data) else readBody(data, SHUFFLE_LENGTH)
    null
} catch (e: Refused) {
    e.why
}

private fun framesGolden(root: Path) {
    val leaf = root.resolve("trials/t2_tempus_frames")
    val goldens = Files.list(leaf).use { s -> s.filter { it.fileName.toString().matches(Regex("""frames\..*\.scout""")) }.sorted().toList() }
    check("frames golden: there is a recorded output to compare with") { if (goldens.isEmpty()) throw AssertionError("no frames.*.scout in $leaf") }
    for (path in goldens) {
        val name = path.fileName.toString()
        val seen = parse(path)
        check("frames golden $name: the same bytes from the same inputs (${built().size} frames and tokens)") {
            for ((n, data) in built()) eq(hex(data), hex((seen[n] ?: throw AssertionError("no line for $n")).first), n)
        }
        check("frames golden $name: the same verdict on every frame the library reads") {
            var n = 0
            for ((frameName, pair) in seen) {
                val (data, text) = pair
                if (frameName in TEST_FRAMES || frameName == "done") continue
                val silicaOk = !text.contains("refused")
                val why = accepts(frameName, data)
                if ((why == null) != silicaOk) throw AssertionError("$frameName: Silica says \"$text\", Kotlin says \"${why ?: "accepted"}\"")
                n += 1
            }
            if (n < 37) throw AssertionError("only $n frames compared")
        }
        check("frames golden $name: the test unit's frames (tick, clock) and their answer (done) are frames of no kind to this client") {
            for (frameName in TEST_FRAMES + "done") eq(accepts(frameName, seen.getValue(frameName).first), "unknown kind", frameName)
        }
        check("frames golden $name: the same fields read") {
            val b = readBody(seen.getValue("shuffle").first, SHUFFLE_LENGTH) as Body.Entries
            eq(b.kind to b.store, "shuffle" to "tempus_edge")
            eq(b.entries.map { it.age to String(it.d.id.copyOf(4)) }, listOf(0 to "AAAA", 7 to "BBBB", 65535 to "CCCC"))
            val t = readToken(seen.getValue("token").first)
            eq(listOf(String(t.kid), t.typ, t.nbf, t.exp, t.payload.size, t.sig.size), listOf("k1", "tempus_edge", 1000L, 2000L, 1634, 4627))
            // the two frames tempus/1 had for a proof of possession are refused by both readers
            for (old in listOf("a pop_challenge of tempus/1", "a pop_response of tempus/1")) {
                eq(seen.getValue(old).second.contains("refused"), true, old)
                eq(accepts(old, seen.getValue(old).first) != null, true, "$old is refused here too")
            }
            val s = readBody(seen.getValue("sample").first, SHUFFLE_LENGTH) as Body.Sample
            eq(s.store to s.n, "tempus_sentinel" to 2)
            val a = readBody(seen.getValue("advert").first, SHUFFLE_LENGTH) as Body.Advert
            eq(a.d.addrText(), ADDR)
        }
    }
}

// ---------------------------------------------------------------- group 2: the codec on its own
private fun codec() {
    check("codec: every frame decodes and encodes to the same bytes") {
        for ((name, data) in built()) if (!name.startsWith("token")) eq(hex(etfEncode(etfDecode(data))), hex(data), name)
    }
    check("codec: map keys are written in the byte order of their names") {
        val body = String(sample("tempus_edge", 1), Charsets.ISO_8859_1)
        val n = body.indexOf("w\u0001n"); val s = body.indexOf("w\u0005store"); val t = body.indexOf("w\u0001t")
        if (!(n in 0 until s && s < t)) throw AssertionError("order n=$n store=$s t=$t")
        // whatever order the caller gives the keys in
        eq(hex(etfEncode(TMap(linkedMapOf("t" to TAtom("x"), "b" to TInt(1), "ab" to TInt(2), "a" to TInt(3))))),
            hex(etfEncode(TMap(linkedMapOf("a" to TInt(3), "ab" to TInt(2), "b" to TInt(1), "t" to TAtom("x"))))))
    }
    check("codec: integers 0 to 255 as tag 97, larger ones that fit 32 bits as tag 98, an empty list as tag 106 alone") {
        eq(hex(etfEncode(TInt(255))), "8361ff"); eq(hex(etfEncode(TInt(256))), "836200000100"); eq(hex(etfEncode(TInt(-1))), "8362ffffffff")
        eq(hex(etfEncode(TInt(4000000000))), "836e0400" + "00286bee"); eq(hex(etfEncode(TList(emptyList()))), "836a")
        eq(etfDecode(etfEncode(TInt(4000000000))), TInt(4000000000))
    }
    check("codec: a frame is its body after a 4-byte length, most significant byte first") {
        eq(hex(frame(sample("tempus_edge", 1)).copyOf(4)), "0000002a")
        eq(sample("tempus_edge", 1).size, 42)
    }
    check("codec: the reader's refusals") {
        refusedWith("truncated") { readBody(ByteArray(0), 3) }
        refusedWith("bad_version") { readBody(unhex("82"), 3) }
        refusedWith("trailing_bytes") { readBody(sample("tempus_edge", 1) + 0, 3) }
        refusedWith("bad_tag") { readBody(unhex("836800"), 3) }
        refusedWith("bad_tag") { readBody(unhex("83740000000161016101"), 3) }
        refusedWith("duplicate_field") { readBody(unhex("8374000000027701747706" + hex("sample".toByteArray()) + "7701747706" + hex("sample".toByteArray())), 3) }
        refusedWith("unknown_field") { readBody(etfEncode(TMap(mapOf("t" to TAtom("sample"), "store" to TAtom("tempus_edge"), "n" to TInt(1), "x" to TInt(1)))), 3) }
        refusedWith("missing_field") { readBody(etfEncode(TMap(mapOf("t" to TAtom("sample"), "store" to TAtom("tempus_edge")))), 3) }
        refusedWith("too_deep") { etfDecode(unhex("83" + "6c00000001".repeat(8) + "6a".repeat(9))) }
        refusedWith("not UTF-8") { readBody(unhex("83740000000177017477 02 c328".replace(" ", "")), 3) }
        refusedWith("too_large") { etfDecode(ByteArray(FRAME_MAX + 1)) }
    }
    check("codec: TRUST's call and cast frames are the bytes the Python example writes, and its result is read") {
        eq(hex(requestFrame("call", "p2".toByteArray(), "demo", "add", listOf(TInt(2), TInt(3)))),
            "83740000000877016161027704617267736c00000002610261036a770166770361646477016d770464656d6f77046f707473740000000077067265715f69646d000000027032770174770463616c6c77037665726101")
        eq(hex(requestFrame("cast", "p7".toByteArray(), "demo", "note", listOf(TInt(7)))),
            "83740000000877016161017704617267736c0000000161076a77016677046e6f746577016d770464656d6f77046f707473740000000077067265715f69646d00000002703777017477046361737477037665726101")
        val r = readBody(unhex("83740000000477067265715f69646d0000000270327701747706726573756c74770576616c7565610577037665726101"), 3) as Body.Result
        eq(String(r.reqId) to r.value, "p2" to TInt(5))
    }
    check("codec: the identifier of a key is its SHA-512") {
        eq(peerId(PUB).size, 64)
        eq(hex(peerId(PUB)), hex(java.security.MessageDigest.getInstance("SHA-512").digest(PUB)))
    }
}

// ---------------------------------------------------------------- group 2b: the TERM profile (the Silica codec's terms)
/** the reason a block was refused with, or null when it was not */
private fun refusal(block: () -> Unit): String? = try {
    block()
    null
} catch (e: Refused) {
    e.why
}

/** the block must be refused as the caller's fault: a value with no form in the profile asked for */
private fun unencodable(what: String, block: () -> Unit) {
    try {
        block()
    } catch (e: IllegalArgumentException) {
        return
    }
    throw AssertionError("$what: written")
}

private fun ints(vararg n: Long): List<Term> = n.map { TInt(it) }

private val BIG = byteArrayOf(0, 0, 0, 0, 0, 0, 0, 0, 1)
private val PID = unhex("8358" + "7703614062" + "00000001" + "00000000" + "00000000")

private fun termProfile() {
    val term = EtfProfile.TERM
    check("codec, TERM profile: each term against the bytes term_to_binary/1 writes for it, both ways") {
        val terms = listOf(
            Triple("{1,true}", TTuple(listOf(TInt(1), TAtom("true"))), "8368026101770474727565"),
            Triple("{}", TTuple(emptyList()), "836800"),
            Triple("1.5", TFloat(1.5), "83463ff8000000000000"),
            Triple("-0.25", TFloat(-0.25), "8346bfd0000000000000"),
            Triple("[1,2,3]", TList(ints(1, 2, 3)), "836b0003010203"),
            Triple("[1,256]", TList(ints(1, 256)), "836c00000002610162000001006a"),
            Triple("[1|2]", TImproperList(ints(1), TInt(2)), "836c0000000161016102"),
            Triple("#{1 => a}", TPairs(listOf(TPair(TInt(1), TAtom("a")))), "8374000000016101770161"),
            Triple("#{a => 1}", TMap(mapOf("a" to TInt(1))), "8374000000017701616101"),
            Triple("1 bsl 64", TBigInt(false, BIG), "836e0900000000000000000001"),
            Triple("-(1 bsl 64)", TBigInt(true, BIG), "836e0901000000000000000001"),
            Triple("<<1:3>>", TBitString(byteArrayOf(0x20), 3), "834d000000010320"),
            Triple("<<\"hi\">>", TBin("hi".toByteArray()), "836d000000026869"),
            Triple("{ok,[{x,2.0}]}", TTuple(listOf(TAtom("ok"), TList(listOf(TTuple(listOf(TAtom("x"), TFloat(2.0))))))),
                "83680277026f6b6c000000016802770178464000000000000000" + "6a"),
        )
        for ((what, t, want) in terms) {
            eq(hex(etfEncode(t, term)), want, "the term $what")
            eq(etfDecode(unhex(want), profile = term), t, "the term $what read back")
        }
    }
    check("codec, TERM profile: other encodings of the same value are read as that value") {
        eq(etfDecode(unhex("83640002") + "ab".toByteArray(), profile = term), TAtom("ab"), "a Latin-1 atom")
        eq(etfDecode(unhex("837301e9"), profile = term), TAtom("é"), "a small Latin-1 atom")
        eq(etfDecode(unhex("836c00000002610161026a"), profile = term), TList(ints(1, 2)), "a list of bytes as LIST_EXT")
        eq(etfDecode(unhex("836b0000"), profile = term), TList(emptyList()), "STRING_EXT of length 0 is nil")
        eq(etfDecode(unhex("836e02000001"), profile = term), TInt(256), "a big integer that fits is an integer")
        eq(etfDecode(unhex("836f0000000900000000000000000001"), profile = term), TBigInt(false, BIG), "LARGE_BIG_EXT")
        eq(etfDecode(unhex("834d0000000108ff"), profile = term), TBin(unhex("ff")), "a bit string of 8 bits is a binary")
        eq(etfDecode(unhex("834d00000001033f"), profile = term), TBitString(byteArrayOf(0x20), 3), "the unused bits of a bit string are cleared")
        eq(etfDecode(unhex("83690000000261016102"), profile = term), TTuple(ints(1, 2)), "LARGE_TUPLE_EXT")
        eq(hex(etfEncode(TTuple(List(256) { TInt(0) }), term).copyOf(6)), "836900000100", "a tuple of 256 is LARGE_TUPLE_EXT")
    }
    check("codec, TERM profile: pids, references, ports and funs are carried as their own bytes") {
        val pidTerm = TOpaque(PID.copyOfRange(1, PID.size))
        eq(etfDecode(PID, profile = term), pidTerm, "a pid is carried")
        eq(hex(etfEncode(pidTerm, term)), hex(PID), "a carried pid is written unchanged")
        val ref = unhex("835a000177036140620000000100000002")
        eq(etfDecode(ref, profile = term), TOpaque(ref.copyOfRange(1, ref.size)), "a reference is carried")
        val export = unhex("837177016d7701666102")
        eq(etfDecode(export, profile = term), TOpaque(export.copyOfRange(1, export.size)), "an export fun is carried")
        unencodable("bytes that are not one carried term") { etfEncode(TOpaque(unhex("5877")), term) }
    }
    check("codec, TERM profile: the reader's refusals and the writer's") {
        for ((bad, why) in listOf("8374000000026101610161016102" to "duplicate_field",
                "83740000000268016101610168016101" + "6102" to "duplicate_field",
                "83467ff0000000000000" to "bad_tag",
                "8363" to "unsupported", "8350" to "unsupported",
                "834d000000010920" to "out_of_range", "836e010201" to "bad_tag",
                "836802" to "truncated")) {
            eq(refusal { etfDecode(unhex(bad), profile = term) }, why, "the TERM reader refuses $bad")
        }
        eq(refusal { etfDecode(unhex("83" + "6801".repeat(65) + "6a"), profile = term) }, "too_deep", "nested deeper than 64")
        unencodable("a key twice") { etfEncode(TPairs(listOf(TPair(TInt(1), TInt(1)), TPair(TInt(1), TInt(2)))), term) }
        unencodable("a float that is not finite") { etfEncode(TFloat(Double.POSITIVE_INFINITY), term) }
        unencodable("an improper list with a list tail") { etfEncode(TImproperList(ints(1), TList(ints(2))), term) }
    }
    check("codec: the TEMPUS profile is unchanged: it neither writes nor reads the terms outside tempus/2") {
        unencodable("a tuple") { etfEncode(TTuple(ints(1, 2))) }
        unencodable("a float") { etfEncode(TFloat(1.5)) }
        eq(refusal { etfDecode(unhex("83463ff8000000000000")) }, "bad_tag", "the tempus/2 reader refuses a float")
        eq(refusal { etfDecode(unhex("836b0003010203")) }, "bad_tag", "the tempus/2 reader refuses STRING_EXT")
        eq(refusal { etfDecode(PID) }, "unsupported", "the tempus/2 reader refuses a pid")
    }
    check("codec: TRUST's frames with arguments and values of any shape") {
        eq(hex(termRequestFrame("call", "1".toByteArray(), "bees_c3", "add", ints(2, 40))),
            "83740000000877016161027704617267736b00020228770166770361646477016d7707626565735f633377046f707473740000000077067265715f69646d0000000131770174770463616c6c77037665726101",
            "a call with byte arguments in the TRUST profile")
        val arg = TTuple(listOf(TAtom("pt"), TFloat(1.5), TInt(-3)))
        val call = etfDecode(termRequestFrame("call", "2".toByteArray(), "m", "f", listOf(arg)), profile = term) as TMap
        eq(call.fields["t"], TAtom("call"), "a call with a tuple argument: its kind")
        eq(call.fields["args"], TList(listOf(arg)), "a call with a tuple argument: its args")
        val value = TTuple(listOf(TAtom("ok"), TFloat(0.5)))
        val res = resultFrame("2".toByteArray(), value)
        val r = readBody(res, 3) as Body.Result
        eq(String(r.reqId) to r.value, "2" to value, "a result with a tuple value")
        eq(refusal { etfDecode(res) }, "bad_tag", "a result with a tuple value is no term of TEMPUS's subset")
        // only TRUST's result is read in the TRUST profile: a tempus/2 frame that carries a tuple is still refused
        val sample = etfEncode(TMap(mapOf("t" to TAtom("sample"), "store" to TAtom("tempus_edge"), "n" to TTuple(ints(1)))), term)
        eq(refusal { readBody(sample, 3) }, "bad_tag", "a sample whose n is a tuple")
    }
    val trust = EtfProfile.TRUST
    val pidTerm = TOpaque(PID.copyOfRange(1, PID.size))
    val bigTerm = TBigInt(false, ByteArray(256).also { it[255] = 1 })
    check("codec, TRUST profile: TRUST's frames carry TRUST's subset only, as a Silica bridge does") {
        val outside = listOf("a pid" to pidTerm, "a bit string" to TBitString(byteArrayOf(0x20), 3),
            "an improper list" to TImproperList(ints(1), TInt(2)), "an integer of 256 bytes" to bigTerm)
        for ((what, t) in outside) {
            unencodable("a call with $what") { termRequestFrame("call", "1".toByteArray(), "m", "f", listOf(t)) }
            unencodable("a result with $what") { resultFrame("1".toByteArray(), t) }
            unencodable("$what in a tuple, in the TRUST profile") { etfEncode(TTuple(listOf(t)), trust) }
            unencodable("$what as a map key, in the TRUST profile") { etfEncode(TPairs(listOf(TPair(t, TInt(1)))), trust) }
        }
        eq(hex(etfEncode(TBitString(unhex("6869"), 8), trust)), "836d000000026869", "a bit string of 8 bits is a binary")
        eq(hex(etfEncode(TBigInt(false, BIG), trust)), "836e0900000000000000000001", "an integer of 9 bytes is SMALL_BIG_EXT")
        for ((bad, why) in listOf(hex(PID) to "unsupported", "834d000000010320" to "unsupported",
                "836c0000000161016102" to "bad_tag", "836f0000000900000000000000000001" to "unsupported",
                "8363" to "unsupported", "8350" to "unsupported", "836c000000016101" to "truncated",
                "836801" + hex(PID).substring(2) to "unsupported",
                "836c000000016101" + "6c00000001610261" + "03" to "bad_tag")) {
            eq(refusal { etfDecode(unhex(bad), profile = trust) }, why, "the TRUST reader refuses $bad")
        }
        // the TRUST reader is the TERM reader inside the subset: the same values, limits and reasons
        eq(etfDecode(unhex("8374000000016101770161"), profile = trust), TPairs(listOf(TPair(TInt(1), TAtom("a")))), "a map with an integer key")
        eq(etfDecode(unhex("836e0900000000000000000001"), profile = trust), TBigInt(false, BIG), "SMALL_BIG_EXT")
        eq(etfDecode(unhex("836c00000002610161026a"), profile = trust), TList(ints(1, 2)), "a proper list")
        eq(refusal { etfDecode(unhex("83467ff0000000000000"), profile = trust) }, "bad_tag", "a float that is not finite")
        eq(refusal { etfDecode(unhex("8374000000026101610161016102"), profile = trust) }, "duplicate_field", "a key twice")
        eq(refusal { etfDecode(unhex("83" + "6801".repeat(129) + "6a"), profile = trust) }, "too_deep", "nested deeper than a frame's 128")
        // a tuple and a float still go both ways
        val arg = TTuple(listOf(TAtom("pt"), TFloat(1.5), TInt(-3)))
        val call = etfDecode(termRequestFrame("call", "3".toByteArray(), "m", "f", listOf(arg)), profile = trust) as TMap
        eq(call.fields["args"], TList(listOf(arg)), "a call with a tuple argument, read in the TRUST profile")
        val value = TTuple(listOf(TAtom("ok"), TFloat(0.5)))
        val res = resultFrame("2".toByteArray(), value)
        eq(hex(res), "83740000000477067265715f69646d00000001327701747706726573756c74770576616c7565680277026f6b463fe000000000000077037665726101",
            "a result with a tuple value")
        eq(etfDecode(res, profile = trust), etfDecode(res, profile = term), "the result read in both profiles")
        eq((readBody(resultFrame("4".toByteArray(), TFloat(-0.25)), 3) as Body.Result).value, TFloat(-0.25), "a result with a float value")
        // a result that carries a pid is written by the TERM profile only, and this client refuses it
        val pidResult = etfEncode(TMap(mapOf("t" to TAtom("result"), "ver" to TInt(1), "req_id" to TBin("5".toByteArray()), "value" to pidTerm)), term)
        eq(refusal { readBody(pidResult, 3) }, "unsupported", "a result whose value is a pid")
        eq(refusal { etfDecode(pidResult, profile = trust) }, "unsupported", "a result whose value is a pid, in the TRUST profile")
    }
    check("codec: the TRUST profile nests a frame to 128 (ruling NQ-28), the TERM profile keeps 64") {
        // depths as term_depth_max counts them: the frame's map at 0, its values at 1
        fun nested(levels: Int): Term {
            var t: Term = TInt(7)
            repeat(levels) { t = TList(listOf(TAtom("x"), t)) }
            return t
        }
        val deepValue = nested(99)  // the value's 99 lists at 1 to 99: the 7 at 100
        eq((readBody(resultFrame("9".toByteArray(), deepValue), 3) as Body.Result).value, deepValue, "a result nested 100 deep is read back")
        eq(readResult(resultFrame("9".toByteArray(), deepValue)).value, deepValue, "a result nested 100 deep, as a node that called reads it")
        val deepArg = nested(98)  // args at 1, the argument's 98 lists at 2 to 99: the 7 at 100
        val call = etfDecode(termRequestFrame("call", "9".toByteArray(), "m", "f", listOf(deepArg)), profile = trust) as TMap
        eq(call.fields["args"], TList(listOf(deepArg)), "a call nested 100 deep is read back")
        // at the ceiling: a result nested 128 deep goes both ways; one nested 129 deep is neither written nor read
        val ceiling = nested(127)
        eq((readBody(resultFrame("9".toByteArray(), ceiling), 3) as Body.Result).value, ceiling, "a result nested 128 deep is read back")
        unencodable("a result nested 129 deep") { resultFrame("9".toByteArray(), nested(128)) }
        // {v => [[...[7]...]]}: its map at 0, the 7 at lists + 1
        fun frameHex(lists: Int) = "83" + "7400000001" + "770176" + "6c00000001".repeat(lists) + "6107" + "6a".repeat(lists)
        eq(etfDecode(unhex(frameHex(127)), profile = trust) is TMap, true, "the TRUST reader takes a frame nested 128 deep")
        eq(refusal { etfDecode(unhex(frameHex(128)), profile = trust) }, "too_deep", "the TRUST reader refuses a frame nested 129 deep")
        // the TERM profile still refuses 65, both ways
        unencodable("65 levels in the TERM profile") { etfEncode(nested(64), term) }
        eq(etfEncode(nested(63), term).isNotEmpty(), true, "64 levels in the TERM profile are written")
        eq(refusal { etfDecode(etfEncode(nested(64), trust), profile = term) }, "too_deep", "the TERM reader refuses 65 levels")
    }
}

// ---------------------------------------------------------------- group 3: the TEST ONLY identities and tokens
private fun identities(cases: FixtureCases, made: Path) {
    val ids = Ids()
    val producer = fixtureKey(0)
    val old = fixtureKey(96)
    val out = ArrayList<String>()          // what Kotlin made, for the Python extension to check (fixture_cases.py verify)
    check("identities: the keys of fixed seeds are the keys the Python extension makes of the same seeds (8 ML-KEM-1024, 4 ML-DSA-87)") {
        val kem = cases.all("kem")
        eq(kem.map { it[0].toInt() }.sorted(), ids.seeds.values.sorted())
        for ((first, pub) in kem) {
            val (_, mine) = fixtureKemKey(seedOf(first.toInt()))
            eq(mine.size, 1568); eq(hex(mine), pub, "the identity key of seed $first")
            eq(hex(peerId(mine)), hex(sha512(mine)), "its peer id")
        }
        val dsa = cases.all("producer")
        eq(dsa.size, 4)
        for ((first, pub) in dsa) { eq(fixtureKey(first.toInt()).pub.size, 2592); eq(hex(fixtureKey(first.toInt()).pub), pub, "the producer key of seed $first") }
        out.add("pub|32|${hex(ids.pub("node"))}")
    }
    check("identities: a key file is written for its owner only and read back as the same key; a key file the Python extension wrote is read as the same key") {
        val dir = made.parent
        ids.write("node", dir)
        val file = dir.resolve("node-key.pem")
        eq(java.nio.file.attribute.PosixFilePermissions.toString(Files.getPosixFilePermissions(file)), "rw-------")
        val me = Identity.load(file, NO_TOKEN, "127.0.0.1:1")
        eq(hex(me.pub), hex(ids.pub("node"))); eq(hex(me.peerId), hex(peerId(ids.pub("node"))))
        eq(hex(readPublicKeyFile(dir.resolve("node.pub"))), hex(ids.pub("node")), "the public key file")
        out.add("keyfile|$file|${hex(me.pub)}")
        val (path, pub) = cases.one("keyfile")
        eq(hex(Identity.load(Path.of(path), NO_TOKEN, "127.0.0.1:1").pub), pub, "the Python extension's key file")
        // a key the application makes: its public key is the pair's, and the file holds the same key
        val pair = Identity.newKey()
        val fresh = dir.resolve("fresh-key.pem")
        Identity.writeKey(pair.private, fresh)
        eq(hex(Identity.load(fresh, NO_TOKEN, "127.0.0.1:1").pub), hex(mlkemPublicBytes(pair.public)), "a new key, written and read")
        eq(Identity.of(pair, NO_TOKEN, "127.0.0.1:1").pub.size, 1568)
        Files.delete(fresh)
    }
    check("identities: the three forms a key file may have (the seed, the expanded key, both) give the same public key") {
        // the JDK writes the form its security property names; the same key pair is written in each
        val pair = Identity.newKey()
        val want = hex(mlkemPublicBytes(pair.public))
        val before = Security.getProperty("jdk.mlkem.pkcs8.encoding")
        val sizes = ArrayList<Int>()
        try {
            for (form in listOf("seed", "expandedkey", "both")) {
                Security.setProperty("jdk.mlkem.pkcs8.encoding", form)
                val der = java.security.KeyFactory.getInstance("ML-KEM-1024").translateKey(pair.private).encoded
                sizes.add(der.size)
                val pem = "-----BEGIN PRIVATE KEY-----\n" + java.util.Base64.getMimeEncoder().encodeToString(der) + "\n-----END PRIVATE KEY-----\n"
                eq(hex(readIdentityKey(pem.toByteArray()).second), want, "the form $form")
            }
        } finally {
            Security.setProperty("jdk.mlkem.pkcs8.encoding", before ?: "seed")
        }
        eq(sizes, listOf(86, 3196, 3266), "the three forms were three forms")
    }
    check("identities: a private key that is not the public key's is refused, and a key or a token of another size") {
        val a = fixtureKemKey(seedOf(32)); val b = fixtureKemKey(seedOf(64))
        for (bad in listOf<() -> Unit>({ Identity(a.first, b.second, NO_TOKEN, "127.0.0.1:1") }, { Identity(a.first, a.second.copyOf(1567), NO_TOKEN, "127.0.0.1:1") },
            { Identity(a.first, a.second, ByteArray(4627), "127.0.0.1:1") }, { Identity(a.first, a.second, NO_TOKEN, "a:") },
            { readIdentityKey("-----BEGIN PRIVATE KEY-----\nMC4CAQAwBQYDK2VwBCIEIAABAgMEBQYHCAkKCwwNDg8QERITFBUWFxgZGhscHR4f\n-----END PRIVATE KEY-----\n".toByteArray()) })) {
            try { bad(); throw AssertionError("not refused") } catch (e: IllegalArgumentException) { }
        }
    }
    check("identities: a real token is verified, and refused outside its time, under another kid, under another key, when changed, and without the context") {
        val sub = ids.pub("node")
        val token = makeToken(producer, "k1", sub, "tempus_edge", 1000, 2000)
        eq(token.size, 4627 + tokenPayload("k1", sub, "tempus_edge", 1000, 2000).size)
        out.add("token|${hex(sub)}|${hex(token)}")
        val d = Descriptor(peerId(sub), sub, ADDR.toByteArray(), token)
        fun v(now: Long, skew: Long, kid: String = "k1", key: ByteArray = producer.pub) = Verifier(key, kid.toByteArray(), { now }, skew, emptyList())
        eq(hex(v(1500, 0).checkEntry(d, "tempus_edge").sub), hex(sub))
        for ((now, skew, ok) in listOf(Triple(999L, 0L, false), Triple(999L, 1L, true), Triple(2000L, 0L, false), Triple(2000L, 1L, true), Triple(2001L, 1L, false))) {
            if (ok) v(now, skew).checkEntry(d, "tempus_edge") else refusedWith(null) { v(now, skew).checkEntry(d, "tempus_edge") }
        }
        refusedWith("key_rotated") { v(1500, 0, kid = "k2").checkEntry(d, "tempus_edge") }
        refusedWith("the signature does not verify") { v(1500, 0, key = old.pub).checkEntry(d, "tempus_edge") }
        for (at in listOf(70, 4700)) {                      // a bit of the signature, a bit of the payload
            val flipped = token.copyOf(); flipped[at] = (flipped[at].toInt() xor 1).toByte()
            refusedWith(null) { v(1500, 0).checkEntry(Descriptor(d.id, d.pub, d.addr, flipped), "tempus_edge") }
        }
        refusedWith("typ is not the store's type") { v(1500, 0).checkEntry(d, "tempus_bridge") }
        // the signature is made with the context "tempus/2 token": the same key without it, or with another, does not verify
        val payload = tokenPayload("k1", sub, "tempus_edge", 1000, 2000)
        for (context in listOf(ByteArray(0), "tempus/1 token".toByteArray())) {
            val other = producer.sign(payload, context) + payload
            eq(OpenSsl.mldsa87Verify(producer.pub, payload, other.copyOf(4627), context), true, "it is a signature under its own context")
            refusedWith("the signature does not verify") { v(1500, 0).checkEntry(Descriptor(d.id, d.pub, d.addr, other), "tempus_edge") }
        }
        // two tokens for the same payload are not the same bytes, and both verify
        val again = makeToken(producer, "k1", sub, "tempus_edge", 1000, 2000)
        eq(again.contentEquals(token), false, "ML-DSA signs with fresh randomness")
        v(1500, 0).checkEntry(Descriptor(d.id, d.pub, d.addr, again), "tempus_edge")
        // a token the Python extension's test support signed (OpenSSL through the cryptography package) verifies here
        val (pyPub, pyToken) = cases.one("token")
        eq(pyPub, hex(sub), "the Python identity of seed 32 is this one")
        eq(v(1500, 0).checkEntry(Descriptor(d.id, d.pub, d.addr, unhex(pyToken)), "tempus_edge").typ, "tempus_edge")
    }
    check("identities: the channel binding and the whitelist rule") {
        val now = { 1500L }
        val node = ids.identity("node", "tempus_edge", 1000, 2000, ADDR)
        val sentinel = ids.identity("sentinel", "tempus_sentinel", 1000, 2000, ADDR)
        val none = Verifier(producer.pub, "k1".toByteArray(), now, 10, emptyList())
        val listed = Verifier(producer.pub, "k1".toByteArray(), now, 10, listOf(peerId(ids.pub("sentinel"))))
        eq(none.checkPeer(node.descriptor(), ids.pub("node")).typ, "tempus_edge")
        // every field of the node's advert verifies; only the key of the handshake is another peer's
        refusedWith("the advert's pub is not the key of the handshake") { none.checkPeer(node.descriptor(), ids.pub("other")) }
        eq(listed.checkPeer(sentinel.descriptor(), ids.pub("sentinel")).typ, "tempus_sentinel")
        refusedWith("a tempus_sentinel whose peer id is not in the tempus whitelist") { none.checkPeer(sentinel.descriptor(), ids.pub("sentinel")) }
        val edgeToken = ids.identity("sentinel", "tempus_edge", 1000, 2000, ADDR)
        refusedWith("a peer id of the tempus whitelist with a tempus_edge token") { listed.checkPeer(edgeToken.descriptor(), ids.pub("sentinel")) }
        eq(none.checkPeer(edgeToken.descriptor(), ids.pub("sentinel")).typ, "tempus_edge")
        try { Verifier(producer.pub, "k1".toByteArray(), now, 10, listOf(ByteArray(63))); throw AssertionError("a 63-byte whitelist entry") } catch (e: IllegalArgumentException) { }
        try { Verifier(ByteArray(32), "k1".toByteArray(), now, 10, emptyList()); throw AssertionError("a 32-byte producer key") } catch (e: IllegalArgumentException) { }
    }
    Files.write(made, out)
}

// ---------------------------------------------------------------- group 4: the admission cases of trials/t4_tempus_admission
private fun admissionCases(root: Path, cases: FixtureCases) {
    val leaf = root.resolve("trials/t4_tempus_admission")
    val goldens = Files.list(leaf).use { s -> s.filter { it.fileName.toString().matches(Regex("""dangerous_admit\..*\.scout""")) }.sorted().toList() }
    val stores = mapOf("1" to "tempus_edge", "2" to "tempus_bridge", "3" to "tempus_sentinel")
    val (kid, now, skew, addr, producerPub) = cases.one("values")
    val verifier = Verifier(unhex(producerPub), kid.toByteArray(), { now.toLong() }, skew.toLong(), emptyList())
    val all = cases.all("admit")
    check("admission cases: there is a recorded output to compare with, and the cases the Python extension made (${all.size})") {
        eq(goldens.isNotEmpty(), true); eq(all.size >= 18, true)
    }
    for (path in goldens) {
        val said = Files.readAllLines(path).filter { it.contains(": ") }.associate { it.substringBefore(": ") to it.substringAfter(": ") }
        check("admission cases ${path.fileName}: the ${all.size} cases get the verdict, and the reason, the Silica node gave") {
            eq(said.size, all.size, "the golden's cases")
            for ((name, want, id, pub, token) in all) {
                val mine = try {
                    // the descriptor is read as a frame's would be (its bounds), then verified without contact
                    val d = readDescriptor(Descriptor(unhex(id), unhex(pub), addr.toByteArray(), unhex(token)).term())
                    verifier.checkEntry(d, stores.getValue(want)); "admitted"
                } catch (e: Refused) { "refused: ${e.why}" }
                eq(mine, said[name], name)
            }
        }
    }
}

// ---------------------------------------------------------------- group 5: the client against itself
/**
 * TEST ONLY: a dialer that misbehaves in the session, as no client would. It connects to the listener and does `act`
 * on the socket; then closes.
 */
private fun rawDial(address: String, act: (Socket) -> Unit) {
    val socket = Socket()
    socket.connect(hostPort(address), 4000)
    try { act(socket) } finally { try { socket.close() } catch (e: java.io.IOException) { } }
}

/** reads until the peer has closed (or reset) the connection */
private fun untilClosed(s: Socket) {
    try { s.soTimeout = 5000; while (s.getInputStream().read() >= 0) { } } catch (e: java.io.IOException) { }
}

private fun linkFrame(body: ByteArray): ByteArray = byteArrayOf((body.size ushr 8).toByte(), body.size.toByte()) + body

private fun loopback() {
    val ids = Ids()
    val producerPub = fixtureKey(0).pub
    val settings = Settings(4000, 3)
    val advertised = "127.0.0.1:9"          // an address in the adverts only: nothing dials it in these tests
    fun verifier(kid: String = "k1", whitelist: List<ByteArray> = emptyList(), now: Long = 1500) = Verifier(producerPub, kid.toByteArray(), { now }, 10, whitelist)
    val dialer = ids.identity("node", "tempus_edge", 1000, 2000, advertised)
    val edge = ids.identity("other", "tempus_edge", 1000, 2000, advertised)
    val third = ids.identity("x1", "tempus_edge", 1000, 2000, advertised)
    val sentinel = ids.identity("sentinel", "tempus_sentinel", 1000, 2000, advertised)
    val sentinelId = peerId(ids.pub("sentinel"))

    /** one connection: the dialer's Outcome and the listener's. key: the key dialed (the listener's unless given) */
    fun exchange(request: Request, listener: Identity = edge, me: Identity = dialer, dialVerifier: Verifier = verifier(), listenVerifier: Verifier = verifier(),
                 dialSettings: Settings = settings, listenSettings: Settings = settings, key: ByteArray? = null,
                 handler: (Incoming) -> List<Entry>? = { emptyList() }): Pair<Outcome, Outcome> =
        Listener(listener, listenVerifier, listenSettings, "127.0.0.1", 0, handler).use { lis ->
            val out = dial(lis.address, key ?: listener.pub, me, dialVerifier, request, dialSettings)
            out to lis.outcomes(1, 6000).single()
        }

    check("loopback: admission both ways, a sample and its reply") {
        val (out, served) = exchange(Request.Sample("tempus_edge", 2)) { listOf(third.entry(3)) }
        eq(out.line(), "reply sample_reply entries=[3:${third.descriptor().id8()}] store=tempus_edge peer=${edge.descriptor().id8()} typ=tempus_edge")
        eq(served.line(), "served sample n=2 store=tempus_edge sent=reply peer=${dialer.descriptor().id8()} typ=tempus_edge")
        eq(out.advert, edge.descriptor()); eq(served.advert, dialer.descriptor())
    }
    check("loopback: a shuffle and its reply, entry for entry") {
        val offered = listOf(dialer.entry(0), third.entry(4))
        var got: List<Entry> = emptyList()
        val (out, served) = exchange(Request.Shuffle("tempus_edge", offered)) { rq -> got = (rq.body as Body.Entries).entries; listOf(edge.entry(0), third.entry(5)) }
        eq(got, offered)
        eq((out.body as Body.Entries).entries, listOf(edge.entry(0), third.entry(5)))
        eq(out.what to served.sent, "reply" to "reply")
    }
    check("loopback: a frame larger than one sealed message is cut into several and put together again (64 entries, more than 4 * 65535 bytes)") {
        val many = List(64) { third.entry(it) }
        val wide = Settings(8000, 64)
        var got: List<Entry> = emptyList()
        val (out, served) = exchange(Request.Shuffle("tempus_edge", many), dialSettings = wide, listenSettings = wide) { rq -> got = (rq.body as Body.Entries).entries; got }
        eq(out.what to served.what, "reply" to "served")
        eq(out.bytes.size > 4 * 65535, true, "the reply's size")
        eq(got, many); eq((out.body as Body.Entries).entries, many)
    }
    check("loopback: a handler that answers nothing closes with no reply") {
        val (out, served) = exchange(Request.Sample("tempus_edge", 1)) { null }
        eq(out.line(), "closed at=reply peer=${edge.descriptor().id8()} typ=tempus_edge")
        eq(served.sent, "close")
    }
    check("loopback: a call and a cast are not sent to a sentinel; a tempus node and a peer with a bridge token get them, and this client's listener answers neither") {
        for (rq in listOf(Request.Call("r1".toByteArray(), "demo", "add", listOf(TInt(2), TInt(3))), Request.Cast("r2".toByteArray(), "demo", "note", listOf(TInt(7))))) {
            val (out, served) = exchange(rq, listener = sentinel, dialVerifier = verifier(whitelist = listOf(sentinelId)))
            eq(Triple(out.what, out.stage, out.reason), Triple("refused", "request", "a sentinel serves no call"))
            eq(served.what to served.stage, "closed" to "request")
            val (out1, served1) = exchange(rq)
            eq(out1.what to out1.stage, "closed" to "reply")
            eq(served1.what to served1.reason, "refused" to "unknown kind")
            val bridge = ids.identity("bridge", "tempus_bridge", 1000, 2000, advertised)
            val (out2, served2) = exchange(rq, listener = bridge, dialVerifier = verifier(whitelist = listOf(peerId(ids.pub("bridge")))))
            eq(out2.what to out2.stage, "closed" to "reply")
            eq(served2.what to served2.reason, "refused" to "unknown kind")
        }
    }
    check("loopback: each cause of refusing a dialer's token, seen by the listener; the dialer sees only the close") {
        val other = fixtureKey(64)
        val cases = listOf(
            ids.identity("node", "tempus_edge", 1000, 2000, advertised, producer = other) to "the signature does not verify",
            ids.identity("node", "tempus_edge", 1000, 1400, advertised) to "the token has expired",
            ids.identity("node", "tempus_edge", 1000, 1490, advertised) to "the token has expired",
            ids.identity("node", "tempus_edge", 1600, 2000, advertised) to "the token is not valid yet",
            ids.identity("node", "tempus_edge", 1000, 2000, advertised, sub = third.pub) to "sub is not the peer's key",
            ids.identity("node", "tempus_sentinel", 1000, 2000, advertised) to "a tempus_sentinel whose peer id is not in the tempus whitelist")
        for ((who, reason) in cases) {
            var asked = 0
            val (out, served) = exchange(Request.Sample("tempus_edge", 1), me = who) { asked += 1; emptyList() }
            eq(Triple(served.what, served.stage, served.reason), Triple("refused", "advert", reason))
            eq(out.what to asked, "closed" to 0, reason)
        }
        for (who in listOf(ids.identity("node", "tempus_edge", 1000, 1495, advertised), ids.identity("node", "tempus_edge", 1505, 2000, advertised))) {
            val (out, served) = exchange(Request.Sample("tempus_edge", 1), me = who)
            eq(out.what to served.what, "reply" to "served", "inside the skew")
        }
    }
    check("loopback: the dialer refuses a listener whose token has expired or was signed by another key") {
        val (out, served) = exchange(Request.Sample("tempus_edge", 1), listener = ids.identity("other", "tempus_edge", 1000, 1400, advertised))
        eq(Triple(out.what, out.stage, out.reason), Triple("refused", "advert", "the token has expired")); eq(served.what, "closed")
        val (out2, _) = exchange(Request.Sample("tempus_edge", 1), listener = ids.identity("other", "tempus_edge", 1000, 2000, advertised, producer = fixtureKey(128)))
        eq(Triple(out2.what, out2.stage, out2.reason), Triple("refused", "advert", "the signature does not verify"))
        eq(out2.advert?.id8(), edge.descriptor().id8(), "the refused peer's advert is still reported")
    }
    check("loopback: key_rotated, in both directions, and before every other fault of the token") {
        // the listener answers the dialer's old token where the dialer reads its reply: the request has gone by then
        val old = fixtureKey(96)
        val (out, served) = exchange(Request.Sample("tempus_edge", 1), me = ids.identity("node", "tempus_edge", 1000, 2000, advertised, kid = "k0", producer = old))
        eq(out.line(), "key_rotated at=reply kid=6b31 peer=${edge.descriptor().id8()} typ=tempus_edge")
        eq(served.what to served.reason, "refused" to "key_rotated")
        val (out2, _) = exchange(Request.Sample("tempus_edge", 1), me = ids.identity("node", "tempus_edge", 1000, 1400, advertised, kid = "k0", producer = old))
        eq(out2.what to out2.kid?.let { String(it) }, "key_rotated" to "k1")
        // the other way round: the listener's token is the old one and the dialer says so, where the listener reads its request
        val (out3, served3) = exchange(Request.Sample("tempus_edge", 1), listener = ids.identity("other", "tempus_edge", 1000, 2000, advertised, kid = "k0", producer = old))
        eq(out3.what to out3.reason, "refused" to "key_rotated")
        eq(Triple(served3.what, served3.stage, served3.kid?.let { String(it) }), Triple("key_rotated", "request", "k1"))
    }
    check("loopback: a sentinel is admitted only with its peer id in the whitelist") {
        val (out, _) = exchange(Request.Sample("tempus_sentinel", 1), listener = sentinel, dialVerifier = verifier(whitelist = listOf(sentinelId))) { listOf(sentinel.entry(0)) }
        eq(out.what to out.typ, "reply" to "tempus_sentinel")
        val (out2, _) = exchange(Request.Sample("tempus_sentinel", 1), listener = sentinel)
        eq(Triple(out2.what, out2.stage, out2.reason), Triple("refused", "advert", "a tempus_sentinel whose peer id is not in the tempus whitelist"))
    }
    check("loopback: a reply is refused whole when one entry does not verify, is of another store's type, or the reply is not what was asked for") {
        val forged = ids.identity("x2", "tempus_edge", 1000, 2000, advertised, producer = fixtureKey(96))
        val (out, _) = exchange(Request.Sample("tempus_edge", 3)) { listOf(third.entry(1), forged.entry(0)) }
        eq(Triple(out.what, out.stage, out.reason), Triple("refused", "reply", "entry 1 does not verify: the signature does not verify"))
        val (out2, _) = exchange(Request.Shuffle("tempus_edge", listOf(dialer.entry(0)))) { listOf(sentinel.entry(0)) }
        eq(out2.reason, "entry 0 does not verify: typ is not the store's type")
        val expired = ids.identity("x2", "tempus_edge", 1000, 1400, advertised)
        val (out3, _) = exchange(Request.Sample("tempus_edge", 3)) { listOf(expired.entry(0)) }
        eq(out3.reason, "entry 0 does not verify: the token has expired")
        // the listener's shuffle length is 3 and the dialer's is 2: the reply holds more entries than the dialer's network allows
        val (out4, _) = exchange(Request.Sample("tempus_edge", 2), dialSettings = Settings(4000, 2)) { listOf(third.entry(1), edge.entry(0)) }
        eq(out4.what, "reply")
        val (out5, _) = exchange(Request.Shuffle("tempus_edge", emptyList()), dialSettings = Settings(4000, 2)) { listOf(third.entry(1), edge.entry(0), dialer.entry(2)) }
        eq(out5.what to out5.reason, "refused" to "more entries than the shuffle length")
    }
    check("loopback: a listener refuses a shuffle whose entry does not verify, and its handler is not asked") {
        val forged = ids.identity("x2", "tempus_edge", 1000, 2000, advertised, producer = fixtureKey(96))
        var asked = 0
        val (out, served) = exchange(Request.Shuffle("tempus_edge", listOf(dialer.entry(0), forged.entry(1)))) { asked += 1; emptyList() }
        eq(Triple(served.what, served.stage, served.reason), Triple("refused", "request", "entry 1 does not verify: the signature does not verify"))
        eq(out.what to asked, "closed" to 0)
    }
    check("loopback: a listener serves several connections in order") {
        Listener(edge, verifier(), settings, "127.0.0.1", 0) { emptyList() }.use { lis ->
            for (n in 1..3) eq(dial(lis.address, edge.pub, dialer, verifier(), Request.Sample("tempus_edge", n), settings).what, "reply")
            eq(lis.outcomes(3, 6000).map { (it.body as Body.Sample).n }, listOf(1, 2, 3))
        }
    }
    check("loopback: a connection is dialed to a key: an address dialed with another peer's key reaches nobody, and a key that is not 1568 bytes dials nothing") {
        var asked = 0
        // the listener's address with the third peer's key: only the holder of the key dialed completes the handshake
        val (out, served) = exchange(Request.Sample("tempus_edge", 1), key = third.pub) { asked += 1; emptyList() }
        eq(out.what to out.stage, "handshake_failed" to "handshake", out.line())
        eq(out.advert, null, "nothing of the peer is known")
        eq(Triple(served.what, served.stage, served.reason), Triple("handshake_failed", "handshake", "a sealed message did not open"))
        eq(served.advert to asked, null to 0)
        val short = dial("127.0.0.1:9", edge.pub.copyOf(1567), dialer, verifier(), Request.Sample("tempus_edge", 1), settings)
        eq(short.line(), "unreachable at=handshake reason=\"the peer's key is not 1568 bytes\"")
        // 1568 bytes that are no ML-KEM-1024 key (every coefficient out of range): refused before a byte is sent
        java.net.ServerSocket(0).use { silent ->
            val bad = dial("127.0.0.1:${silent.localPort}", ByteArray(1568) { 0xff.toByte() }, dialer, verifier(), Request.Sample("tempus_edge", 1), Settings(1500, 3))
            eq(bad.line(), "handshake_failed at=handshake reason=\"not an ML-KEM-1024 encapsulation key\"")
        }
    }
    check("loopback: the session's refusals at a listener: another prologue, bytes that are no message 1, a first sealed message that was changed, a close, silence") {
        var asked = 0
        fun served(listenSettings: Settings = settings, act: (Socket, String) -> Unit): Outcome =
            Listener(edge, verifier(), listenSettings, "127.0.0.1", 0) { asked += 1; emptyList() }.use { lis ->
                rawDial(lis.address) { act(it, lis.address) }
                lis.outcomes(1, 6000).single()
            }
        fun handshakeOnly(socket: Socket, prologue: ByteArray = PQ_PROLOGUE.toByteArray()): PqSession? =
            try { pqOpen(socket, dialer, System.nanoTime() + 4_000_000_000L, edge.pub, prologue) } catch (e: LinkRefused) { null }
        val cases = listOf<Triple<String, (Socket, String) -> Unit, String>>(
            Triple("another prologue", { s, _ -> eq(handshakeOnly(s, "tempus/1".toByteArray()), null, "the dialer gets no session either") }, "a sealed message did not open"),
            Triple("the prologue with one more byte", { s, _ -> handshakeOnly(s, "tempus/2 ".toByteArray()) }, "a sealed message did not open"),
            Triple("bytes that are no message 1", { s, _ -> s.getOutputStream().write(linkFrame("hello".repeat(8).toByteArray())); untilClosed(s) }, "a handshake message is too short"),
            Triple("a message 1 of the right size, all zeros", { s, _ -> s.getOutputStream().write(linkFrame(ByteArray(10000))); untilClosed(s) }, "a sealed message did not open"),
            Triple("a first sealed message that is not one", { s, _ ->
                if (handshakeOnly(s) == null) throw AssertionError("no session")
                s.getOutputStream().write(linkFrame(ByteArray(100) { 7 })); untilClosed(s)
            }, "a sealed message did not open"),
            // a dialer that closes straight after the handshake has sealed nothing: its key was never more than a claim
            Triple("a close after the handshake", { s, _ -> if (handshakeOnly(s) == null) throw AssertionError("no session") }, "closed during the handshake"))
        for ((name, act, reason) in cases) {
            val out = served(act = act)
            eq(Triple(out.what, out.stage, out.reason), Triple("handshake_failed", "handshake", reason), name)
            eq(out.advert, null, name)
        }
        // a dialer that completes the handshake and then seals nothing: the listener's one bound covers that wait too
        val silent = served(Settings(400, 3)) { s, _ -> if (handshakeOnly(s) == null) throw AssertionError("no session"); Thread.sleep(900) }
        eq(silent.what to silent.stage, "timeout" to "handshake")
        eq(asked, 0, "no handler was asked")
    }
    check("loopback: a listener with another prologue: the dialer cannot read message 2") {
        java.net.ServerSocket(0).use { server ->
            val t = Thread {
                try { server.accept().use { s -> try { pqOpen(s, edge, System.nanoTime() + 3_000_000_000L, null, "tempus/1".toByteArray()) } catch (e: LinkRefused) { } } } catch (e: java.io.IOException) { }
            }
            t.start()
            val out = dial("127.0.0.1:${server.localPort}", edge.pub, dialer, verifier(), Request.Sample("tempus_edge", 1), settings)
            eq(out.what to out.stage, "handshake_failed" to "handshake", out.line())
            t.join(5000)
        }
    }
    check("loopback: nobody listens: unreachable; a peer that never answers: timeout at the one bound of the connection") {
        val free = java.net.ServerSocket(0).use { it.localPort }
        eq(dial("127.0.0.1:$free", edge.pub, dialer, verifier(), Request.Sample("tempus_edge", 1), settings).line(), "unreachable at=handshake")
        java.net.ServerSocket(0).use { silent ->
            val t0 = System.nanoTime()
            val out = dial("127.0.0.1:${silent.localPort}", edge.pub, dialer, verifier(), Request.Sample("tempus_edge", 1), Settings(600, 3))
            val ms = (System.nanoTime() - t0) / 1_000_000
            eq(out.line(), "timeout at=handshake")
            if (ms < 500 || ms > 3000) throw AssertionError("the bound of 600 ms ended after $ms ms")
        }
    }
    check("loopback: a request this client cannot make is refused before anything is sent") {
        for (bad in listOf<() -> Unit>({ dial("127.0.0.1:9", edge.pub, dialer, verifier(), Request.Sample("tempus_edge", 4), settings) },
            { dial("127.0.0.1:9", edge.pub, dialer, verifier(), Request.Sample("tempus_node", 1), settings) },
            { dial("127.0.0.1:9", edge.pub, dialer, verifier(), Request.Call(ByteArray(17), "m", "f", emptyList()), settings) })) {
            try { bad(); throw AssertionError("not refused") } catch (e: IllegalArgumentException) { }
        }
    }
}

fun main(argv: Array<String>) {
    val root = Path.of(if (argv.isNotEmpty()) argv[0] else ".").toAbsolutePath().normalize()
    if (argv.size < 2) { println("FAIL  usage: TestMainKt BEES_ROOT FIXTURE_CASES (build/fixture_cases.txt, which test/fixture_cases.py writes)"); exitProcess(1) }
    val missing = OpenSsl.missing()
    if (missing.isNotEmpty()) {
        println("FAIL  $missing")
        exitProcess(1)
    }
    val cases = FixtureCases(Path.of(argv[1]))
    framesGolden(root)
    codec()
    termProfile()
    identities(cases, Path.of(argv[1]).toAbsolutePath().resolveSibling("kotlin_made.txt"))
    admissionCases(root, cases)
    loopback()
    println("[kotlin client tests] $passed passed, $failed failed")
    exitProcess(if (failed == 0) 0 else 1)
}
