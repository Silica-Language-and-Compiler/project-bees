//! ML-KEM-1024, ML-DSA-87 verification, SHA-512, HMAC with SHA-512, AES-256-GCM and random bytes, through the OpenSSL
//! installed on the machine (libcrypto). Every `unsafe` block here is one call, or one short run of calls, of the
//! functions declared in `ffi`, inside a function or a type that owns the pointer and frees it when it is dropped.
//!
//! No private key leaves this module as bytes except through `KemKey::to_pkcs8_pem`, which an application calls once,
//! to keep a key it made.
use crate::ffi;
use crate::Fault;
use std::ffi::CStr;
use std::os::raw::{c_int, c_long, c_uint, c_void};
use std::ptr;

/// The bytes of an ML-KEM-1024 public key (an encapsulation key), and of a ciphertext.
pub const KEM_PUBLIC_BYTES: usize = 1568;
pub const KEM_CIPHERTEXT_BYTES: usize = 1568;
/// The bytes of the secret an encapsulation gives both sides.
pub const KEM_SECRET_BYTES: usize = 32;
/// The bytes of an ML-DSA-87 public key and of a signature.
pub const DSA_PUBLIC_BYTES: usize = 2592;
pub const DSA_SIGNATURE_BYTES: usize = 4627;
/// The bytes of an AES-256-GCM key and of its authentication tag.
pub const AEAD_KEY_BYTES: usize = 32;
pub const AEAD_TAG_BYTES: usize = 16;

const ML_KEM: &CStr = c"ML-KEM-1024";
const ML_DSA: &CStr = c"ML-DSA-87";

/// The SHA-512 of some bytes: 64 bytes.
pub fn sha512(data: &[u8]) -> Vec<u8> {
    let mut out = vec![0u8; 64];
    let mut n: c_uint = 0;
    // SAFETY: `data` and `out` are live for the call; `out` has the 64 bytes SHA-512 writes.
    let ok = unsafe { ffi::EVP_Digest(data.as_ptr() as *const c_void, data.len(), out.as_mut_ptr(), &mut n, ffi::EVP_sha512(), ptr::null_mut()) };
    assert!(ok == 1 && n == 64, "SHA-512 failed");
    out
}

/// HMAC with SHA-512 (RFC 2104): 64 bytes.
pub fn hmac_sha512(key: &[u8], data: &[u8]) -> Vec<u8> {
    let mut out = vec![0u8; 64];
    let mut n: c_uint = 0;
    // SAFETY: `key`, `data` and `out` are live for the call, each given with its length; `out` has the 64 bytes
    // HMAC-SHA-512 writes.
    let p = unsafe { ffi::HMAC(ffi::EVP_sha512(), key.as_ptr() as *const c_void, key.len() as c_int, data.as_ptr(), data.len(), out.as_mut_ptr(), &mut n) };
    assert!(!p.is_null() && n == 64, "HMAC-SHA-512 failed");
    out
}

/// The identity of a public key: its SHA-512 (design section 4). A peer id is 64 bytes.
pub fn peer_id(public_key: &[u8]) -> Vec<u8> {
    sha512(public_key)
}

/// Bytes from the system's secure random source (through OpenSSL).
pub fn random_bytes(n: usize) -> Result<Vec<u8>, Fault> {
    let mut out = vec![0u8; n];
    // SAFETY: `out` has `n` bytes.
    if unsafe { ffi::RAND_bytes(out.as_mut_ptr(), n as c_int) } != 1 {
        return Err(Fault::new("no random bytes"));
    }
    Ok(out)
}

fn clear_errors() {
    // SAFETY: clears this thread's OpenSSL error queue; no pointer is involved.
    unsafe { ffi::ERR_clear_error() }
}

/// A key held by OpenSSL, freed when dropped.
struct Pkey(*mut ffi::EVP_PKEY);

impl Pkey {
    fn owned(p: *mut ffi::EVP_PKEY) -> Option<Pkey> {
        if p.is_null() {
            clear_errors();
            None
        } else {
            Some(Pkey(p))
        }
    }

    fn raw_public(&self, size: usize) -> Option<Vec<u8>> {
        let mut raw = vec![0u8; size];
        let mut n: usize = size;
        // SAFETY: the key is live; `raw` has `size` bytes and `n` says so.
        let ok = unsafe { ffi::EVP_PKEY_get_raw_public_key(self.0, raw.as_mut_ptr(), &mut n) };
        if ok == 1 && n == size {
            Some(raw)
        } else {
            clear_errors();
            None
        }
    }
}

impl Drop for Pkey {
    fn drop(&mut self) {
        // SAFETY: the pointer is one owned reference, freed once.
        unsafe { ffi::EVP_PKEY_free(self.0) }
    }
}

/// An operation context over a key, freed when dropped.
struct PkeyCtx(*mut ffi::EVP_PKEY_CTX);

impl PkeyCtx {
    fn new(key: &Pkey) -> Option<PkeyCtx> {
        // SAFETY: the key is live; the context takes its own reference to it.
        let p = unsafe { ffi::EVP_PKEY_CTX_new_from_pkey(ptr::null_mut(), key.0, ptr::null()) };
        if p.is_null() {
            clear_errors();
            None
        } else {
            Some(PkeyCtx(p))
        }
    }
}

impl Drop for PkeyCtx {
    fn drop(&mut self) {
        // SAFETY: the pointer came from EVP_PKEY_CTX_new_from_pkey and is freed once.
        unsafe { ffi::EVP_PKEY_CTX_free(self.0) }
    }
}

// ---------------------------------------------------------------- ML-KEM-1024
/// An ML-KEM-1024 private key (FIPS 203): a peer's TEMPUS identity. The key stays inside OpenSSL; this type gives its
/// public half and decapsulates. It is never logged and never sent.
pub struct KemKey {
    key: Pkey,
    public: Vec<u8>,
}

// SAFETY: an EVP_PKEY is reference counted and is only read after it is made; OpenSSL allows its use from several
// threads, each with an operation context of its own, which is how `decapsulate` uses it.
unsafe impl Send for KemKey {}
unsafe impl Sync for KemKey {}

impl KemKey {
    fn from_pkey(key: Pkey) -> Result<KemKey, Fault> {
        // SAFETY: the key is live and the name ends in a zero byte.
        if unsafe { ffi::EVP_PKEY_is_a(key.0, ML_KEM.as_ptr()) } != 1 {
            return Err(Fault::new("the key is not an ML-KEM-1024 key"));
        }
        let public = key.raw_public(KEM_PUBLIC_BYTES).ok_or_else(|| Fault::new("the ML-KEM-1024 public key could not be read"))?;
        Ok(KemKey { key, public })
    }

    /// A new key, from the system's secure random source.
    pub fn generate() -> Result<KemKey, Fault> {
        // SAFETY: the name ends in a zero byte; ML-KEM-1024 takes no further argument. The result is owned here.
        let key = Pkey::owned(unsafe { ffi::EVP_PKEY_Q_keygen(ptr::null_mut(), ptr::null(), ML_KEM.as_ptr()) })
            .ok_or_else(|| Fault::new("an ML-KEM-1024 key could not be made (OpenSSL 3.5 or later has the algorithm)"))?;
        KemKey::from_pkey(key)
    }

    /// The key of an unencrypted PKCS#8 PEM text ("-----BEGIN PRIVATE KEY-----"), as OpenSSL reads it: what
    /// `to_pkcs8_pem` writes, and what `openssl genpkey -algorithm ML-KEM-1024` and the Python extension write.
    pub fn from_pkcs8_pem(pem: &str) -> Result<KemKey, Fault> {
        let bad = || Fault::new("the text holds no unencrypted PKCS#8 private key in PEM");
        let der = pem_block(pem, "PRIVATE KEY").ok_or_else(bad)?;
        let mut p = der.as_ptr();
        // SAFETY: `p` points at `der.len()` readable bytes; d2i_AutoPrivateKey moves `p` past what it read and returns a
        // new key, owned here, or null.
        let key = Pkey::owned(unsafe { ffi::d2i_AutoPrivateKey(ptr::null_mut(), &mut p, der.len() as c_long) }).ok_or_else(bad)?;
        if p as usize != der.as_ptr() as usize + der.len() {
            return Err(bad());
        }
        KemKey::from_pkey(key)
    }

    /// The key as an unencrypted PKCS#8 PEM text: the private key itself. Write it only where the key is kept (a file
    /// that only its owner can read).
    pub fn to_pkcs8_pem(&self) -> Result<String, Fault> {
        let failed = || Fault::new("the key could not be written");
        // SAFETY: with a null output pointer i2d_PrivateKey only returns the length.
        let n = unsafe { ffi::i2d_PrivateKey(self.key.0, ptr::null_mut()) };
        if n <= 0 {
            clear_errors();
            return Err(failed());
        }
        let mut der = vec![0u8; n as usize];
        let mut p = der.as_mut_ptr();
        // SAFETY: `der` has the `n` bytes i2d_PrivateKey said it writes.
        if unsafe { ffi::i2d_PrivateKey(self.key.0, &mut p) } != n {
            clear_errors();
            return Err(failed());
        }
        Ok(pem_text(&der, "PRIVATE KEY"))
    }

    /// The 1568-byte public key (the encapsulation key): what a peer is known by. Its peer id is the SHA-512 of it.
    pub fn public(&self) -> &[u8] {
        &self.public
    }

    /// The 32-byte secret of a ciphertext made for this key; None when the ciphertext is not 1568 bytes or OpenSSL
    /// refuses it. (ML-KEM gives a secret for every well-formed ciphertext: one made for another key gives a secret
    /// that matches nothing, which the session then finds out.)
    pub fn decapsulate(&self, ciphertext: &[u8]) -> Option<Vec<u8>> {
        if ciphertext.len() != KEM_CIPHERTEXT_BYTES {
            return None;
        }
        let ctx = PkeyCtx::new(&self.key)?;
        let mut secret = vec![0u8; KEM_SECRET_BYTES];
        let mut n: usize = KEM_SECRET_BYTES;
        // SAFETY: the context is live; `secret` has 32 bytes and `n` says so; the ciphertext is given with its length.
        let ok = unsafe {
            ffi::EVP_PKEY_decapsulate_init(ctx.0, ptr::null()) == 1
                && ffi::EVP_PKEY_decapsulate(ctx.0, secret.as_mut_ptr(), &mut n, ciphertext.as_ptr(), ciphertext.len()) == 1
        };
        if ok && n == KEM_SECRET_BYTES {
            Some(secret)
        } else {
            clear_errors();
            None
        }
    }
}

/// Encapsulation to an ML-KEM-1024 public key: (the 1568-byte ciphertext, the 32-byte secret). None when the bytes
/// are not such a key.
pub fn kem_encapsulate(public_key: &[u8]) -> Option<(Vec<u8>, Vec<u8>)> {
    if public_key.len() != KEM_PUBLIC_BYTES {
        return None;
    }
    // SAFETY: the name ends in a zero byte; `public_key` is given with its length; the result is owned here.
    let key = Pkey::owned(unsafe { ffi::EVP_PKEY_new_raw_public_key_ex(ptr::null_mut(), ML_KEM.as_ptr(), ptr::null(), public_key.as_ptr(), public_key.len()) })?;
    let ctx = PkeyCtx::new(&key)?;
    let mut ct = vec![0u8; KEM_CIPHERTEXT_BYTES];
    let mut secret = vec![0u8; KEM_SECRET_BYTES];
    let (mut ct_len, mut secret_len) = (KEM_CIPHERTEXT_BYTES, KEM_SECRET_BYTES);
    // SAFETY: the context is live; each output has the bytes its length says.
    let ok = unsafe {
        ffi::EVP_PKEY_encapsulate_init(ctx.0, ptr::null()) == 1
            && ffi::EVP_PKEY_encapsulate(ctx.0, ct.as_mut_ptr(), &mut ct_len, secret.as_mut_ptr(), &mut secret_len) == 1
    };
    if ok && ct_len == KEM_CIPHERTEXT_BYTES && secret_len == KEM_SECRET_BYTES {
        Some((ct, secret))
    } else {
        clear_errors();
        None
    }
}

// ---------------------------------------------------------------- ML-DSA-87 (verification only)
/// An ML-DSA-87 public key (FIPS 204): the producer's. This extension verifies with it and never signs.
pub struct DsaPublicKey(Pkey);

// SAFETY: as for KemKey: the key is only read, and each verification has a context of its own.
unsafe impl Send for DsaPublicKey {}
unsafe impl Sync for DsaPublicKey {}

impl DsaPublicKey {
    /// The key of its 2592 raw bytes; None when the bytes are not such a key.
    pub fn from_bytes(public_key: &[u8]) -> Option<DsaPublicKey> {
        if public_key.len() != DSA_PUBLIC_BYTES {
            return None;
        }
        // SAFETY: the name ends in a zero byte; `public_key` is given with its length; the result is owned here.
        Pkey::owned(unsafe { ffi::EVP_PKEY_new_raw_public_key_ex(ptr::null_mut(), ML_DSA.as_ptr(), ptr::null(), public_key.as_ptr(), public_key.len()) })
            .map(DsaPublicKey)
    }

    /// True when `sig` is this key's signature of `message` made with the context string `context` (an input of
    /// ML-DSA's signing and verifying, FIPS 204; at most 255 bytes).
    pub fn verify(&self, message: &[u8], sig: &[u8], context: &[u8]) -> bool {
        if sig.len() != DSA_SIGNATURE_BYTES || context.len() > 255 {
            return false;
        }
        let params = [
            ffi::OSSL_PARAM { key: c"context-string".as_ptr(), data_type: ffi::OSSL_PARAM_OCTET_STRING, data: context.as_ptr() as *mut c_void,
                              data_size: context.len(), return_size: usize::MAX },
            ffi::OSSL_PARAM { key: ptr::null(), data_type: 0, data: ptr::null_mut(), data_size: 0, return_size: 0 },
        ];
        // SAFETY: EVP_MD_CTX_new returns a new context or null; it is freed below.
        let ctx = unsafe { ffi::EVP_MD_CTX_new() };
        if ctx.is_null() {
            return false;
        }
        // SAFETY: the context and the key are live; `params` ends with the null entry and OpenSSL only reads the
        // context string through it; the signature and the message are given with their lengths.
        let ok = unsafe {
            ffi::EVP_DigestVerifyInit_ex(ctx, ptr::null_mut(), ptr::null(), ptr::null_mut(), ptr::null(), self.0 .0, params.as_ptr()) == 1
                && ffi::EVP_DigestVerify(ctx, sig.as_ptr(), sig.len(), message.as_ptr(), message.len()) == 1
        };
        // SAFETY: `ctx` came from EVP_MD_CTX_new and is freed once.
        unsafe { ffi::EVP_MD_CTX_free(ctx) };
        clear_errors();
        ok
    }
}

/// True when `sig` is the ML-DSA-87 signature of `message` under the raw 2592-byte public key, with the context string.
pub fn mldsa87_verify(public_key: &[u8], message: &[u8], sig: &[u8], context: &[u8]) -> bool {
    DsaPublicKey::from_bytes(public_key).map(|k| k.verify(message, sig, context)).unwrap_or(false)
}

// ---------------------------------------------------------------- AES-256-GCM
struct CipherCtx(*mut ffi::EVP_CIPHER_CTX);

impl CipherCtx {
    fn new() -> Option<CipherCtx> {
        // SAFETY: returns a new context or null.
        let p = unsafe { ffi::EVP_CIPHER_CTX_new() };
        if p.is_null() { None } else { Some(CipherCtx(p)) }
    }
}

impl Drop for CipherCtx {
    fn drop(&mut self) {
        // SAFETY: the pointer came from EVP_CIPHER_CTX_new and is freed once.
        unsafe { ffi::EVP_CIPHER_CTX_free(self.0) }
    }
}

/// AES-256-GCM: the ciphertext of `plaintext` followed by the 16-byte tag. `key` is 32 bytes and `nonce` 12; `ad` is
/// authenticated and not encrypted. None when a length is wrong or OpenSSL fails.
pub fn aes256gcm_seal(key: &[u8], nonce: &[u8], ad: &[u8], plaintext: &[u8]) -> Option<Vec<u8>> {
    if key.len() != AEAD_KEY_BYTES || nonce.len() != 12 || plaintext.len() > c_int::MAX as usize || ad.len() > c_int::MAX as usize {
        return None;
    }
    let ctx = CipherCtx::new()?;
    let mut out = vec![0u8; plaintext.len() + AEAD_TAG_BYTES];
    let (mut n, mut last): (c_int, c_int) = (0, 0);
    // SAFETY: the context is live; the key has 32 bytes and the nonce the 12 that were set; `out` has room for the
    // ciphertext (GCM writes as many bytes as it reads) and for the 16-byte tag after it; with a null output
    // EVP_EncryptUpdate takes associated data.
    let ok = unsafe {
        ffi::EVP_EncryptInit_ex(ctx.0, ffi::EVP_aes_256_gcm(), ptr::null_mut(), ptr::null(), ptr::null()) == 1
            && ffi::EVP_CIPHER_CTX_ctrl(ctx.0, ffi::EVP_CTRL_AEAD_SET_IVLEN, 12, ptr::null_mut()) == 1
            && ffi::EVP_EncryptInit_ex(ctx.0, ptr::null(), ptr::null_mut(), key.as_ptr(), nonce.as_ptr()) == 1
            && (ad.is_empty() || ffi::EVP_EncryptUpdate(ctx.0, ptr::null_mut(), &mut n, ad.as_ptr(), ad.len() as c_int) == 1)
            && (plaintext.is_empty() || ffi::EVP_EncryptUpdate(ctx.0, out.as_mut_ptr(), &mut n, plaintext.as_ptr(), plaintext.len() as c_int) == 1)
            && ffi::EVP_EncryptFinal_ex(ctx.0, out.as_mut_ptr().add(plaintext.len()), &mut last) == 1
            && ffi::EVP_CIPHER_CTX_ctrl(ctx.0, ffi::EVP_CTRL_AEAD_GET_TAG, AEAD_TAG_BYTES as c_int, out.as_mut_ptr().add(plaintext.len()) as *mut c_void) == 1
    };
    if ok {
        Some(out)
    } else {
        clear_errors();
        None
    }
}

/// AES-256-GCM: the plaintext of `sealed` (ciphertext and tag). None when the tag does not verify: the bytes, the
/// key, the nonce or the associated data are not those of the sealing.
pub fn aes256gcm_open(key: &[u8], nonce: &[u8], ad: &[u8], sealed: &[u8]) -> Option<Vec<u8>> {
    if key.len() != AEAD_KEY_BYTES || nonce.len() != 12 || sealed.len() < AEAD_TAG_BYTES || sealed.len() > c_int::MAX as usize
        || ad.len() > c_int::MAX as usize {
        return None;
    }
    let (body, tag) = sealed.split_at(sealed.len() - AEAD_TAG_BYTES);
    let ctx = CipherCtx::new()?;
    let mut out = vec![0u8; body.len()];
    let mut scratch = [0u8; 16];
    let (mut n, mut last): (c_int, c_int) = (0, 0);
    // SAFETY: as in aes256gcm_seal; the tag is 16 bytes that OpenSSL copies; `scratch` takes what the last call writes
    // (nothing, for GCM).
    let ok = unsafe {
        ffi::EVP_DecryptInit_ex(ctx.0, ffi::EVP_aes_256_gcm(), ptr::null_mut(), ptr::null(), ptr::null()) == 1
            && ffi::EVP_CIPHER_CTX_ctrl(ctx.0, ffi::EVP_CTRL_AEAD_SET_IVLEN, 12, ptr::null_mut()) == 1
            && ffi::EVP_DecryptInit_ex(ctx.0, ptr::null(), ptr::null_mut(), key.as_ptr(), nonce.as_ptr()) == 1
            && (ad.is_empty() || ffi::EVP_DecryptUpdate(ctx.0, ptr::null_mut(), &mut n, ad.as_ptr(), ad.len() as c_int) == 1)
            && (body.is_empty() || ffi::EVP_DecryptUpdate(ctx.0, out.as_mut_ptr(), &mut n, body.as_ptr(), body.len() as c_int) == 1)
            && ffi::EVP_CIPHER_CTX_ctrl(ctx.0, ffi::EVP_CTRL_AEAD_SET_TAG, AEAD_TAG_BYTES as c_int, tag.as_ptr() as *mut c_void) == 1
            && ffi::EVP_DecryptFinal_ex(ctx.0, scratch.as_mut_ptr(), &mut last) == 1
    };
    if ok {
        Some(out)
    } else {
        clear_errors();
        None
    }
}

// ---------------------------------------------------------------- PEM and hex
const B64: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

fn base64_encode(data: &[u8]) -> String {
    let mut out = String::new();
    for chunk in data.chunks(3) {
        let a = chunk[0];
        let b = *chunk.get(1).unwrap_or(&0);
        let c = *chunk.get(2).unwrap_or(&0);
        out.push(B64[(a >> 2) as usize] as char);
        out.push(B64[(((a & 3) << 4) | (b >> 4)) as usize] as char);
        out.push(if chunk.len() > 1 { B64[(((b & 15) << 2) | (c >> 6)) as usize] as char } else { '=' });
        out.push(if chunk.len() > 2 { B64[(c & 63) as usize] as char } else { '=' });
    }
    out
}

fn base64_decode(text: &str) -> Option<Vec<u8>> {
    let mut out = Vec::new();
    let (mut acc, mut bits) = (0u32, 0u32);
    for ch in text.bytes() {
        if ch == b'=' {
            continue;
        }
        let v = B64.iter().position(|&x| x == ch)? as u32;
        acc = (acc << 6) | v;
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            out.push(((acc >> bits) & 0xFF) as u8);
        }
    }
    Some(out)
}

/// The bytes of the first PEM block with this label ("PRIVATE KEY") in a text.
pub fn pem_block(pem: &str, label: &str) -> Option<Vec<u8>> {
    let (begin, end) = (format!("-----BEGIN {}-----", label), format!("-----END {}-----", label));
    let lines: Vec<&str> = pem.lines().map(|l| l.trim_end_matches('\r')).collect();
    let a = lines.iter().position(|l| *l == begin)?;
    let b = a + lines[a..].iter().position(|l| *l == end)?;
    base64_decode(&lines[a + 1..b].concat())
}

/// Bytes as a PEM block with this label.
pub fn pem_text(der: &[u8], label: &str) -> String {
    let b64 = base64_encode(der);
    let mut out = format!("-----BEGIN {}-----\n", label);
    for chunk in b64.as_bytes().chunks(64) {
        out.push_str(std::str::from_utf8(chunk).unwrap_or(""));
        out.push('\n');
    }
    out + &format!("-----END {}-----\n", label)
}

pub fn hex(b: &[u8]) -> String {
    const DIGITS: &[u8; 16] = b"0123456789abcdef";
    let mut s = String::with_capacity(b.len() * 2);
    for x in b {
        s.push(DIGITS[(x >> 4) as usize] as char);
        s.push(DIGITS[(x & 15) as usize] as char);
    }
    s
}

pub fn unhex(s: &str) -> Option<Vec<u8>> {
    let u = s.as_bytes();
    if u.len() % 2 != 0 {
        return None;
    }
    let v = |c: u8| -> Option<u8> {
        match c {
            b'0'..=b'9' => Some(c - b'0'),
            b'a'..=b'f' => Some(c - b'a' + 10),
            b'A'..=b'F' => Some(c - b'A' + 10),
            _ => None,
        }
    };
    let mut out = Vec::with_capacity(u.len() / 2);
    for pair in u.chunks(2) {
        out.push((v(pair[0])? << 4) | v(pair[1])?);
    }
    Some(out)
}
