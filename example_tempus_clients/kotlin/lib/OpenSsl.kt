// A usable example, to be used carefully. See README.md beside the lib directory.
//
// The one file of this extension that calls foreign functions: the installed OpenSSL's libcrypto (3.5 or later; 4.1.0
// is the release it was run with), through java.lang.foreign. Nothing is fetched and no jar is needed.
//
// WHY. The JDK has ML-DSA-87, but its Signature takes no context string, and a tempus/2 token is signed with the context
// "tempus/2 token" (FIPS 204's ctx): the JDK cannot verify one. The JDK also cannot give the public key of an ML-KEM
// private key it has read from a file. OpenSSL does both. So:
//
//   mldsa87Verify            the producer's signature on a token, with the context: what admission needs
//   mlkem1024PublicFromSeed  the public key of an identity key read from its file (the file holds the 64-byte seed)
//   TEST ONLY, used by nothing in the extension (test/Fixtures.kt and the trials' programs use them):
//   mldsa87PublicFromSeed, mldsa87Sign    a producer key from a fixed seed, and a token's signature
//
// Everything else of tempus/2 (ML-KEM-1024, AES-256-GCM, SHA-512, HMAC) is the JDK's own: PqNoise.kt.
//
// WHERE THE LIBRARY IS FOUND, in this order: the system property bees.tempus.libcrypto; the environment variable
// BEES_TEMPUS_LIBCRYPTO; Homebrew's openssl@4 and openssl@3 (/opt/homebrew, /usr/local); the names libcrypto.4.dylib,
// libcrypto.3.dylib, libcrypto.so.4, libcrypto.so.3 as the system's loader finds them. Run java with
// --enable-native-access=ALL-UNNAMED (a jar's manifest may say Enable-Native-Access: ALL-UNNAMED instead).
package bees.tempus

import java.lang.foreign.Arena
import java.lang.foreign.FunctionDescriptor
import java.lang.foreign.Linker
import java.lang.foreign.MemorySegment
import java.lang.foreign.SymbolLookup
import java.lang.foreign.ValueLayout.ADDRESS
import java.lang.foreign.ValueLayout.JAVA_BYTE
import java.lang.foreign.ValueLayout.JAVA_INT
import java.lang.foreign.ValueLayout.JAVA_LONG
import java.lang.invoke.MethodHandle
import java.nio.file.Files
import java.nio.file.Path

/** OpenSSL's libcrypto could not be loaded, or it has no ML-DSA-87 or ML-KEM-1024. */
class OpenSslMissing(why: String) : RuntimeException(why)

object OpenSsl {
    private const val OCTET_STRING = 5                  // OSSL_PARAM_OCTET_STRING
    private const val KEYPAIR = 0x87                    // EVP_PKEY_KEYPAIR
    private const val PARAM_BYTES = 40L                 // sizeof(OSSL_PARAM) where a pointer is 8 bytes

    private class Lib(val path: String, private val lookup: SymbolLookup) {
        private val linker = Linker.nativeLinker()
        private fun fn(name: String, d: FunctionDescriptor): MethodHandle =
            linker.downcallHandle(lookup.find(name).orElseThrow { OpenSslMissing("$path has no function $name: OpenSSL 3.5 or later is needed") }, d)

        val newRawPublic = fn("EVP_PKEY_new_raw_public_key_ex", FunctionDescriptor.of(ADDRESS, ADDRESS, ADDRESS, ADDRESS, ADDRESS, JAVA_LONG))
        val getRawPublic = fn("EVP_PKEY_get_raw_public_key", FunctionDescriptor.of(JAVA_INT, ADDRESS, ADDRESS, ADDRESS))
        val pkeyFree = fn("EVP_PKEY_free", FunctionDescriptor.ofVoid(ADDRESS))
        val ctxFromName = fn("EVP_PKEY_CTX_new_from_name", FunctionDescriptor.of(ADDRESS, ADDRESS, ADDRESS, ADDRESS))
        val ctxFree = fn("EVP_PKEY_CTX_free", FunctionDescriptor.ofVoid(ADDRESS))
        val fromdataInit = fn("EVP_PKEY_fromdata_init", FunctionDescriptor.of(JAVA_INT, ADDRESS))
        val fromdata = fn("EVP_PKEY_fromdata", FunctionDescriptor.of(JAVA_INT, ADDRESS, ADDRESS, JAVA_INT, ADDRESS))
        val mdNew = fn("EVP_MD_CTX_new", FunctionDescriptor.of(ADDRESS))
        val mdFree = fn("EVP_MD_CTX_free", FunctionDescriptor.ofVoid(ADDRESS))
        val verifyInit = fn("EVP_DigestVerifyInit_ex", FunctionDescriptor.of(JAVA_INT, ADDRESS, ADDRESS, ADDRESS, ADDRESS, ADDRESS, ADDRESS, ADDRESS))
        val verify = fn("EVP_DigestVerify", FunctionDescriptor.of(JAVA_INT, ADDRESS, ADDRESS, JAVA_LONG, ADDRESS, JAVA_LONG))
        val signInit = fn("EVP_DigestSignInit_ex", FunctionDescriptor.of(JAVA_INT, ADDRESS, ADDRESS, ADDRESS, ADDRESS, ADDRESS, ADDRESS, ADDRESS))
        val sign = fn("EVP_DigestSign", FunctionDescriptor.of(JAVA_INT, ADDRESS, ADDRESS, ADDRESS, ADDRESS, JAVA_LONG))
        val version = fn("OpenSSL_version", FunctionDescriptor.of(ADDRESS, JAVA_INT))
    }

    private fun candidates(): List<String> {
        val named = listOfNotNull(System.getProperty("bees.tempus.libcrypto"), System.getenv("BEES_TEMPUS_LIBCRYPTO")).filter { it.isNotEmpty() }
        if (named.isNotEmpty()) return named.take(1)         // a library that was named is the only one tried
        val brew = listOf("/opt/homebrew/opt", "/usr/local/opt").flatMap { p -> listOf("openssl@4", "openssl@3").map { "$p/$it/lib/libcrypto.dylib" } }
        return brew.filter { Files.exists(Path.of(it)) } + listOf("libcrypto.4.dylib", "libcrypto.3.dylib", "libcrypto.so.4", "libcrypto.so.3")
    }

    private val lib: Lib by lazy {
        val tried = ArrayList<String>()
        for (path in candidates()) {
            val lookup = try { SymbolLookup.libraryLookup(path, Arena.global()) } catch (e: IllegalArgumentException) { tried.add(path); continue }
            val l = Lib(path, lookup)
            // a libcrypto older than 3.5 loads but has neither algorithm: say so now, not at the first token
            Arena.ofConfined().use { a ->
                for (alg in listOf("ML-DSA-87", "ML-KEM-1024")) {
                    val ctx = l.ctxFromName.invoke(MemorySegment.NULL, a.allocateFrom(alg), MemorySegment.NULL) as MemorySegment
                    if (ctx.address() == 0L) throw OpenSslMissing("$path (${versionOf(l)}) has no $alg: OpenSSL 3.5 or later is needed")
                    l.ctxFree.invoke(ctx)
                }
            }
            return@lazy l
        }
        throw OpenSslMissing("OpenSSL's libcrypto was not found (tried ${tried.joinToString(", ")}); name it with -Dbees.tempus.libcrypto=PATH " +
            "or BEES_TEMPUS_LIBCRYPTO: a tempus/2 token is verified with it")
    }

    private fun versionOf(l: Lib): String = (l.version.invoke(0) as MemorySegment).reinterpret(256).getString(0)

    /** "" when libcrypto is loaded and has ML-DSA-87 and ML-KEM-1024, else what is missing. */
    fun missing(): String = try { lib; "" } catch (e: OpenSslMissing) { e.message ?: "OpenSSL's libcrypto is missing" } catch (e: UnsatisfiedLinkError) {
        "OpenSSL's libcrypto could not be loaded: ${e.message}"
    }

    /** The library in use and its version text, for a README or a test's first line: "PATH (OpenSSL 4.1.0 ...)". */
    fun describe(): String = "${lib.path} (${versionOf(lib)})"

    private fun bytes(a: Arena, b: ByteArray): MemorySegment = if (b.isEmpty()) a.allocate(1) else a.allocateFrom(JAVA_BYTE, *b)

    /** Two OSSL_PARAMs: one octet string named `key`, and the end. */
    private fun octets(a: Arena, key: String, value: ByteArray, data: MemorySegment = bytes(a, value)): MemorySegment {
        val ps = a.allocate(2 * PARAM_BYTES, 8)
        ps.fill(0)
        ps.set(ADDRESS, 0, a.allocateFrom(key))
        ps.set(JAVA_INT, 8, OCTET_STRING)
        ps.set(ADDRESS, 16, data)
        ps.set(JAVA_LONG, 24, value.size.toLong())
        ps.set(JAVA_LONG, 32, -1L)                         // OSSL_PARAM_UNMODIFIED
        return ps
    }

    /** The key pair of a seed (EVP_PKEY_fromdata with the parameter "seed"), or null. The caller frees it. */
    private fun fromSeed(a: Arena, alg: String, seed: ByteArray): MemorySegment? {
        val ctx = lib.ctxFromName.invoke(MemorySegment.NULL, a.allocateFrom(alg), MemorySegment.NULL) as MemorySegment
        if (ctx.address() == 0L) return null
        try {
            if (lib.fromdataInit.invoke(ctx) as Int != 1) return null
            val out = a.allocate(ADDRESS)
            out.set(ADDRESS, 0, MemorySegment.NULL)
            val copy = bytes(a, seed)
            val ok = lib.fromdata.invoke(ctx, out, KEYPAIR, octets(a, "seed", seed, copy)) as Int
            copy.fill(0)                                   // the copy of the seed made for the call
            val key = out.get(ADDRESS, 0)
            return if (ok == 1 && key.address() != 0L) key else null
        } finally {
            lib.ctxFree.invoke(ctx)
        }
    }

    private fun rawPublic(a: Arena, key: MemorySegment, size: Int): ByteArray {
        val buf = a.allocate(size.toLong())
        val len = a.allocate(JAVA_LONG)
        len.set(JAVA_LONG, 0, size.toLong())
        require(lib.getRawPublic.invoke(key, buf, len) as Int == 1 && len.get(JAVA_LONG, 0) == size.toLong()) { "OpenSSL gave no public key of $size bytes" }
        return buf.toArray(JAVA_BYTE)
    }

    private fun publicFromSeed(alg: String, seed: ByteArray, size: Int): ByteArray = Arena.ofConfined().use { a ->
        val key = fromSeed(a, alg, seed) ?: throw IllegalArgumentException("OpenSSL made no $alg key of the seed")
        try { rawPublic(a, key, size) } finally { lib.pkeyFree.invoke(key) }
    }

    /**
     * Whether `sig` is the ML-DSA-87 signature of `message` under the public key `pub` (2592 bytes) with the context
     * string `context`. False for a key or a signature of another size and for anything OpenSSL does not accept.
     */
    fun mldsa87Verify(pub: ByteArray, message: ByteArray, sig: ByteArray, context: ByteArray): Boolean {
        if (pub.size != 2592 || sig.size != 4627) return false
        Arena.ofConfined().use { a ->
            val key = lib.newRawPublic.invoke(MemorySegment.NULL, a.allocateFrom("ML-DSA-87"), MemorySegment.NULL, bytes(a, pub), pub.size.toLong()) as MemorySegment
            if (key.address() == 0L) return false
            val md = lib.mdNew.invoke() as MemorySegment
            try {
                if (md.address() == 0L) return false
                if (lib.verifyInit.invoke(md, MemorySegment.NULL, MemorySegment.NULL, MemorySegment.NULL, MemorySegment.NULL, key,
                        octets(a, "context-string", context)) as Int != 1) return false
                return lib.verify.invoke(md, bytes(a, sig), sig.size.toLong(), bytes(a, message), message.size.toLong()) as Int == 1
            } finally {
                if (md.address() != 0L) lib.mdFree.invoke(md)
                lib.pkeyFree.invoke(key)
            }
        }
    }

    /** The 1568-byte public key of the ML-KEM-1024 key whose seed is these 64 bytes (FIPS 203's d and z). */
    fun mlkem1024PublicFromSeed(seed: ByteArray): ByteArray {
        require(seed.size == 64) { "an ML-KEM-1024 seed is 64 bytes" }
        return publicFromSeed("ML-KEM-1024", seed, 1568)
    }

    /** TEST ONLY: the 2592-byte public key of the ML-DSA-87 key whose seed is these 32 bytes. */
    fun mldsa87PublicFromSeed(seed: ByteArray): ByteArray {
        require(seed.size == 32) { "an ML-DSA-87 seed is 32 bytes" }
        return publicFromSeed("ML-DSA-87", seed, 2592)
    }

    /**
     * TEST ONLY: the ML-DSA-87 signature (4627 bytes) of `message` with the key of a 32-byte seed and the context string
     * `context`. A producer signs tokens; a client or a node never does, and nothing in this extension calls this.
     */
    fun mldsa87Sign(seed: ByteArray, message: ByteArray, context: ByteArray): ByteArray {
        require(seed.size == 32) { "an ML-DSA-87 seed is 32 bytes" }
        Arena.ofConfined().use { a ->
            val key = fromSeed(a, "ML-DSA-87", seed) ?: throw IllegalArgumentException("OpenSSL made no ML-DSA-87 key of the seed")
            val md = lib.mdNew.invoke() as MemorySegment
            try {
                val ps = if (context.isEmpty()) MemorySegment.NULL else octets(a, "context-string", context)
                check(lib.signInit.invoke(md, MemorySegment.NULL, MemorySegment.NULL, MemorySegment.NULL, MemorySegment.NULL, key, ps) as Int == 1) { "EVP_DigestSignInit_ex" }
                val sig = a.allocate(4627)
                val len = a.allocate(JAVA_LONG)
                len.set(JAVA_LONG, 0, 4627L)
                check(lib.sign.invoke(md, sig, len, bytes(a, message), message.size.toLong()) as Int == 1 && len.get(JAVA_LONG, 0) == 4627L) { "EVP_DigestSign" }
                return sig.toArray(JAVA_BYTE)
            } finally {
                lib.mdFree.invoke(md)
                lib.pkeyFree.invoke(key)
            }
        }
    }
}
