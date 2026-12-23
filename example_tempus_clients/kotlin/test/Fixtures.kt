// TEST ONLY. Keys from fixed seeds that are written in this repository, and tokens signed with them: keys that belong
// to nobody. Nothing in this file is part of the example client: a client never makes or signs a token, and never
// makes a key from a seed. The same seeds give the same keys in the Python extension's test support
// (example_tempus_clients/python/testing/bees_tempus_testing.py), which test/fixture_cases.py is compared with.
//
// The identity keys are ML-KEM-1024 keys whose 64-byte seed is first, first+1, ...; the producer keys are ML-DSA-87
// keys whose 32-byte seed is first, first+1, .... A token is NOT the same bytes twice: ML-DSA signs with fresh
// randomness, so nothing a test compares holds a token's signature.
package bees.tempus.test

import bees.tempus.Identity
import bees.tempus.OpenSsl
import bees.tempus.TAtom
import bees.tempus.TBin
import bees.tempus.TInt
import bees.tempus.TMap
import bees.tempus.TOKEN_CONTEXT
import bees.tempus.etfEncode
import bees.tempus.hex
import bees.tempus.unhex
import java.nio.file.Files
import java.nio.file.Path
import java.security.KeyFactory
import java.security.PrivateKey
import java.security.spec.PKCS8EncodedKeySpec

/** TEST ONLY: the 64 bytes first, first+1, ... (modulo 256): the seed of an identity key that belongs to nobody. */
fun seedOf(first: Int): ByteArray = ByteArray(64) { (first + it).toByte() }

// PKCS#8 of an ML-KEM-1024 private key given as its seed alone (RFC 9935): these 22 bytes and the 64 bytes of the seed.
// The JDK reads this form (it refuses a raw seed).
private val MLKEM_SEED_PKCS8 = unhex("3054020100300b060960864801650304040304428040")

/** TEST ONLY: the ML-KEM-1024 private key of a 64-byte seed, and its public key (1568 bytes). */
fun fixtureKemKey(seed: ByteArray): Pair<PrivateKey, ByteArray> {
    require(seed.size == 64) { "an ML-KEM-1024 seed is 64 bytes" }
    val key = KeyFactory.getInstance("ML-KEM-1024").generatePrivate(PKCS8EncodedKeySpec(MLKEM_SEED_PKCS8 + seed))
    return key to OpenSsl.mlkem1024PublicFromSeed(seed)
}

/** TEST ONLY: the ML-DSA-87 key whose seed is the 32 bytes first, first+1, ...: a producer key that belongs to nobody. */
class FixtureProducer(first: Int) {
    private val seed = ByteArray(32) { (first + it).toByte() }
    /** the 2592 raw bytes of the public key */
    val pub: ByteArray by lazy { OpenSsl.mldsa87PublicFromSeed(seed) }
    fun sign(message: ByteArray, context: ByteArray = TOKEN_CONTEXT): ByteArray = OpenSsl.mldsa87Sign(seed, message, context)
}

private val producers = HashMap<Int, FixtureProducer>()

/** TEST ONLY: the producer key of a seed. fixtureKey(0) is the test producer. */
@Synchronized fun fixtureKey(first: Int): FixtureProducer = synchronized(producers) { producers.getOrPut(first) { FixtureProducer(first) } }

/** The bytes a producer signs: the ETF map of the five fields. */
fun tokenPayload(kid: String, sub: ByteArray, typ: String, nbf: Long, exp: Long): ByteArray =
    etfEncode(TMap(mapOf("kid" to TBin(kid.toByteArray()), "sub" to TBin(sub), "typ" to TAtom(typ), "nbf" to TInt(nbf), "exp" to TInt(exp))))

/** TEST ONLY: a token signed with a fixture key: the 4627-byte signature (context "tempus/2 token") and then the payload. */
fun makeToken(producer: FixtureProducer, kid: String, sub: ByteArray, typ: String, nbf: Long, exp: Long): ByteArray {
    val payload = tokenPayload(kid, sub, typ, nbf, exp)
    return producer.sign(payload) + payload
}

/** A token's size that passes an Identity's bounds, for an identity whose token a test never sends. */
val NO_TOKEN = ByteArray(4628)

/**
 * The TEST ONLY identities, by the names the trials use, and the seed each is made from (the seeds of
 * example_tempus_clients/gossip/gossip_run.py).
 */
class Ids {
    val seeds = linkedMapOf("node" to 32, "other" to 64, "sentinel" to 128, "bridge" to 160, "x1" to 176, "x2" to 192, "x3" to 208, "x4" to 224)
    private val keys = HashMap<String, Pair<PrivateKey, ByteArray>>()

    @Synchronized private fun key(name: String): Pair<PrivateKey, ByteArray> =
        keys.getOrPut(name) { fixtureKemKey(seedOf(seeds[name] ?: throw IllegalArgumentException("no identity $name"))) }

    /** The 1568-byte public key of the identity `name`. */
    fun pub(name: String): ByteArray = key(name).second

    /** The identity `name` with a token of the test producer (seed 0, kid k1 unless said otherwise). */
    fun identity(name: String, typ: String, nbf: Long, exp: Long, addr: String, kid: String = "k1", producer: FixtureProducer = fixtureKey(0),
                 sub: ByteArray? = null): Identity {
        val (key, pub) = key(name)
        return Identity(key, pub, makeToken(producer, kid, sub ?: pub, typ, nbf, exp), addr)
    }

    /** The identity `name` with no token to speak of: for a test that looks at the key only. */
    fun plain(name: String, addr: String = "127.0.0.1:1"): Identity = key(name).let { Identity(it.first, it.second, NO_TOKEN, addr) }

    /** Writes DIR/NAME-key.pem (what Identity.load reads) and DIR/NAME.pub (the public key as hex): the files a driver is given. */
    fun write(name: String, dir: Path) {
        val (key, pub) = key(name)
        Identity.writeKey(key, dir.resolve("$name-key.pem"))
        Files.writeString(dir.resolve("$name.pub"), hex(pub) + "\n")
    }
}

/** The lines of build/fixture_cases.txt (test/fixture_cases.py): `KEY VALUE...` by key, in order. */
class FixtureCases(path: Path) {
    private val lines = Files.readAllLines(path).filter { it.isNotBlank() && !it.startsWith("#") }.map { it.split('|') }
    fun one(key: String): List<String> = lines.single { it[0] == key }.drop(1)
    fun all(key: String): List<List<String>> = lines.filter { it[0] == key }.map { it.drop(1) }
}
