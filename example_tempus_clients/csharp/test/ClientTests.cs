// Tests of the client half of the C# extension, run by a plain Main (no test library is needed):
//
//   make -C example_tempus_clients/csharp test
//
// Group 1, the frames golden: trials/t2_tempus_frames prints, for every frame and token it writes or mutates, a line
// `NAME hex HEX` and a line `NAME read: ...` saying what the Silica reader made of it. These tests build the same
// frames and tokens from the same inputs and require the same bytes, and read every HEX and require the same verdict.
// Group 2, the codec on its own, and its Term profile (test/TermProfileTests.cs: the terms BEES's Silica codec carries,
// against the bytes term_to_binary/1 writes, and TRUST's call and result frames with terms of any shape). Group 3, the
// TEST ONLY identities and tokens: ML-KEM-1024 keys and an ML-DSA-87 producer from fixed seeds, a key file, a real
// token and every way it is refused, the channel binding and the whitelist rule. Group 4, the client against itself
// over PQNoise sessions (tempus/2) on 127.0.0.1, a port the system assigns: admission both ways and every request,
// each refusal cause, key_rotated, the channel binding, and the session's refusals. No Silica program runs.
// Every line printed is the same on every run.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Text.RegularExpressions;
using Bees.Tempus;
using Bees.Tempus.Testing;

namespace Bees.Tempus.Tests
{
    static class T
    {
        public static int Passed, Failed;

        public static void Check(string name, Action block)
        {
            try { block(); Passed += 1; Console.WriteLine("ok    " + name); }
            catch (Exception e) { Failed += 1; Console.WriteLine("FAIL  " + name + ": " + e.GetType().Name + ": " + e.Message); }
        }

        public static string S(object o)
        {
            switch (o)
            {
                case null: return "null";
                case byte[] b: return Hex.Of(b);
                case string s: return s;
                case System.Collections.IEnumerable e: return "[" + string.Join(", ", e.Cast<object>().Select(S)) + "]";
                default: return o.ToString();
            }
        }

        public static void Eq(object a, object b, string what = "")
        {
            if (S(a) != S(b)) throw new Exception(what + ": got " + S(a) + ", wanted " + S(b));
        }

        public static void RefusedWith(string why, Action block)
        {
            try { block(); }
            catch (Refused e)
            {
                if (why != null && !e.Why.Contains(why)) throw new Exception("refused with \"" + e.Why + "\", wanted \"" + why + "\"");
                return;
            }
            throw new Exception("not refused" + (why != null ? ", wanted \"" + why + "\"" : ""));
        }

        public static byte[] B(string s) => Encoding.UTF8.GetBytes(s);
        public static byte[] Rep(char ch, int n) => Enumerable.Repeat((byte)ch, n).ToArray();
        public static List<string> Goldens(string leaf, string pattern) =>
            Directory.GetFiles(leaf).Where(p => Regex.IsMatch(Path.GetFileName(p), pattern)).OrderBy(p => p, StringComparer.Ordinal).ToList();
    }

    static class ClientTests
    {
        // ---------------------------------------------------------------- group 1: the fixed values of trials/t2_tempus_frames
        const string Addr = "127.0.0.1:22801";
        static readonly byte[] Sig = T.Rep('S', Crypto.SigBytes);
        static readonly byte[] Pub = T.Rep('p', Crypto.PubBytes);
        static readonly byte[] Tok = Crypto.Concat(Sig, Fixtures.TokenPayload("k1", Pub, "tempus_edge", 1000, 2000));
        const int ShuffleLength = 3;
        // what the Silica library does not read and this extension does not either: the frames of the test unit
        static readonly HashSet<string> TestFrames = new HashSet<string> { "tick", "clock", "clock of no time", "clock with a later reading", "clock before -1", "clock whose wait is 0" };

        static Descriptor Desc(byte[] id, byte[] pub = null, string addr = Addr, byte[] token = null) => new Descriptor(id, pub ?? Pub, T.B(addr), token ?? Tok);
        static Entry Peer(char ch, int age) => new Entry(age, Desc(T.Rep(ch, 64)));

        static List<(string, byte[])> Built()
        {
            var three = new[] { Peer('A', 0), Peer('B', 7), Peer('C', 65535) };
            var four = new[] { Peer('D', 1) }.Concat(three).ToArray();
            Entry[] One(Descriptor d) => new[] { new Entry(0, d) };
            byte[] Token(string kid, byte[] sub, string typ, long nbf, long exp) => Crypto.Concat(Sig, Fixtures.TokenPayload(kid, sub, typ, nbf, exp));
            return new List<(string, byte[])>
            {
                ("advert", Frames.Advert(Desc(T.Rep('A', 64)))),
                ("key_rotated", Frames.KeyRotated(T.B("k2"))),
                ("shuffle", Frames.Shuffle("tempus_edge", three)),
                ("shuffle_reply", Frames.ShuffleReply("tempus_bridge", new Entry[0])),
                ("sample", Frames.Sample("tempus_sentinel", 2)),
                ("sample_reply", Frames.SampleReply("tempus_sentinel", new[] { Peer('B', 7) })),
                ("token", Tok),
                ("token of a bridge", Token("producer-key-2026", T.Rep('q', 1568), "tempus_bridge", 0, 1763424300)),
                ("token whose exp is not after nbf", Token("k1", Pub, "tempus_edge", 2000, 2000)),
                ("token with a 1567-byte sub", Token("k1", T.Rep('p', 1567), "tempus_edge", 1000, 2000)),
                ("token with an empty kid", Token("", Pub, "tempus_edge", 1000, 2000)),
                ("token with a 65-byte kid", Token(new string('k', 65), Pub, "tempus_edge", 1000, 2000)),
                ("shuffle of four entries, shuffle length three", Frames.Shuffle("tempus_edge", four)),
                ("entry of age 65536", Frames.Shuffle("tempus_edge", new[] { Peer('A', 65536) })),
                ("entry with a 63-byte id", Frames.Shuffle("tempus_edge", One(Desc(T.Rep('A', 63))))),
                ("entry with a 1567-byte pub", Frames.Shuffle("tempus_edge", One(Desc(T.Rep('A', 64), pub: T.Rep('p', 1567))))),
                ("entry with a 2-byte addr", Frames.Shuffle("tempus_edge", One(Desc(T.Rep('A', 64), addr: "a:")))),
                ("entry with a 262-byte addr", Frames.Shuffle("tempus_edge", One(Desc(T.Rep('A', 64), addr: new string('a', 262))))),
                ("entry with a 4627-byte token", Frames.Shuffle("tempus_edge", One(Desc(T.Rep('A', 64), token: Sig)))),
                ("advert with a 65-byte id", Frames.Advert(Desc(T.Rep('A', 65)))),
                ("sample of 0", Frames.Sample("tempus_edge", 0)),
                ("sample of 4, shuffle length three", Frames.Sample("tempus_edge", 4)),
                ("kid of no bytes", Frames.KeyRotated(new byte[0])),
            };
        }

        // name -> (bytes, the Silica reader's text) from one output of the frames trial
        static List<(string Name, byte[] Data, string Text)> Parse(string path)
        {
            var hexes = new List<(string, byte[])>();
            var reads = new Dictionary<string, string>();
            foreach (var line in File.ReadAllLines(path))
            {
                int at;
                // a run of 8 or more equal bytes is written [N*HH] (trials/t2_tempus_frames/frames.silica)
                if ((at = line.IndexOf(" hex ", StringComparison.Ordinal)) >= 0)
                    hexes.Add((line.Substring(0, at), Hex.Parse(Regex.Replace(line.Substring(at + 5), @"\[(\d+)\*([0-9a-f]{2})\]", m => string.Concat(Enumerable.Repeat(m.Groups[2].Value, int.Parse(m.Groups[1].Value)))))));
                else if (line.EndsWith(" hex")) hexes.Add((line.Substring(0, line.Length - 4), new byte[0]));
                else if ((at = line.IndexOf(" read: ", StringComparison.Ordinal)) >= 0) reads[line.Substring(0, at)] = line.Substring(at + 7);
            }
            return hexes.Select(h => (h.Item1, h.Item2, reads[h.Item1])).ToList();
        }

        static string Accepts(string name, byte[] data)
        {
            try
            {
                if (name.StartsWith("token")) Frames.ReadToken(data); else Frames.ReadBody(data, ShuffleLength);
                return null;
            }
            catch (Refused e) { return e.Why; }
        }

        static void FramesGolden(string root)
        {
            string leaf = Path.Combine(root, "trials", "t2_tempus_frames");
            var goldens = T.Goldens(leaf, @"^frames\..*\.scout$");
            T.Check("frames golden: there is a recorded output to compare with", () => { if (goldens.Count == 0) throw new Exception("no frames.*.scout in " + leaf); });
            foreach (var path in goldens)
            {
                string name = Path.GetFileName(path);
                var seen = Parse(path);
                byte[] Of(string n) => seen.First(s => s.Name == n).Data;
                T.Check("frames golden " + name + ": the same bytes from the same inputs (" + Built().Count + " frames and tokens)", () =>
                {
                    foreach (var (n, data) in Built())
                    {
                        if (!seen.Any(s => s.Name == n)) throw new Exception("no line for " + n);
                        T.Eq(Hex.Of(data), Hex.Of(Of(n)), n);
                    }
                });
                T.Check("frames golden " + name + ": the same verdict on every frame the library reads", () =>
                {
                    int n = 0;
                    foreach (var s in seen)
                    {
                        if (TestFrames.Contains(s.Name) || s.Name == "done") continue;
                        bool silicaOk = !s.Text.Contains("refused");
                        string why = Accepts(s.Name, s.Data);
                        if ((why == null) != silicaOk) throw new Exception(s.Name + ": Silica says \"" + s.Text + "\", C# says \"" + (why ?? "accepted") + "\"");
                        n += 1;
                    }
                    if (n < 37) throw new Exception("only " + n + " frames compared");
                });
                T.Check("frames golden " + name + ": the test unit's frames (tick, clock) and their answer (done) are frames of no kind to this extension", () =>
                {
                    foreach (var f in TestFrames.Concat(new[] { "done" })) T.Eq(Accepts(f, Of(f)), "unknown kind", f);
                });
                T.Check("frames golden " + name + ": the same fields read", () =>
                {
                    var b = (Body.Entries)Frames.ReadBody(Of("shuffle"), ShuffleLength);
                    T.Eq(b.Name + " " + b.Store, "shuffle tempus_edge");
                    T.Eq(b.List.Select(e => e.Age + " " + Encoding.ASCII.GetString(e.D.Id, 0, 4)), new[] { "0 AAAA", "7 BBBB", "65535 CCCC" });
                    var t = Frames.ReadToken(Of("token"));
                    T.Eq(new object[] { Encoding.ASCII.GetString(t.Kid), t.Typ, t.Nbf, t.Exp, t.Payload.Length }, new object[] { "k1", "tempus_edge", 1000L, 2000L, 1634 });
                    T.Eq(t.Sig.Length, 4627);
                    // the two frames tempus/1 had for a proof of possession are refused by both readers
                    foreach (var gone in new[] { "a pop_challenge of tempus/1", "a pop_response of tempus/1" })
                    {
                        if (!seen.First(x => x.Name == gone).Text.Contains("refused")) throw new Exception(gone + ": the Silica reader accepts it");
                        T.Eq(Accepts(gone, Of(gone)), "unknown kind", gone);
                    }
                    var s = (Body.Sample)Frames.ReadBody(Of("sample"), ShuffleLength);
                    T.Eq(s.Store + " " + s.N, "tempus_sentinel 2");
                    var a = (Body.Advert)Frames.ReadBody(Of("advert"), ShuffleLength);
                    T.Eq(a.D.AddrText(), Addr);
                });
            }
        }

        // ---------------------------------------------------------------- group 2: the codec on its own
        static void Codec()
        {
            T.Check("codec: every frame decodes and encodes to the same bytes", () =>
            {
                foreach (var (name, data) in Built()) if (!name.StartsWith("token")) T.Eq(Hex.Of(Etf.Encode(Etf.Decode(data))), Hex.Of(data), name);
            });
            T.Check("codec: map keys are written in the byte order of their names", () =>
            {
                string body = Encoding.Latin1.GetString(Frames.Sample("tempus_edge", 1));
                int n = body.IndexOf("w\u0001n", StringComparison.Ordinal), s = body.IndexOf("w\u0005store", StringComparison.Ordinal), t = body.IndexOf("w\u0001t", StringComparison.Ordinal);
                if (!(n >= 0 && n < s && s < t)) throw new Exception("order n=" + n + " store=" + s + " t=" + t);
                // whatever order the caller gives the keys in
                T.Eq(Hex.Of(Etf.Encode(new TMap(("t", new TAtom("x")), ("b", new TInt(1)), ("ab", new TInt(2)), ("a", new TInt(3))))),
                    Hex.Of(Etf.Encode(new TMap(("a", new TInt(3)), ("ab", new TInt(2)), ("b", new TInt(1)), ("t", new TAtom("x"))))));
            });
            T.Check("codec: integers 0 to 255 as tag 97, larger ones that fit 32 bits as tag 98, an empty list as tag 106 alone", () =>
            {
                T.Eq(Hex.Of(Etf.Encode(new TInt(255))), "8361ff"); T.Eq(Hex.Of(Etf.Encode(new TInt(256))), "836200000100"); T.Eq(Hex.Of(Etf.Encode(new TInt(-1))), "8362ffffffff");
                T.Eq(Hex.Of(Etf.Encode(new TInt(4000000000))), "836e0400" + "00286bee"); T.Eq(Hex.Of(Etf.Encode(new TList(new Term[0]))), "836a");
                T.Eq(((TInt)Etf.Decode(Etf.Encode(new TInt(4000000000)))).Value, 4000000000L);
            });
            T.Check("codec: a frame is its body after a 4-byte length, most significant byte first", () =>
            {
                T.Eq(Hex.Of(Frames.Frame(Frames.Sample("tempus_edge", 1)), 4), "0000002a");
                T.Eq(Frames.Sample("tempus_edge", 1).Length, 42);
            });
            T.Check("codec: the reader's refusals", () =>
            {
                string sample = Hex.Of(T.B("sample"));
                T.RefusedWith("truncated", () => Frames.ReadBody(new byte[0], 3));
                T.RefusedWith("bad_version", () => Frames.ReadBody(Hex.Parse("82"), 3));
                T.RefusedWith("trailing_bytes", () => Frames.ReadBody(Crypto.Concat(Frames.Sample("tempus_edge", 1), new byte[1]), 3));
                T.RefusedWith("bad_tag", () => Frames.ReadBody(Hex.Parse("836800"), 3));
                T.RefusedWith("bad_tag", () => Frames.ReadBody(Hex.Parse("83740000000161016101"), 3));
                T.RefusedWith("duplicate_field", () => Frames.ReadBody(Hex.Parse("8374000000027701747706" + sample + "7701747706" + sample), 3));
                T.RefusedWith("unknown_field", () => Frames.ReadBody(Etf.Encode(new TMap(("t", new TAtom("sample")), ("store", new TAtom("tempus_edge")), ("n", new TInt(1)), ("x", new TInt(1)))), 3));
                T.RefusedWith("missing_field", () => Frames.ReadBody(Etf.Encode(new TMap(("t", new TAtom("sample")), ("store", new TAtom("tempus_edge")))), 3));
                T.RefusedWith("too_deep", () => Etf.Decode(Hex.Parse("83" + string.Concat(Enumerable.Repeat("6c00000001", 8)) + string.Concat(Enumerable.Repeat("6a", 9)))));
                T.RefusedWith("not UTF-8", () => Frames.ReadBody(Hex.Parse("8374000000017701747702c328"), 3));
                T.RefusedWith("too_large", () => Etf.Decode(new byte[Etf.FrameMax + 1]));
            });
            T.Check("codec: TRUST's call and cast frames are the bytes the Python example writes, and its result is read", () =>
            {
                T.Eq(Hex.Of(Frames.RequestFrame("call", T.B("p2"), "demo", "add", new Term[] { new TInt(2), new TInt(3) })),
                    "83740000000877016161027704617267736c00000002610261036a770166770361646477016d770464656d6f77046f707473740000000077067265715f69646d000000027032770174770463616c6c77037665726101");
                T.Eq(Hex.Of(Frames.RequestFrame("cast", T.B("p7"), "demo", "note", new Term[] { new TInt(7) })),
                    "83740000000877016161017704617267736c0000000161076a77016677046e6f746577016d770464656d6f77046f707473740000000077067265715f69646d00000002703777017477046361737477037665726101");
                var r = (Body.Result)Frames.ReadBody(Hex.Parse("83740000000477067265715f69646d0000000270327701747706726573756c74770576616c7565610577037665726101"), 3);
                T.Eq(Encoding.ASCII.GetString(r.ReqId) + " " + ((TInt)r.Value).Value, "p2 5");
            });
            T.Check("codec: the identifier of a key is its SHA-512", () =>
            {
                T.Eq(Crypto.PeerId(Pub).Length, 64);
                T.Eq(Hex.Of(Crypto.PeerId(T.B("abc"))), "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f");
            });
        }

        // ---------------------------------------------------------------- group 3: the TEST ONLY identities and tokens
        static void Identities()
        {
            var producer = Fixtures.Key(0);
            var producerPub = producer.Pub;
            T.Check("identities: a key from a seed is the same key on every run, and the key the Python test support makes from that seed", () =>
            {
                var a = Fixtures.IdentityKeyOf(32);
                T.Eq(a.Pub.Length, 1568);
                T.Eq(Hex.Of(a.Pub), Hex.Of(Fixtures.IdentityKeyOf(32).Pub));
                T.Eq(Hex.Of(Fixtures.Key(0).Pub), Hex.Of(producerPub));
                T.Eq(producerPub.Length, 2592);
                // the first 16 bytes of the SHA-512 of each key, as example_tempus_clients/python/testing computes them
                T.Eq(Hex.Of(Crypto.PeerId(a.Pub), 16), "2903fe0a51b89b6245b2b8d43428c2f2");
                T.Eq(Hex.Of(Crypto.Sha512(producerPub), 16), "31ff0591a266672f9c8fcf07bab8a437");
                var me = new Identity(a, Fixtures.MakeToken(producer, "k1", a.Pub, "tempus_edge", 1000, 2000), Addr);
                T.Eq(Hex.Of(me.PeerId), Hex.Of(Crypto.PeerId(a.Pub)));
            });
            T.Check("identities: a new key is written as a PEM file only its owner may read, and read again; a file that is no key is refused", () =>
            {
                string dir = Path.Combine(Path.GetTempPath(), "bees-tempus-test-" + Guid.NewGuid().ToString("N"));
                Directory.CreateDirectory(dir);
                try
                {
                    var key = IdentityKey.Generate();
                    var other = IdentityKey.Generate();
                    if (key.Pub.AsSpan().SequenceEqual(other.Pub)) throw new Exception("two new keys are the same key");
                    string path = Path.Combine(dir, "key.pem");
                    key.WritePem(path);
                    T.Eq(File.GetUnixFileMode(path), UnixFileMode.UserRead | UnixFileMode.UserWrite);
                    if (!File.ReadAllText(path).StartsWith("-----BEGIN PRIVATE KEY-----")) throw new Exception("not a PKCS#8 PEM file");
                    // the seed form of PKCS#8: 86 bytes, which every reader takes (the Python extension's reads no other)
                    string b64 = string.Concat(File.ReadAllLines(path).Where(l => !l.StartsWith("-----")));
                    var der = Convert.FromBase64String(b64);
                    T.Eq(der.Length + " " + Hex.Of(der, 22), "86 3054020100300b060960864801650304040304428040");
                    // a key made from a seed is written with that seed, and read again as the same key
                    string seeded = Path.Combine(dir, "seeded.pem");
                    Fixtures.IdentityKeyOf(32).WritePem(seeded);
                    var again = Convert.FromBase64String(string.Concat(File.ReadAllLines(seeded).Where(l => !l.StartsWith("-----"))));
                    T.Eq(Hex.Of(again.AsSpan(22).ToArray()), Hex.Of(Fixtures.Seed(32)));
                    T.Eq(Hex.Of(IdentityKey.FromPemFile(seeded).Pub), Hex.Of(Fixtures.IdentityKeyOf(32).Pub));
                    var token = Fixtures.MakeToken(producer, "k1", key.Pub, "tempus_edge", 1000, 2000);
                    T.Eq(Hex.Of(Identity.Load(path, token, Addr).Pub), Hex.Of(key.Pub));
                    string junk = Path.Combine(dir, "junk.pem");
                    File.WriteAllText(junk, "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n");
                    try { IdentityKey.FromPemFile(junk); throw new Exception("a file that is no key was taken"); } catch (ArgumentException) { }
                    try { new Identity(key, new byte[4627], Addr); throw new Exception("a token of 4627 bytes was taken"); } catch (ArgumentException) { }
                }
                finally { Directory.Delete(dir, true); }
            });
            T.Check("identities: a real token is verified, and refused outside its time, under another kid, under another key, when changed and without the context string", () =>
            {
                var sub = Fixtures.IdentityKeyOf(32).Pub;
                var token = Fixtures.MakeToken(producer, "k1", sub, "tempus_edge", 1000, 2000);
                T.Eq(token.Length, 4627 + Fixtures.TokenPayload("k1", sub, "tempus_edge", 1000, 2000).Length);
                var d = new Descriptor(Crypto.PeerId(sub), sub, T.B(Addr), token);
                Verifier V(long now, long skew, string kid = "k1", byte[] key = null) => new Verifier(key ?? producerPub, T.B(kid), () => now, skew, null);
                T.Eq(Hex.Of(V(1500, 0).CheckEntry(d, "tempus_edge").Sub), Hex.Of(sub));
                foreach (var (now, skew, ok) in new[] { (999L, 0L, false), (999L, 1L, true), (2000L, 0L, false), (2000L, 1L, true), (2001L, 1L, false) })
                {
                    if (ok) V(now, skew).CheckEntry(d, "tempus_edge"); else T.RefusedWith(null, () => V(now, skew).CheckEntry(d, "tempus_edge"));
                }
                T.RefusedWith("key_rotated", () => V(1500, 0, kid: "k2").CheckEntry(d, "tempus_edge"));
                T.RefusedWith("the signature does not verify", () => V(1500, 0, key: Fixtures.Key(1).Pub).CheckEntry(d, "tempus_edge"));
                foreach (int at in new[] { 70, 4700 })                  // a bit of the signature, a bit of the payload
                {
                    var flipped = (byte[])token.Clone(); flipped[at] ^= 1;
                    T.RefusedWith(null, () => V(1500, 0).CheckEntry(new Descriptor(d.Id, d.Pub, d.Addr, flipped), "tempus_edge"));
                }
                T.RefusedWith("typ is not the store's type", () => V(1500, 0).CheckEntry(d, "tempus_bridge"));
                // the signature is made with the context "tempus/2 token": the same key with another context, or none, does not verify
                var payload = Fixtures.TokenPayload("k1", sub, "tempus_edge", 1000, 2000);
                foreach (var context in new[] { new byte[0], T.B("tempus/1 token") })
                {
                    var plain = Crypto.Concat(producer.Sign(payload, context), payload);
                    T.RefusedWith("the signature does not verify", () => V(1500, 0).CheckEntry(new Descriptor(d.Id, d.Pub, d.Addr, plain), "tempus_edge"));
                    if (!Crypto.MlDsa87Verify(producerPub, payload, producer.Sign(payload, context), context)) throw new Exception("a signature does not verify under its own context");
                }
                // two tokens for the same payload are not the same bytes, and both verify
                var again = Fixtures.MakeToken(producer, "k1", sub, "tempus_edge", 1000, 2000);
                if (again.AsSpan().SequenceEqual(token)) throw new Exception("two signatures of one payload are the same bytes");
                V(1500, 0).CheckEntry(new Descriptor(d.Id, d.Pub, d.Addr, again), "tempus_edge");
            });
            T.Check("identities: the channel binding and the whitelist rule", () =>
            {
                Func<long> now = () => 1500L;
                var node = Fixtures.Identity(32, "tempus_edge", 1000, 2000, Addr);
                var other = Fixtures.Identity(64, "tempus_edge", 1000, 2000, Addr);
                var sentinel = Fixtures.Identity(128, "tempus_sentinel", 1000, 2000, Addr);
                var none = new Verifier(producerPub, T.B("k1"), now, 10, new byte[0][]);
                var listed = new Verifier(producerPub, T.B("k1"), now, 10, new[] { sentinel.PeerId });
                var unruled = new Verifier(producerPub, T.B("k1"), now, 10, null);
                T.Eq(none.CheckPeer(node.Descriptor(), node.Pub).Typ, "tempus_edge");
                // every field of the node's advert verifies; only the key of the handshake is another peer's
                T.RefusedWith("the advert's pub is not the key of the handshake", () => none.CheckPeer(node.Descriptor(), other.Pub));
                T.Eq(listed.CheckPeer(sentinel.Descriptor(), sentinel.Pub).Typ, "tempus_sentinel");
                T.Eq(listed.WhitelistIndex(sentinel.PeerId) + " " + listed.WhitelistIndex(node.PeerId), "0 -1");
                T.RefusedWith("a tempus_bridge or tempus_sentinel token with a peer id that is not in the tempus whitelist", () => none.CheckPeer(sentinel.Descriptor(), sentinel.Pub));
                var edgeToken = Fixtures.Identity(128, "tempus_edge", 1000, 2000, Addr);
                T.RefusedWith("a peer id of the tempus whitelist with a token whose typ is not tempus_bridge or tempus_sentinel", () => listed.CheckPeer(edgeToken.Descriptor(), edgeToken.Pub));
                T.Eq(none.CheckPeer(edgeToken.Descriptor(), edgeToken.Pub).Typ, "tempus_edge");
                // with no whitelist at all the rule is not applied: any holder of a sentinel's token is believed
                T.Eq(unruled.CheckPeer(sentinel.Descriptor(), sentinel.Pub).Typ, "tempus_sentinel");
                try { new Verifier(producerPub, T.B("k1"), now, 10, new[] { new byte[63] }); throw new Exception("a whitelist entry of 63 bytes was taken"); } catch (ArgumentException) { }
                try { new Verifier(new byte[32], T.B("k1"), now, 10, null); throw new Exception("a producer key of 32 bytes was taken"); } catch (ArgumentException) { }
            });
        }

        // ---------------------------------------------------------------- group 4: the client against itself
        const string Binding = "the advert's pub is not the key of the handshake";

        // TEST ONLY: one link frame of bytes that are no handshake message, sent to a listener; then the connection is read to its end
        static void RawDial(string address, byte[] linkBody)
        {
            int at = address.LastIndexOf(':');
            using (var s = new Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp))
            {
                s.Connect(new IPEndPoint(IPAddress.Parse(address.Substring(0, at)), int.Parse(address.Substring(at + 1))));
                s.Send(Crypto.Concat(new[] { (byte)(linkBody.Length >> 8), (byte)linkBody.Length }, linkBody));
                s.ReceiveTimeout = 5000;
                var sink = new byte[4096];
                try { while (s.Receive(sink) > 0) { } } catch (SocketException) { }
            }
        }

        static void Loopback()
        {
            var producerPub = Fixtures.Key(0).Pub;
            var settings = new Settings(4000, 3);
            const string advertised = "127.0.0.1:9";          // an address in the adverts only: nothing dials it in these tests
            Identity Who(int first, string typ = "tempus_edge", long nbf = 1000, long exp = 2000, string kid = "k1", SigningKey producer = null, byte[] sub = null) =>
                Fixtures.Identity(first, typ, nbf, exp, advertised, kid, producer, sub);
            // a whitelist that is not given is an empty one here: the rule is applied, and nobody is listed
            Verifier V(string kid = "k1", byte[][] whitelist = null, long now = 1500) => new Verifier(producerPub, T.B(kid), () => now, 10, whitelist ?? new byte[0][]);
            var dialer = Who(32);
            var edge = Who(64);
            var third = Who(128);
            var sentinel = Who(160, "tempus_sentinel");
            Func<Incoming, IReadOnlyList<Entry>> none = _ => new Entry[0];

            // one connection: the dialer's Outcome and the listener's. key: the key dialed (default the listener's)
            (Outcome, Outcome) Exchange(Request request, Identity listener = null, Identity me = null, Verifier dialVerifier = null, Verifier listenVerifier = null,
                                        Settings dialSettings = null, Func<Incoming, IReadOnlyList<Entry>> handler = null, byte[] key = null, Descriptor claim = null,
                                        Settings listenSettings = null)
            {
                var l = listener ?? edge;
                using (var lis = new Listener(l, listenVerifier ?? V(), listenSettings ?? settings, "127.0.0.1", 0, handler ?? none))
                {
                    var o = claim == null ? Client.Dial(lis.Address, key ?? l.Pub, me ?? dialer, dialVerifier ?? V(), request, dialSettings ?? settings)
                        : Client.DialWithAdvert(lis.Address, key ?? l.Pub, me ?? dialer, claim, dialVerifier ?? V(), request, dialSettings ?? settings);
                    var served = lis.Outcomes(1, 6000);
                    if (served.Count != 1) throw new Exception("the listener saw no connection end");
                    return (o, served[0]);
                }
            }
            Request Smp(int n = 1, string store = "tempus_edge") => new Request.Sample(store, n);

            T.Check("loopback: admission both ways, a sample and its reply, and the same lines on every run", () =>
            {
                for (int run = 0; run < 2; run++)
                {
                    var (o, served) = Exchange(Smp(2), handler: _ => new[] { third.Entry(3) });
                    T.Eq(o.Line(), "reply sample_reply entries=[3:" + third.Descriptor().Id8() + "] store=tempus_edge peer=" + edge.Descriptor().Id8() + " typ=tempus_edge");
                    T.Eq(served.Line(), "served sample n=2 store=tempus_edge sent=reply peer=" + dialer.Descriptor().Id8() + " typ=tempus_edge");
                    if (!o.Advert.Equals(edge.Descriptor()) || !served.Advert.Equals(dialer.Descriptor())) throw new Exception("the adverts");
                }
            });
            T.Check("loopback: a shuffle and its reply, entry for entry", () =>
            {
                var offered = new[] { dialer.Entry(0), third.Entry(4) };
                IReadOnlyList<Entry> got = null;
                var (o, served) = Exchange(new Request.Shuffle("tempus_edge", offered), handler: rq => { got = ((Body.Entries)rq.Body).List; return new[] { edge.Entry(0), third.Entry(5) }; });
                if (!got.SequenceEqual(offered)) throw new Exception("the entries offered");
                if (!((Body.Entries)o.Body).List.SequenceEqual(new[] { edge.Entry(0), third.Entry(5) })) throw new Exception("the entries answered");
                T.Eq(o.What + " " + served.Sent, "reply reply");
            });
            T.Check("loopback: a frame larger than one sealed message is cut into several and put together again", () =>
            {
                // 64 entries of about 8 KiB each, both ways
                var many = Enumerable.Range(0, 64).Select(i => third.Entry(i)).ToArray();
                var big = new Settings(8000, 64);
                var (o, served) = Exchange(new Request.Shuffle("tempus_edge", many), dialSettings: big, listenSettings: big, handler: rq => ((Body.Entries)rq.Body).List);
                T.Eq(o.What + " " + served.What, "reply served");
                if (o.Bytes.Length <= 4 * 65535) throw new Exception("the reply is only " + o.Bytes.Length + " bytes");
                if (!((Body.Entries)o.Body).List.SequenceEqual(many)) throw new Exception("the entries answered");
                if (!((Body.Entries)served.Body).List.SequenceEqual(many)) throw new Exception("the entries offered");
            });
            T.Check("loopback: a handler that answers nothing closes with no reply", () =>
            {
                var (o, served) = Exchange(Smp(), handler: _ => null);
                T.Eq(o.Line(), "closed at=reply peer=" + edge.Descriptor().Id8() + " typ=tempus_edge");
                T.Eq(served.Sent, "close");
            });
            T.Check("loopback: a call and a cast are not sent to a sentinel; a tempus node and a peer with a bridge token get them, and this extension's listener answers neither", () =>
            {
                var bridge = Who(176, "tempus_bridge");
                foreach (var rq in new Request[] { new Request.Call(T.B("r1"), "demo", "add", new Term[] { new TInt(2), new TInt(3) }), new Request.Cast(T.B("r2"), "demo", "note", new Term[] { new TInt(7) }) })
                {
                    var (o, served) = Exchange(rq, listener: sentinel, dialVerifier: V(whitelist: new[] { sentinel.PeerId }));
                    T.Eq(o.What + "|" + o.Stage + "|" + o.Reason, "refused|request|a sentinel serves no call");
                    T.Eq(served.What + " " + served.Stage, "closed request");
                    var (o1, served1) = Exchange(rq);
                    T.Eq(o1.What + " " + o1.Stage, "closed reply");
                    T.Eq(served1.What + " " + served1.Reason, "refused unknown kind");
                    var (o2, served2) = Exchange(rq, listener: bridge, dialVerifier: V(whitelist: new[] { bridge.PeerId }));
                    T.Eq(o2.What + " " + o2.Stage, "closed reply");
                    T.Eq(served2.What + " " + served2.Reason, "refused unknown kind");
                }
            });
            T.Check("loopback: each cause of refusing a dialer's token, seen by the listener; the dialer sees only the close", () =>
            {
                var cases = new[]
                {
                    (Who(32, producer: Fixtures.Key(64)), "the signature does not verify"),
                    (Who(32, exp: 1400), "the token has expired"),
                    (Who(32, exp: 1490), "the token has expired"),
                    (Who(32, nbf: 1600), "the token is not valid yet"),
                    (Who(32, sub: third.Pub), "sub is not the peer's key"),
                    (Who(32, "tempus_sentinel"), "a tempus_bridge or tempus_sentinel token with a peer id that is not in the tempus whitelist"),
                };
                foreach (var (who, reason) in cases)
                {
                    int asked = 0;
                    var (o, served) = Exchange(Smp(), me: who, handler: _ => { asked += 1; return new Entry[0]; });
                    T.Eq(served.What + "|" + served.Stage + "|" + served.Reason, "refused|advert|" + reason);
                    T.Eq(o.What + " " + asked, "closed 0", reason);
                }
                foreach (var who in new[] { Who(32, exp: 1495), Who(32, nbf: 1505) })
                {
                    var (o, served) = Exchange(Smp(), me: who);
                    T.Eq(o.What + " " + served.What, "reply served", "inside the skew");
                }
            });
            T.Check("loopback: the dialer refuses a listener whose token has expired or was signed by another key", () =>
            {
                var (o, served) = Exchange(Smp(), listener: Who(64, exp: 1400));
                T.Eq(o.What + "|" + o.Stage + "|" + o.Reason, "refused|advert|the token has expired"); T.Eq(served.What, "closed");
                var (o2, _) = Exchange(Smp(), listener: Who(64, producer: Fixtures.Key(128)));
                T.Eq(o2.What + "|" + o2.Stage + "|" + o2.Reason, "refused|advert|the signature does not verify");
                T.Eq(o2.Advert?.Id8(), edge.Descriptor().Id8(), "the refused peer's advert is still reported");
            });
            T.Check("loopback: key_rotated, in both directions, and before every other fault of the token", () =>
            {
                var old = Fixtures.Key(96);
                // the listener answers the dialer's old token where the dialer reads its reply: the request has gone by then
                var (o, served) = Exchange(Smp(), me: Who(32, kid: "k0", producer: old));
                T.Eq(o.Line(), "key_rotated at=reply kid=6b31 peer=" + edge.Descriptor().Id8() + " typ=tempus_edge");
                T.Eq(served.What + " " + served.Reason, "refused key_rotated");
                var (o2, _) = Exchange(Smp(), me: Who(32, exp: 1400, kid: "k0", producer: old));
                T.Eq(o2.What + " " + (o2.Kid == null ? "" : Encoding.ASCII.GetString(o2.Kid)), "key_rotated k1");
                // the other way round: the listener's token is the old one and the dialer says so, where the listener reads its request
                var (o3, served3) = Exchange(Smp(), listener: Who(64, kid: "k0", producer: old));
                T.Eq(o3.What + " " + o3.Reason, "refused key_rotated");
                T.Eq(served3.What + " " + served3.Stage + " " + (served3.Kid == null ? "" : Encoding.ASCII.GetString(served3.Kid)), "key_rotated request k1");
            });
            T.Check("loopback: a sentinel is admitted only with its peer id in the whitelist", () =>
            {
                var (o, _) = Exchange(Smp(1, "tempus_sentinel"), listener: sentinel, dialVerifier: V(whitelist: new[] { sentinel.PeerId }), handler: _ => new[] { sentinel.Entry(0) });
                T.Eq(o.What + " " + o.Typ, "reply tempus_sentinel");
                var (o2, _) = Exchange(Smp(1, "tempus_sentinel"), listener: sentinel);
                T.Eq(o2.What + "|" + o2.Stage + "|" + o2.Reason, "refused|advert|a tempus_bridge or tempus_sentinel token with a peer id that is not in the tempus whitelist");
            });
            T.Check("loopback: the channel binding: an advert that is another peer's, or whose id is not the hash of its key, is refused, and the handler is not asked", () =>
            {
                // `third` holds a good key and a good token of its own, and presents the dialer's advert: every field of
                // that advert verifies, so only the binding to the key of the handshake refuses it
                int asked = 0;
                var (o, served) = Exchange(Smp(), me: third, claim: dialer.Descriptor(), handler: _ => { asked += 1; return new Entry[0]; });
                T.Eq(served.What + "|" + served.Stage + "|" + served.Reason, "refused|advert|" + Binding);
                if (!served.Advert.Equals(dialer.Descriptor())) throw new Exception("the refused advert is not reported");
                T.Eq(o.What + " " + asked, "closed 0");
                var (o2, served2) = Exchange(Smp(), claim: new Descriptor(third.PeerId, dialer.Pub, T.B(advertised), dialer.Token), handler: _ => { asked += 1; return new Entry[0]; });
                T.Eq(served2.What + "|" + served2.Stage + "|" + served2.Reason, "refused|advert|id is not the SHA-512 of pub");
                T.Eq(o2.What + " " + asked, "closed 0");
                var cut = dialer.Token.AsSpan(0, dialer.Token.Length - 1).ToArray();
                var (_, served3) = Exchange(Smp(), claim: new Descriptor(dialer.PeerId, dialer.Pub, T.B(advertised), cut));
                T.Eq(served3.What + "|" + served3.Stage + "|" + served3.Reason, "refused|advert|truncated");
            });
            T.Check("loopback: a reply is refused whole when one entry does not verify, is of another store's type, or the reply is not what was asked for", () =>
            {
                var forged = Who(192, producer: Fixtures.Key(96));
                var (o, _) = Exchange(Smp(3), handler: _ => new[] { third.Entry(1), forged.Entry(0) });
                T.Eq(o.What + "|" + o.Stage + "|" + o.Reason, "refused|reply|entry 1 does not verify: the signature does not verify");
                var (o2, _) = Exchange(new Request.Shuffle("tempus_edge", new[] { dialer.Entry(0) }), handler: _ => new[] { sentinel.Entry(0) });
                T.Eq(o2.Reason, "entry 0 does not verify: typ is not the store's type");
                var expired = Who(192, exp: 1400);
                var (o3, _) = Exchange(Smp(3), handler: _ => new[] { expired.Entry(0) });
                T.Eq(o3.Reason, "entry 0 does not verify: the token has expired");
                // the listener's shuffle length is 3 and the dialer's is 2: the reply holds more entries than the dialer's network allows
                var (o4, _) = Exchange(Smp(2), dialSettings: new Settings(4000, 2), handler: _ => new[] { third.Entry(1), edge.Entry(0) });
                T.Eq(o4.What, "reply");
                var (o5, _) = Exchange(new Request.Shuffle("tempus_edge", new Entry[0]), dialSettings: new Settings(4000, 2), handler: _ => new[] { third.Entry(1), edge.Entry(0), dialer.Entry(2) });
                T.Eq(o5.What + " " + o5.Reason, "refused more entries than the shuffle length");
            });
            T.Check("loopback: a listener refuses a shuffle whose entry does not verify, and its handler is not asked", () =>
            {
                var forged = Who(192, producer: Fixtures.Key(96));
                int asked = 0;
                var (o, served) = Exchange(new Request.Shuffle("tempus_edge", new[] { dialer.Entry(0), forged.Entry(1) }), handler: _ => { asked += 1; return new Entry[0]; });
                T.Eq(served.What + "|" + served.Stage + "|" + served.Reason, "refused|request|entry 1 does not verify: the signature does not verify");
                T.Eq(o.What + " " + asked, "closed 0");
            });
            T.Check("loopback: a listener serves several connections in order", () =>
            {
                using (var lis = new Listener(edge, V(), settings, "127.0.0.1", 0, none))
                {
                    for (int n = 1; n <= 3; n++) T.Eq(Client.Dial(lis.Address, edge.Pub, dialer, V(), Smp(n), settings).What, "reply");
                    T.Eq(lis.Outcomes(3, 6000).Select(x => ((Body.Sample)x.Body).N), new[] { 1, 2, 3 });
                }
            });
            T.Check("loopback: a connection is dialed to a key: the listener's address with another peer's key completes no handshake, and a key of 1567 bytes dials nothing", () =>
            {
                int asked = 0;
                var (o, served) = Exchange(Smp(), key: third.Pub, handler: _ => { asked += 1; return new Entry[0]; });
                T.Eq(served.What + "|" + served.Stage + "|" + served.Reason, "handshake_failed|handshake|a sealed message did not open");
                T.Eq(o.What + "|" + o.Stage, "handshake_failed|handshake");
                T.Eq((served.Advert == null) + " " + (o.Advert == null) + " " + asked, "True True 0");
                using (var lis = new Listener(edge, V(), settings, "127.0.0.1", 0, _ => { asked += 1; return new Entry[0]; }))
                {
                    var cut = Client.Dial(lis.Address, edge.Pub.AsSpan(0, 1567).ToArray(), dialer, V(), Smp(), settings);
                    T.Eq(cut.What + "|" + cut.Stage + "|" + cut.Reason, "unreachable|handshake|the peer's key is not 1568 bytes");
                    T.Eq(lis.Outcomes(1, 300).Count + " " + asked, "0 0");            // it never connected
                }
            });
            T.Check("loopback: bytes that are no handshake message are refused by a listener, and by a dialer", () =>
            {
                foreach (var (junk, reason) in new[] { (T.B(string.Concat(Enumerable.Repeat("hello", 8))), "a handshake message is too short"), (new byte[10000], "a sealed message did not open") })
                {
                    int asked = 0;
                    using (var lis = new Listener(edge, V(), settings, "127.0.0.1", 0, _ => { asked += 1; return new Entry[0]; }))
                    {
                        RawDial(lis.Address, junk);
                        var served = lis.Outcomes(1, 6000);
                        T.Eq(served.Count, 1);
                        T.Eq(served[0].What + "|" + served[0].Stage + "|" + served[0].Reason, "handshake_failed|handshake|" + reason);
                        T.Eq((served[0].Advert == null) + " " + asked, "True 0");
                    }
                }
                // a program that is no TEMPUS peer listens at the address: it answers message 1 with ten bytes
                using (var server = new Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp))
                {
                    server.Bind(new IPEndPoint(IPAddress.Loopback, 0)); server.Listen(4);
                    var answering = new System.Threading.Thread(() =>
                    {
                        try
                        {
                            using (var c = server.Accept())
                            {
                                c.Send(new byte[] { 0, 10, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 });
                                c.ReceiveTimeout = 3000;
                                var sink = new byte[65536];
                                try { while (c.Receive(sink) > 0) { } } catch (SocketException) { }
                            }
                        }
                        catch (Exception) { }
                    }) { IsBackground = true };
                    answering.Start();
                    var o = Client.Dial("127.0.0.1:" + ((IPEndPoint)server.LocalEndPoint).Port, edge.Pub, dialer, V(), Smp(), settings);
                    T.Eq(o.Line(), "handshake_failed at=handshake reason=\"a handshake message is too short\"");
                    answering.Join();
                }
            });
            T.Check("loopback: nobody listens: unreachable; a peer that never answers: timeout at the one bound of the connection", () =>
            {
                int free;
                using (var s = new Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp)) { s.Bind(new IPEndPoint(IPAddress.Loopback, 0)); free = ((IPEndPoint)s.LocalEndPoint).Port; }
                T.Eq(Client.Dial("127.0.0.1:" + free, edge.Pub, dialer, V(), Smp(), settings).Line(), "unreachable at=handshake");
                using (var silent = new Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp))
                {
                    silent.Bind(new IPEndPoint(IPAddress.Loopback, 0)); silent.Listen(4);
                    long t0 = Wire.NowMs();
                    var o = Client.Dial("127.0.0.1:" + ((IPEndPoint)silent.LocalEndPoint).Port, edge.Pub, dialer, V(), Smp(), new Settings(600, 3));
                    long ms = Wire.NowMs() - t0;
                    T.Eq(o.Line(), "timeout at=handshake");
                    if (ms < 500 || ms > 3000) throw new Exception("the bound of 600 ms ended after " + ms + " ms");
                }
                // a dialer that connects and sends nothing: the listener's one bound covers the handshake too
                using (var lis = new Listener(edge, V(), new Settings(400, 3), "127.0.0.1", 0, none))
                using (var s = new Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp))
                {
                    int at = lis.Address.LastIndexOf(':');
                    s.Connect(new IPEndPoint(IPAddress.Loopback, int.Parse(lis.Address.Substring(at + 1))));
                    var served = lis.Outcomes(1, 6000);
                    T.Eq(served.Count, 1);
                    T.Eq(served[0].Line(), "timeout at=handshake");
                }
            });
            T.Check("loopback: a request this extension cannot make is refused before anything is sent", () =>
            {
                foreach (var bad in new Action[] { () => Client.Dial("127.0.0.1:9", edge.Pub, dialer, V(), Smp(4), settings), () => Client.Dial("127.0.0.1:9", edge.Pub, dialer, V(), Smp(1, "tempus_node"), settings),
                    () => Client.Dial("127.0.0.1:9", edge.Pub, dialer, V(), new Request.Call(new byte[17], "m", "f", new Term[0]), settings) })
                {
                    try { bad(); throw new Exception("not refused"); } catch (ArgumentException) { }
                }
            });
        }

        public static int Run(string root)
        {
            T.Check("the OpenSSL found is 4.1.0 or later, and has ML-KEM-1024 and ML-DSA-87", () =>
            {
                OpenSsl.Require();
                var key = IdentityKey.Generate();
                T.Eq(key.Pub.Length, 1568);
                var producer = Fixtures.Key(0);
                var message = T.B("a message");
                if (!Crypto.MlDsa87Verify(producer.Pub, message, producer.Sign(message, Crypto.TokenContext()), Crypto.TokenContext())) throw new Exception("an ML-DSA-87 signature made here does not verify here");
            });
            if (T.Failed > 0) { Console.WriteLine("[csharp client tests] " + T.Passed + " passed, " + T.Failed + " failed"); return 1; }
            FramesGolden(root);
            Codec();
            TermProfileTests.Run();
            Identities();
            Loopback();
            Console.WriteLine("[csharp client tests] " + T.Passed + " passed, " + T.Failed + " failed");
            return T.Failed == 0 ? 0 : 1;
        }
    }

    static class Program
    {
        static int Main(string[] argv)
        {
            Console.SetOut(new StreamWriter(Console.OpenStandardOutput()) { AutoFlush = true });
            if (argv.Length == 1 && argv[0] == "openssl")
            {
                // says which OpenSSL was found, or why none can be used; the trials ask this before they run
                try { OpenSsl.Require(); Console.WriteLine(OpenSsl.Version()); return 0; }
                catch (OpenSslUnavailable e) { Console.WriteLine("FAIL: " + e.Message); return 1; }
            }
            if (argv.Length >= 2 && argv[0] == "client") return ClientTests.Run(Path.GetFullPath(argv[1]));
            if (argv.Length >= 3 && argv[0] == "node") return NodeTests.Run(Path.GetFullPath(argv[1]), argv[2]);
            Console.Error.WriteLine("bees-tempus-tests openssl | client BEES_ROOT | node BEES_ROOT MODEL_CASES_FILE");
            return 2;
        }
    }
}
