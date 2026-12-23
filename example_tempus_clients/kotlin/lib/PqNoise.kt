// A usable example, to be used carefully. See README.md beside the lib directory.
//
// The PQNoise session of tempus/2 (development-plan/semp-pqnoise.md sections 3.3, 12.5 and 14.12; the BEES node's side
// is src/trust/bees_pq_link.silica, whose engine is PQC_encrypt's :pqc_session):
//
//     Noise_pqIK_MLKEM1024_AESGCM_SHA512, prologue "tempus/2"
//
// Written from the two documents example_tempus_clients/writing-a-tempus-client.md section 3 names, beside the Python
// extension's bees_tempus_pqnoise.py, and from nothing of BEES's Silica sources:
//   - The Noise Protocol Framework, revision 34: the SymmetricState and CipherState of section 5, AESGCM and SHA512 of
//     section 12, Split.
//   - Post Quantum Noise (Angel, Dowling, Huelsing, Schwabe, Weber, ACM CCS 2022): the pattern pqIK and the rules for
//     the tokens e, s, ekem and skem.
//
//     pqIK:   <- s
//             -> skem, e, s      (+ payload: the initiator's producer token)
//             <- ekem, skem      (+ payload: empty)
//
// ML-KEM-1024 (KEM "ML-KEM-1024"), AES-256-GCM ("AES/GCM/NoPadding"), SHA-512 and HMAC ("HmacSHA512") are the JDK's own.
// The paper's SEEC step (mixing a long-term secret into the randomness of an encapsulation) changes nothing on the wire;
// this file does not do it and takes its randomness from the JDK.
//
// THE WIRE. A link frame is a 2-byte length, most significant byte first, and that many bytes. Frame 1: message 1.
// Frame 2: message 2. Then one sealed transport message in each frame; a transport message's plaintext is at most 65519
// bytes, and the plaintexts of one direction, in order, are one byte stream (TEMPUS's own frames are cut from it).
//
// WHEN THE PEER IS KNOWN. The initiator: when message 2 has been read; only the holder of the key it dialed can have
// written it. The responder: NOT when message 1 has been read. Message 1 carries the initiator's key, but anyone who
// knows this peer's public key can write a message 1 that carries any key; only the holder of that key can seal a
// transport message. So a responder reads the initiator's first transport message before it treats the key as the
// peer's, and before it sends anything that matters: PqSession.confirmed says whether that has happened, and
// PqSession.confirm() does it.
//
// No private key is logged or sent: the identity key stays a PrivateKey object of the JDK.
package bees.tempus

import java.io.IOException
import java.io.InputStream
import java.net.Socket
import java.net.SocketTimeoutException
import java.security.KeyFactory
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.MessageDigest
import java.security.PrivateKey
import java.security.PublicKey
import java.security.spec.X509EncodedKeySpec
import javax.crypto.Cipher
import javax.crypto.KEM
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

const val PQ_PROTOCOL = "Noise_pqIK_MLKEM1024_AESGCM_SHA512"
const val PQ_PROLOGUE = "tempus/2"
/** An ML-KEM-1024 encapsulation key: a peer's public key. A ciphertext has the same size. */
const val PUB_BYTES = 1568
private const val HASHLEN = 64
private const val KEYLEN = 32
private const val TAGLEN = 16
private const val MAX_MESSAGE = 65535
private const val PIECE_MAX = MAX_MESSAGE - TAGLEN
private const val MLKEM = "ML-KEM-1024"

/** The handshake or a transport message was not accepted; why says which. */
open class PqFailed(val why: String) : Exception(why)

/** The connection ended (the peer closed it, or it failed) where bytes were expected. */
class PqClosed(why: String) : PqFailed(why)

// The DER of an ML-KEM-1024 SubjectPublicKeyInfo is these 22 bytes followed by the 1568 bytes of the key (the JDK reads
// and writes a public key in this form only).
private val MLKEM_SPKI = unhex("30820632300b060960864801650304040303820621" + "00")

/** A new ML-KEM-1024 key pair: an identity key, or the key of one handshake. */
fun mlkemGenerate(): KeyPair = KeyPairGenerator.getInstance(MLKEM).generateKeyPair()

/** The 1568 raw bytes of an ML-KEM-1024 public key: what a peer is known by (its peer id is the SHA-512 of them). */
fun mlkemPublicBytes(key: PublicKey): ByteArray {
    val der = key.encoded
    require(der != null && der.size == MLKEM_SPKI.size + PUB_BYTES && der.copyOf(MLKEM_SPKI.size).contentEquals(MLKEM_SPKI)) { "not an ML-KEM-1024 public key" }
    return der.copyOfRange(MLKEM_SPKI.size, der.size)
}

private fun mlkemPublic(raw: ByteArray): PublicKey = KeyFactory.getInstance(MLKEM).generatePublic(X509EncodedKeySpec(MLKEM_SPKI + raw))

/** (ciphertext, shared secret) for the holder of the 1568-byte key `ek`; PqFailed when it is no ML-KEM-1024 key. */
internal fun mlkemEncaps(ek: ByteArray): Pair<ByteArray, ByteArray> {
    if (ek.size != PUB_BYTES) throw PqFailed("not an ML-KEM-1024 encapsulation key")
    try {
        val e = KEM.getInstance(MLKEM).newEncapsulator(mlkemPublic(ek)).encapsulate()
        return e.encapsulation() to e.key().encoded
    } catch (e: Exception) {
        throw PqFailed("not an ML-KEM-1024 encapsulation key")
    }
}

internal fun mlkemDecaps(key: PrivateKey, ct: ByteArray): ByteArray = try {
    KEM.getInstance(MLKEM).newDecapsulator(key).decapsulate(ct).encoded
} catch (e: Exception) {
    throw PqFailed("a ciphertext was not accepted")
}

private fun hmac(key: ByteArray, data: ByteArray): ByteArray {
    val m = Mac.getInstance("HmacSHA512")
    m.init(SecretKeySpec(key, "HmacSHA512"))
    return m.doFinal(data)
}

/** Noise's HKDF (section 4.3) over HMAC-SHA-512: `outputs` values of 64 bytes. */
private fun hkdf(ck: ByteArray, ikm: ByteArray, outputs: Int): List<ByteArray> {
    val temp = hmac(ck, ikm)
    val out = ArrayList<ByteArray>()
    var last = ByteArray(0)
    for (i in 1..outputs) {
        last = hmac(temp, last + i.toByte())
        out.add(last)
    }
    return out
}

/** Noise section 5.1, with AES-256-GCM: the nonce is 32 bits of zeros and the 64-bit counter, most significant byte first. */
private class CipherState(key: ByteArray?) {
    private val key: SecretKeySpec? = key?.let { SecretKeySpec(it, "AES") }
    private var n = 0L                                   // read as unsigned; 2^64 - 1 is reserved by Noise and never used
    val keyed: Boolean get() = key != null

    private fun cipher(mode: Int, ad: ByteArray): Cipher {
        if (n == -1L) throw PqFailed("the session's counter is used up")
        val nonce = ByteArray(12)
        for (i in 0 until 8) nonce[4 + i] = (n ushr (8 * (7 - i))).toByte()
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(mode, key, GCMParameterSpec(8 * TAGLEN, nonce))
        c.updateAAD(ad)
        return c
    }

    fun seal(ad: ByteArray, plaintext: ByteArray): ByteArray {
        if (key == null) return plaintext
        val out = cipher(Cipher.ENCRYPT_MODE, ad).doFinal(plaintext)
        n += 1
        return out
    }

    fun open(ad: ByteArray, sealed: ByteArray): ByteArray {
        if (key == null) return sealed
        val out = try {
            cipher(Cipher.DECRYPT_MODE, ad).doFinal(sealed)
        } catch (e: PqFailed) {
            throw e
        } catch (e: Exception) {
            throw PqFailed("a sealed message did not open")
        }
        n += 1
        return out
    }
}

/** Noise section 5.2. */
private class Symmetric {
    var h: ByteArray = PQ_PROTOCOL.toByteArray(Charsets.US_ASCII).copyOf(HASHLEN)
    var ck: ByteArray = h
    var cipher = CipherState(null)

    fun mixHash(data: ByteArray) { h = MessageDigest.getInstance("SHA-512").digest(h + data) }

    fun mixKey(ikm: ByteArray) {
        val (c, k) = hkdf(ck, ikm, 2)
        ck = c
        cipher = CipherState(k.copyOf(KEYLEN))
    }

    fun mixKeyAndHash(ikm: ByteArray) {
        val (c, hh, k) = hkdf(ck, ikm, 3)
        ck = c
        mixHash(hh)
        cipher = CipherState(k.copyOf(KEYLEN))
    }

    fun seal(plaintext: ByteArray): ByteArray {
        val out = cipher.seal(h, plaintext)
        mixHash(out)
        return out
    }

    fun open(sealed: ByteArray): ByteArray {
        val out = cipher.open(h, sealed)
        mixHash(sealed)
        return out
    }

    fun sealedSize(n: Int): Int = if (cipher.keyed) n + TAGLEN else n

    fun split(): Pair<CipherState, CipherState> {
        val (k1, k2) = hkdf(ck, ByteArray(0), 2)
        return CipherState(k1.copyOf(KEYLEN)) to CipherState(k2.copyOf(KEYLEN))
    }
}

private fun start(responderPub: ByteArray, prologue: ByteArray): Symmetric {
    val st = Symmetric()
    st.mixHash(prologue)
    st.mixHash(responderPub)          // <- s
    return st
}

private class Cut(val message: ByteArray) {
    var at = 0
    fun take(n: Int): ByteArray {
        if (at + n > message.size) throw PqFailed("a handshake message is too short")
        at += n
        return message.copyOfRange(at - n, at)
    }
    fun rest(): ByteArray = message.copyOfRange(at, message.size).also { at = message.size }
}

// ---------------------------------------------------------------- link frames
/** `before` is called before every read of the socket (a caller's deadline: it sets the socket's timeout, or throws
 *  SocketTimeoutException). A timeout is not caught here. */
private fun readExact(input: InputStream, n: Int, before: () -> Unit): ByteArray {
    val out = ByteArray(n)
    var have = 0
    while (have < n) {
        before()
        val got = try {
            input.read(out, have, n - have)
        } catch (e: SocketTimeoutException) {
            throw e
        } catch (e: IOException) {
            throw PqClosed("the connection failed: ${e.javaClass.simpleName}")
        }
        if (got < 0) throw PqClosed("the connection was closed")
        have += got
    }
    return out
}

private fun readLinkFrame(input: InputStream, before: () -> Unit): ByteArray {
    val h = readExact(input, 2, before)
    return readExact(input, ((h[0].toInt() and 0xff) shl 8) or (h[1].toInt() and 0xff), before)
}

private fun writeLinkFrame(socket: Socket, body: ByteArray) {
    require(body.size <= MAX_MESSAGE) { "a link frame is at most 65535 bytes" }
    try {
        val out = socket.getOutputStream()
        out.write(byteArrayOf((body.size ushr 8).toByte(), body.size.toByte()) + body)
        out.flush()
    } catch (e: SocketTimeoutException) {
        throw e
    } catch (e: IOException) {
        throw PqClosed("the connection failed: ${e.javaClass.simpleName}")
    }
}

/**
 * An established session over a connected socket. `peer` is the peer's 1568-byte key; for a responder it is a claim
 * until `confirmed` (see the file's text). write(data) seals data, in pieces; read(n) gives exactly n bytes of the
 * peer's stream. `payload` is what the peer's handshake message carried. `before` is called before every read of the
 * socket.
 */
class PqSession private constructor(val socket: Socket, private val tx: CipherState, private val rx: CipherState, peer: ByteArray, payload: ByteArray,
                                    confirmed: Boolean, var before: () -> Unit) {
    val peer: ByteArray = peer
    val payload: ByteArray = payload
    var confirmed: Boolean = confirmed
        private set
    private val input: InputStream = socket.getInputStream()
    private var buf = ByteArray(0)
    private val none = ByteArray(0)

    private fun next() {
        buf += rx.open(none, readLinkFrame(input, before))
        confirmed = true
    }

    /**
     * A responder: read the initiator's first transport message (kept for the next read), which makes the key of
     * message 1 the peer's. Nothing when the peer is confirmed already.
     */
    fun confirm() { if (!confirmed) next() }

    fun write(data: ByteArray) {
        var at = 0
        do {
            val end = minOf(at + PIECE_MAX, data.size)
            writeLinkFrame(socket, tx.seal(none, data.copyOfRange(at, end)))
            at = end
        } while (at < data.size)
    }

    fun read(n: Int): ByteArray {
        while (buf.size < n) next()
        val out = buf.copyOf(n)
        buf = buf.copyOfRange(n, buf.size)
        return out
    }

    /** The plaintext of the next transport message (empty for an empty one), or what is already buffered. */
    fun readSome(): ByteArray {
        if (buf.isEmpty()) next()
        return buf.also { buf = ByteArray(0) }
    }

    companion object {
        /**
         * Dial side: the handshake over a connected socket, to the holder of responderPub (1568 bytes). `payload` goes
         * in message 1 (the producer token). Returns a session whose peer is confirmed; PqFailed otherwise. `prologue`
         * is tempus/2's; both ends must hold the same one, and only a test gives another.
         */
        fun initiate(socket: Socket, identity: PrivateKey, identityPub: ByteArray, responderPub: ByteArray, payload: ByteArray, before: () -> Unit,
                     prologue: ByteArray = PQ_PROLOGUE.toByteArray(Charsets.US_ASCII)): PqSession {
            if (responderPub.size != PUB_BYTES) throw PqFailed("not an ML-KEM-1024 encapsulation key")
            val st = start(responderPub, prologue)
            // -> skem, e, s
            val (ct1, secret1) = mlkemEncaps(responderPub)
            var out = st.seal(ct1)
            st.mixKeyAndHash(secret1)
            val e = mlkemGenerate()
            val ePub = mlkemPublicBytes(e.public)
            st.mixHash(ePub)
            out += ePub
            out += st.seal(identityPub)
            out += st.seal(payload)
            writeLinkFrame(socket, out)
            // <- ekem, skem
            val msg = Cut(readLinkFrame(socket.getInputStream(), before))
            val ct2 = msg.take(PUB_BYTES)
            st.mixHash(ct2)
            st.mixKey(mlkemDecaps(e.private, ct2))
            val ct3 = st.open(msg.take(st.sealedSize(PUB_BYTES)))
            st.mixKeyAndHash(mlkemDecaps(identity, ct3))
            val got = st.open(msg.rest())
            val (first, second) = st.split()
            return PqSession(socket, first, second, responderPub, got, true, before)
        }

        /**
         * Listen side: the handshake over an accepted socket. Returns a session whose peer (the key message 1 carried)
         * is NOT yet confirmed, and whose payload is message 1's.
         */
        fun respond(socket: Socket, identity: PrivateKey, identityPub: ByteArray, before: () -> Unit, payload: ByteArray = ByteArray(0),
                    prologue: ByteArray = PQ_PROLOGUE.toByteArray(Charsets.US_ASCII)): PqSession {
            val st = start(identityPub, prologue)
            val msg = Cut(readLinkFrame(socket.getInputStream(), before))
            // -> skem, e, s
            val ct1 = st.open(msg.take(st.sealedSize(PUB_BYTES)))
            st.mixKeyAndHash(mlkemDecaps(identity, ct1))
            val re = msg.take(PUB_BYTES)
            st.mixHash(re)
            val rs = st.open(msg.take(st.sealedSize(PUB_BYTES)))
            val got = st.open(msg.rest())
            // <- ekem, skem
            val (ct2, secret2) = mlkemEncaps(re)
            st.mixHash(ct2)
            st.mixKey(secret2)
            var out = ct2
            val (ct3, secret3) = mlkemEncaps(rs)
            out += st.seal(ct3)
            st.mixKeyAndHash(secret3)
            out += st.seal(payload)
            writeLinkFrame(socket, out)
            val (first, second) = st.split()
            return PqSession(socket, second, first, rs, got, false, before)
        }
    }
}
