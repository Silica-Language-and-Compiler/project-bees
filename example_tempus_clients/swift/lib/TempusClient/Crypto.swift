// The cryptography of tempus/2, through the OpenSSL installed on the machine (4.1.0 was used; ML-KEM-1024 and
// ML-DSA-87 need 3.5 or later): ML-KEM-1024 (a peer's identity key and the keys of a handshake), ML-DSA-87
// verification with a context string (the producer's signature on a token), SHA-512, HMAC with SHA-512 and
// AES-256-GCM (the session). Nothing of TLS, X.509 or Ed25519: tempus/2 has none.
// No private key leaves this file as bytes: an identity key is an OpenSSL key object, read from a key file or made
// new, and it is never logged or sent.
// A usable example, to be used with care (README.md says what care means).
import COpenSSL
import Darwin

public struct CryptoFailure: Error, CustomStringConvertible {
    public let description: String
    package init(_ text: String) { description = text }
}

/// An ML-KEM-1024 public key (the encapsulation key): a peer is known by it.
public let publicKeyBytes = 1568
/// An ML-KEM-1024 ciphertext.
package let ciphertextBytes = 1568
/// An ML-DSA-87 public key: the producer's.
public let producerKeyBytes = 2592
/// An ML-DSA-87 signature: the first bytes of a token.
public let signatureBytes = 4627
/// The context string of the producer's signature on a token (FIPS 204's context input).
public let tokenContext = Bytes("tempus/2 token".utf8)

/// The SHA-512 of some bytes.
public func sha512(_ data: Bytes) -> Bytes {
    var out = Bytes(repeating: 0, count: 64)
    var n: UInt32 = 0
    let ok = EVP_Digest(data, data.count, &out, &n, EVP_sha512(), nil)
    precondition(ok == 1 && n == 64, "SHA-512 failed")
    return out
}

/// The identity of a public key: its SHA-512 (design section 4).
public func peerId(pub: Bytes) -> Bytes { sha512(pub) }

/// Bytes from the system's secure random source (through OpenSSL).
public func randomBytes(_ n: Int) throws -> Bytes {
    var out = Bytes(repeating: 0, count: n)
    guard RAND_bytes(&out, Int32(n)) == 1 else { throw CryptoFailure("no random bytes") }
    return out
}

/// HMAC with SHA-512.
package func hmacSHA512(key: Bytes, _ data: Bytes) -> Bytes {
    var out = Bytes(repeating: 0, count: 64)
    var n: UInt32 = 0
    // a pointer is passed for an empty key and for empty data too (an empty Swift array may have none)
    let k = key.isEmpty ? [0] : key, d = data.isEmpty ? [0] : data
    let ok = HMAC(EVP_sha512(), k, Int32(key.count), d, data.count, &out, &n)
    precondition(ok != nil && n == 64, "HMAC-SHA-512 failed")
    return out
}

private func rawPublic(_ pkey: OpaquePointer, _ size: Int) -> Bytes? {
    var raw = Bytes(repeating: 0, count: size)
    var n = size
    guard EVP_PKEY_get_raw_public_key(pkey, &raw, &n) == 1, n == size else { return nil }
    return raw
}

/// An ML-KEM-1024 key pair: a peer's TEMPUS identity. `pub` is its public key, 1568 bytes; the peer id is the SHA-512
/// of it. The private half stays an OpenSSL key object.
public final class IdentityKey: @unchecked Sendable {
    package let pkey: OpaquePointer
    public let pub: Bytes

    /// A new key, from the system's secure random source.
    public init() throws {
        guard let ctx = EVP_PKEY_CTX_new_from_name(nil, "ML-KEM-1024", nil) else {
            ERR_clear_error()
            throw CryptoFailure("this OpenSSL has no ML-KEM-1024 (3.5 or later is needed)")
        }
        defer { EVP_PKEY_CTX_free(ctx) }
        var made: OpaquePointer?
        guard EVP_PKEY_keygen_init(ctx) == 1, EVP_PKEY_generate(ctx, &made) == 1, let k = made, let raw = rawPublic(k, publicKeyBytes) else {
            if let made { EVP_PKEY_free(made) }
            ERR_clear_error()
            throw CryptoFailure("an ML-KEM-1024 key could not be made")
        }
        pkey = k
        pub = raw
    }

    /// The key of a key file: PEM, PKCS#8, not encrypted (the form `openssl genpkey -algorithm ML-KEM-1024` writes,
    /// and write(pemFile:) below). A file that holds another kind of key is refused, never taken silently.
    public init(pemFile path: String) throws {
        guard let bio = BIO_new_file(path, "r") else {
            ERR_clear_error()
            throw CryptoFailure("the key file \(path) cannot be read")
        }
        defer { BIO_free(bio) }
        guard let k = PEM_read_bio_PrivateKey(bio, nil, nil, nil) else {
            ERR_clear_error()
            throw CryptoFailure("the key file \(path) holds no private key in PEM (PKCS#8, not encrypted)")
        }
        guard EVP_PKEY_is_a(k, "ML-KEM-1024") == 1, let raw = rawPublic(k, publicKeyBytes) else {
            EVP_PKEY_free(k)
            ERR_clear_error()
            throw CryptoFailure("the identity key is not an ML-KEM-1024 key")
        }
        pkey = k
        pub = raw
    }

    /// An OpenSSL key object that is an ML-KEM-1024 key pair; this object owns it from here on. (How the TEST ONLY
    /// keys from fixed seeds come in: testing/TempusClientTesting.)
    package init(pkey k: OpaquePointer) throws {
        guard EVP_PKEY_is_a(k, "ML-KEM-1024") == 1, let raw = rawPublic(k, publicKeyBytes) else {
            EVP_PKEY_free(k)
            ERR_clear_error()
            throw CryptoFailure("the identity key is not an ML-KEM-1024 key")
        }
        pkey = k
        pub = raw
    }

    deinit { EVP_PKEY_free(pkey) }

    /// The peer id of this key: the SHA-512 of its public key, 64 bytes.
    public var peerId: Bytes { sha512(pub) }

    /// Writes the key as a key file (PEM, PKCS#8, not encrypted), readable by its owner only (mode 0600).
    public func write(pemFile path: String) throws {
        guard let bio = BIO_new(BIO_s_mem()) else { throw CryptoFailure("no memory") }
        defer { BIO_free(bio) }
        guard PEM_write_bio_PrivateKey(bio, pkey, nil, nil, 0, nil, nil) == 1 else {
            ERR_clear_error()
            throw CryptoFailure("the key could not be written as PEM")
        }
        var pem = Bytes()
        var buf = Bytes(repeating: 0, count: 4096)
        while true {
            let n = BIO_read(bio, &buf, Int32(buf.count))
            if n <= 0 { break }
            pem += buf[..<Int(n)]
        }
        let fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0o600)
        guard fd >= 0 else { throw CryptoFailure("the key file \(path) cannot be written") }
        defer { close(fd) }
        guard fchmod(fd, 0o600) == 0, pem.withUnsafeBytes({ Darwin.write(fd, $0.baseAddress, $0.count) }) == pem.count else {
            throw CryptoFailure("the key file \(path) cannot be written")
        }
    }

    /// The shared secret of a ciphertext made for this key (32 bytes). A ciphertext of another length is refused;
    /// one of the right length that was not made for this key gives a secret nobody else has (FIPS 203), so what
    /// follows it does not open.
    package func decapsulate(_ ct: Bytes) throws -> Bytes {
        guard ct.count == ciphertextBytes, let ctx = EVP_PKEY_CTX_new_from_pkey(nil, pkey, nil) else {
            throw SessionFailure.failed("a ciphertext was not accepted")
        }
        defer { EVP_PKEY_CTX_free(ctx) }
        var secret = Bytes(repeating: 0, count: 32)
        var n = 32
        guard EVP_PKEY_decapsulate_init(ctx, nil) == 1, EVP_PKEY_decapsulate(ctx, &secret, &n, ct, ct.count) == 1, n == 32 else {
            ERR_clear_error()
            throw SessionFailure.failed("a ciphertext was not accepted")
        }
        return secret
    }
}

/// A ciphertext (1568 bytes) and the shared secret (32 bytes) for the holder of the ML-KEM-1024 public key `pub`.
package func encapsulate(to pub: Bytes) throws -> (ct: Bytes, secret: Bytes) {
    guard pub.count == publicKeyBytes, let k = EVP_PKEY_new_raw_public_key_ex(nil, "ML-KEM-1024", nil, pub, pub.count) else {
        ERR_clear_error()
        throw SessionFailure.failed("not an ML-KEM-1024 encapsulation key")
    }
    defer { EVP_PKEY_free(k) }
    guard let ctx = EVP_PKEY_CTX_new_from_pkey(nil, k, nil) else { throw SessionFailure.failed("not an ML-KEM-1024 encapsulation key") }
    defer { EVP_PKEY_CTX_free(ctx) }
    var ct = Bytes(repeating: 0, count: ciphertextBytes), secret = Bytes(repeating: 0, count: 32)
    var cn = ct.count, sn = secret.count
    guard EVP_PKEY_encapsulate_init(ctx, nil) == 1, EVP_PKEY_encapsulate(ctx, &ct, &cn, &secret, &sn) == 1,
          cn == ciphertextBytes, sn == 32 else {
        ERR_clear_error()
        throw SessionFailure.failed("not an ML-KEM-1024 encapsulation key")
    }
    return (ct, secret)
}

/// True when `sig` is the ML-DSA-87 signature of `message` under the raw public key `pub` (2592 bytes), made with the
/// context string `context` (FIPS 204). A signature made with another context, or with none, does not verify.
public func mldsa87Verify(pub: Bytes, message: Bytes, sig: Bytes, context: Bytes) -> Bool {
    guard pub.count == producerKeyBytes, sig.count == signatureBytes,
          let k = EVP_PKEY_new_raw_public_key_ex(nil, "ML-DSA-87", nil, pub, pub.count) else {
        ERR_clear_error()
        return false
    }
    defer { EVP_PKEY_free(k) }
    guard let ctx = EVP_MD_CTX_new() else { return false }
    defer { EVP_MD_CTX_free(ctx) }
    var ctxBytes = context.isEmpty ? [0] : context
    // an OSSL_PARAM keeps the pointer to its name: the name must live as long as the parameter is used
    let ok = "context-string".withCString { name in
        ctxBytes.withUnsafeMutableBytes { c -> Bool in
            var params = [OSSL_PARAM_construct_octet_string(name, c.baseAddress, context.count), OSSL_PARAM_construct_end()]
            guard EVP_DigestVerifyInit_ex(ctx, nil, nil, nil, nil, k, &params) == 1 else { return false }
            let m = message.isEmpty ? [0] : message
            return EVP_DigestVerify(ctx, sig, sig.count, m, message.count) == 1
        }
    }
    ERR_clear_error()
    return ok
}

/// AES-256-GCM with a 12-byte nonce and a 16-byte tag, for one key.
package struct AESGCM: Sendable {
    let key: Bytes

    package init(key: Bytes) {
        precondition(key.count == 32, "an AES-256 key is 32 bytes")
        self.key = key
    }

    /// The ciphertext followed by the tag.
    package func seal(nonce: Bytes, _ plaintext: Bytes, ad: Bytes) throws -> Bytes {
        guard nonce.count == 12, let ctx = EVP_CIPHER_CTX_new() else { throw SessionFailure.failed("the cipher could not be used") }
        defer { EVP_CIPHER_CTX_free(ctx) }
        var out = Bytes(repeating: 0, count: plaintext.count + 16)
        var n: Int32 = 0, total = 0
        guard EVP_EncryptInit_ex(ctx, EVP_aes_256_gcm(), nil, key, nonce) == 1 else { throw SessionFailure.failed("the cipher could not be used") }
        if !ad.isEmpty {
            guard EVP_EncryptUpdate(ctx, nil, &n, ad, Int32(ad.count)) == 1 else { throw SessionFailure.failed("the cipher could not be used") }
        }
        if !plaintext.isEmpty {
            guard EVP_EncryptUpdate(ctx, &out, &n, plaintext, Int32(plaintext.count)) == 1 else { throw SessionFailure.failed("the cipher could not be used") }
            total = Int(n)
        }
        let ok = out.withUnsafeMutableBufferPointer { buf -> Bool in
            guard EVP_EncryptFinal_ex(ctx, buf.baseAddress! + total, &n) == 1 else { return false }
            total += Int(n)
            return total == plaintext.count && EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_AEAD_GET_TAG, 16, buf.baseAddress! + total) == 1
        }
        guard ok else {
            ERR_clear_error()
            throw SessionFailure.failed("the cipher could not be used")
        }
        return out
    }

    /// The plaintext, or nil when the tag does not verify (a changed message, another key, another nonce, other
    /// associated data).
    package func open(nonce: Bytes, _ sealed: Bytes, ad: Bytes) -> Bytes? {
        guard nonce.count == 12, sealed.count >= 16, let ctx = EVP_CIPHER_CTX_new() else { return nil }
        defer { EVP_CIPHER_CTX_free(ctx) }
        let size = sealed.count - 16
        var out = Bytes(repeating: 0, count: max(size, 1))
        var n: Int32 = 0
        guard EVP_DecryptInit_ex(ctx, EVP_aes_256_gcm(), nil, key, nonce) == 1 else { return nil }
        if !ad.isEmpty {
            guard EVP_DecryptUpdate(ctx, nil, &n, ad, Int32(ad.count)) == 1 else { return nil }
        }
        var total = 0
        if size > 0 {
            guard EVP_DecryptUpdate(ctx, &out, &n, sealed, Int32(size)) == 1 else { return nil }
            total = Int(n)
        }
        var tag = Bytes(sealed[size...])
        let ok = out.withUnsafeMutableBufferPointer { buf -> Bool in
            guard EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_AEAD_SET_TAG, 16, &tag) == 1 else { return false }
            return EVP_DecryptFinal_ex(ctx, buf.baseAddress! + total, &n) == 1
        }
        ERR_clear_error()
        guard ok, total + Int(n) == size else { return nil }
        return Bytes(out[..<size])
    }
}
