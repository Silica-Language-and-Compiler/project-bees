# SEMP over PQNoise: TRUST and TEMPUS without TLS

> **Note, 2026-12-22.** This file is the design record, kept as written and added to in date order. The status line below was
> true on 2026-12-10 and is not true now: the design is built (roadmap D60). TRUST runs over PQNoise pqKK and TEMPUS over
> PQNoise pqIK, both through PQC_encrypt, with no TLS, and BEES floats to the latest PQC_encrypt release. Sections 1 to 13 say
> what was planned. Section 14.12 says what was built, with the table of `tempus/1` against `tempus/2`. The current facts are in
> [contract/bees-specification.md](../contract/bees-specification.md) sections 5.5, 6, 8.3 and 8.4 and in [contract/cryptography.md](../contract/cryptography.md).

**Status: design and plan, 2026-12-10, for the owner's review. Nothing is built.** A plain-language explanation for
non-cryptographers: [documents/pqnoise.md](../documents/pqnoise.md).
Decision D58 (2026-12-10, owner): TRUST and TEMPUS stop using TLS. They run over PQNoise sessions built from
[PQC_encrypt](../../PQC_encrypt), the pure-Silica CNSA 2.0 extension (ML-KEM-1024, ML-DSA-87, AES-256-GCM, SHA-384/512,
HKDF). **BEAM mode is not changed**: it keeps OpenSSL TLS (profile 16), because it must interoperate with stock Erlang/OTP
(the BEAM-mode rule).

This replaces, for SEMP only, the TLS parts of D40, D41, D43, D44, D51 and D52 (section 9).

---

## 1. Why

- **Post-quantum by construction.** Every key exchange is ML-KEM-1024 and every signature ML-DSA-87. There is no classical
  group to negotiate, so no downgrade, no hybrid, and no profile to choose for SEMP.
- **One implementation on every device.** PQC_encrypt runs on macOS, Linux and the NUCLEO-L476RG (and partly on the
  ESP32-S3). The boards can then be full SEMP peers with ML-KEM, which Mbed TLS cannot offer (D41, D54). The classical
  exceptions for boards (D41, D44) go away for SEMP. *(2026-12-19: not so. PQC_encrypt does not support the two
  boards, and boards too small for it are not handled: D59, section 14.9.)*
- **BEES owns its cryptography (D55)** in Silica instead of in C over OpenSSL. The TLS native edge shrinks to BEAM mode
  only.
- **A published, analysed handshake.** PQNoise (Angel, Dowling, Hülsing, Schwabe, Weber, CCS 2022) proves its patterns
  in the fACCE model. PQC_encrypt has already adopted its pqKK pattern exactly (`docs/partner-protocol.md`).

## 2. What PQC_encrypt has and has not yet

| Piece | State (PQC_encrypt `main` 9d53ad6, 2026-12-10) |
|---|---|
| ML-KEM-1024, ML-DSA-87, AES-256-GCM, AES block, SHA-384/512, HMAC, HKDF | Done; NIST ACVP vectors pass on macOS and Linux AArch64 |
| Actors (`:pqc_kem`, `:pqc_key_deriver`, `:pqc_cipher`, `:pqc_signer`, `:pqc_hasher`), keys kept by handle | Done |
| `random_bytes` (Silica CSPRNG built-in) | Done in Silica; key-grade on the ESP32-S3 not yet (its item 23) |
| **pqKK handshake, session actor, message formats** | **Designed, not written** (partner-protocol "Order of work", step 2) |
| Hosted link pack (`boards/hosted/`, TCP) | Not written (step 3) |
| Linux x86-64 build | Not built yet |
| Compiler | Needs Silica `main` at or after 57135acaf6 (`silica-999890` or newer) |

So SEMP cannot switch until PQC_encrypt's handshake and session exist. Stage 1 below is that work.

## 3. The channel

### 3.1 Protocol names

Each mode hashes its own protocol name, so a TRUST session can never be mistaken for a TEMPUS one (what ALPN did):

| Mode | Noise protocol name | Pattern |
|---|---|---|
| TRUST | `Noise_pqKK_MLKEM1024_AESGCM_SHA512` with prologue `trust/2` | pqKK |
| TEMPUS | `Noise_pqIK_MLKEM1024_AESGCM_SHA512` with prologue `tempus/2` | pqIK (**decided 2026-12-10, owner**) |

### 3.2 TRUST: pqKK

TRUST peers are configured in advance (whitelist and pins), which is exactly what pqKK needs: each side knows the other's
long-term ML-KEM-1024 public key before the first message.

```
pqKK:  -> s   <- s   ...   -> skem, e   <- ekem, skem
```

- One round trip, about 3.2 KB each way.
- The initiator's identity travels in the clear in the first link frame (pqKK carries none), and the responder looks it up
  in its whitelist. An identity that is not listed is closed before any KEM work.
- **The responder treats the initiator as authenticated only after the first transport message decrypts** (PQNoise
  table 2, stage 3). The TRUST request frame is that message, so nothing changes in TRUST's order: the request is read,
  and only then checked against the whitelist spec.

### 3.3 TEMPUS: pqIK (decided 2026-12-10)

A TEMPUS caller knows the callee's key from its gossiped descriptor, but the callee does not know an edge in advance: any
peer with a valid producer token may call. Two ways:

- **pqIK** (PQNoise figure 2): the initiator sends its long-term key **encrypted** in message 1, after encapsulating to the
  responder's key. The responder decrypts it, then checks it against the producer token that follows. The caller's
  identity is hidden from eavesdroppers. Same KEM count as pqKK, one round trip.
- **pqKK with the key in the clear**, as TRUST does. Simpler (one pattern for SEMP), but anyone watching sees which edge
  calls which.

**Decided 2026-12-10 (owner): pqIK.** Checked against the paper (CCS 2022, cryptojedi.org/papers/pqnoise-20220519.pdf):

- Figure 2: `pqIK:  <- s  ...  -> skem, e, s   <- ekem, skem`, and `pqKK:  -> s  <- s  ...  -> skem, e   <- ekem, skem`.
- Algorithm 19: in message 1 the initiator encapsulates to the responder's static key, mixes that secret in, and then
  sends its ephemeral public key, its static public key and the payload **encrypted** under the resulting key.
- Table 2: pqIK has the same authentication as pqKK. The responder is authenticated to the initiator at stage 2, the
  initiator to the responder only at stage 3 (its first transport message). Confidentiality reaches stage 2.
- The paper's section 2.4 says the I patterns are for an initiator whose key is not known in advance and that "does not
  require anonymity": the initiator's key is hidden from eavesdroppers and from anyone without the responder's private
  key, but if the responder's long-term key is stolen later, recorded first messages show which callers it had (as in
  classical Noise IK). Fully forward-secret identity hiding would need pqXK or pqXX (one more message).
- The message-1 payload is protected only by the responder's static key: it has no forward secrecy, and it is not
  authenticated, so anyone can replay a captured one or forge a new one (Table 2: initiator authenticity only at stage
  3). TEMPUS therefore puts only the producer token there (public anyway), never the request, and admits nothing before
  stage 3 (section 12.5).
- The paper instantiates its KEMs with Kyber-768; its proofs are generic over an IND-CCA KEM, so ML-KEM-1024 fits them.

**Why not pqKK with a key from the app's producer.** pqKK needs the responder to know the caller's key before message 1.
A key shared by every install of an app would be one private key in every copy of the app, extractable from any of them,
and every install would have the same identity (no per-device `peer_id`, revocation or suspicion). A key per install
would have to be distributed to every tempus node in advance, which gossip with short-lived tokens cannot do. Sending
the caller's key and token in the clear just before the handshake works, but it gives up the caller's privacy and gains
nothing: pqIK does the same KEM work and carries the same key encrypted.

### 3.4 Transport

- After the handshake, Noise `Split` gives one AES-256-GCM key per direction, nonces from a 64-bit counter.
- A Noise transport message is at most 65535 bytes. BEES's frames (4-byte length and one ETF map) can be up to the
  configured frame cap, so the session cuts a BEES frame into Noise messages and joins them on the other side. The cap
  checks (`wireframe@unframe`, D47) run on the joined frame, as today.
- TCP delivers in order, so counters are implicit and a message that fails to decrypt ends the connection silently, the
  same silence as any TRUST refusal.
- One request per connection stays (TRUST, TEMPUS); multiplexed TRUST sessions run inside one Noise session.

### 3.5 SEEC

pqKK's protection against bad randomness uses PRP-SEEC (PQNoise appendix E): every random input of a key generation or
encapsulation is first encrypted under a long-term AES-256 key that the node keeps for nothing else. PQC_encrypt now
exports the AES-256 block function this needs. Each node gets a SEEC key with its identity, from the application, like
the other keys (section 4).

## 4. Identities

| | Today (TLS) | With PQNoise |
|---|---|---|
| TRUST node identity | X.509 certificate (Ed25519 or ECDSA P-256) and key; FP = SHA-512 of the certificate DER (D11) | ML-KEM-1024 key pair; **FP = SHA-512 of the 1568-byte public key** |
| TRUST whitelist entry | certificate file, its FP, spec, D44 marker | the peer's ML-KEM public key (file), its FP, spec. No classical marker |
| TRUST client pins | certificate per address | ML-KEM public key per address |
| TEMPUS identity | Ed25519 key pair, self-signed certificate; `peer_id` = SHA-512 of the 32-byte key | ML-KEM-1024 key pair; **`peer_id` = SHA-512 of the 1568-byte public key** |
| TEMPUS proof of possession | Ed25519 signature of `nonce \|\| token` | **Gone**: decapsulating in the handshake proves the key; the token's `sub` is the ML-KEM public key, and admission checks that it is the key the handshake used |
| TEMPUS producer token | Ed25519 signature | **ML-DSA-87** signature (4627 bytes); `{kid, pub}` of the producer is an ML-DSA-87 key |
| Per-node secrets the application passes | certificate and key files | ML-KEM-1024 private key, SEEC key (and, for a producer, its ML-DSA-87 private key) |

No certificates are left in SEMP. Keys stay inside PQC_encrypt's actors by handle: BEES passes the application's key bytes
once (`:pqc_keep_secret` and the KEM key import) and works by handle after that.

Sizes this changes in TEMPUS (tempus-design.md §5 and §8): `pub` 32 → 1568 bytes, token up to about 6.5 KB (4627-byte
signature, payload with a 1568-byte `sub`), descriptor about 8.5 KB, so the frame ceiling must rise (about 1 MiB for 64
entries; D52's analysis carries over with these numbers). The `pop_challenge` and `pop_response` frames are removed.

## 5. What happens to the code

| Area | Change |
|---|---|
| `src/trust` | `dangerous_bees_tls.silica` (the TRUST TLS link) is replaced by a session link over PQC_encrypt; `bees_trust_link*.part` dial and accept through it. Fingerprints come from `:pqc_hasher` |
| `src/tempus` | `dangerous_bees_tempus_tls.silica` replaced likewise; admission (`bees_tempus_admit`, `dangerous_bees_tempus_verify`) checks ML-DSA-87 tokens through `:pqc_signer` and drops proof of possession |
| `native/tempus` | Retired: Ed25519, SHA-512 and the wall clock move out (the clock stays somewhere native until Silica has one) |
| `native/tls` | Kept for **BEAM mode only** (profile 16); profiles 0 and 1 removed |
| `native/trust` | Session tokens use `random_bytes`; what remains native is reviewed |
| Config records | TRUST: `tls` paths become `{ kem_key_file, seec_key_file }`; peers carry KEM public-key files; TEMPUS likewise, plus the producer's ML-DSA key |
| Tools | `bees_test_certs.sh`, `bees_tempus_certs.py` become key generators (ML-KEM-1024, ML-DSA-87) |
| Example TEMPUS clients (Swift, Rust, Python, Kotlin, C#, Silica) | Each needs PQNoise pqIK/pqKK with ML-KEM-1024, AES-256-GCM and SHA-512 in its language (section 6) |
| Trials | Every TRUST and TEMPUS trial's goldens change (audit lines, sizes); `n4_trust_tls` and the TLS-specific trials are rewritten |

## 6. The clients in other languages

TEMPUS has wire-compatible clients and nodes in five other languages. Each needs ML-KEM-1024 and the Noise state machine
(small: a few hundred lines). Where ML-KEM-1024 comes from:

| Language | ML-KEM-1024 / ML-DSA-87 source | Note |
|---|---|---|
| Rust | `ml-kem` / `ml-dsa` crates (RustCrypto), or Clatter for the Noise part | Clatter names ML-KEM-1024; unaudited |
| Python | `cryptography` (pyca) if its installed version has ML-KEM; otherwise a binding | to check |
| Kotlin / Java | JDK 24+ (JEP 496 ML-KEM, JEP 497 ML-DSA) | JDK floor rises to 24 |
| C# | .NET 10 `MLKem`, `MLDsa` | `MLKem.IsSupported` was false on the test host (needs OpenSSL 3.5+ under it) |
| Swift | CryptoKit (macOS 26 / iOS 26: `MLKEM1024`, `MLDSA87`) | OS floor rises to 26 |

None of these is fetched or installed without the owner's approval.

## 7. Interoperability test

PQC_encrypt's design requires testing the handshake against an independent implementation, not only against itself: the
PQNoise authors' Go code (a `nyquist` extension) or Clatter (Rust). The Rust TEMPUS client using Clatter would give BEES
that independent check for free, if Clatter supports AES-GCM and SHA-512 with ML-KEM-1024 (to be checked).

## 8. Plan

| Stage | Where | Work | Done when |
|---|---|---|---|
| **0. Spikes** | BEES | (a) time ML-KEM-1024 keygen/encaps/decaps and a full pqKK on macOS and Linux with the hosted package (one handshake per TRUST call today, so the call rate depends on it); (b) check BEES's compiler against PQC_encrypt's floor (999890+); (c) check Clatter / nyquist for the exact suite | numbers recorded; go or no-go on one handshake per call |
| **1. Handshake and session** | PQC_encrypt | pqKK and pqIK, the session actor, framing up to 65535, SEEC; hosted TCP link; tested Mac ↔ Linux and against Clatter or the Go implementation | its partner-protocol steps 1–3 done |
| **2. Keys and config** | BEES | Key formats, the config records (D46 checks), the key tools; identities by ML-KEM key; FP and `peer_id` from the public key | tool tests pass |
| **3. TRUST over PQNoise** | BEES | The TRUST session link; whitelist and pins by KEM key; drop profile 0 from `native/tls`; TRUST trials re-recorded on 3 platforms | TRUST trials pass on macOS and Linux |
| **4. TEMPUS over PQNoise** | BEES | The TEMPUS session link; ML-DSA-87 tokens; no proof-of-possession frames; new bounds; drop profile 1 and `native/tempus` | TEMPUS trials pass |
| **5. Clients** | BEES | The five language libraries and the Silica client; c2/c6–c20 trials | every client's tests and trials pass |
| **6. Boards** | both | A NUCLEO-L476RG (later ESP32-S3) as a TRUST or TEMPUS peer over UART or Wi-Fi, through PQC_encrypt's board packs | a board completes a TRUST call. **Withdrawn 2026-12-19 (D59, section 14.9)** |
| **7. Records** | both | CBOM and cryptography.md, decisions, the PQC gap analysis redone (most of G-1, G-2, G-5 close for SEMP) | — |

Stage 0 can start now. Stages 2 onward wait for stage 1, except the key tools and config shapes, which can be designed in
parallel.

## 8a. Stage 0 results (2026-12-10)

PQC_encrypt 9d53ad6, built with the latest Silica release (`silica-999888-macos-applesilicon`,
`silica-999923-linux-x86_64`), hosted, no hardware acceleration. Microseconds, medians (min to max):

| Operation | macOS, Apple Silicon | Linux x86-64 (aalang.org, 2 shared cores) |
|---|---|---|
| ML-KEM-1024 keygen | 809 (792–883) | 3060 (1762–3619) |
| ML-KEM-1024 encaps | 957 (949–1007) | 3928 (2080–4272) |
| ML-KEM-1024 decaps | 1230 (1225–1294) | 4585 (3280–5496) |
| ML-DSA-87 keygen | 2681 (2609–2819) | 9647 (9378–10707) |
| ML-DSA-87 sign (7 KB message) | 17777 (17632–18409) | 59022 (57786–76186) |
| ML-DSA-87 verify (7 KB message) | 3033 (3011–3154) | 10539 (10160–13498) |

- **pqKK CPU per handshake** (KEM work only): initiator about 4.2 ms on macOS and 16 ms on that Linux host; responder
  about 3.1 ms and 12 ms. **One handshake per TRUST call is affordable** (Q3): it is small against TRUST's present rate
  of about 40 calls per second (D45), though a small Linux host spends most of a core on handshakes near 50 per second.
- **TEMPUS gossip is the real cost.** Every gossiped descriptor is admitted only after its token verifies (OQ-4). With
  ML-DSA-87 a 64-entry shuffle is 64 verifications: about 0.2 s on macOS and 0.7 s on that Linux host, per shuffle and
  per store. TEMPUS will need a cache of verified tokens (a token is re-verified only when it changes) or a smaller
  `shuffle_length`; stage 4 must decide.
- Signing (18 ms / 59 ms) happens only at the producer, once per token.
- PQC_encrypt built and ran on Linux x86-64 for the first time, with no change.
- BEES `n1_limits` passes with `silica-999888` on macOS. `tools/silica.generation` still records 999899 (macOS) and
  999934 (Linux x86-64); moving BEES to the newer generation is a separate step with a full trial run.
- Independent implementation (spike c): **Clatter** (Rust, MIT, unaudited) has pqKK and pqIK, ML-KEM-1024 (RustCrypto
  `ml-kem`), AES-GCM and SHA-512, and the same protocol-name convention; nothing in it tests this exact suite, no PQ test
  vectors exist, and its v3.0 may change the API. The PQNoise authors' Go code was not found in readable form. The paper's
  figure 2 (the exact pqKK and pqIK lines) still has to be checked by hand.

## 9. Decisions this changes

| Decision | Becomes |
|---|---|
| D40 (OpenSSL / Mbed TLS per platform) | Holds for **BEAM mode only**. SEMP uses PQC_encrypt on every platform |
| D41, D44 (classical X25519 for boards, per-peer opt-in) | Retired for SEMP when stage 3 lands: boards do ML-KEM through PQC_encrypt |
| D43 (pins only) | Kept in spirit: trust is the SHA-512 of the peer's ML-KEM public key plus the whitelist; there is no CA at all |
| D51 (`tls_profile`) | Applies to **BEAM mode only** (`beam_default`, `cnsa1`); SEMP has one fixed suite |
| D52 (TEMPUS SPKI agility) | Superseded: TEMPUS identities are ML-KEM-1024 keys, the producer key ML-DSA-87; the protocol name versions the suite |
| D54 (boards on Mbed TLS) | Mbed TLS matters only for BEAM mode on a board, which BEES does not plan; the Mbed TLS inquiry is no longer needed for SEMP |
| D56 (BEAM per-peer classical opt-in) | Unchanged |

## 10. Open questions for the owner

1. ~~Q1, TEMPUS pattern~~: **pqIK, decided 2026-12-10** (section 3.3).
2. ~~Q2~~: **stage 1 is built in PQC_encrypt, by the session working there (owner, 2026-12-10)**; BEES's requirements are section 11.
3. ~~Q3~~: **answered by stage 0:** one handshake per call is affordable (section 8a); TRUST keeps connect-call-close.
4. **Q4, client platform floors:** JDK 24+, .NET 10 with OpenSSL 3.5+, macOS/iOS 26 for the Swift client: acceptable?

---

## 11. What BEES needs from PQC_encrypt (requirements for stage 1)

The handshake and session are written in PQC_encrypt (owner, 2026-12-10). For BEES to use them:

| # | Requirement | Why |
|---|---|---|
| R1 | **No fixed link.** The handshake and session take bytes and give bytes (or work over a link actor the caller supplies). Noise messages up to 65535 bytes. Not tied to `:pqc_link` or its 4096-byte frame. | BEES owns its transports (`(:tcp)` carrier, resolver, budgets, listeners) and its frames are larger than 4 KiB. |
| R2 | **Separate from the controller role.** No enrollment, trust-list or controller-command step is required to run a handshake. | BEES has its own trust model (whitelists, pins, producer tokens). |
| R3 | **Import a long-term ML-KEM-1024 key from its 64-byte seed** (FIPS 203 `d‖z`), kept by handle, answering with the 1568-byte encapsulation key. Today `:pqc_kem` only makes new keys. | A node's identity must survive restarts; the application stores it and passes it at boot (as TEMPUS already does for its identity key). |
| R4 | **Import a SEEC key** (32 bytes) by handle, used for every random input of that node's handshakes. | PRP-SEEC (paper appendix E; section 3.5). |
| R5 | **pqKK and pqIK**, each with a caller-given prologue (`trust/2`, `tempus/2`). After message 1 of pqIK the responder learns the initiator's static key **before** it answers, so it can refuse an unknown or unauthorised key without further KEM work. | TRUST and TEMPUS (section 3). |
| R6 | **The payload of pqIK message 1** is available to the responder with the initiator's key (TEMPUS puts the producer token there), and the session reports when the initiator is authenticated (stage 3: its first transport message decrypted). | TEMPUS admission; nothing acts before stage 3. |
| R7 | **A check of an encapsulation key** (FIPS 203 section 7.2, the modulus check) as its own operation. | BEES checks configured peer keys at boot, not at the first dial. |
| R8 | **Session end forgets every key** of that session (both directions, the handshake state). | One request per connection: thousands of short sessions. |

### 11.1 Who owns what (agreed with PQC_encrypt, 2026-12-10)

| # | PQC_encrypt changes | BEES keeps |
|---|---|---|
| R1 | Handshake and session take and give bytes only, accept Noise's full message size (65535), refuse anything longer | Its own transport, framing, and splitting of larger data into Noise messages |
| R2 | Handshake and session work alone, with no trust list or enrollment behind them | Deciding whom to trust (whitelist, pins, producer tokens) |
| R3 | A new request on the key-keeping actor: load an ML-KEM-1024 key from its 64-byte seed | Storing the seed safely (the application) and where it came from |
| R4 | A new request of the same shape for the SEEC key | Storing that key safely (the application) |
| R5 | Hash the prologue in as Noise specifies | Supplying the same prologue bytes on both sides (`trust/2`, `tempus/2`) |
| R6 | Carry a payload in every handshake message, and hand the decrypted one to the reader | **Replay protection for the token it puts in pqIK message 1** (12.5) |
| R7 | The FIPS 203 key check as its own request | Calling it when a key first arrives: at boot for configured keys, and when a gossiped descriptor's key is first seen |
| R8 | One request that removes both directions' keys, counters and leftover handshake state | Calling it when a connection ends, on every path |

## 12. Stage 2: keys, configuration and tools

> **2026-12-11: for TRUST, 12.1, 12.2 and 12.4 are replaced by 14.6 and 14.7.** They were written for a seed that the
> application's tooling makes and BEES passes in. PQC_encrypt makes identities itself and lets no secret in or out, so:
> no configuration holds a seed or a SEEC key; a node's configuration names its identity by its handle in PQC_encrypt's
> key store and its fingerprint, and gives each peer's public key; identities are made by a provisioning run of the node
> (`trust_new_identity`), so no key tool is written. Until TLS leaves TRUST the keys are passed beside today's record
> (14.7); the record below, without `kem_seed` and `seec_key` and with the node's `id` and `fp`, is what step 4 writes.
> 12.3 (TEMPUS) and 12.5 stand, with the same change to the identity.

### 12.1 Key material

| Item | Form BEES receives | Size | Made by |
|---|---|---|---|
| Node identity, private | ML-KEM-1024 seed `d‖z` (FIPS 203 permits storing the seed) | 64 bytes | the application's tooling |
| Node identity, public | ML-KEM-1024 encapsulation key | 1568 bytes | derived from the seed |
| SEEC key | random bytes, used only for SEEC | 32 bytes | the application's tooling |
| Fingerprint (TRUST FP, TEMPUS `peer_id`) | SHA-512 of the 1568-byte encapsulation key, computed by BEES | 64 bytes | BEES |
| TEMPUS producer key, public | ML-DSA-87 public key, with its `kid` | 2592 bytes | the producer |

- **Files are the application's business (D46).** The application reads its key files and passes the bytes in the configuration record; BEES never opens a key file. The example reader (`examples/config_reader`) and the test tools use standard files: PKCS#8 "seed-only" PEM for the private key and SubjectPublicKeyInfo PEM for the public key, the forms OpenSSL 4.1 writes (`openssl genpkey -algorithm ML-KEM-1024 -provparam ml-kem.output_formats=seed-only`, checked 2026-12-10: 86-byte DER, 64-byte seed; public SPKI 1590 bytes, 1568-byte key). The SEEC key file is 32 raw bytes, base64 in PEM armour.
- **Secrets leave the record at boot.** BEES passes the seed and the SEEC key to PQC_encrypt once (R3, R4) and keeps only the handles, which are scalars. That also satisfies SD-35 (long-lived actors keep only scalars).
- **The fingerprint is of the raw key, not of a file form**, so every language computes the same value.

### 12.2 TRUST configuration record

| Today | Becomes |
|---|---|
| `tls: { ca_file, cert_file, key_file, client: { ca_file, cert_file, key_file } }` | `keys: { kem_seed: string, seec_key: string }`. The client side uses the same identity: one key per node. |
| `peers: [{ cert, classical, fp, spec }]` | `peers: [{ name: string, kem_pub: string, spec }]`. `fp` is computed by BEES; `classical` is gone (no classical path in SEMP). `name` is the label for logs. |
| `pins: [{ addr, cert, fp }]` | `pins: [{ addr: string, kem_pub: string }]` |

Checks (`bees_check_trust`), each refused with its field name: `kem_seed` exactly 64 bytes; `seec_key` exactly 32 bytes; every `kem_pub` exactly 1568 bytes and passing the FIPS 203 check (R7); two peers with the same key refused (one key per node, today's shared-certificate warning becomes a refusal); a pin's address parsed as today (D42). Nothing else in the record changes.

### 12.3 TEMPUS configuration

| Today | Becomes |
|---|---|
| Ed25519 identity key bytes and a self-signed certificate | `identity: { kem_seed, seec_key }` |
| producer `{ kid, pub }` (Ed25519) | producer `{ kid, pub }` with `pub` an ML-DSA-87 public key (2592 bytes) |
| `tempus` whitelist of certificates (bridges and sentinels) | whitelist of `kem_pub` values |

The token is signed by the producer with ML-DSA-87 and the FIPS 204 **context string `tempus/2 token`**, so a token signature can never be taken for a signature of anything else the producer signs. Its `sub` is the holder's 1568-byte encapsulation key. Layout: `<<Payload/binary, Sig:4627/binary>>`, the signature last and of fixed length, so no length field is needed.

### 12.4 Tools

| Today | Becomes |
|---|---|
| `tools/bees_test_certs.sh` (TRUST certificates) | `tools/bees_test_keys.py`: ML-KEM-1024 seed-only PEM and public PEM per test node, plus a SEEC key, made with OpenSSL 4.1's command line; writes the raw forms the trials pass |
| `tools/bees_tempus_certs.py` (Ed25519 identities, tokens) | the same tool: ML-KEM identities, an ML-DSA-87 test producer (`openssl genpkey -algorithm ML-DSA-87`) and tokens signed with `openssl pkeyutl -sign -rawin` and the context |
| `tools/bees_beam_tls_certs.py` | unchanged (BEAM mode keeps TLS) |

The tools make keys with OpenSSL, and the nodes use PQC_encrypt: a trial in stage 3 checks that PQC_encrypt derives, from each seed, the same encapsulation key OpenSSL wrote. That is an independent check of key generation for free.

### 12.5 pqIK message 1: what protects its payload, and BEES's part of R6

**From the paper's Table 2** (fACCE stages: stage 1 is message 1, initiator to responder; stage 2 is message 2; stage 3
the initiator's first transport message), for pqIK:

| Property | Holds from stage | Under which secrets uncompromised |
|---|---|---|
| Confidentiality | **1** | the responder's static key with the initiator's ephemeral or static key (`eI, sR` or `sI, sR`) |
| Confidentiality | 2 | `eI, eR` (the ephemeral keys only: forward secrecy) or `sI, eR` |
| Authenticity of the responder | 2 | `eI, sR` or `sI, sR` |
| **Authenticity of the initiator** | **3** | `sI, eR` or `sI, sR` (with SEEC; also 3 without it) |

So the payload of message 1 (stage 1):

- **is confidential from outsiders only while the responder's long-term key stays secret.** It is not forward-secret:
  forward secrecy (`eI, eR`) starts at stage 2. Anyone who later steals the responder's key can read recorded first
  messages.
- **is not authenticated at all.** Initiator authenticity is reached only at stage 3. Anyone who has the responder's
  public key (every tempus node's key is gossiped) can build a valid-looking message 1 carrying **any** static key and
  **any** token, including a real peer's public token copied from gossip, and anyone who captured a message 1 can send
  it again. A token in message 1 proves nothing about who sent it.

**The rule for BEES:** an application that puts a token in pqIK message 1 must guard against replay and forgery itself.
TEMPUS does so as follows.

1. **Admission is decided only at stage 3.** At message 1 the token is checked only as an early filter (signature by
   the current producer key, time window, `sub` equal to the static key carried in message 1, `typ`). Passing it admits
   nothing. The caller is admitted when its first transport message decrypts, which only the holder of the private key
   behind that static key can bring about. Nothing (request, cast, gossip exchange, view change, suspicion credit) acts
   on a message 1 alone.
2. **What a replay or forgery can do is cost work:** one decapsulation and two encapsulations at the responder (about
   3 ms on macOS, 12 ms on the small Linux host) and a token check (from the cache, section 13, after the first time).
   Bounded by:
   - one deadline per connection from the accept (NQ-14): a handshake that never reaches stage 3 is closed then;
   - the bound on handshakes in progress (`inflight_max`, ceiling 64), with the listener refusing beyond it;
   - a replay window: for each answered message 1, the SHA-512 of its bytes is kept until its token expires (bounded,
     oldest first); an exact repeat is closed before any KEM work. This stops only exact replays: a forger makes fresh
     first messages, which items 1 and the two bounds above handle;
   - suspicion is **not** charged to the static key named in a message 1 that never reaches stage 3, because that key
     is not proven: charging it would let a forger damage an honest peer's score. Failed handshakes are counted per
     source address instead, for rate limiting at the listener.
3. **Message 1 carries only the token**, which is public and short-lived. The request, and anything else that needs
   forward secrecy or sender authenticity, waits for the transport phase.

TRUST uses pqKK, whose message 1 carries no payload; the same deadline, in-flight bound and stage-3 rule apply.

## 13. TEMPUS: a cache of verified tokens

Stage 0 measured ML-DSA-87 verification at 3 ms (macOS) and 10.5 ms (small Linux host). Every descriptor received in gossip must verify without contact (OQ-4), so a 64-entry shuffle costs 0.2 to 0.7 s per store. Most entries in a shuffle are peers the node has already seen with the same token, so:

- **What is cached:** the SHA-512 of a token's bytes, the producer `kid` it verified under, and its `exp`. Only tokens that verified are cached; a bad token is never cached (an attacker can make unlimited distinct bad tokens, so a negative cache buys nothing).
- **Use:** a gossiped descriptor whose token hash is in the cache, under the current `kid` and not past `exp + skew`, skips the ML-DSA verification. Every other admission check still runs every time (`sub` equals the descriptor's key, `id` equals its SHA-512, `typ` equals the store's type, the time window).
- **Bounds:** at most 3 × the configured store capacity entries (ceiling 768, about 60 KB). Expired entries go first; then the oldest.
- **Rotation:** a new producer key empties the cache.
- **Where:** one holder actor per node, because the cache is a heap value and long-lived actors keep only scalars (SD-35); the store actors ask it.
- **Effect:** in steady state a peer's token changes only when it is refreshed (half its lifetime, a few minutes), so a shuffle verifies only the new or refreshed tokens.

Admission at connection time (the token in pqIK message 1) uses the same cache.

## 14. Owner's decisions of 2026-12-10 (evening), PQC_encrypt as a dependency, and the bills of materials

The owner asked for SEMP, TEMPUS, TRUST and the bridge nodes to use PQC_encrypt in place of the TLS tooling, with a
bill of materials (BOM) and a cryptographic bill of materials (CBOM) as part of the change. PQC_encrypt now has the
handshake and the session (`:pqc_session`: pqKK and pqIK, tested byte for byte against Clatter on macOS), so stage 1 of
section 8 is done there apart from the points of 14.3.

### 14.1 Decisions

| # | Question | Decision |
|---|---|---|
| 1 | PQC_encrypt lets no long-term secret in or out, and has no key store yet, so a node that is started again has a new identity. How does a BEES node keep its identity? | **Key store first.** PQC_encrypt builds its key store; BEES does not ask for a seed to be loaded. **R3 and R4 of section 11 are withdrawn** as written (they asked for import from a seed). Until the key store exists a BEES node over PQNoise has a new public key at every start, which is enough for trials and for nothing else. |
| 2 | Can the clients in other languages use the Silica implementation? | **Not in the same process:** Silica's FFI is outbound only (`silica_ffi_wrapper_specification.md`: "does not define callbacks, trampolines, exported Silica functions, or any mechanism for external code to call into Silica"). The owner's instruction for that case: **write one in each language**, as section 6 already plans. A second way exists and is not chosen: a small Silica program beside each client that does the handshake and the encryption for it over a local connection. It would reuse the one implementation, but the client's plaintext would cross a process boundary, the program exists only for macOS and Linux (no phone, no Windows), and every client would have to start and watch it. |
| 3 | BEAM mode speaks to real OTP nodes, which cannot speak PQNoise. | **BEAM mode stays on TLS** (profile 16, as today). OpenSSL and the TLS engine therefore stay in both bills for BEAM mode; TRUST, TEMPUS and the TEMPUS bridges move. |

### 14.2 What is built (branch `pqc-encrypt-pin-and-boms`)

Nothing in Silica or in PQC_encrypt was changed by BEES, and no BEES source under `src/` uses PQC_encrypt yet.

- **`silica.bom`** (new, at the top of the repository): lists `PQC_encrypt = "Silica-Language-and-Compiler/PQC_encrypt@v0.1.0"`.
  PQC_encrypt released v0.1.0 on 2026-12-10 with its own `silica.bom` and CBOM, so the silica command line can install
  it. `make ext` runs `silica install` for the listed release, which downloads the release zip into `ext/PQC_encrypt`,
  checks it against the release's SHA-256 and refuses a package without a CBOM. `ext/` is not in git. (The first form of
  this step pinned a commit and fetched it with git; the release replaced that the same day.)
- **`tools/bees_pqc.py`** (`make ext`, `make check-pqc`, `make pqc-selftest`): `check` compares what is installed with
  what `silica.bom` lists; `selftest` builds PQC_encrypt's own `session_actor_kat` and `signer_actor_kat` of the
  installed release with the compiler BEES uses, in a copy under `build/`.
- **BEES compiles the hosted package as released**, `ext/PQC_encrypt/dist/hosted` (all six actors). A package with only
  `session`, `signer` and `hasher` can be written with the release's `tools/package.py` if the size of a program ever
  matters on a hosted platform.
- **The BOM, `contract/bom.cdx.json`** (CycloneDX 1.6, as the CBOM): generated by `tools/bees_bom.py generate` and
  checked by `make kit`. Every entry is read from the file that decides it and names it (`bees:source`): the compiler
  generations, PQC_encrypt's release from `silica.bom`, the CBOM's libraries (OpenSSL's version is also compared with
  the minimum the TLS engine refuses below), and the release each example client's own build file or README names.
  PQC_encrypt's entry has scope `excluded` and says that no source uses it yet; it becomes `required`, with the files
  named, when a source under `src/` first names `PqcEncrypt@` or one of its actors.
- **The CBOM checker, `tools/check_cbom.py`:** an evidence line may now lie in the installed PQC_encrypt release
  (`pqc_encrypt:lib/...`) and is checked there as local evidence is in the tree. The CBOM itself is unchanged: it
  records facts, and BEES's cryptography has not changed yet. Each later stage changes `cbom.cdx.json` and
  `cryptography.md` in the commit that changes the cryptography (the rule of `cryptography.md`), so that after stage 4
  the TRUST and TEMPUS TLS profiles, Ed25519, X25519 and ML-KEM-768 are gone from it except where BEAM mode uses them,
  and ML-KEM-1024, ML-DSA-87, the two PQNoise patterns and the identity, SEEC and producer keys are in it. PQC_encrypt's
  own CBOM (`ext/PQC_encrypt/contract/cbom.cdx.json`) describes the algorithms; BEES's describes how BEES uses them.

### 14.3 What BEES needs from PQC_encrypt now (for the owner to pass on; BEES changes nothing there)

*PQC_encrypt answered P3 to P10 on 2026-12-12: see 14.8.*

| # | Request | Why |
|---|---|---|
| P1 | ~~The key store (decision 1)~~ | **Done on macOS: v0.1.1, 2026-12-11** (14.6). Linux and the boards keep identities in memory only so far; a TPM 2.0 wrapper and a flash carrier are PQC_encrypt's next steps there. |
| P2 | ~~A release the silica command line can install~~ | **Done: v0.1.0, 2026-12-10**, with `silica.bom` and `contract/cbom.cdx.json`. BEES installs it (14.2). |
| P3 | **The session tests on Linux** (`pqnoise_kat`, `session_actor_kat` on x86-64 and AArch64). The README says they ran on macOS only, and the release's `silica.bom` lists no `linux-x86_64` target. | BEES's trials run on all three platforms. |
| P4 | R1, R2 and R5 to R8 of section 11 are met by `:pqc_session` as its header describes it (bytes in and out, 65535-byte messages, a prologue, the payload of each message, `:pqc_session_check_peer_key`, `:pqc_forget_key`). **To confirm:** that `:pqc_handshake_accept_ik` answers with the initiator's key before any second KEM operation is done for it (R5), so an unknown key can be refused cheaply. | Refusal of unknown peers under load. |
| P5 | **An answer route that is not a registered name.** Every answer is cast to the actor registered under `reply_to`, and a name is an atom fixed when the program is built (spec 20.3.1). A node has one actor for each connection, made at run time, so BEES gives each connection a helper actor that takes a name from a fixed pool for as long as the connection lasts (14.5). A request that carried the asking actor's reference would remove the pool and its limit on connections at one time. | The pool bounds how many PQNoise connections a node holds at once, and costs one more actor for each. |

| P6 | **`silica build` cannot build a program over v0.1.1.** The release holds the module `dangerous_pqc_key_store` twice, in `lib/actors/` and in `dist/hosted/`, and the command line stops with `duplicate module name`. (v0.1.0 had no name in both places.) | BEES's own leaves are not affected: they list their units themselves. A program made with `silica init` that installs PQC_encrypt is. |
| P7 | **A request that gives an identity's public key again, and one that lists the identities the store holds.** After a restart a program has a handle and nothing else: only the answer to `:pqc_session_new_identity` ever carried the encapsulation key. | A node needs its own public key at every start (its fingerprint goes in frame 1, and peers are given the key). Today the node's configuration must hold the handle and a copy of the public key, and nothing checks that the two belong together until a handshake fails. |
| P8 | **A stated way to tell that the identities are back.** BEES uses the probe of PQC_encrypt's own `key_store_kat`: a pqKK start under the handle with an empty peer key (`:pqc_bad_key_length` when the handle names an identity, `:pqc_unknown_key` when not, `:pqc_key_store_not_ready` before). | A node must not accept or dial before its identity is there. |
| P9 | **The package for Linux as a release file.** `dist/hosted` in the release is the macOS package (its root is `dangerous_PqcEncrypt`); on Linux a program must run `tools/package.py` to write the plain one. | BEES's leaves link the modules `silica.config.lines` names (`tools/bees_pqc.py prepare`); for Linux that file has to be the Linux package's. |
| P10 | **The fingerprint with the identity, or SHA-512 as a function.** `:pqc_session_new_identity` answers with the public key; the SHA-512 of it is a second request to `:pqc_hasher`, an actor. BEES's checks of a configuration are plain functions (`bees_check_trust`), so they cannot ask an actor. | A node is given fingerprints and keys together and cannot check at boot that each fingerprint is the SHA-512 of its key (14.7). That is not a way in (the handshake proves the key), but a wrong pair is found only when a connection fails. With P10, P7 shrinks: a node needs its own fingerprint at every start, not its public key. |
| P11 | **An observation for the owner, not yet a request (2026-12-21): the engine is one actor, and it seals and opens a few hundred KiB in a second on an Apple Silicon Mac.** Seen in `trials/c2_tempus_clients`: a client sent a frame of 1 MiB, the node refused it from its length and closed, and the client's NEXT dial, 0.7 s later, ran into the node's 2 s handshake bound, because the client's engine was still sealing the frame's pieces and the new handshake's requests waited behind them. Not measured exactly (one frame of 8 KiB was opened and judged in 29 ms through `:pqc_session`, which bounds it from below at about 270 KiB/s with a token check in it; the missed bound says at most about 400 KiB/s for sealing). TEMPUS's frame ceiling is 1 MiB (64 entries are about 512 KiB). What BEES did: the link gives the engine ONE piece of a frame at a time (`src/trust/bees_pq_link.silica.in`, `tx_next`), so a link that has ended asks for nothing more and other connections' requests come between two pieces (at most one piece, 64 KiB, of delay). What stays true: a node's throughput on all its PQNoise connections together is the engine's, one core. Whether that is enough is the owner's question to put to PQC_encrypt (a faster AES-GCM, or more than one session actor); nothing in BEES depends on the answer |

### 14.4 What comes next in BEES

Stages 2 to 4 of section 8, in that order, each changing the CBOM in its own commit. What can be done before P1: the
TRUST session link and its trials with identities made at the start of each run (the trial passes each node's public key
to the other), which proves the link, the framing and the refusals. What waits for P1: configuration records that name a
node's own identity, and anything a deployment would use.

### 14.5 The TRUST session link (design, 2026-12-10; stage 3)

The link takes the place of `dangerous_bees_tls@ttls`. Upward it speaks the carrier contract exactly as the TLS link
does (`(:open, owner, address)`, `(:tx, bytes, from)`, `(:credit, n)`, `:close` in; `(:link_up, info)`, `(:rx, bytes)`,
`(:tx_credit, n)`, `(:tx_failed, why)`, `(:link_down, why)` out), so TRUST's connection actors and the node edge do not
change. Downward it owns one `(:tcp)` carrier and moves only handshake messages and sealed transport messages through
it. It calls no C: the engine is `:pqc_session`, reached by message.

**Actors.**

| Actor | Kind | What it is |
|---|---|---|
| the link | one for each connection | The reference TRUST's actors hold, and the owner of the carrier. Its messages are the carrier vocabulary and the helper's reports. |
| the helper | one for each connection | PQC_encrypt casts every answer to a registered name, and its message is PQC_encrypt's record, so the link cannot take answers itself (its message type is the carrier vocabulary). The helper's message type is that record; it holds a name for as long as the connection lasts and passes each answer to its link. |
| the slot keeper | one for each node | Starts each connection's helper under the first name of the pool that no live actor holds. Names are atoms fixed at build time (spec 20.3.1), so a node has a fixed pool of them. It keeps nothing: the registry says which names are held, and a name is free the moment its helper has ended, on whatever path. Because the keeper alone takes names, two connections never race for one. |
| the listener | one for each listening address | As `ttlsl`: owns the listening carrier and starts a link for each accepted connection. |

- *(2026-12-12: the pool is gone; a helper is not registered and the keeper counts connections. See 14.8. The bullets below describe steps 1 to 3 as first built.)*
- **The pool is the limit on PQNoise connections a node holds at one time.** A connection that finds no free name is
  closed before any KEM work, with one audit line (`pq_slots_full`). The pool's size is a build-time number of the node
  (its atoms are generated); 16 to begin with. P5 of 14.3 would remove the pool.
- A name is free again when its helper ends, which the runtime does as part of the actor's end (spec 20.3.1), so a
  connection that fails on any path gives its name back, and nobody has to tell the keeper.
- **The helper outlives its link.** PQC_encrypt's actor fails (`actor_not_found`) when it answers a name that nobody
  holds, and a failed `:pqc_session` is started again without any of its sessions. So a link that ends does not stop
  its helper: it tells it, with the handle it held. The helper asks for that handle to be forgotten, asks the same for a
  handshake whose answer was still on its way, and ends only when every forget it asked for has been answered. Found by
  the first run of the trial.

**Bytes on the wire.** Every link frame is a 2-byte length (big endian) and that many bytes.

| Frame | From | Holds |
|---|---|---|
| 1 | initiator | The initiator's fingerprint, in the clear: the SHA-512 of its 1568-byte public key (64 bytes), then pqKK message 1 (3,152 bytes with an empty payload). pqKK carries no identity, and the responder must know the initiator's key to read message 1. |
| 2 | responder | pqKK message 2 (3,168 bytes). |
| 3 and on | both | One sealed transport message each (at most 65,535 bytes: 65,519 of plaintext and the tag). |

- The responder looks the fingerprint up in its whitelist before any KEM work. One that is not listed is closed in
  silence (`pq_unknown_peer` in the audit).
- The prologue is `trust/2` on both sides. Both payloads of the handshake are empty: message 1's is not authenticated
  and can be replayed (12.5), and TRUST has nothing to put there.
- A frame TRUST hands down is cut into plaintexts of at most 65,519 bytes, each sealed on its own. What is opened goes
  upward as it comes; TRUST's own framing (`wireframe@unframe`) joins it, as it joins what a carrier delivers today, and
  the frame cap is checked on the joined frame.
- A transport message that does not open ends the connection in silence, like any TRUST refusal. The session is
  forgotten (`:pqc_forget_key`) on every path that ends a connection.

**When the peer is known.**

- The initiator: when `:pqc_handshake_finish` answers `:pqc_done`. Only then does it tell its owner `(:link_up, _)`.
- The responder: only when the first transport message opens (`:pqc_session_open` answers `:pqc_done`). It tells its
  owner `(:link_up, _)` after message 2 is written, and its first bytes upward are the initiator's fingerprint (64
  bytes), in the place where the TLS link gives the certificate's fingerprint, so the whitelist gate reads the identity
  where it reads it today. The gate acts only when the request frame has arrived, and the request frame is a transport
  message that opened, so nothing is done for an initiator that is not authenticated.

**Step 1 as built (2026-12-10).** `src/trust/bees_pq_link.silica` (written from `bees_pq_link.silica.in` by
`tools/bees_pq_gen.py`, because Silica has no type aliases and the link's message and state types are long) and
`trials/p1_pq_link`, which runs both ends in one program over PQC_encrypt's hosted package, joined by relays. Seven
scenarios: a request and a result; an unlisted fingerprint; a listed fingerprint sent by the holder of another key; a
transport message altered on the way; no helper name free, for the initiator and for the responder; a frame of 150,000
bytes cut into three sealed messages. The output is the same on every run (40 of 40), and PQC_encrypt's actor serves
all seven: no refusal disturbs it. What the trial found, besides the helper's end:

- A responder that is still waiting for its helper when frame 1 arrives must read the frame once the helper is there
  (the first form kept it and never looked again).
- A responder that gets no helper name must still close the connection it was given, or the initiator waits for ever.
- A link acts on nothing before `(:open, owner, _)`: it has no owner to tell.

Not in step 1: the `(:tcp)` carrier and the listener; the owner's receive credit (`(:credit, n)` is accepted and not
acted on); the handshake's time bound (`:timeout`); the whitelist (the trial's link accepts one initiator); TRUST's use
of the link. The link's audit lines are printed by the link itself for now; in a node the owner prints them, as with the
TLS link.

**Step 2 as built (2026-12-11)** is in 14.6, and **step 3** in 14.7, which also changes one thing said above: a
responder now tells its owner nothing, not even `(:link_up, _)`, until the initiator's first transport message has opened.

**Order of work.**

1. *The link alone* (a trial, both ends in one program, joined by a relay in place of the carriers): the handshake, the
   helper and the pool, cutting and sealing, and every refusal: an unknown fingerprint, a wrong key, an altered
   message, a full pool.
2. *The link over the `(:tcp)` carrier*, with the listener, between two programs.
3. *TRUST over it:* `bees_trust_link_tls.part` gets a sibling for the session link, and a trial of TRUST nodes over it
   (14.7). The record of 12.2 and the existing TRUST trials' goldens moved to step 4, with the reason in 14.7; the
   test-key tool is not needed.
4. Every TRUST node moves to the session link: the record of 12.2 in place of today's, the TRUST trials re-recorded, and
   profile 0 leaves `native/tls`, with the CBOM changed in that commit. This waits for PQC_encrypt to keep identities on
   Linux (P1 of 14.3), because the TRUST trials run on three platforms.

### 14.6 PQC_encrypt v0.1.1 (the key store), and step 2: the link over the `(:tcp)` carrier (2026-12-11)

Nothing in Silica or in PQC_encrypt was changed by BEES. Everything here was built and run on macOS (Apple Silicon)
with `silica-999887-macos-applesilicon`, the compiler the silica command line installs, and its standard library
sources. Nothing was run on Linux.

**PQC_encrypt v0.1.1.** `silica.bom` lists it. What changed for a program that uses it:

- **Identities are kept.** `:pqc_key_store` keeps each identity of `:pqc_session` as its 96 bytes of seed. On macOS
  they go to the file `pqc_keys.sildat` in the program's working directory, each record sealed with AES-256-GCM under a
  key-encryption key held in the login Keychain. On Linux and the boards the store is memory only.
- **The root is a `dangerous_` module on macOS** (`dangerous_PqcEncrypt`; the store calls the Keychain through foreign
  functions). A program starts it with `spawn_registered_supervisor` and waits with `PqcReady@root_ready`, so the
  program's own root unit is `dangerous_` too. `PqcEncrypt@start` is gone. BEES's link is not affected: it reaches the
  actors by registered name and names no module of the package.
- **A program links more:** Silica's store wrapper, the package's platform key wrapper, and on macOS the Security and
  CoreFoundation frameworks. `tools/bees_pqc.py prepare LEAF` gives a trial leaf the links, sidecars and archives
  (`tools/pqc_trial.mk`), and `tools/trial.mk` adds the frameworks when a program names the wrapper's archive.
- **A Keychain item belongs to the program that made it.** A program built afresh cannot open the store an older
  build wrote unless both are signed with one stable identity. So every trial run begins from no store and leaves
  none (`tools/bees_pqc.py forget`: the file, and its keys in the Keychain). **A deployed node must be signed with a
  stable identity**, or it loses its identity at every rebuild (`contract/what-is-required-to-use.md`, section 5).
- `tools/bees_pqc.py selftest` passes for v0.1.1 (see "Checked" below).

**What this changes in section 12 (to be rewritten with step 3).** 12.1, 12.2 and 12.4 were written for a seed that
the application's tooling makes and BEES passes in. PQC_encrypt's rule is the opposite, and the owner's decision 1 of
14.1 follows it: a long-term secret is made in the extension and never enters or leaves it. So:

- The TRUST record has no `kem_seed` and no `seec_key`. It names the node's identity by its **handle**, and holds a
  copy of the node's own **public key** until P7 is met.
- A node's identity is made by a first run of the node (or a provisioning step of the application) that asks
  `:pqc_session_new_identity` and gives out the public key. `tools/bees_test_keys.py` (keys made with OpenSSL) is not
  needed; the check that OpenSSL and PQC_encrypt derive the same key from one seed cannot be made, because no seed can
  be loaded.
- Peers' public keys reach a node as configuration, as planned (`peers: [{ name, kem_pub, spec }]`).

**The link (`src/trust/bees_pq_link.silica`) now keeps the carrier's contract in full**; its header describes each
point. In short:

- *Writing.* It counts the carrier's send credits (8 granted when the carrier is up, one back for each write). What
  it has to write when none is left waits and goes out as one write when a credit comes back. The owner is granted 8
  credits when the link is up and gets one back for each frame once that frame's last sealed message has gone down.
- *Reading.* It asks the carrier for bytes only when it can use them, one delivery at a time, and opens a sealed
  message only when its owner has asked for plaintext (`(:credit, n)`). A peer that sends faster than the owner reads
  is held back by TCP.
- *The handshake's time bound.* A timer starts when the carrier is opened (the responder) or up (the initiator); a
  link that is not up when it fires is closed (`pq_handshake_timeout`). The timer's message carries the link's own
  mark, so a timer that outlives its link means nothing to another actor.
- *The end.* A cast to an actor that has ended fails the caster. So the link casts nothing to a carrier that has said
  `:link_down`, and it ends only when it is owed nothing more: the keeper's answer, the helper's acknowledgement, the
  carrier's `:link_down`. The helper now acknowledges `:bees_pq_end` to its link before it stops passing answers on.
- The link stays a plain module and calls no C. Its carrier's reference is a `dangerous_actor_ref`, which a plain
  module may hold and cast to.

**The listener and the dialer (`src/trust/dangerous_bees_pq_net.silica`).** Starting a `(:tcp)` carrier names a
`dangerous_` module, so the two actors that start carriers are in one: `pql` owns a listening carrier and, for each
accepted descriptor, starts the connection's carrier and a responder link over it, then tells its owner
`(:accepted, link, peer)`; `pqd` does the same for a link that will dial. Each accepts or dials one peer for now.

**Two forms of the link from one source.** `tools/bees_pq_gen.py` writes the link twice: for a node
(`dangerous_actor_ref`), and for `trials/p1_pq_link` (`actor_ref`), whose relays are plain actors that the trial uses
to alter what is carried. The relays now keep the carrier's contract (credits both ways, `:link_down` last).

**`trials/p2_pq_tcp`: one program, run as two nodes** (`tools/run_pq_nodes.py`). Each node is a working directory with
its own key store.

| Output | What it shows |
|---|---|
| `identity.a`, `identity.b` | A node's first run makes its identity and prints the handle and the public key. |
| `call.a`, `call.b` | A second run of each: b dials a over TCP on loopback; the handshake, a request, a result, the close. Both use identities **that came back from the key store**. |
| `big.a`, `big.b` | A request of 600,000 bytes: ten sealed messages, more than the carrier's 8 send credits, so the waiting writes are exercised; ten deliveries arrive in order. |
| `timeout.a` | A peer that connects and sends nothing: the handshake's time bound closes the connection, with its audit line. |

A program has no working way to be told something at run time on this compiler (`development-plan/silica-defects.md`,
2026-12-11: the file built-ins do not link, the `(:stdin)` carrier lost what it was given). So the trial's runner
listens on loopback and each node dials it at its start for its few lines: where to listen or dial, the handle, its own
public key and the peer's. Only public values cross that connection. It is the trial's own; a node gets its
configuration as section 12 says.

**Checked (macOS, 2026-12-11).**

- `trials/p2_pq_tcp`: the same outputs in 11 runs of 11 of the program built by the silica command line, and no
  Keychain item left after any.
- `trials/p1_pq_link`'s program on the new link: all seven scenarios; the same output in 30 runs of 30. An earlier form
  differed in 2 runs of 30 on a loaded machine, where a link was closed by a handshake timeout it had not started; the
  timer's mark followed from that.
- `silica.bom`, the BOM and the CBOM: `make check-pqc`, `tools/bees_bom.py check`, `tools/check_cbom.py --require-pqc`.

**Not done.**

- The whitelist (a listener accepts one initiator) and TRUST's use of the link: step 3.
- Receive bytes are passed on as they come off the carrier. The `(:stdin)` carrier's header asks its owner to
  re-create (`recreate`) what it receives before use; whether the same is wanted for what the `(:tcp)` carrier
  delivers, before it goes to `:pqc_session`, is to be settled with step 3. The compiler did not ask for it.
- Linux: not run. The Linux package has no key store on a medium, and the session's tests there are P3.

### 14.7 Step 3: TRUST over the session link (2026-12-11)

Nothing in Silica or in PQC_encrypt was changed by BEES. Built and run on macOS (Apple Silicon) with
`silica-999887-macos-applesilicon`. Nothing was run on Linux, and nothing here can be yet (see "Linux" below).

**The session link goes in beside the TLS link, not in its place.** Every TRUST node, TEMPUS bridge and example that
exists is built over the TLS link and has goldens on three platforms; PQC_encrypt keeps identities on macOS only. So a
node's link is chosen when its root unit is generated (`tools/bees_trust_gen.py edge --link pq`; `tls` is the default),
and nothing that exists changes: the node part asks its link part for six things (`trust_link_new`, `trust_link`,
`trust_listen_link`, `trust_dial_address`, and now the record's check, the boot line and the summary line's transport
words), and the TLS link part answers as before. Step 4 removes the TLS answers.

**What a node over PQNoise is made of.**

| Piece | What it is |
|---|---|
| `src/shim/bees_trust_link_pq.part` | The link part: starts PQC_encrypt's actors unless the program has, the node's slot keeper (16 names), the holder of the keys, a dialing link for each call and the listener. Written from its `.in` by `tools/bees_pq_gen.py`. |
| `src/trust/dangerous_bees_pq_net.silica`, `pqn` | The listener of a TRUST node: a responder link for each accepted connection. Each link asks the holder for the key listed under the fingerprint it is sent. |
| `src/trust/pq/dangerous_bees_trust.silica`, `src/trust/pq/bees_trust_frame.silica` | TRUST's own modules in the form such a program needs, written by `tools/bees_pq_gen.py` from the sources and checked by `make kit`. Two things differ, and nothing else: a link's reference is an `actor_ref` (the TLS worker is an FFI worker, a `dangerous_actor_ref`, and Silica has no coercion between the two), and the language's carrier module is named `Carrier`, as PQC_encrypt names it (BEES's units say `carrier`; a file system that ignores case holds one of the two names in a leaf). |
| `bees_check_trust@check_pq` | The record's check for such a node: as `check`, without the certificate paths. |

**The keys are passed beside the record, for now.** The record of 12.2 is not written yet: changing the record changes
every role of every TRUST trial, which belongs with step 4, when those trials are re-recorded anyway. Until then a node
over PQNoise passes the record it passes today (its `tls` is not read; a peer's and a pin's `cert` is a label and `fp`
the SHA-512 of its public key) and, beside it:

```
keys: { fp: string, id: int64, peers: List[string, mem(normal)], pins: List[string, mem(normal)] }
```

- `id` is the handle of the node's identity in PQC_encrypt's key store, and `fp` the node's own fingerprint. **The node's
  own public key is not needed**, only its fingerprint, which goes first in every connection the node opens. That is
  less than 14.6 expected (P7 asked for the public key again).
- `peers` and `pins` are the peers' public keys (1568 bytes each), in the order of the record's whitelist and pins.
- `trust_pq_boot(cfg, names, mux, keys)` and `trust_pq_start(cfg, names, mux, keys)` take the place of `trust_boot` and
  `trust_start`. A refused value is one line, `[trust] boot refused: keys.FIELD: TEXT`, and nothing is started.
- **A fingerprint only finds a key.** BEES does not check that a fingerprint is the SHA-512 of the key beside it: it has
  no SHA-512 of its own, and PQC_encrypt's is an actor. That cannot let a peer in: the handshake proves the holder of the
  key the fingerprint found, and fails for anyone else. A wrong pair only makes a connection fail.
- **Making an identity:** `trust_new_identity()`, a provisioning run of the node's own program. PQC_encrypt makes the
  identity and keeps it; the run prints the handle, the public key and the fingerprint (PQC_encrypt's SHA-512) and ends.
  On macOS it has to be the node's own program, because the key store's Keychain item belongs to the program that made it.

**This replaces 12.1, 12.2 and 12.4 as far as TRUST goes.** No seed and no SEEC key are in any configuration. A
configuration names the identity (`id`, `fp`) and gives the peers' public keys. No key tool is needed (`bees_test_keys.py`
is not written): identities are made by the nodes, and the trial's runner only carries public keys from one to the other.

**What changed in the link (`src/trust/bees_pq_link.silica`).**

- *A responder's owner is told nothing until the initiator is authenticated.* Step 1 told the owner the link was up when
  message 2 was written, and relied on TRUST acting only on a frame that had opened. But TRUST's connection actor acts on
  time as well: a first-frame timeout raises the suspicion count of the fingerprint it was given. Anyone who knows a
  node's public key can write a message 1 that is accepted under another node's fingerprint (pqKK proves the initiator
  only when it answers message 2), so a stranger could have run up a listed peer's suspicion until it was quarantined.
  Now the responder reads the initiator's first sealed message without being asked (TRUST's initiator always speaks
  first), and only when it has opened does the owner hear `(:link_up, _)`, the fingerprint and that plaintext. The
  handshake's time bound runs until then.
- *The whitelist.* A responder started for a node asks the holder for the key under the fingerprint of frame 1.
- *An orderly close.* TRUST's server hands down its result and closes at once. The link now notes the close and ends
  only when every sealed message has gone to the carrier and the carrier has written it.
- *The key store's first moments.* A handshake request answered `:pqc_key_store_not_ready` is asked again, inside the
  handshake's time bound, so a node may dial as soon as it has started.
- *Audit lines* go to the link's owner in a node (`(:bees, 11, event, what, 0)`), which prints them under its
  connection's number as it prints the TLS link's. A link whose peer is authenticated writes `pq_established`.
- A link that dials with no key pinned for the address ends with `server_not_pinned` and sends nothing.
- The pool is 16 helper names.

**`trials/n6_trust_pq`: TRUST nodes over the session link** (`tools/run_trust_pq.py`). One leaf, four programs: N3's
server (with and without the operator), N3's scenario client and N3's negative-suite client, as `trials/n4_trust_tls`
runs them over TLS. A node is a working directory and the program that runs there. What a program is told at run time
are its arguments (`roles/keys.role`; `program_args` works on this compiler), so one build serves every node.

| Output | What it shows |
|---|---|
| `identity` | Each of the seven nodes makes its identity in a provisioning run. The runner checks every printed fingerprint against the SHA-512 of the printed key with Python's `hashlib`: a check of PQC_encrypt's hash that does not use PQC_encrypt. |
| `scenario.a`, `.b` | N3's scenario set: a call on the hello path (a token is issued), a call on the token fast path, a cast, a call with a binary. Four connections, four handshakes, every identity read back from the key store. |
| `negative.a`, `.b` | N3's negative suite, 16 steps, the raw peers on session links: every refusal closes the connection with no error body, and the suspicion of the listed peer moves as over TLS, up to quarantine and the operator's reset. Two steps differ from N4.1's because of when a peer is known (below). |
| `unlisted.a`, `.b` | A node whose fingerprint is not in the whitelist: closed before any KEM work (`pq_unknown_peer`); the caller gets `connect_failed`. |
| `wrongkey.a`, `.b` | A node that presents a listed node's fingerprint and holds another key: the handshake fails at the server (`pq_refused`). TRUST is told nothing, so nothing is charged to the listed node. |
| `nospec.a`, `.b` | A listed node that is permitted nothing: authenticated, then `permission_denied`, charged to it. |
| `wrongpin.a`, `.b` | A client that pins another node's key to the server's address: the handshake fails at the server. |
| `silent.a` | Three peers that are not nodes, by plain sockets: nothing sent (`pq_handshake_timeout`), a first frame with an unknown fingerprint (`pq_unknown_peer`), a listed fingerprint and bytes that are no handshake message (`pq_refused`). |

**What the trial found.**

- *Step 7 of N3's negative suite, "the fingerprint, then nothing", means something else here.* Over TLS the client is
  authenticated when the handshake ends, so its silence is TRUST's first-frame timeout and raises its suspicion. Over
  PQNoise an initiator that sends message 1 and nothing more is not authenticated: the link ends it at the handshake's
  time bound and TRUST is told nothing. The first run showed exactly that, and with one count fewer the suite no longer
  reached quarantine. Both cases are in the suite now: step 1 is the handshake and nothing more (no suspicion), and
  step 7 seals two bytes of a frame's length and then sends nothing (authenticated, so the first-frame timeout is charged).
- TRUST's send actor writes nothing for an empty text, so a peer cannot be authenticated by an empty sealed message.
  That is why step 7 sends two bytes.
- The module name `carrier` and PQC_encrypt's `Carrier` (above, and `development-plan/silica-defects.md`, 2026-12-11).
- `main` must register the failure reporter on every path before anything is spawned (E2236), so the roles' `main`
  keeps the order of the TLS roles: the boot check (which starts nothing), the reporter, then the node.

**Sessions.** The session code (N5, B2) is generated for a node over PQNoise too (`tools/bees_trust_gen.py mfa --link pq
--sessions ROWS`; `tools/bees_trust_mux_gen.py` writes the session unit in the same second form). `trials/n7_trust_mux_pq`
runs four of `trials/n5_trust_mux_tls`'s scenarios over session links: interleave, deny, protocol and cancel.

**Checked (macOS, 2026-12-11).**

- `trials/n6_trust_pq`: built and its goldens recorded through BEES's rules (`make record-golden`); the same outputs
  in 5 further runs of 5, and in 4 of 4 before the negative suite's two steps were changed. No key store and no Keychain
  item left after any run.
- `trials/n7_trust_mux_pq`: built through BEES's rules; the same outputs in 6 runs of 6. Its goldens are those outputs
  (copied after the runner learned to write the short form of a fingerprint in a session's telemetry by its node's
  name; the build was not repeated for that).
- The link's own trials with the changed link. `trials/p1_pq_link`: built and its golden recorded through BEES's rules
  (its stale links to PQC_encrypt v0.1.0's modules are gone); all seven scenarios, and the same output in 11 runs of 11
  of a scratch build by the silica command line. It differs from step 2's output in one place, as intended: when the
  first sealed message is altered on the way, the responder's owner is never told the link is up. `trials/p2_pq_tcp`:
  a scratch build gives its recorded goldens; it was not rebuilt through BEES's rules.
- `trials/n4_trust_tls` (TRUST over TLS, whose root units are generated from the changed node part): `make integrate`,
  11 passed, 0 failed, with the sibling checkout's compiler as before.
- `make check-pqc`, `tools/bees_pq_gen.py --check`, `tools/bees_bom.py check`, `tools/check_cbom.py --require-pqc`,
  `tools/trial_ports.py check`, and every tool test except `test_platform_and_ports.py`, which fails as before on the
  Linux goldens missing since the move to compiler 999888.
- Not run: anything on Linux; the full `make kit` and `make integrate`; the other trials whose root units are generated
  from the node part or the session part (`trials/n5_trust_mux_tls`, the TEMPUS bridges, `trials/f1_fuzz_wire`,
  `examples/trust_mesh`). Their generated text differs only in asking the link part for the record's check and the two
  boot lines, as `trials/n4_trust_tls`'s does.

**Linux** *(out of date since 2026-12-12: see 14.8)*. A node over PQNoise needs its identity before it starts, and its peers need the public key before they start.
On Linux PQC_encrypt's key store is memory only, so an identity made by a provisioning run is gone when that run ends,
and pqKK needs both keys in advance. Until P1 of 14.3 is met on Linux, TRUST over PQNoise is macOS only, and step 4
(every TRUST node on the session link, TLS out of TRUST) cannot be taken without losing TRUST on Linux.

### 14.8 PQC_encrypt's answers of 2026-12-12, floating versions, and Linux (2026-12-12)

**PQC_encrypt's answers to 14.3.**

| # | Answer | What BEES did |
|---|---|---|
| P1 on Linux | Done: a TPM 2.0 holds the key store's keys; a machine without one runs a software TPM | `tools/pqc_trial.mk` gives every trial run on Linux a software TPM of its own (`swtpm`, started for the run and taken away after it); `native/linux/platform.mk` links `tss2-esys` and `tss2-tctildr` |
| P3, P9 | Done: the suite runs on Linux x86-64 and AArch64, and the Linux package (`dist/linux`) is in the tree | `tools/bees_pqc.py` takes `dist/hosted` on macOS and `dist/linux` on Linux, and the platform pack `platforms/linux` |
| P4 | Already true: `:pqc_handshake_accept_ik` answers with the initiator's key and payload before any KEM work for message 2 | Nothing yet (TEMPUS is not begun) |
| P5 | Done: an answer goes to the reference in a request's `reply` when `reply_to` is `:none`; a cast to an actor that has ended is dropped | The pool of 16 registered names is gone (below) |
| P7, P8 | Done: `:pqc_session_identity` answers an identity's public key by its handle, and `:pqc_key_store_not_ready` until the store has given the identities back | The check of the keys (below) |
| P10 | Rejected: a fingerprint is BEES's convention; BEES hashes the key with `:pqc_hasher` | The check of the keys is an actor, not a plain function (below) |
| R8 | A request refused with an error keeps nothing; forgetting twice is harmless; the entry is out of the table before the forget is answered, and its bytes are cleared at the end of the same message. No limit and no "full" answer: the program caps its own connections | The keeper counts connections (below) |

**The link without the pool.** A connection's helper is no longer registered. The keeper starts it, counts the helpers
that live (`{ size, live }`; a helper's last act is `(:gone, _)` to the keeper), and answers the link
`(:slot, 0, helper)` or `(:slot, -1, _)` when the node holds `size` connections already. The link puts the helper's
reference in `reply` of every request (`reply_to: :none`). The limit is still 16 for a TRUST node, and is now only a
number: `pq_slots_full` says "this node holds as many PQNoise connections as it may". This replaces the bullets about
the pool in 14.5.

**The check of the keys, before a node starts.** `trust_pq_start` starts PQC_encrypt's actors, the keeper and the
holder of the keys, and then an actor that asks for the public key of the node's identity by its handle
(`:pqc_session_identity`), and for the SHA-512 of that key and of every key of the whitelist and the pins. The start
waits for the outcome (it asks the holder until the outcome is there). A hash that is not the fingerprint given with
its key, or a handle that names no identity, refuses the start: `[trust] boot refused: keys...`, `:error`, and no node.
An application must not go on as a node after `:error`; the roles of `trials/n6_trust_pq` and
`trials/n7_trust_mux_pq` show how. This closes the gap 14.7 recorded ("fingerprints are not checked against keys").
`trials/n6_trust_pq`'s `wrongkey` case now shows this refusal: node x, started as node b, never dials, and node a
hears nothing. A wrong key under a listed fingerprint that reaches a responder is still covered by `silent` (case 3)
and `wrongpin`.

**Floating versions (the owner, 2026-12-12).** BEES pins neither PQC_encrypt nor the Silica compilers.

- PQC_encrypt: `make ext` asks the silica command line for the latest release, and the command line writes what it
  installed into `silica.bom`; that line is a record. `tools/check_cbom.py` notes, and no longer fails on, a line of
  PQC_encrypt that has moved.
- **For now `ext/PQC_encrypt` is a link to the checkout `../PQC_encrypt`** (the owner: temporary, while PQC_encrypt is
  being changed for BEES). `tools/bees_pqc.py` uses a linked checkout as it stands and installs nothing over it. The
  latest release, v0.1.1, does not have the answers above, so BEES as it stands cannot be built against a release
  until PQC_encrypt publishes one.
- Compilers: `tools/silica.mk` uses the silica command line's compiler and standard library (`~/.silica`), the latest
  release, by default; `make compilers` runs `silica update` and records the generation in `tools/silica.generation`,
  which is now a record and refuses nothing (`tools/bees_compiler.py`). The command line was installed on both Linux
  build machines on 2026-12-12 (999922 on x86-64, 999919 on AArch64; macOS has 999887), and the compiler notes were
  taken out of `.bees_build_hosts`.

**Checked.**

| What | With | Result |
|---|---|---|
| `trials/p1_pq_link`, `p2_pq_tcp`, `n6_trust_pq`, `n7_trust_mux_pq`, macOS | a snapshot of PQC_encrypt's `main` at `fe2f570`; `silica-999889-macos-applesilicon` (a Silica checkout's, by mistake: `tools/silica.mk` took `SILICA_COMPILER` from make's command line only) | Built and recorded through BEES's rules. Goldens changed only where intended: `pq_slots_full`'s words in `p1`, and `n6`'s `wrongkey`. `n6` built and compared once more after the last change: 14 passed. `n7`'s goldens, which had been copied by hand in 14.7, are now recorded by a build and are unchanged |
| `trials/p1_pq_link`, `p2_pq_tcp`, Linux x86-64 | the same snapshot; `silica-999924-linux-x86_64`; a software TPM | Built and run. `p1`'s output is the macOS golden, byte for byte |
| `trials/p1_pq_link`, `p2_pq_tcp`, `n6_trust_pq`, Linux AArch64 | the same snapshot; `silica-999920-linux-aarch64`; a software TPM | Built and run (exit status 0); outputs not compared with macOS |
| Tool tests and checks | | All pass (`check_cbom.py --require-pqc`, `bees_bom.py check`, `bees_pq_gen.py --check`, `trial_ports.py check`, every `tools/test_*.py`) except `test_platform_and_ports.py`, which fails as before on Linux goldens missing since 2026-12-10 |

**Not checked.** The machines were needed for other work, so builds were stopped on 2026-12-12 before these ran:

- anything with the latest compilers (999887, 999922, 999919), which are now the default. The one attempt on macOS
  timed out in the compile (development-plan/silica-defects.md, 2026-12-12);
- anything against the checkout `../PQC_encrypt` as it stands (it has uncommitted work on the partner protocol);
- `n6_trust_pq` and `n7_trust_mux_pq` on Linux x86-64, and `n7_trust_mux_pq` on Linux AArch64. A fault that stopped
  `n6` there is fixed (GNU make 4 lists a folder once, so root units written while the Makefile is read were not seen:
  `TRIAL_GENERATED_UNITS` in `tools/trial.mk`), and not run since;
- every other trial under the new default compiler.

No Linux golden is recorded, so the four leaves' `platforms` files list macOS only. The "Linux" paragraph at the end
of 14.7 is out of date: PQC_encrypt keeps identities on Linux, and what stands between BEES and step 4 is running the
trials there with the latest compilers, and moving the rest of BEES's Linux trials to those compilers.

### 14.9 PQC_encrypt's advice of 2026-12-19, checked against BEES (2026-12-19)

PQC_encrypt wrote down how BEES should use it (its branch `no-conversions`, commit `4d7e513` and the fixes being
finished there). Read against BEES's code; nothing was built or run, because the machines are in use.

| PQC_encrypt's advice | BEES |
|---|---|
| Use `:pqc_session` only; no `:pqc_partner`, `:pqc_controller` or its TCP link | So. BEES also asks `:pqc_hasher` for SHA-512 |
| `reply_to: :none` and the asker's reference in `reply` | So (14.8) |
| `:pqc_session_identity` after a restart and for readiness | So: the check of the keys at boot (14.8) |
| The whitelist before any KEM work, the cap on connections, the handshake's timer | So (`pq_unknown_peer`, `pq_slots_full`, `hs_ms`) |
| The owner is told of a peer only when its first transport message has opened | So (14.7) |
| Forget on every path, also when `:pqc_handshake_finish` is refused (a message 2 that does not open now leaves the handshake standing) | So: any refused answer ends the link through `ended`, which hands the helper the handshake's handle (`st.hs`, kept since message 1 was made), and the helper forgets it |
| `:pqc_session_check_peer_key` for a peer's key when first given | **Done 2026-12-20, built and run on the three platforms** (14.10, 14.11; `trials/n6_trust_pq`, output `badkey.a`): the checker actor asks it of every peer's and pin's key after its fingerprint has agreed |

**Decided by PQC_encrypt, and what follows for BEES.**

- *No call, challenge and tag for programs, and no decapsulation with an identity for programs.* So a message 1 made by
  anyone who knows a listed peer's public key costs a TRUST node the KEM work of a responder (about 3 ms on macOS,
  12 ms on the small Linux host), and such connections can hold the node's 16 places until the handshake's timer
  ends them. The bounds are BEES's own: the whitelist, the cap and the timer. TRUST has no limit by source address
  (12.5 names one for TEMPUS only); it is the one bound BEES could still add.
- *The NUCLEO-L476RG, the ESP32-S3 and other small devices are not supported* (the session actor runs out of memory
  on the Nucleo; 16 MB free is the suggested minimum). So a node on such a board cannot hold a PQNoise session
  itself. **Decided 2026-12-19 (owner): boards too small for PQC_encrypt are not handled.** BEES gives such a
  board no TRUST, TEMPUS or bridge node of its own, and developers are told to use a bridge node on a larger
  board or a host. So nothing of the move to PQNoise is owed for the Nucleo or the ESP32-S3. The older plan of
  Mbed TLS with classical X25519 on the boards is withdrawn with it (roadmap D59, which withdraws the boards' part
  of D40, and D41 and D54), the ESP32-S3 is no longer a condition of a first release, and Mbed TLS is out of the
  CBOM and the BOM. The experiment of PR #17 (TRUST frames on the ESP32-S3 over
  USB serial, `examples/esp32s3_trust_serial`) was merged into `main` on 2026-12-12; the example is removed on this
  branch.
- *A package with only the session actor* can be made (`tools/package.py --target hosted --actors session`). BEES
  compiles the whole package (`dist/hosted`, `dist/linux`). A smaller one might shorten the compile, which is where
  the latest macOS compiler ran out of time (14.8); BEES needs `:pqc_hasher` and the key store beside the session
  actor. Not tried.
- *Compiling needs up to about 8 GB of memory.* Not checked against the two Linux hosts.

### 14.10 PQC_encrypt v0.2.0: only what BEES uses, and SEMP's only encryption (2026-12-20)

**Installed.** `make ext` moved BEES from v0.1.1 to **v0.2.0** (released 2026-12-20); `silica.bom`, the CBOM (version 7)
and the BOM record it. The link from `ext/PQC_encrypt` to a checkout is gone. v0.2.0 has what 14.8 and 14.9 were
written against (answers by reference, `:pqc_session_identity`, the Linux package and TPM key store), and the API BEES
uses is unchanged from the checkout of 14.9.

**The question: how much of PQC_encrypt should BEES use?** Read against PQC_encrypt's `docs/minimal-core.md`,
`docs/developer-responsibilities.md` and `docs/specification.md`, and against the TRUST and TEMPUS designs here
(sections 3, 12.5, 13, 14.5 to 14.7).

| BEES needs | PQC_encrypt's way of use (minimal-core, section 3) | Actor |
|---|---|---|
| TRUST: a mutually authenticated, encrypted connection between two nodes that know each other's key (pqKK), the node's identity kept across restarts | "PQNoise sessions, with your own link" | `session` |
| TRUST and TEMPUS: SHA-512 of a public key (the fingerprint, `peer_id`), of a token (the cache, section 13), of a message 1 (the replay window, 12.5) | "Hashing" | `hasher` |
| TEMPUS: a connection from a caller the node does not know in advance, whose key travels encrypted (pqIK) | "PQNoise sessions, with your own link" | `session` |
| TEMPUS: the producer signs a token, a node verifies it without contact (ML-DSA-87, context `tempus/2 token`) | "Signing and verifying" | `signer` |

So: **TRUST needs `session` and `hasher`. TEMPUS needs those and `signer`. Nothing else.**

| Part of PQC_encrypt | Used? | Why |
|---|---|---|
| `cipher`, `kem`, `key_deriver` ("your own protocol from parts") | No | BEES builds no protocol of its own. Everything it seals goes through a session, and it derives no key itself. PQC_encrypt's advice is to prefer a published construction, which PQNoise is |
| `partner`, `controller`, its TCP link (the partner protocol) | No | It is PQC_encrypt's own trust model (a controller, enrollment, a trust list) and its own frames. BEES has its own: whitelist, pins, producer tokens, one session for each TCP connection behind a 2-byte length (R2 of section 11; PQC_encrypt's own advice of 2026-12-19) |
| HSS/LMS verification | No | BEES verifies no firmware |
| The ready-made packages `dist/hosted`, `dist/linux` | No longer | They hold every actor: 24,759 lines of Silica on macOS |

**What changed in BEES.**

- `tools/bees_pqc.py package` has the release's own `tools/package.py` make a package with the actors a program
  names, into `build/pqc_encrypt/package/<platform>/<actors>` (not in git). With `session` and `hasher` it is 13,064
  lines on macOS, a little over half of the full package; with `signer` 15,959. `prepare` links a leaf to it. A file
  of the package is rewritten only when it differs, and nothing is written into `ext/`.
- A leaf names its actors in `PQC_ACTORS` (`tools/pqc_trial.mk`); the default is `session hasher`, which the four
  leaves that exist use. Any actor but `session`, `hasher` and `signer` is refused, with the reason.
- **BEAM mode uses nothing of PQC_encrypt**, and keeps OpenSSL TLS (D58; the owner again, 2026-12-20).
  `tools/test_bees_pqc.py` fails when a source or a trial of BEAM mode names PQC_encrypt, or when anything outside
  TRUST, TEMPUS and their trials does.
- On Linux, PQC_encrypt v0.2.0 reads `PQC_TPM_TCTI` only in a program whose key store was compiled with
  `-DPQC_TPM_TCTI_FROM_ENV`. A trial's is (`prepare --tpm-from-env`), because a trial runs on a software TPM of its
  own. A program for use is built without, and uses the machine's TPM whatever its environment says.
- The check of the keys at boot (14.8) also asks PQC_encrypt whether each peer's and each pin's key may be used
  (`:pqc_session_check_peer_key`, FIPS 203 section 7.2), and tells apart a key store that is out of use
  (`:pqc_key_store_unavailable`: the identity exists and cannot be had in this run; no new one is made in its place)
  from a handle that names nothing.

**BEES's part of what PQC_encrypt leaves to a program** (`docs/developer-responsibilities.md`), for TRUST:

| Responsibility | BEES |
|---|---|
| Decide whom to talk to; pin keys | The whitelist and the pins, with the public keys in the configuration |
| Act on nothing until the peer is authenticated | The owner hears of a peer only when its first transport message opens (14.7) |
| Bound handshakes in time | `hs_ms` |
| End every session on every path, and forget | `ended` and the helper (14.5, 14.9) |
| Limit what is accepted | 16 connections for a node; an unlisted fingerprint is closed before any KEM work |
| Limit callers by address | **Not done for TRUST** (14.9). Designed for TEMPUS (12.5) |
| The session limit of 2^32 messages | A refused seal closes the connection (`pq_refused`); TRUST then connects again. Not trialed |
| Keep handles; ask `:pqc_session_identity` after a restart | The handle is in the node's configuration; asked at boot |
| Never make a new identity when the store is unavailable | Refused at boot, as above (compiled; no trial makes a key store unavailable, so the refusal itself has not been run) |
| Protect the store file, the Keychain and the TPM | The developer's, said in `contract/what-is-required-to-use.md` |
| Use the package, not the sources | So |
| Never call it FIPS 140-3 validated | So |

**Decided 2026-12-20 (owner): SEMP uses PQC_encrypt as its only encryption option** (roadmap D60). TRUST and TEMPUS
are to have no TLS link, not even as a choice. This is step 4 of 14.4 with nothing left behind. What it takes out:

- the TLS link of TRUST (`src/shim/bees_trust_link_tls.part`, and `--link tls` as the default of
  `tools/bees_trust_gen.py`), certificates as identities, the option `classical_allowed_certs` (D44), and the TLS
  profiles of TRUST and TEMPUS in the native TLS engine, which stays for BEAM mode alone;
- TEMPUS over TLS with Ed25519 tokens and proof of possession, in favour of pqIK and ML-DSA-87 tokens (sections 3.3,
  12.5, 13), in the nodes, the bridges and the clients in other languages;
- the trials and examples of TRUST and TEMPUS over TLS, which move to PQNoise or go.

None of that is begun. It needs builds on every platform.

**Checked.** `tools/test_bees_pqc.py` (24 tests), `tools/bees_pq_gen.py --check`, `tools/check_cbom.py --require-pqc`
and `tools/bees_bom.py check` pass; both packages were made from the installed v0.2.0.

**Not checked on 2026-12-20 when this section was written.** Nothing had been compiled. See 14.11 for the builds.

### 14.11 PQC_encrypt v0.2.1 and Silica v0.1.7: built and run on the three platforms (2026-12-20)

**Installed.** `make ext` moved BEES from v0.2.0 to **v0.2.1** (released 2026-12-20: no change of API, wire format or
behaviour; it needs Silica v0.1.7 or later, whose runtime no longer loses a list entry on Linux). `make compilers`, and
`silica update` on the two Linux machines, moved every machine to Silica v0.1.7: `silica-999879-macos-applesilicon`,
`silica-999912-linux-x86_64`, `silica-999912-linux-aarch64`.

**The four PQNoise trials**, each with the two-actor package (`session`, `hasher`), on macOS (Apple Silicon), Linux
x86-64 (Ubuntu 24.04) and Linux AArch64 (Debian 13, a Raspberry Pi 5 with 4 GB):

| Trial | Outputs | Result |
|---|---|---|
| `p1_pq_link` | 1 | The same bytes on the three platforms, and the same as the macOS golden recorded against PQC_encrypt `fe2f570` |
| `p2_pq_tcp` | 7 | The same |
| `n6_trust_pq` | 15 | The same for the 14 outputs there were; `badkey.a` is new (below) |
| `n7_trust_mux_pq` | 9 | The same |

The Linux goldens are recorded, and the four trials list the three platforms. On macOS a trial builds and runs in one
to two and a half minutes; before the smaller package the compile of PQC_encrypt's one large unit had run past its
time limit under the newest macOS compiler.

**The check of the keys at boot, run.** `n6_trust_pq` starts node a once more with a second whitelist entry whose key
is 1568 bytes of 255 and whose fingerprint is the SHA-512 of those bytes. The fingerprint agrees, PQC_encrypt answers
`:pqc_mlkem_bad_encapsulation_key` to `:pqc_session_check_peer_key`, and the node refuses to start:
`[trust] boot refused: keys: this public key is not one ML-KEM-1024 may use (the check of FIPS 203, section 7.2); its
fingerprint: f7f4...d639`, then `[trust] no actor was started`, exit 1 (output `badkey.a`). Every other start in the
two TRUST trials passes the same check with `:pqc_done`. The refusal for a key store that is out of use
(`:pqc_key_store_unavailable`) is compiled and has not been run: no trial makes a key store unavailable.

**Two faults of 14.10's tools, found by the first build and corrected.** Two trials made ready at one time wrote the
package into one folder (each call now has a folder of its own, and a file is put in place whole). The check that no
unit but `bees_atoms` writes an atom (D30) took the package's units for BEES's own (it now leaves the package alone,
as it leaves `ext/` alone).

**What Silica v0.1.7 changed for BEES** (not PQC_encrypt's doing; BEES floats to the latest compiler):

- The width built-ins (`to_int8` ... `to_uint64`, and the float ones) left the language on 2026-12-15: Silica has no
  data type conversions. BEES used `to_uint64` and `to_int64` in 16 units, mostly to hand a number of milliseconds
  from a configuration (an `int64`) to `send_after` (a `uint64`). The answer (the owner's, 2026-12-20) is to give each
  value its type at its source, so that nothing is converted. It was done on 2026-12-21, with Silica v0.1.9, which
  added `monotonic_time_uint64()`:
  - Every duration of a configuration is a `uint64`: the fields of the TRUST and BEAM configuration records, what
    `tools/bees_config_trust.py` and `tools/bees_config_beam.py` write, the store's record table (`tools/bees_pack.py`,
    a new field kind `ms`) and the reader units made from it, the checks (`bees_check@uint_why`, `bees_check@unum`),
    and the derived values. A program that builds a configuration record itself writes these fields as `uint64`.
  - The packed words of `bees_trust_values`: a word of durations is a `uint64` (`word_t`, `word_v`, `word_l`), a
    word of counts an `int64` (`word_a`, `word_b`, `word_s`). `word_s` and `word_v` were regrouped to keep the two
    apart: `s` is max_inflight, max_calls and slots_max; `v` is max_age_ms, drain_ms and idle_ms.
  - A reading of the clock that is compared with a duration is `monotonic_time_uint64()`: the TEMPUS deadline
    (`tempus_deadline`, `left_ms`, the TLS link's two readings) and the idle limit of a TRUST session.
  - The session's `goaway` frame encodes its `drain_ms` from the `uint64` (the same bytes as before for the same
    number), and the session actor hands the encoded frame to its sender.
  - A core id is a `uint64` in `src/shim/bees_place.silica`: `first/2`, `core_of/1`, `place/2`, `turn/2` and `start/2`
    take and give `uint64` (the `pl` word, a core, the quantum, `check_every`). A core's place in a list stays an
    `int64` count; the coordinator learns each run queue's core id from the run queue.
  - The wait of the TEMPUS test unit's clock message is decoded as a `uint64`.
  No unit holds a function that changes a number's type. This touches BEAM-mode units too; it adds nothing of
  PQC_encrypt to them.
- A `float32` has no `(:etf)` form any more (E2419). The demo payload of `trials/m4_demo` carries a `float64` in its
  place, and `contract/wire-v1.md` section 5.3 says so.
- SD-61 (`development-plan/silica-defects.md`): a literal compared with a remainder of a `uint64` is typed `int64`.
- 775 links in the trials named `../silica/compiler/stdlib`, a Silica checkout beside the repository. On the Linux
  machines that checkout is older than the compiler, so every trial that uses a carrier or `wire_etf` failed to compile
  there. `tools/silica.mk` now makes `build/silica_stdlib`, a link to the standard library of the compiler in use, for
  the trials' links to name.

**Silica v0.1.9 and the whole suite (2026-12-21).** Every machine was moved to Silica v0.1.9
(`silica-999877-macos-applesilicon`, `silica-999910-linux-x86_64`, `silica-999910-linux-aarch64`) and the whole suite run
on all three after the change of types above. macOS: 116 of 117 trials passed; `n2_mesh` failed its redial case in
that run and passed 9 of 9 three times when run alone. Linux x86-64 and Linux AArch64: 94 of 100 passed; the other six
compared against goldens recorded with older compilers, were recorded again and pass
(`development-plan/silica-defects.md`, the section of 2026-12-20). The four PQNoise trials gave the same output as
before on all three (`p1_pq_link` 1, `p2_pq_tcp` 7, `n6_trust_pq` 15, `n7_trust_mux_pq` 9). One fault outside the
trials was corrected: the Python TEMPUS node's `stop()` did not end on Linux, where closing a listening socket does
not wake a thread that is in `accept()`; it now shuts the socket down first
(`example_tempus_clients/python/lib/bees_tempus_node.py`). `make kit` stopped at that test on both Linux machines.

### 14.12 D60: TLS out of SEMP (begun 2026-12-21)

The owner's order of 2026-12-21: do D60, and move TRUST and TEMPUS together (no state in which a bridge has PQNoise on
one side and TLS on the other). BEAM mode is not touched. This section is written as the work is done; "Status" at its
end says what is built and run.

**The language's carrier module is named `Carrier` in every BEES unit.** BEES's units named it `carrier` (each leaf
linked the standard library's `Carrier.silica` under that name) and PQC_encrypt names it `Carrier`. A module's name is
its file's, and a file system that ignores case holds one of the two in a leaf, which is why TRUST's modules were
written twice (`src/trust/pq/`). Now there is one name: 156 tracked links `lib/carrier.silica` became
`lib/Carrier.silica`, and the references in 28 files changed. BEAM-mode units say `Carrier` too; nothing of PQC_encrypt
is in them.

**TRUST has one link, one record and one form.**

- The link is the PQNoise session link (`src/shim/bees_trust_link_pq.part`, `src/trust/bees_pq_link.silica`). Gone:
  `src/shim/bees_trust_link_tls.part`, `src/trust/dangerous_bees_tls.silica`, the option `--link` of
  `tools/bees_trust_gen.py`, and `src/trust/pq/` (a link's reference is an `actor_ref` in the one form of
  `dangerous_bees_trust` and of the session unit).
- The record (`src/config/bees_check_trust.silica`): `tls` is gone; a peer is `{ fp, key, name, spec }` and a pin
  `{ addr, fp, key }` (`key` the ML-KEM-1024 public key, 1568 bytes; `fp` its SHA-512 as 128 hex digits; `name` a label
  for the node's lines; no `cert`, no `classical`); and `identity: { fp, id }` is the node's own identity, its handle
  in PQC_encrypt's key store and its fingerprint. The record of 12.2 with the change of 14.7 (no seed and no SEEC key
  in any configuration).
- `trust_boot(cfg, names, mux)` and `trust_start(cfg, names, mux)` are the only two, for every node: the keys record
  that was passed beside the configuration, `trust_pq_boot` and `trust_pq_start` are gone. `trust_start` asks the link
  part (`trust_link_start`) to start PQC_encrypt's actors and check the keys before anything of the node starts.
- The derived values lose `tls_server_spec`, `tls_client_spec` and a peer's `classical`; the summary line's transport
  words are PQNoise's, written by `bees_trust_values`.

**TEMPUS: `tempus/2` (design; not built yet).** What changes from `tempus/1` (tempus-design.md sections 4 and 5):

| | `tempus/1` | `tempus/2` |
|---|---|---|
| Channel | mutual TLS 1.3, ALPN `tempus/1` | PQNoise `Noise_pqIK_MLKEM1024_AESGCM_SHA512`, prologue `tempus/2`, through `:pqc_session`; BEES frames cut into Noise messages as in TRUST's link |
| Identity | Ed25519 key pair and a self-signed certificate | an identity in PQC_encrypt's key store (ML-KEM-1024); `pub` is its 1568-byte public key; `peer_id` the SHA-512 of `pub` (asked of `:pqc_hasher`) |
| Who must know what before a dial | an address | the address **and the callee's public key** (pqIK). A sentinel is configured as an address and a key; every gossiped descriptor already carries `pub` |
| Message 1 payload | | the dialer's token (public, short-lived). The listener applies the token rules that need no key to it as an early filter; passing admits nothing (12.5) |
| First frames | each side's advert at once | the dialer's advert is its first sealed message; the listener's link tells its owner nothing until that message opens (stage 3), then the listener sends its advert |
| Binding | the advert's `pub` is the key of the TLS certificate | the advert's `pub` is the static key of the handshake: the one message 1 carried (listener's side), the one dialed (dialer's side) |
| Proof of possession | `pop_challenge`, `pop_response` (Ed25519 over nonce and token) | none: the handshake proves the key. The two frames and their atoms go |
| Producer token | 64-byte Ed25519 signature, then the payload; `sub` 32 bytes | **4627-byte ML-DSA-87 signature, then the payload** (the signature first, as now; 12.3 put it last, and nothing reads a token from its end); context string `tempus/2 token`; `sub` the 1568-byte public key; checked through `:pqc_signer` (`:pqc_mldsa_verify`) |
| Whitelist of bridges and sentinels | SHA-512 of the certificate | the peer's `peer_id` |
| The expected peer of a dial (`want`) | compared after admission (`unexpected_peer`) | the handshake fails for anyone but the holder of the key dialed, so the case cannot arise; the dial fails in the link |
| Wall clock | `native/tempus` | the language's `current_time()` |
| Native code | `native/tempus` (Ed25519, SHA-512, clock), TLS engine profile 1 | none: `native/tempus` and profile 1 go |
| Bounds | `pub` 32, token 65 to 1024, descriptor decode 2048, advert 4096, frame 131072 | to be raised for a 1568-byte `pub` and a token of about 6.4 KB (section 4's sizes): set when the frames are rewritten |

**TEMPUS: the order of the work** (each step compiled before the next):

1. *The link* (done): `bees_pq_link` with `st.ik`. A listener for it: `dangerous_bees_pq_net@pqn` started with `ik`
   (no key holder; every accepted connection gets a pqIK responder).
2. *The link part* (`src/tempus/bees_tempus_link.part`): `tempus_listen(owner, listen, id, hs_ms)` and
   `tempus_dial_to(cfg, addr, pub, req, cid, dial, hs_ms)`: a dial names the callee's public key, not an expected id.
   `tempus_spec` and `tempus_signer` go. PQC_encrypt's actors are started as the TRUST link part starts them.
3. *The connection actor* (`dangerous_bees_tempus_conn`): the 96 identity bytes become the key of message 1 and its
   payload (a responder) or the key dialed (an initiator); the advert's `pub` must be that key, and a responder's
   message-1 payload must be the advert's token; `pop_challenge` and `pop_response` and the signer actor go; an
   initiator sends its advert as its first sealed message, a responder sends its advert when it has read that one.
4. *Verification* (`dangerous_bees_tempus_verify`, `bees_tempus_admit`): `id == SHA-512(pub)` asked of `:pqc_hasher`,
   the producer's signature asked of `:pqc_signer` (`:pqc_mldsa_verify`, context `tempus/2 token`, `data` the
   signature and then the payload, as a token is laid out). The verifier is an actor whose messages are PQC_encrypt's
   answer record. `native/tempus` and `dangerous_bees_tempus_native`, `dangerous_bees_tempus_edge` go; the wall clock
   is `current_time()`.
5. *Frames and bounds* (`bees_tempus_frame`): `pub` 1568 bytes, a token's signature 4627 bytes, the decode limits and
   the frame ceiling raised to fit `entries_max` descriptors.
6. *The node part and the bridge* (`bees_tempus_node.part`, `bees_tempus_bridge.*`): a sentinel is an address and a
   key; the identity record is `{ id (the key-store handle), pub, addr, token, typ }`, no seed.
7. *Tools and trials*: identities are made by provisioning runs, so a trial's runner makes them, has the test producer
   sign each node's token (ML-DSA-87; the producer's key is the runner's), and tells each program its values.
   `tools/bees_tempus_ids.py`, `bees_tempus_certs.py`, `bees_tempus_fixtures.py`, `bees_tempus_conf.py`,
   `bees_tempus_gen.py`, `bees_tempus_trial.py`; trials t3 to t6, c2 to c4, c20, then the bridges.
8. *The clients in other languages* (owner's approval needed for each language's ML-KEM-1024 and ML-DSA-87 library).

**Trials of TRUST over TLS.** `trials/n4_trust_tls` and `trials/n5_trust_mux_tls` go; `trials/n6_trust_pq` and
`trials/n7_trust_mux_pq` took over the role files they borrowed from them. What had no PQNoise twin when this was
written: a server killed while a connection is open (`kill`), a session client against a server without sessions and
the reverse (`b1client`, `b1server`), and the rate measurement. The fuzzing of TRUST's frames (`trust_tls` in
`trials/f1_fuzz_wire`) is a Python TLS client and has no PQNoise twin until the Python client speaks PQNoise.

**The configuration file and the store.** `tools/bees_conf.py` reads `trust.identity_handle`, `trust.identity_fingerprint`
and `trust.whitelist_key_dir`; a whitelist and a pin file name public key files (text: the key's 1568 bytes as 3136 hex
digits, the form a provisioning run prints). `tls_opts`, `client_tls_opts`, `classical_allowed_certs`,
`plaintext_test_only` and `whitelist_cert_dir` are refused, each with what took its place.
`tools/bees_config_trust.py` writes the record with each key as a function that builds its bytes. The store's TRUST
records (`tools/bees_pack.py`): `net` loses `plaintext_test_only`; record 25 is `identity { fp, id }` (it was `tls`, which
held the key file, the only secret of a TRUST store: a TRUST store holds no secret now); a `peer` is
`{ fp, key, name, spec }` and a `pin` `{ addr, fp, key }`. `development-plan/bees-config-file.md` section 5.3 has the
options.

**Why a trial passes its keys as arguments.** An identity is made by a run of the node's own program and is new in
every run of a trial, and on macOS the key store's Keychain item belongs to the program that made it, so a program
cannot be built again with its identity compiled in. So the PQNoise trials and `examples/trust_mesh` tell each program
its identity and its peers' keys when it starts (`program_args`), and the role builds the record. A deployment keeps
the same values where it likes: `bees.config` and key files, or a store.

**`examples/trust_mesh`** (run by `trials/n5_trust_mesh`) is one program run five times, each node in a directory of
its own with its key store. `mesh_run.py` makes the five identities, carries each public key to the other four nodes,
and removes the key stores at the end.

**Status (2026-12-21; nothing committed; Linux AArch64 not run).** On Linux x86-64: `n6_trust_pq` 15 of 15 and `n7_trust_mux_pq` 9 of 9 on the new record, `n2_dist`, `m3_dist` and `d1_store_layout` pass after the `Carrier` rename, and the goldens of `k1_config_checks`, `d2_store_config`, `f1_fuzz_wire` and `examples/trust_mesh` were recorded there and are the same as the macOS ones.

| Item | State |
|---|---|
| `Carrier` rename | Done. Nine sample trials passed after it |
| TRUST sources, generators, record | Done. `tools/test_bees_trust_mux.py`, `test_bees_pq_gen.py`, `test_bees_conf.py`, `test_bees_config_trust.py`, `test_bees_pack.py` pass |
| `trials/n6_trust_pq`, `trials/n7_trust_mux_pq` | On the new record: 15 of 15 and 9 of 9, goldens unchanged |
| `trials/k1_config_checks`, `trials/d2_store_config` | Rewritten for the new record; macOS goldens recorded again |
| `examples/trust_mesh`, `trials/n5_trust_mesh` | Over PQNoise: 40 of 40 calls, 8 sessions on each node; macOS goldens recorded again; the same in two more runs |
| `trials/f1_fuzz_wire`, `trials/f2_fuzz_long` | The TRUST surface and its two nodes removed; smoke golden recorded again (100 cases, no finding) |
| `trials/n4_trust_tls`, `trials/n5_trust_mux_tls` | Removed |
| `trials/x2_interchange_trust` (Mac to Linux) | DONE 2026-12-22: `trials/n6_trust_pq`'s server and scenario client with this trial's addresses (`x2_roles.py`); the driver (`tools/bees_interchange.py`) makes four identities on each machine (macOS: Keychain; Linux: a software TPM for the run), checks each fingerprint, carries the public keys across as arguments and takes the key stores away at the end. 6 scenarios, 12 outputs recorded, 12 of 12 on a second run: calls each way, a wrong pin each way (`pq_refused` at the server), an unlisted node each way (`pq_unknown_peer`, closed before any KEM work). First evidence of pqKK between two machines of different platforms |
| The cases without a PQNoise twin (`kill`, `b1client`, `b1server`) | NOT DONE |
| `native/tls` profile 0 and its selftest | NOT DONE (profile 0 has no user left) |
| The session link's pqIK form (`st.ik`, `st.tok` in `src/trust/bees_pq_link.silica.in`; the helper passes the key of message 1 with its payload) | Built, compiled; no trial runs it yet. `trials/p1_pq_link` (pqKK) still passes |
| TEMPUS sources (`tempus/2`) | Built: steps 1 to 5 of the order above and the node part of step 6. `src/tempus/bees_tempus_pq.silica` (new) asks `:pqc_hasher` and `:pqc_signer`; `bees_tempus_link.part` is generated from a `.part.in`; `dangerous_bees_tempus_tls`, `dangerous_bees_tempus_edge` and `dangerous_bees_tempus_native` are removed. A `key_rotated` frame is read where the peer's next frame comes (the reply, role 0; the request, role 2): an initiator has sent its request by then. The early filter on the token of message 1 is NOT built: a responder's link drops that payload (admission never rested on it) |
| `trials/t5_tempus_link` | Rewritten: one listener program and one dialer program, told their values when they start; `tools/run_tempus_link.py` makes the identities and, as the TEST-ONLY producer (`tools/bees_tempus_pq.py`, OpenSSL's ML-DSA-87 with the context `tempus/2 token`), signs every token. Both pairs run on macOS: admitted and answered, binding refused, whitelist both ways, expired, `key_rotated` both ways, and the listener's address dialed with another node's key (`pq_refused` at the listener, `connect_failed` at the dialer). The same output in 4 runs; macOS goldens recorded. Linux x86-64 (2026-12-21): built, run and recorded there; every output is the same as on macOS. PQC_encrypt verifies signatures OpenSSL made: a check against another implementation |
| The Python client (`example_tempus_clients/python`) | Speaks `tempus/2`. Owner's approval of 2026-12-21: the floor is the `cryptography` package 50.0.2 (the first with ML-KEM-1024 and ML-DSA-87); pix is to be given it when pix is free. New `lib/bees_tempus_pqnoise.py`: pqIK written from the Noise and PQNoise documents, with `cryptography`'s ML-KEM and AES-GCM; it interoperates with PQC_encrypt's (the Silica nodes). `bees_tempus_peer.py` has no TLS; `dial(addr, key, ...)` is dialed to a key and has no `expect`; a listener reads the dialer's first sealed message before it sends anything. Admission: ML-DSA-87 with the context; the whitelist is peer ids. Configuration: `identity_keyfile` (PEM, PKCS8: Python has no key store), `whitelist_key_dir`, sentinels `{Host, Port, KeyName}`, `producer_key` a file or bytes. Test support: identities from 64-byte seeds, a producer from a 32-byte seed, the handshake's refusals (another prologue, bytes that are no message 1, a tampered first sealed message, another peer's key). `test_bees_tempus_client.py` 37 tests and `test_bees_tempus_node.py` 33 tests pass |
| The Kotlin client (`example_tempus_clients/kotlin`) | Speaks `tempus/2` (converted 2026-12-22). Its own pqIK (`lib/PqNoise.kt`) over a JDK of release 27 (OpenJDK 27.0.1.1 and kotlinc 2.4.21 were used): the JDK's ML-KEM-1024, AES-256-GCM, SHA-512 and HMAC. At run time it calls the installed OpenSSL's `libcrypto` (4.1.0 was used) through `java.lang.foreign` (`lib/OpenSsl.kt`) for two things: ML-DSA-87 verification with the context string, which the JDK's ML-DSA does not take, and the public key of an ML-KEM private key read from a key file. No jar is fetched. 55 client tests and 50 node tests pass. Trials, recorded for macOS on Apple Silicon and repeated: `c6_tempus_kotlin` 4 of 4, `c9_tempus_node_kotlin` 11 of 11, `c11_tempus_bridge_kotlin` 4 of 4. Not run on Linux |
| The C# client (`example_tempus_clients/csharp`) | Speaks `tempus/2` (converted 2026-12-22). Its own pqIK (`lib/PqNoise.cs`). The .NET SDK 11 (11.0.101 was used; not a Homebrew package on the machine it was run on, so the Makefiles take `DOTNET`) and OpenSSL's `libcrypto` (4.1.0) through P/Invoke for ML-KEM-1024 and ML-DSA-87, because .NET's `MLKem` and `MLDsa` are not supported on macOS; AES-256-GCM, SHA-512 and HMAC are .NET's. No NuGet package. 53 client tests and 38 node tests pass. Trials, recorded for macOS on Apple Silicon and repeated: `c12_tempus_csharp` 4 of 4, `c13_tempus_node_csharp` 11 of 11, `c16_tempus_bridge_csharp` 4 of 4. Not run on Linux |
| The Rust client (`example_tempus_clients/rust`) | Speaks `tempus/2` (converted 2026-12-22). Its own pqIK (`lib/tempus/src/pqnoise.rs`). rustc and cargo 1.92.0, `--offline`, no crate from outside the workspace; all the cryptography is OpenSSL's `libcrypto` (4.1.0) through its own declarations (`lib/tempus/src/ffi.rs`); `libssl` is no longer linked. 45 tests pass. Trials, recorded for macOS on Apple Silicon and repeated: `c14_tempus_rust` 3 of 3, `c15_tempus_node_rust` 9 of 9, `c17_tempus_bridge_rust` 4 of 4. Not run on Linux |
| The Swift client (`example_tempus_clients/swift`) | Speaks `tempus/2` (converted 2026-12-22). Its own pqIK (`lib/TempusClient/PQNoise.swift`). Swift 6.4.2, the Swift Package Manager with no remote package, no CryptoKit; all the cryptography is the installed OpenSSL's `libcrypto` (4.1.0 was used; the module map `lib/COpenSSL` links `crypto` only): ML-KEM-1024, ML-DSA-87 verification with the context string, SHA-512, HMAC, AES-256-GCM. Unit tests: 653 client checks, 324 node checks and 2860 comparisons with the Python models, all passed. Trials, recorded for macOS on Apple Silicon and repeated: `c5_tempus_swift` 3 of 3, `c8_tempus_node_swift` 9 of 9 (44 hostile cases give the same audit lines as the Silica node), `c10_tempus_bridge_swift` 4 of 4. Its trials use `tools/bees_tempus_swift_trial.py`. Not run on Linux |
| The Silica client (`example_tempus_clients/silica/lib`) | Rewritten, compiled only as far as `bees_tempus_client.silica` (t2): `tempus_client_dial(cl, addr, key, req, cid)`, no `tempus_client_dial_to`, no second signer; `CI` has `hid` and no seed or spec; `pick_bridge` gives a descriptor, `addr_of` and `pub_of` read one. The client part and the gossip driver are NOT compiled yet |
| Trials converted (macOS goldens recorded) | `t2_tempus_frames` (compact hex `[N*HH]`; both codecs write the same bytes), `t3_tempus_nodes` (the whole walk, 15 requests; the same lines as over TLS but for the handshake line and two connections that closed before their first sealed message, which now leave no line), `t4_tempus_admission` (18 verdicts, three new ones on the signature's context), `t5_tempus_link`, `t6_tempus_clock` (27 requests, the same lines as over TLS), `c4_tempus_boot` (one program, ten cases), `c2_tempus_clients` (both clients: the Python client's 76 requests and the Silica client's two scenarios; 5 of 5 in three runs), `c7_tempus_node_python` (the Python node in one network with Silica nodes; every hostile case, the session's included, gets the same audit lines from both kinds of node; 11 of 11 in three runs), `c20_tempus_calls` (tempus nodes serve and make calls; 27 lines), `c19_tempus_bridge_terms` (a BRIDGE: TRUST over pqKK and TEMPUS over pqIK in one program with two identities in one key store; an edge's call goes on to a TRUST node and its result comes back; 20 lines). Linux x86-64: t2, t3, t4, t5, t6, c4 and c2 recorded there and every output the same as on macOS; c7_tempus_node_python, c20 and c19 not run there yet |
| Trial machinery | A node of a trial is a directory with its key store; its identity is made by a provisioning run and its values are arguments (`src/tempus_test/tempus_args.role`); `tools/bees_tempus_trial.py` has `Net` (provision, tokens, arguments, peer ids written `<name>`); `tools/bees_tempus_fixtures.py` makes the admission cases at run time (an ML-DSA signature is new bytes every time, so no fixture is in the tree); `tools/pqc_run.mk` for a trial whose nodes are built in their own directories; `tools/bees_tempus_conf.py` reads `identity_handle`, `identity_public_key`, `whitelist_key_dir`, `{Kid, KeyFile}` (20 tests pass) |
| A fault of this work, repaired | `tools/bees_pqc.py prepare` wrote through a leaf's symbolic link `dangerous_exposure_source` into `native/dangerous_exposure_source/sockets`, itself a link to the installed standard library, and replaced `~/.silica/stdlib/net/silica_console_wrapper.meta` by a link to itself. The file was restored from the same release (v0.1.9) on the Linux x86-64 machine (the two other files of that folder have the same SHA-256 on both). `prepare` now refuses any symbolic link where it would write, and a converted leaf has a directory of its own |
| What changed in behaviour, beyond the handshake | (1) A call or a dial reaches the holder of the key dialed or nobody: the outcome `not the expected peer` of the design of 2026-12-04 cannot happen and is `connect_failed` now (c20 W2, c2 s11); the race its coverage note recorded (the callee admitted or not before the caller closed) is gone with it. `tempus_client_dial_to` is removed; the node part keeps its check. (2) A dialer admits its peer before it learns that the peer refused it: its own `admitted` line now comes before `closed_by_peer` (c2). (3) A connection that ends before its first sealed message leaves no audit line on either kind of node. (4) The link gives the engine one piece of a frame at a time (P11 of 5.4) |
| Still to do for TEMPUS | The node does not check at boot that the public key it is given is the key of its handle (the TRUST link does: `trust_link_start`). Trials: the larger bridge trial `c3_tempus_bridge` is converted and passes on macOS (62 Python requests and the Silica client's scenario; goldens recorded); the gossip example is converted for the Python driver (`--key`, `--producer-pub FILE`, `--whitelist-key`, `--sentinel HOST:PORT=KEYFILE`, `--peer-key`) and the Silica driver (one program, `dangerous_gossip`, told its values), and the networks `python`, `silica` and `duo` (Silica and Python together) discover themselves; since 2026-12-22 the example runs nine networks (the six drivers one by one, `duo`, `mixed` of all six, `trio` of the five other than Silica's) and their checks are recorded for macOS. `tools/bees_tempus_ids.py` and `bees_tempus_certs.py` are removed (2026-12-22: nothing used them any more). Done 2026-12-22: `trials/x2_interchange_trust` (Mac to Linux) is converted; `native/tempus`, `trials/t5_tempus_tls` and both self-tests are removed, and the TLS engine has the BEAM profile alone (profiles 0 and 1 refused); the CBOM, `contract/cryptography.md`, `contract/what-is-required-to-use.md` and `contract/bees-specification.md` are rewritten for D60. The clients in Swift, Kotlin, C# and Rust and their twelve trials are converted (the rows above); they were not run on Linux. The documents (`example_tempus_clients/README.md`, `python/README.md`, `writing-a-tempus-client.md`, `tempus-design.md`, the contract, the CBOM) still describe tempus/1 |
| CBOM, BOM, specification, contract, website | NOT DONE: `tools/test_check_cbom.py` fails (evidence lines in removed files) |
| Linux goldens of everything above | NOT DONE |
