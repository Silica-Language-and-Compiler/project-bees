#!/usr/bin/env python3
"""TEST-ONLY fixtures for the TEMPUS admission trial (T4): keys, tokens and descriptors, and the trial's runner.

    bees_tempus_fixtures.py run PROGRAM   from the leaf's directory: runs PROGRAM (trials/t4_tempus_admission's
                                          dangerous_admit) with the cases as its arguments, in nodes/admit (PQC_encrypt
                                          makes its key store where a program runs), and writes dangerous_admit.sout

Everything is made with example_tempus_clients/python/bees_tempus_client.py and the `cryptography` package from fixed
seeds (00..1f the producer, 60..7f the producer's old key, 40..5f another producer; identities 20.. the node and 40..
another key): keys that belong to nobody. A token is NOT the same bytes on every run: ML-DSA-87 signs with fresh
randomness. So no fixture is kept in the tree; the cases are made when the trial runs and are given to the program as
arguments, and what the trial records is one verdict for each case. cases() also says what a correct verifier must
answer for each case, computed here with the Python client's own checks: tools/test_bees_tempus_admission.py compares
that with what the Silica node answered.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "example_tempus_clients", "python"))  # the example Python client
import bees_pqc  # noqa: E402
import bees_tempus_client as c  # noqa: E402

KID, NOW, SKEW = "k1", 1500, 10
ADDR = "127.0.0.1:22801"
STORE = {"tempus_edge": 1, "tempus_bridge": 2, "tempus_sentinel": 3}
PRODUCER, OLD, OTHER_PRODUCER = c.fixture_key(0), c.fixture_key(96), c.fixture_key(64)
PRODUCER_PUB = c.producer_pub(PRODUCER)
NODE_PUB = c.Identity(c.seed_of(32), b"").pub
OTHER_PUB = c.Identity(c.seed_of(64), b"").pub


def cases():
    """A list of dicts: name, the bytes (id, pub, token), want, and `expect` ("" admitted, else why)."""
    out = []

    def desc(name, token, want="tempus_edge", pub=NODE_PUB, pid=None):
        pid = c.peer_id(pub) if pid is None else pid
        out.append({"name": name, "id": pid, "pub": pub, "token": token, "want": STORE[want],
                    "expect": expect_descriptor(pid, pub, token, want)})

    def tok(signer=PRODUCER, kid=KID, sub=NODE_PUB, typ="tempus_edge", nbf=1000, exp=2000):
        return c.make_token(signer, kid, sub, typ, nbf, exp)

    good = tok()
    desc("a good edge token", good)
    desc("expired", tok(exp=1400))
    desc("not valid yet", tok(nbf=1600))
    desc("expired, inside the skew", tok(exp=1495))
    desc("not valid yet, inside the skew", tok(nbf=1505))
    desc("expired at exactly exp plus skew", tok(exp=1490))
    desc("under another kid", tok(signer=OLD, kid="k0"))
    desc("under another kid and expired too", tok(signer=OLD, kid="k0", exp=1400))
    desc("signed by a key that is not the producer's", tok(signer=OTHER_PRODUCER))
    desc("sub is another key", tok(sub=OTHER_PUB))
    desc("a bridge token where an edge is wanted", tok(typ="tempus_bridge"))
    desc("a bridge token where a bridge is wanted", tok(typ="tempus_bridge"), want="tempus_bridge")
    desc("id is not the hash of pub", good, pid=c.peer_id(OTHER_PUB))
    # the payload changed after signing: sub (and the descriptor's pub and id with it) is another key, the signature is the old one
    changed = good.replace(NODE_PUB, OTHER_PUB)
    desc("payload changed after signing", changed, pub=OTHER_PUB)
    # one bit of the signature changed
    desc("signature changed after signing", bytes([good[0] ^ 1]) + good[1:])
    # the producer's own key, but the signature is made without the context every token is signed with, or with another
    payload = c.token_payload(KID, NODE_PUB, "tempus_edge", 1000, 2000)
    desc("signed by the producer without the context", PRODUCER.sign(payload) + payload)
    desc("signed by the producer with another context", PRODUCER.sign(payload, b"tempus/1 token") + payload)
    desc("token cut short", good[:-1])
    return out


def expect_descriptor(pid, pub, token, want):
    """What a correct verifier answers, by the Python client's own checks, in the order design section 4 gives."""
    d = c.descriptor(pid, pub, ADDR, token)
    try:
        c.check_descriptor(d)
        fields, payload, sig = c.read_token(token)
    except c.Refused as why:
        return str(why)
    if fields["kid"] != KID.encode():
        return "key_rotated"
    if NOW < fields["nbf"] - SKEW:
        return "the token is not valid yet"
    if NOW >= fields["exp"] + SKEW:
        return "the token has expired"
    if fields["sub"] != pub:
        return "sub is not the peer's key"
    if fields["typ"] != want:
        return "typ is not the store's type"
    if c.peer_id(pub) != pid:
        return "id is not the SHA-512 of pub"
    try:
        PRODUCER.public_key().verify(sig, payload, c.TOKEN_CONTEXT)
    except Exception:
        return "the signature does not verify"
    return ""


def arguments(cs=None):
    """the trial program's arguments: PRODUCER_PUB NOW, then for each case NAME WANT ID PUB TOKEN (bytes as hex)"""
    out = [PRODUCER_PUB.hex(), str(NOW)]
    for case in cases() if cs is None else cs:
        out += [case["name"], str(case["want"]), case["id"].hex(), case["pub"].hex(), case["token"].hex()]
    return out


def run(program):
    here = os.path.join("nodes", "admit")
    os.makedirs(here, exist_ok=True)
    store = os.path.join(here, "pqc_keys.sildat")
    if os.path.exists(store):
        bees_pqc.forget([store])
    name = os.path.basename(program)
    try:
        p = subprocess.Popen([os.path.abspath(program)] + arguments(), cwd=here, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        lines = []
        for raw in p.stdout:
            lines.append(raw.decode("utf-8", "replace"))
            if raw.strip() == b"done":
                break
        try:
            p.stdin.write(b"exit\n")
            p.stdin.flush()
        except OSError:
            pass
        try:
            lines.append(p.stdout.read().decode("utf-8", "replace"))
            rc = p.wait(timeout=30)
        except subprocess.TimeoutExpired:
            p.kill()
            rc = p.wait()
    finally:
        if os.path.exists(store):
            bees_pqc.forget([store])
    with open(name + ".sout", "w") as f:
        f.write("".join(lines) + "exit=%d\n" % rc)
    return 0


def main(argv):
    if len(argv) == 3 and argv[1] == "run":
        return run(argv[2])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
