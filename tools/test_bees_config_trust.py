#!/usr/bin/env python3
"""Tests of the TRUST half of the bees.config reader (tools/bees_config_trust.py, N3) and of the trust/1 frames BEES writes.

Every validation rule of bees-config-file.md section 4 that concerns `mode` or the `trust` section has a rejecting case here, each
checked for the `bees.config:LINE: PATH: MESSAGE` form; the defaults of section 5.3 read back when a key is absent; the whitelist
and pin files parse in both of SEMP's spec forms; the fingerprint is the SHA-512 of the DER inside a PEM file. When an `erl` is
installed (/usr/local/erlang/bin/erl or on PATH), the frames recorded in trials/n3_trust_frames/frames.<platform id>.scout are read back by
erl's binary_to_term (the reference reader, safe mode) and must be maps with the expected keys.

    python3 tools/test_bees_config_trust.py
"""
import base64
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


def slurp(p):
    with open(p) as f:
        return f.read()

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bees_config_trust as B  # noqa: E402
import platform_id as P  # noqa: E402

FP = "3c9909afec25354d551dae21590bb26e38d53f2173b8d3dc3eee4c047e7ab1c1eb8b85103e3be7ba613b31bb5c9c36214dc9f14a42fd7a2fdb84856bca5c44c2"
ID = '{identity_handle, 7}, {identity_fingerprint, "' + FP + '"}'
GOOD_TRUST = '[{mode, trust}, {trust, [{port, 47501}, {listen_address, "127.0.0.1"}, ' + ID + '%s]}].'


def key(n):
    """a stand-in public key of the right size: 1568 bytes, the first one n (the tool reads a key, it does not use it)"""
    return bytes([n]) + bytes(1567)


def key_file(n):
    """a public key file: the key as 3136 hex digits, in lines, as a provisioning run's output can be pasted"""
    h = key(n).hex()
    return "\n".join(h[i:i + 64] for i in range(0, len(h), 64)) + "\n"


class Conf(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        for root, dirs, files in os.walk(self.d):
            for n in files + dirs:
                os.chmod(os.path.join(root, n), 0o700)
        shutil.rmtree(self.d)

    def write(self, name, text, mode=None):
        p = os.path.join(self.d, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)
        if mode is not None:
            os.chmod(p, mode)
        return p

    def verdict(self, text):
        return B.run(self.write("bees.config", text))

    def refused(self, text, path_part, msg_part):
        v, notes, err = self.verdict(text)
        self.assertIsNotNone(err, "expected a boot error")
        self.assertRegex(err, r"^bees\.config:\d+: ")
        self.assertIn(path_part, err)
        self.assertIn(msg_part, err)
        return err

    def test_good_minimal_and_defaults(self):
        v, notes, err = self.verdict(GOOD_TRUST % "")
        self.assertIsNone(err)
        for k, o in B.TRUST_OPTS.items():
            if k in ("port", "listen_address", "identity_handle", "identity_fingerprint", "args_len_max", "session"):
                continue
            self.assertEqual(v[k], o.default, k)
        self.assertEqual(v["args_len_max"], v["frame_size_max"])          # default: equal to frame_size_max (R1)
        self.assertEqual(v["frame_eff"], B.BEAM_FRAME_MAX)               # N1: BEAM's packet limit is the default and is built
        self.assertEqual(v["session"], {k: d for k, (_, d) in B.SESSION_OPTS.items()})
        self.assertIn("TRUST standalone", " ".join(notes))               # an unset whitelist is bannered, not silent

    def test_no_mode_is_trust(self):
        v, _, err = self.verdict('[{trust, [{listen_address, "127.0.0.1"}, ' + ID + ']}].')
        self.assertIsNone(err)
        self.assertEqual(v["mode"], "trust")

    def test_syntax(self):
        self.refused("[{mode, trust}]", "(syntax)", "expected '.'")
        self.refused("[{mode, trust}]. [].", "(syntax)", "one term")
        self.refused("[{trust, [{call_timeout_ms, 1.5}]}].", "(syntax)", "floats")
        self.refused("[{trust, [{call_timeout_ms, X}]}].", "(syntax)", "variables")

    def test_mode(self):
        self.refused("[{mode, [beam, trust]}].", "mode", "reserved")
        self.refused("[{mode, other}].", "mode", "beam or trust")

    def test_unknown_and_duplicate(self):
        self.refused(GOOD_TRUST % ", {colour, red}", "trust.colour", "unknown key")
        self.refused(GOOD_TRUST % ", {token_ttl_ms, 300000}", "trust.token_ttl_ms", "token_ttl_sec")
        self.refused(GOOD_TRUST % ", {port, 1}", "trust.port", "duplicate key")
        self.refused("[{other, 1}].", ": other: unknown key", "unknown key")

    def test_types_and_bounds(self):
        self.refused(GOOD_TRUST % ", {call_timeout_ms, \"5\"}", "trust.call_timeout_ms", "expected an integer")
        self.refused(GOOD_TRUST % ", {call_timeout_ms, 0}", "trust.call_timeout_ms", "0 is below 1 (bounds 1 to 600000")
        self.refused(GOOD_TRUST % ", {call_timeout_ms, 600001}", "trust.call_timeout_ms", "600001 is above 600000")
        self.refused(GOOD_TRUST % ", {token_bytes, 31}", "trust.token_bytes", "31 is below 32 (bounds 32 to 64")
        self.refused(GOOD_TRUST % ", {whitelist_autoload, yes}", "trust.whitelist_autoload", "true or false")
        self.refused(GOOD_TRUST % ", {session, #{idle_ms => 70000, max_age_ms => 60000}}", "trust.session.idle_ms", "above max_age_ms")

    def test_cross_fields_and_not_built(self):
        self.refused(GOOD_TRUST % ", {frame_size_max, 2048}, {args_len_max, 4096}", "trust.args_len_max", "above frame_size_max")
        # N1: the cap is the operator's, up to BEAM's 4294967295 (R1); nothing above 4096 is "not built yet" any more
        v, _, err = self.verdict(GOOD_TRUST % ", {frame_size_max, 4294967295}")
        self.assertIsNone(err)
        self.assertEqual((v["frame_eff"], v["args_eff"]), (4294967295, 4294967295))
        self.refused(GOOD_TRUST % ", {frame_size_max, 4294967296}", "trust.frame_size_max", "4294967296 is above 4294967295")
        self.refused(GOOD_TRUST % ", {frame_size_max, 511}", "trust.frame_size_max", "511 is below 512")
        self.refused(GOOD_TRUST % ", {dns_ns_timeout_ms, 6000}", "trust.dns_ns_timeout_ms", "dns_total_timeout_ms")

    def test_required_by_mode(self):
        self.refused("""[{trust, [{identity_handle, 1}]}].""", "trust.listen_address", "no default (R6)")
        # roadmap D60: TRUST's only link is PQNoise, so the node's identity is required
        self.refused("""[{trust, [{listen_address, "127.0.0.1"}]}].""", "trust.identity_handle", "required")
        self.refused("""[{trust, [{listen_address, "127.0.0.1"}, {identity_handle, 1}]}].""", "trust.identity_fingerprint", "required")
        # owner's ruling 2026-11-20: BEAM and TRUST configured together are refused, whichever mode is written
        beam = '{beam, [{transport, tcp}, {auth, none}, {listen_address, "127.0.0.1"}]}'
        self.refused("""[{mode, beam}, %s, {trust, [{port, 6469}]}].""" % beam, "trust", "never both")
        self.refused("""[{mode, trust}, %s, {trust, [%s, {listen_address, "127.0.0.1"}]}].""" % (beam, ID), "beam", "never both")
        self.refused("""[%s, {trust, [%s, {listen_address, "127.0.0.1"}]}].""" % (beam, ID), "beam", "never both")

    def test_whitelist_files(self):
        self.refused(GOOD_TRUST % ', {whitelist_file, "wl.config"}', "trust.whitelist_file", 'whitelist file "wl.config" does not exist')
        self.write("wl.config", "#{}.", mode=0o000)
        self.refused(GOOD_TRUST % ', {whitelist_file, "wl.config"}', "trust.whitelist_file", "not readable")
        os.chmod(os.path.join(self.d, "wl.config"), 0o600)
        self.write("wl.config", "#{ oops")
        self.refused(GOOD_TRUST % ', {whitelist_file, "wl.config"}', "trust.whitelist_file", "does not parse")

    def test_whitelist_specs_and_fingerprints(self):
        self.write("keys/a.pub", key_file(1))
        self.write("keys/b.pub", key(2).hex())                    # one line, no newline: the same form
        self.write("keys/c.pub", key_file(2))                     # the same key as b: one fingerprint, a boot note
        self.write("wl.config", """#{"a.pub" => #{demo => all, other => [{f, 1}]}, "b.pub" => [{demo, any}],
                                     "c.pub" => none, "gone.pub" => any}.""")
        v, notes, err = self.verdict(GOOD_TRUST % ', {whitelist_file, "wl.config"}')
        self.assertIsNone(err)
        fps = {name: fp for name, fp, _ in v["peers"]}
        self.assertEqual(fps["a.pub"], hashlib.sha512(key(1)).hexdigest())       # the SHA-512 of the key's 1568 bytes
        self.assertEqual(fps["b.pub"], hashlib.sha512(key(2)).hexdigest())
        self.assertNotIn("c.pub", fps)
        self.assertEqual(v["peer_keys"], [key(1), key(2)])
        self.assertTrue(any("gone.pub" in n and "skipped" in n for n in notes))
        self.assertTrue(any("same fingerprint" in n for n in notes))
        specs = {name: spec for name, _, spec in v["peers"]}
        self.assertEqual(specs["a.pub"], {"demo": "any", "other": [("f", 1)]})
        self.assertEqual(specs["b.pub"], {"demo": "any"})
        self.write("wl.config", """#{"b.pub" => [{demo, [{f, 300}]}]}.""")
        self.refused(GOOD_TRUST % ', {whitelist_file, "wl.config"}', "b.pub", "Arity =< 255")
        # a file that is not a public key is refused, never skipped: 3136 hex digits, nothing else
        self.write("keys/short.pub", "abcd")
        self.write("wl.config", """#{"short.pub" => any}.""")
        _, _, err = self.verdict(GOOD_TRUST % ', {whitelist_file, "wl.config"}')
        self.assertIn("wl.config:1: (whitelist): short.pub: a public key file holds an ML-KEM-1024 public key (1568 bytes) as 3136 hex digits", err)
        self.write("keys/pem.pub", "-----BEGIN PUBLIC KEY-----\n")
        self.write("wl.config", """#{"pem.pub" => any}.""")
        _, _, err = self.verdict(GOOD_TRUST % ', {whitelist_file, "wl.config"}')
        self.assertIn("wl.config:1: (whitelist): pem.pub: a public key file holds an ML-KEM-1024 public key (1568 bytes) as 3136 hex digits", err)

    def test_pins(self):
        self.write("keys/a.pub", key_file(1))
        self.write("pins.config", """#{"10.0.0.9:47601" => "a.pub"}.""")
        v, _, err = self.verdict(GOOD_TRUST % ', {server_pins_file, "pins.config"}')
        self.assertIsNone(err)
        self.assertEqual(v["servers"], [("10.0.0.9:47601", hashlib.sha512(key(1)).hexdigest())])
        self.assertEqual(v["server_keys"], [key(1)])
        self.refused(GOOD_TRUST % ', {server_pins_file, "nope.config"}', "trust.server_pins_file", "does not exist")
        # a pin is the server's identity: a pin whose key file is missing is refused
        self.write("pins2.config", """#{"10.0.0.9:47601" => "gone.pub"}.""")
        _, _, err = self.verdict(GOOD_TRUST % ', {server_pins_file, "pins2.config"}')
        self.assertIn('pins2.config:1: (pins): 10.0.0.9:47601: pinned public key file "gone.pub" is missing or unreadable', err)

    def test_generated_unit(self):
        self.write("keys/b.pub", key_file(2))
        self.write("keys/a.pub", key_file(1))
        self.write("wl.config", """#{"b.pub" => [{demo, [{add, 2}]}]}.""")
        self.write("pins.config", """#{"10.0.0.9:47601" => "a.pub"}.""")
        p = self.write("bees.config", GOOD_TRUST % ', {whitelist_file, "wl.config"}, {server_pins_file, "pins.config"}')
        v, notes, err = B.run(p)
        self.assertIsNone(err)
        B.gen(os.path.join(self.d, "lib"), v, notes, err)
        unit = slurp(os.path.join(self.d, "lib", "bees_trust_conf.silica"))
        self.assertIn('fn boot_error() -> string { "" }', unit)
        # the node's identity: its handle in PQC_encrypt's key store and its fingerprint (roadmap D60)
        self.assertIn('{ identity: { fp: "%s", id: 7 }, limits: {' % FP, unit)
        # the whitelist is a table of the record the application passes (BEES looks it up at run time), not generated code
        self.assertIn('[{ a: 2, f: "add", m: "demo" }]', unit)
        fpb, fpa = hashlib.sha512(key(2)).hexdigest(), hashlib.sha512(key(1)).hexdigest()
        self.assertIn('{ fp: "%s", key: cfg_peer_key_0(), name: "b.pub", spec: { all: "list", perms: p0 } }' % fpb, unit)
        self.assertIn('{ addr: "10.0.0.9:47601", fp: "%s", key: cfg_pin_key_0() }' % fpa, unit)
        # a key is its 1568 bytes, built from a list of numbers
        self.assertIn("fn cfg_peer_key_0() -> string {", unit)
        self.assertIn("xs: List[int64, mem(normal)] <- [2, 0, 0,", unit)
        self.assertIn("fn cfg_pin_key_0() -> string {", unit)
        self.assertIn("p0: atom <- bees_atoms@a_bees_trust_peer_0();", unit)
        self.assertIn("s0: atom <- bees_atoms@a_bees_trust_srv_0();", unit)
        self.assertIn("bees_trust_peer_0", slurp(os.path.join(self.d, "lib", "bees_trust_conf.atoms")))
        # no certificate, no TLS option and no classical marker is in the record
        for gone in ("tls:", "cert:", "classical:", "cert_file", "key_file"):
            self.assertNotIn(gone, unit)
        v, notes, err = B.run(self.write("bees.config", "[{mode, 1}]."))
        B.gen(os.path.join(self.d, "lib"), v, notes, err)
        self.assertIn("bees.config:1: mode: expected beam or trust", slurp(os.path.join(self.d, "lib", "bees_trust_conf.silica")))

    def test_tls_is_gone_from_trust(self):
        """roadmap D60: every key of TRUST over TLS is refused, with what took its place"""
        for old, word in (('{tls_opts, [{certfile, "node.pem"}, {keyfile, "node-key.pem"}]}', "TRUST has no TLS"),
                          ('{client_tls_opts, [{certfile, "node.pem"}]}', "TRUST has no TLS"),
                          ('{classical_allowed_certs, ["b.pem"]}', "no classical"),
                          ('{plaintext_test_only, true}', "PQNoise"),
                          ('{whitelist_cert_dir, "certs"}', "whitelist_key_dir")):
            self.refused(GOOD_TRUST % (", " + old), "trust." + old[1:old.index(",")], word)


def find_erl():
    for c in ("/usr/local/erlang/bin/erl", shutil.which("erl")):
        if c and os.path.exists(c):
            return c
    return None


class Frames(unittest.TestCase):
    """erl's binary_to_term (safe) reads every frame BEES writes, as a map with the expected keys"""

    def test_erl_reads_frames(self):
        erl = find_erl()
        if not erl:
            self.skipTest("no erl installed")
        golden = os.path.join(HERE, "..", "trials", "n3_trust_frames", P.golden_name("frames.scout"))
        if not os.path.exists(golden):
            self.skipTest("no frames golden recorded yet")
        hexes = dict(re.findall(r"^(hello|call|result) hex ([0-9a-f]+)$", slurp(golden), re.M))
        want = {"hello": "[t,ver]", "call": "[a,args,f,m,opts,req_id,t,ver]", "result": "[req_id,t,value,ver]"}
        for name, h in hexes.items():
            # the atoms a TRUST node's code holds exist first, as in the reference server; then safe mode reads the frame
            expr = ('[list_to_atom(A) || A <- ["t", "ver", "a", "args", "f", "m", "opts", "req_id", "value", "hello", "call", '
                    '"result", "demo", "add"]], B = binary:decode_hex(<<"%s">>), M = binary_to_term(B, [safe]), '
                    'io:format("~w~n", [lists:sort(maps:keys(M))]), halt().') % h
            out = subprocess.run([erl, "-noshell", "-eval", expr], capture_output=True, text=True, timeout=60).stdout.strip()
            self.assertEqual(out, want[name], name)
        self.assertEqual(set(hexes), set(want))


if __name__ == "__main__":
    unittest.main(verbosity=1)
