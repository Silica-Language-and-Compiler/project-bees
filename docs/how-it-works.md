---
title: How BEES works
nav_title: How it works
layout: default
permalink: /how-it-works/
---

# How BEES works

A short account of the pieces of BEES and how a BEES program is put together. Each piece is specified in full in [the BEES Specification](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/bees-specification.md); the section numbers below are that document's.

## The path from source to program

1. A language-to-Silica compiler reads a BEAM-language program and writes Silica units, plus small text files called manifests beside them.
2. BEES's generators, Python scripts under `tools/`, read the manifests and write the generated units: the program's atoms, its module table, its message codecs, and the root unit that holds `main`.
3. The Silica compiler builds all of it, the compiler's output and BEES's own units together, into one native program.

Nothing is interpreted and no bytecode is loaded. Everything generated is sorted, so the same manifests give byte-identical units.

## The target contract and the conformance kit

The target contract is the language-neutral statement of what a compiler must emit for its output to run on BEES, and of what BEES provides in return. It lives in [contract/so-you-want-to-write-a-compiler.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/so-you-want-to-write-a-compiler.md).

The conformance kit, in [contract/conformance/](https://github.com/Silica-Language-and-Compiler/project-bees/tree/main/contract/conformance), is how a compiler shows that it follows the contract: eight small reference programs, each with the exact output it must produce, and a checker for the file in which a compiler records the choices it made. The kit tests behaviour, not source text.

See [For compiler writers]({{ '/compiler-writers/' | relative_url }}).

## The on-node shim

These units are the same in every mode. A program uses the ones it needs. All are built.

| Unit | What it does |
| --- | --- |
| `bees_term` | The term model: how any value that crosses a module, actor or network boundary is held. Version 0, provisional |
| `bees_recv` | The save queue for selective receive. Messages that did not match a `receive` are kept, oldest first, and selected from when the process next enters a receive |
| `bees_exit` | The exit listener and the exit hub. Silica sends every failure report to one registered reporter; the listener parses each report and the hub keeps Silica's full detail and counts by reason |
| `bees_reporter` | A plain failure reporter that prints every failure report the runtime produces |
| `bees_atoms` | Generated. The only unit that may write a BEAM atom literal. Every other unit reaches an atom through it |
| `bees_modules` | Generated. The module table: dispatch by module, function and arity, for `apply/3` and funs |
| `bees_place` | Placement and balancing of actors across cores |

One consequence of the atom rule matters for security. A peer cannot create an atom: an atom a peer sends that the program does not hold cannot be decoded, and a frame that names one is refused.

## Placement across cores

`bees_place` is the BEAM's load balancing, done with Silica's `migrate_actor`. Silica schedules the actors on each core. BEES balances and places them across cores.

- On an operating system, a "core" is one of the Silica runtime's carrier threads, and exclusive placement is never guaranteed, because the operating system owns the cores.
- On a raw board, it is a chip core. The code is the same.

Silica's runtime reports no load, so each balanced process reports its own. A process calls `turn` once in each dispatch; every so many dispatches it reports to the run-queue actor of its core, which answers where the process is to be from now on. A move takes effect at the end of that dispatch. A process that never calls `turn` is never moved.

This is built and trialled on the three hosted platforms. Work stealing, compaction and per-priority limits are not built. On the ESP32-S3, a balancing program is written (`examples/esp32s3_balance`).

## The two inter-nodal modes

A node runs in exactly one mode. No node is both. The two modes share no code.

| | SEMP mode | BEAM mode |
| --- | --- | --- |
| What it is | TRUST, TEMPUS, or both in one program (a bridge) | Standard Erlang distribution |
| Default | Yes | No. An explicit downgrade, for talking to Erlang/OTP nodes |
| Peer identity | The SHA-512 of the peer's ML-KEM-1024 public key. TRUST calls it the fingerprint, TEMPUS the peer id | A node name and a shared cookie |
| Discovery | None. A caller dials an explicit host and port, and must know the peer's public key before the dial. TEMPUS adds gossip sampling among admitted nodes | EPMD, or fixed ports |
| Authority | Nothing is allowed unless granted, per peer | Any connected node may send to any name the node serves |
| A refused peer | Is told nothing. The refusal is written to the local log | As Erlang distribution does it |
| Transport | PQNoise sessions through the Silica extension PQC_encrypt, and nothing else. TRUST: a pqKK session. TEMPUS: a pqIK session. No TLS | TCP, or TLS 1.3 compatible with Erlang's `inet_tls_dist` |

### BEAM mode

BEAM mode is standard Erlang distribution: the cookie handshake, EPMD, net ticks, and the control messages of a stock node. It is built and tested against stock Erlang/OTP 27 and 28 nodes, including TLS compatible with `inet_tls_dist`, and between a Mac and a Linux machine. Every BEAM-mode node says in its boot banner that it is a downgrade from SEMP mode.

Not built in BEAM mode: remote spawn, `global`, `pg`, `net_kernel` beyond its `is_auth` answer, and a BEES EPMD server.

### SEMP mode: TRUST and TEMPUS

TRUST is for nodes that stay up. It lets one node call a function on another node, and nothing more. TEMPUS is for nodes that come and go: it admits them by a short-lived signed token and lets them find each other by gossip. A bridge is a TRUST node and a TEMPUS node in one program, with two identities in one key store.

Neither uses TLS or certificates. A node's identity is an ML-KEM-1024 key pair kept in PQC_encrypt's key store, and every connection is a PQNoise session: pqKK for TRUST, pqIK for TEMPUS. TLS remains only in BEAM mode with `transport tls`.

[Security and cryptography]({{ '/security/' | relative_url }}) explains both.

## Configuration

Each mode has a boot check that checks every configuration value before any actor starts. A bad value is refused with one line naming the field, and the program exits with status 1. Nothing is clamped, rounded or defaulted around a bad value.

The application reads its configuration and passes typed records to BEES. The BEES configuration file, `bees.config`, is Erlang term text. It chooses the mode (`beam`, `trust`, `tempus` or `tempus-trust`; the default is `trust`) and carries that mode's options.

Today `bees.config` is read when the program is built, and the result is compiled in, because Silica cannot yet read a file at boot. A changed `bees.config` needs a rebuild. Reading it at boot is designed and not built.

## Platforms

| Platform | Status |
| --- | --- |
| macOS on Apple Silicon | Built. The trial tree runs here with recorded results |
| Linux x86_64 | Built, with recorded results |
| Linux AArch64 | Built, with recorded results, the trials of TRUST and TEMPUS over PQNoise among them |
| ESP32-S3, bare metal | A balancing program is written. TRUST and TEMPUS do not run there: the board is too small for PQC_encrypt. Use a bridge node on a larger board or a host |
| NUCLEO-L476RG, bare metal | Not built. Too small for PQC_encrypt: use a bridge node on a larger board or a host |
