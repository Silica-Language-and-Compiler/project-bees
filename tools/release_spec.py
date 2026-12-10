#!/usr/bin/env python3
# Stages a project-bees release: the library's .silica modules, and the specification of how to
# use them.
#
#   python3 tools/release_spec.py --version v0.1.0 --stage dist/project-bees
#
# --stage empties DIR, copies every module under src/ into it (keeping their paths relative to
# src/, and leaving out the test folders src/*_test/), and writes DIR/project-bees.md: how to
# install and use the library, then every module with its exports, its uses and the comment
# block that opens it. The release workflow zips DIR, so the zip and the Markdown always list
# the same modules.
import argparse
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")

MODULE_RE = re.compile(r"^module\s+([A-Za-z_][A-Za-z0-9_]*)\s*;")
EXPORT_RE = re.compile(r"^export\s+(.+?)\s*;")
USE_RE = re.compile(r"^use\s+(.+?)\s*;")
COMMENT_RE = re.compile(r"^//\s?(.*)$")
NOTE_LINES = 30


def find_modules():
    """Every .silica file under src/, sorted, skipping the test folders."""
    found = []
    for dirpath, dirnames, filenames in os.walk(SRC):
        dirnames[:] = sorted(d for d in dirnames if not d.endswith("_test"))
        for name in sorted(filenames):
            if name.endswith(".silica"):
                found.append(os.path.join(dirpath, name))
    return sorted(found, key=lambda p: os.path.relpath(p, SRC))


def split_names(text):
    return [part.strip() for part in text.split(",") if part.strip()]


def describe(path):
    """The module's name, exports, uses and the comment block that opens it."""
    with open(path, encoding="utf-8") as handle:
        lines = handle.read().splitlines()

    name = os.path.splitext(os.path.basename(path))[0]
    module_line = None
    for index, line in enumerate(lines):
        match = MODULE_RE.match(line)
        if match:
            name = match.group(1)
            module_line = index
            break

    exports, uses = [], []
    for line in lines:
        match = EXPORT_RE.match(line)
        if match:
            exports += split_names(match.group(1))
        match = USE_RE.match(line)
        if match:
            uses += split_names(match.group(1))

    notes = []
    if module_line is not None:
        index = module_line + 1
        while index < len(lines) and not lines[index].strip():
            index += 1
        while index < len(lines) and len(notes) < NOTE_LINES:
            match = COMMENT_RE.match(lines[index])
            if not match:
                break
            notes.append(match.group(1))
            index += 1

    return {
        "name": name,
        "path": os.path.relpath(path, SRC),
        "exports": exports,
        "uses": uses,
        "notes": notes,
    }


INTRO = """\
# project-bees {version}

project-bees is the BEES shim for Silica: a library of `.silica` modules for BEAM-style
actors, the TRUST and TEMPUS networking modes, and balancing actors across cores. Its
scope and status are in the project README. The library has no `main`, and each module is
built through a program that uses it. The API is not yet stable.

## Install

Run these in the folder of the program that uses the library. They put the modules in
`ext/project-bees/`:

```bash
silica install Silica-Language-and-Compiler/project-bees                 # the latest release
silica install Silica-Language-and-Compiler/project-bees -v {version}    # this release
```

## Use

`silica build <folder>` compiles every `.silica` file under the folder, so the modules in
`ext/project-bees/` are part of your program. A module is named by its file name. Bring one
into a file with `use <module>;`, and call the names it exports. An export is written
`name/arity`: the name and the number of arguments.

Modules whose names start with `dangerous_` hold the foreign-function and transport edges.
Their rules are in the project README and in `src/README.md`, which is not part of the
release.

## Modules

{count} modules in this release.
"""


def module_section(info):
    lines = ["### {}".format(info["name"]), "", "- File: `{}`".format(info["path"])]
    if info["uses"]:
        lines.append("- Uses: " + ", ".join("`{}`".format(u) for u in info["uses"]))
    if info["exports"]:
        lines.append("- Exports: " + ", ".join("`{}`".format(e) for e in info["exports"]))
    else:
        lines.append("- Exports: none (the module is used by the others)")
    if info["notes"]:
        lines.append("")
        lines.extend("> " + note if note else ">" for note in info["notes"])
    lines.append("")
    return "\n".join(lines)


def stage(version, out_dir):
    modules = find_modules()
    if not modules:
        sys.exit("no .silica modules under {}".format(SRC))

    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir)
    infos = []
    for path in modules:
        rel = os.path.relpath(path, SRC)
        dest = os.path.join(out_dir, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(path, dest)
        infos.append(describe(path))

    text = INTRO.format(version=version, count=len(infos))
    text += "\n" + "\n".join(module_section(info) for info in infos)
    with open(os.path.join(out_dir, "project-bees.md"), "w", encoding="utf-8") as handle:
        handle.write(text)
    print("staged {} modules and project-bees.md in {}".format(len(infos), out_dir))


def main():
    parser = argparse.ArgumentParser(description="Stage a project-bees release (modules and specification).")
    parser.add_argument("--version", default="dev", help="the release tag, for the specification")
    parser.add_argument("--stage", required=True, help="folder to stage the release in (emptied first)")
    args = parser.parse_args()
    stage(args.version, os.path.abspath(args.stage))


if __name__ == "__main__":
    main()
