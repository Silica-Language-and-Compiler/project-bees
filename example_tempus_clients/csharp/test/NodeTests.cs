// Tests of the node half of the C# extension, run by a plain Main:
//
//   make -C example_tempus_clients/csharp test
//
// Group 1, the view and the store against the two independent Python models and the goldens of trials/t0_tempus_view
// and trials/t1_tempus_store: test/model_cases.py records every call of a model function behind every line of those
// goldens, and the same kinds of call on generated views and stores; each call is made again here and must give the
// same answer. Group 2, the clock: every line of the golden of trials/t0_tempus_clock is computed again. Group 3, the
// configuration: the refusals of tools/test_bees_tempus_conf.py that a value can show, and the start refusals of
// trials/c4_tempus_boot with their texts. Group 4, the node's own judgement of an entry on the cases of
// trials/t4_tempus_admission. Group 5, calls between tempus nodes (T9): the request check and words of a node that
// serves no call, the nesting limit, the guard, the specs and the bounds, the table of a node that serves calls line by
// line, the caller's rule of a lost callee, and the start refusals of Serve. No Silica program runs and nothing listens. Every line printed is the same on every run.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using Bees.Tempus;
using Bees.Tempus.Testing;

namespace Bees.Tempus.Tests
{
    static class NodeTests
    {
        // ---------------------------------------------------------------- group 1: the models
        static Held<string> Ent(string s) { if (s == "-") return null; var p = s.Split('~'); return new Held<string>(p[0], p[1], int.Parse(p[2])); }
        static List<Held<string>> Vw(string s) => s == "-" ? new List<Held<string>>() : s.Split(',').Select(Ent).ToList();
        static List<long> Draws(string s) => s == "N" ? null : s == "-" ? new List<long>() : s.Split(',').Select(long.Parse).ToList();
        static string Show(Held<string> e) => e == null ? "-" : e.Id + "~" + e.Value + "~" + e.Age;
        static string Show(IReadOnlyList<Held<string>> v) => v.Count == 0 ? "-" : string.Join(",", v.Select(Show));
        static string ShowDraws(IReadOnlyList<long> d) => d == null ? "N" : d.Count == 0 ? "-" : string.Join(",", d);

        static (string, string) ViewCase(string[] f)
        {
            switch (f[1])
            {
                case "ageAll": return (Show(View.AgeAll(Vw(f[2]))), f[3]);
                case "select": { var r = View.Select(Vw(f[2]), int.Parse(f[3]), Draws(f[4])); return ((r.Partner != null ? 1 : 0) + "|" + Show(r.Partner) + "|" + Show(r.Sent) + "|" + Show(r.Left), string.Join("|", f.Skip(5))); }
                case "outgoing": return (Show(View.Outgoing(f[2], f[3], Vw(f[4]))), f[5]);
                case "replySelect": { var r = View.ReplySelect(Vw(f[2]), int.Parse(f[3]), f[4], Draws(f[5])); return (Show(r.Sent) + "|" + Show(r.Kept), f[6] + "|" + f[7]); }
                case "merge": return (Show(View.Merge(Vw(f[2]), Vw(f[3]), f[4], int.Parse(f[5]))), f[6]);
                case "preferSent": return (Show(View.PreferSent(Vw(f[2]), Vw(f[3]))), f[4]);
                case "backfill": return (Show(View.Backfill(Vw(f[2]), Vw(f[3]), int.Parse(f[4]))), f[5]);
                case "insert": return (Show(View.Insert(Vw(f[2]), Ent(f[3]), f[4], int.Parse(f[5]))), f[6]);
                case "sample": return (Show(View.Sample(Vw(f[2]), int.Parse(f[3]), Draws(f[4]))), f[5]);
                case "valid": return (View.Valid(Vw(f[2]), f[3], int.Parse(f[4])) ? "1" : "0", f[5]);
                default: throw new Exception("no such view function: " + f[1]);
            }
        }

        static string State(Store<string> s) => string.Join("|", s.SelfId, s.SelfD, s.Own ? "1" : "0", s.Cap, s.Count, Show(s.Entries), Show(s.Sent), Show(s.Partner),
            ShowDraws(s.TickDraws), ShowDraws(s.ReplyDraws));

        static (string, string) StoreCase(string[] f)
        {
            var s = new Store<string>(f[1], f[2], f[3] == "1", int.Parse(f[4]), int.Parse(f[5]));
            s.Entries = Vw(f[6]); s.Sent = Vw(f[7]); s.Partner = Ent(f[8]); s.TickDraws = Draws(f[9]); s.ReplyDraws = Draws(f[10]);
            string arg = f[12], o;
            switch (f[11])
            {
                case "insert": s.Insert(Ent(arg)); o = ""; break;
                case "drop": s.Drop(arg); o = ""; break;
                case "tick":
                {
                    var t = s.Tick();
                    o = t.Kind == TickKind.Skipped ? "skipped" : t.Kind == TickKind.Aged ? "aged" : t.Kind == TickKind.Empty ? "empty" : "shuffle;" + Show(t.Partner) + ";" + Show(t.Buffer);
                    break;
                }
                case "failed": s.Failed(); o = ""; break;
                case "reply": if (s.InFlight) s.Reply(Vw(arg)); o = ""; break;
                case "request": { var a = arg.Split(';'); var r = s.Request(a[0], Vw(a[1])); o = r == null ? "N" : Show(r); break; }
                case "sample": { var r = s.Sample(int.Parse(arg)); o = r == null ? "N" : Show(r); break; }
                default: throw new Exception("no such step: " + f[11]);
            }
            return (o + "|" + State(s), string.Join("|", f.Skip(13)));
        }

        static void Models(string cases)
        {
            var lines = File.ReadAllLines(cases);
            int fromGoldens = int.Parse(lines[1].Substring(lines[1].LastIndexOf(' ') + 1));
            var body = lines.Skip(2).ToList();
            void Run(string what, List<string> part, char kind) => T.Check(what + ": " + part.Count(l => l[0] == kind) + " calls give the model's answers", () =>
            {
                foreach (var line in part)
                {
                    if (line[0] != kind) continue;
                    var f = line.Split('|');
                    var (mine, want) = kind == 'V' ? ViewCase(f) : StoreCase(f);
                    if (mine != want) throw new Exception(line + "\n      got " + mine);
                }
            });
            T.Check("models: the model's lines are the goldens of trials/t0_tempus_view and trials/t1_tempus_store (" + lines[0].Substring(lines[0].LastIndexOf(' ') + 1) + " files)", () =>
                T.Eq(lines[0].StartsWith("# goldens "), true));
            Run("view, the calls behind the goldens", body.Take(fromGoldens).ToList(), 'V');
            Run("store, the steps behind the goldens", body.Take(fromGoldens).ToList(), 'S');
            Run("view, generated cases", body.Skip(fromGoldens).ToList(), 'V');
            Run("store, generated cases", body.Skip(fromGoldens).ToList(), 'S');
        }

        // ---------------------------------------------------------------- group 2: the clock
        static void ClockGolden(string root)
        {
            var goldens = T.Goldens(Path.Combine(root, "trials", "t0_tempus_clock"), @"^clock\..*\.scout$");
            T.Check("clock: there is a recorded output to compare with", () => T.Eq(goldens.Count > 0, true));
            var one = new Regex(@"^(follow|hold|stop limit (\d+)): time (\d+), reading (\d+) -> .*$");
            var head = new Regex(@"^clock_back (follow|hold|stop)(?: limit (\d+))?, clock_fail (continue|pause)$");
            var reading = new Regex(@"^  reading (no time|\d+) -> .*$");
            var states = new Dictionary<int, string> { [0] = "no reading yet", [3] = "no reading yet, application told", [1] = "good", [2] = "paused, waits for the clock",
                [6] = "goes on with its last reading", [5] = "holds its time", [4] = "stopped" };
            var says = new Dictionary<int, string> { [0] = "nothing", [1] = "first reading: one line, listen", [2] = "no time at start: one line, application told",
                [3] = "no time, pause: one line, application told", [4] = "no time, continue: one line, application told", [6] = "step back followed: one line",
                [7] = "step back, hold begins: one line", [8] = "the held time is reached: one line", [9] = "step back above the limit: one line, application told, stop" };
            long Num(string s) => s.Length == 0 ? 0 : long.Parse(s);
            foreach (var path in goldens) T.Check("clock " + Path.GetFileName(path) + ": every line of the golden is computed again", () =>
            {
                string back = "", fail = ""; long limit = 0, now = 0; int ck = 0, lines = 0;
                foreach (var line in File.ReadAllLines(path))
                {
                    Match m1 = one.Match(line), m2 = head.Match(line), m3 = reading.Match(line);
                    string mine;
                    if (m1.Success)
                    {
                        var b = Clock.Back(long.Parse(m1.Groups[3].Value), long.Parse(m1.Groups[4].Value), m1.Groups[1].Value.Split(' ')[0], Num(m1.Groups[2].Value));
                        mine = m1.Groups[1].Value + ": time " + m1.Groups[3].Value + ", reading " + m1.Groups[4].Value + " -> time " + b.Now + ", " +
                            new[] { "not earlier", "earlier, followed", "earlier, held", "earlier, the node stops" }[b.Act];
                    }
                    else if (m2.Success) { back = m2.Groups[1].Value; limit = Num(m2.Groups[2].Value); fail = m2.Groups[3].Value; ck = 0; now = 0; mine = line; }
                    else if (m3.Success)
                    {
                        var t = Clock.Turn(ck, now, long.TryParse(m3.Groups[1].Value, out long n) ? n : (long?)null, back, limit, fail);
                        ck = t.Ck; now = t.Now;
                        string accepts = ck == 0 || ck == 3 ? "does not listen yet" :
                            ClockState.Closes(ck) == "clock_refused" ? "closes accepted connections (role 4, clock_refused)" :
                            ClockState.Closes(ck) == "clock_stopped" ? "closes accepted connections (role 5, clock_stopped)" : "accepts";
                        mine = "  reading " + m3.Groups[1].Value + " -> time " + now + "; " + states[ck] + "; " + (ClockState.Ticks(ck) ? "ticks" : "no ticks") + "; " + accepts + "; does: " +
                            (t.Again ? "read again: one line; then " : "") + says[t.Say];
                    }
                    else mine = line;
                    T.Eq(mine, line);
                    if (m1.Success || m3.Success) lines += 1;
                }
                if (lines < 70) throw new Exception("only " + lines + " lines were computed");
            });
        }

        // ---------------------------------------------------------------- group 3: the configuration
        static void Configuration(string root)
        {
            var store = new StoreConfig(4, 3, 1000);
            var small = new StoreConfig(4, 2, 1000);
            var sentinelCert = Named.Pub("sentinel");
            var one = new[] { new SentinelAddress("127.0.0.1", 24301, "s1") };
            TempusConfig Conf(string role = "edge", string addr = "127.0.0.1", int port = 24300, IReadOnlyList<SentinelAddress> sentinels = null, StoreConfig edge = null, int keyBytes = 2592,
                              string kid = "k1", long timeout = 2000, int inflight = 2, long skew = 10000, string back = "follow", long? limit = null, string fail = "pause",
                              long read = 1000, long jinit = 200, long jmax = 800) =>
                new TempusConfig(role, addr, port, sentinels ?? one, edge ?? store, small, small, T.B(kid), new byte[keyBytes],
                    new[] { new KeyValuePair<string, byte[]>("s1", sentinelCert) }, timeout, inflight, skew, back, limit, fail, read, jinit, jmax);
            var noSentinels = new SentinelAddress[0];
            var me0 = Named.Identity("node", "tempus_edge", 1000, 2000, "127.0.0.1:24300");
            void Refused(TempusConfig c, string part)
            {
                string why = c.Refusal() ?? throw new Exception("not refused, wanted \"" + part + "\"");
                if (!why.Contains(part)) throw new Exception("refused with \"" + why + "\", wanted \"" + part + "\"");
            }
            T.Check("configuration: a good value is accepted, for an edge and for a first sentinel", () =>
            {
                T.Eq(Conf().Refusal(), null);
                T.Eq(Conf(role: "sentinel", sentinels: noSentinels).Refusal(), null);
                T.Eq(Conf(back: "stop", limit: 0).Refusal(), null); T.Eq(Conf(back: "stop", limit: 86400).Refusal(), null);
                T.Eq(Conf(back: "hold", fail: "continue").Refusal(), null);
                T.Eq(Conf(read: 100).Refusal(), null); T.Eq(Conf(read: 60000).Refusal(), null);
            });
            T.Check("configuration: the bounds of tools/test_bees_tempus_conf.py, with its words", () =>
            {
                Refused(Conf(edge: new StoreConfig(257, 3, 1000)), "257 is above 256");
                Refused(Conf(edge: new StoreConfig(4, 5, 1000)), "above the capacity 4");
                Refused(Conf(keyBytes: 32), "the public key is not 2592 bytes");
                Refused(Conf(jmax: 150), "below join_retry_initial_ms");
                Refused(Conf(edge: new StoreConfig(4, 3, 99)), "tempus.edge.tick_ms: 99 is below 100 (bounds 100 to 3600000; never clamped)");
                Refused(Conf(timeout: 60001), "tempus.shuffle_timeout_ms: 60001 is above 60000");
                Refused(Conf(inflight: 65), "tempus.inflight_max"); Refused(Conf(skew: 300001), "tempus.clock_skew_ms"); Refused(Conf(port: 0), "tempus.port");
            });
            T.Check("configuration: sentinels are required unless the node is the first sentinel", () =>
            {
                Refused(Conf(sentinels: noSentinels), "required unless the node is the first sentinel");
                Refused(Conf(sentinels: Enumerable.Repeat(one[0], 17).ToList()), "1 to 16");
                Refused(Conf(sentinels: new[] { new SentinelAddress("127.0.0.1", 24301, "nobody") }), "names no public key of the tempus whitelist");
            });
            T.Check("configuration: the clock's choices are closed sets, and the limit belongs to stop alone", () =>
            {
                Refused(Conf(back: "ignore"), "expected one of follow, hold, stop"); Refused(Conf(back: "1"), "expected one of follow, hold, stop");
                Refused(Conf(fail: "stop"), "expected one of continue, pause"); Refused(Conf(fail: "true"), "expected one of continue, pause");
                Refused(Conf(back: "stop"), "tempus.clock_back_limit_s: required when clock_back is stop");
                Refused(Conf(back: "follow", limit: 30), "remove clock_back_limit_s"); Refused(Conf(back: "hold", limit: 30), "remove clock_back_limit_s");
                Refused(Conf(back: "stop", limit: -1), "clock_back_limit_s"); Refused(Conf(back: "stop", limit: 86401), "clock_back_limit_s");
                Refused(Conf(read: 99), "clock_read_ms"); Refused(Conf(read: 60001), "clock_read_ms");
            });
            T.Check("configuration: the bridge role is refused, and a role outside the set", () =>
            {
                Refused(Conf(role: "bridge"), "bridge needs mode tempus-trust");
                Refused(Conf(role: "client"), "expected one of edge, bridge, sentinel");
            });
            // calls between tempus nodes (T9): the specs and term_depth_max, with the words of tools/bees_tempus_conf.py
            TempusConfig ConfS(string role, PermissionSpec e, PermissionSpec b, PermissionSpec s, int? depth) =>
                new TempusConfig(role, "127.0.0.1", 24300, role == "sentinel" ? noSentinels : one, store, small, small, T.B("k1"), new byte[2592],
                    new[] { new KeyValuePair<string, byte[]>("s1", sentinelCert) }, 2000, 2, 10000, "follow", null, "pause", 1000, 200, 800,
                    edgeSpec: e, bridgeSpec: b, sentinelSpec: s, termDepthMax: depth);
            T.Check("configuration: term_depth_max is 1 to 128, required when a spec is not none, and 6 without the key (ruling NQ-28)", () =>
            {
                T.Eq(ConfS("edge", null, null, null, null).Refusal(), null);
                T.Eq(ConfS("edge", null, null, null, null).DepthMax, 6);
                T.Eq(ConfS("edge", null, null, null, 7).DepthMax, 7);
                T.Eq(ConfS("edge", PermissionSpec.Any, null, null, 12).Refusal(), null);
                T.Eq(ConfS("edge", PermissionSpec.Any, null, null, null).Refusal(),
                    "tempus.term_depth_max: required when the node serves calls (edge_spec, bridge_spec or sentinel_spec is not none; no default)");
                T.Eq(ConfS("edge", null, null, null, 129).Refusal(), "tempus.term_depth_max: 129 is above 128 (bounds 1 to 128; never clamped)");
                T.Eq(ConfS("edge", null, null, null, 0).Refusal(), "tempus.term_depth_max: 0 is below 1 (bounds 1 to 128; never clamped)");
                T.Eq(Boot.Why(1, 64, me0.Pub, me0.Token, 2, 2592, 2, 2000, 200, 800, 10, 128, new[] { store, small, small }, 1, 0, 2, 1000, 129), "term_depth_max is not 1 to 128");
                T.Eq(Boot.Why(1, 64, me0.Pub, me0.Token, 2, 2592, 2, 2000, 200, 800, 10, 128, new[] { store, small, small }, 1, 0, 2, 1000, 128), null);
            });
            T.Check("configuration: on a tempus node only edge_spec may be other than none, on a sentinel none of the three (rulings NQ-26, NQ-27)", () =>
            {
                T.Eq(ConfS("edge", null, PermissionSpec.Any, null, 6).Refusal(),
                    "tempus.bridge_spec: on a tempus node (role edge) only none: a bridge or a sentinel calls nothing on a tempus node (ruling NQ-26)");
                T.Eq(ConfS("edge", null, null, PermissionSpec.Any, 6).Refusal(),
                    "tempus.sentinel_spec: on a tempus node (role edge) only none: a bridge or a sentinel calls nothing on a tempus node (ruling NQ-26)");
                T.Eq(ConfS("sentinel", PermissionSpec.Any, null, null, 6).Refusal(), "tempus.edge_spec: on a sentinel only none: a sentinel serves no call (ruling NQ-27)");
                T.Eq(ConfS("sentinel", null, null, PermissionSpec.Any, 6).Refusal(), "tempus.sentinel_spec: on a sentinel only none: a sentinel serves no call (ruling NQ-27)");
                // an empty list permits nothing and is still a spec, as the reader of bees.config takes `[]`
                var empty = PermissionSpec.Modules(new (string, IEnumerable<(string, int)>)[0]);
                T.Eq(empty.IsNone, false);
                T.Eq(ConfS("edge", empty, null, null, null).Refusal().StartsWith("tempus.term_depth_max: required"), true);
            });
            // the start refusals of the Silica node (trials/c4_tempus_boot): the same fault gives the same line
            string leaf = Path.Combine(root, "trials", "c4_tempus_boot");
            var me = Named.Identity("node", "tempus_edge", 1000, 2000, "127.0.0.1:24300");
            var three = new[] { store, small, small };
            string BootWhy(int typ = 1, byte[] token = null, int key = 2592, StoreConfig[] stores = null, int back = 1) =>
                Boot.Why(typ, 64, me.Pub, token ?? me.Token, 2, key, 2, 2000, 200, 800, 10, 128, stores ?? three, back, 0, 2, 1000);
            var faults = new List<(string, string)>
            {
                ("capacity", BootWhy(stores: new[] { new StoreConfig(257, 3, 1000), small, small })),
                ("shuffle", BootWhy(stores: new[] { new StoreConfig(4, 5, 1000), small, small })),
                ("producer", BootWhy(key: 32)),
                ("clockback", BootWhy(back: 4)),
                ("token", BootWhy(token: Named.Identity("node", "tempus_bridge", 1000, 2000, "127.0.0.1:24300").Token)),
            };
            T.Check("start refusals: a good set of values is not refused", () => T.Eq(BootWhy(), null));
            foreach (var (name, mine) in faults)
            {
                var goldens = T.Goldens(leaf, @"^boot\." + name + @"\..*\.scout$");
                T.Check("start refusals: the fault of trials/c4_tempus_boot boot." + name + " is refused with the Silica node's line (" + goldens.Count + " goldens)", () =>
                {
                    T.Eq(goldens.Count > 0, true);
                    foreach (var g in goldens) T.Eq(File.ReadAllLines(g).Contains("tempus: boot refused: " + mine), true, Path.GetFileName(g) + " has no line \"tempus: boot refused: " + mine + "\"");
                });
            }
            T.Check("start refusals: a node's own token must read, be of the node's type and name the node's key; a refused start writes the line and starts nothing", () =>
            {
                T.Eq(Conf().StartRefusal(me), null);
                T.Eq(Conf(role: "sentinel", sentinels: noSentinels).StartRefusal(me), "the node's token is for another peer type than the node's");
                T.Eq(Conf().StartRefusal(me.WithToken(Named.Identity("other", "tempus_edge", 1000, 2000, "127.0.0.1:1").Token)), "the node's token names another key");
                T.Eq(Conf().StartRefusal(me.WithToken(new byte[4700])), "the node's token does not read: bad_version");
                var lines = new Lines();
                try { TempusNode.Start(Conf(role: "bridge"), me, null, TestEnvironment.Of(new TestClock(1500), new ManualTimers(), new long[0], lines)); throw new Exception("started"); }
                catch (ConfigRefused e) { T.Eq(e.Why.Contains("cannot be a bridge"), true); }
                T.Eq(lines.Snapshot().Count == 1 && lines.Snapshot()[0].StartsWith("tempus: boot refused: tempus.role: bridge needs mode tempus-trust"), true);
            });
        }

        // ---------------------------------------------------------------- group 4: the node's judgement of an entry
        static void Admission(string root)
        {
            // The cases of trials/t4_tempus_admission (tools/bees_tempus_fixtures.py: cases), made here from the same
            // seeds. The tokens of a run are other bytes than the trial's: an ML-DSA signature is new every time. What
            // is compared is the verdict, with the recorded output of the Silica trial, line for line.
            string leaf = Path.Combine(root, "trials", "t4_tempus_admission");
            var goldens = T.Goldens(leaf, @"^dangerous_admit\..*\.scout$");
            byte[] kid = T.B("k1");
            const long now = 1500, skew = 10;
            SigningKey producerKey = Fixtures.Key(0), old = Fixtures.Key(96), otherProducer = Fixtures.Key(64);
            byte[] producer = producerKey.Pub, nodePub = Named.Pub("node"), otherPub = Named.Pub("other");
            byte[] Tok(SigningKey signer = null, string k = "k1", byte[] sub = null, string typ = "tempus_edge", long nbf = 1000, long exp = 2000) =>
                Fixtures.MakeToken(signer ?? producerKey, k, sub ?? nodePub, typ, nbf, exp);
            var cases = new List<(string Name, byte[] Id, byte[] Pub, byte[] Token, string Want)>();
            void Case(string name, byte[] token, string want = "tempus_edge", byte[] pub = null, byte[] id = null) =>
                cases.Add((name, id ?? Crypto.PeerId(pub ?? nodePub), pub ?? nodePub, token, want));
            var good = Tok();
            Case("a good edge token", good);
            Case("expired", Tok(exp: 1400));
            Case("not valid yet", Tok(nbf: 1600));
            Case("expired, inside the skew", Tok(exp: 1495));
            Case("not valid yet, inside the skew", Tok(nbf: 1505));
            Case("expired at exactly exp plus skew", Tok(exp: 1490));
            Case("under another kid", Tok(signer: old, k: "k0"));
            Case("under another kid and expired too", Tok(signer: old, k: "k0", exp: 1400));
            Case("signed by a key that is not the producer's", Tok(signer: otherProducer));
            Case("sub is another key", Tok(sub: otherPub));
            Case("a bridge token where an edge is wanted", Tok(typ: "tempus_bridge"));
            Case("a bridge token where a bridge is wanted", Tok(typ: "tempus_bridge"), want: "tempus_bridge");
            Case("id is not the hash of pub", good, id: Crypto.PeerId(otherPub));
            // the payload changed after signing: sub (and the descriptor's pub and id with it) is another key, the signature is the old one
            Case("payload changed after signing", Crypto.Concat(good.AsSpan(0, Crypto.SigBytes).ToArray(), Fixtures.TokenPayload("k1", otherPub, "tempus_edge", 1000, 2000)), pub: otherPub);
            var bit = (byte[])good.Clone(); bit[0] ^= 1;
            Case("signature changed after signing", bit);
            // the producer's own key, but the signature is made without the context every token is signed with, or with another
            var payload = Fixtures.TokenPayload("k1", nodePub, "tempus_edge", 1000, 2000);
            Case("signed by the producer without the context", Crypto.Concat(producerKey.Sign(payload, new byte[0]), payload));
            Case("signed by the producer with another context", Crypto.Concat(producerKey.Sign(payload, T.B("tempus/1 token")), payload));
            Case("token cut short", good.AsSpan(0, good.Length - 1).ToArray());
            T.Check("the node's entry check: there is a recorded output of trials/t4_tempus_admission to compare with", () => T.Eq(goldens.Count > 0, true));
            foreach (var path in goldens)
            {
                var said = new Dictionary<string, string>();
                foreach (var line in File.ReadAllLines(path)) { int at = line.IndexOf(": ", StringComparison.Ordinal); if (at >= 0 && !said.ContainsKey(line.Substring(0, at))) said[line.Substring(0, at)] = line.Substring(at + 2); }
                T.Check("the node's entry check, " + Path.GetFileName(path) + ": the verdict and the reason the Silica node gave, on every descriptor case (" + cases.Count + ")", () =>
                {
                    foreach (var c in cases)
                    {
                        string mine;
                        try
                        {
                            var d = Frames.ReadDescriptor(new Descriptor(c.Id, c.Pub, T.B("127.0.0.1:22801"), c.Token).Term());
                            string why = NodeChecks.EntryWhy(d, c.Want, kid, producer, now, skew);
                            mine = why == null ? "admitted" : "refused: " + why;
                        }
                        catch (Refused e) { mine = "refused: " + e.Why; }
                        if (!said.ContainsKey(c.Name)) throw new Exception("the recorded output has no case \"" + c.Name + "\"");
                        T.Eq(mine, said[c.Name], c.Name);
                    }
                    // every case of the recorded output is one of these
                    foreach (var name in said.Keys) if (!cases.Any(c => c.Name == name)) throw new Exception("the recorded output has a case this test does not make: " + name);
                });
            }
            T.Check("the node's reader: a frame of the test unit names an atom a production node does not hold", () =>
            {
                T.Eq(NodeChecks.KindOf(Etf.Encode(new TMap(("t", new TAtom("tick")), ("store", new TAtom("tempus_edge")))), out string why), null);
                T.Eq(why, "unknown_atom");
                T.Eq(NodeChecks.KindOf(Etf.Encode(new TMap(("t", new TAtom("done")))), out why), "done");
                T.Eq(NodeChecks.KindOf(Frames.Sample("tempus_edge", 1), out why), "sample");
            });
            // The walk every frame goes through before its kind is looked at (bees_trust_frame@check, as
            // structure_reason of the Python extension copies it). The literal bodies are the same in the four
            // extensions' node tests; each verdict is the one the Python extension's structure_reason gives for the
            // same bytes.
            T.Check("the node's walk: every frame is walked before its kind is read, with the Silica node's reasons", () =>
            {
                string Kind(string hex) { string k = NodeChecks.KindOf(Hex.Parse(hex), out string w); return k ?? "refused: " + w; }
                // #{t => call | cast, args => [{1, 1.5}]}: a tuple and a float pass the walk; the node then refuses the request
                T.Eq(Kind("837400000002770174770463616c6c7704617267736c0000000168026101463ff80000000000006a"), "call", "a call whose args hold a tuple and a float");
                T.Eq(Kind("8374000000027701747704636173747704617267736c0000000168026101463ff80000000000006a"), "cast", "a cast whose args hold a tuple and a float");
                // #{t => call, args => [{nosuch}]}
                T.Eq(Kind("837400000002770174770463616c6c7704617267736c00000001680177066e6f737563686a"), "refused: unknown_atom", "an atom no node holds, inside a tuple");
                // #{t => call, args => [Pid]}
                T.Eq(Kind("837400000002770174770463616c6c7704617267736c0000000158770d6e6f6e6f6465406e6f686f73740000000000000000000000006a"),
                     "refused: unsupported", "a pid");
                // #{t => call, args => [1 | 2]}
                T.Eq(Kind("837400000002770174770463616c6c7704617267736c0000000161016102"), "refused: bad_tag", "an improper list");
                // #{t => [[[[[[1]]]]]]}: the integer is nested 7 deep
                T.Eq(Kind("8374000000017701746c000000016c000000016c000000016c000000016c000000016c0000000161016a6a6a6a6a6a"), "refused: too_deep", "nesting 7");
                T.Eq(Kind("837400000001770174770474696d65"), "refused: unknown_atom", "a t that names an atom no node holds");
                T.Eq(Kind("837400000001770174770a7a7a7a7a7a7a7a7a7a"), "refused: truncated", "an atom that runs past the body");
                // the same, from the library's own Term-profile request frames
                var tuple = new TTuple(new TAtom("ok"), new TFloat(1.5));
                T.Eq(NodeChecks.KindOf(Frames.TermRequestFrame("call", T.B("1"), "erlang", "error", new Term[] { tuple }), out string why), "call");
                T.Eq(why, "unknown kind");
                T.Eq(NodeChecks.KindOf(Frames.TermRequestFrame("cast", T.B("2"), "erlang", "error", new Term[] { tuple, new TInt(-1) }), out why), "cast");
                T.Eq(NodeChecks.KindOf(Frames.TermRequestFrame("cast", T.B("3"), "erlang", "error", new Term[] { new TTuple(new TAtom("pt")) }), out why), null);
                T.Eq(why, "unknown_atom");
                var pid = new TOpaque(Hex.Parse("58" + "7703614062" + "00000001" + "00000000" + "00000000"));
                // TRUST's frame writer refuses a pid, so this frame is written in the Term profile, as a hostile peer could
                var pidCall = Etf.Encode(new TMap(("t", new TAtom("call")), ("args", new TList(pid))), EtfProfile.Term);
                T.Eq(NodeChecks.KindOf(pidCall, out why), null);
                T.Eq(why, "unsupported");
                // #{t => sample, store => tempus_edge, n => 2.0}: it passes the walk and is a sample; its decoder reads
                // tempus/2's subset only and refuses the float as bad_tag, the word the node then writes (as the Python
                // node does)
                var sampleFloat = Hex.Parse("837400000003770174770673616d706c65770573746f7265770b74656d7075735f6564676577016e464000000000000000");
                T.Eq(NodeChecks.StructureReason(sampleFloat), "", "a sample whose n is a float passes the walk");
                T.Eq(NodeChecks.KindOf(sampleFloat, out why), "sample", "a sample whose n is a float");
                string said = "read";
                try { Frames.ReadBody(sampleFloat, 3); } catch (Refused e) { said = e.Why; }
                T.Eq(said, "bad_tag", "the sample decoder's word for a float");
            });
        }

        // ---------------------------------------------------------------- group 5: calls between tempus nodes (T9)
        // The words, the order of the checks and the audit lines of the Silica node (src/tempus/bees_tempus_node.part:
        // tn_rq_call, tn_rq_unserved, tn_rq_deep, tn_call; src/tempus/bees_tempus_bridge.silica: tbr; and
        // src/tempus/bees_tempus_frame.silica: kind, kind_at, why_refused_at), on values: nothing listens.
        // A value whose deepest term, the atom ok, is at depth d of the frame when the value is at depth 1: d - 1 lists.
        // Written as bytes, so that a frame nested deeper than the ceiling can be written too.
        static string Nest(int d) => string.Concat(Enumerable.Repeat("6c00000001", d - 1)) + "77026f6b" + string.Concat(Enumerable.Repeat("6a", d - 1));

        // #{t => call, args => ...}: enough for the walk, which is all KindAt reads
        static byte[] DeepCall(int d) => Hex.Parse("837400000002" + "770174" + "770463616c6c" + "770461726773" + Nest(d));

        static void Calls(string root)
        {
            T.Check("calls: a node that serves no call reads the request and names it M:F/A, or says with TRUST's words what is wrong (ruling NQ-25)", () =>
            {
                // the frames of trials/c13_tempus_node_csharp's walk: c.call_frame(b"r1", "erlang", "ok", [1]) and its cast
                var call = NodeChecks.ParseRequest(Frames.RequestFrame("call", T.B("r1"), "erlang", "ok", new Term[] { new TInt(1) }), 6, null);
                T.Eq(call.Code, 0); T.Eq(call.Kind, "call"); T.Eq(call.Mfa, "erlang:ok/1");
                var cast = NodeChecks.ParseRequest(Frames.RequestFrame("cast", T.B("r2"), "erlang", "ok", new Term[] { new TInt(1) }), 6, null);
                T.Eq(cast.Kind, "cast"); T.Eq(cast.Mfa, "erlang:ok/1");
                T.Eq(NodeChecks.ParseRequest(Frames.RequestFrame("call", T.B("1"), "m", "f", new Term[] { new TInt(2), new TInt(40) }), 6, null).Mfa, "m:f/2");
                T.Eq(NodeChecks.ParseRequest(Frames.RequestFrame("cast", T.B("1"), "m", "f", new Term[0]), 6, null).Mfa, "m:f/0");
                string What(params (string, Term)[] fields) => NodeChecks.ParseRequest(Etf.Encode(new TMap(fields)), 6, null).What;
                TBin rid = new TBin(T.B("r1"));
                T.Eq(What(("t", new TAtom("call")), ("req_id", rid), ("m", new TAtom("m")), ("f", new TAtom("f")), ("a", new TInt(0)), ("args", new TList())),
                     "t is not call or cast, or ver is not 1");
                T.Eq(What(("t", new TAtom("result")), ("ver", new TInt(1)), ("req_id", rid)), "t is not call or cast, or ver is not 1");
                T.Eq(What(("t", new TAtom("call")), ("ver", new TInt(1)), ("req_id", new TBin(new byte[17])), ("m", new TAtom("m")), ("f", new TAtom("f")), ("a", new TInt(0)), ("args", new TList())),
                     "req_id missing or not 1 to 16 bytes");
                T.Eq(What(("t", new TAtom("call")), ("ver", new TInt(1)), ("req_id", rid), ("m", new TBin(T.B("m"))), ("f", new TAtom("f")), ("a", new TInt(0)), ("args", new TList())),
                     "m or f is not an atom");
                T.Eq(What(("t", new TAtom("call")), ("ver", new TInt(1)), ("req_id", rid), ("m", new TAtom("m")), ("f", new TAtom("f")), ("a", new TInt(256)), ("args", new TList())),
                     "a is not an arity");
                T.Eq(What(("t", new TAtom("call")), ("ver", new TInt(1)), ("req_id", rid), ("m", new TAtom("m")), ("f", new TAtom("f")), ("args", new TList())),
                     "a is not an arity");
                T.Eq(What(("t", new TAtom("call")), ("ver", new TInt(1)), ("req_id", rid), ("m", new TAtom("m")), ("f", new TAtom("f")), ("a", new TInt(2)), ("args", new TList(new TInt(1)))),
                     "args is not a list of a elements");
                T.Eq(What(("t", new TAtom("call")), ("ver", new TInt(1)), ("req_id", rid), ("m", new TAtom("m")), ("f", new TAtom("f")), ("a", new TInt(0)), ("args", new TList()), ("opts", new TInt(1))),
                     "opts is not a map");
                T.Eq(What(("t", new TAtom("call")), ("ver", new TInt(1)), ("req_id", rid), ("m", new TAtom("m")), ("f", new TAtom("f")), ("a", new TInt(0)), ("args", new TList()), ("opts", new TMap())),
                     "request");
            });
            T.Check("calls: the nesting limit: tempus/2 keeps 6, a call, cast or result is walked with term_depth_max under the ceiling 128 (ruling NQ-28)", () =>
            {
                string K(byte[] b, int d) { string k = NodeChecks.KindAt(b, d, null, out string w); return k ?? "refused: " + w; }
                T.Eq(K(DeepCall(6), 6), "call", "depth 6 under 6");
                T.Eq(K(DeepCall(7), 6), "refused: too_deep", "depth 7 under 6");
                T.Eq(K(DeepCall(7), 12), "call", "depth 7 under 12");
                T.Eq(K(DeepCall(12), 12), "call", "depth 12 under 12");
                T.Eq(K(DeepCall(13), 12), "refused: too_deep", "depth 13 under 12");
                T.Eq(K(DeepCall(128), 128), "call", "depth 128 under the ceiling");
                T.Eq(K(DeepCall(129), 128), "refused: too_deep", "depth 129");
                T.Eq(K(DeepCall(3), 2), "refused: too_deep", "depth 3 under 2: a limit below 6");
                T.Eq(K(DeepCall(2), 2), "call", "depth 2 under 2");
                T.Eq(NodeChecks.KindOf(DeepCall(40), out _), "call", "the connection's walk takes a call under the ceiling");
                T.Eq(NodeChecks.WhyRefusedAt(DeepCall(13), 12, null), "too_deep");
                // a frame of tempus/2 nested 7 is refused at any limit: #{t => sample, store => tempus_edge, n => [[[[[[ok]]]]]]}
                Term n = new TAtom("ok");
                for (int i = 0; i < 6; i++) n = new TList(n);
                var sample = Etf.Encode(new TMap(("t", new TAtom("sample")), ("store", new TAtom("tempus_edge")), ("n", n)));
                T.Eq(K(sample, 128), "refused: too_deep", "a sample nested 7");
                T.Eq(K(sample, 6), "refused: too_deep", "a sample nested 7 under 6");
                // #{t => result, value => ...}, the atom at depth 11
                var result = Hex.Parse("837400000002" + "770174" + "7706726573756c74" + "770576616c7565" + Nest(11));
                T.Eq(K(result, 12), "result", "a result nested 11 under 12");
                T.Eq(K(result, 6), "refused: too_deep", "the same result under 6");
                // an atom the node does not hold, then one it holds because its call table names it
                var demo = Frames.TermRequestFrame("call", T.B("r1"), "demo", "relay", new Term[] { new TInt(1) });
                T.Eq(K(demo, 6), "refused: unknown_atom");
                var held = new CallTable(new[] { new ExportedFunction("demo", "relay", 1, null, x => x[0]) }).Atoms;
                T.Eq(NodeChecks.KindAt(demo, 6, held, out _), "call");
            });
            T.Check("calls: the forbidden guard, the specs and the bounds' words", () =>
            {
                T.Eq(ForbiddenGuard.Forbidden("erlang", "apply"), true); T.Eq(ForbiddenGuard.Forbidden("erlang", "ok"), false);
                T.Eq(ForbiddenGuard.Forbidden("os", "anything"), true); T.Eq(ForbiddenGuard.Forbidden("bees_x", "f"), true);
                T.Eq(ForbiddenGuard.Forbidden("tempus_x", "f"), true); T.Eq(ForbiddenGuard.Forbidden("demo", "relay"), false);
                var spec = PermissionSpec.Modules(new (string, IEnumerable<(string, int)>)[] { ("demo", new[] { ("relay", 1) }), ("calc", null) });
                T.Eq(spec.Permits("demo", "relay", 1), true); T.Eq(spec.Permits("demo", "relay", 2), false); T.Eq(spec.Permits("demo", "pass", 1), false);
                T.Eq(spec.Permits("calc", "add", 2), true); T.Eq(PermissionSpec.None.Permits("demo", "relay", 1), false); T.Eq(PermissionSpec.Any.Permits("x", "y", 0), true);
                T.Eq(new ServeLimits(-1, 1, 1, 1, 1, 1, 1).Why(), "score_limit is below 0");
                T.Eq(new ServeLimits(0, 4097, 1, 1, 1, 1, 1).Why(), "table_size is not 1 to 4096");
                T.Eq(new ServeLimits(0, 1, 1000001, 1, 1, 1, 1).Why(), "rate is not 1 to 1000000");
                T.Eq(new ServeLimits(0, 1, 1, 3600001, 1, 1, 1).Why(), "rate_interval_ms is not 1 to 3600000");
                T.Eq(new ServeLimits(0, 1, 1, 1, 65, 1, 1).Why(), "inflight_per_peer is not 1 to 64");
                T.Eq(new ServeLimits(0, 1, 1, 1, 1, 0, 1).Why(), "inflight_total is not 1 to 64");
                T.Eq(new ServeLimits(0, 1, 1, 1, 1, 1, 0).Why(), "call_timeout_ms is not 1 to 3600000");
                T.Eq(new ServeLimits(0, 4096, 1000000, 3600000, 64, 64, 3600000).Why(), null);
            });
            var a = Named.Identity("node", "tempus_edge", 1000, 2000, "127.0.0.1:24300").Descriptor();
            var b = Named.Identity("other", "tempus_edge", 1000, 3000, "127.0.0.1:24301").Descriptor();
            string A8 = a.Id8(), B8 = b.Id8();
            var fns = new CallTable(new[]
            {
                new ExportedFunction("demo", "relay", 1, args => args[0] is TInt ? null : "bad_variant", args => args[0]),
                new ExportedFunction("demo", "pass", 1, null, args => args[0]),
            }, new[] { "apply", "nosuch" });
            byte[] Req(string m, string f, Term arg) => Frames.TermRequestFrame("call", T.B("r1"), m, f, new[] { arg });
            var five = new TInt(5);
            var reply = Frames.ResultFrame(T.B("r1"), five);

            T.Check("calls: the table's checks in the bridge's order, with its events and words (the table actor of a node that serves calls)", () =>
            {
                var lines = new List<string>();
                var demoAny = PermissionSpec.Modules(new (string, IEnumerable<(string, int)>)[] { ("demo", null) });
                var st = new ServeTable(new ServeLimits(3, 4, 10, 1000, 1, 4, 2000), fns, t => t == "tempus_edge" ? demoAny : PermissionSpec.None, lines.Add, () => 0);
                var r1 = st.Request(Req("demo", "relay", five), a, "tempus_edge", 1, 1500);
                T.Eq(r1 != null && r1.Kind == "call" && r1.Mfa == "demo:relay/1" && r1.Args.Count == 1 && five.Equals(r1.Args[0]), true, "admitted");
                T.Eq(st.Outcome(r1, 0, reply), reply);
                var r2 = st.Request(Req("demo", "relay", five), a, "tempus_edge", 2, 1500);
                T.Eq(st.Request(Req("demo", "relay", five), a, "tempus_edge", 3, 1500), null);
                T.Eq(st.Outcome(r2, 1, null), null);
                T.Eq(st.Request(Req("demo", "nosuch", five), a, "tempus_edge", 4, 1500), null);
                var noVer = Etf.Encode(new TMap(("t", new TAtom("call")), ("req_id", new TBin(T.B("r1"))), ("m", new TAtom("demo")), ("f", new TAtom("relay")),
                    ("a", new TInt(1)), ("args", new TList(five))));
                T.Eq(st.Request(noVer, a, "tempus_edge", 5, 1500), null);
                T.Eq(st.Request(Req("demo", "relay", five), a, "tempus_edge", 6, 1500), null);
                T.Eq(st.Request(Req("erlang", "apply", new TAtom("ok")), b, "tempus_edge", 7, 1500), null);
                T.Eq(st.Request(Req("demo", "relay", new TAtom("ok")), b, "tempus_edge", 8, 1500), null);
                T.Eq(st.Request(Req("demo", "relay", five), b, "tempus_bridge", 9, 1500), null);
                T.Eq(st.ScoreOf(a.Id), 4L); T.Eq(st.ScoreOf(b.Id), 3L); T.Eq(st.InFlight, 0L);
                var want = new[]
                {
                    "[tempus audit] bridge_admitted peer=" + A8 + " call demo:relay/1 a1",
                    "[tempus audit] bridge_done peer=" + A8 + " answered a1",
                    "[tempus audit] bridge_admitted peer=" + A8 + " call demo:relay/1 a2",
                    "[tempus audit] bridge_inflight peer=" + A8 + " the peer's requests in flight are at their bound a3",
                    "[tempus audit] bridge_score peer=" + A8 + " raised to 1 by bridge_inflight a3",
                    "[tempus audit] user_code_error peer=" + A8 + " the function failed a2",
                    "[tempus audit] bridge_score peer=" + A8 + " raised to 2 a2",
                    "[tempus audit] permission_denied peer=" + A8 + " demo:nosuch/1 is not in the program a4",
                    "[tempus audit] bridge_score peer=" + A8 + " raised to 3 by permission_denied a4",
                    "[tempus audit] protocol_error peer=" + A8 + " t is not call or cast, or ver is not 1 a5",
                    "[tempus audit] bridge_score peer=" + A8 + " raised to 4 by protocol_error a5",
                    "[tempus audit] bridge_refused peer=" + A8 + " score 4 is above the limit 3 a6",
                    "[tempus audit] forbidden_mfa peer=" + B8 + " erlang:apply/1 a7",
                    "[tempus audit] bridge_score peer=" + B8 + " raised to 1 by forbidden_mfa a7",
                    "[tempus audit] protocol_error peer=" + B8 + " demo:relay/1: args refused bad_variant a8",
                    "[tempus audit] bridge_score peer=" + B8 + " raised to 2 by protocol_error a8",
                    "[tempus audit] permission_denied peer=" + B8 + " demo:relay/1 a9",
                    "[tempus audit] bridge_score peer=" + B8 + " raised to 3 by permission_denied a9",
                };
                T.Eq(string.Join("\n", lines), string.Join("\n", want));
            });
            T.Check("calls: the table's bounds in total and in time, its size, its expiry, and the connections' refusals (ruling NQ-19)", () =>
            {
                var lines = new List<string>();
                long ms = 0;
                var st = new ServeTable(new ServeLimits(10, 1, 2, 1000, 2, 1, 2000), fns, t => PermissionSpec.Any, lines.Add, () => ms);
                var r1 = st.Request(Req("demo", "relay", five), a, "tempus_edge", 1, 1500);
                T.Eq(st.Request(Req("demo", "relay", five), a, "tempus_edge", 2, 1500), null);
                T.Eq(st.Outcome(r1, 2, null), null);
                var r3 = st.Request(Req("demo", "relay", five), a, "tempus_edge", 3, 1500);
                T.Eq(st.Outcome(r3, 0, reply), reply);
                T.Eq(st.Request(Req("demo", "relay", five), a, "tempus_edge", 4, 1500), null);
                ms = 1000;
                var r5 = st.Request(Req("demo", "relay", five), a, "tempus_edge", 5, 1500);
                T.Eq(st.Outcome(r5, 0, null), null);
                var r6 = st.Request(Req("demo", "relay", five), b, "tempus_edge", 6, 1500);
                st.ConnRefused("protocol_error", a.Id, null, 7, 1500);
                st.ConnRefused("protocol_error", b.Id, null, 8, 1500);
                st.ConnRefused("admission_refused", null, a, 9, 1500);
                T.Eq(st.Outcome(r6, 0, reply), reply);
                st.ConnRefused("timeout", b.Id, null, 10, 2000);
                T.Eq(st.Count, 0);
                var want = new[]
                {
                    "[tempus audit] bridge_admitted peer=" + A8 + " call demo:relay/1 a1",
                    "[tempus audit] bridge_busy peer=" + A8 + " the bridge's requests in flight are at their bound a2",
                    "[tempus audit] timeout peer=" + A8 + " the call took longer than call_timeout_ms a1",
                    "[tempus audit] bridge_score peer=" + A8 + " raised to 1 a1",
                    "[tempus audit] bridge_admitted peer=" + A8 + " call demo:relay/1 a3",
                    "[tempus audit] bridge_done peer=" + A8 + " answered a3",
                    "[tempus audit] bridge_score peer=" + A8 + " lowered to 0 a3",
                    "[tempus audit] bridge_rate peer=" + A8 + " more than 2 requests in 1000 ms a4",
                    "[tempus audit] bridge_score peer=" + A8 + " raised to 1 by bridge_rate a4",
                    "[tempus audit] bridge_admitted peer=" + A8 + " call demo:relay/1 a5",
                    "[tempus audit] bridge_done peer=" + A8 + " the cast ran a5",
                    "[tempus audit] bridge_score peer=" + A8 + " lowered to 0 a5",
                    "[tempus audit] bridge_table_full peer=" + A8 + " dropped: its token expires first a6",
                    "[tempus audit] bridge_admitted peer=" + B8 + " call demo:relay/1 a6",
                    "[tempus audit] bridge_score peer=" + B8 + " raised to 1 by protocol_error a8",
                    "[tempus audit] bridge_table_full peer=" + B8 + " dropped: its token expires first a9",
                    "[tempus audit] bridge_score peer=" + A8 + " raised to 1 by admission_refused a9",
                    "[tempus audit] bridge_done peer=" + B8 + " answered a6",
                    "[tempus audit] bridge_forgot peer=" + A8 + " its token has expired a10",
                };
                T.Eq(string.Join("\n", lines), string.Join("\n", want));
            });
            T.Check("calls: the caller's rules: a lost callee is removed, a close after the request was sent is not, and the pick (ruling NQ-24)", () =>
            {
                T.Eq(TempusNode.CallLost("connect_failed", false, false), true);
                T.Eq(TempusNode.CallLost("admission_refused", false, false), true);
                T.Eq(TempusNode.CallLost("key_rotated_sent", false, false), true);
                T.Eq(TempusNode.CallLost("timeout", false, false), true);
                T.Eq(TempusNode.CallLost("timeout", true, false), true);
                T.Eq(TempusNode.CallLost("closed_by_peer", true, false), false);
                T.Eq(TempusNode.CallLost("protocol_error", true, false), false);
                T.Eq(TempusNode.CallLost("internal_error", false, false), false);
                T.Eq(TempusNode.CallLost(null, false, true), false);
                var sample = new[] { new Entry(0, a), new Entry(3, b) };
                T.Eq(TempusNode.PickPeer(sample, 0).Id, a.Id); T.Eq(TempusNode.PickPeer(sample, 3).Id, b.Id); T.Eq(TempusNode.PickPeer(sample, -2).Id, a.Id);
                T.Eq(TempusNode.PickPeer(new Entry[0], 5), null);
            });
            T.Check("calls: a node that serves calls is refused at its start for its bounds or a role other than edge, with one line, and nothing starts", () =>
            {
                var store = new StoreConfig(4, 3, 1000);
                var small = new StoreConfig(4, 2, 1000);
                var one = new[] { new SentinelAddress("127.0.0.1", 24301, "s1") };
                var wl = new[] { new KeyValuePair<string, byte[]>("s1", Named.Pub("sentinel")) };
                var me = Named.Identity("node", "tempus_edge", 1000, 2000, "127.0.0.1:24300");
                var edge = new TempusConfig("edge", "127.0.0.1", 24300, one, store, small, small, T.B("k1"), new byte[2592], wl, 2000, 2, 10000, "follow", null, "pause", 1000, 200, 800,
                    edgeSpec: PermissionSpec.Any, termDepthMax: 12);
                var sentinel = new TempusConfig("sentinel", "127.0.0.1", 24300, new SentinelAddress[0], store, small, small, T.B("k1"), new byte[2592], wl, 2000, 2, 10000, "follow", null, "pause",
                    1000, 200, 800);
                var good = new ServeLimits(3, 16, 10, 1000, 2, 8, 2000);
                string Refused(TempusConfig c, ServeLimits l)
                {
                    var lines = new Lines();
                    try { TempusNode.Serve(c, me, fns, l, null, TestEnvironment.Of(new TestClock(1500), new ManualTimers(), new long[0], lines)); return "started"; }
                    catch (ServeRefused e) { T.Eq(lines.Snapshot().Count, 1); T.Eq(lines.Snapshot()[0], "serve: boot refused: " + e.Why); return e.Why; }
                }
                T.Eq(Refused(edge, new ServeLimits(3, 0, 10, 1000, 2, 8, 2000)), "table_size is not 1 to 4096");
                T.Eq(Refused(sentinel, good), "the TEMPUS identity's type is not edge");
            });
        }

        // ---------------------------------------------------------------- who called: CallRequest.PeerId and PeerType
        static int FreePort()
        {
            var l = new System.Net.Sockets.TcpListener(System.Net.IPAddress.Loopback, 0);
            l.Start();
            int p = ((System.Net.IPEndPoint)l.LocalEndpoint).Port;
            l.Stop();
            return p;
        }

        static void WhoCalled(string root)
        {
            T.Check("who called: each CallRequest carries the admitted caller's peer id (SHA-512 of its key, 64 bytes) and its token's type; a peer whose advert claims another's id is refused at admission and never reaches the application", () =>
            {
                // B a tempus node that serves demo:add/2 and keeps every request it is handed; A and C call it with the client
                int port = FreePort();
                var b = Named.Identity("node", "tempus_edge", 1000, 3000, "127.0.0.1:" + port);
                var a = Named.Identity("x1", "tempus_edge", 1000, 3000, "127.0.0.1:1");
                var c = Named.Identity("other", "tempus_edge", 1000, 3000, "127.0.0.1:2");
                var producerPub = Fixtures.Key(0).Pub;
                var one = new[] { new SentinelAddress("127.0.0.1", FreePort(), "s1") };
                var wl = new[] { new KeyValuePair<string, byte[]>("s1", Named.Pub("sentinel")) };
                var store = new StoreConfig(4, 3, 1000);
                var small = new StoreConfig(4, 2, 1000);
                var config = new TempusConfig("edge", "127.0.0.1", port, one, store, small, small, T.B("k1"), producerPub, wl, 3000, 4, 10000, "follow", null, "pause",
                    1000, 200, 800, edgeSpec: PermissionSpec.Any, termDepthMax: 6);
                var add = new ExportedFunction("demo", "add", 2, xs => xs.All(x => x is TInt) ? null : "bad_variant",
                    xs => new TInt(((TInt)xs[0]).Value + ((TInt)xs[1]).Value));
                var handed = new List<NodeEvent.CallRequest>();
                var lines = new Lines();
                using var node = TempusNode.Serve(config, b, new CallTable(new[] { add }), new ServeLimits(100, 16, 1000, 60000, 4, 8, 2000), (_, e) =>
                {
                    if (e is NodeEvent.CallRequest rq) { lock (handed) handed.Add(rq); rq.Run(); }
                }, TestEnvironment.Of(new TestClock(1500), new ManualTimers(), new long[] { 0, 1, 2, 3 }, lines));
                T.Eq(lines.Await("listening on") != null, true);
                var verifier = new Verifier(producerPub, T.B("k1"), () => 1500, 10, new byte[0][]);
                var settings = new Settings(5000, 3);
                var args = new Term[] { new TInt(1), new TInt(2) };
                Outcome Send(Identity who, Request rq) => Client.Dial("127.0.0.1:" + port, b.Pub, who, verifier, rq, settings);
                T.Eq(Send(a, new Request.Call(T.B("r1"), "demo", "add", args, EtfProfile.Trust)).What, "reply");
                T.Eq(Send(a, new Request.Call(T.B("r2"), "demo", "add", args, EtfProfile.Trust)).What, "reply");
                T.Eq(Send(c, new Request.Call(T.B("r3"), "demo", "add", args, EtfProfile.Trust)).What, "reply");
                T.Eq(Send(a, new Request.Cast(T.B("r4"), "demo", "add", args, EtfProfile.Trust)).What, "closed");
                T.Eq(lines.Await("bridge_done .* the cast ran") != null, true);
                List<NodeEvent.CallRequest> h;
                lock (handed) h = new List<NodeEvent.CallRequest>(handed);
                T.Eq(h.Count, 4);
                T.Eq(Hex.Of(h[0].PeerId), Hex.Of(Crypto.Sha512(a.Pub)));           // the SHA-512 of the caller's public key
                T.Eq(h[0].PeerId.Length, 64);
                T.Eq(Hex.Of(h[1].PeerId), Hex.Of(h[0].PeerId));                    // the same peer, the same id
                T.Eq(Hex.Of(h[2].PeerId), Hex.Of(c.PeerId));
                T.Eq(Hex.Of(h[2].PeerId) == Hex.Of(h[0].PeerId), false);           // another peer, another id
                T.Eq(string.Join(",", h.Select(x => x.PeerType).Distinct()), "tempus_edge");
                T.Eq(h[3].Kind + " " + Hex.Of(h[3].PeerId) + " " + h[3].PeerType, "cast " + Hex.Of(a.PeerId) + " tempus_edge");   // a cast carries them too
                // C claims A's id in its advert: refused at admission, never handed to the application
                var d = c.Descriptor();
                var forged = Client.DialWithAdvert("127.0.0.1:" + port, b.Pub, c, new Descriptor(a.PeerId, d.Pub, d.Addr, d.Token), verifier,
                    new Request.Call(T.B("r5"), "demo", "add", args, EtfProfile.Trust), settings);
                T.Eq(forged.What == "reply", false);
                // the audit line names the PROVEN caller (the SHA-512 of the key of its handshake), never the id it claimed
                string a16 = Hex.Of(a.PeerId, 8), c16 = Hex.Of(c.PeerId, 8);
                T.Eq(lines.Await("^\\[tempus audit\\] admission_refused peer=" + c16 + " id is not the SHA-512 of pub a5$") != null, true);
                // a forger whose advert carries another peer's key as well: the binding refuses it, and names the forger
                var ad = a.Descriptor();
                var bound = Client.DialWithAdvert("127.0.0.1:" + port, b.Pub, c, new Descriptor(a.PeerId, ad.Pub, ad.Addr, ad.Token), verifier,
                    new Request.Call(T.B("r6"), "demo", "add", args, EtfProfile.Trust), settings);
                T.Eq(bound.What == "reply", false);
                T.Eq(lines.Await("^\\[tempus audit\\] binding_refused peer=" + c16 + " the advert's pub is not the key of the handshake a6$") != null, true);
                T.Eq(lines.Snapshot().Any(l => l.Contains("_refused peer=" + a16)), false, string.Join("\n", lines.Snapshot()));
                T.Eq(lines.Snapshot().Count(l => l.Contains("pq_established peer=- ")), 6);   // the session's own line names nobody
                System.Threading.Thread.Sleep(200);
                lock (handed) T.Eq(handed.Count, 4);
            });
        }

        // ---------------------------------------------------------------- a call is dialed to the callee's key
        static void ExpectedPeer(string root)
        {
            T.Check("a call is dialed to the callee's key: at the callee's address another node answers the connection and completes no handshake, the callee is removed, the other node learns nothing; a call to the node at its own address is answered", () =>
            {
                // S a sentinel; D a tempus node that serves demo:add/2; B a tempus node that advertises D's address; A the caller
                int ps = FreePort(), pd = FreePort(), pb = FreePort(), pa = FreePort();
                var s = Named.Identity("sentinel", "tempus_sentinel", 1000, 3000, "127.0.0.1:" + ps);
                var d = Named.Identity("node", "tempus_edge", 1000, 3000, "127.0.0.1:" + pd);
                var b = Named.Identity("x1", "tempus_edge", 1000, 3000, "127.0.0.1:" + pd);
                var a = Named.Identity("other", "tempus_edge", 1000, 3000, "127.0.0.1:" + pa);
                var producerPub = Fixtures.Key(0).Pub;
                var one = new[] { new SentinelAddress("127.0.0.1", ps, "s1") };
                var wl = new[] { new KeyValuePair<string, byte[]>("s1", Named.Pub("sentinel")) };
                var store = new StoreConfig(4, 3, 1000);
                var small = new StoreConfig(4, 2, 1000);
                TempusConfig Config(string role, int port, bool serves) => new TempusConfig(role, "127.0.0.1", port, role == "sentinel" ? new SentinelAddress[0] : one,
                    store, small, small, T.B("k1"), producerPub, wl, 3000, 4, 10000, "follow", null, "pause", 1000, 200, 800,
                    edgeSpec: serves ? PermissionSpec.Any : null, termDepthMax: serves ? 6 : (int?)null);
                NodeEnvironment Env(Lines l) => TestEnvironment.Of(new TestClock(1500), new ManualTimers(), new long[] { 0, 1, 2, 3 }, l);
                var add = new ExportedFunction("demo", "add", 2, xs => xs.All(x => x is TInt) ? null : "bad_variant",
                    xs => new TInt(((TInt)xs[0]).Value + ((TInt)xs[1]).Value));
                var handed = new List<NodeEvent.CallRequest>();
                Lines ls = new Lines(), ld = new Lines(), lb = new Lines(), la = new Lines();
                using var sn = TempusNode.Start(Config("sentinel", ps, false), s, (_, _) => { }, Env(ls));
                T.Eq(ls.Await("^join: no sentinel is configured$") != null, true);
                using var dn = TempusNode.Serve(Config("edge", pd, true), d, new CallTable(new[] { add }), new ServeLimits(100, 16, 1000, 60000, 4, 8, 2000), (_, e) =>
                {
                    if (e is NodeEvent.CallRequest rq) { lock (handed) handed.Add(rq); rq.Run(); }
                }, Env(ld));
                T.Eq(ld.Await("^join: done$") != null, true);
                using var bn = TempusNode.Start(Config("edge", pb, false), b, (_, _) => { }, Env(lb));
                T.Eq(lb.Await("^join: done$") != null, true);
                using var an = TempusNode.Start(Config("edge", pa, false), a, (_, _) => { }, Env(la));
                T.Eq(la.Await("^join: done$") != null, true);
                var held = an.ViewOf("tempus_edge").Result.Select(e => e.D).FirstOrDefault(x => Hex.Of(x.Id) == Hex.Of(b.PeerId));
                T.Eq(held != null, true);                                            // A holds B
                T.Eq(held.AddrText(), "127.0.0.1:" + pd);                            // at D's address
                var args = new Term[] { new TInt(1), new TInt(2) };
                var o = an.Call("tempus_edge", held, Frames.TermRequestFrame("call", T.B("x1"), "demo", "add", args)).Result;
                // D answers the TCP connection but does not hold B's key, so the handshake fails: no session, no advert, no request
                T.Eq(o.Answered + " " + o.Why + " " + o.Removed, "False connect_failed True");
                string b8 = Hex.Of(b.PeerId).Substring(0, 8), a8 = Hex.Of(a.PeerId).Substring(0, 8);
                T.Eq(la.Await("^call: " + b8 + " closed, connect_failed d\\d+$") != null, true);
                T.Eq(la.Await("^call: " + b8 + " is removed from the tempus_edge store$") != null, true);
                T.Eq(an.ViewOf("tempus_edge").Result.Any(e => Hex.Of(e.D.Id) == Hex.Of(b.PeerId)), false);   // gone from A's store
                System.Threading.Thread.Sleep(200);
                lock (handed) T.Eq(handed.Count, 0);                                 // D's application was handed nothing
                T.Eq(ld.Snapshot().Any(l => l.Contains("bridge_")), false);          // D's table saw nothing: no score
                T.Eq(ld.Snapshot().Any(l => l.Contains("admitted peer=" + a8)), false);  // and A was never admitted there
                T.Eq(ld.Await("^\\[tempus audit\\] pq_refused peer=- ") != null, true);
                var right = an.Call("tempus_edge", d.Descriptor(), Frames.TermRequestFrame("call", T.B("x2"), "demo", "add", args)).Result;
                T.Eq(right.Answered, true);
                lock (handed) T.Eq(handed.Count, 1);
            });
        }

        public static int Run(string root, string cases)
        {
            Models(cases);
            ClockGolden(root);
            Configuration(root);
            Admission(root);
            Calls(root);
            WhoCalled(root);
            ExpectedPeer(root);
            Console.WriteLine("[csharp node tests] " + T.Passed + " passed, " + T.Failed + " failed");
            return T.Failed == 0 ? 0 : 1;
        }
    }
}
