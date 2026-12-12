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
for f in pqc_encrypt_actors PqcDigests PqcKeys PqcEncrypt; do echo "// $f" > "$d/dist/hosted/$f.silica"; echo "$f.silica" >> "$d/dist/hosted/silica.config.lines"; done
echo Carrier.silica > "$d/dist/hosted/stdlib.lines"
mkdir -p "$d/tools"
printf 'import os, sys\nos.path.exists(sys.argv[1]) and os.unlink(sys.argv[1])\n' > "$d/tools/forget_test_store.py"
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


class Prepare(unittest.TestCase):
    """prepare on a leaf made for the test, with a stand-in standard library whose one foreign wrapper is built with cc."""

    def setUp(self):
        BeesPqc.setUp(self)
        self.assertEqual(bees_pqc.install(self.root, self.silica)[0], [])
        self.stdlib = os.path.join(self.root, "stdlib")
        os.makedirs(os.path.join(self.stdlib, "net"))
        for m in ("Supervisor", "Carrier", "dangerous_tcp_carrier"):
            with open(os.path.join(self.stdlib, m + ".silica"), "w") as f:
                f.write("// " + m)
        with open(os.path.join(self.stdlib, "net", "w_wrapper.meta"), "w") as f:
            f.write('link_library: "w"\n')
        with open(os.path.join(self.stdlib, "net", "w.c"), "w") as f:
            f.write("int w(void) { return 1; }\n")
        self.leaf = os.path.join(self.root, "trials", "leaf")
        os.makedirs(self.leaf)

    def tearDown(self):
        shutil.rmtree(self.root)

    bom = BeesPqc.bom

    def test_the_leaf_gets_links_to_the_package_and_the_standard_library_and_the_archive(self):
        problems, _ = bees_pqc.prepare(self.leaf, self.root, self.stdlib, extra=["dangerous_tcp_carrier.silica"])
        self.assertEqual(problems, [])
        lib = os.path.join(self.leaf, "lib")
        for name in ("pqc_encrypt_actors.silica", "PqcEncrypt.silica", "Supervisor.silica", "Carrier.silica",
                     "dangerous_tcp_carrier.silica"):
            self.assertTrue(os.path.isfile(os.path.join(lib, name)), name)
            self.assertTrue(os.path.islink(os.path.join(lib, name)), name)
        des = os.path.join(self.leaf, "dangerous_exposure_source")
        self.assertTrue(os.path.islink(os.path.join(des, "sockets", "w_wrapper.meta")))
        self.assertTrue(os.path.isfile(os.path.join(des, "lib", "libw.a")))

    def test_a_link_the_package_no_longer_has_is_removed_and_a_file_of_the_leafs_own_is_kept(self):
        self.assertEqual(bees_pqc.prepare(self.leaf, self.root, self.stdlib, extra=["dangerous_tcp_carrier.silica"])[0], [])
        own = os.path.join(self.leaf, "lib", "mine.silica")
        with open(own, "w") as f:
            f.write("// mine")
        self.assertEqual(bees_pqc.prepare(self.leaf, self.root, self.stdlib)[0], [])
        self.assertFalse(os.path.lexists(os.path.join(self.leaf, "lib", "dangerous_tcp_carrier.silica")))
        self.assertTrue(os.path.isfile(own))

    def test_a_file_of_the_leafs_own_with_a_package_modules_name_is_refused(self):
        os.makedirs(os.path.join(self.leaf, "lib"))
        with open(os.path.join(self.leaf, "lib", "PqcKeys.silica"), "w") as f:
            f.write("// not the package's")
        problems, _ = bees_pqc.prepare(self.leaf, self.root, self.stdlib)
        self.assertEqual(len(problems), 1)
        self.assertIn("PqcKeys.silica", problems[0])

    def test_a_missing_standard_library_module_is_named(self):
        problems, _ = bees_pqc.prepare(self.leaf, self.root, self.stdlib, extra=["nowhere.silica"])
        self.assertEqual(len(problems), 1)
        self.assertIn("nowhere.silica", problems[0])

    def test_forget_removes_a_store_with_the_releases_tool(self):
        store = os.path.join(self.leaf, "pqc_keys.sildat")
        with open(store, "w") as f:
            f.write("x")
        self.assertEqual(bees_pqc.forget([store], self.root)[0], [])
        self.assertFalse(os.path.exists(store))


if __name__ == "__main__":
    unittest.main()
