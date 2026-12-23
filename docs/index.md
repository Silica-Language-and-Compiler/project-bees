---
title: Project BEES
layout: default
---

<div class="masthead"><span class="masthead-tagline"><span class="masthead-name">BEAM Elastic Execution Surface</span>The shim and target contract that let BEAM languages be compiled ahead of time to Silica</span></div>

<div class="cards">
  <a class="card" href="{{ '/purpose/' | relative_url }}"><b>Purpose and scope</b><span>What BEES is, what it is not, and how it relates to Silica and to OTP.</span></a>
  <a class="card" href="{{ '/how-it-works/' | relative_url }}"><b>How it works</b><span>The target contract, the on-node shim, placement across cores, and the two inter-nodal modes.</span></a>
  <a class="card" href="{{ '/security/' | relative_url }}"><b>Security and cryptography</b><span>SEMP, TRUST and TEMPUS in plain words, what is refused, and the post-quantum PQNoise sessions they run over.</span></a>
  <a class="card" href="{{ '/compiler-writers/' | relative_url }}"><b>For compiler writers</b><span>What the target contract asks of a language-to-Silica compiler, and the conformance kit.</span></a>
  <a class="card" href="{{ '/build-and-test/' | relative_url }}"><b>Build and test</b><span>Run the trial tree, the conformance kit and the consistency checks.</span></a>
  <a class="card" href="{{ '/required-software/' | relative_url }}"><b>Required software</b><span>What to install: the silica command line, PQC_encrypt, and OpenSSL and Erlang/OTP for BEAM mode.</span></a>
  <a class="card" href="{{ '/specification/' | relative_url }}"><b>Specification</b><span>The BEES Specification and the other reference documents in the repository.</span></a>
  <a class="card" href="{{ '/status/' | relative_url }}"><b>Status</b><span>What is built, what is built on macOS only, and what is designed and not built.</span></a>
  <a class="card" href="{{ '/participate/' | relative_url }}"><b>Participate</b><span>Where the open work is, and how to raise an issue.</span></a>
</div>

Project BEES (BEAM Elastic Execution Surface) is the shim that lets BEAM languages (Erlang, Elixir, Gleam, LFE) be compiled to the [Silica](https://silicalang.org) language. Code is compiled ahead of time. Nothing loads or interprets `.beam` files.

BEES is written in Silica. Each BEAM language is compiled to Silica by its own language-to-Silica compiler. Those compilers are separate projects, and all of them target the BEES target contract.

BEAM processes become plain Silica actors. BEAM atoms are Silica atoms. OTP's supervisors, gen_servers and state machines become Silica's own constructs. BEES supplies the rest of what compiled BEAM code needs and Silica lacks: the term model, a save queue for selective receive, an exit hub, placement of actors across cores, and distribution between nodes.

Its aim is to make compiling a BEAM language to Silica **possible, not easy**.

## Who it is for

- **People writing a BEAM-language-to-Silica compiler.** BEES gives you a language-neutral target contract, the units your output links against, and a conformance kit of eight reference programs to check your compiler against. Start at [For compiler writers]({{ '/compiler-writers/' | relative_url }}).
- **People who will run such programs.** BEES decides how a node talks to other nodes, which peers it accepts, what they may call, and what is refused. Start at [Security and cryptography]({{ '/security/' | relative_url }}) and [Required software]({{ '/required-software/' | relative_url }}).

## What it gives you

- **A target contract and conformance kit.** A statement of what a compiler must emit, with eight reference programs and a checker for the record of the choices a compiler makes.
- **An on-node shim.** A term model, a save queue for selective receive, an exit hub, a failure reporter, and BEAM-style balancing of actors across cores through Silica's `migrate_actor`.
- **Two inter-nodal modes.** A node runs in exactly one of them:
  - **SEMP mode**, the default, of which BEES is the first implementation. SEMP has two parts: TRUST, for nodes that stay up, and TEMPUS, for nodes that come and go.
  - **BEAM mode**, standard Erlang distribution, for talking to stock Erlang/OTP nodes. It is an explicit downgrade.
- **Post-quantum cryptography in SEMP mode.** TRUST and TEMPUS run over PQNoise sessions (pqKK and pqIK) with ML-KEM-1024, AES-256-GCM and SHA-512, through the Silica extension [PQC_encrypt](https://github.com/Silica-Language-and-Compiler/PQC_encrypt). They use no TLS and no certificates. TLS remains only in BEAM mode.

## Where it stands

**BEES is not released.** It is past inception. Everything in it is version 0 and may change.

Built and trialled on macOS on Apple Silicon, Linux AArch64 and Linux x86_64:

- BEAM mode, working against stock Erlang/OTP 27 and 28 nodes, including TLS compatible with Erlang's `inet_tls_dist`, and between a Mac and a Linux machine.
- SEMP mode: TRUST over PQNoise pqKK, with multiplexed sessions, and most of TEMPUS over PQNoise pqIK.
- BEAM-style balancing of actors across cores.
- The `bees.config` file, read when the program is built. Silica cannot yet read a file at boot.

The trials of TRUST and TEMPUS over PQNoise pass on macOS, Linux x86_64 and Linux AArch64 with the same recorded outputs. The whole suite has not been run again on all three platforms since TLS was taken out of SEMP mode. The example TEMPUS clients in Swift, Kotlin, C# and Rust speak the new wire version and were run on macOS on Apple Silicon only. On the ESP32-S3 a balancing program is written, but TRUST and TEMPUS do not run there: boards too small for PQC_encrypt are not handled, and a bridge node on a larger board or a host is used for them. Support for the ESP32-S3 and the NUCLEO-L476RG, specifically for boards that have small amounts of RAM, is a future enhancement; see PQC_encrypt for the RAM size limits.

No external security review has been done. One is required before a first release. The [Status]({{ '/status/' | relative_url }}) page has the detail.

## Get the source

The shim, the contract, the trials and the tools live in the [GitHub repository](https://github.com/Silica-Language-and-Compiler/project-bees). The BEAM-language compilers that target BEES live in a separate repository, [to-silica](https://github.com/Silica-Language-and-Compiler/to-silica).

- [README](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/README.md): the intended scope of the project
- [The BEES Specification](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/bees-specification.md): the one reference for every function, configuration field, wire format and status
- [Build and test]({{ '/build-and-test/' | relative_url }}) and [Required software]({{ '/required-software/' | relative_url }})
- [Cryptography in BEES](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/cryptography.md) and the [cryptographic bill of materials](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/cbom.cdx.json)
- [Roadmap](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/roadmap.md)
- [Participate]({{ '/participate/' | relative_url }})
- [Apache License 2.0](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/LICENSE)

The name nods to Bogdan and Björn's Erlang Abstract Machine (BEAM). BEES is not a reimplementation of OTP. It is a focused execution surface and shim that carries that lineage into a new substrate.
