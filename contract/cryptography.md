# Cryptography in BEES

**Status: written 2026-12-03; rewritten 2026-12-22 for roadmap D60: SEMP's two modes, TRUST and TEMPUS, and the bridges between them use PQC_encrypt as their only cryptography (PQNoise sessions); TLS is left in BEAM mode alone.** This page is the readable view of [cbom.cdx.json](cbom.cdx.json), the cryptographic bill of materials (CycloneDX 1.6). `python3 tools/check_cbom.py` checks the two against the code.

- **Facts only.** This page and the CBOM record what BEES does. Whether each item meets a given standard (for example CNSA 2.0), and the plan to change it, are kept in [PQC-Gap-Analysis](https://github.com/Silica-Language-and-Compiler/PQC-Gap-Analysis).
- **Where the cryptography comes from.** TRUST, TEMPUS and the bridges take every algorithm from PQC_encrypt, a Silica extension listed in `silica.bom` and installed by `make ext`; PQC_encrypt's own CBOM (`ext/PQC_encrypt/contract/cbom.cdx.json`) describes the algorithms themselves, and this page records how BEES uses them. BEES calls no C for them. BEAM mode (Erlang distribution) uses none of PQC_encrypt: its optional TLS runs through BEES's native edge over the OpenSSL the programmer installs ([what-is-required-to-use.md](what-is-required-to-use.md)).
- **Keep it in step.** A change to any item below updates this page and `cbom.cdx.json` in the same commit. `python3 tools/check_cbom.py` (run by `make kit`) checks the CBOM against the TLS engine's lists, its source references and this page.

## 1. Libraries

| Library | Version | Platforms | Used for | Status |
|---|---|---|---|---|
| OpenSSL | 4.1.0 minimum, refused when older at compile time, build time and run time | macOS (Apple Silicon), Linux (AArch64, x86_64) | BEAM mode only: the TLS 1.3 engine; MD5 on Linux | Built. Installed by the programmer (D40). Not used by TRUST, TEMPUS or a bridge |
| CommonCrypto (libSystem) | System | macOS | CSPRNG; MD5 | Built |
| PQC_encrypt | The latest release: BEES pins none (`make ext`; `silica.bom` records the one last installed, 0.4.0). BEES compiles only the actors it uses, in a package the release's `tools/package.py` makes: `session` and `hasher` for a TRUST node, and `signer` as well for a TEMPUS node or a bridge. BEAM mode uses none of it | macOS (Apple Silicon), Linux (x86-64); Linux AArch64 as each trial's goldens say | ML-KEM-1024, AES-256-GCM, SHA-512 and the PQNoise handshakes pqKK and pqIK (TRUST and TEMPUS); ML-DSA-87 verification (TEMPUS tokens); the key store that keeps a node's identities | Used by every TRUST node, TEMPUS node and bridge |

## 2. Protocols

### 2.1 The TLS profile (BEAM mode only)

The engine has one profile, set in `make_ctx` in `native/tls/silica_bees_tls.c` (lines 88 to 112). It owns no transport: ciphertext passes through memory buffers. The profiles it had for TRUST (0) and TEMPUS (1) are gone, and `bees_tls_open` refuses every profile number but 16.

| | BEAM mode (profile 16) |
|---|---|
| Used for | Erlang distribution with `transport tls` |
| ALPN | none (as `inet_tls_dist`) |
| Version | TLS 1.3 only |
| Key exchange groups | `X25519MLKEM768` preferred, `X25519` accepted from any verified peer |
| Cipher suites | `TLS_AES_256_GCM_SHA384`, `TLS_CHACHA20_POLY1305_SHA256` |
| Signature algorithms | `ed25519`, `ecdsa_secp256r1_sha256`, `rsa_pss_rsae_sha256/384/512`, `rsa_pss_pss_sha256/384/512`; security level 2 (RSA of at least 2048 bits) |
| Client certificate | Required |
| Peer trust | `cacertfile` required; server name checked and sent as SNI |
| Turned off | Tickets, resumption, 0-RTT, renegotiation, compression |
| Audit | `tls_established` names the group and suite (`src/inter_nodal/dangerous_beam_tls.silica`) |

### 2.2 Erlang distribution (BEAM mode)

| Item | Cryptography | Source |
|---|---|---|
| Cookie handshake | MD5 over the cookie and a 32-bit random challenge, as Erlang defines it | `native/src/silica_bees_beam.c` |
| `transport tls` | The handshake runs inside the BEAM-mode TLS profile above | `bees-config-file.md` |
| `transport tcp` | No encryption | `bees-config-file.md` |
| EPMD | No encryption, with either transport | `bees-config-file.md` |

### 2.3 PQNoise: the session links of TRUST and TEMPUS

A statement of intent, not of conformance: the choice of PQC_encrypt's CNSA 2.0 algorithms as the only cryptography of SEMP is forward looking and, on purpose, not backward looking. There is no classical algorithm, no hybrid, no negotiation and no fallback in SEMP mode, and none is to be added.

`src/trust/bees_pq_link.silica` (written from `bees_pq_link.silica.in`) is the one link under both modes (development-plan/semp-pqnoise.md, sections 14.5 to 14.12). Upward it speaks the carrier contract; downward it owns one `(:tcp)` carrier; its engine is PQC_encrypt's `:pqc_session`, reached by message. It calls no C. A TRUST node speaks **PQNoise pqKK**; a TEMPUS node speaks **PQNoise pqIK**; a bridge runs both in one program, with two identities in one key store.

| | PQNoise pqKK, TRUST session link | PQNoise pqIK, TEMPUS session link |
|---|---|---|
| Protocol | `Noise_pqKK_MLKEM1024_AESGCM_SHA512` (Post Quantum Noise, ACM CCS 2022, over the Noise Protocol Framework), prologue `trust/2` | `Noise_pqIK_MLKEM1024_AESGCM_SHA512`, prologue `tempus/2` |
| Key exchange | ML-KEM-1024 only: each side's long-term key and one ephemeral key for each handshake. No classical key exchange | the same |
| Record protection | AES-256-GCM, one key and one 64-bit counter for each direction; a message opens only in the order it was sealed | the same |
| Hash | SHA-512 (the handshake hash and key derivation); also the fingerprint of a public key | SHA-512; also a peer's id, the SHA-512 of its public key |
| Peer trust | pqKK: each side is given the other's ML-KEM-1024 public key in advance. A node's configuration gives the key of each whitelist entry and of each pinned server with its fingerprint, and names the node's own identity by its handle in PQC_encrypt's key store and its fingerprint. Before a node starts, every key is checked by PQC_encrypt for use with ML-KEM-1024 and every fingerprint against the SHA-512 of its key | pqIK: the dialer must know the listener's public key (a sentinel's is in the configuration; every other peer's is in its gossiped descriptor); the listener learns the dialer's key in the handshake. Admission then decides: the peer's advert must carry the key of the handshake (the channel binding), a producer token whose ML-DSA-87 signature verifies, and for a bridge or a sentinel a peer id of the `tempus` whitelist |
| When the peer is known | The initiator: when the handshake finishes. The responder: only when the first transport message opens. Until then the responder's link tells its owner nothing of the connection | the same |
| Handshake payloads | Empty in both messages | Message 1: the dialer's producer token (public, short-lived). Message 2: empty |
| Wire | Frames of a 2-byte length and up to 65,535 bytes: frame 1 the initiator's fingerprint and message 1, frame 2 message 2, then one sealed message in each frame. A frame of the owner's is cut into plaintexts of at most 65,519 bytes | The same, but frame 1 is message 1 alone: the dialer's key travels inside it, encrypted to the listener's |
| Refusals | An unlisted fingerprint, a handshake or transport message the engine refuses, a connection beyond those a node holds at one time, and a handshake that is not finished in time (`pq_unknown_peer`, `pq_refused`, `pq_slots_full`, `pq_handshake_timeout` in the audit) each close the connection; the session's keys are forgotten on every path | `pq_refused` and `pq_handshake_timeout` in the same way; a connection that ends before its first sealed message leaves no line. What admission refuses has TEMPUS's own audit events |
| Random bytes | From the platform's source inside PQC_encrypt, each handshake's passed through SEEC (encrypted under a long-term AES-256 key kept for nothing else) | the same |
| Other implementations | none | Five, one in each of these example clients (`example_tempus_clients/`). Python (`python/lib/bees_tempus_pqnoise.py`), written from the two documents over the `cryptography` package; the trials run it against PQC_encrypt's in both positions, on the three platforms. Swift (`swift/lib/TempusClient/PQNoise.swift`): all of it from the installed OpenSSL's `libcrypto` (CryptoKit is not used). Kotlin (`kotlin/lib/PqNoise.kt`): ML-KEM-1024, AES-256-GCM, SHA-512 and HMAC from the JDK (release 27); the installed OpenSSL's `libcrypto` verifies ML-DSA-87 tokens and derives the public key of a key read from a file. C# (`csharp/lib/PqNoise.cs`): ML-KEM-1024 and ML-DSA-87 verification from the installed OpenSSL's `libcrypto`; AES-256-GCM, SHA-512 and HMAC from .NET. Rust (`rust/lib/tempus/src/pqnoise.rs`): all of it from the installed OpenSSL's `libcrypto`. The trials of the Swift, Kotlin, C# and Rust clients run each against PQC_encrypt's on macOS on Apple Silicon only |

## 3. Algorithms

| Algorithm | Parameters | Where it is used | Source |
|---|---|---|---|
| X25519MLKEM768 | Hybrid of X25519 and ML-KEM-768; IANA TLS group 0x11EC | BEAM-mode TLS key exchange | `silica_bees_tls.c:97` |
| ML-KEM-768 | FIPS 203, parameter set 768 | Post-quantum half of X25519MLKEM768 (BEAM mode) | `silica_bees_tls.c:97` |
| ML-KEM-1024 | FIPS 203, parameter set 1024 | The session links of TRUST (pqKK) and TEMPUS (pqIK), section 2.3: long-term and ephemeral keys | `src/trust/bees_pq_link.silica.in:5, 68`; PQC_encrypt `lib/kem/pqc_mlkem1024.silica` |
| ML-DSA-87 | FIPS 204, parameter set 87; pure ML-DSA with the context string `tempus/2 token` | TEMPUS: the producer's signature on a token. BEES only verifies | `src/tempus/bees_tempus_pq.silica:46`; PQC_encrypt `lib/sig/pqc_mldsa87.silica` |
| X25519 | Curve25519 | BEAM mode: the classical half of the hybrid, and alone from any verified BEAM-mode peer | `silica_bees_tls.c:97` |
| AES-256-GCM | 256-bit key | The transport messages and handshake payloads of both session links (section 2.3); the wrapping of identities at rest in PQC_encrypt's key store; TLS records in BEAM mode (`TLS_AES_256_GCM_SHA384`) | PQC_encrypt `lib/cipher/pqc_aes256_gcm.silica`, `lib/store/pqc_key_wrap.silica`; `silica_bees_tls.c:95` |
| ChaCha20-Poly1305 | 256-bit key | TLS records in BEAM mode (`TLS_CHACHA20_POLY1305_SHA256`) | `silica_bees_tls.c:95` |
| SHA-256 | | BEAM-mode TLS (ChaCha20 suite key schedule; `ecdsa_secp256r1_sha256`; `rsa_pss_*_sha256`); release checksum | `silica_bees_tls.c:95, 65`; `release.yml:77` |
| SHA-384 | | BEAM-mode TLS (AES-256-GCM suite key schedule; `rsa_pss_*_sha384`) | `silica_bees_tls.c:95, 64` |
| SHA-512 | | The PQNoise handshake hash; a TRUST peer's fingerprint and a TEMPUS peer's id (the SHA-512 of the peer's ML-KEM-1024 public key); `rsa_pss_*_sha512` (BEAM mode) | PQC_encrypt `lib/hash/pqc_sha512.silica`; `src/tempus/bees_tempus_pq.silica:43` |
| Ed25519 | | BEAM-mode TLS certificates and signatures only | `silica_bees_tls.c:65` |
| ECDSA P-256 with SHA-256 | secp256r1 | BEAM-mode TLS certificates and signatures | `silica_bees_tls.c:65` |
| RSASSA-PSS | Keys of at least 2048 bits; SHA-256/384/512 | BEAM-mode TLS only (PKCS#1 v1.5 not accepted) | `silica_bees_tls.c:64, 92` |
| MD5 | | BEAM-mode cookie digest only | `silica_bees_beam.c:88`; `native/*/bees_platform_md5.c` |
| Platform CSPRNG | macOS: `CCRandomGenerateBytes`; Linux: `getrandom(2)`, no `/dev/urandom` fallback | TRUST tokens, BEAM-mode challenges, a TEMPUS node's draws; PQC_encrypt takes its own random bytes from the platform's source | `native/*/bees_platform_random.c` |

## 4. Keys, tokens and identities

| Item | Algorithm | Size | Lifetime and handling | Source |
|---|---|---|---|---|
| TRUST session token | Platform CSPRNG | 48 bytes by default (32 to 64) | One per peer fingerprint; memory only; TTL 300 s by default (10 to 3600 s); compared in constant time; revoked on quarantine | `silica_bees_trust.c`; `inter-nodal-modes.md` §3.5 |
| TRUST peer fingerprint | SHA-512 of the peer's ML-KEM-1024 public key | 64 bytes | Whitelist key and client-side pin. A node's configuration gives each peer's public key with its fingerprint, and every fingerprint is checked against the SHA-512 of its key before the node starts | `src/shim/bees_trust_link_pq.part.in` |
| TRUST and TEMPUS session-link identities (section 2.3) | ML-KEM-1024 key pair, with an AES-256 key for SEEC | 1568-byte public key; 32-byte SEEC key | Made in PQC_encrypt and held only there, by handle; BEES never has the private part. PQC_encrypt's key store keeps it: on macOS in the file `pqc_keys.sildat` in the program's working directory, as its 96 bytes of seed wrapped with AES-256-GCM under the key of the next row; on Linux the same file, under a key held in a TPM 2.0. Since PQC_encrypt v0.3.0 every commit of that file carries a seal (AES-256-GCM under the same key, over the store's id, the range and count of its records and their SHA-384 digest): a record taken out, put in or changed puts the store out of use, and a node then refuses to start (`pqc_key_store_unavailable`). A file written by v0.2 has no seal and is moved once with a migration build (PQC_encrypt `docs/packaging.md`). After a restart a node finds its identity again by its handle. A node's identity is made by a provisioning run of its own program (`trust_new_identity`) and named in its configuration by its handle and its fingerprint. Trials only so far | `src/shim/bees_trust_link_pq.part.in`; `src/tempus/bees_tempus_link.part.in`; PQC_encrypt `lib/actors/pqc_session.silica`, `docs/key-store.md` |
| PQC_encrypt key store key-encryption key | AES-256 | 256-bit | macOS: made by PQC_encrypt's platform wrapper from `SecRandomCopyBytes` and kept as an item of the login Keychain, which belongs to the program that made it. Linux: made from `getrandom` and kept in an NV index of a TPM 2.0, read with the owner's empty authorization, so any process that may open the TPM can read it. One for each generation of the store. Forgetting an identity wraps the others under a new key and destroys the old one. BEES neither makes nor reads it | PQC_encrypt `lib/store/pqc_key_wrap.silica`, `platforms/macos-applesilicon/dangerous_exposure_source/platform_key/silica_pqc_platform_key.c`, `platforms/linux/dangerous_exposure_source/platform_key/silica_pqc_platform_key.c`, `docs/key-store.md` |
| TEMPUS identity | ML-KEM-1024 key pair, with an AES-256 key for SEEC (the row above) | 1568-byte public key | Made by a provisioning run of the node's own program (`tempus_new_identity`) and kept in PQC_encrypt's key store; the node's configuration names it by its handle and gives its public key. A bridge holds two identities, one for TRUST and one for TEMPUS. An example client in another language keeps its own key (the Python, Swift, Kotlin, C# and Rust extensions each read a PKCS#8 file) | `src/tempus/bees_tempus_link.part.in`; `semp-pqnoise.md` 14.12 |
| TEMPUS `peer_id` | SHA-512 of the 1568-byte public key (OQ-8) | 64 bytes | Node identifier; the `tempus` whitelist is a list of peer ids | `src/tempus/bees_tempus_pq.silica:43` |
| TEMPUS producer token | ML-DSA-87 signature (context `tempus/2 token`) over an ETF map of five fields (OQ-7) | 4627-byte signature; a token is 4628 to 6675 bytes; the producer's public key is 2592 bytes | Normally a few minutes; pinned by `kid`; rotation by configuration (`key_rotated`, OQ-10); the format has no algorithm field. BEES only verifies: no BEES program holds a producer's private key | `src/tempus/bees_tempus_pq.silica:46`; `semp-pqnoise.md` 14.12 |
| BEAM-mode challenge | Platform CSPRNG | 32 bits | One per handshake | `silica_bees_beam.c:72` |

## 5. Certificates

BEES ships no production certificates. Only BEAM mode with `transport tls` has certificates, and the deployment provides them: TRUST and TEMPUS have none (a node is known by its ML-KEM-1024 public key). The BEAM-mode trials use test certificates from `tools/bees_beam_tls_certs.py`.

| Certificate | Key types accepted | Trust |
|---|---|---|
| BEAM-mode node and CA | Ed25519, ECDSA P-256, RSA of at least 2048 bits (RSA-PSS signatures) | `cacertfile` only, no system store |

## 6. Distribution of BEES itself

| Item | Cryptography | Source |
|---|---|---|
| Release archive `project-bees.zip` | SHA-256 checksum file; no signature | `.github/workflows/release.yml:77` |

## 7. Owners

| Surface | Owner |
|---|---|
| The BEAM-mode TLS profile (`native/tls`, `src/inter_nodal/dangerous_beam_tls.silica`) | Not yet named |
| The session link of TRUST and TEMPUS (`src/trust/bees_pq_link.silica.in`) and the PQC_encrypt release in `silica.bom` | Not yet named |
| TEMPUS token and identity formats | Not yet named |
| Test PKI for BEAM mode (`tools/bees_beam_tls_certs.py`) and the trials' TEST-ONLY producer keys | Not yet named |
| Release integrity (`release.yml`) | Not yet named |
| This page and `cbom.cdx.json` | Not yet named |

## 8. Exposure and data lifetime

Exposure says who can observe or reach the item. Data lifetime says how long what it protects may need to stay secret or
authentic. A long data lifetime over a classical key exchange is open to harvest-now-decrypt-later: traffic recorded today
can be decrypted once a quantum computer can break the classical group.

| Surface | Exposure | What it protects | Data lifetime | Harvest-now-decrypt-later |
|---|---|---|---|---|
| TRUST link (PQNoise pqKK, section 2.3) | Network, between nodes | RPC arguments and results | Application-defined; may be years | Protected (ML-KEM-1024 only; no classical key exchange and no classical opt-in) |
| TEMPUS link (PQNoise pqIK, section 2.3) | Network, any peer that knows a node's public key; a session exists only with the holder of the key dialed | Descriptors (public), calls between tempus nodes and to bridges | Descriptors: none (public). Calls: application-defined | Protected (ML-KEM-1024 only) |
| BEAM link, `transport tls`, hybrid | Network, between nodes | Erlang distribution messages | Application-defined | Protected |
| BEAM link, `transport tls`, `X25519` | Network, between nodes | Erlang distribution messages | Application-defined | **Exposed** (stock OTP 27 and 28) |
| BEAM link, `transport tcp` | Network, anyone on the path | Erlang distribution messages | Application-defined | **No encryption at all** |
| EPMD | Network, anyone on the path | Node names and ports | Short | No encryption (names are not secret) |
| TRUST session token | Inside the TRUST link | Reconnect without a new handshake | 300 s by default | As its link |
| TEMPUS producer token | Gossiped to every admitted peer | Admission (authenticity, not secrecy) | Minutes (`nbf` to `exp`) | Not applicable: public, and a forgery needs the producer key before `exp` |
| TEMPUS identity keys (ML-KEM-1024) and the producer's key (ML-DSA-87) | Public keys are gossiped (a peer's) or configured (the producer's) | Authenticity of peers and tokens | Identity: the install's life. Producer key: until rotation | Not a secrecy risk, and both algorithms are post-quantum |
| BEAM-mode certificates (Ed25519, ECDSA P-256, RSA) | Sent in each BEAM-mode TLS handshake | Authenticity | Certificate validity | Not a secrecy risk; a future quantum forgery of a long-lived key is the risk (G-2) |
| Release archive checksum | Public | Integrity of a download | Each release, indefinitely | Not applicable; no signature yet (D53) |

