#!/usr/bin/env python3
"""Tests of tools/bees_tempus_conf.py (T7): the three SEMP mode spellings, the tempus section's table and bounds
(development-plan/tempus-design.md section 11), and the trust part of a tempus-trust file handed to tools/bees_conf.py."""
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bees_conf as C  # noqa: E402
import bees_tempus_conf as T  # noqa: E402

KEY = "producer.pub"         # the producer's key file (ML-DSA-87, 2592 bytes as hex), written by setUp
TEMPUS = """{tempus, [
    {role, %(role)s},
    {listen_address, "%(addr)s"},
    {port, 24300},
    %(sentinels)s
    {edge, [{capacity, %(cap)d}, {shuffle_length, %(len)d}, {tick_ms, 1000}]},
    {bridge, [{capacity, 4}, {shuffle_length, 2}, {tick_ms, 1000}]},
    {sentinel, [{capacity, 4}, {shuffle_length, 2}, {tick_ms, 1000}]},
    {producer_key, {"k1", "%(key)s"}},
    {identity_handle, 1},
    {identity_public_key, "id.pub"},
    {whitelist_key_dir, "keys"},
    {shuffle_timeout_ms, 2000},
    {inflight_max, 4},
    {clock_skew_ms, 10000},
    %(clock)s
    {join_retry_initial_ms, 200},
    {join_retry_max_ms, %(jmax)d}%(test)s
  ]}"""
TRUST = """{trust, [
    {port, 24301},
    {listen_address, "127.0.0.1"},
    {identity_handle, 2},
    {identity_fingerprint, "abababababababababababababababababababababababababababababababababababababababababababababababababababababababababababababababab"},
    {whitelist_key_dir, "keys"},
    {call_timeout_ms, 2000}
  ]}"""


def tempus(role="edge", addr="127.0.0.1", sentinels='{sentinels, [{"127.0.0.1", 24310, "s.pub"}]},', cap=4, length=3,
           key=KEY, jmax=800, test="", clock=None):
    if clock is None:
        clock = CLOCK
    return TEMPUS % {"role": role, "addr": addr, "sentinels": sentinels, "cap": cap, "len": length, "key": key,
                     "jmax": jmax, "test": test, "clock": clock}


# the clock's choices as the trials pass them (ruling NQ-22 of 2026-11-20): follow, pause, read once a second
CLOCK = "{clock_back, follow}, {clock_fail, pause}, {clock_read_ms, 1000},"


def clock(back="follow", fail="pause", read="1000", limit=None):
    parts = []
    if back is not None:
        parts.append("{clock_back, %s}" % back)
    if limit is not None:
        parts.append("{clock_back_limit_s, %s}" % limit)
    if fail is not None:
        parts.append("{clock_fail, %s}" % fail)
    if read is not None:
        parts.append("{clock_read_ms, %s}" % read)
    return "".join(p + ", " for p in parts)


class TempusConf(unittest.TestCase):
    def setUp(self):
        # the key files a configuration names are read relative to the file. TEST ONLY bytes: no key is made here,
        # the reader checks a file's form and takes the SHA-512 of its bytes
        self.dir = tempfile.mkdtemp(prefix="bees_tempus_conf_test_")
        os.mkdir(os.path.join(self.dir, "keys"))
        for name, size, byte in (("id.pub", 1568, 0x11), ("keys/s.pub", 1568, 0x22), ("keys/b.pub", 1568, 0x33),
                                 ("producer.pub", 2592, 0x44), ("short.pub", 2591, 0x44)):
            with open(os.path.join(self.dir, name), "w") as f:
                f.write((bytes([byte]) * size).hex() + "\n")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def write(self, text):
        p = os.path.join(self.dir, "bees.config")
        with open(p, "w") as f:
            f.write(text)
        return p

    def refused(self, text, part):
        with self.assertRaises(C.ConfError) as e:
            T.validate(self.write(text))
        self.assertIn(part, e.exception.text)

    def test_mode_tempus(self):
        v = T.validate(self.write("[{mode, tempus}, %s]." % tempus()))
        self.assertEqual(v["mode"], "tempus")
        self.assertEqual(v["tempus"]["role"], "edge")
        self.assertEqual(v["tempus"]["listener"], "listen:24300")
        self.assertEqual(v["tempus"]["edge"], {"capacity": 4, "shuffle_length": 3, "tick_ms": 1000})
        self.assertEqual(v["tempus"]["edge_spec"], "none")
        self.assertIsNone(v["trust"])
        # tempus/2: the identity is a handle and a public key; the peer id is the SHA-512 of the key
        import hashlib
        t = v["tempus"]
        self.assertEqual((t["identity_handle"], t["identity_pub"]), (1, b"\x11" * 1568))
        self.assertEqual(t["identity_id"], hashlib.sha512(b"\x11" * 1568).hexdigest())
        self.assertEqual(t["producer_key"], {"kid": "k1", "key": b"\x44" * 2592, "file": "producer.pub"})
        # the whitelist is the directory's .pub files in the order of their names; a sentinel is an address and a key
        self.assertEqual([n for n, _id in t["whitelist"]], ["b.pub", "s.pub"])
        self.assertEqual(t["whitelist"][1][1], hashlib.sha512(b"\x22" * 1568).hexdigest())
        self.assertEqual(t["sentinels"], [("127.0.0.1", 24310, "s.pub")])
        self.assertEqual(t["sentinel_keys"], [b"\x22" * 1568])

    def test_the_tls_keys_are_no_keys_any_more(self):
        for key, value in (("identity_keyfile", '"id-key.pem"'), ("identity_certfile", '"id.pem"'), ("whitelist_cert_dir", '"certs"')):
            self.refused("[{mode, tempus}, %s]." % tempus(test=",\n    {%s, %s}" % (key, value)),
                         "tempus.%s: no such key any more" % key)

    def test_key_files(self):
        self.refused("[{mode, tempus}, %s]." % tempus().replace('"id.pub"', '"nothing.pub"'), "a public key file holds an ML-KEM-1024")
        self.refused("[{mode, tempus}, %s]." % tempus().replace('"id.pub"', '"producer.pub"'), "a public key file holds an ML-KEM-1024")
        self.refused("[{mode, tempus}, %s]." % tempus().replace("{identity_handle, 1}", "{identity_handle, 0}"), "tempus.identity_handle")
        self.refused("[{mode, tempus}, %s]." % tempus().replace('"keys"', '"nokeys"'), "is not a directory")
        with open(os.path.join(self.dir, "keys", "bad.pub"), "w") as f:
            f.write("zz")
        self.refused("[{mode, tempus}, %s]." % tempus(), '"bad.pub": a public key file holds')

    def test_mode_tempus_trust_bare_and_quoted(self):
        for spelling in ("tempus-trust", "'tempus-trust'"):
            v = T.validate(self.write("[{mode, %s}, %s, %s]." % (spelling, TRUST, tempus(role="bridge"))))
            self.assertEqual(v["mode"], "tempus-trust")
            self.assertEqual(v["tempus"]["role"], "bridge")
            self.assertTrue(v["trust"]["active"])

    def test_bare_spelling_only_as_mode(self):
        self.refused("[{mode, tempus}, %s]." % tempus(role="tempus-trust"), "syntax")

    def test_section_and_mode_agree(self):
        self.refused("[{mode, trust}, %s, %s]." % (TRUST, tempus()), "a tempus section in a trust node")
        self.refused("[{mode, tempus}].", "required under mode tempus")
        self.refused("[{mode, tempus}, %s]." % tempus(role="bridge"), "bridge needs mode tempus-trust")
        self.refused("[{mode, temp}].", "expected beam, trust, tempus or tempus-trust")

    def test_bounds(self):
        self.refused("[{mode, tempus}, %s]." % tempus(cap=257), "257 is above 256")
        self.refused("[{mode, tempus}, %s]." % tempus(length=5), "above the capacity 4")
        self.refused("[{mode, tempus}, %s]." % tempus(key="short.pub"), "2592 bytes")
        self.refused("[{mode, tempus}, %s]." % tempus(key="id.pub"), "2592 bytes")
        self.refused("[{mode, tempus}, %s]." % tempus(jmax=150), "below join_retry_initial_ms")

    def test_sentinels(self):
        self.refused("[{mode, tempus}, %s]." % tempus(sentinels=""), "required unless the node is the first sentinel")
        v = T.validate(self.write("[{mode, tempus}, %s]." % tempus(role="sentinel", sentinels="")))
        self.assertEqual(v["tempus"]["sentinels"], [])
        self.refused("[{mode, tempus}, %s]." % tempus(sentinels='{sentinels, [{"127.0.0.1", 24310, "x.pub"}]},'),
                     "names no public key file of the tempus whitelist")

    def test_control_test_only_is_no_key_any_more(self):
        # owner's ruling of 2026-11-20 on OQ-20: the test frames are in a unit only a test program lists in its build;
        # no configuration turns them on, so the old key is refused with either value, on any address
        for value in ("true", "false"):
            for addr in ("127.0.0.1", "0.0.0.0"):
                self.refused("[{mode, tempus}, %s]." % tempus(addr=addr, test=",\n    {control_test_only, %s}" % value),
                             "tempus.control_test_only: no such key any more")
        self.assertNotIn("control_test_only", T.validate(self.write("[{mode, tempus}, %s]." % tempus()))["tempus"])

    def conf(self, **kw):
        return "[{mode, tempus}, %s]." % tempus(clock=clock(**kw))

    def test_clock_choices_are_read(self):
        v = T.validate(self.write(self.conf()))["tempus"]
        self.assertEqual((v["clock_back"], v["clock_fail"], v["clock_read_ms"]), ("follow", "pause", 1000))
        self.assertNotIn("clock_back_limit_s", v)
        for back in ("follow", "hold"):
            for fail in ("continue", "pause"):
                v = T.validate(self.write(self.conf(back=back, fail=fail)))["tempus"]
                self.assertEqual((v["clock_back"], v["clock_fail"]), (back, fail))
        v = T.validate(self.write(self.conf(back="stop", limit=30, fail="continue", read=250)))["tempus"]
        self.assertEqual((v["clock_back"], v["clock_back_limit_s"], v["clock_fail"], v["clock_read_ms"]),
                         ("stop", 30, "continue", 250))

    def test_clock_choices_have_no_default(self):
        self.refused(self.conf(back=None), "tempus.clock_back: required (no default)")
        self.refused(self.conf(fail=None), "tempus.clock_fail: required (no default)")
        self.refused(self.conf(read=None), "tempus.clock_read_ms: required (no default)")
        self.refused(self.conf(back="stop"), "tempus.clock_back_limit_s: required when clock_back is stop")

    def test_clock_choices_closed_sets(self):
        self.refused(self.conf(back="ignore"), "expected one of follow, hold, stop")
        self.refused(self.conf(back='"follow"'), "expected one of follow, hold, stop")
        self.refused(self.conf(back="1"), "expected one of follow, hold, stop")
        self.refused(self.conf(fail="stop"), "expected one of continue, pause")
        self.refused(self.conf(fail="true"), "expected one of continue, pause")

    def test_clock_limit_only_under_stop(self):
        for back in ("follow", "hold"):
            self.refused(self.conf(back=back, limit=30), "remove clock_back_limit_s")
        for limit in (0, 86400):
            v = T.validate(self.write(self.conf(back="stop", limit=limit)))["tempus"]
            self.assertEqual(v["clock_back_limit_s"], limit)
        self.refused(self.conf(back="stop", limit=-1), "clock_back_limit_s")
        self.refused(self.conf(back="stop", limit=86401), "clock_back_limit_s")
        self.refused(self.conf(back="stop", limit="none"), "clock_back_limit_s")

    def test_clock_read_bounds(self):
        for ms in (100, 60000):
            self.assertEqual(T.validate(self.write(self.conf(read=ms)))["tempus"]["clock_read_ms"], ms)
        self.refused(self.conf(read=99), "clock_read_ms")
        self.refused(self.conf(read=60001), "clock_read_ms")

    def test_clock_keys_given_twice(self):
        self.refused("[{mode, tempus}, %s]." % tempus(clock=CLOCK + " {clock_back, hold},"), "clock_back")

    # ---- rulings of 2026-11-30 (OQ-26, NQ-26 to NQ-28): who may be called, and the nesting limit of a call frame
    def more(self, text, role="edge", mode="tempus", **kw):
        head = "[{mode, %s}, %s" % (mode, TRUST + ", " if mode == "tempus-trust" else "")
        return head + "%s]." % tempus(role=role, test=",\n    " + text if text else "", **kw)

    def test_term_depth_max_without_the_key(self):
        v = T.validate(self.write(self.more("")))["tempus"]
        self.assertEqual(v["term_depth_max"], 6)

    def test_term_depth_max_bounds(self):
        for n in (1, 6, 128):
            self.assertEqual(T.validate(self.write(self.more("{term_depth_max, %d}" % n)))["tempus"]["term_depth_max"], n)
        self.refused(self.more("{term_depth_max, 0}"), "tempus.term_depth_max")
        self.refused(self.more("{term_depth_max, 129}"), "129 is above 128")
        self.refused(self.more("{term_depth_max, deep}"), "tempus.term_depth_max")

    def test_a_node_that_serves_calls_states_its_depth(self):
        spec = "{edge_spec, [{demo, any}]}"
        self.refused(self.more(spec), "tempus.term_depth_max: required when the node serves calls")
        v = T.validate(self.write(self.more(spec + ", {term_depth_max, 12}")))["tempus"]
        self.assertEqual(v["term_depth_max"], 12)
        self.assertNotEqual(v["edge_spec"], "none")
        self.refused(self.more("{edge_spec, any}", role="bridge", mode="tempus-trust"), "required when the node serves calls")
        v = T.validate(self.write(self.more("{edge_spec, any}, {term_depth_max, 32}", role="bridge", mode="tempus-trust")))
        self.assertEqual(v["tempus"]["term_depth_max"], 32)

    def test_only_tempus_nodes_call_a_tempus_node(self):
        for k in ("bridge_spec", "sentinel_spec"):
            self.refused(self.more("{%s, any}, {term_depth_max, 12}" % k), "tempus.%s: on a tempus node (role edge) only none" % k)
            v = T.validate(self.write(self.more("{%s, none}" % k)))["tempus"]
            self.assertEqual(v[k], "none")
        # a bridge may still be given all three
        v = T.validate(self.write(self.more("{bridge_spec, any}, {sentinel_spec, any}, {term_depth_max, 6}", role="bridge",
                                            mode="tempus-trust")))["tempus"]
        self.assertEqual((v["bridge_spec"], v["sentinel_spec"]), ("any", "any"))

    def test_a_sentinel_serves_no_call(self):
        for k in ("edge_spec", "bridge_spec", "sentinel_spec"):
            self.refused(self.more("{%s, any}, {term_depth_max, 12}" % k, role="sentinel", sentinels=""),
                         "tempus.%s: on a sentinel only none" % k)


if __name__ == "__main__":
    unittest.main()
