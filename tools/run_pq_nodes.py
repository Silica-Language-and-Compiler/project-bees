#!/usr/bin/env python3
"""Run trials/p2_pq_tcp: one program as two nodes. A node is a working directory, which holds its key store. What the
program does in a run is what this runner tells it: the program dials the runner at PORT + 1 when it starts and reads
lines up to a line "end" (the program's header gives the lines).

    run_pq_nodes.py EXE PORT        started in the trial leaf; EXE is the program, PORT the listening node's port

It makes nodes/a (the listening node) and nodes/b (the dialing node) afresh and writes, in the leaf:

    identity.a.sout identity.b.sout   each node's first run, told nothing: it makes an identity in
                                      PQC_encrypt and prints its handle and public key (the key differs on every
                                      run, so the output keeps only its length)
    call.a.sout call.b.sout           the nodes' second run: b dials a, a request and a result
    big.a.sout big.b.sout             a third run of each: a request of 600,000 bytes
    timeout.a.sout                    a fourth run of a: a peer that connects and sends nothing; the handshake's time
                                      bound ends the connection

Every run after the first finds the node's identity in PQC_encrypt's key store (pqc_keys.sildat in the node's
directory), written by the first run: an identity is never used in the run that made it. Each output is the program's
stdout and stderr and a last line exit=STATUS. The key stores are taken away at the start and at the end
(tools/bees_pqc.py forget), so a run begins from none and leaves none.
"""
import os
import re
import shutil
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bees_pqc  # noqa: E402

READY = "listening on 127.0.0.1"
PORT = [0]  # the listening node's port; the runner tells the nodes at the next one
ROOT_EXIT = "[silica] root actor exited (no supervisor)\n"
STORE = "pqc_keys.sildat"


def cleaned(text, status):
    text = text.replace(ROOT_EXIT, "")
    text = re.sub(r"0x[0-9a-f]{6,}", "0xADDR", text)
    if text and not text.endswith("\n"):
        text += "\n"
    return text + "exit=%s\n" % status


def write(name, text, status):
    with open(name + ".sout", "w", encoding="utf-8") as f:
        f.write(cleaned(text, status))


class Node:
    """One run of the program in a node's directory. The runner listens first, the program dials it and is told `said`."""

    def __init__(self, exe, node, said, port):
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", port + 1))
        srv.listen(1)
        srv.settimeout(60)
        self.path = os.path.join(node, "out.txt")
        self.out = open(self.path, "wb")
        self.p = subprocess.Popen([exe], cwd=node, stdin=subprocess.DEVNULL, stdout=self.out, stderr=subprocess.STDOUT)
        self.told = False
        try:
            conn, _ = srv.accept()
            conn.sendall((said + "end\n").encode())
            self.conn = conn  # kept open: the program closes its end when it has read the last line
            self.told = True
        except OSError:
            self.conn = None
        srv.close()

    def text(self):
        with open(self.path, "rb") as f:
            return f.read().decode("utf-8", "replace")

    def ready(self, limit=60):
        end = time.time() + limit
        while time.time() < end:
            if READY in self.text():
                return True
            if self.p.poll() is not None:
                return False
            time.sleep(0.05)
        return False

    def ended(self, limit=120):
        """(output, status) when the program has ended; it is stopped when it has not ended by itself."""
        try:
            status = self.p.wait(timeout=limit)
            extra = ""
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()
            status, extra = "timeout", "the node did not end within %d s\n" % limit
        if self.conn:
            self.conn.close()
        self.out.close()
        if not self.told:
            extra += "the program did not dial the runner\n"
        return self.text() + extra, status


KEY = re.compile(r"^public key: ([0-9a-f]+)$", re.M)
HANDLE = re.compile(r"^handle: ([0-9]+)$", re.M)


def identity(exe, n):
    """The node's first run. Returns (handle, public key in hexadecimal), or None when it printed none."""
    out, status = Node(exe, os.path.join("nodes", n), "", PORT[0]).ended()
    key, handle = KEY.search(out), HANDLE.search(out)
    shown = KEY.sub(lambda m: "public key: (%d hexadecimal digits)" % len(m.group(1)), out)
    write("identity." + n, shown, status)
    return (handle.group(1), key.group(1)) if key and handle else None


def said(where, size, me, peer):
    return "%s\n%s\n%s\n%s\n%s\n" % (where, size, me[0], me[1], peer[1])


def pair(exe, name, port, size, a_id, b_id):
    a = Node(exe, "nodes/a", said("listen:%d" % port, size, a_id, b_id), port)
    if a.ready():
        out_b, st_b = Node(exe, "nodes/b", said("127.0.0.1:%d:3000" % port, size, b_id, a_id), port).ended()
    else:
        out_b, st_b = "the listening node did not come up\n", "not run"
    out_a, st_a = a.ended(60)
    write(name + ".a", out_a, st_a)
    write(name + ".b", out_b, st_b)


def silent_peer(exe, port, a_id, b_id):
    a = Node(exe, "nodes/a", said("listen:%d" % port, "small", a_id, b_id), port)
    s = None
    if a.ready():
        s = socket.create_connection(("127.0.0.1", port), timeout=10)
    out_a, st_a = a.ended(30)
    if s:
        s.close()
    write("timeout.a", out_a, st_a)


def forget():
    stores = [os.path.join("nodes", n, STORE) for n in ("a", "b")]
    problems, _ = bees_pqc.forget([s for s in stores if os.path.exists(s)])
    for p in problems:
        print("run_pq_nodes: " + p)
    return not problems


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    exe, port = os.path.abspath(sys.argv[1]), int(sys.argv[2])
    PORT[0] = port
    if not forget():
        return 1
    shutil.rmtree("nodes", ignore_errors=True)
    for n in ("a", "b"):
        os.makedirs(os.path.join("nodes", n))
    try:
        a_id, b_id = identity(exe, "a"), identity(exe, "b")
        if a_id and b_id:
            pair(exe, "call", port, "small", a_id, b_id)
            pair(exe, "big", port, "big", a_id, b_id)
            silent_peer(exe, port, a_id, b_id)
        else:
            print("run_pq_nodes: a node printed no identity (identity.a.sout, identity.b.sout); nothing more was run")
    finally:
        ok = forget()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
