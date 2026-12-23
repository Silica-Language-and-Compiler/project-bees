"""The Python TEMPUS extension: admission (development-plan/semp-pqnoise.md 14.12; tempus-design.md section 4).

What one peer checks of another, in the order the BEES TEMPUS node checks it (src/tempus/dangerous_bees_tempus_conn.
silica and bees_tempus_admit.silica), with the node's audit events and reason texts:

  an advert   the channel binding first: the advert's `pub` is the key of the PQNoise handshake, the ML-KEM-1024 key
              the peer proved it holds (binding_refused). Then the token: its structure; its `kid` is the current one
              (key_rotated: the one refusal a peer is told); the time, nbf - skew <= now < exp + skew; its `sub` is
              the advert's `pub` (admission_refused). Then the tempus whitelist rule, both ways: a token that says
              tempus_bridge or tempus_sentinel needs a peer id of the whitelist, and a peer id of the whitelist needs
              such a token (whitelist_reject). Then the two key operations: the advert's `id` is the SHA-512 of its
              `pub`, and the producer's signature on the token verifies (admission_refused).
  an entry    of a shuffle, a shuffle reply or a sample reply: the same token rules with the type of the store the
              frame names, the identity hash and the producer's signature. No connection is needed.

There is no proof of possession of its own in tempus/2: the handshake is the proof. A peer that sealed a transport
message holds the key the handshake carried.

The tempus whitelist is a list of peer ids. A peer id is the SHA-512 of a peer's public key, 64 bytes.

The producer signs with ML-DSA-87, with the context "tempus/2 token": a token is the 4627-byte signature and then the
payload it signs.

Nothing here reads a clock: the caller gives the time in whole seconds since 1970 UTC. ML-DSA-87 is the `cryptography`
package's (OpenSSL's); SHA-512 is hashlib's.
"""
import hashlib

from bees_tempus_codec import Atom, Refused, TYPES, check_descriptor, peer_id, read_token

ROTATED = "key_rotated"


TOKEN_CONTEXT = b"tempus/2 token"
PRODUCER_PUB_BYTES = 2592      # an ML-DSA-87 public key


def _mldsa():
    from cryptography.hazmat.primitives.asymmetric import mldsa
    return mldsa


def token_rules(d, kid, now, skew, want=None):
    """The token rules that need no key operation, in the node's order (bees_tempus_admit@pre): the token's structure;
    the kid (judged first: a token under another key is answered key_rotated whatever else is wrong with it); the
    time; sub; and, when `want` names a store, the token's typ. Returns (fields, payload, signature)."""
    fields, payload, sig = read_token(d[Atom("token")])
    if fields["kid"] != kid:
        raise Refused(ROTATED, ROTATED)
    if now < fields["nbf"] - skew:
        raise Refused("the token is not valid yet", "admission_refused")
    if now >= fields["exp"] + skew:
        raise Refused("the token has expired", "admission_refused")
    if fields["sub"] != d[Atom("pub")]:
        raise Refused("sub is not the peer's key", "admission_refused")
    if want is not None and fields["typ"] != want:
        raise Refused("typ is not the store's type", "admission_refused")
    return fields, payload, sig


def whitelist_why(typ, index):
    """The tempus whitelist rule (rulings OQ-3 and NQ-4): "" or why the peer is refused. index: where the peer's
    id is in the whitelist, -1 when it is not there."""
    if typ == "tempus_edge":
        return ("a peer id of the tempus whitelist with a token whose typ is not tempus_bridge or tempus_sentinel"
                if index >= 0 else "")
    return ("a tempus_bridge or tempus_sentinel token with a peer id that is not in the tempus whitelist"
            if index < 0 else "")


class Verifier:
    """What this side needs to check another. Every value is required; none has a default.

      producer_pub  the producer's current public key: ML-DSA-87, 2592 raw bytes
      kid           its key identifier, 1 to 64 bytes (text is taken as its bytes)
      now           the time for token checks in whole seconds since 1970 UTC: a number, or a function of no
                    arguments that returns one
      skew          the clock difference allowed, in seconds
      whitelist     the tempus whitelist: a sequence of peer ids (64 bytes each), in the order the
                    audit lines number them. An empty one accepts no bridge and no sentinel. None means that the rule
                    is not applied at all: only for a program that never treats a peer as a bridge or a sentinel,
                    because without the rule any holder of such a token is believed.
    """

    def __init__(self, producer_pub, kid, now, skew, whitelist):
        self.producer_pub = bytes(producer_pub)
        if len(self.producer_pub) != PRODUCER_PUB_BYTES:
            raise ValueError("the producer key is 2592 bytes")
        self.producer = _mldsa().MLDSA87PublicKey.from_public_bytes(self.producer_pub)
        self.kid = kid.encode() if isinstance(kid, str) else bytes(kid)
        if not 1 <= len(self.kid) <= 64:
            raise ValueError("the kid is 1 to 64 bytes")
        self.now, self.skew = now, skew
        self.whitelist = None if whitelist is None else [bytes(f) for f in whitelist]

    def clock(self):
        return self.now() if callable(self.now) else self.now

    def whitelist_index(self, pid):
        if self.whitelist is None or pid is None:
            return -1
        try:
            return self.whitelist.index(bytes(pid))
        except ValueError:
            return -1

    def _keyed(self, d, payload, sig, event):
        if peer_id(d[Atom("pub")]) != d[Atom("id")]:
            raise Refused("id is not the SHA-512 of pub", event)
        try:
            self.producer.verify(sig, payload, TOKEN_CONTEXT)
        except Exception:
            raise Refused("the signature does not verify", event)

    def check_advert(self, d, peer_key):
        """A peer's advert on a connection: (the token's fields, the peer id's index in the whitelist or -1).
        peer_key is the key of the handshake: the 1568 bytes the peer proved it holds. Refused otherwise, with the
        node's event and reason; the event "key_rotated" means the caller sends the one key_rotated frame."""
        check_descriptor(d)
        if d[Atom("pub")] != peer_key:
            raise Refused("the advert's pub is not the key of the handshake", "binding_refused")
        fields, payload, sig = token_rules(d, self.kid, self.clock(), self.skew)
        index = self.whitelist_index(peer_id(peer_key))
        if self.whitelist is not None:
            why = whitelist_why(fields["typ"], index)
            if why:
                raise Refused(why, "whitelist_reject")
        self._keyed(d, payload, sig, "admission_refused")
        return fields, index

    def check_entry(self, d, store):
        """One entry of a received shuffle, shuffle reply or sample reply, for the store the frame names: the token's
        fields, or Refused (event entry_refused). A token under another kid is refused like any other here: only an
        advert is answered with key_rotated."""
        if store not in TYPES:
            raise ValueError("store is a peer type")
        try:
            check_descriptor(d)
            fields, payload, sig = token_rules(d, self.kid, self.clock(), self.skew, store)
            self._keyed(d, payload, sig, "entry_refused")
        except Refused as why:
            raise Refused(str(why), "entry_refused")
        return fields

    def check_entries(self, store, entries):
        """Every entry of a frame; one that does not verify refuses the whole frame (design section 10)."""
        for k, (_age, d) in enumerate(entries):
            try:
                self.check_entry(d, store)
            except Refused as why:
                raise Refused("entry %d: %s" % (k, why), "entry_refused")
