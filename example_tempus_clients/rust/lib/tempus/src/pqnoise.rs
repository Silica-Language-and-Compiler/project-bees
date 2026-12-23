//! The PQNoise session of tempus/2 (development-plan/semp-pqnoise.md sections 3.3, 12.5 and 14.12;
//! writing-a-tempus-client.md section 3):
//!
//! ```text
//!     Noise_pqIK_MLKEM1024_AESGCM_SHA512, prologue "tempus/2"
//!
//!     pqIK:   <- s
//!             -> skem, e, s      (+ payload: the initiator's producer token)
//!             <- ekem, skem      (+ payload: empty)
//! ```
//!
//! Written from the two documents the client's guide names, step by step as the Python extension's
//! bees_tempus_pqnoise.py does it, and from nothing of BEES's Silica sources:
//!   - The Noise Protocol Framework, revision 34: the SymmetricState and CipherState of section 5, AESGCM and SHA512 of
//!     section 12, Split.
//!   - Post Quantum Noise (Angel, Dowling, Huelsing, Schwabe, Weber, ACM CCS 2022): the pattern pqIK and the rules for
//!     the tokens e, s, ekem and skem.
//!
//! ML-KEM-1024, AES-256-GCM, SHA-512 and HMAC are OpenSSL's (`crypto`); the key derivation is Noise's HKDF, written
//! here over HMAC-SHA-512. The paper's SEEC step (mixing a long-term secret into the randomness of an encapsulation) is
//! a local hardening that changes nothing on the wire; this module does not do it and takes its randomness from
//! OpenSSL.
//!
//! THE WIRE. A link frame is a 2-byte length, most significant byte first, and that many bytes. Frame 1: message 1.
//! Frame 2: message 2. Then one sealed transport message in each frame; a transport message's plaintext is at most
//! 65519 bytes, and the plaintexts of one direction, in order, are one byte stream (TEMPUS's frames are cut from it).
//!
//! WHEN THE PEER IS KNOWN. The initiator: when message 2 has been read; only the holder of the key it dialed can have
//! written it. The responder: NOT when message 1 has been read. Message 1 carries the initiator's key, but anyone who
//! knows this peer's public key can write a message 1 that carries any key; only the holder of that key can seal a
//! transport message. So a responder must read the initiator's first transport message before it treats the key as
//! the peer's, and before it sends anything that matters: `Session::confirmed` says whether that has happened, and
//! `Session::confirm` (or the first `read`) does it.
//!
//! The connection is a `std::net::TcpStream` in blocking mode. One deadline bounds everything a session reads and
//! writes: before each operation the stream's timeout is set to what is left of it.
use crate::crypto::{aes256gcm_open, aes256gcm_seal, hmac_sha512, kem_encapsulate, sha512, KemKey, AEAD_KEY_BYTES, AEAD_TAG_BYTES,
                    KEM_CIPHERTEXT_BYTES, KEM_PUBLIC_BYTES};
use std::io::{ErrorKind, Read, Write};
use std::net::TcpStream;
use std::time::{Duration, Instant};

pub const PROTOCOL: &[u8] = b"Noise_pqIK_MLKEM1024_AESGCM_SHA512";
pub const PROLOGUE: &[u8] = b"tempus/2";
const HASH_BYTES: usize = 64;
/// The most bytes of one link frame, and of the plaintext of one transport message.
pub const MESSAGE_MAX: usize = 65535;
pub const PIECE_MAX: usize = MESSAGE_MAX - AEAD_TAG_BYTES;
/// Reserved by Noise: never used as a counter.
const NONCE_MAX: u64 = u64::MAX;

/// Why a handshake or a session ended.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Failed {
    /// The connection ended (the peer closed it, or it failed) where bytes were expected.
    Closed(String),
    /// The session's deadline passed.
    Timeout,
    /// A handshake message or a transport message was not accepted; the text says which.
    Refused(String),
}

impl Failed {
    fn refused(text: &str) -> Failed {
        Failed::Refused(text.to_string())
    }
}

impl std::fmt::Display for Failed {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Failed::Closed(why) | Failed::Refused(why) => f.write_str(why),
            Failed::Timeout => f.write_str("the deadline passed"),
        }
    }
}

/// Noise's HKDF (section 4.3) with HMAC-SHA-512: `outputs` values of 64 bytes.
fn hkdf(ck: &[u8], ikm: &[u8], outputs: usize) -> Vec<Vec<u8>> {
    let temp = hmac_sha512(ck, ikm);
    let mut out: Vec<Vec<u8>> = Vec::with_capacity(outputs);
    for i in 1..=outputs {
        let mut data = out.last().cloned().unwrap_or_default();
        data.push(i as u8);
        out.push(hmac_sha512(&temp, &data));
    }
    out
}

/// Noise section 5.1, with AES-256-GCM: the nonce is 32 bits of zeros and the 64-bit counter, most significant byte first.
struct Cipher {
    key: Option<Vec<u8>>,
    n: u64,
}

impl Cipher {
    fn none() -> Cipher {
        Cipher { key: None, n: 0 }
    }

    fn with(key: &[u8]) -> Cipher {
        Cipher { key: Some(key[..AEAD_KEY_BYTES].to_vec()), n: 0 }
    }

    fn nonce(&self) -> [u8; 12] {
        let mut nonce = [0u8; 12];
        nonce[4..].copy_from_slice(&self.n.to_be_bytes());
        nonce
    }

    fn seal(&mut self, ad: &[u8], plaintext: &[u8]) -> Result<Vec<u8>, Failed> {
        let key = match &self.key {
            Some(k) => k,
            None => return Ok(plaintext.to_vec()),
        };
        if self.n == NONCE_MAX {
            return Err(Failed::refused("the session's counter is used up"));
        }
        let out = aes256gcm_seal(key, &self.nonce(), ad, plaintext).ok_or_else(|| Failed::refused("a message could not be sealed"))?;
        self.n += 1;
        Ok(out)
    }

    fn open(&mut self, ad: &[u8], sealed: &[u8]) -> Result<Vec<u8>, Failed> {
        let key = match &self.key {
            Some(k) => k,
            None => return Ok(sealed.to_vec()),
        };
        if self.n == NONCE_MAX {
            return Err(Failed::refused("the session's counter is used up"));
        }
        let out = aes256gcm_open(key, &self.nonce(), ad, sealed).ok_or_else(|| Failed::refused("a sealed message did not open"))?;
        self.n += 1;
        Ok(out)
    }
}

/// Noise section 5.2.
struct Symmetric {
    h: Vec<u8>,
    ck: Vec<u8>,
    cipher: Cipher,
}

impl Symmetric {
    /// The state both sides begin with: the protocol's name, the prologue, and the responder's key (`<- s`).
    fn start(responder_pub: &[u8], prologue: &[u8]) -> Symmetric {
        let mut h = PROTOCOL.to_vec();
        h.resize(HASH_BYTES, 0);
        let mut st = Symmetric { ck: h.clone(), h, cipher: Cipher::none() };
        st.mix_hash(prologue);
        st.mix_hash(responder_pub);
        st
    }

    fn mix_hash(&mut self, data: &[u8]) {
        let mut both = self.h.clone();
        both.extend_from_slice(data);
        self.h = sha512(&both);
    }

    fn mix_key(&mut self, ikm: &[u8]) {
        let mut out = hkdf(&self.ck, ikm, 2);
        self.cipher = Cipher::with(&out[1]);
        self.ck = out.swap_remove(0);
    }

    fn mix_key_and_hash(&mut self, ikm: &[u8]) {
        let out = hkdf(&self.ck, ikm, 3);
        self.ck = out[0].clone();
        self.mix_hash(&out[1]);
        self.cipher = Cipher::with(&out[2]);
    }

    /// EncryptAndHash.
    fn seal(&mut self, plaintext: &[u8]) -> Result<Vec<u8>, Failed> {
        let h = self.h.clone();
        let out = self.cipher.seal(&h, plaintext)?;
        self.mix_hash(&out);
        Ok(out)
    }

    /// DecryptAndHash.
    fn open(&mut self, sealed: &[u8]) -> Result<Vec<u8>, Failed> {
        let h = self.h.clone();
        let out = self.cipher.open(&h, sealed)?;
        self.mix_hash(sealed);
        Ok(out)
    }

    /// The bytes `n` bytes take once sealed: with a key, the tag is added.
    fn sealed(&self, n: usize) -> usize {
        if self.cipher.key.is_some() { n + AEAD_TAG_BYTES } else { n }
    }

    fn split(&self) -> (Cipher, Cipher) {
        let out = hkdf(&self.ck, &[], 2);
        (Cipher::with(&out[0]), Cipher::with(&out[1]))
    }
}

fn take<'a>(message: &'a [u8], at: &mut usize, n: usize) -> Result<&'a [u8], Failed> {
    if *at + n > message.len() {
        return Err(Failed::refused("a handshake message is too short"));
    }
    let out = &message[*at..*at + n];
    *at += n;
    Ok(out)
}

fn encaps(public_key: &[u8]) -> Result<(Vec<u8>, Vec<u8>), Failed> {
    kem_encapsulate(public_key).ok_or_else(|| Failed::refused("not an ML-KEM-1024 encapsulation key"))
}

fn decaps(key: &KemKey, ciphertext: &[u8]) -> Result<Vec<u8>, Failed> {
    key.decapsulate(ciphertext).ok_or_else(|| Failed::refused("a ciphertext was not accepted"))
}

// ---------------------------------------------------------------- link frames
/// Sets the stream's timeouts to what is left of the deadline; Timeout when nothing is left.
fn arm(stream: &TcpStream, deadline: Instant) -> Result<(), Failed> {
    let left = deadline.saturating_duration_since(Instant::now());
    if left.is_zero() {
        return Err(Failed::Timeout);
    }
    let left = left.max(Duration::from_millis(1));
    let _ = stream.set_read_timeout(Some(left));
    let _ = stream.set_write_timeout(Some(left));
    Ok(())
}

fn read_exact(stream: &TcpStream, n: usize, deadline: Instant) -> Result<Vec<u8>, Failed> {
    let mut out = vec![0u8; n];
    let mut got = 0;
    while got < n {
        arm(stream, deadline)?;
        let mut s = stream;
        match s.read(&mut out[got..]) {
            Ok(0) => return Err(Failed::Closed("the connection was closed".into())),
            Ok(k) => got += k,
            Err(e) if matches!(e.kind(), ErrorKind::WouldBlock | ErrorKind::TimedOut | ErrorKind::Interrupted) => continue,
            Err(e) => return Err(Failed::Closed(format!("the connection failed: {:?}", e.kind()))),
        }
    }
    Ok(out)
}

fn read_frame(stream: &TcpStream, deadline: Instant) -> Result<Vec<u8>, Failed> {
    let head = read_exact(stream, 2, deadline)?;
    read_exact(stream, u16::from_be_bytes([head[0], head[1]]) as usize, deadline)
}

fn write_frame(stream: &TcpStream, body: &[u8], deadline: Instant) -> Result<(), Failed> {
    if body.len() > MESSAGE_MAX {
        return Err(Failed::refused("a link frame is at most 65535 bytes"));
    }
    let mut data = (body.len() as u16).to_be_bytes().to_vec();
    data.extend_from_slice(body);
    let mut sent = 0;
    while sent < data.len() {
        arm(stream, deadline)?;
        let mut s = stream;
        match s.write(&data[sent..]) {
            Ok(0) => return Err(Failed::Closed("the connection was closed".into())),
            Ok(k) => sent += k,
            Err(e) if matches!(e.kind(), ErrorKind::WouldBlock | ErrorKind::TimedOut | ErrorKind::Interrupted) => continue,
            Err(e) => return Err(Failed::Closed(format!("the connection failed: {:?}", e.kind()))),
        }
    }
    Ok(())
}

/// An established session over a connected stream.
pub struct Session {
    stream: TcpStream,
    tx: Cipher,
    rx: Cipher,
    peer: Vec<u8>,
    payload: Vec<u8>,
    confirmed: bool,
    buf: Vec<u8>,
    deadline: Instant,
}

impl Session {
    /// The peer's 1568-byte public key. For a responder it is a claim until `confirmed()`.
    pub fn peer(&self) -> &[u8] {
        &self.peer
    }

    /// What the peer's handshake message carried: for a responder, the initiator's producer token.
    pub fn payload(&self) -> &[u8] {
        &self.payload
    }

    /// True when the peer has proved that it holds `peer()`: always for an initiator; for a responder once the
    /// initiator's first transport message has opened.
    pub fn confirmed(&self) -> bool {
        self.confirmed
    }

    /// The connection under the session (for its close; writing to it directly breaks the session).
    pub fn stream(&self) -> &TcpStream {
        &self.stream
    }

    /// Another bound for what follows (never later than the caller's own bound for the connection).
    pub fn set_deadline(&mut self, deadline: Instant) {
        self.deadline = deadline;
    }

    fn next(&mut self) -> Result<(), Failed> {
        let sealed = read_frame(&self.stream, self.deadline)?;
        let plain = self.rx.open(&[], &sealed)?;
        self.buf.extend_from_slice(&plain);
        self.confirmed = true;
        Ok(())
    }

    /// A responder: read the initiator's first transport message (kept for the next read), which makes the key of
    /// message 1 the peer's. Nothing when the peer is confirmed already.
    pub fn confirm(&mut self) -> Result<(), Failed> {
        if self.confirmed { Ok(()) } else { self.next() }
    }

    /// Seals `data`, in pieces of at most 65519 bytes, one transport message each.
    pub fn write(&mut self, data: &[u8]) -> Result<(), Failed> {
        let mut at = 0;
        loop {
            let end = (at + PIECE_MAX).min(data.len());
            let sealed = self.tx.seal(&[], &data[at..end])?;
            write_frame(&self.stream, &sealed, self.deadline)?;
            at = end;
            if at >= data.len() {
                return Ok(());
            }
        }
    }

    /// Exactly `n` bytes of the peer's stream.
    pub fn read(&mut self, n: usize) -> Result<Vec<u8>, Failed> {
        while self.buf.len() < n {
            self.next()?;
        }
        let rest = self.buf.split_off(n);
        Ok(std::mem::replace(&mut self.buf, rest))
    }

    /// The plaintext of the next transport message (empty for an empty one), or what is already buffered.
    pub fn read_some(&mut self) -> Result<Vec<u8>, Failed> {
        if self.buf.is_empty() {
            self.next()?;
        }
        Ok(std::mem::take(&mut self.buf))
    }
}

/// The dial side: the handshake over a connected stream, to the holder of `responder_pub` (1568 bytes). `payload`
/// goes in message 1 (the producer token). The session's peer is confirmed. `prologue` is tempus/2's (`PROLOGUE`);
/// both ends must hold the same one, and only a test gives another.
pub fn initiate(stream: TcpStream, identity: &KemKey, responder_pub: &[u8], payload: &[u8], deadline: Instant, prologue: &[u8])
                -> Result<Session, Failed> {
    if responder_pub.len() != KEM_PUBLIC_BYTES {
        return Err(Failed::refused("not an ML-KEM-1024 encapsulation key"));
    }
    let _ = stream.set_nonblocking(false);
    let _ = stream.set_nodelay(true);
    let mut st = Symmetric::start(responder_pub, prologue);
    // -> skem, e, s
    let (ct, secret) = encaps(responder_pub)?;
    let mut out = st.seal(&ct)?;
    st.mix_key_and_hash(&secret);
    let e = KemKey::generate().map_err(|why| Failed::Refused(why.0))?;
    st.mix_hash(e.public());
    out.extend_from_slice(e.public());
    out.extend_from_slice(&st.seal(identity.public())?);
    out.extend_from_slice(&st.seal(payload)?);
    write_frame(&stream, &out, deadline)?;
    // <- ekem, skem
    let msg = read_frame(&stream, deadline)?;
    let mut at = 0;
    let ct = take(&msg, &mut at, KEM_CIPHERTEXT_BYTES)?;
    st.mix_hash(ct);
    st.mix_key(&decaps(&e, ct)?);
    let sealed = take(&msg, &mut at, st.sealed(KEM_CIPHERTEXT_BYTES))?;
    let ct = st.open(sealed)?;
    st.mix_key_and_hash(&decaps(identity, &ct)?);
    let got = st.open(&msg[at..])?;
    let (first, second) = st.split();
    Ok(Session { stream, tx: first, rx: second, peer: responder_pub.to_vec(), payload: got, confirmed: true, buf: Vec::new(), deadline })
}

/// The listen side: the handshake over an accepted stream. The session's peer (the key message 1 carried) is NOT yet
/// confirmed, and its payload is message 1's. `payload` goes in message 2 (tempus/2: empty).
pub fn respond(stream: TcpStream, identity: &KemKey, payload: &[u8], deadline: Instant, prologue: &[u8]) -> Result<Session, Failed> {
    let _ = stream.set_nonblocking(false);
    let _ = stream.set_nodelay(true);
    let mut st = Symmetric::start(identity.public(), prologue);
    let msg = read_frame(&stream, deadline)?;
    // -> skem, e, s
    let mut at = 0;
    let sealed = take(&msg, &mut at, st.sealed(KEM_CIPHERTEXT_BYTES))?;
    let ct = st.open(sealed)?;
    st.mix_key_and_hash(&decaps(identity, &ct)?);
    let re = take(&msg, &mut at, KEM_PUBLIC_BYTES)?.to_vec();
    st.mix_hash(&re);
    let sealed = take(&msg, &mut at, st.sealed(KEM_PUBLIC_BYTES))?;
    let rs = st.open(sealed)?;
    let got = st.open(&msg[at..])?;
    // <- ekem, skem
    let (ct, secret) = encaps(&re)?;
    st.mix_hash(&ct);
    st.mix_key(&secret);
    let mut out = ct;
    let (ct, secret) = encaps(&rs)?;
    out.extend_from_slice(&st.seal(&ct)?);
    st.mix_key_and_hash(&secret);
    out.extend_from_slice(&st.seal(payload)?);
    write_frame(&stream, &out, deadline)?;
    let (first, second) = st.split();
    Ok(Session { stream, tx: second, rx: first, peer: rs, payload: got, confirmed: false, buf: Vec::new(), deadline })
}
