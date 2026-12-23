#!/usr/bin/env python3
"""Tests of TEMPUS admission (T4, development-plan/tempus-design.md section 4; tempus/2: semp-pqnoise.md 14.12).

trials/t4_tempus_admission runs the Silica admission rules and PQC_encrypt's hasher and signer (SHA-512, ML-DSA-87) over
cases made by tools/bees_tempus_fixtures.py, and prints one line per case. This test:
  - requires, for every case, the verdict the Python client's own checks give for the same kind of bytes
    (bees_tempus_fixtures.cases(), computed with example_tempus_clients/python/bees_tempus_client.py and the
    `cryptography` package, which uses OpenSSL: another implementation than the node's);
  - checks the cases themselves (each refusal case differs from the good one in the one thing its name says).
A token is new bytes in every run (ML-DSA signs with fresh randomness), so what is compared is the verdicts.
It reads every recorded golden (dangerous_admit.<platform>.scout) and the last run's output when there is one.

    python3 tools/test_bees_tempus_admission.py
"""
import glob
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "example_tempus_clients", "python"))  # the example Python client
import bees_tempus_client as c  # noqa: E402
import bees_tempus_fixtures as fx  # noqa: E402

LEAF = os.path.join(ROOT, "trials", "t4_tempus_admission")


def expected_lines():
    out = []
    for case in fx.cases():
        out.append("%s: %s" % (case["name"], "admitted" if case["expect"] == "" else "refused: " + case["expect"]))
    return out + ["done", "exit=0"]


def read_lines(path):
    with open(path) as f:
        return [line.rstrip("\n") for line in f if line.strip() != ""]


class Admission(unittest.TestCase):
    def test_the_program_is_told_every_case(self):
        cs = fx.cases()
        args = fx.arguments(cs)
        self.assertEqual(len(args), 2 + 5 * len(cs))
        self.assertEqual(bytes.fromhex(args[0]), fx.PRODUCER_PUB)
        self.assertEqual(len(fx.PRODUCER_PUB), 2592)
        for k, case in enumerate(cs):
            self.assertEqual(args[2 + 5 * k], case["name"])
            self.assertEqual(bytes.fromhex(args[2 + 5 * k + 4]), case["token"])
        # no argument is longer than Linux allows one argument to be (131072 bytes)
        self.assertLess(max(len(a) for a in args), 131072)

    def test_goldens_match_the_python_verdicts(self):
        goldens = sorted(glob.glob(os.path.join(LEAF, "dangerous_admit.*.scout")))
        self.assertTrue(goldens, "no golden recorded in trials/t4_tempus_admission")
        for g in goldens:
            self.assertEqual(read_lines(g), expected_lines(), g)

    def test_last_run_matches_the_python_verdicts(self):
        sout = os.path.join(LEAF, "dangerous_admit.sout")
        if not os.path.exists(sout):
            self.skipTest("the trial has not been run in this tree")
        self.assertEqual(read_lines(sout), expected_lines())

    def test_every_refusal_reason_is_covered(self):
        reasons = {case["expect"] for case in fx.cases()}
        for want in ("", "key_rotated", "the token has expired", "the token is not valid yet", "sub is not the peer's key",
                     "typ is not the store's type", "id is not the SHA-512 of pub", "the signature does not verify", "truncated"):
            self.assertIn(want, reasons)

    def test_the_good_token_by_the_python_client(self):
        good = fx.cases()[0]
        fields = c.verify_token(good["token"], fx.PRODUCER.public_key(), fx.KID, fx.NOW, fx.SKEW)
        self.assertEqual(fields["sub"], fx.NODE_PUB)
        self.assertEqual(good["id"], c.peer_id(fx.NODE_PUB))
        # the kid is judged before the time: an expired token under another key is answered key_rotated
        both = [x for x in fx.cases() if x["name"] == "under another kid and expired too"][0]
        self.assertEqual(both["expect"], "key_rotated")
        with self.assertRaisesRegex(c.Refused, "key_rotated"):
            c.verify_token(both["token"], fx.PRODUCER.public_key(), fx.KID, fx.NOW, fx.SKEW)

    def test_the_context_cases_differ_only_in_the_context(self):
        by = {x["name"]: x for x in fx.cases()}
        for name, context in (("signed by the producer without the context", None),
                              ("signed by the producer with another context", b"tempus/1 token")):
            token = by[name]["token"]
            sig, payload = token[:4627], token[4627:]
            fx.PRODUCER.public_key().verify(sig, payload, context)       # the producer's own signature, and good
            self.assertEqual(by[name]["expect"], "the signature does not verify")


if __name__ == "__main__":
    unittest.main()
