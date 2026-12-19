#!/usr/bin/env python3
"""The Silica compiler BEES uses: the latest release, as the silica command line installs it.

BEES pins no compiler (the owner's decision, 2026-12-12): on every platform it floats to the latest release of Silica.
The silica command line keeps that release in ~/.silica/bin (the compiler) and ~/.silica/stdlib (the standard library
sources of the same release), and tools/silica.mk uses them by default.

  bees_compiler.py update        `silica update` (the latest compiler and standard library for this machine), then record
  bees_compiler.py record        write the generation of the compiler in use on this platform's line of tools/silica.generation
  bees_compiler.py show          print the compiler in use, its generation, and what tools/silica.generation records

tools/silica.generation is a record, not a choice: one line for each platform, the generation BEES's trials were last run
with there. The bill of materials (tools/bees_bom.py) lists the compilers from it. Nothing compares a compiler with it
to refuse a build. The compiler in use: SILICA_COMPILER, else ~/.silica/bin/silica-compiler (SILICA_HOME), else
../silica/binaries/silica-compiler on a machine without the command line. Exit status 0, or 1 when there is no compiler.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GENERATIONS = "tools/silica.generation"
NAME = re.compile(r"silica-(\d+)-([A-Za-z0-9_]+-[A-Za-z0-9_]+)$")


def home():
    return os.environ.get("SILICA_HOME") or os.path.join(os.path.expanduser("~"), ".silica")


def find_compiler(root=ROOT):
    for c in (os.environ.get("SILICA_COMPILER"), os.path.join(home(), "bin", "silica-compiler"),
              os.path.join(os.path.dirname(root), "silica", "binaries", "silica-compiler")):
        if c and os.access(c, os.X_OK):
            return c
    return None


def generation(compiler):
    """silica-NNNNNN-PLATFORM of a compiler (the name its link points at, or its own), or None."""
    name = os.path.basename(os.path.realpath(compiler))
    return name if NAME.match(name) else None


def recorded(root=ROOT):
    """{platform: generation} of tools/silica.generation."""
    out = {}
    try:
        with open(os.path.join(root, GENERATIONS), encoding="utf-8") as f:
            for line in f:
                m = NAME.match(line.strip())
                if m:
                    out[m.group(2)] = line.strip()
    except OSError:
        pass
    return out


def record(root=ROOT, compiler=None):
    """Write the compiler's generation on its platform's line. Returns (problems, notes)."""
    compiler = compiler or find_compiler(root)
    if not compiler:
        return ["no Silica compiler found: install the silica command line "
                "(https://github.com/Silica-Language-and-Compiler/silica-cli)"], []
    gen = generation(compiler)
    if not gen:
        return ["%s is not named silica-NNNNNN-PLATFORM, so its generation is not known" % compiler], []
    platform = NAME.match(gen).group(2)
    have = recorded(root)
    if have.get(platform) == gen:
        return [], ["%s already records %s" % (GENERATIONS, gen)]
    path = os.path.join(root, GENERATIONS)
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().split("\n")
    except OSError:
        lines = []
    done = False
    for i, line in enumerate(lines):
        m = NAME.match(line.strip())
        if m and m.group(2) == platform:
            lines[i], done = gen, True
    if not done:
        lines = [x for x in lines if x.strip()] + [gen, ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    was = have.get(platform)
    return [], ["%s: %s (was %s). Run the trials, then `python3 tools/bees_bom.py generate`, and commit"
                % (GENERATIONS, gen, was or "not recorded")]


def update(root=ROOT, silica=None):
    silica = silica or shutil.which("silica") or os.path.join(home(), "bin", "silica")
    if not os.access(silica, os.X_OK):
        return ["the silica command line is not installed (https://github.com/Silica-Language-and-Compiler/silica-cli)"], []
    r = subprocess.run([silica, "update"], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if r.returncode != 0:
        return ["silica update failed: " + " | ".join(r.stdout.decode("utf-8", "replace").strip().split("\n")[-4:])], []
    return record(root, os.path.join(home(), "bin", "silica-compiler"))


def show(root=ROOT):
    compiler = find_compiler(root)
    if not compiler:
        return ["no Silica compiler found: install the silica command line"], []
    gen = generation(compiler) or "unknown"
    m = NAME.match(gen)
    last = recorded(root).get(m.group(2)) if m else None
    note = "compiler %s, generation %s" % (compiler, gen)
    if last and last != gen:
        note += "; the trials were last recorded with %s (`python3 tools/bees_compiler.py record` records this one)" % last
    elif not last:
        note += "; %s records none for this platform" % GENERATIONS
    return [], [note]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=("update", "record", "show"))
    args = ap.parse_args()
    problems, notes = {"update": update, "record": record, "show": show}[args.cmd]()
    for n in notes:
        print("compiler: " + n)
    for p in problems:
        print("compiler: FAIL: " + p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
