#!/usr/bin/env python3
"""The PQC_encrypt package BEES builds against: check the pin, and write the package from the pinned commit.

tools/pqc_encrypt.pin names a commit of PQC_encrypt, the actors BEES takes from it, and the digest of the hosted package
those give. PQC_encrypt is a Silica extension, and a program compiles a package of it that PQC_encrypt's own
tools/package.py writes.

  bees_pqc.py check                 the pin is well formed and the pinned commit can be had (fetched when BEES's own
                                    copy lacks it)
  bees_pqc.py package [--out DIR]   take the pinned commit out (git archive), run its tools/package.py
                                    for the pinned actors, and compare the package's digest with the pin; DIR is
                                    build/pqc_encrypt/hosted by default. The files are named in DIR/pqc_encrypt.package.
  bees_pqc.py package --record      the same, and write the digest into the pin (after a deliberate change of the pin)
  bees_pqc.py selftest [TEST ...]   build and run PQC_encrypt's own actor tests of the pinned commit against the package
                                    BEES makes (not PQC_encrypt's default one), with the compiler BEES uses
                                    (SILICA_COMPILER, by default ../silica/binaries/silica-compiler): by default
                                    session_actor_kat (the PQNoise handshakes and sessions) and signer_actor_kat
                                    (ML-DSA-87). Slow: the package is compiled once for each test. The work is left in
                                    build/pqc_encrypt/selftest.

Where the commit comes from: BEES's own copy, build/pqc_encrypt/repo, which holds only what `git fetch` brought of the
pinned commit from the pin's repository. It is fetched when it is missing, so no other checkout on the disk is needed.
PQC_ENCRYPT_ROOT names a checkout to use instead (nothing is fetched then, and nothing in that checkout is changed: the
commit is taken out with git archive, so its working files, committed or not, are never read).

The compiler of `selftest`: SILICA_COMPILER, else the one the silica command line installed (~/.silica/bin/silica-compiler,
or under SILICA_HOME), else ../silica/binaries/silica-compiler. Exit status 0 when all is as pinned, 1 otherwise.
"""
import argparse
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PIN = "tools/pqc_encrypt.pin"
KEYS = ("repository", "commit", "actors", "package-sha256")
MANIFEST = "pqc_encrypt.package"


class PinError(Exception):
    pass


def read_pin(root=ROOT):
    """The pin as a dict of its four keys. Raises PinError with the reason when it is not well formed."""
    path = os.path.join(root, PIN)
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().split("\n")
    except OSError as e:
        raise PinError("%s: cannot read: %s" % (PIN, e))
    pin = {}
    for n, line in enumerate(lines, 1):
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2 or parts[0] not in KEYS:
            raise PinError("%s:%d: expected one of %s and a value" % (PIN, n, ", ".join(KEYS)))
        if parts[0] in pin:
            raise PinError("%s:%d: %s is given twice" % (PIN, n, parts[0]))
        pin[parts[0]] = parts[1].strip()
    for k in KEYS:
        if k not in pin:
            raise PinError("%s: no %s line" % (PIN, k))
    if not re.fullmatch(r"[0-9a-f]{40}", pin["commit"]):
        raise PinError("%s: commit must be a full 40-digit commit id" % PIN)
    if not re.fullmatch(r"[a-z_]+(,[a-z_]+)*", pin["actors"]):
        raise PinError("%s: actors must be short names separated by commas" % PIN)
    if not re.fullmatch(r"[0-9a-f]{64}|unrecorded", pin["package-sha256"]):
        raise PinError("%s: package-sha256 must be 64 hex digits or the word unrecorded" % PIN)
    return pin


def git(repo, *args, binary=False):
    """Run git in repo; returns (status, stdout)."""
    r = subprocess.run(["git", "-C", repo] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    return r.returncode, (r.stdout if binary else r.stdout.decode("utf-8", "replace").strip())


def has_commit(repo, commit):
    rc, kind = git(repo, "cat-file", "-t", commit)
    return rc == 0 and kind == "commit"


def source_repo(root, pin, repo=None):
    """(repository holding the pinned commit, problems, notes). A given checkout (the argument, or PQC_ENCRYPT_ROOT) is
    only read. Without one, BEES's own copy under build/ is used, and the commit is fetched into it when it is missing."""
    given = repo or os.environ.get("PQC_ENCRYPT_ROOT")
    if given:
        if not os.path.isdir(given):
            return None, ["no PQC_encrypt checkout at %s" % given], []
        if not has_commit(given, pin["commit"]):
            return None, ["the checkout at %s does not hold the pinned commit %s (fetch it there)"
                          % (given, pin["commit"][:12])], []
        notes = ["using the checkout at %s (only its commit %s is read)" % (given, pin["commit"][:12])]
        return given, [], notes
    own = os.path.join(root, "build", "pqc_encrypt", "repo")
    if not os.path.isdir(own):
        os.makedirs(own)
        subprocess.run(["git", "init", "--quiet", "--bare", own], check=True)
    if has_commit(own, pin["commit"]):
        return own, [], []
    r = subprocess.run(["git", "-C", own, "fetch", "--quiet", "--depth", "1", pin["repository"], pin["commit"]],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    if r.returncode != 0 or not has_commit(own, pin["commit"]):
        tail = r.stdout.decode("utf-8", "replace").strip().split("\n")[-1:]
        return None, ["cannot fetch commit %s from %s: %s (or set PQC_ENCRYPT_ROOT to a checkout that holds it)"
                      % (pin["commit"][:12], pin["repository"], " ".join(tail))], []
    return own, [], ["fetched commit %s from %s" % (pin["commit"][:12], pin["repository"])]


def check(root=ROOT, repo=None):
    """(problems, notes) for the pin and the commit it names."""
    try:
        pin = read_pin(root)
    except PinError as e:
        return [str(e)], []
    _, problems, notes = source_repo(root, pin, repo)
    if not problems and pin["package-sha256"] == "unrecorded":
        notes.append("the pin records no package digest yet (bees_pqc.py package --record)")
    return problems, notes


def package_digest(directory):
    """(digest, [(name, sha256)]) of a package directory: every file but the manifest, by name."""
    files = []
    for name in sorted(os.listdir(directory)):
        path = os.path.join(directory, name)
        if name == MANIFEST or not os.path.isfile(path):
            continue
        with open(path, "rb") as f:
            files.append((name, hashlib.sha256(f.read()).hexdigest()))
    h = hashlib.sha256()
    for name, digest in files:
        h.update(("%s\0%s\n" % (name, digest)).encode("utf-8"))
    return h.hexdigest(), files


def export_commit(repo, commit, dest):
    """The files of one commit, written to dest (git archive: the checkout's working files are not read)."""
    rc, tar_bytes = git(repo, "archive", "--format=tar", commit, binary=True)
    if rc != 0:
        return False
    with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as tar:
        tar.extractall(dest, filter="data")
    return True


def package(out, root=ROOT, repo=None, record=False):
    """Write the hosted package of the pinned commit to out. Returns (problems, notes)."""
    problems, notes = check(root, repo)
    if problems:
        return problems, notes
    pin = read_pin(root)
    repo, _, _ = source_repo(root, pin, repo)
    work = tempfile.mkdtemp(prefix="bees_pqc_")
    try:
        if not export_commit(repo, pin["commit"], os.path.join(work, "src")):
            return ["git archive of %s failed in %s" % (pin["commit"][:12], repo)], notes
        tool = os.path.join(work, "src", "tools", "package.py")
        if not os.path.isfile(tool):
            return ["the pinned commit has no tools/package.py"], notes
        staged = os.path.join(work, "out")
        r = subprocess.run([sys.executable, tool, "--target", "hosted", "--actors", pin["actors"], "--out", staged],
                           cwd=os.path.join(work, "src"), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if r.returncode != 0 or not os.path.isdir(staged):
            tail = r.stdout.decode("utf-8", "replace").strip().split("\n")[-5:]
            return ["PQC_encrypt's tools/package.py failed for actors %s: %s" % (pin["actors"], " | ".join(tail))], notes
        digest, files = package_digest(staged)
        if not files:
            return ["PQC_encrypt's tools/package.py wrote no files"], notes
        if record:
            write_digest(root, digest)
            notes.append("recorded package-sha256 %s in %s" % (digest, PIN))
        elif pin["package-sha256"] == "unrecorded":
            problems.append("the pin records no package digest; this package's is %s (bees_pqc.py package --record)" % digest)
        elif digest != pin["package-sha256"]:
            problems.append("the package's digest is %s, the pin says %s: the pinned commit or actors changed without "
                            "--record, or the packaging tool gives different files here" % (digest, pin["package-sha256"]))
        if problems:
            return problems, notes
        if os.path.isdir(out):
            shutil.rmtree(out)
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        shutil.copytree(staged, out)
        with open(os.path.join(out, MANIFEST), "w", encoding="utf-8") as f:
            f.write("# Written by tools/bees_pqc.py. Do not edit: the package is made again from tools/pqc_encrypt.pin.\n")
            f.write("repository %s\ncommit %s\nactors %s\npackage-sha256 %s\n"
                    % (pin["repository"], pin["commit"], pin["actors"], digest))
            for name, d in files:
                f.write("file %s %s\n" % (d, name))
        notes.append("wrote %d files to %s" % (len(files), out))
        return problems, notes
    finally:
        shutil.rmtree(work, ignore_errors=True)


def find_compiler(root):
    """SILICA_COMPILER, else the silica command line's compiler, else the sibling Silica checkout's; None when none."""
    home = os.environ.get("SILICA_HOME") or os.path.join(os.path.expanduser("~"), ".silica")
    for c in (os.environ.get("SILICA_COMPILER"), os.path.join(home, "bin", "silica-compiler"),
              os.path.join(os.path.dirname(root), "silica", "binaries", "silica-compiler")):
        if c and os.access(c, os.X_OK):
            return c
    return None


SELFTESTS = ("session_actor_kat", "signer_actor_kat")


def selftest(tests, root=ROOT, repo=None, compiler=None):
    """Build and run PQC_encrypt's own tests of the pinned commit against BEES's package. Returns (problems, notes)."""
    problems, notes = check(root, repo)
    if problems:
        return problems, notes
    pin = read_pin(root)
    given = repo
    repo, _, _ = source_repo(root, pin, repo)
    compiler = compiler or find_compiler(root)
    if not compiler:
        return ["no Silica compiler found: install the silica command line, or set SILICA_COMPILER"], notes
    work = os.path.join(root, "build", "pqc_encrypt", "selftest")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    if not export_commit(repo, pin["commit"], work):
        return ["git archive of %s failed in %s" % (pin["commit"][:12], repo)], notes
    # BEES's package in the place the tests' silica.config names (dist/hosted), instead of the commit's default package
    p2, n2 = package(os.path.join(work, "dist", "hosted"), root, given)
    if p2:
        return p2, notes
    notes.append("compiler %s" % os.path.basename(os.path.realpath(compiler)))
    env = dict(os.environ, SILICA_COMPILER=compiler)
    for t in tests:
        tdir = os.path.join(work, "tests", t)
        if not os.path.isfile(os.path.join(tdir, "expected.py")):
            problems.append("%s: the pinned commit has no such test" % t)
            continue
        with open(os.path.join(tdir, "build.log"), "wb") as log:
            b = subprocess.run([os.path.join(work, "tools", "build_app.sh"), tdir], cwd=work, env=env, stdout=log,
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


def write_digest(root, digest):
    path = os.path.join(root, PIN)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    text = re.sub(r"(?m)^package-sha256\s+\S+$", "package-sha256 " + digest, text)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    p = sub.add_parser("package")
    p.add_argument("--out", default=os.path.join(ROOT, "build", "pqc_encrypt", "hosted"))
    p.add_argument("--record", action="store_true")
    p = sub.add_parser("selftest")
    p.add_argument("tests", nargs="*", default=list(SELFTESTS))
    args = ap.parse_args()
    if args.cmd == "check":
        problems, notes = check()
    elif args.cmd == "selftest":
        problems, notes = selftest(args.tests)
    else:
        problems, notes = package(args.out, record=args.record)
    for n in notes:
        print("pqc: NOTE: " + n)
    for p in problems:
        print("pqc: " + p)
    if not problems:
        pin = read_pin()
        print("bees_pqc %s: ok (PQC_encrypt %s, actors %s)" % (args.cmd, pin["commit"][:12], pin["actors"]))
    else:
        print("bees_pqc %s: %d problem(s)" % (args.cmd, len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
