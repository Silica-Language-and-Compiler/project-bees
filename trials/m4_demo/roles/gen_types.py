#!/usr/bin/env python3
"""Writes the m4_payload library unit (the demo's payload: type texts and the builders) and the two manifests' message lines.

The payload `body` uses every type the typed subset of contract/wire-v1.md section 5 allows (encoded by the language's
encode((:etf), value) through the generated bees_msgs): the eight integer widths, float64, boolean,
char, atom, string, a tuple, a record, and lists (of integers, strings, floats, bytes, records and lists). A request is
{ reply_to: atom, seq: int64, body } and the answer { n: int64, seq: int64, body }. `python3 roles/gen_types.py` rewrites
roles/types.role, nodes/a/node.wire and nodes/b/node.wire; the outputs are committed.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "tools"))
import trial_ports  # noqa: E402  (the one table of the trials' ports)

PORT = trial_ports.port("m4_demo")
ITEM = "{ k: atom, v: int16, ok: boolean }"
GROUPS = [
    ("ints", [("i8", "int8"), ("i16", "int16"), ("i32", "int32"), ("i64", "int64")]),
    ("uints", [("u8", "uint8"), ("u16", "uint16"), ("u32", "uint32"), ("u64", "uint64")]),
    # f32 is a float64 holding the value a float32 0.1 has: Silica v0.1.7 gives a float32 no (:etf) form (E2419: ETF
    # carries a float only as a float64, and the language has no type conversions)
    ("floats", [("f32", "float64"), ("f64", "float64")]),
    ("scalars", [("flag", "boolean"), ("ch", "char"), ("who", "atom"), ("text", "string")]),
    ("comp", [("pair", "(int8, string, boolean)"), ("one", ITEM)]),
    ("lists", [("nums", "List[int32]"), ("items", "List[%s]" % ITEM), ("tags", "List[string]")]),
    ("more", [("fs", "List[float64]"), ("blob", "List[uint8]"), ("grid", "List[List[uint8]]")]),
]
# (the generated unit grows with the number of fields of one record: a single record of 22 fields did not compile in 300 s, so the
# payload is groups of 2 to 4 fields)
FIELDS = [(g, "{ " + ", ".join(f"{n}: {t}" for n, t in fs) + " }") for g, fs in GROUPS]


def mem(t):
    """the type text with the list form the code uses: List[T, mem(normal)]"""
    out, i = "", 0
    while i < len(t):
        if t.startswith("List[", i):
            depth, j = 1, i + 5
            while depth:
                depth += {"[": 1, "]": -1}.get(t[j], 0)
                j += 1
            out += "List[" + mem(t[i + 5:j - 1]) + ", mem(normal)]"
            i = j
        else:
            out += t[i]
            i += 1
    return out


def rec(fields, m=False):
    return "{ " + ", ".join(f"{n}: {mem(t) if m else t}" for n, t in fields) + " }"


# The language's derived record decoder takes four arguments plus one per field, and AArch64 passes at most eight in registers,
# so a record of more than four fields cannot be decoded on silica-999926 (SD-37). The seven groups are therefore two halves:
# body = { num: { ints, uints, floats, scalars }, rest: { comp, lists, more } }.
HALVES = [("num", rec(FIELDS[:4])), ("rest", rec(FIELDS[4:]))]
BODY, BODY_M = rec(HALVES), rec(HALVES, True)
REQ = "{ reply_to: atom, seq: int64, body: %s }" % BODY
RESP = "{ n: int64, seq: int64, body: %s }" % BODY
REQ_M = "{ reply_to: atom, seq: int64, body: %s }" % BODY_M
RESP_M = "{ n: int64, seq: int64, body: %s }" % BODY_M
ITEM_M = ITEM


def lst(name, t, elems):
    """statements that build a list of the given element expressions (the first element ends up first)"""
    tm = mem(t)
    lines = [f"        {name}0: List[{tm}, mem(normal)] <- empty[{tm}, mem(normal)]();"]
    k = 0
    for e in reversed(elems):
        k += 1
        lines.append(f"        {name}e{k}: {tm} <- {e};")
        lines.append(f"        {name}{k}: List[{tm}, mem(normal)] <- prepend[{tm}, mem(normal)]({name}e{k}, {name}{k-1});")
    return lines, f"{name}{k}"


def build():
    L = []
    nums, nums_v = lst("nums", "int32", ["1", "-2", "2147483647"])
    it, it_v = lst("it", ITEM, ["{ k: bees_atoms@a_z(), v: 5, ok: false }", "{ k: bees_atoms@a_alpha(), v: -300, ok: true }"])
    tg, tg_v = lst("tg", "string", ['"x"', '"yy"'])
    fs, fs_v = lst("fs", "float64", ["1.5", "2.25"])
    bl, bl_v = lst("bl", "uint8", ["0", "127", "255"])
    g1, g1_v = lst("ga", "uint8", ["1", "2"])
    g2, g2_v = lst("gb", "uint8", ["3"])
    g, g_v = lst("gr", "List[uint8]", [g1_v, g2_v])
    L += nums + it + tg + fs + bl + g1 + g2 + g
    L.append(f"        b: {mem(BODY)} <- {{ num: {{ ints: {{ i8: -128, i16: -32768, i32: -2147483648, i64: -9007199254740993 }}, "
             f"uints: {{ u8: 255, u16: 65535, u32: 4294967295, u64: 18446744073709551615 }}, "
             f"floats: {{ f32: 0.10000000149011612, f64: 3.141592653589793 }}, "
             f'scalars: {{ flag: true, ch: \'q\', who: bees_atoms@a_status_ok(), text: "hello, node b" }} }}, '
             f'rest: {{ comp: {{ pair: (-5, "pair", true), one: {{ k: bees_atoms@a_alpha(), v: 7, ok: true }} }}, '
             f"lists: {{ nums: {nums_v}, items: {it_v}, tags: {tg_v} }}, more: {{ fs: {fs_v}, blob: {bl_v}, grid: {g_v} }} }} }}")
    return L


def write_role():
    body_lines = build()
    t = []
    t.append("// GENERATED by roles/gen_types.py: the payload of the M4 demo (every type of the typed subset), its builders, the golden")
    t.append("// comparison and the report lines. A library unit, so that the long type texts are compiled once and not in every program.")
    t.append("module m4_payload;\nuse wire_etf;\nuse bees_atoms;\nuse bees_msgs;\n")
    t.append("export make_body/0;\nexport make_req/2;\nexport send_req/1;\nexport probe_payload/0;\nexport answer/2;\nexport req_intact/1;\nexport resp_intact/1;\nexport control/1;")
    t.append("export report_request/2;\nexport report_answer/2;\nexport num_text/1;\n")
    t.append(f"fn make_body() -> {mem(BODY)} {{")
    t.append("    sequence proc[mem(normal)]")
    t += body_lines
    t.append("    produces pure b end")
    t.append("}")
    t.append(f"fn make_req(seq: int64, reply_to: atom) -> {mem(REQ)} {{")
    t.append("    sequence")
    t.append(f"        b: {mem(BODY)} <- make_body();")
    t.append(f"        r: {mem(REQ)} <- {{ reply_to: reply_to, seq: seq, body: b }}")
    t.append("    produces pure r end")
    t.append("}")
    t.append(f"fn make_resp(n: int64, seq: int64, b: {mem(BODY)}) -> {mem(RESP)} {{ {{ n: n, seq: seq, body: b }} }}")
    t.append("""
// the client's request to the registered name svc; the answer goes to the name `answers` (the request's reply_to)
fn send_req(seq: int64) -> boolean {
    sequence proc[concurrency]
        r: %(REQ)s <- make_req(seq, bees_atoms@a_answers());
        ok: boolean <- cast_registered(bees_atoms@a_svc(), r impl ActorMessage {})
    produces pure ok end
}
// the payload of a request as ETF bytes, the language's encode (for the program that injects hostile frames)
fn probe_payload() -> string {
    sequence
        r: %(REQ)s <- make_req(901, bees_atoms@a_answers());
        p: string <- bees_msgs@enc_svc(r)
    produces pure p end
}
// the service's answer: the same body, to the name the request names
fn answer(msg: %(REQ)s, n: int64) -> boolean {
    sequence proc[concurrency]
        resp: %(RESP)s <- make_resp(n, msg.seq, msg.body);
        ok: boolean <- cast_registered(msg.reply_to, resp impl ActorMessage {})
    produces pure ok end
}
fn yes_no(b: boolean) -> string { case b of { true -> "true"; false -> "FALSE" } }
// the numbers the demo prints (no integer-to-text conversion exists, so each is a lookup; any other value prints as ?)
fn num_text(n: int64) -> string {
    case n of {
        0 -> "0"; 1 -> "1"; 2 -> "2"; 3 -> "3"; 4 -> "4"; 5 -> "5"; 6 -> "6"; 900 -> "900"; 1000 -> "1000"; 2000 -> "2000"; 3000 -> "3000"; 4000 -> "4000";
        _: int64 -> "?"
    }
}
fn groups_text(b: %(BODY)s) -> string {
    concat(concat(concat(" payload ints=", yes_no(ints_ok(b))), concat(" floats=", yes_no(floats_ok(b)))), concat(concat(" scalars=", yes_no(scalars_ok(b))), concat(" lists=", yes_no(lists_ok(b)))))
}
// one println per line, so that a line is not split by another actor's output
fn report_request(msg: %(REQ)s, ok: boolean) -> atom {
    sequence proc[device_io]
        _: atom <- println(concat(concat(concat("service: request seq=", num_text(msg.seq)), concat(" reply_to=", bees_atoms@spelling(msg.reply_to))), concat(concat(" intact=", yes_no(ok)), groups_text(msg.body))))
    produces pure :ok end
}
fn report_answer(msg: %(RESP)s, ok: boolean) -> atom {
    sequence proc[device_io]
        _: atom <- println(concat(concat(concat("client: answer n=", num_text(msg.n)), concat(" seq=", num_text(msg.seq))), concat(concat(" intact=", yes_no(ok)), groups_text(msg.body))))
    produces pure :ok end
}
""" % {"REQ": mem(REQ), "RESP": mem(RESP), "BODY": mem(BODY)})
    t.append("""
// ---- the golden comparison: the received value is encoded again (the language's encode, through bees_msgs) and the frame is
// compared with the encoding of the value the sender built (make_body: constants), so every field, floats and list elements
// included, is compared as the language writes it (Silica-to-Silica frames are canonical: equal values, equal bytes).
fn req_intact(msg: %(REQ)s) -> boolean {
    sequence
        e: %(REQ)s <- make_req(msg.seq, msg.reply_to);
        a: string <- bees_msgs@enc_svc(msg);
        c: string <- bees_msgs@enc_svc(e);
        ok: boolean <- (length_bytes(a) > 0) and (a == c)
    produces pure ok end
}
// resp_same(msg, dn): is the answer what the service sends for the payload, with n changed by dn? (dn 0: the golden comparison)
fn resp_same(msg: %(RESP)s, dn: int64) -> boolean {
    sequence
        b: %(BODY)s <- make_body();
        e: %(RESP)s <- make_resp(msg.n + dn, msg.seq, b);
        a: string <- bees_msgs@enc_answers(msg);
        c: string <- bees_msgs@enc_answers(e);
        ok: boolean <- (length_bytes(a) > 0) and (a == c)
    produces pure ok end
}
fn resp_intact(msg: %(RESP)s) -> boolean { resp_same(msg, 0) }
// the negative control: the same comparison with an expected value that differs in one field must say no
fn control(msg: %(RESP)s) -> boolean { resp_same(msg, 1) == false }

// ---- per-group evidence on the received body (plain == on same-typed values; the byte comparison above covers everything)
fn ints_ok(b: %(BODY)s) -> boolean {
    (b.num.ints.i8 == -128) and (b.num.ints.i16 == -32768) and (b.num.ints.i32 == -2147483648) and (b.num.ints.i64 == -9007199254740993) and (b.num.uints.u8 == 255) and (b.num.uints.u16 == 65535) and (b.num.uints.u32 == 4294967295) and (b.num.uints.u64 == 18446744073709551615)
}
fn floats_ok(b: %(BODY)s) -> boolean { (b.num.floats.f32 == 0.10000000149011612) and (b.num.floats.f64 == 3.141592653589793) }
// by its code: a char the language's decode builds (char_of_code) does not match the pattern 'q' on silica-999926 (SD-38)
fn is_q(c: char) -> boolean { char_code(c) == 113 }
fn scalars_ok(b: %(BODY)s) -> boolean { b.num.scalars.flag and is_q(b.num.scalars.ch) and (b.num.scalars.who == bees_atoms@a_status_ok()) and (b.num.scalars.text == "hello, node b") }
fn lists_ok(b: %(BODY)s) -> boolean {
    sequence proc[mem(normal)]
        n1: int64 <- length[int32, mem(normal)](b.rest.lists.nums);
        n2: int64 <- length[%(ITEMM)s, mem(normal)](b.rest.lists.items);
        n3: int64 <- length[string, mem(normal)](b.rest.lists.tags);
        n4: int64 <- length[float64, mem(normal)](b.rest.more.fs);
        n5: int64 <- length[uint8, mem(normal)](b.rest.more.blob);
        n6: int64 <- length[List[uint8, mem(normal)], mem(normal)](b.rest.more.grid);
        ok: boolean <- (n1 == 3) and (n2 == 2) and (n3 == 2) and (n4 == 2) and (n5 == 3) and (n6 == 2)
    produces pure ok end
}
""" % {"REQ": mem(REQ), "RESP": mem(RESP), "BODY": mem(BODY), "ITEMM": ITEM_M})
    for node in ("a", "b"):
        os.makedirs(os.path.join(HERE, "..", "nodes", node, "lib"), exist_ok=True)
        open(os.path.join(HERE, "..", "nodes", node, "lib", "m4_payload.silica"), "w").write("\n".join(t) + "\n")


def write_manifests():
    for node, text in (("a", NODE_A), ("b", NODE_B)):
        open(os.path.join(HERE, "..", "nodes", node, "node.wire"), "w").write(text)


NODE_A = f"""# M4 node a: the service. Listens for b; serves svc; has a proxy for b's `answers` (the reply_to name of the requests).
# GENERATED by roles/gen_types.py
node   a@127.0.0.1
peer   b@127.0.0.1 127.0.0.1 {PORT} listen
remote answers @ b@127.0.0.1 cast {RESP}
local  svc cast {REQ}
"""
NODE_B = f"""# M4 node b: the client. Dials a; has a proxy for a's svc; serves answers.
# GENERATED by roles/gen_types.py
node   b@127.0.0.1
peer   a@127.0.0.1 127.0.0.1 {PORT} dial
remote svc @ a@127.0.0.1 cast {REQ}
local  answers cast {RESP}
"""

def expand_templates():
    """roles/*.role.in -> roles/*.role, with REQ_T, RESP_T and BODY_T replaced by the type texts of the code (List[T, mem(normal)])"""
    for f in sorted(os.listdir(HERE)):
        if f.endswith(".role.in"):
            s = open(os.path.join(HERE, f)).read()
            s = s.replace("REQ_T", mem(REQ)).replace("RESP_T", mem(RESP)).replace("BODY_T", mem(BODY))
            s = "// GENERATED from roles/%s by roles/gen_types.py: do not edit.\n" % f + s
            open(os.path.join(HERE, f[:-3]), "w").write(s)


if __name__ == "__main__":
    write_role()
    write_manifests()
    expand_templates()
