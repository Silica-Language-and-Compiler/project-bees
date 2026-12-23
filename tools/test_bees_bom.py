#!/usr/bin/env python3
"""Tests of tools/bees_bom.py: the real tree is in step, and each kind of drift is caught on a copy and named."""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import bees_bom  # noqa: E402

C = bees_bom.CLIENTS
INPUTS = [bees_bom.BOM, bees_bom.CBOM, bees_bom.GENERATIONS, bees_bom.SILICA_BOM, bees_bom.ENGINE, C + "/kotlin/Makefile",
          C + "/csharp/Directory.Build.props", C + "/swift/Package.swift", C + "/rust/Cargo.toml", C + "/rust/Cargo.lock",
          C + "/python/README.md"]


LINK = "src/trust/bees_pq_link.silica"   # the sources that use PQC_encrypt: the link, and the part of a node's root unit
PART = "src/shim/bees_trust_link_pq.part"


class BeesBom(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        for p in INPUTS:
            os.makedirs(os.path.dirname(os.path.join(self.tmp, p)), exist_ok=True)
            shutil.copy(os.path.join(ROOT, p), os.path.join(self.tmp, p))
        # every source that uses PQC_encrypt (TRUST's link and link part, TEMPUS's link part and its questions)
        for u in bees_bom.pqc_users(ROOT):
            os.makedirs(os.path.dirname(os.path.join(self.tmp, u)), exist_ok=True)
            shutil.copy(os.path.join(ROOT, u), os.path.join(self.tmp, u))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def edit(self, rel, old, new):
        path = os.path.join(self.tmp, rel)
        text = open(path, encoding="utf-8").read()
        self.assertIn(old, text)
        open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))

    def now(self):
        """the release of PQC_encrypt the repository records now (BEES floats, so the tests name none)"""
        return re.search(r'PQC_encrypt@v([0-9.]+)"', open(os.path.join(self.tmp, bees_bom.SILICA_BOM), encoding="utf-8").read()).group(1)

    def bom(self):
        return json.load(open(os.path.join(self.tmp, bees_bom.BOM)))

    def component(self, ref):
        return next(c for c in self.bom()["components"] if c["bom-ref"] == ref)

    def test_the_real_tree_is_in_step(self):
        self.assertEqual(bees_bom.check(ROOT), [])

    def test_the_copy_is_in_step_and_generate_changes_nothing(self):
        self.assertEqual(bees_bom.check(self.tmp), [])
        self.assertFalse(bees_bom.generate(self.tmp))

    def test_every_component_names_its_source_and_every_ref_is_a_dependency(self):
        doc = self.bom()
        refs = [c["bom-ref"] for c in doc["components"]]
        self.assertEqual(sorted(doc["dependencies"][0]["dependsOn"]), sorted(refs))
        for c in doc["components"]:
            src = [p["value"] for p in c["properties"] if p["name"] == "bees:source"]
            self.assertEqual(len(src), 1, c["bom-ref"])
            self.assertTrue(os.path.isfile(os.path.join(ROOT, src[0].split(";")[0].split(":")[0])), src[0])

    def test_a_moved_compiler_pin_is_caught_and_generate_raises_the_version(self):
        line = open(os.path.join(self.tmp, bees_bom.GENERATIONS)).read().split("\n")[0]
        self.edit(bees_bom.GENERATIONS, line, "silica-999001-macos-applesilicon")
        problems = bees_bom.check(self.tmp)
        self.assertTrue(any("tool/silica-compiler/macos-applesilicon is out of step with tools/silica.generation:1" in p
                            for p in problems), problems)
        before = self.bom()["version"]
        self.assertTrue(bees_bom.generate(self.tmp, today="2027-01-02"))
        self.assertEqual(self.bom()["version"], before + 1)
        self.assertEqual(self.bom()["metadata"]["timestamp"], "2027-01-02T00:00:00Z")
        self.assertEqual(self.component("tool/silica-compiler/macos-applesilicon")["version"], "999001")
        self.assertEqual(bees_bom.check(self.tmp), [])

    def test_another_pqc_encrypt_release_in_silica_bom_is_caught(self):
        now = self.now()
        self.edit(bees_bom.SILICA_BOM, "PQC_encrypt@v" + now, "PQC_encrypt@v9.8.7")
        self.edit(bees_bom.CBOM, '"name": "PQC_encrypt",\n      "version": "%s"' % now, '"name": "PQC_encrypt",\n      "version": "9.8.7"')
        self.assertTrue(any("lib/pqc-encrypt is out of step with silica.bom" in p for p in bees_bom.check(self.tmp)))
        bees_bom.generate(self.tmp)
        self.assertEqual(self.component("lib/pqc-encrypt")["version"], "9.8.7")

    def test_a_cbom_that_names_another_pqc_encrypt_release_is_a_problem(self):
        now = self.now()
        self.edit(bees_bom.SILICA_BOM, "PQC_encrypt@v" + now, "PQC_encrypt@v9.8.7")
        problems = bees_bom.check(self.tmp)
        self.assertTrue(any("says PQC_encrypt %s" % now in p and "lists 9.8.7" in p for p in problems), problems)

    def test_pqc_encrypt_is_listed_once(self):
        refs = [c["bom-ref"] for c in self.bom()["components"]]
        self.assertEqual(refs.count("lib/pqc-encrypt"), 1)

    def test_a_silica_bom_without_pqc_encrypt_is_a_problem(self):
        self.edit(bees_bom.SILICA_BOM, "PQC_encrypt = ", "# PQC_encrypt = ")
        self.assertTrue(any("does not list PQC_encrypt" in p for p in bees_bom.check(self.tmp)))

    def test_pqc_encrypt_is_required_while_a_source_uses_it_and_excluded_when_none_does(self):
        c = self.component("lib/pqc-encrypt")
        self.assertEqual(c["scope"], "required")
        self.assertIn(LINK, next(p["value"] for p in c["properties"] if p["name"] == "bees:status"))
        self.assertIn(PART, next(p["value"] for p in c["properties"] if p["name"] == "bees:status"))
        for u in bees_bom.pqc_users(self.tmp):
            os.remove(os.path.join(self.tmp, u))
        self.assertTrue(any("lib/pqc-encrypt" in p for p in bees_bom.check(self.tmp)))
        bees_bom.generate(self.tmp)
        c = self.component("lib/pqc-encrypt")
        self.assertEqual(c["scope"], "excluded")
        self.assertIn("no source under src/ uses it yet", next(p["value"] for p in c["properties"] if p["name"] == "bees:status"))

    def test_an_openssl_minimum_the_engine_and_the_cbom_disagree_on_is_a_problem(self):
        self.edit(bees_bom.ENGINE, "0x40100000L", "0x40200000L")
        problems = bees_bom.check(self.tmp)
        self.assertTrue(any("refuses below 4.2.0" in p for p in problems), problems)

    def test_a_cbom_library_change_reaches_the_bill(self):
        cbom_path = os.path.join(self.tmp, bees_bom.CBOM)
        cbom = json.load(open(cbom_path))
        cbom["components"] = [c for c in cbom["components"] if c.get("bom-ref") != "lib/commoncrypto"]
        json.dump(cbom, open(cbom_path, "w"))
        self.assertTrue(any("lists lib/commoncrypto, which nothing in the repository gives any more" in p
                            for p in bees_bom.check(self.tmp)))

    def test_a_client_file_that_no_longer_gives_its_version_is_a_problem(self):
        self.edit(C + "/csharp/Directory.Build.props", "<TargetFramework>net", "<TargetFramework>core")
        self.assertTrue(any("no line gives the .NET release" in p for p in bees_bom.check(self.tmp)))

    def test_a_hand_edit_of_the_bill_is_caught(self):
        self.edit(bees_bom.BOM, '"version": "27"', '"version": "21"')
        self.assertTrue(any("tool/jdk is out of step" in p for p in bees_bom.check(self.tmp)))


if __name__ == "__main__":
    unittest.main()
