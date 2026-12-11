#!/usr/bin/env python3
"""Tests of tools/check_cbom.py: the real tree passes, and each kind of drift is caught on a copy."""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import check_cbom  # noqa: E402

FILES = ["contract/cbom.cdx.json", "contract/cryptography.md", check_cbom.ENGINE]


class CheckCbom(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        # every file an evidence occurrence names, plus the three the check reads
        cbom = json.load(open(os.path.join(ROOT, "contract/cbom.cdx.json")))
        paths = set(FILES)
        for c in cbom["components"]:
            for o in c.get("evidence", {}).get("occurrences", []):
                paths.add(o["location"])
        for p in paths:
            src = os.path.join(ROOT, p)
            if os.path.isfile(src):
                os.makedirs(os.path.dirname(os.path.join(self.tmp, p)), exist_ok=True)
                shutil.copy(src, os.path.join(self.tmp, p))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def edit(self, rel, old, new):
        path = os.path.join(self.tmp, rel)
        text = open(path, encoding="utf-8").read()
        self.assertIn(old, text)
        open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))

    def test_real_tree_passes(self):
        self.assertEqual(check_cbom.check(ROOT), [])

    def test_engine_offers_an_unlisted_group(self):
        self.edit(check_cbom.ENGINE, '"X25519MLKEM768:X25519"', '"X25519MLKEM768:X25519:secp384r1"')
        self.assertTrue(any("offers group secp384r1" in p for p in check_cbom.check(self.tmp)))

    def test_cbom_lists_a_suite_the_engine_does_not_offer(self):
        self.edit(check_cbom.ENGINE, '"TLS_AES_256_GCM_SHA384:TLS_CHACHA20_POLY1305_SHA256"', '"TLS_AES_256_GCM_SHA384"')
        self.assertTrue(any("TLS_CHACHA20_POLY1305_SHA256, which the engine does not offer" in p
                            for p in check_cbom.check(self.tmp)))

    def test_a_drifted_line_is_reported_with_the_nearest_line(self):
        self.edit(check_cbom.ENGINE, "static SSL_CTX *make_ctx(", "/* an inserted line */\nstatic SSL_CTX *make_ctx(")
        problems = check_cbom.check(self.tmp)
        self.assertTrue(any("no longer mentions it (nearest line that does:" in p for p in problems))

    def test_a_missing_evidence_file_is_reported(self):
        os.remove(os.path.join(self.tmp, ".github/workflows/release.yml"))
        self.assertTrue(any("release.yml does not exist" in p for p in check_cbom.check(self.tmp)))

    def test_a_repeated_bom_ref_is_reported(self):
        path = os.path.join(self.tmp, "contract/cbom.cdx.json")
        d = json.load(open(path))
        d["components"].append(dict(d["components"][0]))
        json.dump(d, open(path, "w"))
        self.assertTrue(any("is repeated" in p for p in check_cbom.check(self.tmp)))

    def test_an_algorithm_missing_from_the_page_is_reported(self):
        self.edit("contract/cryptography.md", "| ChaCha20-Poly1305 |", "| (removed) |")
        text = open(os.path.join(self.tmp, "contract/cryptography.md")).read().replace("ChaCha20-Poly1305", "(removed)")
        open(os.path.join(self.tmp, "contract/cryptography.md"), "w").write(text)
        self.assertTrue(any("ChaCha20-Poly1305" in p and "not mentioned" in p for p in check_cbom.check(self.tmp)))


class PqcEvidence(CheckCbom):
    """Evidence that lies in the pinned PQC_encrypt commit (a small git repository made here stands in for it)."""

    def setUp(self):
        super().setUp()
        import subprocess
        self.repo = os.path.join(self.tmp, "pqc_repo")
        os.makedirs(os.path.join(self.repo, "lib", "kem"))
        with open(os.path.join(self.repo, "lib", "kem", "pqc_mlkem1024.silica"), "w") as f:
            f.write("// header\nfn mlkem1024_keygen() -> int64 { 0 }\n// end\n")
        for args in (["init", "--quiet"], ["add", "."],
                     ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "--quiet", "-m", "one"]):
            subprocess.run(["git", "-C", self.repo] + args, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.commit = subprocess.run(["git", "-C", self.repo, "rev-parse", "HEAD"], check=True,
                                     stdout=subprocess.PIPE).stdout.decode().strip()
        os.makedirs(os.path.join(self.tmp, "tools"), exist_ok=True)
        with open(os.path.join(self.tmp, check_cbom.PQC_PIN), "w") as f:
            f.write("repository https://example.invalid/x\ncommit %s\nactors session\npackage-sha256 unrecorded\n"
                    % self.commit)
        self.old_env = os.environ.get("PQC_ENCRYPT_ROOT")
        os.environ["PQC_ENCRYPT_ROOT"] = self.repo

    def tearDown(self):
        if self.old_env is None:
            os.environ.pop("PQC_ENCRYPT_ROOT", None)
        else:
            os.environ["PQC_ENCRYPT_ROOT"] = self.old_env
        super().tearDown()

    def add_component(self, location, line):
        path = os.path.join(self.tmp, "contract/cbom.cdx.json")
        cbom = json.load(open(path))
        cbom["components"].append({
            "type": "cryptographic-asset", "bom-ref": "algo/ml-kem-1024", "name": "ML-KEM-1024",
            "cryptoProperties": {"assetType": "algorithm"},
            "evidence": {"occurrences": [{"location": location, "line": line, "additionalContext": "mlkem1024_keygen"}]}})
        json.dump(cbom, open(path, "w"))
        page = os.path.join(self.tmp, "contract/cryptography.md")
        open(page, "a").write("\nML-KEM-1024\n")

    def test_a_line_of_the_pinned_commit_that_mentions_it_passes(self):
        self.add_component("pqc_encrypt:lib/kem/pqc_mlkem1024.silica", 2)
        self.assertEqual(check_cbom.check(self.tmp), [])

    def test_a_drifted_line_in_the_pinned_commit_is_reported(self):
        self.add_component("pqc_encrypt:lib/kem/pqc_mlkem1024.silica", 3)
        problems = check_cbom.check(self.tmp)
        self.assertTrue(any("no longer mentions it (nearest line that does: 2)" in p for p in problems), problems)

    def test_a_file_the_pinned_commit_lacks_is_reported(self):
        self.add_component("pqc_encrypt:lib/kem/gone.silica", 1)
        self.assertTrue(any("is not in PQC_encrypt" in p for p in check_cbom.check(self.tmp)))

    def test_without_the_commit_the_lines_are_noted_or_with_require_pqc_a_problem(self):
        self.add_component("pqc_encrypt:lib/kem/pqc_mlkem1024.silica", 2)
        os.environ["PQC_ENCRYPT_ROOT"] = os.path.join(self.tmp, "nowhere")
        notes = []
        self.assertEqual(check_cbom.check(self.tmp, notes), [])
        self.assertTrue(any("1 evidence line(s) in PQC_encrypt were not checked" in n for n in notes))
        self.assertTrue(any("were not checked" in p for p in check_cbom.check(self.tmp, [], require_pqc=True)))


if __name__ == "__main__":
    unittest.main()
