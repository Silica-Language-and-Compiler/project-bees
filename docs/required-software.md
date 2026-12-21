---
title: Required software
layout: default
permalink: /required-software/
---

# Required software

What must be installed to build BEES programs and run the trials. BEES ships no TLS library and no compiler: the tools below come from outside the repository. The sources are [contract/what-is-required-to-use.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/what-is-required-to-use.md) and section 1.5 of [the BEES Specification](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/bees-specification.md).

## At a glance

| Software | Needed for | Version |
| --- | --- | --- |
| The [silica command line](https://github.com/Silica-Language-and-Compiler/silica-cli) | Everything. It installs the Silica compiler and its standard library, and PQC_encrypt | The latest release |
| The Silica compiler | Everything | The latest release, installed by the silica command line |
| OpenSSL | TRUST over TLS, TEMPUS, and BEAM mode with `transport tls` | 4.1.0 or later |
| Erlang/OTP | Only the trials that test BEAM mode against a stock node | 27 or 28 |
| PQC_encrypt | Only a TRUST node built with the PQNoise link | The latest release, installed by `make ext` |
| python3, make, clang | The build tools and the trial harness | |

## The silica command line and the Silica compiler

The [silica command line](https://github.com/Silica-Language-and-Compiler/silica-cli) installs the latest release of the Silica compiler in `~/.silica/bin`, with the standard library sources of the same release in `~/.silica/stdlib`. Its own repository says how to install it.

**BEES pins no version of the Silica compiler.** It moves to the latest release on every platform. `make compilers` runs `silica update` and records the compiler's generation in `tools/silica.generation`, one line per platform. That file records what the trials were last run with; nothing is refused for differing from it. `make check-compiler` prints the compiler in use and what is recorded.

To try another compiler, give it on the command line: `make SILICA_COMPILER=/path/to/compiler`.

## OpenSSL 4.1.0 or later

On macOS and on Linux, the TLS engine is OpenSSL, and you install it. BEES neither downloads, vendors nor builds it. macOS's bundled TLS library is not OpenSSL.

The minimum is 4.1.0. An older OpenSSL is refused three ways: at compile time, by the Makefile that builds the TLS engine, and at run time by a TRUST node's TLS link. The trials that need TLS fail with the Makefile's message; they do not skip.

On macOS, the build looks for Homebrew's OpenSSL. On Linux, until your distribution's package tool offers OpenSSL 4.1.0 or later, build and install it yourself following [OpenSSL's own instructions](https://github.com/openssl/openssl/blob/master/INSTALL.md), then tell BEES where it is:

```sh
make -C native OPENSSL_PREFIX=/opt/openssl
```

The runtime must also find the library: install it where the loader looks, or set `LD_LIBRARY_PATH=/opt/openssl/lib`.

## Erlang/OTP

Only the trials that test BEAM mode against a stock Erlang node need Erlang/OTP, release 27 or 28. Nothing else in BEES uses it, and BEES holds no OTP source code.

## PQC_encrypt

[PQC_encrypt](https://github.com/Silica-Language-and-Compiler/PQC_encrypt) provides the post-quantum algorithms and the PQNoise handshake. Only a TRUST node built with the PQNoise link uses it. Every other TRUST node uses the TLS link and needs none of it.

**BEES pins no version of PQC_encrypt.** It moves to the latest release. `make ext` asks the silica command line for it; the command line checks the release against its published SHA-256, refuses a package without a cryptographic bill of materials, unpacks it into `ext/PQC_encrypt`, and writes the release it installed into `silica.bom`. That line records the release BEES was last built with; nobody edits it by hand. `make check-pqc` says whether what is installed is what is recorded.

BEES compiles only the parts of PQC_encrypt it uses: the session actor (the PQNoise handshake, sessions and the node's identity) and the hasher (SHA-512). TEMPUS will add the signer (ML-DSA-87). BEAM mode uses none of it.

PQC_encrypt keeps a node's identity in its key store:

- **On macOS** the key store's key-encryption keys are in the login Keychain. A Keychain item belongs to the program that made it, so a program must be signed with a stable identity for a new build of it to open the key store an older build wrote. A program that uses it links the Security and CoreFoundation frameworks.
- **On Linux** the key-encryption keys are in a TPM 2.0, reached through tpm2-tss (`libtss2-dev` to build). A machine without a TPM runs a software one (`swtpm`). Any process that may open the TPM can read those keys. BEES's trials on Linux each run against a software TPM of their own.

## The boards

A board too small for PQC_encrypt (the NUCLEO-L476RG and the ESP32-S3 are; PQC_encrypt suggests 16 MB of free memory as the least) is not handled: BEES gives it no TRUST, TEMPUS or bridge node of its own, and no TLS engine is planned for it. Use a bridge node on a larger board or a host. Support for the ESP32-S3 and the NUCLEO-L476RG, specifically for boards that have small amounts of RAM, is a future enhancement; see PQC_encrypt for the RAM size limits.

## Known limit: stack use and long lists

Until Silica fixes its defect SD-59, the code that encodes and decodes lists, maps, sets and dynamic terms uses stack in proportion to the number of elements. Decode in an actor, not in `main`, and choose frame caps and list lengths with a small device's stack in mind.
