# What do I need to do to write a TEMPUS client?

This document describes `tempus/2` since 2026-12-22 (roadmap D60); the record of the change from `tempus/1` is
[development-plan/semp-pqnoise.md](../development-plan/semp-pqnoise.md), section 14.12, and the facts of the
cryptography are in [contract/cryptography.md](../contract/cryptography.md).

This document is for a programmer who needs a TEMPUS client in an application, in any language. It says what the
client has to do on the wire. It was derived from the ruled design, `development-plan/tempus-design.md`, and from the
record named above, and each statement was checked against the code of the BEES node that runs TEMPUS
(`src/tempus/`, and the session link `src/trust/bees_pq_link.silica.in`) and of the two example clients that speak
`tempus/2`, the Python one and the Silica one. Section numbers below, such as "design section 5", refer to the design
document. Where something could not be checked against the code, section 14 says so.

The extensions in this directory are usable examples, to be used carefully. [README.md](README.md) and the README of
each language say what care means: the keys and tokens of the trials are test fixtures made from fixed
seeds, the test support exists to misbehave on purpose and is no part of what an application uses, and none of the
code has had a review by anyone but its author. An application that is to be a member of the network, with stores of
its own, is a node: see [What do I need to do to write a TEMPUS node?](writing-a-tempus-node.md).

"The Python extension" and "the Python example" below both mean the modules `python/lib/bees_tempus_*.py`. Its
module [`python/lib/bees_tempus_pqnoise.py`](python/lib/bees_tempus_pqnoise.py) is a complete handshake and session
in about 300 lines, written from the two documents section 3 names, and it runs against the BEES node in the trials.
Read it beside section 3.

## 1. The terms used here

- A node is a program that is a member of a TEMPUS network. It listens for connections, keeps lists of other members,
  and exchanges parts of those lists with other members.
- A peer is the program at the other end of a connection. To a node, your client is a peer.
- A client is a peer that connects to a node to make a request. There is no separate client protocol. A client is an
  ordinary TEMPUS peer, and the node treats it exactly as it treats another node.
- The dialer is the side that opened the TCP connection. The listener is the side that accepted it.
- The producer is the party that decides who may be a member. It signs tokens. BEES does not talk to the producer;
  getting a token from it is your application's job.
- A token is a signed statement from the producer that a given public key may be a member, of a given type,
  between two times.
- A peer type is one of `tempus_edge`, `tempus_bridge` and `tempus_sentinel`. A node of type `tempus_edge` is called
  a tempus node in this document: an ordinary member. A bridge
  is a node that is also a member of a TRUST network (TRUST is the other mode of BEES, for long-lived nodes that know
  each other in advance) and can run functions on behalf of tempus nodes. A sentinel is a node whose address and
  public key are known in advance, which new nodes contact first.
- A store is one of the three lists of members a node keeps, one per peer type. A request that concerns a store
  names it by the peer type.
- A descriptor is the record that describes one peer: its identifier, its public key, its address and its token.
- An advert is the first message each side sends on a connection. It carries the sender's descriptor.
- Admission is the set of checks each side makes on the other before any request is read.
- A shuffle is the exchange in which two peers trade some entries of one store.
- ETF is the Erlang external term format, the binary encoding of Erlang terms. Every TEMPUS message is one ETF map.
- ML-KEM-1024 is the key encapsulation mechanism of FIPS 203 with the parameter set 1024. With a peer's public key
  anyone can make a ciphertext and a shared secret (to encapsulate); only the holder of the private key gets the
  same secret from the ciphertext (to decapsulate). A public key is 1568 bytes and a ciphertext is 1568 bytes.
- ML-DSA-87 is the signature algorithm of FIPS 204 with the parameter set 87. A signature is 4627 bytes and a public
  key is 2592 bytes.
- A session is the encrypted channel of one connection. It begins with a handshake of two messages, which gives both
  sides the same keys. PQNoise is the name used here for a Noise handshake whose key exchange is done with a key
  encapsulation mechanism.
- A sealed message is one message of the session after the handshake: bytes encrypted and authenticated with
  AES-256-GCM. To open a sealed message is to check and decrypt it.
- A link frame is one unit of the session on the TCP connection: a length of 2 bytes followed by that many bytes.
- A frame is one TEMPUS message as it travels inside the session: a length of 4 bytes followed by the message bytes.
- An audit line is a line a node writes to its own output when it refuses something. It is never sent to the peer.

## 2. What your client must have before it connects

1. An ML-KEM-1024 key pair. This is the client's TEMPUS identity. The public key is 1568 bytes.
2. Its peer identifier: the SHA-512 hash of the 1568-byte public key, which is 64 bytes.
3. The public key of the node it dials. A `tempus/2` connection is dialed to a key: the handshake cannot begin
   without the peer's public key, and it completes only with the holder of that key. An address alone reaches nobody.
   The key of a sentinel comes from your application's configuration. The key of any other peer is the `pub` of its
   descriptor, which a sample or a shuffle gave your client.
4. A token from the producer for the client's public key (section 5 below gives its layout). Your client does not
   make or sign tokens. It carries the token bytes exactly as the producer gave them.
5. The producer's current public key, an ML-DSA-87 key of 2592 bytes, and its key identifier, called `kid`, so that
   your client can check the node's token.
6. A listen address, as the text `host:port`. Every TEMPUS peer advertises one. A node that learns of your client
   through gossip will dial that address, so a client that takes part in shuffles should listen there. Section 9
   says what a client that listens must do.
7. If your client will talk to bridges or sentinels: the list of the bridges and sentinels that your application
   accepts. This list is called the `tempus` whitelist. It is a list of peer ids, 64 bytes each. The design requires
   a tempus node to check that a peer claiming to be a bridge or a sentinel has a peer id of that list. An entry names
   a key: one key, one peer id.
8. A source of the current time in whole seconds since 1970 UTC, for checking tokens, and a source of secure random
   bytes, for the handshake.

There is no certificate. `tempus/2` has none, and a peer is known by its public key.

## 3. Transport and the session

A connection is TCP with a PQNoise session on top. The session's name is `Noise_pqIK_MLKEM1024_AESGCM_SHA512` and
its prologue is the 8 bytes `tempus/2`. There is no TLS. Two documents define it, and your client's session is
written from them:

- The Noise Protocol Framework, revision 34: the SymmetricState and the CipherState of its section 5, the AESGCM
  cipher and the SHA512 hash of its section 12, and Split.
- Post Quantum Noise (Angel, Dowling, Huelsing, Schwabe and Weber, ACM CCS 2022): the pattern pqIK and the rules for
  the tokens `e`, `s`, `ekem` and `skem`.

What your client needs from a library is ML-KEM-1024 (key generation, encapsulation and decapsulation), AES-256-GCM,
SHA-512 and HMAC with SHA-512. Check that your library has ML-KEM-1024 before writing anything else. A client that
cannot do it cannot connect to any node running TEMPUS, and no setting of the node changes that.

### Link frames

Everything on the TCP connection is a link frame: a length of 2 bytes, most significant byte first, and that many
bytes, at most 65535.

- Link frame 1, from the dialer, is message 1 of the handshake.
- Link frame 2, from the listener, is message 2 of the handshake.
- Every later link frame, in either direction, is one sealed message. Its plaintext is at most 65519 bytes, because
  the 16 bytes of the authentication tag are counted in the 65535.

The plaintexts of one direction, in the order they were sealed, are one stream of bytes. The TEMPUS frames of
section 4 are cut from that stream. A frame longer than 65519 bytes is cut into several sealed messages.

### The handshake

The pattern, in the notation of the two documents, with the dialer as the initiator:

```
pqIK:   <- s
        -> skem, e, s      (+ payload: the dialer's producer token)
        <- ekem, skem      (+ payload: empty)
```

This is how the Python extension does it, step by step. `h` is the handshake hash and `ck` the chaining key of
Noise's SymmetricState. Every hash is SHA-512, every key derivation is Noise's HKDF with HMAC-SHA-512, and a cipher
key is the first 32 bytes of a 64-byte output.

1. Both sides begin the same way. `h` is the session's name, padded with zero bytes to 64 bytes, and `ck` is `h`.
   Then MixHash of the prologue `tempus/2`, and MixHash of the listener's public key, which is the pre-message
   `<- s`.
2. Message 1, written by the dialer:
   - `skem`: the dialer encapsulates to the listener's public key. The ciphertext, 1568 bytes, goes through
     EncryptAndHash. No key is set yet, so it travels in the clear and is hashed. Then MixKeyAndHash of the shared
     secret.
   - `e`: the dialer makes a new ML-KEM-1024 key pair for this handshake. Its public key, 1568 bytes, travels in the
     clear, with MixHash.
   - `s`: EncryptAndHash of the dialer's own public key: 1568 bytes and a 16-byte tag.
   - the payload: EncryptAndHash of the dialer's token.
3. Message 2, written by the listener:
   - `ekem`: the listener encapsulates to the dialer's key of step `e`. The ciphertext travels in the clear, with
     MixHash, and then MixKey of the shared secret.
   - `skem`: the listener encapsulates to the dialer's own public key, the one message 1 carried. EncryptAndHash of
     the ciphertext: 1568 bytes and a tag. Then MixKeyAndHash of the shared secret.
   - the payload: EncryptAndHash of nothing, which is a 16-byte tag.
4. Split gives two cipher states. The first seals what the dialer sends and the second what the listener sends.

After the handshake each sealed message is AES-256-GCM with no associated data. The nonce is 4 zero bytes and then
the direction's 64-bit counter, most significant byte first. The counter starts at 0 and rises by one with each
message, so a message opens only in the order it was sealed.

### When each side knows its peer

- The dialer knows its peer when it has read message 2. Only the holder of the key it dialed can have written it.
- The listener does not know its peer when it has read message 1. Message 1 carries the dialer's public key, but
  anyone who knows the listener's public key can write a message 1 that carries any key. Only the holder of that key
  can seal a message of the session. So the listener treats the key as the dialer's only when the dialer's first
  sealed message has opened. Until then a BEES node sends nothing after message 2 and tells its own connection code
  nothing.

For your client as a dialer this has one consequence: after the handshake it must speak first. Its advert is the
first sealed message, and the node sends nothing before it.

The token in message 1 is public and short-lived. A BEES node does not look at it today: admission rests on the
advert alone. The design keeps the payload so that a listener can later refuse a caller early, before it answers
(`semp-pqnoise.md` section 12.5). Send your client's token there, as both examples do.

The handshake has a time bound at the node, its configured `shuffle_timeout_ms`, which runs for a listening node
until the dialer's first sealed message has opened.

## 4. Frames and encoding

Every message is one frame: a length of 4 bytes, most significant byte first, followed by that many bytes of message
body. The body is one ETF term, a map, beginning with the version byte 131. Frames travel inside the session, in the
stream of plaintext bytes of section 3. Both examples begin every frame in a sealed message of its own.

The body may be at most 1048576 bytes. The node refuses a longer frame from its length alone, before it reads the body.

Every map has a key `t`, an atom that names the message. A map may hold only the keys listed for its message; the node
refuses a map with an unknown key, a missing key or a key that appears twice. The body must be exactly one term with no
bytes after it. Maps and lists may be nested at most as deep as the messages below need.

Every atom in a frame must be one the node holds: the key names and the closed sets of this section. The node refuses
a frame that names any other atom before it looks at the frame's kind. (Which atoms a bridge holds for the `m` and
`f` of a `call` was not checked for this document.) In the other direction, your client's reader must refuse, and not
fail on, anything a peer can send: a length that runs past the frame, an atom whose name is not valid UTF-8, a term
of a kind it does not read.

Write the ETF the way both examples write it, which gives every message exactly one byte form:

- a map as tag 116, with its keys in the byte order of their names;
- an atom as tag 119 (a small UTF-8 atom);
- a byte string as tag 109 (a binary);
- an integer from 0 to 255 as tag 97, a larger integer that fits in 32 bits as tag 98;
- a list that is not empty as tag 108 ending in tag 106, and an empty list as tag 106 alone.

The messages:

| Message | Form | Sent by |
| --- | --- | --- |
| advert | `#{t => advert, ver => 2, d => D}` | both sides: the dialer as its first sealed message, then the listener |
| descriptor `D` | `#{id => <<64 bytes>>, pub => <<1568 bytes>>, addr => <<"host:port">>, token => <<bytes>>}` | inside other messages |
| rotated | `#{t => key_rotated, kid => <<bytes>>}` | the side that checked a token under another producer key |
| shuffle | `#{t => shuffle, store => Typ, entries => [E]}` | the side that dialed |
| shuffle reply | `#{t => shuffle_reply, store => Typ, entries => [E]}` | the side that was dialed |
| entry `E` | `#{age => Integer, d => D}` | inside shuffle and sample frames |
| sample | `#{t => sample, store => Typ, n => Integer}` | the side that dialed |
| sample reply | `#{t => sample_reply, store => Typ, entries => [E]}` | the side that was dialed |
| call, cast | `#{t => call or cast, ver => 1, req_id => <<bytes>>, m => Module, f => Function, a => Arity, args => List, opts => #{}}` | a tempus node, to a bridge or to a tempus node that serves calls (section 8) |
| result | `#{t => result, ver => 1, req_id => <<bytes>>, value => Term}` | the node that served the call, in answer to it |
| done | `#{t => done}` | a test program's node only, in answer to the two test-only frames of section 8 |

`Typ` is one of the atoms `tempus_edge`, `tempus_bridge` and `tempus_sentinel`.

The `ver` of an advert is 2. An advert with `ver` 1, which was `tempus/1`'s, is refused. The `ver` of a `call`, a
`cast` and a `result` is 1: those are TRUST's frames, and D60 did not change them.

`tempus/1` had two more messages, `pop_challenge` and `pop_response`, for a proof of possession. They do not exist
in `tempus/2`, and a node does not hold their atoms, so it refuses a frame that names one before it looks at the
frame's kind.

The bounds on the fields. The node checks each one and refuses the whole frame when one is broken:

| Field | Bound |
| --- | --- |
| `id` | exactly 64 bytes |
| `pub` | exactly 1568 bytes |
| `kid` | 1 to 64 bytes |
| `addr` | 3 to 261 bytes |
| `token` | 4628 to 6675 bytes |
| `age` | 0 to 65535 |
| `n` of a sample | 1 to the shuffle length the node is configured with for the named store |
| entries in one frame | at most the shuffle length the node is configured with, and never more than 64 |
| `req_id` of a call or cast | 1 to 16 bytes |

The shuffle length is a value of the node's configuration. It has no default, and a client cannot ask a node for it.
Your application has to know it for the network it joins.

A descriptor is large: its key and its token together are 6196 to 8243 bytes. The frame ceiling was raised for that.

## 5. The token

A token is 4627 bytes of signature followed by a payload of 1 to 2048 bytes, so a token is 4628 to 6675 bytes. The
payload is an ETF term, beginning with the byte 131, that is a map of exactly five keys:

`#{kid => <<1 to 64 bytes>>, sub => <<1568 bytes>>, typ => Typ, nbf => Seconds, exp => Seconds}`

- `kid` names the producer key that signed the token.
- `sub` is the public key the token was issued for.
- `typ` is the peer type the holder may act as.
- `nbf` and `exp` are the first second at which the token is valid and the second at which it stops being valid, in
  whole seconds since 1970 UTC. `exp` must be later than `nbf`.

The signature is the producer's ML-DSA-87 signature over the payload bytes exactly as they are, made with the
context string `tempus/2 token` (14 bytes; the context string is an input of ML-DSA's signing and verifying, defined
in FIPS 204). A verifier checks the signature over the bytes it received, with that context, and never encodes the
payload again. A library that cannot pass a context string to ML-DSA-87 verification cannot check a token.

Two tokens for the same payload are not the same bytes: ML-DSA signs with fresh randomness. Do not compare tokens
byte for byte to decide whether two descriptors say the same thing.

A token travels in gossip to other members, and in the first message of every handshake, so it must contain nothing
secret.

## 6. The order of a connection, and admission

One connection carries one request and its reply. The order is: the handshake, the dialer's advert, the listener's
advert, one request, one reply, close. There is no challenge and no response: the session is the proof that each
side holds its key.

What your client does, in order:

1. It connects, and completes the handshake of section 3 to the public key of the node it means to reach, with its
   own token as the payload of message 1. When message 2 has been read, the peer is the holder of that key.
2. It sends its advert at once, as the first sealed message. The advert must be the first frame; the node refuses any
   other first frame.
3. It reads the node's advert and checks it:
   - the `ver` is 2, the fields have the lengths of section 4, and the token has the structure of section 5;
   - the binding: the `pub` of the advert is the key of the handshake, which for a dialer is the key it dialed.
     Without this check a peer that holds one key could present the descriptor and the token of another;
   - the token's `kid` is the producer key your client holds as current. If it is not, your client may send one
     `key_rotated` frame naming its current `kid` and then close (the end of this section says how to close after
     it);
   - the time: `nbf - skew <= now < exp + skew`, where `skew` is the clock difference your application allows;
   - the token's `sub` is the advert's `pub`;
   - if the token's `typ` is `tempus_bridge` or `tempus_sentinel`: the peer id, the SHA-512 of the key of the
     handshake, is in your `tempus` whitelist;
   - the advert's `id` is the SHA-512 hash of its `pub`;
   - the producer's signature on the token verifies under the current producer key, with the context string of
     section 5.
4. It sends its one request and reads the one reply.
5. Where the reply was due, the node may send `key_rotated` instead. That means your client's token is
   signed under a producer key the node no longer takes as current. The frame names the `kid` the node does take. The
   node then closes. Your application must get a new token; trying again with the same token will get the same answer.
6. Then the connection is closed.

Your client sends its request before it can know whether the node admitted it. The node's advert arrives whether or
not the node goes on to admit your client, because the node sends it as soon as your client's first sealed message
has opened. A node that refuses your client closes, and your client sees that where the reply was due.

Your client needs no check that the peer it reached is the peer it meant. The handshake is that check: a request
reaches the holder of the key dialed or nobody. When another program listens at the address, the handshake fails. The
Python extension reports that as `handshake_failed` at `handshake`, and a key that is not 1568 bytes as `unreachable`
at `handshake` with the reason `the peer's key is not 1568 bytes`, before anything is dialed.

The node makes the same checks on your client, in this order: the advert's bounds, the binding, the `kid` (answered
with `key_rotated`), the time, `sub`, the whitelist rule, the `id` hash and the producer's signature. For the node,
which listened, the key of the handshake is the key that message 1 carried. The whitelist rule at the node has two
sides: a peer whose token says `tempus_bridge` or
`tempus_sentinel` must have a peer id of the node's `tempus` whitelist, and a peer whose peer id is in that
whitelist must present such a token. A client with a `tempus_edge` token needs no entry in any whitelist.

A side that sends `key_rotated` should not close at once. Closing a connection while bytes from the peer are still
unread can make the operating system reset the connection, and a reset can destroy the `key_rotated` frame before the
peer has read it. The node reads and drops what the peer still sends until the peer closes or the connection's time
bound passes. The Python example does the same, and when it closes any connection it first closes its sending
direction and reads for a short time.

## 7. What a refusal looks like

Except for `key_rotated`, a refusal is silent. The node closes the connection and sends nothing. It writes the reason
in an audit line in its own output, which your client cannot see. All your client can observe is a frame, a close, or
nothing until its own timer ends. Do not expect an error message, and do not try to work out the reason from the
moment of the close.

The audit line names your client by the key its handshake proved (`peer=`, the first 16 hex digits of the SHA-512 of
that key), whatever id its advert states. An advert with another peer's id is refused, and the line about it names
the caller, not the peer whose id was claimed.

For the person who runs the node, these are the events the node's code writes, with what each means. The texts are
those of the recorded outputs of `trials/t3_tempus_nodes`, `trials/t5_tempus_link` and
`trials/c7_tempus_node_python`.

| Event in the node's audit line | Cause |
| --- | --- |
| `pq_refused` | the session did not come about or broke: a handshake message or a sealed message was not accepted. Examples: the node's address dialed with another node's key, another prologue, bytes that are no handshake message, a first sealed message that was changed on the way |
| `pq_handshake_timeout` | the handshake was not finished in time. For a listening node that includes the wait for the dialer's first sealed message |
| `protocol_error` | a frame that is too long, is not well-formed ETF, breaks a bound, has an unknown key, is not the frame due at that point (`the first frame is not an advert`), has another `ver` (`ver is not 2`), or is not a request |
| `binding_refused` | the advert's `pub` is not the key of the handshake |
| `key_rotated` | the token is under another `kid`; the peer was sent the `key_rotated` frame. The same event, with other words, when the peer sent that frame to the node |
| `admission_refused` | the token is not valid yet, has expired, has a `sub` that is not the advert's `pub`, has an `id` that is not the hash of `pub`, or has a signature that does not verify |
| `whitelist_reject` | the whitelist rule of section 6 |
| `entry_refused` | an entry of a shuffle or sample reply does not verify |
| `shuffle_refused` | the store refused a shuffle frame |
| `permission_denied` | a `call` or `cast` sent to a node that serves no call, or a function the serving node does not permit (section 8) |
| `timeout` | the connection's time bound passed while the node waited for the peer |
| `closed_by_peer` | the peer closed while the node waited for a frame |
| `inflight_refused` | the node already serves as many accepted connections as it is configured for |
| `clock_refused` | the node cannot read its system clock and is configured to wait until it can |
| `clock_stopped` | the node stopped because its system clock went back by more than its configured limit |

A connection that ends before its first sealed message has opened leaves no audit line at a listening node, unless
it ends as `pq_refused` or `pq_handshake_timeout`. Until then nothing says who the peer is, and anyone can open and
close a connection.

When a session is made the node writes `pq_established`, with the session's name, the prologue, and `as initiator`
or `as responder: the initiator's first message opened`. When it admits a peer it writes `admitted`, with the peer's
type and either `token and handshake` or the peer's entry in the `tempus` whitelist.

## 8. The requests a client can make

A client sends one of these after admission, on a connection it dialed.

### sample

`#{t => sample, store => Typ, n => N}` asks for up to `N` entries of the named store. The reply is
`#{t => sample_reply, store => Typ, entries => [E]}`, and then the node closes. Any admitted peer may send it.

A sentinel that answers a sample also adds the asking peer to its own store of the asker's type, after it has taken
the sample, so the reply never contains the asker. This is how a new member joins: it connects to a sentinel and sends
one sample request per store. The design also rules that a joiner keeps the sentinel it joined through: when the peer
that answered has a `tempus_sentinel` token, the joiner puts that sentinel's descriptor into its own sentinel store at
age 0.

### shuffle

`#{t => shuffle, store => Typ, entries => [E]}` offers entries of the named store and asks for some in return. The
reply is `#{t => shuffle_reply, store => Typ, entries => [E]}`, and then the node closes.

Every entry must verify by the rules of section 6 that need no connection: the field lengths, the current `kid`, the
time, `sub`, the `id` hash and the producer's signature. In addition the `typ` of each entry's token must be the type
of the store the frame names. One entry that does not verify makes the node refuse the whole frame; nothing from it
enters the node's store. Your client must apply the same rule to every reply it receives before it uses any entry.

The initiator of a shuffle puts its own entry first at age 0, when its own type is the type of the store.

### A reply must be the reply of its request

Before your client uses a reply it must check that the reply answers what was asked. A node that dials another node
makes these checks, and so must a client:

- the reply to a `shuffle` is a `shuffle_reply`, and the reply to a `sample` is a `sample_reply`. Any other frame,
  including the other of the two and the `done` frame, is refused;
- the reply names the store the request named;
- the reply holds at most the shuffle length of that store. A node never answers a `sample` with more entries than the
  `n` asked for, so a client may also refuse more than `n`, and the Python extension does;
- every entry verifies, as above. One entry that does not verify refuses the whole reply;
- the `result` of a `call` carries the `req_id` of the call. A `cast` has no reply at all.

A reply that fails any of these is treated as no reply: nothing of it is used.

### call and cast, to a bridge or to a tempus node that serves calls

A client with a `tempus_edge` token may ask a bridge to run a function. The frames are TRUST's request frames,
unchanged: the module and function as atoms, the number of arguments in `a`, the arguments as a list in `args`, an
empty map in `opts`, and a `req_id` of the client's choosing. A `call` is answered with a `result` frame carrying the
same `req_id` and the function's return value, and then the bridge closes. A `cast` is never answered: the bridge
closes when the outcome of the cast is known.

Since the owner's rulings of 2026-11-30 a tempus node may serve `call` and `cast` from tempus nodes too, a function
its own application exported, with the same frames and the same checks as a bridge (design section 7 and 17.8, OQ-26).
The Silica node does this (`trials/c20_tempus_calls`), and so does the Python extension's node (its own tests). A node
that serves no call, which is every sentinel and every tempus node whose application
exported nothing, closes both with no reply; its audit line is `permission_denied` with the `m:f/arity` text, as for a
function a serving node does not permit (design NQ-25). A call's and a cast's
arguments may be nested as deep as the serving node's `term_depth_max` allows (1 to 128; 6 on a node that does not
state it; design NQ-28). A bridge, like a tempus node that serves calls, runs only functions its application has exported, and only when
its configuration permits the caller's peer type to call them; with no permission configured, nothing is permitted.
The bridge also keeps a score for each peer and limits on how many requests a peer may send in an interval and have in
progress at once. Refusals, failures and timeouts raise the score, and above the limit even a good request is refused.
The limits are chosen by the bridge's application; BEES has no defaults for them. Every refusal, a function that fails
and a call that times out look the same to your client: the connection closes with no reply and no error text.

To call a peer your client needs that peer's descriptor, from a sample of the bridge store or of the tempus store:
the descriptor gives the address and the key to dial.

### No other request exists

A production node accepts no other request. In particular there is no request that returns a node's whole store, and
there is no leave message: a member that stops is forgotten as its entries grow old and its token expires.

The trials in this repository also send two frames named `tick` and `clock`, and the test support of the examples
contains code that builds them. They are for testing only. The code that reads them is in a separate test unit,
`src/tempus_test/`, that
only a test program includes in its build. A production node has no such code and refuses both frames as it refuses
any frame that is not a request. Do not build them into a client. A test program's node answers them with the frame
`#{t => done}`. A `done` frame is never the reply to a `sample`, a `shuffle` or a `call`, and a client that receives
one in their place must refuse it.

## 9. A client that listens

When a node dials your client, your client is the listener of section 3, and the order differs from a dialer's in
one way. Your client answers message 1 with message 2 and then waits: it must read the node's first sealed message,
which carries the node's advert, before it treats the key of message 1 as the node's and before it sends anything.
Then it sends its own advert and checks the node's, as in section 6, with the key that message 1 carried as the key
of the handshake. Any holder of an ML-KEM-1024 key can complete a handshake with a listener; admission decides who is
served.

After admission your client reads one request and answers it:

- a `shuffle` with a `shuffle_reply` for the same store;
- a `sample` with a `sample_reply` for the same store;
- anything else with a close and no reply.

Where the request was due, the node may send `key_rotated` instead: your client's token is under a producer key the
node no longer takes as current.

Your client must make the checks of sections 4 and 6 on what it receives, and must close with no reply on any
violation, as the node does.

A client that only listens and answers with its own entry is reachable, but it is not yet a member that finds other
peers. Section 16 says what a member has to keep and do.

## 10. Limits and timeouts the node enforces

- One time bound covers a whole connection, from the moment the node dialed or accepted it to the close. It is not a
  bound per step: the handshake's bound and the bound of what follows are the same number, counted from the same
  moment. The value is the node's configured `shuffle_timeout_ms`; it has no default. While a node itself is
  working on a request it has admitted, such as a bridge's call, the wait is governed by the node's own bounds instead.
- The node serves at most its configured `inflight_max` accepted connections at once and closes any further one as
  soon as its session is established.
- The node holds at most 80 sessions at one time, accepted and dialed together (`tempus_keeper_size()` in
  `src/tempus/bees_tempus_link.part.in`). A connection beyond that is closed before any handshake work.
- The frame and field bounds of section 4, and the bounds of a link frame and of a sealed message of section 3.
- The token's time window, judged by the node's clock and its configured `clock_skew_ms`.

Give your client a time bound of its own for a whole connection. A node may stay silent until its bound passes.

## 11. How a connection ends, and why

- After the reply, the node closes. This is the normal end. A connection is never reused for a second request.
- With no reply, at any step, when the node refuses something (section 7).
- With no session, when the handshake fails (section 3).
- At once after the session is established, without the node sending its advert, in three cases. Your client has
  completed the handshake and sent its advert, and sees only the close.
  - The node already serves `inflight_max` accepted connections.
  - The node's audit line says `clock_refused`. The node could not read its system clock, and it is configured to
    wait rather than go on with its last reading. It closes every connection it accepts until the clock can be read
    again. Trying again later can succeed.
  - The node's audit line says `clock_stopped`. The node's system clock went back by more than its configured limit,
    and it is configured to stop in that case. It admits nobody until its application starts it again. Trying again
    will not succeed until then.
- When the node's own token has expired, the node still listens and answers, but its advert carries the expired
  token, and your client's own check of that advert must refuse it.

A session has no closing message of its own. A frame carries its length, so a stream that was cut short is seen as
one.

## 12. What a client must never assume

- That a refusal comes with a reason. Only `key_rotated` is ever said.
- That a close means the request was refused for good. An early close can be the connection limit or the node's clock.
- That an address names a peer. An address is only where a peer was last seen to listen. The key names the peer.
- That a completed handshake admits anyone. It proves that the peer holds a key. Only the binding check and the
  token checks together admit a peer.
- That the node admitted your client because the node's advert arrived. The node sends its advert before it has
  judged yours.
- That an entry received in a reply is good. Each one must be verified before it is used or passed on.
- That a peer in a store is still alive. Entries are hearsay with an age.
- That a connection can carry a second request.
- That a node will accept a token after its `exp`, or the same token after the producer's key has changed.
- That any value has a default. The shuffle length, the time bound, the skew and the bridge's limits are all set by
  whoever runs the node.
- That a bridge passes the client's identity or its bytes on to the TRUST network. It does not: the bridge's own
  function builds any onward request.
- That the `tick` and `clock` frames exist on a real node.
- That anything said in a token is private.

## 13. Checklist

1. Hold an ML-KEM-1024 key pair and the SHA-512 of its public key.
2. Hold a current token from the producer, and replace it before it expires. The source material for the design says
   to refresh at half of the token's lifetime.
3. Hold the producer's current public key (ML-DSA-87) and `kid`, and take a new one from your application when it
   changes.
4. Know the public key of every peer you dial: a sentinel's from your configuration, any other peer's from its
   descriptor.
5. Make the session of section 3: `Noise_pqIK_MLKEM1024_AESGCM_SHA512`, prologue `tempus/2`, link frames of a 2-byte
   length, your token as the payload of message 1.
6. Frame every message with a 4-byte length inside the session. Refuse a frame above 1048576 bytes from its length.
7. Write maps with their keys in name order and with only the listed keys. Refuse unknown, missing and repeated keys.
8. As a dialer, send your advert first, as the first sealed message. As a listener, read the dialer's first sealed
   message before you believe its key and before you send anything.
9. Check the peer's advert completely, including the binding to the key of the handshake and the context string of
   the token's signature.
10. Handle `key_rotated` where the reply was due, or the request when you listen, and report it to your application.
11. Send one request. Read one reply. Verify every entry in it. Close.
12. On any violation by the peer, close and say nothing.
13. Bound the whole connection with one timer of your own.
14. Never log or send your private key, and send nothing but what this document lists.

## 14. What is open, and what could not be checked against the code

- One question of the design was open when this document was first written: NQ-21. It concerns how a configuration
  file spells the mode of a node
  that is both TEMPUS and TRUST, and which tool reads that spelling. It does not concern the wire format, so nothing in
  this document depends on it. Whether it has been decided since was not checked for the rewrite of 2026-12-22.
- The steps of the handshake in section 3 were read from the Python extension's `lib/bees_tempus_pqnoise.py`, which
  interoperates with the BEES node in the trials in both positions. They were not read from the source of
  PQC_encrypt, the Silica extension whose session the node uses.
- The paper Post Quantum Noise describes a hardening, SEEC, that mixes a long-term secret into the randomness of an
  encapsulation. It changes nothing on the wire. PQC_encrypt does it and the Python extension does not. Whether your
  client should is your decision; this document does not rule on it.
- The payload of message 1. Both examples send the dialer's token there, and the node's session link drops it. What a
  node does with a message 1 whose payload is empty or is not the advert's token was not tested. The design intends
  an early filter on it (`semp-pqnoise.md` section 12.5), which is not built.
- How frames are cut into sealed messages. Both examples begin each frame in a sealed message of its own. Whether a
  node accepts two frames in one sealed message, or an empty sealed message between frames, was not tested.
- The audit line a node writes when it closes a connection beyond its 80 sessions is `pq_slots_full` in the code of
  the session link. No recorded output of a TEMPUS trial shows it.
- The nesting depth: the design's table says 4. The node's structure check, made on every frame before its kind is
  looked at, allows 6, and the decoder of each message then allows what that message needs (an advert 3, a frame of
  entries 5, the others 2). A client that sends only the messages of section 4 stays inside all of them.
- Whether a node accepts ETF written in another valid form (for example a different integer or atom tag) was not
  checked. The form in section 4 is what both examples write and what the trials compare byte for byte.
- The refresh at half of the token's lifetime is taken from the design and its source material. No code of the node
  enforces it: refreshing is the application's act.
- The check that a `result` carries the `req_id` of its `call` is made by the Python extension. It was not traced in
  the Silica client.
- Traced through the node's code on 2026-11-23, for the document on writing a node, and no longer open here: an
  initiator puts its own entry first at age 0 in the store of its own type; a joiner keeps the sentinel it joined
  through; a node whose own token has expired goes on listening and answering.
- The bridge's behaviour in section 8 was checked against the header of `src/tempus/bees_tempus_bridge.silica` and
  the design's section 17, not against every line of that unit.
- What was run for `tempus/2`: the Python extension's unit tests on a Mac with Apple Silicon, and the trials `t3`,
  `t6`, `c2`, `c3`, `c19`, `c20` and `c7_tempus_node_python` on that Mac, on Linux x86-64 and on Linux AArch64, with
  the same recorded outputs on the three. The Swift, Kotlin, C# and Rust examples: their unit tests and their three
  trials each, on that Mac only.
- The Swift, Kotlin, C# and Rust examples were converted to `tempus/2` on 2026-12-22. Their trials run each of them
  against BEES nodes and against the Python test support. The statements of this document were not checked again
  against their code: where this document says "both examples", it means the Python one and the Silica one.

## 15. What to install for a Swift, a Kotlin, a C# or a Rust client on a Mac

What a `tempus/2` client needs, whatever the language:

- a compiler or an interpreter for the language;
- ML-KEM-1024 (FIPS 203): key generation, encapsulation and decapsulation;
- ML-DSA-87 verification (FIPS 204) that takes a context string;
- AES-256-GCM, SHA-512 and HMAC with SHA-512;
- the two documents of section 3.

It needs no TLS library, no certificate and no Ed25519. The Python example takes all of the cryptography from the
`cryptography` package, 50.0.2 or later, the first release with ML-KEM-1024 and ML-DSA-87. Check your library for
both algorithms, and for the context string, before writing anything else: the JDK and .NET each have types for
one or both and still could not be used alone on a Mac.

The Swift, Kotlin, C# and Rust examples speak `tempus/2`. The lists below are what each was built and run with on
2026-12-22, on macOS on Apple Silicon. None of the four was run on Linux, and nothing was fetched for any of them:
no Swift package, no jar, no NuGet package, no crate. All four call the `libcrypto` of an installed OpenSSL (version
used: 4.1.0, `brew install openssl@4`; that needs Homebrew, https://brew.sh). None loads `libssl`.

### Swift

- Apple's Command Line Tools. Install them with `xcode-select --install`. They supply the Swift compiler (`swiftc`),
  the Swift Package Manager (`swift build`), the linker and the macOS SDK. Version used: Swift 6.4.2 on macOS 27.2.1.
- Xcode is not needed. The application called Xcode is a separate, much larger install, and nothing in a
  command-line Swift client depends on it.
- One thing the Command Line Tools alone do not reliably supply is the XCTest test framework. Plan to write tests as
  an ordinary program with a `main` function, or confirm that your test framework is present before relying on it.
- OpenSSL 3.5 or later, for its `libcrypto`. Swift calls it as a C library through a module map, with no C code of
  your own. The example takes all of its cryptography from it: ML-KEM-1024, ML-DSA-87 verification with the context
  string, SHA-512, HMAC with SHA-512 and AES-256-GCM. Apple's CryptoKit was not used, and nothing was tested with
  it.
- Three things to know about OpenSSL from Swift: a C function with a variable number of arguments is not visible
  (`EVP_PKEY_Q_keygen` is one; use `EVP_PKEY_CTX_new_from_name`, `EVP_PKEY_keygen_init` and `EVP_PKEY_generate`); an
  `OSSL_PARAM` keeps a pointer to its name, so build and use it inside `withCString`; and a macro that is not a plain
  constant is not visible.
- The file `swift/README.md` gives the details and the build commands.

### Kotlin

- A Java Development Kit of release 27. Install one with `brew install openjdk`. Version used: OpenJDK 27.0.1.1. The
  JDK supplies ML-KEM-1024 (`KEM.getInstance("ML-KEM-1024")`), AES-256-GCM, SHA-512 and HMAC with SHA-512. No earlier
  release was tried with `tempus/2`.
- The Kotlin compiler. Install it with `brew install kotlin`. Version used: Kotlin 2.4.21. It supplies `kotlinc`.
  Homebrew installs or updates its `openjdk` package as part of this.
- Homebrew's JDK is not registered with macOS. Put `/opt/homebrew/opt/openjdk/bin` on the `PATH`, or call `java` by
  that full path.
- OpenSSL 3.5 or later, for its `libcrypto`, at run time. It is needed for two things the JDK does not do:
  - The JDK has ML-DSA-87, but its `Signature` takes no context string, so it cannot verify a token, which is signed
    with the context string `tempus/2 token`. OpenSSL verifies it.
  - The JDK does not give the public key of an ML-KEM-1024 private key it has read from a key file. OpenSSL derives
    it.
  The example calls OpenSSL through `java.lang.foreign`, with no C code and no jar. The JVM must be told that native
  access is allowed (`--enable-native-access=ALL-UNNAMED`, or the manifest line `Enable-Native-Access`).
- A build tool such as Gradle or Maven is not needed for a client of this size. `kotlinc` can compile the sources into
  one jar file, and `java -jar` runs it.
- The file `kotlin/README.md` gives the details and the build commands.

### C#

- The .NET SDK, release 11. Version used: 11.0.101, installed in a directory of its own and not with Homebrew. When
  `dotnet` is not on the `PATH`, the example's Makefiles take `DOTNET=/path/to/dotnet`, or the directory the
  environment variable `DOTNET_ROOT` names.
- OpenSSL 4.1.0 or later, for its `libcrypto`. C# calls it as a C library through P/Invoke, with no C code of your
  own, for ML-KEM-1024 and for ML-DSA-87 verification. .NET 11 has the types `MLKem` and `MLDsa`, but on macOS they
  cannot be used: with .NET 11.0.101 both report that they are not supported. Whether they are supported on Linux or
  Windows was not tried.
- AES-256-GCM, SHA-512, HMAC with SHA-512 and random bytes are .NET's own.
- No NuGet package and no test framework are needed. A project with no package reference builds with no network when
  its `nuget.config` clears the package sources.
- A .NET `Socket` keeps every wait under the one deadline of a connection; OpenSSL never touches the connection.
- The file `csharp/README.md` gives the details and the build commands.

### Rust

- A Rust toolchain: cargo and rustc. Version used: 1.92.0.
- OpenSSL 3.5 or later, for its `libcrypto`. Rust's standard library has none of the cryptography. Without fetching
  any crate, a client calls OpenSSL through `extern "C"` declarations and a build script that names the library
  directory. No C code and no `libc` crate are needed.
- A blocking `TcpStream` with read and write timeouts keeps the one deadline of a connection without any operating
  system call of your own.
- Tests can be ordinary `cargo test`, since the test harness ships with the toolchain. `cargo build --offline` makes
  sure that no network request is made.
- The file `rust/README.md` gives the details and the build commands.

### What none of them needs

- The Silica compiler and the BEES sources are needed only to run a BEES node to test against. A client needs
  neither to be compiled.
- Python and its `cryptography` package are needed only for the Python example and for the tools of the trials.

## 16. A client that takes part in gossip

Sections 1 to 13 are enough for a client that sends one request to an address and a key it was given. A client that
has to find other peers by itself must also be a member of the network. A member keeps stores, shuffles them on a timer,
joins through a sentinel and answers from its stores. The rules below are the node's own, from the design's sections
3, 6 and 10 and from `src/tempus/bees_tempus_view.silica`, `bees_tempus_store.silica` and `bees_tempus_node.part`.
A member is a node, and this section is the short form of [What do I need to do to write a TEMPUS
node?](writing-a-tempus-node.md), which also gives the clock's rules, the limits, the configuration, the audit lines
and what the application is told. The Python extension has one implementation of these rules, its node; in Silica
they are BEES's own library. `gossip/` runs both.

### What a member is configured with

None of these has a default. They are values of the network your client joins.

- For each of the three stores (`tempus_edge`, `tempus_bridge`, `tempus_sentinel`): a capacity (1 to 256), a shuffle
  length (1 to 64, and at most the capacity) and a tick in milliseconds (100 to 3600000).
- The time bound of a whole connection (section 10).
- The sentinels: for each its address and its public key. A first sentinel has no sentinel.
- The public keys of the sentinels and bridges your client accepts, whose peer ids are its `tempus` whitelist
  (item 7 of section 2).
- The first and the greatest delay between two attempts to join.

### The stores

- A store holds entries. An entry is a peer's identifier, its descriptor and an age, which counts ticks.
- A store never holds two entries for one peer, never holds your client itself, and never holds more entries than
  its capacity.
- An entry enters a store only after its descriptor verified for that store, by the rule of section 8: the checks of
  section 6 that need no connection, and a token whose `typ` is the store's type.
- Before each tick of a store, drop every entry whose token has expired by your clock and your skew.

### One tick of one store

1. If your client's own token would not be admitted now (the same check as for a peer), do not tick. Tell your
   application once; it owns the refresh.
2. Every age in the store rises by one. An age stops at 65535.
3. If a shuffle that this store started has not ended yet, stop here.
4. If the store is empty, stop here. If the join has finished, ask a sentinel for a `sample` of this store again.
5. The partner is the oldest entry. If several are equally old, choose one of them at random.
6. Choose at random, without choosing one twice, the other entries to send. In the store of your client's own type
   send the shuffle length minus one of them, after your own entry at age 0. In the other two stores send the shuffle
   length of them and do not send your own entry. If the store holds fewer, send all it holds.
7. Take the partner and the chosen entries out of the store and remember them.
8. Dial the partner's address, to the key in the partner's descriptor, send the `shuffle` and read the
   `shuffle_reply`.

Use a secure random source for every choice.

### When the reply arrives

Verify every entry of the reply for the store. If one fails, or the reply holds more entries than the shuffle length,
treat the shuffle as failed. Otherwise merge:

1. If a received entry is for a peer you just sent, and the entry you sent is strictly younger, use the entry you
   sent in its place.
2. Drop received entries that name your client.
3. If a peer appears twice among the received entries, keep the younger one. If the ages are equal, keep the first.
4. A received entry replaces the store's entry for the same peer only if it is strictly younger. A received entry
   for a peer the store does not hold is added. Put the received entries that were taken in front of the others.
5. While the store is above its capacity, remove the oldest entry. If several are equally old, remove the last one
   in the store's order.
6. In a store that is not of your client's own type, put the partner back at age 0. The partner cannot hold your
   client in that store, so nothing else would bring it back.
7. Put the entries you sent back at the end, in the order you sent them, while there is room. Skip a peer the store
   holds again already.

### When the shuffle fails

The partner could not be reached, closed early, did not answer within the time bound, or answered with something
that does not verify. Leave the partner out of the store. Put the other entries you sent back, by rule 7. Do not try
again within the same tick.

### Answering

- A `shuffle` for a store: verify every entry for that store, and refuse the whole frame if one fails or if there are
  more than the shuffle length. Choose at random up to the shuffle length of your entries for the reply, never the
  asking peer's own entry. Take them out, merge what you received by rules 1 to 5, then put the entries you answered
  with back by rule 7.
- A `sample` of `n` entries for a store: refuse `n` above the store's shuffle length. Answer with up to `n` entries
  chosen at random. The store does not change.
- If your client's token says `tempus_sentinel`: after it has taken the sample, it puts the asking peer into its
  store of that peer's type at age 0. This is how a joining peer becomes known.

### The join

1. For each store in turn (tempus, bridge, sentinel), dial a sentinel, at its address and to its public key, and ask
   for a `sample` of that store, with `n` equal to the store's shuffle length.
2. Verify every entry of the reply and put each into the store with the age it came with, by merge rules 2 to 5.
3. If the peer that answered was admitted with a `tempus_sentinel` token, put its descriptor into your sentinel store
   at age 0.
4. If no sentinel answered for a store, wait and try again. Start with the first delay and double it up to the
   greatest delay.

Your client's listener and its tick timers start with the join. They do not wait for it.

### What the examples show

`gossip/` runs four instances of the Python driver as one network on one machine, four of the Silica driver, and a
network that mixes the two. Its README says what the check of such a run shows and what it does not.
