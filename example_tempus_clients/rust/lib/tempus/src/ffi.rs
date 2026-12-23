//! Declarations of the functions of the installed OpenSSL (libcrypto, version 4.1.0 on the machine this was written
//! on) that the extension calls. Declarations only: there is no C code in this crate. Every call of these functions is
//! in `crypto.rs`, inside a safe function or a safe type that owns the pointer and frees it.
//!
//! tempus/2 needs no TLS, so libssl is not linked: ML-KEM-1024, ML-DSA-87 verification, SHA-512, HMAC and AES-256-GCM
//! are all in libcrypto.
#![allow(non_camel_case_types, non_snake_case)]

use std::os::raw::{c_char, c_int, c_long, c_uchar, c_uint, c_void};

macro_rules! opaque {
    ($($name:ident),*) => { $( #[repr(C)] pub struct $name { _private: [u8; 0] } )* };
}
opaque!(EVP_PKEY, EVP_PKEY_CTX, EVP_MD, EVP_MD_CTX, EVP_CIPHER, EVP_CIPHER_CTX, ENGINE, OSSL_LIB_CTX);

/// An OSSL_PARAM (include/openssl/core.h): one named value given to an operation. An array of them ends with an
/// entry whose key is null.
#[repr(C)]
pub struct OSSL_PARAM {
    pub key: *const c_char,
    pub data_type: c_uint,
    pub data: *mut c_void,
    pub data_size: usize,
    pub return_size: usize,
}

/// OSSL_PARAM_OCTET_STRING of include/openssl/core.h.
pub const OSSL_PARAM_OCTET_STRING: c_uint = 5;
/// EVP_CTRL_AEAD_SET_IVLEN, EVP_CTRL_AEAD_GET_TAG and EVP_CTRL_AEAD_SET_TAG of include/openssl/evp.h.
pub const EVP_CTRL_AEAD_SET_IVLEN: c_int = 0x9;
pub const EVP_CTRL_AEAD_GET_TAG: c_int = 0x10;
pub const EVP_CTRL_AEAD_SET_TAG: c_int = 0x11;

#[link(name = "crypto")]
extern "C" {
    pub fn EVP_sha512() -> *const EVP_MD;
    pub fn EVP_Digest(data: *const c_void, count: usize, md: *mut c_uchar, size: *mut c_uint, kind: *const EVP_MD,
                      engine: *mut ENGINE) -> c_int;
    pub fn HMAC(kind: *const EVP_MD, key: *const c_void, key_len: c_int, data: *const c_uchar, data_len: usize, md: *mut c_uchar,
                md_len: *mut c_uint) -> *mut c_uchar;
    pub fn RAND_bytes(buf: *mut c_uchar, num: c_int) -> c_int;
    pub fn ERR_clear_error();

    // keys: ML-KEM-1024 (the identity) and ML-DSA-87 (the producer's public key)
    pub fn EVP_PKEY_Q_keygen(lib: *mut OSSL_LIB_CTX, propq: *const c_char, kind: *const c_char, ...) -> *mut EVP_PKEY;
    pub fn EVP_PKEY_new_raw_public_key_ex(lib: *mut OSSL_LIB_CTX, name: *const c_char, propq: *const c_char, key: *const c_uchar,
                                          len: usize) -> *mut EVP_PKEY;
    pub fn EVP_PKEY_get_raw_public_key(key: *const EVP_PKEY, out: *mut c_uchar, len: *mut usize) -> c_int;
    pub fn EVP_PKEY_is_a(key: *const EVP_PKEY, name: *const c_char) -> c_int;
    pub fn EVP_PKEY_free(key: *mut EVP_PKEY);
    pub fn d2i_AutoPrivateKey(out: *mut *mut EVP_PKEY, input: *mut *const c_uchar, len: c_long) -> *mut EVP_PKEY;
    pub fn i2d_PrivateKey(key: *const EVP_PKEY, out: *mut *mut c_uchar) -> c_int;

    // encapsulation and decapsulation
    pub fn EVP_PKEY_CTX_new_from_pkey(lib: *mut OSSL_LIB_CTX, key: *mut EVP_PKEY, propq: *const c_char) -> *mut EVP_PKEY_CTX;
    pub fn EVP_PKEY_CTX_free(ctx: *mut EVP_PKEY_CTX);
    pub fn EVP_PKEY_encapsulate_init(ctx: *mut EVP_PKEY_CTX, params: *const OSSL_PARAM) -> c_int;
    pub fn EVP_PKEY_encapsulate(ctx: *mut EVP_PKEY_CTX, ct: *mut c_uchar, ct_len: *mut usize, secret: *mut c_uchar,
                                secret_len: *mut usize) -> c_int;
    pub fn EVP_PKEY_decapsulate_init(ctx: *mut EVP_PKEY_CTX, params: *const OSSL_PARAM) -> c_int;
    pub fn EVP_PKEY_decapsulate(ctx: *mut EVP_PKEY_CTX, secret: *mut c_uchar, secret_len: *mut usize, ct: *const c_uchar,
                                ct_len: usize) -> c_int;

    // ML-DSA-87 verification with a context string
    pub fn EVP_MD_CTX_new() -> *mut EVP_MD_CTX;
    pub fn EVP_MD_CTX_free(ctx: *mut EVP_MD_CTX);
    pub fn EVP_DigestVerifyInit_ex(ctx: *mut EVP_MD_CTX, pctx: *mut *mut EVP_PKEY_CTX, md: *const c_char, lib: *mut OSSL_LIB_CTX,
                                   props: *const c_char, key: *mut EVP_PKEY, params: *const OSSL_PARAM) -> c_int;
    pub fn EVP_DigestVerify(ctx: *mut EVP_MD_CTX, sig: *const c_uchar, siglen: usize, tbs: *const c_uchar, tbslen: usize) -> c_int;

    // AES-256-GCM
    pub fn EVP_aes_256_gcm() -> *const EVP_CIPHER;
    pub fn EVP_CIPHER_CTX_new() -> *mut EVP_CIPHER_CTX;
    pub fn EVP_CIPHER_CTX_free(ctx: *mut EVP_CIPHER_CTX);
    pub fn EVP_CIPHER_CTX_ctrl(ctx: *mut EVP_CIPHER_CTX, kind: c_int, arg: c_int, ptr: *mut c_void) -> c_int;
    pub fn EVP_EncryptInit_ex(ctx: *mut EVP_CIPHER_CTX, cipher: *const EVP_CIPHER, engine: *mut ENGINE, key: *const c_uchar,
                              iv: *const c_uchar) -> c_int;
    pub fn EVP_EncryptUpdate(ctx: *mut EVP_CIPHER_CTX, out: *mut c_uchar, out_len: *mut c_int, input: *const c_uchar, in_len: c_int) -> c_int;
    pub fn EVP_EncryptFinal_ex(ctx: *mut EVP_CIPHER_CTX, out: *mut c_uchar, out_len: *mut c_int) -> c_int;
    pub fn EVP_DecryptInit_ex(ctx: *mut EVP_CIPHER_CTX, cipher: *const EVP_CIPHER, engine: *mut ENGINE, key: *const c_uchar,
                              iv: *const c_uchar) -> c_int;
    pub fn EVP_DecryptUpdate(ctx: *mut EVP_CIPHER_CTX, out: *mut c_uchar, out_len: *mut c_int, input: *const c_uchar, in_len: c_int) -> c_int;
    pub fn EVP_DecryptFinal_ex(ctx: *mut EVP_CIPHER_CTX, out: *mut c_uchar, out_len: *mut c_int) -> c_int;
}
