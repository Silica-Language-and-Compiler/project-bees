#!/usr/bin/env python3
"""bees_trust_gen: build-time generators for a TRUST-mode node program (N3).

    bees_trust_gen.py mfa  -o OUT_DIR [--depth N] [--sessions ROWS] MANIFEST.trust...
                                                            write OUT_DIR/bees_trust_mfa.silica (the MFA table); with
                                                            --sessions also the session units (tools/bees_trust_mux_gen.py)
    bees_trust_gen.py edge [--use UNIT]... NAME OUT_FILE ROLE_FILE...
                                                            write a TRUST node's dangerous_ root unit

Nothing here reads bees.config (development-plan/config-passed-in.md, step 3b): the configuration is passed to trust_boot and
trust_start at run time. What is fixed when the program is built is the program's own: its .trust manifests and the build
options below.

The MFA table (inter-nodal-modes 1.1, 3.4: a function that was not compiled into the program does not exist). A `.trust`
manifest lists the functions a TRUST peer may name, one per line (`#` comments):

    export <module> <function> <arity> <unit>@<fn> args <ElemType> result <ResultType>

`<module>`, `<function>` are the names a peer sends (`m`, `f`); `<unit>@<fn>` is the Silica function that implements it, of type
`fn(args: List[<ElemType>, mem(normal)]) -> (:ok, <ResultType>) | (:error, atom)`; `(:error, Reason)` is the user code failing
(the worker then fails with Reason, D2; nothing is sent to the peer, 3.4). THIS IS THE PROVISIONAL ANSWER TO THE OPEN QUESTION of
mvp.md N3 ("args and value, any-type terms in SEMP, typed per MFA by a manifest line still to be defined"): SEMP's `args` is a
list of any terms; BEES decodes it with the language's decode((:etf), ...) as `List[<ElemType>]` (one element type; an inline sum
of atoms and tagged tuples is allowed by the language, a sum of plain types is not, E2401), with the arity checked first, and the
result value is the language's encode((:etf), value) of `<ResultType>`. Generated:

    slot_of(m: atom, f: atom, a: int64) -> int64        the table slot, -1 when the program has no such function
    check_args(slot, args_span) -> atom                  :ok, or the language's rejection atom (the receive actor's check)
    run(slot, args_span) -> { code, why, value }         decode, call, encode (the per-request worker): code 0 ok (value is the
                                                         result's ETF span), 1 the user code failed (why), 2 args refused (why)
    args_len_max() -> int64                              the manifest's args_len_max, -1 when it gives none
    term_depth_max() -> int64                            the manifest's term_depth_max (32 when it gives none), or --depth

THE DECODE LIMITS OF `args` ARE THE PROGRAM'S, written in its manifest (the user, 2026-12-03), because the language bakes decode
limits into the derived decoder (transport design 4.1, E2402). Two optional manifest lines, each at most once over all the
manifests given:

    args_len_max <N>        0 to 4294967295: max_length N and max_bytes N + 1 (the version byte BEES puts before the span).
                            Without the line the literals are the ceiling (4294967295; D47): the args are inside one frame, so
                            the configured frame cap (unframe's run-time frame_size_max) already bounds them.
    term_depth_max <N>      1 to 128: max_depth N. Without the line it is 32.

BEES's own code reads the two values from the generated unit (the frame walk of bees_trust_frame takes them at run time), and
trust_boot refuses a configuration whose frame_size_max is below the manifest's args_len_max.
--depth N (1 to 128): the table of a node that serves calls over TEMPUS (a bridge, or a tempus node: tempus-design.md
17.8). max_depth is then N, the node's tempus.term_depth_max (ruling NQ-28 of 2026-11-30), whatever the manifest says, so
that the node's walk of a call frame and this decode have one value. (The decode counts from the args list and the walk from
the frame's map, so the decode allows one level more than the walk, which is in front of it.)

--sessions ROWS (1 to 64): the program is built WITH THE SESSION CODE (N5, B2). A build option of the program, not a
configuration value: the session tables are records of scalars with ROWS rows, so ROWS is the largest session.max_inflight the
program can run. Whether a node multiplexes is the application's choice at start (trust_start's mux). Without the option the
session units already in OUT_DIR are left as they are (the trials' application-side tool, tools/bees_config_trust.py, writes
them for a trial whose bees.config writes trust.session).

The root unit: the BEES carrier edge (src/shim/bees_tcp_edge.part: carrier_new), the TLS link (src/shim/bees_trust_link_tls.part;
TRUST is always TLS) and the TRUST node edge (src/shim/bees_trust_node.part: boot check, start, trpc, test helpers), then the
role files; the same shape as tools/bees_edge_gen.py writes for BEAM mode, kept separate (D36). The session part
(src/shim/bees_trust_mux.part) is pasted when the program is built with the session code: when lib/bees_trust_slots.silica is
beside the root unit. `--use UNIT` adds `use UNIT;` (the application's own units, as the trials' bees_trust_conf).

`--link pq` (before the name; `--link tls` is the default): the node's links are PQNoise session links
(development-plan/semp-pqnoise.md 14.7). The PQNoise link part (src/shim/bees_trust_link_pq.part) is pasted in place of
the TLS one; BEES_LINK_REF, which the node part and a role write for the type of a link's reference, becomes actor_ref
(dangerous_actor_ref with the TLS link, whose worker is an FFI worker); the language's carrier module is named Carrier,
as PQC_encrypt names it; and NAME.atoms is written beside the root unit with the atoms the link part writes in it. Such a
program links dangerous_bees_trust and bees_trust_frame from src/trust/pq/ (tools/bees_pq_gen.py writes them), and its
session unit, when it is built with the session code, is written with `mfa --link pq --sessions ROWS`.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TCP_PART = os.path.join(HERE, "..", "src", "shim", "bees_tcp_edge.part")
NODE_PART = os.path.join(HERE, "..", "src", "shim", "bees_trust_node.part")
LINK_TLS = os.path.join(HERE, "..", "src", "shim", "bees_trust_link_tls.part")
MUX_PART = os.path.join(HERE, "..", "src", "shim", "bees_trust_mux.part")
LINK_PQ = os.path.join(HERE, "..", "src", "shim", "bees_trust_link_pq.part")
TLS_USES = ["dangerous_bees_tls_native", "dangerous_bees_tls"]
# a node whose links are PQNoise session links (edge --link pq): PQC_encrypt's root and its readiness helper, the link
# and its listener. The root unit's own atoms (the registered names and the words of PQC_encrypt's requests it writes)
# go in a manifest beside it, NAME.atoms, which the build's atom check reads (D30).
PQ_USES = ["Supervisor", "dangerous_PqcEncrypt", "PqcReady", "bees_pq_link", "dangerous_bees_pq_net"]
PQ_ATOMS = ["peer", "pin", "pqc_session", "pqc_encrypt", "pqc_hasher", "pqc_sha512", "pqc_session_new_identity", "pqc_request",
            "pqc_done", "pqc_key_store_not_ready", "pqc_key_store_unavailable", "pqc_session_identity", "pqc_session_check_peer_key", "none", "ck", "bees_trust_pq_keys", "bees_trust_pq_new"]
# N5 (sessions): the units the root unit of a program built with the session code uses, and the functions of bees_trust_node.part that
# bees_trust_mux.part replaces (the originals stay in the root unit under the name with _b1)
MUX_USES = ["bees_trust_mux_frame", "bees_trust_slots", "dangerous_bees_trust_mux"]
MUX_RENAMES = ("trust_start", "trust_listen", "trpc_request")
HEADER_USES = ["bees_atoms", "carrier", "wireframe", "wire_etf", "dangerous_sockets", "dangerous_tcp_carrier", "bees_trust_frame",
               "bees_check_trust", "bees_trust_values", "bees_trust_mfa", "dangerous_bees_trust_edge", "dangerous_bees_trust"]
# what the node part asks of the build: the rows of the session tables (0: built without the session code) and BEES's own
# registered names of a session node
SESSIONS_NONE = ("fn trust_session_rows() -> int64 { 0 }\n"
                 "fn trust_name_taken(a: atom) -> boolean { false }\n")
SESSIONS_BUILT = ("fn trust_session_rows() -> int64 { bees_trust_slots@rows() }\n"
                  "fn trust_name_taken(a: atom) -> boolean { a == bees_atoms@a_bees_trust_listener() or a == bees_atoms@a_bees_trust_metrics() }\n")
ARGS_CEILING = 4294967295   # D47
DEPTH_DEFAULT = 32          # bees_conf's default of term_depth_max
LIMIT = re.compile(r"(args_len_max|term_depth_max)\s+([0-9]+)$")
LINE = re.compile(r"export\s+([a-z][A-Za-z0-9_]*)\s+([a-z][A-Za-z0-9_]*)\s+([0-9]+)\s+([a-z][A-Za-z0-9_]*)@([a-z][A-Za-z0-9_]*)\s+args\s+(.+?)\s+result\s+(.+)$")


DEPTH_CEILING = 128     # TRUST's ceiling of term_depth_max, and TEMPUS's (bees_tempus_frame@depth_max)
LIMIT_BOUNDS = {"args_len_max": (0, ARGS_CEILING), "term_depth_max": (1, DEPTH_CEILING)}


def parse_all(paths):
    """-> (entries, {limit name: value}) of the manifests"""
    out, lim = [], {}
    for p in paths:
        for n, raw in enumerate(open(p), 1):
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            lm = LIMIT.fullmatch(line)
            if lm:
                key, val = lm.group(1), int(lm.group(2))
                lo, hi = LIMIT_BOUNDS[key]
                if not lo <= val <= hi:
                    raise SystemExit(f"{p}:{n}: {key} is {lo} to {hi}, not {val}")
                if key in lim:
                    raise SystemExit(f"{p}:{n}: {key} given twice")
                lim[key] = val
                continue
            m = LINE.fullmatch(line)
            if not m:
                raise SystemExit(f"{p}:{n}: cannot read '{line}'")
            mod, fn, ar, unit, impl, elem, res = m.groups()
            if int(ar) > 255:
                raise SystemExit(f"{p}:{n}: arity above 255")
            if any((e[0], e[1], e[2]) == (mod, fn, int(ar)) for e in out):
                raise SystemExit(f"{p}:{n}: {mod}:{fn}/{ar} listed twice")
            out.append((mod, fn, int(ar), unit, impl, elem, res))
    return out, lim


def parse(paths):
    return parse_all(paths)[0]


def limits(lim, tempus_depth=None):
    """-> (args_len_max or -1, term_depth_max, the decode literal) from the manifests' limit lines"""
    args = lim.get("args_len_max", -1)
    depth = lim.get("term_depth_max", DEPTH_DEFAULT)
    if tempus_depth is not None:
        depth = tempus_depth    # --depth: the node's tempus.term_depth_max (ruling NQ-28)
    eff = ARGS_CEILING if args < 0 else args
    return args, depth, "{ max_bytes: %d, max_depth: %d, max_length: %d }" % (eff + 1, depth, eff)


def gen_mfa(out_dir, entries, lim="{ max_bytes: 4294967296, max_depth: 32, max_length: 4294967295 }", args=-1, depth=DEPTH_DEFAULT):
    units = sorted({e[3] for e in entries})
    L = ["// Generated by tools/bees_trust_gen.py from the program's .trust manifests. Do not edit. The TRUST MFA table: which",
         "// functions a peer may name (after the forbidden guard and the permission gate), the declared types its args are decoded",
         "// with (the language's decode, in the sequence of each produces-pure block), and the call of the implementing function.",
         "module bees_trust_mfa;", "use bees_atoms;", "use wire_etf;"] + [f"use {u};" for u in units] + [""]
    L += ["export slot_of/3;", "export check_args/2;", "export run/2;", "export args_len_max/0;", "export term_depth_max/0;", ""]
    L.append("// the program's decode limits, from its .trust manifests (the literals of every decode below): args_len_max -1 when")
    L.append("// the manifests give none (the literals are then the ceiling, and the frame cap bounds the args)")
    L.append("fn args_len_max() -> int64 { %s }" % ("0 - 1" if args < 0 else str(args)))
    L.append("fn term_depth_max() -> int64 { %d }" % depth)
    L.append("fn term(sp: string) -> string {")
    L.append("    sequence proc[mem(normal), transport]")
    L.append("        xs: List[int64, mem(normal)] <- [131];")
    L.append("        h: string <- bytes_of(xs);")
    L.append("        parts: List[string, mem(normal)] <- [h, sp];")
    L.append("        s: string <- join_bytes(parts)")
    L.append("    produces pure s end")
    L.append("}")
    e = "0 - 1"
    for i, (mod, fn, ar, *_r) in reversed(list(enumerate(entries))):
        e = f'case ms == "{mod}" and fs == "{fn}" and a == {ar} of {{ true -> {i}; false -> {e} }}'
    L.append(f"fn slot_in(ms: string, fs: string, a: int64) -> int64 {{ {e} }}")
    L.append("fn slot_of(m: atom, f: atom, a: int64) -> int64 { slot_in(bees_atoms@spelling(m), bees_atoms@spelling(f), a) }")
    R = "{ code: int64, why: atom, value: string }"
    for i, (mod, fn, ar, unit, impl, elem, res) in enumerate(entries):
        lt = f"List[{elem}, mem(normal)]"
        L.append(f"// {i}: {mod}:{fn}/{ar} -> {unit}@{impl}")
        L.append(f"fn chk_{i}(sp: string) -> atom {{")
        L.append("    sequence proc[mem(normal), transport]")
        L.append(f"        r: (:ok, {lt}) | (:rejected, atom) <- decode((:etf), term(sp), {lim})")
        L.append(f"    produces pure case r of {{ (:ok, _xs: {lt}) -> :ok; (:rejected, w: atom) -> w }} end")
        L.append("}")
        L.append(f"fn enc_{i}(v: {res}) -> string {{")
        L.append("    sequence proc[mem(normal), transport]")
        L.append("        s: string <- encode((:etf), v);")
        L.append("        out: string <- byte_slice(s, 1, length_bytes(s))")
        L.append("    produces pure out end")
        L.append("}")
        L.append(f"fn out_{i}(r: (:ok, {res}) | (:error, atom)) -> {R} {{")
        L.append(f"    case r of {{ (:ok, v: {res}) -> {{ code: 0, why: :ok, value: enc_{i}(v) }}; (:error, w: atom) -> {{ code: 1, why: w, value: \"\" }} }}")
        L.append("}")
        L.append(f"fn run_{i}(sp: string) -> {R} {{")
        L.append("    sequence proc[mem(normal), transport]")
        L.append(f"        r: (:ok, {lt}) | (:rejected, atom) <- decode((:etf), term(sp), {lim})")
        L.append(f"    produces pure case r of {{ (:ok, xs: {lt}) -> out_{i}({unit}@{impl}(xs)); (:rejected, w: atom) -> {{ code: 2, why: w, value: \"\" }} }} end")
        L.append("}")
    L.append("fn check_args(slot: int64, sp: string) -> atom {")
    L.append("    case slot of {")
    for i in range(len(entries)):
        L.append(f"        {i} -> chk_{i}(sp);")
    L.append("        _: int64 -> bees_atoms@a_unsupported()")
    L += ["    }", "}"]
    L.append(f"fn run(slot: int64, sp: string) -> {R} {{")
    L.append("    case slot of {")
    for i in range(len(entries)):
        L.append(f"        {i} -> run_{i}(sp);")
    L.append('        _: int64 -> { code: 2, why: bees_atoms@a_unsupported(), value: "" }')
    L += ["    }", "}", ""]
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "bees_trust_mfa.silica"), "w") as fh:
        fh.write("\n".join(L))


def gen_edge(name, out, roles, uses=(), link="tls"):
    if not name.startswith("dangerous_"):
        raise SystemExit("the root unit of a TRUST node must be named dangerous_* (it installs FFI workers)")
    # TRUST is always TLS: the TLS link and its engine are in every TRUST program. The session part is a build option: it is
    # pasted when the program was built with the session code, that is when its session units are in lib/ beside the root
    # unit (mfa --sessions ROWS). Its trust_start, trust_listen and trpc_request replace the node part's (renamed here, in the
    # generated text only). Nothing is chosen from a configuration.
    lib = os.path.join(os.path.dirname(os.path.abspath(out)), "lib")
    mux = os.path.isfile(os.path.join(lib, "bees_trust_slots.silica"))
    pq = link == "pq"
    link_part = LINK_PQ if pq else LINK_TLS
    text = "// Generated by tools/bees_trust_gen.py from src/shim/bees_tcp_edge.part, src/shim/bees_trust_node.part, %s%s and %s. Do not edit.\n" \
        % (os.path.basename(link_part), ", bees_trust_mux.part" if mux else "", " ".join(os.path.basename(r) for r in roles))
    # with PQC_encrypt in the program the language's carrier module is named Carrier (tools/bees_pq_gen.py, LINK_FORMS)
    header = ["Carrier" if (pq and u == "carrier") else u for u in HEADER_USES]
    all_uses = header + (PQ_USES if pq else TLS_USES) + (MUX_USES if mux else [])
    text += "".join(f"use {u};\n" for u in all_uses + [u for u in uses if u not in all_uses])
    text += f"module {name};\n\n"
    node = open(NODE_PART).read()
    if mux:
        for fn in MUX_RENAMES:
            if node.count(f"\nfn {fn}(") != 1:
                raise SystemExit(f"bees_trust_gen: bees_trust_node.part no longer defines {fn} exactly once")
            node = node.replace(f"\nfn {fn}(", f"\nfn {fn}_b1(")
        node += "\n" + open(MUX_PART).read()
    text += open(TCP_PART).read() + "\n" + (SESSIONS_BUILT if mux else SESSIONS_NONE) + "\n" + open(link_part).read() + "\n" + node
    for r in roles:
        text += "\n" + open(r).read()
    # the type of a link's reference, in the node part and in a role that holds a link (a raw peer of the trials)
    text = text.replace("BEES_LINK_REF", "actor_ref" if pq else "dangerous_actor_ref")
    with open(out, "w") as fh:
        fh.write(text)
    if pq:
        with open(os.path.splitext(out)[0] + ".atoms", "w") as fh:
            fh.write("# generated by tools/bees_trust_gen.py: the atoms the PQNoise link part writes in this root unit\n"
                     + "".join(a + "\n" for a in PQ_ATOMS))


def main(argv):
    if len(argv) >= 4 and argv[1] == "mfa" and argv[2] == "-o":
        rest = argv[4:]
        depth = rows = None
        mfa_link = "tls"
        while len(rest) >= 2 and rest[0] in ("--config", "--depth", "--sessions", "--link"):
            if rest[0] == "--link":
                if rest[1] not in ("tls", "pq"):
                    print("error: --link is tls or pq: %r" % rest[1], file=sys.stderr)
                    return 2
                mfa_link = rest[1]
                rest = rest[2:]
                continue
            if rest[0] == "--config":
                print("error: --config is gone: the decode limits are the manifest's args_len_max and term_depth_max lines, and "
                      "the session code is --sessions ROWS (nothing is read from bees.config)", file=sys.stderr)
                return 2
            if rest[0] == "--depth":
                if not rest[1].isdigit() or not 1 <= int(rest[1]) <= DEPTH_CEILING:
                    print("error: --depth is not 1 to %d: %r" % (DEPTH_CEILING, rest[1]), file=sys.stderr)
                    return 2
                depth = int(rest[1])
            else:
                if not rest[1].isdigit() or not 1 <= int(rest[1]) <= 64:
                    print("error: --sessions is not 1 to 64: %r" % rest[1], file=sys.stderr)
                    return 2
                rows = int(rest[1])
            rest = rest[2:]
        entries, lim = parse_all(rest)
        args, dep, lit = limits(lim, depth)
        gen_mfa(argv[3], entries, lit, args, dep)
        if rows is not None:
            sys.path.insert(0, HERE)
            import bees_trust_mux_gen as M
            M.generate(argv[3], rows, mfa_link)
        return 0
    if len(argv) >= 5 and argv[1] == "edge":
        rest, uses, link = argv[2:], [], "tls"
        while len(rest) >= 2 and rest[0] in ("--use", "--link"):
            if rest[0] == "--link":
                if rest[1] not in ("tls", "pq"):
                    print("error: --link is tls or pq: %r" % rest[1], file=sys.stderr)
                    return 2
                link = rest[1]
            else:
                uses.append(rest[1])
            rest = rest[2:]
        if len(rest) < 3:
            print(__doc__, file=sys.stderr)
            return 2
        gen_edge(rest[0], rest[1], rest[2:], uses, link)
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
