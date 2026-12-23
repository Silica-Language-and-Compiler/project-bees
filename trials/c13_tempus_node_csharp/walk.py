#!/usr/bin/env python3
"""C13: run the mixed network of Silica nodes and nodes of the C# extension (Net.cs beside this file).

    walk.py LEAF_DIR DOTNET NET_DLL

The C# program holds the scenario and the C# nodes, and checks every step. This tool does for it what it cannot
do itself, one request line (`@...` on the C# program's standard output) at a time, each answered with one line
(`ok ...` or `fail ...`):

    @start NAME, @stop NAME   start or stop the Silica node process s, a or q of this leaf; its output goes to
                              dangerous_NAME.sout
    @wait NAME REGEX          wait for a line of that node's output
    @tick NAME STORE          send the Silica test node the test-only tick frame, with the Python test support (the
                              C# extension holds no test frame), and wait for its answer
    @audit NAME               the audit lines that node wrote since this was last asked, joined by " / " (the
                              pq_established lines left out, the connection's number taken off)
    @pydial TARGET MODE       a peer that misbehaves as MODE says dials TARGET (a Silica node or a C# node); the
                              answer is what that peer saw
    @inflight TARGET          two connections stay silent where their request is due and a third one is dialed
    @peer MODE, @peerdone     a Python peer listens on this trial's port +6 for one connection and behaves as MODE
                              says; @peerdone answers with what it saw

Every other line of the C# program is its transcript, written to csharp.sout with the program's exit code. Keys
and tokens are TEST ONLY. The misbehaving peers are the Python example client's test support.

tempus/2 (development-plan/semp-pqnoise.md 14.12). A Silica node's identity is made here by a provisioning run in its
own directory (nodes/NAME: its key store is there) before the C# program starts, and is new in every run: the C#
program is given the three public keys as arguments, and the node's peer id is written <s>, <a> or <q> in every
output (the Silica nodes', the transcript and the C# nodes' NAME.sout, which this tool rewrites when the program has
ended). A C# node's identity key comes from a fixed seed (the C# test support's Named), the same key the Python test
support makes from that seed. A connection is dialed to a key: this tool keeps the key of the peer at each address.
The key stores and their Keychain items are removed when the trial ends.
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
BASE = trial_ports.TABLE["c13_tempus_node_csharp"][0]
ADDR = {n: "127.0.0.1:%d" % (BASE + k) for n, k in (("s", 0), ("a", 1), ("ce", 2), ("ch", 2), ("cc", 2), ("cs", 3), ("cp", 4), ("q", 5))}
P_ADDR, DEAD = "127.0.0.1:%d" % (BASE + 6), "127.0.0.1:%d" % (BASE + 7)
READY = {"s": r"^join: no sentinel is configured$", "a": r"^join: done$", "q": r"^join: done$"}
PROD, OLD = c.fixture_key(0), c.fixture_key(96)
PROD_PUB = c.producer_pub(PROD)
FAR = 4000000000
# TEST ONLY identities by name: the first byte of each one's seed (the C# test support's Named has the same table)
SEEDS = {"node": 32, "other": 64, "sentinel": 128, "bridge": 160, "x1": 176, "x2": 192, "x3": 208, "x4": 224}
# the identity of each C# node: CE, CH and CC are `other`, the sentinels CS and CS2 `bridge`, the sentinel CP `x1`
CSHARP = {"ce": "other", "ch": "other", "cc": "other", "cs": "bridge", "cp": "x1"}
CSHARP_OUTS = ("ce", "cs", "ch", "cc", "cs2", "cp")


def pub(name):
    return c.Identity(c.seed_of(SEEDS[name]), b"").pub


def ident(first, typ, exp, addr, nbf=1000, **kw):
    return c.fixture_identity(first, typ, nbf, exp, addr=addr, **kw)


def line(out):
    """What the Python peer saw, as one line: of a close only the fact (the step at which a peer finds its connection
    closed depends on which of two frames in flight came first), of a failed handshake only the fact."""
    if out.what == "handshake_failed":
        return "no session"
    if out.what == "closed":
        return "closed, on purpose" if out.reason == c.ON_PURPOSE else "closed"
    return out.line()


class Tool:
    def __init__(self, leaf):
        self.leaf = leaf
        self.nodes = {}
        self.marks = {}
        # the Silica nodes: each one's identity is made now, by a provisioning run of its own program in nodes/NAME
        self.net = T.Net(leaf, {n: "dangerous_" + n for n in ("s", "a", "q")})
        self.keys = {n: self.net.key(n) for n in ("s", "a", "q")}           # node -> the key of the peer that listens there
        self.keys.update({n: pub(name) for n, name in CSHARP.items()})
        # the tempus whitelist of every node, in the order every node numbers it: S, `bridge` (CS, CS2), `x1` (CP)
        self.wl = [self.net.id("s"), c.peer_id(pub("bridge")), c.peer_id(pub("x1"))]
        self.verifier = T.Peer().verifier                                  # the producer key, kid k1, the clock 1500, skew 10
        self.real = c.Verifier(PROD_PUB, "k1", lambda: int(time.time()), 10)   # the machine's clock
        self.k9 = c.Verifier(PROD_PUB, "k9", 1500, 10)
        self.driver = ident(112, "tempus_edge", 3000, DEAD)                 # a peer id no node lists
        self.far = ident(112, "tempus_edge", FAR, DEAD)                     # valid by the machine's clock
        self.x3 = ident(208, "tempus_edge", 3000, P_ADDR)
        self.x2 = ident(192, "tempus_edge", 3000, DEAD)
        self.forged = ident(192, "tempus_edge", 3000, DEAD, producer=OLD)   # signed with a key that is not the producer's
        self.listener = None

    def start(self, name):
        """a Silica node with its values (node.role): S the first sentinel; A joins through the C# sentinel CS (identity
        `bridge`); Q through the C# sentinel CP (identity `x1`), with a token valid by any present clock"""
        net = self.net
        token = {"s": lambda: net.token("s", "tempus_sentinel", 1000, 3000), "a": lambda: net.token("a", "tempus_edge", 1000, 3000),
                 "q": lambda: net.token("q", "tempus_edge", 1000, FAR)}[name]()
        sents = {"s": [], "a": [(ADDR["cs"], pub("bridge"))], "q": [(ADDR["cp"], pub("x1"))]}[name]
        n = self.nodes[name] = net.node(name, net.args(name, token, self.wl, sents))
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
        out = c.dial(ADDR[name], self.keys[name], self.driver, self.verifier, c.tick(store), timeout=8.0)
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
        real = target in ("q", "cp")
        d = self.far if real else self.driver
        smp = c.sample("tempus_edge", 2)
        tok = lambda **kw: c.make_token(kw.get("signer", PROD), kw.get("kid", "k1"), kw.get("sub", d.pub), kw.get("typ", "tempus_edge"), kw.get("nbf", 1000), kw.get("exp", 3000))  # noqa: E731
        listed = ident(SEEDS["bridge"], "tempus_edge", 3000, DEAD)          # a peer id of the whitelist (CS's), with an edge token
        # a dial that must end with no tempus/2 session: the node refuses the handshake or the first sealed message
        no_session = {"other-key": {"key": self.x2.pub}, "tampered": c.tampered_session(), "prologue": c.other_prologue(),
                      "no-handshake": c.raw_handshake(b"hello" * 8), "zeros": c.raw_handshake(bytes(10000))}
        if mode in no_session:
            switches = dict(no_session[mode])
            out = c.dial(ADDR[target], switches.pop("key", self.keys[target]), d, self.verifier, smp, timeout=6.0, **switches)
            T.check(out.what in ("handshake_failed", "closed") and out.advert is None, "a dial to %s that must fail in the handshake (%s): %s" % (target, mode, out.line()))
            return "no tempus/2 session"
        modes = {  # mode -> (identity, request body, dial's switches)
            "good": (d, smp, {}),
            "short": (d.with_token(tok(exp=1480)), smp, {}),
            "expired": (d.with_token(tok(exp=1400)), smp, {}),
            "not-yet": (d.with_token(tok(nbf=1800)), smp, {}),
            "old-kid": (d.with_token(tok(signer=OLD, kid="k0")), smp, {}),
            "old-kid-expired": (d.with_token(tok(signer=OLD, kid="k0", exp=1400)), smp, {}),
            "not-a-token": (d.with_token(tok()[:-1]), smp, {}),
            "bridge-token": (d.with_token(tok(typ="tempus_bridge")), smp, {}),
            "id-not-hash": (d, smp, {"misbehaviour": c.wrong_advert(c.advert(c.descriptor(c.peer_id(self.x2.pub), d.pub, DEAD, d.token)))}),
            "short-id": (d, smp, {"misbehaviour": c.wrong_advert(c.etf_encode({A("t"): A("advert"), A("ver"): 2, A("d"): {A("id"): bytes(63), A("pub"): d.pub, A("addr"): b"127.0.0.1:1", A("token"): d.token}}))}),
            "ver1": (d, smp, {"misbehaviour": c.wrong_advert(c.etf_encode({A("t"): A("advert"), A("ver"): 1, A("d"): d.descriptor()}))}),
            "sample-as-advert": (d, smp, {"misbehaviour": c.wrong_advert(smp)}),
            "silent-request": (d, smp, {"misbehaviour": c.silent_at("request", 3.0)}),
            "silent-advert": (d, smp, {"misbehaviour": c.silent_at("advert", 3.0)}),
            "sample-0": (d, c.sample("tempus_edge", 0), {}),
            "three-bridges": (d, c.shuffle("tempus_bridge", [ident(k, "tempus_bridge", 3000, DEAD).entry(1) for k in (176, 192, 208)]), {}),
            "expired-entry": (d, c.shuffle("tempus_edge", [ident(192, "tempus_edge", 1400, DEAD).entry(0)]), {}),
            "cast": (d, c.call_frame(b"r2", "erlang", "ok", [1], kind="cast"), {}),
            "reply-as-request": (d, c.sample_reply("tempus_edge", []), {}),
            "not-a-map": (d, smp, {"misbehaviour": c.Misbehaviour(replace={"request": c.raw_frame(c.etf_encode([1, 2]))})}),
            "forged": (d.with_token(tok(signer=OLD)), smp, {}),
            "other-sub": (d.with_token(tok(sub=self.x2.pub)), smp, {}),
            "sentinel-token": (d.with_token(tok(typ="tempus_sentinel")), smp, {}),
            "listed-edge": (listed, smp, {}),
            "binding": (d, smp, {"misbehaviour": c.wrong_advert(self.x2.advert())}),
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
            "call": (d, c.call_frame(b"r1", "erlang", "ok", [1]), {}),
            "call-unknown": (d, c.call_frame(b"r1", "demo", "add", [1, 2]), {}),
            "trailing": (d, smp + b"\x00", {}),
            "tick": (d, c.tick("tempus_edge"), {}),
            "clock": (d, c.clock(1700000), {}),
            "clock-later": (d, c.clock(c.NO_TIME, 1000, 1700000), {}),
        }
        who, body, switches = modes[mode]
        return line(c.dial(ADDR[target], self.keys[target], who, self.real if real else self.verifier, body, timeout=6.0, **switches))

    def inflight(self, target):
        """inflight_max is 2: two connections stay silent where their request is due, the third is closed at once. They are
        opened half a second apart, so the node's lines about them come in one order."""
        d, smp = self.driver, c.sample("tempus_edge", 1)
        held = [threading.Thread(target=c.dial, args=(ADDR[target], self.keys[target], d, self.verifier, smp), kwargs={"misbehaviour": c.silent_at("request", 1.6), "timeout": 4.0})
                for _ in range(2)]
        for t in held:
            t.start()
            time.sleep(0.5)
        out = c.dial(ADDR[target], self.keys[target], d, self.verifier, smp, timeout=3.0)
        for t in held:
            t.join()
        T.quiet(1.0)
        again = c.dial(ADDR[target], self.keys[target], d, self.verifier, smp, timeout=4.0)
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
        if words[0] not in ("start", "stop", "wait", "tick", "audit", "pydial", "inflight", "peer", "peerdone"):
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
    leaf, dotnet, dll = os.path.abspath(argv[1]), argv[2], argv[3]
    tool = Tool(leaf)
    lines = []
    proc = None
    try:
        proc = subprocess.Popen([dotnet, dll, str(BASE), leaf] + [tool.keys[n].hex() for n in ("s", "a", "q")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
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
        if proc is not None and proc.poll() is None:
            proc.kill()
        tool.close()
    with open(os.path.join(leaf, "csharp.sout"), "w") as f:
        f.write(tool.net.rename("".join(ln + "\n" for ln in lines)))
        f.write("exit=%d\n" % rc)
    for name in CSHARP_OUTS:                               # the C# nodes' lines, with the Silica nodes' peer ids by name
        path = os.path.join(leaf, name + ".sout")
        if os.path.exists(path):
            with open(path) as f:
                text = f.read()
            with open(path, "w") as f:
                f.write(tool.net.rename(text))
    if rc != 0:
        print("\n".join(ln for ln in lines if ln.startswith("FAIL")) or "FAIL: [c13_tempus_node_csharp] the C# program ended with exit code %d" % rc)
    else:
        print(lines[-1])
    return 0 if rc == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
