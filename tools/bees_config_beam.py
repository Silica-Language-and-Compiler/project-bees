#!/usr/bin/env python3
"""bees_config_beam: the generator of the two BEAM-mode units a node program needs (milestone N2). It READS NOTHING ITSELF: every
value comes from the one bees.config reader, tools/bees_conf.py (N0.2), which merged the beam half that used to live here with
N3's trust half.

    bees_config_beam.py check    --config FILE MANIFEST.wire...                       validate only
    bees_config_beam.py generate --config FILE [--beam FILE.beam] -o OUT_DIR MANIFEST.wire...

BUILD-TIME STAND-IN (bees_conf.py's header): the file is read when the program is built, not at boot, because Silica cannot read a
file at boot yet. In BEAM mode a violation stops the build with the reader's one line `bees.config:LINE: PATH: MESSAGE` and exit
status 1 (so no actor ever starts); the values are written into the generated unit `beam_conf` as constants. The cookie file itself
is NOT built in: its path is, and the native edge reads the file at each handshake (checking that it is a regular file, not readable
by group or others, 1 to 255 bytes of ASCII 32..126).

Generated (generate):

  beam_conf.silica   the effective BEAM-mode values: auth_cookie, cookie_path (absolute), creation, epmd_external,
                     epmd_address (this host's EPMD, for ALIVE2), epmd_lookup_address (the peer host's EPMD, for PORT_PLEASE2),
                     io_ms, tick_ms, link_dials, link_peer, link_address, link_by_epmd, link_host, link_resolve (the link's host
                     is a name the resolver edge turns into an IPv4 literal at boot, N1), link_port, link_peer_short,
                     register_epmd, node_short, frame_max, summary (the sanitized boot summary, rule 11) and banner.
  beam_peers.silica  the BEAM-mode proxies (one per `remote` line, registered under the name, encoding with bees_msgs and
                     writing REG_SEND with this node's creation), the reaper, and the table of pids this node hands out; and
                     (a BEES-side unit: it reads nothing of beam_conf, the application's. The node's creation and frame cap are
                     run-time values of the record, handed to start_proxies(peer, tx, mgr, cr, fm) by the node code and kept as
                     the scalars cr and fm in each proxy's and each pending table's state, SD-35.)
                     bees_gen (B3, inter-nodal-modes.md 4.7, D49): per remote gen call a forwarder registered as <name>_call and a
                     pending table of `inflight` scalar slots (pend_<name>), a $gen_cast proxy for a remote gen cast, the
                     answer deliverers (start_answer), and per local gen_server a per-request worker (start_call_worker) that
                     calls its call half and sends {Tag, Reply} back.

The `.beam` manifest (build time: it changes generated code, so it is not a bees.config option) has one kind of line:

    pid <remote name> deliver <local name>

The proxy of <remote name> HANDS OUT its pid: its payload on the wire is the tuple {Pid, Value} (Pid a NEW_PID_EXT of this
node: id = the proxy's number, serial 0, this node's creation), so the receiving Erlang process can answer `Pid ! Reply`, link
to it, unlink and monitor it. A SEND (control message 2) to that pid is decoded with <local name>'s declared type and delivered
to <local name>; a LINK to it is accepted and counted. A pid without a `pid` line is not handed out: a SEND to it is dropped and
counted, a LINK to it is answered EXIT noproc.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bees_conf as C  # noqa: E402
import bees_dist_gen as D  # noqa: E402
import bees_wire_gen as W  # noqa: E402

BEAM_FRAME_MAX = C.BEAM_FRAME_MAX
ConfigError = C.ConfError


class BeamManifestError(Exception):
    """an error in the .beam manifest (build time, not a bees.config verdict)"""


def validate(cfg_path, manifest):
    """the one reader (tools/bees_conf.py) in the context of the manifest -> the effective BEAM-mode values"""
    conf = C.validate(cfg_path, manifest)
    if conf["mode"] != "beam":
        raise C.ConfError(1, "mode", "trust, but this program is built with the BEAM-mode node (tools/bees_config_beam.py)",
                          os.path.basename(cfg_path))
    eff = dict(conf["beam"])
    eff["creation"] = conf["node"]["creation"]
    return eff


# ---------------------------------------------------------------- generation
def lit(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def link_summary(eff):
    """`link=NAME role=ROLE[ via epmd]` for a one-link node (unchanged since N2); `links=N NAME:ROLE[:epmd],...` for more"""
    links = eff["links"]
    if len(links) == 1:
        return f"link={eff['link_peer_name']} role={'dial' if eff['link_dials'] else 'listen'}{' via epmd' if eff['link_by_epmd'] else ''}"
    return f"links={len(links)} " + ",".join(f"{k['name']}:{'dial' if k['dials'] else 'listen'}{':epmd' if k['by_epmd'] else ''}" for k in links)


def case_fn(name, ty, values, default):
    """fn NAME(i: int64) -> TY { case i of { 0 -> v0; ...; _: int64 -> default } }"""
    arms = "".join(f"        {k} -> {v};\n" for k, v in enumerate(values))
    return f"fn {name}(i: int64) -> {ty} {{\n    case i of {{\n{arms}        _: int64 -> {default}\n    }}\n}}"


def spec_fn(name, _unused, raw):
    """fn NAME() -> string: the bytes `raw` (bytes_of over a list literal: a string literal cannot hold a NUL byte), or "" """
    if not raw:
        return f'fn {name}() -> string {{ "" }}'
    return "\n".join([f"fn {name}() -> string {{", "    sequence proc[mem(normal), transport]",
                      f"        xs: List[int64, mem(normal)] <- [{', '.join(str(x) for x in raw)}];", "        s: string <- bytes_of(xs)",
                      "    produces pure s end", "}"])


# the record bees_check_beam describes (config-passed-in step 2): what the configuration says, nothing derived
B_TYPE = ("{ auth: { auth: string, cookie_file: string, redial: { initial_ms: int64, max_ms: int64, on: boolean }, tls_verify: string, transport: string }, "
          "links: List[{ by_epmd: boolean, dials: boolean, host: string, name: string, port: int64 }, mem(normal)], "
          "net: { epmd: { mode: string, port: int64 }, listen_address: string, listen_port: int64 }, node: { creation: int64, name: string }, "
          "time: { frame_max: int64, io_ms: int64, open_ms: int64, tick_ms: int64 }, tls: { ca_file: string, cert_file: string, key_file: string } }")
L_TYPE = "{ by_epmd: boolean, dials: boolean, host: string, name: string, port: int64 }"


def cfg_fns(eff, tls, lit):
    """fn cfg() -> B and fn cfg_with(io_ms, tick_ms, cookie) -> B: the effective values as the record, the second with a test
    variant's timing and cookie file (the M3-style variants of the trials' roles)"""
    b = lambda v: "true" if v else "false"  # noqa: E731
    links = []
    for k in eff["links"]:
        if k["dials"]:
            links.append(f'{{ by_epmd: {b(k["by_epmd"])}, dials: true, host: {lit(k["host"])}, name: {lit(k["name"])}, port: {0 if k["by_epmd"] else k["port"]} }}')
        else:
            links.append(f'{{ by_epmd: false, dials: false, host: "", name: {lit(k["name"])}, port: 0 }}')
    la = eff["listener_address"]
    lport = int(la.rsplit(":", 1)[1]) if eff["listens"] and la else 0
    paths = eff.get("tls_paths", {})
    tls_rec = (f'{{ ca_file: {lit(paths.get("cacertfile", ""))}, cert_file: {lit(paths.get("certfile", ""))}, key_file: {lit(paths.get("keyfile", ""))} }}'
               if tls else '{ ca_file: "", cert_file: "", key_file: "" }')
    verify = eff.get("tls_verify", "") if tls else ""

    def rec(io, tick, cookie):
        return ("{ auth: { auth: " + lit(eff["auth"]) + ", cookie_file: " + cookie + ", redial: { initial_ms: " + str(eff["redial_initial_ms"])
                + ", max_ms: " + str(eff["redial_max_ms"]) + ", on: " + b(eff["redial"]) + " }, tls_verify: " + lit(verify)
                + ", transport: " + lit("tls" if tls else "tcp") + " }, links: xs, net: { epmd: { mode: " + lit(eff["epmd"]) + ", port: "
                + str(eff["epmd_port"]) + " }, listen_address: " + lit(eff["listen_address"]) + ", listen_port: " + str(lport)
                + " }, node: { creation: " + str(eff["creation"]) + ", name: " + lit(eff["node"]) + " }, time: { frame_max: "
                + str(eff["frame_max"]) + ", io_ms: " + io + ", open_ms: " + str(eff["open_ms"]) + ", tick_ms: " + tick + " }, tls: "
                + tls_rec + " }")
    return ["", f"fn cfg_links() -> List[{L_TYPE}, mem(normal)] {{", "    sequence proc[mem(normal)]",
            f"        xs: List[{L_TYPE}, mem(normal)] <- [{', '.join(links)}]", "    produces pure xs end", "}",
            f"fn cfg_with(io_ms: uint64, tick_ms: uint64, cookie: string) -> {B_TYPE} {{",
            f"    xs: List[{L_TYPE}, mem(normal)] <- cfg_links();",
            "    " + rec("to_int64(io_ms)", "to_int64(tick_ms)", "cookie"), "}",
            f"fn cfg() -> {B_TYPE} {{ cfg_with(io_ms(), tick_ms(), cookie_path()) }}"]


def gen_conf(out_dir, eff, cfg_path):
    b = lambda v: "true" if v else "false"  # noqa: E731
    where = eff["listen_address"]
    banner = ("[bees] BEAM mode: Erlang cookie authentication, no encryption (transport tcp, %s); a downgrade from TRUST" % where
              if eff["auth"] == "cookie" else
              "[bees] BEAM mode with auth none: TEST ONLY, no authentication, no encryption (%s)" % where)
    tls = bool(eff.get("tls"))
    if tls:
        # N2T (spikes/N2T-beam-tls.md): the link is the Erlang distribution protocol inside TLS; the profile is fixed (ruled 2026-11-18)
        banner = ("[bees] BEAM mode: Erlang cookie authentication inside TLS 1.3 (transport tls, %s against cacertfile, %s); "
                  "key exchange X25519MLKEM768 or classical X25519; certificates Ed25519, ECDSA P-256 or RSA (PSS, 2048 bits or more); a downgrade from TRUST"
                  % (eff["tls_verify"], where))
    summary = (f"[bees] mode=beam node={eff['node']} transport={'tls tls_verify=' + eff['tls_verify'] if tls else 'tcp'} auth={eff['auth']} creation={eff['creation']} "
               f"epmd={eff['epmd']} epmd_port={eff['epmd_port']} net_tick io_ms={eff['io_ms']} tick_ms={eff['tick_ms']} "
               f"{link_summary(eff)} frame_size_max={eff['frame_max']}")
    ln = ["// Generated by tools/bees_config_beam.py from " + os.path.basename(cfg_path) + " and the manifest. Do not edit.",
          "// THE APPLICATION'S SIDE (development-plan/config-passed-in.md, step 2): a trial stands in for an application that read",
          "// bees.config itself; this unit holds what it read. BEES reads nothing of it: the program passes cfg() (or cfg_with(...),",
          "// a test variant's timing and cookie file) to beam_start, and BEES checks every value (bees_check_beam). The other",
          "// functions are the values as the trials' own code reads them. The cookie is not here: only its file's path, which the",
          "// native edge reads at each handshake.",
          "module beam_conf;", ""]
    fns = [
        ("auth_cookie", "boolean", b(eff["auth"] == "cookie")),
        ("cookie_path", "string", lit(eff["cookie_path"])),
        ("creation", "int64", str(eff["creation"])),
        ("epmd_external", "boolean", b(eff["epmd"] == "external")),
        ("epmd_address", "string", lit(f"127.0.0.1:{eff['epmd_port']}:{eff['open_ms']}")),
        ("open_text", "string", lit(str(eff["open_ms"]))),
        ("open_ms", "int64", str(eff["open_ms"])),
        ("epmd_port", "int64", str(eff["epmd_port"])),
        ("epmd_lookup_address", "string", lit(f"{eff['link_host']}:{eff['epmd_port']}:{eff['open_ms']}")),
        ("io_ms", "uint64", str(eff["io_ms"])),
        ("tick_ms", "uint64", str(eff["tick_ms"])),
        ("link_dials", "boolean", b(eff["link_dials"])),
        ("link_peer", "int64", str(eff["link_peer"])),
        ("link_address", "string", lit(eff["link_address"] + (f":{eff['open_ms']}" if eff["link_dials"] and eff["link_address"] else ""))),
        ("link_by_epmd", "boolean", b(eff["link_by_epmd"])),
        ("link_host", "string", lit(eff["link_host"])),
        ("link_resolve", "boolean", b(eff["link_dials"] and eff["link_host_kind"] == "name")),
        ("link_port", "int64", str(eff["link_port"])),
        ("link_peer_short", "string", lit(eff["link_peer_name"].split("@", 1)[0])),
        ("register_epmd", "boolean", b(eff["register_epmd"])),
        ("node_short", "string", lit(eff["node"].split("@", 1)[0])),
        ("frame_max", "int64", str(eff["frame_max"])),
        ("summary", "string", lit(summary)),
        ("banner", "string", lit(banner)),
        ("redial", "boolean", b(eff["redial"])),
        ("redial_initial_ms", "int64", str(eff["redial_initial_ms"])),
        ("redial_max_ms", "int64", str(eff["redial_max_ms"])),
        ("listens", "boolean", b(eff["listens"])),
        ("listener_address", "string", lit(eff["listener_address"])),
        ("tls", "boolean", b(tls)),
    ]
    # N2b: one entry per manifest peer line, indexed like bees_peers@peer_index (the scalars above are the first link's)
    links = eff["links"]
    host_of = lambda k: k["host"]  # noqa: E731
    indexed = [
        ("link_dials_of", "boolean", [b(k["dials"]) for k in links], "false"),
        ("link_by_epmd_of", "boolean", [b(k["by_epmd"]) for k in links], "false"),
        ("link_resolve_of", "boolean", [b(k["resolve"]) for k in links], "false"),
        ("link_host_of", "string", [lit(host_of(k)) for k in links], '""'),
        ("link_port_of", "int64", [str(k["port"]) for k in links], "0"),
        ("link_address_of", "string", [lit(k["address"] + (f":{eff['open_ms']}" if k["dials"] and k["address"] else "")) for k in links], '""'),
        ("epmd_lookup_address_of", "string", [lit(f"{k['host']}:{eff['epmd_port']}:{eff['open_ms']}") for k in links], '""'),
        ("peer_short", "string", [lit(k["name"].split("@", 1)[0]) for k in links], '""'),
    ]
    # N2T: what the TLS engine (native/tls, profile 16) is given at a connection's open: this node's certfile, keyfile and cacertfile
    # (absolute paths), a flag field the BEAM profile does not use ("0") and, for a dialed peer, the host part of the peer's node name,
    # which is sent as SNI and checked against the server's certificate (as a stock Erlang node does); each field is ended by a NUL
    # byte, so the value is written as bytes (a string literal cannot hold NUL). A plaintext node gets empty strings.
    paths = eff.get("tls_paths", {})
    own = b"".join(paths[kk].encode() + b"\0" for kk in ("certfile", "keyfile", "cacertfile")) + b"0\0" if tls else b""
    spec_fns = [spec_fn("tls_server_spec", "", own)]
    spec_fns += [spec_fn(f"tls_client_spec_{i}", "", own + k["name"].split("@", 1)[-1].encode() + b"\0" if tls and k["dials"] else b"")
                 for i, k in enumerate(links)]
    spec_fns.append(case_fn("tls_client_spec_of", "string", [f"tls_client_spec_{i}()" for i in range(len(links))], '""'))
    ln += [f"export {n}/0;" for n, _, _ in fns] + [f"export {n}/1;" for n, _, _, _ in indexed]
    ln += ["export tls_server_spec/0;", "export tls_client_spec_of/1;", "export cfg/0;", "export cfg_with/3;", ""]
    ln += cfg_fns(eff, tls, lit)
    ln += [f"fn {n}() -> {t} {{ {v} }}" for n, t, v in fns]
    ln += [""] + [case_fn(n, t, vs, d) for n, t, vs, d in indexed] + spec_fns
    with open(os.path.join(out_dir, "beam_conf.silica"), "w") as out:
        out.write("\n".join(ln) + "\n")


def parse_beam(path, d):
    """-> {remote name: local name} from `pid <remote> deliver <local>` lines."""
    pids = {}
    if not path:
        return pids
    rem = [r[0] for r in d["remotes"]]
    loc = [l[0] for l in d["locals"]]
    with open(path) as fh:
        for n, line in enumerate(fh, 1):
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            t = line.split()
            where = f"{os.path.basename(path)}:{n}"
            if len(t) != 4 or t[0] != "pid" or t[2] != "deliver":
                raise BeamManifestError(f"{where}: expected: pid <remote name> deliver <local name>")
            if t[1] not in rem:
                raise BeamManifestError(f"{where}: {t[1]} is not a remote name of the manifest")
            if t[3] not in loc:
                raise BeamManifestError(f"{where}: {t[3]} is not a local name of the manifest")
            if d["info"][t[1]]["gen"]:
                raise BeamManifestError(f"{where}: {t[1]} is a gen line: a gen call's pid is its answers' address, and a gen cast is "
                                        "{'$gen_cast', Msg}, so no pid is handed out with it")
            if t[1] in pids:
                raise BeamManifestError(f"{where}: {t[1]} already hands out its pid")
            pids[t[1]] = t[3]
    return pids


# cr: the node's creation; fm: its frame cap. Both are the record's values at run time (config-passed-in step 5), scalars (SD-35).
STATE = "{ tx: actor_ref, id: int64, cr: int64, fm: int64 }"
POL = "stack_policy(0, :keep_last_message), state_policy(:keep_state_area)"
ADDR = "bees_peers@node_name(), st.cr"


def gen_types(n, info, msgs):
    """the Silica types of a remote gen_server's call: (request, reply, pending-table message, answer, pending-table state)"""
    req, rep = W.silica(msgs[n + "_call"]), W.silica(msgs[n + "_reply"])
    pm = f"(:call, int64, uint64, {req}) | (:answer, string) | (:expire, int64) | (:down, int64)"
    rt = f"(:reply, int64, {rep}) | (:failed, int64, atom)"
    k = info["inflight"]
    pst = "{ tx: actor_ref, id: int64, cr: int64, fm: int64, next: int64, " + ", ".join([f"n{j}: int64" for j in range(k)] + [f"t{j}: int64" for j in range(k)]) + " }"
    return req, rep, pm, rt, pst


def pend_unit(n, k, info, msgs):
    """bees_gen, outbound (cast and cast back, ruled 2026-11-24): the pending table of remote gen_server n (proxy number k).
    fwd_<n>, registered as <n>_call, takes the caller's (:call, Tag, TimeoutMs, Request) and forwards it, and every answer, to
    pend_<n>, which is not registered (so the reaper can end the forwarder at once and still tell the table the link is gone).
    pend_<n> writes REG_SEND {'$gen_call', {Pid, Ref}, Request} to <n> on the peer (Pid this node's pid number k, Ref one of
    beam_dist@ref_bytes with the call's number), arms a timer, and keeps (number, Tag) in one of `inflight` slots of scalars (an
    actor that lives as long as a link holds no heap value, SD-35). The answer {Ref, Reply} comes as a SEND to Pid; it is cast to
    the reply name as (:reply, Tag, Reply). A call that is not answered in time answers (:failed, Tag, timeout); a call when every
    slot is in use (:failed, Tag, max_inflight); a request too large for a frame (:failed, Tag, too_large); and when the link is
    lost every waiting call answers (:failed, Tag, noconnection). An answer that comes after its call stopped waiting is dropped."""
    req, rep, pm, rt, pst = gen_types(n, info, msgs)
    K = info["inflight"]
    g = f"g{k}_"
    who = f"bees_atoms@spelling(bees_atoms@a_{n}())"
    ln = [f"// ---- bees_gen: the pending table of remote gen_server {n} (proxy {k}, inflight {K}), its forwarder and its answers"]
    free = "0 - 1"
    for j in reversed(range(K)):
        free = f"case st.n{j} < 0 of {{ true -> {j}; false -> {free} }}"
    ln.append(f"fn {g}free(st: {pst}) -> int64 {{ {free} }}")
    find = "0 - 1"
    for j in reversed(range(K)):
        find = f"case st.n{j} == n of {{ true -> {j}; false -> {find} }}"
    ln.append(f"fn {g}find(st: {pst}, n: int64) -> int64 {{ case n < 0 of {{ true -> 0 - 1; false -> {find} }} }}")
    arms = "".join(f"        {j} -> st.t{j};\n" for j in range(K))
    ln += [f"fn {g}tag(st: {pst}, i: int64) -> int64 {{", "    case i of {", arms + "        _: int64 -> 0", "    }", "}"]

    def rec(nxt, slot=None):
        f = ["tx: st.tx", "id: st.id", "cr: st.cr", "fm: st.fm", f"next: {nxt}"]
        f += [f"n{j}: n" if j == slot else f"n{j}: st.n{j}" for j in range(K)]
        f += [f"t{j}: t" if j == slot else f"t{j}: st.t{j}" for j in range(K)]
        return "{ " + ", ".join(f) + " }"
    arms = "".join(f"        {j} -> {rec('nxt', j)};\n" for j in range(K))
    ln += [f"fn {g}set(st: {pst}, i: int64, n: int64, t: int64, nxt: int64) -> {pst} {{", "    case i of {",
           arms + f"        _: int64 -> {rec('nxt')}", "    }", "}"]
    ln += [f"fn {g}r_ok(t: int64, v: {rep}) -> {rt} {{ (:reply, t, v) }}",
           f"fn {g}r_fail(t: int64, why: atom) -> {rt} {{ (:failed, t, why) }}",
           f"// one short-lived actor per answer: a cast_registered to a name nobody holds fails its caller, so it is not the table's",
           f"fn {g}rdl(m: {rt}, st: int64) -> (:no_reply, int64) {{",
           "    sequence proc[concurrency]",
           f"        _: boolean <- cast_registered(bees_atoms@a_{info['reply_to']}(), m impl ActorMessage {{}});",
           "        _: atom <- stop_self(:normal)",
           "    produces pure (:no_reply, st) end", "}",
           f"fn {g}deliver(m: {rt}) -> boolean {{",
           "    sequence proc[concurrency]",
           f"        a: actor_ref <- spawn(0, {g}rdl, {POL});",
           "        ok: boolean <- cast(a, m impl ActorMessage {})",
           "    produces pure ok end", "}",
           f"fn {g}failed(t: int64, why: atom) -> boolean {{ {g}deliver({g}r_fail(t, why)) }}",
           f"fn {g}arm(me: actor_ref, ms: uint64, n: int64) -> boolean {{",
           "    sequence proc[concurrency]",
           "        tm: timer_ref <- send_after(ms, me, (:expire, n) impl ActorMessage {})",
           "    produces pure true end", "}",
           f"fn {g}send(st: {pst}, me: actor_ref, i: int64, t: int64, ms: uint64, req: {req}) -> {pst} {{",
           "    sequence proc[concurrency]",
           f"        payload: string <- bees_msgs@enc_{n}_call(req);",
           f"        from: string <- beam_dist@pid_bytes(bees_peers@node_name(), st.id, st.cr);",
           f"        ref: string <- beam_dist@ref_bytes({ADDR}, st.next, st.id);",
           f"        body: string <- bees_dist@reg_send_body_max(beam_dist@gen_call_wrap(from, ref, payload), st.id, {ADDR}, {who}, st.fm);",
           "        seg: string <- bees_dist@frame4(body);",
           "        sent: boolean <- length_bytes(body) > 0;",
           f"        _: boolean <- case sent of {{ true -> cast(st.tx, (:bees, 0, seg) impl ActorMessage {{}}); false -> {g}failed(t, bees_atoms@a_too_large()) }};",
           f"        _: boolean <- case sent of {{ true -> {g}arm(me, ms, st.next); false -> true }};",
           f"        s2: {pst} <- case sent of {{ true -> {g}set(st, i, st.next, t, (st.next + 1) % 262144); false -> st }}",
           "    produces pure s2 end", "}",
           f"fn {g}on_call(st: {pst}, me: actor_ref, t: int64, ms: uint64, req: {req}) -> {pst} {{",
           f"    case {g}free(st) < 0 of {{",
           "        true -> {",
           "            sequence",
           f"                _: boolean <- {g}failed(t, bees_atoms@a_max_inflight());",
           f"                _: atom <- bees_ingress@audit(\"gen call refused, every inflight slot in use, for\", {who}, {K})",
           "            produces pure st end",
           "        };",
           f"        false -> {g}send(st, me, {g}free(st), t, ms, req)",
           "    }", "}",
           f"fn {g}answer(st: {pst}, p: string, rpos: int64, i: int64) -> {pst} {{",
           "    case i < 0 of {",
           "        true -> {",
           "            sequence",
           f"                _: atom <- bees_ingress@audit(\"gen reply to a call no longer waiting, dropped, for\", {who}, 0)",
           "            produces pure st end",
           "        };",
           "        false -> {",
           "            sequence",
           f"                x: (:ok, {rep}) | (:rejected, atom) <- bees_msgs@dec_{n}_reply(beam_dist@term_from(p, rpos));",
           f"                _: boolean <- case x of {{ (:ok, v: {rep}) -> {g}deliver({g}r_ok({g}tag(st, i), v)); (:rejected, w: atom) -> {g}failed({g}tag(st, i), w) }};",
           f"                _: atom <- bees_ingress@audit(\"gen reply delivered, for\", {who}, 0);",
           f"                s2: {pst} <- {g}set(st, i, 0 - 1, 0, st.next)",
           "            produces pure s2 end",
           "        }",
           "    }", "}",
           f"fn {g}on_answer(st: {pst}, p: string) -> {pst} {{",
           "    sequence",
           f"        a: {{ code: int64, n: int64, k: int64, rpos: int64 }} <- beam_dist@gen_answer(p, {ADDR});",
           f"        s2: {pst} <- case a.code == 0 and a.k == st.id of {{",
           f"            true -> {g}answer(st, p, a.rpos, {g}find(st, a.n));",
           "            false -> {",
           "                sequence",
           f"                    _: atom <- bees_ingress@audit(\"gen reply that is not an answer to this node, dropped, for\", {who}, a.code)",
           "                produces pure st end",
           "            }",
           "        }",
           "    produces pure s2 end", "}",
           f"fn {g}on_expire(st: {pst}, n: int64) -> {pst} {{",
           f"    case {g}find(st, n) < 0 of {{",
           "        true -> st;",
           "        false -> {",
           "            sequence",
           f"                _: boolean <- {g}failed({g}tag(st, {g}find(st, n)), bees_atoms@a_timeout());",
           f"                _: atom <- bees_ingress@audit(\"gen call timed out, for\", {who}, 0);",
           f"                s2: {pst} <- {g}set(st, {g}find(st, n), 0 - 1, 0, st.next)",
           "            produces pure s2 end",
           "        }",
           "    }", "}",
           f"fn {g}on_down(st: {pst}) -> {pst} {{",
           "    sequence"]
    ln += [f"        _: boolean <- case st.n{j} >= 0 of {{ true -> {g}failed(st.t{j}, bees_atoms@a_noconnection()); false -> true }};" for j in range(K)]
    ln += ["        _: atom <- bees_ingress@audit(\"gen calls waiting when the link was lost answered noconnection, for\", " + who + ", " +
           " + ".join(f"case st.n{j} >= 0 of {{ true -> 1; false -> 0 }}" for j in range(K)) + ")",
           "    produces pure st end", "}",
           f"fn {g}is_down(msg: {pm}) -> boolean {{",
           f"    case msg of {{ (:call, _a: int64, _b: uint64, _c: {req}) -> false; (:answer, _p: string) -> false; (:expire, _n: int64) -> false; (:down, _d: int64) -> true }}",
           "}",
           f"fn pend_{n}(msg: {pm}, st: {pst}) -> (:no_reply, {pst}) {{",
           "    sequence proc[concurrency]",
           "        me: actor_ref <- self();",
           f"        s: {pst} <- case msg of {{",
           f"            (:call, t: int64, ms: uint64, req: {req}) -> {g}on_call(st, me, t, ms, req);",
           f"            (:answer, p: string) -> {g}on_answer(st, p);",
           f"            (:expire, n: int64) -> {g}on_expire(st, n);",
           f"            (:down, _d: int64) -> {g}on_down(st)",
           "        };",
           f"        _: atom <- case {g}is_down(msg) of {{ true -> stop_self(:normal); false -> :ok }}",
           "    produces pure (:no_reply, s) end", "}",
           f"fn fwd_{n}(msg: {pm}, st: {{ pend: actor_ref }}) -> (:no_reply, {{ pend: actor_ref }}) {{",
           "    sequence proc[concurrency]",
           "        _: boolean <- cast(st.pend, msg impl ActorMessage {})",
           "    produces pure (:no_reply, st) end", "}",
           f"fn ans_{n}(p: string, st: int64) -> (:no_reply, int64) {{",
           "    sequence proc[concurrency]",
           f"        _: boolean <- cast_registered(bees_atoms@a_{n}_call(), (:answer, p) impl ActorMessage {{}});",
           "        _: atom <- stop_self(:normal)",
           "    produces pure (:no_reply, st) end", "}",
           f"fn {g}init(tx: actor_ref, cr: int64, fm: int64) -> {pst} {{ {{ tx: tx, id: {k}, cr: cr, fm: fm, next: 0, " +
           ", ".join([f"n{j}: 0 - 1" for j in range(K)] + [f"t{j}: 0" for j in range(K)]) + " } }", ""]
    return ln


def call_worker(n, li, msgs):
    """bees_gen, inbound: a per-request worker for local gen_server n (local index li). It reads the $gen_call, decodes Request
    with <n>_call's type, makes a Silica call to the call half (registered as <n>_call), and sends {Tag, Reply} to From with SEND;
    then it ends. If the call half has ended, the call ends the worker and nothing is answered (the OTP caller waits out its own
    timeout: monitor requests are dropped, D21)."""
    req, rep = W.silica(msgs[n + "_call"]), W.silica(msgs[n + "_reply"])
    who = f"bees_atoms@spelling(bees_atoms@a_{n}())"
    G = "{ code: int64, from: int64, tag: int64, req: int64 }"
    return [f"// ---- bees_gen: the per-request worker of local gen_server {n}",
            f"fn gwa_{n}(tx: actor_ref, p: string, g: {G}, v: {req}) -> boolean {{",
            "    sequence proc[concurrency]",
            f"        r: {rep} <- call_registered(bees_atoms@a_{n}_call(), v impl ActorMessage {{}});",
            f"        out: string <- beam_dist@gen_reply(beam_dist@span(p, g.tag, g.req), bees_msgs@enc_{n}_reply(r));",
            "        seg: string <- bees_dist@frame4(beam_dist@send_body(beam_dist@span(p, g.from, g.tag), out));",
            "        ok: boolean <- cast(tx, (:bees, 0, seg) impl ActorMessage {});",
            f"        _: atom <- bees_ingress@audit(\"gen call answered, for\", {who}, 0)",
            "    produces pure ok end", "}",
            f"fn gwr_{n}(why: atom) -> boolean {{",
            "    sequence",
            f"        _: atom <- bees_ingress@audit(\"gen call request refused\", bees_atoms@spelling(why), bees_ingress@reason_code(why))",
            "    produces pure true end", "}",
            f"fn gw_{n}(p: string, st: {{ tx: actor_ref }}) -> (:no_reply, {{ tx: actor_ref }}) {{",
            "    sequence proc[concurrency]",
            f"        g: {G} <- beam_dist@gen_call(p);",
            f"        x: (:ok, {req}) | (:rejected, atom) <- bees_msgs@dec_{n}_call(beam_dist@term_from(p, g.req));",
            f"        _: boolean <- case x of {{ (:ok, v: {req}) -> gwa_{n}(st.tx, p, g, v); (:rejected, w: atom) -> gwr_{n}(w) }};",
            "        _: atom <- stop_self(:normal)",
            "    produces pure (:no_reply, st) end", "}", ""]


def gen_peers(out_dir, d, msgs, pids):
    rems = [r[0] for r in d["remotes"]]
    locs = [l[0] for l in d["locals"]]
    info = d["info"]
    ln = ["// Generated by tools/bees_config_beam.py (BEAM mode, N2). Do not edit. The proxies of this node's remote names, the reaper,",
          "// the pids this node hands out (the .beam manifest's pid lines) and bees_gen, OTP's gen call and cast protocol (the manifest's",
          "// gen lines: development-plan/inter-nodal-modes.md 4.7). No BEAM atom literal: names come from bees_atoms (D30).",
          "module beam_peers;", "use bees_atoms;", "use bees_msgs;", "use bees_dist;", "use bees_peers;", "use beam_dist;",
          "use bees_ingress;", ""]
    ex = ["start_proxies/5", "pid_local/1", "local_atom/1", "handed_count/0", "gen_proxy/1", "start_answer/1", "has_call/1",
          "start_call_worker/2"]
    ln += [f"export {e};" for e in ex] + [""]
    for k, n in enumerate(rems):
        if info[n]["cast"] is None:
            continue
        st = W.silica(msgs[n])
        if info[n]["gen"]:
            wrap = "        p2: string <- beam_dist@gen_cast_wrap(payload);"
        elif n in pids:
            wrap = f"        p2: string <- beam_dist@with_pid(beam_dist@pid_bytes(bees_peers@node_name(), st.id, st.cr), payload);"
        else:
            wrap = "        p2: string <- payload;"
        ln += [f"fn proxy_{n}(msg: {st}, st: {STATE}) -> (:no_reply, {STATE}) {{",
               "    sequence proc[concurrency]",
               f"        payload: string <- bees_msgs@enc_{n}(msg);",
               wrap,
               f"        body: string <- bees_dist@reg_send_body_max(p2, st.id, bees_peers@node_name(), st.cr, bees_atoms@spelling(bees_atoms@a_{n}()), st.fm);",
               "        seg: string <- bees_dist@frame4(body);",
               "        _: boolean <- case length_bytes(body) > 0 of { true -> cast(st.tx, (:bees, 0, seg) impl ActorMessage {}); false -> true }",
               "    produces pure (:no_reply, st) end", "}", ""]
    for k, n in enumerate(rems):
        if info[n]["call"] is not None:
            ln += pend_unit(n, k, info[n], msgs)
    for li, n in enumerate(locs):
        if info[n]["call"] is not None:
            ln += call_worker(n, li, msgs)
    ln += per_peer(d, rems)
    # pid id k (the proxy's number) -> the local index its SENDs are delivered to, or -1 when the pid was not handed out
    arms = "".join(f"        {k} -> {locs.index(pids[n])};\n" for k, n in enumerate(rems) if n in pids)
    ln += ["fn pid_local(id: int64) -> int64 {", "    case id of {", arms + "        _: int64 -> -1", "    }", "}"]
    arms = "".join(f"        {k} -> bees_atoms@a_{n}();\n" for k, n in enumerate(locs))
    ln += ["fn local_atom(li: int64) -> atom {", "    case li of {", arms + "        _: int64 -> :ok", "    }", "}",
           f"fn handed_count() -> int64 {{ {len(pids)} }}", ""]
    # bees_gen: pid id k of a remote gen_server is its calls' From; a SEND to it is an answer for its pending table
    calls = [(k, n) for k, n in enumerate(rems) if info[n]["call"] is not None]
    arms = "".join(f"        {k} -> true;\n" for k, _ in calls)
    ln += ["fn gen_proxy(id: int64) -> boolean {", "    case id of {", arms + "        _: int64 -> false", "    }", "}"]
    self_ref = ["    sequence proc[concurrency]", "        me: actor_ref <- self()", "    produces pure me end"]
    e = None
    for k, n in reversed(calls):
        sp = f"spawn(0, ans_{n}, {POL})"
        e = sp if e is None else f"case id == {k} of {{ true -> {sp}; false -> {e} }}"
    ln += ["// the short-lived actor that hands an answer for remote gen_server id to its forwarder (callers check gen_proxy first)",
           "fn start_answer(id: int64) -> actor_ref {"] + (["    sequence proc[concurrency]", f"        a: actor_ref <- {e}", "    produces pure a end"] if e else self_ref) + ["}"]
    lcalls = [(li, n) for li, n in enumerate(locs) if info[n]["call"] is not None]
    arms = "".join(f"        {li} -> true;\n" for li, _ in lcalls)
    ln += ["fn has_call(li: int64) -> boolean {", "    case li of {", arms + "        _: int64 -> false", "    }", "}"]
    e = None
    for li, n in reversed(lcalls):
        sp = f"spawn({{ tx: tx }}, gw_{n}, {POL})"
        e = sp if e is None else f"case li == {li} of {{ true -> {sp}; false -> {e} }}"
    ln += ["// the per-request worker of local gen_server li (callers check has_call first)",
           "fn start_call_worker(li: int64, tx: actor_ref) -> actor_ref {"] + (["    sequence proc[concurrency]", f"        a: actor_ref <- {e}", "    produces pure a end"] if e else self_ref) + ["}", ""]
    with open(os.path.join(out_dir, "beam_peers.silica"), "w") as out:
        out.write("\n".join(ln))
    D.write_type_atoms(out_dir, [(m, msgs[m]) for m in sorted(msgs)], D.gen_atoms_of(d))


MSG = D.MSG


def per_peer(d, rems):
    """N2c, as tools/bees_dist_gen.py per_peer_proxies, with bees_gen: per peer, the registered actors of its remote names (a proxy
    under <name> for a cast, a forwarder under <name>_call for a gen call) and the pending tables of its gen calls. The reaper ends the
    registered ones (kill_abnormal), then tells each pending table the link is gone ((:down, 0): its waiting calls answer
    noconnection and it ends), then reports to its manager and ends."""
    info = d["info"]
    peers = [p[0] for p in d["peers"]]
    ln = [f"fn rp_tx(msg: {MSG}) -> actor_ref {{ case msg of {{ (:bees, _a: int64, _b: int64, t: actor_ref, _c: actor_ref) -> t }} }}",
          f"fn rp_cn(msg: {MSG}) -> actor_ref {{ case msg of {{ (:bees, _a: int64, _b: int64, _t: actor_ref, c: actor_ref) -> c }} }}", ""]
    for pi, pn in enumerate(peers):
        mine = [(k, n) for k, n in enumerate(rems) if d["remotes"][k][1] == pn]
        regs, pends = [], []   # (spawn line, field)
        for k, n in mine:
            if info[n]["call"] is not None:
                q = f"q{len(pends)}"
                pends.append((f"        {q}: actor_ref <- spawn(g{k}_init(tx, cr, fm), pend_{n}, {POL});", q))
                regs.append(f"        p{len(regs)}: actor_ref <- spawn_registered({{ pend: {q} }}, fwd_{n}, bees_atoms@a_{n}_call(), {POL});")
            if info[n]["cast"] is not None:
                regs.append(f"        p{len(regs)}: actor_ref <- spawn_registered({{ tx: tx, id: {k}, cr: cr, fm: fm }}, proxy_{n}, bees_atoms@a_{n}(), {POL});")
        fields = ", ".join(["n: int64", "mgr: actor_ref"] + [f"p{j}: actor_ref" for j in range(len(regs))] + [f"{f}: actor_ref" for _, f in pends])
        body = ["        t: actor_ref <- rp_tx(msg)", "        c: actor_ref <- rp_cn(msg)"] + \
               [f"        _: atom <- kill_abnormal(st.p{j})" for j in range(len(regs))] + \
               [f"        _: boolean <- cast(st.{f}, (:down, 0) impl ActorMessage {{}})" for _, f in pends] + \
               [f"        _: boolean <- cast(st.mgr, (:bees, 2, {pi}, t, c) impl ActorMessage {{}})", "        _: atom <- stop_self(:normal)"]
        ln += [f"fn reaper_p{pi}(msg: {MSG}, st: {{ {fields} }}) -> (:no_reply, {{ {fields} }}) {{",
               "    sequence proc[concurrency]", ";\n".join(body), "    produces pure (:no_reply, st) end", "}", ""]
        init = ", ".join(["n: " + str(len(regs)), "mgr: mgr"] + [f"p{j}: p{j}" for j in range(len(regs))] + [f"{f}: {f}" for _, f in pends])
        ln += [f"// peer {pi} ({pn}): its proxies, forwarders and pending tables, and the reaper that ends them when its link is lost",
               f"fn start_proxies_p{pi}(tx: actor_ref, mgr: actor_ref, cr: int64, fm: int64) -> actor_ref {{", "    sequence proc[concurrency]"] + \
              [s for s, _ in pends] + regs + [f"        r: actor_ref <- spawn({{ {init} }}, reaper_p{pi}, {POL})", "    produces pure r end", "}", ""]
    e = f"start_proxies_p{len(peers) - 1}(tx, mgr, cr, fm)"
    for pi in reversed(range(len(peers) - 1)):
        e = f"case idx == {pi} of {{ true -> start_proxies_p{pi}(tx, mgr, cr, fm); false -> {e} }}"
    ln += ["// start_proxies(peer, tx, mgr, cr, fm): the proxies of the peer with that index (peer_index); callers pass 0 <= peer < peer_count,",
           "// the node's creation cr and its frame cap fm (run-time values of the node's record; every actor started here keeps them)",
           f"fn start_proxies(idx: int64, tx: actor_ref, mgr: actor_ref, cr: int64, fm: int64) -> actor_ref {{ {e} }}", ""]
    return ln


def main(argv):
    args = argv[1:]
    if not args or args[0] not in ("check", "generate"):
        print(__doc__, file=sys.stderr)
        return 2
    cmd, args = args[0], args[1:]
    cfg = beam = out = None
    wires = []
    while args:
        if args[0] == "--config" and len(args) > 1:
            cfg, args = args[1], args[2:]
        elif args[0] == "--beam" and len(args) > 1:
            beam, args = args[1], args[2:]
        elif args[0] == "-o" and len(args) > 1:
            out, args = args[1], args[2:]
        else:
            wires.append(args[0])
            args = args[1:]
    if not cfg or not wires or (cmd == "generate" and not out):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        d = D.parse(wires)
        msgs = D.check(d, W.collect(wires, warn=False))
        eff = validate(cfg, d)
        pids = parse_beam(beam, d)
    except (ConfigError, BeamManifestError, D.DistError) as e:
        print(str(e), file=sys.stderr)
        return 1
    if cmd == "generate":
        os.makedirs(out, exist_ok=True)
        gen_conf(out, eff, cfg)
        gen_peers(out, d, msgs, pids)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
