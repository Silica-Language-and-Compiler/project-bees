#!/usr/bin/env python3
"""Tests of the Python TEMPUS client: its codec (C1) against the Silica frame unit (T2), and its active part (C2).

trials/t2_tempus_frames prints, for every frame and token it writes or mutates, a line `NAME hex HEX` and a line
`NAME read: ...` saying what the Silica reader made of it. This test:
  - builds the same frames and tokens with example_tempus_clients/python/bees_tempus_client.py from the same inputs and requires the same bytes;
  - reads every HEX of the golden with the Python reader and requires the same verdict (accepted or refused);
  - checks the Python codec on its own (round trips, the canonical key order, real ML-DSA-87 tokens, identities).
It reads every recorded golden (frames.<platform>.scout) and the last run's output when there is one.

The active part (class Active) is the Python client against itself over PQNoise pqIK sessions (tempus/2) on 127.0.0.1, a
port the system assigns: admission both ways and every request kind, each refusal cause, key_rotated, the channel binding,
every named misbehaviour and the session's refusals. No Silica program runs; keys are TEST ONLY, from fixed seeds.

    python3 example_tempus_clients/python/test_bees_tempus_client.py
"""
import glob
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))  # the trial tools
import bees_tempus_client as c  # noqa: E402

LEAF = os.path.join(ROOT, "trials", "t2_tempus_frames")
SHUFFLE_LENGTH = 3

# the fixed values of the trial (trials/t2_tempus_frames/frames.silica)
ADDR = "127.0.0.1:22801"
SIG = b"S" * 4627
PUB = b"p" * 1568
TOKEN = SIG + c.token_payload("k1", PUB, "tempus_edge", 1000, 2000)


def ident(ch):
    return ch.encode() * 64


def peer(ch, age):
    return (age, c.descriptor(ident(ch), PUB, ADDR, TOKEN))


def built():
    """name -> bytes, for every frame and token of the trial this side builds from the same inputs."""
    three = [peer("A", 0), peer("B", 7), peer("C", 65535)]
    four = [peer("D", 1)] + three
    one = lambda d, age=0: [(age, d)]  # noqa: E731
    return {
        "advert": c.advert(c.descriptor(ident("A"), PUB, ADDR, TOKEN)),
        "key_rotated": c.key_rotated("k2"),
        "shuffle": c.shuffle("tempus_edge", three),
        "shuffle_reply": c.shuffle_reply("tempus_bridge", []),
        "sample": c.sample("tempus_sentinel", 2),
        "sample_reply": c.sample_reply("tempus_sentinel", [peer("B", 7)]),
        "tick": c.tick("tempus_edge"),
        "clock": c.clock(1763424000000),
        "done": c.done(),
        "token": TOKEN,
        "token of a bridge": SIG + c.token_payload("producer-key-2026", b"q" * 1568, "tempus_bridge", 0, 1763424300),
        "token whose exp is not after nbf": SIG + c.token_payload("k1", PUB, "tempus_edge", 2000, 2000),
        "token with a 1567-byte sub": SIG + c.token_payload("k1", b"p" * 1567, "tempus_edge", 1000, 2000),
        "token with an empty kid": SIG + c.token_payload("", PUB, "tempus_edge", 1000, 2000),
        "token with a 65-byte kid": SIG + c.token_payload("k" * 65, PUB, "tempus_edge", 1000, 2000),
        "shuffle of four entries, shuffle length three": c.shuffle("tempus_edge", four),
        "entry of age 65536": c.shuffle("tempus_edge", [peer("A", 65536)]),
        "entry with a 63-byte id": c.shuffle("tempus_edge", one(c.descriptor(b"A" * 63, PUB, ADDR, TOKEN))),
        "entry with a 1567-byte pub": c.shuffle("tempus_edge", one(c.descriptor(ident("A"), b"p" * 1567, ADDR, TOKEN))),
        "entry with a 2-byte addr": c.shuffle("tempus_edge", one(c.descriptor(ident("A"), PUB, "a:", TOKEN))),
        "entry with a 262-byte addr": c.shuffle("tempus_edge", one(c.descriptor(ident("A"), PUB, "a" * 262, TOKEN))),
        "entry with a 4627-byte token": c.shuffle("tempus_edge", one(c.descriptor(ident("A"), PUB, ADDR, SIG))),
        "advert with a 65-byte id": c.advert(c.descriptor(b"A" * 65, PUB, ADDR, TOKEN)),
        "sample of 0": c.sample("tempus_edge", 0),
        "sample of 4, shuffle length three": c.sample("tempus_edge", 4),
        "clock of no time": c.clock(-1),
        "clock with a later reading": c.clock(-1, 3000, 1763424000000),
        "clock before -1": c.clock(-2),
        "clock whose wait is 0": c.clock(5, 0, 6),
        "kid of no bytes": c.key_rotated(""),
    }


def parse(path):
    """name -> (hex bytes, the Silica reader's text) from the trial's output."""
    hexes, reads = {}, {}
    with open(path) as f:
        for line in f:
            line = line.rstrip("\n")
            if " hex " in line:
                name, _, h = line.partition(" hex ")
                # a run of 8 or more equal bytes is written [N*HH] (trials/t2_tempus_frames/frames.silica)
                hexes[name] = bytes.fromhex(re.sub(r"\[(\d+)\*([0-9a-f]{2})\]", lambda m: m.group(2) * int(m.group(1)), h))
            elif " read: " in line:
                name, _, text = line.partition(" read: ")
                reads[name] = text
    return {name: (hexes[name], reads[name]) for name in hexes}


def outputs():
    out = sorted(glob.glob(os.path.join(LEAF, "frames.*.scout")))
    sout = os.path.join(LEAF, "frames.sout")
    return out + ([sout] if os.path.exists(sout) else [])


def python_accepts(name, data):
    try:
        if name.startswith("token"):
            c.read_token(data)
        else:
            c.read_body(data, SHUFFLE_LENGTH)
        return True, ""
    except c.Refused as why:
        return False, str(why)


class AgainstSilica(unittest.TestCase):
    def test_there_is_output_to_compare(self):
        self.assertTrue(glob.glob(os.path.join(LEAF, "frames.*.scout")), "no golden recorded in trials/t2_tempus_frames")

    def test_same_bytes_from_the_same_inputs(self):
        for path in outputs():
            seen = parse(path)
            for name, data in built().items():
                self.assertIn(name, seen, "%s: no line for %r" % (path, name))
                self.assertEqual(seen[name][0].hex(), data.hex(), "%s: %s" % (path, name))

    def test_same_verdict_on_every_frame(self):
        for path in outputs():
            seen = parse(path)
            self.assertGreaterEqual(len(seen), 42)
            for name, (data, text) in seen.items():
                silica_ok = "refused" not in text
                ok, why = python_accepts(name, data)
                self.assertEqual(ok, silica_ok, "%s: %s: Silica says %r, Python says %r" % (path, name, text, why or "accepted"))

    def test_same_fields_read(self):
        for path in outputs():
            seen = parse(path)
            kind, f = c.read_body(seen["shuffle"][0], SHUFFLE_LENGTH)
            self.assertEqual((kind, f["store"]), ("shuffle", "tempus_edge"))
            self.assertEqual([(age, d[c.Atom("id")][:4]) for age, d in f["entries"]], [(0, b"AAAA"), (7, b"BBBB"), (65535, b"CCCC")])
            self.assertIn("AAAA/64:0 BBBB/64:7 CCCC/64:65535", seen["shuffle"][1])
            fields, payload, sig = c.read_token(seen["token"][0])
            self.assertEqual((fields["kid"], fields["typ"], fields["nbf"], fields["exp"], len(payload)), (b"k1", "tempus_edge", 1000, 2000, 1634))
            self.assertIn("kid k1 sub pppp/1568 typ 1 nbf 1000 exp 2000 payload of 1634 bytes", seen["token"][1])
            self.assertEqual(len(sig), 4627)
            # the two frames tempus/1 had for a proof of possession are refused by both readers
            for name in ("a pop_challenge of tempus/1", "a pop_response of tempus/1"):
                self.assertIn("refused", seen[name][1], name)
            self.assertEqual(c.read_body(seen["clock"][0], 3), ("clock", {"ms": 1763424000000}))


class OnItsOwn(unittest.TestCase):
    def test_round_trips(self):
        for name, data in built().items():
            if name.startswith("token"):
                continue
            term = c.etf_decode(data)
            self.assertEqual(c.etf_encode(term), data, name)

    def test_keys_are_written_in_name_order(self):
        body = c.sample("tempus_edge", 1)
        self.assertLess(body.index(b"\x77\x01n"), body.index(b"\x77\x05store"))
        self.assertLess(body.index(b"\x77\x05store"), body.index(b"\x77\x01t"))

    def test_frame_prefix(self):
        self.assertEqual(c.frame(c.done())[:4], (15).to_bytes(4, "big"))

    def test_identity_is_sha512_of_the_key(self):
        import hashlib
        self.assertEqual(c.peer_id(PUB), hashlib.sha512(PUB).digest())
        self.assertEqual(len(c.peer_id(PUB)), 64)

    def test_a_real_token(self):
        producer = c.fixture_key(0)                                              # TEST ONLY keys, fixed
        sub = c.Identity(c.seed_of(32), b"").pub
        token = c.make_token(producer, "k1", sub, "tempus_edge", 1000, 2000)
        self.assertEqual(len(token), 4627 + len(c.token_payload("k1", sub, "tempus_edge", 1000, 2000)))
        self.assertEqual(c.producer_pub(), c.producer_pub(producer), "a key from a seed is the same key on every run")
        self.assertEqual(len(c.producer_pub()), 2592)
        fields = c.verify_token(token, producer.public_key(), "k1", now=1500)
        self.assertEqual(fields["sub"], sub)
        for now, skew, ok in ((999, 0, False), (999, 1, True), (2000, 0, False), (2000, 1, True), (2001, 1, False)):
            if ok:
                c.verify_token(token, producer.public_key(), "k1", now=now, skew=skew)
            else:
                with self.assertRaises(c.Refused):
                    c.verify_token(token, producer.public_key(), "k1", now=now, skew=skew)
        with self.assertRaisesRegex(c.Refused, "key_rotated"):
            c.verify_token(token, producer.public_key(), "k2", now=1500)
        with self.assertRaisesRegex(c.Refused, "producer"):
            c.verify_token(token, c.fixture_key(1).public_key(), "k1", now=1500)
        for at in (70, 4700):                                # a bit of the signature, a bit of the payload
            flipped = token[:at] + bytes([token[at] ^ 1]) + token[at + 1:]
            with self.assertRaises(c.Refused):
                c.verify_token(flipped, producer.public_key(), "k1", now=1500)
        # the signature is made with the context "tempus/2 token": the same key without it does not verify
        payload = c.token_payload("k1", sub, "tempus_edge", 1000, 2000)
        with self.assertRaisesRegex(c.Refused, "producer"):
            c.verify_token(producer.sign(payload) + payload, producer.public_key(), "k1", now=1500)

    def test_refusals_of_the_reader(self):
        for bad, why in ((b"", "truncated"), (b"\x82", "bad_version"), (c.done() + b"\0", "trailing_bytes"),
                         (b"\x83\x68\x00", "bad_tag"), (b"\x83\x74\x00\x00\x00\x01\x61\x01\x61\x01", "bad_tag")):
            with self.assertRaisesRegex(c.Refused, why):
                c.read_body(bad, 3)
        twice = b"\x83\x74\x00\x00\x00\x02\x77\x01t\x77\x04done\x77\x01t\x77\x04done"
        with self.assertRaisesRegex(c.Refused, "duplicate_field"):
            c.read_body(twice, 3)


# ---------------------------------------------------------------- the TERM profile (the Silica codec's terms)
# The same cases and bytes as block "B: the .term profile" of the Swift extension's tests, each byte form as
# term_to_binary/1 writes it.
PID = bytes.fromhex("8358" + "7703614062" + "00000001" + "00000000" + "00000000")
A = c.Atom


def refusal(f):
    try:
        f()
    except c.Refused as why:
        return str(why)
    return None


class TermProfile(unittest.TestCase):
    def same(self, got, want, what):
        """equal, and of the same Python types throughout (2.0 is not 2)"""
        self.assertEqual(got, want, what)
        self.assertEqual(repr(got), repr(want), what)

    def test_each_term_both_ways(self):
        terms = [
            ("{1,true}", (1, A("true")), "8368026101770474727565"),
            ("{}", (), "836800"),
            ("1.5", 1.5, "83463ff8000000000000"),
            ("-0.25", -0.25, "8346bfd0000000000000"),
            ("[1,2,3]", [1, 2, 3], "836b0003010203"),
            ("[1,256]", [1, 256], "836c00000002610162000001006a"),
            ("[1|2]", c.ImproperList([1], 2), "836c0000000161016102"),
            ("#{1 => a}", c.Pairs([(1, A("a"))]), "8374000000016101770161"),
            ("#{a => 1}", {A("a"): 1}, "8374000000017701616101"),
            ("1 bsl 64", 1 << 64, "836e0900000000000000000001"),
            ("-(1 bsl 64)", -(1 << 64), "836e0901000000000000000001"),
            ("<<1:3>>", c.BitString(b"\x20", 3), "834d000000010320"),
            ('<<"hi">>', b"hi", "836d000000026869"),
            ("{ok,[{x,2.0}]}", (A("ok"), [(A("x"), 2.0)]), "83680277026f6b6c000000016802770178464000000000000000" + "6a"),
        ]
        for what, t, want in terms:
            self.assertEqual(c.etf_encode(t, profile=c.TERM).hex(), want, "the term " + what)
            self.same(c.etf_decode(bytes.fromhex(want), profile=c.TERM), t, "the term %s read back" % what)

    def test_other_encodings_of_the_same_value(self):
        T = c.TERM
        self.same(c.etf_decode(b"\x83\x64\x00\x02ab", profile=T), A("ab"), "a Latin-1 atom")
        self.same(c.etf_decode(b"\x83\x73\x01\xe9", profile=T), A("\xe9"), "a small Latin-1 atom")
        self.same(c.etf_decode(bytes.fromhex("836c00000002610161026a"), profile=T), [1, 2], "a list of bytes as LIST_EXT")
        self.same(c.etf_decode(b"\x83\x6b\x00\x00", profile=T), [], "STRING_EXT of length 0 is nil")
        self.same(c.etf_decode(bytes.fromhex("836e02000001"), profile=T), 256, "a big integer that fits is an integer")
        self.same(c.etf_decode(bytes.fromhex("836f0000000900000000000000000001"), profile=T), 1 << 64, "LARGE_BIG_EXT")
        self.same(c.etf_decode(bytes.fromhex("834d0000000108ff"), profile=T), b"\xff", "a bit string of 8 bits is a binary")
        self.same(c.etf_decode(bytes.fromhex("834d00000001033f"), profile=T), c.BitString(b"\x20", 3),
                  "the unused bits of a bit string are cleared")
        self.same(c.etf_decode(bytes.fromhex("83690000000261016102"), profile=T), (1, 2), "LARGE_TUPLE_EXT")
        self.assertEqual(c.etf_encode((0,) * 256, profile=T)[:6], bytes([0x83, 0x69, 0, 0, 1, 0]),
                         "a tuple of 256 is LARGE_TUPLE_EXT")
        self.assertEqual(c.etf_encode(c.BitString(b"\x3f", 3), profile=T).hex(), "834d000000010320",
                         "the writer clears the unused bits")
        self.assertEqual(c.etf_encode(c.BitString(b"hi", 8), profile=T).hex(), "836d000000026869",
                         "a bit string of 8 bits is written as a binary")
        self.same(c.etf_decode(bytes.fromhex("836c000000016101" + "6c00000001610261" + "03"), profile=T),
                  c.ImproperList([1, 2], 3), "a tail that is a list makes one list")

    def test_carried_terms(self):
        T = c.TERM
        self.assertEqual(c.etf_decode(PID, profile=T), c.Opaque(PID[1:]), "a pid is carried")
        self.assertEqual(c.etf_encode(c.Opaque(PID[1:]), profile=T), PID, "a carried pid is written unchanged")
        ref = bytes.fromhex("835a000177036140620000000100000002")
        self.assertEqual(c.etf_decode(ref, profile=T), c.Opaque(ref[1:]), "a reference is carried")
        export = bytes.fromhex("837177016d7701666102")
        self.assertEqual(c.etf_decode(export, profile=T), c.Opaque(export[1:]), "an export fun is carried")
        with self.assertRaises(ValueError):
            c.etf_encode(c.Opaque(b"\x58\x77"), profile=T)        # bytes that are not one carried term

    def test_refusals(self):
        T = c.TERM
        for bad, why in (("8374000000026101610161016102", "duplicate_field"),
                         ("83740000000268016101610168016101" + "6102", "duplicate_field"),
                         ("83467ff0000000000000", "bad_tag"),
                         ("8363", "unsupported"), ("8350", "unsupported"),
                         ("834d000000010920", "out_of_range"), ("836e010201", "bad_tag"),
                         ("836802", "truncated")):
            self.assertEqual(refusal(lambda: c.etf_decode(bytes.fromhex(bad), profile=T)), why, "the TERM reader refuses " + bad)
        deep = b"\x83" + b"\x68\x01" * 65 + b"\x6a"
        self.assertEqual(refusal(lambda: c.etf_decode(deep, profile=T)), "too_deep", "nested deeper than 64")
        for what, t in (("a key twice", c.Pairs([(1, 1), (1, 2)])),
                        ("a key twice, maps with their pairs in another order",
                         c.Pairs([(c.Pairs([(1, 1), (2, 2)]), 1), (c.Pairs([(2, 2), (1, 1)]), 2)])),
                        ("a float that is not finite", float("inf")),
                        ("an improper list with a list tail", c.ImproperList([1], [2])),
                        ("a bool", True),
                        ("a dict with a key that is not an atom", {1: 2})):
            with self.assertRaises(ValueError, msg=what + " is not written"):
                c.etf_encode(t, profile=T)

    def test_the_tempus_profile_is_unchanged(self):
        for what, t in (("a tuple", (1, 2)), ("a float", 1.5), ("an integer beyond 64 bits", 1 << 64),
                        ("a pid", c.Opaque(PID[1:]))):
            with self.assertRaises(ValueError, msg=what + " has no tempus/1 form"):
                c.etf_encode(t)
        for what, data, why in (("a float", "83463ff8000000000000", "bad_tag"), ("STRING_EXT", "836b0003010203", "bad_tag"),
                                ("a tuple", "8368026101770474727565", "bad_tag"), ("a pid", PID.hex(), "unsupported"),
                                ("a Latin-1 atom", "8364000261" + "62", "unsupported")):
            self.assertEqual(refusal(lambda: c.etf_decode(bytes.fromhex(data))), why, "the tempus/1 reader refuses " + what)
        # every tempus/1 frame is the same value, and the same bytes, in both profiles
        for name, data in built().items():
            if name.startswith("token"):
                continue
            self.assertEqual(c.etf_decode(data, profile=c.TERM), c.etf_decode(data), name)
            self.assertEqual(c.etf_encode(c.etf_decode(data), profile=c.TERM), data, name)

    def test_trust_frames_of_any_shape(self):
        self.assertEqual(c.call_frame(b"1", "bees_c3", "add", [2, 40]).hex(),
                         "83740000000877016161027704617267736c00000002610261286a770166770361646477016d7707626565735f6333"
                         "77046f707473740000000077067265715f69646d0000000131770174770463616c6c77037665726101",
                         "a call with integer arguments: LIST_EXT, as before")
        self.assertEqual(c.call_frame_terms(b"1", "bees_c3", "add", [2, 40]).hex(),
                         "83740000000877016161027704617267736b00020228770166770361646477016d7707626565735f6333"
                         "77046f707473740000000077067265715f69646d0000000131770174770463616c6c77037665726101",
                         "a call with byte arguments in the TERM profile")
        arg = (A("pt"), 1.5, -3)
        kind, fields = c.read_any(c.call_frame_terms(b"2", "m", "f", [arg]))
        self.assertEqual(kind, "call", "a call with a tuple argument: its kind")
        self.same(fields["args"], [arg], "a call with a tuple argument: its args")
        res = c.result_frame(b"2", (A("ok"), 0.5))
        self.assertEqual(res.hex(), "83740000000477067265715f69646d00000001327701747706726573756c74770576616c7565680277026f6b"
                                    "463fe000000000000077037665726101")
        self.assertEqual(c.read_any(res), ("result", {"req_id": b"2", "value": (A("ok"), 0.5), "ver": 1}),
                         "a result with a tuple value")
        self.assertEqual(refusal(lambda: c.read_body(res, 3)), "bad_tag", "a result with a tuple value is still no tempus/1 frame")
        for bad in (lambda: c.call_frame_terms(b"", "m", "f", []), lambda: c.call_frame_terms(b"1", "m", "f", [], kind="x"),
                    lambda: c.result_frame(b"x" * 17, 1)):
            with self.assertRaises(ValueError):
                bad()

    def test_values_are_shown(self):
        self.assertEqual(c._show((A("ok"), [1, 2], c.ImproperList([1], A("x")), 1.5)), "(ok,[1,2],[1|x],1.5)")
        self.assertEqual(c._show(c.Pairs([(1, A("a"))])), "{1=a}")
        self.assertEqual(c._show(c.BitString(b"\x20", 3)), "20:3")
        self.assertEqual(c._show(c.Opaque(PID[1:])), "#" + PID[1:].hex())
        self.assertEqual(c._show(-(1 << 64)), "-0x010000000000000000")
        self.assertEqual(c._show(2 ** 64 - 1), str(2 ** 64 - 1))


# ---------------------------------------------------------------- the TRUST profile (TRUST's subset of the TERM profile)
# What src/trust/bees_trust_frame.silica check accepts, with its reasons for what it refuses: no integer beyond 255
# bytes (111), bit string (77), improper list, pid, reference, port or fun. The bytes are those of the TERM cases above.
class TrustProfile(unittest.TestCase):
    def test_the_reader_refuses_what_trust_does_not_carry(self):
        R = c.TRUST
        for what, bad, why in (("a pid", PID.hex(), "unsupported"),
                               ("a pid in a tuple", "836801" + PID[1:].hex(), "unsupported"),
                               ("a reference", "835a000177036140620000000100000002", "unsupported"),
                               ("an export fun", "837177016d7701666102", "unsupported"),
                               ("a bit string", "834d000000010320", "unsupported"),
                               ("a bit string of 8 bits", "834d0000000108ff", "unsupported"),
                               ("LARGE_BIG_EXT", "836f0000000900000000000000000001", "unsupported"),
                               ("the old float", "8363", "unsupported"), ("a compressed term", "8350", "unsupported"),
                               ("an improper list [1|2]", "836c0000000161016102", "bad_tag"),
                               ("a list whose tail is a list", "836c000000016101" + "6c00000001610261" + "03", "bad_tag"),
                               ("a list with no tail", "836c000000016101", "truncated")):
            self.assertEqual(refusal(lambda: c.etf_decode(bytes.fromhex(bad), profile=R)), why,
                             "the TRUST reader refuses " + what)
        self.assertEqual(refusal(lambda: c.etf_decode(PID)), "unsupported", "as the TEMPUS reader does")
        self.assertEqual(c.etf_decode(PID, profile=c.TERM), c.Opaque(PID[1:]), "the TERM reader still carries a pid")

    def test_the_reader_reads_the_rest_of_term(self):
        R = c.TRUST
        for what, t, data in (("{1,true}", (1, A("true")), "8368026101770474727565"),
                              ("1.5", 1.5, "83463ff8000000000000"),
                              ("[1,2,3]", [1, 2, 3], "836b0003010203"),
                              ("[1,256]", [1, 256], "836c00000002610162000001006a"),
                              ("#{1 => a}", c.Pairs([(1, A("a"))]), "8374000000016101770161"),
                              ("1 bsl 64", 1 << 64, "836e0900000000000000000001"),
                              ('<<"hi">>', b"hi", "836d000000026869")):
            self.assertEqual(c.etf_decode(bytes.fromhex(data), profile=R), t, "the TRUST reader reads " + what)
            self.assertEqual(c.etf_encode(t, profile=R).hex(), data, "the TRUST writer writes " + what)
        self.assertEqual(c.etf_decode(b"\x83\x64\x00\x02ab", profile=R), A("ab"), "a Latin-1 atom")
        big = (1 << 2040) - 1                            # 255 bytes of magnitude: SMALL_BIG_EXT, the largest TRUST carries
        self.assertEqual(c.etf_encode(big, profile=R)[:3], bytes([0x83, 0x6e, 255]))
        self.assertEqual(c.etf_decode(c.etf_encode(big, profile=R), profile=R), big)

    def test_the_writer_refuses_what_trust_does_not_carry(self):
        R = c.TRUST
        for what, t in (("a pid", c.Opaque(PID[1:])), ("a bit string", c.BitString(b"\x20", 3)),
                        ("an improper list", c.ImproperList([1], 2)), ("an integer of 256 bytes", 1 << 2040),
                        ("a pid in a map key", c.Pairs([(c.Opaque(PID[1:]), 1)]))):
            with self.assertRaises(ValueError, msg=what + " is not written in the TRUST profile"):
                c.etf_encode(t, profile=R)
            c.etf_encode(t, profile=c.TERM)              # the TERM profile still writes it
            with self.assertRaises(ValueError, msg=what + " is no argument of a TRUST call"):
                c.call_frame_terms(b"1", "m", "f", [t])
            with self.assertRaises(ValueError, msg=what + " is no value of a TRUST result"):
                c.result_frame(b"1", (A("ok"), t))

    def test_trust_frames_nest_to_128(self):
        # ruling NQ-28 of 2026-11-30: TRUST's term_depth_max has the ceiling 128, so the TRUST profile writes and reads
        # 128 levels where the TERM profile keeps bees_term_wire's 64
        v = 1
        for _ in range(98):
            v = (v,)
        body = c.call_frame_terms(b"1", "m", "f", [v])      # a call nested 100 deep as the node's walk counts it
        self.assertEqual(c.read_any(body), ("call", {"ver": 1, "req_id": b"1", "m": A("m"), "f": A("f"), "a": 1,
                                                     "args": [v], "opts": {}}))
        codec = sys.modules["bees_tempus_codec"]
        self.assertEqual(codec.kind_of(body), "call", "the connection's walk takes it under the ceiling")
        self.assertEqual((codec.kind_at(body, 100), codec.kind_at(body, 99), codec.kind_at(body, 6)), ("call", "", ""))
        self.assertEqual(codec.why_refused_at(body, 6), "too_deep")
        with self.assertRaises(ValueError, msg="the TERM profile keeps 64"):
            c.etf_encode(v, profile=c.TERM)
        w = 1
        # the codec counts the outermost term as level 1 and the node's walk counts the frame's map as level 0, so the
        # TRUST profile allows 128 + 1 codec levels: a value of 128 tuples around an integer is the deepest written
        for _ in range(129):
            w = (w,)
        with self.assertRaises(ValueError, msg="130 codec levels are not written in the TRUST profile"):
            c.etf_encode(w, profile=c.TRUST)
        self.assertEqual(c.etf_decode(c.etf_encode(w[0], profile=c.TRUST), profile=c.TRUST), w[0], "129 codec levels both ways")
        self.assertEqual(refusal(lambda: c.etf_decode(b"\x83" + b"\x68\x01" * 129 + b"\x61\x01", profile=c.TRUST)),
                         "too_deep", "130 codec levels are not read")
        self.assertEqual(refusal(lambda: c.etf_decode(b"\x83" + b"\x68\x01" * 64 + b"\x61\x01", profile=c.TERM)),
                         "too_deep", "the TERM reader keeps 64")

    def test_trust_frames_carry_tuples_and_floats(self):
        arg = (A("pt"), 1.5, -3)
        kind, fields = c.read_any(c.call_frame_terms(b"2", "m", "f", [arg, 2.5]))
        self.assertEqual((kind, fields["args"]), ("call", [arg, 2.5]), "a call with a tuple and a float")
        res = c.result_frame(b"2", (A("ok"), 0.5))
        self.assertEqual(res.hex(), "83740000000477067265715f69646d00000001327701747706726573756c74770576616c7565680277026f6b"
                                    "463fe000000000000077037665726101", "the same bytes as in the TERM profile")
        self.assertEqual(c.read_any(res), ("result", {"req_id": b"2", "value": (A("ok"), 0.5), "ver": 1}))
        codec = sys.modules["bees_tempus_codec"]
        self.assertEqual(codec.read_any(res), ("result", {"req_id": b"2", "value": (A("ok"), 0.5), "ver": 1}),
                         "the extension's read_any too")
        # a result a TERM writer made with a pid in it is no TRUST frame: undecoded, as a Silica bridge refuses it
        pid_res = c.etf_encode({A("t"): A("result"), A("ver"): 1, A("req_id"): b"2", A("value"): c.Opaque(PID[1:])},
                               profile=c.TERM)
        self.assertEqual(c.read_any(pid_res)[0], "undecoded", "a result with a pid")
        self.assertEqual(codec.read_any(pid_res)[0], "undecoded", "a result with a pid, by the extension")


# ---------------------------------------------------------------- C2: the active part, Python client against Python client
# Everything below runs on 127.0.0.1 with a port the system assigns. Keys are TEST ONLY, from fixed seeds: 00.. the
# producer, 60.. the producer's old key, 20.. the dialer, 40.. the listener, 80.. a third peer. The clock is the number
# NOW, never the machine's.
NOW, SKEW = 1500, 10
ADVERTISED = "127.0.0.1:22899"          # the dialer's advertised listen address; nothing dials it in these tests
PRODUCER_PUB = c.producer_pub()
OLD = c.fixture_key(96)
BINDING = "the advert's pub is not the key of the handshake"


def who(first, typ="tempus_edge", nbf=1000, exp=2000, addr=None, **more):
    return c.fixture_identity(first, typ, nbf, exp, addr, **more)


DIALER = who(32, addr=ADVERTISED)
LISTENER = who(64, typ="tempus_sentinel")
THIRD = who(128, addr=ADVERTISED)


def verifier(**more):
    return c.Verifier(PRODUCER_PUB, "k1", NOW, SKEW, **more)


def done(request):
    return c.done()


def exchange(request=None, handler=done, dialer=DIALER, listener=LISTENER, key=None, dial_verifier=None,
             listen_verifier=None, dial=None, listen=None):
    """One connection: (the dialer's Outcome, the listener's Outcome). key: the key dialed (default the listener's)."""
    with c.Listener(listener, listen_verifier or verifier(), handler, timeout=5.0, **(listen or {})) as lis:
        out = c.dial(lis.address, listener.pub if key is None else key, dialer, dial_verifier or verifier(),
                     c.tick("tempus_edge") if request is None else request, **(dial or {}))
        (served,) = lis.outcomes(1)
    return out, served


class Active(unittest.TestCase):
    def test_identity(self):
        self.assertEqual(DIALER.pub, who(32).pub, "a key from a seed is the same key on every run")
        self.assertEqual(len(DIALER.pub), 1568)
        self.assertEqual(DIALER.peer_id, c.peer_id(DIALER.pub))
        import tempfile
        import bees_tempus_peer
        with tempfile.TemporaryDirectory() as tmp:
            path = DIALER.write_pem(tmp)
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            self.assertEqual(bees_tempus_peer.Identity(path, DIALER.token, ADVERTISED).pub, DIALER.pub)
            name = DIALER.write_pub(tmp, "dialer")
            with open(os.path.join(tmp, name)) as f:
                self.assertEqual(bytes.fromhex(f.read().strip()), DIALER.pub)
        self.assertEqual(verifier().check_descriptor(DIALER.descriptor())["typ"], "tempus_edge")

    def test_admission_both_ways_and_every_request(self):
        entries = [THIRD.entry(4), DIALER.entry(0)]
        call = c.etf_encode({c.Atom("t"): c.Atom("call"), c.Atom("req_id"): 7, c.Atom("f"): c.Atom("ping")})
        result = c.etf_encode({c.Atom("t"): c.Atom("result"), c.Atom("req_id"): 7, c.Atom("value"): 42})
        cast = c.etf_encode({c.Atom("t"): c.Atom("cast"), c.Atom("f"): c.Atom("ping")})
        cases = [
            (c.shuffle("tempus_edge", entries), c.shuffle_reply("tempus_edge", [LISTENER.entry(0, "127.0.0.1:9")]),
             "shuffle", "shuffle_reply"),
            (c.sample("tempus_bridge", 2), c.sample_reply("tempus_bridge", []), "sample", "sample_reply"),
            (c.tick("tempus_sentinel"), c.done(), "tick", "done"),
            (c.clock(1763424000000), c.done(), "clock", "done"),
            (call, result, "call", "result"),
        ]
        for request, reply, asked, answered in cases:
            seen = []

            def handler(r, reply=reply):
                seen.append(r)
                return reply
            out, served = exchange(request, handler)
            self.assertEqual((out.what, out.stage, out.kind), ("reply", "done", answered), out.line())
            self.assertEqual(out.body, reply)
            self.assertEqual((served.what, served.kind, served.sent), ("served", asked, "reply"), served.line())
            self.assertEqual(served.body, request)
            # each side read and verified the other's advert
            self.assertEqual(out.advert[c.Atom("id")], LISTENER.peer_id)
            self.assertEqual(out.typ, "tempus_sentinel")
            self.assertEqual(served.advert, DIALER.descriptor())
            self.assertEqual(served.typ, "tempus_edge")
            self.assertEqual((seen[0].kind, seen[0].index, seen[0].advert), (asked, 0, DIALER.descriptor()))
            # a listener with no address of its own advertises the one it bound
            self.assertTrue(out.advert[c.Atom("addr")].startswith(b"127.0.0.1:"))
        self.assertEqual(seen[0].fields, {"req_id": 7, "f": "ping"})
        self.assertEqual(out.fields, {"req_id": 7, "value": 42})
        out, served = exchange(c.shuffle("tempus_edge", entries), lambda r: c.shuffle_reply("tempus_edge", r.fields["entries"]))
        self.assertEqual(out.fields, {"store": "tempus_edge", "entries": entries})
        # a cast has no reply: the listener closes
        out, served = exchange(cast, lambda r: None)
        self.assertEqual((out.what, out.stage), ("closed", "reply"), out.line())
        self.assertEqual((served.what, served.kind, served.sent), ("served", "cast", "nothing"), served.line())

    def test_a_frame_larger_than_one_sealed_message(self):
        # 64 entries of about 8 KiB each: the frame is cut into several sealed messages and put together again
        many = [THIRD.entry(i) for i in range(64)]
        out, served = exchange(c.shuffle("tempus_edge", many), lambda r: c.shuffle_reply("tempus_edge", r.fields["entries"]))
        self.assertGreater(len(out.body), 4 * 65535)
        self.assertEqual(out.fields["entries"], many)

    def test_lines_are_deterministic(self):
        lines = set()
        for _ in range(2):
            out, served = exchange(c.sample("tempus_edge", 2), lambda r: c.sample_reply("tempus_edge", [THIRD.entry(3)]))
            lines.add((out.line(), served.line()))
        self.assertEqual(lines, {(
            "reply sample_reply entries=[3:%s] store=tempus_edge peer=%s typ=tempus_sentinel"
            % (THIRD.peer_id[:8].hex(), LISTENER.peer_id[:8].hex()),
            "served sample n=2 store=tempus_edge sent=reply peer=%s typ=tempus_edge" % DIALER.peer_id[:8].hex())})

    def test_a_listener_serves_several_connections_in_order(self):
        with c.Listener(LISTENER, verifier(), done) as lis:
            for n in (1, 2, 3):
                self.assertEqual(c.dial(lis.address, LISTENER.pub, DIALER, verifier(), c.sample("tempus_edge", n)).what, "reply")
            self.assertEqual([o.fields["n"] for o in lis.outcomes(3)], [1, 2, 3])

    def test_each_refusal_cause_is_detected_by_the_listening_verifier(self):
        me = DIALER
        other_id = c.advert(c.descriptor(THIRD.peer_id, me.pub, ADVERTISED, me.token))
        cases = [
            ("wrong signature", who(32, addr=ADVERTISED, producer=c.fixture_key(64)), None, None, "advert",
             "the signature does not verify"),
            ("expired", who(32, exp=1400, addr=ADVERTISED), None, None, "advert", "the token has expired"),
            ("expired at exactly exp plus skew", who(32, exp=1490, addr=ADVERTISED), None, None, "advert", "the token has expired"),
            ("not yet valid", who(32, nbf=1600, addr=ADVERTISED), None, None, "advert", "the token is not valid yet"),
            ("sub is another key", who(32, addr=ADVERTISED, sub=THIRD.pub), None, None, "advert", "sub is not the peer's key"),
            ("typ not allowed", me, None, ("tempus_bridge", "tempus_sentinel"), "advert", "typ is not allowed"),
            ("id is not the key's hash", me, c.wrong_advert(other_id), None, "advert", "id is not the SHA-512 of pub"),
            ("token cut short", me, c.wrong_advert(c.advert(c.descriptor(me.peer_id, me.pub, ADVERTISED, me.token[:-1]))), None,
             "advert", "truncated"),
        ]
        for name, dialer, mis, types, stage, reason in cases:
            asked = []
            out, served = exchange(dialer=dialer, dial={"misbehaviour": mis},
                                   handler=lambda r: asked.append(r) or c.done(),
                                   listen_verifier=verifier(types=types) if types else None)
            self.assertEqual((served.what, served.stage, served.reason), ("refused", stage, reason), name + ": " + served.line())
            self.assertEqual(out.what, "closed", name + ": " + out.line())     # closed, no reply: all the wire shows
            self.assertEqual(asked, [], name)
        # inside the skew a token is still (or already) good
        for dialer in (who(32, exp=1495, addr=ADVERTISED), who(32, nbf=1505, addr=ADVERTISED)):
            out, served = exchange(dialer=dialer)
            self.assertEqual((out.what, served.what), ("reply", "served"))

    def test_the_dialing_verifier_refuses_a_bad_listener(self):
        for listener, stage, reason in (
                (who(64, exp=1400), "advert", "the token has expired"),
                (who(64, producer=c.fixture_key(128)), "advert", "the signature does not verify")):
            out, served = exchange(listener=listener)
            self.assertEqual((out.what, out.stage, out.reason), ("refused", stage, reason), out.line())
            self.assertEqual(served.what, "closed", served.line())
        self.assertEqual(out.advert[c.Atom("id")], listener.peer_id, "the refused peer's advert is still reported")

    def test_key_rotated(self):
        # the listener answers the dialer's old token where the dialer reads its reply: the request has gone by then
        old = who(32, addr=ADVERTISED, producer=OLD, kid="k0")
        out, served = exchange(dialer=old)
        self.assertEqual((out.what, out.stage, out.kid), ("key_rotated", "reply", b"k1"), out.line())
        self.assertEqual((served.what, served.reason), ("refused", "key_rotated"), served.line())
        self.assertEqual(out.line(), "key_rotated at=reply kid=6b31 peer=%s typ=tempus_sentinel" % LISTENER.peer_id[:8].hex())
        # another kid comes before every other fault of the token (here it is expired too)
        out, served = exchange(dialer=who(32, addr=ADVERTISED, producer=OLD, kid="k0", exp=1400))
        self.assertEqual((out.what, out.kid), ("key_rotated", b"k1"))
        # the other way round: the listener's token is the old one and the dialer says so
        out, served = exchange(listener=who(64, producer=OLD, kid="k0"))
        self.assertEqual((out.what, out.reason), ("refused", "key_rotated"), out.line())
        self.assertEqual((served.what, served.stage, served.kid), ("key_rotated", "request", b"k1"), served.line())

    def test_channel_binding(self):
        # THIRD holds a good key and a good token of its own, and presents the DIALER's advert: every field of that
        # advert verifies, so only the binding to the key of the handshake refuses it.
        self.assertEqual(verifier().check_descriptor(DIALER.descriptor())["sub"], DIALER.pub)
        with self.assertRaisesRegex(c.Refused, BINDING):
            verifier().check_descriptor(DIALER.descriptor(), THIRD.pub)
        asked = []
        out, served = exchange(dialer=THIRD, dial={"misbehaviour": c.wrong_advert(DIALER.advert())},
                               handler=lambda r: asked.append(r) or c.done())
        self.assertEqual((served.what, served.stage, served.reason), ("refused", "advert", BINDING), served.line())
        self.assertEqual(served.advert, DIALER.descriptor())
        self.assertEqual((out.what, asked), ("closed", []), out.line())
        # and a listener presenting somebody else's advert is refused by the dialer
        out, served = exchange(listen={"misbehaviour": c.wrong_advert(THIRD.advert())})
        self.assertEqual((out.what, out.stage, out.reason), ("refused", "advert", BINDING), out.line())

    def test_misbehaviour_of_the_dialer(self):
        junk = c.raw_frame(b"hello")
        for name, mis, what, stage, reason in (
                ("closes instead of the request", c.close_after_advert(), "closed", "request", ""),
                ("a second advert for the request", c.wrong_frame_at("request", DIALER.advert()), "served", "done", ""),
                ("an unknown key in the request", c.wrong_frame_at("request", c.etf_encode(
                    {c.Atom("t"): c.Atom("tick"), c.Atom("store"): c.Atom("tempus_edge"), c.Atom("x"): 1})), "refused",
                 "request", "unknown_field"),
                ("an oversize advert", c.oversize_frame_at("advert"), "refused", "advert", "a frame above the ceiling"),
                ("an oversize request", c.oversize_frame_at("request"), "refused", "request", "a frame above the ceiling"),
                ("raw bytes for the advert", c.raw_bytes_at("advert", junk), "refused", "advert", "bad_version"),
                ("half a frame, then nothing more", c.raw_bytes_at("request", b"\x00\x00\x00\x10abc"), "timeout", "request", "")):
            with c.Listener(LISTENER, verifier(), done, timeout=0.4) as lis:
                out = c.dial(lis.address, LISTENER.pub, DIALER, verifier(), c.tick("tempus_edge"), misbehaviour=mis, timeout=3.0)
                (served,) = lis.outcomes(1)
            self.assertEqual((served.what, served.stage, served.reason), (what, stage, reason), name + ": " + served.line())
            if what != "served":
                self.assertNotEqual(out.what, "reply", name + ": " + out.line())
        # the close on purpose is said so at the side that made it
        out, served = exchange(dial={"misbehaviour": c.close_after_advert()})
        self.assertEqual((out.what, out.stage, out.reason), ("closed", "request", c.ON_PURPOSE), out.line())
        # a dialer that closes straight after the handshake has sealed nothing: its key was never more than a claim
        out, served = exchange(dial={"misbehaviour": c.close_at("advert")})
        self.assertEqual((served.what, served.stage), ("handshake_failed", "handshake"), served.line())

    def test_silence(self):
        # a silent dialer: the listener gives up at its timeout and closes, which is what the dialer then sees
        with c.Listener(LISTENER, verifier(), done, timeout=0.3) as lis:
            out = c.dial(lis.address, LISTENER.pub, DIALER, verifier(), c.tick("tempus_edge"), misbehaviour=c.silent_at("request", 5), timeout=8.0)
            (served,) = lis.outcomes(1)
        self.assertEqual((served.what, served.stage), ("timeout", "request"), served.line())
        self.assertEqual((out.what, out.stage, out.reason), ("closed", "request", "silent on purpose"), out.line())
        # a dialer that completes the handshake and then seals nothing: the listener's bound covers that wait too
        with c.Listener(LISTENER, verifier(), done, timeout=0.3) as lis:
            out = c.dial(lis.address, LISTENER.pub, DIALER, verifier(), c.tick("tempus_edge"), misbehaviour=c.silent_at("advert", 5), timeout=8.0)
            (served,) = lis.outcomes(1)
        self.assertEqual((served.what, served.stage), ("timeout", "handshake"), served.line())
        # a silent listener (during admission, and instead of the reply): the dialer times out
        for listen, handler, stage in (({"misbehaviour": c.silent_at("advert", 5)}, done, "advert"),
                                       ({}, lambda r: c.stay_silent(5), "reply")):
            with c.Listener(LISTENER, verifier(), handler, **listen) as lis:
                out = c.dial(lis.address, LISTENER.pub, DIALER, verifier(), c.tick("tempus_edge"), timeout=0.3)
                (served,) = lis.outcomes(1)
            self.assertEqual((out.what, out.stage), ("timeout", stage), out.line())
        self.assertEqual((served.what, served.sent), ("served", "silent"), served.line())

    def test_misbehaviour_of_the_listener(self):
        bad_entry = c.descriptor(THIRD.peer_id, THIRD.pub, ADVERTISED, bytes([THIRD.token[0] ^ 1]) + THIRD.token[1:])
        for name, handler, what, stage, reason in (
                ("closes instead of replying", lambda r: c.CLOSE, "closed", "reply", ""),
                ("raw bytes for the reply", lambda r: c.send_raw(c.raw_frame(b"hello")), "refused", "reply", "bad_version"),
                ("an oversize reply", lambda r: c.send_raw(b"\x00\x10\x00\x01"), "refused", "reply", "a frame above the ceiling"),
                ("more entries than the shuffle length", lambda r: c.shuffle_reply("tempus_edge", [THIRD.entry(i) for i in range(4)]),
                 "refused", "reply", "more entries than the shuffle length"),
                ("an age above 65535", lambda r: c.shuffle_reply("tempus_edge", [THIRD.entry(65536)]), "refused", "reply",
                 "age is not 0 to 65535")):
            out, served = exchange(handler=handler, dial={"shuffle_length": 3})
            self.assertEqual((out.what, out.stage, out.reason), (what, stage, reason), name + ": " + out.line())
        # row 17: one bad entry among good ones travels as the caller built it (judging entries is the reader's own act)
        reply = c.shuffle_reply("tempus_edge", [DIALER.entry(1), (2, bad_entry)])
        out, served = exchange(c.shuffle("tempus_edge", []), lambda r: reply)
        self.assertEqual(out.what, "reply")
        verifier().check_descriptor(out.fields["entries"][0][1])
        with self.assertRaisesRegex(c.Refused, "does not verify"):
            verifier().check_descriptor(out.fields["entries"][1][1])

    def test_handshake_refusals(self):
        # (the dialer's switches or another key dialed) -> what each side sees. Nothing of these reaches admission.
        for name, dial, key, l_reason in (
                ("another prologue", c.other_prologue(), None, "a sealed message did not open"),
                ("the tempus/1 name with one more byte", c.other_prologue(b"tempus/2 "), None, "a sealed message did not open"),
                ("bytes that are no message 1", c.raw_handshake(b"hello" * 8), None, "a handshake message is too short"),
                ("a message 1 of the right size, all zeros", c.raw_handshake(bytes(10000)), None, "a sealed message did not open"),
                ("the listener's address dialed with another peer's key", {}, THIRD.pub, "a sealed message did not open"),
                ("a first sealed message with one bit changed", c.tampered_session(), None, "a sealed message did not open")):
            asked = []
            out, served = exchange(dial=dial, key=key, handler=lambda r: asked.append(r) or c.done())
            self.assertEqual((served.what, served.stage, served.reason), ("handshake_failed", "handshake", l_reason),
                             name + ": " + served.line())
            self.assertNotEqual(out.what, "reply", name + ": " + out.line())
            self.assertIsNone(served.advert, name)
            self.assertEqual(asked, [], name)
        # a listener with another prologue: the dialer cannot read message 2
        out, served = exchange(listen={"prologue": b"tempus/1"})
        self.assertEqual((out.what, out.stage), ("handshake_failed", "handshake"), out.line())
        # a key that is not an ML-KEM-1024 key at all is refused before a byte is sent
        out = c.dial("127.0.0.1:1", b"k" * 1567, DIALER, verifier(), c.tick("tempus_edge"), timeout=1.0)
        self.assertIn(out.what, ("unreachable", "handshake_failed"), out.line())

    def test_unreachable(self):
        import socket
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()                                   # nothing listens there now
        out = c.dial("127.0.0.1:%d" % port, LISTENER.pub, DIALER, verifier(), c.tick("tempus_edge"), timeout=2.0)
        self.assertEqual(out.line(), "unreachable at=handshake")

    def test_command_line(self):
        import contextlib
        import io
        import tempfile
        with tempfile.TemporaryDirectory() as tmp, \
                c.Listener(LISTENER, verifier(), lambda r: c.sample_reply("tempus_edge", [THIRD.entry(3)])) as lis:
            name = LISTENER.write_pub(tmp, "listener")
            common = ["bees_tempus_client.py", "dial", lis.address, "--key", "@" + os.path.join(tmp, name), "--seed",
                      DIALER.seed.hex(), "--addr", ADVERTISED, "--producer-pub", PRODUCER_PUB.hex(), "--kid", "k1",
                      "--now", str(NOW), "--skew", str(SKEW)]
            lines = []
            for more in (["--token", DIALER.token.hex(), "sample", "tempus_edge", "2"],
                         ["--test-token", "tempus_edge:1000:2000", "sample", "tempus_edge", "2"],
                         ["--test-token", "tempus_edge:1000:1400", "tick", "tempus_edge"]):
                text = io.StringIO()
                with contextlib.redirect_stdout(text):
                    self.assertEqual(c.main(common + more), 0)
                lines.append(text.getvalue())
            lis.outcomes(3)
        peer = "peer=%s typ=tempus_sentinel" % LISTENER.peer_id[:8].hex()
        reply = "reply sample_reply entries=[3:%s] store=tempus_edge %s\n" % (THIRD.peer_id[:8].hex(), peer)
        self.assertEqual(lines, [reply, reply, "closed at=reply %s\n" % peer])


if __name__ == "__main__":
    unittest.main()
