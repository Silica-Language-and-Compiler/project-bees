#!/usr/bin/env python3
"""Tests of tools/bees_pqc.py on a directory made for the test, with a stand-in for the silica command line: nothing is
downloaded and no Silica is compiled."""
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bees_pqc  # noqa: E402

# A stand-in for `silica install OWNER/REPO`: installs "the latest release" (the version in the file `latest` beside
# silica.bom, v1.2.3 when there is none), writes what the real one leaves in ext/<name>, and records the release in silica.bom.
SILICA = '''#!/usr/bin/env bash
[ "$1" = install ] && [ $# = 2 ] || exit 2
v=v1.2.3; [ -f latest ] && v="$(cat latest)"
[ "$v" = v6.6.6 ] && { echo "error: no such release"; exit 1; }
d="ext/${2##*/}"
mkdir -p "$d/contract" "$d/tools"
echo "$2@$v" > "$d/.silica-install"
cat > "$d/tools/package.py" <<'PY'
# a stand-in for the release's tools/package.py: a package with a module for each actor asked for
import os, sys
a = dict(zip(sys.argv[1::2], sys.argv[2::2]))
if "fail" in a["--actors"]:
    print("package.py: no such actor"); sys.exit(1)
out = a["--out"]; os.makedirs(out)
names = ["pqc_encrypt_actors", "PqcKeys", "PqcEncrypt"] + ["actor_" + x for x in a["--actors"].split(",")]
for f in names:
    open(os.path.join(out, f + ".silica"), "w").write("// %s for %s\\n" % (f, a["--platform"]))
open(os.path.join(out, "silica.config.lines"), "w").write("".join(f + ".silica\\n" for f in names))
open(os.path.join(out, "stdlib.lines"), "w").write("Carrier.silica\\n")
PY
printf 'import os, sys\nos.path.exists(sys.argv[1]) and os.unlink(sys.argv[1])\n' > "$d/tools/forget_test_store.py"
echo '{}' > "$d/contract/cbom.cdx.json"
python3 - "$2@$v" <<'PY'
import re, sys
s = open("silica.bom").read()
open("silica.bom", "w").write(re.sub(r'(?m)^(PQC_encrypt *= *")[^"]*(")', lambda m: m.group(1) + sys.argv[1] + m.group(2), s))
PY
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

    def latest(self, version):
        with open(os.path.join(self.root, "latest"), "w") as f:
            f.write(version)

    def test_install_then_check_passes_and_a_second_install_finds_it_the_latest(self):
        problems, notes = bees_pqc.install(self.root, self.silica)
        self.assertEqual(problems, [])
        self.assertTrue(any("someone/PQC_encrypt@v1.2.3 is the latest release" in n for n in notes), notes)
        self.assertEqual(bees_pqc.check(self.root), ([], []))
        problems, notes = bees_pqc.install(self.root, self.silica)
        self.assertEqual(problems, [])
        self.assertTrue(any("is the latest release" in n for n in notes))

    def test_install_floats_to_a_newer_release_and_silica_bom_and_the_cbom_record_it(self):
        bees_pqc.install(self.root, self.silica)
        os.makedirs(os.path.join(self.root, "contract"))
        cbom = os.path.join(self.root, bees_pqc.CBOM)
        with open(cbom, "w") as f:
            f.write('{"components": [{"type": "library",\n "bom-ref": "lib/pqc-encrypt",\n "name": "PQC_encrypt",\n '
                    '"version": "1.2.3"}, {"bom-ref": "lib/other", "name": "x", "version": "1.2.3"}]}\n')
        self.latest("v2.0.0")
        problems, notes = bees_pqc.install(self.root, self.silica)
        self.assertEqual(problems, [])
        self.assertTrue(any("moved from someone/PQC_encrypt@v1.2.3 to someone/PQC_encrypt@v2.0.0" in n for n in notes), notes)
        self.assertEqual(bees_pqc.dependency(self.root)[0], "someone/PQC_encrypt@v2.0.0")
        self.assertEqual(bees_pqc.check(self.root), ([], []))
        with open(cbom) as f:
            text = f.read()
        self.assertIn('"name": "PQC_encrypt",\n "version": "2.0.0"', text)
        self.assertIn('"name": "x", "version": "1.2.3"', text)

    def test_another_release_in_silica_bom_than_is_installed_is_caught_and_install_settles_it(self):
        bees_pqc.install(self.root, self.silica)
        self.bom("someone/PQC_encrypt@v2.0.0")
        problems, _ = bees_pqc.check(self.root)
        self.assertTrue(any("holds someone/PQC_encrypt@v1.2.3" in p and "lists someone/PQC_encrypt@v2.0.0" in p
                            for p in problems), problems)
        self.assertEqual(bees_pqc.install(self.root, self.silica)[0], [])
        self.assertEqual(bees_pqc.check(self.root)[0], [])
        self.assertEqual(bees_pqc.dependency(self.root)[0], "someone/PQC_encrypt@v1.2.3")

    def test_a_link_to_a_checkout_is_used_as_it_stands_and_install_installs_nothing(self):
        bees_pqc.install(self.root, self.silica)
        ext = os.path.join(self.root, bees_pqc.EXT)
        checkout = os.path.join(self.root, "checkout")
        os.rename(ext, checkout)
        os.remove(os.path.join(checkout, ".silica-install"))
        os.symlink(checkout, ext)
        problems, notes = bees_pqc.check(self.root)
        self.assertEqual(problems, [])
        self.assertTrue(any("is a link to the checkout" in n for n in notes), notes)
        self.latest("v2.0.0")
        problems, notes = bees_pqc.install(self.root, self.silica)
        self.assertEqual(problems, [])
        self.assertTrue(any("nothing was installed" in n for n in notes), notes)
        self.assertEqual(bees_pqc.dependency(self.root)[0], "someone/PQC_encrypt@v1.2.3")
        self.assertTrue(os.path.islink(ext))

    def test_a_missing_package_file_or_cbom_is_a_problem(self):
        bees_pqc.install(self.root, self.silica)
        os.remove(os.path.join(self.root, bees_pqc.PACKAGER))
        os.remove(os.path.join(self.root, bees_pqc.EXT, "contract", "cbom.cdx.json"))
        problems, _ = bees_pqc.check(self.root)
        self.assertTrue(any("tools/package.py is missing" in p for p in problems))
        self.assertTrue(any("has no contract/cbom.cdx.json" in p for p in problems))

    def test_a_package_has_the_actors_asked_for_and_only_bees_own(self):
        bees_pqc.install(self.root, self.silica)
        folder, problems = bees_pqc.package(self.root)
        self.assertEqual(problems, [])
        self.assertEqual(os.path.relpath(folder, self.root),
                         os.path.join(bees_pqc.PACKAGES, bees_pqc.platform_name(), "session+hasher"))
        have = sorted(f for f in os.listdir(folder) if f.startswith("actor_"))
        self.assertEqual(have, ["actor_hasher.silica", "actor_session.silica"])
        folder, problems = bees_pqc.package(self.root, ["signer", "session", "hasher"])
        self.assertEqual(problems, [])
        self.assertTrue(folder.endswith("session+hasher+signer"))
        for asked in (["session", "partner"], ["kem"], ["all"], []):
            folder, problems = bees_pqc.package(self.root, asked)
            self.assertIsNone(folder)
            self.assertIn("BEES uses only these actors", problems[0])

    def test_a_package_that_has_not_changed_keeps_its_files_and_a_changed_one_follows(self):
        bees_pqc.install(self.root, self.silica)
        folder, _ = bees_pqc.package(self.root)
        f = os.path.join(folder, "actor_session.silica")
        os.utime(f, (1000, 1000))
        with open(os.path.join(folder, "left_over.silica"), "w") as g:
            g.write("// of an earlier release")
        with open(os.path.join(folder, "PqcKeys.silica"), "w") as g:
            g.write("// stale")
        bees_pqc.package(self.root)
        self.assertEqual(os.stat(f).st_mtime, 1000)
        self.assertFalse(os.path.exists(os.path.join(folder, "left_over.silica")))
        with open(os.path.join(folder, "PqcKeys.silica")) as g:
            self.assertIn("PqcKeys for", g.read())
        self.assertFalse(os.path.exists(folder + ".new"))

    def test_nothing_is_written_into_the_release_when_a_package_is_made(self):
        bees_pqc.install(self.root, self.silica)
        ext = os.path.join(self.root, bees_pqc.EXT)
        before = sorted(os.path.join(d, f) for d, _, fs in os.walk(ext) for f in fs)
        bees_pqc.package(self.root)
        self.assertEqual(sorted(os.path.join(d, f) for d, _, fs in os.walk(ext) for f in fs), before)

    def test_a_failed_install_is_reported_with_what_the_command_line_said(self):
        self.latest("v6.6.6")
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
        self.assertTrue(os.path.realpath(os.path.join(lib, "actor_session.silica")).startswith(
            os.path.realpath(os.path.join(self.root, bees_pqc.PACKAGES))))
        self.assertFalse(os.path.lexists(os.path.join(lib, "actor_signer.silica")))

    def test_a_leaf_that_asks_for_the_signer_gets_it_and_loses_it_when_it_no_longer_asks(self):
        self.assertEqual(bees_pqc.prepare(self.leaf, self.root, self.stdlib, actors=["session", "hasher", "signer"])[0], [])
        self.assertTrue(os.path.isfile(os.path.join(self.leaf, "lib", "actor_signer.silica")))
        self.assertEqual(bees_pqc.prepare(self.leaf, self.root, self.stdlib)[0], [])
        self.assertFalse(os.path.lexists(os.path.join(self.leaf, "lib", "actor_signer.silica")))

    def test_an_actor_bees_does_not_use_is_refused_before_anything_is_linked(self):
        problems, _ = bees_pqc.prepare(self.leaf, self.root, self.stdlib, actors=["session", "controller"])
        self.assertIn("BEES uses only these actors", problems[0])
        self.assertFalse(os.path.exists(os.path.join(self.leaf, "lib")))

    def test_the_foreign_functions_take_the_tpm_from_the_environment_only_when_asked(self):
        with open(os.path.join(self.stdlib, "net", "w.c"), "w") as f:
            f.write("#ifdef PQC_TPM_TCTI_FROM_ENV\nint w_from_env(void) { return 1; }\n#else\nint w_fixed(void) { return 1; }\n#endif\n")
        import subprocess
        archive = os.path.join(self.leaf, "dangerous_exposure_source", "lib", "libw.a")
        self.assertEqual(bees_pqc.prepare(self.leaf, self.root, self.stdlib)[0], [])
        self.assertIn(b"w_fixed", subprocess.run(["nm", archive], stdout=subprocess.PIPE).stdout)
        self.assertEqual(bees_pqc.prepare(self.leaf, self.root, self.stdlib, tpm_from_env=True)[0], [])
        self.assertIn(b"w_from_env", subprocess.run(["nm", archive], stdout=subprocess.PIPE).stdout)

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


class WhereBeesUsesIt(unittest.TestCase):
    """PQC_encrypt is for TRUST and TEMPUS. BEAM mode keeps OpenSSL TLS and uses none of it (the owner, 2026-12-10 and
    2026-12-20), so no source and no trial of BEAM mode may name it. Read from the files git tracks."""
    # where it may be named: the TRUST and TEMPUS sources, the TRUST link part, the trials of the link, TRUST and TEMPUS, and
    # the TRUST example
    ALLOWED = re.compile(r"^(src/trust/|src/tempus/|src/shim/bees_trust_|src/shim/bees_tempus_|"
                         r"trials/(p\d+_pq_|n\d+_trust_|c\d+_tempus_|t\d+_tempus_|x2_interchange_trust/)|examples/trust_mesh/)")
    BEAM = re.compile(r"(^src/inter_nodal/|^src/shim/beam_|/dangerous_beam_|^trials/(n2|n2t)_|^trials/x1_interchange_beam/|beam|epmd)")

    def tracked(self):
        r = subprocess.run(["git", "grep", "-l", "-I", "-E", r":pqc_[a-z0-9_]+|PqcEncrypt|PqcReady|pqc_trial\.mk|bees_pqc\.py",
                            "--", "src", "trials", "native", "examples"], cwd=bees_pqc.ROOT, stdout=subprocess.PIPE)
        if r.returncode not in (0, 1):
            self.skipTest("not a git checkout")
        return r.stdout.decode().splitlines()

    def test_only_trust_and_tempus_name_pqc_encrypt_and_beam_mode_never_does(self):
        named = list(self.tracked())
        self.assertTrue(named)
        self.assertEqual([f for f in named if not self.ALLOWED.search(f)], [])
        self.assertEqual([f for f in named if self.BEAM.search(f)], [])

    def test_the_rule_would_catch_a_beam_source_and_a_beam_trial(self):
        for f in ("src/inter_nodal/beam_dist.silica", "src/shim/beam_node_edge.part", "trials/n2_live/Makefile",
                  "trials/x1_interchange_beam/main.silica", "src/shim/bees_term.silica"):
            self.assertFalse(self.ALLOWED.search(f), f)
        for f in ("src/trust/bees_pq_link.silica", "src/shim/bees_trust_link_pq.part", "trials/n6_trust_pq/Makefile",
                  "trials/p1_pq_link/dangerous_main.silica.in"):
            self.assertTrue(self.ALLOWED.search(f), f)
            self.assertFalse(self.BEAM.search(f), f)


if __name__ == "__main__":
    unittest.main()
