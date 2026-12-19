#!/usr/bin/env python3
"""Check contract/cbom.cdx.json against the code it describes (D57; PQC plan P-8).

No Silica is compiled. The check fails (exit 1) when:

1. the CBOM is not valid JSON, a bom-ref is repeated, or a reference to another component does not resolve;
2. an evidence occurrence names a file that does not exist, a line past the end of the file, or a line that no longer
   mentions what the component is (the line has drifted: the nearest line that does is suggested);
3. the TLS engine (native/tls/silica_bees_tls.c) offers a cipher suite, group or signature algorithm that the CBOM's TLS
   protocols do not list, or the CBOM lists one the engine does not offer;
4. a library, algorithm or protocol component's name does not appear in contract/cryptography.md, the readable view that must stay in step.

Evidence in PQC_encrypt. An occurrence whose location starts with `pqc_encrypt:` (for example
`pqc_encrypt:lib/noise/pqc_pqnoise.silica`) names a file of the PQC_encrypt release that silica.bom lists, as the silica
command line installed it in ext/PQC_encrypt. BEES floats to PQC_encrypt's latest release, so the lines of its files
move between releases: the file must exist and some line of it must still mention the component; when that is no longer
the line recorded, a NOTE gives the nearest line that does. Nothing is installed here: when ext/PQC_encrypt is missing or holds another
release than silica.bom lists, those occurrences are not checked and a NOTE says how many (with --require-pqc that is a
problem). `make ext` installs it.

Usage: python3 tools/check_cbom.py [--root DIR] [--require-pqc]
"""
import argparse
import json
import os
import re
import sys

ENGINE = "native/tls/silica_bees_tls.c"
CBOM = "contract/cbom.cdx.json"
PAGE = "contract/cryptography.md"

# TLS 1.3 names that can appear in the engine's lists; anything matching these shapes is collected from string literals.
SUITE_RE = re.compile(r"\bTLS_[A-Z0-9_]+\b")
GROUP_NAMES = ("X25519MLKEM768", "SecP256r1MLKEM768", "SecP384r1MLKEM1024", "MLKEM512", "MLKEM768", "MLKEM1024",
               "X25519", "X448", "secp256r1", "secp384r1", "secp521r1", "P-256", "P-384", "P-521")
SIGALG_RE = re.compile(r"\b(?:ed25519|ed448|ecdsa_[a-z0-9_]+|rsa_pss_[a-z0-9_]+|rsa_pkcs1_[a-z0-9_]+|mldsa(?:44|65|87))\b")


PQC_PREFIX = "pqc_encrypt:"
PQC_EXT = "ext/PQC_encrypt"


def pqc_installed(root):
    """The directory of the installed PQC_encrypt when it is the release silica.bom lists, or a link to a checkout
    in use in its place (tools/bees_pqc.py), or None."""
    if os.path.islink(os.path.join(root, PQC_EXT)):
        return os.path.join(root, PQC_EXT) if os.path.isdir(os.path.join(root, PQC_EXT)) else None
    try:
        m = re.search(r'(?m)^PQC_encrypt\s*=\s*"([^"]+)"', load(root, "silica.bom"))
        have = load(root, PQC_EXT + "/.silica-install").split("\n")[0].strip()
    except OSError:
        return None
    return os.path.join(root, PQC_EXT) if m and have == m.group(1) else None


def pqc_lines(directory, rel):
    """The lines of one file of the installed release, or None when it has no such file."""
    try:
        with open(os.path.join(directory, rel), encoding="utf-8", errors="replace") as f:
            return f.read().split("\n")
    except OSError:
        return None


def load(root, rel):
    with open(os.path.join(root, rel), encoding="utf-8") as f:
        return f.read()


def string_literals(c_source):
    """Every C string literal, with the #define names expanded once (enough for the engine's lists)."""
    defines = {}
    for m in re.finditer(r'^#define\s+(\w+)\s+(.+)$', c_source, re.M):
        defines[m.group(1)] = m.group(2)
    out = []
    for m in re.finditer(r'"((?:[^"\\]|\\.)*)"', c_source):
        out.append(m.group(1))
    return out, defines


def engine_lists(c_source):
    """The suites, groups and signature algorithms the engine passes to OpenSSL."""
    suites, groups, sigalgs = set(), set(), set()
    call_re = re.compile(r'SSL_CTX_(set_ciphersuites|set1_groups_list|set1_sigalgs_list)\s*\(\s*\w+\s*,\s*(.+?)\)\s*==', re.S)
    lits, defines = string_literals(c_source)
    for m in call_re.finditer(c_source):
        which, arg = m.group(1), m.group(2)
        # expand defines named in the argument, twice (a define may name another)
        for _ in range(2):
            for name, value in defines.items():
                arg = re.sub(r'\b%s\b' % re.escape(name), value, arg)
        names = set()
        for lit in re.findall(r'"((?:[^"\\]|\\.)*)"', arg):
            names.update(n for n in lit.split(":") if n)
        {"set_ciphersuites": suites, "set1_groups_list": groups, "set1_sigalgs_list": sigalgs}[which].update(names)
    return suites, groups, sigalgs


def prop(component, name):
    for p in component.get("properties", []):
        if p.get("name") == name:
            return p.get("value", "")
    return ""


def norm(text):
    return re.sub(r"[-_\s]", "", text).lower()


def tokens_for(component, by_ref=None, depth=0):
    """Words a line of evidence for this component is expected to contain (any one is enough), normalised: case,
    hyphens, underscores and spaces are ignored. A component that refers to an algorithm (a key, a token, a
    certificate) also accepts that algorithm's words."""
    toks = set()
    name = component.get("name", "")
    toks.update(w for w in re.split(r"[\s,()/]+", name) if len(w) >= 3)
    cp = component.get("cryptoProperties", {})
    ap = cp.get("algorithmProperties", {})
    if ap.get("curve"):
        toks.add(ap["curve"])
    pp = cp.get("protocolProperties", {})
    for s in pp.get("cipherSuites", []):
        toks.add(s.get("name", ""))
    for key in ("bees:groups", "bees:signature-algorithms"):
        toks.update(t for t in re.findall(r"[A-Za-z0-9_]{4,}", prop(component, key)))
    for occ in component.get("evidence", {}).get("occurrences", []):
        ctx = occ.get("additionalContext", "")
        first = re.match(r"[A-Za-z_][A-Za-z0-9_]*", ctx)
        if first:
            toks.add(first.group(0))
    extra = {
        "SHA-256": ("SHA256", "sha256", "sha-256"), "SHA-384": ("SHA384", "sha384"), "SHA-512": ("SHA512", "sha512"),
        "MD5": ("md5", "MD5"), "Ed25519": ("ed25519", "ED25519"), "AES-256-GCM": ("AES_256_GCM",),
        "ChaCha20-Poly1305": ("CHACHA20",), "RSASSA-PSS": ("rsa_pss", "security_level", "RSA"),
        "ML-KEM-768": ("MLKEM768",), "ECDSA P-256 with SHA-256": ("ecdsa_secp256r1",),
        "Platform CSPRNG": ("random",),
    }
    for key, more in extra.items():
        if name.startswith(key):
            toks.update(more)
    if by_ref is not None and depth == 0:
        rels = cp.get("relatedCryptoMaterialProperties", {}).get("algorithmRef")
        refs = [rels] if rels else []
        refs += re.findall(r"(?:algo|proto)/[a-z0-9-]+", json.dumps(component.get("properties", [])))
        for r in refs:
            if r in by_ref:
                toks |= tokens_for(by_ref[r], by_ref, 1)
    return {norm(t) for t in toks if len(norm(t)) >= 3}


def check(root, notes=None, require_pqc=False):
    problems = []
    notes = notes if notes is not None else []
    try:
        cbom = json.loads(load(root, CBOM))
    except (OSError, ValueError) as e:
        return ["%s: cannot read: %s" % (CBOM, e)]
    comps = cbom.get("components", [])
    refs = [c.get("bom-ref") for c in comps]
    seen = set()
    meta = cbom.get("metadata", {}).get("component", {}).get("bom-ref")
    for r in refs:
        if r in seen:
            problems.append("bom-ref %s is repeated" % r)
        seen.add(r)

    def need(ref, where):
        if ref not in seen:
            problems.append("%s refers to %s, which is not a component" % (where, ref))

    for c in comps:
        cp = c.get("cryptoProperties", {})
        for s in cp.get("protocolProperties", {}).get("cipherSuites", []):
            for a in s.get("algorithms", []):
                need(a, "%s suite %s" % (c["bom-ref"], s.get("name")))
        for a in cp.get("protocolProperties", {}).get("cryptoRefArray", []):
            need(a, c["bom-ref"])
        ar = cp.get("relatedCryptoMaterialProperties", {}).get("algorithmRef")
        if ar:
            need(ar, c["bom-ref"])
    if meta:
        seen.add(meta)
    for dep in cbom.get("dependencies", []):
        need(dep.get("ref"), "dependencies")
        for d in dep.get("dependsOn", []):
            need(d, "dependencies of %s" % dep.get("ref"))

    # 2. evidence
    cache = {}
    by_ref = {c.get("bom-ref"): c for c in comps}
    pqc = pqc_installed(root)
    pqc_unchecked = 0
    for c in comps:
        toks = tokens_for(c, by_ref)
        for occ in c.get("evidence", {}).get("occurrences", []):
            loc = occ.get("location", "")
            if loc.startswith(PQC_PREFIX):
                if pqc is None:
                    pqc_unchecked += 1
                    continue
                if loc not in cache:
                    cache[loc] = pqc_lines(pqc, loc[len(PQC_PREFIX):])
                if cache[loc] is None:
                    problems.append("%s: evidence file %s is not in the installed PQC_encrypt" % (c["bom-ref"], loc))
                    continue
            else:
                path = os.path.join(root, loc)
                if not os.path.isfile(path):
                    problems.append("%s: evidence file %s does not exist" % (c["bom-ref"], loc))
                    continue
                if "line" in occ and loc not in cache:
                    with open(path, encoding="utf-8", errors="replace") as f:
                        cache[loc] = f.read().split("\n")
            if "line" not in occ:
                continue
            lines = cache[loc]
            n = occ["line"]
            floats = loc.startswith(PQC_PREFIX)  # BEES floats to PQC_encrypt's latest release: its lines move
            if (n < 1 or n > len(lines)) and not floats:
                problems.append("%s: %s:%d is past the end of the file (%d lines)" % (c["bom-ref"], loc, n, len(lines)))
                continue
            if loc.endswith(".md"):
                continue  # prose references are by section; only their existence is checked
            if n < 1 or n > len(lines) or not any(t in norm(lines[n - 1]) for t in toks):
                near = [i + 1 for i, l in enumerate(lines) if any(t in norm(l) for t in toks)]
                best = min(near, key=lambda i: abs(i - n)) if near else None
                if floats and best:
                    notes.append("%s: %s:%d has moved in the installed release (nearest line that mentions it: %d)"
                                 % (c["bom-ref"], loc, n, best))
                    continue
                hint = " (nearest line that does: %d)" % best if best else ""
                problems.append("%s: %s:%d no longer mentions it%s" % (c["bom-ref"], loc, n, hint))

    if pqc_unchecked:
        msg = ("%d evidence line(s) in PQC_encrypt were not checked: ext/PQC_encrypt does not hold the release "
               "silica.bom lists (make ext)" % pqc_unchecked)
        (problems if require_pqc else notes).append(msg)

    # 3. engine lists against the TLS protocols
    try:
        suites, groups, sigalgs = engine_lists(load(root, ENGINE))
    except OSError as e:
        problems.append("%s: cannot read: %s" % (ENGINE, e))
        suites, groups, sigalgs = set(), set(), set()
    tls = [c for c in comps if c.get("cryptoProperties", {}).get("protocolProperties", {}).get("type") == "tls"]
    cb_suites = {s.get("name") for c in tls for s in c["cryptoProperties"]["protocolProperties"].get("cipherSuites", [])}
    cb_groups_text = " ".join(prop(c, "bees:groups") for c in tls)
    cb_sig_text = " ".join(prop(c, "bees:signature-algorithms") for c in tls)
    cb_groups = {g for g in GROUP_NAMES if re.search(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(g), cb_groups_text)}
    cb_sigs = set()
    for m in re.finditer(r"(rsa_pss_(?:rsae|pss))_sha256/384/512", cb_sig_text):
        cb_sigs.update("%s_sha%s" % (m.group(1), b) for b in ("256", "384", "512"))
    cb_sigs.update(SIGALG_RE.findall(re.sub(r"rsa_pss_(?:rsae|pss)_sha256/384/512", "", cb_sig_text)))
    for label, engine, listed in (("cipher suite", suites, cb_suites), ("group", groups, cb_groups),
                                  ("signature algorithm", sigalgs, cb_sigs)):
        for x in sorted(engine - listed):
            problems.append("the engine offers %s %s, which no TLS protocol in the CBOM lists" % (label, x))
        for x in sorted(listed - engine):
            problems.append("the CBOM lists %s %s, which the engine does not offer" % (label, x))

    # 4. the readable view names every component
    try:
        page = load(root, PAGE)
    except OSError as e:
        problems.append("%s: cannot read: %s" % (PAGE, e))
        page = ""
    for c in comps:
        kind = c.get("type") == "library" or c.get("cryptoProperties", {}).get("assetType") in ("algorithm", "protocol")
        if not kind:
            continue
        name = c.get("name", "")
        short = re.split(r"[,(]", name)[0].strip()
        words = [w for w in re.findall(r"[A-Za-z0-9-]{4,}", short)]
        if short and short not in page and not all(w.lower() in page.lower() for w in words):
            problems.append("%s (%s) is not mentioned in %s" % (c["bom-ref"], short, PAGE))
    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--require-pqc", action="store_true")
    args = ap.parse_args()
    notes = []
    problems = check(args.root, notes, args.require_pqc)
    for n in notes:
        print("cbom: NOTE: " + n)
    for p in problems:
        print("cbom: " + p)
    print("check_cbom: %s" % ("ok" if not problems else "%d problem(s)" % len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
