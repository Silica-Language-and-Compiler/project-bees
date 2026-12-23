# TEMPUS extensions

This document describes `tempus/2` since 2026-12-22 (roadmap D60); the record of the change from `tempus/1` is
[development-plan/semp-pqnoise.md](../development-plan/semp-pqnoise.md), section 14.12, and the facts of the
cryptography are in [contract/cryptography.md](../contract/cryptography.md).

**Which extensions speak `tempus/2`: all six, Python, Silica, Swift, Kotlin, C# and Rust.** The Swift, Kotlin, C#
and Rust extensions were converted on 2026-12-22 and were run on macOS on Apple Silicon only; none of the four was
run on Linux.

The extensions in this directory are usable examples. Use them carefully.

TEMPUS is the gossip membership mode of BEES: nodes find each other by exchanging small signed records over mutually
authenticated, encrypted connections. The protocol is named `tempus/2`. A `tempus/2` connection is a PQNoise
session: a Noise handshake whose key exchange is the post-quantum mechanism ML-KEM-1024, with the full name
`Noise_pqIK_MLKEM1024_AESGCM_SHA512` and the prologue `tempus/2`. It has no TLS and no certificate. A peer's identity
is an ML-KEM-1024 key pair; its public key is 1568 bytes and its peer id is the SHA-512 of the public key. A
connection is dialed to a key: a dial needs the address and the public key of the peer, and only the holder of that
key completes the handshake. The producer, the party that decides who may be a member, signs each peer's token with
ML-DSA-87.

A TEMPUS client is a program that connects to a node running TEMPUS as an ordinary
peer and makes requests of it. A node running TEMPUS is a member of the network, with stores of its own. It is a tempus
node (peer type `tempus_edge`, role `edge`: an ordinary member), a sentinel or a bridge. An extension is code in a
language other than Silica that lets an application written in that language be a client or a node.

The extensions exist for two reasons. The first is to test BEES: the trials run them against Silica nodes and Silica
bridges, and require an extension node to answer as a Silica node does, line for line. The second is to be used. An
application may build on the extension for its language, or read it as a worked example when writing its own. The
document [What do I need to do to write a TEMPUS client?](writing-a-tempus-client.md) lists the requirements in a form
that does not depend on any extension or on any one language, and
[What do I need to do to write a TEMPUS node?](writing-a-tempus-node.md) lists what a node has to do beyond a client.

## What "use them carefully" means

- No person has reviewed this code as production code. Each extension's README lists what was tested and by which
  trial, and what was not. That includes the Python extension's own handshake and session,
  `python/lib/bees_tempus_pqnoise.py`.
- What was run over `tempus/2`: the Python extension's unit tests on macOS on Apple Silicon, and the trials `t3`,
  `t6`, `c2`, `c3`, `c19`, `c20` and `c7_tempus_node_python`, which run the Python and Silica extensions against
  Silica nodes and bridges, on macOS on Apple Silicon, Linux x86-64 and Linux AArch64, with recorded outputs that are
  the same byte for byte on the three. The Swift, Kotlin, C# and Rust extensions: their unit tests and their three
  trials each (`c5`, `c8`, `c10`; `c6`, `c9`, `c11`; `c12`, `c13`, `c16`; `c14`, `c15`, `c17`), on macOS on Apple Silicon only, with recorded
  outputs that repeated there. The checks of the gossip example are recorded for the
  Mac only.
- None has had a soak test, a load test or a memory measurement.
- An application supplies its own keys and tokens, and decides how they are stored. The keys
  and tokens of the trials and of the gossip example are test fixtures. Those of the Python extension are made
  from fixed seeds that are written here; anyone can reproduce them. A Silica program's identity is made by a
  provisioning run of the program when a trial or the gossip example runs. The test fixtures are in each extension's
  test support,
  which an application does not link, and each extension
  has a check that its library does not depend on it.
- Code that misbehaves on purpose, and the two frames `tick` and `clock` that only test nodes accept, are in the test
  support and the trials, not in the libraries.
- No extension can be a bridge. A bridge is also a member of a TRUST network, and there is no TRUST implementation in
  these languages.
- The interfaces are not promised to stay the same.

## How each example is laid out

Every example has two parts, in two directories:

- `lib/` is the client library: the files an application would start from. It holds the frames, admission, a single
  connection in both positions (dialing and listening), and the gossip part: the three stores, the shuffle on a timer
  and the join through a sentinel.
- `driver/` is a driver application: a thin program that passes values to the library and prints what it reports.

What is for the trials only is kept out of the library where the language allows it. Each example's README says
where it is.

Each extension has one implementation: a client half and, beneath an application, a node half that behaves as the
Silica node does (a tempus node or a sentinel; none can be a bridge).

Calls between tempus nodes. Since the owner's ruling of 2026-11-30 the design lets a tempus node `call` and `cast` a
function another tempus node's application exported, with TRUST's frames and the checks a bridge makes (design
section 7 and 17.8, OQ-26; the six questions it left, NQ-24 to NQ-29, were ruled the same day). The Silica node
serves such calls and makes them (`src/tempus/bees_tempus_serve.part`, `tempus_node_call`; trial
`trials/c20_tempus_calls`). The Python extension's node does both too; its own tests show it between Python nodes,
and no trial runs it against a Silica node. A node that serves no call refuses `call` and `cast` with the audit line
`permission_denied` and the `m:f/arity` text (design NQ-25), on both kinds of node, which
`trials/c7_tempus_node_python` compares.

`gossip/` runs the drivers. It starts several instances of one language's driver on this machine as one TEMPUS
network, for Python and for Silica, and a network of Silica and Python instances together, and checks that the
instances discover each other. Its [README](gossip/README.md) says how to run it and what its check shows.

## What each directory holds

### python/

- `lib/bees_tempus_*.py` is the Python extension: eight modules an application imports to be a node running TEMPUS (a
  tempus node or a sentinel; not a bridge) or a peer that is not a node. It is written completely in Python, with its own writer and
  reader for the frames, from the design document, and its own handshake and session
  (`lib/bees_tempus_pqnoise.py`), from the Noise Protocol Framework and the paper Post Quantum Noise. It takes
  ML-KEM-1024, ML-DSA-87 and AES-256-GCM from the `cryptography` package, 50.0.2 or later, and does not use Python's
  `ssl` module. The trial `trials/c7_tempus_node_python` runs its nodes and Silica nodes in one network and
  compares their audit lines case by case. Its [README](python/README.md) says what care means for it.
- `driver/tempus_peer.py` is its driver application. Its `gossip` command runs a node from a command line; `gossip/`
  and the trial `trials/c7_tempus_gossip` run it.
- `testing/bees_tempus_testing.py` is the test support: the test-only frames, token making, keys from fixed seeds and
  deliberate misbehaviour. No module an application imports imports it. `bees_tempus_client.py` is a plain name for
  it, the name the trial tools import.
- `test_bees_tempus_client.py` and `test_bees_tempus_node.py` hold the tests. Run them from the BEES root directory
  with `make -C example_tempus_clients/python test`. Some compare with the recorded outputs of the trials
  `t0_tempus_view`, `t0_tempus_clock`, `t1_tempus_store`, `t2_tempus_frames`, `t4_tempus_admission` and
  `c4_tempus_boot`, so those recorded outputs must be current.

### silica/

- `lib/bees_tempus_client.silica` is a pure Silica unit. For each request a client can make it gives the frame to
  send, and it reads the replies. It also builds deliberately wrong frames for the trials. It opens no connection,
  holds no key and reads no file.
- `lib/bees_tempus_client.part` is the active part for single connections: the code that dials, listens and runs
  admission. It is not a unit. The tool `tools/bees_tempus_gen.py` pastes it into the root unit of a client program,
  because Silica requires the place where a carrier is started to be in the root unit. Each connection it makes is
  run by the same connection actor and the same session link every BEES node running TEMPUS uses
  (`src/tempus/dangerous_bees_tempus_conn.silica`, `src/trust/bees_pq_link.silica`), so the
  Silica example shares its session and its admission code with the node. The Python example shares nothing with it.
  A dial is `tempus_client_dial(cl, addr, key, req, cid)`: it takes the public key of the peer dialed.
- The client's identity is kept by PQC_encrypt, the Silica extension that supplies the node's cryptography, in a key
  store, and the program names it by a handle. A provisioning run of the program (`tempus_new_identity`) makes the
  identity and prints its handle, its public key and its peer id.
- `lib/bees_tempus_peer.part` is the gossip part. In Silica the stores, the shuffle timer and the join are BEES's own
  library (`src/tempus`), so this part does not write them again: it starts that library as an ordinary member of a
  network, which reads the system clock and ticks by its own timers.
- `driver/` is the driver application, as a build leaf: the thin program `peer.role`, built as one program,
  `dangerous_gossip`, for every instance. A Silica program here reads no configuration file, so an instance is a
  directory, which holds its key store, and the values the program is told when it starts. Its application asks its
  own peer for samples, through the single-connection part, to print each peer it learns of.
- Its own [README](silica/README.md) says more.

### swift/

- The Swift extension is one package: `lib/TempusClient` (the wire, admission, `dial` and a listener, for a client),
  `lib/TempusNode` (the node, matched to the Silica node: a tempus node or a sentinel, not a bridge), `driver/tempus-client`
  (the command line; its `gossip` command runs a node, as the gossip example does), `driver/tempus-node-example` (an
  application that is a node), `testing/TempusClientTesting` (test fixtures and a clock, timers and draws a test sets;
  no library depends on it, which `make test` checks) and `test/`. Its [README](swift/README.md) says what care means
  for it.
- It builds with Apple's Command Line Tools (Swift 6.4.2 was used) and the OpenSSL installed on the machine, 3.5 or
  later (4.1.0 was used); it needs no Xcode and downloads nothing: the package has no remote dependency. All of its
  cryptography is OpenSSL's `libcrypto` (ML-KEM-1024, ML-DSA-87 verification, SHA-512, HMAC and AES-256-GCM); its
  module map links `crypto` only, and CryptoKit is not used.
- The trial `trials/c5_tempus_swift` runs the client against nodes and against the Python test support; the tool
  `tools/bees_tempus_swift_trial.py` walks its steps. The trial `trials/c8_tempus_node_swift` runs nodes of the
  extension in one network with Silica nodes, and `trials/c10_tempus_bridge_swift` the client against real bridges.
  `gossip/` and the trial `trials/c7_tempus_gossip` run the driver's `gossip` command. All are declared and recorded
  for the Mac only; the extension was not run on Linux.

### kotlin/

- The Kotlin extension, for the Java virtual machine: a client half and a node half (`TempusNode`: a tempus node or a
  sentinel that behaves as the Silica node does; the bridge role is refused) in `lib/`. `driver/Main.kt` is the
  command line; its `gossip` command runs a node, and is the Kotlin member of the gossip example. `test/` holds the
  tests and everything that is for tests only. Its [README](kotlin/README.md) says what care means for it.
- `make build` writes `build/bees-tempus.jar` (the extension alone: no main function, no test code) and
  `build/bees-tempus-client.jar` (with the driver). ML-KEM-1024, AES-256-GCM, SHA-512 and HMAC are the JDK's own, and
  no jar is fetched. It needs the Kotlin compiler and a JDK of release 27 (OpenJDK 27.0.1.1 was used).
- It also needs the installed OpenSSL's `libcrypto` at run time, 3.5 or later (4.1.0 was used), which it calls through
  `java.lang.foreign` for two things: to verify a token's ML-DSA-87 signature, which is made with a context string
  that the JDK's ML-DSA does not take, and to derive the public key of an ML-KEM-1024 private key read from a key
  file.
- The trial `trials/c6_tempus_kotlin` runs the client's tests and then walks the client against nodes and against the
  Python test support. The trial `trials/c9_tempus_node_kotlin` runs the node tests and then nodes of the extension
  in one network with Silica nodes, and `trials/c11_tempus_bridge_kotlin` the client against real bridges. `gossip/`
  and the trial `trials/c7_tempus_gossip` run the driver's `gossip` command. All are declared and recorded for the
  Mac only; the extension was not run on Linux.

### csharp/

- The C# extension, for .NET. Its library (`lib/`) holds the client half and the node half, one implementation: it has
  no second, lighter gossip peer. `driver/` is the command line and an example application that is a node. It needs
  the .NET SDK 11 (11.0.101 was used) and OpenSSL 4.1.0 or later, whose `libcrypto` it calls through P/Invoke for
  ML-KEM-1024 and for ML-DSA-87 verification, because .NET's own `MLKem` and `MLDsa` are not supported on macOS.
  AES-256-GCM, SHA-512 and HMAC are .NET's. It uses no NuGet package. Its own
  [README](csharp/README.md) says what was tried. Its driver's `gossip` command runs a node from a command line; `gossip/` and the trial
  `trials/c7_tempus_gossip` run it.
- The trial `trials/c12_tempus_csharp` runs the client tests and then walks the client half against nodes and against
  the Python test support. The trial `trials/c13_tempus_node_csharp` runs the node tests and then nodes of the
  extension and Silica nodes in one network. The trial `trials/c16_tempus_bridge_csharp` walks the client half against
  two real bridges. All three are declared and recorded for the Mac only; the extension was not run on Linux.

### rust/

- The Rust extension is one Cargo workspace: `lib/tempus` (the one crate an application depends on: the client half
  and the node half, a tempus node or a sentinel that behaves as the Silica node does; the bridge role is refused),
  `driver/tempus-client` (the command line; its `gossip` command runs a node, as the gossip example does) and `driver/tempus-node-example` (an application that is a node),
  `testing/` (test fixtures, a clock, timers and draws that a test sets by hand, and the trial's node program; the
  library does not depend on them, which `make test` checks) and `test/`.
- Its driver's `gossip` command runs a node from a command line; `gossip/` and the trial `trials/c7_tempus_gossip`
  run it.
- It builds with cargo in offline mode and has no dependency outside itself (Rust 1.92.0 was used). The cryptography
  is the `libcrypto` of the OpenSSL installed on the machine, 3.5 or later (4.1.0 was used), called through
  declarations in `lib/tempus/src/ffi.rs`, with no C code. `libssl` is not linked: there is no TLS.
- Its client half has no function that misbehaves on purpose and does not build the test-only `tick` and `clock`
  frames. Its node half reads the machine's clock itself.
- The trial `trials/c14_tempus_rust` runs the client against nodes and against the Python test support. The trial
  `trials/c15_tempus_node_rust` runs nodes of the extension in one network with Silica nodes, and the client against
  two of those. The trial `trials/c17_tempus_bridge_rust` runs the client against two real bridges and a TRUST node.
  All are declared and recorded for the Mac only; the extension was not run on Linux.

## How the trials use them

- `trials/t2_tempus_frames` builds every frame with the Silica unit, in memory. The Python tests build the same frames
  and require the same bytes.
- `trials/t3_tempus_nodes` and `trials/t6_tempus_clock` run nodes that the Python client drives.
- `trials/c2_tempus_clients` runs both clients against nodes, as dialers and as listeners. Its `COVERAGE.md` says
  which behaviour of a node each client reaches.
- `trials/c3_tempus_bridge` runs both clients against bridge nodes. A bridge is a node that is a member of both a
  TEMPUS network and a TRUST network.
- `trials/c19_tempus_bridge_terms` and `trials/c20_tempus_calls` are driven by the Python client: a bridge that
  passes a tempus node's call on to a TRUST node, and tempus nodes that serve and make calls.
- `trials/c7_tempus_node_python` runs nodes of the Python extension and Silica nodes in one network.
- `tools/bees_tempus_trial.py` starts the processes of these trials and walks the Python client through its steps.
  It has each Silica program make its identity in a provisioning run, signs every token as the test producer, and
  tells each program its values when it starts. The Silica client's steps are compiled into small programs in the
  trial directories (the files ending in `.role`).
- `tools/bees_tempus_fixtures.py` uses the Python client to make the admission cases of `trials/t4_tempus_admission`
  when that trial runs. No token is kept in the tree, because an ML-DSA-87 signature is new bytes every time.
- `trials/c7_tempus_gossip` runs the nine networks of `gossip/` and compares each check with a recorded one.
- The Swift, Kotlin, C# and Rust extensions have three trials each, named in their sections above. Each trial has
  its own runner (`walk.py`; `client_walk.py` in `c14_tempus_rust`; `tools/bees_tempus_swift_trial.py` for
  `c5_tempus_swift`), which uses the Python test support as the other side of several steps.

In these trials the Python client's session, its own implementation, meets the session of the Silica node, which is
PQC_encrypt's, in both positions. The Swift, Kotlin, C# and Rust extensions each have their own implementation of the
session too, and their trials run each against Silica nodes and against the Python test support.

The trials also send two frames, `tick` and `clock`, that are for testing only. They are not part of what a client
can use. The code that understands them is in a separate test unit, `src/tempus_test/`, which only a test program
includes in its build. A production node holds no such code and refuses both frames.
