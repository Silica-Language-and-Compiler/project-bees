---
title: Status
layout: default
permalink: /status/
---

# Status

What is built, what is built on macOS only, and what is designed and not built. This page is taken from the status marks of [the BEES Specification](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/bees-specification.md) and its section 12. It makes no promise of dates.

**BEES is not released.** It is past inception, and everything in it is version 0 and may change.

**TLS is out of SEMP mode** (roadmap decision D60, in the working tree since 2026-12-22). TRUST, TEMPUS and the bridges between them take all of their cryptography from the Silica extension PQC_encrypt: TRUST runs over a PQNoise pqKK session and TEMPUS over a PQNoise pqIK session. TLS remains only in BEAM mode. The whole trial suite has not been run again on all three hosted platforms since the change, and no pull request is open for it; the items below say what has been run.

## What the status words mean

| Mark | Meaning |
| --- | --- |
| Built | The code exists and a trial runs it on the three hosted platforms: macOS on Apple Silicon, Linux x86_64 and Linux AArch64 |
| Built, macOS only | As Built, with recorded results for macOS on Apple Silicon only |
| Built, test use only | The code exists and is for trials. A production program must not use it |
| Designed, not built | A design document describes it. No code exists |
| Decided, being implemented | The decision is made. The tree does not yet follow it in full |

## Built

- **The target contract and the conformance kit**, version 0, verified on macOS on Apple Silicon.
- **The on-node shim:** the term model (version 0), the save queue for selective receive, the exit listener and exit hub, the failure reporter, the generated atom unit and module table, child-id pools, host addresses and the resolver edge.
- **Placement and balancing across cores** (`bees_place`), through Silica's `migrate_actor`.
- **BEAM mode**, tested against stock Erlang/OTP 27 and 28 nodes, including TLS compatible with `inet_tls_dist`, and between a Mac and a Linux machine.
- **TRUST** over PQNoise pqKK sessions, its only link, using PQC_encrypt: the whitelist, pins, tokens, the forbidden guard, the MFA table, suspicion and quarantine, and the operator's reset. Its trials (among them `n6_trust_pq`, `n7_trust_mux_pq`, `n5_trust_mesh` and `examples/trust_mesh`) pass on macOS, Linux x86_64 and Linux AArch64.
- **TRUST sessions:** windowed multiplexing of many requests on one connection.
- **The limit of 16 PQNoise connections** a TRUST node holds at one time.
- **TEMPUS, in most parts**, over PQNoise pqIK sessions (wire version `tempus/2`), with producer tokens signed with ML-DSA-87: networked nodes, the session link, admission, gossip discovery, a bridge node, start-up checks, and calls between tempus nodes. Its trials (`t2` to `t6`, `c2`, `c3`, `c4`, `c7_tempus_node_python`, `c19` and `c20`) pass on macOS, Linux x86_64 and Linux AArch64 with the same recorded outputs. What it still lacks is in [tempus-progress.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/tempus-progress.md).
- **The generators and the trial tree**, with recorded results on each of the three hosted platforms, except as the TRUST and TEMPUS items above say.
- **`bees.config`, as a build-time stand-in:** it is read when the program is built and the result is compiled in.

## Built, macOS only

- **The gossip example** of the example TEMPUS clients (`example_tempus_clients/gossip`): its recorded checks are for macOS on Apple Silicon only.

## Built, test use only

- **The auth-none node:** no authentication and no encryption, loopback only.
- **The example TEMPUS clients**, for testing and illustration only. The Python, Silica, Swift, Kotlin, C# and Rust clients speak `tempus/2`; the Python client needs the `cryptography` package, 50.0.2 or later. The Swift, Kotlin, C# and Rust clients and their trials were run on macOS on Apple Silicon only, not on Linux.

## Designed, not built

- Reading `bees.config` at boot. Silica cannot yet read a file at boot.
- File-system checks of paths and key-file modes in the boot checks.
- An application reading its configuration through Silica's `(:store)` carrier as the default path. An example application that does so exists.
- A configurable lower limit on the size of a dynamic term.

## Not built

- Running the whole suite again on the three hosted platforms since TLS was taken out of SEMP mode. The converted TRUST and TEMPUS trials themselves have recorded results on all three.
- Running the Swift, Kotlin, C# and Rust example TEMPUS clients on Linux. They were run on macOS on Apple Silicon only.
- Name resolution for TRUST calls to a host that is not an IPv4 literal.
- IPv6. Silica's `(:tcp)` carrier binds and dials IPv4 only.
- TRUST, TEMPUS and bridge nodes on the ESP32-S3 and the NUCLEO-L476RG are not built: the boards are too small for PQC_encrypt. Use a bridge node on a larger board or a host. Support for the ESP32-S3 and the NUCLEO-L476RG, specifically for boards that have small amounts of RAM, is a future enhancement; see PQC_encrypt for the RAM size limits.
- The node's logs through Silica's storage carrier (decided, not built).
- ETS, ports, the BIF library and the rest of the term model.
- In BEAM mode: remote spawn, `global`, `pg`, and a BEES EPMD server.
- In balancing: work stealing, compaction and per-priority limits.
- Supervised variants of the node layer's actors.
- **An external security review.**

## Before a first release

The [roadmap](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/roadmap.md) defines a first release. Among what it requires: an external security review with its findings closed, boot-time reading of `bees.config`, the trial tree passing on the three hosted platforms, and at least one external compiler that has passed the roadmap's integration milestone, I3. The README names the review and boot-time reading of `bees.config` as still to come.

## Versions

- **Silica compiler:** BEES pins none. It moves to the latest release on every platform. `tools/silica.generation` records the generation the trials were last run with; nothing is refused for differing from it.
- **PQC_encrypt:** BEES pins none. It moves to the latest release. `silica.bom` records the release BEES was last built with.
- Silica and BEES have no common version numbers. Each has its own release schedule.

## Silica defects BEES lives with

BEES does not fix Silica. It notes a defect, reports it, and uses only workarounds that fit its own design. Some of these shape what BEES can do today, for example that a spawn's core argument does not place the actor on a hosted platform, and that stack use grows with the length of a list. The list is [development-plan/silica-defects.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/silica-defects.md), and section 12.1 of the specification names the ones that matter most.
