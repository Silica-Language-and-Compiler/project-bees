---
title: Specification and reference
nav_title: Specification
layout: default
permalink: /specification/
---

# Specification and reference

The reference documents of BEES live in the repository, beside the code they describe. This site summarises them; where the two differ, the repository is right.

## The BEES Specification

[contract/bees-specification.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/bees-specification.md) is the one reference for people and for AI agents: every function an application calls, every configuration field, the wire formats, the lines a node prints, the limits, and what is built and what is only designed. It is kept up to date with every change.

Its sections:

1. Introduction: what BEES is and is not, the two modes, platforms, dependencies, the version policy and the status words
2. How a BEES program is put together: units, the root unit, the generators, manifests, atoms, trial leaves
3. The on-node shim
4. BEAM mode
5. TRUST
6. TEMPUS
7. Configuration
8. Wire formats and protocols
9. Audit and log lines
10. Security properties and limits
11. The target contract for compiler writers
12. Known limits and open items
13. Index of functions, configuration fields, registered names and trial directories

It is a draft. BEES is not released, and everything in it is version 0. Each section says whether its subject is built or only designed. Where the specification and the source text disagree, the source text is right and the specification has a defect.

## The contract

| Document | What it is |
| --- | --- |
| [so-you-want-to-write-a-compiler.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/so-you-want-to-write-a-compiler.md) | The target contract: what a language-to-Silica compiler must do, and what BEES provides |
| [conformance/](https://github.com/Silica-Language-and-Compiler/project-bees/tree/main/contract/conformance) | The conformance kit: eight reference programs and the lowering-choices file |
| [wire-v1.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/wire-v1.md) | The BEAM-mode wire profile: Erlang distribution, handshake version 6, typed ETF payloads. It describes the first milestones; section 12.3 of the specification lists where it is out of date |
| [what-is-required-to-use.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/what-is-required-to-use.md) | What a programmer installs: PQC_encrypt for TRUST and TEMPUS, the TLS engine for BEAM mode, versions, known limits |
| [cryptography.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/cryptography.md) | Every algorithm, protocol, key, token and certificate BEES uses |
| [cbom.cdx.json](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/cbom.cdx.json), [bom.cdx.json](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/bom.cdx.json) | The cryptographic bill of materials and the bill of materials, in CycloneDX |

## In plain words

| Document | What it explains |
| --- | --- |
| [documents/semp.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/documents/semp.md) | SEMP, and how it uses TRUST and TEMPUS |
| [documents/trust.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/documents/trust.md) | TRUST, for nodes that stay up |
| [documents/tempus.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/documents/tempus.md) | TEMPUS, for nodes that come and go |
| [documents/pqnoise.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/documents/pqnoise.md) | PQNoise, pqKK and pqIK, for readers who are not cryptographers |

These were brought up to date on 2026-12-22: they describe TRUST and TEMPUS over PQNoise sessions, with no TLS and no certificates. Where one of them and the specification disagree, the specification is right. Section 12.3 of the specification lists the places where the sources disagree.

## Design and plans

| Document | What it is |
| --- | --- |
| [development-plan/roadmap.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/roadmap.md) | The roadmap, the release definition and the decisions (D-numbers) |
| [development-plan/gap-ledger.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/gap-ledger.md) | The ledger of what is not built |
| [development-plan/inter-nodal-modes.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/inter-nodal-modes.md) | The design of the two inter-nodal modes |
| [development-plan/bees-config-file.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/bees-config-file.md) | The `bees.config` file and every option of it |
| [development-plan/semp-pqnoise.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/semp-pqnoise.md) | TRUST and TEMPUS over PQNoise: the design, and what is built |
| [development-plan/tempus-design.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/tempus-design.md), [tempus-progress.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/tempus-progress.md) | The TEMPUS design and its progress log |
| [development-plan/silica-defects.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/silica-defects.md) | The Silica defects BEES lives with |
| [tools/README.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/tools/README.md) | The build and verification tools |

## Silica

BEES is written in Silica and builds with the Silica compiler. The Silica language is described at [silicalang.org](https://silicalang.org), and its specification and compiler are in the [Silica repository](https://github.com/Silica-Language-and-Compiler/silica).
