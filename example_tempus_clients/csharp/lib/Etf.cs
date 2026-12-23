// A usable example, to be used carefully. See README.md in the directory above.
//
// The Erlang external term format (ETF), in three profiles.
//
//   Tempus  the subset tempus/2 uses: maps with atom keys, atoms, binaries, integers that fit 64 signed bits, lists.
//           Every tempus/2 frame and the token are read and written in this profile. Its bytes and its refusals are
//           those of the other example clients (the Python example is the reference on the wire).
//   Term    every term BEES's Silica codec carries (src/inter_nodal/bees_term_wire.silica, the dynamic term codec,
//           and the typed codec of tools/bees_wire_gen.py, which writes a subset of the same forms): integers of any
//           size, floats, atoms, binaries, bit strings, tuples, proper and improper lists, byte lists, maps with keys
//           of any type, and pids, references, ports and funs carried as their own bytes, never interpreted. It is
//           the right codec for terms of BEAM mode's kind; TRUST's frames are not in it (see Trust).
//   Trust   TRUST's subset of the term format (src/trust/bees_trust_frame.silica, check and skip_tag): integers of up
//           to 255 bytes of magnitude (97, 98, 110), floats (70), atoms (119, 115, 118, 100), binaries (109), byte
//           lists (107), nil (106), proper lists (108 whose tail is 106), tuples (104, 105) and maps (116, with keys
//           of any type below the frame's top level). TRUST's call, cast and result frames are read and written in
//           this profile. It is the Term profile less what a Silica bridge refuses: big integers beyond 255 bytes
//           (111), bit strings (77), improper lists, and pids, references, ports and funs (88 103 90 114 101 120 89
//           102 112 113). The reader refuses any tag outside the subset as unsupported, as skip_tag does (111, 77, the
//           carried tags, 99, 80 and any other), and a 108 whose tail is not 106 as bad_tag; the writer throws
//           ArgumentException for a value outside it. Its other checks, limits and reasons are the Term profile's,
//           except nesting: it goes as deep as a frame nested 128 deep (TrustNestingMax, the ceiling of a call, cast
//           or result frame, ruling NQ-28) where the Term profile keeps bees_term_wire's 64.
//
// The Term profile reads what bees_term_wire reads and writes what it writes, byte for byte as term_to_binary/1 of
// OTP 26+ writes it:
//
//   integer   97, 98, 110 (and 111 beyond 255 bytes); read: 97, 98, 110, 111     float  70 (NEW_FLOAT_EXT); 99 refused
//   atom      119, or 118 above 255 bytes; read: 119, 118, 115, 100             binary 109
//   bit str   77; 8 bits used in the last byte is a binary, unused bits cleared  tuple  104, or 105 above 255 elements
//   list      108 ... tail; 107 when every element is an integer 0..255, the tail is nil and there are at most 65535
//             elements; 106 for nil; read: 107 of length 0 is nil
//   map       116, atom-keyed maps in name order, other maps in the order given
//   pid 88 103, reference 90 114 101, port 120 89 102, fun 112 113: carried; only the extent is checked
//   compressed (80), the old float (99), the distribution header (68) and the other tags are refused: unsupported
//
// Limits of the Term profile, those of bees_term_wire: nesting 64 (too_deep), 65536 elements in one term (too_long),
// 1024 pairs in one map (too_long), atom names of 255 characters (too_long, bad_utf8). A map key given twice is refused
// both ways (duplicate_field when read); keys are compared by their canonical bytes, with the pairs of every map inside
// a key in the order of their own canonical bytes.
//
// Written from example_tempus_clients/writing-a-tempus-client.md section 4, the ruled design
// (development-plan/tempus-design.md sections 5 and 8) and the header of bees_term_wire.silica.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Numerics;
using System.Text;

namespace Bees.Tempus
{
    /// <summary>A body, a token or a peer this extension does not accept. Why says why.</summary>
    public sealed class Refused : Exception
    {
        public string Why { get; }
        public Refused(string why) : base(why) { Why = why; }
    }

    /// <summary>Which part of the term format a reader accepts and a writer may write.</summary>
    public enum EtfProfile
    {
        /// <summary>tempus/2's subset.</summary>
        Tempus,
        /// <summary>Every term the Silica codec carries.</summary>
        Term,
        /// <summary>
        /// TRUST's subset (bees_trust_frame): the Term profile without big integers beyond 255 bytes, bit strings,
        /// improper lists, pids, references, ports or funs.
        /// </summary>
        Trust,
    }

    /// <summary>
    /// One term. A term has one form, so two equal values are equal Terms:
    /// an integer that fits 64 signed bits is a TInt, only one beyond them is a TBigInt (Term.Integer picks);
    /// a list of integers 0..255 is a TList of TInts, however it came on the wire;
    /// a map whose keys are all atoms is a TMap, any other map is a TPairs;
    /// a bit string with all 8 bits of its last byte used is a TBin (Term.BitString picks).
    /// </summary>
    public abstract class Term
    {
        /// <summary>The integer in its one form: TInt when it fits 64 signed bits, TBigInt otherwise.</summary>
        public static Term Integer(BigInteger v) =>
            v >= long.MinValue && v <= long.MaxValue ? new TInt((long)v) : new TBigInt(v);

        /// <summary>The integer of this sign and magnitude (least significant byte first), in its one form.</summary>
        public static Term Integer(bool negative, byte[] magnitude)
        {
            var v = new BigInteger(magnitude, isUnsigned: true, isBigEndian: false);
            return Integer(negative ? -v : v);
        }

        /// <summary>The bit string of these bytes with `bits` (1..8) of the last byte used: a TBin when all 8 are.</summary>
        public static Term BitString(byte[] bytes, int bits) => bits == 8 ? new TBin(bytes) : new TBitString(bytes, bits);

        internal static bool SameBytes(byte[] a, byte[] b) => a.AsSpan().SequenceEqual(b);

        internal static int HashBytes(byte[] b)
        {
            var h = new HashCode();
            h.AddBytes(b);
            return h.ToHashCode();
        }

        internal static int HashItems(IEnumerable<Term> items)
        {
            var h = new HashCode();
            foreach (var x in items) h.Add(x);
            return h.ToHashCode();
        }
    }

    public sealed class TAtom : Term
    {
        public string Name { get; }
        public TAtom(string name) { Name = name; }
        public override bool Equals(object o) => o is TAtom a && a.Name == Name;
        public override int GetHashCode() => Name.GetHashCode();
    }

    /// <summary>An integer that fits 64 signed bits.</summary>
    public sealed class TInt : Term
    {
        public long Value { get; }
        public TInt(long value) { Value = value; }
        public override bool Equals(object o) => o is TInt a && a.Value == Value;
        public override int GetHashCode() => Value.GetHashCode();
    }

    /// <summary>An integer beyond 64 signed bits (Term profile; Trust up to 255 bytes of magnitude). One that fits is a TInt: use Term.Integer.</summary>
    public sealed class TBigInt : Term
    {
        public BigInteger Value { get; }
        public TBigInt(BigInteger value)
        {
            if (value >= long.MinValue && value <= long.MaxValue) throw new ArgumentException("an integer that fits 64 signed bits is a TInt");
            Value = value;
        }
        public override bool Equals(object o) => o is TBigInt a && a.Value == Value;
        public override int GetHashCode() => Value.GetHashCode();
    }

    /// <summary>A finite float (Term and Trust profiles; Erlang has no NaN and no infinity).</summary>
    public sealed class TFloat : Term
    {
        public double Value { get; }
        public TFloat(double value)
        {
            if (!double.IsFinite(value)) throw new ArgumentException("a float that is not finite");
            Value = value;
        }
        public override bool Equals(object o) => o is TFloat a && a.Value == Value;
        public override int GetHashCode() => Value == 0 ? 0 : Value.GetHashCode();
    }

    public sealed class TBin : Term
    {
        public byte[] Bytes { get; }
        public TBin(byte[] bytes) { Bytes = bytes; }
        public override bool Equals(object o) => o is TBin a && a.Bytes.AsSpan().SequenceEqual(Bytes);
        public override int GetHashCode() => Bytes.Length;
    }

    /// <summary>
    /// A bit string (Term profile only): Bits (1..7) of the last of one or more bytes are used, and its unused low
    /// bits are cleared here. With all 8 bits used it is a TBin: use Term.BitString.
    /// </summary>
    public sealed class TBitString : Term
    {
        public byte[] Bytes { get; }
        public int Bits { get; }
        public TBitString(byte[] bytes, int bits)
        {
            if (bytes == null || bytes.Length == 0 || bits < 1 || bits > 7)
                throw new ArgumentException("a bit string uses 1 to 7 bits of the last of 1 or more bytes (8 bits is a TBin)");
            Bytes = (byte[])bytes.Clone();
            Bytes[^1] &= (byte)(0xFF << (8 - bits));
            Bits = bits;
        }
        public override bool Equals(object o) => o is TBitString a && a.Bits == Bits && SameBytes(a.Bytes, Bytes);
        public override int GetHashCode() => HashBytes(Bytes) * 31 + Bits;
    }

    /// <summary>A tuple (Term and Trust profiles).</summary>
    public sealed class TTuple : Term
    {
        public IReadOnlyList<Term> Items { get; }
        public TTuple(IEnumerable<Term> items) { Items = items.ToList(); }
        public TTuple(params Term[] items) { Items = items.ToList(); }
        public override bool Equals(object o) => o is TTuple a && a.Items.SequenceEqual(Items);
        public override int GetHashCode() => HashItems(Items);
    }

    /// <summary>A proper list. Empty, it is nil.</summary>
    public sealed class TList : Term
    {
        public IReadOnlyList<Term> Items { get; }
        public TList(IEnumerable<Term> items) { Items = items.ToList(); }
        public TList(params Term[] items) { Items = items.ToList(); }
        public override bool Equals(object o) => o is TList a && a.Items.SequenceEqual(Items);
        public override int GetHashCode() => Items.Count;
    }

    /// <summary>A list of one or more elements whose tail is not a list (Term profile only).</summary>
    public sealed class TImproperList : Term
    {
        public IReadOnlyList<Term> Items { get; }
        public Term Tail { get; }
        public TImproperList(IEnumerable<Term> items, Term tail)
        {
            Items = items.ToList();
            if (Items.Count == 0) throw new ArgumentException("an improper list has one or more elements");
            if (tail == null || tail is TList || tail is TImproperList) throw new ArgumentException("the tail of an improper list is a list: make the one list");
            Tail = tail;
        }
        public override bool Equals(object o) => o is TImproperList a && a.Items.SequenceEqual(Items) && a.Tail.Equals(Tail);
        public override int GetHashCode() => HashItems(Items) * 31 + Tail.GetHashCode();
    }

    /// <summary>A map whose keys are atoms; a key is the atom's name. The order of the pairs is the order given or read.</summary>
    public sealed class TMap : Term
    {
        public IReadOnlyList<KeyValuePair<string, Term>> Fields { get; }
        public TMap(IEnumerable<KeyValuePair<string, Term>> fields) { Fields = fields.ToList(); }
        public TMap(params (string, Term)[] fields) { Fields = fields.Select(f => new KeyValuePair<string, Term>(f.Item1, f.Item2)).ToList(); }
        public Term Get(string key)
        {
            foreach (var f in Fields) if (f.Key == key) return f.Value;
            return null;
        }
        public bool Has(string key) => Get(key) != null;
        public override bool Equals(object o) => o is TMap a && a.Fields.Count == Fields.Count && Fields.All(f => f.Value.Equals(a.Get(f.Key)));
        public override int GetHashCode() => Fields.Count;
    }

    /// <summary>
    /// A map with a key that is not an atom (Term and Trust profiles), in the order given (the wire order, when read). Two
    /// are equal when their pairs are equal in the same order.
    /// </summary>
    public sealed class TPairs : Term
    {
        public IReadOnlyList<(Term Key, Term Value)> Pairs { get; }
        public TPairs(IEnumerable<(Term Key, Term Value)> pairs) { Pairs = pairs.ToList(); }
        public TPairs(params (Term Key, Term Value)[] pairs) { Pairs = pairs.ToList(); }
        public override bool Equals(object o) => o is TPairs a && a.Pairs.SequenceEqual(Pairs);
        public override int GetHashCode() => Pairs.Count;
    }

    /// <summary>A pid, a reference, a port or a fun (Term profile only): the term's own bytes, its tag included, not interpreted.</summary>
    public sealed class TOpaque : Term
    {
        public byte[] Bytes { get; }
        public TOpaque(byte[] bytes) { Bytes = bytes; }
        public override bool Equals(object o) => o is TOpaque a && SameBytes(a.Bytes, Bytes);
        public override int GetHashCode() => HashBytes(Bytes);
    }

    public static class Hex
    {
        public static string Of(byte[] b) => Convert.ToHexString(b).ToLowerInvariant();
        public static string Of(byte[] b, int count) => Convert.ToHexString(b, 0, Math.Min(count, b.Length)).ToLowerInvariant();

        public static byte[] Parse(string s)
        {
            if (s.Length % 2 != 0 || !s.All(Uri.IsHexDigit)) throw new ArgumentException("not hex digits in pairs");
            return Convert.FromHexString(s);
        }
    }

    public static class Etf
    {
        /// <summary>The greatest length of a frame's body (tempus/2: an entry carries an ML-KEM-1024 key and an ML-DSA-87 signature).</summary>
        public const int FrameMax = 1048576;
        /// <summary>The Term profile's limits, those of bees_term_wire: nesting, elements of one term, pairs of one map, atom length.</summary>
        public const int TermNestingMax = 64;
        /// <summary>
        /// The Trust profile's nesting limit, for reading and writing: 128, the ceiling of a call, cast or result frame
        /// (term_depth_max's ceiling, ruling NQ-28), counted as term_depth_max counts it: the frame's map at level 0,
        /// its values at level 1. This codec counts the outermost term as level 1, so the Trust profile goes to level
        /// TrustNestingMax + 1: every frame a node with term_depth_max 128 accepts. Its other limits are the Term
        /// profile's.
        /// </summary>
        public const int TrustNestingMax = 128;
        public const int TermTokensMax = 65536;
        public const int TermPairsMax = 1024;
        public const int AtomCharsMax = 255;

        static readonly UTF8Encoding StrictUtf8 = new UTF8Encoding(false, true);

        static int CompareBytes(byte[] a, byte[] b)
        {
            int n = Math.Min(a.Length, b.Length);
            for (int i = 0; i < n; i++) { int d = a[i] - b[i]; if (d != 0) return d; }
            return a.Length - b.Length;
        }

        static void U32(MemoryStream o, long n)
        {
            o.WriteByte((byte)(n >> 24)); o.WriteByte((byte)(n >> 16)); o.WriteByte((byte)(n >> 8)); o.WriteByte((byte)n);
        }

        static void U16(MemoryStream o, int n) { o.WriteByte((byte)(n >> 8)); o.WriteByte((byte)n); }

        // ---------------------------------------------------------------- writing, Tempus profile
        static void Enc(Term term, MemoryStream o)
        {
            switch (term)
            {
                case TAtom a:
                {
                    var name = Encoding.UTF8.GetBytes(a.Name);
                    if (name.Length > 255) throw new ArgumentException("atom too long for tempus/2");
                    o.WriteByte(0x77); o.WriteByte((byte)name.Length); o.Write(name, 0, name.Length);
                    break;
                }
                case TInt i:
                {
                    long v = i.Value;
                    if (v >= 0 && v <= 255) { o.WriteByte(0x61); o.WriteByte((byte)v); }
                    else if (v >= int.MinValue && v <= int.MaxValue) { o.WriteByte(0x62); U32(o, v); }
                    else
                    {
                        if (v == long.MinValue) throw new ArgumentException("integer beyond this writer");
                        ulong mag = (ulong)(v < 0 ? -v : v);
                        var digits = new List<byte>();
                        while (mag != 0) { digits.Add((byte)(mag & 0xff)); mag >>= 8; }
                        o.WriteByte(0x6e); o.WriteByte((byte)digits.Count); o.WriteByte((byte)(v < 0 ? 1 : 0)); o.Write(digits.ToArray(), 0, digits.Count);
                    }
                    break;
                }
                case TBin b:
                    o.WriteByte(0x6d); U32(o, b.Bytes.Length); o.Write(b.Bytes, 0, b.Bytes.Length);
                    break;
                case TList l:
                    if (l.Items.Count > 0)
                    {
                        o.WriteByte(0x6c); U32(o, l.Items.Count);
                        foreach (var x in l.Items) Enc(x, o);
                    }
                    o.WriteByte(0x6a);
                    break;
                case TMap m:
                {
                    o.WriteByte(0x74); U32(o, m.Fields.Count);
                    // keys in the byte order of their names: every message has exactly one byte form
                    var keys = m.Fields.Select(f => (f.Key, Encoding.UTF8.GetBytes(f.Key), f.Value)).ToList();
                    keys.Sort((x, y) => CompareBytes(x.Item2, y.Item2));
                    foreach (var k in keys) { Enc(new TAtom(k.Key), o); Enc(k.Value, o); }
                    break;
                }
                default: throw new ArgumentException("a term outside the subset");
            }
        }

        // ---------------------------------------------------------------- writing, Term profile
        static bool IsByte(Term t) => t is TInt i && i.Value >= 0 && i.Value <= 255;

        static void TermAtom(string name, MemoryStream o)
        {
            if (name.EnumerateRunes().Count() > AtomCharsMax) throw new ArgumentException("an atom of more than 255 characters");
            var raw = StrictUtf8.GetBytes(name);
            if (raw.Length <= 255) { o.WriteByte(0x77); o.WriteByte((byte)raw.Length); }
            else { o.WriteByte(0x76); U16(o, raw.Length); }
            o.Write(raw, 0, raw.Length);
        }

        static void TermInt(long v, MemoryStream o)
        {
            if (v >= 0 && v <= 255) { o.WriteByte(0x61); o.WriteByte((byte)v); }
            else if (v >= int.MinValue && v <= int.MaxValue) { o.WriteByte(0x62); U32(o, v); }
            else
            {
                ulong mag = v < 0 ? (ulong)(-(v + 1)) + 1 : (ulong)v;
                var digits = new List<byte>();
                while (mag != 0) { digits.Add((byte)(mag & 0xff)); mag >>= 8; }
                o.WriteByte(0x6e); o.WriteByte((byte)digits.Count); o.WriteByte((byte)(v < 0 ? 1 : 0)); o.Write(digits.ToArray(), 0, digits.Count);
            }
        }

        /// <summary>The atom keys of a map in the byte order of their names; a key twice has no form.</summary>
        static List<KeyValuePair<string, Term>> SortedFields(TMap m)
        {
            var seen = new HashSet<string>();
            foreach (var f in m.Fields) if (!seen.Add(f.Key)) throw new ArgumentException("a map with a key twice");
            var fields = m.Fields.ToList();
            fields.Sort((x, y) => CompareBytes(Encoding.UTF8.GetBytes(x.Key), Encoding.UTF8.GetBytes(y.Key)));
            return fields;
        }

        static void CheckKeysOnce(TPairs ps)
        {
            var seen = new HashSet<string>();
            foreach (var p in ps.Pairs)
                if (!seen.Add(Convert.ToHexString(Canonical(p.Key)))) throw new ArgumentException("a map with a key twice");
        }

        static void TermEnc(Term term, MemoryStream o, int depth, int limit = TermNestingMax)
        {
            if (depth > limit) throw new ArgumentException(limit == TermNestingMax ? "nested deeper than 64" : "nested deeper than a frame's 128");
            switch (term)
            {
                case TAtom a:
                    TermAtom(a.Name, o);
                    break;
                case TInt i:
                    TermInt(i.Value, o);
                    break;
                case TBigInt b:
                {
                    var mag = BigInteger.Abs(b.Value).ToByteArray(isUnsigned: true, isBigEndian: false);
                    if (mag.Length <= 255) { o.WriteByte(0x6e); o.WriteByte((byte)mag.Length); }
                    else { o.WriteByte(0x6f); U32(o, mag.Length); }
                    o.WriteByte((byte)(b.Value.Sign < 0 ? 1 : 0));
                    o.Write(mag, 0, mag.Length);
                    break;
                }
                case TFloat f:
                {
                    if (!double.IsFinite(f.Value)) throw new ArgumentException("a float that is not finite");
                    long bits = BitConverter.DoubleToInt64Bits(f.Value);
                    o.WriteByte(0x46);
                    for (int s = 56; s >= 0; s -= 8) o.WriteByte((byte)(bits >> s));
                    break;
                }
                case TBin b:
                    o.WriteByte(0x6d); U32(o, b.Bytes.Length); o.Write(b.Bytes, 0, b.Bytes.Length);
                    break;
                case TBitString bs:
                    // the constructor holds 1..7 bits and clears the unused ones
                    o.WriteByte(0x4d); U32(o, bs.Bytes.Length); o.WriteByte((byte)bs.Bits); o.Write(bs.Bytes, 0, bs.Bytes.Length);
                    break;
                case TTuple t:
                    if (t.Items.Count <= 255) { o.WriteByte(0x68); o.WriteByte((byte)t.Items.Count); }
                    else { o.WriteByte(0x69); U32(o, t.Items.Count); }
                    foreach (var x in t.Items) TermEnc(x, o, depth + 1, limit);
                    break;
                case TList l:
                    if (l.Items.Count == 0) o.WriteByte(0x6a);
                    else if (l.Items.Count <= 65535 && l.Items.All(IsByte))
                    {
                        o.WriteByte(0x6b); U16(o, l.Items.Count);
                        foreach (var x in l.Items) o.WriteByte((byte)((TInt)x).Value);
                    }
                    else
                    {
                        o.WriteByte(0x6c); U32(o, l.Items.Count);
                        foreach (var x in l.Items) TermEnc(x, o, depth + 1, limit);
                        o.WriteByte(0x6a);
                    }
                    break;
                case TImproperList il:
                    // the constructor holds one or more elements and a tail that is not a list
                    o.WriteByte(0x6c); U32(o, il.Items.Count);
                    foreach (var x in il.Items) TermEnc(x, o, depth + 1, limit);
                    TermEnc(il.Tail, o, depth + 1, limit);
                    break;
                case TMap m:
                {
                    if (m.Fields.Count > TermPairsMax) throw new ArgumentException("a map of more than 1024 pairs");
                    var fields = SortedFields(m);
                    o.WriteByte(0x74); U32(o, fields.Count);
                    foreach (var f in fields) { TermAtom(f.Key, o); TermEnc(f.Value, o, depth + 1, limit); }
                    break;
                }
                case TPairs ps:
                    if (ps.Pairs.Count > TermPairsMax) throw new ArgumentException("a map of more than 1024 pairs");
                    CheckKeysOnce(ps);
                    o.WriteByte(0x74); U32(o, ps.Pairs.Count);
                    foreach (var p in ps.Pairs) { TermEnc(p.Key, o, depth + 1, limit); TermEnc(p.Value, o, depth + 1, limit); }
                    break;
                case TOpaque op:
                {
                    // the bytes must be exactly one carried term
                    bool one;
                    try
                    {
                        var r = new TermReader(op.Bytes, TermNestingMax) { Pos = 0 };
                        one = r.Next(1) is TOpaque back && back.Equals(op) && r.Pos == op.Bytes.Length;
                    }
                    catch (Refused) { one = false; }
                    if (!one) throw new ArgumentException("the bytes are not one pid, reference, port or fun");
                    o.Write(op.Bytes, 0, op.Bytes.Length);
                    break;
                }
                default: throw new ArgumentException("a term of no kind this codec knows");
            }
        }

        static byte[] Concat(IEnumerable<byte[]> parts)
        {
            var o = new MemoryStream();
            foreach (var p in parts) o.Write(p, 0, p.Length);
            return o.ToArray();
        }

        static byte[] Head(byte tag, int n)
        {
            var o = new MemoryStream();
            o.WriteByte(tag); U32(o, n);
            return o.ToArray();
        }

        /// <summary>
        /// The bytes a map key is compared by: what the Term writer writes for it, with the pairs of every map inside it
        /// in the order of their own canonical bytes (so two keys that are maps with the same pairs in another order are
        /// equal).
        /// </summary>
        public static byte[] Canonical(Term t)
        {
            switch (t)
            {
                case TPairs ps:
                {
                    var parts = ps.Pairs.Select(p => Concat(new[] { Canonical(p.Key), Canonical(p.Value) })).ToList();
                    parts.Sort(CompareBytes);
                    return Concat(new[] { Head(0x74, ps.Pairs.Count) }.Concat(parts));
                }
                case TMap m:
                {
                    var o = new MemoryStream();
                    var fields = SortedFields(m);
                    o.WriteByte(0x74); U32(o, fields.Count);
                    foreach (var f in fields) { TermAtom(f.Key, o); var v = Canonical(f.Value); o.Write(v, 0, v.Length); }
                    return o.ToArray();
                }
                case TTuple tu:
                {
                    var head = tu.Items.Count <= 255 ? new byte[] { 0x68, (byte)tu.Items.Count } : Head(0x69, tu.Items.Count);
                    return Concat(new[] { head }.Concat(tu.Items.Select(Canonical)));
                }
                case TList l when !(l.Items.Count == 0 || (l.Items.Count <= 65535 && l.Items.All(IsByte))):
                    return Concat(new[] { Head(0x6c, l.Items.Count) }.Concat(l.Items.Select(Canonical)).Concat(new[] { new byte[] { 0x6a } }));
                case TImproperList il:
                    return Concat(new[] { Head(0x6c, il.Items.Count) }.Concat(il.Items.Select(Canonical)).Concat(new[] { Canonical(il.Tail) }));
                default:
                {
                    var o = new MemoryStream();
                    TermEnc(t, o, 1);
                    return o.ToArray();
                }
            }
        }

        // ---------------------------------------------------------------- writing, Trust profile
        /// <summary>
        /// Throws ArgumentException for a value TRUST does not carry, anywhere in the term (map keys included): a big
        /// integer of more than 255 bytes of magnitude, a bit string (one of 8 bits is a TBin, which TRUST carries), an
        /// improper list, a pid, a reference, a port or a fun. The Term writer then writes the rest.
        /// </summary>
        static void TrustCheck(Term term, int depth)
        {
            if (depth > TrustNestingMax + 1) throw new ArgumentException("nested deeper than a frame's 128");
            switch (term)
            {
                case TBigInt b:
                    if (BigInteger.Abs(b.Value).GetByteCount(isUnsigned: true) > 255)
                        throw new ArgumentException("TRUST carries no integer of more than 255 bytes");
                    break;
                case TBitString _: throw new ArgumentException("TRUST carries no bit string");
                case TImproperList _: throw new ArgumentException("TRUST carries no improper list");
                case TOpaque _: throw new ArgumentException("TRUST carries no pid, reference, port or fun");
                case TTuple t: foreach (var x in t.Items) TrustCheck(x, depth + 1); break;
                case TList l: foreach (var x in l.Items) TrustCheck(x, depth + 1); break;
                case TMap m: foreach (var fl in m.Fields) TrustCheck(fl.Value, depth + 1); break;
                case TPairs ps: foreach (var p in ps.Pairs) { TrustCheck(p.Key, depth + 1); TrustCheck(p.Value, depth + 1); } break;
            }
        }

        /// <summary>
        /// The bytes of a term, beginning with the version byte 131. Tempus (the default) writes tempus/2's subset and
        /// throws ArgumentException for anything else; Term writes every term the Silica codec carries; Trust writes
        /// TRUST's subset and throws ArgumentException for anything else.
        /// </summary>
        public static byte[] Encode(Term term, EtfProfile profile = EtfProfile.Tempus)
        {
            var o = new MemoryStream();
            o.WriteByte(0x83);
            if (profile == EtfProfile.Tempus) Enc(term, o);
            else
            {
                if (profile == EtfProfile.Trust) TrustCheck(term, 1);
                TermEnc(term, o, 1, profile == EtfProfile.Trust ? TrustNestingMax + 1 : TermNestingMax);
            }
            return o.ToArray();
        }

        // ---------------------------------------------------------------- reading, Tempus profile
        sealed class Reader
        {
            readonly byte[] data; readonly int depthMax;
            public int Pos;
            public Reader(byte[] data, int depthMax) { this.data = data; this.depthMax = depthMax; }

            byte[] Take(int n)
            {
                if (n < 0 || n > data.Length - Pos) throw new Refused("truncated");
                var chunk = new byte[n];
                Buffer.BlockCopy(data, Pos, chunk, 0, n);
                Pos += n;
                return chunk;
            }

            int Byte() => Take(1)[0];

            long U32() { var b = Take(4); return ((long)b[0] << 24) | ((long)b[1] << 16) | ((long)b[2] << 8) | b[3]; }

            int Count() { long n = U32(); if (n > data.Length) throw new Refused("truncated"); return (int)n; }

            static TAtom Atom(byte[] bytes)
            {
                try { return new TAtom(StrictUtf8.GetString(bytes)); }
                catch (ArgumentException) { throw new Refused("an atom name is not UTF-8"); }
            }

            public Term Next(int depth)
            {
                if (depth > depthMax) throw new Refused("too_deep");
                int tag = Byte();
                switch (tag)
                {
                    case 0x77: return Atom(Take(Byte()));
                    case 0x76: { var b = Take(2); return Atom(Take((b[0] << 8) | b[1])); }
                    case 0x61: return new TInt(Byte());
                    case 0x62: return new TInt((int)U32());
                    case 0x6e:
                    {
                        int n = Byte(); int sign = Byte();
                        if (n > 8) throw new Refused("unsupported");
                        var d = Take(n);
                        if (n == 8 && d[7] >= 0x80) throw new Refused("unsupported");
                        long v = 0;
                        for (int i = n - 1; i >= 0; i--) v = (v << 8) | d[i];
                        return new TInt(sign != 0 ? -v : v);
                    }
                    case 0x6d: return new TBin(Take(Count()));
                    case 0x6a: return new TList(Array.Empty<Term>());
                    case 0x6c:
                    {
                        int n = Count();
                        var items = new List<Term>();
                        for (int i = 0; i < n; i++) items.Add(Next(depth + 1));
                        if (Byte() != 0x6a) throw new Refused("bad_tag");
                        return new TList(items);
                    }
                    case 0x74:
                    {
                        int n = Count();
                        var m = new List<KeyValuePair<string, Term>>();
                        var seen = new HashSet<string>();
                        for (int i = 0; i < n; i++)
                        {
                            if (!(Next(depth + 1) is TAtom key)) throw new Refused("bad_tag");
                            if (!seen.Add(key.Name)) throw new Refused("duplicate_field");
                            m.Add(new KeyValuePair<string, Term>(key.Name, Next(depth + 1)));
                        }
                        return new TMap(m);
                    }
                    default:
                        throw new Refused(tag == 0x68 || tag == 0x69 || tag == 0x6b || tag == 0x46 ? "bad_tag" : "unsupported");
                }
            }
        }

        // ---------------------------------------------------------------- reading, Term and Trust profiles
        /// <summary>The tags TRUST's reader accepts (bees_trust_frame's skip_tag): any other is unsupported.</summary>
        static readonly HashSet<int> TrustTags = new HashSet<int> { 97, 98, 110, 70, 119, 115, 118, 100, 109, 107, 106, 108, 104, 105, 116 };

        sealed class TermReader
        {
            readonly byte[] data; readonly int depthMax;
            /// <summary>Reads TRUST's subset (the Trust profile) rather than every term.</summary>
            readonly bool trust;
            public int Pos;
            /// <summary>Elements read so far (the Term profile's bound on one term).</summary>
            int tokens;
            public TermReader(byte[] data, int depthMax, bool trust = false) { this.data = data; this.depthMax = depthMax; this.trust = trust; }

            void Need(long n) { if (n < 0 || n > data.Length - Pos) throw new Refused("truncated"); }

            byte[] Take(long n)
            {
                Need(n);
                var chunk = new byte[n];
                Buffer.BlockCopy(data, Pos, chunk, 0, (int)n);
                Pos += (int)n;
                return chunk;
            }

            void Skip(long n) { Need(n); Pos += (int)n; }

            int Byte() { Need(1); return data[Pos++]; }

            int U16() { var b = Take(2); return (b[0] << 8) | b[1]; }

            long U32() { var b = Take(4); return ((long)b[0] << 24) | ((long)b[1] << 16) | ((long)b[2] << 8) | b[3]; }

            /// <summary>A count of things each at least `each` bytes long, checked against the bytes that remain.</summary>
            int Count(long n, int each = 1)
            {
                if (n > (data.Length - Pos) / each) throw new Refused("truncated");
                tokens += (int)n;
                if (tokens > TermTokensMax) throw new Refused("too_long");
                return (int)n;
            }

            /// <summary>An atom's name: UTF-8 (118, 119), or Latin-1 (100, 115).</summary>
            static TAtom Atom(byte[] raw, bool latin1)
            {
                string name;
                if (latin1) name = new string(raw.Select(b => (char)b).ToArray());
                else
                {
                    try { name = StrictUtf8.GetString(raw); }
                    catch (ArgumentException) { throw new Refused("bad_utf8"); }
                }
                if (name.EnumerateRunes().Count() > AtomCharsMax) throw new Refused("too_long");
                return new TAtom(name);
            }

            /// <summary>An atom in any of its four forms, as the node of a pid, a reference or a port, or a fun's module and function.</summary>
            void AnyAtom()
            {
                switch (Byte())
                {
                    case 0x77: Atom(Take(Byte()), false); break;
                    case 0x76: Atom(Take(U16()), false); break;
                    case 0x73: Atom(Take(Byte()), true); break;
                    case 0x64: Atom(Take(U16()), true); break;
                    default: throw new Refused("bad_tag");
                }
            }

            public Term Next(int depth)
            {
                if (depth > depthMax) throw new Refused("too_deep");
                int start = Pos;
                int tag = Byte();
                if (trust && !TrustTags.Contains(tag)) throw new Refused("unsupported");
                switch (tag)
                {
                    case 0x77: return Atom(Take(Byte()), false);
                    case 0x76: return Atom(Take(U16()), false);
                    case 0x73: return Atom(Take(Byte()), true);
                    case 0x64: return Atom(Take(U16()), true);
                    case 0x61: return new TInt(Byte());
                    case 0x62: return new TInt((int)U32());
                    case 0x6e:
                    case 0x6f:
                    {
                        long n = tag == 0x6e ? Byte() : U32();
                        int sign = Byte();
                        var mag = Take(n);
                        if (sign > 1) throw new Refused("bad_tag");
                        return Term.Integer(sign == 1, mag);
                    }
                    case 0x46:
                    {
                        var b = Take(8);
                        long bits = 0;
                        foreach (var x in b) bits = (bits << 8) | x;
                        double f = BitConverter.Int64BitsToDouble(bits);
                        if (!double.IsFinite(f)) throw new Refused("bad_tag");
                        return new TFloat(f);
                    }
                    case 0x6d: return new TBin(Take(U32()));
                    case 0x4d:
                    {
                        long n = U32();
                        int bits = Byte();
                        var b = Take(n);
                        if (bits < 1 || bits > 8 || n < 1) throw new Refused("out_of_range");
                        return Term.BitString(b, bits);
                    }
                    case 0x68:
                    case 0x69:
                    {
                        int n = Count(tag == 0x68 ? Byte() : U32());
                        var items = new List<Term>(n);
                        for (int i = 0; i < n; i++) items.Add(Next(depth + 1));
                        return new TTuple(items);
                    }
                    case 0x6a: return new TList(Array.Empty<Term>());
                    case 0x6b:
                    {
                        int n = U16();
                        Count(n);
                        return new TList(Take(n).Select(x => (Term)new TInt(x)));
                    }
                    case 0x6c:
                    {
                        int n = Count(U32());
                        var items = new List<Term>(n);
                        for (int i = 0; i < n; i++) items.Add(Next(depth + 1));
                        // TRUST: a proper list only, its tail nil (skip_list's list_tail)
                        if (trust)
                        {
                            if (Byte() != 0x6a) throw new Refused("bad_tag");
                            return new TList(items);
                        }
                        // a tail that is a list makes one list: what is written after the elements is its own term
                        var tail = Next(depth + 1);
                        if (tail is TList rest) return new TList(items.Concat(rest.Items));
                        if (tail is TImproperList more) return new TImproperList(items.Concat(more.Items), more.Tail);
                        return n == 0 ? tail : new TImproperList(items, tail);
                    }
                    case 0x74:
                    {
                        int n = Count(U32(), 2);
                        if (n > TermPairsMax) throw new Refused("too_long");
                        var ps = new List<(Term Key, Term Value)>(n);
                        for (int i = 0; i < n; i++)
                        {
                            var key = Next(depth + 1);
                            ps.Add((key, Next(depth + 1)));
                        }
                        if (ps.All(p => p.Key is TAtom))
                        {
                            var names = new HashSet<string>();
                            foreach (var p in ps) if (!names.Add(((TAtom)p.Key).Name)) throw new Refused("duplicate_field");
                            return new TMap(ps.Select(p => new KeyValuePair<string, Term>(((TAtom)p.Key).Name, p.Value)));
                        }
                        var seen = new HashSet<string>();
                        foreach (var p in ps) if (!seen.Add(Convert.ToHexString(Canonical(p.Key)))) throw new Refused("duplicate_field");
                        return new TPairs(ps);
                    }
                    case 0x58: case 0x67: case 0x5a: case 0x72: case 0x65: case 0x78: case 0x59: case 0x66: case 0x70: case 0x71:
                        Carried(tag);
                        return new TOpaque(data[start..Pos]);
                    default:
                        throw new Refused(tag == 0x50 || tag == 0x63 || tag == 0x44 || tag == 0x45 || tag == 0x52 || tag == 0x75 || tag == 0x79
                            ? "unsupported" : "bad_tag");
                }
            }

            /// <summary>The extent of a pid, a reference, a port or a fun after its tag (bees_etf_scan's spans).</summary>
            void Carried(int tag)
            {
                switch (tag)
                {
                    case 0x58: AnyAtom(); Skip(12); break;                  // NEW_PID_EXT
                    case 0x67: AnyAtom(); Skip(9); break;                   // PID_EXT
                    case 0x5a:                                              // NEWER_REFERENCE_EXT
                    case 0x72:                                              // NEW_REFERENCE_EXT
                    {
                        int n = U16();
                        AnyAtom();
                        Skip((tag == 0x5a ? 4 : 1) + 4L * n);
                        break;
                    }
                    case 0x65: AnyAtom(); Skip(5); break;                   // REFERENCE_EXT
                    case 0x78: AnyAtom(); Skip(12); break;                  // V4_PORT_EXT
                    case 0x59: AnyAtom(); Skip(8); break;                   // NEW_PORT_EXT
                    case 0x66: AnyAtom(); Skip(5); break;                   // PORT_EXT
                    case 0x70:                                              // NEW_FUN_EXT: the size counts itself
                    {
                        long size = U32();
                        if (size < 4) throw new Refused("truncated");
                        Skip(size - 4);
                        break;
                    }
                    case 0x71:                                              // EXPORT_EXT: module, function, arity
                        AnyAtom();
                        AnyAtom();
                        if (Byte() != 0x61) throw new Refused("bad_tag");
                        Byte();
                        break;
                    default: throw new Refused("bad_tag");
                }
            }
        }

        /// <summary>
        /// The one term of data, which must begin with 131 and hold nothing after the term. Tempus (the default) reads
        /// tempus/2's subset; Term reads every term the Silica codec carries; Trust reads TRUST's subset. depthMax
        /// defaults to 6 for Tempus, 64 for Term and, for Trust, the level of a frame nested 128 deep (TrustNestingMax + 1).
        /// </summary>
        public static Term Decode(byte[] data, int? depthMax = null, int sizeMax = FrameMax, EtfProfile profile = EtfProfile.Tempus)
        {
            if (data.Length > sizeMax) throw new Refused("too_large");
            if (data.Length == 0) throw new Refused("truncated");
            if (data[0] != 0x83) throw new Refused("bad_version");
            Term term; int pos;
            if (profile == EtfProfile.Tempus)
            {
                var r = new Reader(data, depthMax ?? 6) { Pos = 1 };
                term = r.Next(1); pos = r.Pos;
            }
            else
            {
                var r = new TermReader(data, depthMax ?? (profile == EtfProfile.Trust ? TrustNestingMax + 1 : TermNestingMax), profile == EtfProfile.Trust) { Pos = 1 };
                term = r.Next(1); pos = r.Pos;
            }
            if (pos != data.Length) throw new Refused("trailing_bytes");
            return term;
        }
    }
}
