// A usable example, to be used carefully. See README.md beside the lib directory.
//
// What a client holds (its identity) and what it checks of another peer (the verifier): the channel binding, the
// token, the tempus whitelist. tempus/2 (development-plan/semp-pqnoise.md 14.12; design section 4); the order of the
// checks is the node's (writing-a-tempus-client.md section 6).
//
// There is no certificate and no proof of possession of its own: a peer is known by its ML-KEM-1024 public key, and the
// PQNoise handshake (PqNoise.kt) is the proof that it holds that key. The producer signs with ML-DSA-87, with the
// context "tempus/2 token"; that verification is OpenSSL's (OpenSsl.kt says why).
package bees.tempus

import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.StandardOpenOption
import java.nio.file.attribute.PosixFilePermissions
import java.security.KeyFactory
import java.security.KeyPair
import java.security.PrivateKey
import java.security.spec.PKCS8EncodedKeySpec
import java.util.Base64

/** The context string every token is signed with (FIPS 204's ctx). */
val TOKEN_CONTEXT: ByteArray = "tempus/2 token".toByteArray(Charsets.US_ASCII)
/** An ML-DSA-87 public key: the producer's. */
const val PRODUCER_PUB_BYTES = 2592

/** Whether `sig` is the producer's signature over `payload`: ML-DSA-87 with the context "tempus/2 token". */
fun tokenSignatureVerifies(producerPub: ByteArray, payload: ByteArray, sig: ByteArray): Boolean =
    OpenSsl.mldsa87Verify(producerPub, payload, sig, TOKEN_CONTEXT)

// ---------------------------------------------------------------- the identity key's file
/** One DER element at `at`: (tag, the first byte of its content, the byte after it). */
private fun der(b: ByteArray, at: Int): Triple<Int, Int, Int> {
    require(at + 2 <= b.size) { "the key is cut short" }
    var n = b[at + 1].toInt() and 0xff
    var p = at + 2
    if (n >= 0x80) {
        val k = n - 0x80
        require(k in 1..3 && p + k <= b.size) { "the key has a length this extension does not read" }
        n = 0
        repeat(k) { n = (n shl 8) or (b[p++].toInt() and 0xff) }
    }
    require(p + n <= b.size) { "the key is cut short" }
    return Triple(b[at].toInt() and 0xff, p, p + n)
}

/**
 * The 1568-byte public key of an ML-KEM-1024 private key given as PKCS#8 DER. The private key of FIPS 203 is written
 * in one of three forms (RFC 9935): the 64-byte seed, the expanded key of 3168 bytes, or both. The expanded key holds
 * the public key (its bytes 1536 to 3103); a seed alone does not, and OpenSSL makes the key of it (OpenSsl.kt).
 */
internal fun mlkemPublicOfPkcs8(pkcs8: ByteArray): ByteArray {
    val (t0, a0, e0) = der(pkcs8, 0)
    require(t0 == 0x30) { "the key is not PKCS#8" }
    val (_, _, afterVersion) = der(pkcs8, a0)
    val (_, _, afterAlgorithm) = der(pkcs8, afterVersion)
    val (t3, a3, e3) = der(pkcs8, afterAlgorithm)
    require(t3 == 0x04 && e3 <= e0) { "the key is not PKCS#8" }
    val (kind, a, e) = der(pkcs8, a3)
    fun expanded(from: Int, to: Int): ByteArray {
        require(to - from == 3168) { "the expanded ML-KEM-1024 key is not 3168 bytes" }
        return pkcs8.copyOfRange(from + 1536, from + 1536 + PUB_BYTES)
    }
    return when (kind) {
        0x80 -> {
            require(e - a == 64) { "the ML-KEM-1024 seed is not 64 bytes" }
            val seed = pkcs8.copyOfRange(a, e)
            try { OpenSsl.mlkem1024PublicFromSeed(seed) } finally { seed.fill(0) }
        }
        0x04 -> expanded(a, e)
        0x30 -> {
            val (_, _, afterSeed) = der(pkcs8, a)
            val (t, x, y) = der(pkcs8, afterSeed)
            require(t == 0x04) { "the key is not an ML-KEM-1024 private key" }
            expanded(x, y)
        }
        else -> throw IllegalArgumentException("the key is not an ML-KEM-1024 private key")
    }
}

/** An ML-KEM-1024 private key from its file: PEM, PKCS#8, not encrypted. Returns the key and its 1568-byte public key. */
fun readIdentityKey(pem: ByteArray): Pair<PrivateKey, ByteArray> {
    val text = String(pem, Charsets.US_ASCII)
    require(text.contains("-----BEGIN PRIVATE KEY-----")) { "the key file is not an unencrypted PKCS#8 PEM file" }
    val der = Base64.getMimeDecoder().decode(text.replace(Regex("-----[A-Z ]+-----"), ""))
    try {
        val key = try {
            KeyFactory.getInstance("ML-KEM-1024").generatePrivate(PKCS8EncodedKeySpec(der))
        } catch (e: Exception) {
            throw IllegalArgumentException("the identity key is not an ML-KEM-1024 key")
        }
        return key to mlkemPublicOfPkcs8(der)
    } finally {
        der.fill(0)
    }
}

/**
 * One peer: its ML-KEM-1024 identity key, the 1568-byte public key of it, its token exactly as the producer gave it,
 * and the listen address it advertises, as the text host:port. The private key never leaves this object except into
 * the JDK's KEM, and nothing here prints it. (Identity.load passes the key file's seed to OpenSSL once, to have the
 * public key made: OpenSsl.kt.)
 *
 * The constructor checks that the private key is the public key's: one encapsulation to `pub`, opened with `key`.
 */
class Identity(val key: PrivateKey, pub: ByteArray, token: ByteArray, val addr: String) {
    val pub: ByteArray = pub.copyOf()
    val token: ByteArray = token.copyOf()
    val peerId: ByteArray = peerId(this.pub)

    init {
        require(pub.size == PUB_BYTES) { "an ML-KEM-1024 public key is 1568 bytes" }
        require(token.size in TOKEN_MIN..TOKEN_MAX) { "a token is 4628 to 6675 bytes" }
        require(addr.toByteArray(Charsets.UTF_8).size in 3..261) { "a listen address is 3 to 261 bytes" }
        val belongs = try {
            val (ct, secret) = mlkemEncaps(pub)
            mlkemDecaps(key, ct).contentEquals(secret)
        } catch (e: PqFailed) {
            false
        }
        require(belongs) { "the private key is not the public key's" }
    }

    fun descriptor(): Descriptor = Descriptor(peerId, pub, addr.toByteArray(Charsets.UTF_8), token)

    fun entry(age: Int = 0): Entry = Entry(age, descriptor())

    fun withToken(other: ByteArray) = Identity(key, pub, other, addr)

    fun withAddr(other: String) = Identity(key, pub, token, other)

    companion object {
        /** The identity whose key is in the file keyPem (PEM, PKCS#8, not encrypted). */
        fun load(keyPem: Path, token: ByteArray, addr: String): Identity {
            val (key, pub) = readIdentityKey(Files.readAllBytes(keyPem))
            return Identity(key, pub, token, addr)
        }

        /** The identity of a key pair the application holds (newKey()). */
        fun of(pair: KeyPair, token: ByteArray, addr: String): Identity = Identity(pair.private, mlkemPublicBytes(pair.public), token, addr)

        /** A new ML-KEM-1024 identity key. Its public key, for the producer: mlkemPublicBytes(pair.public). */
        fun newKey(): KeyPair = mlkemGenerate()

        /** Writes a private key as the file Identity.load reads: PEM, PKCS#8, not encrypted, readable by its owner only. */
        fun writeKey(key: PrivateKey, path: Path) {
            val der = key.encoded ?: throw IllegalArgumentException("the key has no PKCS#8 form")
            val pem = "-----BEGIN PRIVATE KEY-----\n" + Base64.getMimeEncoder(64, "\n".toByteArray()).encodeToString(der) + "\n-----END PRIVATE KEY-----\n"
            der.fill(0)
            Files.deleteIfExists(path)
            Files.createFile(path, PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rw-------")))
            Files.write(path, pem.toByteArray(Charsets.US_ASCII), StandardOpenOption.WRITE)
        }
    }
}

/** The 1568 bytes a public key file holds as 3136 hex digits (white space is ignored): the form a node's provisioning run prints. */
fun readPublicKeyFile(path: Path): ByteArray = readHexFile(path, PUB_BYTES, "an ML-KEM-1024 public key")

/** The `size` bytes a file holds as hex digits; white space is ignored. IllegalArgumentException otherwise. */
fun readHexFile(path: Path, size: Int, what: String): ByteArray {
    val text = String(Files.readAllBytes(path), Charsets.US_ASCII).filterNot { it.isWhitespace() }
    require(text.length == 2 * size && text.all { it in '0'..'9' || it in 'a'..'f' || it in 'A'..'F' }) { "$path: $what is $size bytes as ${2 * size} hex digits" }
    return unhex(text)
}

/**
 * What this client needs to check another peer: the producer's current public key (ML-DSA-87, 2592 raw bytes) and its
 * kid, a clock in whole seconds since 1970 UTC, the clock difference it allows in seconds, and its tempus whitelist:
 * the peer ids (64 bytes each: peerId(publicKey)) of the bridges and sentinels it accepts. The whitelist may be empty;
 * the client then accepts no bridge and no sentinel on a connection.
 */
class Verifier(val producerPub: ByteArray, val kid: ByteArray, val now: () -> Long, val skew: Long, whitelist: Collection<ByteArray>) {
    private val listed: Set<String> = whitelist.map { require(it.size == 64) { "a whitelist entry is a peer id of 64 bytes" }; hex(it) }.toSet()

    init {
        require(producerPub.size == PRODUCER_PUB_BYTES) { "the producer's public key is 2592 bytes" }
        require(kid.size in 1..64) { "a kid is 1 to 64 bytes" }
        require(skew >= 0) { "the skew is not negative" }
    }

    /**
     * The checks of a descriptor that need no connection, in the node's order: the token's structure, its kid
     * (Refused("key_rotated")), the time, sub, the id hash, the producer's signature. Returns the token.
     */
    private fun check(d: Descriptor, between: (Token) -> Unit): Token {
        val t = readToken(d.token)
        val at = now()
        if (!t.kid.contentEquals(kid)) throw Refused("key_rotated")
        if (at < t.nbf - skew) throw Refused("the token is not valid yet")
        if (at >= t.exp + skew) throw Refused("the token has expired")
        if (!t.sub.contentEquals(d.pub)) throw Refused("sub is not the peer's key")
        between(t)
        if (!peerId(d.pub).contentEquals(d.id)) throw Refused("id is not the SHA-512 of pub")
        if (!tokenSignatureVerifies(producerPub, t.payload, t.sig)) throw Refused("the signature does not verify")
        return t
    }

    /**
     * The peer of a connection: its advert's descriptor and the key of the handshake, the 1568 bytes the peer proved
     * it holds (for a dialer the key it dialed, for a listener the key message 1 carried, once the dialer's first
     * sealed message has opened). First the channel binding: the advert's pub must be that key. Then the checks above,
     * with the whitelist rule between sub and the id hash: a token that says bridge or sentinel needs a peer id of the
     * whitelist, and a peer id of the whitelist needs such a token.
     */
    fun checkPeer(d: Descriptor, peerKey: ByteArray): Token {
        if (!peerKey.contentEquals(d.pub)) throw Refused("the advert's pub is not the key of the handshake")
        return check(d) { t ->
            val isListed = hex(peerId(peerKey)) in listed
            val special = t.typ == "tempus_bridge" || t.typ == "tempus_sentinel"
            if (special && !isListed) throw Refused("a ${t.typ} whose peer id is not in the tempus whitelist")
            if (isListed && !special) throw Refused("a peer id of the tempus whitelist with a ${t.typ} token")
        }
    }

    /** An entry received in a shuffle or sample frame of the named store: verified without contact. */
    fun checkEntry(d: Descriptor, store: String): Token =
        check(d) { t -> if (t.typ != store) throw Refused("typ is not the store's type") }
}
