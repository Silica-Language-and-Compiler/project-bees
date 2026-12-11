#!/usr/bin/env python3
"""PQC_encrypt as BEES uses it: the release named in silica.bom, installed into ext/ by the silica command line.

silica.bom (at the top of the repository) lists PQC_encrypt and its release. The silica command line installs a listed
extension into ext/<name>: it downloads the release zip, checks it against the release's published SHA-256, and refuses
a package that has no cryptographic bill of materials. BEES compiles the hosted package of that release,
ext/PQC_encrypt/dist/hosted. ext/ is not in git.

  bees_pqc.py check              silica.bom names a release of PQC_encrypt, and ext/PQC_encrypt holds exactly that
                                 release with its hosted package and its CBOM (run `make ext` when it does not)
  bees_pqc.py install            install the listed release into ext/ with `silica install` (make ext). Needs the
                                 silica command line: on PATH, or in ~/.silica/bin (SILICA_HOME)
  bees_pqc.py selftest [TEST...] build and run PQC_encrypt's own actor tests of the installed release with the compiler
                                 BEES uses: by default session_actor_kat (the PQNoise handshakes and sessions) and
                                 signer_actor_kat (ML-DSA-87). Slow: the package is compiled once for each test. The
                                 work is done in a copy, build/pqc_encrypt/selftest, so ext/ stays as installed.

The compiler of `selftest`: SILICA_COMPILER, else the one the silica command line installed, else
../silica/binaries/silica-compiler. Exit status 0 when all is as listed, 1 otherwise.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BOM = "silica.bom"
NAME = "PQC_encrypt"
EXT = "ext/" + NAME
PACKAGE = EXT + "/dist/hosted"
PACKAGE_FILES = ("pqc_encrypt_actors.silica", "PqcDigests.silica", "PqcKeys.silica", "PqcEncrypt.silica")
SELFTESTS = ("session_actor_kat", "signer_actor_kat")


class BomError(Exception):
    pass


def dependency(root=ROOT, name=NAME):
    """(source, line number) of one extension in silica.bom's [dependencies], the source as written there
    (owner/repo@vX.Y.Z). Raises BomError when the file or the line is missing or not of that form."""
    try:
        with open(os.path.join(root, BOM), encoding="utf-8") as f:
            lines = f.read().split("\n")
    except OSError as e:
        raise BomError("%s: cannot read: %s" % (BOM, e))
    section = ""
    for n, line in enumerate(lines, 1):
        text = line.split("#", 1)[0].strip()
        if text.startswith("["):
            section = text
            continue
        m = re.fullmatch(r'%s\s*=\s*"([^"]+)"' % re.escape(name), text)
        if m and section == "[dependencies]":
            if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@v\d+\.\d+\.\d+", m.group(1)):
                raise BomError("%s:%d: %s must be written owner/repository@vX.Y.Z" % (BOM, n, name))
            return m.group(1), n
    raise BomError("%s: [dependencies] does not list %s" % (BOM, name))


def installed_source(root=ROOT):
    """What the command line recorded when it installed ext/PQC_encrypt (the first line of .silica-install), or None."""
    try:
        with open(os.path.join(root, EXT, ".silica-install"), encoding="utf-8") as f:
            return f.readline().strip()
    except OSError:
        return None


def check(root=ROOT):
    """(problems, notes)."""
    try:
        source, _ = dependency(root)
    except BomError as e:
        return [str(e)], []
    have = installed_source(root)
    if have is None:
        return ["%s is not installed (make ext)" % EXT], []
    if have != source:
        return ["%s holds %s, %s lists %s (make ext)" % (EXT, have, BOM, source)], []
    problems = []
    for f in PACKAGE_FILES:
        if not os.path.isfile(os.path.join(root, PACKAGE, f)):
            problems.append("%s/%s is missing (make ext)" % (PACKAGE, f))
    if not os.path.isfile(os.path.join(root, EXT, "contract", "cbom.cdx.json")):
        problems.append("%s has no contract/cbom.cdx.json" % EXT)
    return problems, []


def find_silica():
    home = os.environ.get("SILICA_HOME") or os.path.join(os.path.expanduser("~"), ".silica")
    own = os.path.join(home, "bin", "silica")
    return shutil.which("silica") or (own if os.access(own, os.X_OK) else None)


def install(root=ROOT, silica=None):
    """Install the listed release with the silica command line. Returns (problems, notes)."""
    try:
        source, _ = dependency(root)
    except BomError as e:
        return [str(e)], []
    if installed_source(root) == source and not check(root)[0]:
        return [], ["%s already holds %s" % (EXT, source)]
    silica = silica or find_silica()
    if not silica:
        return ["the silica command line is not installed (https://github.com/Silica-Language-and-Compiler/silica-cli)"], []
    repo, version = source.split("@")
    r = subprocess.run([silica, "install", repo, "-v", version], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if r.returncode != 0:
        tail = r.stdout.decode("utf-8", "replace").strip().split("\n")[-4:]
        return ["silica install %s -v %s failed: %s" % (repo, version, " | ".join(tail))], []
    problems, notes = check(root)
    return problems, notes + ["installed %s into %s" % (source, EXT)]


def find_compiler(root):
    """SILICA_COMPILER, else the silica command line's compiler, else the sibling Silica checkout's; None when none."""
    home = os.environ.get("SILICA_HOME") or os.path.join(os.path.expanduser("~"), ".silica")
    for c in (os.environ.get("SILICA_COMPILER"), os.path.join(home, "bin", "silica-compiler"),
              os.path.join(os.path.dirname(root), "silica", "binaries", "silica-compiler")):
        if c and os.access(c, os.X_OK):
            return c
    return None


def selftest(tests, root=ROOT, compiler=None):
    """Build and run PQC_encrypt's own tests of the installed release. Returns (problems, notes)."""
    problems, notes = check(root)
    if problems:
        return problems, notes
    compiler = compiler or find_compiler(root)
    if not compiler:
        return ["no Silica compiler found: install the silica command line, or set SILICA_COMPILER"], notes
    work = os.path.join(root, "build", "pqc_encrypt", "selftest")
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(os.path.join(root, EXT), work)
    notes.append("compiler %s" % os.path.basename(os.path.realpath(compiler)))
    env = dict(os.environ, SILICA_COMPILER=compiler)
    for t in tests:
        tdir = os.path.join(work, "tests", t)
        if not os.path.isfile(os.path.join(tdir, "expected.py")):
            problems.append("%s: the installed release has no such test" % t)
            continue
        with open(os.path.join(tdir, "build.log"), "wb") as log:
            b = subprocess.run(["bash", os.path.join(work, "tools", "build_app.sh"), tdir], cwd=work, env=env, stdout=log,
                               stderr=subprocess.STDOUT)
        if b.returncode != 0:
            problems.append("%s: did not build (status %d; %s)" % (t, b.returncode, os.path.join(tdir, "build.log")))
            continue
        want = subprocess.run([sys.executable, "expected.py"], cwd=tdir, stdout=subprocess.PIPE).stdout
        try:
            run = subprocess.run([os.path.join(tdir, t)], cwd=tdir, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, timeout=600)
        except subprocess.TimeoutExpired:
            problems.append("%s: did not end within 600 s" % t)
            continue
        with open(os.path.join(tdir, "got.txt"), "wb") as f:
            f.write(run.stdout)
        if run.returncode != 0:
            problems.append("%s: the program exited with status %d: %s"
                            % (t, run.returncode, run.stderr.decode("utf-8", "replace").strip()[-300:]))
        elif run.stdout != want:
            problems.append("%s: its output differs from expected.py's (%s)" % (t, os.path.join(tdir, "got.txt")))
        else:
            notes.append("PASS %s (%d lines)" % (t, run.stdout.count(b"\n")))
    return problems, notes


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    sub.add_parser("install")
    p = sub.add_parser("selftest")
    p.add_argument("tests", nargs="*", default=list(SELFTESTS))
    args = ap.parse_args()
    if args.cmd == "check":
        problems, notes = check()
    elif args.cmd == "install":
        problems, notes = install()
    else:
        problems, notes = selftest(args.tests)
    for n in notes:
        print("pqc: NOTE: " + n)
    for p in problems:
        print("pqc: " + p)
    if not problems:
        print("bees_pqc %s: ok (%s)" % (args.cmd, dependency()[0]))
    else:
        print("bees_pqc %s: %d problem(s)" % (args.cmd, len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
