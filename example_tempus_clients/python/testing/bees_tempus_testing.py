"""TEST SUPPORT for the Python TEMPUS extension. Nothing here is part of the extension, and an application must not
import this module.

The trials drive TEMPUS nodes through every behaviour a node has, including every refusal, and they need things no
application may have. All of them are here, and only here:

  - the two TEST-ONLY frames, tick and clock, that a test program's node understands (src/tempus_test/ on the Silica
    side); a production node refuses both as frames of no kind, and so does the extension's node;
  - token making: a token is made by the producer. The trials have a test producer whose ML-DSA-87 key is made from a
    fixed seed;
  - identity keys from fixed seeds: ML-KEM-1024 keys that belong to nobody and that anyone can reproduce;
  - peers that misbehave on purpose (rows 12, 17, 18, 19 and 26 of design section 16.2): a wrong advert, a close or
    silence at any step, a wrong, oversize or raw frame, and the handshake's refusals: another prologue, bytes that
    are no handshake message, a first sealed message that does not open;
  - a dial() and a Listener that can do all of that and that report whatever the peer sent, checked or not, because a
    trial wants to see what a node really answers. (The extension's own dial and Listener, in bees_tempus_peer.py,
    refuse a reply that does not match its request and verify every entry.)
  - for the node (bees_tempus_node.py): a clock, a timer source and a random source that a test steps by hand.

A token is not the same bytes on every run: ML-DSA signs with fresh randomness (the hedged form of FIPS 204). What a
trial records must therefore not hold a token's signature.

It is built on the extension's own codec, admission checks and connection (bees_tempus_codec.py,
bees_tempus_admission.py, bees_tempus_peer.py, bees_tempus_pqnoise.py). The trial tools import it under its old name,
bees_tempus_client.
"""
import os
import socket
import struct
import threading
import time

import bees_tempus_codec as _codec
import bees_tempus_pqnoise as pqnoise
from bees_tempus_admission import TOKEN_CONTEXT, Verifier as _Verifier  # noqa: F401
from bees_tempus_codec import (AGE_MAX, ENTRIES_MAX, FRAME_MAX, TEMPUS, TERM, TRUST, TYPES, Atom, BitString, ImproperList,  # noqa: F401
                               Opaque, Pairs, Refused, _bin, _check_keys, _entries, _typ, advert, call_frame,
                               call_frame_terms, check_descriptor, descriptor, done, etf_decode, etf_encode,
                               frame, key_rotated, peer_id, read_token, result_frame, sample, sample_reply,
                               shuffle, shuffle_reply)
from bees_tempus_peer import LINGER, OUTCOMES, Outcome, Wire as _Conn, _show, result_value  # noqa: F401

KINDS = _codec.KINDS[:-1] + ("tick", "clock", "done")
CLOCK_MAX = 2 ** 53
NO_TIME = -1             # a clock frame's ms or later: the clock could not be read
CLOCK_WAIT_MAX = 60000


# ---------------------------------------------------------------- tokens (the producer's work; TEST ONLY here)
def token_payload(kid, sub, typ, nbf, exp):
    """The bytes a producer signs: the ETF map of the five fields, times in seconds."""
    return etf_encode({Atom("kid"): kid.encode() if isinstance(kid, str) else kid, Atom("sub"): bytes(sub),
                       Atom("typ"): Atom(typ), Atom("nbf"): nbf, Atom("exp"): exp})


def make_token(signing_key, kid, sub, typ, nbf, exp):
    """A token signed with an ML-DSA-87 private key object of the `cryptography` package: the 4627-byte signature (with
    the context "tempus/2 token") and then the payload."""
    payload = token_payload(kid, sub, typ, nbf, exp)
    return signing_key.sign(payload, TOKEN_CONTEXT) + payload


def verify_token(token, producer_public_key, kid, now, skew=0):
    """Structure, the current kid, the producer's signature over the payload as received, and the time window."""
    fields, payload, sig = read_token(token)
    if fields["kid"] != (kid.encode() if isinstance(kid, str) else kid):
        raise Refused("key_rotated")
    try:
        producer_public_key.verify(sig, payload, TOKEN_CONTEXT)
    except Exception:
        raise Refused("the signature is not the producer's")
    if not fields["nbf"] - skew <= now < fields["exp"] + skew:
        raise Refused("the token is not valid at this time")
    return fields


def tick(store):
    """TEST ONLY: a frame of the test unit (src/tempus_test/bees_tempus_test.silica), which only a test program lists
    in its build; a node without it refuses the frame as any frame that is not a request."""
    return etf_encode({Atom("t"): Atom("tick"), Atom("store"): _typ(store)})


def clock(ms, wait=None, later=None):
    """TEST ONLY, as tick: a clock reading for the node, ms milliseconds since 1970, or NO_TIME (-1): the clock could
    not be read. With wait and later: wait milliseconds after that reading is taken the node is given a second one,
    later (the same range as ms). The reading that ends a node's wait for its clock cannot arrive in a frame, because
    the waiting node closes every connection (clock_fail pause)."""
    if wait is None and later is None:
        return etf_encode({Atom("t"): Atom("clock"), Atom("ms"): ms})
    return etf_encode({Atom("t"): Atom("clock"), Atom("ms"): ms, Atom("wait"): wait, Atom("later"): later})


def read_body(body, shuffle_length):
    """A body as (kind, fields): the extension's reader, and the two test-only frames beside it."""
    try:
        m = etf_decode(body)
    except Refused:
        return _codec.read_body(body, shuffle_length)
    t = m.get(Atom("t")) if isinstance(m, dict) else None
    kind = str(t) if isinstance(t, Atom) else ""
    if kind == "tick":
        _check_keys(m, ("t", "store"), kind)
        store = m[Atom("store")]
        if not isinstance(store, Atom) or store not in TYPES:
            raise Refused("store is not a peer type")
        return kind, {"store": str(store)}
    if kind == "clock":
        two = Atom("wait") in m
        _check_keys(m, ("t", "ms", "wait", "later") if two else ("t", "ms"), kind)
        ms = m[Atom("ms")]
        if not isinstance(ms, int) or not NO_TIME <= ms <= CLOCK_MAX:
            raise Refused("ms is not -1 (no time) or 0 to 2^53")
        if not two:
            return kind, {"ms": ms}
        wait, later = m[Atom("wait")], m[Atom("later")]
        if not isinstance(later, int) or not NO_TIME <= later <= CLOCK_MAX:
            raise Refused("later is not -1 (no time) or 0 to 2^53")
        if not isinstance(wait, int) or not 1 <= wait <= CLOCK_WAIT_MAX:
            raise Refused("wait is not 1 to 60000")
        return kind, {"ms": ms, "wait": wait, "later": later}
    return _codec.read_body(body, shuffle_length)


# ---------------------------------------------------------------- identities (TEST ONLY: keys from fixed seeds)
STAGES = ("advert", "request")     # the frames one side sends, in order (a listener: no request)
ON_PURPOSE = "closed by this side on purpose"


def _mlkem():
    from cryptography.hazmat.primitives.asymmetric import mlkem
    return mlkem


def _mldsa():
    from cryptography.hazmat.primitives.asymmetric import mldsa
    return mldsa


def seed_of(first):
    """TEST ONLY: the 64 bytes first, first+1, ... (modulo 256): the seed of an identity key that belongs to nobody"""
    return bytes((first + i) % 256 for i in range(64))


class Identity:
    """One TEST peer: an ML-KEM-1024 key from a 64-byte seed, pub, peer_id = SHA-512(pub), the token bytes and the
    listen address text "host:port" (None: a Listener advertises the address it bound). The extension's own Identity
    (bees_tempus_peer.py) takes a key file and never a seed."""

    def __init__(self, seed, token, addr=None):
        if len(seed) != 64:
            raise ValueError("an ML-KEM-1024 seed is 64 bytes")
        self.seed = bytes(seed)
        self.key = _mlkem().MLKEM1024PrivateKey.from_seed_bytes(self.seed)
        self.pub = pqnoise.public_bytes(self.key)
        self.peer_id = peer_id(self.pub)
        self.token = bytes(token)
        self.addr = addr

    def descriptor(self, addr=None):
        addr = self.addr if addr is None else addr
        if addr is None:
            raise ValueError("this identity has no listen address (design OQ-15: every node has one)")
        return descriptor(self.peer_id, self.pub, addr, self.token)

    def advert(self, addr=None):
        return advert(self.descriptor(addr))

    def entry(self, age=0, addr=None):
        return (age, self.descriptor(addr))

    def with_token(self, token):
        return Identity(self.seed, token, self.addr)

    def with_addr(self, addr):
        return Identity(self.seed, self.token, addr)

    def write_pem(self, directory):
        """Writes key.pem (PKCS8, not encrypted, mode 0600) into `directory` (a tempfile directory, never the tree);
        returns its path: what the extension's Identity and a node's identity_keyfile take."""
        from cryptography.hazmat.primitives import serialization
        path = os.path.join(directory, "key.pem")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(self.key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
        return path

    def write_pub(self, directory, name):
        """Writes NAME.pub, the public key as 3136 hex digits: an entry of a whitelist_key_dir. Returns the file's name."""
        with open(os.path.join(directory, name + ".pub"), "w") as f:
            f.write(self.pub.hex() + "\n")
        return name + ".pub"


def fixture_key(first):
    """TEST ONLY: the ML-DSA-87 key whose seed is the 32 bytes first, first+1, ... (a producer key that belongs to
    nobody). fixture_key(0) is the test producer."""
    return _mldsa().MLDSA87PrivateKey.from_seed_bytes(bytes(range(first, first + 32)))


def producer_pub(key=None):
    """the 2592 raw bytes of a producer key's public half (default: the test producer's)"""
    return (fixture_key(0) if key is None else key).public_key().public_bytes_raw()


def fixture_identity(first, typ, nbf, exp, addr=None, kid="k1", producer=None, sub=None):
    """TEST ONLY: the identity of seed_of(first) with a token signed by `producer` (default: fixture_key(0), the test
    producer). `sub` (default the identity's own key) makes a token for another key."""
    me = Identity(seed_of(first), b"", addr)
    token = make_token(fixture_key(0) if producer is None else producer, kid, me.pub if sub is None else sub, typ, nbf, exp)
    return me.with_token(token)


# ---------------------------------------------------------------- the verifier, as the trials construct it
class Verifier(_Verifier):
    """The extension's Verifier with the arguments the trials give it: the clock is a number or a function (never read
    from the machine here), the skew defaults to 0, `types` are the token types admitted, and the tempus whitelist
    rule is not applied unless a whitelist is given. Two reasons keep the wording the trials' recorded outputs have."""

    def __init__(self, producer_pub, kid, now, skew=0, types=TYPES, whitelist=None):
        _Verifier.__init__(self, producer_pub, kid, now, skew, whitelist)
        self.types = tuple(types)

    def check_descriptor(self, d, peer_key=None):
        """The token's fields when the descriptor verifies; Refused(reason) otherwise, reason "key_rotated" for a token
        under another kid. peer_key, when given, is the key of the handshake: the channel binding, checked first, as a
        node checks it."""
        check_descriptor(d)
        fields, _index = self.check_advert(d, d[Atom("pub")] if peer_key is None else peer_key)
        if fields["typ"] not in self.types:
            raise Refused("typ is not allowed")
        return fields


def read_any(body, shuffle_length=ENTRIES_MAX):
    """(kind, fields) of any body: a tempus/2 frame by read_body; a map whose `t` is no tempus/2 kind (TRUST's result,
    call, cast) with its fields as decoded, unchecked; else ("undecoded", {"why": reason}). A TRUST frame is read in
    the TRUST profile, so its args or value may be any term of TRUST's subset (tuples, floats, and so on) and a frame
    holding anything else (a pid, a bit string, an improper list, an integer beyond 255 bytes) is undecoded; a
    tempus/2 frame, and the test-only tick and clock, are still read only in tempus/2's subset."""
    try:
        return read_body(body, shuffle_length)
    except Refused as why:
        first = str(why)
    try:
        m = etf_decode(body, profile=TRUST)
    except Refused:
        return "undecoded", {"why": first}
    t = m.get(Atom("t")) if isinstance(m, dict) else None
    if isinstance(t, Atom) and t not in KINDS:
        return str(t), {str(k): v for k, v in m.items() if k != "t"}
    return "undecoded", {"why": first}



# ---------------------------------------------------------------- C2: deliberate misbehaviour (rows 12, 17, 18, 19 of 16.2)
class Misbehaviour:
    """What one side does wrong on purpose during a connection. Stages are the frames a side sends, in order: "advert",
    and for a dialer "request".
      replace  stage -> bytes written INSTEAD of that stage's frame (already framed; the protocol then goes on)
      skip     stages at which nothing is sent (the protocol goes on, so the next frame arrives where this one was due)
      stop     (stage, None): close when that stage's frame is due; (stage, seconds): stay silent that long, then close
    Build one with the functions below; several combine with `+`."""

    def __init__(self, replace=None, skip=(), stop=None):
        self.replace, self.skip, self.stop = dict(replace or {}), frozenset(skip), stop

    def __add__(self, other):
        merged = dict(self.replace)
        merged.update(other.replace)
        return Misbehaviour(merged, self.skip | other.skip, other.stop or self.stop)


def _stage(stage):
    if stage not in STAGES:
        raise ValueError("a stage is one of %s" % (STAGES,))
    return stage


def raw_frame(body):
    """Any bytes with a 4-byte length in front, with no ceiling (frame() refuses a body above it)."""
    return struct.pack(">I", len(body)) + bytes(body)


def wrong_advert(body):
    """Row 12: this advert body is sent instead of the identity's own (build it with advert(descriptor(...)), or
    another identity's .advert() for the channel-binding case)."""
    return Misbehaviour(replace={"advert": raw_frame(body)})


def no_advert():
    """Row 12: the advert is left out; the next frame (a dialer's request) arrives where it was due."""
    return Misbehaviour(skip=("advert",))


def close_at(stage):
    """Row 18, closes early: close where this stage's frame was due. close_at("request") is closing after the advert."""
    return Misbehaviour(stop=(_stage(stage), None))


def close_after_advert():
    return close_at("request")


def silent_at(stage, seconds):
    """Row 18, silence: send nothing where this stage's frame was due, for that long, then close."""
    return Misbehaviour(stop=(_stage(stage), float(seconds)))


def wrong_frame_at(stage, body):
    """Rows 18 and 19: this body, properly framed, instead of the stage's frame."""
    return Misbehaviour(replace={_stage(stage): raw_frame(body)})


def oversize_frame_at(stage, size=FRAME_MAX + 1):
    """Row 19: a frame whose length prefix says `size` (above the ceiling), followed by that many zero bytes."""
    return Misbehaviour(replace={_stage(stage): struct.pack(">I", size) + bytes(size)})


def raw_bytes_at(stage, data):
    """Rows 18 and 19: these bytes as they are (no length prefix added) instead of the stage's frame."""
    return Misbehaviour(replace={_stage(stage): bytes(data)})


# A Listener's handler may return, instead of a reply body, one of these instructions (rows 17 and 18):
CLOSE = ("close",)


def stay_silent(seconds):
    return ("silent", float(seconds))


def send_raw(data):
    """These bytes as they are (frame them with raw_frame() or frame() when a frame is meant)."""
    return ("raw", bytes(data))


# Row 26, the handshake's refusals: keyword arguments for dial(), as  dial(..., **other_prologue()).
def other_prologue(name=b"tempus/1"):
    """The handshake with another prologue: both ends must hold the same one, so the node cannot read message 1."""
    return {"prologue": bytes(name)}


def raw_handshake(data):
    """These bytes as the first link frame, in place of message 1 (they are given their 2-byte length)."""
    return {"message1": bytes(data)}


def tampered_session():
    """A good handshake, then a first sealed message with one bit changed: it does not open at the node."""
    return {"tamper": True}


# ---------------------------------------------------------------- C2: the connection
def _end(conn, what, stage, state, reason=""):
    conn.close()
    return Outcome(what, stage, reason, advert=state.get("advert"), typ=state.get("typ", ""))


def _read(conn, stage, state, want, shuffle_length):
    """The next frame, which must be one of the kinds `want`: (fields, None, kind), or (None, Outcome, "") when the
    connection ended or the frame was not acceptable (this side then closes without a reply, design section 5)."""
    what, value = conn.read()
    if what == "oversize":
        return None, _end(conn, "refused", stage, state, "a frame above the ceiling"), ""
    if what != "frame":
        return None, _end(conn, what, stage, state, value), ""
    try:
        kind, fields = read_body(value, shuffle_length)
    except Refused as why:
        return None, _end(conn, "refused", stage, state, str(why)), ""
    if kind not in want:
        return None, _end(conn, "refused", stage, state, "%s where %s was due" % (kind, " or ".join(want))), ""
    return fields, None, kind


def _emit(conn, mis, stage, state, body):
    """Sends the stage's frame, or does what the misbehaviour says for it. An Outcome when that ended the connection."""
    if mis is not None:
        if mis.stop is not None and mis.stop[0] == stage:
            if mis.stop[1] is None:
                return _end(conn, "closed", stage, state, ON_PURPOSE)
            seen = conn.watch(mis.stop[1])
            return _end(conn, seen, stage, state, "silent on purpose")
        if stage in mis.skip:
            return None
        if stage in mis.replace:
            conn.send(mis.replace[stage])
            return None
    conn.send(frame(body))
    return None


def _admit(conn, me, addr, verifier, mis, peer_key, state, shuffle_length):
    """Admission, the same at both ends (semp-pqnoise.md 14.12). None when both directions passed, else the Outcome."""
    out = _emit(conn, mis, "advert", state, me.advert(addr))
    if out:
        return out
    fields, out, _ = _read(conn, "advert", state, ("advert",), shuffle_length)
    if out:
        return out
    theirs = fields["d"]
    state["advert"] = theirs
    try:
        state["typ"] = verifier.check_descriptor(theirs, peer_key)["typ"]
    except Refused as why:
        if str(why) == "key_rotated":                # the one exception to silence (ruling OQ-10): one frame, then close
            conn.send(frame(key_rotated(verifier.kid)))
            conn.drain()
        return _end(conn, "refused", "advert", state, str(why))
    return None


def _addr(text):
    host, _, port = text.rpartition(":")
    return host, int(port)


def _arm(sock, deadline):
    def arm():
        left = deadline - time.monotonic()
        if left <= 0:
            raise socket.timeout()
        sock.settimeout(left)
    return arm


class _Tamper:
    """a socket whose first write after the handshake has one bit changed"""

    def __init__(self, sock):
        self._sock, self.armed = sock, False

    def sendall(self, data):
        if self.armed:
            self.armed = False
            data = data[:-1] + bytes([data[-1] ^ 1])
        return self._sock.sendall(data)

    def __getattr__(self, name):
        return getattr(self._sock, name)


def dial(addr, key, identity, verifier, request, *, timeout=5.0, misbehaviour=None, shuffle_length=ENTRIES_MAX,
         prologue=pqnoise.PROLOGUE, message1=None, tamper=False):
    """Connect to the TEMPUS peer at "host:port" whose public key is `key` (1568 bytes), be admitted, send ONE request
    body (bytes: shuffle(), sample(), tick(), clock(), or TRUST's call or cast as bytes) and read one reply. Returns an
    Outcome; `timeout` is for the whole connection. identity.addr is the listen address this peer advertises. prologue,
    message1 and tamper are the row-26 switches (other_prologue(), raw_handshake(), tampered_session())."""
    deadline = time.monotonic() + timeout
    state = {}
    try:
        sock = socket.create_connection(_addr(addr), timeout=timeout)
    except socket.timeout:
        return Outcome("timeout", "handshake")
    except OSError:
        return Outcome("unreachable", "handshake")
    arm = _arm(sock, deadline)
    wrapped = _Tamper(sock) if tamper else sock
    try:
        arm()
        if message1 is not None:
            sock.sendall(struct.pack(">H", len(message1)) + message1)
            pqnoise._read_frame(sock, arm)           # the node answers nothing it can be read as: it closes
            sock.close()
            return Outcome("handshake_failed", "handshake", "the node answered bytes that are no handshake message")
        session = pqnoise.initiate(wrapped, identity.key, bytes(key), identity.token, before=arm, prologue=prologue)
    except socket.timeout:
        sock.close()
        return Outcome("timeout", "handshake")
    except pqnoise.Closed:
        sock.close()
        return Outcome("handshake_failed", "handshake", "closed during the handshake")
    except (pqnoise.Failed, OSError) as exc:
        sock.close()
        return Outcome("handshake_failed", "handshake", str(exc) or type(exc).__name__)
    if tamper:
        wrapped.armed = True
    conn = _Conn(session, deadline)
    out = _admit(conn, identity, None, verifier, misbehaviour, session.peer, state, shuffle_length)
    if out:
        return out
    out = _emit(conn, misbehaviour, "request", state, request)
    if out:
        return out
    what, value = conn.read()
    if what == "oversize":
        return _end(conn, "refused", "reply", state, "a frame above the ceiling")
    if what != "frame":
        return _end(conn, what, "reply", state, value)
    kind, fields = read_any(value, shuffle_length)
    if kind == "undecoded":
        out = _end(conn, "refused", "reply", state, fields["why"])
    elif kind == "key_rotated":                      # the node's answer to this side's token (ruling OQ-10)
        out = _end(conn, "key_rotated", "reply", state)
        out.kid = fields["kid"]
    else:
        out = _end(conn, "reply", "done", state)
        out.kind, out.fields = kind, fields
    out.body = value
    return out


class Request:
    """What a Listener's handler is given: the request's kind and decoded fields (read_any), its bytes, the admitted
    peer's descriptor and token type, and the number of the connection (0 for the first accepted)."""
    __slots__ = ("kind", "fields", "body", "advert", "typ", "index")

    def __init__(self, kind, fields, body, advert, typ, index):
        self.kind, self.fields, self.body, self.advert, self.typ, self.index = kind, fields, body, advert, typ, index


class Listener:
    """The listening position of design 16.1: a thread accepts connections on host:port (port 0: the system picks one;
    .address says which), and each connection, in its own thread, is admitted, has ONE request read, and is answered by
    handler(Request), which returns the reply body (bytes), or None (nothing, close), or CLOSE, stay_silent(seconds),
    send_raw(bytes). Every connection ends as one Outcome, kept in accept order: outcomes(count) waits for them.

    Whoever dials must know identity.pub: a tempus/2 connection is dialed to a key. misbehaviour may be a value for
    every connection or a function of the connection's number."""

    def __init__(self, identity, verifier, handler, *, host="127.0.0.1", port=0, timeout=5.0,
                 misbehaviour=None, shuffle_length=ENTRIES_MAX, prologue=pqnoise.PROLOGUE):
        self.identity, self.verifier, self.handler, self.timeout = identity, verifier, handler, timeout
        self.misbehaviour, self.shuffle_length, self.prologue = misbehaviour, shuffle_length, prologue
        self._sock = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind((host, port))
        self._sock.listen(64)
        self._sock.settimeout(0.05)
        self.port = self._sock.getsockname()[1]
        self.address = "%s:%d" % (host, self.port)
        self._done = {}
        self._changed = threading.Condition()
        self._stop = False
        self._threads = []
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._accept, daemon=True)
        self._thread.start()
        return self

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.close()

    def close(self):
        """Stops accepting and waits for the connections in hand to end (each is bounded by `timeout`)."""
        self._stop = True
        if self._thread is not None:
            self._thread.join()
        for t in self._threads:
            t.join()
        self._sock.close()

    def outcomes(self, count=None, wait=10.0):
        """The Outcomes of the first `count` connections in accept order, waiting up to `wait` seconds for them (fewer
        when they did not all end in time); with no count, those ended so far."""
        until = time.monotonic() + wait
        with self._changed:
            while count is not None and not all(i in self._done for i in range(count)):
                left = until - time.monotonic()
                if left <= 0:
                    break
                self._changed.wait(left)
            return [self._done[i] for i in sorted(self._done) if count is None or i < count]

    def _accept(self):
        index = 0
        while not self._stop:
            try:
                sock, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            t = threading.Thread(target=self._one, args=(sock, index), daemon=True)
            self._threads.append(t)
            t.start()
            index += 1

    def _one(self, sock, index):
        try:
            out = self._serve(sock, index)
        except Exception as exc:                     # a fault of this tool or of the handler, never the peer's doing: say so
            out = Outcome("closed", "handshake", "internal error: %s: %s" % (type(exc).__name__, exc))
            try:
                sock.close()
            except OSError:
                pass
        with self._changed:
            self._done[index] = out
            self._changed.notify_all()

    def _per(self, value, index):
        return value(index) if callable(value) else value

    def _serve(self, sock, index):
        deadline = time.monotonic() + self.timeout
        state = {}
        arm = _arm(sock, deadline)
        try:
            arm()
            session = pqnoise.respond(sock, self.identity.key, before=arm, prologue=self.prologue)
            session.confirm()                        # the dialer's first sealed message: only now is the key the peer's
        except socket.timeout:
            sock.close()
            return Outcome("timeout", "handshake")
        except pqnoise.Closed:
            sock.close()
            return Outcome("handshake_failed", "handshake", "closed during the handshake")
        except (pqnoise.Failed, OSError) as exc:
            sock.close()
            return Outcome("handshake_failed", "handshake", str(exc) or type(exc).__name__)
        conn = _Conn(session, deadline)
        addr = self.identity.addr or self.address
        out = _admit(conn, self.identity, addr, self.verifier, self._per(self.misbehaviour, index), session.peer, state,
                     self.shuffle_length)
        if out:
            return out
        what, value = conn.read()
        if what == "oversize":
            return _end(conn, "refused", "request", state, "a frame above the ceiling")
        if what != "frame":
            return _end(conn, what, "request", state, value)
        kind, fields = read_any(value, self.shuffle_length)
        if kind == "undecoded":
            out = _end(conn, "refused", "request", state, fields["why"])
            out.body = value
            return out
        if kind == "key_rotated":                    # the dialer's answer to this side's token (ruling OQ-10)
            out = _end(conn, "key_rotated", "request", state)
            out.kid, out.body = fields["kid"], value
            return out
        answer = self.handler(Request(kind, fields, value, state["advert"], state["typ"], index))
        if answer is None:
            sent = "nothing"
        elif isinstance(answer, (bytes, bytearray)):
            conn.send(raw_frame(answer))
            sent = "reply"
        elif answer[0] == "close":
            sent = "close"
        elif answer[0] == "silent":
            conn.watch(answer[1])
            sent = "silent"
        elif answer[0] == "raw":
            conn.send(answer[1])
            sent = "raw"
        else:
            raise ValueError("the handler returned %r" % (answer,))
        out = _end(conn, "served", "done", state)
        out.kind, out.fields, out.body, out.sent = kind, fields, value, sent
        return out


# ---------------------------------------------------------------- the command line
def _hex_arg(text):
    """hex digits, or @FILE: a file that holds them (white space ignored)"""
    if text.startswith("@"):
        with open(text[1:]) as f:
            text = "".join(f.read().split())
    return bytes.fromhex(text)


def _dial_command(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="bees_tempus_client.py dial")
    ap.add_argument("peer", help="HOST:PORT of the node")
    ap.add_argument("--key", required=True, help="the node's public key, 3136 hex digits, or @FILE holding them")
    ap.add_argument("--seed", required=True, help="this client's ML-KEM-1024 seed, 128 hex digits (TEST ONLY keys)")
    ap.add_argument("--addr", required=True, help="the listen address this client advertises, HOST:PORT")
    ap.add_argument("--producer-pub", required=True, help="the current producer key, 5184 hex digits, or @FILE holding them")
    ap.add_argument("--kid", required=True)
    ap.add_argument("--now", required=True, type=int, help="the clock for token checks, whole seconds")
    ap.add_argument("--skew", type=int, default=0)
    ap.add_argument("--token", help="this client's token, hex")
    ap.add_argument("--test-token", help="TYP:NBF:EXP, signed with the TEST producer seed 00..1f under --kid")
    ap.add_argument("--timeout", type=float, default=5.0)
    ap.add_argument("--shuffle-length", type=int, default=ENTRIES_MAX)
    ap.add_argument("request", nargs="+", help="sample STORE N | tick STORE | clock MS | shuffle STORE | raw HEX")
    o = ap.parse_args(argv)
    seed = bytes.fromhex(o.seed)
    if (o.token is None) == (o.test_token is None):
        ap.error("give exactly one of --token and --test-token")
    if o.token is not None:
        token = bytes.fromhex(o.token)
    else:
        typ, nbf, exp = o.test_token.split(":")
        token = make_token(fixture_key(0), o.kid, Identity(seed, b"").pub, typ, int(nbf), int(exp))
    me = Identity(seed, token, o.addr)
    r = o.request
    if r[0] == "sample" and len(r) == 3:
        body = sample(r[1], int(r[2]))
    elif r[0] == "tick" and len(r) == 2:
        body = tick(r[1])
    elif r[0] == "clock" and len(r) == 2:
        body = clock(int(r[1]))
    elif r[0] == "shuffle" and len(r) == 2:
        body = shuffle(r[1], [me.entry(0)])
    elif r[0] == "raw" and len(r) == 2:
        body = bytes.fromhex(r[1])
    else:
        ap.error("the request is: sample STORE N | tick STORE | clock MS | shuffle STORE | raw HEX")
    verifier = Verifier(_hex_arg(o.producer_pub), o.kid, o.now, o.skew)
    out = dial(o.peer, _hex_arg(o.key), me, verifier, body, timeout=o.timeout, shuffle_length=o.shuffle_length)
    print(out.line())
    return 0


def main(argv):
    if len(argv) >= 2 and argv[1] == "dial":
        return _dial_command(argv[2:])
    if len(argv) >= 3 and argv[1] == "read-hex":
        try:
            kind, fields = read_body(bytes.fromhex(argv[2]), int(argv[3]) if len(argv) > 3 else ENTRIES_MAX)
            print(kind, {k: (v if not isinstance(v, bytes) else v.hex()) for k, v in fields.items()})
        except Refused as why:
            print("refused:", why)
        return 0
    return 2


# ---------------------------------------------------------------- TEST ONLY: what a test gives a node in place of the machine
class TestClock:
    """A clock a test sets by hand: `value` is the reading in whole seconds, None when "the clock cannot be read"."""

    def __init__(self, value):
        self.value = value

    def read(self):
        return self.value


class TestTimers:
    """Timers that never run by themselves: a test fires them. fire(name) runs the oldest pending timer of that name
    ("clock", "tick tempus_edge", "join retry", ...) and answers whether there was one."""

    class _Handle:
        def __init__(self, owner, item):
            self.owner, self.item = owner, item

        def cancel(self):
            with self.owner.lock:
                if self.item in self.owner.pending:
                    self.owner.pending.remove(self.item)

    def __init__(self):
        self.pending = []
        self.lock = threading.Lock()

    def call_later(self, ms, function, name):
        item = (name, ms, function)
        with self.lock:
            self.pending.append(item)
        return TestTimers._Handle(self, item)

    def names(self):
        with self.lock:
            return [name for name, _ms, _f in self.pending]

    def delay(self, name):
        """the delay, in ms, the oldest pending timer of that name was armed with"""
        with self.lock:
            return next((ms for n, ms, _f in self.pending if n == name), None)

    def fire(self, name):
        with self.lock:
            item = next((it for it in self.pending if it[0] == name), None)
            if item is not None:
                self.pending.remove(item)
        if item is None:
            return False
        item[2]()
        return True


class TestRandom:
    """A random source that is not random: the same bytes on every run. Nonces are a counter's SHA-512; the draws of
    each store are the literal list, turned left by one place per set given, which is how a Silica test node's store
    front gives its store its draws (src/tempus/bees_tempus_node.silica.in, on_draws), so that a test node of the
    extension and a Silica test node given the same list make the same choices."""

    def __init__(self, literal=(0, 1, 2, 3), fails=False):
        self.literal, self.turn, self.count, self.fails = list(literal), {}, 0, fails
        self.lock = threading.Lock()

    def bytes(self, n):
        import hashlib
        if self.fails:
            return None
        with self.lock:
            self.count += 1
            out, k = b"", 0
            while len(out) < n:
                out += hashlib.sha512(b"bees tempus test nonce %d %d" % (self.count, k)).digest()
                k += 1
            return out[:n]

    def draws(self, store, purpose, n):
        if self.fails:
            return None
        j = self.turn.get(store, 0)
        self.turn[store] = j + 1
        k = j % len(self.literal)
        return self.literal[k:] + self.literal[:k]
