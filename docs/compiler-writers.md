---
title: For compiler writers
nav_title: Compiler writers
layout: default
permalink: /compiler-writers/
---

# For compiler writers

This page is for the author of a language-to-Silica compiler whose output is to run on BEES. It summarises what the target contract asks of a compiler and points to the documents that state it in full. The contract is normative: [contract/so-you-want-to-write-a-compiler.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/so-you-want-to-write-a-compiler.md). This page is a map, not a replacement for it.

The contract is version 0 and verified on macOS on Apple Silicon. It may change.

## What a compiler is, to BEES

A language-to-Silica compiler reads a source language and writes Silica units and manifests. BEES is what those units link against. The Silica compiler then builds both into one native program.

- **Your compiler owns the language.** Everything Silica can already express, you lower yourself. BEES adds only what Silica lacks.
- **BEES does not narrow Silica.** Where Silica can do more than your language, your compiler may expose it.
- **BEES makes compilation possible, not easy.** It promises no fidelity to any language's semantics. Per-language decisions belong to each compiler, not to BEES.

The contract is written for any language-to-Silica compiler, BEAM language or not. The BEAM-language compilers themselves live in the [to-silica](https://github.com/Silica-Language-and-Compiler/to-silica) repository.

## What a compiler must do

Part A of the contract, in short:

| Section | Subject | In short |
| --- | --- | --- |
| A1 | Build and packaging | Write units and manifests; run `bees_config.py generate` and `check`; write no atom literal outside the generated `bees_atoms` unit |
| A2 | Startup and shutdown | `main` registers a failure reporter before it spawns anything, then starts a root supervisor. A program ends through the exit hub |
| A3 | Actors and scheduling | Every concurrent unit of work is a Silica actor. Every spawn passes a stack policy. Selective receive uses the save queue. Timers are Silica's |
| A4 | Supervision | Every actor the program spawns is a child of a supervisor. BEES runs no supervisors for a program's actors. Each live child has a distinct child id from a generated pool |
| A5 | Failure | Silica has no exceptions: a failure ends the actor. Lower recoverable errors to result values |
| A6 | Values | Every value that crosses a module, actor or network boundary is a `bees_term` (provisional, version 0) |
| A7 | Dynamic dispatch | `apply/3` and funs go through the generated module table |
| A8 | Foreign code and untrusted input | Foreign calls live in a `dangerous_` module and run in a worker. Data returned by foreign code is tainted |
| A9 | What you must document | A lowering-choices file for every program, and your own users' documentation of the same choices |
| A10 | Conformance | The conformance kit |

Part B of the contract lists what BEES provides. Part C lists the open points: rely on neither answer to an open point. Part D is for BEAM languages.

## If an AI generates your compiler

Section 0 of the contract is written for that case. In short: give the generator the whole contract, the BEES units it names, and the conformance programs. It must not invent symbols the contract does not list. Where a requirement is open, it must stop and report it. The Silica compiler is the authority on what is legal. Every choice is recorded in the lowering-choices file, and foreign-function code and anything that reads untrusted input must be reviewed by a person before it ships.

## The conformance kit

The kit is in [contract/conformance/](https://github.com/Silica-Language-and-Compiler/project-bees/tree/main/contract/conformance). Its [README](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/conformance/README.md) says what a pass means and how to build a leaf.

A compiler conforms when, for each of the eight programs, the program written in the compiler's source language builds with the Silica compiler and the BEES units, runs to the end with exit status 0, and prints the program's expected output after the output filter; and the compiler wrote a lowering-choices file that the checker accepts.

| Id | Program |
| --- | --- |
| C01 | Selective receive in the middle of a function |
| C02 | Receive with a timeout, and a late timeout that must be ignored |
| C03 | A fallible call rewritten to its result-returning form |
| C04 | Function values and dynamic application |
| C05 | Binary matching without type conversion |
| C06 | A ring of processes passing a token |
| C07 | A supervised worker that crashes is restarted from its initial state |
| C08 | Every kind of actor end reaches the exit hub with its reason |

Each program is stated in prose, with its expected output and a hand-written Silica lowering that passes. Read the lowering as one way to meet the requirements, not the only way.

The kit tests behaviour, not source text. It does not test performance, targets other than macOS on Apple Silicon, or the inter-nodal modes.

The lowering-choices file records, for each construct the contract leaves to you, which lowering your compiler used. Its format is [contract/conformance/lowering-choices.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/conformance/lowering-choices.md), and `tools/check_lowering_choices.py` checks it.

## Further reading

- Section 11 of [the BEES Specification](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/bees-specification.md): the contract as a summary and a map. Sections 2 and 3 describe how a program is put together and the shim units your output calls.
- [contract/wire-v1.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/wire-v1.md): the BEAM-mode wire profile.
- [The Silica language](https://silicalang.org) and its [repository](https://github.com/Silica-Language-and-Compiler/silica).
