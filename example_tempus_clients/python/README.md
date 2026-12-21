# The Python TEMPUS extension

This directory holds the Python extension for TEMPUS. An extension is code in a language other than Silica that lets an
application written in that language take part in a TEMPUS network. TEMPUS is the gossip membership mode of BEES: nodes
find each other by exchanging small signed records over mutually authenticated TLS 1.3 connections.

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

There is one implementation of each thing: one codec, one connection module, one node, one test support.

## The layout

| Path | What it is |
| --- | --- |
| `lib/` | The extension: seven modules. An application puts this directory on its module path. |
| `testing/bees_tempus_testing.py` | The test support. Only tests and trials import it. |
| `driver/tempus_peer.py` | The driver application: a command line over the extension. |
| `bees_tempus_client.py` | A plain name for the test support, the name the trial tools import. An application never imports it. |
| `test_bees_tempus_client.py` | Tests of the codec, the frames and single connections. |
| `test_bees_tempus_node.py` | Tests of the node. |
| `Makefile` | `make test` runs both test files; `make gossip` runs four instances of the driver as one network. |

## The files, and the line between the extension and the test support

The extension is seven modules in `lib/`. An application imports these and nothing else.

| Module | What it holds |
| --- | --- |
| `bees_tempus_codec.py` | the frames: the writer and reader of every `tempus/1` message, every bound, the token's structure, and the structure check a node makes before it looks at a frame's kind. Its Erlang external term format has three profiles: `TEMPUS`, the subset tempus/1 frames and the token use (the default); `TERM`, every term BEES's Silica codec carries (tuples, floats, integers of any size, byte lists, improper lists, bit strings, maps with keys of any type, and pids, references, ports and funs carried as their own bytes); and `TRUST`, the part of `TERM` that TRUST carries (`src/trust/bees_trust_frame.silica`): no integer of more than 255 bytes, bit string, improper list, pid, reference, port or fun. TRUST's call, cast and result frames use `TRUST`. |
| `bees_tempus_admission.py` | the checks one peer makes of another, in the node's order: the channel binding, the token rules, the `tempus` whitelist rule, the identity hash, the producer's signature, the proof of possession |
| `bees_tempus_peer.py` | one connection: mutual TLS 1.3 with the `tempus/1` profile, frames, admission in both positions, `dial()` and `Listener` for a peer that is not a node |
| `bees_tempus_view.py` | the view of one store, as pure functions |
| `bees_tempus_store.py` | one store's steps: tick, reply, failed, request, sample, insert, drop |
| `bees_tempus_config.py` | a node's configuration: the keys, bounds and refusals of the `tempus` section of `bees.config` |
| `bees_tempus_node.py` | the node |

The test support is one module, `testing/bees_tempus_testing.py`, in a directory of its own so that an application
that takes `lib/` does not take it. It holds everything that exists only so that the trials can
test nodes: the two test-only frames `tick` and `clock`, token making (a token is made by the producer, never by a
peer), keys from fixed seeds that are written in this repository, fixed nonces, and peers that misbehave on purpose. It
also holds a clock, a timer source and a random source that a test steps by hand. No module of the extension imports
it, and the trial `trials/c7_tempus_node_python` fails if any module of the extension contains any of those things.

`bees_tempus_client.py` is a plain name for the test support. The trial tools of every language import that name
(`import bees_tempus_client as c`), and it is a thin module that passes on every name of the test support.

`test_bees_tempus_client.py` and `test_bees_tempus_node.py` are the tests. Run them from the BEES root directory:

```
make -C example_tempus_clients/python test
```

## What an application must install

- Python 3. The version used here is 3.14.5. The extension uses no syntax or module newer than Python 3.8, but no
  other version was run.
- A Python whose `ssl` module is built over OpenSSL 3.5 or later. TEMPUS connections use the key exchange group
  X25519MLKEM768 and no other, and OpenSSL has that group from 3.5 on. The version used here is OpenSSL 3.6.2. Check
  with `python3 -c "import ssl; print(ssl.OPENSSL_VERSION)"`.
- The `cryptography` package, for Ed25519 signatures and for reading certificates. The version used here is 46.0.3.
  Install it with `python3 -m pip install cryptography`.

Nothing else is needed. The Silica compiler and the BEES sources are needed only to run Silica nodes to test against.

## How an application starts a node

The application must have, before it starts a node:

- an Ed25519 key pair, in a file (PEM, PKCS8, not encrypted), and a certificate self-signed over that key, in a file
  (PEM). The key is the node's TEMPUS identity.
- a token from the producer for that key, of the node's own type. The producer is the party that decides who may be a
  member; getting a token from it is the application's job.
- the producer's current public key and its key identifier, called `kid`.
- for every bridge and sentinel the node accepts: that node's TEMPUS certificate, as a PEM file in one directory. This
  directory is the `tempus` whitelist.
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
    "sentinels": [("192.0.2.1", 7400, "sentinel-1.pem")],
    "edge": {"capacity": 32, "shuffle_length": 8, "tick_ms": 10000},
    "bridge": {"capacity": 8, "shuffle_length": 4, "tick_ms": 30000},
    "sentinel": {"capacity": 8, "shuffle_length": 4, "tick_ms": 30000},
    "producer_key": ("k1", bytes.fromhex(sys.argv[1])),
    "identity_keyfile": "identity-key.pem", "identity_certfile": "identity.pem",
    "whitelist_cert_dir": "tempus-whitelist",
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

The constructor also takes `atoms`, the atoms the application's program holds beyond the 68 of a production node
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
| `sentinels` | a list of `(host, port, cert_name)` | 1 to 16; required unless the role is `"sentinel"`; the host is an IPv4 literal; `cert_name` is a file name in `whitelist_cert_dir` |
| `edge`, `bridge`, `sentinel` | each `{"capacity", "shuffle_length", "tick_ms"}` | capacity 1 to 256; shuffle_length 1 to 64 and at most the capacity; tick_ms 100 to 3600000 |
| `producer_key` | `(kid, key)` | kid 1 to 64 bytes; key 32 bytes, or 64 hex digits |
| `identity_keyfile`, `identity_certfile` | paths | an Ed25519 key; the certificate self-signed over it |
| `whitelist_cert_dir` | a path, optional | every file whose name ends in `.pem` and not in `-key.pem` is one entry; the entries are numbered in the order of their names |
| `shuffle_timeout_ms` | an integer | 100 to 60000; one bound for a whole connection |
| `inflight_max` | an integer | 1 to 64 |
| `clock_skew_ms` | an integer | 0 to 300000 |
| `clock_back` | `"follow"`, `"hold"` or `"stop"` | |
| `clock_back_limit_s` | an integer | 0 to 86400; required under `"stop"`, refused otherwise |
| `clock_fail` | `"continue"` or `"pause"` | |
| `clock_read_ms` | an integer | 100 to 60000 |
| `join_retry_initial_ms`, `join_retry_max_ms` | integers | 100 to 3600000; the maximum not below the initial |
| `edge_spec`, `bridge_spec`, `sentinel_spec` | optional, `"none"` when absent: `"none"`, `"any"`, a dict `{module: "any" \| "all" \| [(function, arity), ...]}` or a list `[(module, ...)]`, the forms of `tools/bees_conf.py`'s `parse_spec` | what an admitted peer of that type may call on a node that serves calls; on a tempus node only `edge_spec` may be other than `"none"` (NQ-26), on a sentinel none of them (NQ-27) |
| `term_depth_max` | an integer | 1 to 128; required when a spec is not `"none"`; without it the node is given 6. The nesting limit of a whole `call`, `cast` or `result` frame (NQ-28); `tempus/1` frames keep 6 |

Not configuration: the node's token and the address it advertises. They are arguments of `Node(...)`, as the Silica
node takes them from its application.

Three things differ from the Silica node's configuration, and each is a choice the owner has not ruled on:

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
| `key_rotated` | `kid`, `dialed` | a peer answered the node's advert with `key_rotated` and named that `kid` |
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
  Each `ServedCall` also carries `peer_id`, the admitted caller's peer id (the SHA-512 of the key it proved in TLS),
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
(`bees_tempus_codec.call_frame_terms`). The node dials once under its own identity, sends one frame and repeats
nothing. Its lines are the Silica node's: `call: to ID8 at ADDR dN`, `call: ID8 answered dN`, `call: ID8 closed, WHY
dN`, `call: ID8 is removed from the STORE store`, `call: not made: WHY`. A callee that could not be dialed, failed the
handshake or admission before the request was sent, or timed out, is removed from the store; a close after the request
was sent (a refusal, a failed function, every cast) leaves it. Only a tempus node calls (NQ-26), never a sentinel
(NQ-27). The whole call is bounded by `shuffle_timeout_ms`: set it above the callee's call timeout. A callee is
checked after admission and before the request: when the peer admitted at its address is not the callee (its id is not
the callee's `id`), the node closes without sending, tells `call_closed` with why `not the expected peer` and removed
true, removes the callee from the store, leaves the peer that answered as it was, and writes `call: to ID8 at ADDR dN:
not the expected peer (answered by ID8)`.

`bees_tempus_peer.dial(..., expect=ID)` (the 64-byte peer id the caller means to reach) closes after admission and
before sending the request when the admitted peer's id differs, with `refused at=advert` and the reason `not the
expected peer` (the outcome's `advert` still says who answered); an id that is not 64 bytes dials nothing
(`unreachable` at `tls`, `the expected peer id is not 64 bytes`). `expect=None`, the default, checks nothing.

The node also writes lines: its own (`join: ...`, `tick ...`, `clock: ...`) and its audit lines (`[tempus audit]
EVENT peer=... WHAT aN`). They have the wording of the Silica node's lines, so that an operator can compare the two.
They go to the function given as `log`, or to standard output when none is given, as the Silica node's do. No line
holds a time of day, a key or a token.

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
    --cert node.pem --key node-key.pem --token node.token --addr 127.0.0.1:24801 \
    --producer-pub HEX --kid k1 --skew 10 --timeout-ms 3000 \
    --store-edge 8:4:500 --store-bridge 8:4:5000 --store-sentinel 8:4:1000 --join-retry-ms 500:2000 \
    --sentinel 127.0.0.1:24800 --whitelist-cert sentinel.pem
```

The command line of `gossip` is older than the node and has fewer values than the node's configuration. The driver
supplies the rest itself, and each of these is the driver's choice for the gossip example, not a default of the
extension and not a recommendation:

- `inflight_max` is 16, `clock_back` is `follow`, `clock_fail` is `continue`, and `clock_read_ms` is 1000. They are in
  one place in the driver, `GOSSIP_CHOICES`.
- The role is taken from the type of the token.
- `--skew` is in seconds and becomes `clock_skew_ms`.
- The certificates named with `--whitelist-cert` are copied into a directory made for the run, which becomes
  `whitelist_cert_dir`. The configuration names one whitelist certificate for each sentinel, and the command line
  gives a sentinel's address only, so the driver names the first whitelist certificate for every sentinel. The node
  uses that name only to check that it is in the whitelist. Which certificate a sentinel presents is judged on each
  connection by the whitelist rule.
- `--now SECONDS` gives the node a clock that always reads that time, through the constructor argument a test uses.
- `--trusted-cert` is read and not used. The node accepts a certificate it has never seen.

Four instances of the driver as one TEMPUS network on this machine, one sentinel and three tempus nodes:

```
make -C example_tempus_clients/python gossip
```

Each tempus node is given the sentinel's address and nothing else. The run ends when every instance has learned of
every tempus node. [The gossip README](../gossip/README.md) says what the printed check means. The same driver is one member of
the networks there that mix the languages.

## What is tested, and by which trial

- `test_bees_tempus_client.py`: the codec and the frames against the recorded output of `trials/t2_tempus_frames`,
  the `TERM` profile against bytes as `term_to_binary/1` writes them (the same cases as the Swift extension's), the
  `TRUST` profile's refusals against the reasons of `bees_trust_frame`'s check, and single connections of the extension's `dial` and `Listener` and of the test support.
- `test_bees_tempus_node.py`:
  - the stores, by running the tools' own view and store tests with the extension's modules in the place of the two
    independent models, so that every line of the recorded outputs of `trials/t0_tempus_view` and
    `trials/t1_tempus_store` is computed again by the extension and compared;
  - the stores again, by giving the same random inputs to the extension's view rules and store and to the two
    independent models `tools/bees_tempus_view_model.py` and `tools/bees_tempus_store_model.py`, and requiring the
    same view after each of 1200 steps;
  - the clock's decisions, by computing every line of the recorded output of `trials/t0_tempus_clock` again;
  - admission, with every case of `trials/t4_tempus_admission` and that trial's recorded reasons;
  - the configuration's refusals, with the cases and words of `tools/test_bees_tempus_conf.py` and the boot refusals
    of `trials/c4_tempus_boot`;
  - the specs and `term_depth_max` with the words of `tools/bees_tempus_conf.py`, and the serve boot refusals;
  - the nesting limit of TRUST's frames (`kind_at`, `why_refused_at`) and TRUST's request check with its words;
  - a node that serves no call, a tempus node that serves calls (each check of the table, the score, NQ-19), a failed
    function and the call timeout, and a tempus node that calls another (an answer, a cast, a lost callee removed);
  - the node's structure check, and that the atoms it holds are exactly the 68 of the Silica node's two atom files,
    `src/tempus/bees_tempus.atoms` and `src/trust/bees_trust.atoms`, so that a `call` or `cast` naming any other
    atom is refused as `unknown_atom`, as the Silica node refuses it;
  - that a reply must be the reply of its request and that its entries are verified;
  - nodes in one process, stepped by hand.
- `trials/c7_tempus_node_python` runs Python nodes and Silica nodes in one network on the loopback address:
  - a Python sentinel joins through a Silica sentinel, and a Silica tempus node joins through that Python sentinel;
  - shuffles started by each side and answered by the other, in the tempus store and in the sentinel store;
  - 44 hostile cases, each sent to the Silica sentinel and to the Python sentinel by the same peer with the same
    bytes. The trial requires the audit lines the two nodes write to be the same, word for word;
  - a Python node that is not a test node (`r_app.py`, a process of its own) and a Silica node built without the test
    unit: the Silica node joins through the Python node, the Python node shuffles with it on its own timer, and both
    refuse the test-only `tick` and `clock` frames in the same words;
  - the clock's choices on Python nodes: the hold beginning and ending, going on with the last reading, the wait for
    the clock with a connection closed as `clock_refused` and a join request that waits, a step back inside the limit,
    and the stop above it with a connection closed as `clock_stopped`; and an expired own token, a new token and a new
    producer key;
  - the extension's `dial` and `Listener` as a peer that is not a node, against a Silica node and against peers that
    answer wrongly.
- The trials that existed before (`t2_tempus_frames`, `t3_tempus_nodes`, `t6_tempus_clock`, `c2_tempus_clients`,
  `c3_tempus_bridge`) and the client, node and bridge trials of the Swift, Kotlin, C# and Rust extensions (`c5`, `c6`
  and `c8` to `c17`) use the test support, which is built on the extension's codec, admission checks and connection.
- `../gossip` runs four instances of the driver as one network, and one instance in networks with the drivers of the
  other languages. The trial `trials/c7_tempus_gossip` compares the checks of those runs with recorded ones.

## What is not covered

- The bridge role: the onward TRUST call and everything else of design section 17 that needs TRUST. A tempus node's
  serving and calling are covered above; they were checked by this extension's own tests, not yet against a Silica
  node in a trial (`trials/c20_tempus_calls` drives Silica nodes only).
- `node.call` does not check the result's `req_id`, as the Silica node does not.
- Host names. The node dials dotted IPv4 addresses only, as the Silica node does, and listens on IPv4 only.
- A soak. Nothing here measures memory or behaviour over many hours or many peers.
- Any platform but the Mac the trials ran on. A Linux run of `trials/c7_tempus_node_python` has not been made, and
  its `platforms` file declares it for the Mac only until Linux goldens are recorded.

## Using it carefully

The extension is usable. These are the things to know and to do before relying on it.

What was tested and what was not:

- It was first run on one machine: a Mac with Apple Silicon, Python 3.14.5, OpenSSL 3.6.2 and `cryptography` 46.0.3.
- On 2026-12-21 the two unit test files (`test_bees_tempus_client.py`, `test_bees_tempus_node.py`) were also run, and
  pass, on: the same Mac with Python 3.15.2 and OpenSSL 4.1.0 (so the `set_groups` path below has now been run by the
  unit tests) and with Python 3.14.2 and OpenSSL 3.6.1; Linux x86-64 with Python 3.15.2 and OpenSSL 4.1.0; Linux
  AArch64 (Debian) with Python 3.13.5, OpenSSL 3.5.9 and `cryptography` 43.0.0. The trial was not run on Linux with
  those versions.
- Certificate compression (RFC 8879) is turned off on every connection, in both directions. An OpenSSL built with a
  compression library (Debian's is) sends the Certificate message compressed; the extension reads the plain message
  to learn a caller's certificate, and before this was turned off a node on such a machine refused every caller
  (`unknown_ca`). Python's `ssl` has no names for the two OpenSSL options, so the extension sets their bits.
- Its behaviour is held to the Silica node's by the trial `trials/c7_tempus_node_python`, case by case, and by the
  unit tests against the recorded outputs of the Silica trials. The section "What is not covered" lists what no test
  reaches: the bridge role, calling a bridge from a node, host names, and any measurement of memory or of many hours
  or many peers.
- Nobody but its author has read it. It has had no security review.

What an application must supply or decide:

- The key, the certificate and the token. In the trials they are test fixtures made from seeds that are written in
  this repository, and the test support makes tokens with a test producer's key. An application has its own key and
  certificate files and gets its token from the real producer. It never imports `testing/bees_tempus_testing.py` or
  `bees_tempus_client.py`.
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
- In tempus/1 frames and the token the codec reads an integer of up to 64 bits of magnitude. In TRUST's frames, which
  `read_any` and so `dial()` read in the `TRUST` profile, an integer may be of up to 255 bytes. The `TRUST` profile
  nests up to 128 levels both ways (TRUST's ceiling of `term_depth_max`, NQ-28), counted from the term itself, so a
  frame's map is level 1 where the node's walk counts it 0; `TERM` keeps `bees_term_wire`'s 64.

- A private hook of Python's `ssl` module. A node running TEMPUS must accept a connection from a certificate it has never
  seen, and check the certificate itself afterwards. Python's `ssl` gives a server the client's certificate only when
  it verifies it against trust anchors loaded beforehand, and it has no verification callback. The extension uses
  `SSLContext._msg_callback`, an attribute whose name begins with an underscore, which Python provides for debugging
  and does not document. Through it the extension reads the client's certificate out of the handshake messages and
  makes that certificate the only trust anchor of that one connection, so the handshake completes and the extension's
  own checks then judge the certificate. The same hook is how the extension learns which key exchange group the
  handshake chose. If a Python release removes or changes the hook, the extension refuses to start a node and says
  why. It does not fall back to something weaker. Check this on every new Python release before using it.
- The key exchange group on Python 3.15. Before 3.15 Python cannot name the groups it offers; the extension relies on
  OpenSSL 3.5 or later offering X25519MLKEM768 and refuses a connection that chose another group. Python 3.15 has
  `SSLContext.set_groups`, and the extension calls it when it exists. That path was not run: every test and
  trial ran on Python 3.14.
- The third TLS 1.3 cipher suite, TLS_AES_128_GCM_SHA256, cannot be taken out of Python's offer. A connection that
  negotiated it is refused after the handshake. A Silica node never chooses it.
- Threads. Each connection has a thread of its own. `inflight_max` bounds the accepted connections that are served,
  but a connection above the limit still gets a thread for its TLS handshake before it is closed, as the Silica node
  also completes that handshake. Nothing bounds the number of such handshakes in progress.
- The private key is held in memory by the `cryptography` package's key object and by the TLS library, for the
  process's whole life. Python cannot wipe it.
