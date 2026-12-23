#!/usr/bin/env python3
"""Runs the five nodes of examples/trust_mesh as five operating-system processes and checks what they printed.

    mesh_run.py run        make the five identities, start the nodes, wait until the baton has gone round, tell them to
                           exit; writes mesh.n1.sout ... mesh.n5.sout (each node's output) and mesh.check.sout (the check
                           of all five). The leaf's Makefile compares them with the recorded ones (tools/trial.mk)

Every node is the same program, dangerous_mesh_node, started in a directory of its own (nodes/nK, which holds its key
store) and told who it is and who its peers are (roles/mesh.role says how).

Identities first: each node is run once with `new`. PQC_encrypt makes the node's identity and keeps it; the run prints
the handle, the public key and the fingerprint. A public key is known only when the node that holds it has made it, so
the runner carries each node's public key to the other four. The secret never leaves PQC_encrypt.

Order: nodes 2 to 5 are started first; node 1, which makes the first call, is started when each of them has printed that
it listens. A node is told to exit (the line `exit` on its standard input, which wait_for_exit() reads) when all five have
printed their `done` line and have been quiet for a second. The key stores are removed when the run ends.

A node's recorded output ends at its `done` line. What a node prints after it (its sessions ending when the other nodes
exit) depends on the order in which the processes end, so it is kept in mesh.nK.raw and not compared. The raw output of
the whole run is what mesh.check.sout is computed from. A fingerprint is new in every run, so each is written as
`<fp of nK>`.
"""
import hashlib
import os
import re
import subprocess
import sys
import time
import select

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, "..", "..", "tools")
sys.path.insert(0, TOOLS)
import bees_pqc                     # noqa: E402
import trial_ports                  # noqa: E402
from run_trust_pair import Proc     # noqa: E402  (a program on a pty, its output kept, `exit` on its standard input)

NODES = [1, 2, 3, 4, 5]
LAPS = 2
CAP = 90.0
QUIET = 1.0
EXE = os.path.join(HERE, "dangerous_mesh_node")
STORE = "pqc_keys.sildat"
HANDLE = re.compile(r"^\[trust\] an identity was made and is kept in PQC_encrypt's key store; handle: ([0-9]+)$", re.M)
KEY = re.compile(r"^\[trust\] public key: ([0-9a-f]+)$", re.M)
FP = re.compile(r"^\[trust\] fingerprint: ([0-9a-f]+)$", re.M)
ROOT_EXIT = "[silica] root actor exited (no supervisor)\n"
CALL = re.compile(r"^hop (\d+): n(\d+) called 127\.0\.0\.1:(\d+) mesh:relay\(\[(\d+), (\d+)\]\): (.*)$")
FAILURE = re.compile(r"Silica Actor Failure|no case arm matched|actor_not_found|\{error, |refused|goaway|suspicion fp=|quarantined|TIMEOUT")


def port(k):
    return trial_ports.port("n5_trust_mesh", k)


def done_text(k):
    return "n%d: done" % k


def node_dir(k):
    return os.path.join(HERE, "nodes", "n%d" % k)


def forget():
    stores = [os.path.join(node_dir(k), STORE) for k in NODES]
    problems, _ = bees_pqc.forget([st for st in stores if os.path.exists(st)])
    for p in problems:
        print("mesh_run: " + p)
    return not problems


def provision(k):
    """Node k's first run: PQC_encrypt makes its identity. ({handle, key, fp} or None, what the run printed)."""
    try:
        r = subprocess.run([EXE, "new"], cwd=node_dir(k), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=120)
        out = r.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode("utf-8", "replace") + "the program did not end within 120 s\n"
    h, key, fp = HANDLE.search(out), KEY.search(out), FP.search(out)
    if not (h and key and fp):
        return None, out
    return {"handle": h.group(1), "key": key.group(1), "fp": fp.group(1)}, out


def peer_of(k, i):
    """node k's i-th peer (0 to 3): the node i + 1 on, round the mesh (roles/mesh.role, peer_of)"""
    return (k - 1 + i + 1) % len(NODES) + 1


def node_args(ids, k):
    args = [str(k), ids[k]["handle"], ids[k]["fp"]]
    for i in range(len(NODES) - 1):
        p = ids[peer_of(k, i)]
        args += [p["fp"], p["key"]]
    return args


def start(ids, k):
    return Proc(EXE, os.path.join(HERE, "mesh.n%d.raw" % k), False, node_args(ids, k), node_dir(k))


def run():
    for k in NODES:
        os.makedirs(node_dir(k), exist_ok=True)
    forget()
    ids = {}
    for k in NODES:
        ids[k], out = provision(k)
        if ids[k] is None:
            for n in NODES:
                with open(os.path.join(HERE, "mesh.n%d.sout" % n), "w", encoding="utf-8") as f:
                    f.write("(not started: node %d made no identity)\n%s" % (k, out if n == k else ""))
            with open(os.path.join(HERE, "mesh.check.sout"), "w", encoding="utf-8") as f:
                f.write("node %d made no identity\n" % k)
            forget()
            return 1
    procs = {}
    t0 = time.monotonic()
    capped = False
    for k in NODES[1:]:
        procs[k] = start(ids, k)
    told = False
    while True:
        live = [p for p in procs.values() if not p.closed]
        if not live:
            break
        r, _, _ = select.select([p.master for p in live], [], [], 0.05)
        for p in live:
            if p.master in r:
                p.pump()
            elif p.p.poll() is not None:
                p.closed = True
        now = time.monotonic()
        if 1 not in procs and all("listening on 127.0.0.1:%d" % port(k) in procs[k].text() for k in NODES[1:]):
            procs[1] = start(ids, 1)
        if 1 not in procs and any(procs[k].closed for k in NODES[1:]):
            break                                   # a node ended by itself (a refused boot): node 1 is not started
        if not told and len(procs) == len(NODES) and all(done_text(k) in procs[k].text() for k in NODES) \
                and all(now - p.last >= QUIET for p in procs.values()):
            told = True
            for p in procs.values():
                p.tell_exit()
        if now - t0 > CAP:
            capped = True
            for p in procs.values():
                p.kill()
            break
    for k in NODES:
        if k in procs:
            procs[k].finish()
        else:
            with open(os.path.join(HERE, "mesh.n%d.raw" % k), "w") as f:
                f.write("(not started: the other nodes did not all print that they listen)\n")
    raws = {}
    for k in NODES:
        with open(os.path.join(HERE, "mesh.n%d.raw" % k), encoding="utf-8", errors="replace") as f:
            raws[k] = clean(f.read(), ids)
        with open(os.path.join(HERE, "mesh.n%d.sout" % k), "w", encoding="utf-8") as f:
            f.write(until_done(raws[k], k))
    with open(os.path.join(HERE, "mesh.check.sout"), "w", encoding="utf-8") as f:
        f.write(check(raws, capped, ids))
    forget()
    return 0


def clean(text, ids):
    """what differs between two runs for no reason of the example: addresses, the runtime's root-actor line, wall-clock
    values, and the fingerprints (an identity is made anew for every run)"""
    text = text.replace("\r\n", "\n").replace(ROOT_EXIT, "")
    text = re.sub(r"0x[0-9a-f]{6,}", "0xADDR", text)
    text = re.sub(r"(age_ms|duration_ms|paused_ms)=[0-9]+", r"\1=N", text)
    for k in NODES:
        text = text.replace(ids[k]["fp"], "<fp of n%d>" % k)
    for k in NODES:
        text = text.replace("fp:" + ids[k]["fp"][:16], "fp:<start of fp of n%d>" % k)
    return text


def until_done(text, k):
    out, seen = [], False
    for line in text.split("\n"):
        if seen:
            if line.startswith("exit="):
                out.append(line)
            continue
        out.append(line)
        seen = done_text(k) in line
    return "\n".join(out).rstrip("\n") + "\n"


def check(raws, capped, ids):
    """Every call's line names the hop, the caller and the address called, and its answer is Hop * 100 + Caller * 10 + the
    number of the node that answered: a call counts when the answer is {ok, int N} with the N of the node at that address."""
    n = len(NODES)
    good = {(x, y): 0 for x in NODES for y in NODES if x != y}
    bad, hops = [], []
    for k in NODES:
        for line in raws[k].split("\n"):
            m = CALL.match(line.strip())
            if not m:
                continue
            hop, caller, to_port, a_hop, a_caller, result = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5)), m.group(6)
            y = to_port - port(0)
            want = "{ok, int %d}" % (hop * 100 + caller * 10 + y)
            if caller == k and a_hop == hop and a_caller == caller and (caller, y) in good and result == want:
                good[(caller, y)] += 1
                hops.append(hop)
            else:
                bad.append(line.strip())
    same = sum(1 for k in NODES if hashlib.sha512(bytes.fromhex(ids[k]["key"])).hexdigest() == ids[k]["fp"])
    L = ["examples/trust_mesh: five TRUST nodes over PQNoise session links, every node a server and a client of the other four",
         "identities made, each fingerprint the SHA-512 of its public key (checked here, without PQC_encrypt): %d of %d" % (same, n),
         "calls answered by the right node, caller in rows, server in columns (%d laps, so %d for every pair):" % (LAPS, LAPS),
         "     " + "  ".join("n%d" % y for y in NODES)]
    for x in NODES:
        L.append("n%d   " % x + "  ".join(" -" if x == y else "%2d" % good[(x, y)] for y in NODES))
    pairs = sum(1 for v in good.values() if v == LAPS)
    L.append("directed pairs with every call answered: %d of %d" % (pairs, n * (n - 1)))
    L.append("calls answered: %d of %d" % (sum(good.values()), LAPS * n * (n - 1)))
    L.append("hops in order, none twice, none missing: %s" % ("yes" if sorted(hops) == list(range(1, LAPS * n * (n - 1) + 1)) else "no"))
    L.append("calls with another outcome: %d" % len(bad))
    L.extend("  " + b for b in bad)
    L.append("PQNoise sessions established, n1 to n5: %s" % " ".join(str(sum(1 for line in raws[k].split("\n") if "pq_established" in line)) for k in NODES))
    before = {k: until_done(raws[k], k) for k in NODES}
    L.append("sessions ended before a node's done line: %d" % sum(before[k].count("session.end") for k in NODES))
    L.append("failure lines before a node's done line: %d" % sum(1 for k in NODES for line in before[k].split("\n") if FAILURE.search(line)))
    L.append("nodes that printed their done line: %d of %d" % (sum(1 for k in NODES if done_text(k) in raws[k]), n))
    L.append("nodes that ended with exit=0: %d of %d" % (sum(1 for k in NODES if raws[k].rstrip("\n").endswith("exit=0")), n))
    if capped:
        L.append("the run was stopped at the time limit")
    return "\n".join(L) + "\n"


def main(argv):
    if len(argv) != 2 or argv[1] != "run":
        print(__doc__)
        return 2
    return run()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
