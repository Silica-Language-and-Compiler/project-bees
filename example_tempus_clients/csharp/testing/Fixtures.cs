// TEST ONLY. Keys from fixed seeds that are written in this repository, and tokens signed with them: keys that belong
// to nobody and that anyone can reproduce. Nothing in this file is part of the extension: an extension never makes a
// key from a seed and never makes or signs a token. The seeds are those of the Python test support
// (example_tempus_clients/python/testing/bees_tempus_testing.py: seed_of, fixture_key), so the two make the same keys.
//
// A token is not the same bytes on every run: ML-DSA signs with fresh randomness (the hedged form of FIPS 204). What a
// test records must therefore not hold a token's signature.
using System;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;

namespace Bees.Tempus.Testing
{
    /// <summary>
    /// TEST ONLY: what the test support calls of OpenSSL and the extension does not: a key from a seed, and ML-DSA-87
    /// signing. The library is the one the extension loaded (OpenSsl.CryptoHandle).
    /// </summary>
    static unsafe class TestOpenSsl
    {
        const string Crypto = "bees-tempus-testing-libcrypto";
        internal const int EVP_PKEY_KEYPAIR = 0x87;        // OSSL_KEYMGMT_SELECT_ALL_PARAMETERS | PUBLIC_KEY | PRIVATE_KEY

        static TestOpenSsl()
        {
            NativeLibrary.SetDllImportResolver(typeof(TestOpenSsl).Assembly, (name, assembly, path) => name == Crypto ? OpenSsl.CryptoHandle() : IntPtr.Zero);
        }

        [DllImport(Crypto)] internal static extern IntPtr EVP_PKEY_CTX_new_from_name(IntPtr lib, [MarshalAs(UnmanagedType.LPUTF8Str)] string name, IntPtr propq);
        [DllImport(Crypto)] internal static extern void EVP_PKEY_CTX_free(IntPtr ctx);
        [DllImport(Crypto)] internal static extern int EVP_PKEY_fromdata_init(IntPtr ctx);
        [DllImport(Crypto)] internal static extern int EVP_PKEY_fromdata(IntPtr ctx, out IntPtr pkey, int selection, OpenSsl.OsslParam* parameters);
        [DllImport(Crypto)] internal static extern int EVP_PKEY_get_raw_public_key(IntPtr pkey, byte[] pub, ref nuint len);
        [DllImport(Crypto)] internal static extern void EVP_PKEY_free(IntPtr pkey);
        [DllImport(Crypto)] internal static extern IntPtr EVP_MD_CTX_new();
        [DllImport(Crypto)] internal static extern void EVP_MD_CTX_free(IntPtr ctx);
        [DllImport(Crypto)] internal static extern int EVP_DigestSignInit_ex(IntPtr ctx, IntPtr pctx, IntPtr mdname, IntPtr lib, IntPtr props, IntPtr pkey, OpenSsl.OsslParam* parameters);
        [DllImport(Crypto)] internal static extern int EVP_DigestSign(IntPtr ctx, byte[] sig, ref nuint siglen, byte[] tbs, nuint tbslen);
        [DllImport(Crypto)] internal static extern void ERR_clear_error();

        /// <summary>The key of an algorithm ("ML-KEM-1024", "ML-DSA-87") from its seed (64 and 32 bytes): the key Python's from_seed_bytes makes.</summary>
        internal static IntPtr FromSeed(string algorithm, byte[] seed)
        {
            OpenSsl.Require();
            IntPtr c = EVP_PKEY_CTX_new_from_name(IntPtr.Zero, algorithm, IntPtr.Zero);
            var name = Encoding.ASCII.GetBytes("seed\0");
            try
            {
                fixed (byte* np = name)
                fixed (byte* sp = seed)
                {
                    var ps = stackalloc OpenSsl.OsslParam[2];
                    ps[0] = new OpenSsl.OsslParam { Key = (IntPtr)np, DataType = OpenSsl.OSSL_PARAM_OCTET_STRING, Data = (IntPtr)sp, DataSize = (nuint)seed.Length, ReturnSize = nuint.MaxValue };
                    ps[1] = default;
                    if (c == IntPtr.Zero || EVP_PKEY_fromdata_init(c) != 1 || EVP_PKEY_fromdata(c, out IntPtr k, EVP_PKEY_KEYPAIR, ps) != 1 || k == IntPtr.Zero)
                    {
                        ERR_clear_error();
                        throw new InvalidOperationException("no " + algorithm + " key could be made from the seed");
                    }
                    return k;
                }
            }
            finally { if (c != IntPtr.Zero) EVP_PKEY_CTX_free(c); }
        }
    }

    /// <summary>TEST ONLY: an ML-DSA-87 private key from a fixed seed: a producer that belongs to nobody.</summary>
    public sealed unsafe class SigningKey
    {
        readonly IntPtr pkey;
        /// <summary>The 2592 raw bytes of the public key.</summary>
        public byte[] Pub { get; }

        internal SigningKey(IntPtr pkey)
        {
            this.pkey = pkey;
            var raw = new byte[Crypto.ProducerPubBytes];
            nuint n = (nuint)raw.Length;
            if (TestOpenSsl.EVP_PKEY_get_raw_public_key(pkey, raw, ref n) != 1 || n != (nuint)raw.Length) throw new InvalidOperationException("not an ML-DSA-87 key");
            Pub = raw;
        }

        ~SigningKey() { TestOpenSsl.EVP_PKEY_free(pkey); }

        /// <summary>The ML-DSA-87 signature of a message with a context string: 4627 bytes, other bytes on every call.</summary>
        public byte[] Sign(byte[] message, byte[] context)
        {
            IntPtr ctx = TestOpenSsl.EVP_MD_CTX_new();
            var name = Encoding.ASCII.GetBytes("context-string\0");
            var text = context.Length == 0 ? new byte[1] : context;
            try
            {
                fixed (byte* np = name)
                fixed (byte* cp = text)
                {
                    var ps = stackalloc OpenSsl.OsslParam[2];
                    ps[0] = new OpenSsl.OsslParam { Key = (IntPtr)np, DataType = OpenSsl.OSSL_PARAM_OCTET_STRING, Data = (IntPtr)cp, DataSize = (nuint)context.Length, ReturnSize = nuint.MaxValue };
                    ps[1] = default;
                    var sig = new byte[Crypto.SigBytes];
                    nuint n = Crypto.SigBytes;
                    if (ctx == IntPtr.Zero || TestOpenSsl.EVP_DigestSignInit_ex(ctx, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, pkey, ps) != 1 ||
                        TestOpenSsl.EVP_DigestSign(ctx, sig, ref n, message, (nuint)message.Length) != 1 || n != Crypto.SigBytes)
                    {
                        TestOpenSsl.ERR_clear_error();
                        throw new InvalidOperationException("the signature could not be made");
                    }
                    return sig;
                }
            }
            finally
            {
                if (ctx != IntPtr.Zero) TestOpenSsl.EVP_MD_CTX_free(ctx);
                GC.KeepAlive(this);
            }
        }
    }

    public static class Fixtures
    {
        /// <summary>TEST ONLY: the 64 bytes first, first+1, ... (modulo 256): the seed of an identity key that belongs to nobody.</summary>
        public static byte[] Seed(int first) => Enumerable.Range(0, 64).Select(i => (byte)((first + i) % 256)).ToArray();

        /// <summary>TEST ONLY: the ML-KEM-1024 identity key of Seed(first).</summary>
        public static IdentityKey IdentityKeyOf(int first) => IdentityKey.FromHandle(TestOpenSsl.FromSeed(OpenSsl.MlKem1024, Seed(first)));

        /// <summary>TEST ONLY: the ML-DSA-87 key whose seed is the 32 bytes first, first+1, ... Key(0) is the test producer.</summary>
        public static SigningKey Key(int first) => new SigningKey(TestOpenSsl.FromSeed(OpenSsl.MlDsa87, Enumerable.Range(0, 32).Select(i => (byte)(first + i)).ToArray()));

        /// <summary>The bytes a producer signs: the ETF map of the five fields.</summary>
        public static byte[] TokenPayload(string kid, byte[] sub, string typ, long nbf, long exp) =>
            Etf.Encode(new TMap(("kid", new TBin(Encoding.UTF8.GetBytes(kid))), ("sub", new TBin(sub)), ("typ", new TAtom(typ)), ("nbf", new TInt(nbf)), ("exp", new TInt(exp))));

        /// <summary>TEST ONLY: a token signed with a fixture key: the 4627-byte signature (context "tempus/2 token") and then the payload.</summary>
        public static byte[] MakeToken(SigningKey producer, string kid, byte[] sub, string typ, long nbf, long exp)
        {
            var payload = TokenPayload(kid, sub, typ, nbf, exp);
            return Crypto.Concat(producer.Sign(payload, Crypto.TokenContext()), payload);
        }

        /// <summary>
        /// TEST ONLY: the identity of Seed(first) with a token of the test producer (Key(0), kid k1 unless said
        /// otherwise). sub (default the identity's own key) makes a token for another key.
        /// </summary>
        public static Identity Identity(int first, string typ, long nbf, long exp, string addr, string kid = "k1", SigningKey producer = null, byte[] sub = null)
        {
            var key = IdentityKeyOf(first);
            return new Identity(key, MakeToken(producer ?? Key(0), kid, sub ?? key.Pub, typ, nbf, exp), addr);
        }
    }

    /// <summary>TEST ONLY: the fixture peers by name, and the seed each one's identity key is made from.</summary>
    public static class Named
    {
        public static readonly (string Name, int Seed)[] Seeds =
            { ("node", 32), ("other", 64), ("sentinel", 128), ("bridge", 160), ("x1", 176), ("x2", 192), ("x3", 208), ("x4", 224) };

        public static int SeedOf(string name) => Seeds.First(s => s.Name == name).Seed;

        /// <summary>The 1568 bytes of the public key of the peer `name`.</summary>
        public static byte[] Pub(string name) => Fixtures.IdentityKeyOf(SeedOf(name)).Pub;

        /// <summary>The identity `name` with a token of the test producer (seed 0, kid k1 unless said otherwise).</summary>
        public static Identity Identity(string name, string typ, long nbf, long exp, string addr, string kid = "k1", SigningKey producer = null, byte[] sub = null) =>
            Fixtures.Identity(SeedOf(name), typ, nbf, exp, addr, kid, producer, sub);
    }
}
