# The Silica example TEMPUS client

This is an example only. It must not be used in production. The reasons are in
[the directory's README](../README.md): its keys, certificates and tokens are test fixtures made from fixed seeds,
part of it exists to build wrong frames on purpose for the trials, and it has had no review as production code.

[What do I need to do to write a TEMPUS client?](../writing-a-tempus-client.md) lists what a client in any language
has to do.

## What is in here

The directory has two parts: a library, and a driver application that uses it.

| Path | What it is |
| --- | --- |
| `lib/bees_tempus_client.silica` | A pure unit. For each request a client can make it gives the frame to send, and it reads the replies. It also builds deliberately wrong frames, each by a named function, for the trials. |
| `lib/bees_tempus_client.part` | The active part for single connections: `tempus_client_start`, `tempus_client_dial`, `tempus_client_dial_to`, `tempus_client_set`, `tempus_client_answer`, `tempus_client_close`. |
| `lib/bees_tempus_peer.part` | The gossip part: `tempus_peer_boot` and `tempus_peer_start`. |
| `driver/peer.role` | The driver application: a thin program over `bees_tempus_peer.part` and `bees_tempus_client.part`. |
| `driver/gs.role`, `g1.role`, `g2.role`, `g3.role` | The values of one instance each: a sentinel and three tempus nodes (peer type `tempus_edge`). |
| `driver/Makefile`, `driver/lib/` | The build leaf of the driver: links to the units it compiles. |

### Why two of the library's files are parts and not units

Silica requires the place where a carrier is started to be in the program's root unit, and a root unit may not call
a function of a `dangerous_` unit. So code that dials or listens cannot be a library unit. It is written as a part,
and the tool `tools/bees_tempus_gen.py` pastes the parts a program names into its root unit, before the program's own
role files. A program that is a client names the parts it needs with `--part`.

### What the gossip part is

In the other three examples the gossip part is new code: the stores, the shuffle on a timer and the join are written
again in that language. In Silica they are not written again. They are BEES's own library, the units of `src/tempus`
(`bees_tempus_view`, `bees_tempus_store`, `bees_tempus_store_actor`, `bees_tempus_node`, `dangerous_bees_tempus_draws`)
and the node part `src/tempus/bees_tempus_node.part`. A Silica application uses that library by listing its units.
The single-connection part of this client already does the same for admission: every connection it makes is the
node's own connection actor.

So `bees_tempus_peer.part` is small. `tempus_peer_start(app, idn, net, sz)` starts the node library as an ordinary
member of a network:

- It is never externally driven. It reads the system clock through the TEMPUS native edge, each store ticks by its own
  timer, and the draws come from the platform's secure random source.
- A program built with it lists nothing of the test unit, so it holds no `tick` and no `clock` frame.
- Nothing has a default. Every value is an argument: the identity, the token, the listen address, the sentinels, the
  whitelist, the producer key, and for each store its capacity, shuffle length and tick.

### Naming the peer a dial means

A peer is named by its peer id, the SHA-512 of its public key. Its address is only where it was last seen to listen,
and any admitted peer may hold that address now. `tempus_client_dial(cl, addr, req, cid, flags)` sends its request to
whoever is admitted at the address. A caller that means one peer uses
`tempus_client_dial_to(cl, addr, req, cid, flags, expect)`, where `expect` is that peer's id (64 bytes):

- After admission and before the request is sent, the admitted peer's id is compared with `expect`. The id compared
  is the one admission checked against the SHA-512 of the key of the peer's TLS certificate, never one a frame only
  claims. When it is another peer, the connection closes with nothing sent, and the application is told
  `(:bees, 61, "unexpected_peer", descriptor, cid, 0, conn)`. The descriptor is that of the peer that answered, so the
  application can report it or forget it. In the words every library uses this outcome is
  `refused at=advert not the expected peer`.
- An `expect` that is not 64 bytes is the caller's error. Nothing is dialed, and the application is told
  `(:bees, 61, "expect_not_64", "", cid, 0, cl)`: `unreachable at=tls the expected peer id is not 64 bytes`.
- With the right peer the dial is `tempus_client_dial`, and `tempus_client_dial` itself is unchanged.

`bees_tempus_client@expect_text(why)` gives the two outcome texts for those two values of `why`, and `""` for any
other. Nothing changes on the wire: the other peer sees a completed admission and then a close, as from a dial with
no request. The expected id is given to the one connection's actor and is kept nowhere else.

The node's own call does the same check with no new argument, because the descriptor it is given names the callee
(below). Gossip's own dials (a store's shuffle, the join's samples) name nobody and are not checked.

## The driver application

`driver/peer.role` passes values to `tempus_peer_start` and prints what the peer tells its application. The peer's
own lines are printed by the library: the join, every tick, and the peer it shuffles with.

The driver also starts the single-connection part, `tempus_client_start`, with the same identity. Every 700 ms it
dials its own peer over loopback and asks for a `sample` of one store: the tempus store, the sentinel store and the
bridge store in turn. For each peer in a reply that it had not seen in that store it prints
`learned STORE ID16 HOST:PORT`. This is how a Silica application learns who its peer knows. A store is reached over
`tempus/1` only; the node library has no call that returns one, by design.

Calls between tempus nodes (design milestone T9; written 2026-11-30, not yet run). The driver makes none and serves
none: a call or a cast sent to its peer is closed with no reply, and the peer's line is `permission_denied` with the
`m:f/arity` text. An application that wants them uses three things:

- To call: `bees_tempus_client@pick_peer(body, count, draw)` takes the descriptor of one entry from a `sample_reply`
  of the peer's tempus store (or bridge store), and `tempus_node_call(peer, app, store, descriptor, frame, tag)` of
  the node part has the peer dial that node under its own identity and send the one frame
  (`bees_tempus_client@call_frame` or `cast_frame`). The application is told `(:bees, 88, result frame, "", tag, 0,
  peer)` or `(:bees, 89, "closed", why, tag, removed, peer)`. A callee that cannot be reached is removed from the
  store by the peer itself; nothing is repeated. The request goes to the peer with the descriptor's id or to no one:
  when another peer is admitted at the descriptor's address, the peer closes after admission with the request not
  sent, removes the callee from the store, writes
  `call: to ID8 at ADDR dN: not the expected peer (answered by ID8)` and then its usual removal line
  `call: ID8 is removed from the STORE store`, and tells the application
  `(:bees, 89, "closed", "not the expected peer", tag, 1, peer)`. The peer that answered is left as it is.
  `pick_bridge`, which gives an address, is for a program that has only single connections; such a program names
  its peer with `tempus_client_dial_to`.
- To serve: paste `src/tempus/bees_tempus_serve.part` after the node part, list the units it names, generate the MFA
  table (`tools/bees_trust_gen.py mfa --depth N`) and the spec unit (`tools/bees_tempus_gen.py spec --tempus-node`),
  and start the node with `tempus_node_serve(app, idn, net, sz, drv, lim)` in place of `tempus_peer_start`. `lim` is
  the record of bounds a bridge's application passes; there are no defaults. Each admitted call or cast comes as
  `(:bees, 90, args, "m:f/arity", slot, 1 call or 2 cast, rq)`, which the application answers once with
  `bees_tempus_bridge@rq_result`, `rq_fail` or `rq_run`. Just before it comes `(:bees, 91, peer id, peer type,
  type code, 1 call or 2 cast, rq)`, with the same `rq`: the admitted caller's peer id (the SHA-512 of the key it
  proved in TLS) and the type its token states, so the application can tell callers apart. An application that does
  not need them ignores op 91.
- `net.depth`: every program passes `term_depth_max` in `net` (1 to 128). It is the nesting limit of a call, cast or
  result frame, and the `N` of `--depth`. The driver passes 6, which is what a configuration without the key means.

`trials/c20_tempus_calls` (`roles/caller.role`, `roles/served.role`) has an application of each kind.

A Silica program here reads no command line and no file. The values of one instance are compiled in, from that
instance's role file. That is why there are four programs:

| Program | Role | Identity | Listens on |
| --- | --- | --- | --- |
| `dangerous_gs` | the sentinel | `sentinel` | 127.0.0.1:24800 |
| `dangerous_g1` | a tempus node | `node` | 127.0.0.1:24801 |
| `dangerous_g2` | a tempus node | `other` | 127.0.0.1:24802 |
| `dangerous_g3` | a tempus node | `x1` | 127.0.0.1:24803 |

Each tempus node is given the sentinel's address and nothing else. The identities are the TEST ONLY ones of
`tools/bees_tempus_ids.py`. The tokens are valid from 1000 to 4000000000 seconds after 1970, because these programs
read the system clock.

## How to run it

You need the Silica compiler that BEES is pinned to (`tools/silica.generation`), OpenSSL 4.1.0 or later, python3
with the `cryptography` package, make and clang.

From the top of the BEES tree:

```
make -C example_tempus_clients/silica/driver gossip
```

This builds the four programs, which takes about three minutes, and runs them together as one network for a few
seconds. `SILICA_COMPILER=/path/to/silica-compiler` may be given on the make command line.
[The gossip README](../gossip/README.md) says what the printed check means, and how the mixed network uses the
sentinel and one tempus node of this driver beside the Python, Kotlin and Swift drivers.

The programs are started and stopped by the runner. None is meant to run alone.

## What it was checked against

- `trials/c7_tempus_gossip` runs the four programs as one network, and runs the sentinel and one tempus node in a network
  with the Python, Kotlin and Swift drivers. Both were run on the Mac and their checks are recorded.
- The single-connection part is checked by `trials/t2_tempus_frames`, `trials/c2_tempus_clients` and
  `trials/c3_tempus_bridge`. Its files moved into `lib/` unchanged, apart from one comment line.
- The check of the peer a dial means was written on 2026-12-04 and is not yet built or run. Its cases are steps 11
  to 13 of `trials/c2_tempus_clients/cs.role` (`tempus_client_dial_to`) and steps W1 to W3 of
  `trials/c20_tempus_calls` (the node's call).

## What it does not cover

- A sentinel's application samples its own peer like any other. A sentinel puts every peer that asks it for a sample
  into its store of that peer's type, and here that peer is itself; the merge drops an entry that names the peer
  itself, so nothing changes. Its certificate must be in its own `tempus` whitelist for that connection.
- The single-connection part takes the time as a value. The driver passes 1500, which is inside every token of the
  example. A real application would pass the time it reads.
- The driver's values are compiled in. A change of port, identity or sentinel needs a new role file and a build.
- The gossip part was run only on one machine, with test keys, for a few seconds at a time.
- What the node library does not do, a peer built with this part does not do either.
