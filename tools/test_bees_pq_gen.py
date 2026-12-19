#!/usr/bin/env python3
"""Tests of tools/bees_pq_gen.py: the shorthands are written out, a mistake in one is refused, and the committed sources
are what their .silica.in files give."""
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bees_pq_gen  # noqa: E402


class BeesPqGen(unittest.TestCase):
    def test_types_are_written_out(self):
        out = bees_pq_gen.expand("fn f(msg: §M, st: §S) -> §R { x }")
        self.assertNotIn("§", out)
        self.assertIn("(:pq, atom, atom, string, int64, int64)", out)
        self.assertIn("hs_ms: uint64, tk: int64, wl: actor_ref,", out)
        self.assertIn("au: boolean, hheld: boolean, held: string }", out)
        self.assertIn("key_id: int64 }", out)

    def test_a_longer_shorthand_is_not_read_as_a_shorter_one(self):
        self.assertIn("(:peer, actor_ref)", bees_pq_gen.expand("§RM"))
        self.assertNotIn("key_id", bees_pq_gen.expand("§RM §RS"))

    def test_the_state_is_rebuilt_with_the_named_fields_replaced(self):
        out = bees_pq_gen.expand("§ST(phase: 3, hs: f(a, b))")
        self.assertIn("phase: 3,", out)
        self.assertIn("hs: f(a, b),", out)
        self.assertIn("owner: st.owner,", out)
        self.assertEqual(out.count(":"), len(bees_pq_gen.FIELDS))

    def test_a_nested_state_inside_a_state_is_written_out(self):
        out = bees_pq_gen.expand("g(§ST(pend: after(§ST(slot: 1).pend)))")
        self.assertNotIn("§", out)
        self.assertNotIn("T(", out)
        self.assertIn("pend: after({ owner: st.owner,", out)
        self.assertIn("slot: 1,", out)

    def test_the_carrier_reference_type_is_the_one_given(self):
        self.assertIn("car: dangerous_actor_ref,", bees_pq_gen.expand("§S", car="dangerous_actor_ref"))
        self.assertIn("car: actor_ref,", bees_pq_gen.expand("§S", car="actor_ref"))
        self.assertEqual(bees_pq_gen.expand("x: §CAR", car="actor_ref"), "x: actor_ref")

    def test_a_new_state_has_what_is_given_and_a_links_beginning_for_the_rest(self):
        out = bees_pq_gen.expand("§NEW(owner: o, car: c, keeper: k, role: 2, id: i, peer: p, fp: f, hs_ms: t)")
        self.assertIn("owner: o,", out)
        self.assertIn("phase: 0,", out)
        self.assertIn("slot: 0 - 1,", out)
        self.assertIn('pend: "",', out)
        self.assertNotIn("st.", out)
        with self.assertRaises(ValueError):  # a field every new link must be given
            bees_pq_gen.expand("§NEW(owner: o, car: c, keeper: k, role: 2, id: i, peer: p, fp: f)")

    def test_a_files_own_shorthand_is_written_out_and_its_line_left_out(self):
        out = bees_pq_gen.expand("//§ XM = (:go, int64) | :stop\n//§ X = int64\nfn f(m: §XM, n: §X) -> §X { n }\n")
        self.assertEqual(out, "fn f(m: (:go, int64) | :stop, n: int64) -> int64 { n }\n")

    def test_an_unknown_field_or_shorthand_is_refused(self):
        with self.assertRaises(ValueError):
            bees_pq_gen.expand("§ST(colour: 1)")
        with self.assertRaises(ValueError):
            bees_pq_gen.expand("§ZZ")
        with self.assertRaises(ValueError):
            bees_pq_gen.expand("§ST(phase: 1")

    def test_a_link_form_changes_the_links_reference_and_the_carrier_modules_name_only(self):
        src = ("use carrier;\nfn f(c: dangerous_actor_ref, st: { c: dangerous_actor_ref, edge: dangerous_actor_ref }) -> int64 "
               "{ carrier@mtu((:tcp)) + dangerous_tcp_carrier@x() }\n")
        out = bees_pq_gen.link_form("\n" + src, "x.silica", True)
        self.assertIn("fn f(c: actor_ref, st: { c: actor_ref, edge: dangerous_actor_ref })", out)
        self.assertIn("\nuse Carrier;\n", out)
        self.assertIn("Carrier@mtu((:tcp)) + dangerous_tcp_carrier@x()", out)
        self.assertTrue(out.startswith("// THIS FILE IS GENERATED from x.silica"))
        kept = bees_pq_gen.link_form("\n" + src, "x.silica", False)
        self.assertIn("fn f(c: dangerous_actor_ref,", kept)
        self.assertIn("\nuse Carrier;\n", kept)

    def test_the_committed_sources_are_in_step(self):
        r = subprocess.run([sys.executable, os.path.join(HERE, "bees_pq_gen.py"), "--check"], stdout=subprocess.PIPE)
        self.assertEqual(r.returncode, 0, r.stdout.decode())


if __name__ == "__main__":
    unittest.main()
