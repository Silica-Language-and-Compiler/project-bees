#!/usr/bin/env python3
"""Tests for bees_gen (B3; development-plan/inter-nodal-modes.md 4.7): the manifest's gen lines (tools/bees_wire_gen.py
parse_dist_line, read by bees_wire_gen and bees_dist_gen alike), what they add to the message list and the atoms, the refusals, and
what tools/bees_config_beam.py generates for them. The bytes on the wire are checked against a stock node by trials/n2_gen.
Run: python3 tools/test_bees_gen.py   (standard library only)"""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bees_dist_gen as D  # noqa: E402
import bees_wire_gen as W  # noqa: E402

TOOL = os.path.join(HERE, "bees_config_beam.py")
HEAD = """node   bees@localhost
peer   stock@localhost 127.0.0.1 47500 listen
"""
GEN = HEAD + """local  counter call (:add, int64) | (:get, int64) -> int64 cast { op: atom, n: int64 }
local  echo call string -> string
local  inbox cast { op: atom, n: int64 }
remote kv @ stock@localhost gen call (:put, atom, int64) | (:get, atom) -> int64 reply kv_answers inflight 4 cast { op: atom, n: int64 }
remote slow @ stock@localhost gen call int64 -> int64 reply slow_answers inflight 2
remote note @ stock@localhost gen cast term
remote outbox @ stock@localhost cast { op: atom, n: int64 }
"""
CONFIG = """[ {mode, beam},
  {node, [{name, "bees@localhost"}]},
  {beam, [{transport, tcp}, {cookie_file, "cookie"}, {listen_address, "127.0.0.1"}, {listen_port, 47500},
          {epmd_port, 4399}, {net_ticktime_s, 8}]} ].
"""


def manifest(text):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "node.wire")
    with open(p, "w") as fh:
        fh.write(text)
    return d, p


def generate(text, beam=None):
    d, p = manifest(text)
    with open(os.path.join(d, "cookie"), "wb") as fh:
        fh.write(b"secret\n")
    os.chmod(os.path.join(d, "cookie"), 0o600)
    with open(os.path.join(d, "bees.config"), "w") as fh:
        fh.write(CONFIG)
    args = [sys.executable, TOOL, "generate", "--config", os.path.join(d, "bees.config"), "-o", os.path.join(d, "out")]
    if beam is not None:
        with open(os.path.join(d, "node.beam"), "w") as fh:
            fh.write(beam)
        args += ["--beam", os.path.join(d, "node.beam")]
    return subprocess.run(args + [p], capture_output=True, text=True), d


class Lines(unittest.TestCase):
    def test_forms(self):
        i = W.parse_dist_line("local counter call (:add, int64) | (:get, int64) -> int64 cast { op: atom, n: int64 }", "t")
        self.assertTrue(i["gen"])
        self.assertEqual([n for n, _ in i["messages"]], ["counter", "counter_call", "counter_reply"])
        i = W.parse_dist_line("local echo call string -> string", "t")
        self.assertEqual([n for n, _ in i["messages"]], ["echo_call", "echo_reply"])
        self.assertIsNone(i["cast"])
        i = W.parse_dist_line("remote kv @ stock@localhost gen call (:get, atom) | (:put, atom, int64) -> int64 reply ans inflight 4", "t")
        self.assertEqual((i["peer"], i["reply_to"], i["inflight"]), ("stock@localhost", "ans", 4))
        i = W.parse_dist_line("remote note @ gen@host gen cast term", "t")
        self.assertEqual((i["peer"], i["gen"], i["messages"]), ("gen@host", True, [("note", ("term",))]))
        i = W.parse_dist_line("remote outbox @ stock@localhost cast { op: atom }", "t")
        self.assertFalse(i["gen"])

    def test_refusals(self):
        for line, pat in [
                ("remote kv @ s@h call int64 -> int64 reply a inflight 2", "a remote call is a gen line"),
                ("remote kv @ s@h gen call int64 -> int64 inflight 2", "expected 'reply'"),
                ("remote kv @ s@h gen call int64 -> int64 reply a", "expected 'inflight'"),
                ("remote kv @ s@h gen call int64 -> int64 reply a inflight 0", "inflight is 1..16"),
                ("remote kv @ s@h gen call int64 -> int64 reply a inflight 17", "inflight is 1..16"),
                ("local x call int64 int64", "expected '->'"),
                ("local x call int64 -> int64 extra", "unexpected 'extra'"),
                ("local x call (:r, ref?(L, normal, rec)) -> int64", "optional reference|region"),
                ("local x", "cannot read")]:
            with self.assertRaisesRegex(W.WireError, pat, msg=line):
                W.parse_dist_line(line, "t")

    def test_messages_and_atoms(self):
        _, p = manifest(GEN)
        names = W.message_names([p])
        for n in ["counter", "counter_call", "counter_reply", "echo_call", "echo_reply", "echo", "kv", "kv_call", "kv_reply",
                  "kv_answers", "slow", "slow_answers", "note", "outbox"] + W.GEN_ATOMS:
            self.assertIn(n, names)
        d = D.parse([p])
        self.assertEqual([r[0] for r in d["remotes"]], ["kv", "slow", "note", "outbox"])
        self.assertEqual([r[0] for r in d["locals"]], ["counter", "echo", "inbox"])

    def test_reply_name_must_be_new(self):
        _, p = manifest(HEAD + "local inbox cast int64\nremote kv @ stock@localhost gen call int64 -> int64 reply inbox inflight 2\n")
        d = D.parse([p])
        with self.assertRaisesRegex(D.DistError, "reply inbox is already a name"):
            D.check(d, W.collect([p], warn=False))

    def test_derived_name_clash(self):
        _, p = manifest(HEAD + "local echo call int64 -> int64\nlocal echo_call cast int64\n")
        with self.assertRaisesRegex(W.WireError, "echo_call is already declared"):
            W.collect([p], warn=False)


class Generated(unittest.TestCase):
    def test_beam_peers(self):
        r, d = generate(GEN)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(d, "out", "beam_peers.silica")) as fh:
            src = fh.read()
        for want in ["fn pend_kv(", "fn fwd_kv(", "fn ans_kv(", "fn pend_slow(", "fn gw_counter(", "fn gw_echo(",
                     "fn proxy_kv(", "fn proxy_note(", "fn proxy_outbox(", "beam_dist@gen_cast_wrap(payload)",
                     "spawn_registered({ pend: q0 }, fwd_kv, bees_atoms@a_kv_call()", "cast(st.q1, (:down, 0)",
                     "bees_atoms@a_kv_answers()", "call_registered(bees_atoms@a_counter_call()"]:
            self.assertIn(want, src)
        # four slots for kv, two for slow; the remote ids are the manifest's order (kv 0, slow 1)
        self.assertIn("n3: int64", src.split("fn g0_free")[1].split("\n")[0])
        self.assertNotIn("n2: int64", src.split("fn g1_free")[1].split("\n")[0])
        self.assertIn("        0 -> true;\n        1 -> true;", src.split("fn gen_proxy")[1])
        self.assertIn("        0 -> true;\n        1 -> true;", src.split("fn has_call")[1])
        with open(os.path.join(d, "out", "beam_peers.atoms")) as fh:
            atoms = fh.read().split()
        for a in W.GEN_ATOMS:
            self.assertIn(a, atoms)

    def test_no_gen_line_no_gen_code(self):
        r, d = generate(HEAD + "remote outbox @ stock@localhost cast int64\nlocal inbox cast int64\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(d, "out", "beam_peers.silica")) as fh:
            src = fh.read()
        self.assertNotIn("pend_", src)
        self.assertFalse(os.path.exists(os.path.join(d, "out", "beam_peers.atoms")))

    def test_a_gen_remote_hands_out_no_pid(self):
        r, _ = generate(GEN.replace("local  inbox", "local  inbox"), beam="pid kv deliver inbox\n")
        self.assertEqual(r.returncode, 1)
        self.assertIn("kv is a gen line", r.stderr)


if __name__ == "__main__":
    unittest.main()
