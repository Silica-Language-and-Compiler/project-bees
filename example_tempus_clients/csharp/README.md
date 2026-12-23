# The C# extension for TEMPUS

The C# extension lets a program written in C#, or in another language of .NET, take part in a TEMPUS network. TEMPUS
is the gossip membership mode of BEES: nodes find each other by exchanging signed records over encrypted sessions.
An extension is code in a language other than Silica that lets an application in that language take part. The
extension has two halves. The client half connects to a node as an ordinary peer and makes one request, or listens
and answers one. The node half makes the application a member of the network: a node, with stores of its own, that
joins, shuffles, answers and admits as the Silica node of `src/tempus` does.

It speaks `tempus/2` (roadmap D60, 2026-12-22; the record of the change from `tempus/1` is
[development-plan/semp-pqnoise.md](../../development-plan/semp-pqnoise.md), section 14.12). `tempus/1`, which ran
over TLS 1.3 with Ed25519 certificates, is gone from this extension: it holds no TLS, no certificate and no Ed25519
code any more.

It is a usable example, to be used carefully, as the directory's [README](../README.md) says of every extension. The
section "What stands between this and production use" below says what has and what has not been done, and so what
care means here. Everything it was checked with uses keys and tokens made from fixed seeds that are written in this
repository, or keys made for one run of a trial and thrown away. The documents [What do I need to do to write a
TEMPUS client?](../writing-a-tempus-client.md) and [What do I need to do to write a TEMPUS
node?](../writing-a-tempus-node.md) say what a client and a node have to do, in a form that does not depend on any
one language.

There is one gossip implementation here: the node half, with the client half beneath it, as in every extension of
this directory. The lighter peer is the driver's `gossip` command (the section "The driver's `gossip` command" below):
a thin command over that same node, not a second implementation.

## Three things `tempus/2` asks of an application

- **A connection is dialed to a key.** The session is a PQNoise session,
  `Noise_pqIK_MLKEM1024_AESGCM_SHA512` with the prologue `tempus/2`, over plain TCP. Its handshake cannot begin
  without the public key of the peer, and it completes only with the holder of that key. So an address alone reaches
  nobody: `Client.Dial` takes the peer's address and its key, and a sentinel in a node's configuration is an address
  and a key. The key of a sentinel comes from the application's configuration; the key of any other peer is the `Pub`
  of its descriptor.
- **The identity is an ML-KEM-1024 key pair.** The public key is 1568 bytes and the peer id is its SHA-512. There is
  no certificate. The tempus whitelist is a list of peer ids (in a node's configuration: of public keys, whose peer
  ids the node computes).
- **The producer signs with ML-DSA-87.** A token is the producer's signature of 4627 bytes, made with the context
  string `tempus/2 token`, and then the payload. The producer's public key is 2592 bytes. The extension verifies
  tokens; it never makes one.

## What it is

It uses the .NET base library and one library that is not part of .NET: OpenSSL, version 4.1.0 or later, which it
calls for ML-KEM-1024 (the identity key and the handshake's key exchange) and for verifying ML-DSA-87 signatures. It
calls OpenSSL as a C library through P/Invoke, which is the foreign function interface of .NET. SHA-512, HMAC-SHA-512,
AES-256-GCM and random bytes are the .NET base library's. The extension contains no C code and references no NuGet
package. The section "Why OpenSSL" says why .NET's own ML-KEM and ML-DSA could not be used.

The layout is the one every extension in this directory has:

- `lib/` is the extension: one class library project, `BeesTempus.csproj`, with no `Main` and no test code.
  - `Etf.cs` writes and reads the Erlang external term format in three profiles: `EtfProfile.Tempus`, the default,
    the subset `tempus/2` frames and the token use (maps with atom keys, atoms, binaries, integers of 64 signed bits,
    lists); `EtfProfile.Term`, every term BEES's Silica codec carries (tuples, floats, integers of any size, byte
    lists, improper lists, bit strings, maps with keys of any type, and pids, references, ports and funs carried as
    their own bytes); and `EtfProfile.Trust`, TRUST's subset, the one `src/trust/bees_trust_frame.silica` accepts:
    integers of up to 255 bytes of magnitude, floats, atoms, binaries, byte lists, proper lists, tuples and maps with
    keys of any type, and no big integers beyond 255 bytes, bit strings, improper lists, pids, references, ports or
    funs. TRUST's call, cast and result frames use `Trust`. The header of `Etf.cs` lists the Term profile's tags,
    limits and refusals, which are those of `src/inter_nodal/bees_term_wire.silica`, and what the Trust profile
    refuses besides.
  - `Frames.cs` holds the messages, with every bound on their fields, and the structure of a token.
  - `OpenSsl.cs` declares the OpenSSL functions that are called, and finds the library (`libcrypto` alone).
  - `Crypto.cs` holds SHA-512, random bytes, ML-DSA-87 verification with a context string, ML-KEM-1024
    encapsulation, and `IdentityKey`, an ML-KEM-1024 private key that OpenSSL holds.
  - `PqNoise.cs` holds the session: the handshake in both positions, the sealed messages, link frames, and one
    connection with one deadline. It is about 490 lines and was written from the two documents section 3 of
    `writing-a-tempus-client.md` names and from the Python extension's `bees_tempus_pqnoise.py`.
  - `Admission.cs` holds the identity (key, token, listen address) and the client half's verifier.
  - `Client.cs` holds `Client.Dial`, `Listener`, and `Outcome`, the plain value that says what happened on a
    connection.
  - `View.cs` holds the view of one store and the steps of one store, as pure functions and one small class.
  - `Clock.cs` holds what one reading of the clock does to a node, as a pure function, and the machine's clock.
  - `Config.cs` holds a node's configuration and its refusals.
  - `Node.cs`, `NodeConn.cs` and `Serve.cs` hold the node, one connection of a node, and the table of a node that
    serves calls.
- `driver/` is a program over the library: the command line of the client half, the `gossip` command that runs a
  node, an example application that is a node, and `new-key`, which makes an identity key. It references the library
  and nothing else.
- `testing/` is test support, in a project of its own, `BeesTempusTesting.csproj`: ML-KEM-1024 and ML-DSA-87 keys
  from fixed seeds, a function that makes tokens (it signs, with OpenSSL), and a clock, timers and draws that a test
  sets by hand. The library and the driver do not reference it, and an application must not.
- `test/` holds the tests, a plain console program with no test framework, the tool `model_cases.py` that writes the
  cases the store tests read, and `layering_check.py`.

`build_lock.py`, beside this file, lets one build of the extension run at a time on a machine. Several trials build
the extension into the same `build/` directory, and `dotnet build` does not expect a second build of the same project
at the same moment.

`test/layering_check.py` is run by every build. It fails the build when the library or the driver references the
test support project or any package, when a source file under `lib/` or `driver/` names the test support's namespace,
or when one holds code that only a test has a use for (a token maker, a signing call, a key from a seed, or the
test-only frames `tick` and `clock` as kinds to send or to serve). The extension does not contain the two test-only
frames or their answer, `done`. To the client half they are frames of no kind, and a node refuses them as it refuses
any frame that is not a request.

## What an application depends on

An application references one project, `lib/BeesTempus.csproj`, or the file that project builds,
`build/bin/BeesTempus/BeesTempus.dll`. It needs .NET 11 and OpenSSL 4.1.0 or later on the machine it runs on. It
needs nothing else. Everything is in the namespace `Bees.Tempus`. What an application uses of it: `Identity`,
`IdentityKey`, `TempusConfig` with `StoreConfig` and `SentinelAddress`, `TempusNode`, `NodeEvent`,
`NodeEnvironment`, `ConfigRefused`, and for the client half `Client.Dial`, `Listener`, `Verifier`, `Settings`,
`Request` and `Outcome`. The declarations marked `internal` are not for an application.

## What must be installed

Two things, and nothing else. No package is downloaded.

1. The .NET SDK, release 11. Version 11.0.101 was used. It supplies the compiler, the build tool (`dotnet build`)
   and the runtime (`dotnet NAME.dll`). On the machine everything here was run on, the SDK is in a directory of
   its own that is not on the `PATH`; it is not a Homebrew package (an earlier version of this file said `dotnet`
   was installed with `brew install dotnet`; that is no longer so on that machine). How the Makefiles find it is
   said under "How to build and run".
2. OpenSSL 4.1.0 or later. Version 4.1.0 was used, installed with Homebrew: `brew install openssl@4`. The extension
   refuses an older one the first time it needs it, and says which version it found.

The extension looks for `libcrypto` in this order: the directory an application wrote into
`OpenSsl.LibraryDirectory` before its first use of the extension; the directory in the environment variable
`BEES_OPENSSL_LIB`; `/opt/homebrew/opt/openssl@4/lib` and `/usr/local/opt/openssl@4/lib`, which are where Homebrew
puts it on a Mac; and then the system's own search for `libcrypto.4.dylib` or `libcrypto.so.4`. When it is not found
it says which paths it tried. `libssl` is not loaded: there is no TLS.

The tests and the trials also read files of this repository (the recorded output of other trials), and the trials
need what every TEMPUS trial needs: the Silica compiler, PQC_encrypt (`make ext`) for the Silica nodes, and Python 3
with the `cryptography` package, 50.0.2 or later, for the Python test support.

## Building with no network

No project here references a package, so a build needs nothing from the network. Four things make sure that no
request is made, and the Makefile sets all of them:

- `nuget.config` beside this file removes every package source and every fallback folder, and the build is given it
  with `--configfile`. A restore then has no address to send a request to.
- `Directory.Build.props` sets `NuGetAudit` to false, because the audit asks a package source for its data, and
  `UseAppHost` to false, so that a program is run as `dotnet NAME.dll` and no host executable has to be found.
- The environment variables `DOTNET_CLI_TELEMETRY_OPTOUT=1` and `DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1` turn
  off the SDK's telemetry and its check for workload updates. `DOTNET_NOLOGO=1`, `DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1`
  and `DOTNET_GENERATE_ASPNET_CERTIFICATE=false` turn off what the SDK does the first time it is run.
- `DOTNET_CLI_HOME`, `NUGET_PACKAGES` and `NUGET_HTTP_CACHE_PATH` point under `build/`, so that what the SDK writes
  for itself stays in this directory and out of the home directory.

The `tempus/2` conversion was built in this way, with SDK 11.0.101, and nothing was fetched. What was not done: the
network was not watched while the builds ran. That no request is made rests on there being no package source and on
the settings above.

## How to build and run

From this directory:

```
make build     # checks the layering, then builds the library and the driver into build/bin/
make test      # builds the test support and the tests as well, and runs them
make clean
```

The Makefile, and the Makefiles of the three trials, take the `dotnet` command from the variable `DOTNET`. When it
is not given, they use the `dotnet` on the `PATH`; when there is none there, `dotnet` in the directory the
environment variable `DOTNET_ROOT` names, which is .NET's own variable for where an SDK is installed. For an SDK in
neither place, give the command: `make DOTNET=/path/to/dotnet test`. When no `dotnet` is found the build fails and
says where it looked.

`make build` runs `dotnet build driver/BeesTempusDriver.csproj`, which builds the library first. The driver is
`build/bin/BeesTempusDriver/bees-tempus.dll`. It prints its usage when it is run with no arguments. Every option is
required unless the usage says it is optional, because none of the values has a default: the time bound of a
connection, the clock difference allowed and the shuffle length belong to the network the client joins.

```
dotnet build/bin/BeesTempusDriver/bees-tempus.dll dial 127.0.0.1:25401 --peer-key PEER.pub \
    --key KEY.pem --token TOKEN.hex --addr 127.0.0.1:25403 \
    --producer-pub PRODUCER.pub --kid k1 --skew 10 --timeout-ms 5000 --shuffle-length 3 \
    sample tempus_edge 3
```

- `--key` is the client's identity key, an ML-KEM-1024 key as an unencrypted PKCS#8 PEM file. `new-key KEYFILE
  PUBFILE` makes one: the private key goes into KEYFILE, which only its owner may read, the public key into PUBFILE
  as 3136 hex digits, and the peer id is printed. It writes over no file. The key file is PKCS#8 in its seed form
  (86 bytes before the PEM encoding). OpenSSL's own default is a longer form that also holds the expanded key; the
  extension reads both, but the Python extension's library reads the seed form only, so that is the form written.
- `--peer-key` (for `dial`) is a file that holds the public key of the peer dialed as 3136 hex digits, the form a
  BEES node's provisioning run prints and `new-key` writes.
- `--token` is a file that holds the token from the producer as hex digits.
- `--producer-pub` is a file that holds the producer's ML-DSA-87 public key as 5184 hex digits.
- `--whitelist-key FILE` may be given any number of times. Each names the public key file of a bridge or a sentinel
  the client accepts. For `dial` and `listen`, with none the whitelist rule is not applied at all: the one peer of
  the connection is taken whatever its token's type. Give the keys when the program must tell a bridge or a sentinel
  from a peer that only holds such a token.
- `--now SECONDS` replaces the system clock for the token checks. It exists for the trials, whose tokens are valid at
  fixed times. Without it the client reads the system clock.
- The requests are `sample STORE N`, `shuffle STORE` (which offers the client's own entry at age 0), and
  `call REQ_ID MODULE FUNCTION [INT]...` and `cast REQ_ID MODULE FUNCTION [INT]...` to a bridge.
- `listen HOST:PORT ... --count N` accepts N connections and answers a sample or a shuffle with the client's own
  entry, or with no entries when the store is of another type than the client's token.
- `read-hex HEX SHUFFLE_LENGTH` reads one frame body and says what it is.
- `node KEY=VALUE ...` is the example application that is a node. The usage lists its keys, which are those of the
  configuration below. It prints the node's lines and what the application is told, and ends when its standard input
  says `exit` or ends.
- `gossip OPTIONS` runs a node from command line options. The next section describes it.

The outcome of a connection is printed as one line, for example
`reply sample_reply entries=[0:61b827134497970c] store=tempus_edge peer=2903fe0a51b89b62 typ=tempus_edge`. The first
word is one of `reply`, `served`, `key_rotated` (the peer said that this side's token is under another producer key
than its current one), `refused` (this client refused the peer; the reason follows), `closed` (the connection
closed with no reply, which is all that a refusal by the peer ever shows, and is also the ordinary end of a `cast`),
`timeout`, `handshake_failed` (no session: when dialing, the peer is not the holder of the key dialed) and
`unreachable` (no TCP connection, or a key that is not 1568 bytes, in which case nothing is dialed).

## The driver's `gossip` command

`dotnet build/bin/BeesTempusDriver/bees-tempus.dll gossip OPTIONS` makes the program a member of a TEMPUS network,
with the options and the output that the Python driver's `gossip` command has. It is a thin command over the
library's node (`TempusNode`): it builds a `TempusConfig` and an `Identity` from its options, starts the node, and
prints. There is no second gossip implementation behind it.

- The options are those of `dial` without `--peer-key` and `--shuffle-length`, and `--store-edge`, `--store-bridge`
  and `--store-sentinel` (each `CAPACITY:SHUFFLE_LENGTH:TICK_MS`), `--join-retry-ms FIRST:MAX`,
  `--sentinel HOST:PORT=KEYFILE` (any number; none for a first sentinel) and, optionally, `--run-ms MS`. `--addr` is
  also where the node listens.
- A sentinel is an address and its public key file, because a connection is dialed to a key. A sentinel named is
  accepted: its key is put into the node's whitelist. The `--whitelist-key` files follow it there. The entries are
  named `key1`, `key2` and so on in that order.
- The role is the type the token carries. The skew is `--skew` times 1000 milliseconds.
- `--now SECONDS` gives the node one fixed reading as its clock, through a `NodeEnvironment` with the machine's timers
  and random source. The library takes such an environment on any address; the command takes `--now` on a loopback
  `--addr` only, which is the rule the Silica node keeps for a clock its caller supplies. Without `--now` the node
  reads the machine's clock (`NodeEnvironment.System`).
- It prints the node's own lines and its audit lines as the node writes them, `learned STORE ID16 HOST:PORT` the first
  time a peer appears in a view the node reports, and a line `told: ...` for what the application is told. It runs
  until SIGINT or SIGTERM, or for `--run-ms`, and then prints `known STORE: ID16 ...` for each store, every peer it ever
  learned of, sorted.

A node requires values the command line does not carry. The command states them itself, as the constants `Gossip*` in
`driver/Program.cs`: at most 16 accepted connections at once (`inflightMax`), a clock that goes back is followed
(`clockBack` follow, so no `clockBackLimitS`), a reading that fails after a good one leaves the node going on with its
last reading (`clockFail` continue), and the clock is read every 1000 ms (`clockReadMs`). These are the driver's
choices, the same as the Python driver makes. They are not defaults of the library, which has none, and they are not
recommendations: an application decides each of them for its own network.

The gossip example in `../gossip` and its trial, `trials/c7_tempus_gossip`, run the `gossip` command since
2026-12-22, after this conversion: the network `csharp` (four instances of this driver) and the networks `mixed` and
`trio` (one instance of this driver with instances of the other drivers). The check of each is recorded
for macOS on Apple Silicon only. Before that the command was run by hand once, on 2026-12-22, for nine seconds on one
machine: a C# sentinel, two C# tempus nodes and one tempus node of the Python driver, each with a key that `new-key`
had just made. Every tempus node learned of the two others and of the sentinel, the sentinel learned of the three,
every node merged shuffles, and no node wrote a refusal. That hand run is not recorded anywhere.

## Why OpenSSL

.NET 11 has types for both algorithms, `System.Security.Cryptography.MLKem` and `MLDsa`. On macOS they cannot be
used: with .NET 11.0.101 on this Mac `MLKem.IsSupported` and `MLDsa.IsSupported` are both false, and
`MLKem.ImportEncapsulationKey` and `MLDsa.ImportMLDsaPublicKey` throw `PlatformNotSupportedException`. This was
tried on 2026-12-22 by a small program written for the purpose. Whether they are supported on Linux or Windows was
not tried.

So the extension takes the two algorithms from OpenSSL, which it already depended on for `tempus/1`:

- ML-KEM-1024: `EVP_PKEY_CTX_new_from_name` and `EVP_PKEY_generate` for a new key, `EVP_PKEY_get_raw_public_key`,
  `EVP_PKEY_new_raw_public_key_ex`, `EVP_PKEY_encapsulate` and `EVP_PKEY_decapsulate`, `PEM_read_bio_PrivateKey`
  to read a key file, and `EVP_PKEY_get_octet_string_param` for the key's seed when a key file is written.
- ML-DSA-87 verification: `EVP_DigestVerifyInit_ex` with the parameter `context-string`, then `EVP_DigestVerify`.

SHA-512 (`SHA512`), HMAC-SHA-512 (`HMACSHA512`), AES-256-GCM (`AesGcm`) and random bytes (`RandomNumberGenerator`)
work in .NET on macOS and are used from there. The key derivation of the session is Noise's HKDF, written out over
HMAC-SHA-512 in `PqNoise.cs`.

How OpenSSL is called. `lib/OpenSsl.cs` declares each function with `DllImport` and resolves the library name itself
(`NativeLibrary.SetDllImportResolver`). An `OSSL_PARAM` array, which carries the context string, is declared as a
struct with OpenSSL's layout. OpenSSL never touches the TCP connection. The connection is a
`System.Net.Sockets.Socket`, and `lib/PqNoise.cs` keeps every wait on it under the one deadline of the connection.

The paper Post Quantum Noise describes a hardening, SEEC, that mixes a long-term secret into the randomness of an
encapsulation. It changes nothing on the wire. This extension does not do it, as the Python extension does not; its
randomness is OpenSSL's.

## A node

A node of the extension is a tempus node (peer type `tempus_edge`, role `edge`) or a sentinel. A tempus node is an
ordinary member. A sentinel is a member that others
join through; its public key is in the other nodes' configuration, and its peer id is in their tempus whitelist. The third type, the bridge, is not
provided: a bridge is also a member of a TRUST network, and the extension has no TRUST side. A configuration whose
role is `bridge` is refused. The section "What a node does not cover" says what a bridge would need.

### How an application starts a node

The application supplies three things: its identity, its configuration, and a function that is told what happens.

The identity is an ML-KEM-1024 key. `IdentityKey.Generate()` makes a new one, `key.WritePem(path)` writes it as an
unencrypted PKCS#8 PEM file that only its owner may read, and `IdentityKey.FromPemFile(path)` reads such a file (the
driver's `new-key` command does the first two). `key.Pub` is the 1568 bytes of the public key: what the producer
issues the token for, and what other peers dial. `Identity.Load(keyFile, token, address)` reads the key file.
`token` is the bytes the producer gave the application. `address` is the text `host:port` that other nodes dial; it
is what the node advertises. The private key stays inside the `IdentityKey` object, which hands it to OpenSSL only.
The extension never writes it to a line or a frame, and has no call that returns its bytes; the one place it leaves
the object is the file `WritePem` writes.

```csharp
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Threading;
using Bees.Tempus;

static class Example
{
    static void Main()
    {
        byte[] token = File.ReadAllBytes("token.bin");               // from the producer; the application fetched it
        var me = Identity.Load("node-key.pem", token, "192.0.2.10:7000");
        byte[] sentinel = Convert.FromHexString(File.ReadAllText("sentinel.pub").Trim());   // its ML-KEM-1024 public key, 1568 bytes
        var config = new TempusConfig(
            role: "edge", listenAddress: "0.0.0.0", port: 7000,
            sentinels: new[] { new SentinelAddress("192.0.2.1", 7000, "s1") },
            edge: new StoreConfig(20, 5, 10000), bridge: new StoreConfig(8, 3, 30000), sentinel: new StoreConfig(8, 3, 30000),
            producerKid: Encoding.UTF8.GetBytes("k1"), producerKey: Convert.FromHexString(File.ReadAllText("producer.pub").Trim()),   // ML-DSA-87, 2592 bytes
            whitelist: new[] { new KeyValuePair<string, byte[]>("s1", sentinel) },
            shuffleTimeoutMs: 5000, inflightMax: 16, clockSkewMs: 30000,
            clockBack: "follow", clockBackLimitS: null, clockFail: "pause", clockReadMs: 1000,
            joinRetryInitialMs: 1000, joinRetryMaxMs: 60000);
        var node = TempusNode.Start(config, me, (n, e) =>
        {
            switch (e)
            {
                case NodeEvent.OwnTokenInvalid x: /* fetch a new token, then n.SetToken(bytes) */ break;
                case NodeEvent.KeyRotated x: /* the producer has a new key: fetch a token under it, then n.SetToken(bytes) */ break;
                case NodeEvent.ClockUnreadable x: Console.Error.WriteLine(x.What); break;
                case NodeEvent.Stopped x: Console.Error.WriteLine(x.Why); break;       // only a new node ends this
                case NodeEvent.ListenFailed x: Console.Error.WriteLine(x.Why); break;
                case NodeEvent.ViewChanged x: break;
            }
        });
        Thread.Sleep(Timeout.Infinite);                              // the node runs on its own threads
    }
}
```

The numbers in the example are an example's; none of them is a default. The constructor of `TempusConfig` has no
optional parameter but the last four (the three permission specs, `none` when left out as in `bees.config`, and
`termDepthMax`, below), so the compiler refuses a call that leaves out any other. `TempusNode.Start` throws `ConfigRefused` and
writes the line `tempus: boot refused: WHY` when a value is outside its bounds or the identity does not fit; nothing
is started then. The node reads the machine's clock itself: no call passes it the time of day.

A running node takes these calls from its application. `SetToken(bytes)` passes a new token; the application
refreshes its token at half the token's lifetime. `SetProducerKey(kid, key)` passes a new producer key.
`Sample(store, n)` gives up to `n` entries of one of the node's stores, drawn at random, which is how an application
finds a bridge or a tempus node to call. `ViewOf(store)` gives the whole view of one store. `Call(store, callee,
frame)` makes one call or cast (next section). `Dispose()` stops the node.

### Calls between tempus nodes

Built after the owner's rulings of 2026-11-30 (OQ-26 and NQ-24 to NQ-29; design sections 7, 9 and 17.8; milestone T9),
matching the Silica node: the order of the checks, the words and the audit lines are those of
`src/tempus/bees_tempus_node.part` and `src/tempus/bees_tempus_bridge.silica`.

- A node started with `TempusNode.Start` serves no call, and neither does a sentinel. An admitted peer's `call` or
  `cast` is closed with no reply and the line `[tempus audit] permission_denied peer=ID16 M:F/A aN` (ruling NQ-25),
  or `protocol_error` with TRUST's words when the frame is no well-formed request (`t is not call or cast, or ver is
  not 1`, `req_id missing or not 1 to 16 bytes`, `m or f is not an atom`, `a is not an arity`, `args is not a list of
  a elements`, `opts is not a map`). Nothing is scored and no guard is applied.
- Every `call` and `cast` is first walked with the node's `term_depth_max` (ruling NQ-28): the connection walks every
  frame with 6, and only when that says `too_deep` walks it again with the ceiling 128 and takes it when it is a call,
  cast or result; the node then walks a call or cast with its own limit (`NodeChecks.KindAt`). A frame nested deeper
  is refused `protocol_error`, `not a request: too_deep`. The frames of `tempus/2` keep the literal 6.
- `TempusNode.Serve(config, identity, table, limits, listener)` starts a tempus node (role `edge`) that serves calls
  as a bridge does. `table` is a `CallTable` of `ExportedFunction`s (module, function, arity, an optional check of
  the decoded arguments, and the function BEES runs), with the atoms the node holds besides tempus/2's and TRUST's.
  `limits` is a `ServeLimits` (score limit, table size, rate and its interval, in flight per peer and in total, call
  timeout): the application's values, no defaults, each refused above the ceilings of design 17.5 (ruling NQ-29); a
  refusal, or a role other than `edge`, writes `serve: boot refused: WHY` and throws `ServeRefused`. The checks, in
  the bridge's order: score, in flight in total, in flight per peer, rate, TRUST's request check, the forbidden guard
  (`ForbiddenGuard`), the configuration's `edgeSpec` for a peer of type `tempus_edge` (a bridge or a sentinel may call
  nothing: ruling NQ-26), the function in the table, its arguments. An admitted request reaches the listener as
  `NodeEvent.CallRequest`, which the application answers exactly once with `Result(value)`, `Fail(why)` or `Run()`,
  within the call timeout. Each `CallRequest` also carries `PeerId`, the admitted caller's peer id (the SHA-512 of the
  key it proved in the handshake), and `PeerType`, the type its token states, so the application can tell callers apart. The
  connections' refusals of an admitted peer raise its score as on a bridge (ruling
  NQ-19). The audit events keep their bridge names (`bridge_admitted`, `bridge_score`, `bridge_done` and the others:
  ruling NQ-29). No error body is sent.
- `Call(store, callee, frame)` makes one call or cast to a peer of the node's `tempus_edge` or `tempus_bridge` store:
  the application samples the store (`Sample`), picks an entry (`TempusNode.PickPeer(sample, draw)`) and passes a
  frame (`Frames.TermRequestFrame`). The node dials under its own identity, to the key in the callee's descriptor, and
  returns a `CallOutcome`: answered with
  the result, or closed with this node's own word for why. A callee that could not be dialed, failed the handshake or
  admission, or timed out is removed from the store and nothing is repeated (ruling NQ-24); one that closed after the
  request was sent stays. Only a tempus node calls, never a sentinel. The lines are the Silica node's: `call: to ID8
  at ADDR dN`, `call: ID8 answered dN`, `call: ID8 closed, WHY dN`, `call: ID8 is removed from the STORE store`,
  `call: not made: WHY`. A call reaches the callee or nobody: when another node answers at the callee's address, it
  does not hold the callee's key, the handshake fails, and the node closes with `connect_failed` and removes the
  callee; the other node learns nothing of the call (its audit line is `pq_refused`). The node also checks, after
  admission and before the request, that the admitted peer's id is the callee's (`not the expected peer`); with a
  session that only the holder of the callee's key can complete, no test can make that check fail any more.

### The configuration

The parameters of `TempusConfig` are the keys of the `tempus` section of `bees.config` (design section 11) in the
casing of C#, with the same meanings and the same bounds. A value outside its bounds is refused with the text
`tools/bees_tempus_conf.py` uses, without the file's name and line, which a value does not have.

| Parameter | Bounds | Meaning |
| --- | --- | --- |
| `role` | `edge`, `sentinel` (`bridge` is refused) | the node's own type, and the type its token must carry |
| `listenAddress`, `port` | an IPv4 literal or a host name; 1 to 65535 | where the node listens |
| `sentinels` | 1 to 16; empty only for a sentinel that is the first | each a host, a port, and the name of its public key in `whitelist`: a sentinel is an address and a key |
| `edge`, `bridge`, `sentinel` | capacity 1 to 256; shuffle length 1 to 64 and at most the capacity; tick 100 to 3600000 ms | the three stores |
| `producerKid`, `producerKey` | 1 to 64 bytes; 2592 bytes | the one current producer key (ML-DSA-87) |
| `whitelist` | each key 1568 bytes | by name, the ML-KEM-1024 public key of each bridge and sentinel the node accepts, in the order the audit lines count entries in; an entry's peer id is the SHA-512 of its key |
| `shuffleTimeoutMs` | 100 to 60000 | one bound for a whole connection, from the dial or the accept to the close |
| `inflightMax` | 1 to 64 | accepted connections at once |
| `clockSkewMs` | 0 to 300000 | the clock difference allowed when a token's time is judged |
| `clockBack` | `follow`, `hold`, `stop` | what a reading of the clock earlier than the node's time does |
| `clockBackLimitS` | 0 to 86400 under `stop`; `null` under the other two, where a number is refused | the greatest step back that `stop` still follows |
| `clockFail` | `continue`, `pause` | what a reading that fails after a good one does |
| `clockReadMs` | 100 to 60000 | how often the clock is read |
| `joinRetryInitialMs`, `joinRetryMaxMs` | 100 to 3600000, the second not below the first | the delays between attempts to join |
| `edgeSpec`, `bridgeSpec`, `sentinelSpec` | `PermissionSpec.None` (the default), `Any`, or `Modules(...)`; on an edge only `edgeSpec` may be other than none, on a sentinel none of the three | what an admitted peer of each type may call on a node started with `Serve` |
| `termDepthMax` | 1 to 128; required when a spec is not none; `null` otherwise, which is 6 | the nesting limit of a whole call, cast or result frame |

Four things differ from the section. The last three are choices the project owner has not ruled on.

- The specs are values (`PermissionSpec`) rather than the text forms of `bees.config`; a spec written as a map
  is not read here.
- `identity_keyfile`, `whitelist_file` and `whitelist_key_dir` are not parameters: the application passes an
  `Identity` and the public keys themselves, and `producerKey` is the key's bytes, not the name of a file. The
  address the node advertises is the `Identity`'s, which the section does not name.
- A sentinel whose key name is not in `whitelist` is refused, as `tools/bees_tempus_conf.py` refuses it, in other
  words (`names no public key of the tempus whitelist`).
- `clockSkewMs` is turned into the whole seconds the node compares tokens with by dividing by 1000 and dropping the
  rest. How the Silica side converts it is not built yet.

The Silica tool refuses a listen address other than `127.0.0.1`, `localhost` and `0.0.0.0` as not built yet. That is
a limit of the Silica carrier, not a rule, and the extension listens on any IPv4 address or host name that .NET
binds. The Silica node refuses an externally driven node on an address that is not loopback; the extension has no
such node, so it has no such refusal.

### What the application is told

The function is called on the node's own thread, in order, and must return soon. It may call the node's methods.

| Event | When | The Silica node's message |
| --- | --- | --- |
| `OwnTokenInvalid` with `Why` | a tick found the node's own token not valid any more; ticking has stopped until `SetToken` | 80 |
| `KeyRotated` with `Kid` and `Dialed` | a peer answered the node's advert with `key_rotated` and named its current kid | 81, when the node had dialed |
| `ClockUnreadable` with `What` | the clock could not be read; told once for each failure, not once for each reading | 86 |
| `Stopped` with `Why` | the clock went back by more than `clockBackLimitS` under `stop`: the node admits nobody and does not tick, for good | 87 |
| `ListenFailed` with `Why` | the node could not listen on its address | none: the Silica node writes a line |
| `ViewChanged` with `Store` and `Entries` | after each step that may have changed a store: a join's answer, a tick, an answered shuffle, an insert | none: a Silica test node writes a line |

One difference is deliberate and not ruled. The Silica node tells its application of `key_rotated` only when the node
itself dialed; when the peer dialed, it writes the audit line and tells nobody. The extension tells its application
in both cases, because the design says that the node reports `key_rotated` to its application, and the event's
`Dialed` says which case it is. The Python extension also tells the application in both cases. In `tempus/2` a
peer's `key_rotated` arrives where its next frame was due: a node that dialed reads it in place of the reply, a node
that was dialed in place of the request.

The node writes the Silica node's lines, word for word: the boot lines, the `join:`, `tick` and `clock:` lines, and
one `[tempus audit]` line for each session, admission, refusal and close. They go to the standard output, or to the function
given to `NodeEnvironment.System(log)`. No line holds a private key, a token or a time of day.

An audit line about a connection names the proven peer. `peer=` is the first 16 hex digits of the SHA-512 of the
ML-KEM-1024 key that the handshake proved the other side holds: on an accepted connection the initiator's static
key, on a dialed connection the key that was dialed. The node has that id before it reads the peer's advert, and it
never prints an id that an advert, a descriptor or a frame claims, so a caller cannot put another peer's id into the
node's lines. `peer=-` stays where no handshake has completed (`pq_refused`, `pq_handshake_timeout`), on
`pq_established`, and on `inflight_refused`, `clock_refused` and `clock_stopped`. A line about a gossiped entry or
about the table of scores names the entry it is about. The Silica node and the Python node follow the same rule.

### How it is built inside

All of the node's state has one owner: one thread, the node thread. The state is the three stores, the clock state,
the node's token and producer key, the counts of connections, and the join. The node thread takes one action after
another from a queue that only it reads. Everything else puts an action on that queue: the timers, the acceptor, each
connection and the application's calls. Each connection runs on a thread of its own with a copy of the values it
needs (the node's identity and token, the kid, the producer key, the node's time, the skew, the whitelist, the entry
bound and the deadline), taken on the node thread when the connection begins. It does the handshake and the
admission, hands an admitted peer's request to the node thread and waits for the answer. No store is ever touched by
two threads, and there is no lock around one.

A connection is counted at the TCP accept, on the node thread, and the choice to close it for the clock's state or
for the inflight limit is made there. Its handshake is completed all the same, and the audit line is written
after it. The count falls when the connection has ended, before the close that waits for the peer to read.

The clock, the timers and the draws come from a `NodeEnvironment`. `NodeEnvironment.System()` is the
machine's clock, real timers and the system's secure random source (seven bytes for each draw), and it is what an
application gets when it passes nothing. A test passes its own clock, timers and draws through the same parameter.
That is the only way a test drives a node. No frame a peer can send sets the clock or causes a tick.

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
  with one deadline (NQ-14), a tick during a shuffle in flight only ages, a failed partner dropped. A gossiped
  address is dialed only when it is an IPv4 literal and a port, as the Silica node does.
- Admission (section 4; `semp-pqnoise.md` 14.12): the channel binding to the key of the handshake, the token's
  structure, kid, time with the skew, `sub`, the tempus whitelist rule in both directions (NQ-4), the id hash, the
  producer's signature with its context string, `key_rotated` with the wait that keeps the frame from a reset, and
  every entry of a received frame verified without contact. There is no proof of possession of its own: the session
  is the proof. The events and the reasons are the Silica node's, as its recorded outputs show them.
- Limits (section 8): the frame ceiling judged from the length alone, an accepted shuffle bounded by the greatest of
  the three shuffle lengths at the connection and by the store's own at the store, `inflightMax` with the connection
  beyond it closed after its handshake (`inflight_refused`), one bound for a connection, and the closes
  `clock_refused` and `clock_stopped`.
- The session as the Silica node has it: a listening node answers message 1 with message 2 and then reads the
  dialer's first sealed message before it treats the key of message 1 as the peer's, writes `pq_established`, or
  sends anything; a handshake message or a sealed message that is not accepted is `pq_refused`; a handshake not
  finished within the connection's bound is `pq_handshake_timeout`; a connection that ends before its first sealed
  message leaves no audit line. A node's own token is the payload of the message 1 it sends, and it does not look at
  the payload of a message 1 it receives.
- The clock (sections 4 and 10): seconds since 1970 UTC from the machine's clock, read at start and every
  `clockReadMs`; no listening before the first reading; `follow`, `hold`, `stop` with its limit; `continue`, `pause`.
- A node whose own token has expired stops ticking, tells its application and goes on answering (NQ-17).
- Reading a frame: every frame a node receives is walked before its kind is looked at, as the Silica node walks it
  (`bees_trust_frame@check` of `src/trust/bees_trust_frame.silica`, which `src/tempus/bees_tempus_frame.silica` runs
  on every body), with the same checks in the same order and the same reasons, as `structure_reason` of the Python
  example copies it: one map at the top with at most 16 atom keys, none of TRUST's ten frame keys twice, every value a
  term TRUST carries (integers, floats, atoms, binaries, byte lists, proper lists, tuples, maps; anything else is
  `unsupported`, an improper list `bad_tag`), nested at most 6 deep (a call, cast or result: the node's
  `term_depth_max`, under the ceiling 128), every atom one the node holds (else `unknown_atom`), and nothing after
  the term. A frame that fails is refused with `not a request: REASON`. So a `call` or a `cast` whose args hold
  tuples or floats is a call or a cast, which a node that serves no call refuses with `permission_denied M:F/A` and
  a node started with `Serve` judges as a bridge does. A `tempus/2` frame that passes the walk is then read by its kind's decoder, in the Tempus profile only:
  a `sample` whose `n` is a float passes the walk and is refused by the decoder as `bad_tag`, as the Python node
  refuses it.

The score of a peer (NQ-19, NQ-23) is kept only by a node started with `Serve`: each connection tells its node of
each refusal of an accepted peer, at the stages the Silica connection actor tells them (the id alone, the SHA-512 of the key of the handshake, before the
producer's signature has verified, the descriptor once the peer is admitted; never this node's own failure or
a peer's close), and the node's table raises that peer's score. A node started with `Start` drops it.

## What a node does not cover

- The bridge role. A bridge needs a TRUST implementation in C#: TRUST's own session between pinned keys and the
  TRUST whitelist with its permission specs, TRUST's suspicion and quarantine rules, its frames
  and its client. It needs a second identity with its own key, the table of exported functions with the forbidden
  guard and the permission spec for each peer type, the table of scores for each peer with its bounds from the
  application, the call timeout, and the hand-over of each admitted call to the application (design section 17). None
  of it exists here. What does exist and a bridge could use: the session of `PqNoise.cs`, which is the pattern and
  the algorithms TRUST uses too (what else TRUST's link needs was not looked at for this file), the codec, whose Trust profile writes and reads every
  term TRUST's values use (`Frames.TermRequestFrame`, `Frames.ResultFrame`), and the node's table of a node that
  serves calls (`ServeTable`, the bridge's own checks and score), which a bridge would reuse beside its TRUST side.
- A node that calls but serves no call holds only the atoms of tempus/2 and TRUST: a result that names another atom
  is refused by its walk (`the reply is not a reply frame`). A node started with `Serve` also holds its table's atoms.
- A frame the walk refuses gets the Silica node's words, since the walk is the Silica node's. A frame that passes the
  walk and is then refused by its kind's decoder gets the words of this extension's own reader, which are the
  Python node's (a `sample` whose `n` is a float: `bad_tag`). The Silica node's decoder there is the Silica
  language's own, so its words may differ in cases no trial shows; the verdict is the same.
- A node dials a gossiped address only when it is an IPv4 literal and a port. Sentinels may be named by host name,
  which .NET resolves; the Silica node dials sentinels by IPv4 literal only.
- No trial runs this extension's node serving or making calls (`trials/c20_tempus_calls` runs Silica nodes). The
  unit tests show the table's checks and lines, the walk at each limit and the caller's rule on values, and two of
  them run nodes of the extension that serve and make calls among themselves. No
  trial sends a node a `call` or a `cast` whose args hold a tuple, a float or a byte list.
- A node says `not a request: unknown_atom` of a frame that names an atom outside `src/tempus/bees_tempus.atoms`
  and `src/trust/bees_trust.atoms`, as a Silica program built without the test unit does. A Silica program that
  holds more atoms says `unknown kind` of some of those frames.
- A new token passed with `SetToken` is not judged when it is passed, as in the Silica node; one that is not valid
  shows at the next tick. Only its length is checked at once.

## What the client half checks

On the session, for both directions: the handshake `Noise_pqIK_MLKEM1024_AESGCM_SHA512` with the prologue
`tempus/2`. A dialer completes it only with the holder of the key it dialed. A listener reads the dialer's first
sealed message before it treats the key of message 1 as the dialer's and before it sends anything after message 2.
A sealed message that does not open ends the connection.

On the peer's advert, in the node's order: the bounds of every field, and `ver` 2; the binding (the advert's `pub`
is the key of the handshake); the token's `kid` (a token under another `kid` is answered with the one `key_rotated`
frame); the time; `sub`; the whitelist rule in both directions, when the `Verifier` was given a whitelist; the
identifier as the SHA-512 of the key; the producer's ML-DSA-87 signature, with the context string `tempus/2 token`,
over the token's payload bytes as they were received.

On a reply: it is the reply the request calls for; it names the store of the request; a sample's reply holds no more
entries than were asked for; every entry verifies for that store. One entry that does not verify refuses the whole
reply. A `result` must carry the `req_id` of the call. A call or a cast is sent to a peer admitted with a bridge token or a
tempus node's token, never to a sentinel (refused before sending: "a sentinel serves no call"; design sections 7 and
17.8, NQ-27); a tempus node that serves no call closes with no reply. Where the reply was due the peer may send
`key_rotated`: the outcome is `key_rotated at=reply` with the `kid` the peer named.

As a listener: the same admission, then one request. A `shuffle` is given to the application's handler only when its
every entry verifies. A `sample` and a `shuffle` are answered for the same store. Anything else is closed with no
reply. Where the request was due the peer may send `key_rotated`: the outcome is `key_rotated at=request`.

One time bound covers a whole connection, the handshake included. A frame above 1048576 bytes is refused from its
length alone. A frame is cut into sealed messages of at most 65519 bytes of plaintext, each frame beginning in a
sealed message of its own. When the extension closes a connection it first ends its own sending, then reads until
the peer has closed or half a second has passed, so that a frame it has just sent (a `key_rotated`, a reply) is not
lost; after a `key_rotated` it has sent, it first reads and drops what the peer still sends until the peer closes
or the connection's bound passes.

A `Verifier` made with a whitelist of `null` does not apply the whitelist rule at all. That is for a program that
never treats a peer as a bridge or a sentinel: without the rule any holder of such a token is believed. An empty
whitelist accepts no bridge and no sentinel.

## What it was checked against

Everything below was run on 2026-12-22 on one machine: macOS on Apple Silicon, .NET SDK 11.0.101, OpenSSL 4.1.0.
Nothing was run on Linux or Windows: the .NET SDK is not installed on the project's Linux machines, the three trials
are declared for the Mac only in their `platforms` files, and on a machine without `dotnet` each of them fails and
says so.

`make test` runs the layering check and two test programs.

The client tests, 53 of them:

- The frames golden of `trials/t2_tempus_frames`. That trial prints every frame and token the Silica frame unit
  writes or deliberately breaks, as hex, with what the Silica reader made of each. The extension builds the 23 frames
  and tokens that concern a client from the same inputs and gets the same bytes, and it reads every recorded frame
  and gives the same verdict, for the recorded outputs of the three platforms. The test frames `tick` and `clock`
  and their answer `done`, and the two frames `tempus/1` had for a proof of possession, are checked to be refused.
- The codec by itself: round trips, the order of map keys, the integer forms, the reader's refusals.
- The codec's Term profile (`test/TermProfileTests.cs`, with the byte goldens the other extensions' tests have): 16
  terms against the bytes `term_to_binary/1` writes, both ways; the other encodings of a value read as that value;
  pids, references and funs carried; the reader's refusals with the reasons of `bees_term_wire`; the Tempus profile
  still neither writing nor reading anything outside its subset, with its own reasons; TRUST's call and cast frames
  with arguments of any shape, the Tempus call frame unchanged, and a result whose value is a tuple read as a
  result; the Trust profile and TRUST's frames refusing, both ways, a pid, a bit string, an improper list and an
  integer beyond 255 bytes, with the Silica bridge's reasons (`unsupported`, `bad_tag`).
- The TEST ONLY identities: an ML-KEM-1024 key and the ML-DSA-87 producer key made from fixed seeds are the same on
  every run, and are the keys the Python test support makes from the same seeds (the first 16 bytes of the SHA-512
  of each public key, computed with the Python test support, are written in the test); a new key is written to a
  file that only its owner may read, in the seed form of PKCS#8, and read again; a file that is no key is refused.
- A real token: verified, and refused outside its time, under another `kid`, under another producer key, with one
  bit of its signature or of its payload changed, for another store's type, and when it was signed without the
  context string or with another one.
- The channel binding and the whitelist rule, on values.
- The client half against itself over real `tempus/2` sessions on 127.0.0.1: admission both ways with the same
  lines on every run, a sample, a shuffle, a frame of 64 entries (more than four sealed messages) in both
  directions, a call and a cast, each cause of refusing a token, `key_rotated` in both directions, the channel
  binding (an advert that is another peer's, an id that is not the hash of the key, a token cut short), replies that
  must be refused, a listener's address dialed with another peer's key, a key of 1567 bytes, bytes that are no
  handshake message sent to a listener and answered to a dialer, a peer nobody listens for, a peer that never
  answers, and a dialer that connects and sends nothing.

What the Python extension's tests have and these do not: a peer that misbehaves on purpose inside a good session
(a wrong frame, an oversize frame, silence, a close at each step), a session with another prologue, and a first
sealed message with one bit changed. The C# test support has no such peer. The client trial shows those cases with
the Python test support as the other side.

The node tests, 38 of them:

- the view and the store: the calls the two independent Python models (`tools/bees_tempus_view_model.py`,
  `tools/bees_tempus_store_model.py`) make to compute every line of the goldens of `trials/t0_tempus_view` and
  `trials/t1_tempus_store`, and more on generated views and stores; each is made again in C# and must give the
  model's answer (the test's own line says how many);
- the clock: every line of the goldens of `trials/t0_tempus_clock` computed again;
- the configuration: the refusals of `tools/test_bees_tempus_conf.py` that a value can show, with their words, and
  five start refusals of `trials/c4_tempus_boot` with the Silica node's line;
- the node's judgement of an entry on the 18 cases of `trials/t4_tempus_admission`, made here from the same seeds:
  the verdict and the reason are those of the trial's recorded outputs on the three platforms; and that a frame of
  the test unit names an atom a production node does not hold;
- the node's walk on literal frames, with the reasons the Python example's `structure_reason` gives them: a call and
  a cast whose args hold a tuple and a float are a call and a cast; an atom no node holds inside a tuple is
  `unknown_atom`; a pid is `unsupported`; an improper list is `bad_tag`; nesting 7 deep is `too_deep`; a `sample`
  whose `n` is a float passes the walk and its decoder says `bad_tag`;
- the configuration of calls: `term_depth_max` and the specs, with the words of `tools/bees_tempus_conf.py`, and the
  node's start refusal of a limit above 128;
- calls between tempus nodes: the request check and the `M:F/A` of a node that serves no call, the nesting limit at
  2, 6, 12 and 128, the guard, the specs and the bounds' words, the table of a node that serves calls line by line
  in two scenarios (every refusal, the outcomes, the table full, an expired entry, the connections' refusals), the
  rule of a lost callee and the pick, and `Serve`'s start refusals;
- two tests that run nodes of the extension on 127.0.0.1: a node that serves calls is handed each call with the
  admitted caller's peer id and type, and a peer whose advert claims another peer's id is refused at admission; and
  a call dialed to the callee's key at an address where another node listens completes no handshake, the callee is
  removed, and the other node writes `pq_refused` and is handed nothing.

Two checks were made by hand beside the tests, with programs that are not kept: the driver's `dial` against a
listener of the Python test support and the Python test support's dial against the driver's `listen`, both admitted
and answered; and the run of the `gossip` command described under "The driver's `gossip` command".

Three trials run the extension with real Silica programs. Each is run with
`make -C trials/NAME DOTNET=... integrate`. The Silica nodes are built with PQC_encrypt; each node's identity is made
by a provisioning run of the node's own program and is new in every run, so a node's peer id is written as a name
in angle brackets in every recorded output.

- `trials/c12_tempus_csharp` runs the client tests and then walks the client half against real BEES nodes
  (`Walk.cs`: one line for each step, and each step checked by the program). A test node joins through the client, which listens as a sentinel: the node
  is given the client's address and public key, and the client's peer id is in its whitelist. The client samples
  and shuffles as a sentinel and as a tempus node, is dialed by the node for a shuffle, and sees what it answered
  in the node's stores. The node refuses the client for each reason a token can be wrong, answers a token under an
  old `kid` with `key_rotated`, and refuses requests that break a bound. The client refuses the node when the
  client's clock says the node's token has expired or is not valid yet, when the client holds another producer key
  as current, and when the whitelist rule is broken. The node's address dialed with another peer's key gives no
  session, and a key of 1567 bytes dials nothing. The client meets a peer that misbehaves on purpose, in both
  positions; that peer is the Python test support. As a dialer it sees a wrong advert, a reply that must be
  refused in seven ways, a close, silence, a `key_rotated`, and a listener whose session has another prologue. As a
  listener it sees a wrong advert, a dialer that completes the handshake and then sends nothing, its own address
  dialed with another peer's key, a session with another prologue, bytes that are no handshake message, and a first
  sealed message with one bit changed. Then a node that is not a test node and reads the machine's clock, met by
  the client reading the machine's clock too, and the command line, dialing and listening.
- `trials/c13_tempus_node_csharp` runs the node tests and then nodes of the extension and Silica nodes in one
  network. It shows a C# tempus node joining through a Silica sentinel and a Silica tempus node joining through a C#
  sentinel; shuffles started by each side and answered by the other; a good peer and the bad peers of its steps D1 to D45, each sent to
  a Silica node and to a C# node, with the audit lines required to be the same, among them five refusals of the
  session (the node's address dialed with another peer's key, a first sealed message with one bit changed, bytes
  that are no handshake message, another prologue, a first message of zeros: `pq_refused` on both nodes) and a peer
  that finishes the handshake and seals nothing (`pq_handshake_timeout` on both); the inflight limit; the clock's
  choices on C# nodes whose clock the trial sets; the node's own token expiring and being replaced; `key_rotated`
  told to the application; and a C# node that is not a test node, on the machine's clock and its own timers,
  through which a Silica node that is not a test node joins.
- `trials/c16_tempus_bridge_csharp` walks the client half against two real bridges and the TRUST node behind them,
  in 42 steps: a call answered with its result, a cast delivered, each refusal a client can provoke, the bridge's
  bounds, the whitelist rule for a bridge's peer id in both directions, a bridge's address dialed with the other
  bridge's key (no session), a bridge found in a store and called with the key of its entry, and what the client
  sees when the TRUST node refuses the bridge or is not there.

`trials/c16_tempus_bridge_csharp/COVERAGE.md` goes through the behaviour list of the design's section 16.2 row by
row for the client half.

Each of the three trials had its outputs recorded and was then run twice more with every output equal to the
recorded one: `c12` 4 outputs, `c13` 11, `c16` 4. Every such run builds the trial's Silica nodes again.

Not shown by any test or trial: a clock that cannot be read at start; the retry delay of a join doubling over real
time; a listen address that cannot be bound; a sentinel named by host name; many connections at once beyond the
inflight test; a session that carries so many messages that its counter matters; and a node that runs for longer
than a trial. The driver's `gossip` command is run by `trials/c7_tempus_gossip` only, for a few seconds on one machine. Its `node`
command, the example application, is in no trial and was not run for this conversion.

## What stands between this and production use

- No review as production code, by anyone. The session code in `lib/PqNoise.cs` is new with this conversion.
- No test under load, no long run, no measurement of memory or of threads, and no test on Linux, on Windows or on
  another .NET than 11.0.101 or another OpenSSL than 4.1.0.
- Every key and token it was run with is a test fixture or was made for one run of a trial.
- Each connection has a thread of its own. A connection whose peer never closes holds its thread until the
  connection's bound; a node that is disposed leaves connections in hand to end by that bound.
- The OpenSSL objects are freed by finalizers and at the end of each call that made them. Nothing was measured to
  show that none is leaked.
- The identity key is read from an unencrypted file and held in memory by OpenSSL. Nothing is done to protect it
  beyond never giving it out. The shared secrets and the session's keys are ordinary .NET byte arrays and are not
  cleared after use. A BEES node keeps its identity in PQC_encrypt's key store; this extension has no key store.
- The SEEC hardening of the paper Post Quantum Noise is not done ("Why OpenSSL" above).
- The handshake's first message carries the dialer's token, and a listener of this extension reads it and does
  nothing with it, as a BEES node does today. What a BEES node does with a message 1 whose payload is empty or is
  not the advert's token was not tested.
- The four choices listed under "The configuration", what the application is told of `key_rotated`, what a
  whitelist of `null` means to a `Verifier`, and where the OpenSSL library is looked for are not ruled.
- The bridge role is absent.

## What the client half does not cover

- The arguments of a call on the command line are integers only. In code they may be any term of the Tempus
  profile, or, with `EtfProfile.Trust` (or `EtfProfile.Term`, which means the same there) passed to `Request.Call` or
  `Request.Cast`, any term of TRUST's subset: not a big integer beyond 255 bytes, a bit string, an improper list, a
  pid, a reference, a port or a fun, which a Silica bridge refuses and the writer throws for. The default writes the
  bytes the Python example writes, the Trust profile writes them as `term_to_binary/1` does (a list of integers 0 to
  255 is `STRING_EXT`).
- The value of a `result` may be any term of TRUST's subset: a result that the Tempus profile does not hold is read
  again in the Trust profile. Every `tempus/2` frame and the token are still read only in the Tempus profile. The
  Trust profile was checked against bytes as `term_to_binary/1` writes them and against the rules of
  `src/trust/bees_trust_frame.silica`.
- It does not fetch or refresh a token, and by itself it keeps no store of entries. Joining a network, keeping the
  three stores and shuffling on a timer are the node half's.
- A `Listener` advertises the address its `Identity` names; it does not put the port the system gave it into its
  advert.
- The client trial does not drive the node behaviours that only test frames or timing can reach on a Silica node
  (the connection limit, the node's clock moving, a node's token being replaced). The node trial shows those on nodes
  of the extension.
