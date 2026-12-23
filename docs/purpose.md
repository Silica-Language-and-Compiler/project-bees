---
title: Purpose and scope
nav_title: Purpose
layout: default
permalink: /purpose/
---

# Purpose and scope

This page states what Project BEES is for, what is in its scope and what is out of it, and how it relates to Silica and to OTP. The [README](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/README.md) is the source. Section 1 of [the BEES Specification](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/bees-specification.md) says the same in reference form.

## What BEES is

BEES is the shim that lets BEAM languages (Erlang, Elixir, Gleam, LFE) be compiled to Silica and its constructs. It is written in Silica, as an extension for Silica: a reusable package written in Silica. It is meant to sit where a conventional BEAM would, and to add first-class support for running and balancing work across many cores and across a network.

It has three parts:

| Part | What it is |
| --- | --- |
| The on-node shim | Units that compiled BEAM code needs and Silica lacks: a term model, a save queue for selective receive, an exit hub, placement of actors across cores, a failure reporter |
| Inter-nodal communication | Two separate implementations, one per mode: BEAM mode and SEMP mode |
| The target contract | The language-neutral statement of what a compiler must emit, with a conformance kit |

BEES is also the first implementation of SEMP, a secure communication overlay for distributed systems. See [Security and cryptography]({{ '/security/' | relative_url }}).

## In scope

- **The target contract.** The language-neutral specification that language-to-Silica compilers target. For each BEAM construct it says which Silica construct or BEES component it becomes. It comes with a conformance kit that compilers can check themselves against.
- **The execution surface.** The boundary at which BEAM-like code meets the host: actor lifecycle hooks, links, and networking-aware execution.
- **Multi-core.** Balancing actors across cores, and placing them. Silica schedules each core; BEES balances and places across cores through Silica's `migrate_actor()`. On an operating system, BEES balances between the Silica runtime's carrier threads, and exclusive placement is never guaranteed, because the operating system owns the cores. Running raw on a chip, it balances directly onto the cores.
- **Networking.** Naming and addressing actors across nodes, and protocols for sending messages between them. Each application chooses one of two modes, SEMP mode or BEAM mode, in the BEES configuration file `bees.config`.
- **A clear dependency on Silica.** BEES uses Silica for compilation and for any runtime pieces that are already in Silica. Its repository holds the layer, the APIs and the integration that are specific to a BEAM-style surface.
- **Documentation of intent.** What is guaranteed, what is compatible with Erlang/OTP concepts, and what is Silica-specific behaviour.

## Out of scope, for now

- Claiming bug-for-bug, wire-format or full OTP compatibility with any Erlang/BEAM release without explicit, tested guarantees.
- Loading or interpreting `.beam` bytecode at run time. BEAM-language code is compiled ahead of time.
- Duplicating every BEAM type and behaviour. Where Silica differs, for example supervisor-only exit trapping or Silica-shaped failure messages, the language compiler adapts.
- The language-to-Silica compilers themselves. Each one is its own project.
- Holding or depending on OTP source code. Each compiler converts the OTP behaviours and libraries its language uses. Where BEES itself needs such a facility (`gen_tcp`, `file`, `erpc`, `global`, and so on), it implements it in Silica.
- Replacing the Silica project. BEES is a sibling product and repository.
- Vendor-specific deployment recipes, unless they are clearly optional and documented as such.

## What BEES is not

- It is not a reproduction of the BEAM's code API for Silica programmers.
- It is not a compiler. Each BEAM language is compiled by its own language-to-Silica compiler, in the [to-silica](https://github.com/Silica-Language-and-Compiler/to-silica) repository.
- It does not load or interpret `.beam` files.
- It holds no OTP source code and depends on none.
- It ships no cryptography of its own and no TLS library. SEMP mode takes all of its cryptography from the Silica extension PQC_encrypt and uses no TLS. Only BEAM mode with `transport tls` needs a TLS library, and the programmer installs it. See [Required software]({{ '/required-software/' | relative_url }}).

## Relationship to Silica

Silica provides the language and the toolchain, including actors and supervisors. BEES defines the runtime-facing contract and the infrastructure for a BEAM execution surface: distribution, placement, and the glue between generated code and the machine.

Silica and BEES have no common version numbers. Each has its own release schedule. BEES does not pin a version of the Silica compiler: it moves to the latest release on every platform.

BEES does not fix Silica. When it meets a Silica defect it notes the defect, reports it, and uses only workarounds that fit its own design. The list is in [development-plan/silica-defects.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/silica-defects.md).

## Relationship to OTP

BEAM processes become plain Silica actors, and every actor has a supervisor. Supervisors, gen_server-style behaviours and state machines are Silica's own, and BEES duplicates none of them. Timers are Silica's own too.

BEES works with OTP on the wire. In BEAM mode a BEES node speaks standard Erlang distribution and has been tested against stock Erlang/OTP 27 and 28 nodes. It does not provide everything a stock node does: remote spawn, `global`, `pg` and a BEES EPMD server are not built.

No node is both a BEAM-mode node and a SEMP node. A network of nodes is only as secure as its least secure node, and a node that spoke both would be a way into the SEMP network for anything that can reach it as a BEAM node. Forking BEES to add such a bridge is strongly discouraged for that reason.
