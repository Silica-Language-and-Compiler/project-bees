// A usable example, to be used carefully. See README.md in the directory above.
//
// The OpenSSL installed on the machine (4.1.0 or later), called as a C library through P/Invoke. Declarations only:
// there is no C code in this extension. It is used for the two algorithms .NET does not have on every platform:
// ML-KEM-1024 (the identity key and the handshake's key exchange) and ML-DSA-87 (the producer's signature on a
// token, verified here and never made). On macOS .NET 11's own MLKem and MLDsa say IsSupported false (README.md,
// "Why OpenSSL"). SHA-512, HMAC, AES-256-GCM and random bytes are .NET's own (Crypto.cs, PqNoise.cs). Only
// libcrypto is loaded: tempus/2 has no TLS.
//
// Where the library is looked for, in this order: the directory in OpenSsl.LibraryDirectory when the application
// set it before the first use; the directory in the environment variable BEES_OPENSSL_LIB; then
// /opt/homebrew/opt/openssl@4/lib and /usr/local/opt/openssl@4/lib (Homebrew on a Mac); then the system's own search
// for libcrypto.so.4 or libcrypto.4.dylib.
using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;

namespace Bees.Tempus
{
    /// <summary>OpenSSL could not be loaded or is too old.</summary>
    public sealed class OpenSslUnavailable : Exception
    {
        public OpenSslUnavailable(string why) : base(why) { }
    }

    public static unsafe class OpenSsl
    {
        const string Crypto = "bees-tempus-libcrypto";

        /// <summary>The directory that holds libcrypto, when the application names it. Set it before anything else is used.</summary>
        public static string LibraryDirectory;

        static readonly Dictionary<string, IntPtr> Loaded = new Dictionary<string, IntPtr>();

        static OpenSsl()
        {
            NativeLibrary.SetDllImportResolver(typeof(OpenSsl).Assembly, Resolve);
        }

        static IntPtr Resolve(string name, Assembly assembly, DllImportSearchPath? path)
        {
            if (name != Crypto) return IntPtr.Zero;
            lock (Loaded)
            {
                if (Loaded.TryGetValue(name, out var have)) return have;
                string stem = "libcrypto";
                bool mac = RuntimeInformation.IsOSPlatform(OSPlatform.OSX);
                string file = mac ? stem + ".4.dylib" : stem + ".so.4";
                var tried = new List<string>();
                var dirs = new List<string>();
                if (!string.IsNullOrEmpty(LibraryDirectory)) dirs.Add(LibraryDirectory);
                string env = Environment.GetEnvironmentVariable("BEES_OPENSSL_LIB");
                if (!string.IsNullOrEmpty(env)) dirs.Add(env);
                if (mac) { dirs.Add("/opt/homebrew/opt/openssl@4/lib"); dirs.Add("/usr/local/opt/openssl@4/lib"); }
                foreach (var d in dirs)
                {
                    string full = Path.Combine(d, file);
                    tried.Add(full);
                    if (NativeLibrary.TryLoad(full, out var h)) { Loaded[name] = h; return h; }
                }
                tried.Add(file);
                if (NativeLibrary.TryLoad(file, out var sys)) { Loaded[name] = sys; return sys; }
                throw new OpenSslUnavailable("OpenSSL 4.1.0 or later is needed and " + stem + " was not found (tried " + string.Join(", ", tried) +
                    "); set the environment variable BEES_OPENSSL_LIB to the directory that holds it");
            }
        }

        /// <summary>The version text of the OpenSSL in use, for example "OpenSSL 4.1.0 ...".</summary>
        public static string Version() => Marshal.PtrToStringUTF8(OpenSSL_version(0));

        /// <summary>OpenSslUnavailable unless the OpenSSL found is 4.1.0 or later.</summary>
        public static void Require()
        {
            ulong v = OpenSSL_version_num();          // 0xMNN00PP0: major, minor, patch
            if (v < 0x40100000UL) throw new OpenSslUnavailable("OpenSSL 4.1.0 or later is needed; found " + Version());
        }

        /// <summary>
        /// The handle of the loaded libcrypto: for an assembly that declares more of OpenSSL than this file does (the
        /// TEST ONLY support signs tokens with it) and resolves its own DllImports to the same library.
        /// </summary>
        public static IntPtr CryptoHandle() => Resolve(Crypto, typeof(OpenSsl).Assembly, null);

        // ---------------------------------------------------------------- the names and sizes of FIPS 203 and FIPS 204
        public const string MlKem1024 = "ML-KEM-1024";
        public const string MlDsa87 = "ML-DSA-87";
        /// <summary>OSSL_PARAM_OCTET_STRING of OpenSSL's core.h.</summary>
        public const uint OSSL_PARAM_OCTET_STRING = 5;

        /// <summary>One OSSL_PARAM of OpenSSL's core.h; an array of them ends with one whose key is null.</summary>
        [StructLayout(LayoutKind.Sequential)]
        public struct OsslParam
        {
            public IntPtr Key; public uint DataType; public IntPtr Data; public nuint DataSize; public nuint ReturnSize;
        }

        // ---------------------------------------------------------------- libcrypto
        [DllImport(Crypto)] public static extern ulong OpenSSL_version_num();
        [DllImport(Crypto)] public static extern IntPtr OpenSSL_version(int type);
        [DllImport(Crypto)] public static extern void ERR_clear_error();
        [DllImport(Crypto)] public static extern ulong ERR_peek_last_error();
        [DllImport(Crypto)] public static extern IntPtr ERR_reason_error_string(ulong e);
        [DllImport(Crypto)] public static extern IntPtr EVP_PKEY_new_raw_public_key_ex(IntPtr lib, [MarshalAs(UnmanagedType.LPUTF8Str)] string name, IntPtr propq, byte[] key, nuint len);
        [DllImport(Crypto)] public static extern int EVP_PKEY_get_raw_public_key(IntPtr pkey, byte[] pub, ref nuint len);
        [DllImport(Crypto)] public static extern int EVP_PKEY_is_a(IntPtr pkey, [MarshalAs(UnmanagedType.LPUTF8Str)] string name);
        [DllImport(Crypto)] public static extern int EVP_PKEY_get_octet_string_param(IntPtr pkey, [MarshalAs(UnmanagedType.LPUTF8Str)] string name, byte[] buf, nuint max, out nuint len);
        [DllImport(Crypto)] public static extern void EVP_PKEY_free(IntPtr pkey);
        [DllImport(Crypto)] public static extern IntPtr EVP_PKEY_CTX_new_from_name(IntPtr lib, [MarshalAs(UnmanagedType.LPUTF8Str)] string name, IntPtr propq);
        [DllImport(Crypto)] public static extern IntPtr EVP_PKEY_CTX_new_from_pkey(IntPtr lib, IntPtr pkey, IntPtr propq);
        [DllImport(Crypto)] public static extern void EVP_PKEY_CTX_free(IntPtr ctx);
        [DllImport(Crypto)] public static extern int EVP_PKEY_keygen_init(IntPtr ctx);
        [DllImport(Crypto)] public static extern int EVP_PKEY_generate(IntPtr ctx, out IntPtr pkey);
        [DllImport(Crypto)] public static extern int EVP_PKEY_encapsulate_init(IntPtr ctx, IntPtr parameters);
        [DllImport(Crypto)] public static extern int EVP_PKEY_encapsulate(IntPtr ctx, byte[] wrapped, ref nuint wrappedLen, byte[] secret, ref nuint secretLen);
        [DllImport(Crypto)] public static extern int EVP_PKEY_decapsulate_init(IntPtr ctx, IntPtr parameters);
        [DllImport(Crypto)] public static extern int EVP_PKEY_decapsulate(IntPtr ctx, byte[] secret, ref nuint secretLen, byte[] wrapped, nuint wrappedLen);
        [DllImport(Crypto)] public static extern IntPtr EVP_MD_CTX_new();
        [DllImport(Crypto)] public static extern void EVP_MD_CTX_free(IntPtr ctx);
        [DllImport(Crypto)] public static extern int EVP_DigestVerifyInit_ex(IntPtr ctx, IntPtr pctx, IntPtr mdname, IntPtr lib, IntPtr props, IntPtr pkey, OsslParam* parameters);
        [DllImport(Crypto)] public static extern int EVP_DigestVerify(IntPtr ctx, byte[] sig, nuint siglen, byte[] tbs, nuint tbslen);
        [DllImport(Crypto)] public static extern IntPtr BIO_s_mem();
        [DllImport(Crypto)] public static extern IntPtr BIO_new(IntPtr type);
        [DllImport(Crypto)] public static extern IntPtr BIO_new_mem_buf(byte* buf, int len);
        [DllImport(Crypto)] public static extern int BIO_read(IntPtr b, byte* data, int dlen);
        [DllImport(Crypto)] public static extern int BIO_free(IntPtr b);
        [DllImport(Crypto)] public static extern IntPtr PEM_read_bio_PrivateKey(IntPtr bio, IntPtr x, IntPtr cb, IntPtr u);
        [DllImport(Crypto)] public static extern int PEM_write_bio_PrivateKey(IntPtr bio, IntPtr pkey, IntPtr enc, IntPtr kstr, int klen, IntPtr cb, IntPtr u);

        /// <summary>The reason text of the last OpenSSL error, and the error queue emptied.</summary>
        public static string Reason()
        {
            ulong e = ERR_peek_last_error();
            IntPtr s = e == 0 ? IntPtr.Zero : ERR_reason_error_string(e);
            ERR_clear_error();
            return s == IntPtr.Zero ? "" : Marshal.PtrToStringUTF8(s);
        }
    }
}
