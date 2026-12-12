#!/usr/bin/env python3
"""Checks of tools/run_trust_pq.py that need no program: what it does to an output, and the frames its plain peers send."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_trust_pq as R  # noqa: E402


class RunTrustPq(unittest.TestCase):
    def test_a_fingerprint_is_written_by_its_nodes_name(self):
        ids = {"a": {"fp": "aa" * 64}, "b": {"fp": "bb" * 64}}
        out = R.cleaned("[trust audit] admitted fp=%s call demo:add/2 0\nfp=%s\n" % ("bb" * 64, "aa" * 64), ids)
        self.assertEqual(out, "[trust audit] admitted fp=<fp of b> call demo:add/2 0\nfp=<fp of a>\n")

    def test_the_short_form_of_a_fingerprint_in_a_sessions_telemetry_is_written_by_name_too(self):
        ids = {"b": {"fp": "0123456789abcdef" + "bb" * 56}}
        self.assertEqual(R.cleaned("session.start client_id=fp:0123456789abcdef conn=0\n", ids),
                         "session.start client_id=fp:<start of fp of b> conn=0\n")

    def test_addresses_and_the_root_actors_line_go(self):
        out = R.cleaned("x 0x1234567890ab y\r\n" + R.ROOT_EXIT + "z\n", {})
        self.assertEqual(out, "x 0xADDR y\nz\n")

    def test_the_late_result_line_comes_after_the_lines_it_races_with(self):
        late = "[trust audit] late_result_dropped fp=F x 13\n"
        quar = "[trust audit] quarantined fp=F above suspicion_limit 8\n"
        self.assertEqual(R.cleaned(late + quar, {}), quar + late)

    def test_a_frame_is_a_two_byte_length_and_the_bytes(self):
        self.assertEqual(R.frame(b"abc"), b"\x00\x03abc")
        self.assertEqual(len(R.frame(bytes(64 + 3152))), 2 + 64 + 3152)

    def test_every_pair_names_nodes_of_its_trials_table(self):
        for trial, t in R.TRIALS.items():
            program = dict(t["nodes"])
            for name, server, listed, client, presents, pinned, _done, _cap in t["pairs"]:
                for n in (server, client, presents, pinned) + tuple(listed):
                    self.assertIn(n, program, trial + " " + name)

    def test_a_trial_is_chosen_by_its_leafs_name(self):
        R.choose("n7_trust_mux_pq")
        self.assertEqual(R.PROGRAM["bi"], "dangerous_c_interleave")
        self.assertTrue(R.SETTLE[0])
        R.choose("n6_trust_pq")
        self.assertEqual(R.PROGRAM["an"], "dangerous_s_negative")
        self.assertFalse(R.SETTLE[0])

    def test_a_sessions_wall_clock_values_are_not_kept(self):
        out = R.cleaned("x age_ms=1234 duration_ms=5\n[trust metrics] trust_call_ms_sum 77\n", {})
        self.assertEqual(out, "x age_ms=N duration_ms=N\n[trust metrics] trust_call_ms_sum N\n")

    def test_a_server_is_given_its_handle_its_fingerprint_and_each_listed_peers_fingerprint_and_key(self):
        ids = {n: {"handle": "1", "fp": n + "-fp", "key": n + "-key"} for n in ("a", "b", "n")}
        self.assertEqual(R.server_args(ids, "a", ("b", "n")), ["1", "a-fp", "b-fp", "b-key", "n-fp", "n-key"])


if __name__ == "__main__":
    unittest.main()
