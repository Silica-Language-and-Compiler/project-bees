"""The Python TEMPUS extension: the PQNoise session of tempus/2 (development-plan/semp-pqnoise.md sections 3.3, 12.5 and
14.12; the BEES node's side is src/trust/bees_pq_link.silica with st.ik, whose engine is PQC_encrypt's :pqc_session).

    Noise_pqIK_MLKEM1024_AESGCM_SHA512, prologue "tempus/2"

Written from the same two documents PQC_encrypt's own reference names, and from nothing of BEES's Silica sources:
  - The Noise Protocol Framework, revision 34: the SymmetricState and CipherState of section 5, AESGCM and SHA512 of
    section 12, Split.
  - Post Quantum Noise (Angel, Dowling, Huelsing, Schwabe, Weber, ACM CCS 2022): the pattern pqIK of figure 2 and the
    rules for the tokens e, s, ekem and skem.

    pqIK:   <- s
            -> skem, e, s      (+ payload: the initiator's producer token)
            <- ekem, skem      (+ payload: empty)

ML-KEM-1024 and AES-256-GCM are the `cryptography` package's (50.0.2 or later: the first with ML-KEM), which uses
OpenSSL's; SHA-512 and HMAC are Python's. The paper's SEEC step (mixing a long-term secret into the randomness of an
encapsulation) is a local hardening that changes nothing on the wire; this module does not do it and takes its
randomness from the library.

THE WIRE (BEES's link). A link frame is a 2-byte length, big endian, and that many bytes. Frame 1: message 1. Frame 2:
message 2. Then one sealed transport message in each frame; a transport message's plaintext is at most 65519 bytes, and
the plaintexts of one direction, in order, are one byte stream (TEMPUS's own frames are cut from it).

WHEN THE PEER IS KNOWN. The initiator: when message 2 has been read; only the holder of the key it dialed can have
written it. The responder: NOT when message 1 has been read. Message 1 carries the initiator's key, but anyone who
knows this node's public key can write a message 1 that carries any key; only the holder of that key can seal a
transport message. So a responder must read the initiator's first transport message before it treats the key as the
peer's, and before it sends anything that matters: Session.confirmed says whether that has happened, and
Session.read does it.

No private key is logged or sent: the identity key stays an object of the `cryptography` package.
"""
import hashlib
import hmac
import socket
import struct

PROTOCOL = b"Noise_pqIK_MLKEM1024_AESGCM_SHA512"
PROLOGUE = b"tempus/2"
HASHLEN, KEYLEN, TAGLEN, EKLEN, CTLEN = 64, 32, 16, 1568, 1568
MAX_MESSAGE = 65535
PIECE_MAX = MAX_MESSAGE - TAGLEN
MAX_NONCE = 2 ** 64 - 1      # reserved by Noise: never used


class Failed(Exception):
    """The handshake or a transport message was not accepted, or the connection ended; the text says which."""


class Closed(Failed):
    """The connection ended (the peer closed it, or it failed) where bytes were expected."""


def _mlkem():
    from cryptography.hazmat.primitives.asymmetric import mlkem
    return mlkem


def new_identity():
    """a new ML-KEM-1024 identity key"""
    return _mlkem().MLKEM1024PrivateKey.generate()


def public_bytes(key):
    """the 1568-byte encapsulation key of an identity key: what a peer is known by (its peer id is the SHA-512 of it)"""
    return key.public_key().public_bytes_raw()


def _encaps(ek):
    try:
        secret, ct = _mlkem().MLKEM1024PublicKey.from_public_bytes(bytes(ek)).encapsulate()
    except Exception:
        raise Failed("not an ML-KEM-1024 encapsulation key")
    return ct, secret


def _decaps(key, ct):
    try:
        return key.decapsulate(bytes(ct))
    except Exception:
        raise Failed("a ciphertext was not accepted")


def _hkdf(ck, ikm, outputs):
    temp = hmac.new(ck, ikm, hashlib.sha512).digest()
    out, last = [], b""
    for i in range(1, outputs + 1):
        last = hmac.new(temp, last + bytes([i]), hashlib.sha512).digest()
        out.append(last)
    return out


class _Cipher:
    """Noise section 5.1, with AES-256-GCM: the nonce is 32 bits of zeros and the 64-bit counter, big endian."""

    def __init__(self, key=None):
        self.n = 0
        if key is None:
            self.aead = None
        else:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            self.aead = AESGCM(key)

    def seal(self, ad, plaintext):
        if self.aead is None:
            return plaintext
        if self.n == MAX_NONCE:
            raise Failed("the session's counter is used up")
        out = self.aead.encrypt(bytes(4) + self.n.to_bytes(8, "big"), plaintext, ad)
        self.n += 1
        return out

    def open(self, ad, sealed):
        if self.aead is None:
            return sealed
        if self.n == MAX_NONCE:
            raise Failed("the session's counter is used up")
        try:
            out = self.aead.decrypt(bytes(4) + self.n.to_bytes(8, "big"), sealed, ad)
        except Exception:
            raise Failed("a sealed message did not open")
        self.n += 1
        return out


class _Symmetric:
    """Noise section 5.2."""

    def __init__(self):
        self.h = PROTOCOL.ljust(HASHLEN, b"\0")
        self.ck = self.h
        self.cipher = _Cipher()

    def mix_hash(self, data):
        self.h = hashlib.sha512(self.h + data).digest()

    def mix_key(self, ikm):
        self.ck, k = _hkdf(self.ck, ikm, 2)
        self.cipher = _Cipher(k[:KEYLEN])

    def mix_key_and_hash(self, ikm):
        self.ck, h, k = _hkdf(self.ck, ikm, 3)
        self.mix_hash(h)
        self.cipher = _Cipher(k[:KEYLEN])

    def seal(self, plaintext):
        out = self.cipher.seal(self.h, plaintext)
        self.mix_hash(out)
        return out

    def open(self, sealed):
        out = self.cipher.open(self.h, sealed)
        self.mix_hash(sealed)
        return out

    def sealed(self, n):
        return n + TAGLEN if self.cipher.aead is not None else n

    def split(self):
        k1, k2 = _hkdf(self.ck, b"", 2)
        return _Cipher(k1[:KEYLEN]), _Cipher(k2[:KEYLEN])


def _start(responder_pub, prologue):
    st = _Symmetric()
    st.mix_hash(prologue)
    st.mix_hash(responder_pub)        # <- s
    return st


def _take(message, at, n):
    if at + n > len(message):
        raise Failed("a handshake message is too short")
    return message[at:at + n], at + n


# ---------------------------------------------------------------- link frames
def _read_exact(sock, n, before=None):
    """`before`, when given, is called before every read (a caller's deadline: it sets the socket's timeout, or raises
    socket.timeout). A timeout is not caught here."""
    out = b""
    while len(out) < n:
        if before is not None:
            before()
        try:
            part = sock.recv(n - len(out))
        except socket.timeout:
            raise
        except OSError as e:
            raise Closed("the connection failed: %s" % e.__class__.__name__)
        if not part:
            raise Closed("the connection was closed")
        out += part
    return out


def _read_frame(sock, before=None):
    (n,) = struct.unpack(">H", _read_exact(sock, 2, before))
    return _read_exact(sock, n, before)


def _write_frame(sock, body):
    if len(body) > MAX_MESSAGE:
        raise ValueError("a link frame is at most 65535 bytes")
    try:
        sock.sendall(struct.pack(">H", len(body)) + body)
    except socket.timeout:
        raise
    except OSError as e:
        raise Closed("the connection failed: %s" % e.__class__.__name__)


class Session:
    """An established session over a connected socket. `peer` is the peer's 1568-byte key; for a responder it is a
    claim until `confirmed` (see the module's text). write(data) seals data, in pieces; read(n) gives exactly n bytes of
    the peer's stream. `payload` is what the peer's handshake message carried. `before` is called before every read
    of the socket (see _read_exact)."""

    def __init__(self, sock, tx, rx, peer, payload, confirmed, before=None):
        self.sock, self._tx, self._rx, self.peer, self.payload, self.confirmed = sock, tx, rx, peer, payload, confirmed
        self._buf, self.before = b"", before

    def _next(self):
        self._buf += self._rx.open(b"", _read_frame(self.sock, self.before))
        self.confirmed = True

    def confirm(self):
        """A responder: read the initiator's first transport message (kept for the next read), which makes the key of
        message 1 the peer's. Nothing when the peer is confirmed already."""
        if not self.confirmed:
            self._next()

    def write(self, data):
        data = bytes(data)
        for at in range(0, max(len(data), 1), PIECE_MAX):
            _write_frame(self.sock, self._tx.seal(b"", data[at:at + PIECE_MAX]))

    def read(self, n):
        while len(self._buf) < n:
            self._next()
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def read_some(self):
        """the plaintext of the next transport message (b"" for an empty one), or what is already buffered"""
        if not self._buf:
            self._next()
        out, self._buf = self._buf, b""
        return out


def initiate(sock, identity, responder_pub, payload=b"", before=None, prologue=PROLOGUE):
    """Dial side: the handshake over a connected socket, to the holder of responder_pub (1568 bytes). `payload` goes in
    message 1 (the producer token). Returns a Session whose peer is confirmed. Failed otherwise. `prologue` is
    tempus/2's; both ends must hold the same one, and only a test gives another."""
    responder_pub = bytes(responder_pub)
    if len(responder_pub) != EKLEN:
        raise Failed("not an ML-KEM-1024 encapsulation key")
    st = _start(responder_pub, prologue)
    # -> skem, e, s
    ct, secret = _encaps(responder_pub)
    out = st.seal(ct)
    st.mix_key_and_hash(secret)
    e = _mlkem().MLKEM1024PrivateKey.generate()
    e_pub = e.public_key().public_bytes_raw()
    st.mix_hash(e_pub)
    out += e_pub
    out += st.seal(public_bytes(identity))
    out += st.seal(bytes(payload))
    _write_frame(sock, out)
    # <- ekem, skem
    msg = _read_frame(sock, before)
    ct, at = _take(msg, 0, CTLEN)
    st.mix_hash(ct)
    st.mix_key(_decaps(e, ct))
    sealed, at = _take(msg, at, st.sealed(CTLEN))
    ct = st.open(sealed)
    st.mix_key_and_hash(_decaps(identity, ct))
    got = st.open(msg[at:])
    first, second = st.split()
    return Session(sock, first, second, responder_pub, got, True, before)


def respond(sock, identity, payload=b"", check=None, before=None, prologue=PROLOGUE):
    """Listen side: the handshake over an accepted socket. Returns a Session whose peer (the key message 1 carried) is
    NOT yet confirmed, and whose payload is message 1's. `check(peer_key, payload)`, when given, is called before any
    answer is written and may raise Failed: the early filter of section 12.5 (it sees only a claim)."""
    mine = public_bytes(identity)
    st = _start(mine, prologue)
    msg = _read_frame(sock, before)
    # -> skem, e, s
    sealed, at = _take(msg, 0, st.sealed(CTLEN))
    ct = st.open(sealed)
    st.mix_key_and_hash(_decaps(identity, ct))
    re, at = _take(msg, at, EKLEN)
    st.mix_hash(re)
    sealed, at = _take(msg, at, st.sealed(EKLEN))
    rs = st.open(sealed)
    got = st.open(msg[at:])
    if check is not None:
        check(rs, got)
    # <- ekem, skem
    ct, secret = _encaps(re)
    st.mix_hash(ct)
    st.mix_key(secret)
    out = ct
    ct, secret = _encaps(rs)
    out += st.seal(ct)
    st.mix_key_and_hash(secret)
    out += st.seal(bytes(payload))
    _write_frame(sock, out)
    first, second = st.split()
    return Session(sock, second, first, rs, got, False, before)
