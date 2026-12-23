#!/usr/bin/env python3
"""Run a TEMPUS trial in which node processes and the Python client (example_tempus_clients/python/bees_tempus_client.py) act together.

    bees_tempus_trial.py SCENARIO LEAF_DIR

The node executables of the leaf are started here, each with its standard output on a pty and its stdin on a pipe (as
tools/run_trial.py runs one). The runtime's own stream (its reports of actors that ended, which it writes in pieces
that land anywhere among a program's lines when both go to one place) is read apart: of it the output file gets, before
the exit line, the reason of every report that is not an ordinary end and any line that is no report. Then the scenario's steps are walked, and each node is told to exit; a node's output goes to NAME.sout with its exit
code appended, as every trial's does. A step waits for the reply of its request and, where the node goes on working after
the reply, for the node line that ends that work, so a node's lines come in one order on every run. What a step can see
on the wire is asserted here (a failed assertion fails the trial); what only the node knows is in its golden.
Nothing of the wall clock is printed. Ports come from tools/trial_ports.py.

Scenarios: c4 (trials/c4_tempus_boot: `c4 LEAF_DIR CASE...`, one run of the leaf's one program for each case),
t3 (trials/t3_tempus_nodes), c2 (trials/c2_tempus_clients; C2_ONLY=python or C2_ONLY=silica in the
environment walks one client's half, for work on a scenario by hand), c3 (trials/c3_tempus_bridge; its nodes run in their
own directories under nodes/, each writing its NAME.sout there; C3_ONLY as C2_ONLY), t6 (trials/t6_tempus_clock; nodes
under nodes/ as c3).
"""
import os
import pty
import re
import select
import struct
import subprocess
import socket
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "example_tempus_clients", "python"))  # the example Python client
import bees_pqc  # noqa: E402
import bees_tempus_client as c  # noqa: E402
import bees_tempus_pq  # noqa: E402
from bees_tempus_reports import BENIGN, REASON, REPORT  # noqa: E402
import trial_ports  # noqa: E402

STORE = "pqc_keys.sildat"


class Node:
    """One node process. wait(pattern) blocks until a line after the last one matched matches the pattern."""

    def __init__(self, leaf, name, args=(), cwd=None, rename=None):
        """args: the program's arguments (src/tempus_test/tempus_args.role). cwd: the node's directory, where its key
        store is (default: the leaf). rename: a function applied to the output before it is written (Net.rename)."""
        self.name, self.out_path, self.rename = name, os.path.join(leaf, name + ".sout"), rename
        master, slave = pty.openpty()
        self.proc = subprocess.Popen([os.path.abspath(os.path.join(leaf, name))] + [str(a) for a in args],
                                     cwd=leaf if cwd is None else cwd, stdin=subprocess.PIPE, stdout=slave,
                                     stderr=subprocess.PIPE, close_fds=True)
        os.close(slave)
        self.master, self.chunks, self.seen = master, [], 0
        self.err = []
        self.lock = threading.Condition()
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()
        self.err_thread = threading.Thread(target=self._read_err, daemon=True)
        self.err_thread.start()

    def _read_err(self):
        while True:
            data = self.proc.stderr.read1(65536)
            if not data:
                break
            self.err.append(data)

    def reports(self):
        """The lines the runtime's own stream gives the output file: the reason of every actor report that is not an
        ordinary end, and any line that is no part of a report (a crash says why here)."""
        text = b"".join(self.err).decode("utf-8", "replace").replace("\r\n", "\n")
        text = text.replace("[silica] root actor exited (no supervisor)\n", "")
        out = []
        for ln in text.split("\n"):
            m = REASON.match(ln)
            if m:
                if m.group(1) not in BENIGN:
                    out.append("runtime report: an actor ended with reason " + m.group(1))
            elif ln.strip() and not REPORT.match(ln):
                out.append("runtime: " + ln.rstrip())
        return sorted(out)

    def _read(self):
        while True:
            r, _, _ = select.select([self.master], [], [], 0.1)
            if r:
                try:
                    data = os.read(self.master, 65536)
                except OSError:
                    data = b""
                if not data:
                    break
                with self.lock:
                    self.chunks.append(data)
                    self.lock.notify_all()
            elif self.proc.poll() is not None:
                break
        with self.lock:
            self.lock.notify_all()

    def text(self):
        return b"".join(self.chunks).replace(b"\r\n", b"\n").decode("utf-8", "replace")

    def wait(self, pattern, timeout=20.0):
        rx = re.compile(pattern, re.M)
        until = time.monotonic() + timeout
        with self.lock:
            while True:
                text = self.text()
                done = text.rfind("\n") + 1          # whole lines only
                m = rx.search(text[:done], self.seen)
                if m:
                    self.seen = text.find("\n", m.end()) + 1
                    return m
                left = until - time.monotonic()
                if left <= 0 or (self.proc.poll() is not None and not self.thread.is_alive()):
                    raise SystemExit("FAIL: %s did not print /%s/ in time; its output so far:\n%s" % (self.name, pattern, text))
                self.lock.wait(min(left, 0.2))

    def stop(self):
        if self.proc.poll() is None:
            try:
                self.proc.stdin.write(b"exit\n")
                self.proc.stdin.flush()
            except Exception:
                pass
        try:
            rc = self.proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            rc = self.proc.wait()
            self.chunks.append(b"\n[bees_tempus_trial] killed\n")
        self.thread.join(timeout=5)
        self.err_thread.join(timeout=5)
        text = self.text() + "".join(ln + "\n" for ln in self.reports())
        with open(self.out_path, "w") as f:
            f.write(text if self.rename is None else self.rename(text))
            f.write("exit=%d\n" % rc)


def quiet(seconds=0.7):
    """the time a node's last actors need to end after a connection (the connection actor is reaped 500 ms after its close)"""
    time.sleep(seconds)


def check(cond, what):
    if not cond:
        raise SystemExit("FAIL: " + what)


def ids8(entries):
    return sorted(d[c.Atom("id")][:4].hex() for _age, d in entries)


class Net:
    """The Silica nodes of a scenario, each a directory (LEAF/nodes/NAME: its key store is there) and a program of the
    leaf. Every node's identity is made here by a provisioning run of its own program, so it is new in every run; the
    test producer (c.fixture_key(0)) signs the tokens. rename() writes a node's peer id as <NAME> wherever an output
    shows it (16 or 8 hex digits of it, or all of it), so that outputs are the same on every run."""

    def __init__(self, leaf, programs, now=1500, trust=(), tempus=None):
        """trust: the nodes that have a TRUST identity (a plain TRUST node, a bridge), made first (`new trust`) and kept
        in tids as {handle, key, fp}. tempus: the nodes that have a TEMPUS identity (default: every node not in trust;
        a bridge is in both, and its TEMPUS identity is made second, `new tempus`)."""
        self.leaf, self.programs, self.now, self.ids, self.tids = leaf, dict(programs), now, {}, {}
        tempus = [n for n in programs if n not in trust] if tempus is None else tempus
        self.forget()
        for name, program in programs.items():
            os.makedirs(self.dir(name), exist_ok=True)
            if name in trust:
                got, out = bees_tempus_pq.provision_trust(os.path.join(leaf, program), self.dir(name), args=("new", "trust"))
                if got is None:
                    raise SystemExit("FAIL: node %s made no TRUST identity:\n%s" % (name, out))
                self.tids[name] = got
            if name in tempus:
                got, out = bees_tempus_pq.provision(os.path.join(leaf, program), self.dir(name), args=("new", "tempus"))
                if got is None:
                    raise SystemExit("FAIL: node %s made no identity:\n%s" % (name, out))
                self.ids[name] = got

    def dir(self, name):
        """a node's directory: where its program is when that is under nodes/ (a node built in its own directory),
        else LEAF/nodes/NAME"""
        program = self.programs[name]
        return os.path.join(self.leaf, os.path.dirname(program) if "/" in program else os.path.join("nodes", name))

    def forget(self):
        stores = [os.path.join(self.dir(n), STORE) for n in self.programs]
        problems, _ = bees_pqc.forget([p for p in stores if os.path.exists(p)])
        for p in problems:
            print("bees_tempus_trial: " + p)

    def key(self, name):
        return bytes.fromhex(self.ids[name]["key"])

    def id(self, name):
        return bytes.fromhex(self.ids[name]["id"])

    def token(self, name, typ, nbf=1000, exp=2000, kid="k1", producer=None):
        return c.make_token(c.fixture_key(0) if producer is None else producer, kid, self.key(name), typ, nbf, exp)

    def args(self, name, token, whitelist=(), sentinels=(), now=None):
        """A node program's arguments (tempus_args.role): HANDLE PUB ID TOKEN PRODUCER_PUB WHITELIST SENTINELS
        SENTINEL_KEYS NOW. whitelist: peer ids (bytes); sentinels: (address, public key) pairs."""
        i = self.ids[name]
        return [i["handle"], i["key"], i["id"], token.hex(), c.producer_pub().hex(),
                "".join(w.hex() for w in whitelist) or "-", ",".join(a for a, _k in sentinels) or "-",
                "".join(k.hex() for _a, k in sentinels) or "-", str(self.now if now is None else now)]

    def node(self, name, args):
        return Node(self.leaf, self.programs[name], args, self.dir(name), self.rename)

    def rename(self, text):
        for name, i in sorted(self.ids.items()):
            tag = "<%s>" % name
            text = text.replace(i["id"], tag).replace(i["id"][:16], tag).replace(i["id"][:8], tag)
        for name, i in sorted(self.tids.items()):
            tag = "<%s's TRUST fingerprint>" % name
            text = text.replace(i["fp"], tag).replace(i["fp"][:16], tag).replace(i["fp"][:8], tag)
        return text


class Peer:
    """The Python client's side of a scenario: the verifier with the trial's clock, and one-line requests. A peer is
    asked at (address, public key): a tempus/2 connection is dialed to a key."""

    def __init__(self, now=1500, skew=10):
        self.clock = [now]
        self.verifier = c.Verifier(c.producer_pub(), "k1", lambda: self.clock[0], skew)
        self.log = []

    def ask(self, at, who, body, want="reply", kind=None, **kw):
        out = c.dial(at[0], at[1], who, self.verifier, body, **kw)
        self.log.append(out.line())
        check(out.what == want and (kind is None or out.kind == kind),
              "a request to %s: wanted %s %s, got: %s" % (at[0], want, kind or "", out.line()))
        return out


def t3(leaf):
    base = trial_ports.TABLE["t3_tempus_nodes"][0]
    s_addr, a_addr, b_addr = ("127.0.0.1:%d" % (base + k) for k in (0, 1, 2))
    c_addr = "127.0.0.1:%d" % (base + 3)
    # C listens and misbehaves; its token ends at 1600. D sends the test-only frames and never listens (its address is
    # only a value in its advert).
    cc = c.fixture_identity(96, "tempus_edge", 1000, 1600, addr=c_addr)
    dd = c.fixture_identity(112, "tempus_edge", 1000, 3000, addr="127.0.0.1:%d" % (base + 4))
    old = c.fixture_identity(112, "tempus_edge", 1000, 2000, addr=dd.addr, kid="k0", producer=c.fixture_key(1))
    forged = c.fixture_identity(144, "tempus_edge", 1000, 2000, addr=dd.addr, producer=c.fixture_key(64))
    p = Peer()
    nodes = {}
    seen_by_c = []

    def handler(rq):
        seen_by_c.append((rq.kind, ids8(rq.fields.get("entries", [])), [age for age, _d in rq.fields.get("entries", [])]))
        if len(seen_by_c) == 1:
            # hostile: one entry whose token another producer signed, beside a good one (the whole frame must be refused)
            return c.shuffle_reply("tempus_edge", [dd.entry(0), forged.entry(0)])
        return c.CLOSE

    net = Net(leaf, {"s": "dangerous_s", "a": "dangerous_a", "b": "dangerous_b"})
    wl = [net.id("s")]
    s_at, a_at, b_at = (s_addr, net.key("s")), (a_addr, net.key("a")), (b_addr, net.key("b"))
    try:
        s = nodes["s"] = net.node("s", net.args("s", net.token("s", "tempus_sentinel"), wl))
        s.wait(r"^join: no sentinel is configured$")
        a = nodes["a"] = net.node("a", net.args("a", net.token("a", "tempus_edge"), wl, [s_at]))
        a.wait(r"^join: done$")
        b = nodes["b"] = net.node("b", net.args("b", net.token("b", "tempus_edge"), wl, [s_at]))
        b.wait(r"^join: done$")
        quiet()

        # 1. a tick on A's empty edge store: nothing to shuffle; A asks the sentinel again and learns B
        p.ask(a_at, dd, c.tick("tempus_edge"), kind="done")
        a.wait(r"^join: the sentinel answered for tempus_edge")
        a.wait(r"^view tempus_edge:")
        quiet()
        # 2. the next tick: A shuffles with B (two Silica nodes, initiator and responder)
        p.ask(a_at, dd, c.tick("tempus_edge"), kind="done")
        quiet()
        # 3. the client shuffles with B as the initiator: its own entry at age 0
        out = p.ask(b_at, cc, c.shuffle("tempus_edge", [cc.entry(0)]), kind="shuffle_reply")
        check(out.fields["store"] == "tempus_edge", "the shuffle_reply names another store")
        quiet()
        # 4. sample: B's edge store now holds the client
        out = p.ask(b_at, dd, c.sample("tempus_edge", 3), kind="sample_reply")
        check(cc.peer_id[:4].hex() in ids8(out.fields["entries"]), "the client is not in B's sample: " + out.line())
        quiet()
        # 5. ticks on B until it has dialed the client's listener, which answers with a forged entry among good ones
        with c.Listener(cc, p.verifier, handler, port=base + 3, timeout=5.0) as lis:
            for _ in range(4):
                p.ask(b_at, dd, c.tick("tempus_edge"), kind="done")
                quiet()
                if seen_by_c:
                    break
            check(len(seen_by_c) == 1 and seen_by_c[0][0] == "shuffle", "B did not shuffle with the client: %r" % seen_by_c)
            lis.outcomes(1)
        # 6. A stops; B's ticks reach it as the oldest entry and the dial fails
        nodes.pop("a").stop()
        for _ in range(3):
            p.ask(b_at, dd, c.tick("tempus_edge"), kind="done")
            quiet()
        # 7. the clock: a sample to the sentinel puts the client into the sentinel's edge store; at 1700 its token has
        #    expired, and the sentinel's next tick drops the entry
        p.ask(s_at, cc, c.sample("tempus_edge", 3), kind="sample_reply")
        quiet()
        p.clock[0] = 1700
        p.ask(s_at, dd, c.clock(1700000), kind="done")
        p.ask(s_at, dd, c.tick("tempus_edge"), kind="done")
        quiet(1.0)
        # 8. a token under the old kid gets the one key_rotated frame
        out = p.ask(s_at, old, c.sample("tempus_edge", 1), want="key_rotated")
        check(out.kid == b"k1", "key_rotated names another kid: " + out.line())
        quiet()
        # 9. inflight_max is 2: two connections stay silent before their advert, the third is closed at once. The three
        #    are opened half a second apart and the two held ones close in that order, so the sentinel's lines about
        #    them come in one order (each stays well inside the node's 2 s bound of a connection)
        held = [threading.Thread(target=c.dial, args=(s_addr, net.key("s"), dd, p.verifier, c.sample("tempus_edge", 1)),
                                 kwargs={"misbehaviour": c.silent_at("advert", 1.6), "timeout": 4.0})
                for _ in range(2)]
        for t in held:
            t.start()
            time.sleep(0.5)
        out = c.dial(s_addr, net.key("s"), dd, p.verifier, c.sample("tempus_edge", 1), timeout=3.0)
        check(out.what in ("closed", "handshake_failed") and out.stage in ("handshake", "advert", "reply"),
              "the connection beyond inflight_max was not closed at once: " + out.line())
        for t in held:
            t.join()
        quiet(1.0)
        # ... and afterwards the sentinel serves again
        p.ask(s_at, dd, c.sample("tempus_sentinel", 1), kind="sample_reply")
        quiet()
        # 10. the clock passes the nodes' own tokens (2000 + skew): the sentinel stops ticking and tells its application
        p.clock[0] = 1990
        p.ask(s_at, dd, c.clock(2100000), kind="done")
        p.ask(s_at, dd, c.tick("tempus_edge"), kind="done")
        quiet()
        for n in list(nodes.values()):
            n.stop()
        nodes.clear()
        # 11. a node whose identity is not the one its key store holds does not start (tempus_identity_why): A's
        # program, in A's directory, with one of HANDLE, PUB and ID made wrong; refused.sout
        t3_refused(leaf, net, wl, s_at)
    finally:
        for n in list(nodes.values()):
            n.stop()
        net.forget()
    print("[t3] the client's steps passed (%d requests)" % len(p.log))
    return 0


def t3_refused(leaf, net, wl, s_at):
    """A's program started with an identity that is not the one PQC_encrypt's key store holds under its handle. Every
    other value is good (the token is one the producer signed for the key given), so the values pass the boot's own
    judgement and the refusal is the key store's. Each run prints its refusal line and is ended; refused.sout."""
    good = net.args("a", net.token("a", "tempus_edge"), wl, [s_at])
    other = net.args("a", net.token("s", "tempus_edge"), wl, [s_at])
    other[1], other[2] = net.ids["s"]["key"], net.ids["s"]["id"]
    cases = [("the public key and the peer id of another node", other),
             ("a handle that names no identity", ["999"] + good[1:]),
             ("a peer id that is not the public key's", good[:2] + [net.ids["s"]["id"]] + good[3:])]
    with open(os.path.join(leaf, "refused.sout"), "w") as f:
        for label, args in cases:
            r = subprocess.run([os.path.abspath(os.path.join(leaf, net.programs["a"]))] + args, cwd=net.dir("a"),
                               input=b"exit\n", stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120)
            f.write("case: %s\n%sexit=%d\n" % (label, net.rename(r.stdout.decode("utf-8", "replace")), r.returncode))


C2_SEEDS = {3: 160, 4: 176, 5: 192, 6: 208, 7: 224}     # identities 3 (the bridge identity) and 4 to 7 (x1 to x4): keys from seeds


def token_variant(pub, v):
    """Identity `pub`'s token of variant v, as the scenarios number them (trials/c2_tempus_clients/client.role)."""
    prod, old = c.fixture_key(0), c.fixture_key(96)
    typ = {2: "tempus_bridge", 3: "tempus_sentinel", 11: "tempus_sentinel", 13: "tempus_bridge"}.get(v, "tempus_edge")
    nbf = 1800 if v == 7 else 1000
    exp = {5: 1400, 6: 3000, 7: 3000, 10: 1600, 11: 3000, 12: 2500, 13: 3000, 14: 4000000000}.get(v, 2000)
    sub = c.Identity(c.seed_of(96), b"").pub if v == 9 else pub
    return c.make_token(old if v in (4, 8) else prod, "k0" if v == 4 else "k1", sub, typ, nbf, exp)


def c2_values(net, me, pairs):
    """The pairs NAME VALUE a Silica client of c2 is told (client.role): the identities' ids and keys, and the tokens
    its own scenario uses (pairs: (identity, variant)). Identity 1 is the edge client, 2 the sentinel client."""
    pub = {1: net.key("ce"), 2: net.key("cs")}
    pub.update({i: c.Identity(c.seed_of(first), b"").pub for i, first in C2_SEEDS.items()})
    out = ["ppub", c.producer_pub().hex(), "wl", net.id("cs").hex(), "node.pub", net.key("m").hex(), "o.pub", net.key("o").hex()]
    for i in sorted(pub):
        out += ["id.%d" % i, c.peer_id(pub[i]).hex(), "pub.%d" % i, pub[i].hex()]
    for i, v in pairs:
        out += ["tok.%d.%d" % (i, v), token_variant(pub[i], v).hex()]
    i = net.ids[me]
    return [i["handle"], i["key"], i["id"]] + out


def c2_silica(leaf, nodes, net):
    """the Silica client's half of c2: its scenarios are compiled into dangerous_cs and dangerous_ce; this only starts them
    in order, each with the values its scenario names, and waits for each to say it has finished"""
    base = trial_ports.TABLE["c2_tempus_clients"][0]
    cs = nodes["cs"] = net.node("cs", c2_values(net, "cs", [(2, 11), (2, 13), (6, 3), (4, 1), (3, 2), (3, 3)]))
    cs.wait(r"^the client listens")
    m = nodes["m"] = net.node("m", net.args("m", net.token("m", "tempus_edge"), [net.id("cs")],
                                            [("127.0.0.1:%d" % (base + 5), net.key("cs"))])
                              + ["tok2", net.token("m", "tempus_edge", 1000, 2500).hex()])
    m.wait(r"^join: done$")
    cs.wait(r"^done$", timeout=120.0)
    quiet()
    ce = nodes["ce"] = net.node("ce", c2_values(net, "ce", [(1, 6), (1, 8), (1, 5), (1, 7), (1, 9), (1, 2), (1, 4), (1, 14),
                                                            (4, 1), (5, 1), (6, 1), (7, 1), (7, 8), (2, 3), (3, 10)]))
    ce.wait(r"^done$", timeout=300.0)
    quiet(1.0)


def c2(leaf):
    nodes = {}
    net = Net(leaf, {n: "dangerous_" + n for n in ("n", "m", "o", "cs", "ce")})
    try:
        # node O reads the machine's clock: its own token is valid by any present clock
        o = nodes["o"] = net.node("o", net.args("o", net.token("o", "tempus_edge", 1000, 4000000000), [net.id("cs")])
                                  + ["tok2", net.token("o", "tempus_edge", 1000, 4000000000).hex()])
        o.wait(r"^join: no sentinel is configured$")
        if os.environ.get("C2_ONLY", "") != "silica":
            c2_python(leaf, nodes, net)
        if os.environ.get("C2_ONLY", "") != "python":
            c2_silica(leaf, nodes, net)
    finally:
        for n in list(nodes.values()):
            n.stop()
        net.forget()
    return 0


def c2_python(leaf, nodes, net):
    """The Python client's half of c2, against node N (and node O for row 37): the same steps as the Silica client's
    compiled-in scenarios (trials/c2_tempus_clients/cs.role and ce.role; the step numbers in the comments are theirs),
    and after them what only this client can do (steps named P)."""
    A = c.Atom
    base = trial_ports.TABLE["c2_tempus_clients"][0]
    n_addr, o_addr, s_addr, e_addr, dead = ("127.0.0.1:%d" % (base + k) for k in (0, 2, 3, 4, 7))
    seeds = {1: 176, 2: 192, 3: 208, 4: 224}
    n_at, o_at = (n_addr, net.key("n")), (o_addr, net.key("o"))

    def ident(first, typ, exp, addr, nbf=1000, **kw):
        return c.fixture_identity(first, typ, nbf, exp, addr=addr, **kw)

    def x(i, age, typ="tempus_edge", exp=2000, **kw):
        return ident(seeds[i], typ, exp, dead, **kw).entry(age)

    def b3(typ, age, exp=2000):
        return ident(160, typ, exp, dead).entry(age)

    def id8(entry):
        return entry[1][A("id")][:4].hex()

    def view(out):
        return ["%s@%d" % (id8(e), e[0]) for e in out.fields["entries"]]

    S = ident(128, "tempus_sentinel", 3000, s_addr)
    SB = ident(128, "tempus_bridge", 3000, s_addr)
    E = ident(64, "tempus_edge", 3000, e_addr)
    s8, e8, n8 = S.peer_id[:4].hex(), E.peer_id[:4].hex(), net.id("n")[:4].hex()
    p = Peer()
    k9 = c.Verifier(c.producer_pub(), "k9", lambda: p.clock[0], 10)
    joined, seen_s, seen_e, mode = [False], [], [], [0]
    smp, tck = c.sample("tempus_edge", 3), c.tick("tempus_edge")
    bad_kind = c.etf_encode({A("t"): A("tempus_edge")})

    def h_s(rq):
        store = rq.fields.get("store")
        seen_s.append((rq.kind, str(store), [id8(e) for e in rq.fields.get("entries", [])]))
        if rq.kind == "sample":
            if store == "tempus_edge":
                return c.sample_reply(store, [x(1, 1)])
            if store == "tempus_bridge":
                return c.sample_reply(store, [SB.entry(0)] if joined[0] else [])
            return c.sample_reply(store, [S.entry(0)])
        if rq.kind == "shuffle":
            if store == "tempus_bridge":
                return c.shuffle_reply(store, [b3("tempus_bridge", 2)])
            return c.shuffle_reply(store, [b3("tempus_sentinel", 1)])
        return c.CLOSE

    def h_e(rq):
        seen_e.append((mode[0], rq.kind, rq.fields.get("entries", [])))
        k = mode[0]
        if k == 6:
            return c.shuffle_reply("tempus_edge", [x(2, 4), x(3, 6), x(4, 1)])
        if k == 9:
            return c.shuffle_reply("tempus_edge", [x(1, 3), x(4, 0), x(3, 70)])
        if k == 12:
            return c.shuffle_reply("tempus_edge", [x(1, 0), x(4, 0, producer=c.fixture_key(96))])
        if k == 17:
            second = c.dial(n_addr, net.key("n"), E, p.verifier, tck)
            check(second.what == "reply" and second.kind == "done", "the second tick during a held shuffle: " + second.line())
            return c.stay_silent(2.2)
        if k == 20:
            return c.send_raw(c.raw_frame(bad_kind))
        if k == 51:
            return c.shuffle_reply("tempus_edge", [])
        return c.CLOSE

    def step(k, who, body, want="reply", kind=None, at=n_at, wait=0.7, **kw):
        mode[0] = k
        out = p.ask(at, who, body, want=want, kind=kind, **kw)
        quiet(wait)
        return out

    def refused(k, who, body, **kw):
        """the node closes with no reply (the reason is in its own output)"""
        return step(k, who, body, want="closed", **kw)

    def dialed(k, n_before, what):
        check(len(seen_e) == n_before + 1 and seen_e[-1][1] == "shuffle", "step %s: the node did not shuffle with the client (%s)" % (k, what))
        return seen_e[-1][2]

    def old(k):
        return step(k, E, c.shuffle("tempus_edge", [E.entry(50)]), kind="shuffle_reply")

    def no_session(k, name, key=None, **how):
        """a dial that must end before any frame: the node refuses the handshake or the first sealed message"""
        mode[0] = k
        out = c.dial(n_addr, net.key("n") if key is None else key, E, p.verifier, smp, timeout=4.0, **how)
        p.log.append(out.line())
        check(out.what in ("handshake_failed", "closed", "timeout") and out.stage in ("handshake", "advert"),
              "step %s, %s: %s" % (k, name, out.line()))
        quiet()

    with c.Listener(S, p.verifier, h_s, port=base + 3, timeout=5.0) as ls, \
            c.Listener(E, p.verifier, h_e, port=base + 4, timeout=6.0) as le:
        n = nodes["n"] = net.node("n", net.args("n", net.token("n", "tempus_edge"), [S.peer_id], [(s_addr, S.pub)])
                                  + ["tok2", net.token("n", "tempus_edge", 1000, 2500).hex()])
        n.wait(r"^join: done$")
        quiet()
        # row 2: the node joined through the client: one sample per store
        check([(k, st) for k, st, _ in seen_s] == [("sample", "tempus_edge"), ("sample", "tempus_bridge"), ("sample", "tempus_sentinel")],
              "the join did not ask the client's sentinel for the three stores: %r" % seen_s)
        joined[0] = True
        # ---- the sentinel's steps (cs.role 1 to 10)
        one = step(1, S, c.sample("tempus_sentinel", 2), kind="sample_reply")
        two = step(2, S, c.sample("tempus_sentinel", 2), kind="sample_reply")
        check(view(one) == [s8 + "@0"] and view(two) == view(one), "rows 2, 23: the sentinel store's samples: %s, %s" % (one.line(), two.line()))
        step(3, S, c.tick("tempus_sentinel"), kind="done")
        check(seen_s[-1] == ("shuffle", "tempus_sentinel", []), "rows 5, 10: the shuffle of the sentinel store: %r" % (seen_s[-1],))
        out = step(4, S, c.sample("tempus_sentinel", 2), kind="sample_reply")
        # the entry the client answered with, and the client itself: the partner that answered is put back at age 0 in a
        # store that is not of the node's own type (ruling NQ-15); before the ruling the store held the answered entry alone
        check(sorted(view(out)) == sorted([id8(b3("tempus_sentinel", 0)) + "@1", s8 + "@0"]), "the sentinel store after its shuffle: " + out.line())
        step(5, S, c.shuffle("tempus_sentinel", [S.entry(0), x(3, 7, typ="tempus_sentinel")]), kind="shuffle_reply")
        step(6, S, c.tick("tempus_bridge"), kind="done")
        n.wait(r"^view tempus_bridge: %s@0$" % s8)
        check(seen_s[-1][:2] == ("sample", "tempus_bridge"), "row 22: the node did not ask its sentinel again: %r" % (seen_s[-1],))
        quiet()
        ls.identity = SB
        step(7, SB, c.tick("tempus_bridge"), kind="done")
        check(seen_s[-1] == ("shuffle", "tempus_bridge", []), "rows 5, 10: the shuffle of the bridge store: %r" % (seen_s[-1],))
        step(8, SB, c.shuffle("tempus_bridge", [SB.entry(0)]), kind="shuffle_reply")
        ls.identity = S
        out = step(9, S, c.sample("tempus_bridge", 2), kind="sample_reply")
        check(sorted(view(out)) == sorted([id8(b3("tempus_bridge", 0)) + "@2", s8 + "@0"]), "the bridge store: " + out.line())
        refused(10, S, c.shuffle("tempus_sentinel", [x(1, 0)]))
        # ---- the edge's steps (ce.role 1 to 54)
        out = step(1, E, smp, kind="sample_reply")
        check(view(out) == [id8(x(1, 0)) + "@1"] and out.typ == "tempus_edge", "rows 2, 11, 14: " + out.line())
        step(2, E, c.shuffle("tempus_edge", [E.entry(0), x(2, 2)]), kind="shuffle_reply")
        out = step(3, E, smp, kind="sample_reply")
        check(e8 + "@0" in view(out), "row 8: the client is not in the node's view at age 0: " + out.line())
        step(4, E, tck, kind="done")
        step(5, E, tck, kind="done")
        before = len(seen_e)
        step(6, E, tck, kind="done")
        got = dialed(6, before, "rows 4, 5, 6")
        check([(id8(e), e[0]) for e in got] == [(n8, 0)],
              "row 6: the shuffle frame does not hold the node's own entry at age 0 alone: %r" % ([(id8(e), e[0]) for e in got],))
        out = step(7, E, smp, kind="sample_reply")
        check(sorted(view(out)) == sorted([id8(x(2, 0)) + "@4", id8(x(3, 0)) + "@6", id8(x(4, 0)) + "@1"]), "the view after the client's answer: " + out.line())
        step(8, E, c.shuffle("tempus_edge", [E.entry(50), x(2, 1), x(3, 40)]), kind="shuffle_reply")
        before = len(seen_e)
        step(9, E, tck, kind="done")
        dialed(9, before, "row 7")
        step(10, E, smp, kind="sample_reply")
        old(11)
        before = len(seen_e)
        step(12, E, tck, kind="done")
        dialed(12, before, "row 17")
        out = step(13, E, smp, kind="sample_reply")
        check(id8(x(4, 0)) + "@0" not in view(out), "row 17: an entry of the refused frame is in the view: " + out.line())
        old(14)
        before = len(seen_e)
        step(15, E, tck, kind="done")
        dialed(15, before, "row 18, closes with no reply")
        old(16)
        before = len(seen_e)
        step(17, E, tck, kind="done", timeout=8.0)
        dialed(17, before, "rows 18, 21, silent")
        quiet(1.0)
        step(18, E, smp, kind="sample_reply")
        old(19)
        before = len(seen_e)
        step(20, E, tck, kind="done")
        dialed(20, before, "row 18, a wrong frame")
        # P1, P2 (Python only): the partner closes where its advert is due; the partner is silent there
        old("P1a")
        le.misbehaviour = c.close_at("advert")
        step("P1", E, tck, kind="done")
        old("P2a")
        le.misbehaviour = c.silent_at("advert", 2.4)
        step("P2", E, tck, kind="done", timeout=8.0, wait=1.2)
        le.misbehaviour = None
        # row 12
        prod, other = c.fixture_key(0), c.fixture_key(96)
        tok = lambda **kw: c.make_token(kw.get("signer", prod), "k1", kw.get("sub", E.pub), kw.get("typ", "tempus_edge"), kw.get("nbf", 1000), kw.get("exp", 2000))  # noqa: E731
        refused(21, E.with_token(tok(signer=other)), smp)
        refused(22, E.with_token(tok(exp=1400)), smp)
        refused(23, E.with_token(tok(nbf=1800)), smp)
        refused(24, E.with_token(tok(sub=c.Identity(c.seed_of(96), b"").pub)), smp)
        refused(25, E.with_token(tok(typ="tempus_bridge")), smp)
        refused(26, E, smp, misbehaviour=c.wrong_advert(c.advert(c.descriptor(x(1, 0)[1][A("id")], E.pub, E.addr, E.token))))
        # 27: tempus/2 has no proof of possession of its own, the handshake is the proof: the node's address dialed with
        # another peer's key. P3 to P5 and P7 (Python only), row 26: what the session link refuses
        no_session(27, "another peer's key", key=x(1, 0)[1][A("pub")])
        no_session("P3", "a first sealed message with one bit changed", **c.tampered_session())
        no_session("P4", "another prologue", **c.other_prologue())
        no_session("P5", "bytes that are no message 1", **c.raw_handshake(b"hello" * 8))
        no_session("P7", "a message 1 of zeros", **c.raw_handshake(bytes(10000)))
        out = step(28, E.with_token(c.make_token(other, "k0", E.pub, "tempus_edge", 1000, 2000)), smp, want="key_rotated")
        check(out.kid == b"k1", "row 13: key_rotated names another kid: " + out.line())
        # row 19
        short = dict(x(2, 0)[1])
        short[A("id")] = short[A("id")][:63]
        wrong = [b"\x82" + smp[1:], smp[:-1], smp + b"\x00", bytes([131, 104, 1]) + c.etf_encode(A("done"))[1:], bad_kind,
                 c.etf_encode({A("t"): A("done"), A("ver"): 1}),
                 c.etf_encode({A("n"): 1, A("store"): A("done"), A("t"): A("sample")}),
                 bytes([131]) + b"\x6c\x00\x00\x00\x01" * 8 + b"\x6a" * 9,
                 c.shuffle("tempus_edge", [E.entry(0), x(1, 1), x(2, 1), x(3, 1)]),
                 c.shuffle("tempus_edge", [E.entry(65536)]),
                 c.shuffle("tempus_edge", [(0, short)])]
        for k, body in enumerate(wrong, start=29):
            refused(k, E, smp, misbehaviour=c.wrong_frame_at("request", body))
        refused(40, E, smp, misbehaviour=c.oversize_frame_at("request"))
        refused(41, E, c.sample("tempus_edge", 9))
        refused("P6", E, smp, misbehaviour=c.oversize_frame_at("advert"))
        refused(42, E, c.shuffle("tempus_edge", [ident(128, "tempus_sentinel", 2000, dead).entry(0)]))
        # row 37
        # (node O is not a test node: its clock is the system's, ruling NQ-11, so the token for it ends far away)
        refused(43, E.with_token(tok(exp=4000000000)), tck, at=o_at)
        # P9, P10 (Python only), ruling NQ-11: node O reads the system clock. The trial's own tokens (valid 1000 to 3000
        # seconds after 1970, which test node N admits at its clock of 1500) have expired for it, and a token that
        # begins at 3900000000 is not valid yet; the reason is in O's output. Neither line holds a time of day.
        refused("P9", E, smp, at=o_at)
        refused("P10", E.with_token(tok(nbf=3900000000, exp=4000000000)), smp, at=o_at)
        # row 26: a peer that connects and says nothing is closed at the handshake's bound
        t0 = time.monotonic()
        with socket.create_connection(("127.0.0.1", base), timeout=3.0) as raw:
            raw.settimeout(8.0)
            try:
                data = raw.recv(16)
            except socket.timeout:
                data = None
        took = time.monotonic() - t0
        check(data == b"" and 1.0 < took < 6.0, "row 26: a connection that says nothing was not closed at the handshake bound (%.1f s, %r)" % (took, data))
        quiet()
        # P8 (Python only), row 20: inflight_max is 2: two connections stay silent before their advert, the third is closed
        held = [threading.Thread(target=c.dial, args=(n_addr, net.key("n"), E, p.verifier, smp),
                                 kwargs={"misbehaviour": c.silent_at("advert", 1.6), "timeout": 4.0}) for _ in range(2)]
        for t in held:
            t.start()
            time.sleep(0.5)
        out = c.dial(n_addr, net.key("n"), E, p.verifier, smp, timeout=3.0)
        check(out.what in ("closed", "handshake_failed") and out.stage in ("handshake", "advert", "reply"), "row 20: the connection beyond inflight_max was served: " + out.line())
        for t in held:
            t.join()
        quiet(1.0)
        step("P8", E, smp, kind="sample_reply")
        # row 16
        step(44, E, c.shuffle("tempus_edge", [b3("tempus_edge", 1, exp=1600)]), kind="shuffle_reply")
        step(45, E, c.clock(1700000), kind="done")
        p.clock[0] = 1700
        step(46, E, tck, kind="done")
        out = step(47, E, smp, kind="sample_reply")
        check(id8(b3("tempus_edge", 0)) not in " ".join(view(out)), "row 16: the expired entry is still sampled: " + out.line())
        # row 15: the client answers the node's advert with key_rotated; the node's application passes a new token
        old(48)
        le.verifier = k9
        step(49, E, tck, kind="done")
        n.wait(r"^own token replaced$")
        le.verifier = p.verifier
        quiet()
        old(50)
        before = len(seen_e)
        step(51, E, tck, kind="done")
        got = dialed(51, before, "row 15")
        mine = [e for e in got if id8(e) == n8]
        check(len(mine) == 1 and mine[0][0] == 0 and c.read_token(mine[0][1][A("token")])[0]["exp"] == 2500,
              "row 15: the node's entry does not carry the new token")
        step(52, E, c.clock(2600000), kind="done")
        step(53, E, tck, kind="done")
        p.clock[0] = 2600
        out = step(54, E, smp, want="refused")
        check("expired" in out.reason, "row 15: the client did not refuse the node's expired token: " + out.line())
        # P11 (Python only), ruling NQ-14: shuffle_timeout_ms (2000 here) is ONE bound from the accept to the close. The
        # client connects, waits a second before its handshake, finishes it and then seals nothing: the node closes two
        # seconds after the accept, not two seconds after the handshake (three seconds, as it would be if each stage
        # had the bound to itself). The wait for the dialer's first sealed message is inside the same bound.
        t0 = time.monotonic()
        raw = socket.create_connection(("127.0.0.1", base), timeout=3.0)
        time.sleep(1.0)
        c.pqnoise.initiate(raw, E.key, net.key("n"), E.token)
        shook = time.monotonic() - t0
        raw.settimeout(8.0)
        try:
            while raw.recv(4096):
                pass
            ended = "closed"
        except socket.timeout:
            ended = "still open"
        except OSError:
            ended = "closed"
        took = time.monotonic() - t0
        raw.close()
        check(ended == "closed" and shook < 1.8 and 1.7 < took < 2.75,
              "NQ-14: a connection silent after a late handshake was not closed at one bound from its accept "
              "(handshake done at %.2f s, %s at %.2f s; 2.0 s wanted, 3.0 s is one bound per stage)" % (shook, ended, took))
        quiet()
    print("[c2] the Python client's steps passed (%d requests)" % len(p.log))


def c3(leaf):
    """C3 (trials/c3_tempus_bridge): node T (TRUST), bridges B1 and B2, the Silica client (nodes/c, scenario c.role) and the
    Python client. Order: T, B1, B2; the Python client's first part (row 29: B1 learns B2 through a listening client with a
    bridge token); the Silica client's scenario; the Python client's second part (the same steps as c.role with its own
    identity, then what only it does: the rate bound, a second edge served while the first is at its bound, a bridge lost,
    and bridge B1 quarantined at T by the trial itself, design 17.7). C3_ONLY=python or C3_ONLY=silica walks one client."""
    A = c.Atom
    base = trial_ports.TABLE["c3_tempus_bridge"][0]
    b1_addr, b2_addr, lp = ("127.0.0.1:%d" % (base + k) for k in (1, 2, 3))
    only = os.environ.get("C3_ONLY", "")
    p = Peer()
    # T is a TRUST node; a bridge has a TRUST identity and a TEMPUS identity; the Silica client has a TEMPUS identity
    net = Net(leaf, {n: "nodes/%s/dangerous_%s" % (n, n) for n in ("t", "b1", "b2", "c")}, trust=("t", "b1", "b2"),
              tempus=("b1", "b2", "c"))
    b1, b2 = (b1_addr, net.key("b1")), (b2_addr, net.key("b2"))          # a bridge is asked at its address and key

    def ident(first, typ, addr):
        return c.fixture_identity(first, typ, 1000, 3000, addr=addr)

    P = ident(64, "tempus_edge", lp)          # the Python client's edge ("other")
    R = ident(128, "tempus_edge", lp)         # the edge of the rate bound ("sentinel"'s key with an edge token)
    H = ident(208, "tempus_edge", lp)         # the second edge, then the hostile one ("x3")
    N = ident(32, "tempus_edge", lp)          # the edge of the quarantine ("node")
    X4 = ident(224, "tempus_bridge", lp)
    b_tok = {n: net.token(n, "tempus_bridge", 1000, 3000) for n in ("b1", "b2")}
    B2E = (0, c.descriptor(net.id("b2"), net.key("b2"), b2_addr, b_tok["b2"]))     # bridge B2's own entry
    # every bridge's tempus whitelist: B1, B2 and the Python client's bridge identity
    wl = [net.id("b1"), net.id("b2"), X4.peer_id]

    def bridge_args(n):
        tt, bt = net.tids["t"], net.tids[n]
        return net.args(n, b_tok[n], wl) + ["trust.handle", bt["handle"], "trust.fp", bt["fp"], "t.fp", tt["fp"], "t.key", tt["key"]]

    seen = []

    def handler(rq):
        seen.append((rq.kind, str(rq.fields.get("store"))))
        if rq.kind == "shuffle":
            return c.shuffle_reply("tempus_bridge", [B2E])
        return c.CLOSE

    def call(rid, f, args, kind="call", m="demo"):
        return c.call_frame(rid, m, f, args, kind)

    def ask(who, at, body, want="reply", kind=None, wait=0.7):
        out = p.ask(at, who, body, want=want, kind=kind)
        quiet(wait)
        return out

    def result(who, addr, body, value):
        out = ask(who, addr, body, kind="result")
        check(c.result_value(out) == value, "a call to %s: wanted %r, got %s" % (addr[0], value, out.line()))
        return out

    def closed(who, addr, body, wait=0.7):
        return ask(who, addr, body, want="closed", wait=wait)

    nodes = {}
    try:
        tt = net.tids["t"]
        # T: its identity, and its two whitelist entries, the bridges' TRUST identities (roles/t_server.role)
        t = nodes["t"] = net.node("t", [tt["handle"], tt["fp"], net.tids["b1"]["fp"], net.tids["b1"]["key"],
                                        net.tids["b2"]["fp"], net.tids["b2"]["key"]])
        t.wait(r"listening on 127\.0\.0\.1")
        n1 = nodes["b1"] = net.node("b1", bridge_args("b1"))
        n1.wait(r"^join: no sentinel is configured$")
        n2 = nodes["b2"] = net.node("b2", bridge_args("b2"))
        n2.wait(r"^join: no sentinel is configured$")
        with c.Listener(X4, p.verifier, handler, port=base + 3, timeout=5.0):
            # ---- part 1, row 29: a client with a bridge token shuffles itself into B1's bridge store; a tick of that store
            # dials it (it is the only entry), and it answers with B2's entry; B1's bridge store then holds B2 alone
            ask(X4, b1, c.shuffle("tempus_bridge", [X4.entry(0)]), kind="shuffle_reply")
            ask(X4, b1, c.tick("tempus_bridge"), kind="done")
            check(seen == [("shuffle", "tempus_bridge")], "row 29: B1 did not dial the listening bridge client: %r" % seen)
            one = ask(P, b1, c.sample("tempus_bridge", 2), kind="sample_reply")
            check([e[1][A("addr")] for e in one.fields["entries"]] == [b2_addr.encode()], "row 29: B1's bridge store: " + one.line())
        if only != "python":
            ci = net.ids["c"]
            cl = nodes["c"] = net.node("c", [ci["handle"], ci["key"], ci["id"], "ppub", c.producer_pub().hex(),
                                             "wl", net.id("b1").hex() + net.id("b2").hex(), "b1.pub", net.ids["b1"]["key"],
                                             "b2.pub", net.ids["b2"]["key"], "id.5", ci["id"], "pub.5", ci["key"],
                                             "tok.5.6", net.token("c", "tempus_edge", 1000, 3000).hex()])
            cl.wait(r"^done$", timeout=180.0)
            quiet(1.0)
        if only == "silica":
            return 0
        # ---- part 2: the steps of c.role with the Python client's own identity
        smp = ask(P, b1, c.sample("tempus_bridge", 2), kind="sample_reply")              # 1 (row 30)
        entries = smp.fields["entries"]
        d = entries[7 % len(entries)][1]                                                  # the same draw as c.role's
        pick = (d[A("addr")].decode(), d[A("pub")])                                       # a pick is an address and a key
        result(P, pick, call("p2", "add", [2, 3]), 5)                                     # 2
        result(P, b1, call("p3", "add", [2, 3]), 5)                                       # 3 (row 32)
        result(P, b2, call("p4", "add", [2, 3]), 5)                                       # 4
        result(P, b1, call("p5", "onward", [20, 22]), 42)                                 # 5 (rows 25, 31)
        result(P, b2, call("p6", "onward", [20, 22]), 42)                                 # 6
        closed(P, b1, call("p7", "note", [7], kind="cast"))                               # 7 (row 24: a cast)
        closed(P, b1, call("p8", "crash", [1]))                                           # 8 (no error body)
        result(P, b1, call("p9", "add", [2, 3]), 5)                                       # 9
        closed(P, b1, call("p10", "slow", [1]))                                           # 10 (the call timeout)
        result(P, b1, call("p11", "add", [2, 3]), 5)                                      # 11
        held = []

        def hold(rid, n):
            th = threading.Thread(target=lambda: held.append(c.dial(b1[0], b1[1], P, p.verifier, call(rid, "hold", [n]), timeout=8.0)))
            th.start()
            n1.wait(r"bridge_admitted peer=\S+ call demo:hold/1")
            return th

        h1 = hold("p12", 1)                                                               # 12 (row 35)
        quiet()
        h2 = hold("p13", 2)                                                               # 13
        quiet()
        closed(P, b1, call("p14", "add", [2, 3]))                                         # 14: the in-flight bound
        result(H, b1, call("q14", "add", [2, 3]), 5)                                      # another edge is served meanwhile
        h1.join()
        h2.join()                                                                         # the bridge closes them at its call timeout
        check([o.what for o in held] == ["closed", "closed"], "row 35: the held calls: %s" % [o.line() for o in held])
        quiet()
        result(P, b1, call("p15", "release", []), 2)                                      # 15
        closed(P, b1, call("p16", "apply", [], m="erlang"))                               # 16 (rows 24, 34)
        closed(P, b1, call("p17", "secret", []))                                          # 17
        closed(P, b1, c.call_frame("p18", "demo", "add", [2, 3], arity=3))               # 18: arity 3, two arguments
        closed(P, b1, c.call_frame("p19", "demo", "add", [2, 3], arity=0))               # 19: the score passes the limit
        closed(P, b1, call("p20", "add", [2, 3]))                                         # 20: refused, the score
        # ---- the rate bound (row 35): 20 requests per hour for one peer; the 21st is refused, another peer is served
        for k in range(20):
            out = p.ask(b1, R, call("r%d" % k, "add", [k, 1]), kind="result")
            check(c.result_value(out) == k + 1, "row 35: request %d of the rate: %s" % (k + 1, out.line()))
        quiet()
        closed(R, b1, call("r20", "add", [2, 3]))
        result(H, b1, call("q21", "add", [2, 3]), 5)
        # ---- row 33: a bridge is lost
        n2.stop()
        del nodes["b2"]
        quiet()
        ask(H, b2, call("q22", "add", [2, 3]), want="unreachable")
        ask(H, b1, c.tick("tempus_bridge"), kind="done")
        gone = ask(H, b1, c.sample("tempus_bridge", 2), kind="sample_reply")
        check(gone.fields["entries"] == [], "row 33: B2 is still in B1's bridge store: " + gone.line())
        result(H, b1, call("q23", "add", [2, 3]), 5)
        # ---- design 17.7: B1 quarantined at T by the trial itself (its application's demo:bad calls a function T does not
        # permit for B1); edges then see closed and nothing else
        for k in range(3):
            closed(N, b1, call("n%d" % k, "bad", []))
        t.wait(r"quarantined")
        closed(N, b1, call("n3", "onward", [20, 22]))
        # ---- ruling NQ-19: what the connection actor refuses of an edge raises that edge's score at the bridge. Edge Q
        # never has a request answered or refused by the bridge itself: six refusals of its connections (a frame that is
        # no request, another peer's advert on its session, a frame above the ceiling, an expired token, a token
        # another key signed, silence where its request was due until the bound) take its score to 6, above the
        # limit of 5, and its first good request is then refused for its score.
        Q = ident(96, "tempus_edge", lp)
        prod = c.fixture_key(0)
        qtok = lambda signer=prod, exp=3000: c.make_token(signer, "k1", Q.pub, "tempus_edge", 1000, exp)  # noqa: E731
        good = call("s0", "add", [2, 3])
        p.ask(b1, Q, good, want="closed", misbehaviour=c.wrong_frame_at("request", c.etf_encode({A("t"): A("tempus_edge")})))
        quiet()
        # (the binding refusal comes second: it is judged before the token is verified, so it is reported with the id of
        # the handshake's key alone, and a bridge makes no table entry for a peer it holds no verified token of)
        p.ask(b1, Q, good, want="closed", misbehaviour=c.wrong_advert(H.advert()))
        quiet()
        p.ask(b1, Q, good, want="closed", misbehaviour=c.oversize_frame_at("request"))
        quiet()
        closed(Q.with_token(qtok(exp=1400)), b1, good)
        closed(Q.with_token(qtok(signer=c.fixture_key(96))), b1, good)
        p.ask(b1, Q, good, want="closed", misbehaviour=c.silent_at("request", 7.0), timeout=9.0)
        quiet()
        n1.wait(r"bridge_score peer=\S+ raised to 6 by timeout")
        closed(Q, b1, call("s1", "add", [2, 3]))
        n1.wait(r"bridge_refused peer=\S+ score 6 is above the limit 5")
        # an edge the bridge has never served and whose token the producer did not sign gets no entry (the table is
        # bounded by tokens the producer signed): Z is refused twice, then served with a score of 0
        Z = ident(112, "tempus_edge", lp)
        ztok = c.make_token(c.fixture_key(96), "k1", Z.pub, "tempus_edge", 1000, 3000)
        closed(Z.with_token(ztok), b1, good)
        closed(Z.with_token(c.make_token(prod, "k1", Z.pub, "tempus_edge", 1000, 1400)), b1, good)
        result(Z, b1, call("z0", "add", [2, 3]), 5)
        # a caller with no token of the current producer cannot raise another peer's score. W completes the handshake
        # with its own key and sends an advert that claims Z's id, with a token under an old kid (nobody verifies such
        # a token: the bridge answers key_rotated), and behind it the length of an oversize frame. The bridge refuses
        # the frame; the refusal is counted against the id of the handshake's key, W's, of which the bridge has no
        # entry, and never against the id the advert claims. Z is still served, and its score is as it was.
        W = ident(144, "tempus_edge", lp)
        wtok = c.make_token(c.fixture_key(1), "k0", W.pub, "tempus_edge", 1000, 4000000000)
        claim = c.advert(c.descriptor(Z.peer_id, W.pub, lp, wtok))
        out = c.dial(b1[0], b1[1], W.with_token(wtok), p.verifier, good,
                     misbehaviour=c.raw_bytes_at("advert", c.raw_frame(claim) + struct.pack(">I", c.FRAME_MAX + 1)))
        check(out.what in ("key_rotated", "closed"), "the caller with an old kid: " + out.line())
        # the audit lines name the PROVEN caller, W (the SHA-512 of the key of its handshake), as every audit line of a
        # connection does (owner's decision, 2026-12-22); no line of this connection names Z, whose id the advert claims
        n1.wait(r"key_rotated peer=%s the peer's token is under another kid" % W.peer_id.hex()[:16])
        n1.wait(r"protocol_error peer=%s frame refused before decoding: too_large" % W.peer_id.hex()[:16])
        quiet()
        for event in ("key_rotated", "protocol_error"):
            check("%s peer=%s" % (event, Z.peer_id.hex()[:16]) not in n1.text(),
                  "the bridge wrote Z's id into a %s line on the word of an advert it had not verified" % event)
        check("bridge_score peer=%s raised" % Z.peer_id.hex()[:16] not in n1.text(),
              "the bridge raised Z's score on the word of an advert it had not verified")
        result(Z, b1, call("z1", "add", [2, 3]), 5)
        print("[c3] the Python client's steps passed (%d requests)" % len(p.log))
    finally:
        for n in list(nodes.values()):
            n.stop()
        net.forget()
    return 0


def t6(leaf):
    """T6 (trials/t6_tempus_clock): what a node does with a clock that fails or goes back, on running nodes, and that a
    program built without the test unit refuses the test frames. Three programs, each in its own directory under nodes/:
    H and S are test programs (externally driven, with the test unit of src/tempus_test: a clock frame is a clock
    reading, judged by the node's configured choices); P is shaped like a production program. Every step waits for the
    node line that ends it. Two steps wait for a real time to pass (the join's retry of 3 s, and the later reading of a
    clock frame); nothing of the wall clock is printed."""
    base = trial_ports.TABLE["t6_tempus_clock"][0]
    h_addr, s_addr, p_addr, sent_addr, c_addr = ("127.0.0.1:%d" % (base + k) for k in (0, 1, 2, 3, 4))
    net = Net(leaf, {n: "nodes/%s/dangerous_%s" % (n, n) for n in ("h", "s", "p")})
    h_at, s_at, p_at = (h_addr, net.key("h")), (s_addr, net.key("s")), (p_addr, net.key("p"))
    E = c.fixture_identity(64, "tempus_edge", 1000, 3000, addr=c_addr)
    short = c.fixture_identity(64, "tempus_edge", 1000, 1480, addr=c_addr)       # ends at 1480
    far = c.fixture_identity(64, "tempus_edge", 1000, 4000000000, addr=c_addr)   # valid by the machine's clock
    SENT = c.fixture_identity(128, "tempus_sentinel", 1000, 3000, addr=sent_addr)
    wl = [SENT.peer_id]
    smp, tck = c.sample("tempus_edge", 3), c.tick("tempus_edge")
    p = Peer()
    asked = []

    def sentinel(rq):
        asked.append((rq.kind, str(rq.fields.get("store"))))
        return c.sample_reply(rq.fields["store"], []) if rq.kind == "sample" else c.CLOSE

    def ask(at, who, body, want="reply", kind=None, wait=0.7):
        out = p.ask(at, who, body, want=want, kind=kind)
        quiet(wait)
        return out

    def shut(at, who, body):
        """the node closes the connection at once, before any frame: the dial ends closed or with a failed handshake"""
        out = c.dial(at[0], at[1], who, p.verifier, body, timeout=4.0)
        p.log.append(out.line())
        check(out.what in ("closed", "handshake_failed"), "a connection to %s was not closed: %s" % (at[0], out.line()))
        quiet()
        return out

    nodes = {}
    try:
        # ---- H: clock_back hold, clock_fail continue
        h = nodes["h"] = net.node("h", net.args("h", net.token("h", "tempus_edge"), wl))
        h.wait(r"^join: no sentinel is configured$")
        quiet()
        # H1. the clock goes back by 50 s: the node holds its time (1500)
        ask(h_at, E, c.clock(1450000), kind="done")
        h.wait(r"the node holds its time")
        # H2. it goes on admitting by the held time: a token that ended at 1480 is refused (it has expired at 1500; by
        #     the clock's own 1450 it would be valid), a good one is served, and a tick is taken
        ask(h_at, short, smp, want="closed")
        ask(h_at, E, smp, kind="sample_reply")
        ask(h_at, E, tck, kind="done")
        #     ... and what the test unit does not serve is refused as on a node without it: a frame of no kind, and
        #     a clock frame that breaks a bound (the reason is in H's output)
        ask(h_at, E, c.etf_encode({c.Atom("t"): c.Atom("tempus_edge")}), want="closed")
        ask(h_at, E, c.clock(5, 0, 6), want="closed")
        # H3. a reading that is still behind changes nothing and prints nothing
        ask(h_at, E, c.clock(1460000), kind="done")
        ask(h_at, short, smp, want="closed")
        # H4. the clock reaches the held time: the hold ends
        ask(h_at, E, c.clock(1500000), kind="done")
        h.wait(r"has reached the held time")
        # H5. a reading fails: the node goes on with its last reading, admits and ticks
        ask(h_at, E, c.clock(c.NO_TIME), kind="done")
        h.wait(r"goes on with its last reading$")
        h.wait(r"^application: told \(86\)")
        ask(h_at, E, smp, kind="sample_reply")
        ask(h_at, E, tck, kind="done")
        # H6. the next good reading is taken without a line; a second failure is told again
        ask(h_at, E, c.clock(1510000), kind="done")
        ask(h_at, E, c.clock(c.NO_TIME), kind="done")
        h.wait(r"goes on with its last reading$")
        quiet()
        nodes.pop("h").stop()

        # ---- S: clock_back stop with a limit of 60 s, clock_fail pause; its sentinel does not listen yet
        s = nodes["s"] = net.node("s", net.args("s", net.token("s", "tempus_edge"), wl, [(sent_addr, SENT.pub)]))
        s.wait(r"^join: no sentinel answered for tempus_edge; waiting to try again$")
        # S1. the reading fails: the node waits for its clock. The frame also holds the reading that ends the wait, 7 s
        #     later (no frame can bring it: the waiting node closes every connection)
        ask(s_at, E, c.clock(c.NO_TIME, 7000, 1500000), kind="done", wait=0.2)
        s.wait(r"admits no connection and does not tick until it is read again$")
        s.wait(r"^application: told \(86\)")
        # S2. an accepted connection is closed at once (audit line clock_refused)
        shut(s_at, E, smp)
        s.wait(r"clock_refused")
        # S3. the join's retry falls due (3 s after the failed dial): it is not dialed, it waits for the clock
        s.wait(r"^join: the request for tempus_edge waits until the system clock is read again$")
        with c.Listener(SENT, p.verifier, sentinel, port=base + 3, timeout=5.0):
            # S4. the clock is read again: one line, and the waiting request is dialed at once
            s.wait(r"^clock: the system clock is read again$")
            s.wait(r"^join: done$")
            quiet()
            check([k for k, _st in asked] == ["sample"] * 3, "the join after the wait did not ask the sentinel for the three stores: %r" % asked)
        ask(s_at, E, smp, kind="sample_reply")
        # S5. a step back of 30 s, inside the limit: followed
        ask(s_at, E, c.clock(1470000), kind="done")
        s.wait(r"went back by 30 s; the node follows it$")
        ask(s_at, E, smp, kind="sample_reply")
        # S6. a step back of 100 s, above the limit: the node stops. The frame holds a later, good reading too.
        ask(s_at, E, c.clock(1370000, 2500, 2000000), kind="done", wait=0.2)
        s.wait(r"the node has stopped")
        s.wait(r"^application: told \(87\)")
        # S7. an accepted connection is closed at once (audit line clock_stopped)
        shut(s_at, E, smp)
        s.wait(r"clock_stopped")
        # S8. the later reading comes and changes nothing: the node stays stopped
        s.wait(r"^clock: 2000 s \(the later reading of a clock frame\)$")
        quiet()
        shut(s_at, E, smp)
        s.wait(r"clock_stopped")
        quiet()
        nodes.pop("s").stop()

        # ---- P: built without the test unit; its clock is the machine's
        # P's own token is valid by any present clock: it reads the machine's
        pn = nodes["p"] = net.node("p", net.args("p", net.token("p", "tempus_edge", 1000, 4000000000), wl))
        pn.wait(r"^join: no sentinel is configured$")
        quiet()
        ask(p_at, far, smp, kind="sample_reply")
        for body in (tck, c.clock(1700000), c.clock(c.NO_TIME, 1000, 1700000)):
            ask(p_at, far, body, want="closed")
        ask(p_at, far, smp, kind="sample_reply")
    finally:
        for n in list(nodes.values()):
            n.stop()
        net.forget()
    print("[t6] the client's steps passed (%d requests)" % len(p.log))
    return 0


def c4(leaf, cases):
    """trials/c4_tempus_boot: the one program, once for each value that is to be wrong; boot.CASE.sout each"""
    me = c.fixture_identity(32, "tempus_edge", 1000, 2000)
    bridge = c.make_token(c.fixture_key(0), "k1", me.pub, "tempus_bridge", 1000, 2000)
    for case in cases:
        r = subprocess.run([os.path.abspath(os.path.join(leaf, "dangerous_boot")), case, me.pub.hex(), me.peer_id.hex(),
                            me.token.hex(), bridge.hex(), c.producer_pub().hex()], cwd=leaf, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60)
        with open(os.path.join(leaf, "boot.%s.sout" % case), "w") as f:
            f.write(r.stdout.decode("utf-8", "replace") + "exit=%d\n" % r.returncode)
    return 0


SCENARIOS = {"t3": t3, "c2": c2, "c3": c3, "t6": t6, "c4": c4}


def main(argv):
    if len(argv) < 3 or argv[1] not in SCENARIOS or (len(argv) > 3 and argv[1] != "c4"):
        print(__doc__)
        return 2
    if argv[1] == "c4":
        return c4(os.path.abspath(argv[2]), argv[3:])
    return SCENARIOS[argv[1]](os.path.abspath(argv[2]))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
