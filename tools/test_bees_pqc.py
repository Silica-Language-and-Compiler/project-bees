#!/usr/bin/env python3
"""Tests of tools/bees_pqc.py on a small git repository made for the test: nothing is fetched and no Silica is compiled."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bees_pqc  # noqa: E402

# A stand-in for PQC_encrypt's tools/package.py: one file for each actor asked for, and the list of them.
PACKAGER = '''import argparse, os
ap = argparse.ArgumentParser()
ap.add_argument("--target"); ap.add_argument("--actors"); ap.add_argument("--out")
a = ap.parse_args()
os.makedirs(a.out)
names = a.actors.split(",")
for n in names:
    open(os.path.join(a.out, n + ".silica"), "w").write("// " + n + " " + open("lib.txt").read())
open(os.path.join(a.out, "silica.config.lines"), "w").write("".join(n + ".silica\\n" for n in names))
'''


def run(cwd, *args):
    subprocess.run(list(args), cwd=cwd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


class BeesPqc(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = os.path.join(self.tmp, "PQC_encrypt")
        self.root = os.path.join(self.tmp, "bees")
        os.makedirs(os.path.join(self.repo, "tools"))
        os.makedirs(os.path.join(self.root, "tools"))
        open(os.path.join(self.repo, "tools", "package.py"), "w").write(PACKAGER)
        open(os.path.join(self.repo, "lib.txt"), "w").write("one")
        run(self.repo, "git", "init", "--quiet")
        run(self.repo, "git", "add", ".")
        run(self.repo, "git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "--quiet", "-m", "one")
        self.commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, stdout=subprocess.PIPE,
                                     check=True).stdout.decode().strip()
        self.pin(self.commit)
        self.out = os.path.join(self.root, "build", "pkg")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def pin(self, commit, actors="session,signer", digest="unrecorded"):
        with open(os.path.join(self.root, bees_pqc.PIN), "w") as f:
            f.write("# test\nrepository https://example.invalid/PQC_encrypt\ncommit %s\nactors %s\npackage-sha256 %s\n"
                    % (commit, actors, digest))

    def test_check_passes_and_notes_the_missing_digest(self):
        problems, notes = bees_pqc.check(self.root, self.repo)
        self.assertEqual(problems, [])
        self.assertTrue(any("no package digest" in n for n in notes))

    def test_a_commit_the_checkout_lacks_is_a_problem(self):
        self.pin("0" * 40)
        problems, _ = bees_pqc.check(self.root, self.repo)
        self.assertTrue(any("does not hold the pinned commit" in p for p in problems))

    def test_a_malformed_pin_is_a_problem(self):
        self.pin("abc")
        problems, _ = bees_pqc.check(self.root, self.repo)
        self.assertTrue(any("40-digit" in p for p in problems))

    def test_package_refuses_without_a_recorded_digest_then_records_and_passes(self):
        problems, _ = bees_pqc.package(self.out, self.root, self.repo)
        self.assertTrue(any("records no package digest" in p for p in problems))
        self.assertFalse(os.path.exists(self.out))
        problems, _ = bees_pqc.package(self.out, self.root, self.repo, record=True)
        self.assertEqual(problems, [])
        self.assertRegex(bees_pqc.read_pin(self.root)["package-sha256"], "^[0-9a-f]{64}$")
        self.assertEqual(sorted(os.listdir(self.out)),
                         [bees_pqc.MANIFEST, "session.silica", "signer.silica", "silica.config.lines"])
        problems, _ = bees_pqc.package(self.out, self.root, self.repo)
        self.assertEqual(problems, [])
        manifest = open(os.path.join(self.out, bees_pqc.MANIFEST)).read()
        self.assertIn("commit " + self.commit, manifest)
        self.assertIn("session.silica", manifest)

    def test_uncommitted_work_in_the_checkout_does_not_reach_the_package(self):
        bees_pqc.package(self.out, self.root, self.repo, record=True)
        open(os.path.join(self.repo, "lib.txt"), "w").write("uncommitted")
        problems, _ = bees_pqc.package(self.out, self.root, self.repo)
        self.assertEqual(problems, [])
        self.assertIn("one", open(os.path.join(self.out, "session.silica")).read())
        self.assertEqual(open(os.path.join(self.repo, "lib.txt")).read(), "uncommitted")

    def test_other_actors_or_another_commit_without_record_is_a_problem(self):
        bees_pqc.package(self.out, self.root, self.repo, record=True)
        digest = bees_pqc.read_pin(self.root)["package-sha256"]
        self.pin(self.commit, actors="session", digest=digest)
        problems, _ = bees_pqc.package(self.out, self.root, self.repo)
        self.assertTrue(any("digest is" in p for p in problems))
        open(os.path.join(self.repo, "lib.txt"), "w").write("two")
        run(self.repo, "git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "--quiet", "-am", "two")
        second = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, stdout=subprocess.PIPE,
                                check=True).stdout.decode().strip()
        self.pin(second, digest=digest)
        problems, _ = bees_pqc.package(self.out, self.root, self.repo)
        self.assertTrue(any("digest is" in p for p in problems))


if __name__ == "__main__":
    unittest.main()
