# The Rust TEMPUS extension

This document describes `tempus/2` since 2026-12-22 (roadmap D60); the record of the change from `tempus/1` is
[development-plan/semp-pqnoise.md](../../development-plan/semp-pqnoise.md), section 14.12, and the facts of the
cryptography are in [contract/cryptography.md](../../contract/cryptography.md).

This directory holds the Rust extension for TEMPUS: Rust code that an application written in Rust uses to be a TEMPUS
client or a node running TEMPUS. TEMPUS is the gossip membership mode of BEES: nodes find each other by exchanging small
signed records over mutually authenticated, encrypted connections. A node is a program that is a member of a TEMPUS
network: it listens, keeps three lists of other members (its stores), and exchanges parts of them with other members.
A client is a peer that connects to a node, makes one request and reads the answer.

The protocol is named `tempus/2`. A `tempus/2` connection is TCP with a PQNoise session on top: a Noise handshake whose
key exchange is the post-quantum mechanism ML-KEM-1024 and nothing else, by the pattern named pqIK. Its full name is
`Noise_pqIK_MLKEM1024_AESGCM_SHA512`, with the prologue `tempus/2`. There is no TLS and no certificate in it. The
extension held `tempus/1` (TLS 1.3, Ed25519) until 2026-12-22; none of that code is left.

It is a usable example, to be used carefully, as [the directory's README](../README.md) says of every extension. The
section "What stands between this extension and production use" below lists what has and has not been reviewed and
tested, and so what care means here.

The extension is one implementation: a node matched to the Silica node of `src/tempus/`, with the client half beneath
it. The lighter peer is the driver's `gossip` command (the section "The driver's `gossip` command" below): a thin
command over that same node, not a second implementation. The extension shares no code with the Silica library or
with the other extensions.

The extension cannot be a bridge. A bridge is a node that is a member of both a TEMPUS network and a TRUST network
(TRUST is the other mode of BEES, for long-lived nodes that know each other in advance), and there is no TRUST
implementation in Rust. A configuration whose role is `bridge` is refused at the start. A node of this extension can
be a tempus node (peer type `tempus_edge`, role `Edge`: an ordinary member) or a sentinel (a node whose address
and public key are known in advance, which new nodes contact first). It holds a bridge store like every node, and its
application can ask it for bridges (`TempusNode::peers`) and call one with `client::dial` and `frames::call_frame`
(integer arguments) or `frames::call_frame_terms` (arguments of any shape in TRUST's subset). The section "What a
bridge would need" says what is missing. Since the owner's ruling of 2026-11-30 a tempus node may serve `call` and
`cast` from other tempus nodes as a bridge does, and call another tempus node (design sections 7 and 17.8, OQ-26 and
NQ-24 to NQ-29; milestone T9). This extension's tempus node does both: the section "Calls between tempus nodes" below.

## Three things `tempus/2` asks of an application

- A connection is dialed to a key. The handshake cannot begin without the public key of the peer dialed, and it
  completes only with the holder of that key. So an address alone reaches nobody. The key of a sentinel comes from the
  application's configuration. The key of every other peer is in its descriptor, the record that gossip carries, as
  the field `pub`.
- A peer's identity is an ML-KEM-1024 key pair. Its public key is 1568 bytes, and its peer id is the SHA-512 of the
  public key, 64 bytes. The application makes the key once (`KemKey::generate`), keeps it as one file (PEM, PKCS#8,
  not encrypted: `KemKey::to_pkcs8_pem`) and reads it back (`KemKey::from_pkcs8_pem`). There is no certificate file.
  The file has the form the Python extension and `openssl genpkey -algorithm ML-KEM-1024` write.
- There is no separate proof of possession. A peer that completed the handshake and sealed a message holds the key
  the handshake carried, and the admission check called the channel binding requires the `pub` of the peer's advert
  to be that key.

A descriptor holds the 1568-byte key and a token of 4628 to 6675 bytes. A frame may hold up to 64 descriptors and
may be up to 1048576 bytes. An application that gossips over a slow or metered link should know this before it
chooses its shuffle lengths and its ticks.

## What is in this directory

The layout is the one every extension in `example_tempus_clients/` has: `lib/` is what an application depends on,
`driver/` holds the command line and an example node application, `testing/` holds test-only code, and `test/` holds
the tests. The directory is one Cargo workspace (`Cargo.toml`) of six crates. A crate is Rust's unit of compilation and
of dependency.

- `lib/tempus/` is the extension: the crate `tempus`. An application depends on this crate and on nothing else here.
  It holds no test material and has no dependency on any other crate.
  - `src/ffi.rs` declares the functions of the installed OpenSSL (libcrypto) that the extension calls. It contains
    declarations only.
  - `src/crypto.rs` holds ML-KEM-1024 (a key, encapsulation, decapsulation, the key file), ML-DSA-87 verification
    with a context string, SHA-512, HMAC with SHA-512, AES-256-GCM and random bytes. Every call of OpenSSL is here.
  - `src/pqnoise.rs` holds the session: the handshake in both positions and the sealed messages, written from the
    Noise Protocol Framework (revision 34) and the paper Post Quantum Noise, step by step as the Python extension's
    `bees_tempus_pqnoise.py` does it. The key derivation is Noise's HKDF, written there over HMAC-SHA-512.
  - `src/wire.rs` holds one connection under the frames: the session with its one time bound, the frames cut from
    its stream of bytes, and the close.
  - `src/etf.rs` writes and reads the Erlang external term format in three profiles: `Profile::Tempus`, the subset
    tempus/2 frames and the token use; `Profile::Term`, every term BEES's Silica codec carries (tuples, floats,
    integers of any size, byte lists, improper lists, bit strings, maps with keys of any type, and pids, references,
    ports and funs carried as their own bytes); and `Profile::Trust`, TRUST's subset of it, what a Silica bridge
    accepts (src/trust/bees_trust_frame.silica): integers of up to 255 bytes of magnitude, floats, atoms, binaries,
    byte lists, proper lists, tuples and maps with keys of any type. TRUST's call, cast and result frames use
    `Profile::Trust`: an integer of more than 255 bytes, a bit string, an improper list, or a pid, reference, port or
    fun is a writer fault, and a frame holding one is refused when read (unsupported, or bad_tag for an improper
    list).
  - `src/frames.rs` writes and reads the frames and the token, and checks every bound on their fields.
  - `src/admission.rs` holds an identity, the verifier that checks another peer, and the outcome of a connection.
  - `src/client.rs` holds the order of a connection, `dial`, and the check of a reply against its request.
  - `src/listener.rs` holds the listening position: a node dials the client, and the client answers one request.
  - `src/node/view.rs` holds the view rules and one store's steps, as pure functions and a value type.
  - `src/node/clock.rs` holds the decision about one reading of the clock, as a pure function, and the reading of
    the machine's clock.
  - `src/node/config.rs` holds the configuration value, its bounds and its refusal texts, and the node's identity.
  - `src/node/admit.rs` holds admission as a node judges it, with the node's reason texts, and the node's check of a
    frame's structure.
  - `src/node/sources.rs` holds the three things a node takes from the machine: the clock, timers and random numbers.
  - `src/node/serve.rs` holds what a node that serves calls is given (the bounds, the table of functions, the options)
    and its per-peer table, with the bridge table's checks, scores and audit lines; and the forbidden guard.
  - `src/node/mod.rs` holds the node: the join, the ticks, the shuffles, the calls served and made, what the
    application is told.
  - `src/node/conn.rs` holds one connection of a node, dialed or accepted, and its audit lines.
- `driver/tempus-node-example/` is a complete application that is a node. It depends on the crate `tempus` only.
- `driver/tempus-client/` is the command line of the extension: `gossip`, which runs a node as the gossip example in
  `../gossip` runs the Python driver; `new-key`, which makes an identity key; and the commands over the client half
  that the trials drive. It depends on the test-only crate, because the client commands can make a test token
  (`--test-token`, `--test-entry`) and take a key from a fixed seed (`--seed`); `gossip` and `new-key` use the library
  alone. It is not something an application uses.
- `testing/tempus-testing/` is for tests only: identity keys and a producer key from fixed seeds, token making (the
  only ML-DSA-87 signing in this directory), and a clock, timers and draws that a test sets by hand.
- `testing/tempus-node-trial/` is the program the trial `trials/c15_tempus_node_rust` runs as a node whose clock,
  timers and draws the trial sets. It is for that trial only.
- `test/tempus-tests/` holds the unit tests (`tests/codec.rs`, `tests/term_profile.rs`, `tests/admission.rs`,
  `tests/session.rs`, `tests/node.rs`, `tests/calls.rs`) and the program `tempus-model`, which answers calls of the
  store rules for `test/model_check.py`.
- `test/model_check.py` compares the store rules with the two Python models of the BEES tools and with the recorded
  outputs of two BEES trials. `test/layering_check.py` fails the build when the library, or the example node
  application, depends on the test-only crate or on any crate outside the workspace.

## Starting a node from an application

An application builds two values, makes the node, and starts it. This is a complete program; the file names and the
numbers are the application's own choices, and none of them is a default of the extension. (This text compiles
against the crate: it was compiled once, by hand, on 2026-12-22, and not run. `driver/tempus-node-example/src/main.rs`
is the same application with every value taken from its command line, and that one is built and run by the node
trial.)

```rust
use std::sync::Arc;
use tempus::crypto::{unhex, KemKey};
use tempus::node::clock::{ClockBack, ClockFail};
use tempus::node::config::{NodeIdentity, PeerType, Sentinel, Spec, StoreConfig, TempusConfig};
use tempus::node::{NodeEvent, TempusNode};

fn main() {
    // a public key or the producer's key, kept as hex digits in a file
    let hex_file = |path: &str| unhex(std::fs::read_to_string(path).unwrap().trim()).unwrap();
    let sentinel_key = hex_file("sentinel.pub");            // ML-KEM-1024, 1568 bytes
    let store = StoreConfig { capacity: 32, shuffle_length: 8, tick_ms: 10000 };
    let config = TempusConfig {
        role: PeerType::Edge, listen_address: "0.0.0.0".into(), port: 7400,
        // a sentinel is an address AND a key: a connection is dialed to a key
        sentinels: vec![Sentinel { host: "203.0.113.10".into(), port: 7400, key: sentinel_key.clone() }],
        edge: store, bridge: store, sentinel: store,
        producer_kid: b"k1".to_vec(), producer_key: hex_file("producer.pub"),     // ML-DSA-87, 2592 bytes
        whitelist: vec![sentinel_key],
        shuffle_timeout_ms: 5000, inflight_max: 16, clock_skew_ms: 10000,
        clock_back: ClockBack::Follow, clock_back_limit_s: None, clock_fail: ClockFail::Pause, clock_read_ms: 1000,
        join_retry_initial_ms: 1000, join_retry_max_ms: 60000,
        // this node serves no call: every spec none, and no term_depth_max (6)
        edge_spec: Spec::None, bridge_spec: Spec::None, sentinel_spec: Spec::None, term_depth_max: None,
    };
    let identity = NodeIdentity {
        key: Arc::new(KemKey::from_pkcs8_pem(&std::fs::read_to_string("identity-key.pem").unwrap()).unwrap()),
        token: std::fs::read("token.bin").unwrap(), address: "198.51.100.7:7400".into(),
    };
    let node = TempusNode::new(config, identity, Arc::new(|line: &str| println!("{}", line)), Box::new(|event| match event {
        // get a new token from the producer, then call node.replace_token(new_token)
        NodeEvent::OwnTokenNotValid { .. } | NodeEvent::KeyRotated { .. } => {}
        // the clock went back too far: stop this node and make a new one when the clock is right
        NodeEvent::Stopped(_) => {}
        _ => {}
    })).expect("the configuration is accepted");
    node.start();
    std::thread::park();
}
```

- The first function is given every line the node writes, its own lines and its audit lines, one call for each line.
  An audit line is a line a node writes when it admits or refuses something; it is never sent to the peer. The lines
  have the text of a Silica node's lines, so that an operator can compare the two.
- The second function is given what the application is told (the list is below). It is called on the node's own
  thread: it must return quickly, and it must not wait for the node.
- `node.replace_token` passes a new token; the node's own entry carries it from the next shuffle on.
  `node.replace_producer_key` passes a new producer key. `node.peers(store, count)` gives up to `count` peers of one
  store, drawn at random, which is how an application finds a bridge. `node.stop()` ends the node; a node that has
  ended is not started again.
- The identity key stays inside OpenSSL; the node shares the application's `KemKey` and never writes or sends it.
- The node reads the machine's clock itself. `TempusNode::new` takes no clock, and nothing an application can call
  sets the node's time.

## The configuration

`TempusConfig` has the keys of the `tempus` section of `bees.config`, with the same meanings and bounds as
`tools/bees_tempus_conf.py` and design section 11. Nothing has a default. The struct has no `Default`, so leaving a
field out does not compile. A value outside its bounds is never clamped: `TempusNode::new` writes the line `tempus:
boot refused: WHY` and returns `ConfigRefused`.

| Field | Bounds | Meaning |
| --- | --- | --- |
| `role` | `Edge` or `Sentinel`; `Bridge` is refused | the node's own type, and the type its token must carry |
| `listen_address`, `port` | an IPv4 literal or `localhost`; 1 to 65535 | where the node listens |
| `sentinels` | 1 to 16, each an IPv4 literal, a port and the sentinel's public key (1568 bytes); may be empty only for role sentinel | the sentinels the node joins through |
| `edge`, `bridge`, `sentinel` | capacity 1 to 256; shuffle length 1 to 64 and at most the capacity; tick 100 to 3600000 ms | one store each |
| `producer_kid`, `producer_key` | 1 to 64 bytes; 2592 bytes (ML-DSA-87) | the one current producer key |
| `whitelist` | public keys, 1568 bytes each (ML-KEM-1024) | the `tempus` whitelist: the bridges and sentinels this node accepts. An entry's peer id is the SHA-512 of its key; the audit lines number the entries in the order given |
| `shuffle_timeout_ms` | 100 to 60000 | one bound for a whole connection, the handshake included, from the dial or the accept to the close |
| `inflight_max` | 1 to 64 | accepted connections served at once |
| `clock_skew_ms` | 0 to 300000 | the clock difference allowed when a token's times are judged |
| `clock_back` | `Follow`, `Hold`, `Stop` | what a reading of the clock earlier than the node's time does |
| `clock_back_limit_s` | 0 to 86400; required with `Stop`, refused otherwise | the greatest step back that `Stop` still follows |
| `clock_fail` | `Continue`, `Pause` | what a reading that fails after a good one does |
| `clock_read_ms` | 100 to 60000 | how often the clock is read |
| `join_retry_initial_ms`, `join_retry_max_ms` | 100 to 3600000; the maximum not below the initial | the wait before the join is tried again; it doubles up to the maximum |
| `edge_spec`, `bridge_spec`, `sentinel_spec` | `Spec::None`, `Spec::Any` or `Spec::Modules` (a module named once; arities 0 to 255); on role edge only `edge_spec` may be other than none (ruling NQ-26), on a sentinel none of them (NQ-27) | what a peer of each type may call on a node that serves calls |
| `term_depth_max` | 1 to 128; required when a spec is not none; `None` is 6 | the nesting limit of a whole call, cast or result frame (ruling NQ-28); the frames of tempus/2 keep the literal 6 |

`NodeIdentity` holds what the application passes: the node's ML-KEM-1024 key (a `KemKey`), the producer's token for
that key, and the address other nodes dial. The start is refused when the token does not read, is for another peer
type or names another key.

A sentinel's key is not required to be in the whitelist by the configuration check. A sentinel whose key is not
there is refused when it answers (`whitelist_reject`), because a peer with a `tempus_sentinel` token must have a peer
id of the whitelist. The driver's `gossip` command puts every sentinel's key into the whitelist itself.

Where this differs from the Silica node's configuration, and why:

- The three specs are values (`Spec`), not Erlang terms; an absent key of `bees.config` is `Spec::None` here, since
  every field is given. A whitelisted peer's own spec (an `entry` line of the Silica spec file) does not exist: on a
  tempus node a whitelisted peer is a bridge or a sentinel, which may call nothing there.
- The identity is a key object and the whitelist is bytes, not file names and not a handle in a key store. The
  application reads its files. The Silica node keeps its identity in PQC_encrypt's key store and is given a handle;
  this extension has no key store: the key is the application's file.
- The Silica node's listen address can only be 127.0.0.1 or every interface, a limit of its carrier. This extension
  listens on any IPv4 address of the machine.
- A sentinel is an IPv4 literal. The Silica tools also accept a host name there; this extension resolves no name, as
  the Silica node dials dotted IPv4 addresses only.
- `clock_skew_ms` is given in milliseconds, as in `bees.config`; the node judges tokens in whole seconds and uses the
  whole seconds of the value.
- The refusal texts for values are those of `tools/bees_tempus_conf.py` (`tempus.KEY: ...`), which a value meets
  first. The Silica node's own second check (`boot_why`) has looser bounds and other words for the same faults; the
  texts for the node's token and for a test node on an address that is not loopback are the Silica node's own.

## What the application is told

| Event | When |
| --- | --- |
| `Listening { address }` | the first reading of the clock succeeded and the node listens |
| `View { store, entries }` | after each step that may have changed a store: a tick, an answered shuffle, an insert |
| `Joined` | the join through the sentinels is complete |
| `OwnTokenNotValid { reason }` | a tick found the node's own token not valid any more; ticking has stopped until `replace_token` |
| `KeyRotated { kid, dialed }` | a peer answered this node's advert with `key_rotated`; the application must get a new token |
| `ClockNotRead(text)` | the clock could not be read; told once for each failure, with what it means for the node |
| `Stopped(text)` | the clock went back by more than `clock_back_limit_s` under `Stop`: the node has stopped for good |
| `PeerRefused { event, peer_id, token_verified }` | an accepted peer was refused; the identity is the SHA-512 of the key of its handshake |
| `ListenFailed(text)` | the node could not listen on its address |
| `Served(request)` | a node that serves calls admitted a call or cast; answer it once with `request.result(value)`, `request.fail(why)` or `request.run()`; `request.peer_id` and `request.peer_type` say who called |
| `CallAnswered { tag, body }` | a call made with `node.call` was answered: the body of the result frame |
| `CallClosed { tag, why, removed }` | a call made with `node.call` ended with no result; `removed`: the callee was lost and dropped from its store |

The Silica node tells its application of a `key_rotated` answer only on a connection the node dialed. This extension
tells its application in both cases and says which (`dialed`), as the Python extension does. Which is intended is the
owner's to say.

## What the node does

It follows the ruled design, `development-plan/tempus-design.md`, with the change of roadmap D60
(`development-plan/semp-pqnoise.md` section 14.12), and where the design leaves a point open, the Silica node of
`src/tempus/`.

- The stores. Three, one for each peer type, with the design's rules for capacity, ages, the choice of the partner
  and of the entries sent, the merge, the eviction, and the putting back of sent entries.
- The join. One `sample` request for each store to a configured sentinel, dialed at its address and to its key; the
  node keeps the sentinel that answered in its sentinel store; with no sentinel answering it waits and tries again,
  the wait doubling up to its maximum. A join request that falls due while the node waits for its clock is made at
  once when the clock is read again.
- Its own shuffles. Each store has its own timer. At a tick every age rises, the oldest entry is the partner (it is
  dialed at the address and to the key of its descriptor), the node's own entry goes first at age 0 in the store of
  its own type, the reply is merged, and in a store that is not of the node's own type the partner that answered is
  put back at age 0. A partner that fails is dropped and the sent entries are put back. An empty store makes the node
  ask a sentinel again.
- Answers. A `shuffle` and a `sample` of an admitted peer are answered from the stores. A sentinel puts every peer that
  sends it a `sample` into its store of that peer's type, after the sample is taken. A `call` or a `cast` is served
  by a node made to serve calls (the section "Calls between tempus nodes"); any other node, every sentinel among them,
  closes with no reply and the audit line `permission_denied` with the `m:f/arity` text, for example
  `[tempus audit] permission_denied peer=c2ec717f78cf6594 m:f/2 a38` (ruling NQ-25; a line of node A in the node trial), or `protocol_error` with TRUST's
  words for a frame that is no well-formed request (`a is not an arity` and the like). Such a node applies no
  forbidden guard and keeps no score.
- Reading a frame. Every frame a node receives is walked before its kind is looked at, as the Silica node walks it
  (`bees_trust_frame@check` of `src/trust/bees_trust_frame.silica`, which `src/tempus/bees_tempus_frame.silica` runs
  on every body), with the same checks in the same order and the same reasons, as `structure_reason` of the Python
  extension copies it: one map at the top with at most 16 atom keys, none of TRUST's ten frame keys twice, every value
  a term TRUST carries (integers, floats, atoms, binaries, byte lists, proper lists, tuples, maps; anything else is
  `unsupported`, an improper list `bad_tag`), nested at most 6 deep, every atom one the node holds (else
  `unknown_atom`), and nothing after the term. A `call`, `cast` or `result` may be nested up to the ceiling 128 at
  the connection, and the node then walks a call or cast with its `term_depth_max` before anything is decoded (ruling
  NQ-28; `body_kind_at`). A frame that fails is refused with `not a request: REASON`. So a `call` or a `cast` whose
  args hold tuples or floats is a call or a cast. A tempus/2 frame that passes the walk is then read by its kind's
  decoder, in tempus/2's subset only: a `sample` whose `n` is a float passes the walk and is refused by the decoder as
  `bad_tag`, as the Python node refuses it. The two frames `tempus/1` had for a proof of possession name atoms no
  node holds any more, so both are `unknown_atom`.
- The session. A dialing node completes the handshake to the key of the peer it dials, with its own token as the
  payload of the first message. A listening node answers the first message and then reads the dialer's first sealed
  message before it treats the key of the handshake as the peer's and before it sends anything. The audit lines are
  the Silica node's: `pq_established` with the session's name, the prologue and the position; `pq_refused` when a
  handshake message or the first sealed message is not accepted; `pq_handshake_timeout` when the handshake, with the
  wait for the dialer's first sealed message, was not finished within the connection's bound. Each of the three has
  `peer=-`, because it is written before the handshake has proved who the peer is; so have `inflight_refused`,
  `clock_refused` and `clock_stopped`, as on the Silica node. Every later line of a connection names the proven peer:
  the first 16 hex digits of the SHA-512 of the key the handshake proved (an accepted connection: the dialer's
  static key; a dialed connection: the key that was dialed), never the id an advert or a frame states (owner's
  decision, 2026-12-22; the rule is in `../writing-a-tempus-node.md`, section 15). A connection that ends
  before its first sealed message leaves no line.
- Admission. Every check of the Silica node, in its order and with its reason texts: the advert's bounds, the binding
  of the advert's `pub` to the key of the handshake, the producer key identifier (answered with the one `key_rotated`
  frame, after which the node reads and drops what the peer still sends), the token's time, its subject, the whitelist
  rule in both directions, the identity hash, and the producer's ML-DSA-87 signature with the context string
  `tempus/2 token`. There is no challenge and no response. Where the request (a listening node) or the reply (a
  dialing node) is due, the peer's `key_rotated` frame is read and told to the application. Every entry of a received
  frame is verified before any is used.
- Limits. The frame ceiling, the entry counts, `inflight_max` (a connection beyond it is closed at once after its
  handshake), and one time bound for each connection.
- The clock. The node reads the machine's clock at its start and every `clock_read_ms`. `clock_back`,
  `clock_back_limit_s` and `clock_fail` decide what a reading that is earlier, or that fails, does, as design section
  10 says. While it waits for its clock the node closes every accepted connection with the audit event
  `clock_refused`; after it has stopped, with `clock_stopped`.
- The node's own token. A tick that finds it not valid stops the ticking and tells the application; the node goes on
  listening and answering, and ticks again when the application passes a new token.

What a node of this extension does not do:

- It is not a bridge. A node that serves no call keeps no score of peers; every node tells its application of every
  refusal of an accepted peer, with the peer's identity as the handshake proved it and whether the producer's
  signature had verified.
- The test-only `tick` and `clock` frames do not exist in it. It refuses both as it refuses any frame that names an
  atom a production node does not hold, with the words a Silica node uses: `not a request: unknown_atom`.
- A token passed with `replace_token` is not checked when it is passed, as the Silica node does not check it; a wrong
  one shows at the next tick. A producer key passed with `replace_producer_key` is not checked either: one that is
  not 2592 bytes verifies no token.
- It holds at most `inflight_max` accepted connections but has no bound of its own on sessions in all; the Silica
  node holds at most 80 (accepted and dialed together).
- The handshake's first message carries the dialer's token as its payload, as both other `tempus/2` implementations
  send it. A listening node of this extension does not look at that payload: admission rests on the advert alone, as
  on the Silica node.
- It does not do the hardening the paper Post Quantum Noise calls SEEC (mixing a long-term secret into the randomness
  of an encapsulation). That changes nothing on the wire; the randomness is OpenSSL's.

## Calls between tempus nodes

Serving. `TempusNode::build(config, identity, sources, options, lines, events)` with `NodeOptions { atoms, serving:
Some(Serving { limits, exports }) }` makes a tempus node that serves call and cast from tempus nodes, as the Silica
node started with `tempus_node_serve` (src/tempus/bees_tempus_serve.part) does:

- `limits` (`ServeLimits`) is the record a bridge's application passes (ruling NQ-29): score limit, table size, rate
  and its interval, requests in flight per peer and in total, call timeout. No defaults; a value above its ceiling,
  or a node whose role is not edge, refuses the start with the line `serve: boot refused: WHY` and the Silica words
  (`table_size is not 1 to 4096`, `the TEMPUS identity's type is not edge`, ...).
- `exports` is the table of functions (`Export`: module, function, arity, a check of the arguments, the function).
  A function not in it does not exist for any peer. `atoms` are the atoms the program holds beyond the 66 of a
  production node (its Silica twin lists them in its atoms file); the exports' names are held anyway.
- What a peer of each type may call is the configuration's spec (`edge_spec`; the other two are none on a tempus
  node), and `term_depth_max` is required when it is not none.
- The checks, in the order and with the audit events of the bridge's table actor, whose `bridge_` names are kept on a
  tempus node (ruling NQ-29): `bridge_refused`, `bridge_busy`, `bridge_inflight`, `bridge_rate`, `protocol_error`
  (TRUST's words), `forbidden_mfa`, `permission_denied`, `permission_denied ... is not in the program`, `protocol_error
  M:F/A: args refused WHY`, then `bridge_admitted`; the outcome `bridge_done`, `user_code_error` or `timeout`, and
  `bridge_score`, `bridge_forgot`, `bridge_table_full`. The connection's refusals of an admitted peer, and a call
  nested deeper than `term_depth_max`, raise its score too (ruling NQ-19).
- An admitted request is told to the application as `NodeEvent::Served(request)`; it answers once: `result(value)`,
  `fail(why)` or `run()` (the node runs the export's function in a worker thread). A cast is closed with no reply
  when its outcome is known; no error body is ever sent. Each `ServedRequest` also carries `peer_id`, the admitted
  caller's peer id (the SHA-512 of the key it proved in the handshake), and `peer_type`, the type its token states,
  so the application can tell callers apart.

Calling. `node.peers(PeerType::Edge, count)` samples the node's own tempus store; `pick_peer(&peers, draw)` chooses
one as the Silica client's `pick_peer` does; `node.call(PeerType::Edge, &callee, frame, tag)` dials it, at the address
and to the key of its descriptor, under the node's identity, and sends one TRUST call or cast frame
(`frames::call_frame`, `call_frame_terms`). The outcome is `CallAnswered` or `CallClosed`. A callee that could not be
dialed, failed the handshake or admission before the request was sent, or timed out is removed from the store (ruling
NQ-24); nothing is repeated. Only a tempus node calls, and never a sentinel. The node's lines are the Silica node's:
`call: to ID8 at ADDR dN`, `call: ID8 answered dN`, `call: ID8 closed, WHY dN`, `call: ID8 is removed from the STORE
store`, `call: not made: WHY`.

A call is dialed to the callee's key, so it reaches the callee or nobody. When another node listens at the callee's
address, the handshake fails: the call ends as `CallClosed { why: "connect_failed", removed: true }`, and the node at
that address learns nothing of the call (it writes `pq_refused`). A descriptor whose `id` is not the SHA-512 of its
`pub` is the one case left for the check made after admission and before the request: the holder of the key answers,
its id is not `callee.id`, and the node closes without sending, tells `CallClosed { why: "not the expected peer",
removed: true }` and writes `call: to ID8 at ADDR dN: not the expected peer (answered by ID8)`.

`client::dial` takes the key of the peer it means to reach, in the same way: `dial(addr, key, identity, verifier,
request, options)`. With another peer's key the outcome is `handshake_failed` at `handshake`; a key that is not 1568
bytes dials nothing (`unreachable` at `handshake`, `the peer's key is not 1568 bytes`).

Where this differs from the Silica node: the arguments reach the application decoded (`Vec<Term>`), and the check of
their types is the export's own function, whose words stand for the language's rejection atoms; a result value
outside TRUST's subset (or nested deeper than the ceiling of 128) cannot be written and counts as a failure of the
function; the function's panic ends only its worker, and the request then ends by its call timeout.

## Threads, and who owns the node's state

The extension uses threads and channels of the standard library. There is no async runtime.

- One thread, the node's thread, owns everything that changes: the three stores, the clock state, the token, the
  producer key, the counts and the join. Everything else reaches it by sending a message over one channel: a timer
  that fell due, an accepted connection, the outcome of a dialed connection, the request of an admitted peer, a call
  of the application. Nothing else reads or writes that state, so there is no lock around it.
- Each connection, dialed or accepted, runs on a thread of its own. When the connection begins it is given a copy of
  the values it needs (the node's advert, token, producer key and key identifier, the node's time, and its deadline).
  An admitted peer's request is sent to the node's thread with a channel for the answer.
- One thread accepts connections and passes each to the node's thread, which counts it before its handshake begins.
- One thread runs the timers of a node that is not a test node.
- What all threads may read (the configuration, the identity key, the whitelist) does not change after the node was
  made. The lines the node writes pass one lock, so that two lines cannot mix.

## Cryptography: which library, and how much unsafe code

Rust's standard library has no cryptography, and no crate may be fetched for this work, so the extension calls the
OpenSSL installed on the machine as a C library, as it did for `tempus/1`. It needs ML-KEM-1024 (key generation,
encapsulation, decapsulation), ML-DSA-87 verification with a context string, SHA-512, HMAC with SHA-512, AES-256-GCM
and random bytes, and takes all of them from libcrypto. libssl is no longer linked. OpenSSL has ML-KEM and ML-DSA from
release 3.5; the extension was built and run with 4.1.0 only.

- There is no C code. `lib/tempus/src/ffi.rs` declares 32 OpenSSL functions in one `extern "C"` block, and
  `lib/tempus/build.rs` tells the linker where the library is. The build script looks in `OPENSSL_PREFIX` and then in
  the two Homebrew directories that `native/macos/platform.mk` names (`PLATFORM_OPENSSL_DIRS`); the Makefile passes
  `OPENSSL_PREFIX` from that file.
- The algorithms are reached by name, as OpenSSL's providers offer them: `EVP_PKEY_Q_keygen` and
  `EVP_PKEY_new_raw_public_key_ex` with `ML-KEM-1024` or `ML-DSA-87`, `EVP_PKEY_encapsulate` and
  `EVP_PKEY_decapsulate`, `EVP_DigestVerifyInit_ex` with the `context-string` parameter and `EVP_DigestVerify`, the
  one-call `HMAC`, and `EVP_aes_256_gcm` with the `EVP_Encrypt` and `EVP_Decrypt` functions. A key file is read with
  `d2i_AutoPrivateKey` and written with `i2d_PrivateKey`.
- Rust calls a function of another language inside a block marked `unsafe`, which says that the compiler cannot check
  it. All of the library's unsafe code is in one file: 24 blocks in `crypto.rs`. Each block is one OpenSSL call, or
  one short run of calls, with a comment that says why it is sound. Each OpenSSL object is owned by a Rust value that
  frees it when it is dropped (a key, an operation context, a cipher context). There are four `unsafe impl` lines,
  which say that `KemKey` and `DsaPublicKey` may be used from several threads; both are only read after they are
  made, and each operation has a context of its own.
- The session (`pqnoise.rs`) and everything above it hold no unsafe code. The sealed messages are AES-256-GCM with no
  associated data and the nonce of Noise: 4 zero bytes and the direction's 64-bit counter, most significant byte
  first.
- The library declares no function of the operating system. The driver `tempus-client` declares one, the C library's
  `signal`, so that `gossip` ends on SIGINT and SIGTERM and still prints its last lines; the call is its one unsafe
  block. The standard library has no way to catch a signal. The TCP connection is `std::net::TcpStream` in blocking
  mode; the one deadline of a connection is kept by setting the stream's read and write timeouts to what is left of
  it before each read and write. The cached `libc` crate is not used.
- The test-only crate declares eight more OpenSSL functions of its own, for what the library must not hold: an
  ML-DSA-87 private key from a seed and its signature with a context string (token making).

## What you need

- A Rust toolchain: `cargo` and `rustc`. The extension was built with Rust 1.92.0 for `aarch64-apple-darwin`. The
  Makefile finds `cargo` on the `PATH` or under `~/.cargo/bin`.
- An installed OpenSSL with ML-KEM-1024 and ML-DSA-87: release 3.5 or later. The extension was built and run with the
  OpenSSL 4.1.0 that Homebrew installs (`brew install openssl@4`), which is the one the BEES Makefiles use. No other
  release was tried.
- For the tests and trials only: Python 3 (the model check, the trial tools), and for the trials the Python
  `cryptography` package, 50.0.2 or later, because the Python test support is the other side of several steps.

Nothing is downloaded. The workspace has no dependency outside itself, and every `cargo` command of the Makefile is
run with `--offline`. An application that uses the extension adds `tempus = { path = ".../lib/tempus" }` to its own
`Cargo.toml` and sets `OPENSSL_PREFIX` when OpenSSL is not in one of the two Homebrew directories.

## How to build it, and how to run the client

From this directory:

- `make build` builds the library and every program into `target/debug/`.
- `make test` builds and then runs the unit tests (`cargo test --offline -p tempus-tests`), the comparison of the
  stores with the Python models and the recorded outputs (`test/model_check.py`), and the check of the dependencies
  (`test/layering_check.py`). They need the recorded outputs of the trials `trials/t2_tempus_frames`,
  `trials/t0_tempus_clock`, `trials/t4_tempus_admission`, `trials/c4_tempus_boot`, `trials/t0_tempus_view` and
  `trials/t1_tempus_store`, and Python 3. Some of the tests open connections on 127.0.0.1, on ports the system
  assigns.
- `make clean` removes what cargo built.

`target/debug/tempus-client new-key FILE` makes an identity key, writes it to `FILE` (which must not exist yet; on
Unix only its owner can read it) and prints the public key as hex digits and the peer id. The producer needs the
public key to issue a token for it.

The client's command line looks like this. `node.pub` holds the public key of the node dialed and `producer.pub` the
producer's public key, each as hex digits; `key.pem` is the client's identity key and `token.hex` its token as hex
digits.

```
target/debug/tempus-client dial 127.0.0.1:25600 --peer-key node.pub \
    --key key.pem --addr 127.0.0.1:25603 --token token.hex \
    --producer-pub producer.pub --kid k1 --system-clock --skew 10 --timeout 5 --shuffle-length 3 \
    sample tempus_edge 3
```

It prints one line that says what happened, for example
`reply sample_reply entries=[3:0636bae2d759df3f] store=tempus_edge peer=82e6b09680bd7111 typ=tempus_edge` (step X1.1
of the client trial: an entry at age 3 and the peer that answered, each written as the first 8 bytes of its peer id).
The line has the same form as the lines of the Python test support's command line.

- The requests are `sample STORE N`, `shuffle STORE` (the client's own entry at age 0), `call MODULE FUNCTION
  [INTEGER...]`, `cast MODULE FUNCTION [INTEGER...]` and `raw HEX` (any body, given as bytes).
- `listen HOST:PORT` with the same options (and no `--peer-key`) accepts connections until its standard input ends.
  It answers a sample or a shuffle with the entries given by `--entry STORE=AGE:FILE` (`FILE` holds a peer's advert
  body as hex digits) and `--test-entry`, and anything else with a close.
- The time for token checks is either `--now SECONDS` or `--system-clock`. One of the two must be given.
- `--whitelist-key FILE`, which may be given more than once, turns on the whitelist rule: a peer whose token says
  `tempus_bridge` or `tempus_sentinel` must hold one of the listed keys.
- The skew, the time bound and the shuffle length must always be given. TEMPUS has no default for any of them.
- For tests only: `--seed FIRST` in place of `--key` takes the identity key from the fixed seed FIRST, FIRST+1, ...
  (64 bytes), and `--test-token TYP:NBF:EXP` in place of `--token` signs a token with the test producer key, whose
  seed is written in this repository. `test-key FIRST` prints such an identity's public key and `test-token` such a
  token. A token made this way is other bytes on every run: ML-DSA signs with fresh randomness.

## The driver's `gossip` command

`target/debug/tempus-client gossip OPTIONS` makes the program a member of a TEMPUS network. It takes the options and
prints the output that the Python driver's `gossip` command has (`../python/driver/tempus_peer.py`). It is a thin
command over the library's node (`TempusNode`): it builds a `TempusConfig` and a `NodeIdentity` from its options,
starts the node, and prints. There is no second gossip implementation behind it. It uses nothing of the test-only
crate.

- The options are `--key` (the identity key, an unencrypted PKCS#8 PEM file), `--token` (a file holding the token as
  hexadecimal digits), `--addr` (the address the node advertises and listens on), `--producer-pub` (a file holding
  the producer's key as hexadecimal digits) and `--kid`, `--skew SECONDS`, `--timeout-ms`, `--store-edge`,
  `--store-bridge` and `--store-sentinel` (each `CAPACITY:SHUFFLE_LENGTH:TICK_MS`), `--join-retry-ms FIRST:MAX`,
  `--sentinel HOST:PORT=KEYFILE` (any number; none for a first sentinel; the file holds the sentinel's public key as
  hexadecimal digits), `--whitelist-key FILE` (any number), and optionally `--now SECONDS` and `--run-ms MS`.
- The role is the type the token carries. The skew is `--skew` times 1000 milliseconds. The whitelist is the keys of
  the sentinels named and then the `--whitelist-key` files.
- `--now SECONDS` gives the node one fixed reading as its clock, through `TempusNode::with_sources`, which the node
  accepts only on a loopback listen address. Without it the node reads the machine's clock.
- It prints the node's own lines and its audit lines as the node writes them, `learned STORE ID16 HOST:PORT` the first
  time a peer appears in a view the node reports, and a line `told: ...` for what the application is told. It runs
  until SIGINT or SIGTERM, or for `--run-ms`, and then prints `known STORE: ID16 ...` for each store, every peer it ever
  learned of, sorted.

A node requires values the command line does not carry. The command states them itself, as the constants `GOSSIP_*`
in `driver/tempus-client/src/main.rs`: at most 16 accepted connections at once (`inflight_max`), a clock that steps
back is followed (`clock_back` follow, so no `clock_back_limit_s`), a reading that fails after a good one leaves the
node going on with its last reading (`clock_fail` continue), and the clock is read every 1000 ms (`clock_read_ms`).
These are the driver's choices for the gossip example, the same as the Python driver makes. They are not defaults of
the library, which has none, and they are not recommendations: an application decides each of them for its own
network.

The gossip example in `../gossip` and its trial, `trials/c7_tempus_gossip`, run this command since 2026-12-22, after
this conversion: the network `rust` (four instances of this driver) and the networks `mixed` and `trio` (one instance
of this driver with instances of the other drivers). The check of each is recorded for macOS on Apple Silicon only.
Before that the command was run by hand once, on 2026-12-22
on one Mac: one Python sentinel, three instances of this command and one Python tempus node on 127.0.0.1 for nine
seconds, with keys from fixed seeds and tokens valid by the machine's clock. Every tempus node ended knowing the three
others and the sentinel, and the sentinel the four tempus nodes; each instance merged 11 or 12 shuffles it started.
That hand run is not a trial and nothing of it is recorded.

## What the client half does

- Frames. It writes and reads the advert, `key_rotated`, shuffle, shuffle reply, sample, sample reply and `done`,
  with the bytes the Silica library and the Python extension write, and TRUST's call, cast and result frames. It
  checks every bound on every field, unknown, missing and repeated keys, the nesting depth and the frame ceiling. An
  advert's `ver` is 2.
- The session. `dial` completes the handshake to the key it is given, with the client's token as the payload of the
  first message. The `Listener` answers a handshake from any ML-KEM-1024 key and reads the dialer's first sealed
  message before it treats that key as the peer's and before it sends anything. A frame longer than 65519 bytes is
  cut into several sealed messages and put together again.
- Admission in both directions, in the node's order: the binding of the advert's `pub` to the key of the handshake
  first, the token's structure, the key identifier (it sends the one `key_rotated` frame and then reads and drops
  what the peer still sends until the peer closes or the connection's bound passes), the time window, the subject,
  the whitelist rule when a list is given, the identity hash, and the producer's signature. A dialer reads the peer's
  `key_rotated` frame where the reply was due, and a listener where the request was due.
- A reply is checked against its request before it is reported: a sample is answered by a sample reply for the same
  store with at most the entries asked for, a shuffle by a shuffle reply for the same store, a call by a result with
  the call's request identifier. Every entry of a reply is verified, and one entry that does not verify refuses the
  whole reply. A listening client does the same to the entries of a shuffle it receives.
- Dialing and listening, each connection with one time bound, and a close that lets the last frame arrive.

The whitelist rule in the client half is applied only when the application gives a list of peer ids, and then in both
directions: a peer whose token says `tempus_bridge` or `tempus_sentinel` must have a listed peer id, and a peer that
has a listed peer id must have such a token. An empty list accepts no bridge and no sentinel.

A dialer sends its request before it can know whether the node admitted it: the node sends its advert as soon as the
dialer's first sealed message has opened, and a node that then refuses the dialer closes. So a refusal by the node
shows as `closed` where the reply was due, not where the advert was due.

## How it was tested

Unit level, run by `make test` (45 tests, all passing on 2026-12-22):

- The codec. Every frame and token of the trial `trials/t2_tempus_frames`, built here from the same inputs, must be
  the same bytes, and every recorded frame, good or bad, must get the verdict the Silica library gave it; the two
  frames `tempus/1` had for a proof of possession are refused. Integers and TRUST's frames must be the bytes the
  Python extension writes. The node's list of wire atoms must be the union of `src/tempus/bees_tempus.atoms` and
  `src/trust/bees_trust.atoms`. The node's walk gives literal frames the reasons the Python extension's
  `structure_reason` gives them.
- Cryptography (`tests/admission.rs`). SHA-512, HMAC-SHA-512 and AES-256-GCM against published vectors (FIPS 180-4,
  RFC 4231 test case 2, test cases 13 and 14 of the GCM specification); a sealed message with any bit, the nonce, the
  associated data or the key changed does not open. ML-KEM-1024: a key from a seed is the same key every time, an
  encapsulation decapsulates to the same secret, a new key written as a key file and read back is the same key.
  ML-DSA-87: a token signed with the context string `tempus/2 token` verifies with that context and with no other,
  not under another key, and not with one bit changed.
- Admission. All 18 cases of the recorded output of `trials/t4_tempus_admission` are judged with the same verdict
  text, the order of the checks, the binding, and the whitelist rule's four cases.
- The session and the client half (`tests/session.rs`), over connections on 127.0.0.1: the session in both
  positions with 200000 bytes in one direction; the handshake's refusals (another key, another prologue, bytes that
  are no handshake message, a first sealed message that does not open, silence, a short key, a message 2 cut short);
  `dial` against the `Listener` for every request kind, a frame of twelve entries (longer than one sealed message)
  both ways, each refusal cause, `key_rotated` in both directions, the binding, the whitelist rule, a reply that is
  not the reply of its request, silence, and an address nobody listens on.
- The clock. Every case line of the recorded output of `trials/t0_tempus_clock` is computed with `clock_back` and
  `clock_turn` and must be the same text.
- The configuration. The cases of `tools/test_bees_tempus_conf.py` that concern values (the others concern the syntax
  of a file, which this extension does not read), every bound of design section 11 on both sides, the key lengths,
  and the boot refusals of an identity, each with the line the node writes; the texts that are the Silica node's own
  are those `trials/c4_tempus_boot` recorded.
- The stores. `test/model_check.py` runs the tools' own tests of the view and of the store
  (`tools/test_bees_tempus_view.py`, `tools/test_bees_tempus_store.py`) with the Rust rules in the place of the two
  Python models, so every line of the recorded outputs of `trials/t0_tempus_view` and `trials/t1_tempus_store` is
  computed by the Rust code. It also runs generated calls of every view function and generated runs of store events
  through the Rust rules and through the two models, and every answer must be equal.
- A node in the test process, with a clock, timers and draws the test sets, dialed by the extension's own client.
- Calls (`tests/calls.rs`), with nodes in the test process: the nesting limit of call, cast and result frames;
  TRUST's request check word by word; the forbidden guard, the specs and the bounds; the configuration's refusals of
  T9; a node that serves no call (`permission_denied`, no score); a node that serves calls (a call and a cast
  answered, each refusal of the table with its score line, the depth 12 and 13 of `term_depth_max` 12, a failure,
  the call timeout); one tempus node calling another (answered, a cast, a dead callee removed, calls not made); a
  dial that reaches the holder of a key or nobody; a call dialed to another node's address.

Three trials run the extension with real BEES nodes (Silica programs built with PQC_encrypt) on 127.0.0.1. Each has a
walk script that holds the steps and checks each one, and recorded outputs for a Mac with Apple Silicon. A Silica
node's identity is new in every run, so its peer id is written `<name>` in the outputs.

- `trials/c14_tempus_rust` is the client trial. Node N is a Silica test node whose clock is fixed; it joins through
  the Rust client listening as its sentinel, and the client then samples it, shuffles with it, is dialed by it for a
  shuffle, and sees it refuse an expired token, a token that is not valid yet, a token another key signed, a sample
  above the shuffle length, an entry of the wrong store, and a call and a cast. It reads the node's `key_rotated`
  frame, it refuses the node itself when its own clock is past the node's token and when it holds another producer
  key identifier, and it reaches nobody when it dials the node's address with another peer's key. Node P is a Silica
  node that reads the system clock, as the Rust client does there. Against the Python test support, with no node,
  each side dials the other: the two make the same key from the same seed, the Python side checks that the Rust
  client's requests are the bytes it would write itself, a frame longer than one sealed message crosses in each
  direction, and the Python side then misbehaves on purpose so that the Rust client's own refusals are seen,
  those of the handshake among them.
- `trials/c15_tempus_node_rust` is the node trial: a mixed network of Silica nodes and Rust nodes. A Rust tempus node
  joins through a Silica sentinel and a Silica tempus node joins through a Rust sentinel; each side starts shuffles
  that the other answers, and each side's entries appear in the other's views. One peer that misbehaves on purpose
  (the Python test support) does the same 49 things to a Silica node and to a Rust node, one after the other, and the
  two nodes must write the same audit lines, word for word: the token, the advert and its binding, the whitelist
  rule, the session's refusals, the bounds of a request, closes and silence, and the bound on accepted connections.
  The clock choices are shown on Rust nodes whose clock the trial sets. One Rust node is `tempus-node-example`, which
  is no test program: it reads the machine's clock and runs its own timers, beside a Silica node built without the
  test unit. After the node steps, the Rust client's command line is run against two Silica nodes for the rows of the
  behaviour list that the client trial does not show.
- `trials/c17_tempus_bridge_rust` is the bridge trial: the Rust client against two real bridges and a TRUST node.
  `trials/c17_tempus_bridge_rust/COVERAGE.md` lists every row of the behaviour list of design section 16.2 with the
  trial and step that shows it for the Rust client, or the reason no trial does.

Run one from the BEES root directory with `make -C trials/c15_tempus_node_rust integrate`. Each run compiles the
trial's Silica nodes again, which takes several minutes.

What was run on 2026-12-22, on one Mac with Apple Silicon, with three other builds running on the same machine:

- `make test` in this directory: 45 unit tests passed; the model check compared 6885 generated answers with the
  Python models with none differing, and ran 12 of the tools' view and store tests over the Rust rules with none
  failing; the layering check passed.
- `trials/c14_tempus_rust`: its outputs were recorded (`make record-golden`) and then `make integrate` was run three
  times; each time the three outputs (`dangerous_n`, `dangerous_p`, `rust`) were the recorded ones.
- `trials/c15_tempus_node_rust`: recorded, then `make integrate` twice; each time the nine outputs were the recorded
  ones.
- `trials/c17_tempus_bridge_rust`: recorded, then `make integrate` twice; each time the four outputs were the
  recorded ones.

No step of any of these runs failed and had to be run again.

## What the tests do not show

- No trial runs a Rust node that serves calls or makes them; `tests/calls.rs` runs both between Rust nodes in one
  process, and `trials/c20_tempus_calls` drives Silica nodes only. So a call between a Rust node and a Silica node
  was never made. The rate bound and the table's eviction are read from the code only.
- No trial shows a node of this extension joining through a sentinel of this extension. A unit test does it between
  nodes in one process, and the hand run of the `gossip` command did it between processes, for nine seconds.
- More than one sentinel configured, and the doubling of the join's wait, are read from the code only.
- A failing random source is shown for a tick (it is skipped) and not for a request.
- The node was not run for long, under load, or with many peers, and its memory use was not measured. The cost of
  the handshake (three ML-KEM-1024 operations on each side) and of a token check (one ML-DSA-87 verification for the
  peer and one for each entry of a frame) was not measured.
- Nothing was run on any machine but one Mac with Apple Silicon. There is no Rust toolchain on the Linux machines the
  other trials also run on, so the three trials are declared for the Mac only (the file `platforms` in each) and have
  Mac recorded outputs only. On a machine without `cargo`, OpenSSL or the Python package each trial fails and says
  what is missing.
- Only OpenSSL 4.1.0 was used. That OpenSSL 3.5 has the same calls is read from its documentation, not tried.
- The session was run against the Python extension's and the BEES node's (PQC_encrypt), in both positions. It was
  not checked against the published test vectors of any other implementation: there are none for this pattern that
  this work knows of.
- What a BEES node does with a first handshake message whose payload is empty or is not the dialer's token was not
  tried: the client always sends its token there.
- A session's counter reaching its end (2^64 - 1 sealed messages in one direction) is refused in the code and not
  tested; a connection carries a handful of messages.
- The reader of TRUST's frames understands TRUST's subset (the Trust profile of `src/etf.rs`), as a Silica bridge
  does: no integer of more than 255 bytes, bit string, improper list, pid, reference, port or fun. The Term and Trust
  profiles are checked by `tests/term_profile.rs` against bytes as `term_to_binary/1` writes them; no trial sends
  this extension a TRUST frame with a tuple, a float or a byte list, and it was not run against a bridge that answers
  with one.
- In tempus/2 frames and the token integers are kept in 64 signed bits. In TRUST's frames an integer may have up to
  255 bytes of magnitude.
- The reason text of a failed handshake says which of the two ends noticed first, so the trials leave it out of
  their recorded outputs.

## What a bridge would need

A bridge is not built. It would need, in Rust:

- a TRUST implementation: TRUST's PQNoise sessions with pinned keys, its whitelist with permission specifications,
  its reconnect token, its suspicion and quarantine rules, and its request frames (the term reader for them, the
  Trust profile of `src/etf.rs`, is here; nothing checks the terms against the types of a manifest);
- two identities in one program: a TRUST identity and a separate TEMPUS identity;
- the onward TRUST call of a served request (`tempus_bridge_onward`), and a whitelisted peer's own permission spec.

Serving `call` and `cast` itself (the table of functions, the guard, the specs, the per-peer table with its bounds,
the call timeout) is built for a tempus node (the section "Calls between tempus nodes").

## What stands between this extension and production use

- Review. No person has reviewed the Rust code. In particular the session in `pqnoise.rs` (a handshake written from
  two documents by the author of this extension, shown to interoperate and not otherwise examined), the 24 unsafe
  blocks that call OpenSSL, the driver's one unsafe block that calls `signal`, the two types marked as usable from
  several threads, the threads (one for each connection, with no bound on their number beyond `inflight_max` for
  accepted connections), and every error path want a reviewer.
- The identity key. It is a file the application keeps, not encrypted, and inside the program an OpenSSL key object.
  Protecting the file is the application's work; the Silica node keeps its key in PQC_encrypt's key store, and this
  extension has nothing like it. The handshake's secrets and the session keys are ordinary Rust vectors: they are not
  wiped from memory when they are dropped.
- A bridge. An application that must reach a TRUST network needs a bridge, and this extension cannot be one.
- The producer. The extension verifies tokens and carries its own; getting a token and refreshing it at half its
  lifetime are the application's work.
- Operation. There is no measurement of memory or time, no soak run, no run with churn, and no run with a real
  difference between clocks.
- Platforms. It was built for macOS on Apple Silicon with Homebrew's OpenSSL 4.1.0 only. The declarations in `ffi.rs`
  were written against the headers of that version.
- Stability. Nothing in the interface is promised to stay the same.
