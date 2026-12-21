# Cryptography in BEES

**Status: written 2026-12-03, describing `main` at `cfbade3`; exposure and data lifetime added 2026-12-07 (D57); source line references brought up to date 2026-12-10, checked by `tools/check_cbom.py`; the TRUST session link over PQNoise added 2026-12-10 and put on the `(:tcp)` carrier, with PQC_encrypt's key store, 2026-12-11 (built and run by two trials, used by no node yet: section 2.3).** This page lists every cryptographic algorithm, protocol, key, token and certificate that BEES uses, where it is used, and with what parameters. It is the readable view of the machine-readable cryptographic bill of materials (CBOM), [`cbom.cdx.json`](cbom.cdx.json) (CycloneDX 1.6).

- **Facts only.** This page and the CBOM record what BEES does. Whether each item meets a given standard (for example CNSA 2.0), and the plan to change it, are kept in [PQC-Gap-Analysis](https://github.com/Silica-Language-and-Compiler/PQC-Gap-Analysis).
- **Where the cryptography comes from.** What runs in a node today is implemented and configured by BEES, through its native edge over the TLS library the programmer installs ([what-is-required-to-use.md](what-is-required-to-use.md)). The TRUST session link that will replace TRUST's TLS (section 2.3) takes its algorithms from PQC_encrypt, a Silica extension listed in `silica.bom`; PQC_encrypt's own CBOM (`contract/cbom.cdx.json` in its release) describes them, and this page says how BEES uses them. The Silica language itself provides no cryptography to BEES.
- **Keep it in step.** A change to any item below updates this page and `cbom.cdx.json` in the same commit. `python3 tools/check_cbom.py` (run by `make kit`) checks the CBOM against the TLS engine's lists, its source references and this page.

## 1. Libraries

| Library | Version | Platforms | Used for | Status |
|---|---|---|---|---|
| OpenSSL | 4.1.0 minimum, refused when older at compile time, build time and run time | macOS (Apple Silicon), Linux (AArch64, x86_64) | TLS 1.3 engine; Ed25519 and SHA-512 for TEMPUS; MD5 on Linux | Built. Installed by the programmer (D40). |

| CommonCrypto (libSystem) | System | macOS | CSPRNG; MD5 | Built |
| PQC_encrypt | The latest release: BEES pins none (`make ext`; `silica.bom` records the one last installed, 0.2.1). BEES compiles only the actors it uses, `session` and `hasher`, in a package the release's `tools/package.py` makes; TEMPUS will add `signer`. BEAM mode uses none of it | macOS (Apple Silicon); Linux (x86-64, AArch64) run by hand, no golden recorded yet | ML-KEM-1024, AES-256-GCM, SHA-512 and the PQNoise handshake and session, for the TRUST session link; its key store, which keeps a node's identity | A TRUST node built with the PQNoise link part uses it (section 2.3; `trials/n6_trust_pq`), beside the TLS link, which every other TRUST node, TEMPUS bridge and example still uses. Installed by `make ext`. The key store keeps its key-encryption keys in the login Keychain on macOS (the Security framework) and in a TPM 2.0 on Linux (tpm2-tss; a software TPM on a machine that has none). |

## 2. Protocols

### 2.1 TLS profiles

All profiles are set in `make_ctx` in `native/tls/silica_bees_tls.c` (lines 140 to 147). The engine owns no transport: ciphertext passes through memory buffers.

| | TRUST (profile 0) | TEMPUS (profile 1) | BEAM mode (profile 16) |
|---|---|---|---|
| Used for | Node-to-node RPC, SEMP default | Transient nodes: admission, membership, calls | Erlang distribution with `transport tls` |
| ALPN | `trust/1` | `tempus/1` | none (as `inet_tls_dist`) |
| Version | TLS 1.3 only | TLS 1.3 only | TLS 1.3 only |
| Key exchange groups | `X25519MLKEM768`. `X25519` is added only when a whitelist entry is in `classical_allowed_certs`, and is then accepted only from those peers (D44). | `X25519MLKEM768` only (NQ-8) | `X25519MLKEM768` preferred, `X25519` accepted from any verified peer |
| Cipher suites | `TLS_AES_256_GCM_SHA384`, `TLS_CHACHA20_POLY1305_SHA256` | same | same |
| Signature algorithms | `ed25519`, `ecdsa_secp256r1_sha256` | `ed25519` (self-signed certificate over the node's identity key) | `ed25519`, `ecdsa_secp256r1_sha256`, `rsa_pss_rsae_sha256/384/512`, `rsa_pss_pss_sha256/384/512`; security level 2 (RSA of at least 2048 bits) |
| Client certificate | Required | Required | Required |
| Peer trust | SHA-512 pin of the certificate DER plus whitelist; `cacertfile` optional (D43) | Producer token and proof of possession; a `tempus` whitelist keyed by the SHA-512 of a certificate's DER | `cacertfile` required; server name checked and sent as SNI |
| Turned off | Tickets, resumption, 0-RTT, renegotiation, compression | same | same |
| Audit | `tls_established` names the group and suite (`src/trust/dangerous_bees_tls.silica`, line 427) | `tls_established` (`src/tempus/dangerous_bees_tempus_tls.silica`, line 381) | `tls_established` |

### 2.2 Erlang distribution (BEAM mode)

| Item | Cryptography | Source |
|---|---|---|
| Cookie handshake | MD5 over the cookie and a 32-bit random challenge, as Erlang defines it | `native/src/silica_bees_beam.c` |
| `transport tls` | The handshake runs inside the BEAM-mode TLS profile above | `bees-config-file.md` |
| `transport tcp` | No encryption | `bees-config-file.md` |
| EPMD | No encryption, with either transport | `bees-config-file.md` |

### 2.3 PQNoise pqKK: the TRUST session link (beside the TLS profile; a node is built with one or the other)

`src/trust/bees_pq_link.silica` (written from `bees_pq_link.silica.in`) is the link that will take the place of TRUST's TLS profile (development-plan/semp-pqnoise.md, sections 14.5 to 14.7). A TRUST node's root unit is generated with one link part or the other (`tools/bees_trust_gen.py edge --link pq`, `src/shim/bees_trust_link_pq.part`; the TLS part is the default). The nodes of `trials/n6_trust_pq` dial and accept through the session link, with identities that came back from PQC_encrypt's key store; `trials/p2_pq_tcp` and `trials/p1_pq_link` run the link alone. Every other TRUST node, every TEMPUS bridge and every example still uses the TLS profile of section 2.1, and so does everything on Linux: PQC_encrypt keeps identities on macOS only so far.

| | PQNoise pqKK, TRUST session link |
|---|---|
| Protocol | `Noise_pqKK_MLKEM1024_AESGCM_SHA512` (Post Quantum Noise, ACM CCS 2022, over the Noise Protocol Framework), prologue `trust/2`. Implemented by PQC_encrypt's `:pqc_session`; the link reaches it by message and calls no C |
| Key exchange | ML-KEM-1024 only: each side's long-term key and one ephemeral key for each handshake. No classical key exchange |
| Record protection | AES-256-GCM, one key and one 64-bit counter for each direction; a message opens only in the order it was sealed |
| Hash | SHA-512 (the handshake hash and key derivation); also the fingerprint of a public key |
| Peer trust | pqKK: each side is given the other's ML-KEM-1024 public key in advance. The initiator's fingerprint (SHA-512 of its 1568-byte public key) goes in the clear before message 1, and the responder looks it up before any KEM work. A node's configuration gives the key of each whitelist entry and of each pinned server, and names the node's own identity by its handle in PQC_encrypt's key store and its fingerprint. Before a node starts, every fingerprint is checked against the SHA-512 of its key (the node's own key is asked of PQC_encrypt by the handle), and a pair that does not agree refuses the start. A fingerprint only finds a key: the handshake proves the holder of that key |
| When the peer is known | The initiator: when the handshake finishes. The responder: only when the first transport message opens. Until then the responder's link tells TRUST nothing of the connection, so nothing TRUST does (a timeout, a suspicion count) can be charged to a fingerprint that was only presented |
| Handshake payloads | Empty in both messages (message 1's would not be authenticated and could be replayed) |
| Wire | Frames of a 2-byte length and up to 65,535 bytes: frame 1 the fingerprint and message 1, frame 2 message 2, then one sealed message in each frame. A TRUST frame is cut into plaintexts of at most 65,519 bytes |
| Refusals | An unlisted fingerprint, a handshake or transport message the engine refuses, a connection beyond the 16 a node holds at one time (PQC_encrypt sets no limit, so the node does), and a handshake that is not finished in time (`pq_unknown_peer`, `pq_refused`, `pq_slots_full`, `pq_handshake_timeout` in the audit) each close the connection; the session's keys are forgotten on every path |
| Random bytes | From the platform's source inside PQC_encrypt, each handshake's passed through SEEC (encrypted under a long-term AES-256 key kept for nothing else) |

## 3. Algorithms

| Algorithm | Parameters | Where it is used | Source |
|---|---|---|---|
| X25519MLKEM768 | Hybrid of X25519 and ML-KEM-768; IANA TLS group 0x11EC | TLS key exchange, all three profiles | `silica_bees_tls.c:146` |
| ML-KEM-768 | FIPS 203, parameter set 768 | Post-quantum half of X25519MLKEM768 | `silica_bees_tls.c:146` |
| ML-KEM-1024 | FIPS 203, parameter set 1024 | The TRUST session link (section 2.3): long-term and ephemeral keys of pqKK. Nodes built with the PQNoise link part (trials only so far) | `src/trust/bees_pq_link.silica.in:5`; PQC_encrypt `lib/kem/pqc_mlkem1024.silica` |
| X25519 | Curve25519 | Classical half of the hybrid; alone for D44 peers and BEAM-mode peers | `silica_bees_tls.c:146` |
| AES-256-GCM | 256-bit key | TLS records (`TLS_AES_256_GCM_SHA384`); the TRUST session link's transport messages (section 2.3; nodes built with the PQNoise link part, trials only so far); the wrapping of identities at rest in PQC_encrypt's key store (macOS) | `silica_bees_tls.c:143`; PQC_encrypt `lib/cipher/pqc_aes256_gcm.silica`, `lib/store/pqc_key_wrap.silica` |
| ChaCha20-Poly1305 | 256-bit key | TLS records (`TLS_CHACHA20_POLY1305_SHA256`) | `silica_bees_tls.c:143` |
| SHA-256 | | ChaCha20 suite key schedule; `ecdsa_secp256r1_sha256`; `rsa_pss_*_sha256`; release checksum | `silica_bees_tls.c:143, 147`; `release.yml:77` |
| SHA-384 | | AES-256-GCM suite key schedule; `rsa_pss_*_sha384` | `silica_bees_tls.c:143, 73` |
| SHA-512 | | TRUST peer identity; TEMPUS `peer_id`; `rsa_pss_*_sha512`; the PQNoise handshake hash and the fingerprint of an ML-KEM-1024 public key (section 2.3, trials only so far) | `silica_bees_tls.c:365`; `silica_bees_tempus.c:70`; PQC_encrypt `lib/hash/pqc_sha512.silica` |
| Ed25519 | | TLS certificates and signatures; TEMPUS identity keys, producer tokens, proof of possession | `silica_bees_tls.c:147, 383`; `silica_bees_tempus.c:26, 41, 58` |
| ECDSA P-256 with SHA-256 | secp256r1 | TLS certificates and signatures | `silica_bees_tls.c:147` |
| RSASSA-PSS | Keys of at least 2048 bits; SHA-256/384/512 | BEAM-mode TLS only (PKCS#1 v1.5 not accepted) | `silica_bees_tls.c:73, 140` |
| MD5 | | BEAM-mode cookie digest only | `silica_bees_beam.c:88`; `native/*/bees_platform_md5.c` |
| Platform CSPRNG | macOS: `CCRandomGenerateBytes`; Linux: `getrandom(2)`, no `/dev/urandom` fallback | Tokens, nonces, challenges, keys | `native/*/bees_platform_random.c` |

## 4. Keys, tokens and identities

| Item | Algorithm | Size | Lifetime and handling | Source |
|---|---|---|---|---|
| TRUST session token | Platform CSPRNG | 48 bytes by default (32 to 64) | One per peer fingerprint; memory only; TTL 300 s by default (10 to 3600 s); compared in constant time; revoked on quarantine | `silica_bees_trust.c`; `inter-nodal-modes.md` §3.5 |
| TRUST peer identity | SHA-512 of the certificate DER (D11) | 64 bytes | Whitelist key and client-side pin | `silica_bees_tls.c:365` |
| TRUST session-link identity (section 2.3) | ML-KEM-1024 key pair, with an AES-256 key for SEEC | 1568-byte public key; 32-byte SEEC key | Made in PQC_encrypt and held only there, by handle; BEES never has the private part. PQC_encrypt's key store keeps it: on macOS in the file `pqc_keys.sildat` in the program's working directory, as its 96 bytes of seed wrapped with AES-256-GCM under the key of the next row; on Linux the same file, under a key held in a TPM 2.0. After a restart a node finds its identity again by its handle. A node's identity is made by a provisioning run of its own program (`trust_new_identity`) and named in its configuration by its handle and its fingerprint. Trials only so far | `src/shim/bees_trust_link_pq.part.in`, `trials/p2_pq_tcp/dangerous_main.silica.in`; PQC_encrypt `lib/actors/pqc_session.silica` |
| PQC_encrypt key store key-encryption key | AES-256 | 256-bit | macOS: made by PQC_encrypt's platform wrapper from `SecRandomCopyBytes` and kept as an item of the login Keychain, which belongs to the program that made it. Linux: made from `getrandom` and kept in an NV index of a TPM 2.0, read with the owner's empty authorization, so any process that may open the TPM can read it. One for each generation of the store. Forgetting an identity wraps the others under a new key and destroys the old one. BEES neither makes nor reads it | PQC_encrypt `lib/store/pqc_key_wrap.silica`, `platforms/macos-applesilicon/dangerous_exposure_source/platform_key/silica_pqc_platform_key.c`, `platforms/linux/dangerous_exposure_source/platform_key/silica_pqc_platform_key.c`, `docs/key-store.md` |
| TEMPUS identity key pair | Ed25519 | 32-byte keys | Made on first run, stored by the application | `silica_bees_tempus.c`; `tempus-design.md` |
| TEMPUS `peer_id` | SHA-512 of the 32-byte public key (OQ-8) | 64 bytes | Node identifier | `tempus-design.md` |
| TEMPUS producer token | Ed25519 signature over an ETF map of five fields (OQ-7) | 64-byte signature | Normally a few minutes; pinned by `kid`; rotation by configuration (`key_rotated`, OQ-10); the format has no algorithm field | `tempus-design.md` |
| TEMPUS proof of possession | Ed25519 signature over `nonce ‖ token` | 32-byte nonces, both directions | Every connection (OQ-9) | `tempus-design.md` |
| BEAM-mode challenge | Platform CSPRNG | 32 bits | One per handshake | `silica_bees_beam.c:72` |

## 5. Certificates

BEES ships no production certificates. The deployment provides them. The trials use test certificates from `tools/bees_test_certs.sh`, `tools/bees_tempus_certs.py` and `tools/bees_beam_tls_certs.py`.

| Certificate | Key types accepted | Trust |
|---|---|---|
| TRUST node | Ed25519, ECDSA P-256 | SHA-512 pin and whitelist; CA optional (D43) |
| TEMPUS node | Ed25519, self-signed over the identity key | Producer token and proof of possession; `tempus` whitelist (SHA-512 of the certificate DER) |
| BEAM-mode node and CA | Ed25519, ECDSA P-256, RSA of at least 2048 bits (RSA-PSS signatures) | `cacertfile` only, no system store |

## 6. Distribution of BEES itself

| Item | Cryptography | Source |
|---|---|---|
| Release archive `project-bees.zip` | SHA-256 checksum file; no signature | `.github/workflows/release.yml:77` |

## 7. Owners

| Surface | Owner |
|---|---|
| TLS profiles (`native/tls`, the TLS links) | Not yet named |
| The TRUST session link (`src/trust/bees_pq_link.silica.in`) and the PQC_encrypt release in `silica.bom` | Not yet named |
| TEMPUS token and identity formats | Not yet named |
| Test PKI (`tools/*certs*`) | Not yet named |
| Release integrity (`release.yml`) | Not yet named |
| This page and `cbom.cdx.json` | Not yet named |

## 8. Exposure and data lifetime

Exposure says who can observe or reach the item. Data lifetime says how long what it protects may need to stay secret or
authentic. A long data lifetime over a classical key exchange is open to harvest-now-decrypt-later: traffic recorded today
can be decrypted once a quantum computer can break the classical group.

| Surface | Exposure | What it protects | Data lifetime | Harvest-now-decrypt-later |
|---|---|---|---|---|
| TRUST link, `X25519MLKEM768` | Network, between nodes | RPC arguments and results | Application-defined; may be years | Protected (hybrid) |
| TRUST link, `X25519` to a D44 peer | Network, between nodes | RPC arguments and results | Application-defined; may be years | **Exposed** for those peers |
| TRUST session link over PQNoise (section 2.3; a node built with the PQNoise link part) | Network, between nodes | RPC arguments and results | Application-defined; may be years | Protected (ML-KEM-1024 only) |
| TEMPUS link | Network, any admitted peer | Descriptors (public), calls between tempus nodes and to bridges | Descriptors: none (public). Calls: application-defined | Protected (hybrid only, NQ-8) |
| BEAM link, `transport tls`, hybrid | Network, between nodes | Erlang distribution messages | Application-defined | Protected |
| BEAM link, `transport tls`, `X25519` | Network, between nodes | Erlang distribution messages | Application-defined | **Exposed** (stock OTP 27 and 28) |
| BEAM link, `transport tcp` | Network, anyone on the path | Erlang distribution messages | Application-defined | **No encryption at all** |
| EPMD | Network, anyone on the path | Node names and ports | Short | No encryption (names are not secret) |
| TRUST session token | Inside the TRUST link | Reconnect without a new handshake | 300 s by default | As its link |
| TEMPUS producer token | Gossiped to every admitted peer | Admission (authenticity, not secrecy) | Minutes (`nbf` to `exp`) | Not applicable: public, and a forgery needs the producer key before `exp` |
| TEMPUS identity and producer keys (Ed25519) | Public keys are gossiped | Authenticity of peers and tokens | Identity: the install's life. Producer key: until rotation | Not a secrecy risk; a future quantum forgery of a long-lived key is the risk (G-2) |
| Certificates (Ed25519, ECDSA P-256, RSA) | Sent in each handshake | Authenticity | Certificate validity; unbounded in pins-only mode (D43) | Not a secrecy risk; forgery risk as above |
| Release archive checksum | Public | Integrity of a download | Each release, indefinitely | Not applicable; no signature yet (D53) |

