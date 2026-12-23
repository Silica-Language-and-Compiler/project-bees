# Crypto agility: TLS profiles and TEMPUS algorithm identifiers

> **Note, 2026-12-22.** This proposal is kept as written and is superseded for SEMP. D58 (2026-12-10) and D60 (2026-12-20) took
> TLS out of TRUST and TEMPUS: there is no `tls_profile` for them, no `semp_default`, `cnsa2` or `cnsa2_hybrid` profile, and no
> algorithm choice in TEMPUS. Their one fixed suite is PQC_encrypt's (ML-KEM-1024, ML-DSA-87, AES-256-GCM, SHA-512), with no
> negotiation and no fallback. Part A applies to BEAM mode alone (D51 as narrowed). Part B (D52) is superseded. Current source:
> [contract/bees-specification.md](../contract/bees-specification.md) sections 5.5, 8.3, 8.4 and 10.6, and [semp-pqnoise.md](semp-pqnoise.md) section 14.12.

**Status: proposed 2026-12-07, for the owner's approval.** This is Phase 0 of the PQC remediation plan
([PQC-Gap-Analysis `pqc_plan.md`](https://github.com/Silica-Language-and-Compiler/PQC-Gap-Analysis/blob/main/pqc_plan.md)),
steps P-2 (D51) and P-3 (D52). It changes no code. It fixes the shape of two one-way changes before release 1.0, so that
Phases 1 and 2 build them once:

- **Part A (P-2):** a `tls_profile` choice in each mode's configuration record, and the closed set of profiles.
- **Part B (P-3):** algorithm-agile TEMPUS identities, tokens and proofs, and the size budgets ML-DSA-87 needs.

It follows D50 (target policy: post-quantum by default, CNSA 2.0 as a selectable profile; the 1.0 default may stay
`semp_default`), D55 (BEES owns all of its cryptography) and the BEAM-mode rule (PQC in BEAM mode waits for Erlang/OTP).
Gap IDs (A2-1, A4-3, ...) are those of the gap analysis.

---

## Part A. TLS profiles (P-2, D51; gap A2-1)

### A.1 Today

`make_ctx` in `native/tls/silica_bees_tls.c` (lines 139 to 147) compiles in one set of lists per mode: groups
`X25519MLKEM768` (plus `X25519` when a D44 peer is marked), suites `TLS_AES_256_GCM_SHA384:TLS_CHACHA20_POLY1305_SHA256`,
signature algorithms `ed25519:ecdsa_secp256r1_sha256` (BEAM mode: its own list and security level 2). Changing any of
them is a code change and a rebuild.

### A.2 The choice

Each mode's configuration record gains one string field, `tls_profile`, checked by that mode's checker
(`bees_check_trust`, the TEMPUS checks, `bees_check_beam`) like every other field (D46: the application reads its files and
passes the record; BEES checks it). An unknown name, or a name not allowed for that mode, is refused at boot with the
field name `trust.tls_profile`, `tempus.tls_profile` or `beam.tls_profile`. There is no implicit default inside BEES: the
application writes the name, and the example readers write `semp_default` (TRUST, TEMPUS) and `beam_default` (BEAM).

The engine takes the mode and the profile together and looks up one row of a profile table. `make_ctx` reads its group,
suite, signature-algorithm and security-level values from that row, and no list stays as a literal in `make_ctx`.

### A.3 The closed set

| Profile | Modes | Groups offered | Suites | Signature algorithms | Certificate keys | Notes |
|---|---|---|---|---|---|---|
| `semp_default` | TRUST, TEMPUS | `X25519MLKEM768` | `TLS_AES_256_GCM_SHA384`, `TLS_CHACHA20_POLY1305_SHA256` | `ed25519`, `ecdsa_secp256r1_sha256` | Ed25519, ECDSA P-256 | Today's behaviour, unchanged. |
| `cnsa2` | TRUST, TEMPUS | `MLKEM1024` | `TLS_AES_256_GCM_SHA384` | `mldsa87` | ML-DSA-87 | CNSA 2.0 (pure ML-KEM, as the CNSA 2.0 TLS profile allows). |
| `cnsa2_hybrid` | TRUST, TEMPUS | `SecP384r1MLKEM1024` | `TLS_AES_256_GCM_SHA384` | `mldsa87` | ML-DSA-87 | CNSA 2.0 key with a CNSA-curve classical half. |
| `cnsa1` | TRUST, BEAM | `secp384r1` | `TLS_AES_256_GCM_SHA384` | `ecdsa_secp384r1_sha384`, `rsa_pss_rsae_sha384`, `rsa_pss_pss_sha384` | ECDSA P-384, RSA ≥ 3072 (security level 3) | The CNSA 1.0 interim, classical. For peers that cannot do post-quantum yet. Not for TEMPUS: TEMPUS has no peer that needs it. |
| `beam_default` | BEAM | `X25519MLKEM768` preferred, `X25519` | as `semp_default` | today's BEAM list (`ed25519`, `ecdsa_secp256r1_sha256`, RSA-PSS) | as today, RSA ≥ 2048 | Today's BEAM profile 16, unchanged. Stock OTP 27 and 28 cannot negotiate the hybrid. |

Each CNSA profile offers **one** group when no peer is marked classical, so a server never sees a classical key share
(A2-5). All OpenSSL names above were confirmed on OpenSSL 4.1.0 on 2026-12-03 (gap analysis §11, item 2).

**BEAM mode** has only `beam_default` and `cnsa1` until the supported Erlang/OTP releases negotiate a post-quantum group
(step 5.5). New BEAM rows are added then, as new values in the same field.

### A.4 Classical peers inside a profile (D44, and the BEAM opt-in of D56)

The D44 marker (`classical` on a TRUST whitelist entry) keeps its meaning in every TRUST profile: only marked peers may
use a classical group, and the link refuses any other classical connection after the handshake (`tls_group_refused`).
What changes is which classical group and which signature algorithms are added when some peer is marked:

| Profile | Classical group added | Signature algorithms added | Why |
|---|---|---|---|
| `semp_default` | `X25519` | none | as today |
| `cnsa2`, `cnsa2_hybrid` | `secp384r1` (not `X25519`; step 2.2) | `ecdsa_secp384r1_sha384` | Board peers on Mbed TLS (D41) can do P-384 and ECDSA P-384, but neither ML-KEM nor ML-DSA. The added signature algorithm is refused from an unmarked peer, by the same post-handshake check as the group, once the audit line reports the peer's signature algorithm (step 1.3). |
| `cnsa1` | none | none | Everything is classical already; a marker is refused at boot as meaningless. |

Signature algorithms, like groups, are fixed before the peer's certificate is known, so a marked peer widens what the
handshake accepts and the link narrows it afterwards. This is D44's existing pattern applied to one more list.

### A.5 What the engine checks at boot (step 2.4, gap A5-1)

When a node starts with a profile, the engine checks that the loaded OpenSSL offers every group, suite and signature
algorithm of that row, and that the node's certificate key fits the row's certificate keys. A missing one refuses the
start with its name. There is no fallback to a weaker profile.

### A.6 The audit line (step 1.3)

`tls_established` gains `profile=<name>`, `sigalg=<peer signature algorithm>` and `key=<peer certificate key type>`. The
name tables cover every value the rows above can produce (`MLKEM1024`, `SecP384r1MLKEM1024`, `secp384r1`, `mldsa87`,
`ecdsa_secp384r1_sha384`, `rsa_pss_*_sha384`), so adding the rows in Phase 2 does not change the line's format.

### A.7 What Phase 1 builds and what it leaves

Step 1.2 adds the field, the checks, the table and the engine plumbing, and accepts only `semp_default` and
`beam_default`. The other names are recognised and refused with "not built yet" until step 2.1 fills their rows. The
goldens do not change in 1.2: the field is checked, and the engine behaves as today.

---

## Part B. TEMPUS algorithm agility (P-3, D52; gaps A4-3, A3-2)

### B.1 Today

TEMPUS fixes Ed25519 into the protocol (tempus-design.md §4 and §5):

- `pub` is exactly 32 bytes, and `peer_id` is the SHA-512 of those 32 bytes (OQ-8).
- The token is 64 signature bytes and then the payload, an ETF map of five fields (OQ-7). The token is 65 to 1024 bytes.
- `pop_response.sig` is exactly 64 bytes, the Ed25519 signature of `nonce || token` (OQ-9).
- The native edge checks those exact lengths and bounds a signed message at `MSG_MAX` = 4096
  (`native/tempus/silica_bees_tempus.c`, lines 9, 28, 42, 59, 71).
- The frame ceiling is 131072 bytes: 64 entries of about 1.5 KiB.

An ML-DSA-87 public key is 2592 bytes and a signature is 4627 bytes. None of these fit.

### B.2 Principle: the algorithm is named by the key, never by a free field

The algorithm a signature is checked with must never come from a field an attacker can set next to the signature.
So this design adds **no `alg` field to a frame or a token**. Instead:

1. **A peer's key is self-describing.** `pub` becomes the key's DER `SubjectPublicKeyInfo` (SPKI), which carries the
   algorithm's object identifier with the key. An Ed25519 SPKI is 44 bytes; an ML-DSA-87 SPKI is 2614 bytes.
2. **The producer key's algorithm comes from configuration**, with the key and its `kid`: the application passes
   `{ kid, alg, pub }` where it passes `{ kid, pub }` today (OQ-10, NQ-5). A verifier checks a token with the algorithm
   configured for that `kid`, and nothing in the token can change it.
3. **Each mode's allowed algorithms come from `tempus.tls_profile`** (Part A): `semp_default` allows Ed25519 identities,
   `cnsa2` and `cnsa2_hybrid` allow ML-DSA-87 identities. An identity whose SPKI names another algorithm is refused at
   admission and when a gossiped descriptor is checked (`bad descriptor`).

This keeps every frame within the four-keys rule (SD-37), because no key is added.

### B.3 The changes

| Item | Today | Proposed |
|---|---|---|
| `pub` (descriptor, token `sub`) | raw Ed25519 key, exactly 32 bytes | SPKI DER of the identity key; 44 bytes (Ed25519) or 2614 bytes (ML-DSA-87); exact length per algorithm |
| `peer_id` | SHA-512 of the 32-byte raw key | SHA-512 of the SPKI DER; still 64 bytes. Binds the algorithm into the identity, so one key under two algorithms cannot share an id. |
| Certificate binding (17.6) | certificate key equals `pub` (raw) | the certificate's SPKI equals `pub`, byte for byte |
| Token layout | `<<Sig:64/binary, Payload/binary>>` | `<<SigLen:16/big, Sig:SigLen/binary, Payload/binary>>`; `SigLen` must equal the signature length of the algorithm configured for the payload's `kid` (64 or 4627) |
| Token payload | `#{kid, sub, typ, nbf, exp}` | unchanged keys; `sub` is now the SPKI DER |
| Producer key configuration | `{ kid, pub }` | `{ kid, alg, pub }`, with `alg` one of `ed25519`, `mldsa87` |
| `pop_response.sig` | exactly 64 bytes | exactly the signature length of the signer's `pub` algorithm (64 or 4627) |
| `advert.ver` | 1 | 2. A version-1 advert is refused before release; no node runs version 1 in production. |

The wire change is made once in step 1.1 with **Ed25519 still the only algorithm built**, and ML-DSA-87 is added as a new
allowed value in step 2.3. Adding a third algorithm later is a new row in the allowed set, not a new format.

### B.4 Size budgets

Worst case with ML-DSA-87 (producer and peer), by the layout above:

| Item | Ed25519 | ML-DSA-87 | Proposed bound |
|---|---|---|---|
| `pub` | 44 | 2614 | 44 or 2614, exact per algorithm |
| `sig` (proof of possession) | 64 | 4627 | 64 or 4627, exact per algorithm |
| token payload (kid up to 64 bytes) | about 170 | about 2750 | — |
| token | about 240 | about 7390 | **65 to 8192** (was 1024) |
| descriptor (id, pub, addr up to 261, token) | about 640 | about 10400 | — |
| entry (age and descriptor) | about 660 | about 10450 | — |
| shuffle frame at 64 entries | about 42 KiB | about 655 KiB | **frame ceiling 1048576** (was 131072) |
| message the native edge signs or verifies (`nonce \|\| token`) | about 270 | about 7420 | **`MSG_MAX` 16384** (was 4096) |

Memory at the ceilings, ML-DSA-87: three stores of 256 entries are about 7.7 MiB; 64 accepted connections each holding one
full frame are up to 64 MiB. The ceilings are what BEES will ever accept, not what a node should configure. A node using
`cnsa2` should configure `shuffle_length` and `inflight_max` smaller (for example 8 and 16, about 82 KiB per frame and
1.3 MiB in flight). tempus-design.md §8 records the ceilings and these figures in step 1.1.

The six client libraries (Swift, Rust, Python, Kotlin, C#, Silica) carry the same bounds in step 1.1.

### B.5 What does not change

- TRUST's identity (the SHA-512 of the certificate DER, D11) already does not depend on the key's algorithm or length.
- The 4-byte frame length and the decode ceiling of D47.
- The admission steps and their order.
- The gossip rules, the stores and the view.

### B.6 Open points for the owner

1. **Pure or hybrid identity signatures.** This design uses ML-DSA-87 alone under `cnsa2` and `cnsa2_hybrid`, as CNSA 2.0
   specifies. A composite (Ed25519 plus ML-DSA-87) is not proposed.
2. **Mixed stores.** Whether one network may hold Ed25519 and ML-DSA-87 identities at once during a migration (the
   allowed set would then hold both). The design allows it, as a set; the default is one algorithm per profile.

---

## Part C. What depends on this document

| Step | Builds | From |
|---|---|---|
| 1.1 | TEMPUS SPKI identities, token layout, `{kid, alg, pub}`, the bounds of B.4, `advert.ver` 2; Ed25519 only | Part B |
| 1.2 | `tls_profile` field, checks, profile table; `semp_default` and `beam_default` only | Part A |
| 1.3 | the audit line of A.6 | Part A |
| 2.1 | the `cnsa2`, `cnsa2_hybrid` and `cnsa1` rows | Part A |
| 2.2 | `secp384r1` and `ecdsa_secp384r1_sha384` for marked peers under the CNSA profiles | A.4 |
| 2.3 | ML-DSA-87 in the TEMPUS native edge | Part B |
| 2.4 | the boot capability check | A.5 |
