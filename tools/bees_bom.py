#!/usr/bin/env python3
"""The bill of materials of BEES (contract/bom.cdx.json, CycloneDX 1.6): what BEES is built with and depends on.

The file is generated. Every entry is read from the file in this repository that decides it, and names that file in its
bees:source property, so the bill cannot say one thing while the build does another:

  the Silica compilers           tools/silica.generation, one line for each platform
  PQC_encrypt                    silica.bom (the release the silica command line installs into ext/); whether any
                                 source under src/ uses it yet is read from src/
  the cryptographic libraries    the library components of the CBOM (contract/cbom.cdx.json), so the two bills agree;
                                 OpenSSL's version is also compared with the minimum the TLS engine refuses below,
                                 and the CBOM's PQC_encrypt with the release silica.bom lists
  the example TEMPUS clients     the release each one's own build file or README names (Kotlin: the JDK; C#: .NET;
                                 Swift: the tools version; Rust: the edition and the crates of Cargo.lock; Python: the
                                 version and the cryptography package)

Not listed, because nothing in the repository pins them: the tools only trials use (Erlang/OTP, esptool, the Python that
runs tools/), and the C compiler and linker of the platform.

  bees_bom.py generate    write contract/bom.cdx.json (version raised by one, and dated, only when its content changes)
  bees_bom.py check       exit 1 when the file is missing or differs from what generate would write (run by `make kit`)
"""
import argparse
import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BOM = "contract/bom.cdx.json"
CBOM = "contract/cbom.cdx.json"
GENERATIONS = "tools/silica.generation"
SILICA_BOM = "silica.bom"
ENGINE = "native/tls/silica_bees_tls.c"
SERIAL = "urn:uuid:6f0d6c0e-6a52-4f0b-9c55-1b7a8f2a4d31"   # one bill, many versions: the serial number never changes
CLIENTS = "example_tempus_clients"


class BomError(Exception):
    pass


def read(root, rel):
    try:
        with open(os.path.join(root, rel), encoding="utf-8") as f:
            return f.read()
    except OSError as e:
        raise BomError("%s: cannot read: %s" % (rel, e))


def find(root, rel, pattern, what):
    """(match, line number) of the first line of rel that matches pattern; BomError when none does."""
    for n, line in enumerate(read(root, rel).split("\n"), 1):
        m = re.search(pattern, line)
        if m:
            return m, n
    raise BomError("%s: no line gives %s (looked for /%s/)" % (rel, what, pattern))


def props(**kv):
    return [{"name": "bees:" + k.replace("_", "-"), "value": v} for k, v in kv.items()]


def compilers(root):
    out = []
    for n, line in enumerate(read(root, GENERATIONS).split("\n"), 1):
        if not line.strip():
            continue
        m = re.fullmatch(r"silica-(\d+)-([a-z0-9_-]+)", line.strip())
        if not m:
            raise BomError("%s:%d: not a compiler generation: %s" % (GENERATIONS, n, line))
        out.append({
            "type": "application", "bom-ref": "tool/silica-compiler/" + m.group(2), "name": "Silica compiler",
            "version": m.group(1), "scope": "required",
            "description": "The Silica compiler generation BEES was last verified with on %s. It also writes the runtime "
                           "that is linked into every program." % m.group(2),
            "licenses": [{"license": {"id": "Apache-2.0"}}],
            "externalReferences": [{"type": "vcs", "url": "https://github.com/Silica-Language-and-Compiler/silica"}],
            "properties": props(platform=m.group(2), generation=line.strip(), source="%s:%d" % (GENERATIONS, n)),
        })
    if not out:
        raise BomError("%s: no compiler generation" % GENERATIONS)
    return out


def pqc_users(root):
    """The .silica and .part files under src/ that name PQC_encrypt's root module or one of its actors (a .part is
    pasted into a program's root unit; the .in files that such a file is written from are not counted twice)."""
    users = []
    for d, _, files in os.walk(os.path.join(root, "src")):
        for f in sorted(files):
            if f.endswith((".silica", ".part")):
                with open(os.path.join(d, f), encoding="utf-8", errors="replace") as h:
                    if re.search(r"\bPqcEncrypt@|\bdangerous_PqcEncrypt\b|:pqc_(session|signer|hasher|kem|cipher|key_deriver)\b", h.read()):
                        users.append(os.path.relpath(os.path.join(d, f), root))
    return sorted(users)


def pqc_encrypt(root):
    source, n = None, 0
    section = ""
    for i, line in enumerate(read(root, SILICA_BOM).split("\n"), 1):
        text = line.split("#", 1)[0].strip()
        if text.startswith("["):
            section = text
        m = re.fullmatch(r'PQC_encrypt\s*=\s*"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)@(v\d+\.\d+\.\d+)"', text)
        if m and section == "[dependencies]":
            source, n = m, i
    if source is None:
        raise BomError("%s: [dependencies] does not list PQC_encrypt as owner/repository@vX.Y.Z" % SILICA_BOM)
    repo, version = source.group(1), source.group(2)
    url = "https://github.com/" + repo
    users = pqc_users(root)
    status = ("used by %d source file(s) under src/: %s" % (len(users), ", ".join(users)) if users
              else "listed and installed; no source under src/ uses it yet")
    return {
        "type": "library", "bom-ref": "lib/pqc-encrypt", "name": "PQC_encrypt", "version": version.lstrip("v"),
        "scope": "required" if users else "excluded",
        "description": "The CNSA 2.0 algorithms and the PQNoise handshakes and sessions, in Silica. BEES compiles only "
                       "the actors it uses, in a package made from this release, which the silica command line installs into ext/PQC_encrypt "
                       "(checked against the release's SHA-256). Its own cryptographic bill of materials is "
                       "contract/cbom.cdx.json in the release.",
        "licenses": [{"license": {"id": "Apache-2.0"}}],
        "externalReferences": [
            {"type": "vcs", "url": url},
            {"type": "distribution", "url": "%s/releases/download/%s/PQC_encrypt.zip" % (url, version)}],
        "properties": props(release="%s@%s" % (repo, version), status=status, source="%s:%d" % (SILICA_BOM, n)),
    }


def crypto_libraries(root, pqc_version):
    """The CBOM's library components, as they stand there, and the check of OpenSSL's version against the engine."""
    try:
        cbom = json.loads(read(root, CBOM))
    except ValueError as e:
        raise BomError("%s: not JSON: %s" % (CBOM, e))
    libs = [dict(c) for c in cbom.get("components", []) if c.get("type") == "library"]
    # PQC_encrypt is in both bills. This one takes it from silica.bom (pqc_encrypt above); the CBOM's entry must name
    # the same release.
    for c in libs:
        if c.get("bom-ref") == "lib/pqc-encrypt" and c.get("version") != pqc_version:
            raise BomError("%s says PQC_encrypt %s, but %s lists %s: bring them in step"
                           % (CBOM, c.get("version"), SILICA_BOM, pqc_version))
    libs = [c for c in libs if c.get("bom-ref") != "lib/pqc-encrypt"]
    m, n = find(root, ENGINE, r"OPENSSL_VERSION_NUMBER\s*<\s*0x([0-9A-Fa-f]{8})L", "the OpenSSL minimum")
    v = int(m.group(1), 16)
    minimum = "%d.%d.%d" % (v >> 28, (v >> 20) & 0xFF, (v >> 4) & 0xFF)
    for c in libs:
        planned = any(p.get("name") == "bees:status" and "planned" in p.get("value", "") for p in c.get("properties", []))
        c["scope"] = "excluded" if planned else "required"
        src = CBOM
        if c.get("name") == "OpenSSL":
            if c.get("version") != minimum:
                raise BomError("%s says OpenSSL %s, but %s:%d refuses below %s: bring them in step"
                               % (CBOM, c.get("version"), ENGINE, n, minimum))
            src = "%s; %s:%d" % (CBOM, ENGINE, n)
        c["properties"] = list(c.get("properties", [])) + props(source=src)
    return libs


def client_tools(root):
    out = []

    def tool(ref, name, version, rule, rel, n, description, kind="application"):
        out.append({"type": kind, "bom-ref": ref, "name": name, "version": version, "scope": "optional",
                    "description": description,
                    "properties": props(version_rule=rule, used_by=os.path.dirname(rel).split("/lib")[0],
                                        source="%s:%d" % (rel, n))})

    rel = CLIENTS + "/kotlin/Makefile"
    m, n = find(root, rel, r'-ge (\d+) \]', "the JDK release")
    tool("tool/jdk", "Java Development Kit", m.group(1), "release %s or later, refused when older" % m.group(1), rel, n,
         "Builds and runs the Kotlin example TEMPUS client (tempus/2): ML-KEM-1024, AES-256-GCM, SHA-512 and HMAC are the JDK's. "
         "The client also calls the installed OpenSSL's libcrypto at run time, to verify ML-DSA-87 tokens and to derive the public key of a key file.")
    rel = CLIENTS + "/csharp/Directory.Build.props"
    m, n = find(root, rel, r"<TargetFramework>net(\d+\.\d+)</TargetFramework>", "the .NET release")
    tool("tool/dotnet", ".NET", m.group(1), "target framework net" + m.group(1), rel, n,
         "Builds and runs the C# example TEMPUS client (tempus/2): AES-256-GCM, SHA-512 and HMAC are .NET's; ML-KEM-1024 and "
         "ML-DSA-87 verification are the installed OpenSSL's libcrypto, which the client calls. No NuGet package.")
    rel = CLIENTS + "/swift/Package.swift"
    m, n = find(root, rel, r"swift-tools-version:\s*([\d.]+)", "the Swift tools version")
    tool("tool/swift", "Swift", m.group(1), "swift-tools-version %s or later" % m.group(1), rel, n,
         "Builds the Swift example TEMPUS client (tempus/2), which links the installed OpenSSL's libcrypto only (there is no TLS; CryptoKit is not used).")
    rel = CLIENTS + "/rust/Cargo.toml"
    m, n = find(root, rel, r'^edition\s*=\s*"(\d+)"', "the Rust edition")
    lock = read(root, CLIENTS + "/rust/Cargo.lock")
    outside = len(re.findall(r"(?m)^source\s*=", lock))
    crates = len(re.findall(r"(?m)^\[\[package\]\]", lock))
    tool("tool/rust", "Rust (cargo, rustc)", "edition " + m.group(1),
         "edition %s; Cargo.lock holds %d crate(s), %d from outside the workspace" % (m.group(1), crates, outside), rel, n,
         "Builds the Rust example TEMPUS client (tempus/2), which links the installed OpenSSL's libcrypto only (there is no TLS).")
    rel = CLIENTS + "/python/README.md"
    m, n = find(root, rel, r"The version used here is (3\.\d+(?:\.\d+)?)", "the Python version")
    tool("tool/python", "Python", m.group(1), "the version the client was run with on macOS and Linux x86-64; 3.13.5 on Linux AArch64", rel, n,
         "Runs the Python example TEMPUS client.")
    m, n = find(root, rel, r"The `cryptography` package, (\d+\.\d+(?:\.\d+)?) or later", "the cryptography package's least version")
    tool("lib/python-cryptography", "cryptography (Python package)", m.group(1),
         "the least version; the client was run with 50.0.2 and 51.0.1", rel, n,
         "ML-KEM-1024, ML-DSA-87 verification, AES-256-GCM and SHA-512 for the Python example TEMPUS client (tempus/2). 50.0.2 is the first release with ML-KEM-1024 and ML-DSA-87, and the least that can run it.", kind="library")
    return out


def build(root=ROOT):
    """The bill as a dict, without its version and timestamp."""
    pqc = pqc_encrypt(root)
    comps = compilers(root) + [pqc] + crypto_libraries(root, pqc["version"]) + client_tools(root)
    refs = [c["bom-ref"] for c in comps]
    if len(set(refs)) != len(refs):
        raise BomError("a bom-ref is repeated: %s" % sorted(r for r in refs if refs.count(r) > 1))
    return {
        "$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json", "bomFormat": "CycloneDX", "specVersion": "1.6",
        "serialNumber": SERIAL,
        "metadata": {
            "component": {
                "type": "application", "bom-ref": "project-bees", "name": "project-bees", "version": "unreleased",
                "description": "Bill of materials (BOM) of Project BEES: what it is built with and depends on. The "
                               "cryptography itself is in the cryptographic bill of materials, contract/cbom.cdx.json.",
                "licenses": [{"license": {"id": "Apache-2.0"}}],
            },
            "properties": props(
                generated_by="tools/bees_bom.py generate; do not edit by hand",
                rule="Generated from the files named in each bees:source. `make kit` fails when it is out of step.",
                not_listed="Tools only trials use (Erlang/OTP, esptool, the Python that runs tools/) and the platform's "
                           "C compiler and linker: nothing in the repository pins them.",
                cbom=CBOM),
        },
        "components": comps,
        "dependencies": [{"ref": "project-bees", "dependsOn": refs}],
    }


def body(doc):
    """A bill without the two fields that change when nothing else does."""
    d = json.loads(json.dumps(doc))
    d.pop("version", None)
    d.get("metadata", {}).pop("timestamp", None)
    return d


def existing(root):
    try:
        return json.loads(read(root, BOM))
    except (BomError, ValueError):
        return None


def check(root=ROOT):
    try:
        want = build(root)
    except BomError as e:
        return [str(e)]
    have = existing(root)
    if have is None:
        return ["%s is missing or not JSON (python3 tools/bees_bom.py generate)" % BOM]
    if body(have) == body(want):
        return []
    problems = []
    old = {c.get("bom-ref"): c for c in have.get("components", [])}
    new = {c["bom-ref"]: c for c in want["components"]}
    for ref in sorted(set(old) | set(new)):
        if ref not in old:
            problems.append("%s lacks %s" % (BOM, ref))
        elif ref not in new:
            problems.append("%s lists %s, which nothing in the repository gives any more" % (BOM, ref))
        elif old[ref] != new[ref]:
            src = next((p["value"] for p in new[ref].get("properties", []) if p["name"] == "bees:source"), "")
            problems.append("%s: %s is out of step with %s" % (BOM, ref, src))
    if not problems:
        problems.append("%s is out of step with what tools/bees_bom.py writes" % BOM)
    problems.append("run: python3 tools/bees_bom.py generate")
    return problems


def generate(root=ROOT, today=None):
    """Write the bill. Returns True when the file changed."""
    want = build(root)
    have = existing(root)
    if have is not None and body(have) == body(want):
        return False
    today = today or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    doc = {}
    for k, v in want.items():
        doc[k] = v
        if k == "serialNumber":
            doc["version"] = (have or {}).get("version", 0) + 1
    doc["metadata"] = dict({"timestamp": today + "T00:00:00Z"}, **want["metadata"])
    with open(os.path.join(root, BOM), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=("generate", "check"))
    ap.add_argument("--root", default=ROOT)
    args = ap.parse_args()
    if args.cmd == "generate":
        try:
            changed = generate(args.root)
        except BomError as e:
            print("bom: %s" % e)
            return 1
        print("bees_bom generate: %s %s" % ("wrote" if changed else "no change to", BOM))
        return 0
    problems = check(args.root)
    for p in problems:
        print("bom: " + p)
    print("bees_bom check: %s" % ("ok" if not problems else "%d problem(s)" % len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
