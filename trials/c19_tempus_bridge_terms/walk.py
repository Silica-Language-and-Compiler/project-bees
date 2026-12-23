#!/usr/bin/env python3
"""C19: a TEMPUS edge calls a bridge with tuples and floats, and the bridge refuses what TRUST does not carry.

    walk.py LEAF_DIR

The nodes (ports are this trial's block in tools/trial_ports.py), each built and run in its own directory under nodes/:
  T  +0  a plain TRUST node. It offers demo:far/1 to the bridge's TRUST identity.
  B  +1  a bridge: the TRUST node as built and a TEMPUS node of role bridge in one program. A test program (its clock
         is the test unit's). It offers demo:scale/1, demo:mid/2 and demo:onward/1 to edges.
The edge is the Python extension's test support (example_tempus_clients/python, imported as bees_tempus_client): one
identity ("other", an edge token), one dialed connection with one request for each step. It advertises +3; nothing
listens there.

Steps, each written to the transcript (walk.sout) as one line and checked here (a failed check fails the trial):
  K1 to K6   calls and a cast whose arguments are tuples and floats: what the edge got, and the bridge's lines for it
             (and node T's, for the call that goes onward). The frames are written by call_frame_terms (the TRUST
             profile of the extension's codec).
  R1 to R5   frames the bridge's node refuses when it walks them, before it looks at their kind: a pid, an improper
             list and a bit string among the arguments, a tuple nested to depth 7 of the frame, an atom the bridge does
             not hold. The TRUST profile's writer refuses the first three (checked here), so those frames are written
             in the TERM profile, and their args bytes are compared with literal bytes below. For each the reason of
             the extension's own model of the node's walk (bees_tempus_codec.structure_reason) must be the bridge's.
  R6 to R11  requests that pass the walk and whose arguments are not of the type the bridge's manifest declares: the
             bridge's table refuses them (check_args), and for onward nothing goes to node T.
What the edge sees of every refusal is the connection closed with no reply (design: no error body). What the bridge
decided is read from its output, one audit line at a time (a step waits for the line that ends the bridge's work on
it), and written beside the step. Nothing of the wall clock is printed. Keys and tokens are TEST ONLY. Every node's
identities are made by provisioning runs in its own directory and are new in every run (the bridge has two: one for
TRUST, one for TEMPUS); a TEMPUS peer id is written <b> and a TRUST fingerprint <t's TRUST fingerprint> in every output.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import bees_tempus_trial as T  # noqa: E402
import trial_ports  # noqa: E402

c = T.c                                    # the test support, under its old name
sys.path.insert(0, os.path.join(ROOT, "example_tempus_clients", "python", "lib"))
import bees_tempus_codec  # noqa: E402

A = c.Atom
NAME = "c19_tempus_bridge_terms"
BASE = trial_ports.TABLE[NAME][0]
B_ADDR, EDGE_ADDR = ("127.0.0.1:%d" % (BASE + k) for k in (1, 3))
SAID = []

# a pid as term_to_binary writes it (NEW_PID_EXT: the node's name, id 1, serial 0, creation 0)
PID = c.Opaque(b"\x58\x77\x0dnonode@nohost" + struct.pack(">III", 1, 0, 0))
# the args of the three frames the TRUST profile's writer refuses, as literal bytes (hex), each one list of one tuple:
#   6c 00000001  68 03  <first element>  46 3ff8000000000000 (1.5)  <third element>  6a
#   pid       58 77 0d "nonode@nohost" 00000001 00000000 00000000                  in the atom's place
#   improper  6c 00000001 61 01 61 02: the list [1 | 2], its tail the integer 2      in the atom's place
#   bits      4d 00000001 03 a0: three bits, 101                                     in the integer's place
ARGS_HEX = {
    "pid": "6c00000001680358770d6e6f6e6f6465406e6f686f7374000000010000000000000000463ff800000000000062fffffffd6a",
    "improper": "6c0000000168036c0000000161016102463ff800000000000062fffffffd6a",
    "bits": "6c00000001680377027074463ff80000000000004d0000000103a06a",
}


def say(text):
    SAID.append(text)


def node_atoms(leaf):
    """the atoms the bridge holds beside a production node's: its node.atoms"""
    out = set()
    with open(os.path.join(leaf, "nodes", "b", "node.atoms")) as f:
        for raw in f:
            line = raw.split("#", 1)[0].strip()
            if line:
                out.add(line)
    return out


def audit(node, event, what=r".*"):
    """the next audit line of that event in the node's output: "event what", without the peer and the connection"""
    m = node.wait(r"^\[tempus audit\] %s peer=\S+ (%s) a\d+$" % (event, what))
    return "%s %s" % (event, m.group(1))


def line(node, pattern):
    return node.wait(pattern).group(0)


def term_frame(rid, f, args):
    """TRUST's call frame written in the TERM profile: the same map as call_frame_terms writes, with arguments the
    TRUST profile's writer refuses"""
    return c.etf_encode({A("t"): A("call"), A("ver"): 1, A("req_id"): rid.encode(), A("m"): A("demo"), A("f"): A(f),
                         A("a"): len(args), A("args"): args, A("opts"): {}}, profile=c.TERM)


class Walk:
    def __init__(self, leaf):
        self.leaf, self.nodes = leaf, {}
        self.peer = T.Peer()
        self.edge = c.fixture_identity(64, "tempus_edge", 1000, 3000, addr=EDGE_ADDR)     # "other"
        self.atoms = bees_tempus_codec.NODE_ATOMS | node_atoms(leaf)

    def start(self):
        net = self.net = T.Net(self.leaf, {n: "nodes/%s/dangerous_%s" % (n, n) for n in ("t", "b")}, trust=("t", "b"), tempus=("b",))
        tt, bt = net.tids["t"], net.tids["b"]
        # T: its identity, and its one whitelist entry, the bridge's TRUST identity (trials/n6_trust_pq/roles/keys.role)
        t = self.nodes["t"] = net.node("t", [tt["handle"], tt["fp"], bt["fp"], bt["key"]])
        t.wait(r"listening on 127\.0\.0\.1")
        # B: the TEMPUS side's values, then the TRUST side's by name (roles/bridge.role)
        b = self.nodes["b"] = net.node("b", net.args("b", net.token("b", "tempus_bridge", 1000, 3000), [net.id("b")])
                                       + ["trust.handle", bt["handle"], "trust.fp", bt["fp"], "t.fp", tt["fp"], "t.key", tt["key"]])
        b.wait(r"^join: no sentinel is configured$")
        T.quiet()

    def close(self):
        for name in ("b", "t"):
            if name in self.nodes:
                self.nodes.pop(name).stop()
        if hasattr(self, "net"):
            self.net.forget()

    def ask(self, body):
        """one dialed connection with one request: the Outcome"""
        return c.dial(B_ADDR, self.net.key("b"), self.edge, self.peer.verifier, body)

    # ---- a request the bridge serves
    def call(self, k, f, args, value, more=()):
        """a call answered with `value`; `more`: patterns of lines the bridge writes between its admission and its end"""
        b = self.nodes["b"]
        out = self.ask(c.call_frame_terms(k, "demo", f, args))
        T.check(out.what == "reply" and out.kind == "result", "%s: wanted a result, got: %s" % (k, out.line()))
        got = c.result_value(out)
        T.check(out.fields.get("req_id") == k.encode() and type(got) is type(value) and got == value,
                "%s: wanted the result %r under req_id %s, got: %s" % (k, value, k, out.line()))
        seen = [audit(b, "bridge_admitted", "call demo:%s/%d" % (f, len(args))), line(b, r"^application: .*$")]
        seen += [line(b, p) for p in more]
        seen.append(audit(b, "bridge_done"))
        return "the edge got the result %s; the bridge: %s" % (c._show(got), " | ".join(seen)), b

    def cast(self, k, f, args, more=()):
        b = self.nodes["b"]
        out = self.ask(c.call_frame_terms(k, "demo", f, args, kind="cast"))
        T.check(out.what == "closed" and out.stage == "reply", "%s: a cast is closed with no reply, got: %s" % (k, out.line()))
        seen = [audit(b, "bridge_admitted", "cast demo:%s/%d" % (f, len(args))), line(b, r"^application: .*$")]
        seen += [line(b, p) for p in more]
        seen.append(audit(b, "bridge_done"))
        return "the edge saw the connection closed, no reply; the bridge: " + " | ".join(seen)

    # ---- a request the bridge refuses
    def refused(self, k, body, by):
        """the edge sees closed and nothing else; the bridge's protocol_error line (by: "walk" the node's walk of the
        frame, "table" the bridge's check of the arguments) and the score it then gives the edge"""
        b = self.nodes["b"]
        out = self.ask(body)
        T.check(out.what == "closed" and out.stage == "reply", "%s: wanted closed with no reply, got: %s" % (k, out.line()))
        what = r"not a request: \S+" if by == "walk" else r"demo:\S+: args refused \S+"
        said = audit(b, "protocol_error", what)
        score = audit(b, "bridge_score", r"raised to \d+ by protocol_error")
        T.quiet()
        return said, "the edge saw the connection closed, no reply; the bridge: %s | %s" % (said, score)

    def walked(self, k, what, body):
        """a frame the node refuses at its walk: the extension's own model of that walk must give the bridge's reason"""
        own = bees_tempus_codec.structure_reason(body, atoms=self.atoms)
        said, text = self.refused(k, body, "walk")
        T.check(said == "protocol_error not a request: " + own,
                "%s: the bridge said %r, the extension's structure_reason says %r" % (k, said, own))
        say("%s %s -> %s" % (k.upper(), what, text))

    def typed(self, k, what, f, args):
        """a request that passes the walk and whose arguments are not of the declared type"""
        body = c.call_frame_terms(k, "demo", f, args)
        own = bees_tempus_codec.structure_reason(body, atoms=self.atoms)
        T.check(own == "", "%s: the frame must pass the node's walk; the extension's structure_reason says %r" % (k, own))
        _said, text = self.refused(k, body, "table")
        say("%s call demo:%s(%s), %s -> %s" % (k.upper(), f, c._show(args), what, text))

    def hostile(self, k, what, name, args):
        """a frame with a term TRUST does not carry: the TRUST profile's writer refuses it, the TERM profile writes it"""
        try:
            c.call_frame_terms(k, "demo", "scale", args)
        except ValueError as why:
            refusal = str(why)
        else:
            raise SystemExit("FAIL: %s: the TRUST profile's writer wrote %r" % (k, args))
        span = c.etf_encode(args, profile=c.TERM)[1:].hex()
        T.check(span == ARGS_HEX[name], "%s: the args bytes are %s, not the literal %s" % (k, span, ARGS_HEX[name]))
        self.walked(k, "%s: args %s, bytes %s (the extension's TRUST writer: %s)" % (what, c._show(args), span, refusal),
                    term_frame(k, "scale", args))

    def run(self):
        b, t = self.nodes["b"], self.nodes["t"]
        say("C19: the Python edge 1fae2ad7 calls bridge B (e4188f0a) with tuples and floats")
        # ---- K: served
        text, _ = self.call("k1", "scale", [(A("pt"), 1.5, -3)], (A("scaled"), -4.5), [r"^\[terms\] scale got .*$"])
        say("K1 call demo:scale([(pt,1.5,-3)]): a tuple of an atom, a float and an integer -> " + text)
        T.quiet()
        text, _ = self.call("k2", "mid", [0.5, 2.25], 1.375)
        say("K2 call demo:mid([0.5,2.25]): two floats -> " + text)
        T.quiet()
        text, _ = self.call("k3", "mid", [-0.75, 0.25], -0.25)
        say("K3 call demo:mid([-0.75,0.25]) -> " + text)
        T.quiet()
        text = self.cast("k4", "scale", [(A("mark"), 0.25, 8)], [r"^\[terms\] scale got .*$"])
        say("K4 cast demo:scale([(mark,0.25,8)]): a cast with a tuple argument -> " + text)
        T.quiet()
        text, _ = self.call("k5", "onward", [(A("pt"), 1.25, 4)], (A("far"), 5.0),
                            [r"^\[trust audit\] pq_established fp=- .* as initiator \d+$"])
        seen = [t.wait(r"^\[trust audit\] admitted fp=\S+ (call demo:far/1) \d+$").group(1), line(t, r"^\[terms\] far got .*$")]
        say("K5 call demo:onward([(pt,1.25,4)]): the bridge's application calls demo:far/1 on node T with the same arguments -> "
            + text + "; node T: admitted " + " | ".join(seen))
        T.quiet()
        # ---- R1 to R5: refused at the node's walk of the frame
        self.hostile("r1", "a pid among the arguments", "pid", [(PID, 1.5, -3)])
        self.hostile("r2", "an improper list among the arguments", "improper", [(c.ImproperList([1], 2), 1.5, -3)])
        self.hostile("r3", "a bit string among the arguments", "bits", [(A("pt"), 1.5, c.BitString(b"\xa0", 3))])
        deep7 = [(((((7,),),),),)]
        self.walked("r4", "call demo:scale(%s): the integer is at depth 7 of the frame (the map 0, args 1, each tuple one more)" % c._show(deep7),
                    c.call_frame_terms("r4", "demo", "scale", deep7))
        self.walked("r5", "call demo:scale([(nope,1.5,-3)]): an atom the bridge does not hold",
                    c.call_frame_terms("r5", "demo", "scale", [(A("nope"), 1.5, -3)]))
        # ---- R6 to R11: refused by the bridge's table, the arguments' declared types
        self.typed("r6", "an integer where the tuple is declared", "scale", [-3])
        self.typed("r7", "a tuple of two elements where three are declared", "scale", [(A("pt"), 1.5)])
        self.typed("r8", "an integer where the float is declared", "scale", [(A("pt"), 2, -3)])
        self.typed("r9", "the integer at depth 6 of the frame passes the walk; a tuple of one element where three are declared", "scale", [((((7,),),),)])
        self.typed("r10", "an integer where a float is declared", "mid", [0.5, 1000])
        self.typed("r11", "an integer where the tuple is declared: nothing goes to node T", "onward", [-3])
        # ---- the edge is still served; its score comes down by one
        text, _ = self.call("k6", "scale", [(A("pt"), -0.5, 6)], (A("scaled"), -3.0), [r"^\[terms\] scale got .*$"])
        say("K6 call demo:scale([(pt,-0.5,6)]) after the refusals -> " + text + " | " + audit(b, "bridge_score", r"lowered to \d+"))
        T.quiet(1.0)
        n = t.text().count("[trust audit] admitted ")
        T.check(n == 1, "node T admitted %d requests; the bridge's application made one TRUST call (K5)" % n)
        say("node T admitted 1 request in all (K5)")


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    walk = Walk(os.path.abspath(argv[1]))
    rc = 0
    try:
        walk.start()
        walk.run()
        say("done")
    except SystemExit as why:
        say(str(why))
        print(str(why).split("\n")[0])
        rc = 1
    finally:
        walk.close()
    with open(os.path.join(walk.leaf, "walk.sout"), "w") as f:
        f.write(walk.net.rename("".join(ln + "\n" for ln in SAID)) if hasattr(walk, "net") else "".join(ln + "\n" for ln in SAID))
        f.write("exit=%d\n" % rc)
    if rc == 0:
        print("[%s] the walk ended: %d lines" % (NAME, len(SAID)))
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
