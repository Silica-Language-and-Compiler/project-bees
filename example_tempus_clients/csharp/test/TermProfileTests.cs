// Tests of the Term profile of lib/Etf.cs (the terms BEES's Silica codec carries), part of the client tests (run by
// ClientTests.Run, after the codec group):
//
//   make -C example_tempus_clients/csharp test
//
// Ported from block "B: the .term profile" of example_tempus_clients/swift/test/tempus-client-tests/main.swift, with
// the same byte goldens (the bytes term_to_binary/1 writes). They also check that the Tempus profile, the default,
// still neither writes nor reads the terms outside tempus/1, with its own refusal reasons, and that TRUST's call and
// result frames carry terms of any shape while a tempus/1 frame is still read only in tempus/1's subset. The last
// three checks are of the Trust profile, TRUST's subset (src/trust/bees_trust_frame.silica): its reader and writer,
// and TRUST's frames, refuse what a Silica bridge refuses. Each check lists every failure it found. Every line printed is the same on every run.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Numerics;
using Bees.Tempus;

namespace Bees.Tempus.Tests
{
    static class TermProfileTests
    {
        static readonly EtfProfile AnyTerm = EtfProfile.Term;
        static readonly BigInteger TwoTo64 = BigInteger.One << 64;

        // a pid, a reference and an export fun, each with its version byte
        static readonly byte[] Pid = H("8358" + "7703614062" + "00000001" + "00000000" + "00000000");
        static readonly byte[] Reference = H("835a000177036140620000000100000002");
        static readonly byte[] Export = H("837177016d7701666102");

        static byte[] H(string s) => Hex.Parse(s);
        static byte[] Cat(params byte[][] parts) => parts.SelectMany(p => p).ToArray();
        static byte[] Tail(byte[] b) => b.Skip(1).ToArray();

        /// <summary>The reason a body is refused with, or "accepted".</summary>
        static string Refusal(Action a)
        {
            try { a(); return "accepted"; }
            catch (Refused e) { return e.Why; }
        }

        /// <summary>Whether making or writing a value is refused as the caller's fault (it has no form in the profile).</summary>
        static bool Unencodable(Func<object> f)
        {
            try { f(); return false; }
            catch (ArgumentException) { return true; }
        }

        /// <summary>The failures one check found; Done throws with all of them.</summary>
        sealed class Faults
        {
            readonly List<string> list = new List<string>();
            public void Check(string what, bool ok) { if (!ok) list.Add(what); }
            public void Same(string what, Term got, Term want)
            {
                if (!Equals(got, want)) list.Add(what + ": got " + (got == null ? "null" : Outcome.Show(got)) + ", wanted " + Outcome.Show(want));
            }
            public void Same(string what, string got, string want) { if (got != want) list.Add(what + ": got " + got + ", wanted " + want); }
            /// <summary>Runs one step; a refusal or an argument exception it throws is a failure of that step.</summary>
            public void Step(string what, Action a)
            {
                try { a(); }
                catch (Exception e) when (e is Refused || e is ArgumentException || e is InvalidCastException) { list.Add(what + ": " + e.GetType().Name + ": " + e.Message); }
            }
            public void Done() { if (list.Count > 0) throw new Exception(list.Count + " failure(s): " + string.Join("; ", list)); }
        }

        static void Terms()
        {
            // each term against the bytes term_to_binary/1 writes for it, both ways
            var terms = new (string What, Term T, string Want)[]
            {
                ("{1,true}", new TTuple(new TInt(1), new TAtom("true")), "8368026101770474727565"),
                ("{}", new TTuple(), "836800"),
                ("1.5", new TFloat(1.5), "83463ff8000000000000"),
                ("-0.25", new TFloat(-0.25), "8346bfd0000000000000"),
                ("[1,2,3]", new TList(new TInt(1), new TInt(2), new TInt(3)), "836b0003010203"),
                ("[1,256]", new TList(new TInt(1), new TInt(256)), "836c00000002610162000001006a"),
                ("[1|2]", new TImproperList(new Term[] { new TInt(1) }, new TInt(2)), "836c0000000161016102"),
                ("#{1 => a}", new TPairs((new TInt(1), new TAtom("a"))), "8374000000016101770161"),
                ("#{a => 1}", new TMap(("a", new TInt(1))), "8374000000017701616101"),
                ("1 bsl 64", new TBigInt(TwoTo64), "836e0900000000000000000001"),
                ("-(1 bsl 64)", new TBigInt(-TwoTo64), "836e0901000000000000000001"),
                ("<<1:3>>", new TBitString(new byte[] { 0x20 }, 3), "834d000000010320"),
                ("<<\"hi\">>", new TBin(T.B("hi")), "836d000000026869"),
                ("{ok,[{x,2.0}]}", new TTuple(new TAtom("ok"), new TList(new TTuple(new TAtom("x"), new TFloat(2.0)))),
                 "83680277026f6b6c000000016802770178464000000000000000" + "6a"),
                // the ends of 64 signed bits: the smallest is still an integer, one beyond the greatest is not
                ("-(1 bsl 63)", new TInt(long.MinValue), "836e08010000000000000080"),
                ("1 bsl 63", new TBigInt(BigInteger.One << 63), "836e08000000000000000080"),
            };
            T.Check("term profile: each of " + terms.Length + " terms is the bytes term_to_binary/1 writes, and those bytes are read as the term", () =>
            {
                var f = new Faults();
                foreach (var (what, t, want) in terms)
                    f.Step("the term " + what, () =>
                    {
                        f.Same("the term " + what, Hex.Of(Etf.Encode(t, AnyTerm)), want);
                        f.Same("the term " + what + " read back", Etf.Decode(H(want), profile: AnyTerm), t);
                    });
                f.Done();
            });
        }

        static void OtherForms()
        {
            T.Check("term profile: the other encodings of a value are read as that value", () =>
            {
                var f = new Faults();
                f.Step("reading", () =>
                {
                    f.Same("a Latin-1 atom", Etf.Decode(Cat(new byte[] { 0x83, 0x64, 0, 2 }, T.B("ab")), profile: AnyTerm), new TAtom("ab"));
                    f.Same("a small Latin-1 atom", Etf.Decode(new byte[] { 0x83, 0x73, 1, 0xE9 }, profile: AnyTerm), new TAtom("é"));
                    f.Same("a list of bytes as LIST_EXT", Etf.Decode(H("836c00000002610161026a"), profile: AnyTerm), new TList(new TInt(1), new TInt(2)));
                    f.Same("STRING_EXT of length 0 is nil", Etf.Decode(new byte[] { 0x83, 0x6b, 0, 0 }, profile: AnyTerm), new TList());
                    f.Same("a big integer that fits is an integer", Etf.Decode(H("836e02000001"), profile: AnyTerm), new TInt(256));
                    f.Same("LARGE_BIG_EXT", Etf.Decode(H("836f0000000900000000000000000001"), profile: AnyTerm), new TBigInt(TwoTo64));
                    f.Same("a bit string of 8 bits is a binary", Etf.Decode(H("834d0000000108ff"), profile: AnyTerm), new TBin(new byte[] { 0xFF }));
                    f.Same("the unused bits of a bit string are cleared", Etf.Decode(H("834d00000001033f"), profile: AnyTerm),
                        new TBitString(new byte[] { 0x20 }, 3));
                    f.Same("LARGE_TUPLE_EXT", Etf.Decode(H("83690000000261016102"), profile: AnyTerm), new TTuple(new TInt(1), new TInt(2)));
                    var big = new TTuple(Enumerable.Range(0, 256).Select(_ => (Term)new TInt(0)));
                    f.Same("a tuple of 256 is LARGE_TUPLE_EXT", Hex.Of(Etf.Encode(big, AnyTerm), 6), "836900000100");
                    f.Same("a map read in another order is the same map",
                        Etf.Decode(H("837400000002770162610277016161" + "01"), profile: AnyTerm), new TMap(("a", new TInt(1)), ("b", new TInt(2))));
                    f.Same("Term.Integer picks TInt for a value that fits 64 signed bits", Term.Integer(new BigInteger(-5)), new TInt(-5));
                    f.Same("Term.Integer picks TBigInt beyond them", Term.Integer(TwoTo64), new TBigInt(TwoTo64));
                    f.Same("Term.BitString picks TBin for 8 bits", Term.BitString(new byte[] { 0xAB }, 8), new TBin(new byte[] { 0xAB }));
                });
                f.Done();
            });
        }

        static void Carried()
        {
            T.Check("term profile: a pid, a reference and a fun are carried as their own bytes", () =>
            {
                var f = new Faults();
                f.Step("carrying", () =>
                {
                    f.Same("a pid is carried", Etf.Decode(Pid, profile: AnyTerm), new TOpaque(Tail(Pid)));
                    f.Same("a carried pid is written unchanged", Hex.Of(Etf.Encode(new TOpaque(Tail(Pid)), AnyTerm)), Hex.Of(Pid));
                    f.Same("a reference is carried", Etf.Decode(Reference, profile: AnyTerm), new TOpaque(Tail(Reference)));
                    f.Same("an export fun is carried", Etf.Decode(Export, profile: AnyTerm), new TOpaque(Tail(Export)));
                });
                f.Check("bytes that are not one carried term are not written", Unencodable(() => Etf.Encode(new TOpaque(new byte[] { 0x58, 0x77 }), AnyTerm)));
                f.Done();
            });
        }

        static void Refusals()
        {
            T.Check("term profile: the reader's refusals, with bees_term_wire's reasons; a value with no form is not written", () =>
            {
                var f = new Faults();
                var bad = new (string Hex, string Why)[]
                {
                    ("8374000000026101610161016102", "duplicate_field"),
                    ("83740000000268016101610168016101" + "6102", "duplicate_field"),
                    ("83467ff0000000000000", "bad_tag"),
                    ("8363", "unsupported"),
                    ("8350", "unsupported"),
                    ("834d000000010920", "out_of_range"),
                    ("836e010201", "bad_tag"),
                    ("836802", "truncated"),
                    ("837701ff", "bad_utf8"),
                };
                foreach (var (hex, why) in bad)
                    f.Same("the Term reader refuses " + hex, Refusal(() => Etf.Decode(H(hex), profile: AnyTerm)), why);
                var deep = Cat(new byte[] { 0x83 }, Enumerable.Repeat(new byte[] { 0x68, 1 }, 65).SelectMany(x => x).ToArray(), new byte[] { 0x6a });
                f.Same("nested deeper than 64", Refusal(() => Etf.Decode(deep, profile: AnyTerm)), "too_deep");
                f.Check("a key twice is not written", Unencodable(() => Etf.Encode(new TPairs((new TInt(1), new TInt(1)), (new TInt(1), new TInt(2))), AnyTerm)));
                f.Check("an atom key twice is not written", Unencodable(() => Etf.Encode(new TMap(("a", new TInt(1)), ("a", new TInt(2))), AnyTerm)));
                f.Check("a float that is not finite is not written", Unencodable(() => Etf.Encode(new TFloat(double.PositiveInfinity), AnyTerm)));
                f.Check("an improper list with a list tail is not written",
                    Unencodable(() => Etf.Encode(new TImproperList(new Term[] { new TInt(1) }, new TList(new TInt(2))), AnyTerm)));
                f.Done();
            });
        }

        static void TempusUnchanged()
        {
            T.Check("term profile: the Tempus profile, the default, neither writes nor reads the terms outside tempus/1, with its own reasons", () =>
            {
                var f = new Faults();
                f.Check("a tuple has no tempus/1 form", Unencodable(() => Etf.Encode(new TTuple(new TInt(1), new TInt(2)))));
                f.Check("a float has no tempus/1 form", Unencodable(() => Etf.Encode(new TFloat(1.5))));
                f.Check("a map with a key that is not an atom has no tempus/1 form", Unencodable(() => Etf.Encode(new TPairs((new TInt(1), new TAtom("a"))))));
                f.Same("the tempus/1 reader refuses a float", Refusal(() => Etf.Decode(H("83463ff8000000000000"))), "bad_tag");
                f.Same("the tempus/1 reader refuses STRING_EXT", Refusal(() => Etf.Decode(H("836b0003010203"))), "bad_tag");
                f.Same("the tempus/1 reader refuses a tuple", Refusal(() => Etf.Decode(H("8368026101770474727565"))), "bad_tag");
                f.Same("the tempus/1 reader refuses a pid", Refusal(() => Etf.Decode(Pid)), "unsupported");
                f.Same("the tempus/1 reader refuses an improper list", Refusal(() => Etf.Decode(H("836c0000000161016102"))), "bad_tag");
                f.Same("the tempus/1 reader refuses a key that is not an atom", Refusal(() => Etf.Decode(H("8374000000016101770161"))), "bad_tag");
                f.Same("the tempus/1 reader keeps its own reason for an atom that is not UTF-8", Refusal(() => Etf.Decode(H("837701ff"))),
                    "an atom name is not UTF-8");
                f.Same("the tempus/1 reader refuses a big integer", Refusal(() => Etf.Decode(H("836e0900000000000000000001"))), "unsupported");
                f.Done();
            });
        }

        static void TrustFrames()
        {
            T.Check("term profile: TRUST's call and cast frames carry arguments of any shape; tempus/1's call frame is unchanged", () =>
            {
                var f = new Faults();
                f.Step("the frames", () =>
                {
                    var ints = new Term[] { new TInt(2), new TInt(40) };
                    const string termCall = "83740000000877016161027704617267736b00020228770166770361646477016d7707626565735f633377046f707473740000000077067265715f69646d0000000131770174770463616c6c77037665726101";
                    f.Same("a call with byte arguments in the Term profile", Hex.Of(Frames.TermRequestFrame("call", T.B("1"), "bees_c3", "add", ints)), termCall);
                    f.Same("the same call in tempus/1's subset is unchanged (LIST_EXT)", Hex.Of(Frames.RequestFrame("call", T.B("1"), "bees_c3", "add", ints)),
                        "83740000000877016161027704617267736c00000002610261286a770166770361646477016d7707626565735f633377046f707473740000000077067265715f69646d0000000131770174770463616c6c77037665726101");
                    f.Same("Request.Call in the Term profile writes the Term profile's frame",
                        Hex.Of(new Request.Call(T.B("1"), "bees_c3", "add", ints, EtfProfile.Term).Body()), termCall);
                    f.Same("Request.Call by default writes tempus/1's frame",
                        Hex.Of(new Request.Call(T.B("1"), "bees_c3", "add", ints).Body()), Hex.Of(Frames.RequestFrame("call", T.B("1"), "bees_c3", "add", ints)));
                    var arg = new TTuple(new TAtom("pt"), new TFloat(1.5), new TInt(-3));
                    var call = Frames.TermRequestFrame("call", T.B("2"), "m", "f", new Term[] { arg });
                    if (Etf.Decode(call, profile: AnyTerm) is TMap cm)
                    {
                        f.Same("a call with a tuple argument: its kind", cm.Get("t"), new TAtom("call"));
                        f.Same("a call with a tuple argument: its args", cm.Get("args"), new TList(arg));
                    }
                    else f.Check("a call with a tuple argument is read", false);
                    f.Same("a call with a tuple argument is no tempus/1 term", Refusal(() => Etf.Decode(call)), "bad_tag");
                    f.Same("a cast with a tuple argument, by Request.Cast in the Term profile",
                        Hex.Of(new Request.Cast(T.B("3"), "m", "f", new Term[] { arg }, EtfProfile.Term).Body()),
                        Hex.Of(Frames.TermRequestFrame("cast", T.B("3"), "m", "f", new Term[] { arg })));
                });
                f.Check("a tuple argument has no tempus/1 form", Unencodable(() => Frames.RequestFrame("call", T.B("2"), "m", "f", new Term[] { new TTuple(new TInt(1)) })));
                f.Done();
            });
            T.Check("term profile: TRUST's result frame with a value of any shape is read as a result; a tempus/1 frame is still read only in tempus/1's subset", () =>
            {
                var f = new Faults();
                var value = new TTuple(new TAtom("ok"), new TFloat(0.5));
                f.Step("the result", () =>
                {
                    var res = Frames.ResultFrame(T.B("2"), value);
                    if (Frames.ReadBody(res, 3) is Body.Result r)
                    {
                        f.Same("a result with a tuple value: its req_id", Hex.Of(r.ReqId), Hex.Of(T.B("2")));
                        f.Same("a result with a tuple value: its value", r.Value, value);
                    }
                    else f.Check("a result with a tuple value is read as a result", false);
                    f.Same("a result with a tuple value is still no tempus/1 term", Refusal(() => Etf.Decode(res)), "bad_tag");
                    f.Same("an outcome shows the value", Outcome.Show(value), "(ok,0.5)");
                    // a tempus/1 frame is still read only in tempus/1's subset
                    var advert = Etf.Encode(new TMap(("t", new TAtom("advert")), ("ver", new TFloat(1.0))), AnyTerm);
                    f.Same("a tempus/1 frame with a float is refused", Refusal(() => Frames.ReadBody(advert, 3)), "bad_tag");
                });
                f.Done();
            });
        }

        static void TrustProfile()
        {
            var Trust = EtfProfile.Trust;
            var pid = new TOpaque(Tail(Pid));
            var bits = new TBitString(new byte[] { 0x20 }, 3);
            var improper = new TImproperList(new Term[] { new TInt(1) }, new TInt(2));
            var big256 = new TBigInt(BigInteger.One << (8 * 255));       // 256 bytes of magnitude: LARGE_BIG_EXT in the Term profile
            var big255 = new TBigInt(BigInteger.One << (8 * 254));       // 255 bytes: SMALL_BIG_EXT, which TRUST carries
            T.Check("trust profile: the reader refuses what a Silica bridge refuses (bees_trust_frame's skip_tag), with its reasons", () =>
            {
                var f = new Faults();
                var bad = new (string What, string Hex, string Why)[]
                {
                    ("a pid", Hex.Of(Pid), "unsupported"),
                    ("a pid inside a tuple", "836801587703614062000000010000000000000000", "unsupported"),
                    ("a reference", Hex.Of(Reference), "unsupported"),
                    ("an export fun", Hex.Of(Export), "unsupported"),
                    ("a bit string", "834d000000010320", "unsupported"),
                    ("a bit string of 8 bits", "834d0000000108ff", "unsupported"),
                    ("an improper list [1|2]", "836c0000000161016102", "bad_tag"),
                    ("a list whose tail is a list", "836c000000016101" + "6c00000001610261" + "03", "bad_tag"),
                    ("a list with no tail", "836c000000016101", "truncated"),
                    ("LARGE_BIG_EXT", "836f0000000900000000000000000001", "unsupported"),
                    ("the old float", "8363", "unsupported"),
                    ("a compressed term", "8350", "unsupported"),
                    ("an unknown tag", "8301", "unsupported"),
                    ("a key twice (the Term profile's reason)", "8374000000026101610161016102", "duplicate_field"),
                    ("a float that is not finite (the Term profile's reason)", "83467ff0000000000000", "bad_tag"),
                };
                foreach (var (what, hex, why) in bad)
                    f.Same("the Trust reader refuses " + what, Refusal(() => Etf.Decode(H(hex), profile: Trust)), why);
                var deep = Cat(new byte[] { 0x83 }, Enumerable.Repeat(new byte[] { 0x68, 1 }, 129).SelectMany(x => x).ToArray(), new byte[] { 0x6a });
                f.Same("nested deeper than a frame's 128", Refusal(() => Etf.Decode(deep, profile: Trust)), "too_deep");
                f.Step("what TRUST carries", () =>
                {
                    f.Same("a tuple", Etf.Decode(H("8368026101770474727565"), profile: Trust), new TTuple(new TInt(1), new TAtom("true")));
                    f.Same("a tuple of a float and a proper list", Etf.Decode(H("836802463ff80000000000006c0000000161016a"), profile: Trust),
                        new TTuple(new TFloat(1.5), new TList(new TInt(1))));
                    f.Same("a big integer of 9 bytes", Etf.Decode(H("836e0900000000000000000001"), profile: Trust), new TBigInt(TwoTo64));
                    f.Same("a map with a key that is not an atom", Etf.Decode(H("8374000000016101770161"), profile: Trust), new TPairs((new TInt(1), new TAtom("a"))));
                    f.Same("a Latin-1 atom", Etf.Decode(Cat(new byte[] { 0x83, 0x64, 0, 2 }, T.B("ab")), profile: Trust), new TAtom("ab"));
                    f.Same("an integer of 255 bytes is written as SMALL_BIG_EXT and read back", Etf.Decode(Etf.Encode(big255, Trust), profile: Trust), big255);
                    f.Same("an integer of 255 bytes: SMALL_BIG_EXT", Hex.Of(Etf.Encode(big255, Trust), 3), "836eff");
                });
                f.Done();
            });
            T.Check("trust profile: the writer and TRUST's frames refuse a pid, a bit string, an improper list and an integer beyond 255 bytes", () =>
            {
                var f = new Faults();
                foreach (var (what, t) in new (string, Term)[] { ("a pid", pid), ("a bit string", bits), ("an improper list", improper), ("an integer of 256 bytes", big256) })
                {
                    f.Check(what + " is not written in the Trust profile", Unencodable(() => Etf.Encode(t, Trust)));
                    f.Check(what + " inside a tuple is not written", Unencodable(() => Etf.Encode(new TTuple(new TInt(1), t), Trust)));
                    f.Check(what + " as a map key is not written", Unencodable(() => Etf.Encode(new TPairs((t, new TInt(1))), Trust)));
                    f.Check(what + " is no argument of TRUST's call", Unencodable(() => Frames.TermRequestFrame("call", T.B("1"), "m", "f", new Term[] { t })));
                    f.Check(what + " is no argument of Request.Cast in the Term profile", Unencodable(() => new Request.Cast(T.B("1"), "m", "f", new Term[] { t }, EtfProfile.Term).Body()));
                    f.Check(what + " is no value of TRUST's result", Unencodable(() => Frames.ResultFrame(T.B("1"), t)));
                }
                f.Step("the Term profile still writes them", () =>
                {
                    f.Same("a carried pid in the Term profile", Hex.Of(Etf.Encode(pid, AnyTerm)), Hex.Of(Pid));
                    f.Same("an integer of 256 bytes in the Term profile is LARGE_BIG_EXT", Hex.Of(Etf.Encode(big256, AnyTerm), 6), "836f00000100");
                });
                f.Same("a result whose value is a pid is not read as a result", Refusal(() => Frames.ReadBody(Etf.Encode(new TMap(("t", new TAtom("result")),
                    ("ver", new TInt(1)), ("req_id", new TBin(T.B("2"))), ("value", pid)), AnyTerm), 3)), "unsupported");
                f.Same("a result whose value is an improper list is not read as a result", Refusal(() => Frames.ReadBody(Etf.Encode(new TMap(("t", new TAtom("result")),
                    ("ver", new TInt(1)), ("req_id", new TBin(T.B("2"))), ("value", improper)), AnyTerm), 3)), "bad_tag");
                f.Done();
            });
            T.Check("trust profile: a tuple and a float still go through TRUST's call and result frames", () =>
            {
                var f = new Faults();
                f.Step("the frames", () =>
                {
                    var value = new TTuple(new TAtom("ok"), new TFloat(0.5));
                    var res = Frames.ResultFrame(T.B("2"), value);
                    f.Same("a result with a tuple value: the same bytes as before",
                        Hex.Of(res), "83740000000477067265715f69646d00000001327701747706726573756c74770576616c7565680277026f6b463fe000000000000077037665726101");
                    if (Frames.ReadBody(res, 3) is Body.Result r) f.Same("a result with a tuple value: its value", r.Value, value);
                    else f.Check("a result with a tuple value is read as a result", false);
                    var arg = new TTuple(new TAtom("pt"), new TFloat(1.5), new TInt(-3));
                    var call = Frames.TermRequestFrame("call", T.B("2"), "m", "f", new Term[] { arg });
                    if (Etf.Decode(call, profile: Trust) is TMap cm) f.Same("a call with a tuple argument, read in the Trust profile: its args", cm.Get("args"), new TList(arg));
                    else f.Check("a call with a tuple argument is read in the Trust profile", false);
                });
                f.Done();
            });
            T.Check("trust profile: a call and a result nested 100 deep are written and read back (ruling NQ-28: a frame to 128); the Term profile still refuses 65", () =>
            {
                // depths as term_depth_max counts them: the frame's map at 0, its values at 1
                static Term Nested(int levels)
                {
                    Term t = new TInt(7);
                    for (int i = 0; i < levels; i++) t = new TList(new TAtom("x"), t);
                    return t;
                }
                var f = new Faults();
                f.Step("a result nested 100 deep", () =>
                {
                    var value = Nested(99);  // the value's 99 lists at 1 to 99: the 7 at 100
                    if (Frames.ReadBody(Frames.ResultFrame(T.B("9"), value), 3) is Body.Result r) f.Same("its value", r.Value, value);
                    else f.Check("a result nested 100 deep is read as a result", false);
                });
                f.Step("a call nested 100 deep", () =>
                {
                    var arg = Nested(98);  // args at 1, the argument's 98 lists at 2 to 99: the 7 at 100
                    if (Etf.Decode(Frames.TermRequestFrame("call", T.B("9"), "m", "f", new Term[] { arg }), profile: Trust) is TMap cm)
                        f.Same("its args", cm.Get("args"), new TList(arg));
                    else f.Check("a call nested 100 deep is read in the Trust profile", false);
                });
                f.Step("the ceiling: a result nested 128 deep goes both ways, one nested 129 deep neither", () =>
                {
                    var value = Nested(127);
                    if (Frames.ReadBody(Frames.ResultFrame(T.B("9"), value), 3) is Body.Result r) f.Same("a result nested 128 deep", r.Value, value);
                    else f.Check("a result nested 128 deep is read as a result", false);
                    f.Check("a result nested 129 deep is not written", Unencodable(() => Frames.ResultFrame(T.B("9"), Nested(128))));
                    // #{v => [[...[7]...]]}: its map at 0, the 7 at lists + 1
                    static byte[] FrameBytes(int lists) => H("83" + "7400000001" + "770176" + string.Concat(Enumerable.Repeat("6c00000001", lists))
                        + "6107" + string.Concat(Enumerable.Repeat("6a", lists)));
                    f.Same("the Trust reader takes a frame nested 128 deep", Refusal(() => Etf.Decode(FrameBytes(127), profile: Trust)), "accepted");
                    f.Same("the Trust reader refuses a frame nested 129 deep", Refusal(() => Etf.Decode(FrameBytes(128), profile: Trust)), "too_deep");
                });
                f.Step("the Term profile keeps 64, both ways", () =>
                {
                    f.Check("65 levels are not written in the Term profile", Unencodable(() => Etf.Encode(Nested(64), AnyTerm)));
                    f.Check("64 levels are written in the Term profile", !Unencodable(() => Etf.Encode(Nested(63), AnyTerm)));
                    f.Same("the Term reader refuses 65 levels", Refusal(() => Etf.Decode(Etf.Encode(Nested(64), Trust), profile: AnyTerm)), "too_deep");
                });
                f.Done();
            });
        }

        public static void Run()
        {
            Terms();
            OtherForms();
            Carried();
            Refusals();
            TempusUnchanged();
            TrustFrames();
            TrustProfile();
        }
    }
}
