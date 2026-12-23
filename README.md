# Project BEES

**BEAM Elastic Execution Surface**

> [!IMPORTANT]
> **Cryptography: what BEES uses, and where**
>
> - **[Cryptography in BEES](contract/cryptography.md)**: every algorithm, protocol, key, token and certificate BEES uses, with parameters and source locations.
> - **[Cryptographic bill of materials (CBOM)](contract/cbom.cdx.json)**: the same facts in machine-readable form (CycloneDX 1.6).
>
> Post-quantum readiness is tracked in [PQC-Gap-Analysis](https://github.com/Silica-Language-and-Compiler/PQC-Gap-Analysis).

> [!IMPORTANT]
> **The API and the specification**
>
> **[The BEES Specification](contract/bees-specification.md)** is the one reference for people and for AI agents: every function an application calls, every configuration field, the wire formats, the lines a node prints, the limits, and what is built and what is only designed. It is kept up to date with every change.

This file records the **intended scope** of Project BEES.

Project BEES is the **shim that lets BEAM languages** (Erlang, Elixir, Gleam, LFE) **be compiled to Silica and its constructs**. It is not a reproduction of the BEAM's code API for Silica programmers. Each BEAM language is compiled to Silica by its own language-to-Silica compiler. Those compilers are separate projects, and all of them target the BEES target contract. BEAM processes become plain Silica actors, BEAM atoms are Silica atoms held in Silica's atom table, and OTP's supervisors, gen_servers, and state machines become Silica's own constructs. BEES supplies the rest of what compiled BEAM code needs and Silica lacks: the term model, BIFs, ETS, ports, and distribution (timers are Silica's own). BEES does not duplicate every BEAM type or behaviour: its aim is to make compiling a BEAM language to Silica **possible, not easy**. It is built **in Silica**, as a transport and core management **extension** for Silica (a reusable package written in Silica): it adds authenticated and encrypted links between nodes, core balancing, Erlang distribution and other BEAM behaviours, and it uses the transport behaviours Silica provides. It is a platform for transpiling BEAM-language applications to Silica, and it is meant to **sit where a conventional BEAM would**, while adding **first-class support for running and balancing work across many cores** and **across a network**—so placement, migration, and integration with I/O and clustering are not afterthoughts.

The name nods to **Bogdan and Björn’s Erlang Abstract Machine (BEAM)**. BEES is not a reimplementation of OTP in full, many parts of which exist in native Silica including actors and supervisors; it is a **focused execution surface** and **shim** that carries that lineage forward in a new substrate.

## Scope (in)

- **Target contract** — the language-neutral specification that language-to-Silica compilers target. For each BEAM construct it says which Silica construct or BEES component it becomes. It comes with a conformance kit that compilers can check themselves against.
- **Execution surface** — the boundary at which “BEAM-like” code meets the host: schedulers, actor lifecycle hooks, links, and networking-aware execution (as the project defines them over time).
- **Multi-core** — **balancing and affinitizing actors** to cores, and policies for fairness, yielding, and locality, appropriate to a Silica-backed runtime. Silica schedules each core; BEES balances and places across cores through Silica's `migrate_actor()`. On OS-hosted apps it balances BEAM-style between the Silica runtime's carrier threads, and exclusive placement is never guaranteed, because the OS owns the cores. Running raw on a chip, it balances BEAM-style-ish directly onto the cores, and a pin is exclusive.
- **Networking** — **distribution-oriented paths**: naming or addressing actors across nodes, and protocols or adapters for sending messages and coordinating placement. Each BEES application chooses one of two modes: **SEMP mode**, secure by default, of which BEES is the first implementation (SEMP is TRUST, TEMPUS, or both as a bridge), and **BEAM mode**, standard BEAM distribution, an explicit downgrade for interoperating with Erlang/OTP clusters. They are two separate implementations, chosen in the BEES configuration file `bees.config`. The file is built and its reader is trialled, but today it is read when the program is built, and the result is compiled in, because Silica cannot yet read a file at boot.
- **Clear dependency on Silica** — BEES is expected to use Silica for compilation and any runtime pieces that are already in Silica; **its repository** is meant to track the **orchestration layer, APIs, and integration** that are specific to a BEAM-style surface rather than the whole compiler.
- **Documentation of intent** — what is guaranteed, what is compatible with Erlang/OTP concepts, and what is **Silica-specific** behavior.

## Scope (out) — for now

- Claiming **bug-for-bug, wire-format, or full OTP compatibility** with any particular Erlang/BEAM release without explicit, tested guarantees.
- Loading or interpreting `.beam` bytecode at run time. BEAM-language code is compiled ahead of time.
- Duplicating every BEAM type and behaviour. Where Silica differs (for example, supervisor-only exit trapping, or Silica-shaped failure messages), the language compiler adapts.
- The language-to-Silica compilers themselves. Each one is its own project.
- Holding or depending on OTP source code. Each compiler converts the OTP behaviours and libraries its language uses. Where BEES itself needs such a facility (`gen_tcp`, `file`, `erpc`, `global`, and so on), it implements it in Silica.
- Replacing the **entire** Silica project; BEES is a **sibling** product and repository whose role is the **actor execution and distribution** story on top of Silica.
- **Vendor-specific** deployment recipes unless they are clearly optional and documented as such.

(Adjust this section as the project ships concrete milestones.)

## Relationship to Silica

Silica provides the **language and toolchain** including actors and supervisors; Project BEES defines the **runtime-facing contract** and **infrastructure** for a BEAM-execution surface: scheduling, distribution hooks, and the glue between generated code and the machine. **Versioning** between Silica and BEES; The are no common version numbers between Silica and BEES. Each has its own release schedule.

## What you need to install

SEMP mode (TRUST, TEMPUS and the bridges between them) takes all of its cryptography from the Silica extension PQC_encrypt, which `make ext` installs, and needs no TLS library. Only BEAM mode with `transport tls` uses TLS, and BEES ships no TLS library: for that the programmer installs OpenSSL 4.1.0 or later. See [contract/what-is-required-to-use.md](contract/what-is-required-to-use.md).

## BEES is an implementation of SEMP

SEMP is a secure communication overlay for distributed systems. It has two parts: TRUST, for nodes that stay up, and TEMPUS, for nodes that come and go. BEES is an implementation of SEMP, and its default mode, the mode a program gets unless it asks for something else, is SEMP's. The documents directory explains each part in plain words: [documents/semp.md](documents/semp.md), [documents/trust.md](documents/trust.md) and [documents/tempus.md](documents/tempus.md). TRUST and TEMPUS no longer use TLS (roadmap decision D60). Their only cryptography is the Silica extension PQC_encrypt: TRUST runs over a post-quantum PQNoise pqKK session and TEMPUS over a PQNoise pqIK session, both with ML-KEM-1024, AES-256-GCM and SHA-512. TLS remains only in BEAM mode with `transport tls`. [documents/pqnoise.md](documents/pqnoise.md) explains PQNoise for readers who are not cryptographers.

**A forward-looking choice, on purpose.** Taking PQC_encrypt's implementation of CNSA 2.0 (ML-KEM-1024, ML-DSA-87, AES-256-GCM, SHA-512) as the only cryptography of SEMP is a choice that looks forward and, on purpose, does not look backward. SEMP offers no classical algorithm, no hybrid of old and new, no negotiation and no fallback for a peer or a machine that cannot run these algorithms. BEES will not add one. A system that cannot run them is not given a weaker link: it reaches the network through a bridge node on a machine that can.

Being an implementation of SEMP has consequences for anyone who builds on BEES:

- Every node has an ML-KEM-1024 key pair, kept in PQC_encrypt's key store. A node is identified by the SHA-512 of its public key, and every connection is a PQNoise session that authenticates both sides. There are no certificates. A node you have not listed is closed on without an answer.
- Nothing is allowed unless it has been granted. Each peer in the whitelist may run nothing, anything, or a stated list of modules and functions. Some functions are never allowed to any peer.
- Each remote call is one request on its own connection, or one of many requests on a multiplexed session. There is no fully connected mesh in this mode.
- There is no EPMD and no shared cookie. A caller connects to an explicit host and port.
- A refused peer is told nothing. Failures are written to the receiving node's own log, and a peer that keeps failing is quarantined until an operator resets it.
- The settings live in a configuration file, bees.config, and the whitelist, the pins and the peers' public key files are files you provide. A node's own identity is made by a provisioning run of its own program and named in the configuration by its handle and its fingerprint; no secret is in any configuration. See [contract/what-is-required-to-use.md](contract/what-is-required-to-use.md).

Status: TRUST is built in BEES, over PQNoise pqKK with multiplexed requests, and so is most of TEMPUS, over PQNoise pqIK (wire version `tempus/2`): networked nodes, admission, gossip discovery, a bridge node, start-up checks and calls between tempus nodes. The example clients in Python, Silica, Swift, Kotlin, C# and Rust speak `tempus/2`; the Python client needs the `cryptography` package, 50.0.2 or later. The Swift, Kotlin, C# and Rust clients were run on macOS on Apple Silicon only, not on Linux. The Swift client needs Apple's Command Line Tools (Swift) and the installed OpenSSL's `libcrypto`, for all of its cryptography. The Kotlin client needs a JDK of release 27 and, at run time, the installed OpenSSL's `libcrypto`; the C# client needs the .NET SDK 11 and OpenSSL 4.1.0 or later; the Rust client needs cargo and rustc and the installed OpenSSL's `libcrypto`. None of the four fetches a package. The example clients are for testing and illustration only, not production. What TEMPUS still lacks is listed in [development-plan/tempus-progress.md](development-plan/tempus-progress.md) and in section 12.2 of the specification.

## Status

BEES is past inception and not yet released. The BEAM-language compilers that target it live in a separate repository, [to-silica](https://github.com/Silica-Language-and-Compiler/to-silica).

Built and trialled on the hosted targets, macOS on Apple Silicon, Linux AArch64 and Linux x86_64 (the trial tree runs on all three; the whole suite has not been run again on all three since TLS was taken out of SEMP mode, and the SEMP item below says what has been run):

- BEAM mode, working against stock Erlang/OTP 27 and 28 nodes, including TLS that is compatible with Erlang's `inet_tls_dist`, and between a Mac and a Linux machine.
- SEMP mode: TRUST over PQNoise pqKK with multiplexing, and TEMPUS over PQNoise pqIK as described above. Their trials pass on macOS, Linux x86_64 and Linux AArch64 with the same recorded outputs. The Mac-to-Linux TRUST interchange trial (`trials/x2_interchange_trust`) runs over pqKK between a Mac and a Linux x86_64 machine.
- The `bees.config` file, read at build time.
- Configuring Silica's storage carrier for a node (`examples/store_node`). Sending the node's logs through it instead of standard output (D48) is decided but not built yet.
- BEAM-style balancing of actors across cores (`src/shim/bees_place.silica`), balancing carrier threads on hosted targets.

On the ESP32-S3, a balancing program is written (`examples/esp32s3_balance`), but TRUST and TEMPUS do not run there. Boards too small for PQC_encrypt (the ESP32-S3 and the NUCLEO-L476RG) are not handled: use a bridge node on a larger board or a host. Support for the ESP32-S3 and the NUCLEO-L476RG, specifically for boards that have small amounts of RAM, is a future enhancement; see PQC_encrypt for the RAM size limits.

Before a first release: an external security review, boot-time reading of `bees.config`, and the other items listed in the release definition. [development-plan/roadmap.md](development-plan/roadmap.md) has the detail.

## License

Project BEES is licensed under the **Apache License, Version 2.0**.

## Contributing & heritage

When describing BEES publicly, it helps to **credit the BEAM and its origins** in one line, for example: *inspired by Bogdan and Björn’s Erlang Abstract Machine and the Erlang/OTP community.*

## BEES and standard BEAM nodes

BEES can also be used to connect to standard BEAM nodes, but no single node can be both a BEAM node and a SEMP node. A node runs in one mode or the other. To make one node do both would leave the entire network of nodes open to the same security weaknesses as pure BEAM node networks, because a network of nodes is only as secure as its least secure node. A node that speaks both would be a way into the SEMP network for anything that can reach it as a BEAM node. Forking BEES to add such a bridge is highly discouraged for security reasons.
