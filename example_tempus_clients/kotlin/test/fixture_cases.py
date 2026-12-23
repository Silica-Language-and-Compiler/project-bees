#!/usr/bin/env python3
"""TEST ONLY. The keys and tokens the Kotlin tests are compared with, made by another implementation: the Python
extension's test support (example_tempus_clients/python/testing/bees_tempus_testing.py) and the `cryptography` package.

    fixture_cases.py OUT_FILE          writes the cases; OUT_FILE's directory also gets python-key.pem, the identity key
                                       of seed 32 as the Python extension writes a key file
    fixture_cases.py verify IN_FILE    reads what the Kotlin tests made (test/TestMain.kt writes it) and checks it with
                                       the Python extension: a key from the same seed, a key file, a token

OUT_FILE holds one case in each line, its fields parted by `|`, bytes as hex:
    producer|FIRST|PUB                 the ML-DSA-87 public key of the producer key whose seed begins with FIRST
    kem|FIRST|PUB                      the ML-KEM-1024 public key of the identity key whose seed begins with FIRST
    token|PUB|TOKEN                    a token the test producer signed for the identity of seed 32 (k1, tempus_edge,
                                       1000 to 2000), and that identity's public key
    keyfile|PATH|PUB                   an identity key file the Python extension wrote, and its public key
    values|KID|NOW|SKEW|ADDR|PRODUCER  the fixed values of the admission cases
    admit|NAME|WANT|ID|PUB|TOKEN       the cases of trials/t4_tempus_admission (tools/bees_tempus_fixtures.py): the
                                       same kinds of bytes the Silica node was given when its golden was recorded
A token is not the same bytes twice (ML-DSA signs with fresh randomness), so the file is made anew for every test run.
Nothing here is part of the extension.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "example_tempus_clients", "python"))
import bees_tempus_client as c  # noqa: E402
import bees_tempus_fixtures as fx  # noqa: E402


def write(out):
    lines = ["# written by test/fixture_cases.py; see its text"]
    for first in (0, 64, 96, 128):
        lines.append("producer|%d|%s" % (first, c.producer_pub(c.fixture_key(first)).hex()))
    for first in (32, 64, 128, 160, 176, 192, 208, 224):
        lines.append("kem|%d|%s" % (first, c.Identity(c.seed_of(first), b"").pub.hex()))
    me = c.fixture_identity(32, "tempus_edge", 1000, 2000)
    lines.append("token|%s|%s" % (me.pub.hex(), me.token.hex()))
    path = os.path.join(os.path.dirname(os.path.abspath(out)), "python-key.pem")
    os.replace(me.write_pem(os.path.dirname(os.path.abspath(out))), path)
    lines.append("keyfile|%s|%s" % (path, me.pub.hex()))
    lines.append("values|%s|%d|%d|%s|%s" % (fx.KID, fx.NOW, fx.SKEW, fx.ADDR, fx.PRODUCER_PUB.hex()))
    for case in fx.cases():
        lines.append("admit|%s|%d|%s|%s|%s" % (case["name"], case["want"], case["id"].hex(), case["pub"].hex(), case["token"].hex()))
    with open(out, "w") as f:
        f.write("\n".join(lines) + "\n")
    return 0


def verify(path):
    """IN_FILE: `pub|FIRST|PUB` the public key Kotlin made of the seed; `keyfile|PATH|PUB` a key file Kotlin wrote;
    `token|PUB|TOKEN` a token Kotlin signed with the test producer's key (k1, tempus_edge, 1000 to 2000)."""
    import bees_tempus_peer as peer
    bad, n = [], 0
    with open(path) as f:
        for line in f:
            p = line.rstrip("\n").split("|")
            n += 1
            if p[0] == "pub":
                if c.Identity(c.seed_of(int(p[1])), b"").pub.hex() != p[2]:
                    bad.append("the public key of seed %s is not the Python extension's" % p[1])
            elif p[0] == "keyfile":
                if peer.Identity(p[1], b"", "127.0.0.1:1").pub.hex() != p[2]:
                    bad.append("the key file %s is not read as the same key" % p[1])
                if os.stat(p[1]).st_mode & 0o777 != 0o600:
                    bad.append("the key file %s is not mode 0600" % p[1])
            elif p[0] == "token":
                pub, token = bytes.fromhex(p[1]), bytes.fromhex(p[2])
                d = c.descriptor(c.peer_id(pub), pub, "127.0.0.1:1", token)
                try:
                    fields = c.Verifier(c.producer_pub(), "k1", 1500, 10).check_entry(d, "tempus_edge")
                    if fields["sub"] != pub:
                        bad.append("the token's sub is not the key")
                except c.Refused as why:
                    bad.append("the Python extension refuses the token Kotlin signed: %s" % why)
            else:
                bad.append("a line of no kind: %s" % p[0])
    for b in bad:
        print("FAIL  made by Kotlin, checked by the Python extension: %s" % b)
    print("[kotlin fixtures, checked by the Python extension] %d checked, %d failed" % (n, len(bad)))
    return 1 if bad or n < 3 else 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "verify":
        sys.exit(verify(sys.argv[2]))
    if len(sys.argv) == 2:
        sys.exit(write(sys.argv[1]))
    print(__doc__)
    sys.exit(2)
