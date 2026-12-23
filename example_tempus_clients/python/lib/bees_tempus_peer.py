"""The Python TEMPUS extension: one tempus/2 connection (development-plan/semp-pqnoise.md 14.12; tempus-design.md
sections 4, 5 and 8).

TCP, a PQNoise session (bees_tempus_pqnoise: Noise_pqIK_MLKEM1024_AESGCM_SHA512 with the prologue "tempus/2"), frames,
and admission in both positions. dial() connects to a peer whose public key the caller knows, is admitted, sends ONE
request and reads and checks its one reply. Listener accepts, is admitted, reads one request and answers what a handler
chooses. The node (bees_tempus_node.py) is built on the same parts.

WHAT A DIALER MUST KNOW. pqIK is dialed to a KEY: the handshake cannot begin without the 1568-byte public key of the
peer, and it succeeds only with the holder of that key. So an address alone reaches nobody. A sentinel's key comes from
the configuration; every other peer's from its descriptor (`pub`).

WHAT A LISTENER LEARNS. The dialer's key, inside the handshake's first message. It is a claim until the dialer's first
transport message opens (see bees_tempus_pqnoise): this module reads that message before it treats the key as the
peer's, and before it sends anything.

No private key is logged or sent. The key file is read once by this module, which keeps the key as an object of the
`cryptography` package and never as bytes.
"""
import os
import socket
import struct
import threading
import time

import bees_tempus_pqnoise as pqnoise
from bees_tempus_codec import (Atom, BitString, ENTRIES_MAX, FRAME_MAX, NODE_ATOMS, ImproperList, Opaque, Pairs, Refused,
                               advert, descriptor, frame, key_rotated, kind_of, peer_id, read_any, read_body)

OUTCOMES = ("reply", "served", "key_rotated", "refused", "closed", "timeout", "handshake_failed", "unreachable")
LINGER = 0.5              # seconds a closing side keeps reading, so that its last frame is not lost to a TCP reset


def pq_available():
    """"" when this Python can make a tempus/2 connection, else what is missing (the `cryptography` package from
    50.0.2: the first with ML-KEM-1024 and ML-DSA-87)"""
    try:
        from cryptography.hazmat.primitives.asymmetric import mldsa, mlkem  # noqa: F401
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: F401
    except Exception:
        return "the `cryptography` package, 50.0.2 or later, is needed for ML-KEM-1024 and ML-DSA-87"
    return ""


class Identity:
    """One peer's TEMPUS identity: its ML-KEM-1024 key, its token and the address it listens on.

      keyfile   the path of the identity key (PEM, PKCS8, not encrypted), or the key itself (an MLKEM1024PrivateKey of
                the `cryptography` package)
      token     the producer's token for this key, as the producer gave it
      addr      the listen address this peer advertises, "host:port"

    Nothing is refused silently: a key that is not ML-KEM-1024 raises ValueError. Identity.new_key() makes a key and
    Identity.write_key(key, path) writes one as such a file (mode 0600)."""

    def __init__(self, keyfile, token, addr):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import mlkem
        if isinstance(keyfile, (str, bytes, os.PathLike)):
            with open(keyfile, "rb") as f:
                key = serialization.load_pem_private_key(f.read(), password=None)
        else:
            key = keyfile
        if not isinstance(key, mlkem.MLKEM1024PrivateKey):
            raise ValueError("the identity key is not an ML-KEM-1024 key")
        self.key = key
        self.pub = pqnoise.public_bytes(key)
        self.peer_id = peer_id(self.pub)
        self.token = bytes(token)
        self.addr = addr

    @staticmethod
    def new_key():
        return pqnoise.new_identity()

    @staticmethod
    def write_key(key, path):
        from cryptography.hazmat.primitives import serialization
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(pem)

    def descriptor(self, addr=None):
        addr = self.addr if addr is None else addr
        if addr is None:
            raise ValueError("this identity has no listen address (design OQ-15: every peer has one)")
        return descriptor(self.peer_id, self.pub, addr, self.token)

    def advert(self, addr=None):
        return advert(self.descriptor(addr))

    def entry(self, age=0, addr=None):
        return (age, self.descriptor(addr))


# ---------------------------------------------------------------- outcomes (plain values)
def _show(v):
    if isinstance(v, (bytes, bytearray)):
        return bytes(v).hex()
    if isinstance(v, dict):                                   # a descriptor, or a map of a frame this side does not know
        if Atom("id") in v and isinstance(v[Atom("id")], bytes):
            return v[Atom("id")][:8].hex()
        return "{" + ",".join("%s=%s" % (k, _show(v[k])) for k in sorted(v)) + "}"
    if (isinstance(v, tuple) and len(v) == 2 and isinstance(v[0], int) and not isinstance(v[0], bool)
            and isinstance(v[1], dict) and Atom("id") in v[1]):   # an entry: (age, descriptor)
        return "%d:%s" % (v[0], _show(v[1]))
    if isinstance(v, tuple):                                  # a tuple of a TRUST frame
        return "(" + ",".join(_show(x) for x in v) + ")"
    if isinstance(v, list):
        return "[" + ",".join(_show(x) for x in v) + "]"
    if isinstance(v, ImproperList):
        return "[" + ",".join(_show(x) for x in v.items) + "|" + _show(v.tail) + "]"
    if isinstance(v, Pairs):
        return "{" + ",".join("%s=%s" % (_show(k), _show(x)) for k, x in v.pairs) + "}"
    if isinstance(v, BitString):
        return "%s:%d" % (v.data.hex(), v.bits)
    if isinstance(v, Opaque):
        return "#" + v.data.hex()
    if isinstance(v, int) and not isinstance(v, bool) and abs(v) >= 2 ** 64:   # beyond 64 bits: its magnitude in hex
        mag = abs(v)
        return ("-" if v < 0 else "") + "0x" + mag.to_bytes((mag.bit_length() + 7) // 8, "big").hex()
    return str(v)


class Outcome:
    """What happened on one connection, as plain values.

    what    "reply"        dialing: a reply frame arrived (kind, fields, body)
            "served"       listening: the peer was admitted and its request read (kind, fields, body); `sent` says what
                           went back
            "key_rotated"  the peer answered this side's advert with key_rotated; `kid` is the kid it named
            "refused"      THIS side refused the peer or its frame; `reason` says why ("key_rotated": this side sent the frame)
            "closed"       the connection closed before the exchange was complete
            "timeout"      nothing came within the time allowed
            "handshake_failed"  no tempus/2 session: the PQNoise handshake failed (dialing: the peer is not the holder
                           of the key dialed), or a sealed message did not open
            "unreachable"  dialing: no TCP connection
    stage   where it ended: "handshake", "advert", "request", "reply", "done"
    advert  the peer's descriptor, once its advert was read (also when it was then refused)
    typ     the type in the peer's token, once the advert verified
    """
    __slots__ = ("what", "stage", "reason", "kind", "fields", "body", "advert", "typ", "kid", "sent")

    def __init__(self, what, stage, reason="", kind="", fields=None, body=b"", advert=None, typ="", kid=None, sent=""):
        assert what in OUTCOMES
        self.what, self.stage, self.reason, self.kind, self.fields, self.body = what, stage, reason, kind, fields, body
        self.advert, self.typ, self.kid, self.sent = advert, typ, kid, sent

    def line(self):
        """One deterministic line: nothing of the wall clock, no object addresses."""
        parts = [self.what]
        if self.what not in ("reply", "served"):
            parts.append("at=" + self.stage)
        if self.kind:
            parts.append(self.kind)
            parts += ["%s=%s" % (k, _show(self.fields[k])) for k in sorted(self.fields or {})]
        if self.sent:
            parts.append("sent=" + self.sent)
        if self.kid is not None:
            parts.append("kid=" + self.kid.hex())
        if self.advert is not None:
            parts.append("peer=" + _show(self.advert))
        if self.typ:
            parts.append("typ=" + self.typ)
        if self.reason:
            parts.append('reason="%s"' % self.reason)
        return " ".join(parts)

    __repr__ = line


def result_value(out):
    """the value of a TRUST result an Outcome carries, or None when the reply is no result"""
    return out.fields.get("value") if out.kind == "result" else None


# ---------------------------------------------------------------- the session
class LinkRefused(Exception):
    """No tempus/2 session. `event` and `what` are the node's audit event and text for it."""

    def __init__(self, event, what):
        Exception.__init__(self, what)
        self.event, self.what = event, what


PQ_REFUSED = "the session engine refused a handshake message or a transport message; the connection is closed"
PQ_TIMEOUT = "the handshake was not finished in time; the connection is closed"


class Link:
    """An established tempus/2 session: the session, and the peer's key (1568 bytes), which the peer has proved it
    holds in both positions (a listener's Link exists only once the dialer's first transport message has opened)."""
    __slots__ = ("session", "peer_key", "server")

    def __init__(self, session, peer_key, server):
        self.session, self.peer_key, self.server = session, peer_key, server

    def established(self):
        """the text of the node's pq_established audit line"""
        return "Noise_pqIK_MLKEM1024_AESGCM_SHA512, prologue tempus/2, mutual, as %s" % (
            "responder: the initiator's first message opened" if self.server else "initiator")


def pq_open(sock, identity, server, deadline, peer_key=None):
    """The PQNoise handshake of a tempus/2 connection on a connected TCP socket. Dialing (server False): to the holder
    of peer_key, with this peer's token as the payload of message 1. Listening: the handshake, and then the dialer's
    first transport message is read (it stays in the session for the first frame read), so that the key is the
    peer's. Returns a Link; raises LinkRefused (the socket is then closed)."""
    def refused(event, text):
        try:
            sock.close()
        except OSError:
            pass
        return LinkRefused(event, text)

    def arm():
        left = deadline - time.monotonic()
        if left <= 0:
            raise socket.timeout()
        sock.settimeout(left)
    try:
        arm()
        if server:
            session = pqnoise.respond(sock, identity.key, before=arm)
            session.confirm()
        else:
            session = pqnoise.initiate(sock, identity.key, peer_key, identity.token, before=arm)
    except socket.timeout:
        raise refused("pq_handshake_timeout", PQ_TIMEOUT)
    except pqnoise.Closed:
        raise refused("closed_by_peer", "stage handshake")
    except pqnoise.Failed:
        raise refused("pq_refused", PQ_REFUSED)
    return Link(session, session.peer, server)


# ---------------------------------------------------------------- frames on a connection
class Wire:
    """A session with one deadline for all of it; reads and writes answer with values, not exceptions."""

    def __init__(self, session, deadline):
        self.session, self.deadline, self.frames_read, self.open = session, deadline, 0, True
        self._until = None
        session.before = self._arm

    def _arm(self):
        until = self.deadline if self._until is None else min(self._until, self.deadline)
        left = until - time.monotonic()
        if left <= 0:
            raise socket.timeout()
        self.session.sock.settimeout(left)

    def send(self, data):
        """True when the bytes were handed to the socket. A failure is not reported here: the next read says what happened."""
        try:
            self._arm()
            self.session.write(data)
            return True
        except (OSError, pqnoise.Failed):
            return False

    def _fail(self, exc):
        if isinstance(exc, socket.timeout):
            return "timeout", ""
        if isinstance(exc, pqnoise.Failed) and not isinstance(exc, pqnoise.Closed):
            return ("handshake_failed" if self.frames_read == 0 else "closed"), str(exc)
        return "closed", ""

    def read(self):
        """("frame", body) | ("oversize", "") | ("closed", why) | ("timeout", "") | ("handshake_failed", why). A frame
        above the ceiling is refused from its length alone: no byte of its body is read."""
        try:
            size = struct.unpack(">I", self.session.read(4))[0]
            if size > FRAME_MAX:
                return "oversize", ""
            body = self.session.read(size)
        except (OSError, pqnoise.Failed) as exc:
            return self._fail(exc)
        self.frames_read += 1
        return "frame", body

    def watch(self, seconds):
        """Send nothing and read for that long: "closed" when the peer closed in that time, else "timeout"."""
        self._until = time.monotonic() + seconds
        try:
            while True:
                self.session.read_some()
        except socket.timeout:
            return "timeout"
        except (OSError, pqnoise.Failed):
            return "closed"
        finally:
            self._until = None

    def drain(self):
        """Read and drop what the peer still sends, until it closes or the connection's bound passes (after a
        key_rotated frame: closing with the peer's bytes unread could reset the connection and destroy the frame)."""
        return self.watch(max(0.0, self.deadline - time.monotonic()))

    def close(self):
        """Close so that what was last written arrives: TCP end of writing, then read to the peer's end (at most
        LINGER seconds). Closing with unread bytes would send a TCP reset, which can destroy a frame (a key_rotated,
        a reply) the peer has not yet read. A tempus/2 frame carries its length, so a stream cut short is seen as
        one: the session needs no closing message of its own."""
        if not self.open:
            return
        self.open = False
        sock = self.session.sock
        try:
            sock.shutdown(socket.SHUT_WR)
            until = time.monotonic() + LINGER
            while True:
                left = until - time.monotonic()
                if left <= 0:
                    break
                sock.settimeout(left)
                if not sock.recv(65536):
                    break
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass


# ---------------------------------------------------------------- admission on a connection
class Ended(Exception):
    """A connection ended before the peer was admitted, or a frame was refused. event and what are the node's audit
    event and text; phase is where ("advert", "request", "reply"); peer is the peer's descriptor once its advert
    was read; kid is the kid a key_rotated frame of the PEER named (event "key_rotated_received"); proved says
    whether the peer's token had been verified when it ended."""

    def __init__(self, event, what, phase, peer=None, kid=None, proved=False):
        Exception.__init__(self, what)
        self.event, self.what, self.phase, self.peer, self.kid, self.proved = event, what, phase, peer, kid, proved


ROTATED_TEXT = "the peer's token is under another kid; it was told the current one"


class Admitted:
    """An admitted peer: its descriptor, the fields of its token, and its peer id's index in the whitelist (-1)."""
    __slots__ = ("d", "fields", "index")

    def __init__(self, d, fields, index):
        self.d, self.fields, self.index = d, fields, index

    @property
    def typ(self):
        return self.fields["typ"]


def read_frame(wire, phase, peer=None, proved=False):
    """the next frame's body, or Ended: a frame above the ceiling (protocol_error), a close (closed_by_peer), the
    connection's bound (timeout)"""
    what, value = wire.read()
    if what == "frame":
        return value
    if what == "oversize":
        raise Ended("protocol_error", "frame refused before decoding: too_large", phase, peer, proved=proved)
    if what == "timeout":
        raise Ended("timeout", "stage " + phase, phase, peer, proved=proved)
    raise Ended("closed_by_peer", "stage " + phase, phase, peer, proved=proved)


def _decoded(body, want, count, wrong, event, phase, peer, proved=False, atoms=NODE_ATOMS):
    """the fields of a body that must be of kind `want`"""
    try:
        kind, fields = read_body(body, count)
    except Refused as why:
        text = str(why) if kind_of(body, atoms) == want else wrong
        raise Ended(event, text, phase, peer, proved=proved)
    if kind != want:
        raise Ended(event, wrong, phase, peer, proved=proved)
    return fields


def admit(wire, link, identity, verifier, rotated=None, atoms=NODE_ATOMS):
    """Admission, the same at both ends (semp-pqnoise.md 14.12; design sections 4 and 5), in the node's order: this
    side's advert at once (a dialer's is the first transport message of the session; a listener has read that message
    by now, see pq_open); the peer's advert, checked against the key of the handshake (a token under another kid is
    answered with the one key_rotated frame, and what the peer still sends is then read and dropped until it closes).
    There is no challenge and no response: the session is the proof of possession. Returns Admitted or raises Ended.
    rotated, when given, is called with the peer's descriptor when the key_rotated frame has been sent, before the wait
    for the peer's close. atoms: the atoms the node holds (bees_tempus_codec.NODE_ATOMS and those its application
    uses), for the walk of each frame.

    A peer that refuses THIS side's token under another kid says so with a key_rotated frame where its next frame is
    read: see rotated_or (a dialer reads it in place of the reply, a listener in place of the request)."""
    wire.send(frame(identity.advert()))
    body = read_frame(wire, "advert")
    theirs = _decoded(body, "advert", ENTRIES_MAX, "the first frame is not an advert", "protocol_error", "advert", None,
                      atoms=atoms)["d"]
    try:
        fields, index = verifier.check_advert(theirs, link.peer_key)
    except Refused as why:
        if why.event == "key_rotated":
            wire.send(frame(key_rotated(verifier.kid)))
            if rotated is not None:
                rotated(theirs)
            wire.drain()
            raise Ended("key_rotated", ROTATED_TEXT, "advert", theirs)
        raise Ended(why.event or "admission_refused", str(why), "advert", theirs)
    return Admitted(theirs, fields, index)


def rotated_or(body, phase, peer, atoms=NODE_ATOMS):
    """The body of the frame read after admission, unless it is the peer's key_rotated frame: then Ended, event
    "key_rotated_received", with the kid the peer named."""
    if kind_of(body, atoms) != "key_rotated":
        return body
    kid = _decoded(body, "key_rotated", ENTRIES_MAX, "not a key_rotated frame", "protocol_error", phase, peer, True, atoms)["kid"]
    raise Ended("key_rotated_received", "the peer says this node's token is under another kid than its current one",
                phase, peer, kid, True)


def check_reply(verifier, request, body, count):
    """The reply to a request this side sent: (kind, fields), or Refused. A reply must be the reply of its request:
      a shuffle        a shuffle_reply for the same store, at most `count` entries (the shuffle length)
      a sample of n    a sample_reply for the same store, at most n entries
      a call           a result with the same req_id (a cast has no reply at all)
    and every entry of it must verify (Verifier.check_entries) before any is used. `request` is the body sent."""
    try:
        asked, afields = read_any(request, ENTRIES_MAX)
    except Refused:
        asked, afields = "undecoded", {}
    kind, fields = read_any(body, ENTRIES_MAX)
    if kind == "undecoded":
        raise Refused(fields["why"], "protocol_error")
    want = {"shuffle": "shuffle_reply", "sample": "sample_reply", "call": "result"}.get(asked)
    if want is None or kind != want:
        raise Refused("the reply is not the reply of the request" if want else "the request has no reply", "protocol_error")
    if kind == "result":
        if fields.get("req_id") != afields.get("req_id"):
            raise Refused("the result is for another req_id", "protocol_error")
        return kind, fields
    if fields["store"] != afields["store"]:
        raise Refused("the reply is for another store", "protocol_error")
    most = min(count, afields["n"]) if asked == "sample" else count
    if len(fields["entries"]) > most:
        raise Refused("more entries than were asked for" if asked == "sample" and len(fields["entries"]) <= count
                      else "more entries than the shuffle length", "protocol_error")
    verifier.check_entries(fields["store"], fields["entries"])
    return kind, fields


def _addr(text):
    host, _, port = text.rpartition(":")
    return host, int(port)


def _outcome(what, stage, reason="", peer=None, typ=""):
    return Outcome(what, stage, reason, advert=peer, typ=typ)


def _ended(why):
    """an Ended as an Outcome of this module's callers"""
    if why.event == "key_rotated_received":
        out = _outcome("key_rotated", why.phase, peer=why.peer)
        out.kid = why.kid
        return out
    if why.event == "timeout":
        return _outcome("timeout", why.phase, peer=why.peer)
    if why.event == "closed_by_peer":
        return _outcome("closed", why.phase, peer=why.peer)
    return _outcome("refused", why.phase, "key_rotated" if why.event == "key_rotated" else why.what, why.peer)


def dial(addr, key, identity, verifier, request, *, timeout, shuffle_length):
    """Connect to the TEMPUS peer at "host:port" whose public key is `key` (1568 bytes: a sentinel's from the
    configuration, any other peer's from its descriptor), be admitted, send ONE request body (shuffle(), sample(), or
    TRUST's call or cast for a bridge) and read its one reply, which is checked against the request and whose entries
    are verified (check_reply). Returns an Outcome. `timeout` (seconds) is one bound for the whole connection and
    `shuffle_length` the most entries a frame may hold in the network joined; neither has a default. A cast has no
    reply: its outcome is "closed" at stage "reply" when the bridge closes, which says nothing of what the bridge did.
    Only the holder of `key` can complete the handshake, so the peer reached is the peer meant: its id is the SHA-512
    of `key`. A key that is not 1568 bytes is refused before anything is dialed, "unreachable" at "handshake"."""
    if len(key) != pqnoise.EKLEN:
        return Outcome("unreachable", "handshake", "the peer's key is not 1568 bytes")
    deadline = time.monotonic() + timeout
    try:
        sock = socket.create_connection(_addr(addr), timeout=timeout)
    except socket.timeout:
        return Outcome("timeout", "handshake")
    except OSError:
        return Outcome("unreachable", "handshake")
    try:
        link = pq_open(sock, identity, False, deadline, bytes(key))
    except LinkRefused as why:
        return Outcome("timeout" if why.event == "pq_handshake_timeout" else "handshake_failed", "handshake", why.what)
    wire = Wire(link.session, deadline)
    try:
        peer = admit(wire, link, identity, verifier)
        wire.send(frame(request))
        body = rotated_or(read_frame(wire, "reply", peer.d, True), "reply", peer.d)
    except Ended as why:
        wire.close()
        return _ended(why)
    wire.close()
    try:
        kind, fields = check_reply(verifier, request, body, shuffle_length)
    except Refused as why:
        out = Outcome("refused", "reply", str(why), advert=peer.d, typ=peer.typ)
        out.body = body
        return out
    return Outcome("reply", "done", kind=kind, fields=fields, body=body, advert=peer.d, typ=peer.typ)


class Request:
    """What a Listener's handler is given: the request's kind and fields (a shuffle's entries are verified), its bytes,
    the admitted peer's descriptor and token type, and the number of the connection (0 for the first accepted)."""
    __slots__ = ("kind", "fields", "body", "advert", "typ", "index")

    def __init__(self, kind, fields, body, advert, typ, index):
        self.kind, self.fields, self.body, self.advert, self.typ, self.index = kind, fields, body, advert, typ, index


class Listener:
    """The listening position for a program that is a TEMPUS peer but not a node: a thread accepts connections on
    host:port, and each connection, in its own thread, is admitted, has ONE request read (a shuffle or a sample; the
    entries of a shuffle are verified; anything else is refused with no reply) and is answered by handler(Request),
    which returns the reply body (bytes) or None (close with no reply). Every connection ends as one Outcome, kept in
    accept order: outcomes(count) waits for them. timeout (seconds, one bound per connection) and shuffle_length have
    no default. A peer with any ML-KEM-1024 key can complete the handshake; admission decides."""

    def __init__(self, identity, verifier, handler, *, host, port, timeout, shuffle_length):
        missing = pq_available()
        if missing:
            raise RuntimeError(missing)
        self.identity, self.verifier, self.handler, self.timeout = identity, verifier, handler, timeout
        self.shuffle_length = shuffle_length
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
        except Exception as exc:                     # a fault of this module or of the handler, never the peer's doing
            out = Outcome("closed", "handshake", "internal error: %s: %s" % (type(exc).__name__, exc))
            try:
                sock.close()
            except OSError:
                pass
        with self._changed:
            self._done[index] = out
            self._changed.notify_all()

    def _serve(self, sock, index):
        deadline = time.monotonic() + self.timeout
        try:
            link = pq_open(sock, self.identity, True, deadline)
        except LinkRefused as why:
            return Outcome("timeout" if why.event == "pq_handshake_timeout" else "handshake_failed", "handshake", why.what)
        wire = Wire(link.session, deadline)
        try:
            peer = admit(wire, link, self.identity, self.verifier)
            body = rotated_or(read_frame(wire, "request", peer.d, True), "request", peer.d)
            try:
                kind, fields = read_body(body, self.shuffle_length)
                if kind not in ("shuffle", "sample"):
                    raise Refused("not a request: %s" % kind)
                if kind == "shuffle":
                    self.verifier.check_entries(fields["store"], fields["entries"])
            except Refused as why:
                raise Ended(why.event or "protocol_error", str(why), "request", peer.d, proved=True)
        except Ended as why:
            wire.close()
            return _ended(why)
        answer = self.handler(Request(kind, fields, body, peer.d, peer.typ, index))
        if answer is not None:
            wire.send(frame(bytes(answer)))
        wire.close()
        return Outcome("served", "done", kind=kind, fields=fields, body=body, advert=peer.d, typ=peer.typ,
                       sent="reply" if answer is not None else "nothing")
