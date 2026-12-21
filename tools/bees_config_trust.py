#!/usr/bin/env python3
"""bees_config_trust: THE TRIALS' APPLICATION SIDE of a TRUST-mode node's configuration (development-plan/config-passed-in.md,
step 3b). BEES reads no configuration file: an application reads its own, however it likes, and passes the values to
trust_boot and trust_start. A trial stands in for such an application: tools/bees_conf.py reads bees.config, the whitelist, the
pin file and the certificates WHEN THE PROGRAM IS BUILT, and this tool writes what it read into the unit `bees_trust_conf`,
which the trial's role code (not BEES) reads. BEES code reads nothing of it.

    bees_config_trust.py conf -o OUT_DIR BEES_CONFIG     write OUT_DIR/bees_trust_conf.silica and OUT_DIR/bees_trust_conf.atoms;
                                                         and the session units when the file writes trust.session (below)
    bees_config_trust.py check BEES_CONFIG               validate only; print the verdict line (exit 1 on a refusal)

The unit:
    cfg()            the record trust_boot and trust_start take (src/config/bees_check_trust.silica's head): what the file says,
                     defaults applied, the certificate, key and CA files as absolute paths
    names()          { mgrs, peers, servers }: the registered names the application gives BEES's actors, one per whitelist
                     entry, per pinned server and (when mux) per pinned server's session manager. They are atoms of this
                     program, declared in bees_trust_conf.atoms (bees_trust_peer_I, bees_trust_srv_I, bees_trust_mgr_I)
    mux()            the application's choice to multiplex: true when bees.config writes trust.session
    refused()        the READER's verdict: 1, with the lines `[trust] boot refused: bees.config:LINE: PATH: MESSAGE` and
                     `[trust] no actor was started` printed, when tools/bees_conf.py refused the file (cfg() is then a record of
                     empty values, which is never passed on); else 0. A role asks it before trust_boot
    noted(b)         prints the reader's notes (`[trust] NOTE` each) when b is 0, and answers b: a role wraps trust_boot in it
    boot_error(), note_count(), note(i), active(), listens(), port(), peer_count(), server_count(), server_addr(i), self_fp()
                     values the trials' own code reads

args_len_max and term_depth_max are not passed: they are the program's decode limits, written in its .trust manifest
(tools/bees_trust_gen.py; the user, 2026-12-03). tools/bees_conf.py still accepts the keys.

THE SESSION CODE IS A BUILD OPTION OF THE PROGRAM (tools/bees_trust_gen.py mfa --sessions ROWS), and the application's build
chooses it. The trials' build is this tool: for a bees.config that writes trust.session it writes the session units
(tools/bees_trust_mux_gen.py) with session.max_inflight rows, and for one that does not it removes them, so the root unit
(tools/bees_trust_gen.py edge, run next) is built with or without the session part.

The whitelist (SEMP's form), the fingerprints (SHA-512 of the certificate's DER, D11) and the pin file are described in
tools/bees_conf.py, which reads them.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bees_conf as C  # noqa: E402

BEAM_FRAME_MAX = C.BEAM_FRAME_MAX
TRUST_OPTS = C.TRUST_OPTS
SESSION_OPTS = C.SESSION_OPTS
TLS_KEYS = C.TLS_KEYS
ConfError = C.ConfError
fingerprint = C.fingerprint


def validate(cfg_path):
    """-> (effective trust values, notes); raises ConfError for a boot error. The node section is kept under "_node"."""
    conf = C.validate(cfg_path, None)
    t = conf["trust"]
    t["_node"] = conf.get("node") or {}
    return t, conf["notes"]


# ---------------------------------------------------------------- the generated unit
def sstr(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def chain(var, items, default):
    """case var == key of { true -> val; false -> ... } over (key, val) pairs"""
    e = default
    for k, val in reversed(items):
        e = f"case {var} == {sstr(k)} of {{ true -> {val}; false -> {e} }}"
    return e


PERM_T = "{ a: int64, f: string, m: string }"
PEER_T = "{ cert: string, classical: boolean, fp: string, spec: { all: string, perms: List[" + PERM_T + ", mem(normal)] } }"
PIN_T = "{ addr: string, cert: string, fp: string }"
NAMES_T = "{ mgrs: List[atom, mem(normal)], peers: List[atom, mem(normal)], servers: List[atom, mem(normal)] }"
CFG_T = ("{ limits: { frame_size_max: int64, suspicion_limit: int64 }, net: { listen_address: string, port: int64 }, "
         "node: { creation: int64, name: string }, peers: List[" + PEER_T + ", mem(normal)], pins: List[" + PIN_T + ", mem(normal)], "
         "session: { idle_ms: uint64, max_age_ms: uint64, max_inflight: int64, more: { drain_ms: uint64, max_calls: int64, slots_max: int64 } }, "
         "time: { call_timeout_ms: uint64, connect_stagger_ms: uint64, connect_timeout_ms: uint64, more: { client_handshake_timeout: uint64, "
         "dns_ns_timeout_ms: uint64, dns_total_timeout_ms: uint64, first_frame_timeout_ms: uint64 } }, "
         "tls: { ca_file: string, cert_file: string, client: { ca_file: string, cert_file: string, key_file: string }, key_file: string }, "
         "token: { token_bytes: int64, token_ttl_sec: int64, whitelist_autoload: boolean, whitelist_default_spec: string } }")


def spec_perms(spec):
    """a whitelist spec -> (all, [(m, f, a)]): the record's form (f "" and a -1: every function of module m)"""
    if isinstance(spec, str):
        return spec, []
    perms = []
    for mod, fas in sorted(spec.items()):
        if fas == "any":
            perms.append((str(mod), "", -1))
        else:
            perms.extend((str(mod), str(f), int(a)) for f, a in fas)
    return "list", perms


def list_fn(name, typ, items):
    """fn name() -> List[typ]: the literal, in a sequence that may allocate"""
    return [f"fn {name}() -> List[{typ}, mem(normal)] {{", "    sequence proc[mem(normal)]",
            f"        xs: List[{typ}, mem(normal)] <- [{', '.join(items)}]", "    produces pure xs end", "}"]


def cfg_fns(v, ok, sess, mux):
    """fn cfg() -> the record trust_boot takes; fn names() -> the registered names"""
    b = lambda x: "true" if x else "false"  # noqa: E731
    g = (lambda k, d=0: v.get(k, d) if v.get(k) is not None else d) if ok else (lambda k, d=0: d)
    peers, servers = g("peers", []), g("servers", [])
    ppaths, spaths = g("peer_paths", []), g("server_paths", [])
    classical = g("peer_classical", [])
    L = [""]
    peer_lits = []
    for i, (cert, fp, spec) in enumerate(peers):
        al, perms = spec_perms(spec)
        L += list_fn(f"cfg_perms_{i}", PERM_T, [f"{{ a: {a}, f: {sstr(f)}, m: {sstr(m)} }}" for m, f, a in perms])
        peer_lits.append(f"{{ cert: {sstr(ppaths[i] if i < len(ppaths) else cert)}, classical: {b(classical[i] if i < len(classical) else False)}, "
                         f"fp: {sstr(fp)}, spec: {{ all: {sstr(al)}, perms: p{i} }} }}")
    L += [f"fn cfg_peers() -> List[{PEER_T}, mem(normal)] {{", "    sequence proc[mem(normal)]"]
    for i in range(len(peers)):
        L.append(f"        p{i}: List[{PERM_T}, mem(normal)] <- cfg_perms_{i}();")
    L += [f"        xs: List[{PEER_T}, mem(normal)] <- [{', '.join(peer_lits)}]", "    produces pure xs end", "}"]
    L += list_fn("cfg_pins", PIN_T, [f"{{ addr: {sstr(a)}, cert: {sstr(spaths[i] if i < len(spaths) else '')}, fp: {sstr(fp)} }}"
                                     for i, (a, fp) in enumerate(servers)])
    paths = g("tls_paths", {})
    tp = lambda which, key: sstr(paths.get((which, key), ""))  # noqa: E731
    node = g("_node", {})
    wds = g("whitelist_default_spec", "none")
    L += [f"fn cfg() -> {CFG_T} {{",
          f"    ps: List[{PEER_T}, mem(normal)] <- cfg_peers();",
          f"    pn: List[{PIN_T}, mem(normal)] <- cfg_pins();",
          f"    {{ limits: {{ frame_size_max: {g('frame_eff', 0)}, suspicion_limit: {g('suspicion_limit', 0)} }}, "
          f"net: {{ listen_address: {sstr(g('listen_address', ''))}, port: {g('port', 0)} }}, "
          # a TRUST program's bees.config need not name the node; the record must: the trial's stand-in name
          f"node: {{ creation: {node.get('creation') or 0}, name: {sstr(node.get('name') or 'trust_node')} }}, peers: ps, pins: pn, "
          f"session: {{ idle_ms: {sess['idle_ms']}, max_age_ms: {sess['max_age_ms']}, max_inflight: {sess['max_inflight']}, "
          f"more: {{ drain_ms: {sess['drain_ms']}, max_calls: {sess['max_calls']}, slots_max: {g('session_slots_max', 0) if mux else 0} }} }}, "
          f"time: {{ call_timeout_ms: {g('call_timeout_ms', 0)}, connect_stagger_ms: {g('connect_stagger_ms', 0)}, connect_timeout_ms: {g('connect_timeout_ms', 0)}, "
          f"more: {{ client_handshake_timeout: {g('client_handshake_timeout', 0)}, dns_ns_timeout_ms: {g('dns_ns_timeout_ms', 0)}, "
          f"dns_total_timeout_ms: {g('dns_total_timeout_ms', 0)}, first_frame_timeout_ms: {g('first_frame_timeout_ms', 0)} }} }}, "
          f"tls: {{ ca_file: {tp('tls_opts', 'cacertfile')}, cert_file: {tp('tls_opts', 'certfile')}, "
          f"client: {{ ca_file: {tp('client_tls_opts', 'cacertfile')}, cert_file: {tp('client_tls_opts', 'certfile')}, key_file: {tp('client_tls_opts', 'keyfile')} }}, "
          f"key_file: {tp('tls_opts', 'keyfile')} }}, "
          f"token: {{ token_bytes: {g('token_bytes', 0)}, token_ttl_sec: {g('token_ttl_sec', 0)}, whitelist_autoload: {b(g('whitelist_autoload', False))}, "
          f"whitelist_default_spec: {sstr(wds if isinstance(wds, str) else 'list')} }} }}",
          "}"]

    def atoms(var, kind, n):
        out = [f"        {var}{i}: atom <- bees_atoms@a_bees_trust_{kind}_{i}();" for i in range(n)]
        out.append(f"        {var}s: List[atom, mem(normal)] <- [{', '.join(f'{var}{i}' for i in range(n))}];")
        return out
    L += [f"fn names() -> {NAMES_T} {{", "    sequence proc[mem(normal)]"]
    L += atoms("p", "peer", len(peers)) + atoms("s", "srv", len(servers)) + atoms("m", "mgr", len(servers) if mux else 0)
    L += [f"        r: {NAMES_T} <- {{ mgrs: ms, peers: ps, servers: ss }}", "    produces pure r end", "}"]
    return L


def gen(out_dir, v, notes, err):
    L = ["// Generated by tools/bees_config_trust.py from bees.config (and its whitelist and pin files) WHEN THE PROGRAM WAS BUILT.",
         "// Do not edit. THE APPLICATION'S SIDE (development-plan/config-passed-in.md, step 3b): a trial stands in for an",
         "// application that read bees.config itself; this unit holds what it read. BEES reads nothing of it: the program passes",
         "// cfg(), names() and mux() to trust_boot and trust_start, and BEES checks every value (bees_check_trust,",
         "// bees_trust_values@names_why). refused() and noted() print the reader's own verdict and notes. The other functions",
         "// are the values as the trials' own code reads them.",
         "module bees_trust_conf;", "use bees_atoms;", ""]
    ex = ["boot_error/0", "note_count/0", "note/1", "refused/0", "noted/1", "active/0", "listens/0", "port/0",
          "peer_count/0", "server_count/0", "server_addr/1", "self_fp/0", "mux/0", "cfg/0", "names/0"]
    L += [f"export {e};" for e in ex] + [""]
    ok = err is None
    L.append(f"fn boot_error() -> string {{ {sstr(err or '')} }}")
    notes = list(notes) if ok else []
    # N5 (development-plan/spikes/N5-multiplexing.md): sessions (B2) when the reader says so (trust.session written, or bees_conf.SESSION_DEFAULT_ON; N5 Q1)
    sess = v.get("session") if ok and v.get("session") else {k: d for k, (_, d) in SESSION_OPTS.items()}
    mux = bool(ok and v.get("active") and v.get("session_set"))
    if mux and v.get("acceptors") is not None:
        notes.append(f"acceptors {v['acceptors']} is validated and not used: the carrier has one accepting actor (N5 Q9)")
    L.append(f"fn note_count() -> int64 {{ {len(notes)} }}")
    L.append("fn note(i: int64) -> string {")
    L.append("    case i of {")
    for i, n in enumerate(notes):
        L.append(f"        {i} -> {sstr(n)};")
    L.append('        _: int64 -> ""')
    L += ["    }", "}"]
    L += ["fn say(s: string) -> atom {", "    sequence proc[device_io]", "        _: atom <- println(s)", "    produces pure :ok end", "}",
          "// the reader's verdict (the application's own reading of bees.config): 1 and its two lines when the file was refused",
          "fn refused() -> int64 {",
          "    case length_bytes(boot_error()) > 0 of {",
          "        false -> 0;",
          "        true -> {",
          "            sequence",
          '                _: atom <- say(concat("[trust] boot refused: ", boot_error()));',
          '                _: atom <- say("[trust] no actor was started")',
          "            produces pure 1 end",
          "        }",
          "    }",
          "}",
          "fn notes_from(i: int64) -> int64 {",
          "    case i >= note_count() of {",
          "        true -> i;",
          '        false -> { sequence _: atom <- say(concat("[trust] ", note(i))) produces pure notes_from(i + 1) end }',
          "    }",
          "}",
          "// after trust_boot answered b: the reader's notes when the boot went on (0); b is passed through",
          "fn noted(b: int64) -> int64 {",
          "    case b == 0 of {",
          "        false -> b;",
          "        true -> { sequence _: int64 <- notes_from(0) produces pure b end }",
          "    }",
          "}"]
    g = (lambda k, d=0: v.get(k, d)) if ok else (lambda k, d=0: d)
    peers = g("peers", [])
    servers = g("servers", [])
    L.append(f"fn active() -> boolean {{ {'true' if ok and v['active'] else 'false'} }}")
    L.append(f"fn listens() -> boolean {{ {'true' if ok and v['active'] and v['whitelist_file'] is not None else 'false'} }}")
    L.append(f"fn port() -> int64 {{ {g('port', 0)} }}")
    # mux: the application's choice to multiplex (trust.session written); the session units are then built too (below)
    L.append(f"fn mux() -> boolean {{ {'true' if mux else 'false'} }}")
    L.append(f"fn peer_count() -> int64 {{ {len(peers)} }}")
    L.append(f"fn server_count() -> int64 {{ {len(servers)} }}")
    L.append("// the pinned address of server i, as the pin file writes it")
    L.append("fn server_addr(i: int64) -> string {")
    L.append("    case i of {")
    for i, (a, _) in enumerate(servers):
        L.append(f"        {i} -> {sstr(a)};")
    L.append('        _: int64 -> ""')
    L += ["    }", "}"]
    fp = g("self_fp", "")
    if fp:
        bs = ", ".join(str(b) for b in bytes.fromhex(fp))
        L += ["// the stand-in identity of the retired plaintext trials (plaintext_test_only; BEES has no plaintext link any more)",
              "fn self_fp() -> string {", "    sequence proc[mem(normal), transport]",
              f"        xs: List[int64, mem(normal)] <- [{bs}];", "        s: string <- bytes_of(xs)", "    produces pure s end", "}"]
    else:
        L.append('fn self_fp() -> string { "" }')
    L += cfg_fns(v, ok, sess, mux)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "bees_trust_conf.silica"), "w") as fh:
        fh.write("\n".join(L) + "\n")
    with open(os.path.join(out_dir, "bees_trust_conf.atoms"), "w") as fh:
        fh.write("# generated by tools/bees_config_trust.py: the registered names this application gives the per-fingerprint and per-server actors\n")
        fh.write("error\n")
        for i in range(len(peers)):
            fh.write(f"bees_trust_peer_{i}\n")
        for i in range(len(servers)):
            fh.write(f"bees_trust_srv_{i}\n")
        for i in range(len(servers) if mux else 0):
            fh.write(f"bees_trust_mgr_{i}\n")
    # the session code is a build option of the program; this application's build takes it when its bees.config multiplexes
    import bees_trust_mux_gen as M
    if mux:
        M.generate(out_dir, sess["max_inflight"])
    else:
        M.remove(out_dir)


def run(cfg):
    try:
        v, notes = validate(cfg)
        return v, notes, None
    except ConfError as e:
        return {}, [], e.text


def main(argv):
    if len(argv) == 5 and argv[1] == "conf" and argv[2] == "-o":
        v, notes, err = run(argv[4])
        gen(argv[3], v, notes, err)
        return 0
    if len(argv) == 3 and argv[1] == "check":
        v, notes, err = run(argv[2])
        if err:
            print(err)
            return 1
        for n in notes:
            print(n)
        print("ok")
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
