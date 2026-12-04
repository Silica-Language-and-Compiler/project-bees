# The Kotlin extension for TEMPUS

The Kotlin extension lets a program written in Kotlin, or in another language of the Java virtual machine, take part
in a TEMPUS network. TEMPUS is the gossip membership mode of BEES: nodes find each other by exchanging signed records
over mutually authenticated TLS 1.3 connections. The extension has two halves. The client half connects to a node as
an ordinary peer and makes one request. The node half makes the application a member of the network: a node, with
stores of its own, that joins, shuffles, answers and admits as the Silica node of `src/tempus` does.

The directory is a library (`lib/`), a driver application over it (`driver/`) and tests (`test/`). Gossip membership
has one implementation, the node half, `TempusNode` in `lib/Node.kt`. The driver's `gossip` command and the gossip
example run it.

It is a usable example, to be used carefully, as the directory's [README](../README.md) says of every extension. The
section "What care means here" below says what has and what has not been done. Everything it was checked with uses
keys, certificates and tokens made from fixed seeds that are written in this repository. The documents
[What do I need to do to write a TEMPUS client?](../writing-a-tempus-client.md) and
[What do I need to do to write a TEMPUS node?](../writing-a-tempus-node.md) say what a client and a node have to do,
in a form that does not depend on any one language.

## What it is

It uses nothing but the Kotlin standard library and the JDK: the JDK's own TLS for the connection, and the JDK's own
Ed25519 and SHA-512. It has its own writer and reader for the frames, written from the documents named above and from
the ruled design (`development-plan/tempus-design.md`), not from the Python or the Silica code.

The client half can dial a node and it can listen for a node to dial it. On every connection it does the whole
admission: its advert, the check of the peer's advert and token, the binding of the advert to the peer's TLS
certificate, the tempus whitelist rule, the challenge, its own proof of possession and the check of the peer's. It
makes every request a client can make (`sample`, `shuffle`, and `call` and `cast` to a bridge), reads every reply, and
verifies every entry of a reply before it reports the reply as good.

The node half is described in the sections "A node" to "What a node does not cover" below.

The extension does not contain the two test-only frames, `tick` and `clock`, or their answer, `done`. To the client
and to a node they are frames of no kind, and both refuse them. No source file of the extension holds a test key, a
function that makes a token, or a peer that misbehaves.

The files:

- `lib/` is the library. An application would start from these files.
- `lib/Etf.kt` writes and reads the Erlang external term format in three profiles: `TEMPUS`, the subset tempus/1
  frames and the token use; `TERM`, every term BEES's Silica codec carries (tuples, floats, integers of any size,
  byte lists, improper lists, bit strings, maps with keys of any type, and pids, references, ports and funs carried as
  their own bytes); and `TRUST`, TRUST's subset of `TERM`, the terms a Silica bridge accepts
  (`src/trust/bees_trust_frame.silica`): integers of up to 255 magnitude bytes, floats, atoms, binaries, byte lists,
  proper lists, tuples and maps. `TRUST` excludes integers of more than 255 bytes, bit strings, improper lists, and
  pids, references, ports and funs: its writer refuses them and its reader refuses them (`unsupported`, and `bad_tag`
  for a list whose tail is not nil). TRUST's call, cast and result frames may use `TRUST`.
- `lib/Frames.kt` holds the messages, with every bound on their fields, and the structure of a token.
- `lib/Admission.kt` holds the identity (key, certificate, token, listen address) and the client's verifier.
- `lib/Client.kt` holds the TLS setup, `dial`, `Listener`, and `Outcome`, the plain value that says what happened on
  a connection.
- `lib/View.kt` holds the view of one store and the steps of one store for the node half, as pure functions (the
  object `View`) and one small class (`Store`, with its entries `Held`).
- `lib/Clock.kt` holds what one reading of the clock does to a node, as a pure function, and the machine's clock.
- `lib/Config.kt` holds a node's configuration and its refusals.
- `lib/Node.kt` holds the node.
- `lib/Serve.kt` holds what calls between tempus nodes need beside the node: the functions a tempus node exports, the
  bounds its application passes, the per-peer table with the Silica table actor's checks and lines, the forbidden
  guard, and the outcome of a call the node makes.
- `driver/Main.kt` is the driver application: a command line over the library, for one request, for listening and
  for running a node. It is not part of the extension.
- `test/TestMain.kt` holds the tests of the frames and of single connections, and `test/NodeTestMain.kt` the tests
  of the node half. They are run by plain `main` functions, so no
  test library is needed. `test/model_cases.py` writes the cases the node tests read.
- `test/Fixtures.kt` and `test/NodeFixtures.kt` are for the tests and the trials only. The first makes tokens from
  the test producer's fixed seed. The second holds a clock, timers and draws that a test sets by hand. Nothing under
  `lib` or `driver` uses either.

## What an application depends on

`make build` writes `build/bees-tempus.jar`: the compiled extension alone (`lib/*.kt`), with no `main` function, no
test code and no copy of the Kotlin runtime. An application puts that file on its class path beside the Kotlin
standard library, and runs on a JDK of release 27 or later. It needs nothing else. Everything is in the one package
`bees.tempus`. What an application uses of it: `Identity`, `TempusConfig` with `StoreConfig` and `SentinelAddress`,
`TempusNode`, `NodeListener`, `NodeEvent`, `NodeEnvironment`, `ConfigRefused`, and for the client half `dial`,
`Listener`, `Verifier`, `Settings`, `Request` and `Outcome`. The declarations marked `internal` are not for an application.

## What must be installed

Two things, and nothing else. No build tool such as Gradle or Maven is used, and no library is downloaded.

1. The Kotlin compiler, `kotlinc`. Version 2.4.21 was used, installed with Homebrew: `brew install kotlin`.
2. A JDK whose TLS can offer the key exchange group X25519MLKEM768, which every node running TEMPUS requires. OpenJDK 27.0.1.1
   was used. Homebrew installs it as a dependency of `kotlin`, at `/opt/homebrew/opt/openjdk`; it can also be
   installed by itself with `brew install openjdk`. OpenJDK 25.0.2 was tried and cannot be used: its TLS does not have
   that group, so it cannot complete a handshake with a node running TEMPUS. `make` and the trials stop with a message that
   says so when `java` is of a release before 27.

`kotlinc` and `java` must be on `PATH`, and `java` must be that JDK. On macOS, `/usr/bin/java` is a placeholder that
runs the JDK named by `JAVA_HOME`, or one registered with the system, and fails when there is neither. Homebrew does
not register its JDK with the system, so name it:

```
export JAVA_HOME=/opt/homebrew/opt/openjdk
export PATH="$JAVA_HOME/bin:$PATH"
kotlinc -version
java -version
```

The tests and the trial also read files of this repository (the recorded output of other trials, and the TEST ONLY
certificates in `trials/t5_tempus_tls/certs`), and the trial needs what every TEMPUS trial needs: the Silica compiler,
OpenSSL for the nodes, and Python 3 with the `cryptography` package for the Python example client.

## How to build and run

From this directory:

```
make build     # writes build/bees-tempus.jar (the extension alone) and build/bees-tempus-client.jar (with the driver)
make test      # compiles the tests with the extension and runs them
make gossip    # four instances of the driver as one TEMPUS network on this machine
make clean
```

`make build` runs `kotlinc -nowarn -d build/bees-tempus.jar lib/*.kt` for the extension alone, and
`kotlinc -nowarn -include-runtime -d build/bees-tempus-client.jar lib/*.kt driver/*.kt` for the driver. The second
file holds the extension, the driver and the Kotlin runtime, so `java -jar` runs it.

The command line prints its usage when it is run with no arguments. Every option is required unless the usage says it
is optional, because none of the values has a default: the time bound of a connection, the clock difference allowed
and the shuffle length belong to the network the client joins.

```
java -jar build/bees-tempus-client.jar dial 127.0.0.1:24601 \
    --cert CERT.pem --key KEY.pem --token TOKEN.hex --addr 127.0.0.1:24603 \
    --producer-pub HEX --kid k1 --skew 10 --timeout-ms 5000 --shuffle-length 3 \
    sample tempus_edge 3
```

- `--cert` and `--key` are the client's certificate, self-signed over its Ed25519 key, and that key as an unencrypted
  PKCS#8 PEM file. The JDK has no supported way to make such a certificate, so the application's own tooling has to
  make it. The trials' certificates were made by `tools/bees_tempus_certs.py`.
- `--token` is a file that holds the token from the producer as hex digits.
- `--whitelist-cert FILE` may be given any number of times. Each names the certificate of a bridge or a sentinel the
  client accepts. With none, the client accepts no bridge and no sentinel.
- `--now SECONDS` replaces the system clock for the token checks. It exists for the trials, whose tokens are valid at
  fixed times. Without it the client reads the system clock.
- The requests are `sample STORE N`, `shuffle STORE` (which offers the client's own entry at age 0), and
  `call REQ_ID MODULE FUNCTION [INT]...` and `cast REQ_ID MODULE FUNCTION [INT]...` to a bridge.
- `listen HOST:PORT ... --count N` accepts N connections and answers a sample or a shuffle with the client's own
  entry, or with no entries when the store is of another type than the client's token.
- `read-hex HEX SHUFFLE_LENGTH` reads one frame body and says what it is.

The outcome of a connection is printed as one line, for example
`reply sample_reply entries=[0:1fae2ad7f75a0ded] store=tempus_edge peer=b19edad2958934e1 typ=tempus_edge`. The first
word is one of `reply`, `served`, `key_rotated`, `refused` (this client refused the peer; the reason follows),
`closed` (the connection closed with no reply, which is all that a refusal by the peer ever shows, and is also the
ordinary end of a `cast`), `timeout`, `tls_failed` and `unreachable`.

From Kotlin code, the entry points of the client half are `Identity.load`, `Verifier`, `Settings`, `dial` and
`Listener`. The trial's `Walk.kt` uses them the way an application would. `dial(..., expect = id)` (the 64-byte peer id
the caller means to reach) closes after admission and before sending the request when the admitted peer's id differs,
with `refused at=advert` and the reason `not the expected peer` (the outcome's `advert` still says who answered); an id
that is not 64 bytes dials nothing (`unreachable` at `tls`, `the expected peer id is not 64 bytes`).

## The driver's gossip command

`gossip` runs one node of the extension (`TempusNode`), a tempus node or a sentinel as its token says:

```
java -jar build/bees-tempus-client.jar gossip \
    --cert CERT.pem --key KEY.pem --token TOKEN.hex --addr 127.0.0.1:24801 \
    --producer-pub HEX --kid k1 --skew 10 --timeout-ms 3000 \
    --store-edge 8:4:500 --store-bridge 8:4:5000 --store-sentinel 8:4:1000 --join-retry-ms 500:2000 \
    --sentinel 127.0.0.1:24800 --whitelist-cert SENTINEL.pem
```

It listens on the address of `--addr`. A `--sentinel` must have its certificate among the `--whitelist-cert` files,
and a node that is not the first sentinel must be given at least one `--sentinel`. `--now`, when given, is the node's
clock. The node prints its own lines (the clock, the join, each tick, and an audit line for each admission, refusal
and close), and the driver prints a line `learned STORE ID16 HOST:PORT` for each peer the node first holds in a
store. It runs until it is interrupted, or for `--run-ms`, and then prints `known STORE: ID16 ...` for each store.

A node's configuration requires values that the command line does not carry: the limit on accepted connections and
the clock's choices (`clockBack`, `clockBackLimitS`, `clockFail`, `clockReadMs`). The library has no defaults, so the
driver states them in one place near the top of `driver/Main.kt`, as its own choices for the gossip example: 16
accepted connections at once, `follow`, no limit, `continue`, and a reading every 1000 ms. They are not recommendations.
The clock difference `--skew` is given in seconds and passed to the node as `clockSkewMs`.

`make gossip` starts four such instances on this machine, one sentinel and three tempus nodes, and stops them when
every instance has learned of every tempus node. Each tempus node is given the sentinel's address and nothing else.
[The gossip README](../gossip/README.md) says what the printed check means. It needs Python 3 with the `cryptography`
package, because the runner and the test tokens are made with the Python example.

## A node

A node of the extension is a tempus node (peer type `tempus_edge`, role `edge`) or a sentinel. A tempus node is an
ordinary member. A sentinel is a member that others
join through; its certificate is listed in the other nodes' tempus whitelist. The third type, the bridge, is not
provided: a bridge is also a member of a TRUST network, and the extension has no TRUST side. A configuration whose
role is `bridge` is refused. The section "What a node does not cover" says what a bridge would need.

### How an application starts a node

The application supplies three things: its identity, its configuration, and a listener that is told what happens.

The JDK has no supported call that makes an X.509 certificate, so the application's own tooling makes the Ed25519 key
and the certificate that is self-signed over it, once, and the node takes them from files or from values. From files:
`Identity.load(certificateFile, keyFile, token, address)` reads a PEM certificate and an unencrypted PKCS#8 PEM key.
From values: `Identity(certificate, privateKey, token, address)` takes a `java.security.cert.X509Certificate` and a
`java.security.PrivateKey` the application made or read in any way it likes. `token` is the bytes the producer gave
the application. `address` is the text `host:port` that other nodes dial; it is what the node advertises. The
private key stays inside the `Identity` object and the JDK's TLS and signature code. The extension never writes it
to a line or a frame, and keeps no other copy.

```kotlin
import bees.tempus.*
import java.nio.file.Files
import java.nio.file.Path

fun main() {
    val token = Files.readAllBytes(Path.of("token.bin"))                    // from the producer; the application fetched it
    val me = Identity.load(Path.of("node.pem"), Path.of("node-key.pem"), token, "192.0.2.10:7000")
    val sentinel = readCertificate(Files.readAllBytes(Path.of("sentinel.pem")))
    val config = TempusConfig(
        role = "edge", listenAddress = "0.0.0.0", port = 7000,
        sentinels = listOf(SentinelAddress("192.0.2.1", 7000, "s1")),
        edge = StoreConfig(capacity = 20, shuffleLength = 5, tickMs = 10000),
        bridge = StoreConfig(capacity = 8, shuffleLength = 3, tickMs = 30000),
        sentinel = StoreConfig(capacity = 8, shuffleLength = 3, tickMs = 30000),
        producerKid = "k1".toByteArray(), producerKey = Files.readAllBytes(Path.of("producer.pub")),
        whitelist = mapOf("s1" to sentinel),
        shuffleTimeoutMs = 5000, inflightMax = 16, clockSkewMs = 30000,
        clockBack = "follow", clockBackLimitS = null, clockFail = "pause", clockReadMs = 1000,
        joinRetryInitialMs = 1000, joinRetryMaxMs = 60000)
    val node = TempusNode.start(config, me, NodeListener { n, event ->
        when (event) {
            is NodeEvent.OwnTokenInvalid -> { /* fetch a new token, then n.setToken(bytes) */ }
            is NodeEvent.KeyRotated -> { /* the producer has a new key: fetch a token under it, then n.setToken(bytes) */ }
            is NodeEvent.ClockUnreadable -> System.err.println(event.what)
            is NodeEvent.Stopped -> System.err.println(event.why)        // only a new node ends this
            is NodeEvent.ListenFailed -> System.err.println(event.why)
            is NodeEvent.ViewChanged -> {}
        }
    })
    Thread.currentThread().join()                                           // the node runs on its own threads
}
```

The numbers in the example are an example's; none of them is a default. Every parameter of `TempusConfig` must be
written, and the compiler refuses a call that leaves one out. `TempusNode.start` throws `ConfigRefused` and writes
the line `tempus: boot refused: WHY` when a value is outside its bounds or the identity does not fit; nothing is
started then. The node reads the machine's clock itself: no call passes it the time of day.

A running node takes these calls from its application. `setToken(bytes)` passes a new token; the application
refreshes its token at half the token's lifetime. `setProducerKey(kid, key)` passes a new producer key. `sample(store,
n)` gives up to `n` entries of one of the node's stores, drawn at random, which is how an application finds a
bridge or a tempus node to call. `call(store, callee, request)` makes one call or cast (the section "Calls between
tempus nodes" below). `close()` stops the node. `TempusNode.serve` starts a tempus node that also serves calls.

### The configuration

The parameters of `TempusConfig` are the keys of the `tempus` section of `bees.config` (design section 11) in camel
case, with the same meanings and the same bounds. A value outside its bounds is refused with the text
`tools/bees_tempus_conf.py` uses, without the file's name and line, which a value does not have.

| Parameter | Bounds | Meaning |
| --- | --- | --- |
| `role` | `edge`, `sentinel` (`bridge` is refused) | the node's own type, and the type its token must carry |
| `listenAddress`, `port` | an IPv4 literal or a host name; 1 to 65535 | where the node listens |
| `sentinels` | 1 to 16; empty only for a sentinel that is the first | each a host, a port, and the name of its certificate in `whitelist` |
| `edge`, `bridge`, `sentinel` | capacity 1 to 256; shuffle length 1 to 64 and at most the capacity; tick 100 to 3600000 ms | the three stores |
| `producerKid`, `producerKey` | 1 to 64 bytes; 32 bytes | the one current producer key |
| `whitelist` | | by name, the certificate of each bridge and sentinel the node accepts |
| `shuffleTimeoutMs` | 100 to 60000 | one bound for a whole connection, from the dial or the accept to the close |
| `inflightMax` | 1 to 64 | accepted connections at once |
| `clockSkewMs` | 0 to 300000 | the clock difference allowed when a token's time is judged |
| `clockBack` | `follow`, `hold`, `stop` | what a reading of the clock earlier than the node's time does |
| `clockBackLimitS` | 0 to 86400 under `stop`; `null` under the other two, where a number is refused | the greatest step back that `stop` still follows |
| `clockFail` | `continue`, `pause` | what a reading that fails after a good one does |
| `clockReadMs` | 100 to 60000 | how often the clock is read |
| `joinRetryInitialMs`, `joinRetryMaxMs` | 100 to 3600000, the second not below the first | the delays between attempts to join |
| `termDepthMax` | 1 to 128; required when a spec is not `NONE`; `null` otherwise, which means 6 | the nesting limit of a whole `call`, `cast` or `result` frame (design NQ-28); the frames of tempus/1 keep 6 |
| `edgeSpec`, `bridgeSpec`, `sentinelSpec` | `PermissionSpec.NONE` when not given; on a tempus node only `edgeSpec` may be other (NQ-26), on a sentinel none (NQ-27) | what a peer of each type may call on a node that serves calls: `NONE`, `ANY`, or `PermissionSpec.modules(...)`, each module with every function (`null`) or a list of functions and arities |

The last four parameters are the only ones that may be left out, because the design gives each a value when it is
absent: the specs are `none` by default (design 17.4), and a node that serves no call is given 6 for
`term_depth_max`, as `tools/bees_tempus_conf.py` does. The refusals are that tool's, with its words.

Three things differ from the section, and each is a choice the project owner has not ruled on.

- `identity_keyfile`, `identity_certfile`, `whitelist_file` and `whitelist_cert_dir` are not parameters: the
  application passes an `Identity` and the certificates themselves. The address the node advertises is the
  `Identity`'s, which the section does not name.
- A sentinel whose certificate name is not in `whitelist` is refused. The Silica tools do not check this.
- `clockSkewMs` is turned into the whole seconds the node compares tokens with by dividing by 1000 and dropping the
  rest. How the Silica side converts it is not built yet.

The Silica tool refuses a listen address other than `127.0.0.1`, `localhost` and `0.0.0.0` as not built yet. That is
a limit of the Silica carrier, not a rule, and the extension listens on any IPv4 address or host name the JDK binds.
The Silica node refuses an externally driven node on an address that is not loopback; the extension has no such
node, so it has no such refusal.

### Calls between tempus nodes

Since the owner's rulings of 2026-11-30 (design sections 7 and 17.8, OQ-26 and NQ-24 to NQ-29) a tempus node may
`call` and `cast` a function another tempus node's application exported, with TRUST's frames. The extension does
both, as the Silica node does (`src/tempus/bees_tempus_node.part`, `bees_tempus_serve.part`,
`bees_tempus_bridge.silica`), with its checks in its order and its lines.

Serving. `TempusNode.serve(config, identity, listener, functions, limits, handler)` starts a tempus node that serves
calls. `functions` are the `ExportedFunction`s it exports: a module, a function and an arity, the check of the
arguments' types (null, or the reason, such as `bad_variant`), the function itself, and the atoms its arguments may
hold. `limits` is a `ServeLimits`, the record a bridge's application passes (design NQ-29): score limit, table size,
requests per peer per interval and the interval, requests in flight per peer and in total, the call timeout. None
has a default; each is refused above its ceiling (design 17.5) with the line `serve: boot refused: WHY`, as is a
node whose role is not `edge` (`the TEMPUS identity's type is not edge`); `ServeRefused` is thrown. What a peer may
call is the configuration's spec of its type. `handler` is told each admitted call or cast as a `ServedCall` and
answers it exactly once: `result(value)`, `fail(why)`, or `run()`, which runs the exported function in a worker of
its own. There is no fourth answer: a tempus node has no TRUST side. The application may make a call of its own and
answer with its result. Each `ServedCall` also carries `peerId`, the admitted caller's peer id (the SHA-512 of the key
it proved in TLS), and `peerType`, the type its token states, so the application can tell callers apart.

Each call or cast is first walked with `termDepthMax`; one nested deeper is refused (`protocol_error`, `not a request:
too_deep`) and raises the caller's score. Then, in this order, each refusal closing the connection with no reply and
writing one audit line: the caller's score above the limit (`bridge_refused`), the node's requests in flight at
their bound (`bridge_busy`), the caller's (`bridge_inflight`), its rate (`bridge_rate`), TRUST's request check
(`protocol_error` with TRUST's words), the forbidden guard (`forbidden_mfa`), the spec (`permission_denied`), the
function in the table (`permission_denied ... is not in the program`), its arguments' types (`protocol_error ...: args
refused WHY`). An admitted request is `bridge_admitted`, and its end `bridge_done`, `user_code_error` or `timeout`,
with `bridge_score` lines as the score rises or falls. The events keep their `bridge_` names on a tempus node (design
NQ-29): they are the events of the one table, whichever node keeps it. A refusal of an accepted peer by the
connection (a bad token, a failed proof, a malformed frame, a timeout while the peer is waited for) raises that
peer's score too (design NQ-19), on a node that serves calls only.

A node started with `TempusNode.start`, and every sentinel, serves no call. It closes each `call` and `cast` with no
reply and one audit line, `permission_denied` and the `m:f/arity` text (design NQ-25), for example
`[tempus audit] permission_denied peer=224c0c0c5b08df0f erlang:ok/0 a44`; a frame that is no well-formed TRUST
request gets `protocol_error` with TRUST's words, one nested deeper than its `termDepthMax` (6 unless configured)
`not a request: too_deep`. Such a node keeps no score.

Calling. `call(store, callee, request)` sends one call or cast to a peer of the node's tempus store
(`"tempus_edge"`) or bridge store (`"tempus_bridge"`). The callee is taken from `sample(store, n)`; `pickPeer(entries,
draw)` picks one with the application's draw. `request` is TRUST's frame: `termRequestFrame` (the `TRUST` profile),
`requestFrame`, or `Request.Call(..., profile = EtfProfile.TRUST).body()`. The node dials under its own identity and
completes with `CallOutcome.Answered(body)`, a result within its `termDepthMax` from a peer of the store's type
(`readResult(body)` reads it), or `CallOutcome.Closed(why, removed)`. A callee that could not be dialed, failed the
handshake or admission, or timed out is removed from the store (`removed`), as a dead partner is (design NQ-24); one
that closed after the request was sent (a refusal, a failed function, every cast) stays. Nothing is repeated. Only a
tempus node calls, never a sentinel (NQ-26, NQ-27). The node writes the Silica node's lines: `call: to ID8 at ADDR
dN`, `call: ID8 answered dN`, `call: ID8 closed, WHY dN`, `call: ID8 is removed from the STORE store` and `call: not
made: WHY`. The whole call is bounded by `shuffleTimeoutMs`, so set it above the callee's call timeout. A callee is
checked after admission and before the request: when the peer admitted at its address is not the callee (its id is not
`callee.id`), the node closes without sending, completes with `CallOutcome.Closed("not the expected peer", true)`,
removes the callee from the store, leaves the peer that answered as it was, and writes `call: to ID8 at ADDR dN: not
the expected peer (answered by ID8)`.

### What the application is told

The listener is called on the node's own thread, in order, and must return soon. It may call the node's methods.

| Event | When | The Silica node's message |
| --- | --- | --- |
| `OwnTokenInvalid(why)` | a tick found the node's own token not valid any more; ticking has stopped until `setToken` | 80 |
| `KeyRotated(kid)` | a peer answered the node's advert with `key_rotated` and named its current kid | 81 |
| `ClockUnreadable(what)` | the clock could not be read; told once for each failure, not once for each reading | 86 |
| `Stopped(why)` | the clock went back by more than `clockBackLimitS` under `stop`: the node admits nobody and does not tick, for good | 87 |
| `ListenFailed(why)` | the node could not listen on its address | none: the Silica node writes a line |
| `ViewChanged(store, entries)` | after each step that may have changed a store: a join's answer, a tick, an answered shuffle, an insert | none: a Silica test node writes a line |

One difference is deliberate. The Silica node tells its application of `key_rotated` only when the node itself
dialed; when the peer dialed, it writes the audit line and tells nobody. The extension tells its application in both
cases, because the design says that the node reports `key_rotated` to its application.

The node writes the Silica node's lines, word for word: the boot lines, the `join:`, `tick` and `clock:` lines, and
one `[tempus audit]` line for each admission, refusal and close. They go to the standard output, or to the function
given to `NodeEnvironment.system(log)`.

### How it is built inside

All of the node's state belongs to one thread, the node thread: the three stores, the clock state, the node's token
and producer key, the counts of connections, the join. Everything else sends that thread a message: the timers, the
clock reader, the acceptor, each connection and the application's calls. Each connection runs on a virtual thread of
its own with a copy of the values it needs, taken on the node thread when the connection begins; it does the TLS
handshake and the admission, hands an admitted peer's request to the node thread and waits for the answer. No store
is ever touched by two threads, and there is no lock around one.

The clock, the timers and the draws come from a `NodeEnvironment`. `NodeEnvironment.system()` is the machine's
clock, real timers and the platform's secure random source (seven bytes for each draw), and it is the default: an
application passes nothing. A test passes its own clock, timers and draws through the same constructor. That is the
only way a test drives a node. No frame a peer can send sets the clock or causes a tick.

## What a node does, against the design

- The stores (design section 3): capacity, ages to 65535, the oldest entry as partner with a draw to settle a tie,
  the buffer with the node's own entry only in the store of its own type (OQ-5), the merge that prefers the younger
  entry also against an entry just sent (NQ-16), the partner put back at age 0 in a store of another type (NQ-15),
  sent entries put back after a failed shuffle and into what room a merge leaves (OQ-12).
- Joining (section 6): one `sample` for each store to a configured sentinel, the next sentinel when one does not
  answer, retries with a delay that doubles from `joinRetryInitialMs` to `joinRetryMaxMs`, the sentinel kept in the
  node's sentinel store (NQ-12), the request that waits while the clock is paused (ruling 1.d), and a sentinel asked
  again when a tick finds a view empty. A sentinel inserts every peer that samples it, after the sample (NQ-13).
- Shuffles: each store on its own timer, entries whose token has expired dropped before each tick, one connection
  with one deadline (NQ-14), a tick during a shuffle in flight only ages, a failed partner dropped.
- Admission (section 4): the channel binding, the token's structure, kid, time with the skew, `sub`, the tempus
  whitelist rule in both directions (NQ-4), the id hash, the producer's signature, the proof of possession in both
  directions, `key_rotated` with the wait that keeps the frame from a reset, and every entry of a received frame
  verified without contact. The events and the reasons are the Silica node's.
- Limits (section 8): the frame ceiling judged from the length alone, the entry count against the store's shuffle
  length, `inflightMax` with the connection beyond it closed after its handshake (`inflight_refused`), one bound for
  a connection, and the closes `clock_refused` and `clock_stopped`.
- The clock (sections 4 and 10): seconds since 1970 UTC from the machine's clock, read at start and every
  `clockReadMs`; no listening before the first reading; `follow`, `hold`, `stop` with its limit; `continue`, `pause`.
- A node whose own token has expired stops ticking, tells its application and goes on answering (NQ-17).
- Reading a frame: every frame a node receives is walked before its kind is looked at, as the Silica node walks it
  (`bees_trust_frame@check` of `src/trust/bees_trust_frame.silica`, which `src/tempus/bees_tempus_frame.silica` runs
  on every body), with the same checks in the same order and the same reasons, as `structure_reason` of the Python
  example copies it: one map at the top with at most 16 atom keys, none of TRUST's ten frame keys twice, every value a
  term TRUST carries (integers, floats, atoms, binaries, byte lists, proper lists, tuples, maps; anything else is
  `unsupported`, an improper list `bad_tag`), nested at most 6 deep, every atom one the node holds (else
  `unknown_atom`), and nothing after the term. A frame that fails is refused with `not a request: REASON`. So a
  `call` or a `cast` whose args hold tuples or floats is a call or a cast. The nesting limit is 6 for a tempus/1
  frame and the node's `termDepthMax` (ceiling 128) for a `call`, `cast` or `result`, walked in the Silica node's way
  (`bees_tempus_frame@kind_at`): first with 6, then again with the limit (design NQ-28). A tempus/1 frame that passes
  the walk is then read by its kind's decoder, in tempus/1's subset only:
  a `sample` whose `n` is a float passes the walk and is refused by the decoder as `bad_tag`, as the Python node
  refuses it.

- Calls between tempus nodes (section "Calls between tempus nodes" above): serving with the per-peer table, its
  bounds and its score (NQ-19, NQ-23, NQ-29), and calling with the removal of a lost callee (NQ-24).

## What a node does not cover

- The bridge role. A bridge needs a TRUST implementation in Kotlin (mutual TLS 1.3 with pins and the TRUST whitelist,
  the reconnect token, TRUST's frames and its client), a second identity with its own key, and the onward TRUST call
  (design section 17). None of it exists here. The table of exported functions, the forbidden guard, the specs and
  the per-peer table, which a bridge shares with a tempus node that serves calls, are built (`lib/Serve.kt`).
- Calls between tempus nodes were checked between nodes of this extension only (the node tests), not against a
  Silica tempus node: the Silica side is written (design milestone T9) and was not compiled or run when this was
  written. The lines are the Silica code's as read. A `req_id` is read as a binary only; whether the Silica
  language's decode also takes it as a byte list was not checked.
- The Silica table actor's per-request worker decodes the arguments with the declared types of the generated MFA
  table; here `ExportedFunction.checkArgs` is the application's own check, called on the arguments as TRUST's
  subset reads them.
- A frame the walk refuses gets the Silica node's words, since the walk is the Silica node's. A frame that passes the
  walk and is then refused by its kind's decoder gets the words of this extension's tempus/1 reader, which are the
  Python node's (a `sample` whose `n` is a float: `bad_tag`). The Silica node's decoder there is the Silica
  language's own, so its words may differ in cases no trial shows; the verdict is the same.
- A node dials a gossiped address only when it is an IPv4 literal and a port, as the Silica node does. Sentinels may
  be named by host name.
- One refusal of the TLS handshake is worded differently from the Silica node's. A peer whose certificate has a key
  that is not Ed25519 is reported as presenting no certificate (`tls_verify_failed`), where the Silica node says
  `tempus_cert_key`: such a peer's TLS library sends no certificate when the node offers the signature scheme
  ed25519 alone, so the node never sees the key.
- A node says `not a request: unknown_atom` of a frame that names an atom outside the two files
  `src/tempus/bees_tempus.atoms` and `src/trust/bees_trust.atoms`, as a Silica program built without the test unit
  does. The node holds the atoms of those two files as a fixed list in `lib/Node.kt`; when a file gains an atom the
  list must gain it too. A Silica program that holds more atoms says `unknown kind` of some of those frames.
- No trial sends a node a `call` or a `cast` whose args hold a tuple, a float or a byte list. The node's walk
  (described under "What a node does, against the design") reads such a frame as a call or a cast; the unit tests
  show it on literal frames, and the node tests serve and refuse such calls between nodes of the extension.

## What the client checks

On the TLS connection, for both directions: TLS 1.3 only; the group X25519MLKEM768 only; the cipher suites
TLS_AES_256_GCM_SHA384 and TLS_CHACHA20_POLY1305_SHA256 only; the signature scheme ed25519 only; the application
protocol `tempus/1`; a certificate from the peer, whose key is Ed25519 and which is signed by its own key with issuer
equal to subject. No certificate authority is consulted and the certificate's dates are not checked, as the design
rules.

On the peer's advert, in the node's order: the bounds of every field; the binding (the advert's `pub` is the key of the
certificate the peer presented); the token's `kid` (a token under another `kid` is answered with the one `key_rotated`
frame); the time; `sub`; the whitelist rule in both directions; the identifier as the SHA-512 of the key; the
producer's signature over the token's payload bytes as they were received. Then the proof of possession.

On a reply: it is the reply the request calls for; it names the store of the request; a sample's reply holds no more
entries than were asked for; every entry verifies for that store. One entry that does not verify refuses the whole
reply. A `result` must carry the `req_id` of the call.

As a listener: the same admission, then one request. A `shuffle` is given to the application's handler only when its
every entry verifies. A `sample` and a `shuffle` are answered for the same store. Anything else is closed with no reply.

One time bound covers a whole connection. A frame above 131072 bytes is refused from its length alone. When the client
closes a connection it first ends its own sending, then reads until the peer has closed or half a second has passed,
so that a frame it has just sent (a `key_rotated`, a reply) is not lost.

## What the client was checked against

Everything below was run on one machine: macOS on Apple Silicon, with the versions named above. Nothing was run on
Linux.

`make test` runs 47 tests of the frames and of single connections (`test/TestMain.kt`):

- The frames golden of `trials/t2_tempus_frames`. That trial prints every frame and token the Silica frame unit writes
  or deliberately breaks, as hex, with what the Silica reader made of each. The Kotlin client builds the 27 frames and
  tokens that concern a client from the same inputs and gets the same bytes, and it reads every recorded frame and
  gives the same verdict. The test frames `tick` and `clock` and their answer `done` are checked to be refused.
- The codec by itself: round trips, the order of map keys, the integer forms, the reader's refusals. The `TERM`
  profile against bytes as `term_to_binary/1` writes them, both ways, its refusals, and the `TEMPUS` profile still
  refusing every term outside tempus/1. The `TRUST` profile and TRUST's frames refusing what a Silica bridge refuses
  (a pid, a bit string, an improper list, an integer of 256 bytes) with the bridge's reasons, and still carrying
  tuples and floats.
- The TEST ONLY identities of `tools/bees_tempus_ids.py`: the public key, identifier and certificate fingerprint of the
  eight test certificates, and the 112 test tokens, signed here from the same seeds and compared byte for byte.
  Ed25519 signatures are deterministic, so the bytes must be the same.
- The 20 admission cases of `trials/t4_tempus_admission`, with the verdict and the reason the Silica node gave for each.
- The channel binding and the whitelist rule.
- The client against itself over real mutual TLS 1.3 on 127.0.0.1: admission both ways, each request, each cause of
  refusal, `key_rotated` in both directions, replies that must be refused, a peer nobody listens for and a peer that
  never answers.

The trial `trials/c7_tempus_gossip` runs four instances of the driver as one network, and one instance in a network
with the Silica, Python and Swift drivers. Each instance is a node of the extension.

The trial `trials/c6_tempus_kotlin` runs the first 47 tests and then walks the client against real BEES nodes:

- A test node joins through the Kotlin client, which listens as a sentinel. The client samples and shuffles as a
  sentinel and as a tempus node, is dialed by the node for a shuffle, and sees what it answered in the node's stores.
- The node refuses the client for each reason a token can be wrong, and for requests that break a bound. The client
  sees the close and nothing else; the node's own output, which is recorded, says why.
- The client refuses the node when the client's clock says the node's token has expired or is not valid yet, when the
  client holds another producer key as current, and when the whitelist rule is broken.
- The client meets a peer that misbehaves on purpose, in both positions. That peer is the Python example client,
  which can do so. This covers the channel binding, a wrong or missing proof of possession, `key_rotated` each way,
  forged entries, replies that are not what was asked for, oversize frames, silence, and wrong certificates and TLS
  settings.
- A node that is not a test node and reads the machine's clock, met by the client reading the machine's clock too.
- The command line, dialing and listening.

Run it from the BEES root directory with `tools/run_all_trials.sh --local-only --only c6_tempus_kotlin`.

The trial `trials/c11_tempus_bridge_kotlin` walks the client against real bridges: two bridge nodes, each a TRUST
node and a node running TEMPUS in one Silica program, and the TRUST node behind them, the network of
`trials/c3_tempus_bridge` on ports of its own. Its 43 steps show:

- A call answered by each bridge, a call that each bridge's application sends on to the TRUST node, and a cast.
- What a bridge refuses of a tempus node: a function that fails, one that answers after the bridge's timeout, a
  function of a forbidden module, a function the peer type `tempus_edge` may not call, and a tempus node whose score
  is above the bridge's limit. The client sees a close with no reply each time; the bridge's recorded output says why.
- The bridge's bounds: a third request of a tempus node that has two calls in flight, a connection beyond the bridge's
  limit of connections, and the twenty-first request of a tempus node within the hour.
- The whitelist rule for a bridge's certificate, in both directions.
- The bridge's own gossip steps, caused with the test-only `tick` and `clock` frames. The trial tool sends those
  frames with the Python test support, because the extension holds none. The client listens, is dialed by the
  bridge's tick, and sees ages rise, the oldest entry chosen, a younger entry preferred, a partner that does not
  answer forgotten, a second tick that only ages, and an entry whose token expired leave.
- A tempus node finding a bridge by a sample of a bridge store and calling it at the address of the entry.
- The TRUST node quarantining a bridge, the TRUST node stopped, and a bridge stopped: the client sees a close with no
  reply, or `unreachable`, and the other bridge still answers.

`trials/c11_tempus_bridge_kotlin/COVERAGE.md` says, for each row of the behaviour list in section 16.2 of the design,
which step of c6, c9 or c11 reaches it and which rows this client cannot reach. Run the trial from the BEES root
directory with `tools/run_all_trials.sh --local-only --only c11_tempus_bridge_kotlin`.

## What the node was checked against

`make test` also runs the node tests (`test/NodeTestMain.kt`), 43 of them:

- the view and the store: 20623 calls of view functions and 6006 store steps, which are the calls the two
  independent Python models (`tools/bees_tempus_view_model.py`, `tools/bees_tempus_store_model.py`) make to compute
  every line of the goldens of `trials/t0_tempus_view` and `trials/t1_tempus_store`, and 9508 more on generated
  views and stores; each is made again in Kotlin and must give the model's answer;
- the clock: every line of the golden of `trials/t0_tempus_clock` computed again;
- the configuration: the refusals of `tools/test_bees_tempus_conf.py` that a value can show, with their words, and
  five start refusals of `trials/c4_tempus_boot` with the Silica node's line (the sixth, an externally driven node
  on an address that is not loopback, has no counterpart);
- the node's judgement of an entry on the cases of `trials/t4_tempus_admission`, verdict and reason;
- the node's walk on literal frames, with the reasons the Python example's `structure_reason` gives them: a call and
  a cast whose args hold a tuple and a float are a call and a cast; an atom no node holds inside a tuple is
  `unknown_atom`; a pid is `unsupported`; an improper list is `bad_tag`; nesting 7 deep is `too_deep`; a `sample`
  whose `n` is a float passes the walk and its decoder says `bad_tag`;
- the nesting limit of call, cast and result frames (6, 12, 128 and below 6, a `sample` nested 7 under the ceiling),
  TRUST's request check with each of its words, the forbidden guard, the permission spec and `pickPeer`;
- a sentinel and two tempus nodes of the extension in one process, over TLS on 127.0.0.1, with clocks, timers and
  draws the test sets: the tempus nodes are given the sentinel's address only, and each must come to hold the other;
- the configuration of calls (`termDepthMax`, the specs on each role, the start refusal of the depth), the bounds of
  `ServeLimits` with the Silica words, and the refusals of `TempusNode.serve`;
- calls between four nodes of the extension (a sentinel, a tempus node that serves calls with `termDepthMax` 12, one
  that serves none, and a caller): a call answered, a cast, each refusal of the table with its score, depth 12 taken
  and 13 refused, a failed function and the call timeout, the refusals of the node that serves none, the calls not
  made, and a callee that cannot be dialed removed from the caller's store.

The trial `trials/c9_tempus_node_kotlin` runs nodes of the extension and Silica nodes in one network on the Mac. It
shows a Kotlin tempus node joining through a Silica sentinel and a Silica tempus node joining through a Kotlin
sentinel; shuffles
started by each side and answered by the other, in the store of the node's own type and in stores of another type,
with each side's entries in the other's store; a partner that is not there; a good peer and 26 kinds of bad peer
sent to a Silica node and to a Kotlin node, with the audit lines required to be the same, and the inflight limit and
three refusals of the TLS handshake in the same way; a fourth refusal of the handshake that the two word differently; the clock's choices on Kotlin nodes whose clock the trial sets (the hold beginning and ending,
going on with the last reading, the pause with `clock_refused` and the join that waits, the step back that is
followed and the stop with `clock_stopped`); the node's own token expiring and being replaced; `key_rotated` told to
the application; and a Kotlin node that is not a test node, on the machine's clock and its own timers, through
which a Silica node that is not a test node joins, both refusing the `tick` and `clock` frames. It has recorded
output for the Mac only. There is no Kotlin compiler on the Linux machines, so the trial is declared for the Mac in
`trials/c9_tempus_node_kotlin/platforms`, and the trial runner reports it as not applicable on Linux.

Not shown by any test or trial: a clock that cannot be read at start; the retry delay of a join doubling over real
time; a tick that finds a view empty and asks a sentinel again; a listen address that cannot be bound; many
connections at once beyond the inflight test; and a node that runs for longer than a trial.

## What care means here

- No person has reviewed it as production code. What was tested, and by which test or trial, is listed above.
- It was run on one machine, macOS on Apple Silicon, with Kotlin 2.4.21 and OpenJDK 27.0.1.1. It was not run on
  Linux or on another JDK, under load, for a long time, or with its memory measured.
- An application supplies its own key, certificate and token, decides where they are kept, and fetches and refreshes
  the token: the extension does none of that. Every key, certificate and token it was run with is a test fixture.
- The private key is read from an unencrypted file and held in memory by the JDK. Nothing is done to protect it.
- An application chooses every value of `TempusConfig`; none has a default. The driver's choices for the gossip
  example are not recommendations.
- A connection whose peer never closes holds its thread until the connection's bound; a node that is closed leaves
  connections in hand to end by that bound.
- The three choices listed under "The configuration", and the difference in what the application is told of
  `key_rotated`, are not ruled.
- The bridge role is absent. A tempus node that serves calls runs the application's functions on peers' requests:
  what it exports, its spec and its bounds are the application's to choose.

## What the client does not cover

- Against real bridges (`trials/c11_tempus_bridge_kotlin`) every argument and every result was an integer, and the
  bridges' functions were the trial's own. The client's listener does not serve `call` or `cast`.
- The arguments of a call on the command line are integers only, and `Request.Call` and `Request.Cast` write their
  arguments in the `TEMPUS` profile (the bytes the Python example writes) unless given `profile = EtfProfile.TRUST`,
  which writes arguments of any shape in TRUST's subset (`termRequestFrame`). `resultFrame` writes a result whose
  value may be any term of that subset. `dial` sends a call or a cast to a bridge or a tempus node, never to a
  sentinel (refused before sending: "a sentinel serves no call"; design sections 7 and 17.8, NQ-27); a tempus node that
  serves no call closes with no reply. A tempus node calls another through its own node (`TempusNode.call`).
- A `result` is read in the `TRUST` profile when tempus/1's subset refuses it, so its value may be any term of TRUST's
  subset, as the Python example's reader does with its own `TRUST` profile; one that carries an integer of more than
  255 bytes, a bit string, an improper list, a pid, a reference, a port or a fun is refused, as a Silica bridge refuses
  it. Every tempus/1 frame and the token are still read only in tempus/1's subset. The `TERM` and `TRUST` profiles
  were checked against bytes as `term_to_binary/1` writes them, not against a bridge.
- In tempus/1 frames and the token it keeps integers in 64 signed bits. In TRUST's frames an integer may be of up to
  255 magnitude bytes.
- The JDK has no call that reports which key exchange group a handshake used. The client offers one group only, and
  the node's own output shows the group, so the trial shows it; the client cannot check it by itself.
- It does not make keys, certificates or tokens, and does not fetch or refresh a token. A node takes a new token
  from the application through `setToken`.
- The client cannot by itself cause what only the test frames reach (a tick, the node's clock moving). In
  `trials/c11_tempus_bridge_kotlin` the trial tool sends those frames with the Python test support while the client
  listens and asks. A node's own token being replaced, and a tick that finds a view empty, are not reached by the
  client's trials; `trials/c9_tempus_node_kotlin` shows the first on a node of the extension.
- There is no recorded output for Linux, because the Kotlin compiler is not installed on the project's Linux
  machines. The trials are declared for the Mac in their `platforms` files, and the trial runner reports them as not
  applicable on Linux. Run by hand on a machine without the compiler, a trial fails and says that the compiler is
  missing; it does not skip.
