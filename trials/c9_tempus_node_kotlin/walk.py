#!/usr/bin/env python3
"""C9: run the mixed network of Silica nodes and nodes of the Kotlin extension (Net.kt beside this file), over tempus/2.

    walk.py LEAF_DIR JAVA NET_JAR

The Kotlin program holds the scenario and the Kotlin nodes, and checks every step. This tool does for it what it cannot
do itself, one request line (`@...` on the Kotlin program's standard output) at a time, each answered with one line
(`ok ...` or `fail ...`):

    @key NAME                 the public key of the Silica node s, a or q (3136 hex digits): a tempus/2 connection is
                              dialed to a key, and a Silica node's identity is made when the trial runs
    @start NAME, @stop NAME   start or stop the Silica node process s, a or q of this leaf; its output goes to
                              dangerous_NAME.sout
    @wait NAME REGEX          wait for a line of that node's output
    @tick NAME STORE          send the Silica test node the test-only tick frame, with the Python test support (the
                              Kotlin extension holds no test frame), and wait for its answer
    @audit NAME               the audit lines that node wrote since this was last asked, joined by " / " (the
                              pq_established lines left out, the connection's number taken off)
    @pydial TARGET MODE       a peer that misbehaves as MODE says dials TARGET (a Silica node or a Kotlin node); the
                              answer is what that peer saw
    @inflight TARGET          two connections stay silent before their advert and a third one is dialed
    @peer MODE, @peerdone     a Python peer listens on this trial's port +6 for one connection and behaves as MODE
                              says; @peerdone answers with what it saw

Every other line of the Kotlin program is its transcript, written to kotlin.sout with the program's exit code. The
misbehaving peers are the Python example client's test support.

Before the Kotlin program starts, each Silica node's identity is made by a provisioning run of its own program in its
own directory (nodes/s, nodes/a, nodes/q: PQC_encrypt's key store is there; tools/bees_tempus_trial.py Net), and the
TEST ONLY producer signs each node's token; a node is started with its values as arguments. A Silica node's peer id is
new in every run: it is written <s>, <a> or <q> in every output, the Kotlin nodes' files included. The Kotlin nodes'
identities, and the Python peers', are TEST ONLY keys from fixed seeds, the same in both languages. What the run made
(the key stores, and on macOS their Keychain items) is taken away at the end.
"""
import os
import re
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import bees_tempus_trial as T  # noqa: E402
import trial_ports  # noqa: E402

c = T.c
A = c.Atom
BASE = trial_ports.TABLE["c9_tempus_node_kotlin"][0]
ADDR = {n: "127.0.0.1:%d" % (BASE + k) for n, k in (("s", 0), ("a", 1), ("ke", 2), ("kh", 2), ("kc", 2), ("ks", 3), ("kp", 4), ("q", 5))}
P_ADDR, DEAD = "127.0.0.1:%d" % (BASE + 6), "127.0.0.1:%d" % (BASE + 7)
READY = {"s": r"^join: no sentinel is configured$", "a": r"^join: done$", "q": r"^join: done$"}
PROD, OLD = c.fixture_key(0), c.fixture_key(96)
FAR = 4000000000
KOTLIN_OUTS = ("ke", "ks", "kh", "kc", "ks2", "kp")
NATIVE = "--enable-native-access=ALL-UNNAMED"      # the Kotlin extension calls OpenSSL's libcrypto (lib/OpenSsl.kt)
# the seeds of the Kotlin nodes' identity keys (the extension's test/Fixtures.kt): a node is dialed at its key
SEED = {"ke": 64, "kh": 64, "kc": 64, "ks": 160, "kp": 176}


def ident(first, typ, exp, addr, nbf=1000, **kw):
    return c.fixture_identity(first, typ, nbf, exp, addr=addr, **kw)


def line(out):
    """What the Python peer saw, as one line: of a close only the fact (the step at which a peer finds its connection
    closed depends on which of two frames in flight came first), of a session that did not come about only the fact."""
    if out.what == "handshake_failed":
        return "handshake_failed"
    if out.what == "closed":
        return "closed, on purpose" if out.reason == c.ON_PURPOSE else "closed"
    return out.line()


class Tool:
    def __init__(self, leaf):
        self.leaf = leaf
        self.nodes = {}
        self.marks = {}
        self.net = T.Net(leaf, {n: "dangerous_" + n for n in ("s", "a", "q")})   # makes the three identities
        self.keys = {n: c.Identity(c.seed_of(first), b"").pub for n, first in SEED.items()}   # the Kotlin nodes' keys
        # the tempus whitelist of every Silica node: entry 0 S, entry 1 `bridge` (KS, KS2), entry 2 `x1` (KP)
        self.wl = [self.net.id("s"), c.peer_id(self.keys["ks"]), c.peer_id(self.keys["kp"])]
        self.verifier = T.Peer().verifier                                  # the producer key, kid k1, the clock 1500, skew 10
        self.real = c.Verifier(c.producer_pub(), "k1", lambda: int(time.time()), 10)   # the machine's clock
        self.k9 = c.Verifier(c.producer_pub(), "k9", 1500, 10)
        self.driver = ident(112, "tempus_edge", 3000, DEAD)                 # a key no node has seen
        self.far = ident(112, "tempus_edge", FAR, DEAD)                     # valid by the machine's clock
        self.x3 = ident(208, "tempus_edge", 3000, P_ADDR)
        self.x2 = ident(192, "tempus_edge", 3000, DEAD)
        self.forged = ident(192, "tempus_edge", 3000, DEAD, producer=OLD)   # signed with a key that is not the producer's
        self.listener = None

    def at(self, target):
        """the public key of a node, Silica or Kotlin: what a connection to it is dialed to"""
        return self.net.key(target) if target in self.net.ids else self.keys[target]

    def key(self, name):
        return self.net.ids[name]["key"]

    def start(self, name):
        net = self.net
        if name == "s":       # the first sentinel; its clock is the trial's value, 1500
            args = net.args("s", net.token("s", "tempus_sentinel", 1000, 3000), self.wl)
        elif name == "a":     # joins through the Kotlin sentinel KS
            args = net.args("a", net.token("a", "tempus_edge", 1000, 3000), self.wl, [(ADDR["ks"], self.keys["ks"])])
        else:                 # Q: the machine's clock; joins through the Kotlin sentinel KP
            args = net.args("q", net.token("q", "tempus_edge", 1000, FAR), self.wl, [(ADDR["kp"], self.keys["kp"])])
        n = self.nodes[name] = net.node(name, args)
        n.wait(READY[name])
        T.quiet()
        return ""

    def stop(self, name):
        T.quiet()
        self.nodes.pop(name).stop()
        return ""

    def wait(self, name, pattern):
        self.nodes[name].wait(pattern)
        return ""

    def tick(self, name, store):
        out = c.dial(ADDR[name], self.net.key(name), self.driver, self.verifier, c.tick(store), timeout=8.0)
        T.check(out.what == "reply" and out.kind == "done", "a tick to node %s: %s" % (name, out.line()))
        T.quiet()
        return ""

    def audit(self, name):
        T.quiet()
        lines = [ln for ln in self.nodes[name].text().split("\n") if ln.startswith("[tempus audit] ")]
        new = lines[self.marks.get(name, 0):]
        self.marks[name] = len(lines)
        out = []
        for ln in new:
            if " pq_established " in ln:
                continue
            ln = re.sub(r" [ad]\d+$", "", ln)
            out.append(re.sub(r"^(\[tempus audit\] closed_by_peer) peer=\S+ stage [a-z]+", r"\1 peer=(any) stage (any)", ln))
        return " / ".join(out)

    def pydial(self, target, mode):
        real = target in ("q", "kp")
        d = self.far if real else self.driver
        smp = c.sample("tempus_edge", 2)
        tok = lambda **kw: c.make_token(kw.get("signer", PROD), kw.get("kid", "k1"), kw.get("sub", d.pub), kw.get("typ", "tempus_edge"), kw.get("nbf", 1000), kw.get("exp", 3000))  # noqa: E731
        # a key of the whitelist with an edge token: `bridge`, entry 1 of every node's whitelist
        listed = ident(160, "tempus_edge", FAR if real else 3000, DEAD)
        modes = {  # mode -> (identity, request body, dial's switches); "other-key": the node's address, another peer's key
            "good": (d, smp, {}),
            "short": (d.with_token(tok(exp=1480)), smp, {}),
            "expired": (d.with_token(tok(exp=1400)), smp, {}),
            "not-yet": (d.with_token(tok(nbf=1800)), smp, {}),
            "old-kid": (d.with_token(tok(signer=OLD, kid="k0")), smp, {}),
            "forged": (d.with_token(tok(signer=OLD)), smp, {}),
            "other-sub": (d.with_token(tok(sub=self.x2.pub)), smp, {}),
            "sentinel-token": (d.with_token(tok(typ="tempus_sentinel")), smp, {}),
            "listed-edge": (listed, smp, {}),
            "binding": (d, smp, {"misbehaviour": c.wrong_advert(self.x2.advert())}),
            "other-key": (d, smp, {}),
            "prologue": (d, smp, c.other_prologue()),
            "no-message-1": (d, smp, c.raw_handshake(b"hello" * 8)),
            "zeros-message-1": (d, smp, c.raw_handshake(bytes(10000))),
            "tampered": (d, smp, c.tampered_session()),
            "wrong-frame": (d, smp, {"misbehaviour": c.wrong_frame_at("advert", c.sample("tempus_edge", 1))}),
            "ver-1": (d, smp, {"misbehaviour": c.wrong_advert(c.etf_encode({A("t"): A("advert"), A("ver"): 1, A("d"): d.descriptor()}))}),
            "oversize-advert": (d, smp, {"misbehaviour": c.oversize_frame_at("advert")}),
            "oversize-request": (d, smp, {"misbehaviour": c.oversize_frame_at("request")}),
            "closes": (d, smp, {"misbehaviour": c.close_after_advert()}),
            "sample-9": (d, c.sample("tempus_edge", 9), {}),
            "sample-3-bridge": (d, c.sample("tempus_bridge", 3), {}),
            "four-entries": (d, c.shuffle("tempus_edge", [d.entry(0), self.x2.entry(1), self.x3.entry(2), self.x2.entry(3)]), {}),
            "three-entries-bridge": (d, c.shuffle("tempus_bridge", [d.entry(0), self.x2.entry(1), self.x3.entry(2)]), {}),
            "forged-shuffle": (d, c.shuffle("tempus_edge", [d.entry(0), self.forged.entry(0)]), {}),
            "other-store": (d, c.shuffle("tempus_sentinel", [d.entry(0)]), {}),
            "age-65536": (d, c.etf_encode({A("t"): A("shuffle"), A("store"): A("tempus_edge"), A("entries"): [{A("age"): 65536, A("d"): d.descriptor()}]}), {}),
            "no-kind": (d, c.etf_encode({A("t"): A("tempus_edge")}), {}),
            "an-advert": (d, d.advert(), {}),
            "call": (d, c.call_frame(b"r1", "demo", "add", [1, 2]), {}),
            "call-erlang": (d, c.call_frame(b"r2", "erlang", "ok", []), {}),
            "trailing": (d, smp + b"\x00", {}),
            "tick": (d, c.tick("tempus_edge"), {}),
            "clock": (d, c.clock(1700000), {}),
            "clock-later": (d, c.clock(c.NO_TIME, 1000, 1700000), {}),
        }
        who, body, switches = modes[mode]
        key = self.x2.pub if mode == "other-key" else self.at(target)
        return line(c.dial(ADDR[target], key, who, self.real if real else self.verifier, body, timeout=6.0, **switches))

    def inflight(self, target):
        """inflight_max is 2: two connections complete the handshake and stay silent where their advert, the first
        sealed message, is due; the third is closed at once, when its session is established. They are opened half a
        second apart, so the node's lines about them come in one order. A held connection ends before its first sealed
        message, so the node writes no line about it."""
        d, smp, key = self.driver, c.sample("tempus_edge", 1), self.at(target)
        held = [threading.Thread(target=c.dial, args=(ADDR[target], key, d, self.verifier, smp), kwargs={"misbehaviour": c.silent_at("advert", 1.6), "timeout": 4.0})
                for _ in range(2)]
        for t in held:
            t.start()
            time.sleep(0.5)
        out = c.dial(ADDR[target], key, d, self.verifier, smp, timeout=3.0)
        for t in held:
            t.join()
        T.quiet(1.0)
        again = c.dial(ADDR[target], key, d, self.verifier, smp, timeout=4.0)
        return "the third: %s; afterwards: %s" % ("closed at once" if out.what in ("closed", "handshake_failed") else out.line(), again.what)

    def peer(self, mode):
        x3 = self.x3
        good = lambda rq: c.shuffle_reply("tempus_edge", [])  # noqa: E731
        modes = {"names-k9": (x3, good, {}, self.k9), "good": (x3, good, {}, None)}
        who, handler, switches, verifier = modes[mode]
        self.listener = c.Listener(who, verifier or self.verifier, handler, port=BASE + 6, timeout=5.0, **switches).start()
        return ""

    def peerdone(self):
        outs = self.listener.outcomes(1, wait=8.0)
        self.listener.close()
        self.listener = None
        T.check(len(outs) == 1, "the Python listener saw no connection end")
        return line(outs[0])

    def do(self, request):
        words = request.split(" ", 2)
        if words[0] not in ("key", "start", "stop", "wait", "tick", "audit", "pydial", "inflight", "peer", "peerdone"):
            raise SystemExit("FAIL: no such request: " + request)
        return getattr(self, words[0])(*words[1:])

    def close(self):
        if self.listener is not None:
            self.listener.close()
        for n in list(self.nodes.values()):
            n.stop()
        self.net.forget()


def main(argv):
    if len(argv) != 4:
        print(__doc__)
        return 2
    leaf, java, jar = os.path.abspath(argv[1]), argv[2], argv[3]
    tool = Tool(leaf)
    lines = []
    rc = 1
    proc = subprocess.Popen([java, NATIVE, "-cp", jar, "bees.tempus.trial.NetKt", ROOT, str(BASE), leaf], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    try:
        for text in proc.stdout:
            text = text.rstrip("\n")
            if not text.startswith("@"):
                lines.append(text)
                continue
            try:
                answer = "ok " + tool.do(text[1:])
            except SystemExit as why:                      # a failed check of the trial tool or of a node's wait
                answer = "fail " + str(why).split("\n")[0]
                lines.append(str(why))
            except Exception as why:                       # a fault of this tool: say so, and let the program end
                answer = "fail %s: %s" % (type(why).__name__, why)
            proc.stdin.write(answer + "\n")
            proc.stdin.flush()
        rc = proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
        tool.close()
    # a Silica node's peer id is written <s>, <a> or <q>: in the transcript and in the Kotlin nodes' own files
    with open(os.path.join(leaf, "kotlin.sout"), "w") as f:
        f.write(tool.net.rename("".join(ln + "\n" for ln in lines)))
        f.write("exit=%d\n" % rc)
    for name in KOTLIN_OUTS:
        path = os.path.join(leaf, name + ".sout")
        if os.path.exists(path):
            with open(path) as f:
                text = f.read()
            with open(path, "w") as f:
                f.write(tool.net.rename(text))
    if rc != 0:
        print("\n".join(ln for ln in lines if ln.startswith("FAIL")) or "FAIL: [c9_tempus_node_kotlin] the Kotlin program ended with exit code %d" % rc)
    else:
        print(lines[-1])
    return 0 if rc == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
