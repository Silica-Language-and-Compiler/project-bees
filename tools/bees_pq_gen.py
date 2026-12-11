#!/usr/bin/env python3
"""Write the Silica sources of the TRUST session link from their .silica.in files (development-plan/semp-pqnoise.md, 14.5).

Silica has no type aliases, and an actor's message and state types are written out at every function that takes them. A
.silica.in file writes them as shorthands, and this tool writes them out:

  §M   the link's message type      §S   the link's state        §ST(field: value, ...)   the link's state rebuilt from
  §R   PQC_encrypt's message record                                                       `st` with those fields replaced
  §KM §KS  the slot keeper's        §HS  the helper's state
  §RM §RS  the relay's, §OM §OS the owner's, §DS the driver's (trials/p1_pq_link only)

  bees_pq_gen.py           write every .silica beside its .silica.in
  bees_pq_gen.py --check   exit 1 when a .silica differs from what its .silica.in gives (run by `make kit`)

The generated files are committed, because a trial leaf's entry units are found when its Makefile is read.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SOURCES = ("src/trust/bees_pq_link.silica.in", "trials/p1_pq_link/main.silica.in")

R = ("{ op: atom, id: int64, reply_to: atom, answer: atom, data: string, key: string, info: string, nonce: string, "
     "length: int64, key_id: int64 }")
M = ("(:open, actor_ref, string) | (:tx, string, actor_ref) | (:credit, int64) | :close | (:link_up, string) | "
     "(:rx, string) | (:tx_credit, int64) | (:tx_failed, atom) | (:link_down, atom) | (:slot, int64) | "
     "(:pq, atom, atom, string, int64)")
FIELDS = [("owner", "actor_ref"), ("car", "actor_ref"), ("keeper", "actor_ref"), ("slot", "int64"), ("role", "int64"),
          ("phase", "int64"), ("id", "int64"), ("hs", "int64"), ("peer", "string"), ("fp", "string"), ("pend", "string"),
          ("opening", "boolean"), ("swallow", "int64")]
S = "{ " + ", ".join("%s: %s" % f for f in FIELDS) + " }"
SHORTHANDS = (  # longest names first: §RM before §R, §KM before §M's prefix-free siblings
    ("§RM", "(:open, actor_ref, string) | (:tx, string, actor_ref) | (:credit, int64) | :close | (:peer, actor_ref)"),
    ("§RS", "{ mine: actor_ref, to: actor_ref, flip: int64, seen: int64 }"),
    ("§OM", "(:lk, actor_ref) | (:link_up, string) | (:rx, string) | (:tx_credit, int64) | (:tx_failed, atom) | "
            "(:link_down, atom)"),
    ("§OS", "{ lk: actor_ref, role: int64, got: int64, big: boolean, log: string }"),
    ("§DS", "{ a_id: int64, a_key: string, b_id: int64, b_key: string, c_id: int64, fp_a: string, scen: int64, "
            "downs: int64, lb: actor_ref, a_log: string, b_log: string }"),
    ("§KM", "(:take, actor_ref) | :none"),
    ("§KS", "{ size: int64 }"),
    ("§HS", "{ lk: actor_ref, slot: int64, ending: boolean, wait: int64 }"),
    ("§M", M), ("§S", S), ("§R", R),
)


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


def state(overrides, where):
    over = {}
    for part in split_top(overrides):
        name, value = part.split(":", 1)
        if name.strip() not in dict(FIELDS):
            raise ValueError("%s: §ST names %s, which is not a field of the link's state" % (where, name.strip()))
        over[name.strip()] = value.strip()
    return "{ " + ", ".join("%s: %s" % (n, over.get(n, "st." + n)) for n, _ in FIELDS) + " }"


def expand_states(text, where):
    """Every §ST(...) of text written out, one inside another too."""
    out, i = "", 0
    while True:
        j = text.find("§ST(", i)
        if j < 0:
            return out + text[i:]
        out += text[i:j]
        k, depth = j + 4, 1
        while depth:
            if k >= len(text):
                raise ValueError("%s: §ST( is not closed" % where)
            depth += {"(": 1, ")": -1}.get(text[k], 0)
            k += 1
        out += state(expand_states(text[j + 4:k - 1], where), where)
        i = k


def expand(text, where="input"):
    out = expand_states(text, where)
    for name, value in SHORTHANDS:
        out = out.replace(name, value)
    if "§" in out:
        raise ValueError("%s: unknown shorthand %s" % (where, out[out.index("§"):][:12]))
    return out


def main():
    check = sys.argv[1:] == ["--check"]
    if sys.argv[1:] and not check:
        print(__doc__)
        return 2
    problems = 0
    for rel in SOURCES:
        with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
            want = expand(f.read(), rel)
        out = os.path.join(ROOT, rel[:-3])
        if check:
            try:
                with open(out, encoding="utf-8") as f:
                    have = f.read()
            except OSError:
                have = None
            if have != want:
                print("pq_gen: %s is not what %s gives (python3 tools/bees_pq_gen.py)" % (rel[:-3], rel))
                problems += 1
        else:
            with open(out, "w", encoding="utf-8") as f:
                f.write(want)
    print("bees_pq_gen%s: %s" % (" --check" if check else "", "ok" if not problems else "%d problem(s)" % problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
