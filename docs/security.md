---
title: Security and cryptography
nav_title: Security
layout: default
permalink: /security/
---

# Security and cryptography

BEES's default mode is SEMP's. This page explains SEMP and its two parts, TRUST and TEMPUS, in plain words; what a node refuses and how; and the post-quantum cryptography they use. The plain-words sources are [semp.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/documents/semp.md), [trust.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/documents/trust.md), [tempus.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/documents/tempus.md) and [pqnoise.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/documents/pqnoise.md). Where they and [the BEES Specification](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/bees-specification.md) differ on what is built, the specification is the newer source and this page follows it.

<div class="motto"><p>No external security review has been done. One is required before a first release. BEES is not FIPS validated.</p></div>

## Why SEMP exists

In standard Erlang distribution every node connects to every other node, finds them through a directory called EPMD, and trusts anyone who knows a shared cookie. Connected nodes can run nearly anything on each other. That assumes everyone on the network is trustworthy.

SEMP is a secure communication overlay for distributed systems on networks you do not control. It keeps the Erlang way of calling functions on other nodes, and replaces how nodes find each other, prove who they are, and decide what they may do. Its rules:

- Every node has an identity that is not a shared secret, and every connection authenticates both sides.
- Nothing is allowed unless it was granted, and the grant is per peer and per function.
- A refused peer learns nothing. Errors go to the local log, never back over the wire.
- Nodes that misbehave are scored and, if needed, quarantined.
- There is no EPMD and no shared cookie. A caller connects to an explicit host and port.

## TRUST: nodes that stay up

TRUST (Trusted, Rapid, Unmodifiable, Secure Topology) connects servers and services whose identities are known ahead of time. It lets one node call a function on another node, and nothing more.

- **Identity.** A node is identified by its fingerprint: the SHA-512 of its ML-KEM-1024 public key. There are no certificates. The node's key pair is made by a provisioning run of its own program and kept in PQC_encrypt's key store.
- **Whitelist and pins.** The receiving node accepts requests only from peers in its whitelist. A caller calls only servers it has pinned by address and fingerprint. The configuration gives the public key of each whitelist entry and of each pinned server, and every fingerprint is checked against its key before the node starts.
- **Permissions.** Each whitelist entry says what that peer may run: nothing, anything, or a list of modules and functions.
- **Connections.** Each call is one request on its own connection, or one of many requests on a multiplexed session. A token given after a full admission makes the next connection quicker. A token is never kept across a restart.
- **The forbidden guard.** A fixed deny list is applied before any permission. No whitelist entry can permit what it forbids: functions that load code, control the operating system, open sockets, create atoms or change tracing, and all of BEES's own modules.
- **The MFA table.** The functions a peer may name at all are compiled into the program. A function not in the table does not exist.
- **Suspicion and quarantine.** Each whitelist entry has a counter. It rises on protocol violations, refused requests, invalid tokens, errors and timeouts, and falls on each successful permitted request. A peer that goes over the limit is quarantined: its token is withdrawn and its connections are refused. Recovery is only by an operator's reset or a restart of the node.

TRUST is built over PQNoise pqKK sessions, its only link, with multiplexed sessions. Its trials pass on macOS, Linux x86_64 and Linux AArch64. The Mac-to-Linux TRUST interchange trial runs over pqKK between a Mac and a Linux x86_64 machine.

## TEMPUS: nodes that come and go

TEMPUS (Transient Entities Managed by a Peer-overlay for Unified Security) is a membership layer for nodes that cannot be listed ahead of time.

- Each node has its own ML-KEM-1024 key pair, made by a provisioning run of its own program. Its identity, the peer id, is the SHA-512 of its public key. No secret is shared between peers.
- To be admitted, a node needs a short-lived token signed by the producer, the service that owns the product, which names the node's public key and its kind of peer. The producer signs the token with ML-DSA-87. The session's handshake proves that the node holds the matching private key, so there is no separate challenge.
- A connection is dialed to a key: the caller must know the address and the public key of the node it dials. A sentinel's key is in the configuration, and every other peer's key is in its gossiped descriptor.
- Admitted nodes find each other by gossip sampling (the Cyclon protocol). Sampling only ever sees nodes that are already admitted.
- Three groups of peers are kept apart and never mix: edge peers (the short-lived nodes), bridge peers (which connect to TRUST networks), and sentinel peers (which guard admission).

TEMPUS decides who may be a member. TRUST decides what a member may do. A short-lived node that needs a stable service goes through a bridge, and TRUST's rules apply from there.

Most of TEMPUS is built, over PQNoise pqIK sessions (wire version `tempus/2`): networked nodes, the session link, admission, gossip discovery, a bridge node, start-up checks, and calls between tempus nodes. Its trials pass on macOS, Linux x86_64 and Linux AArch64 with the same recorded outputs. The example clients in Python, Silica, Swift, Kotlin, C# and Rust speak `tempus/2`; the Swift, Kotlin, C# and Rust clients were run on macOS on Apple Silicon only. The example clients are for testing and illustration only, not production. What TEMPUS still lacks is listed in [tempus-progress.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/tempus-progress.md).

## What is refused, and how

The rule of SEMP mode: **a refused peer is told nothing.** There is no error frame. A refusal closes the connection, and the reason is written to the receiving node's own log. Among the things refused:

- a fingerprint not in the whitelist, or one that is quarantined;
- a server that does not hold the pinned key (the handshake cannot complete, and no request is sent);
- an invalid, expired or revoked token;
- a malformed frame, a frame larger than the configured limit, or an atom the program does not hold;
- a function on the forbidden list, one the peer's entry does not permit, or one not in the MFA table;
- a call that runs longer than its time limit;
- a PQNoise handshake or message the engine refuses, a handshake not finished in time, and a connection beyond those a node holds at once (16 on a TRUST node);
- a TEMPUS peer whose advertised public key is not the key of the handshake, whose token's signature does not verify, or whose peer id is not the SHA-512 of its key;
- in BEAM mode with `transport tls` only: an OpenSSL older than 4.1.0, at compile time, at build time and at run time;
- a bad configuration value, at boot, before any actor starts;
- a TEMPUS node whose configured public key is not the key of the identity that PQC_encrypt's key store holds under the configured handle: the node does not start.

Every line a TEMPUS node writes to its log about a connection names the proven peer: the SHA-512 of the key the handshake proved. It never names an id that a peer's advert only claims, so a caller cannot write another peer's id into a node's log.

The full table, with the audit line each refusal writes, is section 10.1 of the specification.

## What is not protected

- **BEAM mode is a downgrade.** With `transport tcp` nothing is encrypted and the cookie is the only credential. Any connected node may send to any name the node serves.
- **The auth-none node** has no authentication and no encryption. It is loopback only and for tests.
- **A node cannot be both** a BEAM-mode node and a SEMP node.
- **File checks are not built.** BEES does not check whether a configured path names a readable file, or whether a key file's mode excludes other users.
- PQNoise does not hide that two machines are talking, how much they send or when. It does not protect a machine that has already been broken into.

## Post-quantum cryptography in SEMP mode

TRUST, TEMPUS and the bridges between them run over post-quantum **PQNoise** sessions and use no TLS at all. TLS remains only in BEAM mode with `transport tls`. PQNoise is the post-quantum version of the Noise protocol framework, published with security proofs by Angel, Dowling, Hülsing, Schwabe and Weber (*Post Quantum Noise*, ACM CCS 2022). SEMP uses its patterns as published.

| Job | Algorithm |
| --- | --- |
| Agreeing on a secret | ML-KEM-1024 |
| Proving who signed something | ML-DSA-87 |
| Encrypting messages | AES-256-GCM |
| Hashing and fingerprints | SHA-512 |

These come from the [PQC_encrypt](https://github.com/Silica-Language-and-Compiler/PQC_encrypt) extension, implemented in Silica. It is the only cryptography of SEMP mode, and it is never used in BEAM mode. BEES has no cryptographic code of its own in Silica. BEES does not pin PQC_encrypt: it moves to the latest release.

**A forward-looking choice, on purpose.** Taking PQC_encrypt's implementation of CNSA 2.0 (ML-KEM-1024, ML-DSA-87, AES-256-GCM, SHA-512) as the only cryptography of SEMP is a choice that looks forward and, on purpose, does not look backward. SEMP offers no classical algorithm, no hybrid of old and new, no negotiation and no fallback for a peer or a machine that cannot run these algorithms. BEES will not add one. A system that cannot run them is not given a weaker link: it reaches the network through a bridge node on a machine that can.

- **pqKK, for TRUST.** Both sides know each other's public key in advance, from the whitelist and the pins. The handshake is `Noise_pqKK_MLKEM1024_AESGCM_SHA512`: ML-KEM-1024 only, with no classical key exchange and nothing to negotiate. A single-use key in each handshake gives forward secrecy. The receiver trusts the caller only once the caller's first encrypted message opens. **Built.** It is TRUST's only link.
- **pqIK, for TEMPUS.** The receiver does not know the caller in advance. The handshake is `Noise_pqIK_MLKEM1024_AESGCM_SHA512`. The caller must know the receiver's public key. It sends its own public key hidden inside the first message, and the receiver checks a producer token signed with ML-DSA-87. **Built.** It is TEMPUS's only link.

A node keeps its identity in PQC_encrypt's key store: on macOS under a key held in the login Keychain, on Linux under a key held in a TPM 2.0. The private key stays inside PQC_encrypt; BEES refers to it only by a handle.

## The sessions and the TLS profile in use today

| Use | Algorithms |
| --- | --- |
| TRUST | A PQNoise pqKK session, `Noise_pqKK_MLKEM1024_AESGCM_SHA512`, prologue `trust/2`. Key exchange by ML-KEM-1024 only, with no classical key exchange. AES-256-GCM, one key and one 64-bit counter for each direction. SHA-512. Each side is given the other's public key in advance. No TLS and no certificate |
| TEMPUS | A PQNoise pqIK session, `Noise_pqIK_MLKEM1024_AESGCM_SHA512`, prologue `tempus/2`. ML-KEM-1024 only, AES-256-GCM and SHA-512, as for TRUST. The dialer must know the listener's public key; the listener learns the dialer's key in the handshake. A producer token is signed with ML-DSA-87, and BEES only verifies it. No TLS and no certificate |
| A bridge | Both of the above in one program, with two identities in one key store |
| BEAM mode | The cookie handshake's MD5, as Erlang defines it. With `transport tls`, the TLS engine's one profile: TLS 1.3 only, `X25519MLKEM768` preferred and `X25519` accepted, `TLS_AES_256_GCM_SHA384` or `TLS_CHACHA20_POLY1305_SHA256`, certificates with Ed25519, ECDSA P-256 or RSA keys of at least 2048 bits, client certificate required, tickets, resumption, 0-RTT, renegotiation and compression off. With `transport tcp`: no encryption |

## The full record

- [Cryptography in BEES](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/cryptography.md): every algorithm, protocol, key, token and certificate BEES uses, with parameters, source locations, exposure and data lifetime.
- [The cryptographic bill of materials](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/cbom.cdx.json) (CBOM, CycloneDX 1.6): the same facts in machine-readable form. `make kit` checks it against the source.
- [PQNoise, pqKK and pqIK](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/documents/pqnoise.md), for readers who are not cryptographers.
- [PQC-Gap-Analysis](https://github.com/Silica-Language-and-Compiler/PQC-Gap-Analysis), where post-quantum readiness is tracked.
