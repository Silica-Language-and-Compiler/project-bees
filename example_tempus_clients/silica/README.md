# The Silica example TEMPUS client

This document describes `tempus/2` since 2026-12-22 (roadmap D60); the record of the change from `tempus/1` is
[development-plan/semp-pqnoise.md](../../development-plan/semp-pqnoise.md), section 14.12.

This is an example only. Its own files say that it is not for production (`lib/bees_tempus_peer.part`,
`driver/peer.role`, `driver/Makefile`). [The directory's README](../README.md) says what care means for every example
here. For this one: the identities and tokens of its runs are test fixtures (each identity is made for one run and
forgotten after it, and every token is signed by a test producer whose key is made from a fixed seed), part of it
exists to build wrong frames on purpose for the trials, and it has had no review as production code.

[What do I need to do to write a TEMPUS client?](../writing-a-tempus-client.md) lists what a client in any language
has to do.

A `tempus/2` connection is a PQNoise session, `Noise_pqIK_MLKEM1024_AESGCM_SHA512` with the prologue `tempus/2`. This
client makes it through PQC_encrypt, the Silica extension that supplies the node's cryptography. There is no TLS, no
certificate and no proof-of-possession exchange. An identity is an ML-KEM-1024 key pair that PQC_encrypt keeps in its
key store; the program names it by a handle. Its public key is 1568 bytes, and its peer id is the SHA-512 of the
public key. A producer's token is an ML-DSA-87 signature (4627 bytes, made with the context string `tempus/2 token`)
and then the payload.

## What is in here

The directory has two parts: a library, and a driver application that uses it.

| Path | What it is |
| --- | --- |
| `lib/bees_tempus_client.silica` | A pure unit. For each request a client can make it gives the frame to send, and it reads the replies. It also builds deliberately wrong frames, each by a named function, for the trials. It opens no carrier and holds no key. |
| `lib/bees_tempus_client.part` | The active part for single connections: `tempus_client_start`, `tempus_client_dial`, `tempus_client_set`, `tempus_client_answer`, `tempus_client_close`. |
| `lib/bees_tempus_peer.part` | The gossip part: `tempus_peer_boot` and `tempus_peer_start`. |
| `driver/peer.role` | The driver application: a thin program over `bees_tempus_peer.part` and `bees_tempus_client.part`. It is built as one program, `dangerous_gossip`, for every instance. |
| `driver/Makefile`, `driver/lib/` | The build leaf of the driver: links to the units it compiles. |
| `driver/nodes/` | Made by a run: one directory for each instance, which holds that instance's key store. `make clean` removes it. |

### Why two of the library's files are parts and not units

Silica requires the place where a carrier is started to be in the program's root unit, and a root unit may not call
a function of a `dangerous_` unit. So code that dials or listens cannot be a library unit. It is written as a part,
and the tool `tools/bees_tempus_gen.py` pastes the parts a program names into its root unit, before the program's own
role files. A program that is a client names the parts it needs with `--part`.

### What the gossip part is

In the Python example the gossip part is new code: the stores, the shuffle on a timer and the join are written
again in that language. In Silica they are not written again. They are BEES's own library, the units of `src/tempus`
(`bees_tempus_view`, `bees_tempus_store`, `bees_tempus_store_actor`, `bees_tempus_node`, `dangerous_bees_tempus_draws`)
and the node part `src/tempus/bees_tempus_node.part`. A Silica application uses that library by listing its units.
The single-connection part of this client already does the same for admission: every connection it makes is the
node's own connection actor (`dangerous_bees_tempus_conn`), over the node's own PQNoise session.

So `bees_tempus_peer.part` is small. `tempus_peer_start(app, idn, net, sz)` starts the node library as an ordinary
member of a network:

- It is never externally driven. It reads the system clock (the language's `current_time()`, in
  `dangerous_bees_tempus_draws`), each store ticks by its own timer, and the draws come from the platform's secure
  random source.
- A program built with it lists nothing of the test unit, so it holds no `tick` and no `clock` frame.
- Nothing has a default. Every value is an argument: the identity (its peer id, its public key and its handle in
  PQC_encrypt's key store), the token, the listen address, the sentinels' addresses and their public keys, the
  whitelist, the producer key, and for each store its capacity, shuffle length and tick.

### Naming the peer a dial means

A peer is named by its peer id, the SHA-512 of its public key. Its address is only where it was last seen to listen.
A `tempus/2` connection is dialed to a key, so a dial needs the peer's address and its public key:
`tempus_client_dial(cl, addr, key, req, cid)`. `key` is the 1568 bytes of the public key of the peer meant: a
sentinel's comes from the application's values, and any other peer's comes from its descriptor
(`bees_tempus_client@pub_of`). Only the holder of `key` completes the handshake, so the request goes to that peer or
to no one:

- When another peer listens at the address, the handshake fails and nothing of the request is sent. The application
  is told op 61 with the reason `connect_failed`. Step 11 of `trials/c2_tempus_clients/cs.role` dials a node's address
  with another peer's key, and its recorded line is `step 11 outcome: failed: connect_failed`. The node that was
  dialed writes `pq_refused` and no line of an advert or a request.
- A `key` that is not 1568 bytes is the caller's error. Nothing is dialed, and the application is told
  `(:bees, 61, "key_not_1568", "", cid, 0, cl)`. `bees_tempus_client@dial_text(why)` gives the words every library
  uses for that outcome, `unreachable at=handshake the peer's key is not 1568 bytes`, and `""` for any other reason
  of a failed dial. Step 12 of the same role file dials with a key of 1567 bytes.

There is no separate dial that names its peer by id, and no outcome "another peer answered": `tempus/1` had
`tempus_client_dial_to` and `bees_tempus_client@expect_text` for that, and both are gone.

`bees_tempus_client@addr_of(descriptor)` and `bees_tempus_client@pub_of(descriptor)` give the two values a dial takes
from a descriptor's bytes, and `""` when the descriptor does not read.

The node's own call is dialed to the key in the descriptor it is given (below). Gossip's own dials are made to keys
too: a sentinel's key is one of the program's values, and a store's shuffle dials the key in the entry's descriptor.

## The driver application

`driver/peer.role` passes values to `tempus_peer_start` and prints what the peer tells its application. The peer's
own lines are printed by the library: the join, every tick, and the peer it shuffles with.

The driver also starts the single-connection part, `tempus_client_start`, with the same identity. Every 700 ms it
dials its own peer over loopback, to its own public key, and asks for a `sample` of one store: the tempus store, the
sentinel store and the bridge store in turn. For each peer in a reply that it had not seen in that store it prints
`learned STORE ID16 HOST:PORT`. This is how a Silica application learns who its peer knows. A store is reached over
`tempus/2` only; the node library has no call that returns one, by design.

Calls between tempus nodes (design milestone T9; `trials/c20_tempus_calls` runs them). The driver makes none and
serves none: a call or a cast sent to its peer is closed with no reply, and the peer's line is `permission_denied`
with the `m:f/arity` text. An application that wants them uses three things:

- To call: `bees_tempus_client@pick_peer(body, count, draw)` takes the descriptor of one entry from a `sample_reply`
  of the peer's tempus store (or bridge store), and `tempus_node_call(peer, app, store, descriptor, frame, tag)` of
  the node part has the peer dial that node under its own identity and send the one frame
  (`bees_tempus_client@call_frame` or `cast_frame`). The application is told `(:bees, 88, result frame, "", tag, 0,
  peer)` or `(:bees, 89, "closed", why, tag, removed, peer)`. A callee that cannot be reached is removed from the
  store by the peer itself; nothing is repeated. The call is dialed to the key in the descriptor, so the request goes
  to the peer with that key or to no one. When another peer listens at the descriptor's address the dial fails: the
  peer writes `call: ID8 closed, connect_failed dN` and then its usual removal line
  `call: ID8 is removed from the STORE store`, and tells the application
  `(:bees, 89, "closed", "connect_failed", tag, 1, peer)`. Steps W1 to W3 of `trials/c20_tempus_calls` show it. The
  node part still holds the comparison `tempus/1` made after admission (its outcome `not the expected peer`); the
  record of the change says that case cannot arise under `tempus/2`, and no trial reaches it.
  `pick_bridge` gives a descriptor too, as `pick_peer` does. A program that has only single connections dials the
  descriptor's address and key with `tempus_client_dial` (`addr_of`, `pub_of`), as
  `trials/c3_tempus_bridge/roles/client.role` does.
- To serve: paste `src/tempus/bees_tempus_serve.part` after the node part, list the units it names, generate the MFA
  table (`tools/bees_trust_gen.py mfa --depth N`) and the spec unit (`tools/bees_tempus_gen.py spec --tempus-node`),
  and start the node with `tempus_node_serve(app, idn, net, sz, drv, lim)` in place of `tempus_peer_start`. `lim` is
  the record of bounds a bridge's application passes; there are no defaults. Each admitted call or cast comes as
  `(:bees, 90, args, "m:f/arity", slot, 1 call or 2 cast, rq)`, which the application answers once with
  `bees_tempus_bridge@rq_result`, `rq_fail` or `rq_run`. Just before it comes `(:bees, 91, peer id, peer type,
  type code, 1 call or 2 cast, rq)`, with the same `rq`: the admitted caller's peer id (the SHA-512 of the key it
  proved in the handshake) and the type its token states, so the application can tell callers apart. An application
  that does not need them ignores op 91.
- `net.depth`: every program passes `term_depth_max` in `net` (1 to 128). It is the nesting limit of a call, cast or
  result frame, and the `N` of `--depth`. The driver passes 6, which is what a configuration without the key means.

`trials/c20_tempus_calls` (`roles/caller.role`, `roles/served.role`) has an application of each kind.

A Silica program here reads no file. An identity is made by a run of the program itself and exists only in the key
store of the directory the program runs in, so no value of an identity can be compiled in. That is why there is one
program, `dangerous_gossip`, and an instance is two things: a directory, which holds its key store, and the values
the program is told as arguments when it starts. `src/tempus_test/tempus_args.role`, which the build pastes before
`peer.role`, reads them. A value that is bytes is written as lowercase hex digits, and `-` stands for a value that is
empty. The program is started in one of two ways:

- `dangerous_gossip new` is a provisioning run. `tempus_new_identity` makes the instance's identity, and the program
  prints its handle, its public key and its peer id (the lines begin with `[tempus]`).
- `dangerous_gossip HANDLE PUB ID TOKEN PRODUCER_PUB WHITELIST SENTINELS SENTINEL_KEYS PORT TYP` is a run as a
  member. The values are the identity (its handle in the key store, its public key and its peer id), its token from
  the producer, the producer's public key, the tempus whitelist (peer ids as hex, one after another, or `-`), the
  sentinels' addresses (separated by commas, or `-` for a first sentinel), their public keys (one after another, or
  `-`), the port the instance listens on, and its type (1 for a tempus node, 3 for a sentinel).

The gossip runner, `../gossip/gossip_run.py`, starts the instances. For its network `silica` it starts four:

| Label | Role | Runner's name | Listens on | Directory |
| --- | --- | --- | --- | --- |
| `s` | the sentinel | `sentinel` | 127.0.0.1:24800 | `driver/nodes/s` |
| `e1` | a tempus node | `node` | 127.0.0.1:24801 | `driver/nodes/e1` |
| `e2` | a tempus node | `other` | 127.0.0.1:24802 | `driver/nodes/e2` |
| `e3` | a tempus node | `x1` | 127.0.0.1:24803 | `driver/nodes/e3` |

For each instance the runner makes a provisioning run in the instance's directory, signs a token for the public key
that run printed, and then starts the program there with its values. Each tempus node is given the sentinel's address
and the sentinel's public key, and nothing about the other tempus nodes. Every instance is given the sentinel's peer
id as its whitelist. The runner is the producer: it signs with the TEST ONLY ML-DSA-87 key of the Python example's
test support (`../python/testing/bees_tempus_testing.py`), which is made from a fixed seed. The tokens are valid from
1000 to 4000000000 seconds after 1970, because these programs read the system clock. An instance's peer id is new in
every run. The runner has the key stores (`pqc_keys.sildat` in each directory) forgotten before and after a run.

## How to run it

You need the Silica compiler, PQC_encrypt (which `make ext` at the top of the BEES tree installs), python3 with the
`cryptography` package, 50.0.2 or later (the runner makes the tokens with it), and make. On Linux PQC_encrypt keeps
the keys of its key store in a TPM 2.0, and the Makefile gives the run a software TPM of its own.
[What is required to use BEES](../../contract/what-is-required-to-use.md) lists what a Silica node needs on each
platform.

From the top of the BEES tree:

```
make -C example_tempus_clients/silica/driver gossip
```

This builds the one program and runs four instances of it together as one network, for at least six seconds. The
build was not timed for this document. `SILICA_COMPILER=/path/to/silica-compiler` may be given on the make command
line. [The gossip README](../gossip/README.md) says what the printed check means, and how the network `duo` uses the
sentinel and one tempus node of this driver beside two tempus nodes of the Python driver.

The instances are started and stopped by the runner. None is meant to run alone.

## What it was checked against

- `trials/c7_tempus_gossip` runs the gossip networks: `silica`, four instances of this driver, and `duo`, the
  sentinel and one tempus node of this driver in a network with two tempus nodes of the Python driver. It also runs
  `mixed`, the sentinel and one tempus node of this driver with one tempus node of each of the five other drivers.
  The checks of these are recorded on macOS (Apple Silicon) only (`../gossip/silica.check.macos_applesilicon.scout`,
  `../gossip/duo.check.macos_applesilicon.scout`), and the trial is declared for that platform only.
- `trials/t2_tempus_frames` builds the frames of the pure unit in memory. Its recorded outputs are in the tree for
  macOS (Apple Silicon), Linux x86-64 and Linux AArch64 and are the same bytes. It was not run for this document.
- The single-connection part is checked by `trials/c2_tempus_clients` (`cs.role` and `ce.role`: the client as a
  sentinel and as a tempus node, dialing and listening), `trials/c3_tempus_bridge` (`roles/c.role` with
  `roles/client.role`: the client against two bridges) and `trials/c20_tempus_calls` (`roles/caller.role`: an
  application that asks its own node for a sample through this part). The Silica client's scenarios pass in the three
  on macOS (Apple Silicon) and on Linux x86-64, with the same recorded outputs on the two. Linux AArch64 is being
  recorded.
- The key a dial is made to is checked by steps 11 and 12 of `trials/c2_tempus_clients/cs.role`
  (`tempus_client_dial` with another peer's key, and with a key of 1567 bytes) and by steps W1 to W3 of
  `trials/c20_tempus_calls` (the node's call, to a descriptor whose address another node serves). Their outputs are
  among those recorded above.

## What it does not cover

- A sentinel's application samples its own peer like any other. A sentinel puts every peer that asks it for a sample
  into its store of that peer's type, and here that peer is itself; the merge drops an entry that names the peer
  itself, so nothing changes. Its peer id must be in its own `tempus` whitelist for that connection; the runner
  gives every instance the sentinel's peer id as the whitelist.
- The single-connection part takes the time as a value. The driver passes 1500, which is inside every token of the
  example. A real application would pass the time it reads.
- The identity, the token, the producer's key, the whitelist, the sentinels, the port and the type are arguments.
  The rest of the driver's values are compiled in, in `driver/peer.role`: the address `127.0.0.1`, the kid `k1`, the
  stores' capacities, shuffle lengths and ticks, and the bounds. A change of one of those needs a build.
- The gossip part was run only on one machine, with test keys and tokens, for a few seconds at a time, and its
  checks are recorded on macOS only.
- What the node library does not do, a peer built with this part does not do either.
