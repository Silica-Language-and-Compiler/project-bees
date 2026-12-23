#!/usr/bin/env python3
"""Run the trial of the Swift example TEMPUS client (trials/c5_tempus_swift).

    bees_tempus_swift_trial.py LEAF_DIR PATH_OF_tempus-client

The node executables of the leaf are started as tools/bees_tempus_trial.py starts them (its Node class). The Swift client
is used through its command line only (example_tempus_clients/swift): `listen` processes that stay up, and one `dial`
process per request. Every line the Swift client prints is checked here (a failed check fails the trial) and written to
swift.sout in the leaf, which is compared with its golden. Nothing of the wall clock is printed.

Three parts:
  N  node N, a test node whose clock is the trial's 1500. It joins through the Swift client listening as its sentinel;
     the Swift client then dials it as that sentinel and as an edge, is dialed by it for a shuffle, and sees its refusals.
     The Swift client sends no test-only frame: the ticks that make N shuffle are sent here, with the Python test support.
  P  node P, which reads the system clock. The Swift client listens as its sentinel and dials it, with the system clock.
  X  the Swift client against the Python test support, with no node: both ways, the same bytes, and every refusal
     that needs a peer that misbehaves on purpose (the test support can; a node never does).

tempus/2 (development-plan/semp-pqnoise.md 14.12). A connection is dialed to a key: every dial of the Swift client is
given the public key of the peer it dials (--peer-key). A Silica node's identity is made by a provisioning run in its
own directory (LEAF/nodes/NAME: its key store is there) and is new in every run: its peer id is written <n> or <p> in
every output. The Swift client's and the Python peer's keys are TEST ONLY, from fixed seeds (the same seed gives the
same key in both languages); tokens are signed by the TEST producer. Ports come from tools/trial_ports.py.
"""
import os
import re
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "example_tempus_clients", "python"))  # the example Python client
import bees_tempus_client as c  # noqa: E402
import trial_ports  # noqa: E402
from bees_tempus_trial import Net, check, quiet  # noqa: E402

BASE = trial_ports.TABLE["c5_tempus_swift"][0]
N_ADDR, P_ADDR, SN_ADDR, E_ADDR, SP_ADDR, PY_ADDR, SX_ADDR, DEAD = ("127.0.0.1:%d" % (BASE + k) for k in range(8))
PRODUCER_PUB = c.producer_pub().hex()
FAR = 4000000000                    # a token's end that any present clock is before
BINDING = "the advert's pub is not the key of the handshake"


def seed(first):
    """the seed of the TEST ONLY identity key first.., as the Swift command line takes it (--seed)"""
    return c.seed_of(first).hex()


def pub(first):
    """the public key of the TEST ONLY identity key first.. (the same key in Python and in Swift)"""
    return c.Identity(c.seed_of(first), b"").pub


def id8(first):
    """the first 8 bytes of the peer id of the TEST ONLY key first.., as the clients print a peer"""
    return c.peer_id(pub(first))[:8].hex()


class Swift:
    """The Swift client's command line, and the file its lines go to."""

    def __init__(self, exe, out_path):
        self.exe, self.out = exe, open(out_path, "w")
        self.listeners = []
        self.rename = lambda text: text          # Net.rename, once the Silica nodes have their identities

    def say(self, text):
        self.out.write(text + "\n")
        self.out.flush()

    def checks(self, clock, kid="k1", timeout="5", length=3, more=()):
        return ["--producer-pub", PRODUCER_PUB, "--kid", kid] + clock + ["--skew", "10", "--timeout", timeout,
                                                                         "--shuffle-length", str(length)] + list(more)

    def dial(self, label, at, who, clock, request, want, any_order=False, **kw):
        """One request, to `at`: (address, the public key of the peer that listens there). `want` is the whole line
        expected, or a function of the line. any_order: the entries of the reply are written in sorted order (a node
        that is not a test node draws its sample from the platform's random source, so their order is not the same on
        every run). A Silica node's peer id is written <NAME> (Net.rename) before the line is compared and written."""
        addr, key = at
        r = subprocess.run([self.exe, "dial", addr, "--peer-key", key.hex()] + who + self.checks(clock, **kw) + request,
                           capture_output=True, text=True, timeout=60)
        line = r.stdout.strip()
        check(r.returncode == 0 and "\n" not in line, "%s: the Swift client ended with %d: %s %s" % (label, r.returncode, r.stdout, r.stderr))
        line = self.rename(line)
        if any_order:
            line = re.sub(r"entries=\[([^\]]*)\]", lambda m: "entries=[%s]" % ",".join(sorted(m.group(1).split(","))), line)
        self.say("%s -> %s" % (label, line))
        check(want(line) if callable(want) else line == want, "%s: wanted %s, got: %s" % (label, "another line" if callable(want) else want, line))
        return line

    def listen(self, label, addr, who, clock, entries=(), **kw):
        lis = Listening(self, label, [self.exe, "listen", addr] + who + self.checks(clock, **kw)
                        + [x for e in entries for x in ("--test-entry", e)])
        self.listeners.append(lis)
        return lis

    def close(self):
        for lis in self.listeners:
            lis.stop()
        self.out.close()


class Listening:
    """A `tempus-client listen` process. next(label, want) waits for the line of the next connection."""

    def __init__(self, swift, label, argv):
        self.swift, self.lines, self.taken = swift, [], 0
        self.lock = threading.Condition()
        self.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        threading.Thread(target=self._read, daemon=True).start()
        first = self._take(10.0)
        check(first is not None and first.startswith("listening "), "%s: the Swift listener did not start: %r %s" % (
            label, first, "" if self.proc.poll() is None else self.proc.stderr.read()))
        swift.say("%s -> %s" % (label, first))

    def _read(self):
        for line in self.proc.stdout:
            with self.lock:
                self.lines.append(line.rstrip("\n"))
                self.lock.notify_all()

    def _take(self, wait):
        until = time.monotonic() + wait
        with self.lock:
            while len(self.lines) <= self.taken:
                left = until - time.monotonic()
                if left <= 0:
                    return None
                self.lock.wait(left)
            self.taken += 1
            return self.lines[self.taken - 1]

    def pending(self):
        with self.lock:
            return len(self.lines) - self.taken

    def next(self, label, want, wait=15.0):
        line = self._take(wait)
        check(line is not None, "%s: the Swift listener reported no connection" % label)
        line = self.swift.rename(line)
        self.swift.say("%s -> %s" % (label, line))
        check(want(line) if callable(want) else line == want, "%s: wanted %s, got: %s" % (label, "another line" if callable(want) else want, line))
        return line

    def stop(self):
        if self.proc.poll() is None:
            try:
                self.proc.stdin.close()
            except OSError:
                pass
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        with self.lock:
            left = self.lines[self.taken:]
        check(not left, "a Swift listener reported connections nobody waited for: %r" % left)


def with_nodes(leaf, sw):
    now = ["--now", "1500"]
    net = Net(leaf, {"n": "dangerous_n", "p": "dangerous_p"})        # each node's identity, made by its provisioning run
    sw.rename = net.rename
    s8, e8, x1, x2 = id8(128), id8(64), id8(176), id8(192)
    s_pub, e_pub = pub(128), pub(64)
    N, P = (N_ADDR, net.key("n")), (P_ADDR, net.key("p"))            # a node is dialed at its address and to its key
    # the Swift client's two identities: S, the sentinel the nodes join through (its peer id is the one entry of each
    # node's tempus whitelist), and E, an edge
    S = ["--seed", seed(128), "--addr", SN_ADDR, "--test-token", "tempus_sentinel:1000:3000"]
    E = ["--seed", seed(64), "--addr", E_ADDR, "--test-token", "tempus_edge:1000:3000"]
    wl = [c.peer_id(s_pub)]

    def e_with(token):
        return ["--seed", seed(64), "--addr", E_ADDR] + token

    nodes = {}
    ticker = c.fixture_identity(112, "tempus_edge", 1000, 3000, addr=DEAD)   # the trial tool's own peer, for the ticks
    py = c.Verifier(c.producer_pub(), "k1", 1500, 10)
    try:
        # ---------------- N: a test node, clock 1500
        sw.say("# N: node N, a test node whose clock is 1500")
        ls = sw.listen("N0 the Swift client listens as the sentinel", SN_ADDR, S, now, entries=[
            "tempus_edge=1:176:tempus_edge:1000:2000:" + DEAD, "tempus_sentinel=0:128:tempus_sentinel:1000:3000:" + SN_ADDR])
        n = nodes["n"] = net.node("n", net.args("n", net.token("n", "tempus_edge"), wl, [(SN_ADDR, s_pub)]))
        n.wait(r"^join: done$")
        quiet()
        # the node joined through the Swift client: one sample per store, each admitted and answered
        served = "served sample n=%d store=%s sent=reply peer=<n> typ=tempus_edge"
        ls.next("N0 the node's join, edge store", served % (3, "tempus_edge"))
        ls.next("N0 the node's join, bridge store", served % (2, "tempus_bridge"))
        ls.next("N0 the node's join, sentinel store", served % (2, "tempus_sentinel"))
        peer = " peer=<n> typ=tempus_edge"
        # the node keeps the sentinel it joined through (ruling NQ-12)
        sw.dial("N1 as the sentinel: sample tempus_sentinel 2", N, S, now, ["sample", "tempus_sentinel", "2"],
                "reply sample_reply entries=[0:%s] store=tempus_sentinel%s" % (s8, peer), length=2)
        quiet()
        sw.dial("N2 as an edge: sample tempus_edge 3", N, E, now, ["sample", "tempus_edge", "3"],
                "reply sample_reply entries=[1:%s] store=tempus_edge%s" % (x1, peer))
        quiet()
        sw.dial("N3 shuffle tempus_edge, its own entry at age 0", N, E, now, ["shuffle", "tempus_edge"],
                lambda ln: ln.startswith("reply shuffle_reply entries=[") and ln.endswith(" store=tempus_edge" + peer))
        quiet()
        sw.dial("N4 sample: the client is in the node's view at age 0", N, E, now, ["sample", "tempus_edge", "3"],
                lambda ln: ln.startswith("reply sample_reply ") and "0:" + e8 in ln)
        quiet()
        # the node dials the Swift client, to the key in the client's descriptor: the trial tool sends ticks until the
        # client is the oldest entry
        le = sw.listen("N5 the Swift client listens as the edge", E_ADDR, E, now, entries=["tempus_edge=4:192:tempus_edge:1000:2000:" + DEAD])
        ticks = 0
        while le.pending() == 0 and ticks < 4:
            out = c.dial(N_ADDR, net.key("n"), ticker, py, c.tick("tempus_edge"), timeout=8.0)
            check(out.what == "reply" and out.kind == "done", "a tick to node N (the trial tool's own, test-only frame): " + out.line())
            ticks += 1
            quiet(1.0)
        sw.say("N5 the trial tool sent node N %d test-only ticks" % ticks)
        le.next("N5 the node shuffles with the Swift client", "served shuffle entries=[0:<n>] store=tempus_edge sent=reply" + peer)
        quiet()
        sw.dial("N6 sample: the node took the entry the client answered with", N, E, now, ["sample", "tempus_edge", "3"],
                lambda ln: ln.startswith("reply sample_reply ") and "4:" + x2 in ln)
        quiet()
        # what a client sees of the node's refusals: a close with no reply where the reply was due (the node's advert
        # came before the node judged the client's), and the one frame key_rotated
        gone = "closed at=reply" + peer
        sw.dial("N7 an expired token", N, e_with(["--test-token", "tempus_edge:1000:1400"]), now, ["sample", "tempus_edge", "3"], gone)
        quiet()
        sw.dial("N8 a token that is not valid yet", N, e_with(["--test-token", "tempus_edge:1800:2000"]), now, ["sample", "tempus_edge", "3"], gone)
        quiet()
        other = c.fixture_key(96)
        sw.dial("N9 a token another key signed", N, e_with(["--token", c.make_token(other, "k1", e_pub, "tempus_edge", 1000, 2000).hex()]),
                now, ["sample", "tempus_edge", "3"], gone)
        quiet()
        sw.dial("N10 a token under the old kid", N, e_with(["--token", c.make_token(other, "k0", e_pub, "tempus_edge", 1000, 2000).hex()]),
                now, ["sample", "tempus_edge", "3"], "key_rotated at=reply kid=6b31" + peer)
        quiet()
        sw.dial("N11 a sample of more than the shuffle length", N, E, now, ["sample", "tempus_edge", "9"], gone, length=9)
        quiet()
        sw.dial("N12 a shuffle of the sentinel store that holds an edge's entry", N, E, now, ["shuffle", "tempus_sentinel"], gone)
        quiet()
        sw.dial("N13 a call to a node that serves no call: it refuses it, permission_denied", N, E, now, ["call", "m", "f", "2", "40"], gone)
        quiet()
        sw.dial("N14 a cast to a node that serves no call: it refuses it, permission_denied", N, E, now, ["cast", "m", "f"], gone)
        quiet()
        # what the client itself refuses of the node
        sw.dial("N15 the client's clock is past the node's token", N, E, ["--now", "2600"], ["sample", "tempus_edge", "3"],
                'refused at=advert peer=<n> reason="the token has expired"')
        quiet()
        # (its own token is the good one, under k1, given as bytes: --test-token would sign under the kid of the command line)
        k1_token = c.make_token(c.fixture_key(0), "k1", e_pub, "tempus_edge", 1000, 3000).hex()
        sw.dial("N16 the client holds another producer kid and says so", N, e_with(["--token", k1_token]), now, ["sample", "tempus_edge", "3"],
                'refused at=advert peer=<n> reason="key_rotated"', kid="k9")
        n.wait(r"key_rotated peer=\S+ the peer says this node's token is under another kid")
        quiet()
        sw.dial("N17 with a whitelist: an edge needs no entry in it", N, E, now, ["sample", "tempus_edge", "1"],
                lambda ln: ln.startswith("reply sample_reply "), more=["--whitelist-key", s_pub.hex()])
        quiet()
        sw.dial("N18 an address nobody listens on", (DEAD, net.key("n")), E, now, ["sample", "tempus_edge", "1"], "unreachable at=handshake")
        # a connection is dialed to a key: the node's address with another peer's key reaches nobody
        sw.dial("N19 the node's address, dialed with another peer's key", (N_ADDR, pub(176)), E, now, ["sample", "tempus_edge", "1"],
                'handshake_failed at=handshake reason="closed during the handshake"')
        n.wait(r"pq_refused peer=- ")
        quiet()
        ls.stop()
        le.stop()
        nodes.pop("n").stop()

        # ---------------- P: not a test node, the system clock
        sw.say("# P: node P, which reads the system clock; the Swift client reads it too")
        sw.say("# (P draws from the platform's random source: the entries of each reply are written here in sorted order)")
        real = ["--system-clock"]
        peer = " peer=<p> typ=tempus_edge"
        served = "served sample n=%d store=%s sent=reply" + peer
        gone = "closed at=reply" + peer
        SP = ["--seed", seed(128), "--addr", SP_ADDR, "--test-token", "tempus_sentinel:1000:%d" % FAR]
        far = e_with(["--test-token", "tempus_edge:1000:%d" % FAR])
        lp = sw.listen("P0 the Swift client listens as the sentinel", SP_ADDR, SP, real,
                       entries=["tempus_edge=2:176:tempus_edge:1000:%d:%s" % (FAR, DEAD)])
        pn = nodes["p"] = net.node("p", net.args("p", net.token("p", "tempus_edge", 1000, FAR), wl, [(SP_ADDR, s_pub)]))
        pn.wait(r"^join: done$")
        quiet()
        lp.next("P0 the node's join, edge store", served % (3, "tempus_edge"))
        lp.next("P0 the node's join, bridge store", served % (2, "tempus_bridge"))
        lp.next("P0 the node's join, sentinel store", served % (2, "tempus_sentinel"))
        sw.dial("P1 sample tempus_edge 3", P, far, real, ["sample", "tempus_edge", "3"],
                "reply sample_reply entries=[2:%s] store=tempus_edge%s" % (x1, peer), any_order=True)
        quiet()
        sw.dial("P2 shuffle tempus_edge, its own entry at age 0", P, far, real, ["shuffle", "tempus_edge"],
                lambda ln: ln.startswith("reply shuffle_reply entries=[") and ln.endswith(" store=tempus_edge" + peer), any_order=True)
        quiet()
        sw.dial("P3 sample: the client is in the node's view at age 0", P, far, real, ["sample", "tempus_edge", "3"],
                lambda ln: ln.startswith("reply sample_reply ") and "0:" + e8 in ln, any_order=True)
        quiet()
        sw.dial("P4 the trial's token of 1000 to 3000 has expired by the system clock", P, E, real, ["sample", "tempus_edge", "3"], gone)
        quiet()
        sw.dial("P5 a token that begins at 3900000000 is not valid yet", P, e_with(["--test-token", "tempus_edge:3900000000:%d" % FAR]), real,
                ["sample", "tempus_edge", "3"], gone)
        quiet()
        lp.stop()
    finally:
        for node in list(nodes.values()):
            node.stop()
        net.forget()                    # the nodes' key stores (the file, and on macOS its keys in the Keychain)


def with_python(sw):
    """The Swift client and the Python test support, with no node."""
    A = c.Atom
    now = ["--now", "1500"]
    e8, py8, t8 = id8(64), id8(160), id8(128)
    E = ["--seed", seed(64), "--addr", E_ADDR, "--test-token", "tempus_edge:1000:2000"]
    E_py = c.fixture_identity(64, "tempus_edge", 1000, 2000, addr=E_ADDR)       # the Swift client's identity, as Python makes it
    PY = c.fixture_identity(160, "tempus_edge", 1000, 2000, addr=PY_ADDR)
    THIRD = c.fixture_identity(128, "tempus_edge", 1000, 2000, addr=DEAD)
    forged = c.fixture_identity(128, "tempus_edge", 1000, 2000, addr=DEAD, producer=c.fixture_key(96))
    v = c.Verifier(c.producer_pub(), "k1", 1500, 10)
    smp = ["sample", "tempus_edge", "2"]
    peer = " peer=%s typ=tempus_edge" % py8
    result = c.etf_encode({A("t"): A("result"), A("ver"): 1, A("req_id"): b"1", A("value"): 42})
    other_result = c.etf_encode({A("t"): A("result"), A("ver"): 1, A("req_id"): b"zz", A("value"): 42})
    ver1 = c.etf_encode({A("t"): A("advert"), A("ver"): 1, A("d"): PY.descriptor()})
    at_py = (PY_ADDR, PY.pub)

    def refused(reason, who=peer):
        return 'refused at=reply%s reason="%s"' % (who, reason)

    # ---- X1: the Swift client dials the Python peer. Each step: (label, the Swift request, what the Python listener
    # does: its misbehaviour, another identity, or the handler's answer; the bytes the request must be; the Swift line)
    steps = [
        ("a sample", smp, {"answer": c.sample_reply("tempus_edge", [THIRD.entry(3)]), "body": c.sample("tempus_edge", 2)},
         "reply sample_reply entries=[3:%s] store=tempus_edge%s" % (t8, peer)),
        ("a shuffle", ["shuffle", "tempus_edge"], {"answer": c.shuffle_reply("tempus_edge", [THIRD.entry(1)]), "body_of": "shuffle"},
         "reply shuffle_reply entries=[1:%s] store=tempus_edge%s" % (t8, peer)),
        ("a call", ["call", "m", "f", "2", "40"], {"answer": result, "body": c.call_frame("1", "m", "f", [2, 40])},
         "reply result req_id=31 value=42 ver=1" + peer),
        ("a cast, which has no reply", ["cast", "m", "f"], {"answer": None, "body": c.call_frame("1", "m", "f", [], kind="cast")}, "closed at=reply" + peer),
        ("the peer presents somebody else's advert (the binding)", smp, {"mis": c.wrong_advert(THIRD.advert())},
         'refused at=advert peer=%s reason="%s"' % (t8, BINDING)),
        ("the peer's advert is of version 1 (tempus/1's)", smp, {"mis": c.wrong_advert(ver1)}, 'refused at=advert reason="ver is not 2"'),
        ("the peer sends a sample where its advert was due", smp, {"mis": c.wrong_advert(c.sample("tempus_edge", 1))},
         'refused at=advert reason="sample where advert was due"'),
        ("a reply with an entry another key signed, beside a good one", smp, {"answer": c.sample_reply("tempus_edge", [THIRD.entry(1), forged.entry(2)])},
         refused("entry 1: the signature does not verify")),
        ("a reply of more entries than the shuffle length", smp, {"answer": c.sample_reply("tempus_edge", [THIRD.entry(i) for i in range(4)])},
         refused("more entries than the shuffle length")),
        ("three entries to a sample of two", smp, {"answer": c.sample_reply("tempus_edge", [THIRD.entry(i) for i in range(3)])},
         refused("more entries than were asked for")),
        ("a shuffle reply to a sample", smp, {"answer": c.shuffle_reply("tempus_edge", [])}, refused("the reply is not the reply of the request")),
        ("a sample reply for another store", smp, {"answer": c.sample_reply("tempus_bridge", [])}, refused("the reply is for another store")),
        ("the test unit's done frame where the reply was due", smp, {"answer": c.done()}, refused("the reply is not the reply of the request")),
        ("a result with another req_id than the call's", ["call", "m", "f", "2", "40"], {"answer": other_result}, refused("the result is for another req_id")),
        ("a reply above the frame ceiling", smp, {"answer": c.send_raw(b"\x00\x10\x00\x01")}, refused("a frame above the ceiling")),
        ("a reply that is no term", smp, {"answer": c.send_raw(c.raw_frame(b"hello"))}, refused("bad_version")),
        ("the peer closes instead of replying", smp, {"answer": c.CLOSE}, "closed at=reply" + peer),
        ("the peer's token has expired", smp, {"who": c.fixture_identity(160, "tempus_edge", 1000, 1400, addr=PY_ADDR)},
         'refused at=advert peer=%s reason="the token has expired"' % py8),
        ("the peer's token is under the old kid: the client says key_rotated", smp,
         {"who": c.fixture_identity(160, "tempus_edge", 1000, 2000, addr=PY_ADDR, kid="k0", producer=c.fixture_key(96)), "python": ("key_rotated", b"k1")},
         'refused at=advert peer=%s reason="key_rotated"' % py8),
    ]
    sw.say("# X1: the Swift client dials the Python peer")
    seen = []

    def handler(rq):
        seen.append(rq.body)
        return steps[rq.index][2].get("answer", c.CLOSE)

    with c.Listener(PY, v, handler, port=BASE + 5, timeout=5.0, misbehaviour=lambda i: steps[i][2].get("mis")) as lis:
        for i, (label, rq, how, want) in enumerate(steps):
            lis.identity = how.get("who", PY)
            before = len(seen)
            sw.dial("X1.%d %s" % (i + 1, label), at_py, E, now, rq, want)
            (out,) = lis.outcomes(i + 1)[i:]
            if "body" in how or "body_of" in how:
                check(len(seen) == before + 1, "X1.%d: the Python peer read no request" % (i + 1))
                if "body" in how:
                    check(seen[-1] == how["body"], "X1.%d: the Swift client's request is not the bytes the Python example writes for it" % (i + 1))
                else:
                    # a shuffle carries the client's own entry, whose token is signed anew by each side (an ML-DSA
                    # signature is new every time): the frame is compared field by field, and the entry must verify
                    kind, f = c.read_body(seen[-1], 3)
                    check(kind == "shuffle" and f["store"] == "tempus_edge" and len(f["entries"]) == 1 and f["entries"][0][0] == 0
                          and f["entries"][0][1][A("id")] == E_py.peer_id and f["entries"][0][1][A("addr")] == E_ADDR.encode(),
                          "X1.%d: the Swift client's shuffle is not its own entry at age 0" % (i + 1))
                    v.check_descriptor(f["entries"][0][1])
                check(out.what == "served" and out.advert[A("id")] == E_py.peer_id and out.advert[A("pub")] == E_py.pub,
                      "X1.%d: the Python peer did not admit the Swift client: %s" % (i + 1, out.line()))
            if "python" in how:
                check((out.what, out.kid) == how["python"], "X1.%d: the Python peer saw: %s" % (i + 1, out.line()))
    # the handshake: a listener that holds another prologue, and the Python peer's address dialed with another key
    k = len(steps) + 1
    with c.Listener(PY, v, lambda rq: c.CLOSE, port=BASE + 5, timeout=5.0, prologue=b"tempus/1") as lis:
        # (the peer cannot read message 1, and closes: that is what the dialer sees of it)
        sw.dial("X1.%d the peer holds another prologue (tempus/1)" % k, at_py, E, now, smp,
                'handshake_failed at=handshake reason="closed during the handshake"')
        lis.outcomes(1)
    with c.Listener(PY, v, lambda rq: c.CLOSE, port=BASE + 5, timeout=5.0) as lis:
        sw.dial("X1.%d the peer's address, dialed with another peer's key" % (k + 1), (PY_ADDR, THIRD.pub), E, now, smp,
                'handshake_failed at=handshake reason="closed during the handshake"')
        (out,) = lis.outcomes(1)
        check(out.what == "handshake_failed" and out.advert is None, "X1.%d: the Python peer saw: %s" % (k + 1, out.line()))
    sw.dial("X1.%d a key that is not 1568 bytes: refused before anything is dialed" % (k + 2), (PY_ADDR, PY.pub[:1567]), E, now, smp,
            'unreachable at=handshake reason="the peer\'s key is not 1568 bytes"')

    # ---- X2: the Python peer dials the Swift client
    sw.say("# X2: the Python peer dials the Swift client")
    SX = ["--seed", seed(64), "--addr", SX_ADDR, "--test-token", "tempus_edge:1000:2000"]
    lx = sw.listen("X2.0 the Swift client listens", SX_ADDR, SX, now, entries=["tempus_edge=3:128:tempus_edge:1000:2000:" + DEAD,
                                                                              "tempus_edge=5:192:tempus_edge:1000:2000:" + DEAD])
    dpeer = " peer=%s typ=tempus_edge" % py8
    x2 = id8(192)
    sx_pub = pub(64)
    old = c.fixture_identity(160, "tempus_edge", 1000, 2000, addr=PY_ADDR, kid="k0", producer=c.fixture_key(96))
    no_session = 'handshake_failed at=handshake reason="a sealed message did not open"'
    ids = lambda o: [(a, d[A("id")][:8].hex()) for a, d in o.fields["entries"]]  # noqa: E731
    dials = [
        ("a sample", PY, c.sample("tempus_edge", 2), {}, "served sample n=2 store=tempus_edge sent=reply" + dpeer,
         lambda o: o.what == "reply" and o.kind == "sample_reply" and ids(o) == [(3, t8), (5, x2)]),
        ("a sample of 1", PY, c.sample("tempus_edge", 1), {}, "served sample n=1 store=tempus_edge sent=reply" + dpeer,
         lambda o: o.what == "reply" and o.kind == "sample_reply" and ids(o) == [(3, t8)]),
        ("a shuffle", PY, c.shuffle("tempus_edge", [PY.entry(0)]), {}, "served shuffle entries=[0:%s] store=tempus_edge sent=reply%s" % (py8, dpeer),
         lambda o: o.what == "reply" and o.kind == "shuffle_reply" and ids(o) == [(3, t8), (5, x2)]),
        ("a sample of a store the client holds nothing for", PY, c.sample("tempus_bridge", 2), {}, "served sample n=2 store=tempus_bridge sent=reply" + dpeer,
         lambda o: o.what == "reply" and o.body == c.sample_reply("tempus_bridge", [])),
        ("a test-only tick: to a client a frame of no kind, closed with no reply", PY, c.tick("tempus_edge"), {},
         "served tick store=tempus_edge sent=close" + dpeer, lambda o: (o.what, o.stage) == ("closed", "reply")),
        ("a call: a client is no bridge", PY, c.call_frame("1", "m", "f", [1]), {}, "served call a=1 args=[1] f=f m=m opts={} req_id=31 ver=1 sent=close" + dpeer,
         lambda o: (o.what, o.stage) == ("closed", "reply")),
        ("somebody else's advert (the binding)", PY, c.sample("tempus_edge", 2), {"misbehaviour": c.wrong_advert(THIRD.advert())},
         'refused at=advert peer=%s reason="%s"' % (t8, BINDING), lambda o: o.what == "closed"),
        ("an advert of version 1 (tempus/1's)", PY, c.sample("tempus_edge", 2), {"misbehaviour": c.wrong_advert(ver1)},
         'refused at=advert reason="ver is not 2"', lambda o: o.what == "closed"),
        ("the dialer closes instead of its request", PY, c.sample("tempus_edge", 2), {"misbehaviour": c.close_after_advert()},
         "closed at=request" + dpeer, lambda o: o.what == "closed"),
        ("a request above the frame ceiling", PY, c.sample("tempus_edge", 2), {"misbehaviour": c.oversize_frame_at("request")},
         'refused at=request%s reason="a frame above the ceiling"' % dpeer, lambda o: o.what == "closed"),
        ("a request with an unknown key", PY, c.etf_encode({A("t"): A("sample"), A("store"): A("tempus_edge"), A("n"): 1, A("x"): 1}), {},
         'refused at=request%s reason="unknown_field"' % dpeer, lambda o: o.what == "closed"),
        ("a shuffle with an entry another key signed", PY, c.shuffle("tempus_edge", [PY.entry(0), forged.entry(2)]), {},
         'refused at=request%s reason="entry 1: the signature does not verify"' % dpeer, lambda o: o.what == "closed"),
        ("a shuffle of the bridge store with an edge's entry", PY, c.shuffle("tempus_bridge", [PY.entry(0)]), {},
         'refused at=request%s reason="entry 0: typ is not the store\'s type"' % dpeer, lambda o: o.what == "closed"),
        ("an expired token", c.fixture_identity(160, "tempus_edge", 1000, 1400, addr=PY_ADDR), c.sample("tempus_edge", 2), {},
         'refused at=advert peer=%s reason="the token has expired"' % py8, lambda o: o.what == "closed"),
        ("a token under the old kid: the client says key_rotated", old, c.sample("tempus_edge", 2), {},
         'refused at=advert peer=%s reason="key_rotated"' % py8, lambda o: (o.what, o.kid) == ("key_rotated", b"k1")),
        ("the handshake: another prologue (tempus/1)", PY, c.sample("tempus_edge", 2), c.other_prologue(), no_session, lambda o: o.what != "reply"),
        ("the handshake: bytes that are no handshake message", PY, c.sample("tempus_edge", 2), c.raw_handshake(b"hello" * 8),
         'handshake_failed at=handshake reason="a handshake message is too short"', lambda o: o.what != "reply"),
        ("the handshake: a first message of the right length, all zeros", PY, c.sample("tempus_edge", 2), c.raw_handshake(bytes(10000)),
         no_session, lambda o: o.what != "reply"),
        ("the handshake: the client's address dialed with another peer's key", PY, c.sample("tempus_edge", 2), {"key": THIRD.pub},
         no_session, lambda o: o.what != "reply"),
        ("the handshake: a first sealed message with one bit changed", PY, c.sample("tempus_edge", 2), c.tampered_session(),
         no_session, lambda o: o.what != "reply"),
        ("the handshake: the dialer seals nothing and closes", PY, c.sample("tempus_edge", 2), {"misbehaviour": c.close_at("advert")},
         'handshake_failed at=handshake reason="closed during the handshake"', lambda o: o.what == "closed"),
    ]
    for i, (label, who, body, kw, want, python_sees) in enumerate(dials, start=1):
        kw = dict(kw)
        out = c.dial(SX_ADDR, kw.pop("key", sx_pub), who, v, body, shuffle_length=3, **kw)
        lx.next("X2.%d %s" % (i, label), want)
        check(python_sees(out), "X2.%d %s: the Python peer saw: %s" % (i, label, out.line()))
        if out.what == "reply" and out.kind in ("sample_reply", "shuffle_reply"):
            for _age, d in out.fields["entries"]:
                v.check_descriptor(d)          # the entries the Swift client made verify under the Python example's checks
    lx.stop()


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    leaf, exe = os.path.abspath(argv[1]), os.path.abspath(argv[2])
    sw = Swift(exe, os.path.join(leaf, "swift.sout"))
    try:
        if os.environ.get("C5_ONLY", "") != "python":
            with_nodes(leaf, sw)
        if os.environ.get("C5_ONLY", "") != "nodes":
            with_python(sw)
    finally:
        sw.close()
    print("[c5] the Swift client's steps passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
