// TEST ONLY: keys, tokens and identities from fixed seeds that are written in this repository. Anyone can reproduce
// them. They exist so that the unit tests and the trials can be repeated; a client never makes or signs a token (the
// producer does), and never takes its key from a fixed seed. This file is a module of its own, TempusClientTesting, so
// that the libraries (lib/TempusClient, lib/TempusNode) hold nothing of it.
// The seeds and the keys they give are those of the Python test support
// (example_tempus_clients/python/testing/bees_tempus_testing.py: seed_of, fixture_key, fixture_identity), so that a
// trial's Python peer and a Swift peer made from the same number are the same peer.
// A token is not the same bytes on every run: ML-DSA signs with fresh randomness (the hedged form of FIPS 204).
import COpenSSL
import TempusClient

/// TEST ONLY: the 64 bytes first, first+1, ... (modulo 256): the seed of an ML-KEM-1024 identity key that belongs
/// to nobody.
public func fixtureSeed(_ first: UInt8) -> Bytes { (0..<64).map { first &+ UInt8($0) } }

/// A key pair of `algorithm` made from a seed (FIPS 203's 64-byte d||z for ML-KEM, FIPS 204's 32-byte xi for ML-DSA).
private func keyFromSeed(_ algorithm: String, _ seed: Bytes) throws -> OpaquePointer {
    guard let ctx = EVP_PKEY_CTX_new_from_name(nil, algorithm, nil) else { throw Unencodable("this OpenSSL has no \(algorithm)") }
    defer { EVP_PKEY_CTX_free(ctx) }
    var bytes = seed
    var made: OpaquePointer?
    // an OSSL_PARAM keeps the pointer to its name: the name must live as long as the parameter is used
    let ok = "seed".withCString { name in
        bytes.withUnsafeMutableBytes { s -> Bool in
            var params = [OSSL_PARAM_construct_octet_string(name, s.baseAddress, s.count), OSSL_PARAM_construct_end()]
            // 0x87 is EVP_PKEY_KEYPAIR (a macro Swift does not import): the key parameters, the public and the private key
            return EVP_PKEY_fromdata_init(ctx) == 1 && EVP_PKEY_fromdata(ctx, &made, 0x87, &params) == 1
        }
    }
    guard ok, let k = made else {
        ERR_clear_error()
        throw Unencodable("no \(algorithm) key could be made from the seed")
    }
    return k
}

/// TEST ONLY: the ML-KEM-1024 identity key of a 64-byte seed.
public func fixtureIdentityKey(seed: Bytes) throws -> IdentityKey {
    guard seed.count == 64 else { throw Unencodable("an ML-KEM-1024 seed is 64 bytes") }
    return try IdentityKey(pkey: try keyFromSeed("ML-KEM-1024", seed))
}

/// TEST ONLY: a producer's ML-DSA-87 key, from a 32-byte seed. It signs tokens; no library target can.
public final class ProducerKey: @unchecked Sendable {
    private let pkey: OpaquePointer
    /// The public key, 2592 raw bytes: what a Verifier and a node's configuration take.
    public let pub: Bytes

    public init(seed: Bytes) throws {
        guard seed.count == 32 else { throw Unencodable("an ML-DSA-87 seed is 32 bytes") }
        pkey = try keyFromSeed("ML-DSA-87", seed)
        var raw = Bytes(repeating: 0, count: producerKeyBytes)
        var n = raw.count
        guard EVP_PKEY_get_raw_public_key(pkey, &raw, &n) == 1, n == producerKeyBytes else {
            EVP_PKEY_free(pkey)
            throw Unencodable("the producer's public key could not be read")
        }
        pub = raw
    }

    deinit { EVP_PKEY_free(pkey) }

    /// The ML-DSA-87 signature of a message, 4627 bytes, made with the context string `context` (nil: with none).
    public func sign(_ message: Bytes, context: Bytes? = tokenContext) throws -> Bytes {
        guard let ctx = EVP_MD_CTX_new() else { throw Unencodable("no digest context") }
        defer { EVP_MD_CTX_free(ctx) }
        var sig = Bytes(repeating: 0, count: signatureBytes)
        var n = sig.count
        var c = context ?? []
        if c.isEmpty { c = [0] }
        let ok = "context-string".withCString { name in
            c.withUnsafeMutableBytes { cb -> Bool in
                var params = [OSSL_PARAM_construct_octet_string(name, cb.baseAddress, context?.count ?? 0), OSSL_PARAM_construct_end()]
                let initialised = context == nil ? EVP_DigestSignInit_ex(ctx, nil, nil, nil, nil, pkey, nil)
                                                 : EVP_DigestSignInit_ex(ctx, nil, nil, nil, nil, pkey, &params)
                let m = message.isEmpty ? [0] : message
                return initialised == 1 && EVP_DigestSign(ctx, &sig, &n, m, message.count) == 1
            }
        }
        guard ok, n == signatureBytes else {
            ERR_clear_error()
            throw Unencodable("the signature could not be made")
        }
        return sig
    }
}

/// TEST ONLY: the ML-DSA-87 key whose seed is the 32 bytes first, first+1, ... (a producer key that belongs to
/// nobody). fixtureProducer(0) is the test producer.
public func fixtureProducer(_ first: UInt8 = 0) throws -> ProducerKey {
    try ProducerKey(seed: (0..<32).map { first &+ UInt8($0) })
}

/// TEST ONLY: the bytes a producer signs: the ETF map of the five fields, times in whole seconds.
public func tokenPayload(kid: Bytes, sub: Bytes, typ: String, nbf: Int64, exp: Int64) throws -> Bytes {
    try etfEncode(.map(["kid": .binary(kid), "sub": .binary(sub), "typ": .atom(typ), "nbf": .int(nbf), "exp": .int(exp)]))
}

/// TEST ONLY: a token signed with a producer's private key: the 4627-byte signature (with the context "tempus/2
/// token") and then the payload.
public func makeTestToken(producer: ProducerKey, kid: String, sub: Bytes, typ: String, nbf: Int64, exp: Int64) throws -> Bytes {
    let payload = try tokenPayload(kid: Array(kid.utf8), sub: sub, typ: typ, nbf: nbf, exp: exp)
    return try producer.sign(payload) + payload
}

/// TEST ONLY: the identity of fixtureSeed(first) with a token signed by the test producer (fixtureProducer(0)) unless
/// another `producer` is given. `sub` (default the identity's own key) makes a token for another key.
public func fixtureIdentity(_ first: UInt8, typ: String, nbf: Int64, exp: Int64, addr: String? = nil, kid: String = "k1",
                            producer: ProducerKey? = nil, sub: Bytes? = nil) throws -> Identity {
    let key = try fixtureIdentityKey(seed: fixtureSeed(first))
    let token = try makeTestToken(producer: try producer ?? fixtureProducer(0), kid: kid, sub: sub ?? key.pub,
                                  typ: typ, nbf: nbf, exp: exp)
    return Identity(key: key, token: token, addr: addr)
}
