// A usable example, to be used carefully. See README.md in the directory above.
//
// The transport of tempus/2: TCP with a PQNoise session on top (writing-a-tempus-client.md section 3;
// development-plan/semp-pqnoise.md sections 3.3, 12.5 and 14.12). There is no TLS.
//
//     Noise_pqIK_MLKEM1024_AESGCM_SHA512, prologue "tempus/2"
//
// Written from the two documents the specification names, and from the Python extension's bees_tempus_pqnoise.py, and
// from nothing of BEES's Silica sources:
//   - The Noise Protocol Framework, revision 34: the SymmetricState and CipherState of section 5, AESGCM and SHA512
//     of section 12, Split.
//   - Post Quantum Noise (Angel, Dowling, Huelsing, Schwabe, Weber, ACM CCS 2022): the pattern pqIK and the rules for
//     the tokens e, s, ekem and skem.
//
//     pqIK:   <- s
//             -> skem, e, s      (+ payload: the initiator's producer token)
//             <- ekem, skem      (+ payload: empty)
//
// ML-KEM-1024 is OpenSSL's (Crypto.cs); AES-256-GCM, SHA-512 and HMAC-SHA-512 are .NET's. The paper's SEEC step
// (mixing a long-term secret into the randomness of an encapsulation) changes nothing on the wire; this file does not
// do it and takes its randomness from OpenSSL.
//
// THE WIRE. A link frame is a 2-byte length, most significant byte first, and that many bytes. Frame 1: message 1.
// Frame 2: message 2. Then one sealed message in each frame; its plaintext is at most 65519 bytes, and the plaintexts
// of one direction, in order, are one byte stream, from which the TEMPUS frames (a 4-byte length and a body) are cut.
//
// WHEN THE PEER IS KNOWN. The dialer: when message 2 has been read; only the holder of the key it dialed can have
// written it. The listener: NOT when message 1 has been read. Message 1 carries the dialer's key, but anyone who knows
// the listener's public key can write a message 1 that carries any key; only the holder of that key can seal a
// message of the session. So Conn.Respond reads the dialer's first sealed message (kept for the first frame read)
// before it answers Stop.None, and a listener sends nothing but message 2 before that.
//
// The TCP connection is a System.Net.Sockets.Socket, and every wait on it is under the ONE deadline of the connection.
using System;
using System.Diagnostics;
using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;

namespace Bees.Tempus
{
    public static class Wire
    {
        /// <summary>The session's name.</summary>
        public const string Protocol = "Noise_pqIK_MLKEM1024_AESGCM_SHA512";
        /// <summary>The session's prologue: the protocol version.</summary>
        public const string Prologue = "tempus/2";
        /// <summary>The most bytes of one link frame, and of the plaintext of one sealed message (16 bytes are the tag).</summary>
        public const int MessageMax = 65535, PieceMax = MessageMax - 16;
        /// <summary>
        /// How long a closing side keeps reading after it has ended its own sending, so that its last frame is not
        /// destroyed by a connection reset. The value is the Python extension's.
        /// </summary>
        public const int LingerMs = 500;

        /// <summary>A clock that only goes forward, in milliseconds.</summary>
        public static long NowMs() => Stopwatch.GetTimestamp() * 1000 / Stopwatch.Frequency;

        /// <summary>The address of "host:port" for a connection; null when the text is not one or the name does not resolve to IPv4.</summary>
        internal static IPEndPoint EndPoint(string text)
        {
            int at = text.LastIndexOf(':');
            if (at <= 0 || !int.TryParse(text.AsSpan(at + 1), out int port) || port < 0 || port > 65535) return null;
            string host = text.Substring(0, at);
            if (IPAddress.TryParse(host, out var ip)) return new IPEndPoint(ip, port);
            try
            {
                foreach (var a in Dns.GetHostAddresses(host)) if (a.AddressFamily == AddressFamily.InterNetwork) return new IPEndPoint(a, port);
            }
            catch (Exception) { }
            return null;
        }
    }

    /// <summary>How a read or a handshake ended when it gave no frame. Failed: a handshake message or a sealed message was not accepted.</summary>
    internal enum Stop { None, Oversize, Closed, Timeout, Failed }

    /// <summary>Noise section 5.1, with AES-256-GCM: the nonce is 32 bits of zeros and the 64-bit counter, most significant byte first.</summary>
    internal sealed class CipherState
    {
        readonly AesGcm aead;
        ulong n;

        /// <summary>key null: no key is set yet, and Seal and Open pass their input through (Noise's EncryptWithAd with an empty key).</summary>
        internal CipherState(byte[] key) { aead = key == null ? null : new AesGcm(key, 16); }

        internal bool HasKey => aead != null;

        byte[] Nonce()
        {
            var o = new byte[12];
            for (int i = 0; i < 8; i++) o[11 - i] = (byte)(n >> (8 * i));
            return o;
        }

        /// <summary>null when the counter is used up (2^64 - 1 is reserved by Noise and never used).</summary>
        internal byte[] Seal(byte[] ad, byte[] plaintext)
        {
            if (aead == null) return plaintext;
            if (n == ulong.MaxValue) return null;
            var o = new byte[plaintext.Length + 16];
            aead.Encrypt(Nonce(), plaintext, o.AsSpan(0, plaintext.Length), o.AsSpan(plaintext.Length, 16), ad);
            n += 1;
            return o;
        }

        /// <summary>null when the message does not open.</summary>
        internal byte[] Open(byte[] ad, byte[] sealedBytes)
        {
            if (aead == null) return sealedBytes;
            if (n == ulong.MaxValue || sealedBytes.Length < 16) return null;
            var o = new byte[sealedBytes.Length - 16];
            try { aead.Decrypt(Nonce(), sealedBytes.AsSpan(0, o.Length), sealedBytes.AsSpan(o.Length, 16), o, ad); }
            catch (CryptographicException) { return null; }
            n += 1;
            return o;
        }
    }

    /// <summary>Noise section 5.2: the handshake hash h, the chaining key ck and the cipher of the handshake.</summary>
    internal sealed class SymmetricState
    {
        byte[] h, ck;
        CipherState cipher = new CipherState(null);

        internal SymmetricState()
        {
            h = new byte[64];
            var name = Encoding.ASCII.GetBytes(Wire.Protocol);
            Buffer.BlockCopy(name, 0, h, 0, name.Length);        // the name is shorter than 64 bytes: padded with zeros
            ck = (byte[])h.Clone();
        }

        // Noise's HKDF with HMAC-SHA-512: `outputs` values of 64 bytes each
        static byte[][] Hkdf(byte[] chainingKey, byte[] input, int outputs)
        {
            var temp = HMACSHA512.HashData(chainingKey, input);
            var o = new byte[outputs][];
            var last = new byte[0];
            for (int i = 1; i <= outputs; i++)
            {
                var data = new byte[last.Length + 1];
                Buffer.BlockCopy(last, 0, data, 0, last.Length);
                data[last.Length] = (byte)i;
                last = HMACSHA512.HashData(temp, data);
                o[i - 1] = last;
            }
            return o;
        }

        static byte[] Key(byte[] output) => output.AsSpan(0, 32).ToArray();

        internal void MixHash(byte[] data) { h = SHA512.HashData(Crypto.Concat(h, data)); }

        internal void MixKey(byte[] input)
        {
            var o = Hkdf(ck, input, 2);
            ck = o[0];
            cipher = new CipherState(Key(o[1]));
        }

        internal void MixKeyAndHash(byte[] input)
        {
            var o = Hkdf(ck, input, 3);
            ck = o[0];
            MixHash(o[1]);
            cipher = new CipherState(Key(o[2]));
        }

        /// <summary>EncryptAndHash; null when the counter is used up.</summary>
        internal byte[] Seal(byte[] plaintext)
        {
            var o = cipher.Seal(h, plaintext);
            if (o != null) MixHash(o);
            return o;
        }

        /// <summary>DecryptAndHash; null when the bytes do not open.</summary>
        internal byte[] Open(byte[] sealedBytes)
        {
            var o = cipher.Open(h, sealedBytes);
            if (o != null) MixHash(sealedBytes);
            return o;
        }

        /// <summary>The length on the wire of n bytes put through Seal.</summary>
        internal int Sealed(int n) => cipher.HasKey ? n + 16 : n;

        /// <summary>The two cipher states of the session: the first seals what the dialer sends, the second what the listener sends.</summary>
        internal (CipherState, CipherState) Split()
        {
            var o = Hkdf(ck, new byte[0], 2);
            return (new CipherState(Key(o[0])), new CipherState(Key(o[1])));
        }
    }

    /// <summary>
    /// One tempus/2 connection: the PQNoise session over a connected socket, with ONE deadline for all of it. It is
    /// used by one thread at a time. Reads and writes answer with values, never with exceptions: nothing a peer does
    /// throws.
    /// </summary>
    internal sealed class Conn
    {
        static readonly byte[] NoAd = new byte[0];
        readonly Socket socket;
        readonly long deadline;
        CipherState tx, rx;
        byte[] pending = new byte[0];       // plaintext of the peer's stream that no frame has taken yet
        int framesRead;
        bool open = true;
        /// <summary>The reason of the last Stop.Failed.</summary>
        internal string Why = "";
        /// <summary>The peer's public key (1568 bytes), which it has proved it holds once Initiate or Respond answered Stop.None.</summary>
        internal byte[] PeerKey;
        /// <summary>A listener: what message 1 carried as its payload (the dialer's token). A node does not look at it.</summary>
        internal byte[] Payload;
        /// <summary>A listener: whether the handshake's two messages were exchanged (the session exists) when Respond ended.</summary>
        internal bool Answered;

        /// <summary>deadline is a value of Wire.NowMs(). The socket is connected; this object closes it.</summary>
        internal Conn(Socket socket, long deadline)
        {
            this.socket = socket; this.deadline = deadline;
            socket.NoDelay = true;
        }

        // ---------------------------------------------------------------- link frames
        Stop Exact(byte[] data, long until)
        {
            int got = 0;
            try
            {
                while (got < data.Length)
                {
                    long left = until - Wire.NowMs();
                    if (left <= 0 || !socket.Poll(TimeSpan.FromMilliseconds(left), SelectMode.SelectRead)) return Stop.Timeout;
                    int n = socket.Receive(data, got, data.Length - got, SocketFlags.None);
                    if (n <= 0) return Stop.Closed;
                    got += n;
                }
            }
            catch (SocketException) { return Stop.Closed; }
            catch (ObjectDisposedException) { return Stop.Closed; }
            return Stop.None;
        }

        byte[] ReadLink(long until, out Stop stop)
        {
            var head = new byte[2];
            stop = Exact(head, until);
            if (stop != Stop.None) return null;
            var body = new byte[(head[0] << 8) | head[1]];
            stop = Exact(body, until);
            return stop == Stop.None ? body : null;
        }

        // A failure is not reported here: the next read says what happened.
        void WriteLink(byte[] body)
        {
            var o = new byte[2 + body.Length];
            o[0] = (byte)(body.Length >> 8); o[1] = (byte)body.Length;
            Buffer.BlockCopy(body, 0, o, 2, body.Length);
            int sent = 0;
            try
            {
                while (sent < o.Length)
                {
                    long left = deadline - Wire.NowMs();
                    if (left <= 0 || !socket.Poll(TimeSpan.FromMilliseconds(left), SelectMode.SelectWrite)) return;
                    sent += socket.Send(o, sent, o.Length - sent, SocketFlags.None);
                }
            }
            catch (SocketException) { }
            catch (ObjectDisposedException) { }
        }

        Stop Fail(string why) { Why = why; return Stop.Failed; }

        static byte[] Cut(byte[] m, ref int at, int n)
        {
            if (n < 0 || at + n > m.Length) return null;
            var o = m.AsSpan(at, n).ToArray();
            at += n;
            return o;
        }

        static SymmetricState Start(byte[] responderPub, byte[] prologue)
        {
            var st = new SymmetricState();
            st.MixHash(prologue);
            st.MixHash(responderPub);          // <- s
            return st;
        }

        // ---------------------------------------------------------------- the handshake
        /// <summary>
        /// The dial side: the handshake to the holder of responderPub (1568 bytes), with payload (this peer's token)
        /// in message 1. Stop.None when message 2 has been read and opened: the peer holds the key dialed.
        /// </summary>
        internal Stop Initiate(IdentityKey me, byte[] responderPub, byte[] payload, byte[] prologue = null)
        {
            var st = Start(responderPub, prologue ?? Encoding.ASCII.GetBytes(Wire.Prologue));
            // -> skem, e, s
            if (!Crypto.Encapsulate(responderPub, out byte[] ct, out byte[] secret)) return Fail("not an ML-KEM-1024 encapsulation key");
            var m1 = st.Seal(ct);
            st.MixKeyAndHash(secret);
            var e = IdentityKey.Generate();
            st.MixHash(e.Pub);
            m1 = Crypto.Concat(m1, e.Pub);
            m1 = Crypto.Concat(m1, st.Seal(me.Pub));
            m1 = Crypto.Concat(m1, st.Seal(payload ?? new byte[0]));
            if (m1.Length > Wire.MessageMax) return Fail("the payload of message 1 is too long");
            WriteLink(m1);
            // <- ekem, skem
            var m2 = ReadLink(deadline, out Stop stop);
            if (m2 == null) return stop;
            int at = 0;
            ct = Cut(m2, ref at, Crypto.CtBytes);
            if (ct == null) return Fail("a handshake message is too short");
            st.MixHash(ct);
            secret = e.Decapsulate(ct);
            if (secret == null) return Fail("a ciphertext was not accepted");
            st.MixKey(secret);
            var sealedCt = Cut(m2, ref at, st.Sealed(Crypto.CtBytes));
            if (sealedCt == null) return Fail("a handshake message is too short");
            ct = st.Open(sealedCt);
            if (ct == null) return Fail("a sealed message did not open");
            secret = me.Decapsulate(ct);
            if (secret == null) return Fail("a ciphertext was not accepted");
            st.MixKeyAndHash(secret);
            if (st.Open(Cut(m2, ref at, m2.Length - at)) == null) return Fail("a sealed message did not open");
            (tx, rx) = st.Split();
            PeerKey = (byte[])responderPub.Clone();
            return Stop.None;
        }

        /// <summary>
        /// The listen side: the handshake, and then the dialer's first sealed message is read (it stays for the first
        /// frame read). Stop.None when that message has opened: the key message 1 carried is the peer's.
        /// </summary>
        internal Stop Respond(IdentityKey me, byte[] prologue = null)
        {
            var st = Start(me.Pub, prologue ?? Encoding.ASCII.GetBytes(Wire.Prologue));
            var m1 = ReadLink(deadline, out Stop stop);
            if (m1 == null) return stop;
            // -> skem, e, s
            int at = 0;
            var sealedCt = Cut(m1, ref at, st.Sealed(Crypto.CtBytes));
            if (sealedCt == null) return Fail("a handshake message is too short");
            var ct = st.Open(sealedCt);
            var secret = me.Decapsulate(ct);
            if (secret == null) return Fail("a ciphertext was not accepted");
            st.MixKeyAndHash(secret);
            var re = Cut(m1, ref at, Crypto.PubBytes);
            if (re == null) return Fail("a handshake message is too short");
            st.MixHash(re);
            var sealedKey = Cut(m1, ref at, st.Sealed(Crypto.PubBytes));
            if (sealedKey == null) return Fail("a handshake message is too short");
            var rs = st.Open(sealedKey);
            if (rs == null) return Fail("a sealed message did not open");
            var got = st.Open(Cut(m1, ref at, m1.Length - at));
            if (got == null) return Fail("a sealed message did not open");
            // <- ekem, skem
            if (!Crypto.Encapsulate(re, out ct, out secret)) return Fail("not an ML-KEM-1024 encapsulation key");
            st.MixHash(ct);
            st.MixKey(secret);
            var m2 = ct;
            if (!Crypto.Encapsulate(rs, out ct, out secret)) return Fail("not an ML-KEM-1024 encapsulation key");
            m2 = Crypto.Concat(m2, st.Seal(ct));
            st.MixKeyAndHash(secret);
            m2 = Crypto.Concat(m2, st.Seal(new byte[0]));
            WriteLink(m2);
            (rx, tx) = st.Split();
            Answered = true;
            Payload = got;
            // the key of message 1 is a claim until the dialer's first sealed message opens
            stop = More(deadline);
            if (stop != Stop.None) return stop;
            PeerKey = rs;
            return Stop.None;
        }

        // ---------------------------------------------------------------- the session
        // The next sealed message of the peer, opened and added to `pending`.
        Stop More(long until)
        {
            var body = ReadLink(until, out Stop stop);
            if (body == null) return stop;
            var plain = rx.Open(NoAd, body);
            if (plain == null) return Fail("a sealed message did not open");
            pending = Crypto.Concat(pending, plain);
            return Stop.None;
        }

        /// <summary>Hands the bytes to the transport, each piece of at most 65519 bytes a sealed message of its own. A failure is not reported here: the next read says what happened.</summary>
        internal void Send(byte[] data)
        {
            if (tx == null) return;
            int at = 0;
            do
            {
                int n = Math.Min(Wire.PieceMax, data.Length - at);
                var piece = tx.Seal(NoAd, data.AsSpan(at, n).ToArray());
                if (piece == null) return;
                WriteLink(piece);
                at += n;
            } while (at < data.Length);
        }

        bool Take(byte[] o, out Stop stop)
        {
            stop = Stop.None;
            while (pending.Length < o.Length)
            {
                stop = More(deadline);
                if (stop != Stop.None) return false;
            }
            Buffer.BlockCopy(pending, 0, o, 0, o.Length);
            pending = pending.AsSpan(o.Length).ToArray();
            return true;
        }

        /// <summary>
        /// The next frame's body, or null with why. A frame above the ceiling is refused from its length, before its
        /// body is read. A sealed message that does not open is Stop.Failed before the first frame and Stop.Closed
        /// after it (a session that has carried a frame and then breaks is a connection that ended).
        /// </summary>
        internal byte[] Read(out Stop stop)
        {
            var head = new byte[4];
            byte[] body = null;
            if (Take(head, out stop))
            {
                long size = ((long)head[0] << 24) | ((long)head[1] << 16) | ((long)head[2] << 8) | head[3];
                if (size > Etf.FrameMax) { stop = Stop.Oversize; return null; }
                body = new byte[size];
                if (!Take(body, out stop)) body = null;
            }
            if (body == null)
            {
                if (stop == Stop.Failed && framesRead > 0) stop = Stop.Closed;
                return null;
            }
            framesRead += 1;
            return body;
        }

        /// <summary>
        /// Reads and drops what the peer still sends, until it closes or the connection's bound passes (after a
        /// key_rotated frame: closing with the peer's bytes unread could reset the connection and destroy the frame).
        /// </summary>
        internal void Drain()
        {
            while (true)
            {
                pending = new byte[0];
                if (More(deadline) != Stop.None) return;
            }
        }

        /// <summary>
        /// Close so that what was last written arrives: the TCP end of writing, then read to the peer's end for at
        /// most Wire.LingerMs. Closing with unread bytes can reset the connection, and a reset can destroy a frame the
        /// peer has not read yet. A frame carries its length, so a stream cut short is seen as one: the session has
        /// no closing message of its own.
        /// </summary>
        internal void Close()
        {
            if (!open) return;
            open = false;
            try
            {
                socket.Shutdown(SocketShutdown.Send);
                long until = Wire.NowMs() + Wire.LingerMs;
                var sink = new byte[65536];
                while (true)
                {
                    long left = until - Wire.NowMs();
                    if (left <= 0 || !socket.Poll(TimeSpan.FromMilliseconds(left), SelectMode.SelectRead)) break;
                    if (socket.Receive(sink, 0, sink.Length, SocketFlags.None) <= 0) break;
                }
            }
            catch (SocketException) { }
            catch (ObjectDisposedException) { }
            try { socket.Close(); } catch (Exception) { }
        }
    }
}
