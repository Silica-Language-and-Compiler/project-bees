# The gossip examples: several clients on one machine, discovering each other

This directory runs the driver applications of the example TEMPUS clients as small TEMPUS networks on one machine. It
shows the part of TEMPUS that a single request does not show: peers that were told one address and one public key
find all the others by gossip.

It describes `tempus/2`, TEMPUS over a PQNoise session, since 2026-12-22 (roadmap D60); the record of the change from
`tempus/1` is [development-plan/semp-pqnoise.md](../../development-plan/semp-pqnoise.md), section 14.12.

All six drivers speak `tempus/2`: the Python, Silica, Swift, Kotlin, C# and Rust drivers.

Everything here is an example. The keys and tokens are TEST ONLY. The identity key of each Python, Swift, Kotlin, C#
and Rust instance and the key of the producer that signs every token are made from fixed seeds that are written in this repository
(`gossip_run.py`, `../python/testing/bees_tempus_testing.py`). Anyone can reproduce them. Never use them for a real
peer.

## The nine networks

| Name | Instances |
| --- | --- |
| `python` | one sentinel and three tempus nodes, all the Python driver (`../python/driver/tempus_peer.py`) |
| `silica` | one sentinel and three tempus nodes, all the Silica driver (`../silica/driver`) |
| `duo` | a Silica sentinel, one Silica tempus node and two Python tempus nodes |
| `swift` | one sentinel and three tempus nodes, all the Swift driver (`../swift/.build/debug/tempus-client`) |
| `kotlin` | one sentinel and three tempus nodes, all the Kotlin driver (`java -jar ../kotlin/build/bees-tempus-client.jar`) |
| `csharp` | one sentinel and three tempus nodes, all the C# driver (`dotnet ../csharp/build/bin/BeesTempusDriver/bees-tempus.dll`) |
| `rust` | one sentinel and three tempus nodes, all the Rust driver (`../rust/target/debug/tempus-client`) |
| `mixed` | a Silica sentinel and six tempus nodes, one of each driver: Silica, Python, Kotlin, Swift, C# and Rust |
| `trio` | the drivers other than Silica's: a Swift sentinel and five tempus nodes, Python, Kotlin, Swift, C# and Rust |

All nine were run on the Mac, and the check of each is recorded. None was run on Linux with the Swift, Kotlin, C# or
Rust driver.

Every instance is a separate process that listens on `127.0.0.1`. The sentinel has port 24800 and the tempus nodes have
24801 to 24803, in `mixed` 24801 to 24806 and in `trio` 24801 to 24805. Only one network runs at a time, because all use these ports.

In every network:

- Each tempus node (token type `tempus_edge`) is given the sentinel's address and the sentinel's public key. A
  `tempus/2` connection is dialed to a key, so an address alone would reach nobody. It is given nothing about the
  other tempus nodes; it learns their addresses and keys from the descriptors that gossip carries.
- Each instance has its own identity, an ML-KEM-1024 key pair, and its own token. The sentinel's token says
  `tempus_sentinel` and the others say `tempus_edge`.
- Each store has capacity 8 and shuffle length 4. The tempus store (`tempus_edge`) ticks every 500 ms, the sentinel
  store every 1000 ms and the bridge store every 5000 ms. A connection is bounded by 3000 ms.
- Every instance reads the system clock. The tokens are valid from 1000 to 4000000000 seconds after 1970.

How an instance gets its identity differs between the Silica driver and the others:

- An instance of the Python, Swift, Kotlin, C# or Rust driver has a key made from a fixed seed. The runner writes it as a
  key file for the run, `.run/NAME-key.pem` (PKCS#8, not encrypted), with the Python example's test support, and each
  of the five drivers reads that file. Its peer id is the same on every run.
- An instance of the Silica driver has its identity made by a provisioning run of the driver, in a directory of its
  own, `../silica/driver/nodes/LABEL`. PQC_encrypt, the Silica extension that supplies the node's cryptography, keeps
  the identity in a key store in that directory, and the runner has the identity forgotten when the run ends. Its
  peer id is new in every run, so the check does not print it.

The runner is the producer of the example: it signs every instance's token with the test producer's ML-DSA-87 key.

## What you need

Each driver needs what its own README lists:

- Python 3 with the `cryptography` package, 50.0.2 or later, the first release with ML-KEM-1024 and ML-DSA-87. The
  runner needs it for every network, because it makes the test keys and tokens with the Python example's test support.
- For `silica`, `duo` and `mixed`: the Silica compiler, and PQC_encrypt, which `make ext` at the top of the repository
  installs. On Linux PQC_encrypt keeps the keys of its key store in a TPM 2.0, and the Makefile gives the run a
  software TPM of its own (`ext/PQC_encrypt/tools/swtpm.sh`). [What is required to use
  BEES](../../contract/what-is-required-to-use.md) lists what a Silica node needs on each platform.

- For `swift`, `mixed` and `trio`: Apple's Command Line Tools (Swift) and the installed OpenSSL
  ([../swift/README.md](../swift/README.md)).
- For `kotlin`, `mixed` and `trio`: `kotlinc`, a JDK of release 27, and at run time the installed OpenSSL's `libcrypto`
  ([../kotlin/README.md](../kotlin/README.md)).
- For `csharp`, `mixed` and `trio`: the .NET SDK 11 and OpenSSL 4.1.0 or later ([../csharp/README.md](../csharp/README.md)).
  When `dotnet` is not on the `PATH`, give `make` the variable `DOTNET=/path/to/dotnet`, or set the environment
  variable `DOTNET_ROOT` to the SDK's directory; this is how `../csharp/Makefile` finds it too.
- For `rust`, `mixed` and `trio`: `cargo` and `rustc`, and the installed OpenSSL ([../rust/README.md](../rust/README.md)).

A network whose driver cannot be built fails and says what is missing. Nothing is skipped. So `make integrate` and
the trial fail on a machine that lacks one of the six.

## How to run it

From this directory:

```
make python      # or silica, swift, kotlin, csharp, rust: build that driver, then run its network
make duo         # build the Python and Silica drivers, then run the network of the two
make mixed       # build the six drivers, then run the network of the six
make trio        # build the five drivers other than Silica's, then run their network
make start       # all nine, one after the other
```

`SILICA_COMPILER`, `KOTLINC`, `JAVA` and `DOTNET` may be given on the make command line. The Silica driver takes the
longest to build; no build was timed for this document. A network runs for at least six seconds.

Four of the languages' own directories also run their network: `make -C ../python gossip`,
`make -C ../silica/driver gossip`, `make -C ../swift gossip` and `make -C ../kotlin gossip`.

As a trial, from the top of the tree:

```
tools/run_all_trials.sh --local-only --only c7_tempus_gossip
```

The trial is `trials/c7_tempus_gossip`. It builds the six drivers, runs the nine networks and compares each check
with the recorded one.

## What a run prints

The runner prints a check. This is the recorded check of the `duo` network. Its lines are the program's output and
keep the program's words: "edge" there is a tempus node, and "edge store" the tempus store:

```
TEMPUS gossip example `duo`: 4 instances on 127.0.0.1, one network; every edge was given the sentinel's address and public key only
  s   tempus_sentinel  silica driver  identity sentinel  (made for this run)  127.0.0.1:24800
  e1  tempus_edge      silica driver  identity node      (made for this run)  127.0.0.1:24801
  e2  tempus_edge      python driver  identity other     61b827134497970c     127.0.0.1:24802
  e3  tempus_edge      python driver  identity x1        1cf1426431d94421     127.0.0.1:24803
s learned of, in its edge store: e1 e2 e3
e1 learned of, in its edge store: e2 e3; in its sentinel store: s
e2 learned of, in its edge store: e1 e3; in its sentinel store: s
e3 learned of, in its edge store: e1 e2; in its sentinel store: s
every instance learned of every edge: yes
every edge learned of the sentinel: yes
every instance merged a shuffle of its edge store that it started: yes
no shuffle failed while all instances ran: yes
every instance ran until it was stopped: yes
```

The sixteen hex digits in the line of a Python instance are the beginning of its peer id, the SHA-512 of its public
key; a Swift, Kotlin, C# or Rust instance shows the same there. A Silica instance shows `(made for this run)` in that place.

The check is the same on every run, so it is what the trial compares. Each instance's own output is in
`.run/NAME.LABEL.out`, for example `.run/duo.e3.out`. That output shows the join, every tick and every peer as it
is learned. It depends on timing and on random draws, so it differs from run to run and is not compared.

## How the runner knows what an instance has learned

Every driver prints `learned STORE ID16 HOST:PORT` when it first sees a peer in one of its stores.

- The Python library calls its driver at the moment a store's view changes. The Swift, Kotlin, C# and Rust drivers print
  the line the first time a peer appears in a view their node reports (the README of each says so).
- The Silica driver cannot be called at that moment: BEES's node library has no call that returns a store, by design.
  Its application asks instead, as any admitted peer may. Every 700 ms it sends its own peer a `sample` request over
  loopback, dialed to its own public key, for the tempus, sentinel and bridge store in turn, and prints each peer it
  had not seen. So a Silica instance shows a peer a little later than it learned of it.

The runner also reads the lines `tick STORE: shuffle with ID8 at HOST:PORT`, which every driver prints. A peer named
there is one the instance holds in that store, because it dials only what its store holds.

The runner stops the network when nothing is left to learn, every instance has merged a shuffle that it started, and
six seconds have passed. It fails after 90 seconds.

## What the check shows

- A tempus node that knew only the sentinel's address and public key came to hold every other tempus node, with the
  key it needs to dial each of them.
- The sentinel came to hold every tempus node, from their `sample` requests.
- Every instance started a shuffle of its tempus store, was answered, and merged the reply.
- In the `duo` network the two Python tempus nodes joined through the Silica sentinel. So the session, the frames,
  admission and the verification of entries agree between the two implementations at least in that direction: the
  Python example's own session as the dialer, and the Silica node's, which is PQC_encrypt's, as the listener. The
  Silica driver's connections are BEES's own node code.
- No shuffle failed while all the instances were running.

## What the check does not show

- It does not show which peer learned of which other through a shuffle and which through the sentinel's sample. A
  tempus node that joins last is given the earlier tempus nodes by the sentinel at once.
- It does not show that two languages shuffled with each other, or that a Silica instance dialed a Python one.
  Partners are chosen by age and at random. That holds for `mixed` and `trio` too: their checks show that every instance came to
  hold every tempus node and that each merged a shuffle it started, not which pairs of languages met.
- It does not show a peer leaving, a token expiring, a refused peer, a failed handshake, or a store at its capacity.
  Four peers, or the seven of `mixed`, do not fill a store of capacity 8.
- It does not show a bridge. No instance has a bridge token, so every bridge store stays empty.
- It runs on one machine, on the loopback address, for a few seconds. The checks are recorded for the Mac only.
- The trials that drive a node through every refusal are `trials/c2_tempus_clients` and
  `trials/c7_tempus_node_python`, and for the Swift, Kotlin, C# and Rust nodes `trials/c8_tempus_node_swift`, `trials/c9_tempus_node_kotlin`,
  `trials/c13_tempus_node_csharp` and `trials/c15_tempus_node_rust`. This directory does not repeat them.

## What is in here

| Path | What it is |
| --- | --- |
| `gossip_run.py` | Makes the identities and the tokens of one network, starts its instances, reads their output, stops them, and writes the check. |
| `Makefile` | Builds the drivers and runs the networks. `make integrate` compares each check with its recorded one, and `make record-golden` records them for this platform. |
| `NAME.check.PLATFORM.scout` | The recorded check of each network, one set per platform. Recorded so far: all nine, on the Mac. |
| `.run/` | What the last run wrote: the check and the output of each instance, and the key, public key and token files of the run. It is not kept in the repository. |
