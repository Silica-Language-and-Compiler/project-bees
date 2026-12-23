#!/usr/bin/env python3
"""Run the trial of the Rust example TEMPUS client (trials/c14_tempus_rust).

    client_walk.py LEAF_DIR PATH_OF_tempus-client

The node executables of the leaf are started as tools/bees_tempus_trial.py starts them (its Net and Node classes): each
node's identity is made by a provisioning run in its own directory (nodes/NAME), and its values are its arguments. The
Rust client is used through its command line only (example_tempus_clients/rust): `listen` processes that stay up, and
one `dial` process per request. Every line the Rust client prints is checked here (a failed check fails the trial) and
written to rust.sout in the leaf, which is compared with its golden. Nothing of the wall clock is printed, and a node's
peer id, which is new in every run, is written <n> or <p>.

tempus/2 (development-plan/semp-pqnoise.md 14.12): a connection is dialed to a key. The Rust command line takes keys
and tokens as hex digits in files; this tool writes them into LEAF/keys/ (a node's public key, the test producer's
public key, the tokens another program signed).

Three parts:
  N  node N, a test node whose clock is the trial's 1500. It joins through the Rust client listening as its sentinel;
     the Rust client then dials it as that sentinel and as an edge, is dialed by it for a shuffle, and sees its refusals.
     The Rust client sends no test-only frame: the ticks that make N shuffle are sent here, with the Python test support.
  P  node P, which reads the system clock. The Rust client listens as its sentinel and dials it, with the system clock.
  X  the Rust client against the Python test support, with no node: both ways, the same bytes, and every refusal
     that needs a peer that misbehaves on purpose (the Python test support can; a node never does).
Keys and tokens are TEST ONLY: the identities of the Rust client and of the Python test support are made from fixed
seeds, the same key from the same seed in both languages (checked in step X0), and the test producer signs the tokens.
A token is other bytes on every run (ML-DSA signs with fresh randomness), so no output holds one.
Ports come from tools/trial_ports.py.
"""
import os
import re
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "example_tempus_clients", "python"))  # the Python test support
import bees_tempus_client as c  # noqa: E402
import trial_ports  # noqa: E402
from bees_tempus_trial import Net, check, quiet  # noqa: E402

BASE = trial_ports.TABLE["c14_tempus_rust"][0]
N_ADDR, P_ADDR, SN_ADDR, E_ADDR, SP_ADDR, PY_ADDR, SX_ADDR, DEAD = ("127.0.0.1:%d" % (BASE + k) for k in range(8))
FAR = 4000000000                    # a token's end that any present clock is before
BINDING = "the advert's pub is not the key of the handshake"


def pub(first):
    """the public key of the TEST ONLY identity whose seed begins with `first` (the same key in both languages)"""
    return c.Identity(c.seed_of(first), b"").pub


def id8(first):
    """the first 8 bytes of the peer id of that identity, as the clients print a peer"""
    return c.peer_id(pub(first))[:8].hex()


class Rust:
    """The Rust client's command line, the files it is given, and the file its lines go to."""

    def __init__(self, exe, out_path, keys_dir, rename=None):
        self.exe, self.out, self.dir, self.rename = exe, open(out_path, "w"), keys_dir, rename or (lambda text: text)
        shutil.rmtree(keys_dir, ignore_errors=True)
        os.makedirs(keys_dir)
        self.listeners, self.files = [], 0
        self.producer = self.file("producer.pub", c.producer_pub())

    def file(self, name, data):
        """a file of LEAF/keys/ that holds these bytes as hex digits; its path"""
        path = os.path.join(self.dir, name)
        with open(path, "w") as f:
            f.write(bytes(data).hex() + "\n")
        return path

    def key(self, key):
        """the file of a public key (one file for each key, named by the start of its peer id)"""
        return self.file(c.peer_id(key)[:8].hex() + ".pub", key)

    def token(self, token):
        """the file of a token another program made"""
        self.files += 1
        return self.file("token-%d.hex" % self.files, token)

    def say(self, text):
        self.out.write(self.rename(text) + "\n")
        self.out.flush()

    def checks(self, clock, kid="k1", timeout="5", length=3, more=()):
        return ["--producer-pub", self.producer, "--kid", kid] + clock + ["--skew", "10", "--timeout", timeout,
                                                                          "--shuffle-length", str(length)] + list(more)

    def dial_argv(self, at, who, clock, request, **kw):
        addr, key = at
        return [self.exe, "dial", addr, "--peer-key", self.key(key)] + who + self.checks(clock, **kw) + request

    def dial(self, label, at, who, clock, request, want, any_order=False, **kw):
        """One request to the peer at (address, public key). `want` is the whole line expected, or a function of the
        line. any_order: the entries of the reply are written in sorted order (a node that is not a test node draws its
        sample from the platform's random source, so their order is not the same on every run)."""
        r = subprocess.run(self.dial_argv(at, who, clock, request, **kw), capture_output=True, text=True, timeout=60)
        line = r.stdout.strip()
        check(r.returncode == 0 and "\n" not in line, "%s: the Rust client ended with %d: %s %s" % (label, r.returncode, r.stdout, r.stderr))
        line = stable(line)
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


def stable(line):
    """of a handshake that failed only the fact is kept: its reason says which of the two ends noticed first"""
    return re.sub(r' reason=".*"$', "", line) if line.startswith("handshake_failed") else line


class Listening:
    """A `tempus-client listen` process. next(label, want) waits for the line of the next connection."""

    def __init__(self, rust, label, argv):
        self.rust, self.lines, self.taken = rust, [], 0
        self.lock = threading.Condition()
        self.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        threading.Thread(target=self._read, daemon=True).start()
        first = self._take(10.0)
        check(first is not None and first.startswith("listening "), "%s: the Rust listener did not start: %r %s" % (
            label, first, "" if self.proc.poll() is None else self.proc.stderr.read()))
        rust.say("%s -> %s" % (label, first))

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
        check(line is not None, "%s: the Rust listener reported no connection" % label)
        line = stable(line)
        self.rust.say("%s -> %s" % (label, line))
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
        check(not left, "a Rust listener reported connections nobody waited for: %r" % left)


def with_nodes(leaf, sw, net):
    now = ["--now", "1500"]
    n8, p8, s8, e8, x1, x2 = net.ids["n"]["id"][:16], net.ids["p"]["id"][:16], id8(128), id8(64), id8(176), id8(192)
    n_at, p_at = (N_ADDR, net.key("n")), (P_ADDR, net.key("p"))
    sentinel_pub = sw.key(pub(128))
    # the Rust client's two identities: S, the sentinel node N joins through (its peer id is the one N's whitelist
    # holds), and E, an edge
    S = ["--seed", "128", "--addr", SN_ADDR, "--test-token", "tempus_sentinel:1000:3000"]
    E = ["--seed", "64", "--addr", E_ADDR, "--test-token", "tempus_edge:1000:3000"]

    def e_with(token):
        return ["--seed", "64", "--addr", E_ADDR] + token

    def made(producer, kid, nbf, exp):
        """a token for E's key that the Python test support signed, as a file"""
        return ["--token", sw.token(c.make_token(producer, kid, pub(64), "tempus_edge", nbf, exp))]

    wl = [c.peer_id(pub(128))]
    nodes = {}
    ticker = c.fixture_identity(112, "tempus_edge", 1000, 3000, addr=DEAD)   # the trial tool's own peer, for the ticks
    py = c.Verifier(c.producer_pub(), "k1", 1500, 10)
    try:
        # ---------------- N: a test node, clock 1500
        sw.say("# N: node N, a test node whose clock is 1500")
        ls = sw.listen("N0 the Rust client listens as the sentinel", SN_ADDR, S, now, entries=[
            "tempus_edge=1:176:tempus_edge:1000:2000:" + DEAD, "tempus_sentinel=0:128:tempus_sentinel:1000:3000:" + SN_ADDR])
        n = nodes["n"] = net.node("n", net.args("n", net.token("n", "tempus_edge", 1000, 2000), wl, [(SN_ADDR, pub(128))]))
        n.wait(r"^join: done$")
        quiet()
        # the node joined through the Rust client: one sample per store, each admitted and answered
        served = "served sample n=%d store=%s sent=reply peer=" + n8 + " typ=tempus_edge"
        ls.next("N0 the node's join, edge store", served % (3, "tempus_edge"))
        ls.next("N0 the node's join, bridge store", served % (2, "tempus_bridge"))
        ls.next("N0 the node's join, sentinel store", served % (2, "tempus_sentinel"))
        peer = " peer=" + n8 + " typ=tempus_edge"
        # the node keeps the sentinel it joined through (ruling NQ-12)
        sw.dial("N1 as the sentinel: sample tempus_sentinel 2", n_at, S, now, ["sample", "tempus_sentinel", "2"],
                "reply sample_reply entries=[0:%s] store=tempus_sentinel%s" % (s8, peer), length=2)
        quiet()
        sw.dial("N2 as an edge: sample tempus_edge 3", n_at, E, now, ["sample", "tempus_edge", "3"],
                "reply sample_reply entries=[1:%s] store=tempus_edge%s" % (x1, peer))
        quiet()
        sw.dial("N3 shuffle tempus_edge, its own entry at age 0", n_at, E, now, ["shuffle", "tempus_edge"],
                lambda ln: ln.startswith("reply shuffle_reply entries=[") and ln.endswith(" store=tempus_edge" + peer))
        quiet()
        sw.dial("N4 sample: the client is in the node's view at age 0", n_at, E, now, ["sample", "tempus_edge", "3"],
                lambda ln: ln.startswith("reply sample_reply ") and "0:" + e8 in ln)
        quiet()
        # the node dials the Rust client: the trial tool sends ticks until the client is the oldest entry
        le = sw.listen("N5 the Rust client listens as the edge", E_ADDR, E, now, entries=["tempus_edge=4:192:tempus_edge:1000:2000:" + DEAD])
        ticks = 0
        while le.pending() == 0 and ticks < 4:
            out = c.dial(N_ADDR, net.key("n"), ticker, py, c.tick("tempus_edge"))
            check(out.what == "reply" and out.kind == "done", "a tick to node N (the trial tool's own, test-only frame): " + out.line())
            ticks += 1
            quiet(1.0)
        sw.say("N5 the trial tool sent node N %d test-only ticks" % ticks)
        le.next("N5 the node shuffles with the Rust client", "served shuffle entries=[0:%s] store=tempus_edge sent=reply%s" % (n8, peer))
        quiet()
        sw.dial("N6 sample: the node took the entry the client answered with", n_at, E, now, ["sample", "tempus_edge", "3"],
                lambda ln: ln.startswith("reply sample_reply ") and "4:" + x2 in ln)
        quiet()
        # what a client sees of the node's refusals: a close with no reply, and the one frame key_rotated. The node
        # sends its advert before it has judged the client's, so the close comes where the reply was due
        closed = "closed at=reply" + peer
        sw.dial("N7 an expired token", n_at, e_with(["--test-token", "tempus_edge:1000:1400"]), now, ["sample", "tempus_edge", "3"], closed)
        n.wait(r"admission_refused peer=\S+ the token has expired")
        quiet()
        sw.dial("N8 a token that is not valid yet", n_at, e_with(["--test-token", "tempus_edge:1800:2000"]), now, ["sample", "tempus_edge", "3"], closed)
        n.wait(r"admission_refused peer=\S+ the token is not valid yet")
        quiet()
        other = c.fixture_key(96)
        sw.dial("N9 a token another key signed", n_at, e_with(made(other, "k1", 1000, 2000)), now, ["sample", "tempus_edge", "3"], closed)
        n.wait(r"admission_refused peer=\S+ the signature does not verify")
        quiet()
        sw.dial("N10 a token under the old kid", n_at, e_with(made(other, "k0", 1000, 2000)), now, ["sample", "tempus_edge", "3"],
                "key_rotated at=reply kid=6b31" + peer)
        quiet()
        sw.dial("N11 a sample of more than the shuffle length", n_at, E, now, ["sample", "tempus_edge", "9"], closed, length=9)
        quiet()
        sw.dial("N12 a shuffle of the sentinel store that holds an edge's entry", n_at, E, now, ["shuffle", "tempus_sentinel"], closed)
        quiet()
        sw.dial("N13 a call to a node that serves no call: it refuses it, permission_denied", n_at, E, now, ["call", "m", "f", "2", "40"], closed)
        quiet()
        sw.dial("N14 a cast to a node that serves no call: it refuses it, permission_denied", n_at, E, now, ["cast", "m", "f"], closed)
        quiet()
        # what the client itself refuses of the node
        sw.dial("N15 the client's clock is past the node's token", n_at, E, ["--now", "2600"], ["sample", "tempus_edge", "3"],
                'refused at=advert peer=%s reason="the token has expired"' % n8)
        quiet()
        # (its own token is the good one, under k1, given as a file: --test-token would sign under the kid of the command line)
        sw.dial("N16 the client holds another producer kid and says so", n_at, e_with(made(c.fixture_key(0), "k1", 1000, 3000)), now,
                ["sample", "tempus_edge", "3"], 'refused at=advert peer=%s reason="key_rotated"' % n8, kid="k9")
        n.wait(r"key_rotated peer=\S+ the peer says this node's token is under another kid")
        quiet()
        sw.dial("N17 with a whitelist: an edge needs no entry in it", n_at, E, now, ["sample", "tempus_edge", "1"],
                lambda ln: ln.startswith("reply sample_reply "), more=["--whitelist-key", sentinel_pub])
        quiet()
        # a connection is dialed to a key: the node's address with another peer's key reaches nobody
        sw.dial("N18 the node's address dialed with another peer's key: no session", (N_ADDR, pub(176)), E, now, ["sample", "tempus_edge", "1"],
                "handshake_failed at=handshake")
        n.wait(r"pq_refused peer=- ")
        quiet()
        sw.dial("N19 an address nobody listens on", (DEAD, net.key("n")), E, now, ["sample", "tempus_edge", "1"], "unreachable at=handshake")
        ls.stop()
        le.stop()
        nodes.pop("n").stop()

        # ---------------- P: not a test node, the system clock
        sw.say("# P: node P, which reads the system clock; the Rust client reads it too")
        sw.say("# (P draws from the platform's random source: the entries of each reply are written here in sorted order)")
        real = ["--system-clock"]
        SP = ["--seed", "128", "--addr", SP_ADDR, "--test-token", "tempus_sentinel:1000:%d" % FAR]
        far = e_with(["--test-token", "tempus_edge:1000:%d" % FAR])
        lp = sw.listen("P0 the Rust client listens as the sentinel", SP_ADDR, SP, real,
                       entries=["tempus_edge=2:176:tempus_edge:1000:%d:%s" % (FAR, DEAD)])
        pn = nodes["p"] = net.node("p", net.args("p", net.token("p", "tempus_edge", 1000, FAR), wl, [(SP_ADDR, pub(128))]))
        pn.wait(r"^join: done$")
        quiet()
        served = "served sample n=%d store=%s sent=reply peer=" + p8 + " typ=tempus_edge"
        peer = " peer=" + p8 + " typ=tempus_edge"
        closed = "closed at=reply" + peer
        lp.next("P0 the node's join, edge store", served % (3, "tempus_edge"))
        lp.next("P0 the node's join, bridge store", served % (2, "tempus_bridge"))
        lp.next("P0 the node's join, sentinel store", served % (2, "tempus_sentinel"))
        sw.dial("P1 sample tempus_edge 3", p_at, far, real, ["sample", "tempus_edge", "3"],
                "reply sample_reply entries=[2:%s] store=tempus_edge%s" % (x1, peer), any_order=True)
        quiet()
        sw.dial("P2 shuffle tempus_edge, its own entry at age 0", p_at, far, real, ["shuffle", "tempus_edge"],
                lambda ln: ln.startswith("reply shuffle_reply entries=[") and ln.endswith(" store=tempus_edge" + peer), any_order=True)
        quiet()
        sw.dial("P3 sample: the client is in the node's view at age 0", p_at, far, real, ["sample", "tempus_edge", "3"],
                lambda ln: ln.startswith("reply sample_reply ") and "0:" + e8 in ln, any_order=True)
        quiet()
        sw.dial("P4 the trial's token of 1000 to 3000 has expired by the system clock", p_at, E, real, ["sample", "tempus_edge", "3"], closed)
        quiet()
        sw.dial("P5 a token that begins at 3900000000 is not valid yet", p_at, e_with(["--test-token", "tempus_edge:3900000000:%d" % FAR]), real,
                ["sample", "tempus_edge", "3"], closed)
        quiet()
        lp.stop()
    finally:
        for node in list(nodes.values()):
            node.stop()


def with_python(sw):
    """The Rust client and the Python test support, with no node."""
    A = c.Atom
    now = ["--now", "1500"]
    e8, py8, t8 = id8(64), id8(160), id8(128)
    # step X0: the same key from the same seed in both languages
    r = subprocess.run([sw.exe, "test-key", "64"], capture_output=True, text=True, timeout=60)
    check(r.returncode == 0 and r.stdout.strip() == pub(64).hex(), "X0: the Rust key of seed 64 is not the Python test support's")
    sw.say("X0 the identity key of the seed 64, 65, ... is the same ML-KEM-1024 key in the Rust and the Python test support")
    # the Rust client's token is one the Python test support signed, so that both hold the same bytes for the client's
    # own entry (a token signed twice is two different tokens)
    e_token = c.make_token(c.fixture_key(0), "k1", pub(64), "tempus_edge", 1000, 2000)
    E = ["--seed", "64", "--addr", E_ADDR, "--token", sw.token(e_token)]
    E_py = c.Identity(c.seed_of(64), e_token, E_ADDR)
    PY = c.fixture_identity(160, "tempus_edge", 1000, 2000, addr=PY_ADDR)
    THIRD = c.fixture_identity(128, "tempus_edge", 1000, 2000, addr=DEAD)
    forged = c.fixture_identity(128, "tempus_edge", 1000, 2000, addr=DEAD, producer=c.fixture_key(96))
    v = c.Verifier(c.producer_pub(), "k1", 1500, 10)
    py_at = (PY_ADDR, PY.pub)
    smp = ["sample", "tempus_edge", "2"]
    peer = " peer=%s typ=tempus_edge" % py8
    result = c.etf_encode({A("t"): A("result"), A("ver"): 1, A("req_id"): b"1", A("value"): 42})
    # twelve entries are about 76000 bytes: more than the 65519 bytes of one sealed message
    twelve = [c.fixture_identity(176 + k, "tempus_edge", 1000, 2000, addr=DEAD).entry(k) for k in range(12)]
    ids12 = ",".join("%d:%s" % (k, id8(176 + k)) for k in range(12))
    big = c.shuffle("tempus_edge", twelve)
    check(len(big) > 65519, "the shuffle of twelve entries is %d bytes" % len(big))

    # ---- X1: the Rust client dials the Python test support. Each step: (label, the Rust request, what the Python
    # listener does: its misbehaviour, another identity, or the handler's answer; the bytes the request must be; the
    # Rust line)
    steps = [
        ("a sample", smp, {"answer": c.sample_reply("tempus_edge", [THIRD.entry(3)]), "body": c.sample("tempus_edge", 2)},
         "reply sample_reply entries=[3:%s] store=tempus_edge%s" % (t8, peer)),
        ("a shuffle", ["shuffle", "tempus_edge"], {"answer": c.shuffle_reply("tempus_edge", [THIRD.entry(1)]), "body": c.shuffle("tempus_edge", [E_py.entry(0)])},
         "reply shuffle_reply entries=[1:%s] store=tempus_edge%s" % (t8, peer)),
        ("a call", ["call", "m", "f", "2", "40"], {"answer": result, "body": c.call_frame("1", "m", "f", [2, 40])},
         "reply result req_id=31 value=42 ver=1" + peer),
        ("a cast, which has no reply", ["cast", "m", "f"], {"answer": None, "body": c.call_frame("1", "m", "f", [], kind="cast")}, "closed at=reply" + peer),
        ("a sample answered with twelve entries: a reply longer than one sealed message", ["sample", "tempus_edge", "12"],
         {"answer": c.sample_reply("tempus_edge", twelve), "length": 16},
         "reply sample_reply entries=[%s] store=tempus_edge%s" % (ids12, peer)),
        ("a shuffle of twelve entries, sent as bytes: a request longer than one sealed message", ["raw", big.hex()],
         {"answer": c.shuffle_reply("tempus_edge", []), "body": big, "length": 16}, "reply shuffle_reply entries=[] store=tempus_edge" + peer),
        ("the peer presents somebody else's advert", smp, {"mis": c.wrong_advert(THIRD.advert())},
         'refused at=advert peer=%s reason="%s"' % (t8, BINDING)),
        ("the peer's advert has an id that is not the hash of its pub", smp,
         {"mis": c.wrong_advert(c.advert(c.descriptor(THIRD.peer_id, PY.pub, PY_ADDR, PY.token)))},
         'refused at=advert peer=%s reason="id is not the SHA-512 of pub"' % t8),
        ("the peer's advert is of version 1 (tempus/1's)", smp,
         {"mis": c.wrong_advert(c.etf_encode({A("t"): A("advert"), A("ver"): 1, A("d"): PY.descriptor()}))}, 'refused at=advert reason="ver is not 2"'),
        ("the peer sends a sample where its advert was due", smp, {"mis": c.wrong_frame_at("advert", c.sample("tempus_edge", 2))},
         'refused at=advert reason="sample where advert was due"'),
        ("the peer sends a frame above the ceiling where its advert was due", smp, {"mis": c.oversize_frame_at("advert")},
         'refused at=advert reason="a frame above the ceiling"'),
        ("the peer closes where its advert was due", smp, {"mis": c.close_at("advert")}, "closed at=advert"),
        ("a reply with an entry another key signed, beside a good one", smp, {"answer": c.sample_reply("tempus_edge", [THIRD.entry(1), forged.entry(2)])},
         'refused at=reply%s reason="an entry does not verify: the signature does not verify"' % peer),
        ("a reply of more entries than the shuffle length", smp, {"answer": c.sample_reply("tempus_edge", [THIRD.entry(i) for i in range(4)])},
         'refused at=reply%s reason="more entries than the shuffle length"' % peer),
        ("a reply above the frame ceiling", smp, {"answer": c.send_raw(b"\x00\x10\x00\x01")}, 'refused at=reply%s reason="a frame above the ceiling"' % peer),
        ("a reply that is no term", smp, {"answer": c.send_raw(c.raw_frame(b"hello"))}, 'refused at=reply%s reason="bad_version"' % peer),
        ("the peer closes instead of replying", smp, {"answer": c.CLOSE}, "closed at=reply" + peer),
        ("the peer's token has expired", smp, {"who": c.fixture_identity(160, "tempus_edge", 1000, 1400, addr=PY_ADDR)},
         'refused at=advert peer=%s reason="the token has expired"' % py8),
        # a reply must be the reply of its request (writing-a-tempus-client.md section 8)
        ("a sample_reply for another store than the one asked", smp, {"answer": c.sample_reply("tempus_bridge", [])},
         'refused at=reply%s reason="the reply is for another store than the request"' % peer),
        ("a sample of 1 answered with two entries", ["sample", "tempus_edge", "1"], {"answer": c.sample_reply("tempus_edge", [THIRD.entry(1), PY.entry(2)])},
         'refused at=reply%s reason="more entries than the sample asked for"' % peer),
        ("a sample answered with a shuffle_reply", smp, {"answer": c.shuffle_reply("tempus_edge", [])},
         'refused at=reply%s reason="shuffle_reply where sample_reply was due"' % peer),
        ("a sample answered with the done frame of the test unit", smp, {"answer": c.etf_encode({A("t"): A("done")})},
         'refused at=reply%s reason="done where sample_reply was due"' % peer),
        ("a shuffle answered with a sample_reply", ["shuffle", "tempus_edge"], {"answer": c.sample_reply("tempus_edge", [])},
         'refused at=reply%s reason="sample_reply where shuffle_reply was due"' % peer),
        ("a shuffle answered for another store", ["shuffle", "tempus_edge"], {"answer": c.shuffle_reply("tempus_sentinel", [])},
         'refused at=reply%s reason="the reply is for another store than the request"' % peer),
        ("a call answered with a result for another request id", ["call", "m", "f", "2", "40"],
         {"answer": c.etf_encode({A("t"): A("result"), A("ver"): 1, A("req_id"): b"2", A("value"): 42})},
         'refused at=reply%s reason="the result is not for this call\'s req_id"' % peer),
        ("a call answered with a sample_reply", ["call", "m", "f", "2", "40"], {"answer": c.sample_reply("tempus_edge", [])},
         'refused at=reply%s reason="sample_reply where result was due"' % peer),
        ("a reply with an entry whose token is of another type than the store", smp,
         {"answer": c.sample_reply("tempus_edge", [c.fixture_identity(128, "tempus_bridge", 1000, 2000, addr=DEAD).entry(1)])},
         'refused at=reply%s reason="an entry does not verify: the entry\'s typ is not the store\'s"' % peer),
        ("a reply with an entry whose token has expired", smp,
         {"answer": c.sample_reply("tempus_edge", [c.fixture_identity(128, "tempus_edge", 1000, 1400, addr=DEAD).entry(1)])},
         'refused at=reply%s reason="an entry does not verify: the token has expired"' % peer),
        ("the peer's token is under the old kid: the client says key_rotated", smp,
         {"who": c.fixture_identity(160, "tempus_edge", 1000, 2000, addr=PY_ADDR, kid="k0", producer=c.fixture_key(96)), "python": ("key_rotated", b"k1")},
         'refused at=advert peer=%s reason="key_rotated"' % py8),
        ("the peer says key_rotated where its reply was due: the client's token is under a kid the peer does not take", smp,
         {"verifier": c.Verifier(c.producer_pub(), "k9", 1500, 10), "python": ("refused", None)}, "key_rotated at=reply kid=6b39" + peer),
        # a connection is dialed to a key (writing-a-tempus-client.md section 3)
        ("the peer's address dialed with another peer's key: no session", smp, {"key": THIRD.pub}, "handshake_failed at=handshake"),
    ]
    sw.say("# X1: the Rust client dials the Python test support")
    seen = []

    def handler(rq):
        seen.append(rq.body)
        return steps[rq.index][2].get("answer", c.CLOSE)

    with c.Listener(PY, v, handler, port=BASE + 5, timeout=5.0, misbehaviour=lambda i: steps[i][2].get("mis")) as lis:
        for i, (label, rq, how, want) in enumerate(steps):
            lis.identity = how.get("who", PY)
            lis.verifier = how.get("verifier", v)
            before = len(seen)
            sw.dial("X1.%d %s" % (i + 1, label), (PY_ADDR, how.get("key", PY.pub)), E, now, rq, want, length=how.get("length", 3))
            (out,) = lis.outcomes(i + 1)[i:]
            if "body" in how:
                check(len(seen) == before + 1 and seen[-1] == how["body"],
                      "X1.%d: the Rust client's request is not the bytes the Python test support writes for it" % (i + 1))
                check(out.what == "served" and out.advert == E_py.descriptor(), "X1.%d: the Python test support did not admit the Rust client: %s" % (i + 1, out.line()))
            if "python" in how:
                check((out.what, out.kid) == how["python"], "X1.%d: the Python test support saw: %s" % (i + 1, out.line()))
    # a listener that holds another prologue: both ends must hold the same one
    with c.Listener(PY, v, lambda rq: c.CLOSE, port=BASE + 5, timeout=5.0, prologue=b"tempus/1") as lis:
        sw.dial("X1.%d the peer's handshake has another prologue (tempus/1)" % (len(steps) + 1), py_at, E, now, smp, "handshake_failed at=handshake")
        lis.outcomes(1)

    # ---- X2: the Python test support dials the Rust client
    sw.say("# X2: the Python test support dials the Rust client")
    SX = ["--seed", "64", "--addr", SX_ADDR, "--test-token", "tempus_edge:1000:2000"]
    lx = sw.listen("X2.0 the Rust client listens", SX_ADDR, SX, now, entries=["tempus_edge=3:128:tempus_edge:1000:2000:" + DEAD,
                                                                              "tempus_edge=5:192:tempus_edge:1000:2000:" + DEAD])
    dpeer = " peer=%s typ=tempus_edge" % py8
    x2 = id8(192)
    old = c.fixture_identity(160, "tempus_edge", 1000, 2000, addr=PY_ADDR, kid="k0", producer=c.fixture_key(96))
    no = "handshake_failed at=handshake"
    ids = lambda o: [d[A("id")][:8].hex() for _a, d in o.fields["entries"]]  # noqa: E731
    dials = [  # label, the Python identity, the request, the switches of the Python dial, the Rust line, what Python must see
        ("a sample", PY, c.sample("tempus_edge", 2), {}, "served sample n=2 store=tempus_edge sent=reply" + dpeer,
         lambda o: o.what == "reply" and o.kind == "sample_reply" and ids(o) == [t8, x2] and [a for a, _d in o.fields["entries"]] == [3, 5]),
        ("a sample of 1", PY, c.sample("tempus_edge", 1), {}, "served sample n=1 store=tempus_edge sent=reply" + dpeer,
         lambda o: o.what == "reply" and o.kind == "sample_reply" and ids(o) == [t8]),
        ("a shuffle", PY, c.shuffle("tempus_edge", [PY.entry(0)]), {}, "served shuffle entries=[0:%s] store=tempus_edge sent=reply%s" % (py8, dpeer),
         lambda o: o.what == "reply" and o.kind == "shuffle_reply" and ids(o) == [t8, x2]),
        ("a sample of a store the client holds nothing for", PY, c.sample("tempus_bridge", 2), {}, "served sample n=2 store=tempus_bridge sent=reply" + dpeer,
         lambda o: o.what == "reply" and o.body == c.sample_reply("tempus_bridge", [])),
        ("a shuffle of twelve entries: a request longer than one sealed message", PY, big, {"shuffle_length": 16, "listener": 16},
         "served shuffle entries=[%s] store=tempus_edge sent=reply%s" % (ids12, dpeer), lambda o: o.what == "reply" and o.kind == "shuffle_reply"),
        ("a test-only tick: to a client a frame of no kind, closed with no reply", PY, c.tick("tempus_edge"), {},
         "served tick store=tempus_edge sent=close" + dpeer, lambda o: (o.what, o.stage) == ("closed", "reply")),
        ("a call: a client is no bridge", PY, c.call_frame("1", "m", "f", [1]), {}, "served call a=1 args=[1] f=f m=m opts={} req_id=31 ver=1 sent=close" + dpeer,
         lambda o: (o.what, o.stage) == ("closed", "reply")),
        ("somebody else's advert", PY, c.sample("tempus_edge", 2), {"misbehaviour": c.wrong_advert(THIRD.advert())},
         'refused at=advert peer=%s reason="%s"' % (t8, BINDING), lambda o: o.what == "closed"),
        ("a request where the advert was due", PY, c.sample("tempus_edge", 2), {"misbehaviour": c.wrong_advert(c.sample("tempus_edge", 2))},
         'refused at=advert reason="sample where advert was due"', lambda o: o.what == "closed"),
        ("the dialer closes where its request was due", PY, c.sample("tempus_edge", 2), {"misbehaviour": c.close_after_advert()},
         "closed at=request" + dpeer, lambda o: o.what == "closed"),
        ("a request above the frame ceiling", PY, c.sample("tempus_edge", 2), {"misbehaviour": c.oversize_frame_at("request")},
         'refused at=request%s reason="a frame above the ceiling"' % dpeer, lambda o: o.what == "closed"),
        ("a request with an unknown key", PY, c.etf_encode({A("t"): A("sample"), A("store"): A("tempus_edge"), A("n"): 1, A("x"): 1}), {},
         'refused at=request%s reason="unknown_field"' % dpeer, lambda o: o.what == "closed"),
        ("a shuffle with an entry another key signed", PY, c.shuffle("tempus_edge", [PY.entry(0), forged.entry(2)]), {},
         'refused at=request%s reason="an entry does not verify: the signature does not verify"' % dpeer, lambda o: o.what == "closed"),
        ("a shuffle of the bridge store with an edge's entry", PY, c.shuffle("tempus_bridge", [PY.entry(0)]), {},
         'refused at=request%s reason="an entry does not verify: the entry\'s typ is not the store\'s"' % dpeer, lambda o: o.what == "closed"),
        ("an expired token", c.fixture_identity(160, "tempus_edge", 1000, 1400, addr=PY_ADDR), c.sample("tempus_edge", 2), {},
         'refused at=advert peer=%s reason="the token has expired"' % py8, lambda o: o.what == "closed"),
        ("a token under the old kid: the client says key_rotated", old, c.sample("tempus_edge", 2), {},
         'refused at=advert peer=%s reason="key_rotated"' % py8, lambda o: (o.what, o.kid) == ("key_rotated", b"k1")),
        ("the dialer says key_rotated where its request was due: the client's token is under a kid the dialer does not take", PY,
         c.sample("tempus_edge", 2), {"verifier": c.Verifier(c.producer_pub(), "k9", 1500, 10)},
         "key_rotated at=request kid=6b39" + dpeer, lambda o: (o.what, o.reason) == ("refused", "key_rotated")),
        # the handshake's refusals: no session, so the client reads no frame
        ("the client's address dialed with another peer's key", PY, c.sample("tempus_edge", 2), {"key": THIRD.pub}, no,
         lambda o: o.what == "handshake_failed"),
        ("another prologue (tempus/1)", PY, c.sample("tempus_edge", 2), c.other_prologue(), no, lambda o: o.what == "handshake_failed"),
        ("bytes that are no handshake message", PY, c.sample("tempus_edge", 2), c.raw_handshake(b"hello" * 8), no, lambda o: o.what == "handshake_failed"),
        ("a first sealed message with one bit changed", PY, c.sample("tempus_edge", 2), c.tampered_session(), no,
         lambda o: o.what in ("closed", "handshake_failed")),
    ]
    wide = None
    for i, (label, who, body, kw, want, python_sees) in enumerate(dials, start=1):
        kw = dict(kw)
        target, addr = lx, SX_ADDR
        if kw.pop("listener", None):
            # a second listener of the Rust client whose shuffle length is 16, for the request of twelve entries
            wide = sw.listen("X2.%d the Rust client listens with the shuffle length 16" % i, E_ADDR,
                             ["--seed", "64", "--addr", E_ADDR, "--test-token", "tempus_edge:1000:2000"], now, length=16)
            target, addr = wide, E_ADDR
        out = c.dial(addr, kw.pop("key", pub(64)), who, kw.pop("verifier", v), body, **dict({"shuffle_length": 3}, **kw))
        target.next("X2.%d %s" % (i, label), want)
        check(python_sees(out), "X2.%d %s: the Python test support saw: %s" % (i, label, out.line()))
        if out.what == "reply" and out.kind in ("sample_reply", "shuffle_reply"):
            for _age, d in out.fields["entries"]:
                v.check_descriptor(d)          # the entries the Rust client made verify under the Python test support's checks
    if wide is not None:
        wide.stop()
    lx.stop()


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    leaf, exe = os.path.abspath(argv[1]), os.path.abspath(argv[2])
    only = os.environ.get("C14_ONLY", "")
    net = Net(leaf, {} if only == "python" else {"n": "dangerous_n", "p": "dangerous_p"})
    sw = Rust(exe, os.path.join(leaf, "rust.sout"), os.path.join(leaf, "keys"), net.rename)
    try:
        if only != "python":
            with_nodes(leaf, sw, net)
        if only != "nodes":
            with_python(sw)
    finally:
        sw.close()
        net.forget()
    print("[c14] the Rust client's steps passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
