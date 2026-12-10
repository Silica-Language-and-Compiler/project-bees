# SEMP over PQNoise: TRUST and TEMPUS without TLS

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
  exceptions for boards (D41, D44) go away for SEMP.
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
- The message-1 payload is protected only by the responder's static key: it has no forward secrecy and can be replayed.
  TEMPUS therefore puts only the producer token there (public anyway) and never the request, which waits for the
  transport phase, after the initiator is authenticated.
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
| **6. Boards** | both | A NUCLEO-L476RG (later ESP32-S3) as a TRUST or TEMPUS peer over UART or Wi-Fi, through PQC_encrypt's board packs | a board completes a TRUST call |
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
2. **Q2, who builds stage 1:** the handshake and session belong in PQC_encrypt (its design says so). Is that work done
   there by the session working on PQC_encrypt, or by this one?
3. **Q3, one handshake per call:** TRUST's connect-call-close design pays a full ML-KEM handshake per call. If spike 0(a)
   shows that is too slow in pure Silica, should TRUST keep a session open per peer (it already multiplexes), or resume
   with a session ticket (a new design)?
4. **Q4, client platform floors:** JDK 24+, .NET 10 with OpenSSL 3.5+, macOS/iOS 26 for the Swift client: acceptable?
