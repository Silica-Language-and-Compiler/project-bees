#!/usr/bin/env python3
"""Run a trial of TRUST between BEES nodes over PQNoise session links (development-plan/semp-pqnoise.md 14.7):
trials/n6_trust_pq, described here, and trials/n7_trust_mux_pq (sessions; its nodes and pairs are in TRIALS below).

    run_trust_pq.py PORT        started in the trial leaf, whose name says which trial; PORT is node a's port
                                (tools/trial_ports.py)

A NODE is a working directory under nodes/ and the program that runs there: the directory holds the node's key store
(PQC_encrypt's pqc_keys.sildat), and on macOS a key store can be opened only by the program that wrote it. So each node
below is one program in one directory:

    a    dangerous_s_main       the server
    an   dangerous_s_negative   the server with the operator who resets whitelist entry 0 after 9 s
    b    dangerous_c_scenario   the client the whitelist lists first, permitted the demo service's functions
    bn   dangerous_c_negative   the same place in the whitelist, for the negative suite
    n    dangerous_c_scenario   listed second, permitted nothing
    u    dangerous_c_scenario   not listed
    x    dangerous_c_scenario   not listed; it presents node b's fingerprint

FIRST every node is run once with the argument `new`: it makes its identity in PQC_encrypt, which keeps it, and prints
the handle, the public key and the fingerprint. This runner checks that the fingerprint is the SHA-512 of the key
(hashlib: a check that is independent of PQC_encrypt's hash). No secret is ever outside PQC_encrypt.

THEN the pairs, each program given its own handle and fingerprint and its peers' fingerprints and keys as arguments
(trials/n6_trust_pq/roles/keys.role). Every connection therefore uses identities that came back from the key store, never
ones made in the same run. The outputs, in the leaf:

    identity.sout            what a provisioning run prints, and one line for each node
    scenario.a/.b.sout       N3's scenario set: a call on the hello path, one on the token fast path, a cast, a binary
    negative.a/.b.sout       N3's negative suite, steps 2 to 16, the raw peers on session links (nodes an and bn)
    unlisted.a/.b.sout       node u calls: its fingerprint is not in the whitelist; closed before any KEM work
    wrongkey.a/.b.sout       node x is started as node b (b's fingerprint, its own identity): its start is refused,
                             because the fingerprint is not the SHA-512 of its key, and node a hears nothing
    badkey.a.sout            node a is started with a second whitelist entry whose key is 1568 bytes of 255 (its
                             fingerprint is the SHA-512 of those bytes): its start is refused, because the key is not
                             one ML-KEM-1024 may use (FIPS 203, section 7.2; PQC_encrypt's :pqc_session_check_peer_key)
    nospec.a/.b.sout         node n calls: authenticated, listed, and permitted nothing
    wrongpin.a/.b.sout       node b calls node a's address with node n's key pinned to it: the handshake fails at node a
    silent.a.sout            three peers that are not nodes, by plain sockets: one sends nothing (the handshake's
                             time bound), one a first frame with an unknown fingerprint, one node b's fingerprint and
                             bytes that are no handshake message

Fingerprints differ on every run, so in the outputs a node's fingerprint is written <fp of NODE>. Each output ends with
exit=STATUS. The key stores are taken away at the start and at the end (tools/bees_pqc.py forget), so a run begins from
none and leaves none; nodes/ itself stays (empty directories).
"""
import hashlib
import os
import re
import select
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bees_pqc  # noqa: E402
import run_trust_pair  # noqa: E402

PAIR = os.path.join(HERE, "run_trust_pair.py")
STORE = "pqc_keys.sildat"
READY = "listening on 127.0.0.1"
# A trial, by its leaf's name:
#   nodes   (node, program)
#   pairs   (output name, server, the two whitelist entries, client, whose fingerprint the client presents, whose key it
#           pins to node a's address, the client's last line, seconds allowed)
#   silent  whether the three plain peers are played against node a
#   settle  whether a server is given its quiet time after the client has ended (run_trust_pair.py --settle: a session's
#           end is then always in the server's output)
TRIALS = {
    "n6_trust_pq": {
        "nodes": (("a", "dangerous_s_main"), ("an", "dangerous_s_negative"), ("b", "dangerous_c_scenario"),
                  ("bn", "dangerous_c_negative"), ("n", "dangerous_c_scenario"), ("u", "dangerous_c_scenario"),
                  ("x", "dangerous_c_scenario")),
        "pairs": (
            ("scenario", "a", ("b", "n"), "b", "b", "a", "scenario done", 60),
            ("negative", "an", ("bn", "n"), "bn", "bn", "an", "negative suite done", 90),
            ("unlisted", "a", ("b", "n"), "u", "u", "a", "scenario done", 60),
            ("wrongkey", "a", ("b", "n"), "x", "b", "a", "scenario done", 60),
            ("nospec", "a", ("b", "n"), "n", "n", "a", "scenario done", 60),
            ("wrongpin", "a", ("b", "n"), "b", "b", "n", "scenario done", 60),
        ),
        "silent": True, "settle": False, "badkey": True,
    },
    # N5's session scenarios (trials/n5_trust_mux_tls): one client program for each, so one identity for each; node n is
    # only the whitelist's second entry
    "n7_trust_mux_pq": {
        "nodes": (("a", "dangerous_s_main"), ("bi", "dangerous_c_interleave"), ("bd", "dangerous_c_deny"),
                  ("bp", "dangerous_c_protocol"), ("bc", "dangerous_c_cancel"), ("n", "dangerous_c_interleave")),
        "pairs": (
            ("interleave", "a", ("bi", "n"), "bi", "bi", "a", "interleave done", 60),
            ("deny", "a", ("bd", "n"), "bd", "bd", "a", "deny done", 60),
            ("protocol", "a", ("bp", "n"), "bp", "bp", "a", "protocol done", 60),
            ("cancel", "a", ("bc", "n"), "bc", "bc", "a", "cancel done", 60),
        ),
        "silent": False, "settle": True, "badkey": False,
    },
}
NODES = TRIALS["n6_trust_pq"]["nodes"]
PAIRS = TRIALS["n6_trust_pq"]["pairs"]
PROGRAM = dict(NODES)
SETTLE = [False]


def choose(name):
    """Make the trial of that leaf name the one this run plays."""
    global NODES, PAIRS, PROGRAM
    t = TRIALS[name]
    NODES, PAIRS, PROGRAM = t["nodes"], t["pairs"], dict(t["nodes"])
    SETTLE[0] = t["settle"]
    return t
HANDLE = re.compile(r"^\[trust\] an identity was made and is kept in PQC_encrypt's key store; handle: ([0-9]+)$", re.M)
KEY = re.compile(r"^\[trust\] public key: ([0-9a-f]+)$", re.M)
FP = re.compile(r"^\[trust\] fingerprint: ([0-9a-f]+)$", re.M)
# as tools/silica.mk: the runtime's root-actor line, a carrier's report of a link the peer dropped, and (the negative
# suite's server) the late result's line after the two lines that race with it
ROOT_EXIT = "[silica] root actor exited (no supervisor)\n"
LINK_LOST = re.compile(r"\n?=== Silica Actor Failure ===\n(?:(?!=== End).)*?reason:\s+\(:explicit, :link_lost\)\n(?:(?!=== End).)*?"
                       r"dangerous_tcp_carrier_carrier\n(?:(?!=== End).)*?=== End Silica Actor Failure ===\n\n?", re.S)
LATE_LAST = re.compile(r"^(\[trust audit\] late_result_dropped [^\n]*\n)((?:\[trust audit\] suspicion [^\n]*raised by timeout[^\n]*\n)?"
                       r"\[trust audit\] quarantined [^\n]*above suspicion_limit[^\n]*\n)", re.M)


def node_dir(n):
    return os.path.join("nodes", n)


def forget():
    stores = [os.path.join(node_dir(n), STORE) for n, _ in NODES]
    problems, _ = bees_pqc.forget([s for s in stores if os.path.exists(s)])
    for p in problems:
        print("run_trust_pq: " + p)
    return not problems


def cleaned(text, ids):
    text = text.replace("\r\n", "\n").replace(ROOT_EXIT, "")
    text = LINK_LOST.sub("", text)
    text = LATE_LAST.sub(r"\2\1", text)
    text = re.sub(r"0x[0-9a-f]{6,}", "0xADDR", text)
    # wall-clock values of a session's lines and metrics (as trials/n5_trust_mux_tls)
    text = re.sub(r"(age_ms|duration_ms|paused_ms)=[0-9]+", r"\1=N", text)
    text = re.sub(r"^(\[trust metrics\] trust_[a-z_]*_ms_sum) [0-9]+", r"\1 N", text, flags=re.M)
    for n, i in sorted(ids.items()):
        text = text.replace(i["fp"], "<fp of %s>" % n)
    # a session's telemetry names its client by the first 16 digits of the fingerprint
    for n, i in sorted(ids.items()):
        text = text.replace("fp:" + i["fp"][:16], "fp:<start of fp of %s>" % n)
    return text


def rewrite(name, ids):
    path = name + ".sout"
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        text = "(no output was written)\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(cleaned(text, ids))


def provision(n):
    """The node's first run. Returns ({handle, key, fp} or None, its output, its status)."""
    try:
        r = subprocess.run([os.path.abspath(PROGRAM[n]), "new"], cwd=node_dir(n), stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        out, status = r.stdout.decode("utf-8", "replace"), r.returncode
    except subprocess.TimeoutExpired as e:
        out, status = (e.stdout or b"").decode("utf-8", "replace") + "the program did not end within 120 s\n", "timeout"
    h, k, f = HANDLE.search(out), KEY.search(out), FP.search(out)
    if not (h and k and f):
        return None, out, status
    return {"handle": h.group(1), "key": k.group(1), "fp": f.group(1)}, out, status


def identities():
    ids, lines, shown = {}, [], None
    for n, _ in NODES:
        i, out, status = provision(n)
        if shown is None:
            masked = KEY.sub(lambda m: "[trust] public key: (%d hexadecimal digits)" % len(m.group(1)), out)
            masked = FP.sub(lambda m: "[trust] fingerprint: (%d hexadecimal digits)" % len(m.group(1)), masked)
            shown = "node a's provisioning run:\n" + masked.replace(ROOT_EXIT, "") + "exit=%s\n" % status
        if i is None:
            lines.append("node %s: NO IDENTITY, exit=%s\n%s" % (n, status, out))
            continue
        ids[n] = i
        key = bytes.fromhex(i["key"])
        same = hashlib.sha512(key).hexdigest() == i["fp"]
        lines.append("node %s: handle %s, a public key of %d bytes, the fingerprint is the SHA-512 of the key: %s, exit=%s\n"
                     % (n, i["handle"], len(key), "yes" if same else "NO", status))
    with open("identity.sout", "w", encoding="utf-8") as f:
        f.write((shown or "") + "".join(lines))
    return ids if len(ids) == len(NODES) else None


def server_args(ids, server, listed):
    out = [ids[server]["handle"], ids[server]["fp"]]
    for n in listed:
        out += [ids[n]["fp"], ids[n]["key"]]
    return out


def pair(ids, name, server, listed, client, presents, pinned, done, cap):
    cmd = [sys.executable, PAIR, PROGRAM[server], name + ".a.sout", READY, PROGRAM[client], name + ".b.sout", done,
           "--cap", str(cap), "--server-cwd", node_dir(server), "--client-cwd", node_dir(client)]
    if SETTLE[0]:
        cmd.append("--settle")
    for a in server_args(ids, server, listed):
        cmd.append("--server-arg=" + a)
    for a in (ids[client]["handle"], ids[presents]["fp"], ids[pinned]["fp"], ids[pinned]["key"]):
        cmd.append("--client-arg=" + a)
    if subprocess.run(cmd).returncode != 0:
        print("run_trust_pq: pair %s: a run failed" % name)
    rewrite(name + ".a", ids)
    rewrite(name + ".b", ids)


def badkey(ids):
    """Node a, started with a listed key that is the right length and not an ML-KEM-1024 encapsulation key."""
    bad = b"\xff" * 1568
    args = [ids["a"]["handle"], ids["a"]["fp"], ids["b"]["fp"], ids["b"]["key"], hashlib.sha512(bad).hexdigest(), bad.hex()]
    try:
        r = subprocess.run([os.path.abspath(PROGRAM["a"])] + args, cwd=node_dir("a"), stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        out, status = r.stdout.decode("utf-8", "replace"), r.returncode
    except subprocess.TimeoutExpired as e:
        out, status = (e.stdout or b"").decode("utf-8", "replace") + "the program did not end within 60 s\n", "timeout"
    with open("badkey.a.sout", "w", encoding="utf-8") as f:
        f.write(cleaned(out, ids) + "exit=%s\n" % status)


def frame(body):
    return len(body).to_bytes(2, "big") + body


def silent(ids, port):
    """Node a alone, and three peers by plain sockets, one after another; node a's audit lines say what it did."""
    s = run_trust_pair.Proc(os.path.abspath(PROGRAM["a"]), os.path.abspath("silent.a.sout"), False,
                            server_args(ids, "a", ("b", "n")), node_dir("a"))

    def pump(seconds, until=None):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not s.closed:
            r, _, _ = select.select([s.master], [], [], 0.05)
            if r:
                s.pump()
            elif s.p.poll() is not None:
                s.closed = True
            if until and until in s.text():
                return True
        return False

    def peer(first, wait, until):
        try:
            c = socket.create_connection(("127.0.0.1", port), timeout=5)
        except OSError:
            return
        try:
            if first:
                c.sendall(first)
            pump(wait, until)
        finally:
            c.close()
        pump(0.5)

    if pump(30, READY):
        # 1: nothing is sent; node a's handshake bound (client_handshake_timeout, 2000 ms) ends it
        peer(b"", 6, "pq_handshake_timeout")
        # 2: a first frame whose fingerprint (64 bytes of 7) is not in the whitelist, and 3152 bytes after it
        peer(frame(bytes([7]) * 64 + bytes(3152)), 4, "pq_unknown_peer")
        # 3: node b's fingerprint, then 3152 bytes that are no pqKK message 1
        peer(frame(bytes.fromhex(ids["b"]["fp"]) + bytes([0x5A]) * 3152), 4, "pq_refused")
    s.tell_exit()
    pump(5)
    if not s.closed:
        s.kill()
    s.finish()
    rewrite("silent.a", ids)


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    port = int(sys.argv[1])
    leaf = os.path.basename(os.getcwd())
    if leaf not in TRIALS:
        print("run_trust_pq: %s is not a trial this runner knows (%s)" % (leaf, ", ".join(sorted(TRIALS))))
        return 2
    trial = choose(leaf)
    if not forget():
        return 1
    for n, _ in NODES:
        os.makedirs(node_dir(n), exist_ok=True)
    try:
        ids = identities()
        if ids is None:
            print("run_trust_pq: a node printed no identity (identity.sout); nothing more was run")
        else:
            for p in PAIRS:
                pair(ids, *p)
            if trial["badkey"]:
                badkey(ids)
            if trial["silent"]:
                silent(ids, port)
    finally:
        ok = forget()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
