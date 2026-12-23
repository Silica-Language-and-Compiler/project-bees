#!/usr/bin/env python3
"""Run trials/t5_tempus_link: the TEMPUS link between two processes over PQNoise sessions (tempus/2).

    run_tempus_link.py PORT        from the leaf's directory (its Makefile does). Writes identity.sout, and for each pair
                                   NAME.l.sout (the listener) and NAME.d.sout (the dialer)

A node is a working directory (nodes/NAME) and a program that runs there; PQC_encrypt keeps the node's identity in that
directory's key store. The runner:
  1. makes each node's identity by a provisioning run (`new`), and reads the handle, the public key and the peer id it
     prints. It checks each peer id against the SHA-512 of the key with hashlib: a check of PQC_encrypt's hash that does
     not use PQC_encrypt;
  2. is the TEST-ONLY producer: it makes an ML-DSA-87 key (tools/bees_tempus_pq.py, OpenSSL's command line) and signs
     every token the pairs use, each for the public key of the node that presents it;
  3. runs each pair (tools/run_trust_pair.py), giving each program its values as arguments;
  4. writes peer ids as `<id of NAME>` (an identity is new in every run) and removes the key stores.
"""
import hashlib
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bees_pqc          # noqa: E402
import bees_tempus_pq as T   # noqa: E402

PAIR = os.path.join(HERE, "run_trust_pair.py")
STORE = "pqc_keys.sildat"
# the nodes: s the listener (a sentinel), e the edge that dials in pair 1, r another edge (whose advert e relays and
# whose key e dials by mistake), b the bridge that dials in pair 2
NODES = [("s", "dangerous_l"), ("e", "dangerous_d"), ("r", "dangerous_d"), ("b", "dangerous_d")]
NOW = 1500              # the nodes' time for token checks, in seconds: every token is made around it
ROOT_EXIT = "[silica] root actor exited (no supervisor)\n"
NORMAL = re.compile(r"\n?=== Silica Actor Failure ===\n(?:(?!=== End).)*?reason:\s+:normal\n(?:(?!=== End).)*?=== End Silica Actor Failure ===\n\n?", re.S)
LINK_LOST = re.compile(r"\n?=== Silica Actor Failure ===\n(?:(?!=== End).)*?reason:\s+\(:explicit, :link_lost\)\n(?:(?!=== End).)*?"
                       r"dangerous_tcp_carrier_carrier\n(?:(?!=== End).)*?=== End Silica Actor Failure ===\n\n?", re.S)


def node_dir(n):
    return os.path.join("nodes", n)


def forget():
    stores = [os.path.join(node_dir(n), STORE) for n, _ in NODES]
    problems, _ = bees_pqc.forget([s for s in stores if os.path.exists(s)])
    for p in problems:
        print("run_tempus_link: " + p)


def cleaned(text, ids):
    """what differs between two runs for no reason of the trial"""
    text = text.replace("\r\n", "\n").replace(ROOT_EXIT, "")
    text = NORMAL.sub("\n", text)
    text = LINK_LOST.sub("\n", text)
    text = re.sub(r"0x[0-9a-f]{6,}", "0xADDR", text)
    for n, i in sorted(ids.items()):
        text = text.replace(i["id"], "<id of %s>" % n)
    for n, i in sorted(ids.items()):
        text = text.replace("peer=" + i["id"][:16], "peer=<id of %s>" % n)
    # the side whose peer closed learns of it at whichever step it had reached
    text = re.sub(r"^(\[tempus audit\] closed_by_peer) peer=[^ ]+ stage [a-z]+", r"\1 peer=(any) stage (any)", text, flags=re.M)
    return "\n".join(l for l in text.split("\n") if l.strip()) + "\n"


def rewrite(name, ids):
    path = name + ".sout"
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        text = "(no output was written)\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(cleaned(text, ids))


def identities():
    ids, lines = {}, []
    for n, prog in NODES:
        i, out = T.provision(prog, node_dir(n))
        if i is None:
            lines.append("node %s: NO IDENTITY\n%s" % (n, out))
            continue
        ids[n] = i
        key = bytes.fromhex(i["key"])
        same = hashlib.sha512(key).hexdigest() == i["id"]
        lines.append("node %s: handle %s, a public key of %d bytes, the peer id is the SHA-512 of the key: %s\n"
                     % (n, i["handle"], len(key), "yes" if same else "NO"))
    with open("identity.sout", "w", encoding="utf-8") as f:
        f.write("".join(lines))
    return ids if len(ids) == len(NODES) else None


def pair(ids, name, port, expect, dialer, pair_no, listener_args, dialer_args):
    cmd = [sys.executable, PAIR, "dangerous_l", name + ".l.sout", "listening on 127.0.0.1", "dangerous_d", name + ".d.sout", "done",
           "--cap", "90", "--settle", "--server-cwd", node_dir("s"), "--client-cwd", node_dir(dialer)]
    for a in [str(port), str(expect)] + listener_args:
        cmd.append("--server-arg=" + a)
    for a in [str(port), str(pair_no)] + dialer_args:
        cmd.append("--client-arg=" + a)
    if subprocess.run(cmd).returncode != 0:
        print("run_tempus_link: pair %s: a run failed" % name)
    rewrite(name + ".l", ids)
    rewrite(name + ".d", ids)


def main():
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        print(__doc__)
        return 2
    port = int(sys.argv[1])
    for n, _ in NODES:
        os.makedirs(node_dir(n), exist_ok=True)
    forget()
    ids = identities()
    if ids is None:
        for name in ("pair1.l", "pair1.d", "pair2.l", "pair2.d"):
            with open(name + ".sout", "w") as f:
                f.write("(not run: a node made no identity)\n")
        forget()
        return 1
    with tempfile.TemporaryDirectory(prefix="bees_tempus_producer_") as d:
        prod, old = T.Producer(d, "producer"), T.Producer(d, "old")
        key = {n: bytes.fromhex(ids[n]["key"]) for n in ids}
        tok = lambda p, kid, n, typ, nbf, exp: p.token(kid, key[n], typ, nbf, exp).hex()   # noqa: E731
        ppub = prod.pub.hex()
        s = ids["s"]
        listener = [s["handle"], s["key"], s["id"], tok(prod, "k1", "s", "tempus_sentinel", 1000, 2000), ppub, ids["b"]["id"], str(NOW)]

        def dial(n, a, b, c="", dd="", other=None):
            i = ids[n]
            o = ids[other] if other else {"key": "", "id": ""}
            return [i["handle"], i["key"], i["id"], s["key"], s["id"], ppub, str(NOW), a, b, c, dd, o["key"], o["id"],
                    tok(prod, "k1", other, "tempus_edge", 1000, 2000) if other else ""]

        pair(ids, "pair1", port, 8, "e", 1, listener,
             dial("e", tok(prod, "k1", "e", "tempus_edge", 1000, 2000), tok(prod, "k1", "e", "tempus_bridge", 1000, 2000),
                  tok(old, "k0", "e", "tempus_edge", 1000, 2000), tok(prod, "k1", "e", "tempus_edge", 1000, 1400), other="r"))
        pair(ids, "pair2", port + 1, 2, "b", 2, listener,
             dial("b", tok(prod, "k1", "b", "tempus_bridge", 1000, 2000), tok(prod, "k1", "b", "tempus_edge", 1000, 2000)))
    forget()
    return 0


if __name__ == "__main__":
    sys.exit(main())
