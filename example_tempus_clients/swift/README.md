# The Swift TEMPUS extension

This document describes `tempus/2` since 2026-12-22 (roadmap D60); the record of the change from `tempus/1` is
[development-plan/semp-pqnoise.md](../../development-plan/semp-pqnoise.md), section 14.12, and the facts of the
cryptography are in [contract/cryptography.md](../../contract/cryptography.md).

This directory holds the Swift extension for TEMPUS: Swift code that an application written in Swift uses to be a
TEMPUS client or a node running TEMPUS. TEMPUS is the gossip membership mode of BEES: nodes find each other by
exchanging small signed records over mutually authenticated, encrypted connections. The protocol is named `tempus/2`.
A `tempus/2` connection is a PQNoise session: a Noise handshake whose key exchange is the post-quantum mechanism
ML-KEM-1024 and nothing else, by the pattern named pqIK. Its full name is `Noise_pqIK_MLKEM1024_AESGCM_SHA512`, with
the prologue `tempus/2`. There is no TLS and no certificate in it.

A node is a program that is a member of a TEMPUS network: it listens, keeps three lists of other members (its
stores), and exchanges parts of them with other members. A client is a peer that connects to a node, makes one
request and reads the answer.

The extension is a usable example, to be used with care. An application may build on it as it is. Care means knowing
what the code was and was not tested and reviewed for, and what an application has to supply or decide itself; the
section "Using this extension with care" at the end lists both. In short: no person has reviewed the code, it was run
on one Mac only, and the keys and tokens it is run with in this repository are test fixtures made from fixed seeds
that anyone can reproduce, so an application brings its own.

The extension has two parts, and an application chooses by what it depends on:

- `TempusClient` is the wire and the client: the frame codec, the session, admission in both directions, `dial` and
  a `Listener`. An application that only makes requests of nodes depends on this target alone. The document
  [What do I need to do to write a TEMPUS client?](../writing-a-tempus-client.md) says what such a client has to do.
- `TempusNode` is the node, built on `TempusClient`: the stores, the join, the shuffles, admission as a node judges
  it, the limits, the clock rules, the configuration. An application that is a node depends on this target. It is the
  one implementation of gossip membership in this extension. The document
  [What do I need to do to write a TEMPUS node?](../writing-a-tempus-node.md) says what a node does.

Neither target holds test material. Fixed test keys, the making of test tokens, peers that misbehave on purpose, and
a clock, timers and draws that a test sets by hand are in a third target, `TempusClientTesting`, which only the
driver's command line, the test programs and the trial program link. An application never depends on it, and
`make test` checks that neither library does (`test/layering_check.py`).

The extension cannot be a bridge. A bridge is a node that is a member of both a TEMPUS network and a TRUST network
(TRUST is the other mode of BEES, for long-lived nodes that know each other in advance), and there is no TRUST
implementation in Swift. A configuration whose role is `bridge` is refused at the start. A node of this extension can
be a tempus node (peer type `tempus_edge`, role `.edge`: an ordinary member) or a sentinel (a node whose address and
public key are known in advance, which new nodes contact first). It holds a bridge store like every node, and its
application can ask it for bridges and call one. Since the owner's rulings of 2026-11-30 (OQ-26, NQ-24 to NQ-29;
design sections 7, 9 and 17.8, milestone T9) a tempus node may also serve `call` and `cast` from other tempus nodes,
with the bridge's own table and checks, and call another tempus node or a bridge it took from its stores. A node of
this extension does both (below, "Calls between tempus nodes"). These calls were run between nodes of this extension
only, in its unit tests; they were not run against a Silica node.

## Three things `tempus/2` asks of an application

- A connection is dialed to a key. The handshake cannot begin without the public key of the peer dialed, and it
  completes only with the holder of that key. So an address alone reaches nobody. The key of a sentinel comes from the
  application's configuration. The key of every other peer is in its descriptor, the record that gossip carries, as
  the field `pub`.
- A peer's identity is an ML-KEM-1024 key pair. Its public key is 1568 bytes, and its peer id is the SHA-512 of the
  public key, 64 bytes. The extension reads the private key from one file (PEM, PKCS#8, not encrypted) and keeps it
  as an object of the cryptographic library, never as bytes. There is no certificate file.
- There is no separate proof of possession. A peer that completed the handshake and sealed a message holds the key
  the handshake carried, and the admission check called the channel binding requires the `pub` of the peer's advert
  to be that key.

The sizes follow from the two algorithms. A descriptor holds the 1568-byte key and a token of 4628 to 6675 bytes. A
frame may hold up to 64 descriptors and may be up to 1048576 bytes.

## What is in this directory

The directory follows one layout: libraries in `lib/`, applications over them in `driver/`, test-only code in
`testing/`, and tests in `test/`.

- `Package.swift` describes a Swift package with no remote dependency.
- `lib/TempusClient/` is the wire and client part of the extension: the client library.
  - `ETF.swift` writes and reads the Erlang external term format in three profiles: `.tempus`, the subset the
    `tempus/2` frames and the token use; `.term`, every term BEES's Silica codec carries (tuples, floats, integers of
    any size, byte lists, improper lists, bit strings, maps with keys of any type, and pids, references, ports and
    funs carried as their own bytes); and `.trust`, TRUST's subset, what a Silica bridge accepts
    (`src/trust/bees_trust_frame.silica`). TRUST's call, cast and result frames use `.trust`.
  - `Frames.swift` writes and reads the frames and reads the token's structure, and checks every bound on their
    fields.
  - `Crypto.swift` holds the cryptography, all of it through OpenSSL: an identity key (ML-KEM-1024: made new, read
    from a key file, written as one), encapsulation and decapsulation, the verification of an ML-DSA-87 signature
    with a context string, SHA-512, HMAC with SHA-512 and AES-256-GCM.
  - `PQNoise.swift` holds the session: the pqIK handshake in both positions (`initiate`, `respond`) and the `Session`
    that seals and opens the messages after it. It was written from the Noise Protocol Framework, revision 34, and
    the paper Post Quantum Noise (ACM CCS 2022), beside the Python extension's `lib/bees_tempus_pqnoise.py`, which it
    follows step for step, and from nothing of BEES's Silica sources.
  - `Admission.swift` holds an identity, the verifier that checks another peer, and the outcome of a connection.
  - `Connection.swift` holds one connection: TCP, the session, frames, the order of a connection, the check that a
    reply is the reply of its request, and `dial`.
  - `Listener.swift` holds the listening position: a node dials the client, and the client answers one request.
- `lib/TempusNode/` is the node part of the extension: the node library.
  - `View.swift` holds the view rules and one store's steps, as pure functions and a value type.
  - `Clock.swift` holds the decision about one reading of the clock, as a pure function, and the reading of the
    machine's clock.
  - `Config.swift` holds the configuration value, its bounds and its refusal texts, and the node's identity value.
  - `Admission.swift` holds admission as a node judges it, with the node's reason texts, and the walk every frame
    goes through before its kind is looked at (the Silica node's structure check).
  - `Sources.swift` holds the three things a node takes from the machine: the clock, timers and random numbers.
  - `Node.swift` holds the node: the join, the ticks, the shuffles, the calls it makes and serves, what the
    application is told.
  - `Serve.swift` holds what a node that serves calls is given (the exported functions, the bounds, the permission
    spec) and its per-peer table, with the order of checks and the audit lines of the bridge's table actor.
  - `NodeConnection.swift` holds one connection of a node, dialed or accepted, and its audit lines.
- `lib/COpenSSL/` is a module map that names the headers and the library (libcrypto) of the OpenSSL installed on the
  machine. It contains declarations only. There is no C code in this directory.
- `driver/tempus-client/` is the driver application: a command line over the two libraries. The trials drive the
  client through its `dial` and `listen` commands, and its `gossip` command runs a node. It links the test support,
  because it can take a key from a seed and make a test token (`--seed`, `test-token`, `--test-token`,
  `--test-entry`); an application does not.
- `driver/tempus-node-example/` is a complete application that is a node. It links `TempusNode` and nothing of the
  test support.
- `testing/TempusClientTesting/` is for tests only, and is a module of its own so that the libraries hold nothing of
  it: `Fixtures.swift` makes identity keys, a producer key, test tokens and test identities from fixed seeds (the
  seeds and keys of the Python test support, so the same number is the same peer in both languages);
  `Hostile.swift` holds a dialer and a one-connection listener that misbehave on purpose (another prologue, bytes
  that are no handshake message, another peer's advert, a close or silence where a frame is due) and a TCP relay
  that changes one bit of the first sealed message on its way; `ManualSources.swift` holds a clock, timers and draws
  that a test sets by hand.
- `testing/tempus-node-trial/` is the program the trial `trials/c8_tempus_node_swift` runs as a node whose clock,
  timers and draws the trial sets. It is for that trial only.
- `test/tempus-client-tests/` and `test/tempus-node-tests/` are the unit tests, as plain programs.
- `test/model_check.py` compares the store rules of `lib/TempusNode/View.swift` with the two Python models of the BEES
  tools.
- `test/layering_check.py` checks that neither library and not the application example depends on
  `TempusClientTesting`.
- `Makefile` builds the package, runs the unit tests and the two checks, and has the target for the gossip example.

## What you need

- Apple's Command Line Tools, which provide `swiftc` and the Swift Package Manager. Xcode is not needed. The extension
  was built with Swift 6.4.2 on macOS 27.2.1 on Apple Silicon. `Package.swift` names macOS 26.0 as the least system;
  it was not built on one.
- An installed OpenSSL that has ML-KEM-1024 and ML-DSA-87. The OpenSSL project added both in release 3.5. The
  extension was built and run with OpenSSL 4.1.0 as Homebrew installs it (`brew install openssl@4`) and with no
  other release. The Makefile looks for it where the BEES Makefiles do (`native/macos/platform.mk`), or takes the
  directory from `OPENSSL_PREFIX`.

An application that uses the extension needs the same two things, and adds the package to its own build with the
place of OpenSSL's headers and libraries, as the Makefile here does. Nothing is downloaded. The package has no
dependency that the package manager would fetch.

The unit tests and the trials also need Python 3 (the comparison of the stores with the Python models, the trials'
own peers and their tokens); the trials' peers need the `cryptography` package, 50.0.2 or later. An application
needs neither.

## Which library the extension uses, and why

The extension uses Foundation, the system's POSIX calls for the TCP connection, and OpenSSL's libcrypto for all of
the cryptography: ML-KEM-1024, the verification of ML-DSA-87 signatures, SHA-512, HMAC and AES-256-GCM, and the
reading and writing of a key file. It uses nothing of OpenSSL's TLS: the module map links `crypto` only.

OpenSSL is the library the `tempus/1` form of this extension already depended on, and the conversion to `tempus/2`
stayed on it. Apple's CryptoKit was not used, and nothing here was tested with it.

The key derivation of the session is Noise's HKDF, written here over HMAC with SHA-512 (`PQNoise.swift`), and the
cipher is AES-256-GCM with a nonce of 4 zero bytes and the 64-bit counter.

Three things about calling OpenSSL from Swift that the code depends on:

- Functions with a variable number of arguments are not visible in Swift (`EVP_PKEY_Q_keygen` is one). The code
  calls `EVP_PKEY_CTX_new_from_name`, `EVP_PKEY_keygen_init` and `EVP_PKEY_generate` instead.
- An `OSSL_PARAM` keeps a pointer to its name. A Swift string literal passed as that name lives only for the one
  call, so the parameter is built and used inside `withCString`. (The first form of the code did not do this, and a
  key could not be made from a seed.)
- Macros that are not plain constants are not visible in Swift. The test support writes the value of
  `EVP_PKEY_KEYPAIR` as the number 0x87, with a comment.

## How to build it, and how to test it

From this directory:

- `make build` builds both parts of the extension and every program into `.build/debug/`.
- `make test` builds and then runs the unit tests of the client part (`tempus-client-tests`), the unit tests of the
  node part (`tempus-node-tests`), the comparison of the node's stores with the Python models
  (`test/model_check.py`) and the check that no library depends on the test support (`test/layering_check.py`).
  They need the recorded outputs of the trials `trials/t2_tempus_frames`, `trials/t0_tempus_clock` and
  `trials/t4_tempus_admission`, and Python 3.
- `make gossip` builds and then asks the gossip example's runner for a network of four instances of the driver
  (below, "Running a node from the command line, and the gossip example").
- `make clean` removes `.build/`.

The Makefile calls `swift build --disable-sandbox` with the place of OpenSSL's headers and libraries. The package
manager's own sandbox cannot start inside another sandbox, and this package has no plugin and no dependency for it to
guard.

## A client: `dial` and `Listener`

```swift
import TempusClient

let key = try IdentityKey(pemFile: "identity-key.pem")          // or IdentityKey() for a new key; write(pemFile:) keeps it
let me = Identity(key: key, token: token, addr: "198.51.100.7:7400")
let verifier = Verifier(producerPub: producerKey, kid: Array("k1".utf8),
                        clock: { Int64(Date().timeIntervalSince1970) }, skew: 10,
                        whitelist: [sha512(sentinelKey)])
let out = dial("203.0.113.10:7400", key: sentinelKey, identity: me, verifier: verifier,
               request: try sample(store: "tempus_edge", n: 8), timeout: 5.0, shuffleLength: 8)
print(out.line)
```

- `dial` connects to the address, completes the handshake to the public key given (`key`, 1568 bytes), sends its
  advert as the first sealed message, checks the peer's advert, sends ONE request and reads its one reply. It checks
  that the reply is the reply of the request (a `shuffle_reply` for a `shuffle` and a `sample_reply` for a `sample`,
  for the same store, with no more entries than the shuffle length or than were asked for; a `result` with the
  `req_id` of the `call`; nothing for a `cast`) and verifies every entry of it before it reports it. `checkReply` is
  that check by itself.
- The outcome is a value, never an error thrown: `reply`, `key_rotated` (the peer named the `kid` it takes as
  current), `refused` (this side refused the peer or its frame, with the reason), `closed`, `timeout`,
  `handshake_failed` (no session: the peer is not the holder of the key dialed, or it closed during the handshake)
  and `unreachable` (no TCP connection, or a key that is not 1568 bytes). `Outcome.line` is one line with no time in
  it.
- `Verifier` checks a peer's descriptor in the order a BEES node does: the bounds, the binding of the advert's `pub`
  to the key of the handshake, the token's `kid` (a token under another `kid` is answered with the one `key_rotated`
  frame), the time, `sub`, the `tempus` whitelist rule in both directions, the identity hash, and the producer's
  ML-DSA-87 signature with the context string `tempus/2 token`. `whitelist` is a set of peer ids; `nil` leaves the
  rule out, which is only for a program that never treats a peer as a bridge or a sentinel.
- `Listener` accepts connections, completes the handshake with any holder of an ML-KEM-1024 key, reads the dialer's
  first sealed message before it treats the key as the peer's and before it sends anything, runs the same admission,
  reads ONE request, verifies the entries of a `shuffle`, and hands the request to a handler that answers with a
  reply body or a close. `standardAnswer` is the answer of section 9 of the client document.
- `dial` advertises `identity.addr`, or the address given as its `advertise` argument (OI-12).

The client part keeps no stores and runs no shuffle timer. Stores, timers and the handling of the token are the node
part's.

## Starting a node from an application

An application builds two values, makes the node, and starts it. This is a complete program; the file names and the
numbers are the application's own choices, and none of them is a default of the extension.

```swift
import Foundation
import TempusClient
import TempusNode

/// The bytes a file holds as hex digits (a public key file, as a Silica node's provisioning run prints a key).
func hexFile(_ path: String) throws -> Bytes {
    unhex(try String(contentsOfFile: path, encoding: .utf8).filter { !$0.isWhitespace })!
}

let sentinelKey = try hexFile("sentinel.pub")                     // ML-KEM-1024, 1568 bytes
let store = StoreConfig(capacity: 32, shuffleLength: 8, tickMs: 10000)
let config = TempusConfig(
    role: .edge, listenAddress: "0.0.0.0", port: 7400,
    sentinels: [Sentinel(host: "203.0.113.10", port: 7400, key: sentinelKey)],
    edge: store, bridge: store, sentinel: store,
    producerKid: Array("k1".utf8),
    producerKey: try hexFile("producer.pub"),                     // ML-DSA-87, 2592 bytes
    whitelist: [sentinelKey],
    shuffleTimeoutMs: 5000, inflightMax: 16, clockSkewMs: 10000,
    clockBack: .follow, clockBackLimitS: nil, clockFail: .pause, clockReadMs: 1000,
    joinRetryInitialMs: 1000, joinRetryMaxMs: 60000)
let identity = NodeIdentity(
    key: try IdentityKey(pemFile: "identity-key.pem"),
    token: Array(try Data(contentsOf: URL(fileURLWithPath: "token.bin"))),
    address: "198.51.100.7:7400")

let node = try TempusNode(config: config, identity: identity, lines: { print($0) }, events: { event in
    switch event {
    case .ownTokenNotValid, .keyRotated:
        break    // get a new token from the producer, then call node.replaceToken(newToken)
    case .stopped:
        break    // the clock went back too far: stop this node and make a new one when the clock is right
    default:
        break
    }
})
node.start()
dispatchMain()
```

- `lines` is given every line the node writes, its own lines and its audit lines, one call for each line. An audit
  line is a line a node writes when it admits or refuses something; it is never sent to the peer. The lines have the
  text of a BEES node's lines, so that an operator can compare the two. A line about a connection names the PROVEN
  peer: `peer=` is the first 16 hex digits of the SHA-512 of the ML-KEM-1024 key the handshake proved for the other
  side (an accepted connection: the caller's static key; a dialed connection: the key that was dialed), never an id
  read from an advert, a descriptor or a frame, so a caller cannot put another peer's id into the node's lines.
  `peer=-` is written only where no handshake has completed (`pq_refused`, `pq_handshake_timeout`), on
  `pq_established`, and on `inflight_refused`, `clock_refused` and `clock_stopped`.
- `events` is given what the application is told (the list is below). It is called on the node's own queue: it must
  return quickly, and it must not wait for the node.
- `node.replaceToken(_:)` passes a new token; the node's own entry carries it from the next shuffle on.
  `node.replaceProducerKey(kid:publicKey:)` passes a new producer key. `node.peers(of:count:_:)` gives up to `count`
  peers of one store, drawn at random, which is how an application finds a bridge. `node.stop()` ends the node; a
  node that has ended is not started again.
- The identity key is an `IdentityKey`: `IdentityKey(pemFile:)` reads a key file (PEM, PKCS#8, not encrypted),
  `IdentityKey()` makes a new key, and `write(pemFile:)` writes one with the mode 0600. The node never holds the
  private key as bytes, and never writes or sends it.
- The node reads the machine's clock itself. The initializer above takes no clock, and nothing an application can
  call sets the node's time.

`driver/tempus-node-example/main.swift` is the same application with every value taken from its command line.

## The configuration

`TempusConfig` has the keys of the `tempus` section of `bees.config`, with the same meanings and bounds as
`tools/bees_tempus_conf.py` and design section 11. Nothing has a default. A key that the Silica node requires is a
property with no default value here, so leaving it out does not compile. A value outside its bounds is never
clamped: the initializer of `TempusNode` writes the line `tempus: boot refused: WHY` and throws `ConfigRefused`.

| Property | Bounds | Meaning |
| --- | --- | --- |
| `role` | `.edge` or `.sentinel`; `.bridge` is refused | the node's own type, and the type its token must carry |
| `listenAddress`, `port` | an IPv4 literal or `localhost`; 1 to 65535 | where the node listens |
| `sentinels` | 1 to 16, each an IPv4 literal, a port and a public key of 1568 bytes; may be empty only for role sentinel | the sentinels the node joins through. A sentinel is an address and a key |
| `edge`, `bridge`, `sentinel` | capacity 1 to 256; shuffle length 1 to 64 and at most the capacity; tick 100 to 3600000 ms | one store each |
| `producerKid`, `producerKey` | 1 to 64 bytes; 2592 bytes (ML-DSA-87) | the one current producer key |
| `whitelist` | public keys, 1568 bytes each (ML-KEM-1024) | the `tempus` whitelist: the bridges and sentinels this node accepts. The node checks against the peer ids of these keys, and numbers the entries in this order in its audit lines |
| `shuffleTimeoutMs` | 100 to 60000 | one bound for a whole connection, from the dial or the accept to the close |
| `inflightMax` | 1 to 64 | accepted connections at once |
| `clockSkewMs` | 0 to 300000 | the clock difference allowed when a token's times are judged |
| `clockBack` | `.follow`, `.hold`, `.stop` | what a reading of the clock earlier than the node's time does |
| `clockBackLimitS` | 0 to 86400; required with `.stop`, refused otherwise | the greatest step back that `.stop` still follows |
| `clockFail` | `.continue`, `.pause` | what a reading that fails after a good one does |
| `clockReadMs` | 100 to 60000 | how often the clock is read |
| `joinRetryInitialMs`, `joinRetryMaxMs` | 100 to 3600000; the maximum not below the initial | the wait before the join is tried again; it doubles up to the maximum |
| `edgeSpec`, `bridgeSpec`, `sentinelSpec` | `.nothing` (bees.config's `none`, and the value when not given), `.anything`, or `.list` of modules; on a tempus node only `edgeSpec` may be other than `.nothing` (ruling NQ-26), on a sentinel none of them (NQ-27) | what an admitted peer of that type may call here; read only by a node made with a serving table |
| `termDepthMax` | 1 to 128; required when a spec is not `.nothing`; when not given the node uses 6 | the nesting limit of a whole `call`, `cast` or `result` frame (ruling NQ-28); the frames of `tempus/2` keep 6 |
| `programAtoms` | names of atoms; empty when not given | the atoms the application's program holds beside BEES's (a Silica program's own `.atoms` file): a frame with an atom held by neither is refused `unknown_atom` |

`NodeIdentity` holds what the application passes: the identity key, the producer's token, and the address other
nodes dial. The start is refused when the token does not read, is for another peer type or names another key.

Where this differs from the Silica node's configuration, and why:

- The three permission specifications are values, not the text of `bees.config`; `.nothing` stands for `none`
  (an enum case named `none` would be confused with Swift's own `Optional.none`). The refusal texts are those of
  `tools/bees_tempus_conf.py`.
- `programAtoms` is no key of `bees.config`: a Silica program holds the atoms of the `.atoms` files it is built with,
  and this is that list for a node of this extension.
- The whitelist and the sentinels' keys are bytes, not file names. The application reads its files. A sentinel's key
  is not put into the whitelist by the library: a node that names a sentinel whose key is not in `whitelist` refuses
  that sentinel's advert (the whitelist rule). The two command line programs of `driver/` put it there.
- The Silica node's identity is kept by PQC_encrypt in a key store, and its program is given a handle. This
  extension reads a key file.
- The Silica node's listen address can only be 127.0.0.1 or every interface, a limit of its carrier. This extension
  listens on any IPv4 address of the machine.
- A sentinel is an IPv4 literal. The Silica tools also accept a host name there; this extension resolves no name.
- `clockSkewMs` is given in milliseconds, as in `bees.config`; the node judges tokens in whole seconds and uses the
  whole seconds of the value.

## What the application is told

| Event | When |
| --- | --- |
| `.listening(address:)` | the first reading of the clock succeeded and the node listens |
| `.view(store:entries:)` | after each step that may have changed a store: a tick, an answered shuffle, an insert |
| `.joined` | the join through the sentinels is complete |
| `.ownTokenNotValid(reason:)` | a tick found the node's own token not valid any more; ticking has stopped until `replaceToken` |
| `.keyRotated(kid:dialed:)` | a peer answered this node's advert with `key_rotated`; the application must get a new token |
| `.clockNotRead(text)` | the clock could not be read; told once for each failure, with what it means for the node |
| `.stopped(text)` | the clock went back by more than `clockBackLimitS` under `.stop`: the node has stopped for good |
| `.peerRefused(event:peerId:tokenVerified:)` | an accepted peer was refused; the identity is the SHA-512 of the key of the handshake |
| `.listenFailed(text)` | the node could not listen on its address |

## What the node does

It follows the ruled design, `development-plan/tempus-design.md`, and where the design leaves a point open, the
Silica node of `src/tempus/`.

- The stores. Three, one for each peer type, with the design's rules for capacity, ages, the choice of the partner
  and of the entries sent, the merge, the eviction, and the putting back of sent entries.
- The join. One `sample` request for each store to a configured sentinel, dialed at its address and to its key; the
  node keeps the sentinel that answered in its sentinel store; with no sentinel answering it waits and tries again,
  the wait doubling up to its maximum. A join request that falls due while the node waits for its clock is made at
  once when the clock is read again.
- Its own shuffles. Each store has its own timer. At a tick every age rises, the oldest entry is the partner (dialed
  at the address and to the key of its descriptor), the node's own entry goes first at age 0 in the store of its own
  type, the reply is merged, and in a store that is not of the node's own type the partner that answered is put back
  at age 0. A partner that fails is dropped and the sent entries are put back. An empty store makes the node ask a
  sentinel again.
- Answers. A `shuffle` and a `sample` of an admitted peer are answered from the stores. A sentinel puts every peer that
  sends it a `sample` into its store of that peer's type, after the sample is taken. A `call` or a `cast` is walked
  with `termDepthMax` first (a frame nested deeper is refused `protocol_error`, `not a request: too_deep`); then a
  node made with a serving table judges it as a bridge does, and a node made without one, and every sentinel, refuses
  it with the audit line `permission_denied` and the `m:f/arity` text (ruling NQ-25), or `protocol_error` with
  TRUST's words when it is no well-formed request. Such a node keeps no score.
- Reading a frame. Every frame a node receives is walked before its kind is looked at, as the Silica node walks it
  (`bees_trust_frame@check` of `src/trust/bees_trust_frame.silica`, which `src/tempus/bees_tempus_frame.silica` runs
  on every body), with the same checks in the same order and the same reasons: one map at the top with at most 16
  atom keys, none of TRUST's ten frame keys twice, every value a term TRUST carries, nested at most 6 deep, every
  atom one the node holds (else `unknown_atom`), and nothing after the term. A frame that fails is refused with
  `not a request: REASON`. The nesting limit is 6 for every frame of `tempus/2` and `termDepthMax` for TRUST's
  `call`, `cast` and `result`. The atoms a node holds are those of `src/tempus/bees_tempus.atoms` and
  `src/trust/bees_trust.atoms`; a unit test requires the list to equal the two files.
- The session. A dialed connection is the handshake to the key of the peer dialed. An accepted connection is the
  handshake and then the wait for the dialer's first sealed message; until it has opened the node sends nothing
  after message 2 and writes no line, unless the connection ends as `pq_refused` (a handshake message or a sealed
  message was not accepted) or `pq_handshake_timeout`. When a session is made the node writes `pq_established`.
- Admission. Every check of the Silica node, in its order and with its reason texts: the advert's bounds, the binding
  of the advert's `pub` to the key of the handshake (`binding_refused`), the producer key identifier (answered with
  the one `key_rotated` frame), the token's time, its subject, the whitelist rule in both directions
  (`whitelist_reject`), the identity hash and the producer's signature (`admission_refused`). Every entry of a
  received frame is verified before any is used. A peer's `key_rotated` frame is read where the request or the reply
  was due.
- Limits. The frame ceiling, the entry counts, `inflightMax` (a connection beyond it is closed at once after its
  session is established), and one time bound for each connection, the handshake included.
- The clock. The node reads the machine's clock at its start and every `clockReadMs`. `clockBack`, `clockBackLimitS`
  and `clockFail` decide what a reading that is earlier, or that fails, does, as design section 10 says. While it
  waits for its clock the node closes every accepted connection with the audit event `clock_refused`; after it has
  stopped, with `clock_stopped`.
- The node's own token. A tick that finds it not valid stops the ticking and tells the application; the node goes on
  listening and answering, and ticks again when the application passes a new token.

What a node of this extension does not do:

- It is not a bridge. A node made without a serving table keeps no score of peers; it tells its application of every
  refusal of an accepted peer, with the peer's identity as the handshake proved it and whether the producer's
  signature had verified. A node made with one keeps the bridge's score (below).
- The test-only `tick` and `clock` frames do not exist in it. It refuses both as it refuses any frame that names an
  atom a production node does not hold, with the words a Silica node uses: `not a request: unknown_atom`.
- It holds no bound on the number of sessions of its own (a BEES node holds at most 80 at one time). Its bound on
  accepted connections is `inflightMax`.
- The handshake message 1 carries the dialer's token as its payload, as the client document says. A node of this
  extension, like the BEES node, does not look at that payload: admission rests on the advert.
- The hardening the paper calls SEEC (mixing a long-term secret into the randomness of an encapsulation) is not
  done. It changes nothing on the wire.

## Calls between tempus nodes

Serving. An application makes its node with `TempusNode(config:identity:serving:lines:events:)` (the node's role must
be `.edge`), giving a `Serving` value: the bounds a bridge's application passes (`ServeLimits`: score limit, table
size, rate and its interval, in flight per peer and in total, call timeout; no defaults, the ceilings of design 17.5),
the functions it exports (`ExportedFunction`: module, function, arity, a check of the arguments' declared types, and
the function), and `requests`, which is handed every admitted call or cast on the node's queue. The application
answers each `ServedRequest` exactly once: `result(_:)` with a value, `fail(_:)`, or `run()` (the node runs the
exported function on a worker of its own). Each `ServedRequest` also carries `peerId`, the admitted caller's peer id
(the SHA-512 of the key it proved in the handshake), and `peerType`, the type its token states, so the application
can tell callers apart. A bad bound, a role other than edge, or a function listed twice refuses the start with the
line `serve: boot refused: WHY`. The spec of the peer's type is `TempusConfig.edgeSpec`, and `termDepthMax` must be
given when it is not `.nothing`. The node then judges each call or cast as the table actor of
`src/tempus/bees_tempus_bridge.silica` does, in its order and with its lines: the score above the limit
(`bridge_refused`), the node's requests in flight (`bridge_busy`), the peer's (`bridge_inflight`), its rate
(`bridge_rate`), TRUST's request check (`protocol_error`), the forbidden guard (`forbidden_mfa`), the spec
(`permission_denied`; a peer admitted as a bridge or a sentinel may call nothing on a tempus node), the function in
the table (`permission_denied ... is not in the program`), its arguments' types (`protocol_error M:F/A: args refused
WHY`), then `bridge_admitted`, and at the end `bridge_done`, `user_code_error` or `timeout`, each with its
`bridge_score` line when the score moves. The events keep their `bridge_` names on a tempus node (ruling NQ-29). The
connection's refusals of an admitted peer, and a call nested deeper than `termDepthMax`, raise the peer's score
(ruling NQ-19). No error body crosses: a refused or failed call is closed with no reply, a cast is never answered.

Calling. `node.call(store:callee:request:_:)` makes one call or cast to a peer the application took from its tempus
store (`.edge`) or bridge store (`.bridge`) with `node.peers(of:count:_:)`; `request` is the frame (`callFrame` of
`TempusClient`). The node dials the callee at the address and to the key of its descriptor, under its own identity,
sends the one frame, and gives the outcome once: `.result(body)` (a `result` frame within `termDepthMax` from a peer
whose token has the store's type) or `.closed(why:removed:)`. A callee that could not be dialed, with which no
session came about, that failed admission, or that timed out is removed from that store (`removed` true) and nothing
is repeated (ruling NQ-24); one that closed after the request was sent is alive and stays. Only a tempus node calls,
never a sentinel, and only with a clock reading. Its lines are the Silica node's: `call: to ID8 at ADDR dN`,
`call: ID8 answered dN`, `call: ID8 closed, WHY dN`, `call: ID8 is removed from the STORE store`,
`call: not made: WHY`. The whole call is bounded by `shuffleTimeoutMs`, so a caller sets it above the callee's call
timeout.

A call reaches the callee or nobody. It is dialed to the callee's key, so when another node listens at the callee's
address the handshake fails: that node gets no advert and no request, its application is handed nothing, and it
writes `pq_refused`. The caller's outcome is `.closed(why: "connect_failed", removed: true)`. A unit test runs this
with four nodes of this extension.

## Testing a node with a clock, timers and draws of the test's own

`TempusNode` has a second initializer that takes a `NodeSources` value: a clock (`NodeClockSource`), timers
(`NodeTimers`) and random numbers (`NodeRandom`). The first initializer uses `NodeSources.system`. A node made with
the second initializer is refused on a listen address that is not a loopback address, as the Silica node refuses an
externally driven node there. `TempusClientTesting` has a `ManualClock`, `ManualTimers` and a `ListRandom` for it. No
frame a peer can send reaches the clock or the timers.

The time bound of a connection is always measured on the machine's monotonic clock, also in a test.

## The driver's command line

The client's command line, with its test fixtures, looks like this. `SEED` is 128 hexadecimal digits (the 64-byte
seed of a test key), `KEY` is the public key of the node dialed and `PUB` the producer's public key; each of the two
is hexadecimal digits, or `@FILE`, a file that holds them.

```
.build/debug/tempus-client dial 127.0.0.1:24700 --peer-key KEY \
    --seed SEED --addr 127.0.0.1:24703 --test-token tempus_edge:1000:3000 \
    --producer-pub PUB --kid k1 --now 1500 --skew 10 --timeout 5 --shuffle-length 3 \
    sample tempus_edge 3
```

It prints one line that says what happened, for example
`reply sample_reply entries=[1:1cf1426431d94421] store=tempus_edge peer=61b827134497970c typ=tempus_edge`. The line
has the same form as the Python example's line.

- The requests are `sample STORE N`, `shuffle STORE` (the client's own entry at age 0), `call MODULE FUNCTION
  [INTEGER...]`, `cast MODULE FUNCTION [INTEGER...]` and `raw HEX` (any body, given as bytes).
- `--peer-key` is the public key of the peer dialed. A connection is dialed to a key.
- `listen HOST:PORT` with the same options (and no `--peer-key`) accepts connections until its standard input ends.
  It answers a sample or a shuffle with the entries given by `--test-entry` (the entry of a test key) and `--entry`
  (a peer's entry as it is: its address, public key and token), and anything else with a close.
- The identity key is `--key FILE` (a key file) or `--seed HEX` (a test key from a seed). `public-key` prints the
  public key of either.
- The time for token checks is either `--now SECONDS` or `--system-clock`. One of the two must be given.
- `--token HEX` gives the client's token as the producer issued it. `--test-token TYP:NBF:EXP` signs one with the test
  producer key, whose seed is written in this repository. That option is for tests only.
- `--whitelist-key KEY`, which may be given more than once, turns on the whitelist rule: the peer ids of these keys
  are the whitelist.
- The skew, the time bound and the shuffle length must always be given. TEMPUS has no default for any of them.

## Running a node from the command line, and the gossip example

The driver's `gossip` command runs a node of `TempusNode` from files and options, so that a node can be started
without writing a program. Its options are those of the Python driver (`python/driver/tempus_peer.py gossip`):

```
.build/debug/tempus-client gossip \
    --key KEY.pem --token TOKEN.hex --addr 127.0.0.1:24801 \
    --producer-pub PRODUCER.pub --kid k1 --skew 10 --timeout-ms 3000 \
    --store-edge 8:4:500 --store-bridge 8:4:5000 --store-sentinel 8:4:1000 --join-retry-ms 500:2000 \
    --sentinel 127.0.0.1:24800=SENTINEL.pub
```

`--key` is the identity key as an unencrypted PKCS#8 PEM file, `--token` is a file that holds the token as hex
digits, and `--producer-pub` is a file that holds the producer's public key as 5184 hex digits. A sentinel is given
as `HOST:PORT=KEYFILE`, where the file holds the sentinel's public key as 3136 hex digits (the form a Silica node's
provisioning run prints); a sentinel named this way is accepted. `--whitelist-key FILE` adds another bridge or
sentinel the node accepts. The node's role is the type its token carries. It listens on the address of `--addr`. It
prints the node's own lines and audit lines, and a line `learned STORE ID16 HOST:PORT` the first time a peer appears
in one of its views. It runs until it is interrupted, or for `--run-ms`, and then prints one line
`known STORE: ID16 ...` for each store.

A node requires values that this command line does not carry. The node library has no default for any of them, so the
driver states them itself, in one place (`GossipChoices` in `driver/tempus-client/main.swift`): at most 16 accepted
connections at once, a clock that steps back is followed, a clock reading that fails after a good one lets the node go
on with its last reading, and the clock is read every 1000 ms. They are the driver's choices for the gossip example.
An application of its own states its own values in its `TempusConfig`.

The gossip example (`../gossip/gossip_run.py`, which `make gossip` calls) and its trial, `trials/c7_tempus_gossip`,
run this command since 2026-12-22, after this conversion: the network `swift` (four instances of this driver), and
the networks `mixed` and `trio` (instances of this driver with instances of the other drivers; in `trio` the sentinel
is a Swift instance). The check of each is recorded for macOS on Apple Silicon only. Before that, on 2026-12-22, the
runner was run with the Swift driver added in memory by a
script outside this repository (the same options as the Python driver's), three times: four Swift instances; a
Python sentinel with a Swift, a Python and a Swift tempus node; and a Swift sentinel with a Python, a Swift and a
Python tempus node. Each run ended with every line of the runner's check saying yes: every instance learned of every
tempus node, every tempus node learned of the sentinel, every instance merged a shuffle it started, and no shuffle
failed. Nothing of those three runs is recorded in the repository.

## What was tested

Everything below was run on 2026-12-22 on one Mac with Apple Silicon (macOS 27.2.1, Swift 6.4.2, OpenSSL 4.1.0).
The machine was running other builds and trials at the same time.

Unit tests (`make test`). They print how many checks passed:

- `tempus-client-tests`, 653 checks:
  - every frame and token of the trial `trials/t2_tempus_frames`, built here from the same inputs, must be the same
    bytes, and every recorded frame, good or bad, must get the verdict the Silica library gave it. The recorded
    outputs of three platforms are read. The two frames `tempus/1` had for a proof of possession must be refused;
  - call, cast and result frames and a set of integers must be the bytes the Python example writes; each term of the
    `.term` profile must be the bytes `term_to_binary/1` writes for it; TRUST's frame writers and the `.trust`
    reader must refuse what TRUST does not carry;
  - SHA-512, HMAC with SHA-512 and AES-256-GCM must give values that were computed with Python's `hashlib` and `hmac`
    and the `cryptography` package; a sealed message must not open when it, its key, its nonce or its associated
    data is changed;
  - an identity key from a seed must be the same key on every run; a new key, encapsulation and decapsulation; a
    key file written with the mode 0600 and read back as the same key; a file that is no key refused;
  - a token of the test producer: the signature verifies with the context string `tempus/2 token` and not with
    another context, with none, or under another key;
  - the verifier, check by check and in its order: the time window with its skew, the `kid`, `sub`, the types, the
    identity hash, the signature, the binding (which comes before everything of the token), the whitelist rule in
    both directions and before the signature, and the entries of a frame;
  - the reply of a request: every case of section 8 of the client document;
  - the client against itself over `tempus/2` sessions on the loopback address: every request, a frame of 64 entries
    (cut into several sealed messages), each cause of refusal that a token can carry, `key_rotated` both ways, the
    binding in both positions, the whitelist rule, bad replies, a close, silence, several connections in order, an
    address where nothing listens, a dial with another peer's key and with a key of 1567 bytes, and the handshake's
    refusals: another prologue (both positions), bytes that are no handshake message, a first message of zeros, a
    first sealed message with one bit changed, a dialer that seals nothing and closes or stays silent.
- `tempus-node-tests`, 324 checks: the 71 case lines of the recorded output of `trials/t0_tempus_clock`; the 18
  cases of the recorded output of `trials/t4_tempus_admission`, each with the Silica node's verdict text (a changed
  payload, a changed signature, a signature made without the context and with another one among them); the node's
  atom list against the two `.atoms` files; the walk of literal frames; the nesting limit; TRUST's request check; the
  configuration's bounds and the boot refusals (a producer key that is not 2592 bytes, a whitelist entry and a
  sentinel's key that are not 1568 bytes among them); the per-peer table line by line; a sentinel and two tempus
  nodes as one network with the machine's clock; calls between nodes (served, refused, failed, a cast, a callee
  that is gone, who called); a peer whose advert claims another's id; and a call dialed to another node's address,
  which reaches nobody.
- `test/model_check.py`, 2860 comparisons: generated calls of the view functions and generated runs of store events
  go through `View.swift` and through the two independent Python models of the BEES tools. Every answer must be
  equal.
- `test/layering_check.py`: 3 targets and 16 source files hold no dependency on the test support.

One check by hand, with no test in the repository: the Python test support's listener and the Swift command line
were run against each other in both directions with a key made from the same seed in each language (the two public
keys were equal), a sample and a shuffle of three entries.

The trials. Each was recorded once (`make record-golden`) and then run again with `make integrate`, which builds the
Silica nodes anew and compares every output with the recorded one: `c5` three times (3 outputs), `c8` twice (9
outputs) and `c10` twice (4 outputs). Every one of those runs ended with every output equal to the recorded one.

- `trials/c5_tempus_swift` runs the command line against two Silica nodes and against the Python test support.
  `tools/bees_tempus_swift_trial.py` walks the steps and checks each line.
  - Node N is a test node whose clock is fixed. It joins through the Swift client listening as its sentinel. The
    Swift client then samples it, shuffles with it, and is dialed by it for a shuffle (to the key in the client's
    descriptor). The client sees the node refuse an expired token, a token that is not valid yet, a token another key
    signed, a sample above the shuffle length, an entry of the wrong store, and a call and a cast. It reads the
    node's `key_rotated` frame, it refuses the node itself when its own clock is past the node's token and when it
    holds another producer kid, and a dial of the node's address with another peer's key gets no session.
  - Node P reads the system clock, and so does the Swift client there. P joins through a second Swift listener, and
    the client samples it and shuffles with it. P refuses a token that has expired by the system clock and one that
    is not valid yet.
  - Against the Python test support, with no node, each side dials the other (22 dials by the Swift client, 21 by
    the Python peer). The Python peer checks that the Swift client's sample, call and cast are the bytes it would
    write itself, and that the client's shuffle is its own entry at age 0 with a token that verifies. The Python peer
    then misbehaves on purpose, so that the Swift client's own refusals are seen: another peer's advert (the
    binding), an advert of version 1, replies that are not the reply of the request, forged entries, wrong and
    oversize frames, expired and old tokens, and the handshake's refusals in both positions.
- `trials/c8_tempus_node_swift` runs nodes of this extension with Silica nodes on 127.0.0.1. Its `walk.py` holds
  the steps and checks each one.
  - A Silica tempus node and a Swift tempus node (node A) join through a Silica sentinel. A starts a shuffle that
    the Silica tempus node answers, the Silica tempus node starts one that A answers, the Silica sentinel shuffles
    its tempus store, and A shuffles its sentinel store with the Silica sentinel.
  - One peer that misbehaves on purpose (the Python test support) does 44 things to the Silica tempus node and to A,
    one after the other: bad tokens, another peer's advert (the binding), an advert of version 1, the whitelist rule
    in both directions, five dials that must end with no session (another key, a changed first sealed message,
    another prologue, bytes that are no handshake message, a first message of zeros), frames that break each bound,
    entries that do not verify, a call and a cast, a close, silence past the time bound before and after the first
    sealed message, and a third connection while two are held open. For each, the two nodes must write the same
    audit lines and the peer must see the same thing.
  - A's clock is set by the trial (`clockBack` hold, `clockFail` continue): the hold beginning and ending, a reading
    that fails, an entry that expires, A's own token expiring and being replaced.
  - Node T (`clockBack` stop with the limit 60, `clockFail` pause): the wait, a connection closed with
    `clock_refused`, a join request that waits and is dialed at once when the clock is read again, a step back inside
    the limit, the stop above it, connections closed with `clock_stopped`, and no resume.
  - Node U: a clock that cannot be read at the start. The node does not listen until a reading succeeds.
  - Node R is `tempus-node-example`, which is no test program: it reads a key file, the machine's clock, runs its own
    timers and draws from the system's random source. A Silica node that is no test program either joins through
    it, R's own timer starts a shuffle that the Silica node answers, and both refuse a `tick` and a `clock` frame in
    the same words.
  - After node A has stopped, the client's command line is run against the two Silica nodes (steps K1 to K15,
    recorded as `client`).
- `trials/c10_tempus_bridge_swift` runs the command line against two Silica bridges and the TRUST node behind them
  (its `walk.py` holds the steps A to H and its `COVERAGE.md` the rows of the behaviour list): a bridge joins through
  the Swift client listening as its sentinel; a bridge learns the other through the Swift client listening with a
  bridge token; calls and a cast answered by a bridge and through the TRUST node; the bridge's refusals and its
  score; its bounds on requests in flight; the whitelist rule for a bridge's peer id on both sides; a TRUST node
  that refuses or has stopped; and a bridge that is lost.

Run a trial from the BEES root directory with `make -C trials/c5_tempus_swift integrate` (and the same for the
other two), or with `tools/run_all_trials.sh --local-only --only c5_tempus_swift`. Each builds its Silica nodes with
PQC_encrypt first, which takes some minutes.

## What was not tested, and what is not covered

- It was built and run on macOS on Apple Silicon only, with one release of Swift and one of OpenSSL. There is no
  Swift toolchain on the Linux machines the other trials also run on, so the Swift trials have Mac goldens only.
  Each names the Mac in its `platforms` file, so the trial runner reports it as not applicable on another platform.
- The session was run against two other implementations: the Python extension's (the trial `c5`, both positions) and
  PQC_encrypt's, through the Silica nodes of the three trials (both positions). It was not compared with test
  vectors: no vectors for this handshake were looked for.
- The identity key file was read back from files this extension wrote and from files the Python test support wrote
  (the trial `c8`, node R; the gossip runs). A key file made by the `openssl` command line was not tried.
- The node's calls (serving and calling) were run between nodes of this extension only.
- Against real bridges, not walked: the bridge's bound on one peer's requests per hour, which needs more than 20
  requests of one tempus node.
- A sentinel of this extension with a clock the trial sets was run in the trial `c8` as node U only (it serves one
  sample); the sentinel that Silica nodes join through is node R, which reads the machine's clock.
- More than one sentinel configured, and the doubling of the join's wait, are read from the code only. A failing
  random source is read from the code only.
- The token in the first handshake message: a message 1 with an empty payload, or with a payload that is not the
  advert's token, was not sent to any node.
- How frames are cut into sealed messages: this extension begins every frame in a sealed message of its own, as both
  other implementations do. Two frames in one sealed message were not sent or received.
- Nothing was measured: not the time its operations take, not memory, and nothing was run for long, under load, or
  with many peers. A trial that failed only under the load of the shared machine was not seen in these runs; the
  runs were few.
- The client part's reader and writer of TRUST's frames keep TRUST's subset (the `.trust` profile). The bridges of
  the trial answer with integers only, so no other term has come from a bridge.
- In `tempus/2` frames and the token the client keeps integers in 64 signed bits. No number in a TEMPUS frame comes
  near that limit.

## Using this extension with care

The extension is a usable example. These are the things an application that builds on it should know and decide.

What was done: the tests and trials of the section "What was tested". In one trial a node of this extension must
write the same audit lines as a Silica node for the same misbehaviour.

What was not done:

- Review. No person has reviewed the Swift code. The session (`PQNoise.swift`), the use of OpenSSL from Swift through
  raw pointers (`Crypto.swift`), the threads (one for each connection), and the handling of every error path are the
  places a reviewer should read first.
- Operation. There is no measurement of memory or time, no long run, no run with many peers or with peers that come
  and go, and no run with a real difference between clocks.
- Platforms. It was built and run on macOS on Apple Silicon with Homebrew's OpenSSL 4.1.0 only.

What the application supplies or decides:

- Keys and tokens. Everything of that kind in this repository is a test fixture from a fixed seed. The application
  makes its own identity key (`IdentityKey()`), keeps the key file safe (it is not encrypted), and gets its token
  from the producer for that key's public key.
- The keys of others. The application must have the public key of every sentinel it joins through and of every
  bridge and sentinel it accepts, and the producer's current public key, from a source it trusts. An address alone
  reaches nobody.
- The token's life. The extension verifies tokens and carries its own. Getting a new token before the old one ends
  (the design says at half its lifetime) and passing it with `replaceToken` is the application's work; the node tells
  it when its token is no longer valid.
- Every configuration value. Nothing has a default: the stores, the time bound, the limit on connections and the clock
  choices are the application's to choose.
- A bridge. An application that must reach a TRUST network needs a bridge, and this extension cannot be one. It can
  find a bridge and call it.
- Its own tests. The target `TempusClientTesting` and the driver's `--seed`, `--test-token` and `--test-entry`
  options are for tests; an application does not link the one or use the others.
- Changes. Nothing in the interface is promised to stay the same.
