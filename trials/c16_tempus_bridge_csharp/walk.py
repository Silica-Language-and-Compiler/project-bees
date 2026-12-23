#!/usr/bin/env python3
"""C16: run the walk of the C# extension's client half against real bridge nodes (Bridge.cs beside this file).

    walk.py LEAF_DIR DOTNET BRIDGE_DLL

Before the C# program starts, every node's identities are made by provisioning runs of the node's own program in its
own directory under nodes/ (T: a TRUST identity; each bridge: a TRUST identity and a TEMPUS identity), and the TEST
ONLY producer signs each bridge's token. The identities are new in every run; the key stores are removed at the end.

The C# program holds the scenario and checks every step. This tool does for it what a client cannot do, one request
line (`@...` on the C# program's standard output) at a time, each answered with one line (`ok ...` or `fail ...`):

    @key NAME                 the TEMPUS public key of bridge b1 or b2, as hex digits (a tempus/2 connection is dialed
                              to a key; an application has a bridge's key from its configuration or from a descriptor)
    @token NAME               that bridge's token, as hex digits (for the entry of it that the walk shuffles into a store)
    @start NAME, @stop NAME   start or stop the node process t, b1 or b2 (each in its own directory under nodes/)
    @wait NAME REGEX          wait for a line of that node's output
    @tick NAME STORE          send the bridge (a test program) the test-only tick frame, with the Python test support
                              (the C# extension holds no test frame), and wait for its answer

Every other line of the C# program is its transcript, written to csharp.sout with the program's exit code; a bridge's
peer id is written <b1> or <b2> there, as in the nodes' outputs. Keys and tokens are TEST ONLY.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import bees_tempus_trial as T  # noqa: E402
import trial_ports  # noqa: E402

c = T.c
BASE = trial_ports.TABLE["c16_tempus_bridge_csharp"][0]
ADDR = {"b1": "127.0.0.1:%d" % (BASE + 1), "b2": "127.0.0.1:%d" % (BASE + 2)}
READY = {"t": r"listening on 127\.0\.0\.1", "b1": r"^join: no sentinel is configured$", "b2": r"^join: no sentinel is configured$"}
BRIDGES = ("b1", "b2")


class Tool:
    def __init__(self, leaf):
        self.leaf = leaf
        self.nodes = {}
        self.peer = T.Peer()
        # T is a TRUST node; a bridge has a TRUST identity and a TEMPUS identity
        self.net = T.Net(leaf, {n: "nodes/%s/dangerous_%s" % (n, n) for n in ("t",) + BRIDGES}, trust=("t",) + BRIDGES, tempus=BRIDGES)
        self.tokens = {n: self.net.token(n, "tempus_bridge", 1000, 3000) for n in BRIDGES}
        # every bridge's tempus whitelist: B1, B2 and the C# client's bridge identity (the fixture x4, seed 224)
        x4 = c.fixture_identity(224, "tempus_bridge", 1000, 3000, addr="127.0.0.1:%d" % (BASE + 3))
        self.whitelist = [self.net.id("b1"), self.net.id("b2"), x4.peer_id]
        # the identity that sends the tick: an edge no node has seen; it advertises an address nobody listens on
        self.driver = c.fixture_identity(112, "tempus_edge", 1000, 3000, addr="127.0.0.1:%d" % (BASE + 5))

    def args(self, name):
        tids = self.net.tids
        if name == "t":
            # T: its identity, and its two whitelist entries, the bridges' TRUST identities (roles/t_server.role)
            return [tids["t"]["handle"], tids["t"]["fp"], tids["b1"]["fp"], tids["b1"]["key"], tids["b2"]["fp"], tids["b2"]["key"]]
        # a bridge: the TEMPUS side's values, then its TRUST identity and node T's, the pinned server (roles/bridge.role)
        return self.net.args(name, self.tokens[name], self.whitelist) + \
            ["trust.handle", tids[name]["handle"], "trust.fp", tids[name]["fp"], "t.fp", tids["t"]["fp"], "t.key", tids["t"]["key"]]

    def key(self, name):
        return self.net.ids[name]["key"]

    def token(self, name):
        return self.tokens[name].hex()

    def start(self, name):
        n = self.nodes[name] = self.net.node(name, self.args(name))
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
        out = c.dial(ADDR[name], self.net.key(name), self.driver, self.peer.verifier, c.tick(store), timeout=12.0)
        T.check(out.what == "reply" and out.kind == "done", "a tick to node %s: %s" % (name, out.line()))
        T.quiet()
        return ""

    def do(self, request):
        words = request.split(" ", 2)
        if words[0] not in ("key", "token", "start", "stop", "wait", "tick"):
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
    leaf, dotnet, dll = os.path.abspath(argv[1]), argv[2], argv[3]
    tool = Tool(leaf)
    lines = []
    rc = 1
    try:
        proc = subprocess.Popen([dotnet, dll, str(BASE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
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
    finally:
        tool.close()
    lines = tool.net.rename("".join(ln + "\n" for ln in lines)).splitlines()
    with open(os.path.join(leaf, "csharp.sout"), "w") as f:
        f.write("".join(ln + "\n" for ln in lines))
        f.write("exit=%d\n" % rc)
    if rc != 0:
        print("\n".join(ln for ln in lines if ln.startswith("FAIL")) or "FAIL: [c16_tempus_bridge_csharp] the C# walk ended with exit code %d" % rc)
    else:
        print(lines[-1])
    return 0 if rc == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
