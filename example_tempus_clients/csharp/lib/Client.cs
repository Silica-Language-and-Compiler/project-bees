// A usable example, to be used carefully. See README.md in the directory above.
//
// The client half: an ordinary TEMPUS peer over TCP and a PQNoise session (PqNoise.cs), in both positions.
// Client.Dial connects to a peer whose public key the caller knows, is admitted, sends ONE request and reads and
// checks its one reply. Listener accepts, is admitted, reads one request and answers it. What happened on a
// connection is an Outcome, a plain value; nothing a peer does throws.
//
// WHAT A DIALER MUST KNOW. A tempus/2 connection is dialed to a KEY: the handshake cannot begin without the 1568-byte
// public key of the peer, and it succeeds only with the holder of that key. An address alone reaches nobody. A
// sentinel's key comes from the application's configuration; every other peer's from its descriptor (Pub).
//
// WHAT A LISTENER LEARNS. The dialer's key, inside the handshake's first message. It is a claim until the dialer's
// first sealed message opens: the listener reads that message before it treats the key as the peer's, and before it
// sends anything. Any holder of an ML-KEM-1024 key can complete a handshake with a listener; admission then binds the
// key of the handshake to the peer's advert and token, and decides who is served.
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Globalization;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;

namespace Bees.Tempus
{
    /// <summary>
    /// What happened on one connection.
    ///
    /// What    "reply"        dialing: the reply arrived and passed every check (Body, Bytes)
    ///         "served"       listening: the peer was admitted and its request read; Sent says what went back: "reply" or "close"
    ///         "key_rotated"  the peer answered this side's advert with key_rotated, where its reply (dialing) or its
    ///                        request (listening) was due; Kid is the kid it named
    ///         "refused"      THIS side refused the peer or a frame of it; Reason says why ("key_rotated": this side sent that frame)
    ///         "closed"       the connection closed before the exchange was complete. This is all a refusal by the peer
    ///                        shows. It is also the ordinary end of a cast, which has no reply.
    ///         "timeout"      nothing came within the time allowed for the whole connection
    ///         "handshake_failed"  no tempus/2 session: the PQNoise handshake failed (dialing: the peer is not the
    ///                        holder of the key dialed), or a sealed message did not open before any frame
    ///         "unreachable"  dialing: no TCP connection, or a key that is not 1568 bytes (nothing is dialed then)
    /// Stage   where it ended: "handshake", "advert", "request", "reply", "done"
    /// Advert  the peer's descriptor, once its advert was read (also when the peer was then refused)
    /// Typ     the type in the peer's token, once the advert verified
    /// </summary>
    public sealed class Outcome
    {
        public string What = "", Stage = "", Reason = "", Typ = "", Sent = "";
        public Body Body;
        public byte[] Bytes = Array.Empty<byte>();
        public Descriptor Advert;
        public byte[] Kid;

        public Outcome(string what, string stage, string reason = "") { What = what; Stage = stage; Reason = reason; }

        /// <summary>One line with nothing of the wall clock in it.</summary>
        public string Line()
        {
            var parts = new List<string> { What };
            if (What != "reply" && What != "served") parts.Add("at=" + Stage);
            switch (Body)
            {
                case Body.Entries b: parts.Add(b.Name + " entries=[" + string.Join(",", b.List.Select(e => e.Age + ":" + e.D.Id8())) + "] store=" + b.Store); break;
                case Body.Sample b: parts.Add("sample n=" + b.N + " store=" + b.Store); break;
                case Body.Result b: parts.Add("result req_id=" + Hex.Of(b.ReqId) + " value=" + Show(b.Value)); break;
                case null: break;
                default: parts.Add(Body.Kind); break;
            }
            if (Sent.Length > 0) parts.Add("sent=" + Sent);
            if (Kid != null) parts.Add("kid=" + Hex.Of(Kid));
            if (Advert != null) parts.Add("peer=" + Advert.Id8());
            if (Typ.Length > 0) parts.Add("typ=" + Typ);
            if (Reason.Length > 0) parts.Add("reason=\"" + Reason + "\"");
            return string.Join(" ", parts);
        }

        public override string ToString() => Line();

        /// <summary>
        /// A term as text, for a line of output: every kind of Term, the Term profile's too (a TRUST result's value may
        /// be any of TRUST's subset; the others are shown all the same). A tuple is (..), an improper list [..|tail], a bit string HEX:BITS, a carried pid, reference,
        /// port or fun #HEX of its bytes, a map with keys that are not atoms {key=value,...} in its own order.
        /// </summary>
        public static string Show(Term t)
        {
            switch (t)
            {
                case TAtom a: return a.Name;
                case TInt i: return i.Value.ToString();
                case TBigInt b: return b.Value.ToString(CultureInfo.InvariantCulture);
                case TFloat f: return f.Value.ToString("R", CultureInfo.InvariantCulture);
                case TBin b: return Hex.Of(b.Bytes);
                case TBitString bs: return Hex.Of(bs.Bytes) + ":" + bs.Bits;
                case TTuple tu: return "(" + string.Join(",", tu.Items.Select(Show)) + ")";
                case TList l: return "[" + string.Join(",", l.Items.Select(Show)) + "]";
                case TImproperList il: return "[" + string.Join(",", il.Items.Select(Show)) + "|" + Show(il.Tail) + "]";
                case TMap m: return "{" + string.Join(",", m.Fields.OrderBy(f => f.Key, StringComparer.Ordinal).Select(f => f.Key + "=" + Show(f.Value))) + "}";
                case TPairs ps: return "{" + string.Join(",", ps.Pairs.Select(p => Show(p.Key) + "=" + Show(p.Value))) + "}";
                case TOpaque op: return "#" + Hex.Of(op.Bytes);
                default: return "?";
            }
        }
    }

    /// <summary>One request of a client.</summary>
    public abstract class Request
    {
        public abstract byte[] Body();

        /// <summary>Asks for up to n entries of the named store.</summary>
        public sealed class Sample : Request
        {
            public string Store; public int N;
            public Sample(string store, int n) { Store = store; N = n; }
            public override byte[] Body() => Frames.Sample(Store, N);
        }
        /// <summary>Offers entries of the named store and asks for some in return.</summary>
        public sealed class Shuffle : Request
        {
            public string Store; public IReadOnlyList<Entry> Entries;
            public Shuffle(string store, IReadOnlyList<Entry> entries) { Store = store; Entries = entries; }
            public override byte[] Body() => Frames.Shuffle(Store, Entries);
        }
        /// <summary>
        /// Asks a bridge to run a function and return its value. With the profile Tempus (the default) the arguments
        /// are terms of tempus/2's subset, written as the Python example writes them; with Trust (or Term, which here
        /// means the same: a TRUST frame is never written in the full Term profile) they may be any term of TRUST's
        /// subset (tuples, floats, integers of up to 255 bytes, maps with any keys, ...), written as term_to_binary
        /// writes them (Frames.TermRequestFrame). The result's value is read in the Trust profile either way.
        /// </summary>
        public sealed class Call : Request
        {
            public byte[] ReqId; public string Module, Function; public IReadOnlyList<Term> Args; public EtfProfile Profile;
            public Call(byte[] reqId, string module, string function, IReadOnlyList<Term> args, EtfProfile profile = EtfProfile.Tempus)
            { ReqId = reqId; Module = module; Function = function; Args = args; Profile = profile; }
            public override byte[] Body() => Request.Frame("call", ReqId, Module, Function, Args, Profile);
        }
        /// <summary>Asks a bridge to run a function; there is no reply. The profile is the one of Call.</summary>
        public sealed class Cast : Request
        {
            public byte[] ReqId; public string Module, Function; public IReadOnlyList<Term> Args; public EtfProfile Profile;
            public Cast(byte[] reqId, string module, string function, IReadOnlyList<Term> args, EtfProfile profile = EtfProfile.Tempus)
            { ReqId = reqId; Module = module; Function = function; Args = args; Profile = profile; }
            public override byte[] Body() => Request.Frame("cast", ReqId, Module, Function, Args, Profile);
        }

        static byte[] Frame(string kind, byte[] reqId, string module, string function, IReadOnlyList<Term> args, EtfProfile profile) =>
            profile == EtfProfile.Tempus ? Frames.RequestFrame(kind, reqId, module, function, args) : Frames.TermRequestFrame(kind, reqId, module, function, args);
    }

    /// <summary>
    /// Settings every connection of a client needs. None has a default: the time bound for a whole connection and the
    /// shuffle length are properties of the network the client joins.
    /// </summary>
    public sealed class Settings
    {
        public long TimeoutMs { get; }
        public int ShuffleLength { get; }
        public Settings(long timeoutMs, int shuffleLength)
        {
            if (timeoutMs <= 0) throw new ArgumentException("the time bound of a connection is positive");
            if (shuffleLength < 1 || shuffleLength > Frames.EntriesMax) throw new ArgumentException("the shuffle length is 1 to 64");
            TimeoutMs = timeoutMs; ShuffleLength = shuffleLength;
        }
    }

    /// <summary>What a Listener's handler is given: the verified request of an admitted peer.</summary>
    public sealed class Incoming
    {
        public Body Body; public Descriptor Peer; public string Typ; public int Index;
    }

    public static class Client
    {
        // One connection's state for the Outcome.
        sealed class Link
        {
            public Conn Conn; public Descriptor Advert; public string Typ = "";

            public Outcome End(string what, string stage, string reason = "", Body body = null, byte[] bytes = null, byte[] kid = null, string sent = "")
            {
                Conn.Close();
                return new Outcome(what, stage, reason) { Body = body, Bytes = bytes ?? Array.Empty<byte>(), Advert = Advert, Typ = Typ, Kid = kid, Sent = sent };
            }

            public Outcome End(Stop stop, string stage)
            {
                switch (stop)
                {
                    case Stop.Oversize: return End("refused", stage, "a frame above the ceiling");
                    case Stop.Timeout: return End("timeout", stage);
                    case Stop.Failed: return End("handshake_failed", stage, Conn.Why);
                    default: return End("closed", stage);
                }
            }
        }

        // The next frame, which must be one of the kinds wanted: the body, or the Outcome that ended the connection.
        static Body Next(Link link, string stage, int shuffleLength, out Outcome ended, params string[] want)
        {
            ended = null;
            var bytes = link.Conn.Read(out Stop stop);
            if (bytes == null) { ended = link.End(stop, stage); return null; }
            Body body;
            try { body = Frames.ReadBody(bytes, shuffleLength); }
            catch (Refused e) { ended = link.End("refused", stage, e.Why, bytes: bytes); return null; }
            if (!want.Contains(body.Kind)) { ended = link.End("refused", stage, body.Kind + " where " + string.Join(" or ", want) + " was due", bytes: bytes); return null; }
            return body;
        }

        // Admission, the same at both ends (writing-a-tempus-client.md section 6): this side's advert at once (a
        // dialer's is the first sealed message of the session; a listener has read that message by now, see
        // Conn.Respond); the peer's advert, checked against the key of the handshake. There is no challenge and no
        // response: the session is the proof of possession. null when the peer is admitted, else the Outcome.
        // A peer that refuses THIS side's token under another kid says so with a key_rotated frame where its next
        // frame is read: a dialer reads it in place of the reply, a listener in place of the request.
        // claim: the advert to send in place of this side's own (DialWithAdvert, TEST ONLY); null sends its own.
        static Outcome Admit(Link link, Identity me, Verifier verifier, int shuffleLength, Descriptor claim = null)
        {
            var conn = link.Conn;
            conn.Send(Frames.Frame(Frames.Advert(claim ?? me.Descriptor())));
            var first = Next(link, "advert", shuffleLength, out Outcome ended, "advert");
            if (first == null) return ended;
            var theirs = ((Body.Advert)first).D;
            link.Advert = theirs;
            try { link.Typ = verifier.CheckPeer(theirs, conn.PeerKey).Typ; }
            catch (Refused e)
            {
                // the one exception to silence: a token under another kid is answered with one key_rotated frame; what the
                // peer still sends is then read and dropped until it closes, so that a reset cannot destroy the frame
                if (e.Why == "key_rotated")
                {
                    conn.Send(Frames.Frame(Frames.KeyRotated(verifier.Kid)));
                    conn.Drain();
                }
                return link.End("refused", "advert", e.Why);
            }
            return null;
        }

        // The handshake's end as an Outcome; null when the session exists and the peer's key is proved.
        static Outcome Opened(Conn conn, Stop stop)
        {
            if (stop == Stop.None) return null;
            string why = conn.Why;
            conn.Close();
            if (stop == Stop.Timeout) return new Outcome("timeout", "handshake");
            return new Outcome("handshake_failed", "handshake", stop == Stop.Failed ? why : "closed during the handshake");
        }

        static void CheckEntries(Body b, string kind, string store, int most, Verifier verifier)
        {
            if (!(b is Body.Entries e) || e.Name != kind) throw new Refused(b.Kind + " where " + kind + " was due");
            if (e.Store != store) throw new Refused("the reply names another store");
            if (e.List.Count > most) throw new Refused("more entries than were asked for");
            for (int i = 0; i < e.List.Count; i++)
            {
                // one entry that does not verify refuses the whole frame: nothing of it may be used
                try { verifier.CheckEntry(e.List[i].D, store); }
                catch (Refused why) { throw new Refused("entry " + i + " does not verify: " + why.Why); }
            }
        }

        static void CheckReply(Request request, Body b, Verifier verifier)
        {
            switch (request)
            {
                case Request.Sample s: CheckEntries(b, "sample_reply", s.Store, s.N, verifier); break;
                case Request.Shuffle s: CheckEntries(b, "shuffle_reply", s.Store, Frames.EntriesMax, verifier); break;
                case Request.Call c:
                    if (!(b is Body.Result r)) throw new Refused(b.Kind + " where result was due");
                    if (!r.ReqId.AsSpan().SequenceEqual(c.ReqId)) throw new Refused("the result names another req_id");
                    break;
                default: throw new Refused(b.Kind + " where no reply was due");
            }
        }

        /// <summary>A connected socket, or null with what ("unreachable" or "timeout").</summary>
        internal static Socket Connect(IPEndPoint ep, long deadline, out string what)
        {
            what = "unreachable";
            if (ep == null) return null;
            var socket = new Socket(ep.AddressFamily, SocketType.Stream, ProtocolType.Tcp);
            try
            {
                var task = socket.ConnectAsync(ep);
                long left = deadline - Wire.NowMs();
                bool done;
                try { done = left > 0 && task.Wait(TimeSpan.FromMilliseconds(left)); }
                catch (AggregateException) { socket.Close(); return null; }
                if (!done) { what = "timeout"; socket.Close(); return null; }
                return socket;
            }
            catch (Exception) { try { socket.Close(); } catch (Exception) { } return null; }
        }

        /// <summary>
        /// Connect to the TEMPUS peer at "host:port" whose public key is key (1568 bytes: a sentinel's from the
        /// configuration, any other peer's from its descriptor), be admitted, send ONE request and read its reply. The
        /// reply must be the one the request calls for: a sample_reply or shuffle_reply for the same store, whose every
        /// entry verifies for that store, or a result with the request's req_id. A cast has no reply: its ordinary end
        /// is "closed" at stage "reply". ArgumentException for a request this client cannot make; nothing is sent then.
        /// Only the holder of key can complete the handshake, so the peer reached is the peer meant: its id is the
        /// SHA-512 of key. A key that is not 1568 bytes is refused before anything is dialed: "unreachable" at
        /// "handshake".
        /// </summary>
        public static Outcome Dial(string addr, byte[] key, Identity me, Verifier verifier, Request request, Settings settings) =>
            DialAs(addr, key, me, null, verifier, request, settings);

        /// <summary>
        /// TEST ONLY: Dial under me's key, sending advert in place of me's own advert: a peer that claims an id, a key
        /// or a token that is not its own. A node refuses such a peer at admission (an id that is not the SHA-512 of
        /// pub, a pub that is not the key of the handshake); this exists so that a test can show it. A client never
        /// sends an advert that is not its own.
        /// </summary>
        [EditorBrowsable(EditorBrowsableState.Never)]
        public static Outcome DialWithAdvert(string addr, byte[] key, Identity me, Descriptor advert, Verifier verifier, Request request, Settings settings) =>
            DialAs(addr, key, me, advert ?? throw new ArgumentNullException(nameof(advert)), verifier, request, settings);

        static Outcome DialAs(string addr, byte[] key, Identity me, Descriptor claim, Verifier verifier, Request request, Settings settings)
        {
            if (key == null || key.Length != Crypto.PubBytes) return new Outcome("unreachable", "handshake", "the peer's key is not 1568 bytes");
            // built before anything is sent: a request this client cannot make is the caller's fault
            if (request is Request.Sample rs && (rs.N < 1 || rs.N > settings.ShuffleLength)) throw new ArgumentException("n is 1 to the shuffle length");
            if (request is Request.Shuffle rsh && rsh.Entries.Count > settings.ShuffleLength) throw new ArgumentException("more entries than the shuffle length");
            var requestBody = request.Body();
            OpenSsl.Require();
            long deadline = Wire.NowMs() + settings.TimeoutMs;
            var socket = Connect(Wire.EndPoint(addr), deadline, out string what);
            if (socket == null) return new Outcome(what, "handshake");
            var link = new Link { Conn = new Conn(socket, deadline) };
            var conn = link.Conn;
            // this client's token is the payload of message 1: public, and a node does not look at it today
            var ended = Opened(conn, conn.Initiate(me.Key, key, me.Token));
            if (ended != null) return ended;
            ended = Admit(link, me, verifier, settings.ShuffleLength, claim);
            if (ended != null) return ended;
            // a call or a cast goes to a bridge or a tempus node, never to a sentinel (design sections 7 and 17.8,
            // NQ-27): a sentinel serves no call. A tempus node that serves no call closes (permission_denied, NQ-25).
            if ((request is Request.Call || request is Request.Cast) && link.Typ == "tempus_sentinel") return link.End("refused", "request", "a sentinel serves no call");
            conn.Send(Frames.Frame(requestBody));
            var bytes = conn.Read(out Stop stop);
            if (bytes == null) return link.End(stop, "reply");
            Body body;
            try
            {
                body = Frames.ReadBody(bytes, settings.ShuffleLength);
                // where the reply was due the peer may say that this client's token is under another kid than its current one
                if (body is Body.KeyRotated kr) return link.End("key_rotated", "reply", kid: kr.Kid);
                CheckReply(request, body, verifier);
            }
            catch (Refused e) { return link.End("refused", "reply", e.Why, bytes: bytes); }
            return link.End("reply", "done", body: body, bytes: bytes);
        }

        // One accepted connection of a Listener.
        internal static Outcome Serve(Socket socket, Identity identity, Verifier verifier, Settings settings,
                                      Func<Incoming, IReadOnlyList<Entry>> handler, int index)
        {
            long deadline = Wire.NowMs() + settings.TimeoutMs;
            var link = new Link { Conn = new Conn(socket, deadline) };
            var conn = link.Conn;
            var ended = Opened(conn, conn.Respond(identity.Key));
            if (ended != null) return ended;
            ended = Admit(link, identity, verifier, settings.ShuffleLength);
            if (ended != null) return ended;
            var bytes = conn.Read(out Stop stop);
            if (bytes == null) return link.End(stop, "request");
            Body body;
            try
            {
                body = Frames.ReadBody(bytes, settings.ShuffleLength);
                // where the request was due the peer may say that this side's token is under another kid than its current one
                if (body is Body.KeyRotated kr) return link.End("key_rotated", "request", kid: kr.Kid);
                if (body is Body.Entries b)
                {
                    if (b.Name != "shuffle") throw new Refused(b.Name + " where a request was due");
                    for (int i = 0; i < b.List.Count; i++)
                    {
                        try { verifier.CheckEntry(b.List[i].D, b.Store); }
                        catch (Refused why) { throw new Refused("entry " + i + " does not verify: " + why.Why); }
                    }
                }
                else if (!(body is Body.Sample)) throw new Refused(body.Kind + " where a request was due");
            }
            catch (Refused e) { return link.End("refused", "request", e.Why, bytes: bytes); }
            var answer = handler(new Incoming { Body = body, Peer = link.Advert, Typ = link.Typ, Index = index });
            if (answer == null) return link.End("served", "done", body: body, bytes: bytes, sent: "close");
            byte[] reply;
            if (body is Body.Sample s)
            {
                if (answer.Count > s.N) throw new ArgumentException("the handler answered a sample with more entries than were asked for");
                reply = Frames.SampleReply(s.Store, answer);
            }
            else
            {
                if (answer.Count > settings.ShuffleLength) throw new ArgumentException("the handler answered with more entries than the shuffle length");
                reply = Frames.ShuffleReply(((Body.Entries)body).Store, answer);
            }
            conn.Send(Frames.Frame(reply));
            return link.End("served", "done", body: body, bytes: bytes, sent: "reply");
        }
    }

    /// <summary>
    /// The listening position: a thread accepts connections on host:port, and each connection, on a thread of its own,
    /// is admitted and has ONE request read. A shuffle (every entry verified for its store first) and a sample are
    /// given to the handler, which returns the entries of the reply, or null to close with no reply. Any other request
    /// is closed with no reply. Every connection ends as one Outcome, kept in accept order.
    /// </summary>
    public sealed class Listener : IDisposable
    {
        readonly Identity identity; readonly Verifier verifier; readonly Settings settings;
        readonly Func<Incoming, IReadOnlyList<Entry>> handler;
        readonly Socket server;
        readonly Dictionary<int, Outcome> done = new Dictionary<int, Outcome>();
        readonly List<Thread> threads = new List<Thread>();
        readonly Thread acceptor;
        volatile bool stopping;
        /// <summary>The address listened on, as host:port with the port the system gave when 0 was asked for.</summary>
        public string Address { get; }

        public Listener(Identity identity, Verifier verifier, Settings settings, string host, int port, Func<Incoming, IReadOnlyList<Entry>> handler)
        {
            this.identity = identity; this.verifier = verifier; this.settings = settings; this.handler = handler;
            OpenSsl.Require();
            var ep = Wire.EndPoint(host + ":" + port) ?? throw new ArgumentException("the listen address cannot be used");
            server = new Socket(ep.AddressFamily, SocketType.Stream, ProtocolType.Tcp);
            server.SetSocketOption(SocketOptionLevel.Socket, SocketOptionName.ReuseAddress, true);
            server.Bind(ep);
            server.Listen(64);
            Address = host + ":" + ((IPEndPoint)server.LocalEndPoint).Port;
            acceptor = new Thread(Accept) { IsBackground = true, Name = "tempus-listener" };
            acceptor.Start();
        }

        void Accept()
        {
            int index = 0;
            while (!stopping)
            {
                Socket raw;
                try
                {
                    if (!server.Poll(TimeSpan.FromMilliseconds(50), SelectMode.SelectRead)) continue;
                    raw = server.Accept();
                }
                catch (Exception) { break; }
                int i = index++;
                var t = new Thread(() =>
                {
                    Outcome o;
                    try { o = Client.Serve(raw, identity, verifier, settings, handler, i); }
                    catch (Exception e)       // a fault of this program or of the handler, never the peer's doing: say so
                    {
                        try { raw.Close(); } catch (Exception) { }
                        o = new Outcome("closed", "handshake", "internal error: " + e.GetType().Name + ": " + e.Message);
                    }
                    lock (done) { done[i] = o; Monitor.PulseAll(done); }
                }) { IsBackground = true, Name = "tempus-listener-" + i };
                lock (threads) threads.Add(t);
                t.Start();
            }
        }

        /// <summary>
        /// The Outcomes of the first count connections in accept order, waiting up to waitMs for them (fewer when they
        /// did not all end in time).
        /// </summary>
        public IReadOnlyList<Outcome> Outcomes(int count, long waitMs)
        {
            long until = Wire.NowMs() + waitMs;
            lock (done)
            {
                while (!Enumerable.Range(0, count).All(done.ContainsKey))
                {
                    long left = until - Wire.NowMs();
                    if (left <= 0) break;
                    Monitor.Wait(done, (int)left);
                }
                return done.Keys.Where(k => k < count).OrderBy(k => k).Select(k => done[k]).ToList();
            }
        }

        /// <summary>Stops accepting and waits for the connections in hand to end (each is bounded by the settings' time bound).</summary>
        public void Dispose()
        {
            stopping = true;
            acceptor.Join();
            List<Thread> all;
            lock (threads) all = new List<Thread>(threads);
            foreach (var t in all) t.Join();
            try { server.Close(); } catch (Exception) { }
        }
    }
}
