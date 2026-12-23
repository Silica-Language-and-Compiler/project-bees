#!/usr/bin/env python3
"""PQC_encrypt as BEES uses it: the latest release, installed into ext/ by the silica command line.

BEES does not pin PQC_encrypt: it floats to the latest release (the owner's decision, 2026-12-12). `make ext` asks the
silica command line for the latest release, which downloads the zip, checks it against the release's published SHA-256,
refuses a package that has no cryptographic bill of materials, unpacks it into ext/PQC_encrypt and writes the release
it installed into silica.bom. So the line in silica.bom is a record of the release BEES was last built and run with,
written by the command line and committed; it is not a choice of version. ext/ is not in git.

ONLY WHAT BEES USES. BEES does not compile the release's ready-made package (dist/), which has every actor. It has the
release's own tools/package.py make one with the actors a program names and nothing else (PQC_encrypt's
docs/minimal-core.md, "Take only what you need"), into build/pqc_encrypt/package/<platform>/<actors>, which is not in
git. A TRUST node uses two: session (PQNoise pqKK, the identities and the key store behind them) and hasher (SHA-512,
for fingerprints). TEMPUS will add signer (ML-DSA-87, for the producer's tokens) and nothing else. BEES asks for no
other actor, and `prepare` refuses one: kem, key_deriver and cipher are for a protocol a program builds itself, which
BEES does not do, and partner and controller are PQC_encrypt's own trust model and frames, where BEES has its own
(development-plan/semp-pqnoise.md, section 14.10). BEAM mode uses none of it: it keeps OpenSSL TLS.

A CHECKOUT IN PLACE OF THE RELEASE. When ext/PQC_encrypt is a symbolic link to a PQC_encrypt checkout, BEES uses the
checkout as it stands (`ln -s ../../PQC_encrypt ext/PQC_encrypt`): `check` passes with a note, `install` installs
nothing, and nothing here writes into the checkout. This is for the time PQC_encrypt is being changed for BEES (the
owner, 2026-12-12: temporary); take the link away and run `make ext` to return to the latest release.

  bees_pqc.py check              silica.bom records a release of PQC_encrypt, and ext/PQC_encrypt holds exactly that
                                 release with its package and its CBOM (run `make ext` when it does not). Asks nothing
                                 of the network, so it does not say whether a newer release exists
  bees_pqc.py install            move to the latest release with `silica install` (make ext): ext/PQC_encrypt and the
                                 line in silica.bom, and the release's version in BEES's CBOM. Needs the network and
                                 the silica command line: on PATH, or in ~/.silica/bin (SILICA_HOME)
  bees_pqc.py prepare LEAF       make a trial leaf ready to compile and link a package (see prepare below): the
                                 package is made with the actors of --actors (default: session,hasher); LEAF/lib gets
                                 links to its modules and to the modules of Silica's standard library it needs, and
                                 LEAF/dangerous_exposure_source the sidecars and archives of the foreign functions
                                 behind the key store and the (:tcp) carrier. --tpm-from-env (Linux): the key store's
                                 foreign functions are built to take their TPM from PQC_TPM_TCTI, as a test needs for
                                 a software TPM; a program for use is built without it and uses the machine's TPM
  bees_pqc.py package            make the package alone and print its folder (--actors as above)
  bees_pqc.py forget STORE...    remove key stores a trial run left: each file, and on macOS its keys in the Keychain
                                 (the release's own tools/forget_test_store.py)
  bees_pqc.py selftest [TEST...] build and run PQC_encrypt's own actor tests of the installed release with the compiler
                                 BEES uses: by default session_actor_kat (the PQNoise handshakes and sessions) and
                                 signer_actor_kat (ML-DSA-87). Slow: the package is compiled once for each test. The
                                 work is done in a copy, build/pqc_encrypt/selftest, so ext/ stays as installed.

The compiler of `selftest`: SILICA_COMPILER, else the one the silica command line installed, else
../silica/binaries/silica-compiler. Silica's standard library sources, for `selftest` and `prepare`: SILICA_STDLIB, else
the ones the silica command line installed (~/.silica/stdlib), else ../silica/compiler/stdlib. They must be the ones of
the compiler in use. Exit status 0 when all is as listed, 1 otherwise.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BOM = "silica.bom"
CBOM = "contract/cbom.cdx.json"
NAME = "PQC_encrypt"
EXT = "ext/" + NAME
# the release's tool that makes a package with the actors a program names (PQC_encrypt's docs/packaging.md)
PACKAGER = EXT + "/tools/package.py"
# where BEES's packages are made: PACKAGES/<platform>/<actors joined by +>; every one has the root dangerous_PqcEncrypt
PACKAGES = "build/pqc_encrypt/package"
# the actors BEES may ask for, and the ones it asks for when a leaf names none (see ONLY WHAT BEES USES above)
ACTORS_ALLOWED = ("session", "hasher", "signer")
ACTORS = ("session", "hasher")
# what every hosted package has; the rest is in the package's own silica.config.lines
PACKAGE_FILES = ("pqc_encrypt_actors.silica", "silica.config.lines")
# the platform's pack in the release (platforms/<name>), by sys.platform
PLATFORM_PACKS = {"darwin": "macos-applesilicon", "linux": "linux"}
LINKS_LIST = ".pqc_links"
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


def linked_checkout(root=ROOT):
    """Where ext/PQC_encrypt points when it is a symbolic link to a checkout someone is working in, else None. The silica
    command line leaves such a link alone, and so does BEES: the checkout is used as it stands."""
    path = os.path.join(root, EXT)
    return os.path.realpath(path) if os.path.islink(path) else None


def check(root=ROOT):
    """(problems, notes)."""
    try:
        source, _ = dependency(root)
    except BomError as e:
        return [str(e)], []
    notes = []
    checkout = linked_checkout(root)
    if checkout:
        if not os.path.isdir(checkout):
            return ["%s is a link to %s, which is not there" % (EXT, checkout)], []
        notes.append("%s is a link to the checkout %s, used as it stands: not the release %s records (%s)"
                     % (EXT, checkout, BOM, source))
    else:
        have = installed_source(root)
        if have is None:
            return ["%s is not installed (make ext)" % EXT], []
        if have != source:
            return ["%s holds %s, %s lists %s (make ext)" % (EXT, have, BOM, source)], []
    problems = []
    if not os.path.isfile(os.path.join(root, PACKAGER)):
        problems.append("%s is missing (make ext)" % PACKAGER)
    if not os.path.isfile(os.path.join(root, EXT, "contract", "cbom.cdx.json")):
        problems.append("%s has no contract/cbom.cdx.json" % EXT)
    return problems, notes


def lines_of(path):
    try:
        with open(path, encoding="utf-8") as f:
            return [ln.strip() for ln in f if ln.strip()]
    except OSError:
        return []


def platform_name():
    """The platform, as the release's tools/package.py names it (--platform)."""
    if sys.platform == "darwin":
        return "macos-applesilicon"
    return "linux-aarch64" if os.uname().machine in ("aarch64", "arm64") else "linux-x86_64"


def package(root=ROOT, actors=ACTORS):
    """Make the package with these actors and nothing else, with the release's own tool. Returns (folder, problems).

    The folder is PACKAGES/<platform>/<actors>. The tool writes into a folder beside it, and a file is replaced only
    when what was made differs, so a package that has not changed keeps its files' times and nothing is compiled again
    for it. The tool is run without leaving anything in ext/ (python3 -B), which may be a link to a checkout.
    """
    actors = [a for a in ACTORS_ALLOWED if a in actors] + sorted(a for a in actors if a not in ACTORS_ALLOWED)
    extra = [a for a in actors if a not in ACTORS_ALLOWED]
    if extra or not actors:
        return None, ["BEES uses only these actors of PQC_encrypt: %s; asked for: %s (tools/bees_pqc.py, ONLY WHAT BEES USES)"
                      % (", ".join(ACTORS_ALLOWED), ", ".join(extra) or "none")]
    tool = os.path.join(root, PACKAGER)
    if not os.path.isfile(tool):
        return None, ["%s is missing (make ext)" % PACKAGER]
    out = os.path.join(root, PACKAGES, platform_name(), "+".join(actors))
    # a folder of this call's own: two trials are made ready at one time (tools/run_all_trials.py)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    hold = tempfile.mkdtemp(prefix=os.path.basename(out) + ".new.", dir=os.path.dirname(out))
    new = os.path.join(hold, "package")
    r = subprocess.run([sys.executable, "-B", tool, "--target", "hosted", "--platform", platform_name(),
                        "--actors", ",".join(actors), "--out", new], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    made = sorted(os.listdir(new)) if os.path.isdir(new) else []
    missing = [f for f in PACKAGE_FILES if f not in made]
    if r.returncode != 0 or missing:
        shutil.rmtree(hold, ignore_errors=True)
        return None, ["%s did not make a package with %s: %s" % (PACKAGER, ", ".join(actors),
                      r.stdout.decode("utf-8", "replace").strip()[-300:] or "missing " + ", ".join(missing))]
    os.makedirs(out, exist_ok=True)
    for f in sorted(os.listdir(out)):
        if f not in made:
            try:
                os.unlink(os.path.join(out, f))
            except FileNotFoundError:
                pass
    for f in made:
        with open(os.path.join(new, f), "rb") as g:
            data = g.read()
        old = os.path.join(out, f)
        if os.path.isfile(old):
            with open(old, "rb") as g:
                if g.read() == data:
                    continue
        os.replace(os.path.join(new, f), old)   # whole or not at all: another call may be reading it
    shutil.rmtree(hold, ignore_errors=True)
    return out, []


def find_stdlib(root):
    """SILICA_STDLIB, else the silica command line's standard library sources, else the sibling checkout's; or None."""
    home = os.environ.get("SILICA_HOME") or os.path.join(os.path.expanduser("~"), ".silica")
    for d in (os.environ.get("SILICA_STDLIB"), os.path.join(home, "stdlib"),
              os.path.join(os.path.dirname(root), "silica", "compiler", "stdlib")):
        if d and os.path.isfile(os.path.join(d, "Supervisor.silica")):
            return d
    return None


def prepare(leaf, root=ROOT, stdlib=None, cc=None, extra=(), actors=ACTORS, tpm_from_env=False):
    """Make the trial leaf ready to compile and link a package with these actors. Returns (problems, notes).

    The package is made first (package above). LEAF/lib gets a link to every module of it (its silica.config.lines), to Supervisor.silica and to the
    modules of Silica's standard library the package needs (its stdlib.lines) and the leaf asks for (extra, e.g.
    dangerous_tcp_carrier.silica). LEAF/dangerous_exposure_source gets the sidecars of the foreign functions (Silica's
    own under sockets/, the platform pack's under their own folder) and, under lib/, their archives, built here from
    the C sources beside the sidecars. Links an earlier call made and this one does not are removed (LEAF/lib/.pqc_links
    lists them), so a leaf follows the package when the release or its actors change. With tpm_from_env the C sources
    are compiled with -DPQC_TPM_TCTI_FROM_ENV: on Linux the key store then takes its TPM from the environment variable
    PQC_TPM_TCTI (a software TPM, for a test). Without it a program uses the machine's TPM whatever its environment says.
    """
    problems, notes = check(root)
    if problems:
        return problems, notes
    stdlib = stdlib or find_stdlib(root)
    if not stdlib:
        return ["no Silica standard library sources found: install the silica command line, or set SILICA_STDLIB"], notes
    pkg, problems = package(root, actors)
    if problems:
        return problems, notes
    want = {}  # link name in lib/ -> target
    for f in lines_of(os.path.join(pkg, "silica.config.lines")):
        want[f] = os.path.join(pkg, f)
    for f in ["Supervisor.silica"] + lines_of(os.path.join(pkg, "stdlib.lines")) + list(extra):
        want[f] = os.path.join(stdlib, f)
    missing = [t for t in want.values() if not os.path.isfile(t)]
    if missing:
        return ["missing: " + ", ".join(sorted(missing))], notes
    lib = os.path.join(leaf, "lib")
    os.makedirs(lib, exist_ok=True)
    for old in lines_of(os.path.join(lib, LINKS_LIST)):
        if old not in want and os.path.islink(os.path.join(lib, old)):
            os.unlink(os.path.join(lib, old))
    for name, target in sorted(want.items()):
        link = os.path.join(lib, name)
        if os.path.islink(link):
            os.unlink(link)
        elif os.path.exists(link):
            return ["%s is a file of the leaf's own; the package has a module of that name" % link], notes
        os.symlink(target, link)
    with open(os.path.join(lib, LINKS_LIST), "w", encoding="utf-8") as f:
        f.write("".join(n + "\n" for n in sorted(want)))
    # the foreign functions: sidecars by folder, then an archive for each link_library a sidecar names
    des = os.path.join(leaf, "dangerous_exposure_source")
    folders = {"sockets": os.path.join(stdlib, "net")}
    pack = os.path.join(root, EXT, "platforms", PLATFORM_PACKS.get(sys.platform, ""), "dangerous_exposure_source")
    if os.path.isdir(pack):
        for d in sorted(os.listdir(pack)):
            folders[d] = os.path.join(pack, d)
    cc = cc or os.environ.get("CC") or "cc"
    # Nothing is written through a symbolic link: a leaf whose dangerous_exposure_source (or a folder of it) is a link
    # to a shared directory would have its sidecars and archives written there, over that directory's own files (a
    # leaf of the TLS form links native/dangerous_exposure_source, whose `sockets` is the language's stdlib folder).
    for d in [des, os.path.join(des, "lib")] + [os.path.join(des, f) for f in sorted(folders)]:
        if os.path.islink(d):
            return ["%s is a symbolic link: a leaf that uses PQC_encrypt has a dangerous_exposure_source directory of "
                    "its own (remove the link; the directory is made here)" % d], notes
    os.makedirs(os.path.join(des, "lib"), exist_ok=True)
    for folder, src in sorted(folders.items()):
        os.makedirs(os.path.join(des, folder), exist_ok=True)
        for meta in sorted(f for f in os.listdir(src) if f.endswith(".meta")):
            link = os.path.join(des, folder, meta)
            if os.path.islink(link) or os.path.exists(link):
                os.unlink(link)
            os.symlink(os.path.join(src, meta), link)
            with open(os.path.join(src, meta), encoding="utf-8") as f:
                names = re.findall(r'^\s*link_library:\s*"([^"]+)"', f.read(), re.M)
            for name in names:
                c = os.path.join(src, name + ".c")
                if not os.path.isfile(c):
                    continue
                obj = os.path.join(des, "lib", name + ".o")
                archive = os.path.join(des, "lib", "lib%s.a" % name)
                cflags = os.environ.get("CFLAGS", "").split()  # the platform's, e.g. the macOS version to build for
                if tpm_from_env:
                    cflags.append("-DPQC_TPM_TCTI_FROM_ENV")
                for cmd in ([cc, "-O2"] + cflags + ["-c", c, "-o", obj], ["ar", "rcs", archive, obj]):
                    if os.path.exists(archive) and cmd[0] == "ar":
                        os.unlink(archive)
                    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                    if r.returncode != 0:
                        return ["%s failed: %s" % (" ".join(cmd[:3]), r.stdout.decode("utf-8", "replace").strip()[-300:])], notes
                os.unlink(obj)
    notes.append("%s: %d modules linked, package %s, standard library %s"
                 % (os.path.relpath(leaf, root), len(want), os.path.relpath(pkg, root), stdlib))
    return problems, notes


def forget(stores, root=ROOT, tool=None):
    """Remove key stores a run left (the release's own tool: the file, and on macOS its keys in the Keychain)."""
    tool = tool or os.path.join(root, EXT, "tools", "forget_test_store.py")
    if not os.path.isfile(tool):
        return ["%s is missing (make ext)" % os.path.relpath(tool, root)], []
    problems = []
    for s in stores:
        r = subprocess.run([sys.executable, tool, s], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if r.returncode != 0 or os.path.exists(s):
            problems.append("%s was not removed: %s" % (s, r.stdout.decode("utf-8", "replace").strip()[-200:]))
    return problems, []


def find_silica():
    home = os.environ.get("SILICA_HOME") or os.path.join(os.path.expanduser("~"), ".silica")
    own = os.path.join(home, "bin", "silica")
    return shutil.which("silica") or (own if os.access(own, os.X_OK) else None)


def record_in_cbom(root, source):
    """Write the release's version into BEES's CBOM, where PQC_encrypt is a library component. True when it changed."""
    path = os.path.join(root, CBOM)
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return False
    version = source.split("@v")[-1]
    new = re.sub(r'("bom-ref":\s*"lib/pqc-encrypt",\s*"name":\s*"PQC_encrypt",\s*"version":\s*")[^"]*(")',
                 lambda m: m.group(1) + version + m.group(2), text, count=1)
    if new == text:
        return False
    with open(path, "w", encoding="utf-8") as f:
        f.write(new)
    return True


def install(root=ROOT, silica=None):
    """Move to the latest release with the silica command line, which writes it into silica.bom. Returns (problems, notes)."""
    try:
        before, _ = dependency(root)
    except BomError as e:
        return [str(e)], []
    if linked_checkout(root):
        problems, notes = check(root)
        return problems, notes + ["nothing was installed: take the link away to go back to the latest release"]
    silica = silica or find_silica()
    if not silica:
        return ["the silica command line is not installed (https://github.com/Silica-Language-and-Compiler/silica-cli)"], []
    repo = before.split("@")[0]
    r = subprocess.run([silica, "install", repo], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if r.returncode != 0:
        tail = r.stdout.decode("utf-8", "replace").strip().split("\n")[-4:]
        return ["silica install %s failed: %s" % (repo, " | ".join(tail))], []
    try:
        after, _ = dependency(root)
    except BomError as e:
        return [str(e)], []
    problems, notes = check(root)
    if after == before:
        notes.append("%s is the latest release; %s holds it" % (after, EXT))
    else:
        notes.append("moved from %s to %s, the latest release: %s and %s say so now. Run the trials that use it, then "
                     "`python3 tools/bees_bom.py generate` and `python3 tools/check_cbom.py`, and commit"
                     % (before, after, BOM, EXT))
    if record_in_cbom(root, after):
        notes.append("%s: PQC_encrypt's version is now %s" % (CBOM, after.split("@v")[-1]))
    return problems, notes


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
    stdlib = find_stdlib(root)
    if stdlib:
        env["SILICA_STDLIB"] = stdlib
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
        # a test begins from no key store and leaves none (the release's Makefile does the same)
        store = os.path.join(tdir, "pqc_keys.sildat")
        forget([store], root, os.path.join(work, "tools", "forget_test_store.py"))
        try:
            run = subprocess.run([os.path.join(tdir, t)], cwd=tdir, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, timeout=600)
        except subprocess.TimeoutExpired:
            problems.append("%s: did not end within 600 s" % t)
            continue
        finally:
            forget([store], root, os.path.join(work, "tools", "forget_test_store.py"))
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
    p = sub.add_parser("prepare")
    p.add_argument("leaf")
    p.add_argument("--stdlib-module", action="append", default=[], help="one more module of Silica's standard library")
    p.add_argument("--actors", default=",".join(ACTORS), help="the actors of the package, by short name (default: %(default)s)")
    p.add_argument("--tpm-from-env", action="store_true", help="Linux, tests: the key store takes its TPM from PQC_TPM_TCTI")
    p = sub.add_parser("package")
    p.add_argument("--actors", default=",".join(ACTORS), help="the actors of the package, by short name (default: %(default)s)")
    p = sub.add_parser("forget")
    p.add_argument("stores", nargs="+")
    args = ap.parse_args()
    if args.cmd == "check":
        problems, notes = check()
    elif args.cmd == "install":
        problems, notes = install()
    elif args.cmd == "prepare":
        problems, notes = prepare(os.path.abspath(args.leaf), extra=args.stdlib_module,
                                  actors=args.actors.replace(",", " ").split(), tpm_from_env=args.tpm_from_env)
    elif args.cmd == "package":
        folder, problems = package(actors=args.actors.replace(",", " ").split())
        notes = [folder] if folder else []
    elif args.cmd == "forget":
        problems, notes = forget(args.stores)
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
