#!/usr/bin/env python3
"""C11: run the Kotlin client's walk against real bridge nodes (Bridge.kt beside this file), over tempus/2.

    walk.py LEAF_DIR JAVA JAR

The Kotlin program holds the scenario and checks every step. This tool does for it what a client cannot do, one request
line (`@...` on the Kotlin program's standard output) at a time, each answered with one line (`ok ...` or `fail ...`):

    @key NAME                 the TEMPUS public key of bridge b1 or b2 (3136 hex digits): a tempus/2 connection is
                              dialed to a key, and a bridge's identities are made when the trial runs
    @token NAME               the bridge's own token, as hex: with its key and address it is the bridge's descriptor
    @start NAME, @stop NAME   start or stop the node process t, b1 or b2 (each in its own directory under nodes/)
    @wait NAME REGEX          wait for a line of that node's output
    @tick NAME STORE          send the bridge (a test program) the test-only tick frame, with the Python test support
                              (the Kotlin extension holds no test frame), and wait for its answer
    @ticks2 NAME STORE        a tick, and 0.8 s later, while the shuffle it started is held open by the Kotlin
                              listener, a second tick; both answers are waited for
    @clock NAME MS            send the bridge the test-only clock frame

Every other line of the Kotlin program is its transcript, written to kotlin.sout with the program's exit code.

Before the Kotlin program starts, every node's identities are made by provisioning runs of its own program in its own
directory (nodes/t, nodes/b1, nodes/b2: PQC_encrypt's key store is there; tools/bees_tempus_trial.py Net): T has a
TRUST identity, a bridge a TRUST identity and a TEMPUS identity. The TEST ONLY producer signs each bridge's token, and
a node is started with its values as arguments, as tools/bees_tempus_trial.py c3 starts the same nodes. A bridge's
peer id is new in every run: it is written <b1> or <b2> in every output, and a TRUST fingerprint <NAME's TRUST
fingerprint>. The Kotlin client's identities are TEST ONLY keys from fixed seeds. What the run made (the key stores,
and on macOS their Keychain items) is taken away at the end.
"""
import os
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
BASE = trial_ports.TABLE["c11_tempus_bridge_kotlin"][0]
ADDR = {"b1": "127.0.0.1:%d" % (BASE + 1), "b2": "127.0.0.1:%d" % (BASE + 2)}
READY = {"t": r"listening on 127\.0\.0\.1", "b1": r"^join: no sentinel is configured$", "b2": r"^join: no sentinel is configured$"}
NATIVE = "--enable-native-access=ALL-UNNAMED"      # the Kotlin extension calls OpenSSL's libcrypto (lib/OpenSsl.kt)


class Tool:
    def __init__(self, leaf):
        self.leaf = leaf
        self.nodes = {}
        self.peer = T.Peer()
        self.driver = c.fixture_identity(112, "tempus_edge", 1000, 3000, addr="127.0.0.1:%d" % (BASE + 5))
        # T is a TRUST node; a bridge has a TRUST identity and a TEMPUS identity
        self.net = T.Net(leaf, {n: "nodes/%s/dangerous_%s" % (n, n) for n in ("t", "b1", "b2")}, trust=("t", "b1", "b2"), tempus=("b1", "b2"))
        self.tokens = {n: self.net.token(n, "tempus_bridge", 1000, 3000) for n in ("b1", "b2")}
        # every bridge's tempus whitelist: B1, B2 and the Kotlin client's bridge identity (`x4`, seed 224)
        self.wl = [self.net.id("b1"), self.net.id("b2"), c.peer_id(c.Identity(c.seed_of(224), b"").pub)]

    def key(self, name):
        return self.net.ids[name]["key"]

    def token(self, name):
        return self.tokens[name].hex()

    def start(self, name):
        net = self.net
        tt = net.tids["t"]
        if name == "t":       # its identity, and its two whitelist entries, the bridges' TRUST identities (roles/t_server.role)
            args = [tt["handle"], tt["fp"], net.tids["b1"]["fp"], net.tids["b1"]["key"], net.tids["b2"]["fp"], net.tids["b2"]["key"]]
        else:
            bt = net.tids[name]
            args = net.args(name, self.tokens[name], self.wl) + ["trust.handle", bt["handle"], "trust.fp", bt["fp"], "t.fp", tt["fp"], "t.key", tt["key"]]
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

    def _ask(self, name, body):
        out = c.dial(ADDR[name], self.net.key(name), self.driver, self.peer.verifier, body, timeout=12.0)
        T.check(out.what == "reply" and out.kind == "done", "a test frame to node %s: %s" % (name, out.line()))

    def tick(self, name, store):
        self._ask(name, c.tick(store))
        T.quiet()
        return ""

    def ticks2(self, name, store):
        first = threading.Thread(target=self._ask, args=(name, c.tick(store)))
        first.start()
        time.sleep(0.8)
        self._ask(name, c.tick(store))
        first.join()
        T.quiet()
        return ""

    def clock(self, name, ms):
        self._ask(name, c.clock(int(ms)))
        self.peer.clock[0] = int(ms) // 1000
        T.quiet()
        return ""

    def do(self, request):
        words = request.split(" ", 2)
        if words[0] not in ("key", "token", "start", "stop", "wait", "tick", "ticks2", "clock"):
            raise SystemExit("FAIL: no such request: " + request)
        return getattr(self, words[0])(*words[1:])

    def close(self):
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
    proc = subprocess.Popen([java, NATIVE, "-cp", jar, "bees.tempus.trial.BridgeKt", ROOT, str(BASE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    try:
        for text in proc.stdout:
            text = text.rstrip("\n")
            if not text.startswith("@"):
                lines.append(text)
                continue
            try:
                answer = "ok " + tool.do(text[1:])
            except SystemExit as why:
                answer = "fail " + str(why).split("\n")[0]
                lines.append(str(why))
            except Exception as why:
                answer = "fail %s: %s" % (type(why).__name__, why)
            proc.stdin.write(answer + "\n")
            proc.stdin.flush()
        rc = proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
        tool.close()
    with open(os.path.join(leaf, "kotlin.sout"), "w") as f:
        f.write(tool.net.rename("".join(ln + "\n" for ln in lines)))       # a bridge's peer id is written <b1> or <b2>
        f.write("exit=%d\n" % rc)
    if rc != 0:
        print("\n".join(ln for ln in lines if ln.startswith("FAIL")) or "FAIL: [c11_tempus_bridge_kotlin] the Kotlin walk ended with exit code %d" % rc)
    else:
        print(lines[-1])
    return 0 if rc == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
