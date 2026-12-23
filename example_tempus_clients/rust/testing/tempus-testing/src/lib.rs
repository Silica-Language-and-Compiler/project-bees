//! TEST ONLY: keys, tokens and identities from fixed seeds that are written in this repository. Anyone can reproduce
//! them. They exist so that the unit tests and the trials can be repeated; an extension never makes or signs a token
//! (the producer does), and never takes its key from a fixed seed.
//!
//! The seeds are those of the Python test support (example_tempus_clients/python/testing/bees_tempus_testing.py): an
//! identity key is the ML-KEM-1024 key of the 64 bytes first, first+1, ... (seed_of), and a producer key is the
//! ML-DSA-87 key of the 32 bytes first, first+1, ... (fixture_key); fixture_key(0) is the test producer. The keys are
//! the same keys in both languages. A token is NOT the same bytes on every run: ML-DSA signs with fresh randomness
//! (the hedged form of FIPS 204), so what a trial records must not hold a token's signature.
//!
//! Signing is here and not in the library: the library verifies a token and never makes one. This crate therefore
//! declares the few OpenSSL functions that signing needs (libcrypto, found by the library crate's build script).
use std::os::raw::{c_char, c_int, c_long, c_uchar, c_uint, c_void};
use std::ptr;
use std::sync::Arc;
use tempus::admission::{Identity, TOKEN_CONTEXT};
use tempus::crypto::{pem_text, KemKey};
use tempus::frames::token_payload;
use tempus::Fault;

pub mod sources;

#[repr(C)]
struct Param {
    key: *const c_char,
    data_type: c_uint,
    data: *mut c_void,
    data_size: usize,
    return_size: usize,
}

#[link(name = "crypto")]
extern "C" {
    fn d2i_AutoPrivateKey(out: *mut *mut c_void, input: *mut *const c_uchar, len: c_long) -> *mut c_void;
    fn EVP_PKEY_get_raw_public_key(key: *const c_void, out: *mut c_uchar, len: *mut usize) -> c_int;
    fn EVP_PKEY_free(key: *mut c_void);
    fn EVP_MD_CTX_new() -> *mut c_void;
    fn EVP_MD_CTX_free(ctx: *mut c_void);
    fn EVP_DigestSignInit_ex(ctx: *mut c_void, pctx: *mut *mut c_void, md: *const c_char, lib: *mut c_void, props: *const c_char,
                             key: *mut c_void, params: *const Param) -> c_int;
    fn EVP_DigestSign(ctx: *mut c_void, sig: *mut c_uchar, siglen: *mut usize, tbs: *const c_uchar, tbslen: usize) -> c_int;
    fn ERR_clear_error();
}

const DSA_PUBLIC_BYTES: usize = 2592;
const DSA_SIGNATURE_BYTES: usize = 4627;

/// TEST ONLY: the 64 bytes first, first+1, ... (modulo 256): the seed of an identity key that belongs to nobody.
pub fn seed_of(first: u8) -> Vec<u8> {
    (0..64u8).map(|i| first.wrapping_add(i)).collect()
}

/// TEST ONLY: the PKCS#8 PEM text of the ML-KEM-1024 key whose seed (FIPS 203's d and z) these 64 bytes are: the
/// "seed only" form of a private key, which OpenSSL reads. The key is the one the Python test support makes from the
/// same seed (MLKEM1024PrivateKey.from_seed_bytes).
pub fn kem_pem_of_seed(seed: &[u8]) -> String {
    assert!(seed.len() == 64, "an ML-KEM-1024 seed is 64 bytes");
    // PrivateKeyInfo { version 0, algorithm id-alg-ml-kem-1024 (2.16.840.1.101.3.4.4.3), privateKey [0] seed }
    let mut der = vec![0x30, 0x54, 0x02, 0x01, 0x00, 0x30, 0x0b, 0x06, 0x09, 0x60, 0x86, 0x48, 0x01, 0x65, 0x03, 0x04, 0x04, 0x03, 0x04, 0x42, 0x80, 0x40];
    der.extend_from_slice(seed);
    pem_text(&der, "PRIVATE KEY")
}

/// TEST ONLY: the identity key of seed_of(first).
pub fn fixture_kem(first: u8) -> KemKey {
    KemKey::from_pkcs8_pem(&kem_pem_of_seed(&seed_of(first))).expect("a 64-byte seed makes an ML-KEM-1024 key")
}

/// TEST ONLY: a producer: an ML-DSA-87 private key, which signs tokens. No application holds one.
pub struct Producer {
    key: *mut c_void,
    public: Vec<u8>,
}

// SAFETY: the key is only read after it is made, and each signature has a context of its own.
unsafe impl Send for Producer {}
unsafe impl Sync for Producer {}

impl Producer {
    /// The ML-DSA-87 key of a 32-byte seed (FIPS 204's xi).
    pub fn from_seed(seed: &[u8]) -> Result<Producer, Fault> {
        if seed.len() != 32 {
            return Err(Fault::new("an ML-DSA-87 seed is 32 bytes"));
        }
        // PrivateKeyInfo { version 0, algorithm id-ml-dsa-87 (2.16.840.1.101.3.4.3.19), privateKey [0] seed }
        let mut der = vec![0x30, 0x34, 0x02, 0x01, 0x00, 0x30, 0x0b, 0x06, 0x09, 0x60, 0x86, 0x48, 0x01, 0x65, 0x03, 0x04, 0x03, 0x13, 0x04, 0x22, 0x80, 0x20];
        der.extend_from_slice(seed);
        let mut p = der.as_ptr();
        // SAFETY: `p` points at `der.len()` readable bytes; the result is a new key, owned by the Producer, or null.
        let key = unsafe { d2i_AutoPrivateKey(ptr::null_mut(), &mut p, der.len() as c_long) };
        if key.is_null() {
            // SAFETY: clears this thread's error queue.
            unsafe { ERR_clear_error() };
            return Err(Fault::new("the ML-DSA-87 key could not be made (OpenSSL 3.5 or later has the algorithm)"));
        }
        let mut made = Producer { key, public: vec![0u8; DSA_PUBLIC_BYTES] };
        let mut n = DSA_PUBLIC_BYTES;
        // SAFETY: the key is live; `public` has the 2592 bytes `n` says.
        if unsafe { EVP_PKEY_get_raw_public_key(key, made.public.as_mut_ptr(), &mut n) } != 1 || n != DSA_PUBLIC_BYTES {
            return Err(Fault::new("the key is not an ML-DSA-87 key"));
        }
        made.public.truncate(n);
        Ok(made)
    }

    /// The 2592 raw bytes of the public key: what a verifier and a node's configuration hold.
    pub fn public(&self) -> &[u8] {
        &self.public
    }

    /// The ML-DSA-87 signature of a message with a context string: 4627 bytes, different on every call.
    pub fn sign(&self, message: &[u8], context: &[u8]) -> Result<Vec<u8>, Fault> {
        let failed = || Fault::new("the signature could not be made");
        let params = [
            Param { key: c"context-string".as_ptr(), data_type: 5, data: context.as_ptr() as *mut c_void, data_size: context.len(), return_size: usize::MAX },
            Param { key: ptr::null(), data_type: 0, data: ptr::null_mut(), data_size: 0, return_size: 0 },
        ];
        // SAFETY: returns a new context or null; freed below.
        let ctx = unsafe { EVP_MD_CTX_new() };
        if ctx.is_null() {
            return Err(failed());
        }
        let mut sig = vec![0u8; DSA_SIGNATURE_BYTES];
        let mut n = DSA_SIGNATURE_BYTES;
        // SAFETY: the context and the key are live; `params` ends with the null entry; `sig` has the 4627 bytes `n` says.
        let ok = unsafe {
            EVP_DigestSignInit_ex(ctx, ptr::null_mut(), ptr::null(), ptr::null_mut(), ptr::null(), self.key, params.as_ptr()) == 1
                && EVP_DigestSign(ctx, sig.as_mut_ptr(), &mut n, message.as_ptr(), message.len()) == 1
        };
        // SAFETY: `ctx` came from EVP_MD_CTX_new and is freed once.
        unsafe {
            EVP_MD_CTX_free(ctx);
            ERR_clear_error();
        }
        if !ok || n != DSA_SIGNATURE_BYTES {
            return Err(failed());
        }
        Ok(sig)
    }
}

impl Drop for Producer {
    fn drop(&mut self) {
        // SAFETY: the pointer came from d2i_AutoPrivateKey and is freed once.
        unsafe { EVP_PKEY_free(self.key) }
    }
}

/// TEST ONLY: the producer key whose seed is the 32 bytes first, first+1, ... (a producer that belongs to nobody).
/// fixture_key(0) is the test producer.
pub fn fixture_key(first: u8) -> Producer {
    let seed: Vec<u8> = (0..32u8).map(|i| first.wrapping_add(i)).collect();
    Producer::from_seed(&seed).expect("a 32-byte seed makes an ML-DSA-87 key")
}

/// TEST ONLY: a token signed with a producer's private key: the 4627-byte signature over the payload bytes, made with
/// the context string "tempus/2 token", and then the payload.
pub fn make_test_token(producer: &Producer, kid: &str, sub: &[u8], typ: &str, nbf: i64, exp: i64) -> Result<Vec<u8>, Fault> {
    let payload = token_payload(kid.as_bytes(), sub, typ, nbf, exp)?;
    let mut token = producer.sign(&payload, TOKEN_CONTEXT)?;
    token.extend_from_slice(&payload);
    Ok(token)
}

/// TEST ONLY: the identity of seed_of(first) with a token signed by `producer`, or by the test producer (seed 00..1f)
/// when None.
pub fn fixture_identity(first: u8, typ: &str, nbf: i64, exp: i64, addr: Option<&str>, kid: &str, producer: Option<&Producer>) -> Result<Identity, Fault> {
    let key = fixture_kem(first);
    let own;
    let producer = match producer {
        Some(p) => p,
        None => {
            own = fixture_key(0);
            &own
        }
    };
    let token = make_test_token(producer, kid, key.public(), typ, nbf, exp)?;
    Ok(Identity::new(Arc::new(key), token, addr.map(|s| s.to_string())))
}
