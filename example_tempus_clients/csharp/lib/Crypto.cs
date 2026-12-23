// A usable example, to be used carefully. See README.md in the directory above.
//
// The cryptography of tempus/2 (contract/cryptography.md; writing-a-tempus-client.md sections 2, 3 and 5):
//   ML-KEM-1024 (FIPS 203)   a peer's identity key and the key exchange of the handshake: OpenSSL (OpenSsl.cs)
//   ML-DSA-87 (FIPS 204)     the producer's signature on a token, with the context string "tempus/2 token": verified
//                            through OpenSSL; this extension never signs anything
//   SHA-512, random bytes    .NET's own (System.Security.Cryptography)
// HMAC-SHA-512 and AES-256-GCM, also .NET's own, are used by the session alone (PqNoise.cs).
using System;
using System.IO;
using System.Security.Cryptography;
using System.Text;

namespace Bees.Tempus
{
    public static unsafe class Crypto
    {
        /// <summary>An ML-KEM-1024 public key (an encapsulation key): a peer's identity key.</summary>
        public const int PubBytes = 1568;
        /// <summary>An ML-KEM-1024 ciphertext.</summary>
        public const int CtBytes = 1568;
        /// <summary>An ML-DSA-87 public key: the producer's.</summary>
        public const int ProducerPubBytes = 2592;
        /// <summary>An ML-DSA-87 signature: the first bytes of a token.</summary>
        public const int SigBytes = 4627;

        /// <summary>The context string of the producer's signature on a token: the 14 bytes "tempus/2 token".</summary>
        public static byte[] TokenContext() => Encoding.ASCII.GetBytes("tempus/2 token");

        public static byte[] Sha512(byte[] data) => SHA512.HashData(data);

        /// <summary>The identifier of a public key: its SHA-512.</summary>
        public static byte[] PeerId(byte[] pub) => Sha512(pub);

        /// <summary>Bytes from the system's secure random source; null when it gave none.</summary>
        public static byte[] RandomBytes(int n)
        {
            try { return RandomNumberGenerator.GetBytes(n); }
            catch (CryptographicException) { return null; }
        }

        public static byte[] Concat(byte[] a, byte[] b)
        {
            var o = new byte[a.Length + b.Length];
            Buffer.BlockCopy(a, 0, o, 0, a.Length);
            Buffer.BlockCopy(b, 0, o, a.Length, b.Length);
            return o;
        }

        /// <summary>
        /// True when sig is the ML-DSA-87 signature of message under the 2592 raw bytes of a public key, made with
        /// that context string (FIPS 204: the context is an input of signing and of verifying).
        /// </summary>
        public static bool MlDsa87Verify(byte[] pub, byte[] message, byte[] sig, byte[] context)
        {
            if (pub == null || sig == null || message == null || context == null || pub.Length != ProducerPubBytes || sig.Length != SigBytes || context.Length > 255) return false;
            OpenSsl.Require();
            IntPtr k = OpenSsl.EVP_PKEY_new_raw_public_key_ex(IntPtr.Zero, OpenSsl.MlDsa87, IntPtr.Zero, pub, (nuint)pub.Length);
            if (k == IntPtr.Zero) { OpenSsl.ERR_clear_error(); return false; }
            IntPtr ctx = OpenSsl.EVP_MD_CTX_new();
            var name = Encoding.ASCII.GetBytes("context-string\0");
            // an empty context is a context all the same: the parameter then points at one byte and says length 0
            var text = context.Length == 0 ? new byte[1] : context;
            try
            {
                if (ctx == IntPtr.Zero) return false;
                fixed (byte* np = name)
                fixed (byte* cp = text)
                {
                    var ps = stackalloc OpenSsl.OsslParam[2];
                    ps[0] = new OpenSsl.OsslParam { Key = (IntPtr)np, DataType = OpenSsl.OSSL_PARAM_OCTET_STRING, Data = (IntPtr)cp, DataSize = (nuint)context.Length, ReturnSize = nuint.MaxValue };
                    ps[1] = default;
                    if (OpenSsl.EVP_DigestVerifyInit_ex(ctx, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, k, ps) != 1) return false;
                    return OpenSsl.EVP_DigestVerify(ctx, sig, (nuint)sig.Length, message, (nuint)message.Length) == 1;
                }
            }
            finally
            {
                if (ctx != IntPtr.Zero) OpenSsl.EVP_MD_CTX_free(ctx);
                OpenSsl.EVP_PKEY_free(k);
                OpenSsl.ERR_clear_error();
            }
        }

        /// <summary>
        /// ML-KEM-1024 encapsulation to a public key: the ciphertext (1568 bytes) and the shared secret (32 bytes).
        /// False when the bytes are not an encapsulation key.
        /// </summary>
        internal static bool Encapsulate(byte[] pub, out byte[] ct, out byte[] secret)
        {
            ct = null; secret = null;
            if (pub == null || pub.Length != PubBytes) return false;
            OpenSsl.Require();
            IntPtr k = OpenSsl.EVP_PKEY_new_raw_public_key_ex(IntPtr.Zero, OpenSsl.MlKem1024, IntPtr.Zero, pub, (nuint)pub.Length);
            if (k == IntPtr.Zero) { OpenSsl.ERR_clear_error(); return false; }
            IntPtr c = OpenSsl.EVP_PKEY_CTX_new_from_pkey(IntPtr.Zero, k, IntPtr.Zero);
            try
            {
                var w = new byte[CtBytes]; var s = new byte[32];
                nuint wl = CtBytes, sl = 32;
                if (c == IntPtr.Zero || OpenSsl.EVP_PKEY_encapsulate_init(c, IntPtr.Zero) != 1 ||
                    OpenSsl.EVP_PKEY_encapsulate(c, w, ref wl, s, ref sl) != 1 || wl != CtBytes || sl != 32) return false;
                ct = w; secret = s;
                return true;
            }
            finally
            {
                if (c != IntPtr.Zero) OpenSsl.EVP_PKEY_CTX_free(c);
                OpenSsl.EVP_PKEY_free(k);
                OpenSsl.ERR_clear_error();
            }
        }
    }

    /// <summary>
    /// An ML-KEM-1024 private key: a peer's TEMPUS identity, or the key of one handshake. It is held by OpenSSL; this
    /// object gives out the public key only, and nothing in the extension prints or sends the private key. WritePem
    /// writes it to a file, for the application that made it with Generate.
    /// </summary>
    public sealed unsafe class IdentityKey
    {
        readonly IntPtr pkey;
        /// <summary>The 1568 raw bytes of the public key: what a peer is known by. Its peer id is the SHA-512 of it.</summary>
        public byte[] Pub { get; }

        IdentityKey(IntPtr pkey)
        {
            this.pkey = pkey;
            var raw = new byte[Crypto.PubBytes];
            nuint n = Crypto.PubBytes;
            if (OpenSsl.EVP_PKEY_is_a(pkey, OpenSsl.MlKem1024) != 1 || OpenSsl.EVP_PKEY_get_raw_public_key(pkey, raw, ref n) != 1 || n != Crypto.PubBytes)
            {
                OpenSsl.EVP_PKEY_free(pkey);
                OpenSsl.ERR_clear_error();
                GC.SuppressFinalize(this);
                throw new ArgumentException("the identity key is not an ML-KEM-1024 key");
            }
            Pub = raw;
        }

        ~IdentityKey() { OpenSsl.EVP_PKEY_free(pkey); }

        /// <summary>A new key, from OpenSSL's random source.</summary>
        public static IdentityKey Generate()
        {
            OpenSsl.Require();
            IntPtr c = OpenSsl.EVP_PKEY_CTX_new_from_name(IntPtr.Zero, OpenSsl.MlKem1024, IntPtr.Zero);
            try
            {
                if (c == IntPtr.Zero || OpenSsl.EVP_PKEY_keygen_init(c) != 1 || OpenSsl.EVP_PKEY_generate(c, out IntPtr k) != 1 || k == IntPtr.Zero)
                {
                    OpenSsl.ERR_clear_error();
                    throw new InvalidOperationException("an ML-KEM-1024 key could not be made");
                }
                return new IdentityKey(k);
            }
            finally { if (c != IntPtr.Zero) OpenSsl.EVP_PKEY_CTX_free(c); }
        }

        /// <summary>
        /// The key of an OpenSSL EVP_PKEY the caller made. This object owns the handle from here on and frees it.
        /// ArgumentException when it is not an ML-KEM-1024 key (the handle is freed then too).
        /// </summary>
        public static IdentityKey FromHandle(IntPtr evpPkey)
        {
            if (evpPkey == IntPtr.Zero) throw new ArgumentException("no key");
            return new IdentityKey(evpPkey);
        }

        /// <summary>The key of an unencrypted PKCS#8 PEM text ("-----BEGIN PRIVATE KEY-----").</summary>
        public static IdentityKey FromPem(byte[] pem)
        {
            OpenSsl.Require();
            IntPtr k;
            fixed (byte* p = pem)
            {
                IntPtr bio = OpenSsl.BIO_new_mem_buf(p, pem.Length);
                if (bio == IntPtr.Zero) throw new InvalidOperationException("no memory for the key");
                k = OpenSsl.PEM_read_bio_PrivateKey(bio, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero);
                OpenSsl.BIO_free(bio);
            }
            if (k == IntPtr.Zero) { OpenSsl.ERR_clear_error(); throw new ArgumentException("the key file is not an unencrypted PKCS#8 PEM file"); }
            return new IdentityKey(k);
        }

        /// <summary>The key of a PEM file (PKCS#8, not encrypted). The bytes read are cleared when the key is loaded.</summary>
        public static IdentityKey FromPemFile(string path)
        {
            var pem = File.ReadAllBytes(path);
            try { return FromPem(pem); }
            finally { Array.Clear(pem, 0, pem.Length); }
        }

        // PKCS#8 PrivateKeyInfo of an ML-KEM-1024 key in its seed form: SEQUENCE { INTEGER 0, SEQUENCE { OID
        // 2.16.840.1.101.3.4.4.3 }, OCTET STRING { [0] IMPLICIT OCTET STRING of the 64 bytes of the seed } }
        static readonly byte[] SeedFormHead = { 0x30, 0x54, 0x02, 0x01, 0x00, 0x30, 0x0b, 0x06, 0x09, 0x60, 0x86, 0x48, 0x01, 0x65, 0x03, 0x04, 0x04, 0x03, 0x04, 0x42, 0x80, 0x40 };

        // The key as PEM text. PKCS#8 has three forms for an ML-KEM key: the seed, the expanded key, or both. OpenSSL
        // writes both by default and reads all three; the Python extension's library reads the seed form only (found
        // on 2026-12-22: it refuses a file OpenSSL wrote in its default form). So the seed form is written, which
        // every reader takes. A key that holds no seed (one that was loaded from a file in the expanded form) is
        // written by OpenSSL in the form it has.
        byte[] PemBytes()
        {
            var seed = new byte[64];
            var der = new byte[SeedFormHead.Length + 64];
            var b64 = new char[4 * ((der.Length + 2) / 3)];
            try
            {
                if (OpenSsl.EVP_PKEY_get_octet_string_param(pkey, "seed", seed, 64, out nuint n) == 1 && n == 64)
                {
                    Buffer.BlockCopy(SeedFormHead, 0, der, 0, SeedFormHead.Length);
                    Buffer.BlockCopy(seed, 0, der, SeedFormHead.Length, 64);
                    Convert.ToBase64CharArray(der, 0, der.Length, b64, 0);
                    var text = new StringBuilder("-----BEGIN PRIVATE KEY-----\n");
                    for (int i = 0; i < b64.Length; i += 64) text.Append(b64, i, Math.Min(64, b64.Length - i)).Append('\n');
                    text.Append("-----END PRIVATE KEY-----\n");
                    var pem = new char[text.Length];
                    text.CopyTo(0, pem, 0, pem.Length);
                    text.Clear();
                    var o = Encoding.ASCII.GetBytes(pem);
                    Array.Clear(pem, 0, pem.Length);
                    return o;
                }
                OpenSsl.ERR_clear_error();
            }
            finally
            {
                Array.Clear(seed, 0, seed.Length); Array.Clear(der, 0, der.Length); Array.Clear(b64, 0, b64.Length);
            }
            IntPtr bio = OpenSsl.BIO_new(OpenSsl.BIO_s_mem());
            if (bio == IntPtr.Zero) throw new InvalidOperationException("no memory for the key");
            var buf = new byte[16384];
            try
            {
                if (OpenSsl.PEM_write_bio_PrivateKey(bio, pkey, IntPtr.Zero, IntPtr.Zero, 0, IntPtr.Zero, IntPtr.Zero) != 1)
                {
                    OpenSsl.ERR_clear_error();
                    throw new InvalidOperationException("the key could not be written");
                }
                int n;
                fixed (byte* p = buf) n = OpenSsl.BIO_read(bio, p, buf.Length);
                if (n <= 0 || n == buf.Length) throw new InvalidOperationException("the key could not be written");
                return buf.AsSpan(0, n).ToArray();
            }
            finally
            {
                Array.Clear(buf, 0, buf.Length);
                OpenSsl.BIO_free(bio);
            }
        }

        /// <summary>
        /// Writes the key as a PEM file (PKCS#8, not encrypted, the seed form) that only its owner may read (mode 0600
        /// where the system has modes). The file is the private key: keep it as one.
        /// </summary>
        public void WritePem(string path)
        {
            var pem = PemBytes();
            try
            {
                var options = new FileStreamOptions { Mode = FileMode.Create, Access = FileAccess.Write };
                if (!OperatingSystem.IsWindows()) options.UnixCreateMode = UnixFileMode.UserRead | UnixFileMode.UserWrite;
                using (var f = new FileStream(path, options)) f.Write(pem, 0, pem.Length);
            }
            finally
            {
                Array.Clear(pem, 0, pem.Length);
                GC.KeepAlive(this);
            }
        }

        /// <summary>The shared secret (32 bytes) of a ciphertext made for this key; null when OpenSSL refuses the ciphertext.</summary>
        internal byte[] Decapsulate(byte[] ct)
        {
            if (ct == null || ct.Length != Crypto.CtBytes) return null;
            IntPtr c = OpenSsl.EVP_PKEY_CTX_new_from_pkey(IntPtr.Zero, pkey, IntPtr.Zero);
            try
            {
                var s = new byte[32];
                nuint sl = 32;
                if (c == IntPtr.Zero || OpenSsl.EVP_PKEY_decapsulate_init(c, IntPtr.Zero) != 1 ||
                    OpenSsl.EVP_PKEY_decapsulate(c, s, ref sl, ct, (nuint)ct.Length) != 1 || sl != 32) return null;
                return s;
            }
            finally
            {
                if (c != IntPtr.Zero) OpenSsl.EVP_PKEY_CTX_free(c);
                OpenSsl.ERR_clear_error();
                GC.KeepAlive(this);
            }
        }
    }
}
