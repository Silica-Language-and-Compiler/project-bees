#!/usr/bin/env python3
"""Tests of tools/bees_pqc.py on a directory made for the test, with a stand-in for the silica command line: nothing is
downloaded and no Silica is compiled."""
import os
import shutil
import stat
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bees_pqc  # noqa: E402

# A stand-in for `silica install OWNER/REPO -v VERSION`: writes what the real one leaves in ext/<name>.
SILICA = '''#!/usr/bin/env bash
[ "$1" = install ] && [ "$3" = -v ] || exit 2
[ "$4" = v6.6.6 ] && { echo "error: no such release"; exit 1; }
d="ext/${2##*/}"
mkdir -p "$d/dist/hosted" "$d/contract"
echo "$2@$4" > "$d/.silica-install"
for f in pqc_encrypt_actors PqcDigests PqcKeys PqcEncrypt; do echo "// $f" > "$d/dist/hosted/$f.silica"; done
echo '{}' > "$d/contract/cbom.cdx.json"
'''


class BeesPqc(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.silica = os.path.join(self.root, "silica-standin")
        with open(self.silica, "w") as f:
            f.write(SILICA)
        os.chmod(self.silica, os.stat(self.silica).st_mode | stat.S_IXUSR)
        self.bom("someone/PQC_encrypt@v1.2.3")

    def tearDown(self):
        shutil.rmtree(self.root)

    def bom(self, source, section="[dependencies]"):
        with open(os.path.join(self.root, bees_pqc.BOM), "w") as f:
            f.write('# a comment\n%s\n# another\nPQC_encrypt = "%s"   # trailing\n' % (section, source))

    def test_the_dependency_is_read_with_its_line(self):
        self.assertEqual(bees_pqc.dependency(self.root), ("someone/PQC_encrypt@v1.2.3", 4))

    def test_a_dependency_that_is_not_a_release_of_a_repository_is_refused(self):
        for bad in ("v1.2.3", "someone/PQC_encrypt", "https://example.invalid/x.zip", "someone/PQC_encrypt@main"):
            self.bom(bad)
            problems, _ = bees_pqc.check(self.root)
            self.assertTrue(any("owner/repository@vX.Y.Z" in p for p in problems), bad)

    def test_a_line_outside_dependencies_does_not_count(self):
        self.bom("someone/PQC_encrypt@v1.2.3", section="[package]")
        problems, _ = bees_pqc.check(self.root)
        self.assertTrue(any("does not list PQC_encrypt" in p for p in problems))

    def test_check_says_when_nothing_is_installed(self):
        problems, _ = bees_pqc.check(self.root)
        self.assertEqual(problems, ["ext/PQC_encrypt is not installed (make ext)"])

    def test_install_then_check_passes_and_a_second_install_does_nothing(self):
        problems, notes = bees_pqc.install(self.root, self.silica)
        self.assertEqual(problems, [])
        self.assertTrue(any("installed someone/PQC_encrypt@v1.2.3" in n for n in notes))
        self.assertEqual(bees_pqc.check(self.root), ([], []))
        problems, notes = bees_pqc.install(self.root, os.path.join(self.root, "no-such-program"))
        self.assertEqual(problems, [])
        self.assertTrue(any("already holds" in n for n in notes))

    def test_another_release_in_silica_bom_is_caught_and_installed(self):
        bees_pqc.install(self.root, self.silica)
        self.bom("someone/PQC_encrypt@v2.0.0")
        problems, _ = bees_pqc.check(self.root)
        self.assertTrue(any("holds someone/PQC_encrypt@v1.2.3" in p and "lists someone/PQC_encrypt@v2.0.0" in p
                            for p in problems), problems)
        self.assertEqual(bees_pqc.install(self.root, self.silica)[0], [])
        self.assertEqual(bees_pqc.check(self.root)[0], [])

    def test_a_missing_package_file_or_cbom_is_a_problem(self):
        bees_pqc.install(self.root, self.silica)
        os.remove(os.path.join(self.root, bees_pqc.PACKAGE, "PqcKeys.silica"))
        os.remove(os.path.join(self.root, bees_pqc.EXT, "contract", "cbom.cdx.json"))
        problems, _ = bees_pqc.check(self.root)
        self.assertTrue(any("PqcKeys.silica is missing" in p for p in problems))
        self.assertTrue(any("has no contract/cbom.cdx.json" in p for p in problems))

    def test_a_failed_install_is_reported_with_what_the_command_line_said(self):
        self.bom("someone/PQC_encrypt@v6.6.6")
        problems, _ = bees_pqc.install(self.root, self.silica)
        self.assertTrue(any("failed" in p and "no such release" in p for p in problems), problems)

    def test_without_the_command_line_install_says_so(self):
        old_path, old_home = os.environ.get("PATH"), os.environ.get("SILICA_HOME")
        os.environ["PATH"], os.environ["SILICA_HOME"] = "/usr/bin:/bin", os.path.join(self.root, "nowhere")
        try:
            problems, _ = bees_pqc.install(self.root)
        finally:
            os.environ["PATH"] = old_path
            if old_home is None:
                os.environ.pop("SILICA_HOME", None)
            else:
                os.environ["SILICA_HOME"] = old_home
        self.assertTrue(any("silica command line is not installed" in p for p in problems))


if __name__ == "__main__":
    unittest.main()
