"""Write the Silica sources of the TRUST session link from their .silica.in files (development-plan/semp-pqnoise.md, 14.5).

Silica has no type aliases, and an actor's message and state types are written out at every function that takes them. A
.silica.in file writes them as shorthands, and this tool writes them out:

  §M   the link's message type      §S   the link's state        §ST(field: value, ...)   the link's state rebuilt from
  §R   PQC_encrypt's message record                                                       `st` with those fields replaced
  §KM §KS  the slot keeper's        §HS  the helper's state      §NEW(field: value, ...)  a new link's state: the fields
  §CAR the type of the link's carrier reference                                           given, the rest as a link begins
  §RM §RS  the relay's, §OM §OS the owner's, §DS the driver's (trials/p1_pq_link only)

The same is done for src/shim/bees_trust_link_pq.part.in, the part of a TRUST node's root unit that uses the link. And
src/trust/dangerous_bees_trust.silica is written a second time with its link's reference as an actor_ref (LINK_FORMS).

A .silica.in file may define shorthands of its own, each on one line that is left out of what is written:

  //§ NAME = text

§CAR is given for each file written (SOURCES). The link is written twice from one source: for a node, where its carrier
is the language's (:tcp) carrier, a dangerous actor (dangerous_actor_ref); and for trials/p1_pq_link, where a relay
written in the trial stands in for the carrier (actor_ref), so that the trial can alter what is carried.

  bees_pq_gen.py           write every file of SOURCES
  bees_pq_gen.py --check   exit 1 when a written file differs from what its .silica.in gives (run by `make kit`)

The generated files are committed, because a trial leaf's entry units are found when its Makefile is read.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# (the .silica.in, the file written, §CAR)
SOURCES = (
    ("src/trust/bees_pq_link.silica.in", "src/trust/bees_pq_link.silica", "dangerous_actor_ref"),
    ("src/trust/bees_pq_link.silica.in", "trials/p1_pq_link/lib/bees_pq_link.silica", "actor_ref"),
    ("src/trust/dangerous_bees_pq_net.silica.in", "src/trust/dangerous_bees_pq_net.silica", "dangerous_actor_ref"),
    ("trials/p1_pq_link/dangerous_main.silica.in", "trials/p1_pq_link/dangerous_main.silica", "actor_ref"),
    ("trials/p2_pq_tcp/dangerous_main.silica.in", "trials/p2_pq_tcp/dangerous_main.silica", "dangerous_actor_ref"),
    ("src/shim/bees_trust_link_pq.part.in", "src/shim/bees_trust_link_pq.part", "dangerous_actor_ref"),
)
# TRUST's connection actors hold their link's reference, and its type is written at every function that takes their
# state. The TLS link is an FFI worker (dangerous_actor_ref); the session link is a plain actor (actor_ref), and Silica
# has no coercion between the two. So the module is written a second time, for a node whose links are session links:
# (the source, the file written, whether it holds link references). Every dangerous_actor_ref of such a module becomes
# actor_ref, except the edge worker's (`edge: dangerous_actor_ref`), which is an FFI worker in both.
#
# The second difference is a name. BEES's units name the language's carrier module `carrier` (each leaf links
# Carrier.silica of the standard library under that name); PQC_encrypt's key store names it `Carrier`, the file's own
# name. A module's name is its file's, letter for letter, and a file system that ignores case holds one of the two
# names in a leaf's lib/. So in a program that holds PQC_encrypt the module is `Carrier`, in BEES's units too.
LINK_FORMS = (
    ("src/trust/dangerous_bees_trust.silica", "src/trust/pq/dangerous_bees_trust.silica", True),
    ("src/trust/bees_trust_frame.silica", "src/trust/pq/bees_trust_frame.silica", False),
)
LINK_FORM_NOTE = ("// THIS FILE IS GENERATED from %s by tools/bees_pq_gen.py, for a TRUST node whose links are PQNoise session\n"
                  "// links (src/shim/bees_trust_link_pq.part). Two things differ from the source, and nothing else: a link's\n"
                  "// reference is an actor_ref (the source has the TLS worker's dangerous_actor_ref), and the language's carrier\n"
                  "// module is named Carrier, as PQC_encrypt names it (the source: carrier). Edit the source.\n")

R = ("{ op: atom, id: int64, reply_to: atom, reply: actor_ref, answer: atom, data: string, key: string, info: string, nonce: string, "
     "length: int64, key_id: int64 }")
M = ("(:open, actor_ref, string) | (:tx, string, actor_ref) | (:credit, int64) | :close | (:link_up, string) | "
     "(:rx, string) | (:tx_credit, int64) | (:tx_failed, atom) | (:link_down, atom) | (:slot, int64, actor_ref) | "
     "(:pq, atom, atom, string, int64, int64) | (:timeout, int64)")
# The link's state: (field, type, the value a new link has; None: every new link is given one)
FIELDS = [("owner", "actor_ref", None), ("car", "§CAR", None), ("keeper", "actor_ref", None), ("slot", "int64", "0 - 1"), ("hp", "actor_ref", "actor_ref_of_word(0)"),
          ("role", "int64", None), ("phase", "int64", "0"), ("id", "int64", None), ("hs", "int64", "0 - 1"),
          ("peer", "string", None), ("fp", "string", None), ("pend", "string", '""'), ("opening", "boolean", "false"),
          ("addr", "string", '""'), ("cs", "int64", "0"), ("cc", "int64", "0"), ("outq", "string", '""'),
          ("done", "int64", "0"), ("oc", "int64", "0"), ("cg", "boolean", "false"), ("fpdue", "boolean", "false"),
          ("wslot", "boolean", "false"), ("whelp", "boolean", "false"), ("hs_ms", "uint64", None), ("tk", "int64", "0"),
          ("wl", "actor_ref", "actor_ref_of_word(0)"), ("ask", "boolean", "false"), ("aud", "boolean", "false"),
          ("ct", "uint64", "0"), ("m1", "string", '""'), ("sp", "int64", "0"), ("wu", "int64", "0"),
          ("closing", "boolean", "false"), ("au", "boolean", "false"), ("hheld", "boolean", "false"),
          ("held", "string", '""')]
NAMES = [f[0] for f in FIELDS]
S = "{ " + ", ".join("%s: %s" % (n, t) for n, t, _ in FIELDS) + " }"
SHORTHANDS = (  # longest names first: §RM before §R, §KM before §M's prefix-free siblings
    ("§RM", "(:open, actor_ref, string) | (:tx, string, actor_ref) | (:credit, int64) | :close | (:peer, actor_ref) | "
            "(:carried, string) | :peer_closed"),
    ("§RS", "{ mine: actor_ref, to: actor_ref, flip: int64, seen: int64, opened: boolean, dead: boolean, credit: int64, "
            "held: string }"),
    ("§OM", "(:lk, actor_ref) | (:link_up, string) | (:rx, string) | (:tx_credit, int64) | (:tx_failed, atom) | "
            "(:link_down, atom)"),
    ("§OS", "{ lk: actor_ref, role: int64, got: int64, big: boolean, log: string }"),
    ("§DS", "{ a_id: int64, a_key: string, b_id: int64, b_key: string, c_id: int64, fp_a: string, scen: int64, "
            "downs: int64, lb: actor_ref, a_log: string, b_log: string }"),
    ("§KM", "(:take, actor_ref) | (:gone, int64) | :none"),
    ("§KS", "{ size: int64, live: int64 }"),
    ("§HS", "{ lk: actor_ref, kp: actor_ref, ending: boolean, wait: int64 }"),
    ("§M", M), ("§S", S), ("§R", R),
)
LOCAL = re.compile(r"^//§ (\w+) = (.*)\n", re.M)


def split_top(text):
    """The comma-separated parts of text, commas inside brackets left alone."""
    out, depth, cur = [], 0, ""
    for ch in text:
        depth += {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}.get(ch, 0)
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    return out


def given(overrides, mark, where):
    over = {}
    for part in split_top(overrides):
        name, value = part.split(":", 1)
        if name.strip() not in NAMES:
            raise ValueError("%s: %s names %s, which is not a field of the link's state" % (where, mark, name.strip()))
        over[name.strip()] = value.strip()
    return over


def state(overrides, where):
    over = given(overrides, "§ST", where)
    return "{ " + ", ".join("%s: %s" % (n, over.get(n, "st." + n)) for n in NAMES) + " }"


def new_state(overrides, where):
    over = given(overrides, "§NEW", where)
    missing = [n for n, _, first in FIELDS if first is None and n not in over]
    if missing:
        raise ValueError("%s: §NEW does not give %s" % (where, ", ".join(missing)))
    return "{ " + ", ".join("%s: %s" % (n, over.get(n, first)) for n, _, first in FIELDS) + " }"


def expand_calls(text, where, mark, write):
    """Every mark(...) of text written out, one inside another too."""
    out, i = "", 0
    while True:
        j = text.find(mark + "(", i)
        if j < 0:
            return out + text[i:]
        out += text[i:j]
        start = j + len(mark) + 1
        k, depth = start, 1
        while depth:
            if k >= len(text):
                raise ValueError("%s: %s( is not closed" % (where, mark))
            depth += {"(": 1, ")": -1}.get(text[k], 0)
            k += 1
        out += write(expand_calls(text[start:k - 1], where, mark, write), where)
        i = k


def expand(text, where="input", car="actor_ref"):
    local = sorted(LOCAL.findall(text), key=lambda d: -len(d[0]))
    out = LOCAL.sub("", text)
    out = expand_calls(out, where, "§ST", state)
    out = expand_calls(out, where, "§NEW", new_state)
    for name, value in local:
        out = out.replace("§" + name, value)
    for name, value in SHORTHANDS:
        out = out.replace(name, value)
    out = out.replace("§CAR", car)
    if "§" in out:
        raise ValueError("%s: unknown shorthand %s" % (where, out[out.index("§"):][:12]))
    return out


def link_form(text, rel, refs):
    """The module as a program with session links and PQC_encrypt needs it (see LINK_FORMS)."""
    out = re.sub(r"(?<!edge: )dangerous_actor_ref", "actor_ref", text) if refs else text
    out = out.replace("\nuse carrier;\n", "\nuse Carrier;\n")
    out = re.sub(r"(?<![A-Za-z0-9_])carrier@", "Carrier@", out)
    return LINK_FORM_NOTE % rel + out


def wanted():
    """(the source, the file written, its text) for every file this tool writes."""
    for rel, written, car in SOURCES:
        with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
            yield rel, written, expand(f.read(), rel, car)
    for rel, written, refs in LINK_FORMS:
        with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
            yield rel, written, link_form(f.read(), rel, refs)


def main():
    check = sys.argv[1:] == ["--check"]
    if sys.argv[1:] and not check:
        print(__doc__)
        return 2
    problems = 0
    for rel, written, want in wanted():
        out = os.path.join(ROOT, written)
        if check:
            try:
                with open(out, encoding="utf-8") as f:
                    have = f.read()
            except OSError:
                have = None
            if have != want:
                print("pq_gen: %s is not what %s gives (python3 tools/bees_pq_gen.py)" % (written, rel))
                problems += 1
        else:
            # never through a link: the new file is written beside the old one and takes its place
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out + ".new", "w", encoding="utf-8") as f:
                f.write(want)
            os.replace(out + ".new", out)
    print("bees_pq_gen%s: %s" % (" --check" if check else "", "ok" if not problems else "%d problem(s)" % problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
