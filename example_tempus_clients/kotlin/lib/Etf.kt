// A usable example, to be used carefully. See README.md beside the lib directory.
//
// The Erlang external term format (ETF), in three profiles.
//
//   TEMPUS  the subset tempus/2 uses: maps with atom keys, atoms, binaries, integers that fit 64 signed bits, lists.
//           Every tempus/2 frame and the token are read and written in this profile. Its bytes and its refusals are
//           those of the other example clients (the Python example is the reference on the wire).
//   TERM    every term BEES's Silica codec carries (src/inter_nodal/bees_term_wire.silica, the dynamic term codec,
//           and the typed codec of tools/bees_wire_gen.py, which writes a subset of the same forms): integers of any
//           size, floats, atoms, binaries, bit strings, tuples, proper and improper lists, byte lists, maps with keys
//           of any type, and pids, references, ports and funs carried as their own bytes, never interpreted.
//   TRUST   TRUST's subset of TERM, what a Silica bridge accepts (src/trust/bees_trust_frame.silica check/skip_tag):
//           integers of up to 255 magnitude bytes (97, 98, 110), floats (70), atoms (119, 115, 118, 100), binaries
//           (109), byte lists (107), nil (106), proper lists (108 with the tail 106), tuples (104, 105) and maps (116),
//           with keys of any type inside a value. No big integer beyond 255 bytes (111), no bit string (77), no
//           improper list, no pid, reference, port or fun, nothing else. TRUST's call, cast and result frames are read
//           and written in this profile. The reader refuses every other tag as unsupported, and a list whose tail is
//           not nil as bad_tag; the writer refuses those terms (IllegalArgumentException). Otherwise it is TERM: the
//           same bytes, limits and reasons, except nesting: TRUST goes as deep as a frame nested 128 deep
//           (TRUST_NESTING_MAX, the ceiling of a call, cast or result frame, ruling NQ-28) where TERM keeps
//           bees_term_wire's 64.
//
// The TERM profile reads what bees_term_wire reads and writes what it writes, byte for byte as term_to_binary/1 of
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
// Written from example_tempus_clients/writing-a-tempus-client.md section 4, the ruled design
// (development-plan/tempus-design.md sections 5 and 8) and the header of bees_term_wire.silica, not from the Python or
// the Silica code.
package bees.tempus

import java.io.ByteArrayOutputStream
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction
import java.nio.ByteBuffer

/** A body, a token or a peer this client does not accept. The message says why. */
class Refused(val why: String) : Exception(why)

/** Which part of the term format a reader accepts and a writer may write. */
enum class EtfProfile {
    /** tempus/2's subset */
    TEMPUS,
    /** every term the Silica codec carries */
    TERM,
    /** TRUST's subset of TERM: no big integer beyond 255 bytes, bit string, improper list, pid, reference, port or fun */
    TRUST,
}

/**
 * One term. A term has one form, so two equal values are equal Terms:
 * - an integer that fits 64 signed bits is a [TInt]; only one beyond them is a [TBigInt] (make one with [Term.integer]);
 * - a list of integers 0..255 is a [TList] of [TInt]s, however it came on the wire;
 * - a map whose keys are all atoms is a [TMap]; any other map is a [TPairs];
 * - a bit string with all 8 bits of its last byte used is a [TBin].
 */
sealed class Term {
    companion object {
        /**
         * The integer of this sign and magnitude (least significant byte first), in its one form: [TInt] when it fits
         * 64 signed bits, [TBigInt] otherwise.
         */
        fun integer(negative: Boolean, magnitude: ByteArray): Term {
            var n = magnitude.size
            while (n > 0 && magnitude[n - 1] == 0.toByte()) n -= 1
            val mag = magnitude.copyOf(n)
            if (n <= 8) {
                var m = 0L
                for (i in 0 until n) m = m or ((mag[i].toLong() and 0xff) shl (8 * i))
                // m holds the magnitude's 64 bits: below zero when it is 2^63 or more
                if (m >= 0) return TInt(if (negative) -m else m)
                if (negative && m == Long.MIN_VALUE) return TInt(Long.MIN_VALUE)
            }
            return TBigInt(negative, mag)
        }
    }
}

data class TAtom(val name: String) : Term()

data class TInt(val value: Long) : Term()

/** An integer beyond 64 signed bits: its magnitude in bytes, least significant first, no zero byte at the top. */
class TBigInt(val negative: Boolean, val magnitude: ByteArray) : Term() {
    override fun equals(other: Any?) = other is TBigInt && negative == other.negative && magnitude.contentEquals(other.magnitude)
    override fun hashCode() = 31 * negative.hashCode() + magnitude.contentHashCode()
    override fun toString() = "TBigInt(${if (negative) "-" else ""}${hex(magnitude)})"
}

/** A finite float (Erlang has no NaN and no infinity). */
data class TFloat(val value: Double) : Term()

class TBin(val bytes: ByteArray) : Term() {
    override fun equals(other: Any?) = other is TBin && bytes.contentEquals(other.bytes)
    override fun hashCode() = bytes.contentHashCode()
    override fun toString() = "TBin(${hex(bytes)})"
}

/** A bit string: `bits` (1..7) of the last byte are used; its unused low bits are zero. */
class TBitString(val bytes: ByteArray, val bits: Int) : Term() {
    override fun equals(other: Any?) = other is TBitString && bits == other.bits && bytes.contentEquals(other.bytes)
    override fun hashCode() = 31 * bits + bytes.contentHashCode()
    override fun toString() = "TBitString(${hex(bytes)}:$bits)"
}

data class TTuple(val items: List<Term>) : Term()

/** A proper list. */
data class TList(val items: List<Term>) : Term()

/** A list with one or more elements whose tail is not a list. */
data class TImproperList(val items: List<Term>, val tail: Term) : Term()

/** A map whose keys are atoms; the key is the atom's name. */
data class TMap(val fields: Map<String, Term>) : Term()

/** One key and its value in a map whose keys are not all atoms. */
data class TPair(val key: Term, val value: Term)

/** A map with a key that is not an atom, in the order given (the wire order, when read). */
data class TPairs(val pairs: List<TPair>) : Term()

/** A pid, a reference, a port or a fun: the term's own bytes, its tag included, not interpreted. */
class TOpaque(val bytes: ByteArray) : Term() {
    override fun equals(other: Any?) = other is TOpaque && bytes.contentEquals(other.bytes)
    override fun hashCode() = bytes.contentHashCode()
    override fun toString() = "TOpaque(${hex(bytes)})"
}

const val FRAME_MAX = 1048576        // tempus/2: an entry carries an ML-KEM-1024 key and an ML-DSA-87 signature
/** The TERM profile's limits, those of bees_term_wire: nesting, elements of one term, pairs of one map, atom length. */
const val TERM_NESTING_MAX = 64
/**
 * The TRUST profile's nesting limit, for reading and writing: 128, the ceiling of a call, cast or result frame
 * (term_depth_max's ceiling, ruling NQ-28), counted as term_depth_max counts it: the frame's map at level 0, its values
 * at level 1. This codec counts the outermost term as level 1, so the TRUST profile goes to level TRUST_NESTING_MAX + 1:
 * every frame a node with term_depth_max 128 accepts. Its other limits are TERM's.
 */
const val TRUST_NESTING_MAX = 128
const val TERM_TOKENS_MAX = 65536
const val TERM_PAIRS_MAX = 1024
const val ATOM_CHARS_MAX = 255

fun hex(b: ByteArray): String = b.joinToString("") { "%02x".format(it.toInt() and 0xff) }

fun unhex(s: String): ByteArray {
    require(s.length % 2 == 0 && s.all { it in '0'..'9' || it in 'a'..'f' || it in 'A'..'F' }) { "not hex digits in pairs" }
    return ByteArray(s.length / 2) { s.substring(2 * it, 2 * it + 2).toInt(16).toByte() }
}

private fun compareBytes(a: ByteArray, b: ByteArray): Int {
    val n = minOf(a.size, b.size)
    for (i in 0 until n) {
        val d = (a[i].toInt() and 0xff) - (b[i].toInt() and 0xff)
        if (d != 0) return d
    }
    return a.size - b.size
}

private fun u16(out: ByteArrayOutputStream, n: Int) {
    out.write(n ushr 8); out.write(n)
}

private fun u32(out: ByteArrayOutputStream, n: Int) {
    out.write(n ushr 24); out.write(n ushr 16); out.write(n ushr 8); out.write(n)
}

/** Map keys in the byte order of their names: every message has exactly one byte form. */
private fun sortedKeys(keys: Set<String>): List<String> =
    keys.map { it to it.toByteArray(Charsets.UTF_8) }.sortedWith { a, b -> compareBytes(a.second, b.second) }.map { it.first }

/** The smallest of 97, 98 and 110 (Long.MIN_VALUE included: its negation has the bits of its magnitude). */
private fun encInt(v: Long, out: ByteArrayOutputStream) {
    if (v in 0..255) {
        out.write(0x61); out.write(v.toInt())
    } else if (v >= Int.MIN_VALUE && v <= Int.MAX_VALUE) {
        out.write(0x62); u32(out, v.toInt())
    } else {
        var mag = if (v < 0) -v else v
        val digits = ByteArrayOutputStream()
        while (mag != 0L) { digits.write((mag and 0xff).toInt()); mag = mag ushr 8 }
        out.write(0x6e); out.write(digits.size()); out.write(if (v < 0) 1 else 0); out.write(digits.toByteArray())
    }
}

private fun isByte(t: Term) = t is TInt && t.value in 0..255

/** The bytes with the unused low bits of the last byte cleared (`bits` of it are used, 1..7). */
private fun masked(b: ByteArray, bits: Int): ByteArray {
    val out = b.copyOf()
    out[out.size - 1] = (out[out.size - 1].toInt() and (0xff shl (8 - bits))).toByte()
    return out
}

// ---------------------------------------------------------------- writing
private fun noTempus(what: String): Nothing = throw IllegalArgumentException("$what has no tempus/2 form")

/** The TEMPUS profile's writer. */
private fun enc(term: Term, out: ByteArrayOutputStream) {
    when (term) {
        is TAtom -> {
            val name = term.name.toByteArray(Charsets.UTF_8)
            require(name.size <= 255) { "atom too long for tempus/2" }
            out.write(0x77); out.write(name.size); out.write(name)
        }
        is TInt -> {
            require(term.value != Long.MIN_VALUE) { "integer beyond this writer" }
            encInt(term.value, out)
        }
        is TBin -> { out.write(0x6d); u32(out, term.bytes.size); out.write(term.bytes) }
        is TList -> {
            if (term.items.isNotEmpty()) {
                out.write(0x6c); u32(out, term.items.size)
                for (x in term.items) enc(x, out)
            }
            out.write(0x6a)
        }
        is TMap -> {
            out.write(0x74); u32(out, term.fields.size)
            for (key in sortedKeys(term.fields.keys)) { enc(TAtom(key), out); enc(term.fields.getValue(key), out) }
        }
        is TBigInt -> noTempus("an integer beyond 64 bits")
        is TFloat -> noTempus("a float")
        is TBitString -> noTempus("a bit string")
        is TTuple -> noTempus("a tuple")
        is TImproperList -> noTempus("an improper list")
        is TPairs -> noTempus("a map with a key that is not an atom")
        is TOpaque -> noTempus("a pid, reference, port or fun")
    }
}

private fun termAtom(name: String, out: ByteArrayOutputStream) {
    require(name.codePointCount(0, name.length) <= ATOM_CHARS_MAX) { "an atom of more than 255 characters" }
    val raw = name.toByteArray(Charsets.UTF_8)
    if (raw.size <= 255) {
        out.write(0x77); out.write(raw.size)
    } else {
        out.write(0x76); u16(out, raw.size)
    }
    out.write(raw)
}

/** The TERM profile's writer; with `trust`, the TRUST profile's, which refuses what TRUST does not carry. */
private fun encTerm(t: Term, depth: Int, out: ByteArrayOutputStream, trust: Boolean = false) {
    if (trust) require(depth <= TRUST_NESTING_MAX + 1) { "nested deeper than a frame's 128" }
    else require(depth <= TERM_NESTING_MAX) { "nested deeper than 64" }
    when (t) {
        is TAtom -> termAtom(t.name, out)
        is TInt -> encInt(t.value, out)
        is TBigInt -> {
            val m = t.magnitude
            require(m.isNotEmpty() && m[m.size - 1] != 0.toByte()) { "a big integer with a zero top byte" }
            val small = Term.integer(t.negative, m)
            if (small is TInt) {
                encInt(small.value, out)
            } else if (m.size <= 255) {
                out.write(0x6e); out.write(m.size); out.write(if (t.negative) 1 else 0); out.write(m)
            } else {
                require(!trust) { "TRUST carries no integer of more than 255 bytes" }
                out.write(0x6f); u32(out, m.size); out.write(if (t.negative) 1 else 0); out.write(m)
            }
        }
        is TFloat -> {
            require(t.value.isFinite()) { "a float that is not finite" }
            out.write(0x46)
            val bits = t.value.toRawBits()
            for (i in 56 downTo 0 step 8) out.write((bits ushr i).toInt())
        }
        is TBin -> { out.write(0x6d); u32(out, t.bytes.size); out.write(t.bytes) }
        is TBitString -> {
            require(t.bytes.isNotEmpty() && t.bits in 1..8) { "a bit string uses 1 to 8 bits of 1 or more bytes" }
            if (t.bits == 8) {
                out.write(0x6d); u32(out, t.bytes.size); out.write(t.bytes)
            } else {
                require(!trust) { "TRUST carries no bit string" }
                out.write(0x4d); u32(out, t.bytes.size); out.write(t.bits); out.write(masked(t.bytes, t.bits))
            }
        }
        is TTuple -> {
            if (t.items.size <= 255) {
                out.write(0x68); out.write(t.items.size)
            } else {
                out.write(0x69); u32(out, t.items.size)
            }
            for (x in t.items) encTerm(x, depth + 1, out, trust)
        }
        is TList -> {
            if (t.items.isEmpty()) {
                out.write(0x6a)
            } else if (t.items.size <= 65535 && t.items.all(::isByte)) {
                out.write(0x6b); u16(out, t.items.size)
                for (x in t.items) out.write((x as TInt).value.toInt())
            } else {
                out.write(0x6c); u32(out, t.items.size)
                for (x in t.items) encTerm(x, depth + 1, out, trust)
                out.write(0x6a)
            }
        }
        is TImproperList -> {
            require(!trust) { "TRUST carries no improper list" }
            require(t.items.isNotEmpty()) { "an improper list has one or more elements" }
            require(t.tail !is TList && t.tail !is TImproperList) { "the tail of an improper list is a list: write the one list" }
            out.write(0x6c); u32(out, t.items.size)
            for (x in t.items) encTerm(x, depth + 1, out)
            encTerm(t.tail, depth + 1, out)
        }
        is TMap -> {
            require(t.fields.size <= TERM_PAIRS_MAX) { "a map of more than 1024 pairs" }
            out.write(0x74); u32(out, t.fields.size)
            for (key in sortedKeys(t.fields.keys)) { termAtom(key, out); encTerm(t.fields.getValue(key), depth + 1, out, trust) }
        }
        is TPairs -> {
            require(t.pairs.size <= TERM_PAIRS_MAX) { "a map of more than 1024 pairs" }
            val seen = HashSet<String>()
            for (p in t.pairs) require(seen.add(hex(canonical(p.key)))) { "a map with a key twice" }
            out.write(0x74); u32(out, t.pairs.size)
            for (p in t.pairs) { encTerm(p.key, depth + 1, out, trust); encTerm(p.value, depth + 1, out, trust) }
        }
        is TOpaque -> {
            require(!trust) { "TRUST carries no pid, reference, port or fun" }
            // the bytes must be exactly one carried term
            val one = try {
                val r = TermReader(t.bytes, 0, TERM_NESTING_MAX)
                r.term(1) == t && r.pos == t.bytes.size
            } catch (e: Refused) {
                false
            }
            require(one) { "the bytes are not one pid, reference, port or fun" }
            out.write(t.bytes)
        }
    }
}

/**
 * The bytes a map key is compared by: what the TERM writer writes for it, with the pairs of every map inside it in the
 * order of their own canonical bytes (so two keys that are maps with the same pairs in another order are equal).
 */
internal fun canonical(t: Term): ByteArray {
    val out = ByteArrayOutputStream()
    when {
        t is TPairs -> {
            val parts = t.pairs.map { canonical(it.key) + canonical(it.value) }.sortedWith { a, b -> compareBytes(a, b) }
            out.write(0x74); u32(out, t.pairs.size)
            for (p in parts) out.write(p)
        }
        t is TMap -> {
            out.write(0x74); u32(out, t.fields.size)
            for (key in sortedKeys(t.fields.keys)) { termAtom(key, out); out.write(canonical(t.fields.getValue(key))) }
        }
        t is TTuple -> {
            if (t.items.size <= 255) {
                out.write(0x68); out.write(t.items.size)
            } else {
                out.write(0x69); u32(out, t.items.size)
            }
            for (x in t.items) out.write(canonical(x))
        }
        t is TList && !(t.items.isEmpty() || (t.items.size <= 65535 && t.items.all(::isByte))) -> {
            out.write(0x6c); u32(out, t.items.size)
            for (x in t.items) out.write(canonical(x))
            out.write(0x6a)
        }
        t is TImproperList -> {
            out.write(0x6c); u32(out, t.items.size)
            for (x in t.items) out.write(canonical(x))
            out.write(canonical(t.tail))
        }
        else -> encTerm(t, 1, out)
    }
    return out.toByteArray()
}

/**
 * The bytes of a term, beginning with the version byte 131. TEMPUS (the default) writes tempus/2's subset and refuses
 * anything else; TERM writes every term the Silica codec carries; TRUST writes TRUST's subset of it. A term with no
 * form in the profile is the caller's fault: IllegalArgumentException.
 */
fun etfEncode(term: Term, profile: EtfProfile = EtfProfile.TEMPUS): ByteArray {
    val out = ByteArrayOutputStream()
    out.write(0x83)
    when (profile) {
        EtfProfile.TEMPUS -> enc(term, out)
        EtfProfile.TERM -> encTerm(term, 1, out)
        EtfProfile.TRUST -> encTerm(term, 1, out, trust = true)
    }
    return out.toByteArray()
}

// ---------------------------------------------------------------- reading
private fun strictUtf8(bytes: ByteArray): String? {
    val dec = Charsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT)
    return try {
        dec.decode(ByteBuffer.wrap(bytes)).toString()
    } catch (e: CharacterCodingException) {
        null
    }
}

/** The TEMPUS profile's reader. */
private class Reader(val data: ByteArray, val depthMax: Int) {
    var pos = 0

    fun take(n: Int): ByteArray {
        if (n < 0 || n > data.size - pos) throw Refused("truncated")
        val chunk = data.copyOfRange(pos, pos + n)
        pos += n
        return chunk
    }

    fun byte(): Int = take(1)[0].toInt() and 0xff

    fun u32(): Long {
        val b = take(4)
        return ((b[0].toLong() and 0xff) shl 24) or ((b[1].toLong() and 0xff) shl 16) or ((b[2].toLong() and 0xff) shl 8) or (b[3].toLong() and 0xff)
    }

    fun count(): Int {
        val n = u32()
        if (n > data.size) throw Refused("truncated")
        return n.toInt()
    }

    fun atom(bytes: ByteArray): TAtom = TAtom(strictUtf8(bytes) ?: throw Refused("an atom name is not UTF-8"))

    fun term(depth: Int): Term {
        if (depth > depthMax) throw Refused("too_deep")
        when (val tag = byte()) {
            0x77 -> return atom(take(byte()))
            0x76 -> { val b = take(2); return atom(take(((b[0].toInt() and 0xff) shl 8) or (b[1].toInt() and 0xff))) }
            0x61 -> return TInt(byte().toLong())
            0x62 -> return TInt(u32().toInt().toLong())
            0x6e -> {
                val n = byte()
                val sign = byte()
                if (n > 8) throw Refused("unsupported")
                val d = take(n)
                if (n == 8 && d[7] < 0) throw Refused("unsupported")
                var v = 0L
                for (i in n - 1 downTo 0) v = (v shl 8) or (d[i].toLong() and 0xff)
                return TInt(if (sign != 0) -v else v)
            }
            0x6d -> return TBin(take(count()))
            0x6a -> return TList(emptyList())
            0x6c -> {
                val n = count()
                val items = ArrayList<Term>()
                repeat(n) { items.add(term(depth + 1)) }
                if (byte() != 0x6a) throw Refused("bad_tag")
                return TList(items)
            }
            0x74 -> {
                val n = count()
                val m = LinkedHashMap<String, Term>()
                repeat(n) {
                    val key = term(depth + 1) as? TAtom ?: throw Refused("bad_tag")
                    if (m.containsKey(key.name)) throw Refused("duplicate_field")
                    m[key.name] = term(depth + 1)
                }
                return TMap(m)
            }
            else -> throw Refused(if (tag == 0x68 || tag == 0x69 || tag == 0x6b || tag == 0x46) "bad_tag" else "unsupported")
        }
    }
}

/** The tags the TERM reader refuses as unsupported rather than bad: 80, 99, 68, 69, 82, 117, 121. */
private val UNSUPPORTED_TAGS = setOf(0x50, 0x63, 0x44, 0x45, 0x52, 0x75, 0x79)

/**
 * The tags the TRUST reader accepts (bees_trust_frame's skip_tag): integers 97 98 110, the float 70, atoms 119 115 118
 * 100, the binary 109, the byte list 107, nil 106, the list 108, tuples 104 105, the map 116. Every other is unsupported.
 */
private val TRUST_TAGS = setOf(0x61, 0x62, 0x6e, 0x46, 0x77, 0x73, 0x76, 0x64, 0x6d, 0x6b, 0x6a, 0x6c, 0x68, 0x69, 0x74)

/** The TERM profile's reader; with `trust`, the TRUST profile's (its tags only, and a list's tail is nil). */
private class TermReader(val data: ByteArray, var pos: Int, val depthMax: Int, val trust: Boolean = false) {
    /** elements read so far: the bound on one term */
    var tokens = 0

    fun take(n: Long): ByteArray {
        if (n < 0 || n > data.size - pos) throw Refused("truncated")
        val chunk = data.copyOfRange(pos, pos + n.toInt())
        pos += n.toInt()
        return chunk
    }

    fun take(n: Int): ByteArray = take(n.toLong())

    fun byte(): Int = take(1)[0].toInt() and 0xff

    fun u16(): Int {
        val b = take(2)
        return ((b[0].toInt() and 0xff) shl 8) or (b[1].toInt() and 0xff)
    }

    fun u32(): Long {
        val b = take(4)
        return ((b[0].toLong() and 0xff) shl 24) or ((b[1].toLong() and 0xff) shl 16) or ((b[2].toLong() and 0xff) shl 8) or (b[3].toLong() and 0xff)
    }

    /** A count of things each at least `each` bytes long, checked against the bytes and the elements that remain. */
    fun count(n: Long, each: Int = 1): Int {
        if (n > (data.size - pos) / each) throw Refused("truncated")
        tokens += n.toInt()
        if (tokens > TERM_TOKENS_MAX) throw Refused("too_long")
        return n.toInt()
    }

    /** An atom's name: UTF-8 (118, 119), or Latin-1 (100, 115). */
    fun atom(raw: ByteArray, latin1: Boolean = false): TAtom {
        val name = if (latin1) String(raw, Charsets.ISO_8859_1) else strictUtf8(raw) ?: throw Refused("bad_utf8")
        if (name.codePointCount(0, name.length) > ATOM_CHARS_MAX) throw Refused("too_long")
        return TAtom(name)
    }

    /** An atom in any of its four forms, as the node of a pid, a reference or a port, or a fun's module and function. */
    fun anyAtom() {
        when (byte()) {
            0x77 -> atom(take(byte()))
            0x76 -> atom(take(u16()))
            0x73 -> atom(take(byte()), latin1 = true)
            0x64 -> atom(take(u16()), latin1 = true)
            else -> throw Refused("bad_tag")
        }
    }

    fun term(depth: Int): Term {
        if (depth > depthMax) throw Refused("too_deep")
        val start = pos
        val tag = byte()
        if (trust && tag !in TRUST_TAGS) throw Refused("unsupported")
        return when (tag) {
            0x77 -> atom(take(byte()))
            0x76 -> atom(take(u16()))
            0x73 -> atom(take(byte()), latin1 = true)
            0x64 -> atom(take(u16()), latin1 = true)
            0x61 -> TInt(byte().toLong())
            0x62 -> TInt(u32().toInt().toLong())
            0x6e, 0x6f -> {
                val n = if (tag == 0x6e) byte().toLong() else u32()
                val sign = byte()
                val mag = take(n)
                if (sign > 1) throw Refused("bad_tag")
                Term.integer(sign == 1, mag)
            }
            0x46 -> {
                var bits = 0L
                for (x in take(8)) bits = (bits shl 8) or (x.toLong() and 0xff)
                val f = Double.fromBits(bits)
                if (!f.isFinite()) throw Refused("bad_tag")
                TFloat(f)
            }
            0x6d -> TBin(take(u32()))
            0x4d -> {
                val n = u32()
                val bits = byte()
                val b = take(n)
                if (bits !in 1..8 || n < 1) throw Refused("out_of_range")
                if (bits == 8) TBin(b) else TBitString(masked(b, bits), bits)
            }
            0x68, 0x69 -> {
                val n = count(if (tag == 0x68) byte().toLong() else u32())
                val items = ArrayList<Term>(n)
                repeat(n) { items.add(term(depth + 1)) }
                TTuple(items)
            }
            0x6a -> TList(emptyList())
            0x6b -> {
                val n = u16()
                count(n.toLong())
                TList(take(n).map { TInt(it.toLong() and 0xff) })
            }
            0x6c -> {
                val n = count(u32())
                val items = ArrayList<Term>(n)
                repeat(n) { items.add(term(depth + 1)) }
                if (trust) {
                    // TRUST: a proper list only, its tail nil
                    if (byte() != 0x6a) throw Refused("bad_tag")
                    return TList(items)
                }
                // a tail that is a list makes one list: what is written after the elements is its own term
                when (val tail = term(depth + 1)) {
                    is TList -> TList(items + tail.items)
                    is TImproperList -> TImproperList(items + tail.items, tail.tail)
                    else -> if (items.isEmpty()) tail else TImproperList(items, tail)
                }
            }
            0x74 -> {
                val n = count(u32(), each = 2)
                if (n > TERM_PAIRS_MAX) throw Refused("too_long")
                val ps = ArrayList<TPair>(n)
                repeat(n) {
                    val key = term(depth + 1)
                    ps.add(TPair(key, term(depth + 1)))
                }
                if (ps.all { it.key is TAtom }) {
                    val m = LinkedHashMap<String, Term>()
                    for (p in ps) {
                        val key = (p.key as TAtom).name
                        if (m.containsKey(key)) throw Refused("duplicate_field")
                        m[key] = p.value
                    }
                    TMap(m)
                } else {
                    val seen = HashSet<String>()
                    for (p in ps) if (!seen.add(hex(canonical(p.key)))) throw Refused("duplicate_field")
                    TPairs(ps)
                }
            }
            0x58, 0x67, 0x5a, 0x72, 0x65, 0x78, 0x59, 0x66, 0x70, 0x71 -> {
                carried(tag)
                TOpaque(data.copyOfRange(start, pos))
            }
            else -> throw Refused(if (tag in UNSUPPORTED_TAGS) "unsupported" else "bad_tag")
        }
    }

    /** The extent of a pid, a reference, a port or a fun after its tag (bees_etf_scan's spans). */
    fun carried(tag: Int) {
        when (tag) {
            0x58 -> { anyAtom(); take(12) }                     // NEW_PID_EXT
            0x67 -> { anyAtom(); take(9) }                      // PID_EXT
            0x5a, 0x72 -> {                                     // NEWER_REFERENCE_EXT, NEW_REFERENCE_EXT
                val n = u16()
                anyAtom()
                take((if (tag == 0x5a) 4 else 1) + 4 * n)
            }
            0x65 -> { anyAtom(); take(5) }                      // REFERENCE_EXT
            0x78 -> { anyAtom(); take(12) }                     // V4_PORT_EXT
            0x59 -> { anyAtom(); take(8) }                      // NEW_PORT_EXT
            0x66 -> { anyAtom(); take(5) }                      // PORT_EXT
            0x70 -> {                                           // NEW_FUN_EXT: the size counts itself
                val size = u32()
                if (size < 4) throw Refused("truncated")
                take(size - 4)
            }
            0x71 -> {                                           // EXPORT_EXT: module, function, arity
                anyAtom()
                anyAtom()
                if (byte() != 0x61) throw Refused("bad_tag")
                byte()
            }
            else -> throw Refused("bad_tag")
        }
    }
}

/**
 * The one term of `data`, which must begin with 131 and hold nothing after the term. TEMPUS (the default) reads
 * tempus/2's subset; TERM reads every term the Silica codec carries; TRUST reads TRUST's subset of it. `depthMax`
 * defaults to 6 for TEMPUS, 64 for TERM and, for TRUST, the level of a frame nested 128 deep (TRUST_NESTING_MAX + 1).
 */
fun etfDecode(data: ByteArray, depthMax: Int? = null, sizeMax: Int = FRAME_MAX, profile: EtfProfile = EtfProfile.TEMPUS): Term {
    if (data.size > sizeMax) throw Refused("too_large")
    if (data.isEmpty()) throw Refused("truncated")
    if ((data[0].toInt() and 0xff) != 0x83) throw Refused("bad_version")
    val (term, end) = when (profile) {
        EtfProfile.TEMPUS -> {
            val r = Reader(data, depthMax ?: 6)
            r.pos = 1
            r.term(1) to r.pos
        }
        EtfProfile.TERM, EtfProfile.TRUST -> {
            val r = TermReader(data, 1, depthMax ?: (if (profile == EtfProfile.TRUST) TRUST_NESTING_MAX + 1 else TERM_NESTING_MAX), profile == EtfProfile.TRUST)
            r.term(1) to r.pos
        }
    }
    if (end != data.size) throw Refused("trailing_bytes")
    return term
}
