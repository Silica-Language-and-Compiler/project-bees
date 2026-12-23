# What is required to use BEES

**Status: written 2026-11-10 (roadmap D40, the TLS engine decision); brought up to date 2026-12-22 for roadmap D60.** SEMP's two modes, TRUST and TEMPUS, and the bridges between them use **PQC_encrypt and nothing else** for their cryptography (section 5): they need no TLS library. **Only BEAM mode with `transport tls` uses TLS**, and for that BEES does **not** ship any TLS library: anyone building such a program installs the engine for their platform themselves. This page says which, which versions, and why.

## 1. TLS engine (BEAM mode with `transport tls` only) and random source, by platform

| Platform | TLS engine | Random source | Minimum version |
|---|---|---|---|
| macOS and other Apple platforms | OpenSSL (you install it; macOS's bundled TLS library is not OpenSSL) | The platform's system CSPRNG | **OpenSSL 4.1.0** |
| Linux | OpenSSL | The Linux kernel CSPRNG | **OpenSSL 4.1.0** |

A program that is a TRUST node, a TEMPUS node or a bridge and has no BEAM-mode TLS link does not use the engine and does not need OpenSSL. The NUCLEO-L476RG, the ESP32-S3 and other boards too small for PQC_encrypt have no TLS engine and no TRUST, TEMPUS or bridge node (section 4).

The programmer obtains and installs these. BEES neither downloads, vendors nor builds them.

**Enforced, with no exception (user ruling 2026-11-12):** on hosted platforms an OpenSSL older than 4.1.0 is refused three ways.
`native/tls/silica_bees_tls.c` stops at compile time (`OPENSSL_VERSION_NUMBER < 0x40100000L`); `native/Makefile` refuses to build
the TLS engine and says which OpenSSL it found (`OPENSSL_PREFIX`, default the platform's list in `native/<platform>/platform.mk`: on macOS Homebrew's `/opt/homebrew/opt/openssl`, then
`openssl@4`) and that 4.1.0 is the minimum; and a BEAM-mode TLS link refuses at run time when the OpenSSL library it loaded is
older (the engine reports `OpenSSL_version_num()`, the link decides). The trials that need TLS (the BEAM-mode TLS trials) fail
with the Makefile's message; they do not skip. The engine has one profile, BEAM distribution; TRUST and TEMPUS left it with D60. Verified on macOS (Apple
Silicon) with OpenSSL 4.1.0 (23 Oct 2026, Homebrew).

### Linux: getting OpenSSL 4.1.0 (usage note, 2026-11-17)

Distribution packages lag. **Until `apt` (or the package tool your distribution uses) offers OpenSSL 4.1.0 or later, you must build
and install OpenSSL yourself, following OpenSSL's own instructions** (<https://github.com/openssl/openssl/blob/master/INSTALL.md>:
download the 4.1.0 or later release, `./Configure --prefix=/opt/openssl --libdir=lib`, `make`, `make install`). BEES does not do
this for you (it ships and builds no TLS library). Then tell BEES where it is with `OPENSSL_PREFIX` (for example
`make -C native OPENSSL_PREFIX=/opt/openssl`); BEES refuses an OpenSSL older than 4.1.0 at compile time, at build time and at run
time, so a distribution's older package is never used by accident. The runtime also has to find the library: install it where the
loader looks, or set `LD_LIBRARY_PATH=/opt/openssl/lib` (or link statically; `libssl.a` is built too). Check the version with
`/opt/openssl/bin/openssl version`. As of 2026-11-17 Ubuntu 25.10's package is OpenSSL 3.5.3, which is below the minimum.
Verified install on the Linux test machine: OpenSSL 4.1.0 at `/opt/openssl`.

## 2. How the minimum is chosen

- **Hosted platforms (Apple, Linux):** the minimum is **the latest release that supports X25519MLKEM768**, the hybrid post-quantum key exchange that the BEAM-mode TLS profile prefers (it was required by TRUST's TLS profile while TRUST used TLS: spike S12, requirement R3). It is not the oldest release that supports it. When a newer release that supports it ships, this page is updated to that release.

## 3. X25519MLKEM768 support, checked 2026-11-10

Method: read-only web checks of the projects' own release pages and change logs. Parts of some long pages were truncated in the reading tool, so treat a "not found" as "not found in what was read", and re-check before relying on it.

**OpenSSL**
- First release with it: **3.5.0** (8 Apr 2025). Its news lists "Support for PQC algorithms (ML-KEM, ML-DSA and SLH-DSA)" and says "The default TLS keyshares have been changed to offer X25519MLKEM768 and X25519."
- The 4.0 change log carries it forward (default group list still led by X25519MLKEM768 and X25519; further hybrid groups appended).
- **Latest stable release seen: OpenSSL 4.1.0 (23 Oct 2026), so that is the stated minimum.** Releases seen on the 3.x line since 3.5: 3.6.5 and 3.5.9 (security patches, 29 Sep 2026). A 3.5 or 3.6 build supports the group, but is below the stated minimum.
- To confirm on an installed build: `openssl list -kem-algorithms`, and a TLS 1.3 handshake that negotiates X25519MLKEM768.

## 4. Small boards are not handled

**Decided 2026-12-19 (owner).** A board too small for PQC_encrypt is not handled: BEES gives it no TRUST, TEMPUS or bridge node of its own. The NUCLEO-L476RG and the ESP32-S3 are such boards (PQC_encrypt suggests 16 MB of free memory as the least, and does not support either). **Use a bridge node on a larger board or a host.** Support for the ESP32-S3 and the NUCLEO-L476RG, specifically for boards that have small amounts of RAM, is a future enhancement; see PQC_encrypt for the RAM size limits.

This withdraws the earlier plan of Mbed TLS with classical X25519 on the two boards (roadmap D40 and D41, 2026-11-10; withdrawn by D59). The option `classical_allowed_certs` (D44), which was made for those boards, went with TRUST's TLS link (D60): the configuration reader refuses it by name.

## 5. Other requirements

- **BEES pins no version of the Silica compiler and no version of PQC_encrypt. It floats to the latest release of each** (the owner's decision, 2026-12-12). Both come through the silica command line (<https://github.com/Silica-Language-and-Compiler/silica-cli>).
- The Silica compiler is the latest release, in `~/.silica/bin`, with the standard library sources of the same release in `~/.silica/stdlib`. `make compilers` runs `silica update` and records the compiler's generation in `tools/silica.generation`, one line per platform: macOS on Apple Silicon, Linux on x86-64 and Linux on AArch64. That file records what the trials were last run with; nothing is refused for differing from it. `make check-compiler` prints the compiler in use and what is recorded.
- PQC_encrypt is the latest release. `make ext` asks the silica command line for it; the command line checks the release against its published SHA-256, refuses a package without a CBOM, unpacks it into `ext/PQC_encrypt`, and writes the release it installed into `silica.bom`, at the top of the repository. That line records the release BEES was last built with; nobody edits it. `make check-pqc` says whether what is installed is what is recorded. Every TRUST node, TEMPUS node and bridge uses it (development-plan/semp-pqnoise.md, sections 14.7 and 14.12); a BEAM-mode program uses none of it.
  - On macOS a program that uses it links the Security and CoreFoundation frameworks, and PQC_encrypt's key store keeps its key-encryption keys in the login Keychain. A Keychain item belongs to the program that made it, so **a program must be signed with a stable identity** for a new build of it to open the key store an older build wrote; an unsigned or ad-hoc-signed build loses its node's identity at every rebuild (ext/PQC_encrypt/docs/key-store.md).
  - On Linux the key store keeps its key-encryption keys in a TPM 2.0, so a program that uses it needs `libtss2-dev` to build and links `tss2-esys` and `tss2-tctildr`, and its user must be able to open the TPM (on most systems: be in the group `tss`). A machine without a TPM runs a software one (`swtpm`), named in `PQC_TPM_TCTI`; its state is a file and protects nothing a real TPM would. Any process that may open the TPM can read those keys, which is a weaker boundary than the macOS Keychain's (ext/PQC_encrypt/docs/key-store.md). BEES's trials on Linux each run against a software TPM of their own. The trials have recorded outputs on Linux x86-64; Linux AArch64 as each trial's directory shows.
  - A program reads `PQC_TPM_TCTI` only when the key store's C was compiled with `-DPQC_TPM_TCTI_FROM_ENV` (PQC_encrypt v0.2.0 and later). BEES's trials are built so. A program for use is built without it, and then uses the machine's TPM whatever its environment says.
  - BEES compiles only the actors of PQC_encrypt it uses: `session` and `hasher` for a TRUST node, and `signer` too for a TEMPUS node or a bridge, in a package that the release's own `tools/package.py` makes (`tools/bees_pqc.py`). The other actors, the partner protocol and PQC_encrypt's TCP link are not compiled into a BEES program.
  - PQC_encrypt suggests at least 16 MB of memory free for a program, and its compiler needs up to about 8 GB to compile a program with the actors.
  - **SEMP's only encryption is PQC_encrypt** (owner's decision, 2026-12-20; done with roadmap D60). TRUST runs over PQNoise pqKK and TEMPUS over PQNoise pqIK, both with ML-KEM-1024, AES-256-GCM and SHA-512; a TEMPUS token is signed by its producer with ML-DSA-87. The OpenSSL of section 1 is for BEAM mode only.
  - A node gets its identity from a provisioning run of its own program (`trust_new_identity` for TRUST, `tempus_new_identity` for TEMPUS; a bridge runs both and has two identities in one key store), which prints the handle, the public key and the fingerprint or peer id. Its configuration names the identity by its handle and gives each peer's public key; no secret is in any configuration, and no certificate exists.
  - A TEMPUS connection is dialed to a key: a node needs a sentinel's address AND its public key. The producer of tokens is outside BEES: it signs with ML-DSA-87 (FIPS 204, the context string `tempus/2 token`), and a node is configured with the producer's public key (2592 bytes).
  - The example TEMPUS clients in other languages (`example_tempus_clients/`) need ML-KEM-1024, ML-DSA-87 verification, AES-256-GCM and SHA-512 from their own platform. The Python client uses the `cryptography` package, 50.0.2 or later (the first release with ML-KEM-1024 and ML-DSA-87). The Swift client uses Apple's Command Line Tools and the `libcrypto` of an installed OpenSSL, 3.5 or later, for all of it. The Kotlin client uses a JDK of release 27 for ML-KEM-1024, AES-256-GCM, SHA-512 and HMAC, and at run time the `libcrypto` of an installed OpenSSL, 3.5 or later, to verify ML-DSA-87 tokens and to derive the public key of a key read from a file. The C# client uses the .NET SDK 11 for AES-256-GCM, SHA-512 and HMAC, and the `libcrypto` of OpenSSL 4.1.0 or later for ML-KEM-1024 and ML-DSA-87. The Rust client uses cargo and rustc and the `libcrypto` of an installed OpenSSL, 3.5 or later, for all of it. None of the four fetches a package. The four were run on macOS on Apple Silicon only, with OpenSSL 4.1.0.
- Everything on this page that has a version is also in the bill of materials, `contract/bom.cdx.json` (CycloneDX), which `tools/bees_bom.py generate` writes from the files that decide each version and `make kit` checks. The cryptography is in the CBOM, `contract/cbom.cdx.json`.
- BEES builds on macOS on Apple Silicon, Linux x86-64 and Linux AArch64. The native C is common code plus one directory per platform (`native/macos/` and `native/linux/` built; `native/esp32s3/` and `native/nucleo/` are placeholders, section 4); see `native/README.md`.
- Goldens carry the platform in their name (`NAME.macos_applesilicon.scout`); a run compares only with its own platform's golden and fails loudly when there is none (`tools/README.md`).

## 6. Configuration source and size limits (decided 2026-11-18, not built yet)

- An application reads its BEES configuration through Silica's local persistent storage (a `(:store)` carrier that the
  application declares), not through a file read in C. The configuration is packed at deploy time as ETF, the form the
  `(:etf)` format has in storage, and decoded by the application before it is passed to BEES.
- The largest frame and the largest term BEES will ever accept is 4294967295 bytes, BEAM's packet limit. This is a fixed
  maximum compiled into BEES. `frame_size_max` and `trust.args_len_max` may be set to any allowed value at or below it,
  and the configured value is enforced on every frame.

Design notes: development-plan/bees-config-file.md section 12 (roadmap D46, D47).

## 7. Known limit: stack use grows with the length of a list or term (Silica defect SD-59)

Until Silica fixes its defect SD-59 (development-plan/silica-defects.md), the code that encodes and decodes lists, maps,
sets and dynamic terms uses stack in proportion to the number of elements, in BEES's own loops and in Silica's derived list
codec alike. Decided 2026-11-19: BEES does not work around this; it is documented here.

- Inside an actor, which is where a node decodes what it receives, the stack is large on the hosted platforms and the limits
  BEES enforces (65,536 tokens in a dynamic term, 1024 entries in a map or set, the configured frame cap) were run without a
  fault on macOS and Linux.
- In a program's main function on Linux the stack is the process stack (8 MiB by default): decoding a dynamic term of about
  5,000 elements there faults. Do the decoding in an actor, or raise the process stack limit.
- On a small device an actor's stack is small too. Choose the frame cap and the list lengths an application accepts with
  that in mind.
- A program's own function that calls itself and returns a record, or two functions that call each other, has the same
  behaviour: one stack frame per step.

## 8. Limit on the size of a dynamic term (decided 2026-11-19, not built yet)

A dynamic term (a message whose shape is not declared) is decoded into tokens. BEES compiles in a maximum of 65,536 tokens
per term. An application also states its own limit, `term_tokens_max`, at or below that maximum; there is no default. A term
with more tokens than the stated limit is refused. At the maximum one decode uses about 45 MB on the hosted platforms
(section 7 says why), so a node that expects many peers, or runs on a small device, should state a much smaller limit.
Until the option is built only the compiled maximum applies.

