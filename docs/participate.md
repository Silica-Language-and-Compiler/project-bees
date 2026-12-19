---
title: Participate
layout: default
permalink: /participate/
---

# Participate

BEES is developed in the open, in the [project-bees repository](https://github.com/Silica-Language-and-Compiler/project-bees) on GitHub. It is not released, and much of it is still to build. The authoritative list of what is open is the [roadmap](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/roadmap.md), with the [gap ledger](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/gap-ledger.md) of what is not built. [Build and test]({{ '/build-and-test/' | relative_url }}) explains how to run the trials.

## Raise an issue

The repository has no contributing guide yet. To report a problem, ask a question or propose a change, open an issue in the repository's [issue tracker](https://github.com/Silica-Language-and-Compiler/project-bees/issues).

## Where the open work is

These are the open items listed in section 12 of [the BEES Specification](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/bees-specification.md) and in the roadmap. They are not in an order of priority.

| Area | What is open |
| --- | --- |
| Post-quantum links | TEMPUS over PQNoise pqIK with ML-DSA-87 tokens; every TRUST node on the session link; recorded Linux results for the PQNoise trials ([semp-pqnoise.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/semp-pqnoise.md)) |
| Configuration | Reading `bees.config` at boot; file-system checks of paths and key-file modes |
| Networking | Name resolution for TRUST calls; IPv6 (waits on Silica's `(:tcp)` carrier) |
| BEAM mode | Remote spawn, `global`, `pg`, a BEES EPMD server |
| The shim | ETS, ports, the BIF library, the rest of the term model |
| Balancing | Work stealing, compaction, per-priority limits |
| TEMPUS | What [tempus-progress.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/tempus-progress.md) lists as left |
| Compilers | Language-to-Silica compilers that target BEES, in the [to-silica](https://github.com/Silica-Language-and-Compiler/to-silica) repository, checked against the [conformance kit]({{ '/compiler-writers/' | relative_url }}) |

## Rules the project keeps

These shape what a change to BEES may look like.

- **BEES holds no OTP source code.** Per-language decisions belong to each compiler, not to BEES.
- **BEES does not fix Silica.** A Silica defect is noted in [silica-defects.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/silica-defects.md) and reported to Silica, and BEES uses only workarounds that fit its own design.
- **No node is both** a BEAM-mode node and a SEMP node.
- **The specification is kept true.** A change to what an application calls, configures, sends or reads in a node's output changes the specification in the same commit.
- **The cryptography record is kept true.** A change to any cryptographic item updates [cryptography.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/cryptography.md) and the CBOM in the same commit.
- **A trial never skips by itself.** A trial that cannot run fails loudly.

## Credit

When describing BEES publicly, it helps to credit the BEAM and its origins in one line, for example: *inspired by Bogdan and Björn's Erlang Abstract Machine and the Erlang/OTP community.*

## License

Project BEES is licensed under the [Apache License, Version 2.0](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/LICENSE).
