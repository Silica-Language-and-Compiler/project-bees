#!/usr/bin/env python3
"""C6: run the walk of the Kotlin example TEMPUS client (Walk.kt beside this file) against real nodes, over tempus/2.

    walk.py LEAF_DIR JAVA WALK_JAR CLIENT_JAR

The Kotlin program holds the scenario and checks every step. This tool does for it what a client cannot do, one request
line (`@...` on the Kotlin program's standard output) at a time, each answered with one line (`ok ...` or `fail ...`):

    @key k | @key q          the node's public key (3136 hex digits): a tempus/2 connection is dialed to a key, and a
                             node's identity is made when the trial runs
    @start k | @start q      start a node process of this leaf and wait until it serves
    @stop k | @stop q        tell it to exit; its output goes to dangerous_k.sout or dangerous_q.sout
    @wait NAME REGEX         wait for a line of that node's output
    @tick NAME STORE         send the node the test-only tick frame, with the Python example client's test support (the
                             Kotlin client has no such frame), and wait for its answer
    @peer MODE, @peerdone    the Python test support listens on this trial's port +4 for one connection and behaves
                             as MODE says; @peerdone answers with what that listener saw
    @pydial MODE             the Python test support dials the Kotlin client's listener (port +3) as MODE says; the
                             answer is what the dialer saw
    @cli-dial, @cli-listen   run the Kotlin client's command line once against node Q, and once listening

Every other line of the Kotlin program is its transcript, written to kotlin.sout with the program's exit code.

Before the Kotlin program starts, each node's identity is made by a provisioning run of its own program in its own
directory (nodes/k, nodes/q: PQC_encrypt's key store is there; tools/bees_tempus_trial.py Net), and the TEST ONLY
producer signs each node's token; a node is started with its values as arguments. A node's peer id is new in every
run: it is written <k> or <q> in every output. The Kotlin client's identities, and the Python peers', are TEST ONLY keys
from fixed seeds, the same in both languages. What the run made (the key stores, and on macOS their Keychain items) is
taken away at the end.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import bees_tempus_trial as T  # noqa: E402
import trial_ports  # noqa: E402

c = T.c
A = c.Atom
BASE = trial_ports.TABLE["c6_tempus_kotlin"][0]
K, Q, S_ADDR, E_ADDR, P_ADDR, DEAD = ("127.0.0.1:%d" % (BASE + k) for k in range(6))
ADDR = {"k": K, "q": Q}
READY = {"k": r"^join: done$", "q": r"^join: no sentinel is configured$"}
PROD, OLD = c.fixture_key(0), c.fixture_key(96)
NATIVE = "--enable-native-access=ALL-UNNAMED"      # the Kotlin extension calls OpenSSL's libcrypto (lib/OpenSsl.kt)


def ident(first, typ, exp, addr, nbf=1000, **kw):
    return c.fixture_identity(first, typ, nbf, exp, addr=addr, **kw)


def line(out):
    """What the Python peer saw, as one line. Of a session that did not come about only the fact is kept (its text says
    at which byte the other side's close was met); and the step at which a peer finds its connection closed depends on
    which of two frames in flight came first, so of a close only the fact is kept too (and that it was made on
    purpose, where it was)."""
    if out.what == "handshake_failed":
        return "handshake_failed"
    if out.what == "closed":
        return "closed, on purpose" if out.reason == c.ON_PURPOSE else "closed"
    return out.line()


class Tool:
    def __init__(self, leaf, java, client_jar):
        self.leaf, self.java, self.client_jar = leaf, java, client_jar
        self.nodes = {}
        self.net = T.Net(leaf, {"k": "dangerous_k", "q": "dangerous_q"})   # makes the two identities
        self.verifier = T.Peer().verifier                                  # the producer key, kid k1, the clock 1500, skew 10
        self.k9 = c.Verifier(c.producer_pub(), "k9", 1500, 10)
        self.sentinel = c.Identity(c.seed_of(128), b"")                     # the Kotlin client's sentinel identity: its key
        self.edge = c.Identity(c.seed_of(64), b"")                          # the Kotlin client's edge identity: its key
        self.driver = ident(112, "tempus_edge", 3000, DEAD)                 # sends the ticks; a key no node has seen
        self.x3 = ident(208, "tempus_edge", 3000, P_ADDR)                   # the listening peer
        self.x4 = ident(224, "tempus_bridge", 3000, P_ADDR)                 # the listening peer with a bridge token
        self.x1 = ident(176, "tempus_edge", 2000, DEAD)
        self.x2 = ident(192, "tempus_edge", 2000, DEAD)
        self.forged = ident(192, "tempus_edge", 2000, DEAD, producer=OLD)   # signed with a key that is not the producer's
        self.listener = None

    # ---- nodes
    def key(self, name):
        return self.net.ids[name]["key"]

    def start(self, name):
        s = self.sentinel
        if name == "k":       # its token valid 1000 to 2000 (its clock is the trial's value, 1500); it joins through the Kotlin client
            args = self.net.args("k", self.net.token("k", "tempus_edge"), [s.peer_id], [(S_ADDR, s.pub)])
        else:                 # its token valid by any present clock; no sentinel
            args = self.net.args("q", self.net.token("q", "tempus_edge", 1000, 4000000000), [s.peer_id])
        n = self.nodes[name] = self.net.node(name, args)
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
        return ""

    # ---- the Python test support as a listening peer that the Kotlin client dials
    def peer(self, mode):
        x3, x4 = self.x3, self.x4
        good = lambda rq: c.sample_reply("tempus_edge", [self.x1.entry(1)])  # noqa: E731
        result = lambda rid: c.etf_encode({A("t"): A("result"), A("ver"): 1, A("req_id"): rid, A("value"): 5})  # noqa: E731
        modes = {  # mode -> (identity, handler, the Listener's switches, its verifier)
            "good": (x3, good, {}, None),
            "bridge-result": (x4, lambda rq: result(rq.fields["req_id"]), {}, None),
            "bridge-other-req-id": (x4, lambda rq: result(b"zz"), {}, None),
            "bridge-cast": (x4, lambda rq: None, {}, None),
            "binding": (x3, good, {"misbehaviour": c.wrong_advert(self.x2.advert())}, None),
            "names-k9": (x3, good, {}, self.k9),
            "old-kid": (ident(208, "tempus_edge", 3000, P_ADDR, kid="k0", producer=OLD), good, {}, None),
            "forged-entry": (x3, lambda rq: c.sample_reply("tempus_edge", [self.x1.entry(1), self.forged.entry(0)]), {}, None),
            "other-store": (x3, lambda rq: c.sample_reply("tempus_bridge", []), {}, None),
            "shuffle-reply": (x3, lambda rq: c.shuffle_reply("tempus_edge", []), {}, None),
            "three-entries": (x3, lambda rq: c.sample_reply("tempus_edge", [self.x1.entry(1), self.x2.entry(2), x3.entry(0)]), {}, None),
            "oversize": (x3, lambda rq: c.send_raw(b"\x00\x10\x00\x01"), {}, None),
            "closes": (x3, lambda rq: c.CLOSE, {}, None),
            "silent": (x3, lambda rq: c.stay_silent(3.0), {}, None),
            "wrong-frame": (x3, good, {"misbehaviour": c.wrong_frame_at("advert", c.sample("tempus_edge", 1))}, None),
            "ver-1": (x3, good, {"misbehaviour": c.wrong_advert(c.etf_encode({A("t"): A("advert"), A("ver"): 1, A("d"): x3.descriptor()}))}, None),
            "done": (x3, lambda rq: c.done(), {}, None),
            "prologue": (x3, good, {"prologue": b"tempus/1"}, None),
        }
        who, handler, switches, verifier = modes[mode]
        self.listener = c.Listener(who, verifier or self.verifier, handler, port=BASE + 4, timeout=5.0, **switches).start()
        return ""

    def peerdone(self):
        outs = self.listener.outcomes(1, wait=8.0)
        self.listener.close()
        self.listener = None
        T.check(len(outs) == 1, "the Python listener saw no connection end")
        return line(outs[0])

    # ---- the Python test support as a dialing peer of the Kotlin client's listener
    def pydial(self, mode):
        d = self.driver
        smp = c.sample("tempus_edge", 2)
        tok = lambda **kw: c.make_token(kw.get("signer", PROD), kw.get("kid", "k1"), d.pub, kw.get("typ", "tempus_edge"), 1000, kw.get("exp", 3000))  # noqa: E731
        modes = {  # mode -> (identity, request body, dial's switches, the key dialed when it is not the listener's)
            "good": (d, smp, {}, None),
            "shuffle": (d, c.shuffle("tempus_edge", [d.entry(0)]), {}, None),
            "binding": (d, smp, {"misbehaviour": c.wrong_advert(self.x2.advert())}, None),
            "other-key": (d, smp, {}, self.x2.pub),
            "prologue": (d, smp, c.other_prologue(), None),
            "no-message-1": (d, smp, c.raw_handshake(b"hello" * 8), None),
            "tampered": (d, smp, c.tampered_session(), None),
            "wrong-frame": (d, smp, {"misbehaviour": c.wrong_frame_at("advert", smp)}, None),
            "oversize-advert": (d, smp, {"misbehaviour": c.oversize_frame_at("advert")}, None),
            "expired": (d.with_token(tok(exp=1400)), smp, {}, None),
            "old-kid": (d.with_token(tok(signer=OLD, kid="k0")), smp, {}, None),
            "sentinel-token": (d.with_token(tok(typ="tempus_sentinel")), smp, {}, None),
            "tick": (d, c.tick("tempus_edge"), {}, None),
            "forged-shuffle": (d, c.shuffle("tempus_edge", [d.entry(0), self.forged.entry(0)]), {}, None),
            "sample-9": (d, c.sample("tempus_edge", 9), {}, None),
            "closes": (d, smp, {"misbehaviour": c.close_after_advert()}, None),
        }
        who, body, switches, key = modes[mode]
        return line(c.dial(E_ADDR, self.edge.pub if key is None else key, who, self.verifier, body, timeout=6.0, **switches))

    # ---- the Kotlin client's command line
    def _cli(self, tmp, token, *words):
        """the files a driver is given: its key (PEM), its token, the producer's key and the public key of the peer"""
        key = self.edge.write_pem(tmp)
        files = {"token.hex": token.hex(), "producer.pub": c.producer_pub().hex(), "q.pub": self.key("q")}
        for name, text in files.items():
            with open(os.path.join(tmp, name), "w") as f:
                f.write(text + "\n")
        at = lambda name: os.path.join(tmp, name)  # noqa: E731
        return [self.java, "-jar", self.client_jar, words[0], words[1], "--key", key, "--token", at("token.hex"), "--addr", E_ADDR,
                "--producer-pub", at("producer.pub"), "--kid", "k1", "--skew", "10", "--timeout-ms", "5000", "--shuffle-length", "3"] + \
            [at("q.pub") if w == "@q.pub" else w for w in words[2:]]

    def cli_dial(self):
        """against node Q, by the machine's clock (no --now)"""
        token = c.make_token(PROD, "k1", self.edge.pub, "tempus_edge", 1000, 4000000000)
        with tempfile.TemporaryDirectory(prefix="bees_c6_") as tmp:
            r = subprocess.run(self._cli(tmp, token, "dial", Q, "--peer-key", "@q.pub", "sample", "tempus_edge", "3"),
                               capture_output=True, text=True, timeout=30)
        T.check(r.returncode == 0, "the command line failed: " + r.stderr)
        T.quiet()
        return r.stdout.strip()

    def cli_listen(self):
        """listening on port +3 for one connection, with the trial's clock; the Python test support dials it with a shuffle"""
        token = c.make_token(PROD, "k1", self.edge.pub, "tempus_edge", 1000, 3000)
        with tempfile.TemporaryDirectory(prefix="bees_c6_") as tmp:
            p = subprocess.Popen(self._cli(tmp, token, "listen", E_ADDR, "--now", "1500", "--count", "1"), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                said = p.stderr.readline()
                if not said.startswith("listening on"):
                    raise SystemExit("FAIL: the command line did not listen: " + (said + p.stderr.read()).strip())
                out = c.dial(E_ADDR, self.edge.pub, self.driver, self.verifier, c.shuffle("tempus_edge", [self.driver.entry(0)]), timeout=6.0)
                served = p.stdout.readline().strip()
                T.check(p.wait(timeout=15) == 0, "the listening command line did not end")
            finally:
                if p.poll() is None:
                    p.kill()
        return "%s; the peer: %s" % (served, line(out))

    def do(self, request):
        words = request.split(" ", 2)
        name = words[0].replace("-", "_")
        if name not in ("key", "start", "stop", "wait", "tick", "peer", "peerdone", "pydial", "cli_dial", "cli_listen"):
            raise SystemExit("FAIL: no such request: " + request)
        return getattr(self, name)(*words[1:])

    def close(self):
        if self.listener is not None:
            self.listener.close()
        for n in list(self.nodes.values()):
            n.stop()
        self.net.forget()


def main(argv):
    if len(argv) != 5:
        print(__doc__)
        return 2
    leaf, java, walk_jar, client_jar = os.path.abspath(argv[1]), argv[2], argv[3], argv[4]
    tool = Tool(leaf, java, client_jar)
    lines = []
    rc = 1
    proc = subprocess.Popen([java, NATIVE, "-cp", walk_jar, "bees.tempus.trial.WalkKt", ROOT, str(BASE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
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
            except Exception as why:                       # a fault of this tool: say so, and let the walk end
                answer = "fail %s: %s" % (type(why).__name__, why)
            proc.stdin.write(answer + "\n")
            proc.stdin.flush()
        rc = proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
        tool.close()
    with open(os.path.join(leaf, "kotlin.sout"), "w") as f:
        f.write(tool.net.rename("".join(ln + "\n" for ln in lines)))       # a node's peer id is written <k> or <q>
        f.write("exit=%d\n" % rc)
    if rc != 0:
        print("\n".join(ln for ln in lines if ln.startswith("FAIL")) or "FAIL: [c6_tempus_kotlin] the Kotlin walk ended with exit code %d" % rc)
    else:
        print(lines[-1])
    return 0 if rc == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
