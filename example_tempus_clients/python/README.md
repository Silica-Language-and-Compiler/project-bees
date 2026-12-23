# The Python TEMPUS extension

This document describes `tempus/2` since 2026-12-22 (roadmap D60); the record of the change from `tempus/1` is
[development-plan/semp-pqnoise.md](../../development-plan/semp-pqnoise.md), section 14.12, and the facts of the
cryptography are in [contract/cryptography.md](../../contract/cryptography.md).

This directory holds the Python extension for TEMPUS. An extension is code in a language other than Silica that lets an
application written in that language take part in a TEMPUS network. TEMPUS is the gossip membership mode of BEES: nodes
find each other by exchanging small signed records over mutually authenticated, encrypted connections. The protocol
is named `tempus/2`. A `tempus/2` connection is a PQNoise session: a Noise handshake whose key exchange is the
post-quantum mechanism ML-KEM-1024 and nothing else, by the pattern named pqIK. Its full name is
`Noise_pqIK_MLKEM1024_AESGCM_SHA512`, with the prologue `tempus/2`. There is no TLS and no certificate in it.

The extension is a usable example, to be used carefully. The section "Using it carefully" at the end says what care
means here: what was tested and what was not, what nobody has reviewed, and what an application must supply or decide
for itself.

With this extension a Python application can be one of two things:

- a TEMPUS peer that is not a node: it connects to nodes and makes requests of them, or listens and answers them. The
  document [What do I need to do to write a TEMPUS client?](../writing-a-tempus-client.md) describes what such a peer
  does.
- a node running TEMPUS: a member of the network that keeps its own stores, joins through a sentinel, shuffles on its own
  timers and answers other members. The document [What do I need to do to write a TEMPUS
  node?](../writing-a-tempus-node.md) describes what a node does.

A node of this extension can be a tempus node (peer type `tempus_edge`, role `"edge"`: an ordinary member) or a
sentinel. It cannot be a bridge. A bridge is a node that is also a member
of a TRUST network (TRUST is the other mode of BEES, for long-lived nodes that know each other in advance), and there
is no TRUST in Python. A configuration that asks for the role `bridge` is refused. Since the owner's ruling of
2026-11-30 a tempus node may serve `call` and `cast` from other tempus nodes as a bridge does, and call another tempus
node (design sections 7 and 17.8; rulings OQ-26 and NQ-24 to NQ-29; milestone T9). This extension's node does both, as
the Silica node does: see "Calls between tempus nodes" below. A node that is not started to serve calls, and every
sentinel, refuses each `call` and `cast` with the audit line `permission_denied` and the `m:f/arity` text.

There is one implementation of each thing: one codec, one session, one connection module, one node, one test support.

## Three things `tempus/2` asks of an application

These follow from the handshake, and each differs from what a TLS connection would ask.

- A connection is dialed to a key. The handshake cannot begin without the public key of the peer dialed, and it
  completes only with the holder of that key. So an address alone reaches nobody. The key of a sentinel comes from the
  configuration. The key of every other peer is in its descriptor, the record that gossip carries, as the field `pub`.
- A peer's identity is an ML-KEM-1024 key pair. Its public key is 1568 bytes, and its peer id is the SHA-512 of the
  public key, 64 bytes. The extension keeps the private key in one file (PEM, PKCS#8, not encrypted). There is no
  certificate file.
- There is no separate proof of possession. A peer that completed the handshake and sealed a message holds the key
  the handshake carried, and the admission check called the channel binding requires the `pub` of the peer's advert
  to be that key.

The sizes follow from the two algorithms. A descriptor holds the 1568-byte key and a token of 4628 to 6675 bytes,
and the Silica frame unit counts it as about 8.6 KB. A frame may hold up to 64 descriptors and may be up to 1048576
bytes. An application that gossips over a slow or metered link should know this before it chooses its shuffle
lengths and its ticks.

## The layout

| Path | What it is |
| --- | --- |
| `lib/` | The extension: eight modules. An application puts this directory on its module path. |
| `testing/bees_tempus_testing.py` | The test support. Only tests and trials import it. |
| `driver/tempus_peer.py` | The driver application: a command line over the extension. |
| `bees_tempus_client.py` | A plain name for the test support, the name the trial tools import. An application never imports it. |
| `test_bees_tempus_client.py` | Tests of the codec, the frames and single connections. |
| `test_bees_tempus_node.py` | Tests of the node. |
| `Makefile` | `make test` runs both test files; `make gossip` runs four instances of the driver as one network. |

## The files, and the line between the extension and the test support

The extension is eight modules in `lib/`. An application imports these and nothing else.

| Module | What it holds |
| --- | --- |
| `bees_tempus_codec.py` | the frames: the writer and reader of every `tempus/2` message, every bound, the token's structure, and the structure check a node makes before it looks at a frame's kind. Its Erlang external term format has three profiles: `TEMPUS`, the subset the `tempus/2` frames and the token use (the default); `TERM`, every term BEES's Silica codec carries (tuples, floats, integers of any size, byte lists, improper lists, bit strings, maps with keys of any type, and pids, references, ports and funs carried as their own bytes); and `TRUST`, the part of `TERM` that TRUST carries (`src/trust/bees_trust_frame.silica`): no integer of more than 255 bytes, bit string, improper list, pid, reference, port or fun. TRUST's call, cast and result frames use `TRUST`. |
| `bees_tempus_pqnoise.py` | the session: the pqIK handshake in both positions (`initiate`, `respond`) and the `Session` that seals and opens the messages after it. It was written from the Noise Protocol Framework, revision 34, and from the paper Post Quantum Noise (ACM CCS 2022), and from nothing of BEES's Silica sources. ML-KEM-1024 and AES-256-GCM are the `cryptography` package's; SHA-512 and HMAC are Python's. |
| `bees_tempus_admission.py` | the checks one peer makes of another, in the node's order: the channel binding, the token rules, the `tempus` whitelist rule, the identity hash, the producer's signature (ML-DSA-87 with the context string `tempus/2 token`) |
| `bees_tempus_peer.py` | one connection: TCP, the session, frames, admission in both positions, `dial()` and `Listener` for a peer that is not a node |
| `bees_tempus_view.py` | the view of one store, as pure functions |
| `bees_tempus_store.py` | one store's steps: tick, reply, failed, request, sample, insert, drop |
| `bees_tempus_config.py` | a node's configuration: the keys, bounds and refusals of the `tempus` section of `bees.config` |
| `bees_tempus_node.py` | the node |

The test support is one module, `testing/bees_tempus_testing.py`, in a directory of its own so that an application
that takes `lib/` does not take it. It holds everything that exists only so that the trials can
test nodes: the two test-only frames `tick` and `clock`, token making (a token is made by the producer, never by a
peer), identity keys and a producer key made from fixed seeds that are written in this repository, and peers that
misbehave on purpose, in admission and in the handshake (another prologue, bytes that are no handshake message, a
first sealed message that does not open). It
also holds a clock, a timer source and a random source that a test steps by hand. No module of the extension imports
it, and the trial `trials/c7_tempus_node_python` fails if any module of the extension contains any of those things.

`bees_tempus_client.py` is a plain name for the test support. The trial tools import that name
(`import bees_tempus_client as c`), and it is a thin module that passes on every name of the test support.

`test_bees_tempus_client.py` and `test_bees_tempus_node.py` are the tests. Run them from the BEES root directory:

```
make -C example_tempus_clients/python test
```

## What an application must install

- Python 3. The version used here is 3.15.2. The extension uses no syntax or module newer than Python 3.8, but the
  `cryptography` package below decides which Python versions can run it. It was also run with Python 3.13.5 (Linux
  AArch64, Debian 13).
- The `cryptography` package, 50.0.2 or later: the first release with ML-KEM-1024 and ML-DSA-87, which `tempus/2`
  needs with AES-256-GCM and SHA-512. The extension was run with `cryptography` 50.0.2 (macOS on Apple Silicon and
  Linux x86-64) and 51.0.1 (Linux AArch64). It does not use Python's `ssl` module, so the OpenSSL that Python itself
  was built over does not matter to it.

Nothing else is needed. The Silica compiler and the BEES sources are needed only to run Silica nodes to test against.

## How an application starts a node

The application must have, before it starts a node:

- an ML-KEM-1024 key pair, in a file (PEM, PKCS#8, not encrypted). The key is the node's TEMPUS identity.
  `bees_tempus_peer.Identity.new_key()` makes one and `Identity.write_key(key, path)` writes it as such a file, with
  the mode 0600.
- a token from the producer for that key's public key, of the node's own type. The producer is the party that decides
  who may be a member; getting a token from it is the application's job. A token is 4628 to 6675 bytes: the
  producer's ML-DSA-87 signature, 4627 bytes, and then the payload it signs.
- the producer's current public key (ML-DSA-87, 2592 bytes) and its key identifier, called `kid`.
- for every bridge and sentinel the node accepts: that node's public key, as a file in one directory. A public key
  file is text: the 1568 bytes of the key as 3136 lower-case hex digits, the form a Silica node's provisioning run
  prints. Its name ends in `.pub`. This directory is the `tempus` whitelist. The whitelist the node checks against is
  the list of the peer ids of those keys.
- for every sentinel it joins through: the sentinel's address and the name of its public key file in that directory.
- the address other nodes dial to reach it.

A complete application that is a tempus node. It is run with `lib/` on the module path, for example
`PYTHONPATH=example_tempus_clients/python/lib`:

```python
import sys
import bees_tempus_config
import bees_tempus_node

def told(event):
    # called on the node's thread; it must not block
    if event.name == "token_invalid":
        print("the node's token is not valid any more:", event.why)      # get a new token; node.set_token(...)
    elif event.name == "key_rotated":
        print("a peer takes another producer key:", event.kid)           # get a new token under that key
    elif event.name in ("clock_unreadable", "stopped", "listen_failed"):
        print(event.name, event.text)

config = bees_tempus_config.node_config({
    "role": "edge",
    "listen_address": "0.0.0.0", "port": 7400,
    "sentinels": [("192.0.2.1", 7400, "sentinel-1.pub")],
    "edge": {"capacity": 32, "shuffle_length": 8, "tick_ms": 10000},
    "bridge": {"capacity": 8, "shuffle_length": 4, "tick_ms": 30000},
    "sentinel": {"capacity": 8, "shuffle_length": 4, "tick_ms": 30000},
    "producer_key": ("k1", sys.argv[1]),            # the path of a file: the key as 5184 hex digits
    "identity_keyfile": "identity-key.pem",
    "whitelist_key_dir": "tempus-whitelist",        # holds sentinel-1.pub
    "shuffle_timeout_ms": 5000, "inflight_max": 16, "clock_skew_ms": 30000,
    "clock_back": "hold", "clock_fail": "pause", "clock_read_ms": 1000,
    "join_retry_initial_ms": 1000, "join_retry_max_ms": 60000,
})
with open("token.bin", "rb") as f:
    token = f.read()
node = bees_tempus_node.Node(config, token=token, address="198.51.100.7:7400", on_event=told)
node.start()
```

The numbers in this example are only there to make it complete. They are not recommendations and they are not
defaults: no value of the configuration has a default, and a missing key is refused.

While the node runs, the application:

- calls `node.set_token(new_token)` when it has a new token. The source material for the design says to get a new
  token at half of the token's lifetime.
- calls `node.set_producer_key(kid, public_key)` when the producer's key changes.
- may call `node.peers(store)` for a copy of one store's view, or `node.sample(store, n)` for up to n descriptors
  drawn as the node draws a sample it is asked for, to choose a peer to call.
- may call `node.call(store, callee, request, tag)` (see "Calls between tempus nodes").
- calls `node.stop()` to stop it.

The constructor also takes `atoms`, the atoms the application's program holds beyond the 66 of a production node
(the names of the functions it calls, and the atoms their arguments and results carry), as a Silica program lists them
in its atoms file. A frame that names an atom the node does not hold is refused as `unknown_atom` before its kind is
looked at, so a result naming such an atom is refused too. And it takes `serving` (below).

The application does not pass the time of day to the node. The node reads the machine's clock itself, runs its own
timers and takes its random bytes from the operating system. The constructor has three more arguments, `clock`,
`timers` and `random`, through which a test gives the node a clock, timers and draws that the test controls. An
application passes none of them.

## The configuration

The keys, their meanings and their bounds are those of the `tempus` section of `bees.config`
(`development-plan/tempus-design.md` section 11, `tools/bees_tempus_conf.py`). The application passes them as a Python
dict. This is the choice made for Python; nothing reads a `bees.config` file here. A refusal raises `ConfigRefused`
with the text `tempus.KEY: what is wrong`, in the words of the Silica node's configuration tool where that tool has
the same refusal.

| Key | Value | Bounds |
| --- | --- | --- |
| `role` | `"edge"` or `"sentinel"` | `"bridge"` is refused |
| `listen_address`, `port` | an IPv4 literal or `"localhost"`; an integer | port 1 to 65535 |
| `sentinels` | a list of `(host, port, key_name)` | 1 to 16; required unless the role is `"sentinel"`; the host is an IPv4 literal; `key_name` is the name of a public key file in `whitelist_key_dir`. A sentinel is an address and a key, because a connection is dialed to a key |
| `edge`, `bridge`, `sentinel` | each `{"capacity", "shuffle_length", "tick_ms"}` | capacity 1 to 256; shuffle_length 1 to 64 and at most the capacity; tick_ms 100 to 3600000 |
| `producer_key` | `(kid, key)` | kid 1 to 64 bytes; key the producer's ML-DSA-87 public key, 2592 bytes: as bytes, or as the path of a file that holds it as 5184 hex digits |
| `identity_keyfile` | a path | the node's ML-KEM-1024 identity key (PEM, PKCS#8, not encrypted) |
| `whitelist_key_dir` | a path, optional | the `tempus` whitelist: every file whose name ends in `.pub` is one entry, named by its file name. It holds an ML-KEM-1024 public key (1568 bytes) as 3136 hex digits. The entries are numbered in the order of their names, and an entry's peer id is the SHA-512 of its key |
| `shuffle_timeout_ms` | an integer | 100 to 60000; one bound for a whole connection |
| `inflight_max` | an integer | 1 to 64 |
| `clock_skew_ms` | an integer | 0 to 300000 |
| `clock_back` | `"follow"`, `"hold"` or `"stop"` | |
| `clock_back_limit_s` | an integer | 0 to 86400; required under `"stop"`, refused otherwise |
| `clock_fail` | `"continue"` or `"pause"` | |
| `clock_read_ms` | an integer | 100 to 60000 |
| `join_retry_initial_ms`, `join_retry_max_ms` | integers | 100 to 3600000; the maximum not below the initial |
| `edge_spec`, `bridge_spec`, `sentinel_spec` | optional, `"none"` when absent: `"none"`, `"any"`, a dict `{module: "any" \| "all" \| [(function, arity), ...]}` or a list `[(module, ...)]`, the forms of `tools/bees_conf.py`'s `parse_spec` | what an admitted peer of that type may call on a node that serves calls; on a tempus node only `edge_spec` may be other than `"none"` (NQ-26), on a sentinel none of them (NQ-27) |
| `term_depth_max` | an integer | 1 to 128; required when a spec is not `"none"`; without it the node is given 6. The nesting limit of a whole `call`, `cast` or `result` frame (NQ-28); the frames of `tempus/2` keep 6 |

Not configuration: the node's token and the address it advertises. They are arguments of `Node(...)`, as the Silica
node takes them from its application.

One thing differs from the Silica node's configuration because Python has no key store. The Silica node's identity
is kept by PQC_encrypt, the Silica extension that supplies its cryptography, and its configuration names the identity
by a handle and gives its public key (`identity_handle`, `identity_public_key` in `tools/bees_tempus_conf.py`). This
extension reads the private key from the file `identity_keyfile`. It also takes the producer's key as bytes, where the
Silica configuration takes a file only.

Three more things differ, and each is a choice the owner has not ruled on:

- `whitelist_file` is refused. In TRUST it gives what each whitelisted TRUST peer may call on a bridge, and this
  extension runs no bridge; what tempus nodes may call here is `edge_spec`.
- `clock_skew_ms` is turned into whole seconds by dropping the remainder, because the node's clock is in whole
  seconds. The Silica side has no code yet that turns the configured milliseconds into the seconds its node takes.
- A sentinel's host must be an IPv4 literal. The Silica configuration tool also accepts a host name; the Silica node
  itself dials dotted addresses only.

## What the application is told

`on_event` is called with one `Event`. Its `name` says what happened.

| Event | Values | When |
| --- | --- | --- |
| `token_invalid` | `why` | the node's own token is not valid by the node's own admission rules, so no peer would admit the node. Ticking has stopped until `set_token` gives a valid token. Told once. |
| `key_rotated` | `kid`, `dialed` | a peer refused the node's token as signed under another producer key, sent `key_rotated` and named the `kid` it takes as current. The frame is read where the peer's next frame was due: the reply when the node had dialed (`dialed` true), the request when it had accepted (`dialed` false) |
| `clock_unreadable` | `text` | the clock could not be read. The text says what that means for the node. Told once per failure, not once per reading. |
| `stopped` | `text` | the clock went back by more than `clock_back_limit_s` under `clock_back` `"stop"`. The node stays stopped whatever is read later. |
| `listen_failed` | `text` | the node could not open its listen address |
| `view` | `store`, `entries` | a store's view after a change |
| `served` | `request` | a node that serves calls admitted a `call` or `cast`: a `ServedCall`, which the application answers exactly once |
| `call_answered` | `tag`, `body` | a `node.call` was answered: the body of the result frame |
| `call_closed` | `tag`, `why`, `removed` | a `node.call` ended with no result (every cast ends so); `removed`: the callee was lost and dropped from its store |

## Calls between tempus nodes

Serving. `Node(..., serving=Serving(exports, limits), atoms=...)` on a node of role `"edge"` (ruling OQ-26):

- `exports` is a list of `Export(module, function, arity, check, run, atoms=())`: what the Silica program's MFA table
  is. `check(args)` answers `None` or the reason (an atom's spelling such as `"bad_variant"`); `run(args)` is the
  function. The arguments are decoded in the `TRUST` profile.
- `limits` is `ServeLimits(score_limit=..., table_size=..., rate=..., rate_interval_ms=..., inflight_per_peer=...,
  inflight_total=..., call_timeout_ms=...)`: the bounds a bridge's application passes (NQ-29), with no defaults. A
  value outside its bounds, or a role other than `"edge"`, refuses the start with the line `serve: boot refused: WHY`
  and `ServeRefused`.
- Each admitted request is told as `Event("served", request=...)`. The application answers it once:
  `request.result(value)`, `request.fail(why)` or `request.run()` (the node runs the export in a thread of its own).
  The call timeout bounds every answer. No error body crosses: a refused or failed call is a closed connection.
  Each `ServedCall` also carries `peer_id`, the admitted caller's peer id (the SHA-512 of the key it proved in the handshake),
  and `peer_type`, the type its token states, so the application can tell callers apart.
- The checks, their order and their audit lines are the Silica table actor's (`src/tempus/bees_tempus_bridge.silica`),
  with their `bridge_` names (NQ-29): the score above the limit (`bridge_refused`), the requests in flight
  (`bridge_busy`, `bridge_inflight`), the rate (`bridge_rate`), TRUST's request check (`protocol_error`), the forbidden
  guard (`forbidden_mfa`), the spec of the peer's type (`permission_denied`), the function in the table
  (`permission_denied M:F/A is not in the program`), the arguments (`protocol_error M:F/A: args refused WHY`); then
  `bridge_admitted`, and `bridge_done`, `user_code_error` or `timeout`, with `bridge_score` lines. A connection's
  refusal of an admitted peer raises its score too (NQ-19), and so does a call nested deeper than `term_depth_max`.

A node made without `serving` serves none (NQ-25): after TRUST's request check (`protocol_error` with TRUST's words for
a malformed request) it writes `[tempus audit] permission_denied peer=P M:F/A aN` and closes; no guard, no score.

The nesting limit (NQ-28). Every frame is walked with 6; a `call`, `cast` or `result` that is too deep for 6 is walked
again with the ceiling 128 by the connection, and the node then walks a `call` or `cast` with its `term_depth_max`
before anything is decoded (`kind_at`, `why_refused_at` in `bees_tempus_codec.py`, the model of
`bees_tempus_frame@kind_at`), and a result its own call brought back likewise.

Calling (NQ-24). `node.call(store, callee, request, tag)`: `store` is `"tempus_edge"` or `"tempus_bridge"`, `callee` a
descriptor taken from `node.sample(store, n)` with `pick_peer(descriptors, draw)`, `request` TRUST's call or cast frame
(`bees_tempus_codec.call_frame_terms`). The node dials once under its own identity, to the callee's address and to the
key in the callee's descriptor (`pub`), sends one frame and repeats nothing. Its lines are the Silica node's: `call: to
ID8 at ADDR dN`, `call: ID8 answered dN`, `call: ID8 closed, WHY dN`, `call: ID8 is removed from the STORE store`,
`call: not made: WHY`. A callee that could not be dialed, failed the handshake or admission before the request was
sent, or timed out, is removed from the store; a close after the request was sent (a refusal, a failed function, every
cast) leaves it. Only a tempus node calls (NQ-26), never a sentinel (NQ-27). The whole call is bounded by
`shuffle_timeout_ms`: set it above the callee's call timeout.

A call reaches the callee or nobody. Only the holder of the callee's key completes the handshake, so when another
peer listens at the callee's address the dial fails there: the node writes `call: ID8 closed, connect_failed dN`,
removes the callee from the store and tells `call_closed` with why `connect_failed` and removed true
(`test_a_call_dialed_to_another_nodes_address_reaches_nobody`). The node still compares the admitted peer's id with
the callee's `id` after admission and before it sends the request, and would close with `call: to ID8 at ADDR dN: not
the expected peer (answered by ID8)` and why `not the expected peer`. That check is in the code; no test or trial of
`tempus/2` reaches it.

`bees_tempus_peer.dial(addr, key, identity, verifier, request, *, timeout, shuffle_length)` takes the public key of
the peer dialed as `key`. A key that is not 1568 bytes dials nothing: the outcome is `unreachable` at `handshake` with
the reason `the peer's key is not 1568 bytes`. When the peer at the address does not hold the key, the outcome is
`handshake_failed` at `handshake`. `dial` has no argument that names an expected peer id, because the key does that.

The node also writes lines: its own (`join: ...`, `tick ...`, `clock: ...`) and its audit lines (`[tempus audit]
EVENT peer=... WHAT aN`). They have the wording of the Silica node's lines, so that an operator can compare the two.
For the session they are `pq_established` (`Noise_pqIK_MLKEM1024_AESGCM_SHA512, prologue tempus/2, mutual, as
initiator`, or `... as responder: the initiator's first message opened`), `pq_refused` and `pq_handshake_timeout`,
each with `peer=-`, because they are written before the handshake has proved who the peer is. Every later line of a
connection names the proven peer: the first 16 hex digits of the SHA-512 of the key the handshake proved
(`peer_id(link.peer_key)`), never the id an advert or a frame states (owner's decision, 2026-12-22; the rule is in
`../writing-a-tempus-node.md`, section 15). A connection that ends before its first sealed
message leaves no line, as on the Silica node. The lines
go to the function given as `log`, or to standard output when none is given, as the Silica node's do. No line
holds a time of day, a private key or a token.

## The driver application

`driver/tempus_peer.py` is a program over the extension that an operator can run by hand. It has three commands, and
with no arguments it prints every option.

- `gossip` runs a node: a tempus node or a sentinel, by the type of its token. It prints the node's own lines, its audit
  lines, a line `learned STORE ID16 HOST:PORT` for each peer the node comes to know, and at its end a line
  `known STORE: ...` for each store.
- `dial` connects to one peer, makes one request (`sample STORE N` or `shuffle STORE`) and prints the outcome.
- `read-hex` reads one frame given as hex digits and prints what it is.

```
python3 example_tempus_clients/python/driver/tempus_peer.py gossip \
    --key node-key.pem --token node.token --addr 127.0.0.1:24801 \
    --producer-pub producer.pub --kid k1 --skew 10 --timeout-ms 3000 \
    --store-edge 8:4:500 --store-bridge 8:4:5000 --store-sentinel 8:4:1000 --join-retry-ms 500:2000 \
    --sentinel 127.0.0.1:24800=sentinel.pub
```

The files the options name:

| Option | The file |
| --- | --- |
| `--key FILE` | this peer's identity key: ML-KEM-1024, PEM (PKCS#8, not encrypted) |
| `--token FILE` | its token from the producer, as hex digits |
| `--producer-pub FILE` | the producer's current public key (ML-DSA-87, 2592 bytes) as 5184 hex digits |
| `--whitelist-key FILE` | optional, may be repeated: the public key of a bridge or sentinel this peer accepts (ML-KEM-1024, 1568 bytes, as 3136 hex digits) |
| `--sentinel HOST:PORT=KEYFILE` | `gossip` only, may be repeated, none for a first sentinel: a sentinel's address and the file of its public key |
| `--peer-key FILE` | `dial` only: the public key of the peer dialed, in a file of the same form |

The command line of `gossip` has fewer values than the node's configuration. The driver
supplies the rest itself, and each of these is the driver's choice for the gossip example, not a default of the
extension and not a recommendation:

- `inflight_max` is 16, `clock_back` is `follow`, `clock_fail` is `continue`, and `clock_read_ms` is 1000. They are in
  one place in the driver, `GOSSIP_CHOICES`.
- The role is taken from the type of the token.
- `--skew` is in seconds and becomes `clock_skew_ms`.
- The key files named with `--sentinel` and then those named with `--whitelist-key` are copied into a directory made
  for the run, which becomes `whitelist_key_dir`. A sentinel named with `--sentinel` is therefore accepted without a
  `--whitelist-key` of its own, and each sentinel of the configuration names its own key file.
- `--now SECONDS` gives the node a clock that always reads that time, through the constructor argument a test uses.

The `dial` command applies the whitelist rule only when at least one `--whitelist-key` is given. With none, the
verifier is made with no whitelist, so a single dial accepts a peer of any type.

Four instances of the driver as one TEMPUS network on this machine, one sentinel and three tempus nodes:

```
make -C example_tempus_clients/python gossip
```

Each tempus node is given the sentinel's address and public key and nothing else. The run ends when every instance has
learned of every tempus node. [The gossip README](../gossip/README.md) says what the printed check means. The same
driver supplies two members of the network `duo` there, which mixes it with the Silica driver.

## What is tested, and by which trial

- `test_bees_tempus_client.py` (37 tests):
  - the codec and the frames against the recorded output of `trials/t2_tempus_frames`: the same bytes from the same
    inputs, and the same verdict on every frame that trial prints;
  - the codec on its own: round trips, the order of a map's keys, the peer id as the SHA-512 of the key, a token
    signed with ML-DSA-87, and the refusals of the reader;
  - the `TERM` profile against bytes as `term_to_binary/1` writes them (the same cases as the Swift extension's), and
    the `TRUST` profile's refusals against the reasons of `bees_trust_frame`'s check;
  - single connections on 127.0.0.1, the test support's `dial` against its `Listener`, both over the extension's
    session and admission: admission both ways with every request, a frame larger than one sealed message, each cause
    of refusal, `key_rotated`, the channel binding, the named misbehaviour of a dialer and of a listener, silence,
    and the handshake's refusals (another prologue, bytes that are no message 1, a message 1 of zeros, another peer's
    key dialed, a first sealed message with one bit changed).
- `test_bees_tempus_node.py` (33 tests):
  - the stores, by running the tools' own view and store tests with the extension's modules in the place of the two
    independent models, so that every line of the recorded outputs of `trials/t0_tempus_view` and
    `trials/t1_tempus_store` is computed again by the extension and compared;
  - the stores again, by giving the same random inputs to the extension's view rules and store and to the two
    independent models `tools/bees_tempus_view_model.py` and `tools/bees_tempus_store_model.py`: 400 inputs to the
    view rules, and 600 steps to a store of the node's own type and 600 to one that is not, with the same view
    required after each;
  - the clock's decisions, by computing every line of the recorded output of `trials/t0_tempus_clock` again;
  - admission, with every case of `trials/t4_tempus_admission` and that trial's recorded reasons, the order of an
    advert's checks, and the `tempus` whitelist rule both ways;
  - the configuration's refusals, with the cases and words of `tools/test_bees_tempus_conf.py` and the boot refusals
    of `trials/c4_tempus_boot`;
  - the specs and `term_depth_max` with the words of `tools/bees_tempus_conf.py`, and the serve boot refusals;
  - the nesting limit of TRUST's frames (`kind_at`, `why_refused_at`) and TRUST's request check with its words;
  - a node that serves no call, a tempus node that serves calls (each check of the table, the score, NQ-19, and who
    called), a failed function and the call timeout, a tempus node that calls another (an answer, a cast, a lost
    callee removed), and a call dialed to an address where another node listens, which reaches nobody;
  - the node's structure check, and that the atoms it holds are exactly the 66 of the Silica node's two atom files,
    `src/tempus/bees_tempus.atoms` and `src/trust/bees_trust.atoms`, so that a `call` or `cast` naming any other
    atom is refused as `unknown_atom`, as the Silica node refuses it;
  - the extension's own `dial` and `Listener`: the right key, another peer's key (`handshake_failed`), and a key that
    is not 1568 bytes;
  - that a reply must be the reply of its request and that its entries are verified;
  - nodes in one process, stepped by hand.
- `trials/c7_tempus_node_python` runs Python nodes and Silica nodes in one network on the loopback address:
  - a Python sentinel joins through a Silica sentinel, and a Silica tempus node joins through that Python sentinel;
  - shuffles started by each side and answered by the other, in the tempus store and in the sentinel store;
  - 41 hostile cases, each sent to the Silica sentinel and to the Python sentinel by the same peer. Five of them are
    refusals of the session: the node's address dialed with another peer's key, a first sealed message with one bit
    changed, another prologue, bytes that are no handshake message, and a first message of the right length that is
    all zeros. A sixth is a peer that finishes the handshake and seals nothing. The trial requires the audit lines
    the two nodes write to be the same, word for word;
  - a Python node that is not a test node (`r_app.py`, a process of its own) and a Silica node built without the test
    unit: the Silica node joins through the Python node, the Python node shuffles with it on its own timer, and both
    refuse the test-only `tick` and `clock` frames in the same words;
  - the clock's choices on Python nodes: the hold beginning and ending, going on with the last reading, the wait for
    the clock with a connection closed and a join request that waits, a step back inside the limit, and the stop
    above it; and an expired own token, a new token and a new producer key;
  - the extension's `dial` and `Listener` as a peer that is not a node, against a Silica node and against peers that
    answer wrongly.
- `trials/t3_tempus_nodes`, `trials/t6_tempus_clock`, `trials/c2_tempus_clients`, `trials/c3_tempus_bridge`,
  `trials/c19_tempus_bridge_terms` and `trials/c20_tempus_calls` drive Silica nodes and Silica bridges with the test
  support, which is built on the extension's codec, session, admission checks and connection. In them the session of
  `lib/bees_tempus_pqnoise.py` meets the session of the Silica node, which is PQC_encrypt's, in both positions.
- `../gossip` runs four instances of the driver as one network (`python`), and two instances in a network with two
  instances of the Silica driver (`duo`), and one instance in each of the two networks that mix the drivers of
  several languages (`mixed`, `trio`). The trial `trials/c7_tempus_gossip` compares the checks of those runs with
  recorded ones.

The client, node and bridge trials of the Swift, Kotlin, C# and Rust extensions (`c5`, `c6` and `c8` to `c17`) also
use the test support, as the other side of several of their steps. They are recorded for macOS on Apple Silicon
only. In them the session of `lib/bees_tempus_pqnoise.py` meets the session of each of those four extensions.

## What is not covered

- The bridge role: the onward TRUST call and everything else of design section 17 that needs TRUST.
- A Python node that serves calls, or that calls, against a Silica node. Both were checked by this extension's own
  tests, between Python nodes. `trials/c20_tempus_calls` drives Silica nodes only, and in
  `trials/c7_tempus_node_python` the Python node serves no call.
- The node's check that the peer admitted for a call is the callee (`not the expected peer`). With `tempus/2` the
  handshake fails first, and no test reaches the check.
- `node.call` does not check the result's `req_id`, as the Silica node does not.
- The limit of the session's counter. A direction of a session seals at most 2^64 - 1 messages; nothing sends that
  many.
- Host names. The node dials dotted IPv4 addresses only, as the Silica node does, and listens on IPv4 only.
- A soak. Nothing here measures memory or behaviour over many hours or many peers.
- Linux AArch64, until its recorded outputs are in each trial's directory. The unit tests were run on a Mac only.

## Using it carefully

The extension is usable. These are the things to know and to do before relying on it.

What was tested and what was not:

- Over `tempus/2` (2026-12-22) the two unit test files (`test_bees_tempus_client.py`, 37 tests, and
  `test_bees_tempus_node.py`, 33 tests) pass on a Mac with Apple Silicon. The trials that run the extension against
  Silica nodes and bridges (`t3`, `t6`, `c2`, `c3`, `c19`, `c20` and `c7_tempus_node_python`) pass on that Mac, on
  Linux x86-64 (Ubuntu) and on Linux AArch64 (Debian 13), with outputs that are the same byte for byte on the
  three.
- Its behaviour is held to the Silica node's by the trial `trials/c7_tempus_node_python`, case by case, and by the
  unit tests against the recorded outputs of the Silica trials. The section "What is not covered" lists what no test
  reaches.
- Nobody but its author has read it. It has had no security review. That includes `lib/bees_tempus_pqnoise.py`, a
  handshake and a session written from the two documents. What speaks for it is that it interoperates with
  PQC_encrypt's session in the trials, in both positions, and that both refuse the same wrong handshakes.

What an application must supply or decide:

- The key and the token. In the trials they are test fixtures made from seeds that are written in
  this repository, and the test support makes tokens with a test producer's key. An application has its own key
  file and gets its token from the real producer. It never imports `testing/bees_tempus_testing.py` or
  `bees_tempus_client.py`.
- The public keys of the sentinels it joins through and of the bridges and sentinels it accepts, and how it comes by
  them. A wrong key for a sentinel means that the node reaches nobody there.
- Every value of the configuration. None has a default. The values the driver's `gossip` command states for itself
  are choices for an example on one machine.
- The refresh of its token, and the producer's new key when it changes. The node tells the application when its
  token is no longer valid; getting a new one is the application's work.
- The three choices under "The configuration" that differ from the Silica node's configuration and that the owner
  has not ruled on.

What in it deserves particular care:

- The two profiles of the codec. In the `TERM` profile a term has one Python form: a tuple is a `tuple`, a float a
  `float`, an integer an `int` of any size, a map whose keys are all atoms a `dict`, and any other map `Pairs`, its
  pairs in order. A bit string whose last byte is not whole is `BitString`, an improper list `ImproperList`, and a pid,
  reference, port or fun `Opaque`, which holds the term's bytes and is never interpreted. A Python `bool` has no form:
  write `Atom("true")`.
- `call_frame` writes integer arguments in the `TEMPUS` profile, as LIST_EXT, as before. `call_frame_terms` and
  `result_frame` write in the `TRUST` profile, as `term_to_binary/1` does, so a list of integers 0..255 is STRING_EXT.
  The `TRUST` profile is `TERM` restricted to TRUST's subset, the one a Silica bridge's check accepts: integers of up
  to 255 bytes of magnitude, floats, atoms, binaries, byte lists, proper lists, tuples and maps. It writes no integer
  beyond 255 bytes, `BitString`, `ImproperList` or `Opaque` (ValueError), and reads LARGE_BIG_EXT, bit strings, pids,
  references, ports, funs and every other tag as `unsupported`, and a list whose tail is not nil as `bad_tag`.
  Both were checked against bytes as `term_to_binary/1` writes them, not against a bridge.
- In the frames of `tempus/2` and the token the codec reads an integer of up to 64 bits of magnitude. In TRUST's frames, which
  `read_any` and so `dial()` read in the `TRUST` profile, an integer may be of up to 255 bytes. The `TRUST` profile
  nests up to 128 levels both ways (TRUST's ceiling of `term_depth_max`, NQ-28), counted from the term itself, so a
  frame's map is level 1 where the node's walk counts it 0; `TERM` keeps `bees_term_wire`'s 64.
- The private key is in a file that is not encrypted, where a Silica node's is kept by PQC_encrypt's key store and
  never leaves it. Protecting the file is the application's work. `Identity.write_key` writes it with the mode 0600
  and does nothing more. In memory the key is held by the `cryptography` package's key object for the process's
  whole life. Python cannot wipe it.
- The randomness of the handshake. The paper Post Quantum Noise describes a hardening, called SEEC there, that mixes
  a long-term secret into the randomness of each encapsulation. It changes nothing on the wire. PQC_encrypt does it;
  `lib/bees_tempus_pqnoise.py` does not, and takes its randomness from the `cryptography` package.
- A listener knows who its peer is only when the peer's first sealed message has opened. Message 1 of the handshake
  carries the dialer's key, but anyone who knows the listener's public key can write a message 1 that carries any
  key. The extension reads the dialer's first sealed message before it treats the key as the peer's and before it
  sends anything (`Session.confirm`). Code that uses `bees_tempus_pqnoise.respond` directly must do the same.
- The token in message 1 is not looked at. The dialer's token travels as the payload of message 1, and
  `respond` has an argument `check` through which a listener could judge it before it answers. Neither the
  extension's connection module nor the Silica node uses it: admission rests on the advert alone.
- Threads. Each connection has a thread of its own. `inflight_max` bounds the accepted connections that are served,
  but a connection above the limit still gets a thread for its handshake before it is closed, as the Silica node
  also completes that handshake. Nothing bounds the number of such handshakes in progress, and each costs the
  listener two ML-KEM-1024 encapsulations and one decapsulation.
