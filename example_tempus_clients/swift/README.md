# The Swift TEMPUS extension

This directory holds the Swift extension for TEMPUS: Swift code that an application written in Swift uses to be a
TEMPUS client or a node running TEMPUS. TEMPUS is the gossip membership mode of BEES: nodes find each other by exchanging small
signed records over mutually authenticated TLS 1.3 connections. A node is a program that is a member of a TEMPUS
network: it listens, keeps three lists of other members (its stores), and exchanges parts of them with other members.
A client is a peer that connects to a node, makes one request and reads the answer.

The extension is a usable example, to be used with care. An application may build on it as it is. Care means knowing
what the code was and was not tested and reviewed for, and what an application has to supply or decide itself; the
section "Using this extension with care" at the end lists both. In short: no person has reviewed the code, it was run
on one Mac only, and the keys, certificates and tokens it is run with in this repository are test fixtures made from
fixed seeds that anyone can reproduce, so an application brings its own.

The extension has two parts, and an application chooses by what it depends on:

- `TempusClient` is the wire and the client: the frame codec, TLS, admission in both directions, `dial` and a
  `Listener`. An application that only makes requests of nodes depends on this target alone. The document
  [What do I need to do to write a TEMPUS client?](../writing-a-tempus-client.md) says what such a client has to do.
- `TempusNode` is the node, built on `TempusClient`: the stores, the join, the shuffles, admission as a node judges
  it, the limits, the clock rules, the configuration. An application that is a node depends on this target. It is the
  one implementation of gossip membership in this extension.

Neither target holds test material. Fixed test keys, the making of test tokens, and a clock, timers and draws that a
test sets by hand are in a third target, `TempusClientTesting`, which only the driver's command line, the test programs and the trial program
link. An application never depends on it, and `make test` checks that neither library does
(`test/layering_check.py`). The extension shares no code with the Silica library (`src/tempus/`), the
Python extension or the Kotlin extension.

The extension cannot be a bridge. A bridge is a node that is a member of both a TEMPUS network and a TRUST network
(TRUST is the other mode of BEES, for long-lived nodes that know each other in advance), and there is no TRUST
implementation in Swift. A configuration whose role is `bridge` is refused at the start. A node of this extension can
be a tempus node (peer type `tempus_edge`, role `.edge`: an ordinary member) or a sentinel (a node whose address
is known in advance, which new nodes contact first). It holds a bridge store like every node, and its application can ask it for bridges and call one with
`dial` and `callFrame`. Since the owner's rulings of 2026-11-30 (OQ-26, NQ-24 to NQ-29; design sections 7, 9 and
17.8, milestone T9) a tempus node may also serve `call` and `cast` from other tempus nodes, with the bridge's own table
and checks, and call another tempus node or a bridge it took from its stores. A node of this extension does both, as
the Silica node of `src/tempus/bees_tempus_node.part` and `bees_tempus_serve.part` does them (below, "Calls between
tempus nodes"). Neither was run against the Silica node yet: both were written on 2026-11-30, before the Silica side
was compiled.

## What is in this directory

The directory follows one layout: libraries in `lib/`, applications over them in `driver/`, test-only code in
`testing/`, and tests in `test/`.

- `Package.swift` describes a Swift package with no remote dependency.
- `lib/TempusClient/` is the wire and client part of the extension: the client library.
  - `ETF.swift` writes and reads the Erlang external term format in three profiles: `.tempus`, the subset tempus/1
    frames and the token use; `.term`, every term BEES's Silica codec carries (tuples, floats, integers of any
    size, byte lists, improper lists, bit strings, maps with keys of any type, and pids, references, ports and funs
    carried as their own bytes); and `.trust`, TRUST's subset, what a Silica bridge accepts
    (`src/trust/bees_trust_frame.silica`): integers of up to 255 bytes of magnitude, floats, atoms, binaries, byte
    lists, proper lists, tuples and maps with keys of any type. TRUST's call, cast and result frames use `.trust`:
    no larger integer, bit string, improper list, pid, reference, port or fun is written into one (Unencodable) or
    read from one (`unsupported`, or `bad_tag` for an improper list).
  - `Frames.swift` writes and reads the frames and the token, and checks every bound on their fields.
  - `Crypto.swift` holds Ed25519 signatures, SHA-512 and the certificate functions.
  - `Admission.swift` holds an identity, the verifier that checks another peer, and the outcome of a connection.
  - `Connection.swift` holds the TLS connection, the order of a connection, and `dial`.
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
- `lib/COpenSSL/` is a module map that names the headers and libraries of the OpenSSL installed on the machine.
  It contains declarations only. There is no C code in this directory.
- `driver/tempus-client/` is the driver application: a command line over the two libraries. The trials drive the
  client through its `dial` and `listen` commands, and its `gossip` command runs a node. It links the test support,
  because it can make a test token (`test-token`, `--test-token`, `--test-entry`); an application does not.
- `driver/tempus-node-example/` is a complete application that is a node. It links `TempusNode` and nothing of the
  test support.
- `testing/TempusClientTesting/` is for tests only, and is a module of its own so that the libraries hold nothing of
  it: `Fixtures.swift` makes test tokens and test identities from fixed seeds, and `ManualSources.swift` holds a clock,
  timers and draws that a test sets by hand.
- `testing/tempus-node-trial/` is the program the trial `trials/c8_tempus_node_swift` runs as a node whose clock,
  timers and draws the trial sets. It is for that trial only.
- `test/tempus-client-tests/` and `test/tempus-node-tests/` are the unit tests, as plain programs.
- `test/model_check.py` compares the store rules of `lib/TempusNode/View.swift` with the two Python models of the BEES
  tools.
- `test/layering_check.py` checks that neither library and not the application example depends on
  `TempusClientTesting`.
- `Makefile` builds the package, runs the unit tests and the two checks, and runs the gossip example.

## Starting a node from an application

An application builds two values, makes the node, and starts it. This is a complete program; the file names and the
numbers are the application's own choices, and none of them is a default of the extension.

```swift
import Foundation
import TempusClient
import TempusNode

let store = StoreConfig(capacity: 32, shuffleLength: 8, tickMs: 10000)
let config = TempusConfig(
    role: .edge, listenAddress: "0.0.0.0", port: 7400,
    sentinels: [Sentinel(host: "203.0.113.10", port: 7400)],
    edge: store, bridge: store, sentinel: store,
    producerKid: Array("k1".utf8),
    producerKey: Array(try Data(contentsOf: URL(fileURLWithPath: "producer.pub"))),
    whitelist: [certificateDER(pem: try String(contentsOfFile: "sentinel.pem", encoding: .utf8))!],
    shuffleTimeoutMs: 5000, inflightMax: 16, clockSkewMs: 10000,
    clockBack: .follow, clockBackLimitS: nil, clockFail: .pause, clockReadMs: 1000,
    joinRetryInitialMs: 1000, joinRetryMaxMs: 60000)
let identity = NodeIdentity(
    seed: Array(try Data(contentsOf: URL(fileURLWithPath: "identity.seed"))),
    certificateDER: certificateDER(pem: try String(contentsOfFile: "identity.pem", encoding: .utf8))!,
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
  text of a BEES node's lines, so that an operator can compare the two.
- `events` is given what the application is told (the list is below). It is called on the node's own queue: it must
  return quickly, and it must not wait for the node.
- `node.replaceToken(_:)` passes a new token; the node's own entry carries it from the next shuffle on.
  `node.replaceProducerKey(kid:publicKey:)` passes a new producer key. `node.peers(of:count:_:)` gives up to `count`
  peers of one store, drawn at random, which is how an application finds a bridge. `node.stop()` ends the node; a
  node that has ended is not started again.
- The node keeps no copy of the private seed: it makes its key from the seed when it is created. It never writes or
  sends the key.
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
| `sentinels` | 1 to 16, each an IPv4 literal and a port; may be empty only for role sentinel | the sentinels the node joins through |
| `edge`, `bridge`, `sentinel` | capacity 1 to 256; shuffle length 1 to 64 and at most the capacity; tick 100 to 3600000 ms | one store each |
| `producerKid`, `producerKey` | 1 to 64 bytes; 32 bytes | the one current producer key |
| `whitelist` | certificates as DER, each self-signed over an Ed25519 key | the `tempus` whitelist: the bridges and sentinels this node accepts |
| `shuffleTimeoutMs` | 100 to 60000 | one bound for a whole connection, from the dial or the accept to the close |
| `inflightMax` | 1 to 64 | accepted connections at once |
| `clockSkewMs` | 0 to 300000 | the clock difference allowed when a token's times are judged |
| `clockBack` | `.follow`, `.hold`, `.stop` | what a reading of the clock earlier than the node's time does |
| `clockBackLimitS` | 0 to 86400; required with `.stop`, refused otherwise | the greatest step back that `.stop` still follows |
| `clockFail` | `.continue`, `.pause` | what a reading that fails after a good one does |
| `clockReadMs` | 100 to 60000 | how often the clock is read |
| `joinRetryInitialMs`, `joinRetryMaxMs` | 100 to 3600000; the maximum not below the initial | the wait before the join is tried again; it doubles up to the maximum |
| `edgeSpec`, `bridgeSpec`, `sentinelSpec` | `.nothing` (bees.config's `none`, and the value when not given), `.anything`, or `.list` of modules; on a tempus node only `edgeSpec` may be other than `.nothing` (ruling NQ-26), on a sentinel none of them (NQ-27) | what an admitted peer of that type may call here; read only by a node made with a serving table |
| `termDepthMax` | 1 to 128; required when a spec is not `.nothing`; when not given the node uses 6 | the nesting limit of a whole `call`, `cast` or `result` frame (ruling NQ-28); the frames of tempus/1 keep 6 |
| `programAtoms` | names of atoms; empty when not given | the atoms the application's program holds beside BEES's (a Silica program's own `.atoms` file): a frame with an atom held by neither is refused `unknown_atom` |

`NodeIdentity` holds what the application passes as bytes: the 32-byte Ed25519 private seed, the certificate
self-signed over that key, the producer's token, and the address other nodes dial. The start is refused when the token
does not read, is for another peer type or names another key, and when the certificate is not self-signed over the
identity key.

Where this differs from the Silica node's configuration, and why:

- The three permission specifications are values, not the text of `bees.config`; `.nothing` stands for `none`
  (an enum case named `none` would be confused with Swift's own `Optional.none`). The refusal texts are those of
  `tools/bees_tempus_conf.py`.
- `programAtoms` is no key of `bees.config`: a Silica program holds the atoms of the `.atoms` files it is built with,
  and this is that list for a node of this extension.
- The identity and the whitelist are bytes, not file names. The application reads its files.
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
| `.peerRefused(event:peerId:tokenVerified:)` | an accepted peer was refused; the identity is the SHA-512 of the key of its TLS certificate |
| `.listenFailed(text)` | the node could not listen on its address |

## What the node does

It follows the ruled design, `development-plan/tempus-design.md`, and where the design leaves a point open, the
Silica node of `src/tempus/`.

- The stores. Three, one for each peer type, with the design's rules for capacity, ages, the choice of the partner
  and of the entries sent, the merge, the eviction, and the putting back of sent entries.
- The join. One `sample` request for each store to a configured sentinel; the node keeps the sentinel that answered in
  its sentinel store; with no sentinel answering it waits and tries again, the wait doubling up to its maximum. A join
  request that falls due while the node waits for its clock is made at once when the clock is read again.
- Its own shuffles. Each store has its own timer. At a tick every age rises, the oldest entry is the partner, the
  node's own entry goes first at age 0 in the store of its own type, the reply is merged, and in a store that is not
  of the node's own type the partner that answered is put back at age 0. A partner that fails is dropped and the sent
  entries are put back. An empty store makes the node ask a sentinel again.
- Answers. A `shuffle` and a `sample` of an admitted peer are answered from the stores. A sentinel puts every peer that
  sends it a `sample` into its store of that peer's type, after the sample is taken. A `call` or a `cast` is walked
  with `termDepthMax` first (a frame nested deeper is refused `protocol_error`, `not a request: too_deep`); then a
  node made with a serving table judges it as a bridge does, and a node made without one, and every sentinel, refuses
  it with the audit line `permission_denied` and the `m:f/arity` text (ruling NQ-25), or `protocol_error` with
  TRUST's words when it is no well-formed request (`t is not call or cast, or ver is not 1`, `req_id missing or not 1
  to 16 bytes`, `m or f is not an atom`, `a is not an arity`, `args is not a list of a elements`, `opts is not a
  map`). Such a node keeps no score.
- Reading a frame. Every frame a node receives is walked before its kind is looked at, as the Silica node walks it
  (`bees_trust_frame@check` of `src/trust/bees_trust_frame.silica`, which `src/tempus/bees_tempus_frame.silica` runs
  on every body), with the same checks in the same order and the same reasons, as `structure_reason` of the Python
  example copies it: one map at the top with at most 16 atom keys, none of TRUST's ten frame keys twice, every value a
  term TRUST carries (integers, floats, atoms, binaries, byte lists, proper lists, tuples, maps; anything else is
  `unsupported`, an improper list `bad_tag`), nested at most 6 deep, every atom one the node holds (else
  `unknown_atom`), and nothing after the term. A frame that fails is refused with `not a request: REASON`. The
  nesting limit is 6 for every frame of tempus/1 and `termDepthMax` for TRUST's `call`, `cast` and `result`; since
  the walk runs before `t` is known, a frame refused at 6 as too deep is walked again with the limit (at most 128)
  and taken only when it is one of those three (`bees_tempus_frame@kind_at`). So a `call` or a `cast` whose args
  hold tuples or floats is a call or a cast, and is judged as a request. A tempus/1
  frame that passes the walk is then read by its kind's decoder, in tempus/1's subset only: a `sample` whose `n` is a
  float passes the walk and is refused by the decoder as `bad_tag`, as the Python node refuses it.
- Admission. Every check of the Silica node, in its order and with its reason texts: the advert's bounds, the binding
  of the advert to the TLS certificate, the producer key identifier (answered with the one `key_rotated` frame), the
  token's time, its subject, the whitelist rule in both directions, the identity hash, the producer's signature, and
  the proof of possession. Every entry of a received frame is verified before any is used.
- Limits. The frame ceiling, the entry counts, `inflightMax` (a connection beyond it is closed at once after its
  handshake), and one time bound for each connection.
- The clock. The node reads the machine's clock at its start and every `clockReadMs`. `clockBack`, `clockBackLimitS`
  and `clockFail` decide what a reading that is earlier, or that fails, does, as design section 10 says. While it
  waits for its clock the node closes every accepted connection with the audit event `clock_refused`; after it has
  stopped, with `clock_stopped`.
- The node's own token. A tick that finds it not valid stops the ticking and tells the application; the node goes on
  listening and answering, and ticks again when the application passes a new token.

What a node of this extension does not do:

- It is not a bridge. A node made without a serving table keeps no score of peers; it tells its application of every
  refusal of an accepted peer, with the peer's identity as the TLS handshake proved it and whether the producer's
  signature had verified. A node made with one keeps the bridge's score (below).
- The test-only `tick` and `clock` frames do not exist in it. It refuses both as it refuses any frame that names an
  atom a production node does not hold, with the words a Silica node uses: `not a request: unknown_atom`.

## Calls between tempus nodes

Serving. An application makes its node with `TempusNode(config:identity:serving:lines:events:)` (the node's role must
be `.edge`), giving a `Serving` value: the bounds a bridge's application passes (`ServeLimits`: score limit, table
size, rate and its interval, in flight per peer and in total, call timeout; no defaults, the ceilings of design 17.5),
the functions it exports (`ExportedFunction`: module, function, arity, a check of the arguments' declared types, and
the function), and `requests`, which is handed every admitted call or cast on the node's queue. The application
answers each `ServedRequest` exactly once: `result(_:)` with a value, `fail(_:)`, or `run()` (the node runs the
exported function on a worker of its own). Each `ServedRequest` also carries `peerId`, the admitted caller's peer id (the SHA-512 of the
key it proved in TLS), and `peerType`, the type its token states, so the application can tell callers apart. A bad bound, a role other than edge, or a function listed twice refuses the
start with the line `serve: boot refused: WHY`. The spec of the peer's type is `TempusConfig.edgeSpec`, and
`termDepthMax` must be given when it is not `.nothing`. The node then judges each call or cast as the table actor of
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
`TempusClient`). The node dials the callee under its own identity, sends the one frame, and gives the outcome once:
`.result(body)` (a `result` frame within `termDepthMax` from a peer whose token has the store's type) or
`.closed(why:removed:)`. A callee that could not be dialed, failed the handshake or admission, or timed out is removed
from that store (`removed` true) and nothing is repeated (ruling NQ-24); one that closed after the request was sent is
alive and stays. Only a tempus node calls, never a sentinel, and only with a clock reading. Its lines are the Silica
node's: `call: to ID8 at ADDR dN`, `call: ID8 answered dN`, `call: ID8 closed, WHY dN`, `call: ID8 is removed from
the STORE store`, `call: not made: WHY`. The whole call is bounded by `shuffleTimeoutMs`, so a caller sets it above
the callee's call timeout. A callee is checked after admission and before the request: when the peer admitted at its
address is not the callee (its id is not `callee.id`), the node closes without sending, gives
`.closed(why: "not the expected peer", removed: true)`, removes the callee from the store, leaves the peer that answered
as it was, and writes `call: to ID8 at ADDR dN: not the expected peer (answered by ID8)`.

## Testing a node with a clock, timers and draws of the test's own

`TempusNode` has a second initializer that takes a `NodeSources` value: a clock (`NodeClockSource`), timers
(`NodeTimers`) and random numbers (`NodeRandom`). The first initializer uses `NodeSources.system`. A node made with
the second initializer is refused on a listen address that is not a loopback address, as the Silica node refuses an
externally driven node there. `TempusClientTesting` has a `ManualClock`, `ManualTimers` and a `ListRandom` for it. No
frame a peer can send reaches the clock or the timers.

The time bound of a connection is always measured on the machine's monotonic clock, also in a test.

## What you need

- Apple's Command Line Tools, which provide `swiftc` and the Swift Package Manager. Xcode is not needed. The extension was
  built with Swift 6.3.3 for `arm64-apple-macosx26.0`.
- An installed OpenSSL that offers the key exchange group X25519MLKEM768 and Ed25519. The extension was built and run
  with the OpenSSL 4.1.0 that Homebrew installs, which is the one the BEES Makefiles use. The Makefile finds it the way
  they do, through `native/macos/platform.mk`, or takes the directory from `OPENSSL_PREFIX`.

An application that uses the extension needs the same two things, and adds the package to its own build with the
place of OpenSSL's headers and libraries, as the Makefile here does. Nothing is downloaded. The package has no dependency that the package manager would fetch.

## How to build it, and how to run the client

From this directory:

- `make build` builds both parts of the extension and every program into `.build/debug/`.
- `make test` builds and then runs the unit tests of the client part (`tempus-client-tests`), the unit tests of the
  node part (`tempus-node-tests`), the comparison of the node's stores with the Python models
  (`test/model_check.py`) and the check that no library depends on the test support (`test/layering_check.py`).
  They need the recorded outputs of the trials `trials/t2_tempus_frames`, `trials/t0_tempus_clock` and
  `trials/t4_tempus_admission`, the test certificates in `trials/t5_tempus_tls/certs`, and Python 3.
- `make gossip` builds and then runs four instances of the driver's `gossip` command, a node each, as one network
  (below).
- `make clean` removes `.build/`.

The Makefile calls `swift build --disable-sandbox` with the place of OpenSSL's headers and libraries. The package
manager's own sandbox cannot start inside another sandbox, and this package has no plugin and no dependency for it to
guard.

The client's command line, with its test fixtures, looks like this. `SEED` is 64 hexadecimal digits and `PUB` is the
producer's public key as 64 hexadecimal digits.

```
.build/debug/tempus-client dial 127.0.0.1:24700 \
    --seed SEED --addr 127.0.0.1:24703 --test-token tempus_edge:1000:3000 \
    --producer-pub PUB --kid k1 --now 1500 --skew 10 --timeout 5 --shuffle-length 3 \
    sample tempus_edge 3
```

It prints one line that says what happened, for example
`reply sample_reply entries=[1:9200d2990c3e9eb7] store=tempus_edge peer=b19edad2958934e1 typ=tempus_edge`. The line has
the same form as the Python example's line.

- The requests are `sample STORE N`, `shuffle STORE` (the client's own entry at age 0), `call MODULE FUNCTION
  [INTEGER...]`, `cast MODULE FUNCTION [INTEGER...]` and `raw HEX` (any body, given as bytes).
- `listen HOST:PORT` with the same options accepts connections until its standard input ends. It answers a sample or
  a shuffle with the entries given by `--test-entry`, and anything else with a close.
- The time for token checks is either `--now SECONDS` or `--system-clock`. One of the two must be given.
- `--token HEX` gives the client's token as the producer issued it. `--test-token TYP:NBF:EXP` signs one with the test
  producer key, whose seed is written in this repository. That option is for tests only.
- `--cert FILE` gives the client's certificate as a PEM file. Without it the client makes a certificate that is
  self-signed over its own key.
- `--whitelist-cert FILE`, which may be given more than once, turns on the whitelist rule described below.
- The skew, the time bound and the shuffle length must always be given. TEMPUS has no default for any of them.

## Which libraries the extension uses, and why

The client uses Foundation, the system's POSIX calls for the TCP connection, and OpenSSL for TLS, Ed25519, SHA-512 and
certificates. It does not use Network.framework, Security.framework or CryptoKit. Each of those was tried first, and
each cannot do something the protocol requires.

- Network.framework cannot complete a handshake with a node running TEMPUS. A node presents a certificate whose key is
  Ed25519, so the handshake must be signed with Ed25519. The list of signature algorithms that Network.framework
  offers on this system does not contain Ed25519 (code 0x0807). The list it sent, captured from its first handshake
  message, was 0x0403, 0x0804, 0x0401, 0x0503, 0x0805, 0x0501, 0x0806, 0x0601 and 0x0201. An OpenSSL server holding a
  test TEMPUS certificate answered that offer with the error "no suitable signature algorithm". The public interface
  of Network.framework has no call that changes the list. Network.framework does offer the key exchange group
  X25519MLKEM768 (code 0x11ec), so the group was not the obstacle.
- Security.framework did not load the client's own identity in the attempts made. Importing an Ed25519 key and
  certificate with `SecPKCS12Import` failed with the status -26275 ("Unable to decode the provided data"), for a file
  written by OpenSSL in its present form and for one in its older form. One attempt to make an Ed25519 private key
  with `SecKeyCreateWithData` also failed; that attempt does not prove it cannot be done. Without an identity the
  client cannot present its certificate, and TEMPUS requires both sides to present one. This was not pursued further,
  because the signature algorithms above already rule Network.framework out.
- CryptoKit can sign with Ed25519, but its signatures are randomized: signing the same message twice with the same
  key gave two different signatures. Such signatures are valid, but tokens and proofs made with them cannot be
  compared byte for byte with the ones the Python example and the trials make. OpenSSL's Ed25519 gives the same bytes
  on every call.

OpenSSL can do all of it, and it is the library the BEES node itself uses for TLS, so the client offers exactly what
the node requires: TLS 1.3 only, the group X25519MLKEM768 only, the cipher suites TLS_AES_256_GCM_SHA384 and
TLS_CHACHA20_POLY1305_SHA256, the signature algorithm Ed25519 only, and the protocol name `tempus/1`.

Several OpenSSL settings are C macros, which Swift cannot call. The client calls the function each macro stands for,
`SSL_CTX_ctrl`, with the same arguments. That is why no C code was needed.

## What the client part covers, compared with the Python example

| Subject | Python example | Swift example |
| --- | --- | --- |
| Frames: advert, challenge, response, key_rotated, shuffle, shuffle reply, sample, sample reply, done | writes and reads all | writes and reads all, with the same bytes |
| TRUST's call, cast and result frames | writes call and cast with integer arguments, reads a result | the same, with the same bytes; it also writes call, cast and result frames whose args and value are any term of the `.trust` profile (TRUST's subset), reads them in that profile, and refuses to write a request identifier outside 1 to 16 bytes |
| The test-only tick and clock frames | writes and reads them, because the trials drive nodes with them | not implemented. The strict reader refuses both as a frame of no kind, as the library does |
| Bounds on every field, unknown, missing and repeated keys, nesting depth, the frame ceiling | checked | checked, with the same reasons |
| Token: structure, bounds, kid, time window with skew, sub, id, the producer's signature | checked | checked, in the same order and with the same reasons |
| Channel binding: the key of the peer's TLS certificate is the advert's pub | checked | checked |
| Proof of possession, both ways | made and verified | made and verified |
| The peer's certificate: Ed25519 key, issuer equal to subject, signature verifying under its own key | checked when dialing and when listening | checked when dialing and when listening |
| key_rotated: sent when the peer's token is under another kid, and read when the peer sends it | both | both |
| Dialing: admission, one request, one reply | yes | yes |
| Listening: admission, one request, one answer | yes, for peers whose certificates it was given in advance | yes, for any peer. OpenSSL lets the client accept a self-signed certificate it was not given, and admission decides |
| Closing so that the last frame arrives: TLS close, end of writing, a short read, then close | yes | yes |
| One time bound for a whole connection | yes | yes |
| The outcome of a connection as one line | yes | yes, in the same form |
| Making its own self-signed certificate | yes | yes. With the names, serial numbers and dates of `tools/bees_tempus_certs.py` it makes the same bytes |
| Deliberate misbehaviour (wrong proofs, wrong frames, silence, oversize frames, other TLS settings) | yes, because the trials need it | no. A client has no use for it |

## Running a node from the command line, and the gossip example

The driver's `gossip` command runs a node of `TempusNode` from files and options, so that a node can be started
without writing a program:

```
.build/debug/tempus-client gossip \
    --cert CERT.pem --key KEY.pem --token TOKEN.hex --addr 127.0.0.1:24801 \
    --producer-pub HEX --kid k1 --skew 10 --timeout-ms 3000 \
    --store-edge 8:4:500 --store-bridge 8:4:5000 --store-sentinel 8:4:1000 --join-retry-ms 500:2000 \
    --sentinel 127.0.0.1:24800 --whitelist-cert SENTINEL.pem
```

`--key` is the private key as an unencrypted PKCS#8 PEM file, and `--token` is a file that holds the token as hex
digits. The node's role is the type its token carries. It listens on the address of `--addr`. It prints the node's own
lines and audit lines, and a line `learned STORE ID16 HOST:PORT` the first time a peer appears in one of its views. It
runs until it is interrupted, or for `--run-ms`, and then prints one line `known STORE: ID16 ...` for each store. A
node always applies the whitelist rule: with no `--whitelist-cert` it accepts no bridge and no sentinel.

A node requires values that this command line does not carry. The node library has no default for any of them, so the
driver states them itself, in one place (`GossipChoices` in `driver/tempus-client/main.swift`): at most 16 accepted
connections at once, a clock that steps back is followed, a clock reading that fails after a good one lets the node go
on with its last reading, and the clock is read every 1000 ms. They are the driver's choices for the gossip example.
An application of its own states its own values in its `TempusConfig`.

`make gossip` starts four such nodes on this machine, one sentinel and three tempus nodes, and stops them when every
one has learned of every tempus node. Each tempus node is given the sentinel's address and nothing else.
[The gossip README](../gossip/README.md) says what the printed check means. It needs Python 3 with the `cryptography`
package, because the runner and the test tokens are made with the Python extension's test support.

## What the client part does that the Python example does not

- It verifies every entry of a reply before it reports the reply. One entry that does not verify refuses the whole
  frame, and the outcome says so. A listening client does the same to the entries of a shuffle it receives. The
  Python example reports the reply and leaves the entries to its caller. The option `verifyEntries` of `dial` and of
  `Listener`, and `--no-entry-check` on the command line, give the Python example's behaviour.
- It can apply the whitelist rule of the design: a peer whose token says `tempus_bridge` or `tempus_sentinel` must
  present a certificate that the client holds in its list. The rule is applied only when a list is given. Without
  one the client behaves as the Python example does and does not apply the rule.
- It names the key exchange group, the cipher suites and the signature algorithm it offers. The Python example relies
  on what its TLS library offers by default.
- It checks after the handshake that the TLS version is 1.3.

## What the client part was checked against

The unit tests (`make test`, which prints how many checks passed) compare the client with recorded bytes:

- every frame and token of the trial `trials/t2_tempus_frames`, built here from the same inputs, must be the same
  bytes, and every recorded frame, good or bad, must get the verdict the Silica library gave it;
- a token and a proof of possession made here with the test keys must be the bytes the Python example made
  (`native/tempus/selftest/vectors.h`);
- Ed25519 must give the signature of RFC 8032, section 7.1, test 1;
- the certificates made here must be the files of `tools/bees_tempus_certs.py`, byte for byte;
- call, cast and result frames and a set of integers must be the bytes the Python example writes;
- each term of the `.term` profile must be the bytes `term_to_binary/1` writes for it and must read back as itself,
  other encodings of the same value must read as that value, and the `.tempus` profile must still refuse them;
- TRUST's frame writers must refuse a pid, a bit string, an improper list and an integer of 256 bytes, the `.trust`
  reader must refuse them with the Silica bridge's reasons, and a tuple and a float must still go through;
- the client is run against itself over mutual TLS 1.3 on the loopback address: every request, each cause of
  refusal that a token can carry, key_rotated both ways, the whitelist rule, bad replies, a close, silence, several
  connections in order, and an address where nothing listens.

The trial `trials/c5_tempus_swift` runs the command line against real nodes on this machine, and against the Python
example. `tools/bees_tempus_swift_trial.py` walks the steps and checks each result, and the client's lines are
compared with a recorded golden.

- Node N is a test node whose clock is fixed. It joins through the Swift client listening as its sentinel. The Swift
  client then samples it, shuffles with it, and is dialed by it for a shuffle. The client sees the node refuse an
  expired token, a token that is not valid yet, a token another key signed, a sample above the shuffle length, an
  entry of the wrong store, and a call and a cast (the node is not a bridge). It reads the node's `key_rotated`
  frame, and it refuses the node itself when its own clock is past the node's token and when it holds another
  producer kid.
- Node P reads the system clock, and so does the Swift client there. P joins through a second Swift listener, and the
  client samples it and shuffles with it. P refuses a token that has expired by the system clock and one that is not
  valid yet.
- Against the Python example, with no node, each client dials the other. The Python example checks that the Swift
  client's sample, shuffle, call and cast are the bytes it would write itself. The Python example then misbehaves on
  purpose, so that the Swift client's own refusals are seen: another peer's advert (the channel binding), wrong
  proofs, a missing proof, wrong and oversize frames, forged entries, expired and old tokens, and other TLS settings.

The ticks that make node N shuffle are test-only frames. The Swift client does not send them; the trial tool sends
them through the Python example.

Run the trial from the BEES root directory with `tools/run_all_trials.sh --local-only --only c5_tempus_swift`, or with
`make -C trials/c5_tempus_swift integrate`.

## What the client part does not cover

- Against real bridges it was run in one trial, `trials/c10_tempus_bridge_swift` (its `walk.py` holds the steps A to
  H and its `COVERAGE.md` the rows of the behaviour list): calls and a cast answered by a bridge and through the
  TRUST node behind it, the bridge's refusals and its score, its bounds on requests in flight, the whitelist rule for
  a bridge certificate on both sides, a TRUST node that refuses or has stopped, and a bridge that is lost. Not walked
  there: the bridge's bound on one peer's requests per hour, which needs more than 20 requests of one tempus node.
- Its reader and writer of TRUST's frames keep TRUST's subset (the `.trust` profile of `ETF.swift`), the terms
  `check` of `src/trust/bees_trust_frame.silica` accepts: no integer of more than 255 bytes, bit string, improper
  list, pid, reference, port or fun. The `.trust` profile is the `.term` profile with those taken out, and the
  `.term` profile was checked against bytes as `term_to_binary/1` writes them; the bridges of
  `trials/c10_tempus_bridge_swift` answer with integers only, so no other term has come from a bridge.
- In tempus/1 frames and the token it keeps integers in 64 signed bits. The Python example reads an integer of up to
  64 bits of magnitude. No number in a TEMPUS frame comes near either limit. In TRUST's frames an integer may have
  up to 255 bytes of magnitude, as a Silica bridge reads it.
- `callFrame(args:)` takes integers and writes them as LIST_EXT, the bytes the Silica builder and the Python example
  write; `callFrame(terms:)` takes any term of TRUST's subset (byte strings, floats, tuples, maps, ...) in the `.trust`
  profile (requirement 5.10). The bridge decodes the arguments with the types its export line declares. A result
  carrying a tuple is read (OI-19); the Python example's reader does not yet read tuples.
- `dial` advertises `identity.addr`, or the address given as its `advertise` argument, which wins when both are set
  (OI-12). An identity made without an address can dial when `advertise` is given; with neither, `dial` returns
  `unreachable` at `tls` and says so. Every TEMPUS peer still advertises a reachable address (design OQ-15).
- `dial(..., expect:)` takes the peer id (64 bytes) the caller means to reach: when the admitted peer's id differs,
  `dial` closes after admission and before sending the request, with `refused at=advert` and the reason
  `not the expected peer` (`Outcome.advert` still says who answered); an `expect` that is not 64 bytes dials nothing
  (`unreachable` at `tls`, `the expected peer id is not 64 bytes`).
- It was built and run on macOS on Apple Silicon only. There is no Swift toolchain on the Linux machine the other
  trials also run on, so the trials have Mac goldens only. Each Swift trial names the Mac in its `platforms` file, so
  the trial runner reports it as not applicable on another platform; run by hand on a machine without Swift,
  `trials/c5_tempus_swift`, `trials/c8_tempus_node_swift` and `trials/c10_tempus_bridge_swift` fail and say what is
  missing.
- The client part keeps no stores and runs no shuffle timer: `dial` makes one request, and a `Listener` answers
  requests with entries it was given. Stores, timers and the handling of the token are the node part's.
- A failed TLS handshake is reported with the text OpenSSL gives for it. That text belongs to the OpenSSL version, so
  the trial leaves it out of its golden.
- The whitelist rule is one-sided here: it is the tempus node's rule. The rule a bridge or sentinel applies to its own kind
  is the node's, and is in the node part (`TempusNode`).
- It was not checked for the time its operations take, for memory use, or under load.

## What the client part was checked against, added on 2026-11-23

The trial `trials/c8_tempus_node_swift` also runs the client's command line, after its node steps, against two Silica
nodes that are not bridges (steps K1 to K15, recorded as `client`): a sample answered twice the same; a shuffle
started by a node for a store that is not of its own type, and the client put back at age 0 afterwards; an entry of
the wrong type in the client's answer, which makes the node refuse the whole frame and drop the client; three frames
that break a bound, sent as bytes another program wrote; a token issued for another key; an entry that leaves a
node's view when its token has expired; and a node whose own token has expired, which still answers and whose advert
the client refuses. `trials/c10_tempus_bridge_swift/COVERAGE.md` lists every row of the behaviour list of design
section 16.2 with the Swift trial and step that shows it, or the reason no Swift trial does.

## How the node part was tested

Unit level, run by `make test`:

- The clock. `tempus-node-tests` computes every one of the 71 case lines of the recorded output of
  `trials/t0_tempus_clock` with `clockBack` and `clockTurn` and requires the same text.
- Admission. 19 of the 20 cases of the recorded output of `trials/t4_tempus_admission` are judged with the same
  verdict text (the twentieth compares a signature with a fixture of that trial), and the whitelist rule's four cases.
- The walk. The node's atom list must be the union of `src/tempus/bees_tempus.atoms` and `src/trust/bees_trust.atoms`,
  and literal frames get the reasons the Python example's `structure_reason` gives them: a call and a cast whose args
  hold a tuple and a float are a call and a cast; an atom no node holds inside a tuple is `unknown_atom`; a pid is
  `unsupported`; an improper list is `bad_tag`; nesting 7 deep is `too_deep`; a `sample` whose `n` is a float passes
  the walk and its decoder says `bad_tag`.
- The configuration. The cases of `tools/test_bees_tempus_conf.py` that concern values (the others concern the syntax
  of a file, which this extension does not read), every bound of design section 11 on both sides, and the boot
  refusals of an identity, each with the line the node writes.
- A network. A sentinel and two tempus nodes of this library run in one process over TLS on the loopback address,
  with the machine's clock, real timers and the system's random source. The tempus nodes are given the sentinel's address only; each
  must come to hold the other and the sentinel, the sentinel must come to hold both, and every view any of them reports
  must be within its capacity, hold no peer twice and never the node itself.
- The stores. `test/model_check.py` runs 400 generated calls of the view functions and 60 generated runs of 40 store
  events each through `View.swift` and through the two independent Python models of the BEES tools
  (`tools/bees_tempus_view_model.py`, `tools/bees_tempus_store_model.py`), which the BEES tools tests compare with the
  Silica units and the recorded outputs of `trials/t0_tempus_view` and `trials/t1_tempus_store`. Every answer must be
  equal.

The trial `trials/c8_tempus_node_swift` runs nodes of this extension with Silica nodes on 127.0.0.1. Its `walk.py`
holds the steps and checks each one.

- A Silica tempus node and a Swift tempus node (node A) join through a Silica sentinel. A starts a shuffle that the
  Silica tempus node answers, the Silica tempus node starts one that A answers, the Silica sentinel shuffles its
  tempus store, and A shuffles its
  sentinel store with the Silica sentinel. Each side's entries appear in the other's views.
- One peer that misbehaves on purpose does 38 things to the Silica tempus node and to A, one after the other: bad tokens,
  another peer's advert, the whitelist rule in both directions, wrong and missing proofs, frames that break each
  bound, an entry that does not verify, a call and a cast, silence past the time bound, four TLS settings outside the
  profile, and a third connection while two are held open. For each, the two nodes must write the same audit lines
  and the peer must see the same thing.
- A's clock is set by the trial (`clockBack` hold, `clockFail` continue): the hold beginning and ending, a reading
  that fails, an entry that expires, A's own token expiring and being replaced.
- Node T (`clockBack` stop with the limit 60, `clockFail` pause): the wait, a connection closed with `clock_refused`,
  a join request that waits and is dialed at once when the clock is read again, a step back inside the limit, the
  stop above it, connections closed with `clock_stopped`, and no resume.
- Node U: a clock that cannot be read at the start. The node does not listen until a reading succeeds.
- Node R is `tempus-node-example`, which is no test program: it reads the machine's clock, runs its own timers and
  draws from the system's random source. A Silica node that is no test program either joins through it, R's own timer
  starts a shuffle that the Silica node answers, and both refuse a `tick` and a `clock` frame in the same words.

Run it from the BEES root directory with `tools/run_all_trials.sh --local-only --only c8_tempus_node_swift`.

The gossip example `../gossip` and the trial `trials/c7_tempus_gossip` run four nodes of this extension as one network
through the driver's `gossip` command, and one or two of them in networks with the drivers of the other languages. Their
checks are recorded.

What the tests do not show:

- A sentinel of this extension with a clock the trial sets was run by hand only; the trial's Swift sentinel is node R,
  and the sentinels of the unit test and of the gossip example read the machine's clock.
- More than one sentinel configured, and the doubling of the join's wait, are read from the code only.
- The node was not run for long, under load, or with many peers, and its memory use was not measured.
- A failing random source is read from the code only.
- Nothing was run on any machine but one Mac with Apple Silicon.

## Using this extension with care

The extension is a usable example. These are the things an application that builds on it should know and decide.

What was done:

- The client part and the node part are tested as the sections above say: unit tests against recorded bytes and
  outputs of the Silica library, a comparison of the stores with two independent models, and three trials against real
  Silica nodes, bridges included. In one of them a node of this extension must write the same audit lines as a Silica
  node for the same misbehaviour.

What was not done:

- Review. No person has reviewed the Swift code. The use of OpenSSL from Swift through raw pointers, the threads (one
  for each connection), and the handling of every error path are the places a reviewer should read first.
- Operation. There is no measurement of memory or time, no long run, no run with many peers or with peers that come
  and go, and no run with a real difference between clocks.
- Platforms. It was built and run on macOS on Apple Silicon with Homebrew's OpenSSL 4.1.0 only.

What the application supplies or decides:

- Keys, certificates and tokens. Everything of that kind in this repository is a test fixture from a fixed seed. The
  application makes its own key, keeps the private seed safe, and gets its token from the producer.
- The token's life. The extension verifies tokens and carries its own. Getting a new token before the old one ends
  (the design says at half its lifetime) and passing it with `replaceToken` is the application's work; the node tells
  it when its token is no longer valid.
- Every configuration value. Nothing has a default: the stores, the time bound, the limit on connections and the clock
  choices are the application's to choose.
- A bridge. An application that must reach a TRUST network needs a bridge, and this extension cannot be one. It can
  find a bridge and call it.
- Its own tests. The target `TempusClientTesting` and the driver's `--test-token` and `--test-entry` options are for
  tests; an application does not link the one or use the others.
- Changes. Nothing in the interface is promised to stay the same.
