# TEMPUS

TEMPUS stands for Transient Entities Managed by a Peer-overlay for Unified Security. It is the part of SEMP for nodes that come and go: phones, laptops, browsers and other short-lived members of a system. In BEES, most of TEMPUS is built, as wire version `tempus/2`: networked nodes, the PQNoise session link, a bridge node, start-up checks, gossip discovery, admission and calls between tempus nodes. Example clients exist in Silica, Python, Swift, Kotlin, C# and Rust, for testing and illustration only. What is left is listed in development-plan/tempus-progress.md.

## What it is

TEMPUS is a membership layer. It keeps every node supplied with a fresh, unbiased sample of the other nodes it can reach, even though nodes are joining and leaving all the time. It uses a gossip protocol called Cyclon for this. Each node holds a small view of its peers, and the views are shuffled between neighbours on a timer, with the oldest entries dropped first.

TEMPUS keeps three groups of peers apart, and the groups never mix:

- Edge peers are the short-lived, high-churn nodes. They make up most of the network.
- Bridge peers are longer-lived nodes that connect the TEMPUS network to TRUST networks. They are how short-lived nodes reach stable ones.
- Sentinel peers are longer-lived nodes that guard admission. They are where a new node proves that it belongs.

## How a node is admitted

Joining and sampling are separate. Sampling only ever sees nodes that have already been admitted. To be admitted a node needs all of the following:

1. Its own ML-KEM-1024 key pair, made by a provisioning run and kept in the key store of the Silica extension PQC_encrypt. Its identity, the peer id, is the SHA-512 of the public key. No secret is shared between peers.
2. A token from the producer, the service that owns the product. The token is short-lived, normally a few minutes, and it names the node's public key and its kind of peer. The producer signs it with ML-DSA-87.
3. Proof that the node holds the matching private key. The connection's handshake (PQNoise pqIK) gives that proof: only the holder of the private key can complete a session under the public key, so a copied token is useless to anyone who lacks the key. There is no separate challenge.
4. A current signing key on the token. When the producer rotates its key, tokens made with the old key are refused and honest nodes simply fetch a new token.
5. For apps on phones, an attestation from the platform, so the producer only signs tokens for genuine, unmodified builds on real devices.

A node without a valid, current token and the matching proof is not admitted and never appears in anyone's view.

## One connection, step by step

Every TEMPUS connection carries one request. Both sides check each other.

1. The dialer needs the listener's address and public key. A sentinel's key is in the dialer's configuration. Every other peer's key comes from gossip.
2. The dialer sends the first pqIK message. Its own public key travels inside it, encrypted, and its token is the message's payload.
3. The listener answers with the second pqIK message. Both sides now hold the keys of the session.
4. The dialer sends its advert as its first encrypted frame: its address, peer id, public key and token. The listener's node is told of the connection only when that frame has opened, because only then is the dialer proven.
5. The listener sends its advert.
6. Each side checks the other's advert: the public key in it is the key the handshake proved, the token is in its time window, names that key and carries the current signing key, the whitelist rule for bridges and sentinels holds, the peer id is the SHA-512 of the public key, and the producer's ML-DSA-87 signature verifies.
7. The dialer sends its one request and reads the one reply. The connection closes.

A peer that fails any check is closed on with no reply. The one exception is a token under an old signing key, which is answered with the current key's id before the close. Every line a node writes to its log about a connection names the peer the handshake proved, never an id that an advert only claims.

At start-up a node also checks its own identity: the public key in its configuration must be the key that PQC_encrypt's key store holds under the configured handle. A node whose configuration and key store disagree does not start.

## Why it exists

TRUST works by listing the nodes it trusts in advance. That is the right design for servers, but it cannot work for nodes that appear without warning, change address, and number in the thousands. They cannot be on a list written beforehand.

TEMPUS answers a different question: how does a node that nobody listed prove that it is a genuine member, without any shared secret that could leak? The answer is a short-lived token from the producer plus proof of the node's own key, and the answer to how nodes find each other without a central directory is gossip sampling over only the admitted nodes.

## How it relates to TRUST

TEMPUS is built on top of TRUST. It reuses TRUST's session link (in its pqIK form), framing, encoding and request handling, and adds membership and admission for peers that come and go. Where an ephemeral node reaches a stable service, it does so through a bridge peer into a TRUST network, and TRUST's own rules apply there.

## Calls between short-lived nodes

A node of the edge group is called a tempus node. A tempus node may call a function of another tempus node, and may send it a cast, in the same way it calls a bridge: the node that is called decides what may be called (nothing, unless its configuration says otherwise), refuses what it must with no explanation on the wire, keeps a score for each caller, and bounds how much each caller may ask. Only tempus nodes call tempus nodes. Bridges, TRUST nodes and sentinels do not, and a tempus node does not call a sentinel. A tempus node finds another one in the sample its own membership view gives it; one that cannot be reached is dropped from the view and the call simply ends as closed. Nothing is tried a second time.

A tempus node that serves calls runs the same code a bridge runs for this, so the lines it writes to its log carry the same names: `bridge_admitted`, `bridge_done`, `bridge_refused`, `bridge_score`, `bridge_rate`, `bridge_inflight`, `bridge_busy`, `bridge_forgot` and `bridge_table_full`. On a tempus node these words do not mean that a bridge is involved. They are the events of the part that serves calls, whichever kind of node it runs on.

How deeply the arguments of a call may be nested is set by the option `term_depth_max` in the `tempus` section of the configuration, from 1 to 128. A node that serves calls must state it. The messages of the membership protocol itself are not affected by it.

This part is built and trialled (`trials/c20_tempus_calls`).

TEMPUS uses no TLS, no certificates and no Ed25519. All of its cryptography is PQC_encrypt's. It runs on macOS on Apple Silicon, Linux x86-64 and Linux AArch64. A board too small for PQC_encrypt runs no TEMPUS node, and uses a bridge node on a larger board or a host. See pqnoise.md.

See also: trust.md (the part for stable nodes), semp.md (how both fit together) and pqnoise.md (the post-quantum handshakes).
