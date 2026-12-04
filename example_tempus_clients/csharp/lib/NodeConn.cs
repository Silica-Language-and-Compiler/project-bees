// A usable example, to be used carefully. See README.md in the directory above.
//
// One tempus/1 connection of a node (design sections 4, 5, 8 and 10), dialed or accepted: the same until the request.
// The order, the checks, the audit events and their texts are those of src/tempus/dangerous_bees_tempus_conn.silica
// and of the TLS link under it. Any violation closes with no reply (the one exception is key_rotated) and writes one
// audit line. It runs on a thread of its own with copies of the node's values (ConnValues), and blocks only on its
// own connection, which has ONE time bound from the dial or the accept to the close (ruling NQ-14).
using System;
using System.Collections.Generic;
using System.Linq;
using System.Net.Sockets;

namespace Bees.Tempus
{
    public static class NodeChecks
    {
        /// <summary>Why a descriptor's token is refused before any key operation, in the Silica node's order and words; null when it passes.
        public static string PreWhy(Descriptor d, byte[] kid, long now, long skew, string want, out Token token)
        {
            token = null;
            try { token = Frames.ReadToken(d.Token); } catch (Refused e) { return e.Why; }
            if (!token.Kid.AsSpan().SequenceEqual(kid)) return "key_rotated";
            if (now < token.Nbf - skew) return "the token is not valid yet";
            if (now >= token.Exp + skew) return "the token has expired";
            if (!token.Sub.AsSpan().SequenceEqual(d.Pub)) return "sub is not the peer's key";
            if (want != null && token.Typ != want) return "typ is not the store's type";
            return null;
        }

        /// Why a gossiped entry of the named store does not verify without contact; null when it does.
        public static string EntryWhy(Descriptor d, string store, byte[] kid, byte[] producerKey, long now, long skew)
        {
            string why = PreWhy(d, kid, now, skew, store, out Token t);
            if (why != null) return why;
            if (!Crypto.PeerId(d.Pub).AsSpan().SequenceEqual(d.Id)) return "id is not the SHA-512 of pub";
            if (!Crypto.Ed25519Verify(producerKey, t.Payload, t.Sig)) return "the signature does not verify";
            return null;
        }

        // The atoms a program that is a Silica TEMPUS node holds for the wire: those of src/tempus/bees_tempus.atoms and
        // every atom of src/trust/bees_trust.atoms, in the order of those two files. The Silica reader refuses a map that names any other atom as
        // unknown_atom, which is what a production node says of the test unit's tick and clock frames; this set lets
        // this node say the same.
        static readonly HashSet<string> WireAtoms = new HashSet<string>
        {
            "advert", "pop_challenge", "pop_response", "key_rotated", "shuffle", "shuffle_reply", "sample", "sample_reply", "done",
            "tempus_edge", "tempus_bridge", "tempus_sentinel", "d", "id", "pub", "addr", "nonce", "sig", "kid", "store", "entries", "age", "n", "sub", "typ",
            "nbf", "exp", "t", "ver", "req_id", "m", "f", "a", "args", "opts", "value", "token", "deadline_ms", "hello", "token_present", "token_issue",
            "call", "cast", "result", "goaway", "erlang", "bad_version", "truncated", "trailing_bytes", "bad_tag", "too_large", "too_deep", "too_long",
            "out_of_range", "unknown_atom", "bad_variant", "missing_field", "duplicate_field", "unknown_field", "unsupported", "ok", "error", "dns_error",
            "connect_failed", "closed", "timeout", "protocol_error", "server_not_pinned"
        };

        // The structure check of a node. Every frame a node receives is walked before its kind is looked at, as the
        // Silica node walks it: src/tempus/bees_tempus_frame.silica (kind, kind_at, why_refused, why_refused_at) runs
        // bees_trust_frame@check(body, depth, 131072) of src/trust/bees_trust_frame.silica on every body. The walk accepts
        // integers (97, 98, 110), floats (70), atoms of the four atom tags that name an atom the program holds (else
        // unknown_atom), binaries (109), byte lists (107), proper lists (108 ending in 106, else bad_tag), tuples (104,
        // 105) and maps (116); every other tag is unsupported. At the top: one map of at most 16 pairs with atom keys,
        // none of the keys of OnceKeys twice, nested at most `depth` deep, with no trailing bytes. Depth is counted as
        // check counts it: a value of the frame's map is at depth 1, each list, tuple or map adds one for its elements.
        // The same walk as structure_reason of the Python extension (bees_tempus_codec.py), check by check and in the
        // same order. (check also bounds args at 131072 bytes; a body is at most 131072 bytes, so no args is ever longer.)
        //
        // The nesting limit (ruling NQ-28 of 2026-11-30): a frame of tempus/1 is nested at most 6 (TempusDepth), a
        // literal. TRUST's frames (call, cast, result) are nested at most the node's term_depth_max, under the literal
        // ceiling DepthCeiling (128, TRUST's). The walk runs before `t` is known, so KindAt walks with 6 and only when
        // that walk says too_deep walks again with the limit, and takes the frame only when its t is call, cast or result.
        // KindOf is KindAt with the ceiling: what a connection uses; the node then walks every call and cast with its
        // configured limit before anything is decoded, and a result its own call brought back likewise.
        //
        // The atoms a node holds: those of WireAtoms, and, on a node that serves calls, the atoms of its call table (the
        // modules and functions it exports and the atoms its application lists, as a Silica program's own atoms file).

        /// The literal nesting limit of every frame of tempus/1.
        public const int TempusDepth = 6;
        /// The literal ceiling of the nesting of a call, cast or result frame (TRUST's term_depth_max ceiling; ruling NQ-28).
        public const int DepthCeiling = 128;

        /// The keys the walk refuses twice (key_bit of src/trust/bees_trust_frame.silica).
        static readonly HashSet<string> OnceKeys = new HashSet<string> { "t", "ver", "req_id", "m", "f", "a", "args", "opts", "value", "token" };

        sealed class WalkRefused : Exception
        {
            public readonly string Why;
            public WalkRefused(string why) : base(why) { Why = why; }
        }

        static bool IsAtomTag(int tag) => tag == 119 || tag == 115 || tag == 118 || tag == 100;

        /// The header length of an atom: 2 for the tags with a one-byte length (119, 115), 3 for those with two (118, 100).
        static int AtomHeader(int tag) => tag == 119 || tag == 115 ? 2 : 3;

        /// The bytes of an atom's name, one character per byte: a name is held when its bytes spell a held atom.
        static string AtomName(byte[] s, long start, long end)
        {
            var c = new char[end - start];
            for (long i = start; i < end; i++) c[i - start] = (char)s[i];
            return new string(c);
        }

        static long U16(byte[] s, long p) => (long)s[p] << 8 | s[p + 1];
        static long U32(byte[] s, long p) => (long)s[p] << 24 | (long)s[p + 1] << 16 | (long)s[p + 2] << 8 | s[p + 3];

        /// One walk of one body: its nesting limit and the atoms it holds besides WireAtoms.
        sealed class Walker
        {
            readonly byte[] s; readonly int dmax; readonly ISet<string> extra; readonly bool anyAtom;
            /// anyAtom: no atom is judged (a span of a body that already passed the walk is only skipped)
            public Walker(byte[] s, int dmax, ISet<string> extra, bool anyAtom = false) { this.s = s; this.dmax = dmax; this.extra = extra; this.anyAtom = anyAtom; }

            long Need(long end)
            {
                if (end > s.Length) throw new WalkRefused("truncated");
                return end;
            }

            /// k terms from start, each at least one byte: refused before any is read if they cannot fit.
            long Count(long start, long k, int depth)
            {
                if (k > s.Length - start) throw new WalkRefused("truncated");
                long p = start;
                for (long i = 0; i < k; i++) p = Skip(p, depth);
                return p;
            }

            /// The position after the term at pos, nested `depth` deep.
            public long Skip(long pos, int depth)
            {
                if (depth > dmax) throw new WalkRefused("too_deep");
                if (pos >= s.Length) throw new WalkRefused("truncated");
                int tag = s[pos];
                switch (tag)
                {
                    case 97: return Need(pos + 2);
                    case 98: return Need(pos + 5);
                    case 70: return Need(pos + 9);
                    case 106: return pos + 1;
                    case 110:
                        Need(pos + 2);
                        return Need(pos + 3 + s[pos + 1]);
                    case 119: case 115: case 118: case 100:
                    {
                        int hdr = AtomHeader(tag);
                        Need(pos + hdr);
                        long end = Need(pos + hdr + (hdr == 2 ? s[pos + 1] : U16(s, pos + 1)));
                        string name = AtomName(s, pos + hdr, end);
                        if (!anyAtom && !WireAtoms.Contains(name) && (extra == null || !extra.Contains(name))) throw new WalkRefused("unknown_atom");
                        return end;
                    }
                    case 109:
                        Need(pos + 5);
                        return Need(pos + 5 + U32(s, pos + 1));
                    case 107:
                        Need(pos + 3);
                        return Need(pos + 3 + U16(s, pos + 1));
                    case 108:
                    {
                        Need(pos + 5);
                        long end = Count(pos + 5, U32(s, pos + 1), depth + 1);
                        if (end >= s.Length) throw new WalkRefused("truncated");
                        if (s[end] != 106) throw new WalkRefused("bad_tag");
                        return end + 1;
                    }
                    case 104:
                        Need(pos + 2);
                        return Count(pos + 2, s[pos + 1], depth + 1);
                    case 105:
                        Need(pos + 5);
                        return Count(pos + 5, U32(s, pos + 1), depth + 1);
                    case 116:
                        Need(pos + 5);
                        return Count(pos + 5, 2 * U32(s, pos + 1), depth + 1);
                    default:
                        throw new WalkRefused("unsupported");
                }
            }

            /// "" when the body passes, else the reason.
            public string Check()
            {
                int n = s.Length;
                if (n < 6) return n >= 1 && s[0] != 131 ? "bad_version" : "truncated";
                if (s[0] != 131) return "bad_version";
                if (s[1] != 116) return "bad_tag";
                long pairs = U32(s, 2);
                if (pairs > 16) return "too_long";
                long pos = 6;
                var seen = new HashSet<string>();
                try
                {
                    for (long i = 0; i < pairs; i++)
                    {
                        if (pos >= n) return "truncated";
                        if (!IsAtomTag(s[pos])) return "bad_tag";
                        long end = Skip(pos, 1);
                        string key = AtomName(s, pos + AtomHeader(s[pos]), end);
                        pos = Skip(end, 1);
                        if (OnceKeys.Contains(key) && !seen.Add(key)) return "duplicate_field";
                    }
                }
                catch (WalkRefused e) { return e.Why; }
                return pos == n ? "" : "trailing_bytes";
            }
        }

        /// The structure check a node makes on every frame before it looks at its kind, in the Silica node's order and
        /// with its reasons, with the literal limit of tempus/1 (6) and the atoms of WireAtoms: "" when the body passes,
        /// else the reason.
        public static string StructureReason(byte[] body) => StructureReason(body, TempusDepth, null);

        /// The same walk with the nesting limit depthMax and, besides WireAtoms, the atoms of `atoms` (null: none).
        public static string StructureReason(byte[] body, int depthMax, ISet<string> atoms) => new Walker(body, depthMax, atoms).Check();

        /// The span (start and end) of the first value under `key` in a body that passed the walk; (-1, -1) when it has none.
        static (long Start, long End) Span(byte[] body, string key)
        {
            long pos = 6;
            for (long i = 0, pairs = U32(body, 2); i < pairs; i++)
            {
                long end = SkipAny(body, pos);
                long next = SkipAny(body, end);
                if (AtomName(body, pos + AtomHeader(body[pos]), end) == key) return (end, next);
                pos = next;
            }
            return (-1, -1);
        }

        /// The position after the term at pos of a body that passed the walk (atoms are not looked at again).
        static long SkipAny(byte[] body, long pos) => new Walker(body, int.MaxValue, null, true).Skip(pos, 1);

        /// The atom of a body's `t`, for a body that passed the walk; null when it has no `t` or its `t` is no atom.
        static string TOf(byte[] body)
        {
            var (start, end) = Span(body, "t");
            if (start < 0 || !IsAtomTag(body[start])) return null;
            return AtomName(body, start + AtomHeader(body[start]), end);
        }

        static bool Rpc(string k) => k == "call" || k == "cast" || k == "result";

        /// The name of a frame's kind (the atom under `t`), or null when the body is refused by the walk with the
        /// literal ceiling for TRUST's frames (bees_tempus_frame@kind). why says why such a body is no request, in the
        /// Silica node's words: the walk's reason, or "unknown kind" for a body that passes it. Every frame is walked
        /// first, whatever its kind: a call or a cast whose args hold tuples or floats is a call or a cast; a tempus/1
        /// frame that passes the walk is then read by its kind's decoder (Frames.ReadBody), which reads tempus/1's
        /// subset only and says what it refuses.
        public static string KindOf(byte[] bytes, out string why) => KindAt(bytes, DepthCeiling, null, out why);

        /// KindOf with the nesting limit depthMax for TRUST's frames (6 for every other frame) and the held atoms
        /// `atoms` besides WireAtoms (bees_tempus_frame@kind_at, @why_refused_at).
        public static string KindAt(byte[] bytes, int depthMax, ISet<string> atoms, out string why)
        {
            int lim = Math.Min(depthMax, DepthCeiling);
            string c = StructureReason(bytes, TempusDepth, atoms);
            if (c.Length == 0)
            {
                string k = TOf(bytes);
                // a frame the walk with 6 passed: a call, cast or result is also held to a limit below 6
                if (Rpc(k) && depthMax < TempusDepth)
                {
                    string c2 = StructureReason(bytes, depthMax, atoms);
                    if (c2.Length > 0) { why = c2; return null; }
                }
                why = "unknown kind";
                return k;
            }
            // refused as too deep by the walk with 6: taken only when the walk with the limit passes and it is a call, cast or result
            if (c == "too_deep" && depthMax > TempusDepth)
            {
                string c2 = StructureReason(bytes, lim, atoms);
                if (c2.Length > 0) { why = c2; return null; }
                string k = TOf(bytes);
                if (Rpc(k)) { why = "unknown kind"; return k; }
                why = "too_deep";
                return null;
            }
            why = c;
            return null;
        }

        /// Why KindAt answered null, in the Silica node's words (bees_tempus_frame@why_refused_at).
        public static string WhyRefusedAt(byte[] bytes, int depthMax, ISet<string> atoms)
        {
            KindAt(bytes, depthMax, atoms, out string why);
            return why;
        }

        /// TRUST's request check of a call or cast frame (bees_trust_frame@parse_req): the walk with depthMax and the
        /// held atoms, then t, ver, req_id, m, f, a, args and opts, in that order, with TRUST's words. Args is the
        /// still-undecoded span of args (the MFA table's check reads it).
        public sealed class Req
        {
            /// 0 when the frame is a well-formed request.
            public int Code;
            public string What = "";
            public string Kind = "";
            public byte[] ReqId;
            public string M, F;
            public int A;
            public byte[] ArgsSpan;
            /// "m:f/arity", the spellings of the atoms and the arity in decimal.
            public string Mfa => M + ":" + F + "/" + A;
        }

        static Req Bad(int code, string what) => new Req { Code = code, What = what };

        /// One value of a body that passed the walk, decoded alone in TRUST's profile; null when it is missing or does not decode.
        static Term Value(byte[] body, string key)
        {
            var (start, end) = Span(body, key);
            if (start < 0) return null;
            var one = new byte[1 + end - start];
            one[0] = 131;
            Buffer.BlockCopy(body, (int)start, one, 1, (int)(end - start));
            try { return Etf.Decode(one, DepthCeiling + 1, Etf.FrameMax, EtfProfile.Trust); }
            catch (Refused) { return null; }
        }

        /// The element count of a list span (nil, a list, or a byte list); -1 when it is missing or no list (list_len).
        static long ListLen(byte[] body, long start)
        {
            if (start < 0) return -1;
            switch (body[start])
            {
                case 106: return 0;
                case 108: return U32(body, start + 1);
                case 107: return U16(body, start + 1);
                default: return -1;
            }
        }

        public static Req ParseRequest(byte[] body, int depthMax, ISet<string> atoms)
        {
            string c = StructureReason(body, depthMax, atoms);
            if (c.Length > 0) return Bad(1, c);
            var t = Value(body, "t") as TAtom;
            var ver = Value(body, "ver") as TInt;
            if (t == null || (t.Name != "call" && t.Name != "cast") || ver == null || ver.Value != 1) return Bad(20, "t is not call or cast, or ver is not 1");
            var rid = Value(body, "req_id") as TBin;
            if (rid == null || rid.Bytes.Length < 1 || rid.Bytes.Length > Frames.ReqIdMax) return Bad(20, "req_id missing or not 1 to 16 bytes");
            var m = Value(body, "m") as TAtom;
            var f = Value(body, "f") as TAtom;
            if (m == null || f == null) return Bad(20, "m or f is not an atom");
            long a = Value(body, "a") is TInt ai ? ai.Value : -1;
            if (a < 0 || a > 255) return Bad(20, "a is not an arity");
            var (argsStart, argsEnd) = Span(body, "args");
            if (ListLen(body, argsStart) != a) return Bad(20, "args is not a list of a elements");
            var (optsStart, _) = Span(body, "opts");
            if (optsStart >= 0 && body[optsStart] != 116) return Bad(20, "opts is not a map");
            var span = new byte[argsEnd - argsStart];
            Buffer.BlockCopy(body, (int)argsStart, span, 0, span.Length);
            return new Req { Code = 0, What = "request", Kind = t.Name, ReqId = rid.Bytes, M = m.Name, F = f.Name, A = (int)a, ArgsSpan = span };
        }
    }

    internal sealed class NodeConn
    {
        sealed class Ended : Exception
        {
            public string Event; public byte[] Kid;
            public Ended(string ev, byte[] kid = null) { Event = ev; Kid = kid; }
        }

        readonly TempusNode node;
        readonly ConnValues v;
        readonly string tag;
        Descriptor peer;
        Conn conn;
        Certificate certificate;
        // Ruling NQ-19: an accepted peer's refusals are told to the node, which on a node that serves calls raises that
        // peer's score. accepted: this is an accepted connection past the node's own refusals (inflight, clock); cid its
        // number; stage, as the phases of src/tempus/dangerous_bees_tempus_conn.silica: 2 the advert and its checks, 3 the
        // identity hash, 4 the producer's signature, 5 and on from the proof of possession (the token is then verified).
        bool accepted;
        int cid;
        int stage;

        internal NodeConn(TempusNode node, ConnValues v, string tag) { this.node = node; this.v = v; this.tag = tag; }

        void Audit(string ev, string what) => node.Say("[tempus audit] " + ev + " peer=" + (peer?.Id8() ?? "-") + " " + what + " " + tag);

        Ended Refuse(string ev, string what)
        {
            Audit(ev, what);
            Report(ev);
            return new Ended(ev);
        }

        // report() of the Silica connection actor: only an accepted peer whose certificate key is known; not this node's
        // own failure (internal_error) and not a peer's close (closed_by_peer is no refusal). Before the producer's
        // signature has verified only the id goes (the SHA-512 of the certificate's key; at stage 4 the advert's id,
        // which was checked to be that hash); from the proof of possession on, the descriptor. Stage 3 (the id is not
        // the hash of pub) is not told, as in the Silica actor.
        void Report(string ev)
        {
            if (!accepted || ev == "internal_error" || ev == "closed_by_peer" || certificate?.Ed25519Key == null || certificate.Ed25519Key.Length != 32) return;
            if (stage == 2) node.PeerRefused(ev, Crypto.PeerId(certificate.Ed25519Key), null, cid);
            else if (stage == 4) node.PeerRefused(ev, peer.Id, null, cid);
            else if (stage >= 5) node.PeerRefused(ev, null, peer, cid);
        }

        /// The kind of a received frame, walked with the literal ceiling for TRUST's frames and the atoms the node holds.
        string Kind(byte[] bytes, out string why) => NodeChecks.KindAt(bytes, NodeChecks.DepthCeiling, v.Atoms, out why);

        // TLS on a connected socket, and what tempus/1 requires of it; Ended after the audit line.
        void Handshake(Socket socket, bool client)
        {
            string side = client ? "client" : "server";
            conn = new Conn(socket, client ? node.ClientContext : node.ServerContext, client, v.Deadline);
            var stop = conn.Handshake();
            if (stop != Stop.None)
            {
                string why = conn.Why;
                if (stop == Stop.Timeout) throw Refuse("timeout", "stage tls_handshake, as " + side);
                if (stop == Stop.TlsFailed)
                {
                    // the listener's own refusal of the dialer's protocols (the fatal alert of the ALPN callback)
                    if (why.Contains("no application protocol") || why.Contains("callback failed"))
                        throw Refuse("alpn_mismatch", "the peer did not agree on ALPN tempus/1, as " + side);
                    if (why.Contains("peer did not return a certificate"))
                        throw Refuse("tls_verify_failed", "the peer presented no certificate, as " + side);
                    throw Refuse("tls_handshake_failed", "the TLS 1.3 handshake failed (alert, version, group, suite or signature outside the tempus/1 profile), as " + side);
                }
                throw Refuse("closed_by_peer", "stage tls_handshake, as " + side);
            }
            if (conn.SelectedAlpn != Tls.Alpn) throw Refuse("alpn_mismatch", "the peer did not agree on ALPN tempus/1, as " + side);
            certificate = conn.PeerCertificate();
            if (certificate == null) throw Refuse("tls_verify_failed", "the peer presented no certificate, as " + side);
            if (!string.Equals(conn.GroupName, Tls.Group, StringComparison.OrdinalIgnoreCase))
                throw Refuse("tls_group_refused", "the connection did not negotiate X25519MLKEM768, the only key exchange of the tempus/1 profile, as " + side);
            if (certificate.Ed25519Key == null) throw Refuse("tempus_cert_key", "the peer certificate's key is not Ed25519, as " + side);
            Audit("tls_established", conn.TlsVersion + " " + Tls.Group + " " + conn.SuiteName + " alpn " + Tls.Alpn + ", mutual, as " + side);
        }

        byte[] Next(string stage)
        {
            var body = conn.Read(out Stop stop);
            if (body != null) return body;
            if (stop == Stop.Oversize) throw Refuse("protocol_error", "frame refused before decoding: too_large");
            if (stop == Stop.Timeout) throw Refuse("timeout", "stage " + stage);
            throw Refuse("closed_by_peer", "stage " + stage);
        }

        T Read<T>(string ev, byte[] bytes, int count) where T : Body
        {
            try { return (T)Frames.ReadBody(bytes, count); }
            catch (Refused e) { throw Refuse(ev, e.Why); }
            catch (InvalidCastException) { throw Refuse(ev, "unknown kind"); }
        }

        // Admission, the same at both ends (design sections 4 and 5). Returns the type in the peer's token.
        string Admit()
        {
            stage = 2;
            conn.Send(Frames.Frame(Frames.Advert(v.Me.Descriptor())));
            var first = Next("advert");
            if (Kind(first, out _) != "advert") throw Refuse("protocol_error", "the first frame is not an advert");
            var d = Read<Body.Advert>("protocol_error", first, Frames.EntriesMax).D;
            peer = d;
            // the channel binding: the advert's pub must be the key of the certificate the handshake proved the peer holds
            if (!certificate.Ed25519Key.AsSpan().SequenceEqual(d.Pub)) throw Refuse("binding_refused", "the advert's pub is not the key of the peer's TLS certificate");
            string why = NodeChecks.PreWhy(d, v.Kid, v.Now, v.Skew, null, out Token token);
            if (why == "key_rotated")
            {
                // the one exception to silence: one key_rotated frame, then what the peer still sends is read and dropped
                // until it closes or the connection's bound passes, so that a reset cannot destroy the frame
                conn.Send(Frames.Frame(Frames.KeyRotated(v.Kid)));
                Audit("key_rotated", "the peer's token is under another kid; it was told the current one");
                while (conn.Read(out _) != null) { }
                throw new Ended("key_rotated_sent");
            }
            if (why != null) throw Refuse("admission_refused", why);
            string typ = token.Typ;
            int listed = v.Whitelist.ToList().IndexOf(certificate.Fingerprint);
            if (typ == "tempus_edge" && listed >= 0) throw Refuse("whitelist_reject", "a certificate of the tempus whitelist with a token whose typ is not tempus_bridge or tempus_sentinel");
            if (typ != "tempus_edge" && listed < 0) throw Refuse("whitelist_reject", "a tempus_bridge or tempus_sentinel token under a certificate that is not in the tempus whitelist");
            stage = 3;
            if (!Crypto.PeerId(d.Pub).AsSpan().SequenceEqual(d.Id)) throw Refuse("admission_refused", "id is not the SHA-512 of pub");
            stage = 4;
            if (!Crypto.Ed25519Verify(v.ProducerKey, token.Payload, token.Sig)) throw Refuse("admission_refused", "the signature does not verify");
            stage = 5;
            var nonce = node.Nonce();
            if (nonce == null || nonce.Length != 32) throw Refuse("internal_error", "random bytes refused");
            conn.Send(Frames.Frame(Frames.Challenge(nonce)));
            var second = Next("challenge");
            switch (Kind(second, out _))
            {
                case "key_rotated":
                {
                    var named = Read<Body.KeyRotated>("protocol_error", second, Frames.EntriesMax).Kid;
                    Audit("key_rotated", "the peer says this node's token is under another kid than its current one");
                    throw new Ended("key_rotated", named);
                }
                case "pop_challenge": break;
                default: throw Refuse("protocol_error", "a challenge was expected");
            }
            var theirs = Read<Body.Challenge>("protocol_error", second, Frames.EntriesMax).Nonce;
            conn.Send(Frames.Frame(Frames.Response(v.Me.Prove(theirs))));
            var third = Next("response");
            if (Kind(third, out _) != "pop_response") throw Refuse("pop_failed", "a response was expected");
            var sig = Read<Body.Response>("pop_failed", third, Frames.EntriesMax).Sig;
            if (!Crypto.Ed25519Verify(d.Pub, Crypto.Concat(nonce, d.Token), sig)) throw Refuse("pop_failed", "the proof of possession does not verify");
            Audit("admitted", typ + (listed >= 0 ? ", tempus whitelist entry " + listed : ", token and proof of possession"));
            return typ;
        }

        // A frame of entries: its bounds, then every entry verified without contact. One bad entry refuses the whole frame.
        Body.Entries Entries(byte[] bytes)
        {
            var b = Read<Body.Entries>("protocol_error", bytes, v.Count);
            for (int i = 0; i < b.List.Count; i++)
            {
                string why = NodeChecks.EntryWhy(b.List[i].D, b.Store, v.Kid, v.ProducerKey, v.Now, v.Skew);
                if (why != null) throw Refuse("entry_refused", "entry " + i + ": " + why);
            }
            return b;
        }

        // expect: the callee's id for a call (the request goes to that peer or to no one), null for gossip's own dials
        internal Dialed Dial(string addr, byte[] request, byte[] expect = null)
        {
            var socket = Client.Connect(Tls.EndPoint(addr), v.Deadline, out _);
            if (socket == null) return new Dialed { Failed = "connect_failed" };
            // sent: the peer was admitted and the request sent (the Silica actor's phase 10 and on: m 1 of its message 61)
            bool sent = false;
            try
            {
                try { Handshake(socket, true); }
                catch (Ended) { return new Dialed { Failed = "connect_failed" }; }
                string typ = Admit();
                // the id admission established (SHA-512 of the TLS key, checked against the advert), never one a frame claims
                if (expect != null && !peer.Id.AsSpan().SequenceEqual(expect)) return new Dialed { Failed = Dialed.Unexpected, Peer = peer };
                conn.Send(Frames.Frame(request));
                sent = true;
                var reply = Next("reply");
                switch (Kind(reply, out _))
                {
                    case "shuffle_reply":
                    case "sample_reply":
                        return new Dialed { Replied = true, Reply = Entries(reply), ReplyBytes = reply, Peer = peer, Typ = typ, Sent = true };
                    case "done":
                    case "result":
                        // a reply of another kind: no entries (a result nested deeper than 6 comes here too: the walk
                        // with the ceiling took it, and the node walks it with its own term_depth_max)
                        return new Dialed { Replied = true, Reply = null, ReplyBytes = reply, Peer = peer, Typ = typ, Sent = true };
                    default:
                        throw Refuse("protocol_error", "the reply is not a reply frame");
                }
            }
            catch (Ended e)
            {
                return e.Kid != null ? new Dialed { RotatedKid = e.Kid, Sent = sent } : new Dialed { Failed = e.Event, Sent = sent };
            }
            finally
            {
                if (conn != null) conn.Close(); else try { socket.Close(); } catch (Exception) { }
            }
        }

        /// refusal: why the node closes this connection at once (its inflight limit, or its clock), or null to serve
        /// it. release is called once when the connection has ended, before the lingering close, so that the node's
        /// count of connections in hand falls at once.
        internal void Accepted(Socket raw, string refusal, int cid, Action release)
        {
            this.cid = cid;
            try
            {
                Handshake(raw, false);
                switch (refusal)
                {
                    case "inflight_refused": throw Refuse(refusal, "more accepted connections than inflight_max: closed at once");
                    case "clock_refused": throw Refuse(refusal, "the system clock cannot be read: closed at once");
                    case "clock_stopped": throw Refuse(refusal, "the node stopped after its system clock went back: closed at once");
                }
                accepted = true;
                string typ = Admit();
                var bytes = Next("request");
                string kind = Kind(bytes, out string why);
                PeerRequest rq;
                switch (kind)
                {
                    case "shuffle":
                        rq = new PeerRequest { Cid = cid, Kind = kind, Body = Entries(bytes), Peer = peer, Typ = typ };
                        break;
                    case "sample":
                    {
                        Body body = null; string bad = "";
                        try { body = Frames.ReadBody(bytes, Frames.EntriesMax); } catch (Refused e) { bad = e.Why; }
                        rq = new PeerRequest { Cid = cid, Kind = kind, Body = body, Why = bad, Peer = peer, Typ = typ };
                        break;
                    }
                    case "call":
                    case "cast":
                        // walked here with the ceiling only: the node walks it with its term_depth_max (ruling NQ-28)
                        rq = new PeerRequest { Cid = cid, Kind = kind, Bytes = bytes, Peer = peer, Typ = typ };
                        break;
                    default:
                        // a frame of no kind of tempus/1, the test unit's tick and clock among them: refused like any
                        // frame that is not a request. This extension holds no code that could do otherwise.
                        throw Refuse("protocol_error", "not a request: " + why);
                }
                node.Request(rq);
                // while the node works on the request the bound is the node's: it always answers
                while (!rq.Answer.Task.Wait(200)) if (node.IsClosed) throw new Ended("closed");
                var reply = rq.Answer.Task.Result;
                if (reply != null) conn.Send(Frames.Frame(reply));
            }
            catch (Ended e)
            {
                if (e.Kid != null) node.Rotated(e.Kid);
            }
            finally
            {
                release();
                if (conn != null) conn.Close(); else try { raw.Close(); } catch (Exception) { }
            }
        }
    }
}
