# trust_mesh: five TRUST nodes that all call each other

This example runs five BEES nodes in TRUST mode on one machine. Every node is a TRUST server and also a TRUST client of
the other four. That is a complete mesh: 5 nodes, 20 directed pairs (n1 calls n2 is one pair, n2 calls n1 is another).
All traffic is inside PQNoise sessions (pqKK with ML-KEM-1024, AES-256-GCM and SHA-512) made by PQC_encrypt. TRUST
has no other link: there is no TLS and no certificate here.

A node is known by its ML-KEM-1024 public key. Its fingerprint is the SHA-512 of that key. The node's secret is made
and kept by PQC_encrypt (in the Keychain on macOS, bound to a TPM on Linux) and never leaves it. The example makes
five new identities in every run and removes them when the run ends.

## What you need

- The Silica compiler (`make compilers` at the top of the tree installs the latest release).
- PQC_encrypt, installed with `make ext` at the top of the tree.
- On Linux: a TPM 2.0. The trial gives itself a software TPM, so it needs `swtpm` and `libtss2-dev`.
- python3, make and clang.

## How to run it

From this directory:

```
make start SILICA_COMPILER=/path/to/silica-compiler
```

This builds the program (several minutes: PQC_encrypt is a large unit), runs the mesh once (about fifteen seconds), and
prints the check and the output of node 1. If you leave `SILICA_COMPILER` out, the compiler of `tools/silica.mk` is used.
Write it on the make command line; a value in the environment is not read.

As a trial, from the top of the tree:

```
SILICA_COMPILER=/path/to/silica-compiler tools/run_all_trials.sh --local-only --only n5_trust_mesh
```

The trial is `trials/n5_trust_mesh`. It builds and runs this example and compares six outputs with the recorded ones.

## What is in here

| Path | What it is |
| --- | --- |
| `roles/mesh.role` | The program of a node. The same for all five. |
| `lib/mesh_demo.silica` | The function a node offers to its peers, `mesh:relay/2`. |
| `mesh.trust` | The list of functions a peer may name. One line. |
| `node.atoms` | The atoms the program adds to BEES's own. |
| `mesh_run.py` | Makes the identities, starts the five programs, stops them, and writes the check. |
| `nodes/n1` to `nodes/n5` | Made by the runner: one working directory per node, which holds its key store. |
| `mesh.*.scout` | The recorded outputs (one set per platform). |

There is one program, `dangerous_mesh_node`. It is run five times. Only what it is told when it starts differs.

## The configuration of a node

BEES reads no configuration file. An application passes BEES a record of values (`contract/bees-specification.md`,
the TRUST configuration record). Where the application gets those values is its own business. This example takes them
from the program's arguments, because the keys are new in every run. `roles/mesh.role` builds the record in `cfg`.

**Making an identity.** A node is first run with the one argument `new`:

```
[trust] an identity was made and is kept in PQC_encrypt's key store; handle: 1
[trust] public key: 9f3c... (3136 hex digits)
[trust] fingerprint: 3c99... (128 hex digits)
```

The handle and the fingerprint are what the node says about itself afterwards. The public key is what its peers need.

**Running a node.** Node 3 is then started with: its number, its handle, its fingerprint, and the fingerprint and
public key of each of the other four nodes. From these the program builds:

- `identity`: the handle and the fingerprint of node 3.
- `peers`, the whitelist: who may call node 3. The keys of n4, n5, n1 and n2. Each may call `mesh:relay/2` and nothing
  else. This is what makes node 3 a server.
- `pins`: whom node 3 may call. The addresses of the other four nodes, each with that node's key. This is what makes
  node 3 a client. If the node at an address holds another key, the handshake fails and the call fails.
- The listen address `127.0.0.1:24403`. The ports are the block of `n5_trust_mesh` in `tools/trial_ports.py`: port
  24401 is node 1, and so on to 24405.
- `session`: with sessions, one connection to a peer carries every call to that peer. `idle_ms` is 30 seconds, longer
  than the run, so no connection closes while the example runs.

When a node starts, BEES checks every fingerprint against the SHA-512 of the key beside it, and asks PQC_encrypt
whether each key is one ML-KEM-1024 may use. A node whose record fails either check does not start.

A deployment that keeps its values in a `bees.config` file writes `identity_handle`, `identity_fingerprint`, a
whitelist of public key files and a pin file (`development-plan/bees-config-file.md`, section 5.3).

## What the nodes do

A baton goes round the mesh. The node that holds it calls `mesh:relay([Hop, Caller])` on one other node. The node that
answers now holds the baton and makes the next call. Node 1 starts.

A node calls its four servers in the order of its pins: the next node, then the node two on, three on, four on. With
that order the baton uses each of the 20 directed pairs once and comes back to node 1. That is one lap. The example
runs two laps:

- Lap 1 (hops 1 to 20) opens the 20 connections, one for each directed pair. Each is one PQNoise handshake.
- Lap 2 (hops 21 to 40) makes 20 more calls over the connections that are already open. No new connection is made.

At the end every node holds eight open connections: four it opened and four it accepted.

The answer to a call is `Hop * 100 + Caller * 10 + the number of the node that answered`. So the line

```
hop 9: n2 called 127.0.0.1:24404 mesh:relay([9, 2]): {ok, int 924}
```

says that node 2 called the address of node 4 at hop 9, and that node 4 answered (the last digit).

## The check

`mesh.check.sout` is written from the output of all five nodes. A call is counted only when its answer is `{ok, int N}` and
N names the node at the address that was called.

```
identities made, each fingerprint the SHA-512 of its public key (checked here, without PQC_encrypt): 5 of 5
calls answered by the right node, caller in rows, server in columns (2 laps, so 2 for every pair):
     n1  n2  n3  n4  n5
n1    -   2   2   2   2
n2    2   -   2   2   2
n3    2   2   -   2   2
n4    2   2   2   -   2
n5    2   2   2   2   -
directed pairs with every call answered: 20 of 20
calls answered: 40 of 40
hops in order, none twice, none missing: yes
calls with another outcome: 0
PQNoise sessions established, n1 to n5: 8 8 8 8 8
sessions ended before a node's done line: 0
failure lines before a node's done line: 0
nodes that printed their done line: 5 of 5
nodes that ended with exit=0: 5 of 5
```

The other five recorded outputs, `mesh.n1` to `mesh.n5`, are what each node printed up to its `done` line: the boot
lines, one line for each call it made, and the audit lines of each connection. A fingerprint is new in every run, so
the recorded outputs show `<fp of n3>` in its place.

## What this example does not show

- The calls are made one at a time, with a wait of 200 ms before each. The nodes never call at the same moment. The
  reason is a Silica defect (SD-49 in `development-plan/silica-defects.md`): two actors of one program that print at the
  same moment can mix their lines, and then the output cannot be compared with a recorded one. So this example shows
  that every pair works and that all 20 connections stay open together. It does not show load.
- All five nodes run on one machine, on 127.0.0.1. Two machines are the business of `trials/x2_interchange_trust`.
- No node is stopped and started again, and no call is refused. The refusals (a wrong pin, a key that is in no
  whitelist, a key that is not the one its fingerprint names) are in `trials/n6_trust_pq`.
- What a node prints after its `done` line is not compared. When the nodes are told to exit, the order in which their
  connections end is not fixed. That part of the output is kept in `mesh.nK.raw`.
- The baton's route comes from the order of the pins. If you change that order, the baton may stop before it has
  used every pair, and the check will say so.
