#!/usr/bin/env python3
"""Tests of the Python TEMPUS extension's node parts, against what the Silica library was shown to do.

    python3 example_tempus_clients/python/test_bees_tempus_node.py      (from the BEES root directory)

  the stores      bees_tempus_view.py and bees_tempus_store.py take the place of the two independent models
                  (tools/bees_tempus_view_model.py, tools/bees_tempus_store_model.py) in the tools' own tests, which
                  compute every line of trials/t0_tempus_view and trials/t1_tempus_store again and compare it with
                  those trials' recorded outputs. So the extension's stores are compared, line for line, with what
                  the Silica view and store printed.
  the clock       every line of trials/t0_tempus_clock's recorded output is computed again with clock_back and
                  clock_turn of bees_tempus_node.py from the readings the line itself names.
  admission       every case of trials/t4_tempus_admission (tools/bees_tempus_fixtures.py) gets the verdict and the
                  reason text the Silica node printed; the order of an advert's checks; the tempus whitelist rule.
  configuration   the refusals of tools/test_bees_tempus_conf.py, with the same words, and the boot refusals of
                  trials/c4_tempus_boot.
  the codec       what the extension must refuse; the node's structure check.
  replies         a reply must be the reply of its request, and its entries must verify.
  a node          in this process, with a clock, timers and a random source the test steps by hand.

The keys and tokens are TEST ONLY (bees_tempus_testing.py): identity keys and the producer's key from fixed seeds,
written to a temporary directory as the files a configuration names.
"""
import glob
import os
import random
import shutil
import sys
import tempfile
import time
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(HERE, "lib"))      # the extension
sys.path.insert(0, os.path.join(HERE, "testing"))  # TEST ONLY: its test support
sys.path.insert(0, os.path.join(ROOT, "tools"))
import bees_tempus_admission as adm  # noqa: E402
import bees_tempus_codec as codec  # noqa: E402
import bees_tempus_config as config  # noqa: E402
import bees_tempus_node as node  # noqa: E402
import bees_tempus_peer as peer  # noqa: E402
import bees_tempus_store as store  # noqa: E402
import bees_tempus_testing as t  # noqa: E402
import bees_tempus_view as view  # noqa: E402

# TEST ONLY identities by name: the first byte of each one's seed (bees_tempus_testing.seed_of). setUpModule writes each
# one's key file (NAME-key.pem) into KEYS, and the whitelist's public key files into WHITELIST.
# The whitelisted two (sentinel, bridge) have seeds no test's caller uses: the whitelist names KEYS, so a caller made
# from a whitelisted seed would BE that sentinel or bridge.
SEEDS = {"node": 32, "other": 64, "sentinel": 208, "bridge": 224, "x1": 176, "x2": 192}
KEYS = None


def pub_of(name):
    return t.Identity(t.seed_of(SEEDS[name]), b"").pub


def keyfile(name):
    return os.path.join(KEYS, name + "-key.pem")


A = codec.Atom


def golden_lines(leaf, pattern):
    paths = sorted(glob.glob(os.path.join(ROOT, "trials", leaf, pattern)))
    out = []
    for p in paths:
        with open(p) as f:
            out.append((p, [ln.rstrip("\n") for ln in f if ln.strip()]))
    return out


# ---------------------------------------------------------------- the stores
def tools_tests_with_the_extension():
    """the tools' own view and store tests, with the extension's modules in the place of the two models"""
    saved = dict((k, sys.modules.get(k)) for k in ("bees_tempus_view_model", "bees_tempus_store_model",
                                                   "test_bees_tempus_view", "test_bees_tempus_store"))
    for k in saved:
        sys.modules.pop(k, None)
    sys.modules["bees_tempus_view_model"] = view
    fake = types.ModuleType("bees_tempus_store_model")
    fake.Store = store.Store
    sys.modules["bees_tempus_store_model"] = fake
    try:
        import test_bees_tempus_store as ts
        import test_bees_tempus_view as tv
        assert tv.m is view and ts.view is view and ts.Store is store.Store
        suite = unittest.TestSuite()
        suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(tv))
        suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(ts))
        return suite
    finally:
        for k, v in saved.items():
            sys.modules.pop(k, None)
            if v is not None:
                sys.modules[k] = v


def random_entries(rng, names, most):
    picked = rng.sample(names, rng.randint(0, min(most, len(names))))
    return [(n, "d-" + n, rng.randint(0, 40)) for n in picked]


def view_rules_against_the_model(case):
    """the same random inputs to the extension's view rules and to the independent model of tools/"""
    import bees_tempus_view_model as model
    rng = random.Random(7)
    names = ["p%02d" % i for i in range(12)]
    for _ in range(400):
        mine, other = random_entries(rng, names, 8), random_entries(rng, names, 6)
        draws = [rng.randint(0, 1000) for _ in range(9)]
        cap, count = rng.randint(1, 8), rng.randint(1, 5)
        case.assertEqual(view.age_all(mine), model.age_all(mine))
        case.assertEqual(view.merge(mine, other, "p00", cap), model.merge(mine, other, "p00", cap))
        case.assertEqual(view.prefer_sent(other, mine), model.prefer_sent(other, mine))
        case.assertEqual(view.backfill(mine, other, cap), model.backfill(mine, other, cap))
        case.assertEqual(view.sample(mine, count, draws), model.sample(mine, count, draws))
        case.assertEqual(view.reply_select(mine, count, "p01", draws), model.reply_select(mine, count, "p01", draws))
        if mine:
            case.assertEqual(view.select(mine, count, draws), model.select(mine, count, draws))


def store_steps_against_the_model(case):
    """the same 600 random steps to the extension's Store and to the independent model of tools/, for a store of the
    node's own type and for one that is not: the same answer and the same view after every step"""
    import bees_tempus_store_model as store_model
    import bees_tempus_view_model as view_model
    rng = random.Random(11)
    names = ["p%02d" % i for i in range(10)]
    for own in (True, False):
        mine = store.Store("me", "d-me", own, 5, 3)
        model = store_model.Store("me", "d-me", own, 5, 3)
        for step in range(600):
            draws = [rng.randint(0, 1000) for _ in range(5)]
            what = rng.choice(("tick", "tick", "reply", "failed", "request", "sample", "insert", "drop"))
            if what == "tick":
                mine.tick_draws, model.tick_draws = list(draws), list(draws)
                case.assertEqual(mine.tick(), model.tick())
            elif what == "reply":
                received = random_entries(rng, names + ["me"], 4)
                mine.reply(received)
                model.reply(received)
            elif what == "failed":
                mine.failed()
                model.failed()
            elif what == "request":
                received = random_entries(rng, names + ["me"], 4)
                mine.reply_draws, model.reply_draws = list(draws), list(draws)
                case.assertEqual(mine.request("p03", received), model.request("p03", received))
            elif what == "sample":
                n = rng.randint(1, 5)
                mine.reply_draws, model.reply_draws = list(draws), list(draws)
                case.assertEqual(mine.sample(n), model.sample(n))
            elif what == "insert":
                for x in random_entries(rng, names, 1):
                    mine.insert(x)
                    model.insert(x)
            else:
                name = rng.choice(names)
                mine.drop(name)
                model.drop(name)
            case.assertEqual(mine.view, model.view, "step %d, %s" % (step, what))
            case.assertTrue(view_model.valid(mine.view, "me", 5))


class Stores(unittest.TestCase):
    def test_the_silica_goldens_of_t0_and_t1(self):
        # Beside the goldens: the extension's rules against the two independent models, on random inputs. These two
        # comparisons are made inside this test, and not as tests of their own, because the trial
        # trials/c7_tempus_node_python records one line for each test of this file.
        view_rules_against_the_model(self)
        store_steps_against_the_model(self)
        suite = tools_tests_with_the_extension()
        self.assertGreaterEqual(suite.countTestCases(), 12)
        result = unittest.TestResult()
        suite.run(result)
        self.assertEqual((result.failures, result.errors), ([], []))
        self.assertEqual(result.testsRun - len(result.skipped), suite.countTestCases() - len(result.skipped))
        self.assertTrue(golden_lines("t0_tempus_view", "view.*.scout") and golden_lines("t1_tempus_store", "steps.*.scout"))

    def test_a_missing_or_negative_draw_counts_as_zero(self):
        v = [("a", "", 5), ("b", "", 5), ("c", "", 1)]
        self.assertEqual(view.select(v, 3, [])[1][0], "a")
        self.assertEqual(view.select(v, 3, [-4])[1][0], "a")
        self.assertEqual(view.select(v, 3, [1])[1][0], "b")


# ---------------------------------------------------------------- the clock
BACK = {"follow": 1, "hold": 2, "stop": 3}
ACT = {0: "not earlier", 1: "earlier, followed", 2: "earlier, held", 3: "earlier, the node stops"}
STATE = {0: "no reading yet", 3: "no reading yet, application told", 1: "good", 2: "paused, waits for the clock",
         6: "goes on with its last reading", 5: "holds its time", 4: "stopped"}
SAY = {0: "nothing", 1: "first reading: one line, listen", 2: "no time at start: one line, application told",
       3: "no time, pause: one line, application told", 4: "no time, continue: one line, application told",
       6: "step back followed: one line", 7: "step back, hold begins: one line", 8: "the held time is reached: one line",
       9: "step back above the limit: one line, application told, stop"}


def accepts(state):
    if state in (0, 3):
        return "does not listen yet"
    closes = node.clock_closes(state)
    if closes:
        return "closes accepted connections (role %d, %s)" % ({"clock_refused": 4, "clock_stopped": 5}[closes], closes)
    return "accepts"


def clock_lines(golden):
    """every line of the t0_tempus_clock golden, computed again from the readings each line names"""
    out, mode, now, state = [], None, 0, 0
    for ln in golden:
        if ln.startswith("part ") or ln.startswith("exit="):
            out.append(ln)
        elif ln.startswith("clock_back "):
            words = ln.replace(",", "").split()
            mode = (words[1], int(words[3]) if words[2] == "limit" else 0, words[-1])
            now, state = 0, 0
            out.append(ln)
        elif ln.startswith("  reading "):
            said = ln[len("  reading "):].split(" -> ")[0]
            n = None if said == "no time" else int(said)
            now, state, say, again = node.clock_turn(state, now, n, mode[0], mode[1], mode[2])
            out.append("  reading %s -> time %d; %s; %s; %s; does: %s%s" % (
                said, now, STATE[state], "ticks" if node.clock_ticks(state) else "no ticks", accepts(state),
                "read again: one line; then " if again else "", SAY[say]))
        else:
            head, rest = ln.split(": time ")
            words = head.split()
            last, n = int(rest.split(",")[0]), int(rest.split("reading ")[1].split(" ")[0])
            got, act = node.clock_back(last, n, words[0], int(words[2]) if len(words) == 3 else 0)
            out.append("%s: time %d, reading %d -> time %d, %s" % (head, last, n, got, ACT[act]))
    return out


class Clock(unittest.TestCase):
    def test_every_line_of_the_silica_golden(self):
        goldens = golden_lines("t0_tempus_clock", "clock.*.scout")
        self.assertTrue(goldens)
        for path, lines in goldens:
            self.assertGreater(len(lines), 60, path)
            self.assertEqual(clock_lines(lines), lines, path)

    def test_the_system_clock_is_whole_seconds_and_present(self):
        now = node.SystemClock().read()
        self.assertIsInstance(now, int)
        self.assertLess(abs(now - time.time()), 2)


# ---------------------------------------------------------------- admission
class Admission(unittest.TestCase):
    def setUp(self):
        import bees_tempus_fixtures as fx
        self.fx = fx
        self.v = adm.Verifier(fx.PRODUCER_PUB, fx.KID, fx.NOW, fx.SKEW, [])

    def verdict(self, case):
        fx = self.fx
        try:
            d = codec.descriptor(case["id"], case["pub"], fx.ADDR, case["token"])
            self.v.check_entry(d, {v: k for k, v in fx.STORE.items()}[case["want"]])
        except codec.Refused as why:
            return str(why)
        return ""

    def test_every_case_of_t4_with_the_silica_reason(self):
        cases = self.fx.cases()
        self.assertGreaterEqual(len(cases), 18)
        for case in cases:
            self.assertEqual(self.verdict(case), case["expect"], case["name"])
        # and the recorded output of the Silica trial says the same, line for line (the tokens of a run are other
        # bytes than these: an ML-DSA signature is new every time; the verdicts are what is compared)
        goldens = golden_lines("t4_tempus_admission", "dangerous_admit.*.scout")
        self.assertTrue(goldens)
        for path, lines in goldens:
            by = dict(ln.split(": ", 1) for ln in lines if ": " in ln)
            for case in cases:
                got = self.verdict(case)
                self.assertEqual(by[case["name"]], "admitted" if got == "" else "refused: " + got, path)

    def advert(self, typ="tempus_edge", **kw):
        return t.fixture_identity(64, typ, 1000, 2000, addr="127.0.0.1:1", **kw)

    def refusal(self, v, d, peer_key):
        with self.assertRaises(codec.Refused) as e:
            v.check_advert(d, peer_key)
        return e.exception.event, str(e.exception)

    def test_the_order_of_an_adverts_checks(self):
        v = adm.Verifier(self.fx.PRODUCER_PUB, "k1", 1500, 10, [])
        good = self.advert()
        self.assertEqual(v.check_advert(good.descriptor(), good.pub)[0]["typ"], "tempus_edge")
        other = pub_of("x1")
        # the binding is judged before anything of the token: an expired token under another kid, by a key that is
        # not the producer's, presented on a session with another key, is a binding refusal
        worst = self.advert(kid="k0", producer=t.fixture_key(96)).descriptor()
        self.assertEqual(self.refusal(v, worst, other),
                         ("binding_refused", "the advert's pub is not the key of the handshake"))
        # then the kid, before the time
        old = t.fixture_identity(64, "tempus_edge", 1000, 1400, addr="127.0.0.1:1", kid="k0", producer=t.fixture_key(96))
        self.assertEqual(self.refusal(v, old.descriptor(), old.pub), ("key_rotated", "key_rotated"))
        # then the time, before sub
        late = t.fixture_identity(64, "tempus_edge", 1000, 1400, addr="127.0.0.1:1", sub=other)
        self.assertEqual(self.refusal(v, late.descriptor(), late.pub), ("admission_refused", "the token has expired"))
        sub = self.advert(sub=other)
        self.assertEqual(self.refusal(v, sub.descriptor(), sub.pub), ("admission_refused", "sub is not the peer's key"))
        # then the whitelist, before the two key operations
        forged = self.advert("tempus_sentinel", producer=t.fixture_key(96))
        self.assertEqual(self.refusal(v, forged.descriptor(), forged.pub)[0], "whitelist_reject")
        d = dict(good.descriptor())
        d[A("id")] = bytes(64)
        self.assertEqual(self.refusal(v, d, good.pub), ("admission_refused", "id is not the SHA-512 of pub"))
        forged = self.advert(producer=t.fixture_key(96))
        self.assertEqual(self.refusal(v, forged.descriptor(), forged.pub), ("admission_refused", "the signature does not verify"))

    def test_the_tempus_whitelist_rule_both_ways(self):
        # the whitelist holds peer ids; the peer's id is the SHA-512 of the key of the handshake
        me = self.advert()
        listed = adm.Verifier(self.fx.PRODUCER_PUB, "k1", 1500, 10, [b"x" * 64, me.peer_id])
        unlisted = adm.Verifier(self.fx.PRODUCER_PUB, "k1", 1500, 10, [b"x" * 64])
        edge, sentinel, bridge = self.advert(), self.advert("tempus_sentinel"), self.advert("tempus_bridge")
        self.assertEqual(unlisted.check_advert(edge.descriptor(), edge.pub)[1], -1)
        self.assertEqual(listed.check_advert(sentinel.descriptor(), sentinel.pub)[1], 1)
        self.assertEqual(listed.check_advert(bridge.descriptor(), bridge.pub)[1], 1)
        self.assertEqual(self.refusal(unlisted, sentinel.descriptor(), sentinel.pub), (
            "whitelist_reject", "a tempus_bridge or tempus_sentinel token with a peer id that is not in the tempus whitelist"))
        self.assertEqual(self.refusal(listed, edge.descriptor(), edge.pub), (
            "whitelist_reject", "a peer id of the tempus whitelist with a token whose typ is not tempus_bridge or tempus_sentinel"))
        # an empty whitelist accepts no bridge and no sentinel
        none = adm.Verifier(self.fx.PRODUCER_PUB, "k1", 1500, 10, [])
        self.assertEqual(self.refusal(none, sentinel.descriptor(), sentinel.pub)[0], "whitelist_reject")

    def test_a_whitelist_entry_names_a_key(self):
        # one key, one peer id: there is no certificate whose reissue would be another entry
        self.assertEqual(self.advert().peer_id, codec.peer_id(pub_of("other")))
        self.assertEqual(len(self.advert().peer_id), 64)


# ---------------------------------------------------------------- configuration
def values(**kw):
    v = {"role": "edge", "listen_address": "127.0.0.1", "port": 24300,
         "sentinels": [("127.0.0.1", 24310, "sentinel.pub")],
         "edge": {"capacity": 4, "shuffle_length": 3, "tick_ms": 1000},
         "bridge": {"capacity": 4, "shuffle_length": 2, "tick_ms": 1000},
         "sentinel": {"capacity": 4, "shuffle_length": 2, "tick_ms": 1000},
         "producer_key": ("k1", t.producer_pub()),
         "identity_keyfile": keyfile("other"),
         "whitelist_key_dir": WHITELIST,
         "shuffle_timeout_ms": 2000, "inflight_max": 4, "clock_skew_ms": 10000,
         "clock_back": "follow", "clock_fail": "pause", "clock_read_ms": 1000,
         "join_retry_initial_ms": 200, "join_retry_max_ms": 800}
    for k, val in kw.items():
        if val is None:
            v.pop(k, None)
        else:
            v[k] = val
    return v


WHITELIST = None


def setUpModule():
    global WHITELIST, KEYS
    KEYS = tempfile.mkdtemp(prefix="bees_tempus_keys_")
    WHITELIST = os.path.join(KEYS, "whitelist")
    os.mkdir(WHITELIST)
    for name, first in SEEDS.items():
        os.rename(t.Identity(t.seed_of(first), b"").write_pem(KEYS), keyfile(name))
    for name in ("sentinel", "bridge"):
        t.Identity(t.seed_of(SEEDS[name]), b"").write_pub(WHITELIST, name)
    with open(os.path.join(KEYS, "producer.pub"), "w") as f:
        f.write(t.producer_pub().hex() + "\n")


def tearDownModule():
    shutil.rmtree(KEYS)


class Configuration(unittest.TestCase):
    def refused(self, part, **kw):
        with self.assertRaises(config.ConfigRefused) as e:
            config.node_config(values(**kw))
        self.assertIn(part, str(e.exception))

    def edge(self, **kw):
        z = {"capacity": 4, "shuffle_length": 3, "tick_ms": 1000}
        z.update(kw)
        return z

    def test_a_good_configuration(self):
        c = config.node_config(values())
        self.assertEqual((c.role, c.typ, c.port, c.clock_skew_s), ("edge", "tempus_edge", 24300, 10))
        self.assertEqual(c.stores["tempus_edge"], {"capacity": 4, "shuffle_length": 3, "tick_ms": 1000})
        self.assertEqual(c.sentinels, [("127.0.0.1:24310", "sentinel.pub", pub_of("sentinel"))])
        self.assertEqual(c.whitelist_names, ["bridge.pub", "sentinel.pub"])
        self.assertEqual(c.whitelist, [codec.peer_id(pub_of("bridge")), codec.peer_id(pub_of("sentinel"))])
        self.assertEqual(c.producer_pub, t.producer_pub())
        # the producer's key may be given as the file the Silica node's configuration names
        self.assertEqual(config.node_config(values(producer_key=("k1", os.path.join(KEYS, "producer.pub")))).producer_pub,
                         t.producer_pub())
        self.assertIsNone(c.clock_back_limit_s)

    def test_the_refusals_of_the_silica_configuration_in_the_same_words(self):
        # tools/test_bees_tempus_conf.py: test_bounds, test_sentinels, test_section_and_mode_agree
        self.refused("257 is above 256", edge=self.edge(capacity=257))
        self.refused("above the capacity 4", edge=self.edge(shuffle_length=5))
        self.refused("2592 bytes", producer_key=("k1", keyfile("other")))
        self.refused("2592 bytes", producer_key=("k1", bytes(2591)))
        self.refused("below join_retry_initial_ms", join_retry_max_ms=150)
        self.refused("required unless the node is the first sentinel", sentinels=None)
        self.assertEqual(config.node_config(values(role="sentinel", sentinels=None)).sentinels, [])
        self.refused("bridge needs mode tempus-trust", role="bridge")
        # test_control_test_only_is_no_key_any_more
        for value in (True, False):
            self.refused("tempus.control_test_only: no such key any more", control_test_only=value)
        # test_clock_choices_have_no_default, _closed_sets, _limit_only_under_stop, _read_bounds
        self.refused("tempus.clock_back: required (no default)", clock_back=None)
        self.refused("tempus.clock_fail: required (no default)", clock_fail=None)
        self.refused("tempus.clock_read_ms: required (no default)", clock_read_ms=None)
        self.refused("tempus.clock_back_limit_s: required when clock_back is stop", clock_back="stop")
        self.refused("expected one of follow, hold, stop", clock_back="ignore")
        self.refused("expected one of follow, hold, stop", clock_back=1)
        self.refused("expected one of continue, pause", clock_fail="stop")
        self.refused("expected one of continue, pause", clock_fail=True)
        for back in ("follow", "hold"):
            self.refused("remove clock_back_limit_s", clock_back=back, clock_back_limit_s=30)
        for limit in (0, 86400):
            self.assertEqual(config.node_config(values(clock_back="stop", clock_back_limit_s=limit)).clock_back_limit_s, limit)
        for limit in (-1, 86401, "none"):
            self.refused("clock_back_limit_s", clock_back="stop", clock_back_limit_s=limit)
        for ms in (100, 60000):
            self.assertEqual(config.node_config(values(clock_read_ms=ms)).clock_read_ms, ms)
        self.refused("clock_read_ms", clock_read_ms=99)
        self.refused("clock_read_ms", clock_read_ms=60001)

    def test_every_required_key_and_every_bound(self):
        for key in config.REQUIRED:
            self.refused("tempus.%s: required (no default)" % key, **{key: None})
        for name, lo, hi in config.INTS:
            if name == "join_retry_max_ms":
                continue
            self.refused("%d is below %d" % (lo - 1, lo), **{name: lo - 1})
            self.refused("%d is above %d" % (hi + 1, hi), **{name: hi + 1})
            self.refused("expected an integer", **{name: "7"})
        for name, lo, hi in config.STORE:
            self.refused("is below %d" % lo, edge=self.edge(**{name: lo - 1}))
            self.refused("is above %d" % hi, bridge=self.edge(**{name: hi + 1}))
        self.refused("tempus.sentinel.tick_ms: required (no default)", sentinel={"capacity": 4, "shuffle_length": 2})
        self.refused("unknown key", colour="blue")
        self.refused("the kid is not 1 to 64 bytes", producer_key=("", t.producer_pub()))
        self.refused("names no public key file of the tempus whitelist", sentinels=[("127.0.0.1", 1, "nobody.pub")])
        self.refused("1 to 16", sentinels=[])
        self.refused("is not an IPv4 literal", sentinels=[("sentinel.example", 1, "sentinel.pub")])
        self.refused("not read by the Python extension", whitelist_file="whitelist.config")
        self.refused("tempus.term_depth_max: required when the node serves calls", edge_spec="any")

    def test_who_may_be_called_and_the_nesting_limit(self):
        # tools/test_bees_tempus_conf.py: the rulings of 2026-11-30 (OQ-26, NQ-26 to NQ-28), with the same words
        c = config.node_config(values())
        self.assertEqual((c.term_depth_max, c.depth), (None, 6))
        self.assertTrue(c.edge_spec.is_none and c.bridge_spec.is_none and c.sentinel_spec.is_none)
        for n in (1, 6, 128):
            self.assertEqual(config.node_config(values(term_depth_max=n)).depth, n)
        self.refused("tempus.term_depth_max: 0 is below 1 (bounds 1 to 128; never clamped)", term_depth_max=0)
        self.refused("tempus.term_depth_max: 129 is above 128 (bounds 1 to 128; never clamped)", term_depth_max=129)
        self.refused("tempus.term_depth_max: expected an integer", term_depth_max="deep")
        self.refused("tempus.term_depth_max: required when the node serves calls (edge_spec, bridge_spec or "
                     "sentinel_spec is not none; no default)", edge_spec=[("demo", "any")])
        c = config.node_config(values(edge_spec=[("demo", "any")], term_depth_max=12))
        self.assertEqual(c.depth, 12)
        self.assertTrue(c.spec("tempus_edge").permits("demo", "anything", 3))
        self.assertFalse(c.spec("tempus_edge").permits("other", "f", 0))
        self.assertFalse(c.spec("tempus_bridge").permits("demo", "f", 0))
        for k in ("bridge_spec", "sentinel_spec"):
            self.refused("tempus.%s: on a tempus node (role edge) only none: a bridge or a sentinel calls nothing on a "
                         "tempus node (ruling NQ-26)" % k, term_depth_max=12, **{k: "any"})
        for k in ("edge_spec", "bridge_spec", "sentinel_spec"):
            self.refused("tempus.%s: on a sentinel only none: a sentinel serves no call (ruling NQ-27)" % k,
                         role="sentinel", sentinels=None, term_depth_max=12, **{k: "any"})
        # the forms of tools/bees_conf.py's parse_spec, and its refusals
        spec = config.node_config(values(edge_spec={"demo": [("add", 2)], "calc": "all"}, term_depth_max=6)).edge_spec
        self.assertEqual([spec.permits(*x) for x in (("demo", "add", 2), ("demo", "add", 1), ("calc", "x", 0))],
                         [True, False, True])
        self.assertTrue(config.node_config(values(edge_spec="any", term_depth_max=6)).edge_spec.permits("m", "f", 0))
        self.refused("module demo named twice", edge_spec=[("demo", "any"), ("demo", "all")], term_depth_max=6)
        self.refused("a function entry is {Fun, Arity} with 0 =< Arity =< 255", edge_spec={"demo": [("add", 256)]},
                     term_depth_max=6)
        self.refused("a module's value is any, all or a list of {Fun, Arity}", edge_spec={"demo": "some"}, term_depth_max=6)
        self.refused("a spec entry is {Module, any} or {Module, [{Fun, Arity}]}", edge_spec=["demo"], term_depth_max=6)
        self.refused("a spec map's keys are module atoms", edge_spec={1: "any"}, term_depth_max=6)
        self.refused("a spec is none, any, a list", edge_spec="all", term_depth_max=6)

    def test_the_serve_boot_refusals(self):
        def limits(**kw):
            v = dict(score_limit=3, table_size=8, rate=100, rate_interval_ms=60000, inflight_per_peer=4,
                     inflight_total=8, call_timeout_ms=5000)
            v.update(kw)
            return node.ServeLimits(**v)
        self.assertEqual(limits().refusal(), "")
        for kw, why in ((dict(score_limit=-1), "score_limit is below 0"), (dict(table_size=4097), "table_size is not 1 to 4096"),
                        (dict(rate=0), "rate is not 1 to 1000000"), (dict(rate_interval_ms=3600001), "rate_interval_ms is not 1 to 3600000"),
                        (dict(inflight_per_peer=65), "inflight_per_peer is not 1 to 64"),
                        (dict(inflight_total=0), "inflight_total is not 1 to 64"),
                        (dict(call_timeout_ms=0), "call_timeout_ms is not 1 to 3600000")):
            self.assertEqual(limits(**kw).refusal(), why)
        pub = pub_of("other")
        tok = t.make_token(t.fixture_key(0), "k1", pub, "tempus_edge", 1000, 2000)
        for kw, lim, why in (({}, limits(table_size=0), "table_size is not 1 to 4096"),
                             (dict(role="sentinel", sentinels=None), limits(), "the TEMPUS identity's type is not edge")):
            lines = []
            with self.assertRaises(node.ServeRefused) as e:
                node.Node(config.node_config(values(**kw)), token=tok, address="127.0.0.1:24300", on_event=lambda e: None,
                          log=lines.append, serving=node.Serving([], lim))
            self.assertEqual((str(e.exception), lines), (why, ["serve: boot refused: " + why]))
            self.assertIsInstance(e.exception, node.BootRefused)

    def boot(self, token, **kw):
        lines = []
        with self.assertRaises(node.BootRefused) as e:
            node.Node(config.node_config(values(**kw)), token=token, address="127.0.0.1:24300", on_event=lambda e: None,
                      log=lines.append)
        self.assertEqual(lines, ["tempus: boot refused: " + str(e.exception)])
        return str(e.exception)

    def test_the_boot_refusals_of_c4(self):
        golden = [ln for _p, lines in golden_lines("c4_tempus_boot", "boot.*.macos_applesilicon.scout") for ln in lines]
        pub = pub_of("other")
        tok = lambda **kw: t.make_token(t.fixture_key(0), "k1", kw.get("sub", pub), kw.get("typ", "tempus_edge"), 1000, 2000)  # noqa: E731
        # the node's token: the same words as the Silica node's boot check
        why = self.boot(tok(typ="tempus_sentinel"))
        self.assertEqual(why, "the node's token is for another peer type than the node's")
        self.assertIn("tempus: boot refused: " + why, golden)
        self.assertEqual(self.boot(tok(sub=pub_of("x1"))), "the node's token names another key")
        self.assertTrue(self.boot(tok()[:-1]).startswith("the node's token does not read: "))
        # the other cases of c4 are values of the configuration here, refused before any node exists
        self.assertIn("tempus: boot refused: tempus_edge: capacity is not 1 to 256", golden)
        self.refused("tempus.edge.capacity", edge=self.edge(capacity=0))
        self.assertIn("tempus: boot refused: tempus_edge: shuffle_length is not 1 to 64 and at most the capacity", golden)
        self.refused("tempus.edge.shuffle_length", edge=self.edge(shuffle_length=5))
        self.assertIn("tempus: boot refused: the producer key is not a kid of 1 to 64 bytes and a 2592-byte key", golden)
        self.refused("tempus.producer_key", producer_key=("k1", b"short"))
        self.assertIn("tempus: boot refused: clock_back is not follow (1), hold (2) or stop (3)", golden)
        self.refused("tempus.clock_back", clock_back="4")
        # an identity key file that is not an ML-KEM-1024 key, and one that is not there
        self.assertIn("could not be loaded", self.boot(tok(), identity_keyfile=os.path.join(KEYS, "producer.pub")))
        self.assertIn("could not be loaded", self.boot(tok(), identity_keyfile=os.path.join(KEYS, "nobody-key.pem")))


# ---------------------------------------------------------------- the codec
class Codec(unittest.TestCase):
    def test_an_atom_that_is_not_utf8_is_refused_not_raised(self):
        for body in (b"\x83\x74\x00\x00\x00\x01\x77\x01\xff\x61\x01", b"\x83\x74\x00\x00\x00\x01\x76\x00\x02\xc3\x28\x61\x01",
                     b"\x83\x74\x00\x00\x00\x01\x77\x01t\x77\x02\xff\xfe"):
            with self.assertRaises(codec.Refused):
                codec.etf_decode(body)
            with self.assertRaises(codec.Refused):
                codec.read_body(body, 3)
            self.assertEqual(codec.read_any(body)[0], "undecoded")
            self.assertEqual(codec.structure_reason(body), "unknown_atom")

    def test_the_test_frames_are_frames_of_no_kind(self):
        for body in (t.tick("tempus_edge"), t.clock(1500), t.clock(1500, 100, 1600)):
            with self.assertRaisesRegex(codec.Refused, "unknown kind"):
                codec.read_body(body, 3)
            self.assertEqual(codec.structure_reason(body), "unknown_atom")
            self.assertEqual(codec.kind_of(body), "")
        self.assertNotIn("tick", codec.KINDS)
        self.assertNotIn("clock", codec.KINDS)
        for name in ("tick", "clock", "make_token", "token_payload", "fixture_key", "Misbehaviour"):
            for module in (codec, adm, peer, node, config, store, view):
                self.assertFalse(hasattr(module, name), "%s.%s" % (module.__name__, name))

    def test_no_extension_module_imports_the_test_support(self):
        # the seven modules, and the driver application, which is a program an application's author copies from
        for path in [m.__file__ for m in (codec, adm, peer, node, config, store, view)] + \
                [os.path.join(HERE, "driver", "tempus_peer.py")]:
            module = types.SimpleNamespace(__name__=os.path.basename(path))
            with open(path) as f:
                text = f.read()
            self.assertNotIn("import bees_tempus_testing", text, module.__name__)
            self.assertNotIn("from bees_tempus_testing", text, module.__name__)
            self.assertNotIn("bees_tempus_client", text.replace("test_bees_tempus_client", ""), module.__name__)

    def test_the_nodes_structure_check(self):
        good = codec.sample("tempus_edge", 2)
        self.assertEqual((codec.structure_reason(good), codec.kind_of(good)), ("", "sample"))
        self.assertEqual(codec.structure_reason(b""), "truncated")
        self.assertEqual(codec.structure_reason(b"\x82" + good[1:]), "bad_version")
        self.assertEqual(codec.structure_reason(good + b"\x00"), "trailing_bytes")
        self.assertEqual(codec.structure_reason(good[:-1]), "truncated")
        self.assertEqual(codec.structure_reason(b"\x83\x6c\x00\x00\x00\x00\x6a"), "bad_tag")
        twice = b"\x83\x74\x00\x00\x00\x02" + b"\x77\x01t\x77\x06sample" * 2
        self.assertEqual(codec.structure_reason(twice), "duplicate_field")
        deep = codec.etf_encode({A("t"): [[[[[[1]]]]]]})
        self.assertEqual(codec.structure_reason(deep), "too_deep")
        self.assertEqual(codec.structure_reason(b"\x83\x74\x00\x00\x00\x11"), "too_long")
        self.assertEqual(codec.kind_of(codec.call_frame("r", "erlang", "ok", [1])), "call")
        hello = codec.etf_encode({A("t"): A("hello")})
        self.assertEqual((codec.structure_reason(hello), codec.kind_of(hello)), ("", "hello"))
        # a call naming an atom the node does not hold is refused for that atom, before its kind is looked at
        self.assertEqual(codec.structure_reason(codec.call_frame("r", "lists", "reverse", [1])), "unknown_atom")
        # the atoms held are exactly those of the Silica node's two atom files, src/tempus/bees_tempus.atoms and
        # src/trust/bees_trust.atoms (asserted here, and not as a test of its own, because the trial
        # trials/c7_tempus_node_python records one line for each test of this file)
        held = set()
        for name in ("src/tempus/bees_tempus.atoms", "src/trust/bees_trust.atoms"):
            with open(os.path.join(ROOT, name)) as f:
                for ln in f:
                    held.update(ln.split("#")[0].split())
        self.assertEqual(set(codec.NODE_ATOMS), held)
        self.assertEqual(len(held), 66)


    def test_the_nesting_limit_of_trusts_frames(self):
        # bees_tempus_frame@kind_at and why_refused_at (ruling NQ-28): tempus/1 keeps 6; call, cast and result have
        # the node's term_depth_max, under the ceiling 128
        for d in (2, 6, 7, 100, 128):
            self.assertEqual(codec.kind_of(raw_call(d)), "call", d)
        self.assertEqual(codec.kind_of(raw_call(7, "cast")), "cast")
        self.assertEqual((codec.kind_of(raw_call(129)), codec.why_refused(raw_call(129))), ("", "too_deep"))
        self.assertEqual((codec.kind_at(raw_call(7), 6), codec.why_refused_at(raw_call(7), 6)), ("", "too_deep"))
        self.assertEqual((codec.kind_at(raw_call(12), 12), codec.kind_at(raw_call(13), 12)), ("call", ""))
        self.assertEqual(codec.why_refused_at(raw_call(13), 12), "too_deep")
        # a limit below 6 binds a call too
        self.assertEqual((codec.kind_at(raw_call(2), 2), codec.kind_at(raw_call(3), 2)), ("call", ""))
        self.assertEqual(codec.why_refused_at(raw_call(3), 2), "too_deep")
        # a tempus/1 frame nested deeper than 6 stays refused, whatever the limit
        sample7 = codec.etf_encode({A("t"): A("sample"), A("store"): A("tempus_edge"), A("n"): [[[[[[1]]]]]]})
        self.assertEqual(codec.structure_reason(sample7, depth_max=128), "")
        self.assertEqual((codec.kind_of(sample7), codec.why_refused(sample7)), ("", "too_deep"))
        self.assertEqual(codec.why_refused(codec.sample("tempus_edge", 2)), "unknown kind")
        # a result its own call brought back: within the limit only
        deep = 1
        for _ in range(48):
            deep = (deep,)
        res = codec.result_frame(b"1", deep)
        self.assertEqual((codec.kind_of(res), codec.kind_at(res, 6), codec.kind_at(res, 49)), ("result", "", "result"))
        self.assertEqual(codec.kind_at(res, 48), "")
        # the deeper walk's reason when both refuse: a pid at depth 9 is unsupported
        pid = bytes.fromhex("587703614062" + "000000010000000200000003")      # NEW_PID_EXT: node a@b, 12 bytes
        body = raw_call(9).replace(b"\x61\x01\x6a", pid + b"\x6a", 1)
        self.assertEqual(codec.why_refused(body), "unsupported")

    def test_trusts_request_check(self):
        # bees_trust_frame@parse_req's order and words: what a node that serves no call says of a malformed request
        def req(**over):
            m = {A("t"): A("call"), A("ver"): 1, A("req_id"): b"r1", A("m"): A("erlang"), A("f"): A("ok"), A("a"): 1,
                 A("args"): [1], A("opts"): {}}
            for k, v in over.items():
                if v is None:
                    m.pop(A(k))
                else:
                    m[A(k)] = v
            return codec.etf_encode(m)

        def words(body, dmax=6):
            try:
                return codec.parse_request(body, dmax).mfa
            except codec.Refused as why:
                return str(why)
        r = codec.parse_request(req(), 6)
        self.assertEqual((r.kind, r.req_id, r.m, r.f, r.a, r.mfa), ("call", b"r1", "erlang", "ok", 1, "erlang:ok/1"))
        self.assertEqual(codec.request_args(r), [1])
        self.assertEqual(codec.parse_request(req(t=A("cast"), args=[], a=0, opts=None), 6).mfa, "erlang:ok/0")
        for over, want in ((dict(t=A("result")), "t is not call or cast, or ver is not 1"),
                           (dict(ver=2), "t is not call or cast, or ver is not 1"),
                           (dict(ver=None), "t is not call or cast, or ver is not 1"),
                           (dict(req_id=None), "req_id missing or not 1 to 16 bytes"),
                           (dict(req_id=b"x" * 17), "req_id missing or not 1 to 16 bytes"),
                           (dict(req_id=A("ok")), "req_id missing or not 1 to 16 bytes"),
                           (dict(m=b"erlang"), "m or f is not an atom"),
                           (dict(f=None), "m or f is not an atom"),
                           (dict(a=256), "a is not an arity"),
                           (dict(a=None), "a is not an arity"),
                           (dict(a=2), "args is not a list of a elements"),
                           (dict(args=b"x"), "args is not a list of a elements"),
                           (dict(opts=1), "opts is not a map")):
            self.assertEqual(words(req(**over)), want, over)
        self.assertEqual(words(raw_call(7)), "too_deep")
        self.assertEqual(words(raw_call(7), 7), "erlang:ok/1")
        self.assertEqual(words(codec.call_frame("r", "lists", "reverse", [1])), "unknown_atom")
        held = codec.NODE_ATOMS | {"lists", "reverse"}
        self.assertEqual(codec.parse_request(codec.call_frame("r", "lists", "reverse", [1]), 6, held).mfa, "lists:reverse/1")


def raw_call(d, kind="call"):
    """TRUST's call frame for erlang:ok/1 whose one argument is 1-tuples nested so that the frame is nested d deep as the
    node's walk counts it (the frame's map 0, args 1, the integer at d): written by hand, past every writer's limit"""
    inner = b"\x61\x01"
    for _ in range(d - 2):
        inner = b"\x68\x01" + inner
    atom = lambda name: b"\x77" + bytes([len(name)]) + name  # noqa: E731
    pairs = [(b"a", b"\x61\x01"), (b"args", b"\x6c\x00\x00\x00\x01" + inner + b"\x6a"), (b"f", atom(b"ok")),
             (b"m", atom(b"erlang")), (b"opts", b"\x74\x00\x00\x00\x00"), (b"req_id", b"\x6d\x00\x00\x00\x01" + b"1"),
             (b"t", atom(kind.encode())), (b"ver", b"\x61\x01")]
    return b"\x83\x74\x00\x00\x00\x08" + b"".join(atom(k) + v for k, v in pairs)


# ---------------------------------------------------------------- replies
class DialToAKey(unittest.TestCase):
    """bees_tempus_peer.dial is given the key of the peer it means to reach: the request goes to the holder of that key
    or to no one (tempus/2: the handshake succeeds only with that holder)."""

    def identity(self, name):
        token = t.make_token(t.fixture_key(0), "k1", pub_of(name), "tempus_edge", 1000, 2000)
        return peer.Identity(keyfile(name), token, "127.0.0.1:24399")

    def test_dial_reaches_the_holder_of_the_key_or_nobody(self):
        v = adm.Verifier(t.producer_pub(), "k1", 1500, 10, [])
        requests = []

        def handler(rq):
            requests.append(rq)
            return codec.sample_reply("tempus_edge", [])
        me, listener = self.identity("other"), self.identity("node")
        with peer.Listener(listener, v, handler, host="127.0.0.1", port=0, timeout=5.0, shuffle_length=3) as lis:
            ask = codec.sample("tempus_edge", 1)
            right = peer.dial(lis.address, pub_of("node"), me, v, ask, timeout=5.0, shuffle_length=3)
            self.assertEqual(right.what, "reply", right.line())
            self.assertEqual(right.advert[A("id")], codec.peer_id(pub_of("node")))
            # the same address, another peer's key: no session, so no advert of this side and no request reach anyone
            wrong = peer.dial(lis.address, pub_of("x1"), me, v, ask, timeout=5.0, shuffle_length=3)
            self.assertEqual((wrong.what, wrong.stage), ("handshake_failed", "handshake"), wrong.line())
            self.assertIsNone(wrong.advert)
            short = peer.dial(lis.address, pub_of("node")[:1567], me, v, ask, timeout=5.0, shuffle_length=3)
            self.assertEqual((short.what, short.stage, short.reason), ("unreachable", "handshake", "the peer's key is not 1568 bytes"))
            heard = lis.outcomes(2)
            time.sleep(0.2)
        self.assertEqual(len(lis.outcomes()), 2)                                 # the short key never connected
        self.assertEqual(heard[0].what, "served")
        self.assertEqual((heard[1].what, heard[1].stage), ("handshake_failed", "handshake"), heard[1].line())
        self.assertEqual(len(requests), 1)                                       # the wrong dial sent no request


class Replies(unittest.TestCase):
    def setUp(self):
        self.v = adm.Verifier(t.producer_pub(), "k1", 1500, 10, [])
        self.x = t.fixture_identity(64, "tempus_edge", 1000, 2000, addr="127.0.0.1:1")
        self.y = t.fixture_identity(96, "tempus_edge", 1000, 2000, addr="127.0.0.1:2")
        self.z = t.fixture_identity(128, "tempus_edge", 1000, 2000, addr="127.0.0.1:3")

    def refused(self, part, request, reply, count=3):
        with self.assertRaises(codec.Refused) as e:
            peer.check_reply(self.v, request, reply, count)
        self.assertIn(part, str(e.exception))

    def test_a_reply_must_be_the_reply_of_its_request(self):
        x, y, z = self.x, self.y, self.z
        smp, shf = codec.sample("tempus_edge", 2), codec.shuffle("tempus_edge", [x.entry(0)])
        self.assertEqual(peer.check_reply(self.v, smp, codec.sample_reply("tempus_edge", [y.entry(1)]), 3)[0], "sample_reply")
        self.assertEqual(peer.check_reply(self.v, shf, codec.shuffle_reply("tempus_edge", [y.entry(1), z.entry(2)]), 3)[0], "shuffle_reply")
        self.refused("not the reply of the request", smp, codec.shuffle_reply("tempus_edge", []))
        self.refused("not the reply of the request", shf, codec.sample_reply("tempus_edge", []))
        self.refused("not the reply of the request", smp, codec.done())
        self.refused("another store", smp, codec.sample_reply("tempus_bridge", []))
        self.refused("more entries than were asked for", smp, codec.sample_reply("tempus_edge", [x.entry(0), y.entry(0), z.entry(0)]))
        self.refused("more entries than the shuffle length", shf, codec.shuffle_reply("tempus_edge", [x.entry(0), y.entry(0), z.entry(0)]), 2)
        result = lambda rid: codec.etf_encode({A("t"): A("result"), A("ver"): 1, A("req_id"): rid, A("value"): 5})  # noqa: E731
        call = codec.call_frame(b"r1", "m", "f", [1])
        self.assertEqual(peer.check_reply(self.v, call, result(b"r1"), 3)[1]["value"], 5)
        self.refused("another req_id", call, result(b"zz"))
        self.refused("no reply", codec.call_frame(b"r1", "m", "f", [1], kind="cast"), result(b"r1"))

    def test_every_entry_of_a_reply_is_verified(self):
        smp = codec.sample("tempus_edge", 3)
        forged = t.fixture_identity(96, "tempus_edge", 1000, 2000, addr="127.0.0.1:2", producer=t.fixture_key(96))
        self.refused("entry 1: the signature does not verify", smp, codec.sample_reply("tempus_edge", [self.x.entry(0), forged.entry(0)]))
        expired = t.fixture_identity(96, "tempus_edge", 1000, 1400, addr="127.0.0.1:2")
        self.refused("entry 0: the token has expired", smp, codec.sample_reply("tempus_edge", [expired.entry(0)]))
        bridge = t.fixture_identity(96, "tempus_bridge", 1000, 2000, addr="127.0.0.1:2")
        self.refused("entry 0: typ is not the store's type", smp, codec.sample_reply("tempus_edge", [bridge.entry(0)]))


# ---------------------------------------------------------------- a node, stepped by hand
class Stepped:
    def __init__(self, role, name, port, typ, sentinels=None, random=None, clock=1500, atoms=(), serving=None,
                 answer=None, advertise=None, **kw):
        self.lines, self.events = [], []
        self.answer = answer
        self.clock, self.timers = t.TestClock(clock), t.TestTimers()
        conf = config.node_config(values(role=role, port=port, sentinels=sentinels,
                                         identity_keyfile=keyfile(name),
                                         producer_key=("k1", t.producer_pub()), **kw))
        token = t.make_token(t.fixture_key(0), "k1", pub_of(name), typ, 1000, 2000)
        self.pub = pub_of(name)
        self.node = node.Node(conf, token=token, address=advertise or "127.0.0.1:%d" % port, on_event=self.told,
                              log=self.lines.append, clock=self.clock, timers=self.timers,
                              random=random or t.TestRandom(), atoms=atoms, serving=serving)

    def told(self, e):
        self.events.append(e)
        if e.name == "served" and self.answer is not None:
            self.answer(e.request)

    def wait(self, text, seconds=10.0):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            if any(text in ln for ln in list(self.lines)):
                return
            time.sleep(0.01)
        raise AssertionError("no line with %r in:\n%s" % (text, "\n".join(self.lines)))

    def settle(self):
        self.node.peers("tempus_edge")           # an answer from the node's thread: everything posted before is done


class ANode(unittest.TestCase):
    def setUp(self):
        self.nodes = []
        self.keys = {}          # port -> the public key of the node listening there (a connection is dialed to a key)

    def tearDown(self):
        for n in self.nodes:
            n.node.stop()

    def start(self, *a, **kw):
        n = Stepped(*a, **kw)
        self.nodes.append(n)
        self.keys[a[2]] = n.pub
        n.node.start()
        return n

    def port(self):
        import socket
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        p = s.getsockname()[1]
        s.close()
        return p

    def test_join_shuffle_and_what_the_stores_hold(self):
        ps, pa, pb = self.port(), self.port(), self.port()
        s = self.start("sentinel", "sentinel", ps, "tempus_sentinel")
        s.wait("join: no sentinel is configured")
        sent = [("127.0.0.1", ps, "sentinel.pub")]
        a = self.start("edge", "other", pa, "tempus_edge", sent)
        a.wait("join: done")
        # a tick that finds the view empty asks a sentinel again; the sentinel's answer names the asker itself (it
        # joined before), and an entry for the node itself never enters its view
        self.assertTrue(a.timers.fire("tick tempus_edge"))
        a.wait("tick tempus_edge: the view is empty")
        a.wait("join: the sentinel answered for tempus_edge d4")
        b = self.start("edge", "node", pb, "tempus_edge", sent)
        b.wait("join: done")
        ida, idb, ids = a.node.identity.peer_id, b.node.identity.peer_id, s.node.identity.peer_id
        # the sentinel holds both joiners; the second joiner was answered with the first and never with itself; each
        # joiner keeps the sentinel it joined through (ruling NQ-12)
        self.assertEqual([e[0] for e in s.node.peers("tempus_edge")], [idb, ida])
        self.assertEqual(a.node.peers("tempus_edge"), [])
        self.assertEqual([(e[0], e[2]) for e in b.node.peers("tempus_edge")], [(ida, 0)])
        self.assertEqual([(e[0], e[2]) for e in a.node.peers("tempus_sentinel")], [(ids, 0)])
        self.assertEqual(s.node.peers("tempus_sentinel"), [])
        # B's tick: the partner is A, the buffer B's own entry at age 0; A answers from its empty view and now holds B
        self.assertTrue(b.timers.fire("tick tempus_edge"))
        b.wait("tick tempus_edge: shuffle merged")
        self.assertEqual([(e[0], e[2]) for e in a.node.peers("tempus_edge")], [(idb, 0)])
        self.assertEqual(b.node.peers("tempus_edge"), [])
        # a store that is not of the node's own type: the partner that answered re-enters at age 0 (ruling NQ-15)
        self.assertTrue(s.timers.fire("tick tempus_edge"))
        s.wait("tick tempus_edge: shuffle merged")
        self.assertEqual(len(s.node.peers("tempus_edge")), 2)
        self.assertIn("view", [e.name for e in b.events])

    def test_no_draws_no_choice(self):
        p = self.port()
        s = self.start("sentinel", "sentinel", p, "tempus_sentinel", random=t.TestRandom(fails=True))
        s.wait("join: no sentinel is configured")
        self.assertTrue(s.timers.fire("tick tempus_edge"))
        s.wait("tick tempus_edge: skipped (no draws)")
        me = t.fixture_identity(64, "tempus_edge", 1000, 2000, addr="127.0.0.1:1")
        v = t.Verifier(t.producer_pub(), "k1", 1500, 10)
        out = t.dial("127.0.0.1:%d" % p, self.keys[p], me, v, t.sample("tempus_edge", 1), timeout=3.0)
        # tempus/2 has no nonce: admission needs no random bytes of this node, so the peer is admitted; its sample
        # cannot be drawn, and the connection closes with no reply
        self.assertEqual((out.what, out.stage), ("closed", "reply"), out.line())
        s.wait("[tempus audit] admitted peer=%s tempus_edge, token and handshake a1" % me.peer_id[:8].hex())

    def test_a_listen_address_in_use_is_said(self):
        import socket
        busy = socket.socket()
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        try:
            s = self.start("sentinel", "sentinel", busy.getsockname()[1], "tempus_sentinel")
            s.wait("the listening link has gone down")
            s.settle()
            self.assertEqual([e.name for e in s.events], ["listen_failed"])
        finally:
            busy.close()

    # ---- calls between tempus nodes (T9; rulings of 2026-11-30)
    def peer(self, first):
        me = t.fixture_identity(first, "tempus_edge", 1000, 2000, addr="127.0.0.1:1")
        return me, me.peer_id[:8].hex()

    def nobody(self):
        """a sentinel nobody listens for: an edge node must name one; its join fails and waits for a timer never fired"""
        return [("127.0.0.1", self.port(), "sentinel.pub")]

    def dial(self, port, me, body):
        v = t.Verifier(t.producer_pub(), "k1", 1500, 10)
        return t.dial("127.0.0.1:%d" % port, self.keys[port], me, v, body, timeout=5.0)

    def test_a_node_that_serves_no_call(self):
        # ruling NQ-25 (and NQ-27 for a sentinel): permission_denied with the m:f/arity text, or protocol_error with
        # TRUST's words; no forbidden guard, no score. On every node the call is walked with term_depth_max first.
        p = self.port()
        s = self.start("sentinel", "sentinel", p, "tempus_sentinel")
        s.wait("join: no sentinel is configured")
        me, x = self.peer(160)
        for body, line in ((codec.call_frame("r1", "erlang", "ok", [1]), "permission_denied peer=%s erlang:ok/1 a1"),
                           (codec.call_frame(b"r2", "erlang", "ok", [], kind="cast"), "permission_denied peer=%s erlang:ok/0 a2"),
                           (codec.call_frame("r3", "erlang", "ok", [1], arity=2),
                            "protocol_error peer=%s args is not a list of a elements a3"),
                           (raw_call(7), "protocol_error peer=%s not a request: too_deep a4"),
                           (raw_call(6), "permission_denied peer=%s erlang:ok/1 a5")):
            self.assertEqual(self.dial(p, me, body).what, "closed")
            s.wait("[tempus audit] " + line % x)
        self.assertFalse(any("request_refused" in ln or "bridge_" in ln for ln in s.lines))
        # a sentinel calls nobody (ruling NQ-27)
        s.node.call("tempus_edge", me.descriptor(), codec.call_frame("r", "erlang", "ok", [1]), 1)
        s.wait("call: not made: only a tempus node calls")
        s.settle()
        self.assertEqual([(e.tag, e.why, e.removed) for e in s.events if e.name == "call_closed"],
                         [(1, "only a tempus node calls", False)])

    def serving(self, exports, **kw):
        lim = dict(score_limit=3, table_size=8, rate=100, rate_interval_ms=60000, inflight_per_peer=4, inflight_total=8,
                   call_timeout_ms=5000)
        lim.update(kw)
        return node.Serving(exports, node.ServeLimits(**lim))

    def add(self):
        ints = lambda args: None if all(isinstance(a, int) and not isinstance(a, bool) for a in args) else "bad_variant"  # noqa: E731
        return node.Export("demo", "add", 2, ints, lambda args: args[0] + args[1])

    def test_a_tempus_node_serves_calls(self):
        # the Silica table actor's checks, in its order, with its bridge_ names (ruling NQ-29); the edge spec (NQ-26)
        p = self.port()
        b = self.start("edge", "node", p, "tempus_edge", self.nobody(), edge_spec={"demo": "any"}, term_depth_max=12,
                       atoms=("os", "cmd", "sub"), serving=self.serving([self.add()]), answer=lambda rq: rq.run())
        b.wait("listening on")
        me, x = self.peer(160)
        out = self.dial(p, me, codec.call_frame_terms(b"1", "demo", "add", [2, 40]))
        self.assertEqual((out.what, t.result_value(out)), ("reply", 42))
        b.wait("[tempus audit] bridge_admitted peer=%s call demo:add/2 a1" % x)
        b.wait("[tempus audit] bridge_done peer=%s answered a1" % x)
        self.assertEqual(self.dial(p, me, codec.call_frame_terms(b"2", "demo", "add", [1, 2], kind="cast")).what, "closed")
        b.wait("[tempus audit] bridge_admitted peer=%s cast demo:add/2 a2" % x)
        b.wait("[tempus audit] bridge_done peer=%s the cast ran a2" % x)
        for k, (body, line) in enumerate((
                (codec.call_frame_terms(b"3", "os", "cmd", [1]), "forbidden_mfa peer=%s os:cmd/1"),
                (codec.call_frame_terms(b"4", "erlang", "ok", [1]), "permission_denied peer=%s erlang:ok/1"),
                (codec.call_frame_terms(b"5", "demo", "sub", [1, 2]), "permission_denied peer=%s demo:sub/2 is not in the program"),
                (codec.call_frame_terms(b"6", "demo", "add", [1.5, 2]), "protocol_error peer=%s demo:add/2: args refused bad_variant"))):
            self.assertEqual(self.dial(p, me, body).what, "closed")
            event = line.split()[0]
            b.wait("[tempus audit] %s a%d" % (line % x, k + 3))
            b.wait("[tempus audit] bridge_score peer=%s raised to %d by %s a%d" % (x, k + 1, event, k + 3))
        self.assertEqual(self.dial(p, me, codec.call_frame_terms(b"7", "demo", "add", [2, 40])).what, "closed")
        b.wait("[tempus audit] bridge_refused peer=%s score 4 is above the limit 3 a7" % x)
        # another peer: a call nested deeper than term_depth_max, and a connection's refusal, raise its score (NQ-19)
        me2, y = self.peer(192)
        self.assertEqual(self.dial(p, me2, raw_call(13)).what, "closed")
        b.wait("[tempus audit] protocol_error peer=%s not a request: too_deep a8" % y)
        b.wait("[tempus audit] bridge_score peer=%s raised to 1 by protocol_error a8" % y)
        bad = codec.etf_encode({A("t"): A("shuffle"), A("store"): A("tempus_edge"),
                                A("entries"): [{A("age"): 70000, A("d"): me2.descriptor()}]})
        self.assertEqual(self.dial(p, me2, bad).what, "closed")
        b.wait("[tempus audit] protocol_error peer=%s age is not 0 to 65535 a9" % y)
        b.wait("[tempus audit] bridge_score peer=%s raised to 2 by protocol_error a9" % y)
        # nested 12 deep: within term_depth_max, so the walk passes and the type check refuses the arguments
        deep = 1
        for _ in range(10):
            deep = (deep,)
        self.assertEqual(self.dial(p, me2, codec.call_frame_terms(b"8", "demo", "add", [deep, 1])).what, "closed")
        b.wait("[tempus audit] protocol_error peer=%s demo:add/2: args refused bad_variant a10" % y)
        b.settle()
        self.assertEqual([e.request.mfa for e in b.events if e.name == "served"], ["demo:add/2", "demo:add/2"])

    def test_a_served_call_says_who_called(self):
        # ServedCall.peer_id is the admitted caller's peer id (SHA-512 of the key it proved in TLS), peer_type its
        # token's type; a peer whose advert claims another's id is refused at admission and never reaches the application
        import copy
        import hashlib
        p = self.port()
        b = self.start("edge", "node", p, "tempus_edge", self.nobody(), edge_spec={"demo": "any"}, term_depth_max=6,
                       serving=self.serving([self.add()]), answer=lambda rq: rq.run())
        b.wait("listening on")
        me, x = self.peer(160)
        other, _ = self.peer(192)
        self.assertEqual(self.dial(p, me, codec.call_frame_terms(b"1", "demo", "add", [1, 2])).what, "reply")
        self.assertEqual(self.dial(p, me, codec.call_frame_terms(b"2", "demo", "add", [3, 4])).what, "reply")
        self.assertEqual(self.dial(p, other, codec.call_frame_terms(b"3", "demo", "add", [5, 6])).what, "reply")
        self.assertEqual(self.dial(p, me, codec.call_frame_terms(b"4", "demo", "add", [7, 8], kind="cast")).what, "closed")
        b.wait("[tempus audit] bridge_done peer=%s the cast ran a4" % x)
        b.settle()
        served = [e.request for e in b.events if e.name == "served"]
        self.assertEqual(len(served), 4)
        self.assertEqual(served[0].peer_id, hashlib.sha512(me.pub).digest())
        self.assertEqual(len(served[0].peer_id), 64)
        self.assertEqual(served[1].peer_id, served[0].peer_id)                  # the same peer, the same id
        self.assertEqual(served[2].peer_id, other.peer_id)
        self.assertNotEqual(served[2].peer_id, served[0].peer_id)               # another peer, another id
        self.assertEqual({rq.peer_type for rq in served}, {"tempus_edge"})       # the token's type
        self.assertEqual((served[3].kind, served[3].peer_id, served[3].peer_type), ("cast", me.peer_id, "tempus_edge"))
        # the peer of seed 192 claims the id of the peer of seed 160 in its advert
        forger = copy.copy(other)
        forger.peer_id = me.peer_id
        self.assertEqual(self.dial(p, forger, codec.call_frame_terms(b"5", "demo", "add", [1, 1])).what, "closed")
        # the audit line names the PROVEN caller (the SHA-512 of the key of its handshake), never the id it claimed
        b.wait("[tempus audit] admission_refused peer=%s id is not the SHA-512 of pub" % other.peer_id[:8].hex())
        b.settle()
        self.assertFalse(any("admission_refused peer=%s" % me.peer_id[:8].hex() in ln for ln in b.lines), "\n".join(b.lines))
        self.assertEqual(len([e for e in b.events if e.name == "served"]), 4)

    def test_a_failed_function_and_the_call_timeout(self):
        import threading

        def boom(args):
            raise RuntimeError("boom")
        exports = [node.Export("demo", "boom", 0, lambda a: None, boom), node.Export("demo", "wait", 0, lambda a: None, boom)]
        p = self.port()
        b = self.start("edge", "node", p, "tempus_edge", self.nobody(), edge_spec="any", term_depth_max=6,
                       atoms=("boom", "wait"), serving=self.serving(exports, call_timeout_ms=60000),
                       answer=lambda rq: rq.run() if rq.export.function == "boom" else None)
        b.wait("listening on")
        me, x = self.peer(160)
        self.assertEqual(self.dial(p, me, codec.call_frame_terms(b"1", "demo", "boom", [])).what, "closed")
        b.wait("[tempus audit] user_code_error peer=%s the function failed a1" % x)
        b.wait("[tempus audit] bridge_score peer=%s raised to 1 a1" % x)
        got = []
        th = threading.Thread(target=lambda: got.append(self.dial(p, me, codec.call_frame_terms(b"2", "demo", "wait", []))))
        th.start()
        b.wait("[tempus audit] bridge_admitted peer=%s call demo:wait/0 a2" % x)
        self.assertEqual(b.timers.delay("call timeout"), 60000)
        while b.timers.fire("call timeout"):
            pass
        b.wait("[tempus audit] timeout peer=%s the call took longer than call_timeout_ms a2" % x)
        b.wait("[tempus audit] bridge_score peer=%s raised to 2 a2" % x)
        th.join(10)
        self.assertEqual(got[0].what, "closed")

    def test_a_tempus_node_calls(self):
        # ruling NQ-24: one dial, one frame; the Silica node's call: lines; a lost callee is removed
        pa, pb = self.port(), self.port()
        b = self.start("edge", "node", pb, "tempus_edge", self.nobody(), edge_spec={"demo": [("add", 2)]}, term_depth_max=6,
                       serving=self.serving([self.add()]), answer=lambda rq: rq.run())
        a = self.start("edge", "other", pa, "tempus_edge", self.nobody(), atoms=("demo", "add"))
        a.wait("listening on")
        b.wait("listening on")
        self.assertEqual(a.node.sample("tempus_edge", 2), [])
        self.assertIsNone(node.pick_peer([], 3))
        self.assertEqual(node.pick_peer(["x", "y", "z"], -4), "y")
        d = b.node.identity.descriptor()
        callee = node.peer8(d[A("id")])
        a.node.call("tempus_edge", d, codec.call_frame_terms(b"7", "demo", "add", [2, 40]), 7)
        a.wait("call: %s answered d" % callee)
        a.node.call("tempus_edge", d, codec.call_frame_terms(b"8", "demo", "add", [1, 2], kind="cast"), 8)
        a.wait("call: %s closed, closed_by_peer d" % callee)
        a.node.call("tempus_sentinel", d, codec.call_frame_terms(b"9", "demo", "add", [1, 2]), 9)
        a.wait("call: not made: a call goes to a tempus node or a bridge")
        b.node.stop()
        a.node.call("tempus_edge", d, codec.call_frame_terms(b"10", "demo", "add", [1, 2]), 10)
        a.wait("call: %s is removed from the tempus_edge store" % callee)
        self.assertTrue(any(ln.startswith("call: to %s at 127.0.0.1:%d d" % (callee, pb)) for ln in a.lines))
        a.settle()
        answered = [e for e in a.events if e.name == "call_answered"]
        self.assertEqual([(e.tag, codec.read_any(e.body)[1]["value"]) for e in answered], [(7, 42)])
        closed = [(e.tag, e.why, e.removed) for e in a.events if e.name == "call_closed"]
        self.assertEqual(closed[:2], [(8, "closed_by_peer", False), (9, "a call goes to a tempus node or a bridge", False)])
        self.assertEqual((closed[2][0], closed[2][2]), (10, True))

    def test_a_call_dialed_to_another_nodes_address_reaches_nobody(self):
        # a call is dialed to the callee's KEY: B advertises D's address; A holds B's descriptor (both joined through
        # S) and calls it; D answers the TCP connection but does not hold B's key, so the handshake fails. No session,
        # no advert, no request: D learns nothing of the call. The callee is lost and removed.
        ps, pa, pb, pd = self.port(), self.port(), self.port(), self.port()
        s = self.start("sentinel", "sentinel", ps, "tempus_sentinel")
        s.wait("join: no sentinel is configured")
        sent = [("127.0.0.1", ps, "sentinel.pub")]
        d = self.start("edge", "node", pd, "tempus_edge", sent, edge_spec={"demo": [("add", 2)]}, term_depth_max=6,
                       serving=self.serving([self.add()]), answer=lambda rq: rq.run())
        d.wait("join: done")
        b = self.start("edge", "x1", pb, "tempus_edge", sent, advertise="127.0.0.1:%d" % pd)
        b.wait("join: done")
        a = self.start("edge", "other", pa, "tempus_edge", sent, atoms=("demo", "add"))
        a.wait("join: done")
        idb, idd = b.node.identity.peer_id, d.node.identity.peer_id
        held = {e[0]: e[1] for e in a.node.peers("tempus_edge")}
        self.assertIn(idb, held)
        self.assertEqual(held[idb][A("addr")], b"127.0.0.1:%d" % pd)            # B's descriptor names D's address
        a.node.call("tempus_edge", held[idb], codec.call_frame_terms(b"1", "demo", "add", [1, 2]), 1)
        a.wait("call: %s is removed from the tempus_edge store" % node.peer8(idb))
        a.settle()
        line = [ln for ln in a.lines if ln.startswith("call: %s closed, connect_failed d" % node.peer8(idb))]
        self.assertEqual(len(line), 1, "\n".join(a.lines))
        self.assertEqual([(e.tag, e.why, e.removed) for e in a.events if e.name == "call_closed"], [(1, "connect_failed", True)])
        self.assertNotIn(idb, [e[0] for e in a.node.peers("tempus_edge")])     # gone from the store
        time.sleep(0.2)
        d.settle()
        self.assertEqual([e for e in d.events if e.name == "served"], [])        # D's application was handed nothing
        self.assertFalse(any("bridge_" in ln for ln in d.lines))                # and its table saw nothing: no score
        self.assertFalse(any("admitted peer=%s" % node.peer8(a.node.identity.peer_id) in ln for ln in d.lines), "\n".join(d.lines))
        self.assertTrue(any("[tempus audit] pq_refused peer=- " in ln for ln in d.lines), "\n".join(d.lines))
        # the call to the node that is at its own address is unchanged
        a.node.call("tempus_edge", d.node.identity.descriptor(), codec.call_frame_terms(b"2", "demo", "add", [2, 40]), 2)
        a.wait("call: %s answered d" % node.peer8(idd))
        a.settle()
        self.assertEqual([(e.tag, codec.read_any(e.body)[1]["value"]) for e in a.events if e.name == "call_answered"], [(2, 42)])
        d.settle()
        self.assertEqual([e.request.mfa for e in d.events if e.name == "served"], ["demo:add/2"])

    def test_no_reading_at_start(self):
        s = self.start("sentinel", "sentinel", self.port(), "tempus_sentinel", clock=None)
        s.wait("clock: the system clock could not be read: the node has not started")
        s.settle()
        self.assertEqual([e.name for e in s.events], ["clock_unreadable"])
        self.assertFalse(any("listening" in ln for ln in s.lines))
        s.clock.value = 1500
        self.assertTrue(s.timers.fire("clock"))
        s.wait("listening on")
        self.assertEqual(s.lines[1], "clock: the system clock is read")


if __name__ == "__main__":
    unittest.main()
