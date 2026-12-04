#!/usr/bin/env python3
"""C20: tempus nodes serve call and cast from tempus nodes (design 17.8; milestone T9; rulings OQ-26 and NQ-24 to NQ-29).

    walk.py LEAF_DIR

The nodes (ports are this trial's block in tools/trial_ports.py), each built and run in its own directory under nodes/,
every one a test program (its clock is the test unit's, 1500):
  S  +0  a sentinel. It serves no call.
  B  +1  a tempus node that serves calls (tempus_node_serve): demo:scale/1 and demo:note/1 for tempus nodes; demo:secret/1
         is in its MFA table and not in its spec. term_depth_max 12.
  A  +2  a tempus node that serves calls and makes them: its application answers demo:relay/1 with a call of demo:scale/1,
         and demo:pass/1 with a cast of demo:note/1, to a tempus node it takes from a sample of its own tempus store
         (tempus_node_call). term_depth_max 12.
  N  +3  a tempus node started without a call table. term_depth_max 6 (no such key in its configuration).
The driver is the Python extension's test support (example_tempus_clients/python, imported as bees_tempus_client): one
dialed connection with one request for each step, as identity "other" with an edge token (P, a tempus node on the
wire; it advertises +4, nothing listens there), as "x4" with a bridge token and as "x3" with a sentinel token (both
whitelisted at B; they advertise +5).

Steps, each written to the transcript (walk.sout) as one line and checked here (a failed check fails the trial):
  G1        P shuffles node B's entry into node A's tempus store, and a sample shows it there.
  K1 to K4  served: a call with a tuple and float argument and a cast, from node A's application to node B (K1, K2: P
            asks A, A's node calls B) and from P to B directly (K3, K4).
  P1 to P4  B refuses, as a bridge does: the forbidden guard, the spec, a function not in the program, argument types.
  N1 to N3  a node that serves no call: N (a call, a cast) and S (a call): permission_denied with the m:f/arity text.
  X1, X2    a peer admitted as a bridge and one admitted as a sentinel call B: the spec refuses them (NQ-26).
  D1 to D5  the nesting limit (NQ-28): a call nested to depth 7 and to depth 12 passes B's walk (the table's type check
            then refuses the arguments); depth 13 does not; a sample nested to depth 7 is refused by B (a tempus/1
            frame keeps 6); a call nested to depth 7 is refused by N (its limit is 6).
  L1 to L3  node B is stopped. A's call finds it gone: closed, and B's entry is removed from A's tempus store (NQ-24);
            a sample of A's tempus store no longer shows it; the next relay finds no tempus node.
  W1 to W3  the callee is checked before the request is sent (the design "check the callee before sending" of
            2026-12-04). P shuffles into A's tempus store node B's descriptor with node N's address: a stale descriptor,
            whose address another tempus node now serves. A's call dials that address, node N is admitted, and it is
            not the callee: A's node closes with the request not sent, writes one line that names both ids and the
            usual removal line, removes the callee from its tempus store and tells its application closed. Node N is handed no request (it would
            write permission_denied for a call: it writes none). A sample of A's tempus store no longer shows it.
What the driver sees of every refusal is the connection closed with no reply (no error body). What a node decided is
read from its output, one line at a time, and written beside the step. Nothing of the wall clock is printed. Keys,
certificates and tokens are TEST ONLY.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import bees_tempus_trial as T  # noqa: E402
import trial_ports  # noqa: E402

c = T.c                                    # the test support, under its old name
A = c.Atom
NAME = "c20_tempus_calls"
BASE = trial_ports.TABLE[NAME][0]
S_ADDR, B_ADDR, A_ADDR, N_ADDR, P_ADDR, X_ADDR = ("127.0.0.1:%d" % (BASE + k) for k in range(6))
SAID = []
CLOSED = "the peer saw the connection closed, no reply"


def say(text):
    SAID.append(text)


def audit(node, event, what=r".*"):
    """the next audit line of that event in the node's output: "event what", without the peer and the connection"""
    m = node.wait(r"^\[tempus audit\] %s peer=\S+ (%s) a\d+$" % (event, what))
    return "%s %s" % (event, m.group(1))


def line(node, pattern):
    return node.wait(pattern).group(0)


def nest(value, tuples):
    """value inside that many one-element tuples"""
    for _ in range(tuples):
        value = (value,)
    return value


class Walk:
    def __init__(self, leaf):
        self.leaf, self.nodes = leaf, {}
        self.peer = T.Peer()
        self.p = c.fixture_identity(64, "tempus_edge", 1000, 3000, addr=P_ADDR)            # "other"
        self.x = self.listed(224, "tempus_bridge", "x4")
        self.z = self.listed(208, "tempus_sentinel", "x3")
        self.b_entry = c.fixture_identity(32, "tempus_edge", 1000, 3000, addr=B_ADDR).entry(0)   # node B ("node")
        # node B's descriptor with node N's address: its id, key and token are node B's (an address is no part of a token)
        self.b_moved = c.fixture_identity(32, "tempus_edge", 1000, 3000, addr=N_ADDR).entry(0)

    @staticmethod
    def listed(first, typ, certname):
        """an identity whose certificate node B's tempus whitelist holds"""
        i = c.fixture_identity(first, typ, 1000, 3000, addr=X_ADDR)
        return c.Identity(i.seed, i.token, X_ADDR, cert_pem=T.cert(certname))

    def start(self):
        for name in ("s", "b", "a", "n"):
            node = self.nodes[name] = T.Node(os.path.join(self.leaf, "nodes", name), "dangerous_" + name)
            node.wait(r"^join: no sentinel is configured$")
        T.quiet()

    def close(self):
        for name in ("a", "b", "n", "s"):
            if name in self.nodes:
                self.nodes.pop(name).stop()

    def ask(self, addr, body, who=None):
        return c.dial(addr, who or self.p, self.peer.verifier, body)

    def result(self, k, addr, body, value):
        out = self.ask(addr, body)
        T.check(out.what == "reply" and out.kind == "result", "%s: wanted a result, got: %s" % (k, out.line()))
        got = c.result_value(out)
        T.check(out.fields.get("req_id") == k.encode() and type(got) is type(value) and got == value,
                "%s: wanted the result %r under req_id %s, got: %s" % (k, value, k, out.line()))
        return "the peer got the result %s" % c._show(got)

    def closed(self, k, addr, body, who=None):
        out = self.ask(addr, body, who)
        T.check(out.what == "closed" and out.stage == "reply", "%s: wanted closed with no reply, got: %s" % (k, out.line()))
        return CLOSED

    def refused(self, k, name, addr, body, event, what, who=None, scored=True):
        """a request a node refuses: the peer sees closed; the node's line, and the score line of a node that keeps one"""
        node = self.nodes[name]
        text = self.closed(k, addr, body, who)
        seen = [audit(node, event, what)]
        if scored:
            seen.append(audit(node, "bridge_score", r"raised to \d+ by %s" % event))
        T.quiet()
        return "%s; node %s: %s" % (text, name.upper(), " | ".join(seen))

    def run(self):
        a, b = self.nodes["a"], self.nodes["b"]
        say("C20: calls between tempus nodes; the driver is admitted as a tempus node (P), a bridge (X) and a sentinel (Z)")
        # ---- G1: node A learns node B
        out = self.ask(A_ADDR, c.shuffle("tempus_edge", [self.b_entry]))
        T.check(out.what == "reply" and out.kind == "shuffle_reply", "g1: wanted a shuffle_reply, got: %s" % out.line())
        T.quiet()
        smp = self.ask(A_ADDR, c.sample("tempus_edge", 2))
        T.check(smp.what == "reply" and smp.kind == "sample_reply", "g1: wanted a sample_reply, got: %s" % smp.line())
        addrs = [e[1][A("addr")].decode() for e in smp.fields["entries"]]
        T.check(addrs == [B_ADDR], "g1: node A's tempus store holds %r, not node B alone" % addrs)
        say("G1 P shuffles node B's entry into node A's tempus store -> a sample of it gives %s" % ", ".join(addrs))
        T.quiet()
        # ---- K: served
        text = self.result("k1", A_ADDR, c.call_frame_terms("k1", "demo", "relay", [(A("pt"), 1.5, 3)]), (A("scaled"), 4.5))
        seen_a = [audit(a, "bridge_admitted", r"call demo:relay/1"), line(a, r"^application: demo:relay/1: .*$"),
                  line(a, r"^application: the sample gave .*$")]
        line(a, r"^call: to \S+ at \S+ d\d+$")
        seen_b = [audit(b, "bridge_admitted", r"call demo:scale/1"), line(b, r"^\[calls\] scale got .*$"), audit(b, "bridge_done")]
        line(a, r"^call: \S+ answered d\d+$")
        seen_a += ["the node's call to B answered", audit(a, "bridge_done")]
        say("K1 call demo:relay([(pt,1.5,3)]) at node A, whose application has its node call demo:scale/1 at the tempus node "
            "a sample of its tempus store gave -> %s; node A: %s; node B: %s" % (text, " | ".join(seen_a), " | ".join(seen_b)))
        T.quiet()
        text = self.closed("k2", A_ADDR, c.call_frame_terms("k2", "demo", "pass", [7], kind="cast"))
        seen_a = [audit(a, "bridge_admitted", r"cast demo:pass/1"), line(a, r"^application: demo:pass/1: .*$")]
        line(a, r"^call: to \S+ at \S+ d\d+$")
        seen_b = [audit(b, "bridge_admitted", r"cast demo:note/1"), line(b, r"^\[calls\] note got .*$"), audit(b, "bridge_done")]
        m = a.wait(r"^call: \S+ closed, (\S+) d\d+$")
        seen_a += ["the node's cast to B: closed, " + m.group(1), line(a, r"^application: the cast ended.*$"), audit(a, "bridge_done")]
        say("K2 cast demo:pass([7]) at node A, whose application has its node cast demo:note/1 at node B -> %s; node A: %s; node B: %s"
            % (text, " | ".join(seen_a), " | ".join(seen_b)))
        T.quiet()
        text = self.result("k3", B_ADDR, c.call_frame_terms("k3", "demo", "scale", [(A("pt"), 0.5, -4)]), (A("scaled"), -2.0))
        seen_b = [audit(b, "bridge_admitted", r"call demo:scale/1"), line(b, r"^\[calls\] scale got .*$"), audit(b, "bridge_done")]
        say("K3 call demo:scale([(pt,0.5,-4)]) at node B -> %s; node B: %s" % (text, " | ".join(seen_b)))
        T.quiet()
        text = self.closed("k4", B_ADDR, c.call_frame_terms("k4", "demo", "note", [9], kind="cast"))
        seen_b = [audit(b, "bridge_admitted", r"cast demo:note/1"), line(b, r"^\[calls\] note got .*$"), audit(b, "bridge_done")]
        say("K4 cast demo:note([9]) at node B -> %s; node B: %s" % (text, " | ".join(seen_b)))
        T.quiet()
        # ---- P: node B refuses as a bridge does
        say("P1 call erlang:apply() at node B: the forbidden guard -> "
            + self.refused("p1", "b", B_ADDR, c.call_frame("p1", "erlang", "apply", []), "forbidden_mfa", r"erlang:apply/0"))
        say("P2 call demo:secret([1]) at node B: in its MFA table, not in its spec for tempus_edge -> "
            + self.refused("p2", "b", B_ADDR, c.call_frame("p2", "demo", "secret", [1]), "permission_denied", r"demo:secret/1"))
        say("P3 call demo:gone([1]) at node B: in its spec, not in the program -> "
            + self.refused("p3", "b", B_ADDR, c.call_frame("p3", "demo", "gone", [1]), "permission_denied", r"demo:gone/1 is not in the program"))
        say("P4 call demo:scale([3]) at node B: an integer where the tuple is declared -> "
            + self.refused("p4", "b", B_ADDR, c.call_frame_terms("p4", "demo", "scale", [3]), "protocol_error", r"demo:\S+: args refused \S+"))
        # ---- N: a node that serves no call (ruling NQ-25), and a sentinel (ruling NQ-27)
        say("N1 call erlang:ok([1]) at node N, a tempus node started without a call table -> "
            + self.refused("n1", "n", N_ADDR, c.call_frame("n1", "erlang", "ok", [1]), "permission_denied", r"erlang:ok/1", scored=False))
        say("N2 cast erlang:ok([1]) at node N -> "
            + self.refused("n2", "n", N_ADDR, c.call_frame("n2", "erlang", "ok", [1], kind="cast"), "permission_denied", r"erlang:ok/1", scored=False))
        say("N3 call erlang:ok([1]) at node S, a sentinel -> "
            + self.refused("n3", "s", S_ADDR, c.call_frame("n3", "erlang", "ok", [1]), "permission_denied", r"erlang:ok/1", scored=False))
        # ---- X: only a tempus node calls a tempus node (ruling NQ-26)
        scale = [(A("pt"), 1.5, 3)]
        say("X1 call demo:scale([(pt,1.5,3)]) at node B by a peer admitted as a bridge -> "
            + self.refused("x1", "b", B_ADDR, c.call_frame_terms("x1", "demo", "scale", scale), "permission_denied", r"demo:scale/1", who=self.x))
        say("X2 the same call by a peer admitted as a sentinel -> "
            + self.refused("x2", "b", B_ADDR, c.call_frame_terms("x2", "demo", "scale", scale), "permission_denied", r"demo:scale/1", who=self.z))
        # ---- D: the nesting limit (ruling NQ-28). Depth as the node's walk counts it: the frame's map 0, args 1, an
        # argument 2, each tuple one more for its element
        say("D1 call demo:scale at node B (term_depth_max 12), the integer at depth 7 of the frame: it passes the walk; "
            "a tuple of one element where three are declared -> "
            + self.refused("d1", "b", B_ADDR, c.call_frame_terms("d1", "demo", "scale", [nest(7, 5)]), "protocol_error", r"demo:\S+: args refused \S+"))
        say("D2 the integer at depth 12: it passes the walk -> "
            + self.refused("d2", "b", B_ADDR, c.call_frame_terms("d2", "demo", "scale", [nest(7, 10)]), "protocol_error", r"demo:\S+: args refused \S+"))
        say("D3 the integer at depth 13: beyond term_depth_max -> "
            + self.refused("d3", "b", B_ADDR, c.call_frame_terms("d3", "demo", "scale", [nest(7, 11)]), "protocol_error", r"not a request: \S+"))
        deep_sample = c.etf_encode({A("t"): A("sample"), A("store"): A("tempus_edge"), A("n"): nest(2, 6)}, profile=c.TERM)
        say("D4 a sample whose n is an integer at depth 7 of the frame, at node B: a frame of tempus/1 keeps the limit 6 -> "
            + self.refused("d4", "b", B_ADDR, deep_sample, "protocol_error", r"not a request: \S+"))
        say("D5 call erlang:ok at node N (term_depth_max 6), the integer at depth 7 -> "
            + self.refused("d5", "n", N_ADDR, c.call_frame_terms("d5", "erlang", "ok", [nest(7, 5)]), "protocol_error", r"not a request: \S+", scored=False))
        # ---- L: the callee is lost (ruling NQ-24)
        self.nodes.pop("b").stop()
        T.quiet()
        text = self.closed("l1", A_ADDR, c.call_frame_terms("l1", "demo", "relay", [(A("pt"), 1.5, 3)]))
        seen_a = [audit(a, "bridge_admitted", r"call demo:relay/1")]
        line(a, r"^call: to \S+ at \S+ d\d+$")
        m = a.wait(r"^call: \S+ closed, (\S+) d\d+$")
        line(a, r"^call: \S+ is removed from the tempus_edge store$")
        seen_a += ["the node's call to B: closed, " + m.group(1), "B is removed from the tempus_edge store",
                   line(a, r"^application: closed: .*$"), audit(a, "user_code_error")]
        say("L1 node B is stopped; call demo:relay([(pt,1.5,3)]) at node A -> %s; node A: %s" % (text, " | ".join(seen_a)))
        T.quiet()
        smp = self.ask(A_ADDR, c.sample("tempus_edge", 2))
        T.check(smp.what in ("reply", "closed"), "l2: a sample of node A's tempus store: %s" % smp.line())
        addrs = [e[1][A("addr")].decode() for e in smp.fields["entries"]] if smp.what == "reply" else []
        T.check(B_ADDR not in addrs, "l2: node B is still in node A's tempus store: %r" % addrs)
        say("L2 a sample of node A's tempus store -> %s: node B is not in it" % ("no entry" if not addrs else ", ".join(addrs)))
        T.quiet()
        text = self.closed("l3", A_ADDR, c.call_frame_terms("l3", "demo", "relay", [(A("pt"), 1.5, 3)]))
        seen_a = [audit(a, "bridge_admitted", r"call demo:relay/1"),
                  line(a, r"^application: the (tempus store holds no tempus node|node's tempus store gave no sample): closed$"),
                  audit(a, "user_code_error")]
        say("L3 call demo:relay again at node A: nothing is repeated, and its tempus store holds no tempus node -> %s; node A: %s"
            % (text, " | ".join(seen_a)))
        T.quiet(1.0)
        # ---- W: the callee is checked before the request is sent. Node B is stopped and out of A's tempus store; node N
        # listens at its own address under its own identity.
        n = self.nodes["n"]
        out = self.ask(A_ADDR, c.shuffle("tempus_edge", [self.b_moved]))
        T.check(out.what == "reply" and out.kind == "shuffle_reply", "w1: wanted a shuffle_reply, got: %s" % out.line())
        T.quiet()
        smp = self.ask(A_ADDR, c.sample("tempus_edge", 2))
        T.check(smp.what == "reply" and smp.kind == "sample_reply", "w1: wanted a sample_reply, got: %s" % smp.line())
        addrs = [e[1][A("addr")].decode() for e in smp.fields["entries"]]
        T.check(addrs == [N_ADDR], "w1: node A's tempus store holds %r, not node B's descriptor at node N's address alone" % addrs)
        say("W1 P shuffles into node A's tempus store node B's descriptor with node N's address -> a sample of it gives %s"
            % ", ".join(addrs))
        T.quiet()
        before = len(n.text())
        text = self.closed("w2", A_ADDR, c.call_frame_terms("w2", "demo", "relay", [(A("pt"), 1.5, 3)]))
        seen_a = [audit(a, "bridge_admitted", r"call demo:relay/1")]
        m = a.wait(r"^call: to (\S+) at (\S+) d\d+$")
        callee, where = m.group(1), m.group(2)
        m = a.wait(r"^call: to (\S+) at (\S+) d\d+: not the expected peer \(answered by (\S+)\)$")
        T.check(m.group(1) == callee and m.group(2) == where == N_ADDR and m.group(3) != callee,
                "w2: node A's line does not name the callee, node N's address and another peer: %s" % m.group(0))
        line(a, r"^call: %s is removed from the tempus_edge store$" % callee)
        seen_a += ["the node's call to B at node N's address: not the expected peer, answered by another peer",
                   "B is removed from the tempus_edge store",
                   line(a, r"^application: closed: .*$"), audit(a, "user_code_error")]
        T.quiet(1.0)
        got_n = n.text()[before:]
        T.check("permission_denied" not in got_n and "protocol_error" not in got_n and "bridge_" not in got_n,
                "w2: node N was handed a request:\n%s" % got_n)
        say("W2 call demo:relay([(pt,1.5,3)]) at node A, whose tempus store names node B at the address node N serves -> %s; "
            "node A: %s; node N: admitted the caller and was handed no request" % (text, " | ".join(seen_a)))
        smp = self.ask(A_ADDR, c.sample("tempus_edge", 2))
        T.check(smp.what in ("reply", "closed"), "w3: a sample of node A's tempus store: %s" % smp.line())
        addrs = [e[1][A("addr")].decode() for e in smp.fields["entries"]] if smp.what == "reply" else []
        T.check(N_ADDR not in addrs and B_ADDR not in addrs, "w3: the callee is still in node A's tempus store: %r" % addrs)
        say("W3 a sample of node A's tempus store -> %s: the callee was removed" % ("no entry" if not addrs else ", ".join(addrs)))
        T.quiet(1.0)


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
        f.write("".join(ln + "\n" for ln in SAID))
        f.write("exit=%d\n" % rc)
    if rc == 0:
        print("[%s] the walk ended: %d lines" % (NAME, len(SAID)))
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
