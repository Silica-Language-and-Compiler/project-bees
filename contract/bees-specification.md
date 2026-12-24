# The BEES Specification

**Status: first complete draft, written 2026-12-12 from the working tree of branch `pqc-encrypt-pin-and-boms`. Brought in line with roadmap D60 (no TLS in SEMP mode) on 2026-12-22, from the working tree of branch `pqc-encrypt-0.2.0-minimal`.**
BEES is not released. Everything here is version 0 and may change. Each section says whether its subject is built or only designed.

## Related Documents

| Document | Purpose |
|----------|---------|
| [../README.md](../README.md) | The intended scope of Project BEES |
| [so-you-want-to-write-a-compiler.md](so-you-want-to-write-a-compiler.md) | The target contract: what a language-to-Silica compiler must do and what BEES provides (§11) |
| [conformance/README.md](conformance/README.md), [conformance/lowering-choices.md](conformance/lowering-choices.md) | The conformance kit: eight reference programs and the lowering-choices file (§11.3) |
| [wire-v1.md](wire-v1.md) | The BEAM-mode wire profile: Erlang distribution, handshake version 6, typed ETF payloads (§8.1) |
| [what-is-required-to-use.md](what-is-required-to-use.md) | What a programmer installs: the TLS engine of BEAM mode, PQC_encrypt, versions, known limits (§1.5) |
| [cryptography.md](cryptography.md) | Every algorithm, protocol, key, token and certificate BEES uses (§10.6) |
| [cbom.cdx.json](cbom.cdx.json), [bom.cdx.json](bom.cdx.json) | The cryptographic bill of materials and the bill of materials, CycloneDX |
| [../documents/semp.md](../documents/semp.md), [../documents/trust.md](../documents/trust.md), [../documents/tempus.md](../documents/tempus.md), [../documents/pqnoise.md](../documents/pqnoise.md) | SEMP, TRUST, TEMPUS and PQNoise in plain words |
| [../development-plan/inter-nodal-modes.md](../development-plan/inter-nodal-modes.md) | The design of the two inter-nodal modes |
| [../development-plan/config-passed-in.md](../development-plan/config-passed-in.md) | The configuration records an application passes to BEES |
| [../development-plan/bees-config-file.md](../development-plan/bees-config-file.md) | The `bees.config` file and every option of it |
| [../development-plan/semp-pqnoise.md](../development-plan/semp-pqnoise.md) | TRUST and TEMPUS over PQNoise: design, and what is built (sections 14.5 to 14.12; section 14.12 is the record of roadmap D60) |
| [../development-plan/tempus-design.md](../development-plan/tempus-design.md), [../development-plan/tempus-progress.md](../development-plan/tempus-progress.md) | The TEMPUS design and its progress log |
| [../development-plan/silica-defects.md](../development-plan/silica-defects.md), [../development-plan/gap-ledger.md](../development-plan/gap-ledger.md) | Known Silica defects (SD-n) and the ledger of what is not built (§12) |
| [../tools/README.md](../tools/README.md), [../src/README.md](../src/README.md) | The build tools and the source layout |
| `~/.silica/spec/silica-specification.md` | The Silica language specification. A rule of it is cited here as "Silica §N.M" |

**Keeping this document true.** It is part of every change: a change to what an application calls, configures, sends or reads in a node's output changes this document in the same commit (the owner's rule, 2026-12-12).

A rule of this document is cited as "BEES §N.M". Where this document and the source text disagree, the source text is right and this document has a defect.

---

## 1. Introduction

### 1.1 What BEES is

BEES (BEAM Elastic Execution Surface) is the shim that lets BEAM languages (Erlang, Elixir, Gleam, LFE) be compiled to the Silica language. It is written in Silica. It has three parts.

| Part | What it is | Where |
|---|---|---|
| The on-node shim | Units that compiled BEAM code needs and Silica lacks: a term model, a save queue for selective receive, an exit hub, placement of actors across cores, a failure reporter | `src/shim/` (§3) |
| Inter-nodal communication | Two separate implementations, one per mode: BEAM mode and SEMP mode (§1.3) | `src/inter_nodal/`, `src/trust/`, `src/tempus/`, `src/config/` (§4 to §7) |
| The target contract | The language-neutral statement of what a compiler must emit, with a conformance kit | `contract/` (§11) |

BEES is also the first implementation of SEMP, a secure communication overlay for distributed systems. SEMP has two parts: TRUST, for nodes that stay up, and TEMPUS, for nodes that come and go.

### 1.2 What BEES is not

- BEES is not a reproduction of the BEAM's code API for Silica programmers.
- BEES is not a compiler. Each BEAM language is compiled by its own language-to-Silica compiler. Those compilers are separate projects (repository `to-silica`).
- BEES does not load or interpret `.beam` files. Code is compiled ahead of time.
- BEES holds no OTP source code and does not depend on any. Each compiler converts the OTP behaviours and libraries its language uses.
- BEES does not duplicate every BEAM type or behaviour. BEAM processes become Silica actors. BEAM atoms are Silica atoms. Supervisors, gen_servers and state machines become Silica's own constructs.
- BEES claims no bug-for-bug or full wire compatibility with any Erlang/OTP release, except where a trial shows it (§4, §8.1).
- BEES ships no TLS library (§1.5).

### 1.3 The two inter-nodal modes

A node runs in exactly one mode. No node is both a BEAM-mode node and a SEMP node. The two modes share no code (decision D36).

| | SEMP mode | BEAM mode |
|---|---|---|
| What it is | TRUST, TEMPUS, or both in one program (a bridge) | Standard Erlang distribution |
| Default | Yes. It is the mode a program gets unless it asks for another | No. It is an explicit downgrade, for interoperating with Erlang/OTP nodes |
| Peer identity | The SHA-512 of the peer's ML-KEM-1024 public key (1568 bytes). TRUST calls it the fingerprint, TEMPUS the peer id | A node name and a shared cookie |
| Discovery | None. A caller dials an explicit host and port, and the peer's public key must be known before the dial. TEMPUS adds gossip sampling among admitted nodes | EPMD (optional) or fixed ports |
| Authority | Nothing is allowed unless granted: a whitelist entry per peer, with a permission spec | Any connected node may send to any name the node serves |
| Connection shape | TRUST: one request per connection, or a multiplexed session (§5.4). TEMPUS: one request per connection | One long-lived link per peer |
| A refused peer | Is told nothing. The connection closes with no error body. The refusal is written to the local log | See `wire-v1.md` sections 7 and 8 |
| Transport | PQNoise sessions through PQC_encrypt, and nothing else. TRUST: `Noise_pqKK_MLKEM1024_AESGCM_SHA512` (§5.5, §8.3). TEMPUS: `Noise_pqIK_MLKEM1024_AESGCM_SHA512` (§6.2, §8.4). No TLS (roadmap D60) | TCP, or TLS 1.3 compatible with Erlang's `inet_tls_dist` |
| Status | TRUST: Built. TEMPUS: Built in most parts (§6) | Built, tested against stock Erlang/OTP 27 and 28 |

Within SEMP mode a program is a TRUST node, a TEMPUS node, or a bridge that is both. A bridge has two identities, both kept in one key store of PQC_encrypt (§6.5).

**SEMP mode has no TLS (roadmap D60, 2026-12-22).** PQNoise is the Noise Protocol Framework with post-quantum key encapsulation in place of Diffie-Hellman. PQC_encrypt is the Silica extension that provides it (§1.5). Until D60, TRUST ran over mutual TLS 1.3 with a PQNoise link beside it as a build option, and TEMPUS ran over mutual TLS 1.3 with Ed25519 identities (`tempus/1`). Both are gone from the sources. The record of the change is `development-plan/semp-pqnoise.md` section 14.12.

**A forward-looking choice, on purpose.** Taking PQC_encrypt's implementation of CNSA 2.0 (ML-KEM-1024, ML-DSA-87, AES-256-GCM, SHA-512) as the only cryptography of SEMP is a choice that looks forward and, on purpose, does not look backward. SEMP offers no classical algorithm, no hybrid of old and new, no negotiation and no fallback for a peer or a machine that cannot run these algorithms. BEES will not add one. A system that cannot run them is not given a weaker link: it reaches the network through a bridge node on a machine that can.

| Part | Transport | Status |
|---|---|---|
| TRUST | PQNoise pqKK, prologue `trust/2`. The frames inside the session are still the `trust/1` frames of §8.2 | Built. Trials `p1_pq_link`, `p2_pq_tcp`, `n6_trust_pq`, `n7_trust_mux_pq`, with recorded results on macOS, Linux x86-64 and Linux AArch64, and `examples/trust_mesh` (run by `trials/n5_trust_mesh`), with recorded results on macOS and Linux x86-64; its Linux AArch64 result is still the one recorded over TLS |
| TEMPUS | PQNoise pqIK, prologue `tempus/2`, with producer tokens signed with ML-DSA-87 | Built. Recorded results for every converted trial (§6) on macOS, Linux x86-64 and Linux AArch64, the same on the three |
| The bridge | TRUST over pqKK and TEMPUS over pqIK in one program | Built. Trials `c3_tempus_bridge`, `c19_tempus_bridge_terms`: macOS, Linux x86-64 and Linux AArch64 with the same recorded outputs |
| BEAM mode | TCP or TLS 1.3 | Stays on TLS. It uses nothing of PQC_encrypt |

Converted on 2026-12-22 as well: the example clients in Swift, Kotlin, C# and Rust and their twelve trials, which were run on macOS on Apple Silicon only (§6). Also converted the same day: the Mac-to-Linux TRUST interchange `trials/x2_interchange_trust` runs over PQNoise pqKK (converted 2026-12-22: 6 scenarios, 12 recorded outputs, macOS on Apple Silicon with Linux x86-64, each direction; identities made on each machine, public keys carried across).

### 1.4 Platforms

| Platform | `BEES_PLATFORM` | `BEES_PLATFORM_ID` | Status |
|---|---|---|---|
| macOS, Apple Silicon | `macos` | `macos_applesilicon` | Built. The trial tree runs here with recorded results |
| Linux x86_64 | `linux` | `linux_x86_64` | Built. Recorded results since 2026-11-18 |
| Linux AArch64 | `linux` | `linux_aarch64` | Built. Recorded results since 2026-11-21 |
| ESP32-S3, bare metal | `esp32s3` | not established from the source | A balancing program is written (`examples/esp32s3_balance`). TRUST and TEMPUS do not run there today; support for the ESP32-S3 is a future enhancement (see below) |
| NUCLEO-L476RG, bare metal | `nucleo` | not established from the source | Not built; TRUST and TEMPUS do not run there today; support for the NUCLEO-L476RG is a future enhancement (see below) |

**Small boards.** A board too small for PQC_encrypt (the NUCLEO-L476RG and the ESP32-S3 are; PQC_encrypt suggests 16 MB of free memory as the least) is not handled: BEES gives it no TRUST, TEMPUS or bridge node of its own. Use a bridge node on a larger board or a host (owner's decision, 2026-12-19). Support for the ESP32-S3 and the NUCLEO-L476RG, specifically for boards that have small amounts of RAM, is a future enhancement; see PQC_encrypt for the RAM size limits.

Both variables default from `uname -s` and `uname -m` (`tools/platform.mk`, `tools/platform_id.py`). A trial's recorded output carries the platform identifier in its name, for example `scenario.a.macos_applesilicon.scout`. A run is compared only with the recorded output of its own platform.

### 1.5 Dependencies and how they are obtained

| Dependency | Used by | How it is obtained | Version rule |
|---|---|---|---|
| The Silica compiler and its standard library | Everything | The silica command line installs the latest release: `~/.silica/bin/silica-compiler`, with the standard library sources of the same release in `~/.silica/stdlib` (`make compilers` runs `silica update`). A machine without the command line falls back to a Silica checkout beside this repository (`../silica`). Override: `make SILICA_COMPILER=/path`. The trials reach the standard library's units through `build/silica_stdlib`, a link `tools/silica.mk` makes to the standard library of the compiler in use (2026-12-20; before that 775 links in git named `../silica/compiler/stdlib`, so a machine whose checkout was older than its compiler could not build) | See §1.6 |
| OpenSSL | BEAM mode with `transport tls`, and nothing else. A TRUST node, a TEMPUS node or a bridge does not need it (roadmap D60) | The programmer installs it. BEES neither downloads, vendors nor builds it | 4.1.0 or later. An older one is refused at compile time (`native/tls/silica_bees_tls.c`), at build time (`native/Makefile`) and at run time (the BEAM TLS link) |
| PQC_encrypt | Every TRUST node, every TEMPUS node and every bridge (§5.5, §6.2) | `make ext` moves to the latest release, into `ext/PQC_encrypt`, with the silica command line, which checks the release against its published SHA-256 and refuses a package without a cryptographic bill of materials. `ext/` is not in git. BEES compiles only the actors it uses (see below) | See §1.6 |
| Erlang/OTP | Only the trials that test BEAM mode against a stock node | The programmer installs it | 27 or 28 |
| python3, make, clang | The build tools and trial harness | The programmer installs them | not established from the source |

PQC_encrypt keeps a node's identity in its key store. On macOS the key store's key-encryption keys are in the login Keychain. A Keychain item belongs to the program that made it, so a program must be signed with a stable identity for a new build of it to open the key store an older build wrote. On Linux the key-encryption keys are in a TPM 2.0, reached through tpm2-tss (`libtss2-dev` to build); a machine without a TPM runs a software one (`swtpm`), named in `PQC_TPM_TCTI`. A program reads that variable only when the key store's C was compiled with `-DPQC_TPM_TCTI_FROM_ENV` (PQC_encrypt v0.2.0 and later); a program for use is built without it and uses the machine's TPM whatever its environment says. Any process that may open the TPM can read those keys. A trial on Linux is built with the flag and given a software TPM of its own (`tools/pqc_trial.mk`).

Since PQC_encrypt v0.3.0 the key store is sealed: every commit of `pqc_keys.sildat` carries a seal under the key-encryption key, and a file whose records were removed, reordered, changed or cut short is refused. A node whose key store is refused does not start; it does not make a new identity in its place (§7.6.5). A key store written by PQC_encrypt v0.2 has no seal: build the program once with the key store's C compiled with `-DPQC_SEAL_UNSEALED_STORE` (PQC_encrypt's `tools/build_app.sh` does that when `PQC_SEAL_UNSEALED_STORE=1`; `docs/packaging.md`), start it once, then build it again without it. BEES has no make target for this and no trial runs it. The seal does not detect an older copy of the file from the same generation; where the file lives and how it is backed up is the application's job.

**What BEES takes from PQC_encrypt, and what it does not** (analysis of 2026-12-20, `development-plan/semp-pqnoise.md` section 14.10). BEES does not compile the release's ready-made package, which has every actor. `tools/bees_pqc.py` has the release's own `tools/package.py` make a package with the actors a program names, into `build/pqc_encrypt/package/` (not in git).

| Actor of PQC_encrypt | Used by | For |
|---|---|---|
| `session` (`:pqc_session`) | TRUST and TEMPUS, built | PQNoise pqKK (TRUST) and pqIK (TEMPUS), the sessions, a node's identity and the key store that keeps it |
| `hasher` (`:pqc_hasher`) | TRUST and TEMPUS, built | SHA-512: TRUST's fingerprints and TEMPUS's peer ids (`src/tempus/bees_tempus_pq.silica`) |
| `signer` (`:pqc_signer`) | TEMPUS, built | ML-DSA-87: a node verifies the producer's signature on a token (`:pqc_mldsa_verify`, context string `tempus/2 token`). BEES only verifies; no BEES program signs a token |
| `cipher`, `kem`, `key_deriver` | Nothing | They are for a protocol a program builds itself. BEES builds none: everything it seals goes through a session |
| `partner`, `controller`, PQC_encrypt's TCP link | Nothing | They are PQC_encrypt's own trust model and frames. BEES has its own whitelist, pins, tokens and wire |

A leaf names its actors in `PQC_ACTORS` (`tools/pqc_trial.mk`; the default is `session hasher`, which is what a TRUST node needs; a TEMPUS node or a bridge names `session hasher signer`). `tools/bees_pqc.py` refuses any actor other than the first three. **BEAM mode uses nothing of PQC_encrypt** and keeps OpenSSL TLS; `tools/test_bees_pqc.py` fails if a BEAM-mode source or trial names it.

**SEMP's only encryption is PQC_encrypt** (owner's decision, 2026-12-20; roadmap D60, in the working tree since 2026-12-22). TRUST, TEMPUS and the bridges have no TLS link, no certificate and no call into OpenSSL. The TLS engine (`native/tls/silica_bees_tls.c`) has one profile left, 16, which is BEAM mode's (§4.3, §10.6). What is not yet built or not yet run is listed in §12.2.

### 1.6 Version policy (owner decisions)

- **BEES does not pin PQC_encrypt.** It floats to the latest release (decided 2026-12-12). `make ext` asks the silica command line for the latest release. The command line writes the release it installed into `silica.bom`. That line records the release BEES was last built and run with. It is not a choice of version, and nobody edits it by hand. At the time of writing the line reads `PQC_encrypt = "Silica-Language-and-Compiler/PQC_encrypt@v0.2.1"` (installed 2026-12-20; the four PQNoise trials were built and run against it on macOS, Linux x86-64 and Linux AArch64 that day: `development-plan/semp-pqnoise.md` section 14.11). PQC_encrypt v0.2.1 needs Silica v0.1.7 or later.
- **BEES does not pin Silica compiler versions.** It floats to the latest release on every platform (decided 2026-12-12). `tools/silica.mk` takes the compiler the silica command line installed, and `tools/silica.generation` records, one line per platform, the generation the trials were last run with. Nothing is refused for differing from it; `make check-compiler` prints the compiler in use and what is recorded. At the time of writing the file reads `silica-999874-macos-applesilicon`, `silica-999907-linux-x86_64`, `silica-999907-linux-aarch64` (Silica v0.1.10). Until the change is committed, earlier documents may still call that file a pin.
- **What has been run under this policy** (2026-12-24): every machine is on Silica v0.1.10 (`silica-999874-macos-applesilicon`, `silica-999907-linux-x86_64`, `silica-999907-linux-aarch64`) and PQC_encrypt v0.4.0, which is built with that Silica. The whole suite was run on all three. v0.1.10 refuses a `buf` or `ref` that is passed or returned without its region (E2319, E2100); the wire codec, the generators and the trial programs were changed to pass the pair, and no message format or exported BEES function other than the generated decoder of a buffer message changed (§4.5). macOS: 110 of 115 trials passed in the run; `c1_codec_nodes`, `c1_codec_live` and `kit` failed on things this move had not yet changed and pass now, `silica_defects` differed on SD-54, which is fixed in the compiler (golden recorded again), and `c7_tempus_gossip` failed its check that no shuffle failed in one network and passed 9 of 9 alone afterwards. Linux x86-64: 99 of 101; `silica_defects` (SD-54) and `kit` (run before its fix was copied over) pass now. Linux AArch64: 97 of 101; the same two, and `n2t_pair` and `c3_tempus_bridge`, which passed when run alone afterwards (22 of 22, 4 of 4). `development-plan/silica-defects.md` (the section of 2026-12-24) has the details.
- **What was run before that** (2026-12-23): every machine is on Silica v0.1.9 and PQC_encrypt v0.3.0, and the whole suite was run on all three. macOS: 114 of 115 trials passed in the run; `c7_tempus_gossip` failed its check that no shuffle failed in one of nine networks, and passed 3 of 4 runs alone afterwards. A store refuses a partner's request while its draws for replies are being refilled, and the partner asks again; that check counts the refusal, so it fails now and then (also seen on v0.2.1). Linux x86-64: 101 of 101. Linux AArch64: 99 of 101 in the run; `c3_tempus_bridge` (a request passed its time bound) and `n2t_live` (a peer's close was seen before the failed TLS handshake) each passed when run alone afterwards.
- **Before that** (2026-12-21): every machine is on Silica v0.1.9 (`silica-999877-macos-applesilicon`, `silica-999910-linux-x86_64`, `silica-999910-linux-aarch64`) and PQC_encrypt v0.2.1. The whole suite was run on all three. macOS: 116 of 117 trials passed in the run; `n2_mesh` failed its redial case there and passed 9 of 9 three times when run alone afterwards. Linux x86-64 and Linux AArch64: 94 of 100 passed in the run; the other six (`c1_codec_map`, `r01_harness`, `s03_actor_ceiling`, `silica_defects`, `m3_actor_shapes`, `m2_ffi_shapes`) compared against goldens recorded with older compilers, were recorded again, and pass. The new Linux goldens are the same as the macOS ones, but for `dangerous_sd15_same_unit_adapter` (SD-15). `development-plan/semp-pqnoise.md` section 14.11 and `development-plan/silica-defects.md` (the section of 2026-12-20) have the details.
- Silica and BEES have no common version numbers. Each has its own release schedule.

### 1.7 Status words

Each section or item carries one of these marks.

| Mark | Meaning |
|---|---|
| Built | The code exists in `src/` and a trial runs it on the three hosted platforms. The trial directory is named |
| Built, macOS only | As Built, with recorded results for macOS on Apple Silicon only |
| Built, test use only | The code exists and is for trials. A production program must not use it |
| Written, not run | The code exists. No trial result is recorded |
| Designed, not built | A design document describes it. No code exists |
| Decided, being implemented | The owner has decided it. The tree does not yet follow the decision in full |

A trial directory is a directory under `trials/`. Its recorded outputs are the `*.scout` files in it.

### 1.8 Notation

Silica has no type aliases (Silica §1.3.8). A program writes every record type out in full at every use. This document cannot do that and stay readable, so it gives each long type once, in full, in a code block, and then refers to it by a name in capital letters.

**The names in capital letters are not Silica.** Where a signature here says `TRUST_CFG`, the source text has the full record type of §7.2. A program, or a compiler back end, must write the full type.

| Name | Stands for | Defined in |
|---|---|---|
| `TRUST_CFG` | The TRUST configuration record | §7.2 |
| `TRUST_NAMES` | The registered names an application gives TRUST's actors | §7.3 |
| `TRUST_KEYS` | Gone since roadmap D60. The keys are fields of `TRUST_CFG` (`identity`, a peer's `key`, a pin's `key`) | §7.4 |
| `TRUST_VALUES` | The values BEES derives from `TRUST_CFG` | §7.5 |
| `BEAM_CFG` | The BEAM-mode configuration record | §7.1 |
| `BEAM_VALUES` | The values BEES derives from `BEAM_CFG` | §7.1.3 |
| `TEMPUS_ID`, `TEMPUS_NET`, `TEMPUS_SIZES`, `TEMPUS_DRIVE`, `TEMPUS_LIMITS`, `TEMPUS_CONN_CFG` | The TEMPUS records | §7.6 |
| `TERM` | A `bees_term` cell reference | §3.3 |
| `HEAP` | `{ r: region(L, normal) }` | §3.3 |
| `LINK_REF` | `actor_ref`: the reference of a TRUST connection's session link. Until roadmap D60 it stood for one of two types, chosen by the link a program was built with; the source now writes `actor_ref` | §2.3 |

Other conventions:

- `unit@fn` names function `fn` of Silica unit `unit`, as Silica writes a qualified call.
- "Prints" means one line on standard output unless standard error is named.
- "D" followed by a number (D30) is a decision of `development-plan/roadmap.md`. "SD-" followed by a number is a Silica defect of `development-plan/silica-defects.md`. "E" or "W" followed by four digits is a Silica compiler diagnostic.
- ETF is Erlang's External Term Format.

---

## 2. How a BEES program is put together

### 2.1 Units

**Status: Built.**

A BEES program is a set of Silica units compiled together. BEES's own units are in `src/`.

| Directory | Holds |
|---|---|
| `src/shim/` | The on-node shim units (`bees_*.silica`) and the `.part` files of BEAM mode and TRUST (§2.3) |
| `src/inter_nodal/` | BEAM mode: the node actors, the handshake and frame layouts, the codecs |
| `src/trust/` | TRUST: frames, the forbidden guard, the request worker, the node actors, and the PQNoise session link (`bees_pq_link`, `dangerous_bees_pq_net`), which TEMPUS uses too. `dangerous_bees_tls_native.silica` is also here for a historical reason: it is the Silica face of the TLS engine, and only BEAM mode uses it. `src/trust/pq/` and `dangerous_bees_tls.silica` are gone (roadmap D60) |
| `src/tempus/` | TEMPUS: frames, the view and store, admission, the questions to PQC_encrypt (`bees_tempus_pq`), the connection actor, the node, the bridge, and its `.part` files |
| `src/tempus_test/` | A unit only a test program lists (the test-only tick and clock frames) |
| `src/config/` | The checks of the configuration records an application passes, and the units that derive a node's run-time values from them |
| `native/` | BEES's own C: a thin shim over OpenSSL for BEAM mode's TLS (`native/tls`), the cookie digest, random bytes and a constant-time compare, the host-name resolver. Common code plus one directory per platform. `native/tempus` (Ed25519, SHA-512 and the clock of `tempus/1`) is gone (roadmap D60) |

Rules for units:

1. Every BEES module name starts with `bees_`, `beam_`, or `dangerous_`.
2. A unit that holds a `dangerous_actor_ref` or declares foreign functions carries the prefix `dangerous_` (E4026, E4020).
3. A function of a `dangerous_` unit may be called only from an FFI worker (E4042). So the root unit spawns the behaviours of `dangerous_` units by reference and casts messages to them. It does not call them.
4. A long-lived actor keeps no string and no list in its state (SD-35). Scalars are packed into `int64` words. Texts and tables are kept by one holder actor and asked for when needed.

### 2.2 The root unit

**Status: Built.**

A program that uses the network has a root unit whose name starts with `dangerous_`, because the language's `(:tcp)` carrier is an FFI wrapper. The root unit holds `fn main() -> int64`. It is not written by hand. A generator pastes `.part` files into it, then the program's own code (its role files).

The order inside a root unit is always:

1. `use` lines
2. `module NAME;`
3. the carrier edge, `src/shim/bees_tcp_edge.part`
4. the parts of the mode (§2.3)
5. the role files, in the order given

A `.part` file is not a unit. It is Silica text with no `module` line. Its functions become functions of the root unit and are called without a unit prefix (`trust_start(...)`, not `x@trust_start(...)`).

### 2.3 The parts

**Status: Built**, except where a row says otherwise.

| Part | Pasted by | Gives the root unit | For |
|---|---|---|---|
| `src/shim/bees_tcp_edge.part` | every generator | `carrier_new`, `carrier_listen`, `cacc` | Every program that uses the network (§4.1) |
| `src/shim/bees_node_edge.part` | `bees_edge_gen.py --use dangerous_bees_net` | `net_launch`, `net_start`, `net_raw_writer`, `net_send_raw` | The auth-none node (§4.6). Built, test use only |
| `src/shim/beam_node_edge.part` | `bees_edge_gen.py`, as the first role file | `beam_boot`, `beam_start`, `beam_launch`, `beam_raw_writer`, `beam_send_raw` | BEAM mode (§4) |
| `src/shim/beam_tls_edge.part` | `bees_edge_gen.py --use dangerous_beam_tls` | `beam_tls_built` (true), `beam_tls_link`, `beam_tls_listen` | BEAM mode built with the TLS link |
| `src/shim/beam_tls_none.part` | `bees_edge_gen.py` without that option | `beam_tls_built` (false), and the same two names as pass-throughs | BEAM mode built without the TLS link |
| `src/shim/bees_resolve_edge.part` | `bees_edge_gen.py --resolve` | `net_resolve` and the lookup owner `rdial` | A node whose link dials a host name |
| `src/shim/bees_resolve_none.part` | `bees_edge_gen.py` without `--resolve` | `net_resolve`, which refuses | Every other node program |
| `src/shim/bees_trust_link_pq.part` | `bees_trust_gen.py edge` | `trust_link_new`, `trust_link`, `trust_listen_link`, `trust_dial_address`, `trust_record_check`, `trust_transport_text`, `trust_summary_text`, `trust_link_start`, and `trust_new_identity` | Every TRUST node: the PQNoise link, TRUST's only link (§5.5). Generated from `bees_trust_link_pq.part.in` by `bees_pq_gen.py`. The TLS link part, `bees_trust_link_tls.part`, is gone (roadmap D60) |
| `src/shim/bees_trust_node.part` | `bees_trust_gen.py edge` | `trust_boot`, `trust_start`, `trpc_call`, `trpc_cast`, `trust_reset`, the `trust_raw_*` test helpers | Every TRUST node (§5) |
| `src/shim/bees_trust_mux.part` | `bees_trust_gen.py edge`, when the session units are in `lib/` | `trust_start`, `trpc_call`, `trpc_cast` (same names), and `trpc_close`, `trust_shutdown`, `trust_metrics_dump` | A TRUST program built with the session code (§5.4) |
| `src/tempus/bees_tempus_link.part` | `bees_tempus_gen.py` | `tempus_engine`, `tempus_keeper_size`, `tempus_listen`, `tempus_accept`, `tempus_dial`, `tempus_dial_to`, `tempus_new_identity` | Every program that speaks `tempus/2` (§6). Generated from `bees_tempus_link.part.in` by `bees_pq_gen.py` |
| `src/tempus/bees_tempus_node.part` | `bees_tempus_gen.py --part` | `tempus_node_boot`, `tempus_node_start`, `tempus_node_start_serving`, `tempus_node_call` | A TEMPUS node |
| `src/tempus/bees_tempus_serve.part` | `bees_tempus_gen.py --part` | `tempus_node_serve` | A TEMPUS node that serves calls |
| `src/tempus/bees_tempus_bridge.part` | `bees_tempus_gen.py bridge` | `tempus_bridge_start`, `tempus_bridge_onward` | A bridge |

The node part asks its link part for eight things. This is the whole interface between them:

```silica
fn trust_link_new(c: dangerous_actor_ref, srv: int64, h: actor_ref, tm: uint64) -> actor_ref
fn trust_link(c: dangerous_actor_ref, addr: string) -> actor_ref
fn trust_listen_link(c: dangerous_actor_ref, l: actor_ref, spec: string, h: actor_ref, tm: uint64) -> boolean
fn trust_dial_address(addr: string) -> string
fn trust_record_check(cfg: TRUST_CFG) -> (:ok, TRUST_CFG) | (:error, { field: string, text: string })
fn trust_transport_text() -> string
fn trust_summary_text(s: string) -> string
fn trust_link_start(cfg: TRUST_CFG) -> string
```

`trust_link_start(cfg)` is asked by `trust_start` before anything of the node is started. It starts PQC_encrypt's actors, the node's keeper and the holder of the keys, checks the keys (§5.5), and answers `""` when all is well or the reason for a refusal.

### 2.4 The generators

**Status: Built.** All are Python scripts under `tools/`. Each script's module docstring is its full reference.

| Tool | Command | Writes |
|---|---|---|
| `bees_config.py` | `generate -o OUT_DIR [--config BEES_CONFIG] MANIFEST...` | Everything below, from one manifest list |
| | `atoms -o OUT_DIR MANIFEST...` | `bees_atoms.silica` and `bees_atoms.index` (§2.6) |
| | `wire -o OUT_DIR MANIFEST...` | Only the wire codecs (through `bees_wire_gen.py`) |
| | `check UNIT...` | Nothing. It is the atom-literal lint (§2.6) |
| `bees_wire_gen.py` | not run directly | The typed message codecs from `.wire` manifests (§2.5) |
| `bees_dist_gen.py` | not run directly | `bees_msgs.silica`, `bees_peers.silica` from the node lines of a `.wire` manifest (§4.5) |
| `bees_config_beam.py` | `generate --config FILE [--beam FILE.beam] -o OUT_DIR MANIFEST.wire...` | `beam_conf.silica` (the trials' application-side values) and `beam_peers.silica` (BEAM mode's proxies and gen_server support) |
| `bees_edge_gen.py` | `NAME OUT_FILE [--use UNIT]... [--resolve \| --resolve-stub] ROLE_FILE...` | The root unit of a BEAM-mode or auth-none node program |
| `bees_trust_gen.py` | `mfa -o OUT_DIR [--depth N] [--sessions ROWS] MANIFEST.trust...` | `bees_trust_mfa.silica`, the table of functions a peer may name (§5.6). With `--sessions`, also the session units |
| | `edge [--use UNIT]... NAME OUT_FILE ROLE_FILE...` | The root unit of a TRUST node. The option `--link` is gone (roadmap D60): there is one link |
| `bees_trust_mux_gen.py` | `OUT_DIR ROWS` | The session units: `bees_trust_slots.silica`, `dangerous_bees_trust_mux.silica`, links to `bees_trust_mux_frame.silica` and `bees_trust_mux.atoms` |
| `bees_pq_gen.py` | no argument, or `--check` | `src/trust/bees_pq_link.silica`, `src/trust/dangerous_bees_pq_net.silica`, `src/shim/bees_trust_link_pq.part`, `src/tempus/bees_tempus_link.part`, and the generated sources of `trials/p1_pq_link` and `trials/p2_pq_tcp`, from their `.in` files. `--check` exits 1 when a written file is stale; `make kit` runs it |
| `bees_tempus_gen.py` | `edge NAME OUT_FILE [--use UNIT]... [--part PART]... ROLE_FILE...` | The root unit of a program that speaks `tempus/2` |
| | `bridge NAME OUT_FILE TRUST_ROOT [--use UNIT]... [--part PART]... ROLE_FILE...` | A bridge's root unit. `TRUST_ROOT` is the root unit `bees_trust_gen.py edge` wrote for `NAME` |
| | `spec [--tempus-node] SPEC_FILE OUT_FILE` | `bees_tempus_spec`, the per-type permission specs of a node that serves calls |
| | `unit IN_FILE OUT_FILE` | A library unit from a `*.silica.in` file |
| `gen_bees_term.py` | not established from the source | `src/shim/bees_term.silica` and `src/shim/bees_recv.silica` |
| `bees_pqc.py` | `check`, `install`, `prepare LEAF`, `forget STORE...`, `selftest [TEST...]` | PQC_encrypt as `silica.bom` records it (§1.5) |
| `bees_conf.py` | `check BEES_CONFIG [MANIFEST.wire...]`, `defaults` | Nothing. It is the one reader of `bees.config` (§7.7) |
| `bees_config_trust.py` | `conf -o OUT_DIR BEES_CONFIG`, `check BEES_CONFIG` | `bees_trust_conf.silica`: the trials' application-side unit with `cfg()`, `names()`, `mux()`. Each public key is written as a function that builds its bytes. BEES reads none of it |
| `bees_pack.py` | `pack --config bees.config --capacity BYTES -o node.sildat [MANIFEST.wire ...]`, `show FILE` | A configuration packed as ETF records in the layout of Silica's `(:store)` carrier |

There is no `tools/bees_gen.py`. "bees_gen" in the source is the name of the gen_server call and cast support of BEAM mode (§4.7), not of a tool.

Silica has no type names, so three generators expand shorthands in the text they read. (A fourth shorthand, `BEES_LINK_REF` of `bees_trust_gen.py edge`, is gone since roadmap D60: a link's reference is always an `actor_ref`.)

| Generator | Shorthand in the source text | Meaning |
|---|---|---|
| `bees_tempus_gen.py` | `$NAME$` | A long record type of the TEMPUS units. A role file may add its own with a line `//$ NAME = text` |
| `bees_pq_gen.py` | `§NAME`, `§ST(...)`, `§NEW(...)` | The session link's message and state types. A `.in` file may add its own with `//§ NAME = text` |
| `bees_trust_mux_gen.py` | `@{NAME}`, `@{NAME x \| f: e}` | A record type, and a record rebuilt from `x` with some fields replaced |

### 2.5 Manifests

**Status: Built.**

A compiler, or a programmer, writes manifests next to the units. A manifest is line oriented. `#` starts a comment.

| File | One line is | Read by |
|---|---|---|
| `<unit>.atoms` | One atom spelling: a symbol the unit uses | `bees_config.py` (§2.6) |
| `<unit>.module` | `module <name>`, `unit <silica_unit>`, `entry <name> <arity> <fn>`, `fun <id> <fn>` | `bees_config.py`: the module table `bees_modules` |
| `<name>.pools` | A request for a pool of child ids | `bees_config.py`: `bees_ids` |
| `<unit>.wire` | `message <name> <silica type>`, and the node lines of §4.5 | `bees_wire_gen.py`, `bees_dist_gen.py` |
| `<name>.beam` | `pid <remote name> deliver <local name>` | `bees_config_beam.py` (§4.7) |
| `<name>.trust` | `export <module> <function> <arity> <unit>@<fn> args <ElemType> result <ResultType>`, `args_len_max <N>`, `term_depth_max <N>` | `bees_trust_gen.py mfa` (§5.6) |
| a TEMPUS spec file | `type tempus_edge SPEC`, `type tempus_bridge SPEC`, `type tempus_sentinel SPEC`, `entry N ...` | `bees_tempus_gen.py spec` (§6.4) |

Everything generated is sorted, so the same manifests give byte-identical units.

### 2.6 Atoms (decision D30)

**Status: Built.** Evidence: `trials/r02_many_atoms`, `trials/s02_cross_unit_atoms`.

1. One generated unit, `bees_atoms`, is the only unit that may write a BEAM atom literal.
2. Every other unit reaches an atom through `bees_atoms@a_<name>()`.
3. `bees_config.py check UNIT...` fails when a unit writes an atom literal that is not allowed. The language's own transport tags (`:ok`, `:link_up`, `:rx` and the like) are Silica-level atoms and are allowed.
4. A BEES unit that writes atoms of its own lists them in a manifest beside it, for example `src/trust/bees_pq_link.atoms`. The check then allows that unit those atoms.
5. The check leaves alone the standard library the silica command line installs (`~/.silica/stdlib`) and an extension installed from `silica.bom` (`ext/`). Their atoms are their own.

The generated `bees_atoms`:

```silica
fn a_<name>() -> atom
fn spelling(a: atom) -> string
fn index(a: atom) -> int64
fn from_spelling(s: string) -> { found: boolean, value: atom }
fn count() -> int64
```

| Function | Returns |
|---|---|
| `a_<name>()` | The atom. One accessor per atom of the program |
| `spelling(a)` | The atom's spelling. `"?"` for an atom not in the program |
| `index(a)` | The canonical index, in sorted order. `-1` for an atom not in the program |
| `from_spelling(s)` | `found` true and the atom, or `found` false |
| `count()` | How many atoms the program holds |

The unit is tiered: no `case` in it has more than 256 arms. The index table is also written as `bees_atoms.index` (index, a tab, the spelling).

A consequence that matters for security: an atom a peer sends that the program does not hold cannot be decoded. A frame that names one is refused (`unknown_atom`). A peer cannot create an atom (D16).

The atom manifests BEES ships:

| Manifest | Atoms |
|---|---|
| `src/trust/bees_trust.atoms` | The frame keys and kinds of `trust/1`, the language's rejection atoms, the `trpc` results |
| `src/trust/bees_trust_mux.atoms` | The `goaway` keys and reasons, `bees_trust_listener`, `bees_trust_metrics` |
| `src/trust/bees_trust_local.atoms` | `bees_trust_holder`. Local to a program, never on the wire |
| `src/trust/bees_pq_link.atoms`, `src/trust/dangerous_bees_pq_net.atoms` | The session link's own messages and PQC_encrypt's request atoms. None is on TRUST's wire |
| `src/tempus/bees_tempus.atoms` | The keys and kinds of `tempus/2` |
| `src/tempus/bees_tempus_pq.atoms` | The atoms of the questions TEMPUS asks PQC_encrypt. None is on TEMPUS's wire |
| `src/inter_nodal/bees_wire.atoms`, `src/shim/bees_tcp.atoms`, `src/shim/bees_exit.atoms` | The codec's, the carrier edge's and the exit hub's |

### 2.7 Trial leaves and `silica.config`

**Status: Built.**

BEES units are compiled only through trial leaves. A leaf is a directory under `trials/` (or `examples/`) whose `Makefile` includes `tools/trial.mk`.

| In a leaf | Is |
|---|---|
| `lib/*.silica` | Library units, normally symbolic links into `src/`. Compiled, never run |
| `*.silica` | Entry programs. Each has `fn main()` and becomes one executable |
| `NAME.pair` | Two entry names that run together |
| `fail_*.silica` | Compile-fail trials. The compiler's output is the recorded result |
| `NAME.<platform id>.scout` | The recorded standard output, standard error and exit code of entry NAME on that platform |
| `NAME.sout` | The output of the last run. Not committed as a result |
| `sout.sed` | An optional `sed -E` script applied to every output, for what varies between runs |
| `silica.config` | Written by the build. The Silica compiler reads it from the working directory and takes no arguments. Its format is the Silica compiler's and is not specified here |
| `platforms` | Optional. The platform identifiers the trial is for. On another platform the runner records the row as `N/A` |

| Target | Does |
|---|---|
| `make build` | Writes `silica.config`, compiles, assembles and links every entry |
| `make run` | Runs every entry, writing `NAME.sout` |
| `make integrate` | Build, run, and compare with the platform's recorded results. Non-zero on any difference. With no recorded result for the platform the leaf fails |
| `make record-golden` | Build, run, then copy the outputs to the platform's recorded results |
| `make clean` | Removes everything generated |

A leaf that compiles PQC_encrypt's package also includes `tools/pqc_trial.mk`. It takes `PQC_STDLIB_MODULES` (more standard-library modules for `lib/`), `PQC_BEES_NATIVE` (BEES's own foreign functions by folder name, for example `trust`), and gives `PQC_FORGET` (removes key stores a run left) and, on Linux, `PQC_TPM_RUN`, `PQC_TPM_BEFORE`, `PQC_TPM_AFTER` (a software TPM for the run).

Root `Makefile` targets: `integrate`, `integrate-parallel`, `interchange`, `kit`, `compilers`, `ext`, `check-pqc`, `pqc-selftest`, `record-golden`, `build`, `native`, `clean`, `help`. `make kit` runs the conformance kit and the consistency checks (`bees_pq_gen.py --check`, `bees_bom.py check`, `check_cbom.py`).

Ports: `tools/trial_ports.py` is the one table of trial name to base port. Each trial owns 100 ports from its base (`21000 + 100*k`).

### 2.8 The order of `main`

**Status: Built.**

Every program follows this order in `main`. The Silica compiler enforces step 2 (E2236).

1. The boot check of the mode, if the mode has one (`trust_boot`, `beam_boot`, `tempus_node_boot`). A boot check starts no actor.
2. Register a failure reporter (`bees_reporter@start()`, `bees_exit@start()`, or the program's own) before anything is spawned, on every path.
3. Start the node (`trust_start`, `beam_start`, and so on).
4. `wait_for_exit()`, whose result is the exit status.

A program whose boot check answers 1 returns 1 from `main`.

---

## 3. The on-node shim

These units are the same in every mode. A program uses the ones it needs.

### 3.1 `bees_reporter`: the plain failure reporter

**Status: Built.** Source: `src/shim/bees_reporter.silica`. Used by most trials.

```silica
fn start() -> atom
```

| | |
|---|---|
| Does | Spawns the reporter actor and registers it with `register_failure_reporter`. Call it first in `main`, before anything is spawned |
| Returns | What `register_failure_reporter` returns |
| Prints | Every failure report the runtime produces, to standard error, as the runtime wrote it |
| Ends the program | With status 70 when the report is the root supervisor's own. The test is on the report's text: no supervisor (`supervisor_acb:  0x0`, `(nil)` or `0x00000000`) and frame `#0  <unknown behavior>` |

A program may write its own reporter instead. Its behaviour has the type `fn(report: string, st: int64) -> (:no_reply, int64)`. The TRUST trials do so to drop the reports of ordinary ends (`reason:          :normal`).

### 3.2 `bees_exit`: the exit listener and the exit hub

**Status: Built.** Source: `src/shim/bees_exit.silica`. Evidence: `trials/a02_exit_listener`, `trials/s07_exit_reports`, conformance program C08.

Silica sends every failure report to one registered reporter, as text. The listener parses each report into a record and casts it to the hub. The hub keeps Silica's full detail and counts by reason. Nothing is narrowed to an Erlang exit reason (D32).

```silica
fn start() -> atom
fn expect(n: int64) -> boolean
fn finish() -> boolean
```

| Function | Does | Returns |
|---|---|---|
| `start()` | Spawns the listener, registers it as the failure reporter, and spawns the hub under the registered name `bees_exit_hub`. Call it first in `main` | What `register_failure_reporter` returns |
| `expect(n)` | Tells the hub to print its summary and end the program (status 0) once `n` reports have arrived | Whether the cast was accepted |
| `finish()` | Asks the hub to print its summary and end the program with status 0. For test harnesses | Whether the cast was accepted |

The record the listener sends the hub:

```silica
{ kind: int64, actor_id: int64, agent: int64, reason: string, tag: int64, acb: string, frame0: string }
```

| Field | Value |
|---|---|
| `kind` | 0 a report. 1 print the summary and end. 2 set the expected count (carried in `actor_id`) |
| `actor_id` | The ended actor's identity |
| `agent` | The agent type atom's number |
| `reason` | The reason, as text |
| `tag` | The reason tag: 0 normal, 2 language, 3 memory, 4 explicit, 5 foreign fault (the classes the summary counts) |
| `acb` | The supervisor, as the report prints it |
| `frame0` | The first stack frame |

The summary is two lines:

```
hub total=N normal=N language=N memory=N explicit=N ffault=N
highest id=N
```

Limits:

- The listener does not end the program when the root supervisor reports. A plain-spawned actor's report has the same text signature, so the text cannot tell them apart. The boot code decides.
- The parser depends on the layout of Silica's report banner. A change to that banner breaks it.

### 3.3 `bees_term`: the term model

**Status: Built** (version 0, a draft of contract item 1). Source: `src/shim/bees_term.silica`, generated by `tools/gen_bees_term.py`. Evidence: `trials/s06_terms_and_regions`, `trials/s09_reference_lowerings`.

A term is a cell in a region. The cell is a tuple of seven components:

```silica
(int64, int64, float64, atom, actor_ref, ref?(L, normal, rec), ref?(L, normal, rec))
```

named `(tag, n, f, a, p, h, t)`.

| `tag` | Kind | Fields used |
|---|---|---|
| 0 | nil | none |
| 1 | integer | `n` |
| 2 | float | `f` |
| 3 | atom | `a` |
| 4 | pid | `p` |
| 5 | cons | `h` the head, `t` the tail |
| 6 | tuple | `n` the arity, `h` the element list |
| 7 | binary | `n` the byte count, `h` a list of integer cells 0 to 255 |
| 8 | fun | `n` the module index, `h` a cons of the function index and the environment list |

In this document:

```silica
TERM = ref?(L, normal, (int64, int64, float64, atom, actor_ref, ref?(L, normal, rec), ref?(L, normal, rec)))
HEAP = { r: region(L, normal) }
```

Rules:

1. The heap is passed in to every constructor. A process keeps it in its state as a field `h`.
2. A message that carries a term is `{ r: region(L, normal), c: ref?(L, normal, rec) }`: a term in its own region, moved by the cast.
3. Every constructor and accessor returns one reference. It never returns a record or a tuple (SD-21, SD-20).
4. A `ref?` cannot annotate a binding (SD-5). Use a result as an argument, in a `case`, or hold it in a record field.
5. Every region that holds terms is `region(L, normal)` (SD-6).
6. Every atom in a term comes from `bees_atoms`.

```silica
fn mk_nil(h: HEAP) -> TERM
fn mk_int(h: HEAP, n: int64) -> TERM
fn mk_float(h: HEAP, f: float64) -> TERM
fn mk_atom(h: HEAP, a: atom) -> TERM
fn mk_pid(h: HEAP, p: actor_ref) -> TERM
fn mk_cons(h: HEAP, hd: TERM, tl: TERM) -> TERM
fn mk_tuple(h: HEAP, n: int64, elements: TERM) -> TERM
fn mk_binary(h: HEAP, n: int64, bs: TERM) -> TERM
fn mk_fun(h: HEAP, module_index: int64, body: TERM) -> TERM
fn tag(c: TERM) -> int64
fn int_of(c: TERM) -> int64
fn float_of(c: TERM) -> float64
fn atom_of(c: TERM) -> atom
fn pid_of(c: TERM) -> actor_ref
fn hd_of(c: TERM) -> TERM
fn tl_of(c: TERM) -> TERM
fn arity(c: TERM) -> int64
fn list_len(c: TERM) -> int64
fn nth(c: TERM, i: int64) -> TERM
fn copy(h: HEAP, c: TERM) -> TERM
fn eq(a: TERM, b: TERM) -> boolean
fn is_none(c: TERM) -> boolean
fn is_list(c: TERM) -> boolean
```

| Function | Returns |
|---|---|
| `mk_*` | A new cell of that kind in the heap `h` |
| `tag(c)` | The cell's tag, 0 to 8 |
| `int_of`, `float_of`, `atom_of`, `pid_of` | The scalar field of the cell |
| `hd_of(c)`, `tl_of(c)` | The head and tail of a cons |
| `arity(c)` | `int_of(c)`: a tuple's arity |
| `list_len(c)` | The number of elements of a list |
| `nth(c, i)` | Element `i` |
| `copy(h, c)` | A copy of the term `c` in the heap `h` (for sending) |
| `eq(a, b)` | Structural equality. Two pids never compare equal in version 0 (`same_pid` answers false) |
| `is_none(c)` | True for the empty reference `:none` |
| `is_list(c)` | `tag(c) == 5` |

What an accessor returns for a cell of the wrong kind, and whether `nth` counts from 0 or 1, are not established here; read `src/shim/bees_term.silica`.

### 3.4 `bees_recv`: the save queue for selective receive

**Status: Built.** Source: `src/shim/bees_recv.silica`, generated by `tools/gen_bees_term.py`. Evidence: `trials/s09_reference_lowerings`, conformance program C01.

A process waiting in a `receive` keeps the messages that did not match in a cons list in its own heap, oldest first. Entering a receive first selects from the queue. A message that arrives and matches no clause is appended. The predicate is a function the compiler emits for the receive's clauses.

```silica
fn append(h: HEAP, q: TERM, m: TERM) -> TERM
fn select(h: HEAP, q: TERM, matches: fn(TERM) -> boolean) -> TERM
```

| Function | Returns |
|---|---|
| `append(h, q, m)` | The queue `q` with the term `m` (already in the heap) at its end |
| `select(h, q, matches)` | The queue with the first message that satisfies `matches` moved to the front. Unchanged when none matches. The caller tests `matches(bees_term@hd_of(result))` and takes `bees_term@tl_of(result)` as the rest |

### 3.5 `bees_addr`: host addresses

**Status: Built.** Source: `src/shim/bees_addr.silica`. Evidence: `trials/n1_addr`.

The language's `(:tcp)` carrier dials IPv4 dotted quads only. A host name is resolved first, and every address the resolver returns is untrusted. `bees_addr` is the one filter of a resolver's answer. All functions are pure.

```silica
fn quad_value(s: string) -> int64
fn is_quad(s: string) -> boolean
fn is_ipv6_literal(s: string) -> boolean
fn is_loopback(v: int64) -> boolean
fn usable(csv: string, lo: boolean) -> { kept: string, n: int64, dropped: int64, outside: int64 }
fn first_of(csv: string) -> string
fn rest_of(csv: string) -> string
fn count_of(csv: string) -> int64
fn nth_of(csv: string, k: int64) -> string
fn ans_ok(text: string) -> boolean
fn ans_csv(text: string) -> string
fn ans_reason(text: string) -> string
```

| Function | Returns |
|---|---|
| `quad_value(s)` | The 32-bit value of a dotted quad, or -1. Exactly four decimal fields of 0 to 255, one to three digits each, no sign, no empty field, no leading zero |
| `is_quad(s)` | `quad_value(s) >= 0` |
| `is_ipv6_literal(s)` | `s` holds a `:` |
| `is_loopback(v)` | `v` is in 127.0.0.0/8 |
| `usable(csv, lo)` | The addresses of `csv` (dotted quads separated by `,`) that may be dialled, in order, as `kept`; their count `n`; how many were dropped; how many were outside loopback. Dropped: unparseable parts, 0.0.0.0/8, 255.255.255.255, 224.0.0.0/4, 240.0.0.0/4, and a repeat of an earlier part. When `lo` is true (a loopback-only setting), an address outside 127.0.0.0/8 is not kept and is counted in `outside`; the caller then refuses the dial |
| `first_of(csv)`, `rest_of(csv)` | The first address of a list and the list after it (`""` when none) |
| `count_of(csv)` | How many addresses a list has |
| `nth_of(csv, k)` | The (`k` mod n)th address (`""` when none) |
| `ans_ok(text)` | The resolver's answer text starts with `"ok "` |
| `ans_csv(text)` | The address list of an `ok` answer |
| `ans_reason(text)` | The reason of an `"err "` answer: one of `nxdomain`, `no_address`, `temporary`, `bad_name`, `failed`. Anything else reads as `failed` |

The resolver's answer text is `"ok <csv> <n6>"` or `"err <reason>"`.

### 3.6 The resolver edge

**Status: Built** (an interim over the system resolver; decision D42 says it is to be replaced by a Silica implementation). Source: `src/shim/bees_resolve_edge.part`, `src/shim/dangerous_bees_resolve.silica`, `native/src/silica_bees_resolve.c`. Evidence: `trials/n1_addr`, `trials/name_resolution`.

```silica
fn net_resolve(c: dangerous_actor_ref, owner: actor_ref, host: string, port: int64, budget: int64, k: int64, lo: boolean) -> boolean
```

| Argument | Meaning |
|---|---|
| `c` | An unopened carrier |
| `owner` | The actor that will own the carrier |
| `host`, `port` | The name to resolve and the port to dial |
| `budget` | The dial budget in milliseconds (`open_ms`). It is also the bound of the lookup |
| `k` | The dial attempt: 0 for the first dial, the redial attempt number for a redial. It picks the (`k` mod n)th address |
| `lo` | A loopback-only setting |

Resolves `host`, screens the answer with `bees_addr@usable`, and opens `c` for `owner` at `"<ipv4>:port:budget"`. On a failure it prints one line and never opens the carrier:

```
[bees] resolve NAME: dns_error REASON
```

`REASON` is one of `nxdomain`, `no_address`, `temporary`, `bad_name`, `failed`, `timeout`, `not_loopback`, `no_usable_address`, `not_built_yet`. On success it prints `[bees] resolve NAME: ok A.B.C.D`, with ` (address I of N)` when there are several. A name that could not be resolved is not retried. An IPv6 literal is never looked up (`not_built_yet`, SR-2).

In a program built without `--resolve`, `net_resolve` has the same signature, prints `[bees] resolve HOST: not built into this program (tools/bees_edge_gen.py --resolve)` and returns false.

TRUST does not use the resolver edge: a TRUST call to a host that is not an IPv4 literal ends in `dns_error` (§5.3).

### 3.7 `bees_place`: placement and balancing across cores

**Status: Built.** Source: `src/shim/bees_place.silica`. Evidence: `trials/a06_place` (eight processes put on core 0 end two per core and stay so), `trials/s11_balancing_migrate`. `examples/esp32s3_balance` runs it on the board against a control.

This is the BEAM's load balancing (`check_balance` of `erl_process.c`), done with Silica's `migrate_actor`. On a hosted platform a "core" is one of the runtime's carrier threads, and exclusive placement is never guaranteed. On a raw board it is a chip core. The code is the same.

Silica's runtime reports no load, so the processes report it. A balanced process keeps two values in its state: the run-queue actor (`rq`) of its core, and a `uint64` named `pl`. It calls `turn` once in each dispatch. A process that never calls `turn` is never moved.

```silica
fn start(cores: uint64, check_every: uint64) -> actor_ref
fn first(core: uint64, quantum: uint64) -> uint64
fn child(pl: uint64) -> uint64
fn place(process: actor_ref, pl: uint64) -> atom
fn core_of(pl: uint64) -> uint64
fn turn(rq: actor_ref, pl: uint64) -> { rq: actor_ref, pl: uint64 }
fn check_balance(lens: List[int64, mem(normal)]) -> List[int64, mem(normal)]
fn limit_of(lens: List[int64, mem(normal)]) -> int64
fn plan_to(entry: int64) -> int64
fn plan_quota(entry: int64) -> int64
```

| Function | Does and returns |
|---|---|
| `start(cores, check_every)` | Starts the balancer for cores 0 to `cores - 1`: one coordinator and one run-queue actor per core. `check_every` is the number of dispatches the balanced processes of one core do between two balance checks. Keep it many times `quantum` times the processes expected on a core. Returns core 0's run-queue actor, which is also registered as `:bees_place_head` |
| `first(core, quantum)` | The `pl` of a new process on `core` that reports every `quantum` dispatches |
| `child(pl)` | The `pl` of a process spawned by this one, on the same core |
| `place(process, pl)` | Puts a newly spawned process on the core its `pl` names, before its first message, with `migrate_actor`. Returns what `migrate_actor` returns. Needed because a spawn's own core argument does not place the actor on a hosted platform (SD-60) |
| `core_of(pl)` | The core in a `pl`, 0 to 65535 |
| `turn(rq, pl)` | One dispatch of a balanced process. Every `quantum` dispatches it calls `rq`, which counts the process as runnable and answers where it is to be from now on. Returns the `rq` and `pl` the process must keep. A move is applied by Silica at the end of that dispatch |
| `check_balance(lens)` | The pure balance check. `lens` is the run-queue lengths in core order. Returns one plan entry per core, in core order |
| `limit_of(lens)` | The migration limit: the average length, rounded up. 0 for an empty list |
| `plan_to(entry)`, `plan_quota(entry)` | The target core and the quota of a plan entry. An entry is `quota * 65536 + target core`. 0 means the core sends nothing |

A core id is a `uint64`, the type `migrate_actor` takes, and Silica has no data type conversions. So `pl`, a core, the quantum and `check_every` are `uint64` from their source. In a plan entry the target core is its place in `lens`, an `int64` count.

The layout of `pl`:

| Bits | Holds |
|---|---|
| 0 to 11 | Dispatches done since the last report |
| 12 to 23 | The quantum |
| 24 to 39 | The core |
| 40 and up | The count period the process was last counted in (0: never) |

How to use it:

1. `head <- bees_place@start(cores, check_every)`.
2. Spawn each first process with `{ rq: head, pl: bees_place@first(0, quantum), ... }` in its state, then `bees_place@place(process, pl)`.
3. In the process's behaviour, once per dispatch: `r <- bees_place@turn(st.rq, st.pl)`, and keep `r.rq` and `r.pl`.
4. A child keeps its parent's `rq` and `bees_place@child(parent_pl)`, and is placed with `place`.

Not built, and why:

| Not built | Why |
|---|---|
| Work stealing by an idle scheduler | A Silica core cannot tell a program it has gone idle. An empty core is filled by the next balance check |
| Compaction of load | It needs how full each core is, which the runtime does not report |
| One limit per priority | There is one level. `set_actor_priority` is not consulted |

### 3.8 The generated module table and child-id pools

**Status: Built.** Evidence: `trials/a03_module_table`, `trials/a03_id_pools`, `trials/a03_position_map`. Generated by `bees_config.py generate`; never edited.

`bees_modules` (from `.module` manifests) dispatches by module, function and arity, and by fun id. The calling convention is fixed:

```silica
entry: fn <fn>(ap: APPLY, h: HEAP, args: TERM) -> TERM
fun:   fn <fn>(ap: APPLY, h: HEAP, env: TERM, args: TERM) -> TERM
APPLY = fn(HEAP, TERM, TERM) -> TERM
```

```silica
fn dispatch(h: HEAP, target: TERM, args: TERM) -> TERM
fn apply(h: HEAP, m: atom, f: atom, args: TERM) -> TERM
fn apply_fun(h: HEAP, fv: TERM, args: TERM) -> TERM
```

| Function | Does |
|---|---|
| `dispatch(h, target, args)` | `target` is a fun term (it is called) or a 2-tuple term `{Module, Function}` (`apply(M, F, Args)`) |
| `apply(h, m, f, args)` | `apply(M, F, Args)` |
| `apply_fun(h, fv, args)` | Calls a fun term |

An unknown module, function or arity, a non-fun, or an unknown fun id gives the empty reference (`:none`; test it with `bees_term@is_none`). The table cannot fail the actor itself, because Silica admits `fail_self` only directly in a behaviour function (E2091). The caller fails with `fail_self(bees_atoms@a_undef())` or `fail_self(bees_atoms@a_badfun())`.

`bees_ids` (from `.pools` manifests) holds child-id pools. Its functions are not established here; read the header of `tools/bees_config.py`.

---

## 4. BEAM mode

**Status: Built.** Tested against stock Erlang/OTP 27 and 28 nodes, including TLS compatible with `inet_tls_dist`, and between a Mac and a Linux machine. Evidence: `trials/n2_auth`, `n2_dist`, `n2_frames`, `n2_live`, `n2_mesh`, `n2_multilink`, `n2_reconnect`, `n2_gen`, `n2_soak`, `n2t_live`, `n2t_pair`, `x1_interchange_beam`.

BEAM mode is standard Erlang distribution: the cookie handshake, EPMD, net ticks, and the control messages of a stock node. It is a downgrade from SEMP mode, and every BEAM-mode node says so in its boot banner (§9.1).

### 4.1 The carrier edge

Source: `src/shim/bees_tcp_edge.part`. In every root unit.

```silica
fn carrier_new() -> dangerous_actor_ref
fn carrier_listen(c: dangerous_actor_ref, owner: actor_ref, address: string) -> boolean
```

| Function | Does | Returns |
|---|---|---|
| `carrier_new()` | Spawns one unopened `(:tcp)` carrier actor (the standard library's `dangerous_tcp_carrier@carrier`). It is opened later with `(:open, owner, address)` | The carrier's reference |
| `carrier_listen(c, owner, address)` | Opens the unopened carrier `c` as a listener for `owner`. For each accepted connection it starts a connection carrier and tells `owner` `(:accepted, connection_carrier, "peer:...")`. The connection carrier is still to be opened by whoever will own the connection | Whether the open was cast |

Address texts of the carrier:

| Text | Meaning |
|---|---|
| `"host:port"` | Connect. `host` is an IPv4 dotted quad |
| `"host:port:ms"` | Connect, with a connect budget of `ms` milliseconds |
| `"listen:port"` | Listen on 127.0.0.1 |
| `"listen:any:port"` | Listen on 0.0.0.0 |

The carrier contract (Silica transport design 6.2) is the vocabulary every link in BEES speaks upward:

| Direction | Message |
|---|---|
| To the carrier | `(:open, owner, address)`, `(:tx, bytes, from)`, `(:credit, n)`, `:close` |
| From the carrier to its owner | `(:link_up, info)`, `(:rx, bytes)`, `(:tx_credit, n)`, `(:tx_failed, why)`, `(:link_down, why)`, and for a listener `(:accepted, connection, peer)` |

Rules a program that owns a carrier must follow:

- The carrier delivers bytes only for a credit: one `(:credit, 1)`, one delivery.
- `(:link_down, why)` is the carrier's last message. The carrier has ended when it arrives. A cast to an ended actor fails the sender (SD-43). Never cast to a carrier after its `:link_down`.

### 4.2 `beam_boot` and `beam_start`

Source: `src/shim/beam_node_edge.part`.

```silica
fn beam_boot(cfg: BEAM_CFG) -> int64
fn beam_start(c: dangerous_actor_ref, cfg: BEAM_CFG) -> actor_ref
fn beam_launch(c: dangerous_actor_ref, k: BEAM_VALUES) -> { conn: actor_ref, tx: actor_ref }
```

**`beam_boot(cfg)`**

| | |
|---|---|
| Does | Checks the record. Starts nothing |
| Returns | 0 when the node may start. 1 when it may not |
| Prints, on 1 | One line: `[bees] configuration refused: FIELD: TEXT` |
| Checks, in order | `bees_check_beam@check` (§7.1.2). Then: `transport` is `tls` and the program was built without the TLS link. Then: `node.name` equals the manifest's node name. Then: each link's name and order equal the manifest's peers (D16) |

The refusals `beam_boot` adds to those of §7.1.2:

| Field | Text |
|---|---|
| `beam.transport` | `tls, but this program was built without the BEAM TLS link (--use dangerous_beam_tls)` |
| `node.name` | `differs from the manifest's node NAME (rule 10; D16)` |
| the peers | The texts of `beam_peers_why`; not established here, read `src/shim/beam_node_edge.part` |

**`beam_start(c, cfg)`**

| | |
|---|---|
| Does | Runs `beam_boot` first. On a refusal nothing is started. Otherwise derives the node's values (`bees_beam_conf@derive`), starts a holder actor that keeps them, the cookie worker, and the node's actors over the unopened carrier `c` |
| Returns | On a refusal: the caller's own actor reference. Otherwise: the listener actor on a node that listens, else the connection actor of the first dial link |
| Prints | The boot banner and the summary line (§9.1) |

**`beam_launch(c, k)`** is what `beam_start` calls after the check. It also returns the writer of the first dial link, for a test program that injects raw frames. On a listening node both fields are the listen actor.

How the node treats its peers:

- Every peer line of the configuration is a link.
- A node that has any listen-role peer has one listener, on `c`. Each accepted connection gets its own carrier, writer and connection actor.
- Each dial-role peer gets its own carrier (the first one of a node that does not listen takes `c`), writer, connection actor, proxies and reaper, and one redial actor.
- With `redial` on, a lost dial link is dialed again after `initial_ms * 2^(attempts - 1)`, at most `max_ms`. Every attempt is an audit line. A link that stays up for `max_ms` resets the attempt count. With `redial` off, a lost link stays down, silently.
- A peer whose name cannot be resolved never opens a carrier and is not retried.

### 4.3 The TLS link of BEAM mode

Source: `src/shim/beam_tls_edge.part`, `src/shim/beam_tls_none.part`, `src/inter_nodal/dangerous_beam_tls.silica`. Evidence: `trials/n2t_pair`, `trials/n2t_live`.

Whether TLS code is in the program is a build choice (`bees_edge_gen.py --use dangerous_beam_tls`). Whether a node uses TLS is its configuration's choice at run time (`auth.transport`).

BEAM mode is the only user of TLS in BEES. The TLS engine (`native/tls/silica_bees_tls.c`, reached through `src/trust/dangerous_bees_tls_native.silica`) has one profile, number 16, which is this link's. The profiles it had for TRUST (0) and TEMPUS (1) are gone since roadmap D60 (2026-12-22), and the engine refuses every profile number but 16.

```silica
fn beam_tls_built() -> boolean
fn beam_tls_link(c: dangerous_actor_ref, peer: int64, tls: boolean, kh: actor_ref, ms: int64) -> dangerous_actor_ref
fn beam_tls_listen(c: dangerous_actor_ref, owner: actor_ref, address: string, tls: boolean, kh: actor_ref, ms: int64) -> boolean
```

| Function | Does |
|---|---|
| `beam_tls_built()` | True in a program built with the TLS link, false otherwise |
| `beam_tls_link(c, peer, tls, kh, ms)` | With `tls` false: returns `c`. With `tls` true: wraps `c` in the BEAM TLS link, which speaks the carrier contract upward. `peer` is the peer's index; the engine checks the server's certificate against the host part of that peer's node name. `kh` is the node's holder. `ms` bounds the handshake (`open_ms`) |
| `beam_tls_listen(c, owner, address, tls, kh, ms)` | With `tls` false: `carrier_listen(c, owner, address)`. With `tls` true: a listener actor owns `c` and gives every accepted connection its own TLS link before `owner` sees it |

These are called by the node part. An application does not call them. EPMD carriers are never wrapped: EPMD is plaintext, as for stock Erlang.

### 4.4 Test helpers

**Status: Built, test use only.**

```silica
fn beam_raw_writer(c: dangerous_actor_ref) -> actor_ref
fn beam_send_raw(tx: actor_ref, seg: string) -> boolean
```

A writer that is never "up" and writes raw segments, for a test program that breaks the protocol on purpose. A node never uses them.

### 4.5 Sending to a name on another node

**Status: Built.** Evidence: `trials/m3_dist`, `trials/m4_demo`, `trials/n2_dist`. Reference: `so-you-want-to-write-a-compiler.md` section B1a.

A program sends to a registered name on another node with the same Silica code it writes for a local name:

```silica
cast_registered(bees_atoms@a_<name>(), msg impl ActorMessage {})
```

Nothing in the source mentions the network. The node lines of a `<unit>.wire` manifest say which names are remote:

| Line | Meaning |
|---|---|
| `node <name>` | This program's node name, for example `b@127.0.0.1`. ASCII letters, digits, `_ . @ -`, at most 255 bytes. Required |
| `creation <n>` | Optional. 0 to 4294967295. Default 1 |
| `timing <open_ms> <io_ms> <tick_ms>` | Optional. Defaults 10000 60000 15000. A peer silent for `io_ms` is lost. A node that wrote nothing for `tick_ms` sends a net tick. `tick_ms` 0 sends none (a test setting) |
| `redial off` or `redial <initial_ms> <max_ms>` | Required when a peer is `dial` and the program has no `bees.config`. There is no default. Refused when a `bees.config` exists |
| `peer <name> <host> <port> <listen\|dial>` | A node this program may talk to |
| `remote <name> @ <peer> cast <type>` | A registered name that lives on `<peer>`. A proxy actor is generated and registered under `<name>` on this node |
| `local <name> cast <type>` | A registered name on this node that a peer may cast to. A deliverer is generated. The program must register an actor under that name |
| `message <name> <type>` | A message type with no node line, for the codec alone |

`<type>` is Silica type text restricted to the typed subset of `tools/bees_wire_gen.py` (integers, floats, `boolean`, `char`, `atom`, `string`, tuples, records, `List[T]`, and on the node path sums, tagged tuples, `Map[K, V]`, `Set[T]`, `buf(...)`, optional references, and `term`).

What is generated:

| Unit | Holds |
|---|---|
| `bees_msgs` | Per message type `enc_<name>(value) -> string` and `dec_<name>(frame) -> (:ok, T) \| (:rejected, atom)`, over the language's `encode((:etf), value)` and `decode((:etf), frame, { limits })`, and `validate_named(frame, name) -> atom`. A message type that holds a `buf(...)` is sent as `{ r: region(L, normal), v: T }`: `enc_<name>` takes that record, and `dec_<name>(frame, r)` fills buffers in the region `r` it is given and returns `(:ok, { r: region(L, normal), v: T }) \| (:rejected, atom)`, since Silica v0.1.10 refuses a result that holds a buffer without its region (E2100) |
| `bees_peers` (auth-none node) | The peer table, one proxy per remote name, one deliverer per local name, a reaper per peer |
| `beam_peers` (BEAM mode) | BEAM mode's proxies, which write `REG_SEND` with this node's creation, the reaper, the table of pids this node hands out, and the gen_server support of §4.7 |

The exact signatures of the generated units are in the headers of `tools/bees_dist_gen.py` and `tools/bees_config_beam.py`.

Failure, as a program sees it:

- When a link ends, every proxy of that peer is ended. A `cast_registered` to the name then fails the sender with `(:explicit, :actor_not_found)`, the report Silica gives for any dead actor. A compiler must lower a send to a remote name as a send to an actor that may be dead.
- A frame the peer sends that the node refuses (an unknown or unserved target, a payload that fails its type) is dropped and audited, and the link stays up. A framing violation closes the link.
- If nothing holds a `local` name when a frame arrives, the deliverer fails, not the connection (SD-33).

There is no synchronous call across nodes by a plain `local`/`remote` pair. A request carries a `reply_to` field of type `atom`, and the service casts its answer to that name.

### 4.6 The auth-none node

**Status: Built, test use only.** Source: `src/shim/bees_node_edge.part`, `src/inter_nodal/dangerous_bees_net.silica`. Evidence: `trials/m3_dist`, `m3_mesh`, `m3_multilink`, `m3_reconnect`, `m4_demo`.

A node built from a manifest alone, with no `bees.config`, has no authentication and no encryption. It is loopback only: a non-loopback peer host is refused. It prints `[bees] TEST ONLY: no authentication, no encryption on this transport (...)`.

```silica
fn net_start(c: dangerous_actor_ref, io_ms: uint64, tick_ms: uint64) -> actor_ref
fn net_launch(c: dangerous_actor_ref, io_ms: uint64, tick_ms: uint64) -> { conn: actor_ref, tx: actor_ref }
fn net_raw_writer(c: dangerous_actor_ref) -> actor_ref
fn net_send_raw(tx: actor_ref, seg: string) -> boolean
```

| Function | Does | Returns |
|---|---|---|
| `net_start(c, io_ms, tick_ms)` | Starts the node's side of its links over the unopened carrier `c`. `io_ms` is the longest the peer may be silent. `tick_ms` is the idle interval after which a net tick is written (0: never) | The connection actor (the listen actor on a listening node) |
| `net_launch(c, io_ms, tick_ms)` | The same | Also the writer of the first dial link. On a listening node both fields are the listen actor |
| `net_raw_writer(c)` | A writer for carrier `c` that is never "up" and writes only raw segments. For a test program | The writer |
| `net_send_raw(tx, seg)` | A framed segment through the writer `tx`, written whether or not the link is up | Whether the cast was accepted |

### 4.7 Calls and casts to and from OTP gen_servers ("bees_gen")

**Status: Built.** Evidence: `trials/n2_gen` (against a stock node). Design: `inter-nodal-modes.md` section 4.7, decision D49.

BEAM mode carries OTP's gen call and cast protocol in both directions: `{'$gen_call', {From, Tag}, Request}`, `{'$gen_cast', Msg}`, and the answer `{Tag, Reply}`.

| Manifest line | Meaning |
|---|---|
| `local <name> call <req> -> <reply> [cast <t>]` | A gen_server on this node. Its call half is registered as `<name>_call`, its cast half as `<name>` |
| `remote <name> @ <peer> gen call <req> -> <reply> reply <local> inflight <n> [cast <t>]` | A gen_server on the peer. A forwarder is registered as `<name>_call`, with a pending table of `n` slots |
| `remote <name> @ <peer> gen cast <type>` | A `$gen_cast` proxy |
| `pid <remote name> deliver <local name>` (in a `.beam` manifest) | The proxy of `<remote name>` hands out its pid: its payload on the wire is `{Pid, Value}`, so the receiving Erlang process can answer `Pid ! Reply`, link to it and monitor it. A `SEND` to that pid is decoded with `<local name>`'s type and delivered to it |

A `$gen_call` for a local gen_server runs in a per-request worker. Outbound calls are cast and the answer is cast back.

### 4.8 What BEAM mode does not provide

Not built: remote spawn (`spawn` and `spawn_allowlist` are validated and take no effect), `global`, `pg`, `net_kernel` beyond the `is_auth` answer, monitors and `nodedown` as an application sees them in OTP, a BEES EPMD server, the atom cache and the distribution header. `gap-ledger.md` section 1.8 has the full list.

---

## 5. TRUST

**Status: Built**, over PQNoise pqKK sessions through PQC_encrypt, TRUST's only link (§5.5). Evidence: `trials/n3_trust_frames` (the frames), `trials/n6_trust_pq` (nodes), `trials/n7_trust_mux_pq` (sessions), each with recorded results on macOS, Linux x86-64 and Linux AArch64; and `examples/trust_mesh` (five nodes, run by `trials/n5_trust_mesh`), with recorded results on the same three platforms (`n6_trust_pq`, `n7_trust_mux_pq` and `n5_trust_mesh` were run again on the three on 2026-12-22). The TLS link of TRUST, its trials `n4_trust_tls` and `n5_trust_mux_tls`, and every certificate of TRUST are gone since roadmap D60 (2026-12-22). `trials/x2_interchange_trust` (a Mac and a Linux machine) runs over pqKK (§12.2).

TRUST lets one node call a function on another node, and nothing more.

### 5.1 The model

| Term | Meaning |
|---|---|
| Whitelist | The peers this node accepts requests from. One entry per peer: its fingerprint, its public key and its permission spec. A node with an empty whitelist opens no listener |
| Pin | A server this node may call: its address `"host:port"`, its fingerprint and its public key. A call to an address that is not pinned ends in `server_not_pinned` |
| Public key | A node's ML-KEM-1024 encapsulation key, 1568 bytes. A node is known by it. Its secret part is made and kept in PQC_encrypt's key store and never leaves it |
| Identity | A node's own key pair in PQC_encrypt's key store, named by its handle, an integer of 1 or more. It is made by a provisioning run (`trust_new_identity`, §5.5) |
| Fingerprint | The SHA-512 of a node's public key. 64 bytes; written as 128 lowercase hex digits |
| Spec | What a whitelist entry may call: `none`, `any`, or a list of modules and functions (§7.2) |
| MFA table | The functions a peer may name at all. It is compiled into the program from `.trust` manifests (§5.6). A function not in it does not exist |
| Forbidden guard | A fixed deny list applied before the spec (§10.2) |
| Token | Random bytes the server gives a peer after a full admission. Presenting it on the next connection saves one frame (§8.2.3) |
| Suspicion | A counter per whitelist entry. A peer whose count exceeds `suspicion_limit` is quarantined (§10.3) |

The order of checks on a server, for each connection:

1. The link's handshake and its own checks (§8.3, §10.1). The link closes a connection whose fingerprint is not in the whitelist before any key work, and tells TRUST of a connection only when the initiator's first sealed message has opened.
2. The whitelist gate: the fingerprint is listed and not quarantined.
3. The first frame: `hello` or `token_present`.
4. The request frame: structure, limits and atom policy (`bees_trust_frame@check`).
5. The argument count equals the arity.
6. The forbidden guard.
7. The permission gate (the entry's spec).
8. The function is in the MFA table, and its arguments have the declared types.
9. The function runs in a per-request worker.

Every refusal closes the connection with no error body, writes one audit line, and for a whitelisted fingerprint changes its suspicion.

### 5.2 `trust_boot` and `trust_start`

Source: `src/shim/bees_trust_node.part`.

```silica
fn trust_boot(cfg: TRUST_CFG, names: TRUST_NAMES, mux: boolean) -> int64
fn trust_start(cfg: TRUST_CFG, names: TRUST_NAMES, mux: boolean) -> atom
```

Written in full, as the source has it:

```silica
fn trust_boot(cfg: { identity: { fp: string, id: int64 }, limits: { frame_size_max: int64, suspicion_limit: int64 }, net: { listen_address: string, port: int64 }, node: { creation: int64, name: string }, peers: List[{ fp: string, key: string, name: string, spec: { all: string, perms: List[{ a: int64, f: string, m: string }, mem(normal)] } }, mem(normal)], pins: List[{ addr: string, fp: string, key: string }, mem(normal)], session: { idle_ms: uint64, max_age_ms: uint64, max_inflight: int64, more: { drain_ms: uint64, max_calls: int64, slots_max: int64 } }, time: { call_timeout_ms: uint64, connect_stagger_ms: uint64, connect_timeout_ms: uint64, more: { client_handshake_timeout: uint64, dns_ns_timeout_ms: uint64, dns_total_timeout_ms: uint64, first_frame_timeout_ms: uint64 } }, token: { token_bytes: int64, token_ttl_sec: int64, whitelist_autoload: boolean, whitelist_default_spec: string } }, names: { mgrs: List[atom, mem(normal)], peers: List[atom, mem(normal)], servers: List[atom, mem(normal)] }, mux: boolean) -> int64
```

These two are the only boot and start functions of a TRUST node. `trust_pq_boot` and `trust_pq_start`, and the keys record that was passed beside the configuration, are gone since roadmap D60 (§5.5, §7.4).

| Argument | Meaning |
|---|---|
| `cfg` | The configuration record (§7.2). The application read its configuration itself. BEES reads no file |
| `names` | The registered names of the actors BEES starts (§7.3) |
| `mux` | Whether the node multiplexes (§5.4). True in a program built without the session code is refused |

**`trust_boot(cfg, names, mux)`**: first in `main`.

| | |
|---|---|
| Does | Checks every value. Starts nothing |
| Returns | 0 to go on. 1 when a value is refused |
| Prints, on 0 | The transport line and the summary line (§9.2) |
| Prints, on 1 | `[trust] boot refused: FIELD: TEXT`, then `[trust] no actor was started` |
| Checks, in order | The record (`bees_check_trust@check`, through the link part's `trust_record_check`; §7.2.2). The names (`bees_trust_values@names_why`; §7.3). The rules of the program (below) |
| Does not check | That each fingerprint is the SHA-512 of the key beside it, that each key is one ML-KEM-1024 may use, and that the key store holds the identity. These need PQC_encrypt's actors, and `trust_start` makes them (§5.5) |

The rules of the program:

| Refusal text (after `[trust] boot refused: `) | When |
|---|---|
| `trust.args_len_max: N (the program's .trust manifest) is above frame_size_max M` | The manifest's `args_len_max` is above `cfg.limits.frame_size_max` |
| `mux: this program was built without the session code (a build option: tools/bees_trust_gen.py mfa --sessions ROWS)` | `mux` is true and the session units are not built |
| `trust.session.max_inflight: N is above the rows of the program's session tables, R` | `mux` is true and `cfg.session.max_inflight` is above ROWS |
| `names: a name is one of BEES's own registered names (bees_trust_holder, bees_trust_listener, bees_trust_metrics)` | A name in `names` is `bees_trust_holder`, or, in a program built with the session code, `bees_trust_listener` or `bees_trust_metrics` |

**`trust_start(cfg, names, mux)`**

| | |
|---|---|
| Does, in order | 1. Makes the same checks as `trust_boot`. 2. Asks the link part (`trust_link_start(cfg)`) to start PQC_encrypt's actors, the keeper of the node's PQNoise connections and the holder of the keys, and to check the keys (§5.5). 3. When the keys are refused, prints the two refusal lines and starts nothing of the node. 4. Otherwise starts: the holder of the node's values and an actor registered as `bees_trust_holder` that keeps the holder's reference; the edge worker (random bytes, constant-time compare); one actor per whitelist entry, registered under `names.peers`; one token cache per pinned server, registered under `names.servers`; and, when the whitelist is not empty, the listener on `cfg.net.port` |
| Returns | `:ok` when the node is started. `:error` when a value or a key is refused; the two refusal lines are printed. When the keys are refused (step 3), the actors of step 2 have been started and TRUST's own actors have not; the program must not go on as a node |
| Prints | On `:ok`, when it listens: `[trust] listening on 127.0.0.1:PORT` or `[trust] listening on 0.0.0.0:PORT`. It does not print the transport and summary lines; `trust_boot` does |

### 5.3 Calls and casts

```silica
fn trpc_call(addr: string, m: atom, f: atom, arity: int64, args: string, reply_to: actor_ref, req: int64) -> atom
fn trpc_cast(addr: string, m: atom, f: atom, arity: int64, args: string, reply_to: actor_ref, req: int64) -> atom
```

| Argument | Meaning |
|---|---|
| `addr` | The server, `"host:port"`. It must be the address of a pin, byte for byte. `host` must be a dotted-decimal IPv4 literal |
| `m`, `f` | The module and function the server's MFA table names, as atoms of this program |
| `arity` | The number of arguments |
| `args` | The arguments: the ETF bytes of a list, without the leading version byte 131. Make it with `bees_trust_frame@enc_args_ints(xs)`, `bees_trust_frame@enc_args_strs(xs)`, or the language's `encode((:etf), list)` with the first byte removed |
| `reply_to` | The actor that gets the outcome |
| `req` | The caller's own number for this request. It comes back in the outcome |

Both may be called only after `trust_start` answered `:ok`. Both return `:ok` at once. The outcome arrives later.

`reply_to` gets exactly one message for each request:

```silica
{ req: int64, what: atom, value: string }
```

| `what` | Meaning | `value` | OTP equivalent |
|---|---|---|---|
| `ok` | The call's result | The result as an ETF span (no version byte). Read it with `bees_trust_frame@dec_int`, `dec_str`, `dec_atom`, or the language's `decode` | `{ok, Value}` |
| `cast` | The cast was sent | `""` | `{ok, cast}` |
| `server_not_pinned` | `addr` is not a pinned address. Nothing is sent | `""` | `{error, server_not_pinned}` |
| `dns_error` | The host is not an IPv4 literal. Name resolution is not built for TRUST | `""` | `{error, dns_error}` |
| `connect_failed` | The connection or the handshake failed, or the link was not up within `connect_timeout_ms`. A server that does not hold the pinned key fails the handshake, so it ends here (`trials/n6_trust_pq`, output `wrongpin.b`), and so does a caller the server does not list (output `unlisted.b`) | `""` | `{error, connect_failed}` |
| `closed` | The server closed the connection without a result. Every refusal looks like this | `""` | `{error, closed}` |
| `timeout` | The link was up and no result came within `call_timeout_ms` | `""` | `{error, timeout}` |
| `protocol_error` | The server sent something that is not a valid `trust/1` frame | `""` | `{error, protocol_error}` |

The `what` atoms are atoms of the program: compare with `bees_atoms@a_ok()`, `bees_atoms@a_cast()`, `bees_atoms@a_closed()` and so on.

A server never explains a refusal. A caller cannot tell a denied function from a crashed one from a quarantine: all are `closed`.

Without sessions, each request is one new connection: the link, `hello` or `token_present`, the request, the result, close.

The helpers of `bees_trust_frame` an application uses:

```silica
fn enc_args_ints(xs: List[int64, mem(normal)]) -> string
fn enc_args_strs(xs: List[string, mem(normal)]) -> string
fn dec_int(sp: string) -> (:ok, int64) | (:rejected, atom)
fn dec_str(sp: string) -> (:ok, string) | (:rejected, atom)
fn dec_atom(sp: string) -> (:ok, atom) | (:rejected, atom)
fn int_text(n: int64) -> string
fn hex(s: string) -> string
```

| Function | Returns |
|---|---|
| `enc_args_ints(xs)` | An `args` span of a list of integers |
| `enc_args_strs(xs)` | An `args` span of a list of byte strings, each a `BINARY_EXT` |
| `dec_int(sp)`, `dec_str(sp)`, `dec_atom(sp)` | The span decoded with the language's `decode((:etf), 131 ++ sp)` as that type, or the language's rejection atom |
| `int_text(n)` | The decimal text of `n` |
| `hex(s)` | The bytes of `s` as lowercase hex digits |

### 5.4 Sessions (windowed multiplexing)

**Status: Built.** Source: `src/shim/bees_trust_mux.part`, `src/trust/dangerous_bees_trust_mux.silica.in`, `src/trust/bees_trust_mux_frame.silica`. Evidence: `trials/n7_trust_mux_pq`, `examples/trust_mesh`. Design: `development-plan/spikes/N5-multiplexing.md`. Three cases of the removed trial `n5_trust_mux_tls` have no trial over PQNoise yet: a server killed while a connection is open, a session client against a server without the session code and the reverse, and the rate measurement (`semp-pqnoise.md` 14.12).

A session is one connection that carries many requests, at most `session.max_inflight` in work at once.

Two separate choices:

| Choice | Made | How |
|---|---|---|
| Whether the session code is in the program | When the program is built | `bees_trust_gen.py mfa --sessions ROWS` (ROWS 1 to 64). ROWS is the largest `session.max_inflight` the program can run, because the session tables are records of scalars with ROWS rows |
| Whether the node multiplexes | At run time | The `mux` argument of `trust_boot` and `trust_start` |

In a program built with the session code, the generator renames three functions of the node part (`trust_start`, `trust_listen`, `trpc_request` become `trust_start_b1`, `trust_listen_b1`, `trpc_request_b1`) and the session part's functions take their names. So a program calls `trust_start`, `trpc_call` and `trpc_cast` exactly as in §5.2 and §5.3.

A node "does not multiplex" when `mux` is false, or when its limits are `max_inflight` 1 and `max_calls` 1. Such a node behaves as §5.3: one request per connection.

```silica
fn trust_start(cfg: TRUST_CFG, names: TRUST_NAMES, mux: boolean) -> atom
fn trpc_close(addr: string) -> atom
fn trust_shutdown() -> atom
fn trust_metrics_dump() -> atom
```

| Function | Does | Returns |
|---|---|---|
| `trust_start(cfg, names, mux)` | As §5.2. Then, on a node that multiplexes, starts the metrics actor (registered as `bees_trust_metrics`) and one session manager per pinned server (registered under `names.mgrs`). The listener is registered as `bees_trust_listener` | `:ok` or `:error` |
| `trpc_call`, `trpc_cast` | Same arguments, same one answer. On a node that multiplexes the request goes to the server's manager: onto the open session if there is one; else on a new connection that offers a session; while that connection is not yet acknowledged, on its own connection | `:ok` |
| `trpc_close(addr)` | Closes the open session to that server, if there is one. The server takes the close as a cancel of everything in work on it: results are dropped, no suspicion. Every call waiting on the session is answered `closed`. The next request opens a new connection. Without an open session it does nothing. It sends no answer message | `:ok` |
| `trust_shutdown()` | The listener stops serving new connections. Every session sends `goaway` with reason `shutdown` at its next idle tick, drains and closes. Only a node that multiplexes and listens acts on it | `:ok` |
| `trust_metrics_dump()` | Prints the session metrics, one `[trust metrics] name value` line each (§9.4). On a node that does not multiplex it does nothing | `:ok` |

Outcomes that are specific to sessions:

- A call the server never answers ends in `timeout` (`call_timeout_ms`).
- A call written to a session that ends without its result ends in `closed`. It is never sent again.
- A server ends a session with `goaway`: `limit_reached` (`max_calls` or `max_age_ms`), `shutdown`, `deny`, or `protocol`.
- When `max_inflight` requests are in work, the server stops reading the connection. TCP holds the client back. No queue is kept in user space.

### 5.5 TRUST over PQNoise

**Status: Built.** It is TRUST's only link since roadmap D60 (2026-12-22); the TLS link that stood beside it is gone. Source: `src/shim/bees_trust_link_pq.part.in`, `src/trust/bees_pq_link.silica.in`, `src/trust/dangerous_bees_pq_net.silica.in`. Evidence, each with recorded results on macOS, Linux x86-64 and Linux AArch64: `trials/p1_pq_link` (the link alone), `trials/p2_pq_tcp` (two programs over the `(:tcp)` carrier), `trials/n6_trust_pq` (TRUST nodes), `trials/n7_trust_mux_pq` (sessions). With recorded results on macOS and Linux x86-64: `examples/trust_mesh` (five nodes with sessions). On Linux a trial runs under a software TPM (§1.5).

Every TRUST node has the same link. Nothing about it is chosen when the program is built:

```
tools/bees_trust_gen.py edge NAME OUT ROLE...            the root unit of a TRUST node
tools/bees_trust_gen.py mfa  --sessions ROWS ...         the MFA table, and the session units of a program with sessions
```

| | The link |
|---|---|
| Protocol | `Noise_pqKK_MLKEM1024_AESGCM_SHA512`, prologue `trust/2`. The frames inside the session are the `trust/1` frames of §8.2, unchanged |
| Engine | PQC_encrypt's `:pqc_session` actor, reached by message. No OpenSSL, no certificate, no C of BEES's in the link |
| Peer identity | The fingerprint: the SHA-512 of the peer's ML-KEM-1024 public key (1568 bytes) |
| Boot and start | `trust_boot`, `trust_start` (§5.2) |
| The record | `TRUST_CFG` (§7.2), checked by `bees_check_trust@check`. It holds the node's own identity (`identity`), and the public key of each whitelist entry and of each pinned server |
| A link's reference | `actor_ref` |
| Connections at once | At most 16 PQNoise connections per node (§10.5), and `session_slots_max` when set |

What roadmap D60 removed, for a reader of older documents:

| Until D60 | Now |
|---|---|
| A TLS link (`bees_trust_link_tls.part`, `src/trust/dangerous_bees_tls.silica`), chosen with `bees_trust_gen.py edge --link tls`, the default | Gone. The option `--link` is gone |
| `trust_pq_boot(cfg, names, mux, k)` and `trust_pq_start(cfg, names, mux, k)` for a node over PQNoise | Gone. `trust_boot` and `trust_start` do their work |
| `TRUST_KEYS`, a record passed beside the configuration | Gone. Its fields are `cfg.identity`, a peer's `key` and a pin's `key` (§7.4) |
| `bees_check_trust@check_pq` | Gone. `bees_check_trust@check` is the one check |
| `src/trust/pq/`, a second form of two units | Gone. Every unit names the language's carrier module `Carrier`, as PQC_encrypt does |
| A peer's and a pin's `cert`, a peer's `classical`, the record's `tls` | Gone (§7.2) |

`trpc_call`, `trpc_cast`, `trust_reset`, `trpc_close`, `trust_shutdown` and `trust_metrics_dump` are as §5.3, §5.4 and §5.7 describe them.

```silica
fn trust_link_start(cfg: TRUST_CFG) -> string
fn trust_new_identity() -> atom
```

**`trust_link_start(cfg)`**: called by `trust_start` (§5.2), not by an application.

| | |
|---|---|
| Does, in order | 1. Starts PQC_encrypt's actors, unless the program already has (`:pqc_session` is registered). 2. Starts the node's keeper, which counts PQNoise connections (at most 16; §10.5). 3. Starts the holder of the keys, registered as `bees_trust_pq_keys`. 4. Checks the keys (below) and waits for the outcome |
| Returns | `""` when every check passed. Otherwise the reason, which `trust_start` prints after `[trust] boot refused: ` |

The check of the keys: an actor asks PQC_encrypt for the public key of the node's identity by its handle (`:pqc_session_identity`; asked again while the key store answers `:pqc_key_store_not_ready`), then for the SHA-512 (`:pqc_sha512` of `:pqc_hasher`) of that key and of every key of the whitelist and the pins, one at a time. It compares each hash with the fingerprint given beside the key, and it asks PQC_encrypt of each peer's key whether ML-KEM-1024 may use it (`:pqc_session_check_peer_key`).

| Refusal text (after `[trust] boot refused: `) | When |
|---|---|
| `keys.id: PQC_encrypt's key store holds no identity under this handle` | The handle names no identity |
| `keys.id: PQC_encrypt's key store could not give its records back, so the identity cannot be had in this run; no new identity is to be made in its place` | PQC_encrypt answered `:pqc_key_store_unavailable`. Compiled; not run (no trial makes a key store unavailable) |
| `keys: this public key is not one ML-KEM-1024 may use (the check of FIPS 203, section 7.2); its fingerprint: HEX` | A peer's key matched its fingerprint and then failed `:pqc_session_check_peer_key`. Evidence: `trials/n6_trust_pq`, output `badkey.a` |
| `keys: this fingerprint is not the SHA-512 of the public key given with it: HEX` | A hash is not the fingerprint. `HEX` is the fingerprint, 128 hex digits. Evidence: `trials/n6_trust_pq`, output `wrongkey.b` |

The texts begin `keys` and not with a field of the record; they are from the time the keys were a record of their own. The checks of the record's own form (a fingerprint of 128 hex digits, a handle of 1 or more, a key of 1568 bytes) are made by `bees_check_trust@check` and reported under the field's name (§7.2.2).

This check is for early diagnosis only. A wrong pair is not a way in: the handshake proves the holder of the key the fingerprint found, and fails for anyone else. The check is not made by `trust_boot`, because a plain function cannot hash (PQC_encrypt's SHA-512 is an actor).

**`trust_new_identity()`**: a provisioning run.

| | |
|---|---|
| Does | Starts PQC_encrypt's actors if needed, asks for a new identity (`:pqc_session_new_identity`), which the key store keeps, then asks for the SHA-512 of its public key. Ends the program |
| Returns | `:ok` at once. `main` then waits with `wait_for_exit()` |
| Prints | `[trust] an identity was made and is kept in PQC_encrypt's key store; handle: N`, `[trust] public key: HEX` (3136 hex digits), `[trust] fingerprint: HEX` (128 hex digits) |
| Exit status | 0. On a failure: 3, after `[trust] no identity could be made: ANSWER` |

Rules for identities:

- The secret never leaves PQC_encrypt. BEES never holds it. No secret is in any configuration, and no seed.
- A node is a working directory. The key store is the file `pqc_keys.sildat` there.
- On macOS the provisioning run must be the node's own program, because the key store's Keychain item belongs to the program that made it. For the same reason a program cannot be built again with its identity compiled in: the trials tell each program its identity and its peers' keys as arguments when it starts.
- A node needs its identity before it starts, and its peers need its public key before they start. The operator carries public keys from one node to the others.

A worked example is `trials/n6_trust_pq/roles/` (`keys.role`, `server.role`, `client_common.role`) with its runner `tools/run_trust_pq.py`. `examples/trust_mesh` is one program run five times, each node in a directory of its own with its key store; its runner `mesh_run.py` makes the five identities and carries each public key to the other four nodes.

When the peer is known, and why it matters to an application:

- A dialing node knows its peer when the handshake finishes.
- A listening node knows its peer only when the dialer's first sealed message opens. Until then TRUST is told nothing of the connection. So a stranger who presents a listed peer's fingerprint cannot raise that peer's suspicion.
- A dialer that completes the handshake and sends nothing is closed at the handshake's time bound (`pq_handshake_timeout`) and nothing is charged to anyone.

### 5.6 Exporting functions: the `.trust` manifest and the MFA table

**Status: Built** (the typing of `args` is a provisional answer to an open question).

A `.trust` manifest lists the functions a peer may name, one per line:

```
export <module> <function> <arity> <unit>@<fn> args <ElemType> result <ResultType>
args_len_max <N>
term_depth_max <N>
```

| Line | Meaning |
|---|---|
| `export` | `<module>` and `<function>` are the names a peer sends. `<unit>@<fn>` is the Silica function that implements it |
| `args_len_max <N>` | Optional, at most once. 0 to 4294967295. The largest `args` in bytes. Without it the configured frame cap bounds the arguments |
| `term_depth_max <N>` | Optional, at most once. 1 to 128. The nesting limit of `args`. Without it: 32 |

The decode limits are the program's, not configuration, because Silica compiles decode limits into the derived decoder (E2402).

The implementing function has this type:

```silica
fn <fn>(args: List[<ElemType>, mem(normal)]) -> (:ok, <ResultType>) | (:error, atom)
```

- `args` is decoded as a list of one element type. An inline sum of atoms and tagged tuples is allowed. A sum of plain types is not (E2401).
- `(:ok, value)`: the value is encoded and sent as the result of a call.
- `(:error, reason)`: the user code failed. The worker fails with `reason`. Nothing is sent to the peer. The server audits `user_code_error` and raises the peer's suspicion.

Example (`trials/n6_trust_pq/lib/n3_demo.silica`, `trials/n6_trust_pq/demo.trust`):

```
export demo add 2 n3_demo@add args int64 result int64
```

```silica
fn add(xs: List[int64, mem(normal)]) -> (:ok, int64) | (:error, atom) { (:ok, sum(xs, 0)) }
```

`bees_trust_gen.py mfa` writes the unit `bees_trust_mfa`:

```silica
fn slot_of(m: atom, f: atom, a: int64) -> int64
fn args_len_max() -> int64
fn term_depth_max() -> int64
```

| Function | Returns |
|---|---|
| `slot_of(m, f, a)` | The table slot, -1 when the program has no such function |
| `check_args(slot, args_span)` | `:ok`, or the language's rejection atom |
| `run(slot, args_span)` | `{ code, why, value }`: code 0 ok (`value` is the result's ETF span), 1 the user code failed (`why`), 2 the arguments were refused (`why`) |
| `args_len_max()` | The manifest's `args_len_max`, -1 when it gives none |
| `term_depth_max()` | The manifest's `term_depth_max`, 32 when it gives none, or `--depth N` |

The exact types of `check_args` and `run` are in the generated unit. An application does not call them.

`--depth N` (1 to 128) is for the table of a node that serves calls over TEMPUS (§6.4).

### 5.7 The operator's reset

```silica
fn trust_reset(i: int64) -> boolean
```

| | |
|---|---|
| Does | Resets whitelist entry `i` (counted from 0): suspicion 0, quarantine lifted. Local only: a plain function of the program. No peer can reach it, because the forbidden guard blocks every `bees_*` and `trust_*` name and the MFA table holds only what the manifest lists |
| Returns | Whether the reset was cast. False when `i` is negative or names no entry |
| Prints | The entry's actor writes `[trust audit] reset fp=FP operator reset (local only): suspicion 0, quarantine lifted 0` |

Recovery from quarantine is only by this reset (D10). A node restart also clears every count and every token, because both are kept in memory only.

### 5.8 Test helpers

**Status: Built, test use only.** For test programs that speak the wire directly (hostile peers).

```silica
fn trust_link(c: dangerous_actor_ref, addr: string) -> actor_ref
fn trust_raw_writer(c: actor_ref) -> actor_ref
fn trust_raw_send(tx: actor_ref, bytes_out: string) -> boolean
fn trust_raw_frame(tx: actor_ref, body: string) -> boolean
fn trust_raw_close(tx: actor_ref) -> boolean
fn trust_raw_end(tx: actor_ref) -> boolean
```

| Function | Does |
|---|---|
| `trust_link(c, addr)` | A session link to the pinned server at `addr` over the unopened carrier `c`. The node must have been started. The test opens it with `(:open, owner, addr)`. What the test then sends goes through the PQNoise session, so these helpers break TRUST's frames, not the link's |
| `trust_raw_writer(c)` | A send actor on a link the test owns |
| `trust_raw_send(tx, bytes_out)` | Raw bytes |
| `trust_raw_frame(tx, body)` | A frame of `body` as is |
| `trust_raw_close(tx)` | Close |
| `trust_raw_end(tx)` | End the send actor after `:link_down`, without casting to the carrier |

---

## 6. TEMPUS

**Status: Built in most parts**, as `tempus/2`: PQNoise pqIK sessions through PQC_encrypt, ML-KEM-1024 identities kept in PQC_encrypt's key store, and producer tokens signed with ML-DSA-87. Built: networked nodes, the session link, admission, gossip discovery, a bridge node, start-up checks, and calls between tempus nodes. `tempus/1` (mutual TLS 1.3 with Ed25519 identities, a proof of possession, and BEES's own C in `native/tempus`) is gone from the sources since roadmap D60 (2026-12-22); `development-plan/semp-pqnoise.md` section 14.12 has a table of `tempus/1` against `tempus/2`.

Evidence, by platform of the recorded results:

| Trials | Recorded results |
|---|---|
| `t2_tempus_frames`, `t3_tempus_nodes`, `t4_tempus_admission`, `t5_tempus_link`, `t6_tempus_clock`, `c2_tempus_clients`, `c4_tempus_boot` | macOS and Linux x86-64 |
| `c3_tempus_bridge`, `c7_tempus_node_python`, `c19_tempus_bridge_terms`, `c20_tempus_calls` | macOS, Linux x86-64 and Linux AArch64, the same recorded outputs on the three |
| `t0_tempus_view`, `t0_tempus_clock`, `t1_tempus_store` | These use no connection, and D60 did not change what they test |

`trials/t5_tempus_tls` is gone with the TLS link. What TEMPUS still lacks is listed in `development-plan/tempus-progress.md` and §12.2.

The example clients (`example_tempus_clients/`) are for testing and illustration only, not production.

| Example client | State (2026-12-22) |
|---|---|
| Python | Speaks `tempus/2`. It has its own pqIK, written from the Noise and PQNoise documents over the `cryptography` package (`lib/bees_tempus_pqnoise.py`), and the trials run it against PQC_encrypt's in both positions (`trials/c2_tempus_clients`, `c7_tempus_node_python`) |
| Silica (`example_tempus_clients/silica/lib`) | Speaks `tempus/2` (`trials/c2_tempus_clients`). `tempus_client_dial(cl, addr, key, req, cid)` dials the holder of the public key `key` (1568 bytes). `tempus_client_dial_to` and `bees_tempus_client@expect_text` are gone; `bees_tempus_client@dial_text`, `addr_of` and `pub_of` are new; `pick_bridge` and `pick_peer` give a descriptor, from which `addr_of` and `pub_of` read the address and the key |
| Kotlin | Speaks `tempus/2`, with its own pqIK (`lib/PqNoise.kt`). ML-KEM-1024, AES-256-GCM, SHA-512 and HMAC are those of a JDK of release 27 (OpenJDK 27.0.1.1 was used). At run time it also calls the `libcrypto` of an installed OpenSSL, 3.5 or later (4.1.0 was used), through `java.lang.foreign`, for two things: to verify a token's ML-DSA-87 signature with its context string, which the JDK's ML-DSA does not take, and to derive the public key of an ML-KEM-1024 private key read from a key file. No jar is fetched. Trials `c6_tempus_kotlin`, `c9_tempus_node_kotlin`, `c11_tempus_bridge_kotlin`, recorded for macOS on Apple Silicon only; not run on Linux |
| C# | Speaks `tempus/2`, with its own pqIK (`lib/PqNoise.cs`). It needs the .NET SDK 11 (11.0.101 was used) and OpenSSL 4.1.0 or later, whose `libcrypto` it calls through P/Invoke for ML-KEM-1024 and ML-DSA-87 verification (.NET's `MLKem` and `MLDsa` are not supported on macOS); AES-256-GCM, SHA-512 and HMAC are .NET's. No NuGet package. Trials `c12_tempus_csharp`, `c13_tempus_node_csharp`, `c16_tempus_bridge_csharp`, recorded for macOS on Apple Silicon only; not run on Linux |
| Rust | Speaks `tempus/2`, with its own pqIK (`lib/tempus/src/pqnoise.rs`). It builds with cargo offline (Rust 1.92.0 was used) and no crate from outside its workspace; all its cryptography is the `libcrypto` of an installed OpenSSL, 3.5 or later (4.1.0 was used), through its own declarations. `libssl` is not linked. Trials `c14_tempus_rust`, `c15_tempus_node_rust`, `c17_tempus_bridge_rust`, recorded for macOS on Apple Silicon only; not run on Linux |
| Swift | Speaks `tempus/2`, with its own pqIK (`lib/TempusClient/PQNoise.swift`). It builds with Apple's Command Line Tools (Swift 6.4.2 was used) and the Swift Package Manager, with no remote package. All its cryptography is the `libcrypto` of an installed OpenSSL, 3.5 or later (4.1.0 was used): ML-KEM-1024, ML-DSA-87 verification with the context string, SHA-512, HMAC and AES-256-GCM; its module map links `crypto` only, and CryptoKit is not used. Trials `c5_tempus_swift`, `c8_tempus_node_swift`, `c10_tempus_bridge_swift`, recorded for macOS on Apple Silicon only; not run on Linux |
| The gossip example (`example_tempus_clients/gossip`, run by `trials/c7_tempus_gossip`) | Its `Makefile` runs nine networks over `tempus/2`: `python`, `silica`, `swift`, `kotlin`, `csharp` and `rust` (four instances of one driver each), `duo` (Silica and Python), `mixed` (a Silica sentinel and one tempus node of each of the six drivers) and `trio` (the five drivers other than Silica's). The check of each was recorded on macOS on Apple Silicon on 2026-12-22, when all nine were run over `tempus/2`, and repeated there. A check is a summary that names no transport. None is recorded for Linux |

TEMPUS is a membership layer for nodes that come and go. A node holds a small view of its peers per store. Views are shuffled between neighbours on a timer (the Cyclon protocol). A node is admitted by a token signed by the producer, on a session whose handshake proves that the node holds the key the token names.

### 6.1 The model

| Term | Meaning |
|---|---|
| Peer type | 1 `tempus_edge` (a tempus node: short-lived), 2 `tempus_bridge` (connects to a TRUST network), 3 `tempus_sentinel` (guards admission). The three groups never mix |
| Store | One view per peer type. A node has three stores, numbered as the types |
| Identity | A node's ML-KEM-1024 key pair in PQC_encrypt's key store, named by its handle, an integer of 1 or more. It is made by a provisioning run (`tempus_new_identity`, §6.2). Its secret never leaves PQC_encrypt |
| Public key (`pub`) | The identity's ML-KEM-1024 encapsulation key, 1568 bytes |
| Peer id | The SHA-512 of the node's public key. 64 bytes |
| Descriptor | `{ addr, id, pub, token }`: where the peer listens, its id, its public key, its token. About 8.6 KB |
| Token | 4627 signature bytes, then the payload, the ETF map `#{exp, kid, nbf, sub, typ}`. A token is 4628 to 6675 bytes. The signature is the producer's, ML-DSA-87 with the context string `tempus/2 token`. `sub` is the node's public key, `typ` its peer type, `kid` the producer key's id. BEES only verifies a token; no BEES program signs one |
| Producer key | The one current key that verifies tokens: `{Kid, PublicKey}`. The public key is an ML-DSA-87 key of 2592 bytes |
| Tempus whitelist | The peer ids of the bridges and sentinels this node accepts, as 128 hex characters each, concatenated |
| Channel binding | The advert's `pub` must be the key of the handshake: for a listener the key message 1 carried, for a dialer the key it dialed |
| Admission | For every connection, both sides: the peer's advert, the channel binding, the token rules, the tempus whitelist, the peer id (`id` is the SHA-512 of `pub`, asked of `:pqc_hasher`), and the producer's signature (asked of `:pqc_signer`). A peer that fails is closed on with no reply. There is no proof of possession beside the handshake: the frames `pop_challenge` and `pop_response` of `tempus/1` do not exist |

A dial needs the address and the peer's public key, because a pqIK handshake completes only with the holder of the key dialed. A sentinel's key is in the configuration. Every other peer's key is in its gossiped descriptor.

A connection carries one request: the pqIK handshake, whose first message carries the dialer's token as its payload; the dialer's advert, which is its first sealed message; the listener's advert; one request and its reply; close. A listener is told nothing of a connection until the dialer's first sealed message has opened. One bound, `shuffle_timeout_ms`, covers the whole connection from the dial (or the accept) to the close.

### 6.2 The link edge

**Status: Built.** Source: `src/tempus/bees_tempus_link.part.in` (the part is generated from it), `src/trust/bees_pq_link.silica.in` (the session link, started with `ik: true`), `src/tempus/dangerous_bees_tempus_conn.silica`, `src/tempus/bees_tempus_pq.silica`. Evidence: `trials/t5_tempus_link`. The TLS link of TEMPUS (`dangerous_bees_tempus_tls.silica`), `dangerous_bees_tempus_edge.silica`, `dangerous_bees_tempus_native.silica`, `native/tempus` and the trial `t5_tempus_tls` are gone since roadmap D60 (2026-12-22).

A TEMPUS connection is a PQNoise session: `Noise_pqIK_MLKEM1024_AESGCM_SHA512` with the prologue `tempus/2`, made by PQC_encrypt's `:pqc_session` through the same session link TRUST uses (§8.3).

```silica
fn tempus_engine() -> atom
fn tempus_keeper_size() -> int64
fn tempus_listen(owner: actor_ref, listen: string, keeper: actor_ref, hid: int64, hs_ms: uint64) -> boolean
fn tempus_accept(cfg: TEMPUS_CONN_CFG, l: actor_ref, cid: int64) -> boolean
fn tempus_dial(cfg: TEMPUS_CONN_CFG, addr: string, pub: string, req: string, cid: int64, me: { keeper: actor_ref, hid: int64 }, hs_ms: uint64) -> boolean
fn tempus_dial_to(cfg: TEMPUS_CONN_CFG, addr: string, pub: string, req: string, cid: int64, me: { keeper: actor_ref, hid: int64 }, hs_ms: uint64, want: string) -> boolean
fn tempus_new_identity() -> atom
```

| Function | Does |
|---|---|
| `tempus_engine()` | Starts PQC_encrypt's actors, unless the program already has (`:pqc_session` is registered; a bridge's TRUST side starts them) |
| `tempus_keeper_size()` | The PQNoise connections a node may hold at one time, accepted and dialed together: 80. A program starts one keeper (`bees_pq_link@keeper`) of this size |
| `tempus_listen(owner, listen, keeper, hid, hs_ms)` | A listening link on `listen` (`"listen:PORT"` or `"listen:any:PORT"`). `keeper` is the node's keeper and `hid` the handle of the node's identity. `owner` gets `(:link_up, "port:N")` and, per connection, `(:accepted, link, _)`, which it hands to `tempus_accept`. `hs_ms` is `shuffle_timeout_ms`, the bound of each accepted connection's handshake, up to the dialer's first sealed message |
| `tempus_accept(cfg, l, cid)` | Starts the connection actor of an accepted link. `cid` is the connection's number |
| `tempus_dial(cfg, addr, pub, req, cid, me, hs_ms)` | One connection to `"a.b.c.d:port"`, whose node holds the public key `pub` (1568 bytes). `req` is the one request's frame body, or `""` to close after admission. `me` is `{ keeper, hid }`: this node's keeper and the handle of its identity. `hs_ms` is `shuffle_timeout_ms`: the carrier's connect budget and the handshake's bound are the same number. `cfg.mtok`, this node's token, is the payload of the handshake's first message |
| `tempus_dial_to(..., want)` | `tempus_dial` for a caller that names the peer it means. `want` is that peer's id (64 bytes). When the peer admitted at `addr` has another id, the connection closes after admission with the request not sent, and `cfg.node` is told `(:bees, 61, "unexpected_peer", the admitted peer's descriptor, cid, 0, conn)`. `want` `""` names nobody. Over pqIK a dial reaches the holder of `pub` or nobody, so a dial whose `pub` and `want` come from one descriptor fails in the link (`connect_failed`) when another node holds the address; the check remains in the code |
| `tempus_new_identity()` | A provisioning run: asks PQC_encrypt for one new identity, which its key store keeps, and for the SHA-512 of its public key. Returns `:ok` at once; `main` then waits with `wait_for_exit()`. Prints `[tempus] an identity was made and is kept in PQC_encrypt's key store; handle: N`, `[tempus] public key: HEX` (3136 hex digits), `[tempus] peer id: HEX` (128 hex digits), and ends the program with status 0. On a failure: `[tempus] no identity could be made: ANSWER` and status 3. Its actor is registered as `bees_tempus_pq_new` |

`tempus_spec`, `tempus_signer` and the credential text argument `spec` of `tempus/1` are gone: there is no certificate, and no private key outside PQC_encrypt.

What differs from TRUST's use of the link (§8.3): frame 1 is message 1 alone, with no fingerprint in the clear, because pqIK carries the dialer's key inside message 1, encrypted to the listener's key. A listener therefore cannot look a caller up before the key work; what bounds that work is the keeper's count of connections and the handshake's time bound. The link gives its owner the peer's public key first, in both roles. The payload of message 1 (the dialer's token) is not passed on to the listener's connection actor: an early filter on it is designed, not built, and admission does not rest on it.

`key_rotated` (§8.4) is read where the peer's next frame is due: the reply for a dialer, the request for a listener.

An application that runs a node (§6.3) does not call these. They are for a program that speaks `tempus/2` itself, such as the Silica example client.

Test programs are told their values as arguments (`src/tempus_test/tempus_args.role`), because an identity is made by a provisioning run and exists only in the node's key store, so no value of it can be compiled in. A trial's runner makes the identities, has a test-only producer sign each token, and gives each program its values.

### 6.3 The node

**Status: Built.** Source: `src/tempus/bees_tempus_node.part`, `src/tempus/bees_tempus_node.silica.in`. Evidence: `trials/t3_tempus_nodes`, `trials/c4_tempus_boot`.

```silica
fn tempus_node_boot(idn: TEMPUS_ID, net: TEMPUS_NET, sz: TEMPUS_SIZES, drv: TEMPUS_DRIVE) -> int64
fn tempus_node_start(app: actor_ref, idn: TEMPUS_ID, net: TEMPUS_NET, sz: TEMPUS_SIZES, drv: TEMPUS_DRIVE) -> actor_ref
fn tempus_node_call(node: actor_ref, app: actor_ref, st: int64, pd: string, req: string, tag: int64) -> boolean
```

The four records are in §7.6.

**`tempus_node_boot(idn, net, sz, drv)`**: first in `main`.

| | |
|---|---|
| Returns | 0 to go on. 1 refused |
| Prints, on 1 | `tempus: boot refused: WHY` (the texts are in §7.6.5) |

**`tempus_node_start(app, idn, net, sz, drv)`**

| | |
|---|---|
| Does | Makes the same checks, then checks the identity (next row). Starts PQC_encrypt's actors unless the program already has, the keeper of the node's PQNoise connections (at most 80 at one time, accepted and dialed; §6.2), the worker that gives random bytes, the node actor and its clock actor. The node listens, joins through its sentinels, serves admitted peers and ticks its three stores. It does not listen, join or tick before its first clock reading. A node started this way serves no call or cast |
| Checks then | The identity, after the values (since 2026-12-22): it asks PQC_encrypt's key store for the public key of the identity under the handle `idn.hid` and the hasher for the SHA-512 of `idn.pub`. The key under the handle must be `idn.pub`, and `idn.id` must be that key's SHA-512. A refusal is one of the four texts at the end of §7.6.5. `tempus_node_boot` does not make this check: it judges values and starts nothing. Source: `tempus_identity_why`, `src/tempus/bees_tempus_link.part`. Evidence: `trials/t3_tempus_nodes`, output `refused` |
| Returns | The node actor. On a refusal: `app` itself, after printing the refusal line and casting `app` `(:bees, 85, why, "", 0, 0, app)`. Nothing is started |

The application's actor has the message type

```silica
(:bees, int64, string, string, int64, int64, actor_ref)
```

read as `(:bees, op, s1, s2, n, m, who)`.

What the node tells `app`:

| `op` | Meaning | Fields |
|---|---|---|
| 80 | The node's own token is not valid any more and ticking has stopped | `s1`: why |
| 81 | A peer answered `key_rotated` | `s1`: the kid it named |
| 85 | The start was refused | `s1`: why |
| 86 | The system clock could not be read. Told once per failure | `s1`: what that means for the node |
| 87 | The system clock went back by more than `clock_back_limit_s` under `clock_back` stop, and the node has stopped for good | `s1`: the line |
| 88 | A call the application asked for was answered | `s1`: the result frame's body; `n`: the tag |
| 89 | A call the application asked for ended any other way | `s1`: `"closed"`; `s2`: why, in this node's own words; `n`: the tag; `m`: 1 when the callee's entry was removed from the store, else 0 |

What the application may cast to the node, as `(:bees, op, s1, s2, 0, 0, app)`:

| `op` | Meaning |
|---|---|
| 70 | A new token (`s1`) |
| 71 | A new producer key (`s1`: the kid, `s2`: the 2592-byte ML-DSA-87 public key) |

**`tempus_node_call(node, app, st, pd, req, tag)`**: one call or cast to a peer.

| Argument | Meaning |
|---|---|
| `node` | The node actor |
| `app` | The actor that is told the outcome |
| `st` | The store the callee is in: 1 the tempus store, 2 the bridge store |
| `pd` | The callee's descriptor, as an entry of a sample reply carries it |
| `req` | The frame body: TRUST's `call` or `cast` frame |
| `tag` | The application's number for the request |

Returns whether the cast to the node was accepted. `app` is told once, with op 88 or 89. Rules:

- The request goes to the callee or to no one. The node dials the address in `pd` to the public key in `pd` (`tempus_dial_to`), and a pqIK handshake completes only with the holder of that key. When another node holds the address, the dial fails in the link and `app` is told `(:bees, 89, "closed", "connect_failed", tag, 1, node)` (`trials/c20_tempus_calls`). The check of `tempus/1` is still in the code: after admission the node compares the admitted peer's id with the id in `pd`, and when they differ nothing is sent, `app` is told `(:bees, 89, "closed", "not the expected peer", tag, 1, node)`, and the callee's entry is removed from the store. No recorded result of a `tempus/2` trial shows that outcome.
- No error body crosses. A refusal, a failed function and every cast (which has no reply) are `closed` with `m` 0.
- A callee that could not be dialed, failed the handshake or admission, or timed out is removed from the store (`m` 1).
- Nothing is repeated.
- Only a tempus node calls. A bridge or a sentinel calls no tempus node, and no node calls a sentinel.
- The whole call is bounded on the caller's side by `shuffle_timeout_ms`. Set it above the callee's call timeout.
- A descriptor whose id is not 64 bytes is not called (`89`, `"the callee's descriptor does not read"`, `m` 0).

**An externally driven node** (`drv.driven` true) is **Built, test use only**. It starts no clock actor and no store timers and waits for the messages those would send, from a driver. It is refused on a listen address that is not loopback. The test-only tick and clock frames are in `src/tempus_test/bees_tempus_test.silica`, a unit a production build does not contain. No configuration can turn them on.

### 6.4 A tempus node that serves calls

**Status: Built.** Source: `src/tempus/bees_tempus_serve.part`, `src/tempus/bees_tempus_bridge.silica`. Evidence: `trials/c20_tempus_calls`.

```silica
fn tempus_node_serve(app: actor_ref, idn: TEMPUS_ID, net: TEMPUS_NET, sz: TEMPUS_SIZES, tst: TEMPUS_DRIVE, lim: TEMPUS_LIMITS) -> actor_ref
```

| | |
|---|---|
| Requires | `idn.typ` is 1 (edge). `net.depth` is the node's `term_depth_max`, the value the MFA table was generated with (`bees_trust_gen.py mfa --depth N`). The program lists `bees_tempus_bridge`, the generated `bees_trust_mfa` and `bees_tempus_spec` (`bees_tempus_gen.py spec --tempus-node`), `bees_trust_guard` and `bees_trust_work` |
| Returns | The node actor. When `lim` is refused: `app` itself, after one line and `(:bees, 84, why, ...)` to `app`. No node is started |

The application gets what a node tells its application (80, 81, 86, 87, 88, 89) and every admitted call or cast:

| `op` | Message | Meaning |
|---|---|---|
| 91 | `(:bees, 91, peer id, "tempus_edge", 1, 1 call or 2 cast, rq)` | Who called: the admitted caller's peer id (64 bytes, the id admission established, never one a frame claims) and its token's type. Sent just before the 90 with the same `rq`. An application that does not need it ignores it |
| 90 | `(:bees, 90, args span, "m:f/arity", slot, 1 call or 2 cast, rq)` | The request. `rq` is the request actor |

The application answers each request exactly once, with one of:

```silica
fn rq_result(rq: actor_ref, value: string) -> boolean
fn rq_fail(rq: actor_ref, why: string) -> boolean
fn rq_run(rq: actor_ref) -> boolean
```

(functions of the unit `bees_tempus_bridge`)

| Function | Does |
|---|---|
| `bees_tempus_bridge@rq_result(rq, value)` | The result is `value`, an ETF span the application computed |
| `bees_tempus_bridge@rq_fail(rq, why)` | The function failed. The connection closes with no reply |
| `bees_tempus_bridge@rq_run(rq)` | BEES runs the program's MFA table function in a per-request worker, as a TRUST node does |

There is no fourth answer on a tempus node. BEES forwards nothing by itself: an admitted request runs nothing until the application answers it.

The checks before a request is admitted, in order. Each refusal closes the connection with no reply and writes one audit line. `+1` marks a refusal that raises the peer's score:

1. The peer's score is above the score limit (no change).
2. The whole TEMPUS side's in-flight bound (no change).
3. The peer's in-flight bound (+1).
4. The peer's rate bound in its interval (+1).
5. The frame: TRUST's request frame (+1).
6. The forbidden guard (+1).
7. The permission spec: per type, `none` by default, or the peer's tempus whitelist entry's spec (+1).
8. The function is in the program (+1).
9. Its arguments' types (+1).

The score follows TRUST's rule: +1 on a refusal, a failure or a timeout, -1 on success, floor 0. An entry of the per-peer table lives until its token expires. On a tempus node only a peer of type `tempus_edge` may call.

### 6.5 The bridge

**Status: Built** (macOS, Linux x86-64 and Linux AArch64). Source: `src/tempus/bees_tempus_bridge.part`, `src/tempus/bees_tempus_bridge.silica`. Evidence: `trials/c3_tempus_bridge` (two bridges, a TRUST node and a client), `trials/c19_tempus_bridge_terms` (an edge's call goes on to a TRUST node and its result comes back). The bridge trials with the example clients in Swift, Kotlin, C# and Rust (`c10_tempus_bridge_swift`, `c11_tempus_bridge_kotlin`, `c16_tempus_bridge_csharp`, `c17_tempus_bridge_rust`) run over `tempus/2` and are recorded for macOS on Apple Silicon only.

A bridge is the TRUST node and the TEMPUS node in one program: TRUST over PQNoise pqKK and TEMPUS over PQNoise pqIK. It has two identities, one for each side, in one key store of PQC_encrypt, each named by its own handle. Neither side uses TLS (roadmap D60; the two sides were moved together, so no bridge has PQNoise on one side and TLS on the other). Its TRUST side is configured and started as every TRUST node is (`trust_boot`, `trust_start`). Its TEMPUS side is started here. Its root unit is written by `bees_tempus_gen.py bridge`. PQC_encrypt's actors are started once, by the side that starts first. Each side has its own keeper: at most 16 PQNoise connections on the TRUST side (§10.5) and 80 on the TEMPUS side (§6.2).

```silica
fn tempus_bridge_start(app: actor_ref, idn: TEMPUS_ID, net: TEMPUS_NET, sz: TEMPUS_SIZES, tst: TEMPUS_DRIVE, lim: TEMPUS_LIMITS) -> actor_ref
fn tempus_bridge_onward(rq: actor_ref, addr: string, m: atom, f: atom, arity: int64, args: string) -> atom
```

| Function | Does | Returns |
|---|---|---|
| `tempus_bridge_start(app, idn, net, sz, tst, lim)` | As `tempus_node_serve`, for a bridge. `idn.typ` must be 2 | The table actor. When `lim` is refused: `app` itself, after one boot line and `(:bees, 84, why, ...)` |
| `tempus_bridge_onward(rq, addr, m, f, arity, args)` | A fourth answer to a request, on a bridge only: one TRUST call of the application's choosing (`trpc_call`), under the bridge's TRUST identity. Its result becomes the edge's result. Any failure becomes the edge's close | What `trpc_call` returns (§5.3) |

Nothing an edge sends goes to a TRUST node unless the application's code builds that call.

On a bridge, op 91's type text is `"tempus_edge"`, `"tempus_bridge"` or `"tempus_sentinel"` with the number 1, 2 or 3.

---

## 7. Configuration

**Status: Built.** Evidence: `trials/k1_config_checks`, and every node trial.

### 7.0 Principles

1. **The configuration is passed in.** The application reads its configuration however it likes and passes typed records to BEES. BEES reads no file and no generated configuration unit.
2. **BEES takes every value as unchecked.** The boot check of each mode checks every value before any actor starts.
3. **Nothing is clamped, rounded or defaulted around a bad value.** A bad value is refused with one line naming the field.
4. **The records carry effective values.** Defaults are applied by whoever reads the configuration, before the record is passed. The "Default" columns below are the defaults of the `bees.config` reader (§7.7), not of BEES's code. A record field has no default.
5. **The first problem wins.** A check reports the first problem, in the order of the tables below.
6. **Checks that need the file system are not built.** Whether a path names a readable file, and whether a key file's mode excludes group and others, are not checked by BEES's Silica code (`files_why` answers ok). OpenSSL and the cookie reader refuse what they cannot use. This concerns BEAM mode: the TRUST record names no file since roadmap D60.

Every check returns:

```silica
(:ok, CFG) | (:error, { field: string, text: string })
```

and a boot check prints `FIELD: TEXT` after its prefix.

The shared texts (`src/config/bees_check.silica`):

| Check | Text |
|---|---|
| An integer below its lower bound | `V is below LO (bounds LO to HI; never clamped)` |
| An integer above its upper bound | `V is above HI (bounds LO to HI; never clamped)` |
| A length outside its bounds | `length N outside LO..HI` |
| A node name | `ASCII letters, digits, _ . @ - only, 1 to 255 bytes` |
| A path, empty or too long | `a file path of 1 to 4096 bytes is required` |
| A path with a NUL byte | `a file path holds no NUL byte` |
| An address that is none of the three kinds | `"S" is not an IPv4 or IPv6 literal or a host name` |
| A listen address that is an IPv6 literal | `S is not built yet: the language's (:tcp) carrier binds and dials IPv4 only (silica-defects.md SR-2)` |
| A listen address other than `127.0.0.1`, `localhost`, `0.0.0.0` | `S is not built yet: the language's (:tcp) carrier binds only 127.0.0.1 or every IPv4 interface, 0.0.0.0 (silica-defects.md SR-1)` |
| A dial host that is an IPv6 literal | `S is not built yet: the language's (:tcp) carrier dials IPv4 literals only (silica-defects.md SR-2)` |
| A dial host `0.0.0.0` | `0.0.0.0 is a listen wildcard, not an address to dial` |
| A non-loopback address under a loopback-only setting | `S is not a loopback address, and SETTING is a loopback-only test setting (no authentication, no encryption)` |

A host name is 1 to 253 bytes of labels separated by `.`, each 1 to 63 letters, digits and `-`, not starting or ending with `-`, and not only digits and dots.

### 7.1 The BEAM-mode record

Source: `src/config/bees_check_beam.silica`, `src/config/bees_beam_conf.silica`.

#### 7.1.1 The type

```silica
BEAM_CFG =
{ auth: { auth: string, cookie_file: string, redial: { initial_ms: uint64, max_ms: uint64, on: boolean }, tls_verify: string, transport: string },
  links: List[{ by_epmd: boolean, dials: boolean, host: string, name: string, port: int64 }, mem(normal)],
  net: { epmd: { mode: string, port: int64 }, listen_address: string, listen_port: int64 },
  node: { creation: int64, name: string },
  time: { frame_max: int64, io_ms: uint64, open_ms: uint64, tick_ms: uint64 },
  tls: { ca_file: string, cert_file: string, key_file: string } }
```

```silica
fn check(c: BEAM_CFG) -> (:ok, BEAM_CFG) | (:error, { field: string, text: string })
```

(`bees_check_beam@check`)

#### 7.1.2 The fields and their checks

In the order checked. "Reported as" is the `field` of a refusal.

| Field | Type | Allowed | `bees.config` default | Reported as | Refusal text |
|---|---|---|---|---|---|
| `node.name` | string | 1 to 255 bytes of ASCII letters, digits, `_ . @ -` | the manifest's `node` | `node.name` | the node-name text |
| `node.creation` | int64 | 0 to 4294967295 | the manifest's, else 1 | `node.creation` | the integer texts |
| `auth.transport` | string | `"tcp"` or `"tls"` | none: required | `beam.transport` | `expected tcp or tls` |
| `auth.auth` | string | `"cookie"` or `"none"` | `cookie` | `beam.auth` | `expected cookie or none` |
| `net.epmd.mode` | string | `"external"` or `"none"` | `external` | `beam.epmd` | `expected external or none` |
| `time.frame_max` | int64 | 512 to 4294967295 | 4294967295 | `beam.frame_size_max` | the integer texts |
| `time.open_ms` | uint64 | 1 to 60000 | the manifest's `open_ms` (10000) | `beam.open_timeout_ms` | the integer texts |
| `time.io_ms` | uint64 | 1 to 3600000 | from `net_ticktime_s` (60 s) | `beam.time.io_ms` | the integer texts |
| `time.tick_ms` | uint64 | 0 to `io_ms` (0: no net tick) | `net_ticktime_s / 4` | `beam.time.tick_ms` | `outside 0..io_ms (0: no net tick) (IO_MS)` |
| under `tls`: `auth.auth` | | `"cookie"` | | `beam.auth` | `none is the loopback test wire of M3 and is not built inside TLS: with transport tls use cookie` |
| `auth.tls_verify` | string | `"verify_peer"` under `tls`, `""` under `tcp` | none: required under `tls` | `beam.tls_verify` | `required when transport is tls: verify_peer` |
| `tls.ca_file`, `tls.cert_file`, `tls.key_file` | string | under `tls`: each a path of 1 to 4096 bytes. Under `tcp`: all `""` | none: required under `tls` | `beam.tls_opts.cacertfile`, `.certfile`, `.keyfile`; under `tcp`: `beam.tls_opts` | the path texts; under `tcp`: `transport is tcp, so there is no TLS to configure: no tls_verify and no TLS files` |
| `auth.cookie_file` | string | under `cookie`: a path. Under `none`: `""` or a path | none: required under `cookie` | `beam.cookie_file` | `required when auth is cookie`, or the path texts |
| `net.listen_address` | string | `127.0.0.1`, `localhost` or `0.0.0.0`. Loopback under `auth none` | none: required | `beam.listen_address` | `required, no built-in default (R6)`, the listen texts, or the loopback text with setting `auth none` |
| `net.listen_port` | int64 | 0 to 65535. 0 (ephemeral) only with `epmd external` on a node that listens | 0 | `beam.listen_port` | the integer texts, or `0 (ephemeral) needs epmd external` |
| `net.epmd.port` | int64 | 1 to 65535 | 4369 | `beam.epmd_port` | the integer texts |
| `links` | list | 1 to 1024 entries | the manifest's `peer` lines | `beam.peers` | `a beam node has at least one peer`, `more than 1024 peers` |
| a link's `name` | string | a node name, not listed twice | | `beam.peers (a peer's name)`, `beam.peers.NAME` | the node-name text, `listed twice` |
| a dial link's `host` | string | an IPv4 quad other than `0.0.0.0`, or a host name. Loopback under `auth none` | | `beam.peers.NAME.host` | the dial texts, the loopback text |
| a dial link's `port`, `by_epmd` | int64, boolean | `by_epmd` true: `port` 0 and `epmd` not `none`. `by_epmd` false: `port` 1 to 65535 | | `beam.peers.NAME.port` | `epmd, but beam.epmd is none`, `a port from EPMD is given as 0`, the integer texts |
| a listen link (`dials` false) | | `host` `""`, `port` 0, `by_epmd` false | | `beam.peers.NAME` | `a listen-role link has no host, no port and no EPMD lookup of its own (it is listened for on the node's listener)` |
| `auth.redial` on a node with no dial link | record | `on` false, both delays 0 | refused when written | `beam.redial` | `this node has no dial-role peer, so nothing is dialed again: redial false, both delays 0` |
| `auth.redial.on` true | | `initial_ms` 10 to 60000; `max_ms` 10 to 600000; `initial_ms` at most `max_ms` | none: required on a node with a dial link | `beam.redial_initial_ms`, `beam.redial_max_ms` | the integer texts, `I is above redial_max_ms M` |
| `auth.redial.on` false, with a dial link | | both delays 0 | | `beam.redial_initial_ms` | `redial is false, so there is no delay to set: both delays 0` |

Field meanings not obvious from the table:

| Field | Meaning |
|---|---|
| `auth.auth` `"none"` | The loopback-only test wire. Not allowed inside TLS |
| `auth.cookie_file` | The cookie file's path. The file is read in C at each handshake, which checks that it is a regular file, not readable by group or others, 1 to 255 bytes of ASCII 32 to 126. Never read from `~/.erlang.cookie` implicitly. Never logged |
| `links` | One per peer, in the manifest's order. The index is the peer's |
| `by_epmd` | The peer's port comes from an EPMD lookup |
| `time.io_ms` | A peer silent for this long is lost |
| `time.open_ms` | The dial budget |
| `tls.ca_file` | The only trust anchors. No system store is used |

`bees.config` options of BEAM mode that have no field in the record: `spawn` and `spawn_allowlist` (validated, no effect yet), `net_ticktime_s` (becomes `io_ms` and `tick_ms`).

#### 7.1.3 The derived values

```silica
BEAM_VALUES =
{ auth_cookie: boolean, banner: string, cookie_path: string, creation: int64, epmd_address: string, epmd_port: int64, frame_max: int64, io_ms: uint64, links: List[{ address: string, by_epmd: boolean, client_spec: string, dials: boolean, epmd_lookup_address: string, host: string, name: string, peer_short: string, port: int64, resolve: boolean }, mem(normal)], listener_address: string, listens: boolean, node_short: string, open_ms: uint64, open_text: string, redial: boolean, redial_initial_ms: uint64, redial_max_ms: uint64, register_epmd: boolean, summary: string, tick_ms: uint64, tls: boolean, tls_server_spec: string }
```

`bees_beam_conf@derive(cfg)` computes it from an accepted record. An application does not build it. `summary` and `banner` are the boot lines of §9.1.

### 7.2 The TRUST record

Source: `src/config/bees_check_trust.silica`.

#### 7.2.1 The type

```silica
TRUST_CFG =
{ identity: { fp: string, id: int64 },
  limits: { frame_size_max: int64, suspicion_limit: int64 },
  net: { listen_address: string, port: int64 },
  node: { creation: int64, name: string },
  peers: List[{ fp: string, key: string, name: string, spec: { all: string, perms: List[{ a: int64, f: string, m: string }, mem(normal)] } }, mem(normal)],
  pins: List[{ addr: string, fp: string, key: string }, mem(normal)],
  session: { idle_ms: uint64, max_age_ms: uint64, max_inflight: int64, more: { drain_ms: uint64, max_calls: int64, slots_max: int64 } },
  time: { call_timeout_ms: uint64, connect_stagger_ms: uint64, connect_timeout_ms: uint64, more: { client_handshake_timeout: uint64, dns_ns_timeout_ms: uint64, dns_total_timeout_ms: uint64, first_frame_timeout_ms: uint64 } },
  token: { token_bytes: int64, token_ttl_sec: int64, whitelist_autoload: boolean, whitelist_default_spec: string } }
```

```silica
fn check(c: TRUST_CFG) -> (:ok, TRUST_CFG) | (:error, { field: string, text: string })
```

(`bees_check_trust@check`, the one check of the record. `check_pq` is gone.)

What roadmap D60 (2026-12-22) changed in the record: `identity` is new and comes first; a peer was `{ cert, classical, fp, spec }` and is `{ fp, key, name, spec }`; a pin was `{ addr, cert, fp }` and is `{ addr, fp, key }`; the field `tls` (certificate, key and CA files of the server and of the client side) is gone. The record names no certificate, no file and no TLS option, and holds no secret.

#### 7.2.2 The fields and their checks

In the order checked.

| Field | Type | Allowed | `bees.config` default | Reported as | Refusal text |
|---|---|---|---|---|---|
| `node.name` | string | a node name | the manifest's | `node.name` | the node-name text |
| `node.creation` | int64 | 0 to 4294967295 | 1 | `node.creation` | the integer texts |
| `net.listen_address` | string | `127.0.0.1`, `localhost` or `0.0.0.0` | none: required | `trust.listen_address` | `required in mode trust; there is no default (R6)`, or the listen texts |
| `net.port` | int64 | 1 to 65535 | 6469 | `trust.port` | the integer texts |
| `limits.frame_size_max` | int64 | 512 to 4294967295 | 4294967295 | `trust.frame_size_max` | the integer texts |
| `limits.suspicion_limit` | int64 | 0 to 1000 | 3 | `trust.suspicion_limit` | the integer texts |
| `time.call_timeout_ms` | uint64 | 1 to 600000 | 5000 | `trust.call_timeout_ms` | the integer texts |
| `time.connect_stagger_ms` | uint64 | 0 to 5000 | 250 | `trust.connect_stagger_ms` | the integer texts |
| `time.connect_timeout_ms` | uint64 | 100 to 60000 | 3000 | `trust.connect_timeout_ms` | the integer texts |
| `time.more.client_handshake_timeout` | uint64 (ms) | 1000 to 30000 | 5000 | `trust.client_handshake_timeout` | the integer texts |
| `time.more.dns_ns_timeout_ms` | uint64 | 100 to 30000, and at most `dns_total_timeout_ms` | 2000 | `trust.dns_ns_timeout_ms` | the integer texts, or `N is above dns_total_timeout_ms T` |
| `time.more.dns_total_timeout_ms` | uint64 | 100 to 60000 | 5000 | `trust.dns_total_timeout_ms` | the integer texts |
| `time.more.first_frame_timeout_ms` | uint64 | 100 to 10000 | 2000 | `trust.first_frame_timeout_ms` | the integer texts |
| `token.token_bytes` | int64 | 32 to 64 | 48 | `trust.token_bytes` | the integer texts |
| `token.token_ttl_sec` | int64 | 10 to 3600 | 300 | `trust.token_ttl_sec` | the integer texts |
| `token.whitelist_default_spec` | string | `"none"` or `"any"` | `none` | `trust.whitelist_default_spec` | `expected none or any` |
| `token.whitelist_autoload` | boolean | either | `false` | not checked | |
| `session.max_inflight` | int64 | 1 to 64 | 8 | `trust.session.max_inflight` | the integer texts |
| `session.max_age_ms` | uint64 | 1000 to 3600000 | 60000 | `trust.session.max_age_ms` | the integer texts |
| `session.idle_ms` | uint64 | 100 to 600000, and at most `max_age_ms` | 5000 | `trust.session.idle_ms` | the integer texts, or `I is above max_age_ms M` |
| `session.more.max_calls` | int64 | 1 to 100000 | 100 | `trust.session.max_calls` | the integer texts |
| `session.more.drain_ms` | uint64 | 0 to 60000 | 1000 | `trust.session.drain_ms` | the integer texts |
| `session.more.slots_max` | int64 | 0 to 1000000 (0: no limit on open connections) | unset | `trust.session_slots_max` | the integer texts |
| `identity.fp` | string | 128 lowercase hex digits: this node's fingerprint | none: required (`identity_fingerprint`) | `trust.identity.fp` | `a fingerprint is the SHA-512 of the public key as 128 lowercase hex digits` |
| `identity.id` | int64 | 1 or more: the handle of this node's identity in PQC_encrypt's key store | none: required (`identity_handle`) | `trust.identity.id` | `the handle of this node's identity in PQC_encrypt's key store is 1 or more` |
| `peers` | list | at most 4096 entries | from `whitelist_file` | `trust.peers` | `more than 4096 whitelist entries` |
| a peer's `name` | string | 1 to 255 bytes: a label for the lines this node writes | the name of the peer's public key file | `trust.peers.N.name` | the length text |
| a peer's `fp` | string | 128 lowercase hex digits, not the same as an earlier entry's | the SHA-512 of the key the reader read | `trust.peers.N.fp` | `a fingerprint is the SHA-512 of the public key as 128 lowercase hex digits`, or `the same fingerprint as an earlier entry (one key per node, 3.3)` |
| a peer's `key` | string | exactly 1568 bytes: the peer's ML-KEM-1024 public key | read from a public key file in `whitelist_key_dir` | `trust.peers.N.key` | `a public key is an ML-KEM-1024 encapsulation key of 1568 bytes` |
| a peer's `spec` | record | see below | from the whitelist file, else `whitelist_default_spec` | `trust.peers.N.spec` | see below |
| `pins` | list | at most 1024 entries | from `server_pins_file` | `trust.pins` | `more than 1024 pinned servers` |
| a pin's `addr` | string | `host:port` with one `:`; the port 1 to 65535 in 1 to 5 digits; the host one to dial; not pinned twice | | `trust.pins.N.addr` | `a pin's address is host:port`, the dial texts, `pinned twice` |
| a pin's `fp` | string | 128 lowercase hex digits | the SHA-512 of the key the reader read | `trust.pins.N.fp` | the fingerprint text |
| a pin's `key` | string | exactly 1568 bytes: the server's ML-KEM-1024 public key | read from a public key file in `whitelist_key_dir` | `trust.pins.N.key` | the public key text |

`N` in a field path is the entry's index, from 0.

Two checks need PQC_encrypt and are made when the node starts, not by `bees_check_trust@check`: each fingerprint is the SHA-512 of the key beside it, and each key is one ML-KEM-1024 may use (FIPS 203, section 7.2). §5.5 has them.

The spec record `{ all: string, perms: List[{ a: int64, f: string, m: string }, mem(normal)] }`:

| `all` | `perms` | Meaning |
|---|---|---|
| `"none"` | empty | The peer may call nothing |
| `"any"` | empty | The peer may call anything the MFA table holds and the forbidden guard allows |
| `"list"` | the permitted entries | Each entry is one function `{ m, f, a }` (`m` and `f` 1 to 255 bytes, `a` 0 to 255), or every function of a module (`f` `""` and `a` -1) |

| Refusal text | When |
|---|---|
| `a spec is none, any or list` | `all` is another text |
| `none has no module entries`, `any has no module entries` | `perms` is not empty under `none` or `any` |
| `more than 4096 entries` | A list of more than 4096 |
| `every function of a module is f "" with a -1` | `f` is `""` and `a` is not -1 |
| `a function entry is {Fun, Arity} with 0 =< Arity =< 255` | `a` is outside 0 to 255 |
| `module M named twice` | An entry is written twice, or a module given "every function" is also given functions |
| `length N outside 1..255` | A module or function name of the wrong length (field `... (a module)` or `... (a function)`) |

Field meanings not obvious from the table:

| Field | Meaning |
|---|---|
| `peers` | The whitelist. An empty whitelist means the node accepts no connection and opens no listener |
| `pins` | The servers this node may call. Empty means every call returns `server_not_pinned` |
| `identity` | The node's own identity. Its secret is in PQC_encrypt's key store and nowhere else; the record holds only the handle and the fingerprint. The fingerprint goes first in every connection this node opens (§8.3.1) |
| a peer's `name` | A label only. Nothing is looked up by it |
| `time.more.client_handshake_timeout` | Applied to both ends of the handshake, despite the name |
| `session` | Read only when the node multiplexes. Whether it multiplexes is `mux`, not a field |
| `whitelist_autoload` | Whether unknown peers are whitelisted on sight with `whitelist_default_spec`. Whether BEES acts on it is not established from the source. The link closes a connection whose fingerprint is not listed before any key work (§8.3.1), because it has no key for it |

Not in the record: `args_len_max` and `term_depth_max` (the program's, §5.6); `acceptors` (`bees.config` accepts it; its effect is not established); any certificate, key file or TLS option (roadmap D60); `plaintext_test_only` (removed 2026-12-02: TRUST has no plaintext transport).

The `bees.config` options that give the new fields are `trust.identity_handle`, `trust.identity_fingerprint` and `trust.whitelist_key_dir` (default `"keys"`). A public key file is text: the key's 1568 bytes as 3136 hex digits, the form a provisioning run prints. The reader (`tools/bees_conf.py`) refuses five options by name, each with what took its place: `tls_opts`, `client_tls_opts`, `classical_allowed_certs`, `plaintext_test_only` and `whitelist_cert_dir`. `development-plan/bees-config-file.md` section 5.3 has the rows.

### 7.3 The TRUST names

```silica
TRUST_NAMES = { mgrs: List[atom, mem(normal)], peers: List[atom, mem(normal)], servers: List[atom, mem(normal)] }
```

The registered names of the actors BEES starts. They are atoms of the application's program, declared in one of its `.atoms` manifests. The trials name them `bees_trust_peer_I`, `bees_trust_srv_I`, `bees_trust_mgr_I`.

| Field | One name per | Checked as |
|---|---|---|
| `peers` | whitelist entry, in order | `names.peers: G names for W whitelist entries` |
| `servers` | pinned server, in order (its token cache) | `names.servers: G names for W pinned servers` |
| `mgrs` | pinned server, when `mux` is true (its session manager). Empty when `mux` is false | `names.mgrs: G names for W pinned servers (a node that multiplexes has one session manager per pinned server)`, or `names.mgrs: G names for 0 (a node that does not multiplex has no session managers)` |
| all | no atom twice | `names: an atom is given twice (every registered name is one actor's)` |

### 7.4 The TRUST keys (PQNoise link)

**Status: gone since roadmap D60 (2026-12-22).** This section is kept so that references to its number resolve.

Until D60 a node over PQNoise was passed a second record, `TRUST_KEYS = { fp, id, peers, pins }`, beside its configuration, and `trust_pq_boot` checked it. The record no longer exists. Its fields are fields of `TRUST_CFG` (§7.2):

| Field of the old record | Where it is now | Checked by | Reported as |
|---|---|---|---|
| `fp` | `cfg.identity.fp` | `bees_check_trust@check` | `trust.identity.fp` |
| `id` | `cfg.identity.id` | `bees_check_trust@check` | `trust.identity.id` |
| `peers` (one key per whitelist entry) | `key` of each entry of `cfg.peers` | `bees_check_trust@check` | `trust.peers.N.key` |
| `pins` (one key per pinned server) | `key` of each entry of `cfg.pins` | `bees_check_trust@check` | `trust.pins.N.key` |

A key now stands beside its fingerprint in one entry, so the two refusals for a count of keys that differs from the count of entries cannot arise and do not exist. The node's own public key is not passed: PQC_encrypt gives it by the handle.

`trust_start` adds the check of fingerprints against keys (§5.5).

### 7.5 The derived TRUST values

```silica
TRUST_VALUES =
{ call_timeout_ms: uint64, connect_timeout_ms: uint64, dial_text: string, first_frame_timeout_ms: uint64, frame_size_max: int64, handshake_timeout_ms: uint64, listen_spec: string, listens: boolean, mux: boolean, peers: List[{ fp: string, name: atom, spec: { all: string, perms: List[{ a: int64, f: string, m: string }, mem(normal)] } }, mem(normal)], servers: List[{ addr: string, fp: string, mgr: atom, name: atom }, mem(normal)], session: { drain_ms: uint64, idle_ns: uint64, idle_tick_ms: uint64, max_age_ms: uint64, max_calls: int64, max_inflight: int64, single: boolean, slots_max: int64 }, summary: string, summary_end: string, suspicion_limit: int64, token_bytes: int64, token_ttl_ns: int64 }
```

Since roadmap D60 it has no `tls_client_spec` and no `tls_server_spec`, and a peer has no `classical`. A peer's `name` here is the registered name of its actor (an atom of `names.peers`), not the label of the record. The keys are not in it: the holder of the keys (`bees_trust_pq_keys`) keeps them.

`bees_trust_values@derive(cfg, names, mux)` computes it. An application does not build it. Facts an application may rely on:

| Value | Rule |
|---|---|
| `listens` | True when the whitelist is not empty |
| `listen_spec` | `"listen:PORT"` (127.0.0.1, localhost) or `"listen:any:PORT"` (0.0.0.0) |
| `session.single` | True when the node does not multiplex, or its limits are 1 and 1 |
| `session.idle_tick_ms` | `max(10, idle_ms / 10)` |
| `session.drain` | The smaller of `drain_ms` and `idle_ms` |

### 7.6 The TEMPUS records

Source: `tools/bees_tempus_gen.py` (the `TYPES` table), `src/tempus/bees_tempus_node.silica.in` (`boot_why`), `src/tempus/bees_tempus_bridge.silica` (`lim_why`). Options of a `tempus` section of `bees.config`: the header of `tools/bees_tempus_conf.py`, which is the reader of that section. `tempus-design.md` section 11 lists the options too, but its rows for the identity and the whitelist still describe `tempus/1` (§12.3).

These are the records of `tempus/2` (roadmap D60, 2026-12-22). What changed from `tempus/1`: the identity has a handle and no seed; the public key is 1568 bytes; the node's network record has the sentinels' keys where it had a TLS credential text; the producer key is 2592 bytes; the connection record has no signer and no edge workers.

#### 7.6.1 `TEMPUS_ID`

```silica
TEMPUS_ID = { id: string, pub: string, hid: int64, addr: string, token: string, typ: int64 }
```

| Field | Meaning | Allowed |
|---|---|---|
| `id` | The peer id: the SHA-512 of `pub` | exactly 64 bytes |
| `pub` | The node's ML-KEM-1024 public key | exactly 1568 bytes |
| `hid` | The handle of the node's identity in PQC_encrypt's key store. `seed`, the private seed of `tempus/1`, is gone: no secret is in any record | 1 or more |
| `addr` | The address other nodes dial | not checked at boot beyond the frame bounds (§8.4) |
| `token` | The producer's token | It must read; its `typ` must be the node's; its `sub` must be `pub` |
| `typ` | 1 edge, 2 bridge, 3 sentinel | 1 to 3 |

`tempus_node_boot` does not hash and does not ask the key store. `tempus_node_start` checks that `pub` is the key of the identity `hid` names and that `id` is the SHA-512 of `pub` (§6.3). A peer checks the second on every connection too (§6.1).

#### 7.6.2 `TEMPUS_NET`

```silica
TEMPUS_NET = { listen: string, skeys: string, sents: string, wl: string, kid: string, ppub: string, ms: uint64, mst: string, max: int64, skew: int64, j0: uint64, j1: uint64, back: int64, blim: int64, fail: int64, every: uint64, depth: int64 }
```

| Field | Meaning | `bees.config` option | Allowed |
|---|---|---|---|
| `listen` | The carrier's listen text | `listen_address`, `port` | `listen:PORT` or `listen:any:PORT`, port 1 to 65535 |
| `sents` | The sentinels' addresses, `"a.b.c.d:port,..."`; `""` for none | `sentinels`, a list of `{Host, Port, KeyName}` | `""`, or 1 to 16 addresses |
| `skeys` | The sentinels' public keys, 1568 bytes each, one after another, in the order of `sents`. It took the place of `spec`, the TLS credential text of `tempus/1` | `sentinels`: `KeyName` names a public key file of `whitelist_key_dir` | exactly 1568 bytes for each address of `sents` |
| `wl` | The tempus whitelist: peer ids as hex | `whitelist_key_dir` (a directory of public key files; every file whose name ends in `.pub` is one entry, in the order of the names), `whitelist_file` | a multiple of 128 hex characters |
| `kid`, `ppub` | The current producer key | `producer_key`, `{Kid, KeyFile}`: the file holds the ML-DSA-87 public key as 5184 hex digits | `kid` 1 to 64 bytes; `ppub` 2592 bytes |
| `ms`, `mst` | `shuffle_timeout_ms` as a number and as text | `shuffle_timeout_ms` | 100 to 60000; `mst` the same number |
| `max` | Accepted connections at once | `inflight_max` | 1 to 64 |
| `skew` | Clock skew, in seconds | `clock_skew_ms` | 0 to 300 |
| `j0`, `j1` | The join's initial and maximum retry delay, ms | `join_retry_initial_ms`, `join_retry_max_ms` | 100 to 3600000 each; `j0` at most `j1` |
| `back` | What a clock reading earlier than the node's time does: 1 follow, 2 hold, 3 stop | `clock_back` | 1 to 3 |
| `blim` | Under stop, the greatest step back in seconds still followed | `clock_back_limit_s` | 0 to 86400; read only when `back` is 3 |
| `fail` | What a reading that fails after a good one does: 1 continue, 2 pause | `clock_fail` | 1 or 2 |
| `every` | How often the system clock is read, ms | `clock_read_ms` | 100 to 60000 |
| `depth` | The nesting limit of a whole `call`, `cast` or `result` frame | `term_depth_max` | 1 to 128. A program whose configuration has no such key passes 6 |

None of these has a default.

The identity's options in a `tempus` section are `identity_handle` (1 or more) and `identity_public_key` (the file that holds the node's public key, as the provisioning run printed it). `tools/bees_tempus_conf.py` refuses three options by name, each with what took its place: `identity_keyfile`, `identity_certfile` and `whitelist_cert_dir`.

#### 7.6.3 `TEMPUS_SIZES` and `TEMPUS_DRIVE`

```silica
TEMPUS_SIZES = { k1: int64, c1: int64, t1: uint64, k2: int64, c2: int64, t2: uint64, k3: int64, c3: int64, t3: uint64 }
TEMPUS_DRIVE = { driven: boolean, ext: actor_ref, draws: string }
```

`TEMPUS_SIZES` holds, for the edge store (1), the bridge store (2) and the sentinel store (3): `k` the capacity (1 to 256), `c` the shuffle length (1 to 64, at most the capacity), `t` the tick in ms (100 to 3600000).

`TEMPUS_DRIVE`: a production application passes `{ driven: false, ext: its own actor, draws: "" }`. `ext` and `draws` are then never read. `driven` true is test use only (§6.3).

#### 7.6.4 `TEMPUS_LIMITS` and `TEMPUS_CONN_CFG`

```silica
TEMPUS_LIMITS = { slim: int64, size: int64, rate: int64, ivl: int64, pin: int64, tin: int64, cms: uint64 }
TEMPUS_CONN_CFG = { node: actor_ref, mine: string, mtok: string, kid: string, ppub: string, wl: string, now: int64, skew: int64, count: int64, ms: uint64, ext: boolean }
```

`TEMPUS_LIMITS` is what the application of a bridge, or of a tempus node that serves calls, passes. No field has a default.

| Field | Meaning | Allowed | Refusal text |
|---|---|---|---|
| `slim` | The score limit | 0 or more | `score_limit is below 0` |
| `size` | The per-peer table's size | 1 to 4096 | `table_size is not 1 to 4096` |
| `rate` | Requests per peer per interval | 1 to 1000000 | `rate is not 1 to 1000000` |
| `ivl` | The interval, ms | 1 to 3600000 | `rate_interval_ms is not 1 to 3600000` |
| `pin` | Requests in flight per peer | 1 to 64 | `inflight_per_peer is not 1 to 64` |
| `tin` | Requests in flight in total | 1 to 64 | `inflight_total is not 1 to 64` |
| `cms` | The call timeout, ms | 1 to 3600000 | `call_timeout_ms is not 1 to 3600000` |

`TEMPUS_CONN_CFG` is the record of a connection actor; only a program that speaks `tempus/2` itself builds one. Its fields: `node` the actor that is told the outcome; `mine` this node's advert frame body; `mtok` its token (the payload of the handshake's first message on a dial); `kid` and `ppub` the current producer key; `wl` the tempus whitelist; `now` the node's clock in seconds, for token checks; `skew` in seconds; `count` the most entries a frame may hold; `ms` the bound of the connection; `ext` whether a frame of no kind may go on to the node (true only on an externally driven node). The fields `sig` (the signer actor), `edge` and `rnd` (two workers of BEES's own C) of `tempus/1` are gone. The head of `src/tempus/dangerous_bees_tempus_conn.silica` still describes the `tempus/1` connection in places (§12.3); the record's type in `tools/bees_tempus_gen.py` (`CFG`) is the reference.

#### 7.6.5 The refusals of `tempus_node_boot`

Printed after `tempus: boot refused: `. Checked in this order; the first problem wins.

| Text |
|---|
| `an externally driven node on a listen address that is not loopback` |
| `the node's type is not edge, bridge or sentinel` |
| `the identity is not a 64-byte peer id, a 1568-byte public key and the handle (1 or more) of the identity in PQC_encrypt's key store` |
| `the node's token does not read: WHY` |
| `the node's token is for another peer type than the node's` |
| `the node's token names another key` |
| `the producer key is not a kid of 1 to 64 bytes and a 2592-byte key` |
| `inflight_max is not 1 to 64` |
| `shuffle_timeout_ms is not 100 to 60000` |
| `shuffle_timeout_ms as text is not the same number` |
| `join_retry_initial_ms or join_retry_max_ms is not 100 to 3600000` |
| `the join's initial delay is above its maximum` |
| `clock_skew is not 0 to 300 seconds (clock_skew_ms 0 to 300000)` |
| `the tempus whitelist is not 128 hex characters per peer id` |
| `tempus_edge: capacity is not 1 to 256` (and the same for `tempus_bridge`, `tempus_sentinel`) |
| `tempus_edge: shuffle_length is not 1 to 64 and at most the capacity` (and the same for the other two) |
| `tempus_edge: tick_ms is not 100 to 3600000` (and the same for the other two). The three store rows are checked store by store: all three of `tempus_edge`, then `tempus_bridge`, then `tempus_sentinel` |
| `clock_back is not follow (1), hold (2) or stop (3)` |
| `clock_back_limit_s is not 0 to 86400` |
| `clock_fail is not continue (1) or pause (2)` |
| `clock_read_ms is not 100 to 60000` |
| `term_depth_max is not 1 to 128` |
| `the listen text is not listen:PORT or listen:any:PORT with a port of 1 to 65535` |
| `the sentinels' keys are not one 1568-byte public key for each sentinel` |
| `the sentinels are not 1 to 16 addresses a.b.c.d:port` |

`tempus_node_start` then asks PQC_encrypt's key store about the identity and may refuse with one of these (same prefix):

| Text |
|---|
| `the public key given is not the key of the identity that PQC_encrypt's key store holds under the handle given` |
| `PQC_encrypt's key store holds no identity under the handle given` |
| `PQC_encrypt's key store could not give its records back, so the identity cannot be had in this run; no new identity is to be made in its place` |
| `the peer id given is not the SHA-512 of the public key given` |

### 7.7 The `bees.config` file

**Status: Built as a build-time stand-in.** The design is a reader that runs at boot. Silica cannot yet read a file at boot, so the one reader, `tools/bees_conf.py`, runs when the program is built. A changed `bees.config` needs a rebuild. Boot-time reading is listed before a first release.

- `bees.config` is Erlang term text. It chooses the mode (`{mode, beam}`, `{mode, trust}`, `{mode, tempus}`, `{mode, tempus-trust}`; the default is `trust`) and carries the options of the chosen mode in sections `node`, `beam`, `trust`, `tempus`.
- Every option, with its type, default, bounds and source, is in `development-plan/bees-config-file.md` section 5 (`node`, `beam`, `trust`) and `development-plan/tempus-design.md` section 11 (`tempus`). `tools/bees_conf.py defaults` prints the defaults table.
- A violation is one line: `bees.config:LINE: PATH: MESSAGE`.
- The reader is not part of BEES's run-time API. It was the trials' application side: `bees_config_trust.py` writes what it read into the unit `bees_trust_conf` (`cfg()`, `names()`, `mux()`), for a role to pass to `trust_boot` and `trust_start`. The tool is kept and tested (`tools/test_bees_config_trust.py`), and `trials/k1_config_checks` runs the checks of the records (§7.1, §7.2), with the new fields `trust.identity.fp`, `trust.identity.id`, `trust.peers.N.key` and `trust.pins.N.key` among its cases. The trials of nodes (`n6_trust_pq`, `n7_trust_mux_pq`, `examples/trust_mesh`, and the TEMPUS trials) do not build with that unit: an identity is new in every run, so each program is told its identity and its peers' keys as arguments and its role builds the record (§5.5, §6.2).
- Since roadmap D60 the `trust` section names the node's identity (`identity_handle`, `identity_fingerprint`) and a directory of public key files (`whitelist_key_dir`), and the `tempus` section names `identity_handle`, `identity_public_key`, `whitelist_key_dir`, sentinels as `{Host, Port, KeyName}` and `producer_key` as `{Kid, KeyFile}`. The options of TLS and of certificates are refused by name (§7.2.2, §7.6.2). A packed TRUST store (`tools/bees_pack.py`) holds the record `identity { fp, id }` where it held the TLS files, and holds no secret.
- **Designed, not built as the default path:** an application reads its configuration through Silica's `(:store)` carrier, packed at deploy time as ETF (`tools/bees_pack.py`, decision D46). An example application that does so exists: `examples/store_node`, `examples/config_reader` (evidence `trials/d1_store_layout`, `d2_store_config`, `d3_store_node`).

---

## 8. Wire formats and protocols

This section summarises. The byte-level references are named in each part.

### 8.1 BEAM mode

**Status: Built.** Reference: [wire-v1.md](wire-v1.md), and `inter-nodal-modes.md` section 4.

`wire-v1.md` specifies the profile as the first milestones built it: the Erlang distribution handshake (version 6) without the cookie digest, 4-byte framing, net ticks, the one control message `REG_SEND`, and typed ETF payloads. It is complete enough to write a second implementation of that profile, and it labels every rule with its evidence (`[oracle]`, `[test]`, `[code]`, `[argued]`).

BEAM mode as built today adds, beyond that file: Erlang's cookie digest (MD5 over the cookie and a 32-bit random challenge), EPMD registration and lookup (`ALIVE2`, `PORT_PLEASE2`), the control messages of a stock node that the trials exercise (`SEND` to a handed-out pid, `LINK`, the `net_kernel` `is_auth` answer), OTP's gen call and cast tuples (§4.7), several links per node, redial, and TLS 1.3 compatible with `inet_tls_dist`. These additions have no byte-level document in `contract/`; their sources are `src/inter_nodal/dangerous_beam_net.silica`, `beam_dist.silica` and `development-plan/spikes/`.

| Layer | Summary |
|---|---|
| Framing | Handshake messages: a 2-byte length. After the handshake: a 4-byte big-endian length. A zero-length frame is a net tick |
| Payload | ETF, typed by the target's registered name. The typed subset is `wire-v1.md` section 5.3 and the header of `tools/bees_wire_gen.py` |
| Decode limits | `max_bytes` and `max_length` are always the literal ceiling 4294967295 (D47). The configured `frame_size_max` is enforced at run time on every frame, before decode. `max_depth` is the declared type's own nesting plus one |
| Rejections | The language's sixteen rejection atoms, codes 1 to 16 in this order: `bad_version`, `truncated`, `trailing_bytes`, `bad_tag`, `too_large`, `too_deep`, `too_long`, `out_of_range`, `bad_utf8`, `unknown_atom`, `bad_variant`, `missing_field`, `duplicate_field`, `unknown_field`, `foreign_actor`, `unsupported` (`wire-v1.md` section 6) |
| Dynamic terms | A message of type `term` is decoded into tokens. At most 65,536 tokens per term (compiled in). A map or set has at most 1024 entries |

### 8.2 TRUST: `trust/1`

**Status: Built.** Source: `src/trust/bees_trust_frame.silica`, `src/trust/bees_trust_mux_frame.silica`. Evidence: `trials/n3_trust_frames`. Design: `inter-nodal-modes.md` section 3.6. TRUST's wire is SEMP's. It is not the Erlang distribution protocol.

Two names with a number are in use and mean different things. `trust/1` names these frames, whose `ver` is 1; roadmap D60 did not change them. `trust/2` is the prologue of the PQNoise session that carries them (§8.3). The ALPN name `trust/1` of the TLS link is gone with that link.

#### 8.2.1 The frame

A frame is a 4-byte big-endian length followed by one ETF term: the version byte 131 and a map.

Rules of the structural check, made before anything is decoded (`bees_trust_frame@check`):

1. The first byte is 131. The top term is a map.
2. At most 16 keys. Every key is an atom. No key twice.
3. Every value is a term of the subset TRUST carries: integers, floats, atoms, binaries, lists, tuples, maps. Pids, references, ports, funs, bit binaries and compressed terms are refused (`unsupported`).
4. Nesting is at most `term_depth_max`.
5. Every atom is one the program holds (`unknown_atom`).
6. The `args` value is at most `args_len_max` bytes (`too_large`). It is refused before any value is decoded.
7. No trailing bytes.
8. The frame's length is at most `frame_size_max`. An oversize length is refused as soon as it is read, before a byte of the body is stored.

Unknown top-level keys are ignored. The keys `t` and `ver` (the integer 1) are required. An unknown `t` is a protocol error.

Frames BEES writes have their keys in name order, so their bytes are canonical.

#### 8.2.2 The frames

| `t` | Direction | Keys | Notes |
|---|---|---|---|
| `hello` | client to server | `t`, `ver`; with sessions also `opts` | A client with no token sends it at once |
| `token_present` | client to server | `t`, `ver`, `token`; with sessions also `opts` | The fast path |
| `token_issue` | server to client | `t`, `ver`, `token` | The reply to `hello` |
| `call` | client to server | `t`, `ver`, `req_id`, `m`, `f`, `a`, `args`, `opts` | `req_id`: at most 16 bytes, unique among this client's requests in flight on the connection. `m`, `f` atoms. `a` the arity. `args` a list. `opts` may carry `deadline_ms` |
| `cast` | client to server | as `call` | Never answered |
| `result` | server to client | `t`, `ver`, `req_id`, `value` | Successful calls only. In a session, results may arrive out of order |
| `ok` | server to client | `t`, `ver` | Sessions only: the server's acknowledgement of a session offer |
| `goaway` | server to client | `t`, `ver`, `reason`, `drain_ms` | Sessions only. `reason` is `limit_reached`, `shutdown`, `deny` or `protocol` |

There is no error frame. A refusal is a close.

#### 8.2.3 One request per connection

1. The link is established: a PQNoise pqKK session (§8.3). The link hands TRUST's connection actor the peer's fingerprint, 64 bytes, before any frame. On a server that happens only when the client's first sealed message has opened (§8.3.4).
2. The server checks the whitelist and the quarantine.
3. The client sends `token_present` (it has a token cached for this server) or `hello`. The client may send the request right behind it.
4. To `hello` the server answers `token_issue`. A valid `token_present` gets no answer.
5. The client sends `call` or `cast`.
6. For a `call` the server sends `result`. Then the connection closes.

Server-side time bounds: the handshake (`client_handshake_timeout`), the first frame and the request frame (`first_frame_timeout_ms` each), the call (`call_timeout_ms`).

Tokens: `token_bytes` random bytes (48 by default), one per peer fingerprint, with an expiry (`token_ttl_sec`). Kept in memory only, so a restart invalidates every token. Compared in constant time. Revoked on quarantine. The client caches one token per pinned server. The whitelist and suspicion checks run on every connection whether or not a token is presented; the token saves the `token_issue` frame.

#### 8.2.4 Sessions

| Step | Frame |
|---|---|
| The client offers a session | `hello` or `token_present` with `opts => #{goaway => 1}`: "this client reads `goaway` and `ok`". A server without the session code ignores the key |
| The server accepts | `#{t => ok, ver => 1}`. The connection is a session from then on |
| Requests | `call` and `cast` frames, up to `max_inflight` in work. A session `req_id` BEES makes is 14 bytes |
| The server ends the session | `#{drain_ms => D, reason => R, t => goaway, ver => 1}`, then it drains for at most `min(drain_ms, idle_ms)` and closes |

A session ends with `goaway` when it has served `max_calls` requests, lived `max_age_ms`, or been idle for `idle_ms` (`limit_reached`; for the idle case see `c_tick` in `src/trust/dangerous_bees_trust_mux.silica.in`), at shutdown (`shutdown`), on a refused request (`deny`), or on a protocol violation (`protocol`). It ends without `goaway` when the client closes. A client's close cancels everything in work on the session, with no suspicion. A duplicate `req_id` in flight is refused.

### 8.3 The PQNoise session link

**Status: Built** (§5.5, §6.2). Source: the header of `src/trust/bees_pq_link.silica.in`. Design: `semp-pqnoise.md` sections 14.5 to 14.12. Cryptography: `cryptography.md` section 2.3.

One link module serves both modes of SEMP. It sits between a mode's connection actors and the `(:tcp)` carrier. Upward it speaks the carrier contract (§4.1). It calls no C; its engine is PQC_encrypt's `:pqc_session`, reached by message. TRUST starts it in the pqKK form, and `trust/1` frames are carried unchanged inside it. TEMPUS starts it in the pqIK form (`ik: true`), and `tempus/2` frames are carried inside it. §8.3.1 to §8.3.5 describe the pqKK form; §8.3.6 says what differs in the pqIK form. Until roadmap D60 a TLS link sat in the same place in both modes.

#### 8.3.1 Link frames

Every link frame is a 2-byte big-endian length and that many bytes.

| Frame | From | Holds |
|---|---|---|
| 1 | initiator | The initiator's fingerprint in the clear (the SHA-512 of its public key, 64 bytes), then pqKK message 1 (3,152 bytes with an empty payload) |
| 2 | responder | pqKK message 2 (3,168 bytes) |
| 3 and on | both | One sealed transport message each: at most 65,535 bytes, which is 65,519 bytes of plaintext and the tag |

- Protocol name `Noise_pqKK_MLKEM1024_AESGCM_SHA512`. Prologue `trust/2` on both sides.
- Both handshake payloads are empty.
- pqKK carries no identity, so the fingerprint goes first. The responder looks it up in its whitelist before any KEM work.
- What TRUST hands down is cut into plaintexts of at most 65,519 bytes, each sealed on its own. What is opened goes upward as it comes. TRUST's own framing joins it, and the frame cap is checked on the joined frame.
- A message opens only in the order it was sealed.

#### 8.3.2 Actors

| Actor | Count | Role |
|---|---|---|
| The link (`bees_pq_link@plink`) | one per connection | The reference TRUST's actors hold, and the owner of the carrier |
| The helper | one per connection | Takes PQC_encrypt's answers for its link and passes each on. It is not registered: every request of its link carries the helper's reference in `reply`, with `reply_to: :none`, and PQC_encrypt casts the answer to that reference. It outlives its link until every forget it asked for has been answered, and then tells the keeper it has gone |
| The keeper (`bees_pq_link@keeper`) | one per node and mode | Starts each connection's helper and counts the helpers that live. Refuses a connection beyond its size: 16 for a TRUST node, 80 for a TEMPUS node (`tempus_keeper_size()`). A bridge has one of each |
| The listener (`dangerous_bees_pq_net@pqn`) | one per listening address | Owns the listening carrier and starts a responder link for each accepted connection. Started with `ik: true` it is the listener of a TEMPUS node: every accepted connection gets a pqIK responder, and there is no key holder to ask |
| The key holder | one per TRUST node, registered as `bees_trust_pq_keys` | Answers a responder's link with the key listed under a fingerprint, and a dialing link with the pinned server's key. TEMPUS has none |

#### 8.3.3 Roles and phases

Roles: 0 the initiator, 2 the responder.

| Phase | Meaning |
|---|---|
| 0 | new |
| 1 | asked for a slot (the keeper starts the helper) |
| 2 | carrier opening |
| 3 | start asked (initiator) |
| 4 | waiting for frame 2 (initiator) |
| 5 | finish asked (initiator) |
| 6 | waiting for frame 1 (responder) |
| 7 | accept asked (responder) |
| 8 | answer asked (responder) |
| 9 | the session is there. A responder's owner is told only when the initiator is authenticated |
| 10 | ending |

#### 8.3.4 When the peer is known

| Side | The owner hears `(:link_up, _)` |
|---|---|
| Initiator | When the handshake finishes |
| Responder | Only when the initiator's first sealed transport message has opened. The responder reads that message without being asked. Its first bytes upward are then the initiator's fingerprint, and the plaintext follows |

Reason: anyone who knows a node's public key can write a message 1 that is accepted under another node's fingerprint. Only the holder of that node's key can seal a transport message. So a responder's owner is never told of a peer that is not authenticated.

#### 8.3.5 Flow control, time bound and ending

- The carrier grants 8 send credits. The link never has more than 8 writes in the carrier's mailbox. What waits goes out as one write when a credit comes back.
- The link gives PQC_encrypt's engine one piece of a frame at a time (`tx_next`). A frame the owner hands down is cut into pieces of at most 65,519 bytes; the next piece is asked to be sealed only when the answer to the one before has come. So a link that ends asks for nothing more, and the node's one engine serves its other connections between two pieces of a long frame.
- The link asks the carrier for bytes only when it can use them. What waits unread is bounded by one sealed message and one delivery. A peer that sends faster than the owner reads is held back by TCP.
- The owner is granted 8 send credits when the link is up, and asks for plaintext with `(:credit, n)`.
- The handshake is bounded by `client_handshake_timeout`. The timer starts when the carrier is opened (responder) or is up (initiator). For a responder the bound includes the wait for the initiator's first sealed message. A link not up when it fires is closed (`pq_handshake_timeout`).
- A handshake request answered `:pqc_key_store_not_ready` is asked again, inside the time bound.
- On every path a link ends the same way: the owner is told `(:link_down, why)` once; the helper is told, with the session handle to forget; the carrier is closed. The session's keys are forgotten on every path.
- A close asked by the owner is orderly: the link ends only when every sealed message has gone to the carrier and the carrier has written it.

#### 8.3.6 The pqIK form (TEMPUS)

A link started with `ik: true` speaks `Noise_pqIK_MLKEM1024_AESGCM_SHA512` with the prologue `tempus/2`. What differs from the pqKK form, and nothing else:

| | pqKK (TRUST) | pqIK (TEMPUS) |
|---|---|---|
| What each side knows before the dial | Each side has the other's public key | The dialer has the listener's public key. The listener learns the dialer's key in the handshake |
| Frame 1 | The initiator's fingerprint in the clear, then message 1 | Message 1 alone. The initiator's public key travels inside it, encrypted to the responder's key |
| Before the key work | The responder looks the fingerprint up in its whitelist and closes an unlisted one (`pq_unknown_peer`) | No lookup is possible. The keeper's count of connections and the handshake's time bound limit the work |
| Payload of message 1 | Empty | The initiator's producer token. The responder's link does not pass it on |
| What the link gives its owner first | The peer's fingerprint, 64 bytes | The peer's public key, 1568 bytes, in both roles: for a responder the key message 1 carried, once the initiator's first sealed message has opened; for an initiator the key it dialed, when the handshake has finished |
| Audit lines | Begin `[trust audit]` (§9.3) | Begin `[tempus audit]` (§9.5) |

The rule of §8.3.4 holds in both forms: a responder's owner is told nothing before the initiator's first sealed message has opened.

### 8.4 TEMPUS: `tempus/2`

**Status: Built.** Source: `src/tempus/bees_tempus_frame.silica`, `src/tempus/dangerous_bees_tempus_conn.silica`, `src/tempus/bees_tempus_admit.silica`, `src/tempus/bees_tempus_pq.silica`. Evidence: `trials/t2_tempus_frames`, `trials/t4_tempus_admission`, `trials/t5_tempus_link`. Design: `tempus-design.md` sections 4, 5 and 8, and `semp-pqnoise.md` section 14.12, which has the table of `tempus/1` against `tempus/2`. This section keeps its number; its subject until roadmap D60 (2026-12-22) was `tempus/1`, which ran over mutual TLS 1.3 with the ALPN name `tempus/1` and is gone from the sources.

The channel is a PQNoise pqIK session (§8.3.6): `Noise_pqIK_MLKEM1024_AESGCM_SHA512`, prologue `tempus/2`. Inside it, frames of a 4-byte big-endian length and one ETF map, key `t` naming the message. No message has more than four keys, and no nested map more than four. Unknown or missing keys are refused. Maps are written with keys in name order.

| Message | ETF form | Direction |
|---|---|---|
| advert | `#{t => advert, ver => 2, d => D}` | the dialer's first sealed message; then the listener's |
| descriptor `D` | `#{id => <<64 bytes>>, pub => <<1568 bytes>>, addr => <<"host:port">>, token => <<bytes>>}` | inside others |
| rotated | `#{t => key_rotated, kid => <<bytes>>}` | verifier to peer, then close |
| shuffle | `#{t => shuffle, store => Typ, entries => [E]}` | initiator to partner |
| shuffle reply | `#{t => shuffle_reply, store => Typ, entries => [E]}` | partner to initiator, then close |
| entry `E` | `#{age => 0..65535, d => D}` | inside shuffle frames |
| sample | `#{t => sample, store => Typ, n => 1..shuffle_length}` | any admitted peer |
| sample reply | `#{t => sample_reply, store => Typ, entries => [E]}` | then close |
| call, cast, result | TRUST's frames, unchanged (§8.2.2) | a tempus node to a bridge, or to a tempus node |
| done | `#{t => done}` | the answer to the test unit's frames |

`Typ` is `tempus_edge`, `tempus_bridge` or `tempus_sentinel`.

Frame kinds, as `bees_tempus_frame@kind` numbers them: 1 advert, 4 key_rotated, 5 shuffle, 6 shuffle_reply, 7 sample, 8 sample_reply, 11 done, 12 call, 13 cast, 14 result, 0 refused. Kinds 2 and 3 are unused: they were `pop_challenge` and `pop_response` of `tempus/1`, and those frames and their atoms do not exist.

Order on a connection:

1. The pqIK handshake. Message 1 carries the dialer's token as its payload.
2. The dialer sends its advert as its first sealed message. The listener's link tells the listener's connection actor of the connection only when that message has opened.
3. The listener sends its advert.
4. Each side checks the other's advert (below).
5. The dialer sends its one request and reads the one reply. The listener reads the one request and sends the reply. Then close.

Any violation closes without a reply, with one audit line locally. The one exception is `key_rotated`, which is sent before the close. A `key_rotated` frame from the peer is read where the peer's next frame is due: the reply for a dialer, the request for a listener.

What each side checks of the peer's advert:

| Check | Refused as (§9.5) |
|---|---|
| The frame is an advert, its `ver` is 2, and the descriptor's bounds hold | `protocol_error` |
| The channel binding: the advert's `pub` is the key of the handshake. For a listener that is the key message 1 carried; for a dialer the key it dialed | `binding_refused` |
| The token rules that need no key: it reads, it is in its time window, `sub` is the advert's `pub`, `kid` is the current one (another `kid` is answered with `key_rotated`) | `admission_refused`, `key_rotated` |
| The tempus whitelist: a peer whose token says `tempus_bridge` or `tempus_sentinel` must have a peer id of the whitelist, and a whitelisted peer id must come with such a token | `whitelist_reject` |
| `id` is the SHA-512 of `pub` (asked of `:pqc_hasher`) | `admission_refused` |
| The producer's signature verifies: ML-DSA-87 with the context string `tempus/2 token`, over the token's payload exactly as received (asked of `:pqc_signer`, `:pqc_mldsa_verify`) | `admission_refused` |

There is no proof of possession. In `tempus/1` each side signed a nonce with its Ed25519 key. In `tempus/2` the handshake proves the key: only the holder of a public key's secret completes a pqIK session under it, and the channel binding ties the advert to that key.

Every entry of a received `shuffle`, `shuffle_reply` or `sample_reply` is verified without contact before the node sees the frame: the token rules with the store's type, the identity hash, the producer's signature. One entry that does not verify refuses the whole frame (`entry_refused`).

Bounds:

| Value | Bound |
|---|---|
| `id` | exactly 64 bytes |
| `pub`, and a token's `sub` | exactly 1568 bytes (an ML-KEM-1024 public key) |
| a token's signature | exactly 4627 bytes (ML-DSA-87) |
| `token` | 4628 to 6675 bytes (a payload of at most 2048 bytes) |
| the producer's public key | exactly 2592 bytes (ML-DSA-87). It is configuration, not on the wire |
| `kid` | 1 to 64 bytes |
| `addr` | 3 to 261 bytes |
| `age` | 0 to 65535 |
| entries in one frame | the configured shuffle length; ceiling 64 |
| frame | ceiling 1048576 bytes. A frame of 64 descriptors is about 560 KB |
| nesting of a `tempus/2` frame | at most 6, a literal |
| nesting of a `call`, `cast` or `result` frame | the configured `term_depth_max`; ceiling 128 |
| view | the configured capacity; ceiling 256 per store |
| accepted connections at once | the configured `inflight_max`; ceiling 64 |
| PQNoise connections a node holds at once, accepted and dialed | 80 (`tempus_keeper_size()`) |
| per-peer score table (a node that serves calls) | the application's table size; ceiling 4096 |

**Designed, not built:** an early filter on the token that message 1 carries (the listener's link drops that payload today), and a cache of verified tokens (`semp-pqnoise.md` sections 12.5 and 13).

---

## 9. Audit and log lines

Every line here is written with one `println` to standard output, unless standard error is named. A line an operator or a test may rely on is listed with its fields. Lines never contain arguments, tokens, cookies or keys' private parts.

Words in capitals are fields. `N` is a decimal number.

### 9.1 BEAM mode: `[bees]` and `[bees audit]`

**Status: Built.** Evidence: the recorded outputs of `trials/n2_*`, `n2t_*`, `n1_addr`, `m3_dist`.

Boot lines:

| Line | When |
|---|---|
| `[bees] configuration refused: FIELD: TEXT` | `beam_boot` refused the record |
| `[bees] BEAM mode: Erlang cookie authentication, no encryption (transport tcp, ADDRESS); a downgrade from TRUST` | The banner of a `tcp` node |
| `[bees] BEAM mode: Erlang cookie authentication inside TLS 1.3 (transport tls, verify_peer against cacertfile, ADDRESS); key exchange X25519MLKEM768 or classical X25519; certificates Ed25519, ECDSA P-256 or RSA (PSS, 2048 bits or more); a downgrade from TRUST` | The banner of a `tls` node |
| `[bees] TEST ONLY: no authentication, no encryption on this transport (ADDRESS)` | The banner of an auth-none node |
| `[bees] mode=beam node=NAME transport=tcp auth=cookie creation=N epmd=none epmd_port=N net_tick io_ms=N tick_ms=N link=PEER role=ROLE[ via epmd] frame_size_max=N` | The summary, one link. With `transport=tls` it has `tls_verify=verify_peer` after the transport |
| `[bees] mode=beam ... links=N PEER:ROLE[:epmd],... frame_size_max=N` | The summary, several links |

Resolver lines: §3.6.

Audit lines have the form `[bees audit] KIND WHO N`. The kinds the recorded outputs show:

| Line | Meaning |
|---|---|
| `[bees audit] handshake complete with PEER N` | The distribution handshake finished |
| `[bees audit] cookie digest accepted from PEER N` | The peer's digest was right |
| `[bees audit] challenge reply refused (bad cookie), link closed PEER N` | The peer's digest was wrong |
| `[bees audit] frame before handshake dropped, link closed REASON N` | A frame arrived before the handshake |
| `[bees audit] frame dropped, not a name this node serves NAME N` | A `REG_SEND` to a name with no `local` line |
| `[bees audit] frames delivered - N`, `frames dropped - N`, `control messages counted - N`, `net ticks seen (N yes, N no) - N` | Counters, written when a link ends |
| `[bees audit] link down, proxies ended; reason REASON N` | A link ended. `REASON` is `closed`, `fault` or `timeout` |
| `[bees audit] link lost; redial scheduled, delay in ms ...`, `redial attempt ...` | Redial. The exact field layout is not established here |
| `[bees audit] epmd: registered (the node keeps its own creation) NAME N` | `ALIVE2` succeeded |
| `[bees audit] epmd: found, dialing NAME N` | `PORT_PLEASE2` succeeded |
| `[bees audit] net_kernel is_auth answered yes to PEER N` | A stock node asked |
| `[bees audit] LINK to a handed-out pid accepted, counted (exits wait for the exit hub) PEER N` | A `LINK` to a pid of a `.beam` `pid` line |
| `[bees audit] gen call taken, for NAME N`, `gen call answered, for NAME N`, `gen reply delivered, for NAME N` | The gen_server support |
| `[bees audit] tls: established TLSv1.3 GROUP SUITE, both certificates verified, as server N` (or `as client`) | The BEAM TLS link is up |
| `[bees audit] tls: tls_handshake_failed the TLS 1.3 handshake failed (not TLS, an alert, or a version, group, suite or signature outside the BEAM profile), as server N` | The handshake failed |
| `[bees audit] tls: tls_verify_failed the peer certificate does not verify against cacertfile (another CA, expired, invalid, or not the dialed host's name), as ROLE N` | Verification failed |

This list holds what the read outputs show. It is not proved complete; `src/inter_nodal/dangerous_beam_net.silica` and `dangerous_beam_tls.silica` are the reference.

### 9.2 TRUST boot lines: `[trust]`

**Status: Built.** Evidence: `trials/n6_trust_pq`, `trials/n7_trust_mux_pq`, `examples/trust_mesh`.

| Line | Written by | When |
|---|---|---|
| `[trust] boot refused: FIELD: TEXT` | `trust_boot`, `trust_start` | A value is refused, or, in `trust_start`, a key (§5.5) |
| `[trust] no actor was started` | the same | Right after the line above |
| `[trust] transport: PQNoise pqKK (ML-KEM-1024, AES-256-GCM, SHA-512) through PQC_encrypt; peer identity: the SHA-512 of its public key` | `trust_boot` | On success. The line that named mutual TLS 1.3 is gone with the TLS link (roadmap D60) |
| the summary line (below) | `trust_boot` | On success, after the transport line |
| `[trust] listening on 127.0.0.1:PORT` or `[trust] listening on 0.0.0.0:PORT` | the listener | The listening carrier is up |
| `[trust] an identity was made and is kept in PQC_encrypt's key store; handle: N` | `trust_new_identity` | |
| `[trust] public key: HEX` | `trust_new_identity` | 3136 hex digits |
| `[trust] fingerprint: HEX` | `trust_new_identity` | 128 hex digits |
| `[trust] no identity could be made: ANSWER` | `trust_new_identity` | PQC_encrypt refused; exit status 3 |

The summary line (one line; fields in this order):

```
[trust] mode trust, transport PQNoise pqKK (prologue trust/2, ML-KEM-1024, AES-256-GCM, SHA-512; peers by the SHA-512 of their public key, the whitelist and the pins only), listen ADDRESS:PORT, whitelist N entries, pinned servers N, frame_size_max N, args_len_max N, term_depth_max N, call_timeout_ms N, first_frame_timeout_ms N, suspicion_limit N, token_bytes N, token_ttl_sec N, SESSIONWORDS
```

`SESSIONWORDS` is `one request per connection (B1)` on a node that does not multiplex, and `sessions (B2): max_inflight N, max_calls N, max_age_ms N, idle_ms N, drain_ms N` on a node that multiplexes (`trials/n7_trust_mux_pq`). When the manifest gives no `args_len_max`, the frame cap is printed in its place. The line is written by `bees_trust_values`; the form that named mutual TLS 1.3, the ALPN name, `X25519MLKEM768` and `cacertfile` is gone (roadmap D60).

Lines the trials print that are not BEES's: `[trust] TRUST standalone: no whitelist file configured, no inbound connections accepted` and `[trust] whitelist: public key file NAME is missing or unreadable, entry skipped (as SEMP does)` are notes of the `bees.config` reader (`tools/bees_conf.py`), printed by the application-side unit that reader's tool writes (§7.7). A program that passes its record without that reader does not print them.

### 9.3 TRUST audit lines: `[trust audit]`

**Status: Built.** Source: `bees_trust_frame@audit`. Evidence: `trials/n6_trust_pq` (`negative.a` shows most of them), `trials/n7_trust_mux_pq`.

Every audit line has four fields:

```
[trust audit] EVENT fp=FP WHAT N
```

| Field | Value |
|---|---|
| `EVENT` | The event's name |
| `FP` | The peer's fingerprint, 128 lowercase hex digits. `-` for an event of the link, written before TRUST has been given an identity |
| `WHAT` | Free text of the event. It may hold spaces |
| `N` | A number. For most events the connection's number on this node (a server counts accepted connections from 0; a client's number is the request's). For `suspicion` it is the new count. For `quarantined ... above suspicion_limit` it is the count. For `reset` it is 0 |

Events of TRUST itself:

| `EVENT` | `WHAT` | Suspicion |
|---|---|---|
| `token_issued` | `new token for this fingerprint (the token itself is never logged)` | |
| `token_accepted` | `fast path, no token_issue` | |
| `token_reject` | `token invalid, expired or revoked` | raised |
| `admitted` | `call M:F/A` or `cast M:F/A` | lowered when the request succeeds |
| `whitelist_reject` | `fingerprint not in the whitelist, connection closed` | none (the peer has no entry) |
| `protocol_error` | What was wrong: `t or ver missing or wrong`, `request before the token step, frame dropped: t=call`, `truncated`, `frame refused before decoding: too_large N`, and others | raised |
| `forbidden_mfa` | `M:F/A` | raised |
| `permission_denied` | `M:F/A` | raised |
| `user_code_error` | The reason the function gave, for example `badarith` | raised |
| `timeout` | `stage first_frame` or `stage call` | raised |
| `late_result_dropped` | `the call had timed out` | |
| `suspicion` | `raised by EVENT` or `lowered by a permitted request` | `N` is the new count |
| `quarantined` | `above suspicion_limit; token revoked, connections refused until an operator reset` (when it happens), `connection refused` (each later connection), `session closed` (a session of that peer) | |
| `reset` | `operator reset (local only): suspicion 0, quarantine lifted` | set to 0 |

The events of the TLS link (`tls_established`, `tls_handshake_failed`, `tls_verify_failed`, `tls_group_refused`, `alpn_mismatch`, and the link's `closed_by_peer ... stage tls_handshake`) are gone since roadmap D60 (2026-12-22). No TRUST node writes them.

Events of the PQNoise link (`fp=-`):

| `EVENT` | `WHAT` |
|---|---|
| `pq_established` | `Noise_pqKK_MLKEM1024_AESGCM_SHA512, prologue trust/2, mutual, as initiator`, or `..., mutual, as responder: the initiator's first message opened` |
| `pq_unknown_peer` | `the fingerprint of frame 1 is not in the whitelist; closed before any KEM work` |
| `pq_refused` | `the session engine refused a handshake message or a transport message; the connection is closed`, or `a transport message opened before the initiator was authenticated` |
| `pq_slots_full` | `this node holds as many PQNoise connections as it may; the connection is closed before any KEM work` |
| `pq_handshake_timeout` | `the handshake was not finished in time; the connection is closed` |
| `server_not_pinned` | `no key is pinned for the address dialled; nothing was sent` |

A request worker that fails also produces a Silica failure report, which goes to the program's failure reporter (standard error with `bees_reporter`). The audit line `user_code_error` is the stable record.

### 9.4 TRUST sessions: `[trust telemetry]` and `[trust metrics]`

**Status: Built.** Source: `bees_trust_mux_frame@tel`. Evidence: `trials/n7_trust_mux_pq`, `examples/trust_mesh`.

Telemetry lines have the form

```
[trust telemetry] EVENT [K=V K=V ...] conn=N
```

| `EVENT` | Fields |
|---|---|
| `session.start` | `client_id=fp:HEX16` (the first 16 hex digits of the peer's fingerprint) |
| `session.end` | `reason=R age_ms=N calls_total=N inflight_peak=N refused=N duplicates=N`. `R` is `done`, `client_close`, `client_cancel`, `limit_reached`, `deny`, `protocol`; others may exist |
| `request.accept` | `type=call` or `type=cast`, `req_id=ID` |
| `request.finish` | `req_id=ID outcome=ok` or `outcome=error`, `duration_ms=N` |
| `request.refuse` | `reason=malformed` or `reason=duplicate`; the metrics name also `max_inflight` and `draining` |
| `worker.crash` | `req_id=ID class=error reason=REASON` |
| `pause` | `inflight=N` (reading stopped: `max_inflight` in work) |
| `resume` | `paused_ms=N` |
| `goaway` | `reason=R drain_ms=N inflight=N` |
| `client_cancel` | `inflight_at_cancel=N` |

`trust_metrics_dump()` prints one line per metric, `[trust metrics] NAME VALUE`:

```
trust_sessions_started_total
trust_sessions_active
trust_sessions_ended_total{reason="limit_reached"|"shutdown"|"deny"|"protocol"|"client_cancel"|"other"}
trust_session_age_ms_sum, trust_session_age_ms_count
trust_requests_total{type="call"|"cast",outcome="ok"|"error"}
trust_requests_refused_total{reason="max_inflight"|"malformed"|"duplicate"|"draining"}
trust_result_latency_ms_sum, trust_result_latency_ms_count
trust_paused_duration_ms_sum, trust_paused_duration_ms_count
trust_resume_reads_total
trust_goaway_total{reason="limit_reached"|"shutdown"|"deny"|"protocol"}
trust_duplicates_total
trust_client_cancels_total
trust_protocol_close_total
trust_worker_crashes_total{class="error"}
```

### 9.5 TEMPUS lines

**Status: Built.** Evidence: the recorded results of `trials/t3_tempus_nodes`, `t5_tempus_link`, `c2_tempus_clients`, `c3_tempus_bridge`, `c4_tempus_boot`, `c7_tempus_node_python`, `c19_tempus_bridge_terms`, `c20_tempus_calls`. The texts below are copied from them. No recorded result holds the lines of `tempus/1` any more (`tls_established`, `pop_failed`, `tempus_cert_key` and others); no node writes those any more.

Audit lines:

```
[tempus audit] EVENT peer=PEER WHAT CONN
```

| Field | Value |
|---|---|
| `PEER` | The proven peer: the first 16 hex digits of the SHA-512 of the ML-KEM-1024 key the pqIK handshake proved for the other side (an accepted connection: the initiator's static key; a dialed connection: the key that was dialed). Every line about a connection names it from the moment that key is known. It is never an id taken from an advert, a descriptor or a frame: where an advert claims another id, the line's text says what was wrong (`id is not the SHA-512 of pub`, `the advert's pub is not the key of the handshake`) and the line names who really called. `-` only while no handshake has completed: in the session link's lines (`pq_established`, and a `pq_refused` or `pq_handshake_timeout` of a handshake), in a `closed_by_peer` or `timeout` at `stage identity`, and in `inflight_refused`, `clock_refused` and `clock_stopped`, which close an accepted connection before its dialer's first sealed message is read. A line about a third party (a bridge's `bridge_table_full` and `bridge_forgot`) names the entry it is about. The rule is the same in every node implementation (owner's decision, 2026-12-22); the Silica node asks PQC_encrypt's hasher for the hash as soon as it has the handshake's key and reads nothing more from the peer until the hash has come (`src/tempus/dangerous_bees_tempus_conn.silica`). `(any)`, and a name in angle brackets such as `<a>`, appear in recorded outputs where a trial's filter replaced a varying value |
| `WHAT` | Free text |
| `CONN` | `aN` an accepted connection, `dN` a dialed one, with its number |

| `EVENT` | `WHAT` |
|---|---|
| `pq_established` | `Noise_pqIK_MLKEM1024_AESGCM_SHA512, prologue tempus/2, mutual, as initiator`, or `..., mutual, as responder: the initiator's first message opened`. Written by the session link |
| `pq_refused` | `the session engine refused a handshake message or a transport message; the connection is closed`. Written by the session link; for example a listener's address dialed with another node's key (`trials/t5_tempus_link`) |
| `pq_handshake_timeout` | `the handshake was not finished in time; the connection is closed`. Written by the session link |
| `admitted` | `tempus_edge, token and handshake`, or `tempus_bridge, tempus whitelist entry N`, or `tempus_sentinel, tempus whitelist entry N` |
| `binding_refused` | `the advert's pub is not the key of the handshake` |
| `admission_refused` | Why: `the token has expired`, `the token is not valid yet`, `the signature does not verify`, `sub is not the peer's key`, `id is not the SHA-512 of pub`, `truncated`, and others |
| `whitelist_reject` | `a tempus_bridge or tempus_sentinel token with a peer id that is not in the tempus whitelist`, or `a peer id of the tempus whitelist with a token whose typ is not tempus_bridge or tempus_sentinel` |
| `key_rotated` | `the peer's token is under another kid; it was told the current one`, or `the peer says this node's token is under another kid than its current one` |
| `entry_refused` | `entry N: WHY`, for example `entry 0: typ is not the store's type`, `entry 1: the signature does not verify` |
| `shuffle_refused` | `the store refused the frame` |
| `inflight_refused` | `more accepted connections than inflight_max: closed at once` |
| `clock_refused` | `the system clock cannot be read: closed at once` |
| `clock_stopped` | `the node stopped after its system clock went back: closed at once` |
| `protocol_error` | What was wrong: `the first frame is not an advert`, `ver is not 2`, `not a request: too_deep`, `frame refused before decoding: too_large`, `args is not a list of a elements`, `M:F/A: args refused REASON`, and others |
| `permission_denied` | `M:F/A` |
| `forbidden_mfa` | `M:F/A` |
| `user_code_error` | `the function failed` |
| `timeout` | `the call took longer than call_timeout_ms`, or `stage STAGE` (recorded: `advert`, `request`, `reply`) |
| `closed_by_peer` | `stage STAGE` (recorded: `request`, `reply`) |
| `bridge_admitted` | `call M:F/A` or `cast M:F/A` |
| `bridge_done` | `answered`, or `the cast ran` |
| `bridge_refused` | `score N is above the limit N` |
| `bridge_score` | `raised to N`, `raised to N by EVENT`, `lowered to N` |
| `bridge_inflight` | `the peer's requests in flight are at their bound` |
| `bridge_table_full` | `dropped: its token expires first` |
| `bridge_rate` | `more than N requests in N ms` |
| `bridge_busy`, `bridge_forgot` | Named in `documents/tempus.md`; their texts are not established here |

The `bridge_*` events are the events of the part that serves calls. On a tempus node that serves calls they carry the same names and do not mean that a bridge is involved.

What roadmap D60 changed in these lines: `pq_established` took the place of `tls_established`; `admitted` says `token and handshake` where it said `token and proof of possession`; the binding's text names the handshake where it named the TLS certificate; the whitelist's texts name a peer id where they named a certificate; `pop_failed`, `tempus_cert_key`, `tls_handshake_failed`, `tls_verify_failed` and `alpn_mismatch` do not exist. A connection that ends before its first sealed message leaves no audit line on the listening node, because the link tells its owner nothing until then. A dialer admits its peer before it learns that the peer refused it, so its own `admitted` line comes before `closed_by_peer`.

The node's own lines carry no prefix:

| Line | Meaning |
|---|---|
| `tempus: boot refused: WHY` | `tempus_node_boot` or `tempus_node_start` refused (§7.6.5) |
| `bridge: boot refused: WHY` | `tempus_bridge_start` refused (§6.5) |
| `[tempus] an identity was made and is kept in PQC_encrypt's key store; handle: N`, `[tempus] public key: HEX`, `[tempus] peer id: HEX`, `[tempus] no identity could be made: ANSWER` | `tempus_new_identity` (§6.2) |
| `clock: the system clock is read` | The first good reading; the node listens |
| `clock: the system clock is read again` | A good reading after a pause |
| `TYPE node ID16 listening on ADDRESS:PORT` | The node listens. `TYPE` is `tempus_edge`, `tempus_bridge` or `tempus_sentinel` |
| `store TYPE: capacity N, shuffle length N` | One per store, at start |
| `join: no sentinel is configured`, `join: asking the sentinel at ADDRESS for TYPE dN`, `join: the sentinel answered for TYPE dN`, `join: done` | The join |
| `tick TYPE: shuffle with ID16 at ADDRESS dN`, `tick TYPE: shuffle merged`, `tick TYPE: shuffle failed`, `tick TYPE: the view is empty`, `tick TYPE: the partner did not answer, WHY dN` | One store's tick |
| `call: to ID8 at ADDRESS dN` | A call the application asked for |
| `call: ID8 closed, WHY dN` | It ended without a result |
| `call: to ID8 at ADDR dN: not the expected peer (answered by ID8 of the admitted peer)` | The callee check failed. The line is in the code; no recorded result of a `tempus/2` trial shows it (§6.3) |
| `call: ID8 answered dN` | A call the application asked for was answered |
| `call: ID8 is removed from the STORE store` | The callee's entry was dropped |
| `the listening link has gone down` | The listener ended |
| `view TYPE: ...` | One line per view change. Externally driven nodes only |
| `TEST ONLY: tick and clock frames are accepted` | The test unit's banner. Test programs only |

---

## 10. Security properties and limits

### 10.1 What is refused, and how

**The rule of SEMP mode: a refused peer is told nothing.** No error frame exists in `trust/1` or `tempus/2`. A refusal closes the connection, and the reason is written to the receiving node's own log.

| What | Refused by | How | Charged to the peer |
|---|---|---|---|
| An OpenSSL older than 4.1.0 (BEAM mode with the TLS link only; SEMP mode uses no OpenSSL) | Compile, build, and the BEAM TLS link at run time | The program does not build, or the link refuses | |
| A call to an address that is not pinned | The client | The call ends in `server_not_pinned`. Nothing is sent | |
| A server that does not hold the pinned key | The handshake: the client's link cannot complete it | The call ends in `connect_failed`. No request is sent | |
| A TRUST fingerprint not in the whitelist | The session link | Close before any KEM work. `pq_unknown_peer` | No |
| A PQNoise handshake or transport message the engine refuses (a wrong key, an altered message) | The session link | Close. `pq_refused` | No. TRUST is told nothing |
| No free PQNoise slot | The session link | Close before any KEM work. `pq_slots_full` | No |
| A PQNoise handshake not finished in time | The session link | Close. `pq_handshake_timeout` | No |
| A fingerprint not in the whitelist that reaches TRUST's gate | TRUST's gate | Close. `whitelist_reject`. The session link refuses such a peer first (`pq_unknown_peer`), so the gate is a second check | It has no entry |
| A quarantined fingerprint | TRUST's gate | Close. `quarantined ... connection refused` | Already quarantined |
| No first frame, or no request frame, in time | TRUST | Close. `timeout stage first_frame` | Yes |
| An invalid, expired or revoked token | TRUST | Close. `token_reject` | Yes |
| A frame that fails the structural check, a missing `t` or `ver`, an unknown `t`, a request before the token step | TRUST | Close. `protocol_error` | Yes |
| A frame longer than `frame_size_max`, or `args` longer than `args_len_max` | TRUST | Refused before decoding. `protocol_error ... too_large` | Yes |
| An atom the program does not hold | TRUST | `protocol_error` (`unknown_atom`) | Yes |
| A function on the forbidden list | The forbidden guard | Close. `forbidden_mfa` | Yes |
| A function the entry's spec does not permit | The permission gate | Close. `permission_denied` | Yes |
| A function not in the MFA table, or arguments of the wrong type | The MFA table | Close | Yes |
| User code that returns `(:error, reason)` | The worker fails | No result is sent. `user_code_error` | Yes |
| A call that runs longer than `call_timeout_ms` | TRUST | Close. `timeout stage call`. A result that comes later is dropped (`late_result_dropped`) | Yes |
| A TEMPUS dial to a node that does not hold the key dialed, or a handshake message the engine refuses | The session link | Close. `pq_refused` at the listener; the dialer's connection ends in `connect_failed` | No |
| A TEMPUS peer whose advert's `pub` is not the key of the handshake | The connection actor | Close. `binding_refused` | On a node that serves calls: score +1 |
| A TEMPUS peer with a bad token, a peer id that is not the SHA-512 of its key, a whitelist mismatch, a malformed frame | The connection actor | Close. `admission_refused`, `whitelist_reject`, `protocol_error`. `key_rotated` is the one frame sent before a close | On a node that serves calls: score +1 |
| A bad configuration value | The boot check | One line, exit status 1, no actor started | |

### 10.2 The forbidden guard

**Status: Built.** Source: `src/trust/bees_trust_guard.silica`. Evidence: `trials/n6_trust_pq`, output `negative.a` (`forbidden_mfa erlang:apply/3`, `forbidden_mfa bees_trust_admin:reset/1`).

```silica
fn forbidden(m: atom, f: atom) -> boolean
```

(`bees_trust_guard@forbidden`)

Applied to every call and cast before the permission gate. No whitelist spec can permit what it forbids. The arity is not consulted. Names are compared by spelling. The list is fixed: it is the same in every program.

| Forbidden | Examples |
|---|---|
| Every module whose name starts with `bees_`, `trust_`, `semp_`, `tempus_` or `trpc` | BEES's own units, the local-only administration |
| Whole modules of SEMP's default deny map | `code`, `compile`, `erl_eval`, `erl_parse`, `erl_scan`, `epp`, `rpc`, `erpc`, `erl_ddll`, `os`, `file`, `dets`, `mnesia`, `gen_tcp`, `gen_udp`, `ssl`, `inet`, `ssh`, `inets`, `httpc`, `httpd`, `socket`, `global`, `net_adm`, `net_kernel`, `pg`, `sys`, `dbg`, `logger`, `gen_server`, `gen_statem`, `gen_fsm`, `gen_event`, `supervisor`, `prim_inet`, `erl_prim_loader`, `zip`, `erl_tar`, `zlib`, `re`, `io`, `io_lib`, `timer`, `unicode`, and others |
| Functions of module `erlang`, every arity | `list_to_atom`, `list_to_existing_atom`, `binary_to_atom`, `binary_to_existing_atom`, `binary_to_term`, `load_nif`, `open_port`, `port_command`, `spawn_link`, `spawn_monitor`, `spawn_opt`, `send`, `exit`, `trace`, `trace_pattern`, `system_monitor`, `process_flag`, `unregister`, `registered`, `whereis`, `set_cookie`, `system_info`, `statistics`, `send_after`, `start_timer`, `cancel_timer`, and others |

The full list is the source file. It is not repeated here so that the two cannot drift. A function that was not compiled into the program does not exist at all, so what the list cannot name is still unreachable.

### 10.3 Suspicion and quarantine

**Status: Built.** Evidence: `trials/n6_trust_pq` (`negative`), `trials/n7_trust_mux_pq` (`deny`).

- Every whitelist entry has a counter, 0 at start. It is kept in memory only.
- It rises by 1 on: a protocol violation, a forbidden or denied function, an invalid token, a user code error, a timeout, and a session ended with `goaway` reason `deny` or `protocol`.
- It falls by 1 on each successful permitted request. The floor is 0.
- When the counter exceeds `suspicion_limit`, the fingerprint is quarantined: its token is revoked, its connections are refused, and its open sessions are closed.
- Recovery is only by an operator's `trust_reset` (§5.7), or a restart of the node.
- An unknown fingerprint has no counter and is never trusted.
- Nothing is charged to a fingerprint that was only presented (§8.3.4).

TEMPUS keeps no per-peer state for tempus nodes outside the views, because their number is unbounded. The one exception is the score table of a node that serves calls (§6.4): bounded by the application's table size, and an entry dies with its token.

### 10.4 Bounds

| Bound | Value | Where set |
|---|---|---|
| Largest frame, any mode | 4294967295 bytes, compiled in. The configured `frame_size_max` (512 to 4294967295) is enforced on every frame | §7.1.2, §7.2.2 |
| TRUST `args` | The manifest's `args_len_max`, at most `frame_size_max` | §5.6 |
| TRUST term nesting | The manifest's `term_depth_max`, 1 to 128, default 32 | §5.6 |
| TRUST frame keys | At most 16 | §8.2.1 |
| TRUST `req_id` | At most 16 bytes | §8.2.2 |
| TRUST token | 32 to 64 bytes; lifetime 10 to 3600 s | §7.2.2 |
| TRUST whitelist | At most 4096 entries; a spec list at most 4096 entries | §7.2.2 |
| TRUST pins | At most 1024 | §7.2.2 |
| TRUST requests in work on a session | `session.max_inflight`, 1 to 64, and at most the program's ROWS | §5.4 |
| TRUST calls on a session | `session.max_calls`, 1 to 100000 | §7.2.2 |
| TRUST open connections | `session.more.slots_max`, 0 (no limit) to 1000000 | §7.2.2 |
| PQNoise connections a node holds at once | 16 on a TRUST node; 80 on a TEMPUS node; a bridge has both pools | §10.5, §6.2 |
| PQNoise link frame | 65,535 bytes; 65,519 of plaintext | §8.3.1 |
| PQNoise writes waiting in the carrier | At most 8 | §8.3.5 |
| BEAM peers | 1 to 1024 | §7.1.2 |
| BEAM `remote` and `local` lines | At most 16 each (compiler guide B1a) | §4.5 |
| Dynamic term | At most 65,536 tokens. A configurable lower limit `term_tokens_max` is Designed, not built | §8.1 |
| Map or set on the wire | At most 1024 entries | §8.1 |
| TEMPUS bounds | See the table of §8.4 | §8.4 |

Stack use grows with the length of a list or term (SD-59), in BEES's loops and in Silica's derived list codec alike. BEES does not work around it. Decode in an actor, not in `main`. Choose frame caps and list lengths with a small device's stack in mind.

### 10.5 The limit of 16 PQNoise connections

**Status: Built.** Evidence: `trials/p1_pq_link` (scenarios 5 and 6: the keeper is full, for the initiator and for the responder), with recorded results on macOS, Linux x86-64 and Linux AArch64.

A TRUST node holds at most 16 PQNoise connections at one time, counting dialed and accepted connections together. Since roadmap D60 every TRUST node is such a node. The same keeper serves a TEMPUS node with another size: 80 connections (`tempus_keeper_size()`, §6.2); no trial fills that pool. A bridge has one keeper for each side.

- The reason: PQC_encrypt sets no limit on the handshakes and sessions it holds (a handshake is about 8 KB, a session 152 bytes), and says the program must cap its own connections. The node's keeper counts them.
- A connection beyond the limit is closed before any KEM work, with the audit line `pq_slots_full`.
- A place is free again when the connection's helper has ended, which is after PQC_encrypt has answered that the connection's session or handshake is forgotten.
- Without sessions each call is its own connection, so the limit also bounds the calls a node has open at once. With sessions one connection carries many requests.
- The number is a build-time number of the node, not a configuration value.

### 10.6 Cryptography

By reference. [cryptography.md](cryptography.md) lists every algorithm, protocol, key, token and certificate with parameters and source locations. [cbom.cdx.json](cbom.cdx.json) holds the same facts in CycloneDX 1.6. `tools/check_cbom.py`, run by `make kit`, checks the CBOM against the TLS engine's lists and its source-line references. Both documents were rewritten for roadmap D60 on 2026-12-22.

| Use | Algorithms |
|---|---|
| TRUST | `Noise_pqKK_MLKEM1024_AESGCM_SHA512`, prologue `trust/2`: ML-KEM-1024 only, AES-256-GCM, SHA-512. No classical key exchange, no TLS, no certificate. A peer's fingerprint is the SHA-512 of its public key |
| TEMPUS | `Noise_pqIK_MLKEM1024_AESGCM_SHA512`, prologue `tempus/2`: ML-KEM-1024 only, AES-256-GCM, SHA-512. A token is signed by its producer with ML-DSA-87 (context string `tempus/2 token`); BEES only verifies. A peer id is the SHA-512 of the peer's public key. No TLS, no certificate, no Ed25519 |
| A bridge | Both of the above in one program, with two identities in one key store |
| BEAM mode | The cookie handshake's MD5, as Erlang defines it. With `transport tls` (profile 16, the TLS engine's only profile): TLS 1.3, `X25519MLKEM768` preferred and `X25519` accepted, Ed25519, ECDSA P-256 or RSA-PSS of at least 2048 bits, `cacertfile` required. With `transport tcp`: no encryption. EPMD: no encryption |
| Random bytes | The platform's CSPRNG (BEES's native edge), and inside PQC_encrypt its own source |

BEES has no cryptographic code of its own in Silica. SEMP mode takes every algorithm from PQC_encrypt, by message, and calls no C for them. BEAM mode calls OpenSSL through a thin C shim (`native/tls/silica_bees_tls.c`). The platform's CSPRNG (BEES's native edge) gives TRUST's tokens, BEAM mode's challenges and a TEMPUS node's draws.

### 10.7 What is not protected

- **BEAM mode is a downgrade.** With `transport tcp` nothing is encrypted and the cookie is the only credential. Any connected node may send to any name the node serves.
- **The auth-none node** has no authentication and no encryption. It is loopback only and for tests.
- **A node cannot be both** a BEAM-mode node and a SEMP node. A node that spoke both would be a way into the SEMP network for anything that can reach it as a BEAM node.
- **File checks are not built** (§7.0, rule 6).
- **No external security review has been done.** One is required before a first release.

---

## 11. The target contract for compiler writers

**Status: Built** (version 0, verified on macOS Apple Silicon). Reference: [so-you-want-to-write-a-compiler.md](so-you-want-to-write-a-compiler.md). This section is a summary and a map. The guide is normative.

### 11.1 What a compiler is, to BEES

A language-to-Silica compiler reads a source language and writes Silica units and manifests. BEES is what those units link against. BEES makes compiling a BEAM language to Silica possible, not easy. Per-language decisions belong to each compiler, not to BEES.

### 11.2 What a compiler must do (Part A of the guide)

| Section | Subject | In short |
|---|---|---|
| A1 | Build and packaging | Write units and manifests; run `bees_config.py generate` and `check`; no atom literal outside `bees_atoms` (§2.6) |
| A2 | Startup and shutdown | `main` registers a failure reporter before it spawns anything (`bees_exit@start()`), then starts a root supervisor. A program ends through `wait_for_exit` and `cast_exit` (§2.8) |
| A3 | Actors and scheduling | Every concurrent unit of work is a Silica actor, cast-only unless deliberately call-only. Every spawn passes a stack policy. Selective receive uses the save queue (§3.4). Timers are Silica's |
| A4 | Supervision | Every actor the program spawns is a child of a supervisor. BEES runs no supervisors for a program's actors. Each live child has a distinct child id from a generated pool (`bees_ids`) |
| A5 | Failure | Silica has no exceptions: a failure ends the actor and nothing inside it can catch it. Lower recoverable errors to result values. End an actor on purpose with `fail_self(reason)` or `stop_self(:normal)`. A send to an actor that is gone fails the sender |
| A6 | Values | Every value that crosses a module, actor or network boundary is a `bees_term` (§3.3; provisional, version 0) |
| A7 | Dynamic dispatch | `apply/3` and funs go through the generated module table (§3.8) |
| A8 | Foreign code and untrusted input | Foreign calls live in a `dangerous_` module and run in a worker made with `spawn_dangerous`. Data returned by foreign code is tainted and reaches a program only through the language's `decode` |
| A9 | What you must document | The lowering-choices file |
| A10 | Conformance | The kit (§11.3) |

Part B lists what BEES provides (this document's §3 to §7 are the detail). Part C lists open points. Part D is for BEAM languages. Section 0 of the guide is for a compiler generated by an AI: keep a person in the loop.

### 11.3 The conformance kit

Reference: [conformance/README.md](conformance/README.md). Run by `make kit` (`tools/conformance.py`, `tools/check_lowering_choices.py`).

A compiler conforms when, for each of the eight programs, the program written in the compiler's source language builds with the Silica compiler and the BEES units (after `bees_config check` found no atom literal outside `bees_atoms`), runs to the end with exit status 0, and prints the program's `expected.out` after the output filter; and the compiler wrote a lowering-choices file the checker accepts.

| Id | Program |
|---|---|
| C01 | Selective receive in the middle of a function |
| C02 | Receive with a timeout, and a late timeout that must be ignored |
| C03 | A fallible call rewritten to its result-returning form |
| C04 | Function values and dynamic application |
| C05 | Binary matching without type conversion |
| C06 | A ring of processes passing a token |
| C07 | A supervised worker that crashes is restarted from its initial state |
| C08 | Every kind of actor end reaches the exit hub with its reason |

The output filter drops lines that begin `[silica]`, the final `exit=N` line (N must be 0), blank lines, and lines matching the program's `ignore` file. The kit tests behaviour, not source text. It does not test performance, other targets, or the inter-nodal modes.

---

## 12. Known limits and open items

### 12.1 Silica defects BEES lives with

Reference: [../development-plan/silica-defects.md](../development-plan/silica-defects.md). BEES does not fix Silica. It notes a defect, reports it, and uses only workarounds that fit its own design. The ones that shape this specification:

| Id | Effect on a BEES program |
|---|---|
| SD-35 | A long-lived actor keeps no string and no list in its state (§2.1). Hence the holder actors and the packed words |
| SD-37 | A decoded record has at most four fields. Hence TRUST walks its map itself, and every `tempus/2` message has at most four keys |
| SD-21, SD-20, SD-5, SD-6 | The shapes of `bees_term` (§3.3) |
| SD-17 | A carrier's spawn site stays in the root unit. Hence the `.part` files |
| SD-31 | No record-returning call inline as an argument: state literals are written out |
| SD-43 | A cast to an ended actor fails the sender. Hence the ending rules of every link |
| SD-59 | Stack use grows with list length (§10.4) |
| SD-60 | A spawn's core argument does not place the actor on a hosted platform. Hence `bees_place@place` |
| SR-1, SR-2 | The `(:tcp)` carrier binds only 127.0.0.1 or 0.0.0.0, and binds and dials IPv4 only (§7.0) |
| no boot-time file read | `bees.config` is read at build time (§7.7) |

### 12.2 What is not built

Reference: [../development-plan/gap-ledger.md](../development-plan/gap-ledger.md), [../development-plan/roadmap.md](../development-plan/roadmap.md), [../development-plan/tempus-progress.md](../development-plan/tempus-progress.md).

| Item | Status |
|---|---|
| TLS out of SEMP mode (roadmap D60): TRUST on the session link alone, the record without `tls`, `cert` and `classical`; TEMPUS over PQNoise pqIK with ML-DSA-87 tokens; the bridge | Built, in the working tree since 2026-12-22 (§5, §6). The rows below say what of it is not done |
| The example clients in Swift, Kotlin, C# and Rust on Linux | They speak `tempus/2` and their trials are recorded for macOS on Apple Silicon. None was run on Linux |
| `trials/x2_interchange_trust` (TRUST between a Mac and a Linux machine) | Built over PQNoise pqKK (2026-12-22): the programs of `trials/n6_trust_pq` with this trial's addresses; calls, a wrong pin and an unlisted node, each direction; 12 recorded outputs (macOS on Apple Silicon, Linux x86-64). It needs two machines and is not part of `make integrate` |
| Recorded results on Linux after D60 | Recorded on Linux x86-64 and Linux AArch64 for every converted trial and for `examples/trust_mesh`, the same as on macOS (2026-12-22). The whole suite has not been run again on the three platforms |
| Three cases of the removed TRUST trials over TLS that have no trial over PQNoise | Not done: a server killed while a connection is open, a session client against a server without the session code and the reverse, the rate measurement. The fuzzing of TRUST's frames was a Python TLS client and has no successor (`trials/f1_fuzz_wire` no longer has a TRUST surface) |
| An early filter on the token of pqIK message 1, and a cache of verified tokens | Designed, not built (§8.4) |
| A deployment's way to give a node its identity and its peers' keys | The trials pass them as program arguments. `bees.config` with key files, and a packed store, carry the same values (§7.7); no trial of a node runs from them since D60 |
| Running every trial with the latest compiler releases | Done on 2026-12-21, before D60 (§1.6). The whole suite has not been run again on the three platforms with the D60 tree |
| Boot-time reading of `bees.config` | Designed, not built |
| File-system checks of paths and key modes in the boot checks | Designed, not built |
| Name resolution for TRUST calls (a host that is not an IPv4 literal) | Not built: `dns_error` |
| IPv6 | Not built (SR-2) |
| ESP32-S3 and NUCLEO-L476RG: TRUST, TEMPUS and bridge nodes | Not built: the boards are too small for PQC_encrypt (owner's decision, 2026-12-19). Use a bridge node on a larger board or a host. Support for both boards is a future enhancement (owner, 2026-12-21) (§1) |
| The node's logs through the storage carrier (D48) | Decided, not built |
| ETS, ports, the BIF library, the rest of the term model | See `gap-ledger.md` sections 1 and 2 |
| BEAM mode: remote spawn, `global`, `pg`, a BEES EPMD server | Not built |
| Balancing: work stealing, compaction, per-priority limits | Not built (§3.7) |
| Supervised variants of the node layer's actors | Not built. They are spawned plainly (compiler guide B1a, N2.4) |
| The peer named by a TEMPUS audit line | Built 2026-12-22 (it was open: a line written before admission named the id the peer's advert claimed, so a caller could write another peer's id into a node's log). Every audit line about a connection now names the proven peer, the SHA-512 of the key the handshake proved (§9.5, `PEER`). A bridge's score was already counted by that id (`trials/c3_tempus_bridge`, the step with the caller W) |
| An external security review | Not done |

### 12.3 Places where the sources disagree

A reader who finds one of these should trust the code and the newer document.

| Subject | One source says | Another says |
|---|---|---|
| The options of a `tempus` section | `tempus-design.md` section 11 still lists `identity_keyfile`, `identity_certfile` and `whitelist_cert_dir` | `tools/bees_tempus_conf.py` refuses all three by name and reads `identity_handle`, `identity_public_key`, `whitelist_key_dir` (§7.6) |
| `wire-v1.md` | Says there is no authentication, one link per node and no reconnect | BEAM mode as built has all three (§8.1). The file describes the first milestones |
| The id a TEMPUS node looks up in the whitelist | The Silica node (`src/tempus/dangerous_bees_tempus_conn.silica`) looks up the id the advert claims, then refuses the advert if that id is not the proven id | The Python node (`example_tempus_clients/python/lib/bees_tempus_node.py`) looks up the proven id. Both refuse an advert that claims a whitelisted id the caller does not own; only the refusal text differs (`whitelist_reject` or `id is not the SHA-512 of pub`), and no trial runs the case |
| The compiler guide, section B1a | Says the node layer is `127.0.0.1` only, macOS only, with no reconnect | The later milestones built non-loopback addresses, Linux and redial |

---

## 13. Index

### 13.1 Functions

Functions of a `.part` file are functions of the program's root unit and are called without a unit prefix. Functions of a unit are called as `unit@fn`.

| Function | Where it lives | Section |
|---|---|---|
| `a_<name>` | `bees_atoms` (generated) | §2.6 |
| `ans_csv`, `ans_ok`, `ans_reason` | `bees_addr` | §3.5 |
| `append` | `bees_recv` | §3.4 |
| `apply`, `apply_fun` | `bees_modules` (generated) | §3.8 |
| `args_len_max` | `bees_trust_mfa` (generated) | §5.6 |
| `arity`, `atom_of` | `bees_term` | §3.3 |
| `beam_boot` | `beam_node_edge.part` | §4.2 |
| `beam_launch` | `beam_node_edge.part` | §4.2 |
| `beam_raw_writer`, `beam_send_raw` | `beam_node_edge.part` | §4.4 |
| `beam_start` | `beam_node_edge.part` | §4.2 |
| `beam_tls_built`, `beam_tls_link`, `beam_tls_listen` | `beam_tls_edge.part`, `beam_tls_none.part` | §4.3 |
| `carrier_listen`, `carrier_new` | `bees_tcp_edge.part` | §4.1 |
| `check` (BEAM record) | `bees_check_beam` | §7.1.1 |
| `check` (TRUST record) | `bees_check_trust` | §7.2.1 |
| `check_args` | `bees_trust_mfa` (generated) | §5.6 |
| `check_balance` | `bees_place` | §3.7 |
| `child` | `bees_place` | §3.7 |
| `copy` | `bees_term` | §3.3 |
| `core_of` | `bees_place` | §3.7 |
| `count` | `bees_atoms` (generated) | §2.6 |
| `count_of` | `bees_addr` | §3.5 |
| `dec_<name>`, `enc_<name>` | `bees_msgs` (generated) | §4.5 |
| `dec_atom`, `dec_int`, `dec_str` | `bees_trust_frame` | §5.3 |
| `derive` (BEAM) | `bees_beam_conf` | §7.1.3 |
| `derive` (TRUST) | `bees_trust_values` | §7.5 |
| `dispatch` | `bees_modules` (generated) | §3.8 |
| `enc_args_ints`, `enc_args_strs` | `bees_trust_frame` | §5.3 |
| `eq` | `bees_term` | §3.3 |
| `expect`, `finish` | `bees_exit` | §3.2 |
| `first` | `bees_place` | §3.7 |
| `first_of` | `bees_addr` | §3.5 |
| `float_of` | `bees_term` | §3.3 |
| `forbidden` | `bees_trust_guard` | §10.2 |
| `from_spelling` | `bees_atoms` (generated) | §2.6 |
| `hd_of` | `bees_term` | §3.3 |
| `hex` | `bees_trust_frame` | §5.3 |
| `index` | `bees_atoms` (generated) | §2.6 |
| `int_of` | `bees_term` | §3.3 |
| `int_text` | `bees_trust_frame` | §5.3 |
| `is_ipv6_literal`, `is_loopback`, `is_quad` | `bees_addr` | §3.5 |
| `is_list`, `is_none` | `bees_term` | §3.3 |
| `limit_of` | `bees_place` | §3.7 |
| `list_len` | `bees_term` | §3.3 |
| `mk_atom`, `mk_binary`, `mk_cons`, `mk_float`, `mk_fun`, `mk_int`, `mk_nil`, `mk_pid`, `mk_tuple` | `bees_term` | §3.3 |
| `names_why` | `bees_trust_values` | §7.3 |
| `net_launch`, `net_raw_writer`, `net_send_raw`, `net_start` | `bees_node_edge.part` | §4.6 |
| `net_resolve` | `bees_resolve_edge.part`, `bees_resolve_none.part` | §3.6 |
| `nth` | `bees_term` | §3.3 |
| `nth_of` | `bees_addr` | §3.5 |
| `pid_of` | `bees_term` | §3.3 |
| `place` | `bees_place` | §3.7 |
| `plan_quota`, `plan_to` | `bees_place` | §3.7 |
| `quad_value` | `bees_addr` | §3.5 |
| `rest_of` | `bees_addr` | §3.5 |
| `rq_fail`, `rq_result`, `rq_run` | `bees_tempus_bridge` | §6.4 |
| `run` | `bees_trust_mfa` (generated) | §5.6 |
| `select` | `bees_recv` | §3.4 |
| `slot_of` | `bees_trust_mfa` (generated) | §5.6 |
| `spelling` | `bees_atoms` (generated) | §2.6 |
| `start` (balancer) | `bees_place` | §3.7 |
| `start` (exit hub) | `bees_exit` | §3.2 |
| `start` (reporter) | `bees_reporter` | §3.1 |
| `tag` | `bees_term` | §3.3 |
| `tempus_accept`, `tempus_dial`, `tempus_dial_to`, `tempus_engine`, `tempus_keeper_size`, `tempus_listen`, `tempus_new_identity` | `bees_tempus_link.part` | §6.2 |
| `tempus_bridge_onward`, `tempus_bridge_start` | `bees_tempus_bridge.part` | §6.5 |
| `tempus_node_boot`, `tempus_node_call`, `tempus_node_start` | `bees_tempus_node.part` | §6.3 |
| `tempus_node_serve` | `bees_tempus_serve.part` | §6.4 |
| `tempus_node_start_serving` | `bees_tempus_node.part`. Not for an application: `tempus_bridge_start` and `tempus_node_serve` call it | §6.4 |
| `term_depth_max` | `bees_trust_mfa` (generated) | §5.6 |
| `tl_of` | `bees_term` | §3.3 |
| `trpc_call`, `trpc_cast` | `bees_trust_node.part`; in a program with the session code, `bees_trust_mux.part` | §5.3, §5.4 |
| `trpc_close` | `bees_trust_mux.part` | §5.4 |
| `trust_boot` | `bees_trust_node.part` | §5.2 |
| `trust_dial_address`, `trust_link_new`, `trust_listen_link`, `trust_record_check`, `trust_summary_text`, `trust_transport_text` | `bees_trust_link_pq.part` | §2.3 |
| `trust_link` | `bees_trust_link_pq.part` | §5.8 |
| `trust_link_start` | `bees_trust_link_pq.part`. Not for an application: `trust_start` calls it | §5.5 |
| `trust_metrics_dump` | `bees_trust_mux.part` | §5.4 |
| `trust_new_identity` | `bees_trust_link_pq.part` | §5.5 |
| `trust_raw_close`, `trust_raw_end`, `trust_raw_frame`, `trust_raw_send`, `trust_raw_writer` | `bees_trust_node.part` | §5.8 |
| `trust_reset` | `bees_trust_node.part` | §5.7 |
| `trust_shutdown` | `bees_trust_mux.part` | §5.4 |
| `trust_start` | `bees_trust_node.part`; in a program with the session code, `bees_trust_mux.part` | §5.2, §5.4 |
| `turn` | `bees_place` | §3.7 |
| `usable` | `bees_addr` | §3.5 |
| `validate_named` | `bees_msgs` (generated) | §4.5 |

Gone since roadmap D60 (2026-12-22), listed so that a search for the name ends here: `trust_pq_boot`, `trust_pq_start` (§5.5), `check_pq` of `bees_check_trust` (§7.2.1), `tempus_spec`, `tempus_signer` (§6.2).

### 13.2 Configuration fields

Record fields, by record. The name a refusal reports is in the section named.

| Record | Field | Section |
|---|---|---|
| `BEAM_CFG` | `auth.auth` | §7.1.2 |
| `BEAM_CFG` | `auth.cookie_file` | §7.1.2 |
| `BEAM_CFG` | `auth.redial.initial_ms`, `auth.redial.max_ms`, `auth.redial.on` | §7.1.2 |
| `BEAM_CFG` | `auth.tls_verify` | §7.1.2 |
| `BEAM_CFG` | `auth.transport` | §7.1.2 |
| `BEAM_CFG` | `links[].by_epmd`, `links[].dials`, `links[].host`, `links[].name`, `links[].port` | §7.1.2 |
| `BEAM_CFG` | `net.epmd.mode`, `net.epmd.port` | §7.1.2 |
| `BEAM_CFG` | `net.listen_address`, `net.listen_port` | §7.1.2 |
| `BEAM_CFG` | `node.creation`, `node.name` | §7.1.2 |
| `BEAM_CFG` | `time.frame_max`, `time.io_ms`, `time.open_ms`, `time.tick_ms` | §7.1.2 |
| `BEAM_CFG` | `tls.ca_file`, `tls.cert_file`, `tls.key_file` | §7.1.2 |
| `TRUST_CFG` | `identity.fp`, `identity.id` | §7.2.2 |
| `TRUST_CFG` | `limits.frame_size_max`, `limits.suspicion_limit` | §7.2.2 |
| `TRUST_CFG` | `net.listen_address`, `net.port` | §7.2.2 |
| `TRUST_CFG` | `node.creation`, `node.name` | §7.2.2 |
| `TRUST_CFG` | `peers[].fp`, `peers[].key`, `peers[].name` | §7.2.2 |
| `TRUST_CFG` | `peers[].spec.all`, `peers[].spec.perms[].a`, `.f`, `.m` | §7.2.2 |
| `TRUST_CFG` | `pins[].addr`, `pins[].fp`, `pins[].key` | §7.2.2 |
| `TRUST_CFG` | `session.idle_ms`, `session.max_age_ms`, `session.max_inflight` | §7.2.2 |
| `TRUST_CFG` | `session.more.drain_ms`, `session.more.max_calls`, `session.more.slots_max` | §7.2.2 |
| `TRUST_CFG` | `time.call_timeout_ms`, `time.connect_stagger_ms`, `time.connect_timeout_ms` | §7.2.2 |
| `TRUST_CFG` | `time.more.client_handshake_timeout`, `time.more.dns_ns_timeout_ms`, `time.more.dns_total_timeout_ms`, `time.more.first_frame_timeout_ms` | §7.2.2 |
| `TRUST_CFG` | `token.token_bytes`, `token.token_ttl_sec`, `token.whitelist_autoload`, `token.whitelist_default_spec` | §7.2.2 |
| `TRUST_NAMES` | `mgrs`, `peers`, `servers` | §7.3 |
| `TEMPUS_ID` | `addr`, `hid`, `id`, `pub`, `token`, `typ` | §7.6.1 |
| `TEMPUS_NET` | `back`, `blim`, `depth`, `every`, `fail`, `j0`, `j1`, `kid`, `listen`, `max`, `ms`, `mst`, `ppub`, `sents`, `skeys`, `skew`, `wl` | §7.6.2 |
| `TEMPUS_SIZES` | `c1`, `c2`, `c3`, `k1`, `k2`, `k3`, `t1`, `t2`, `t3` | §7.6.3 |
| `TEMPUS_DRIVE` | `draws`, `driven`, `ext` | §7.6.3 |
| `TEMPUS_LIMITS` | `cms`, `ivl`, `pin`, `rate`, `size`, `slim`, `tin` | §7.6.4 |
| `TEMPUS_CONN_CFG` | `count`, `ext`, `kid`, `mine`, `ms`, `mtok`, `node`, `now`, `ppub`, `skew`, `wl` | §7.6.4 |

Fields gone since roadmap D60 (2026-12-22): the record `TRUST_KEYS` (§7.4); of `TRUST_CFG`, `tls` and `tls.client`, `peers[].cert`, `peers[].classical`, `pins[].cert`; of `TEMPUS_ID`, `seed`; of `TEMPUS_NET`, `spec`; of `TEMPUS_CONN_CFG`, `sig`, `edge`, `rnd`.

Program values that are not configuration fields:

| Value | Where it is set | Section |
|---|---|---|
| `args_len_max`, `term_depth_max` (TRUST) | The `.trust` manifest | §5.6 |
| ROWS (the session tables' rows) | `bees_trust_gen.py mfa --sessions ROWS` | §5.4 |
| `mux` | An argument of `trust_boot` and `trust_start` | §5.2, §5.4 |
| The PQNoise slot pool (16 for TRUST, 80 for TEMPUS) | Built into the link parts | §10.5, §6.2 |
| Whether BEAM TLS code is in the program | `bees_edge_gen.py --use dangerous_beam_tls` | §4.3 |
| Whether the resolver is in the program | `bees_edge_gen.py --resolve` | §3.6 |

`bees.config` option names, and the record field each becomes:

| `bees.config` option | Record field | Section |
|---|---|---|
| `node.name`, `node.creation` | `node.name`, `node.creation` | §7.1.2, §7.2.2 |
| `beam.transport`, `beam.auth`, `beam.tls_verify`, `beam.cookie_file` | `auth.transport`, `auth.auth`, `auth.tls_verify`, `auth.cookie_file` | §7.1.2 |
| `beam.tls_opts` | `tls.ca_file`, `tls.cert_file`, `tls.key_file` | §7.1.2 |
| `beam.listen_address`, `beam.listen_port` | `net.listen_address`, `net.listen_port` | §7.1.2 |
| `beam.epmd`, `beam.epmd_port` | `net.epmd.mode`, `net.epmd.port` | §7.1.2 |
| `beam.net_ticktime_s` | `time.io_ms`, `time.tick_ms` | §7.1.2 |
| `beam.open_timeout_ms`, `beam.frame_size_max` | `time.open_ms`, `time.frame_max` | §7.1.2 |
| `beam.peers` | `links` | §7.1.2 |
| `beam.redial`, `beam.redial_initial_ms`, `beam.redial_max_ms` | `auth.redial.on`, `.initial_ms`, `.max_ms` | §7.1.2 |
| `beam.spawn`, `beam.spawn_allowlist` | none | §7.1.2 |
| `trust.port`, `trust.listen_address` | `net.port`, `net.listen_address` | §7.2.2 |
| `trust.identity_handle`, `trust.identity_fingerprint` | `identity.id`, `identity.fp` | §7.2.2 |
| `trust.whitelist_file`, `trust.whitelist_key_dir` | `peers` (each entry's `fp`, `key`, `name`, `spec`) | §7.2.2 |
| `trust.server_pins_file`, `trust.whitelist_key_dir` | `pins` (each entry's `addr`, `fp`, `key`) | §7.2.2 |
| `trust.tls_opts`, `trust.client_tls_opts`, `trust.classical_allowed_certs`, `trust.plaintext_test_only`, `trust.whitelist_cert_dir` | none: refused by name (roadmap D60) | §7.2.2 |
| `trust.whitelist_default_spec`, `trust.whitelist_autoload` | `token.whitelist_default_spec`, `token.whitelist_autoload` | §7.2.2 |
| `trust.token_bytes`, `trust.token_ttl_sec` | `token.token_bytes`, `token.token_ttl_sec` | §7.2.2 |
| `trust.call_timeout_ms`, `trust.connect_timeout_ms`, `trust.connect_stagger_ms` | `time.*` | §7.2.2 |
| `trust.client_handshake_timeout`, `trust.dns_ns_timeout_ms`, `trust.dns_total_timeout_ms`, `trust.first_frame_timeout_ms` | `time.more.*` | §7.2.2 |
| `trust.frame_size_max`, `trust.suspicion_limit` | `limits.*` | §7.2.2 |
| `trust.session` (`max_inflight`, `max_age_ms`, `idle_ms`, `max_calls`, `drain_ms`), `trust.session_slots_max` | `session.*`, `session.more.*` | §7.2.2 |
| `trust.args_len_max`, `trust.term_depth_max` | none: the `.trust` manifest | §5.6 |
| `trust.acceptors` | none | §7.2.2 |
| the `tempus` section | `TEMPUS_NET`, `TEMPUS_SIZES`, `TEMPUS_ID`. `tempus.identity_keyfile`, `tempus.identity_certfile` and `tempus.whitelist_cert_dir` are refused by name | §7.6 |

### 13.3 Registered names BEES takes

An application must not register an actor under one of these.

| Name | Actor | Section |
|---|---|---|
| `bees_exit_hub` | The exit hub | §3.2 |
| `bees_place_head` | Core 0's run-queue actor | §3.7 |
| `bees_trust_holder` | The keeper of the TRUST values holder's reference | §5.2 |
| `bees_trust_listener` | The session listener | §5.4 |
| `bees_trust_metrics` | The session metrics actor | §5.4 |
| `bees_trust_pq_keys` | The holder of a TRUST node's keys | §5.5 |
| `bees_trust_pq_new` | The actor of a TRUST provisioning run | §5.5 |
| `bees_tempus_pq_new` | The actor of a TEMPUS provisioning run | §6.2 |
| `pqc_encrypt`, `pqc_session`, `pqc_hasher` | PQC_encrypt's own, in every TRUST node, TEMPUS node and bridge | §5.5, §6.2 |
| `pqc_signer` | PQC_encrypt's own, in a TEMPUS node and a bridge | §6.2 |
| `tempus_values` | The holder of a test program's arguments (`src/tempus_test/tempus_args.role`). Test programs only | §6.2 |
| (none for a PQNoise connection) | A connection's helper is not registered; PQC_encrypt answers it by reference | §10.5 |

### 13.4 Trial directories cited as evidence

| Subject | Trials |
|---|---|
| The shim | `a02_exit_listener`, `a02_ring`, `a03_module_table`, `a03_id_pools`, `a03_position_map`, `a06_place`, `r02_many_atoms`, `s02_cross_unit_atoms`, `s06_terms_and_regions`, `s07_exit_reports`, `s09_reference_lowerings`, `s11_balancing_migrate` |
| Addresses and limits | `n1_addr`, `n1_frames`, `n1_limits`, `name_resolution` |
| The auth-none node and the codec | `m1_wire_*`, `m2_carrier_tcp`, `m3_dist`, `m3_mesh`, `m3_multilink`, `m3_reconnect`, `m4_demo`, `c1_codec_*` |
| BEAM mode | `n2_auth`, `n2_dist`, `n2_frames`, `n2_gen`, `n2_live`, `n2_mesh`, `n2_multilink`, `n2_reconnect`, `n2_soak`, `n2t_live`, `n2t_pair`, `x1_interchange_beam` |
| TRUST (over PQNoise, its only link) | `n3_trust_frames`, `p1_pq_link`, `p2_pq_tcp`, `n6_trust_pq`, `n7_trust_mux_pq`, `n5_trust_mesh` (which runs `examples/trust_mesh`) |
| TRUST over TLS | None any more. `n4_trust_tls` and `n5_trust_mux_tls` were removed with roadmap D60. `x2_interchange_trust` runs over PQNoise pqKK since 2026-12-22 |
| TEMPUS (`tempus/2`) | `t0_tempus_clock`, `t0_tempus_view`, `t1_tempus_store`, `t2_tempus_frames`, `t3_tempus_nodes`, `t4_tempus_admission`, `t5_tempus_link`, `t6_tempus_clock`, `c2_tempus_clients`, `c3_tempus_bridge`, `c4_tempus_boot`, `c7_tempus_node_python`, `c19_tempus_bridge_terms`, `c20_tempus_calls`; `c7_tempus_gossip` (the gossip example's nine networks; macOS on Apple Silicon only, §6) |
| TEMPUS (`tempus/2`), the example clients in Swift, Kotlin, C# and Rust: macOS on Apple Silicon only | `c5_tempus_swift`, `c8_tempus_node_swift`, `c10_tempus_bridge_swift`, `c6_tempus_kotlin`, `c9_tempus_node_kotlin`, `c11_tempus_bridge_kotlin`, `c12_tempus_csharp`, `c13_tempus_node_csharp`, `c16_tempus_bridge_csharp`, `c14_tempus_rust`, `c15_tempus_node_rust`, `c17_tempus_bridge_rust` |
| TEMPUS trials not converted | None. `t5_tempus_tls` was removed |
| Configuration | `k1_config_checks`, `d1_store_layout`, `d2_store_config`, `d3_store_node` |
| Fuzzing | `f1_fuzz_wire`, `f2_fuzz_long` |
