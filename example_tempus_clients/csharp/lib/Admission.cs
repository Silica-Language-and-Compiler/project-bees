// A usable example, to be used carefully. See README.md in the directory above.
//
// What a peer holds (its identity) and what the client half checks of another peer (the verifier): the channel
// binding, the token and the tempus whitelist. writing-a-tempus-client.md section 6; the order of the checks is the
// node's. There is no proof of possession of its own in tempus/2: the handshake is the proof. A peer that sealed a
// message of the session holds the key the handshake carried.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;

namespace Bees.Tempus
{
    /// <summary>
    /// One peer: its ML-KEM-1024 identity key, its token exactly as the producer gave it, and the listen address it
    /// advertises, as the text host:port. The private key stays inside the IdentityKey object, which hands it to
    /// OpenSSL only; nothing here prints it.
    /// </summary>
    public sealed class Identity
    {
        public IdentityKey Key { get; }
        public byte[] Token { get; }
        public string Addr { get; }
        /// <summary>The 1568 bytes of the public key.</summary>
        public byte[] Pub { get; }
        /// <summary>The SHA-512 of the public key: 64 bytes.</summary>
        public byte[] PeerId { get; }

        public Identity(IdentityKey key, byte[] token, string addr)
        {
            Key = key ?? throw new ArgumentException("an identity key is required");
            Token = token; Addr = addr;
            Pub = key.Pub;
            PeerId = Crypto.PeerId(Pub);
            if (token == null || token.Length < Frames.TokenMin || token.Length > Frames.TokenMax) throw new ArgumentException("a token is 4628 to 6675 bytes");
            int n = Encoding.UTF8.GetByteCount(addr);
            if (n < 3 || n > 261) throw new ArgumentException("a listen address is 3 to 261 bytes");
        }

        public Descriptor Descriptor() => new Descriptor(PeerId, Pub, Encoding.UTF8.GetBytes(Addr), Token);

        public Entry Entry(int age = 0) => new Entry(age, Descriptor());

        public Identity WithToken(byte[] other) => new Identity(Key, other, Addr);

        public Identity WithAddr(string other) => new Identity(Key, Token, other);

        /// <summary>From a key file: PEM, PKCS#8, not encrypted, an ML-KEM-1024 key.</summary>
        public static Identity Load(string keyPemPath, byte[] token, string addr) => new Identity(IdentityKey.FromPemFile(keyPemPath), token, addr);
    }

    /// <summary>
    /// What the client half needs to check another peer. Every value is required; none has a default.
    ///
    ///   producerPub  the producer's current public key: ML-DSA-87, 2592 raw bytes
    ///   kid          its key identifier, 1 to 64 bytes
    ///   now          a clock in whole seconds since 1970 UTC
    ///   skew         the clock difference allowed, in seconds
    ///   whitelist    the tempus whitelist: the peer ids (64 bytes each: the SHA-512 of a public key) of the bridges
    ///                and sentinels this client accepts, in the order they are counted in. An empty one accepts no
    ///                bridge and no sentinel. null means that the rule is not applied at all: only for a program that
    ///                never treats a peer as a bridge or a sentinel, because without the rule any holder of such a
    ///                token is believed.
    /// </summary>
    public sealed class Verifier
    {
        public byte[] ProducerPub { get; }
        public byte[] Kid { get; }
        public Func<long> Now { get; }
        public long Skew { get; }
        /// <summary>The peer ids of the whitelist as lower-case hex, in order; null when the rule is not applied.</summary>
        public IReadOnlyList<string> Whitelist { get; }

        public Verifier(byte[] producerPub, byte[] kid, Func<long> now, long skew, IEnumerable<byte[]> whitelist)
        {
            if (producerPub == null || producerPub.Length != Crypto.ProducerPubBytes) throw new ArgumentException("the producer's public key is 2592 bytes");
            if (kid == null || kid.Length < 1 || kid.Length > 64) throw new ArgumentException("a kid is 1 to 64 bytes");
            if (skew < 0) throw new ArgumentException("the skew is not negative");
            if (now == null) throw new ArgumentException("a clock is required");
            ProducerPub = producerPub; Kid = kid; Now = now; Skew = skew;
            if (whitelist != null)
            {
                var ids = whitelist.ToList();
                if (ids.Any(id => id == null || id.Length != 64)) throw new ArgumentException("a whitelist entry is a peer id of 64 bytes");
                Whitelist = ids.Select(id => Hex.Of(id)).ToList();
            }
        }

        /// <summary>The machine's clock, in whole seconds since 1970 UTC.</summary>
        public static long SystemSeconds() => DateTimeOffset.UtcNow.ToUnixTimeSeconds();

        /// <summary>Where a peer id is in the whitelist; -1 when it is not there or the rule is not applied.</summary>
        public int WhitelistIndex(byte[] peerId)
        {
            if (Whitelist == null || peerId == null) return -1;
            string hex = Hex.Of(peerId);
            for (int i = 0; i < Whitelist.Count; i++) if (Whitelist[i] == hex) return i;
            return -1;
        }

        /// <summary>
        /// The tempus whitelist rule (rulings OQ-3 and NQ-4), in the node's words: null, or why the peer is refused.
        /// index: where the peer's id is in the whitelist, -1 when it is not there.
        /// </summary>
        public static string WhitelistWhy(string typ, int index)
        {
            if (typ == "tempus_edge") return index >= 0 ? "a peer id of the tempus whitelist with a token whose typ is not tempus_bridge or tempus_sentinel" : null;
            return index < 0 ? "a tempus_bridge or tempus_sentinel token with a peer id that is not in the tempus whitelist" : null;
        }

        // The checks of a descriptor that need no connection, in the node's order: the token's structure, its kid
        // (Refused("key_rotated")), the time, sub, then `between`, the id hash, the producer's signature.
        Token Check(Descriptor d, Action<Token> between)
        {
            var t = Frames.ReadToken(d.Token);
            long at = Now();
            if (!t.Kid.AsSpan().SequenceEqual(Kid)) throw new Refused("key_rotated");
            if (at < t.Nbf - Skew) throw new Refused("the token is not valid yet");
            if (at >= t.Exp + Skew) throw new Refused("the token has expired");
            if (!t.Sub.AsSpan().SequenceEqual(d.Pub)) throw new Refused("sub is not the peer's key");
            between(t);
            if (!Crypto.PeerId(d.Pub).AsSpan().SequenceEqual(d.Id)) throw new Refused("id is not the SHA-512 of pub");
            if (!Crypto.MlDsa87Verify(ProducerPub, t.Payload, t.Sig, Crypto.TokenContext())) throw new Refused("the signature does not verify");
            return t;
        }

        /// <summary>
        /// The peer of a connection: its advert's descriptor and the key of the handshake, the 1568 bytes the peer
        /// proved it holds. First the channel binding: the advert's pub must be that key. Then the checks above, with
        /// the whitelist rule between sub and the id hash: a token that says bridge or sentinel needs a peer id of
        /// the whitelist, and a peer id of the whitelist needs such a token.
        /// </summary>
        public Token CheckPeer(Descriptor d, byte[] peerKey)
        {
            if (peerKey == null || !peerKey.AsSpan().SequenceEqual(d.Pub)) throw new Refused("the advert's pub is not the key of the handshake");
            return Check(d, t =>
            {
                if (Whitelist == null) return;
                string why = WhitelistWhy(t.Typ, WhitelistIndex(Crypto.PeerId(peerKey)));
                if (why != null) throw new Refused(why);
            });
        }

        /// <summary>An entry received in a shuffle or sample frame of the named store: verified without contact.</summary>
        public Token CheckEntry(Descriptor d, string store) =>
            Check(d, t => { if (t.Typ != store) throw new Refused("typ is not the store's type"); });
    }
}
