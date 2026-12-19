---
title: Security and cryptography
nav_title: Security
layout: default
permalink: /security/
---

# Security and cryptography

BEES's default mode is SEMP's. This page explains SEMP and its two parts, TRUST and TEMPUS, in plain words; what a node refuses and how; and the move to post-quantum cryptography. The plain-words sources are [semp.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/documents/semp.md), [trust.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/documents/trust.md), [tempus.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/documents/tempus.md) and [pqnoise.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/documents/pqnoise.md). Where they and [the BEES Specification](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/bees-specification.md) differ on what is built, the specification is the newer source and this page follows it.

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

- **Identity.** A node is identified by a SHA-512 fingerprint: of its certificate, over the TLS link, or of its ML-KEM-1024 public key, over the PQNoise link.
- **Whitelist and pins.** The receiving node accepts requests only from peers in its whitelist. A caller calls only servers it has pinned by address and fingerprint.
- **Permissions.** Each whitelist entry says what that peer may run: nothing, anything, or a list of modules and functions.
- **Connections.** Each call is one request on its own connection, or one of many requests on a multiplexed session. A token given after a full admission makes the next connection quicker. A token is never kept across a restart.
- **The forbidden guard.** A fixed deny list is applied before any permission. No whitelist entry can permit what it forbids: functions that load code, control the operating system, open sockets, create atoms or change tracing, and all of BEES's own modules.
- **The MFA table.** The functions a peer may name at all are compiled into the program. A function not in the table does not exist.
- **Suspicion and quarantine.** Each whitelist entry has a counter. It rises on protocol violations, refused requests, invalid tokens, errors and timeouts, and falls on each successful permitted request. A peer that goes over the limit is quarantined: its token is withdrawn and its connections are refused. Recovery is only by an operator's reset or a restart of the node.

TRUST is built over mutual TLS 1.3, with multiplexed sessions.

## TEMPUS: nodes that come and go

TEMPUS (Transient Entities Managed by a Peer-overlay for Unified Security) is a membership layer for nodes that cannot be listed ahead of time.

- Each node makes its own key pair when it first runs. Its identity is the SHA-512 of its public key. No secret is shared between peers.
- To be admitted, a node needs a short-lived token signed by the producer, the service that owns the product, which names the node's public key and its kind of peer. It must also prove that it holds the matching private key, by signing a fresh challenge.
- Admitted nodes find each other by gossip sampling (the Cyclon protocol). Sampling only ever sees nodes that are already admitted.
- Three groups of peers are kept apart and never mix: edge peers (the short-lived nodes), bridge peers (which connect to TRUST networks), and sentinel peers (which guard admission).

TEMPUS decides who may be a member. TRUST decides what a member may do. A short-lived node that needs a stable service goes through a bridge, and TRUST's rules apply from there.

Most of TEMPUS is built, over mutual TLS 1.3 with Ed25519 identities: networked nodes, the TLS link, admission, gossip discovery, a bridge node, start-up checks, and calls between tempus nodes. Example clients exist in Python, Kotlin, Swift and Silica; they are for testing and illustration only, not production. What TEMPUS still lacks is listed in [tempus-progress.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/development-plan/tempus-progress.md).

## What is refused, and how

The rule of SEMP mode: **a refused peer is told nothing.** There is no error frame. A refusal closes the connection, and the reason is written to the receiving node's own log. Among the things refused:

- a TLS handshake outside the profile, a missing client certificate, or the wrong protocol name;
- a fingerprint not in the whitelist, or one that is quarantined;
- a server whose fingerprint is not the pinned one (the call ends with nothing sent);
- an invalid, expired or revoked token;
- a malformed frame, a frame larger than the configured limit, or an atom the program does not hold;
- a function on the forbidden list, one the peer's entry does not permit, or one not in the MFA table;
- a call that runs longer than its time limit;
- over PQNoise: an unknown fingerprint, a handshake the engine refuses, a handshake not finished in time, and a connection beyond the 16 a node holds at once;
- an OpenSSL older than 4.1.0, at compile time, at build time and at run time;
- a bad configuration value, at boot, before any actor starts.

The full table, with the audit line each refusal writes, is section 10.1 of the specification.

## What is not protected

- **BEAM mode is a downgrade.** With `transport tcp` nothing is encrypted and the cookie is the only credential. Any connected node may send to any name the node serves.
- **The auth-none node** has no authentication and no encryption. It is loopback only and for tests.
- **A node cannot be both** a BEAM-mode node and a SEMP node.
- **File checks are not built.** BEES does not check whether a configured path names a readable file, or whether a key file's mode excludes other users.
- PQNoise does not hide that two machines are talking, how much they send or when. It does not protect a machine that has already been broken into.

## The move to post-quantum cryptography

TRUST and TEMPUS are moving from TLS 1.3 to post-quantum **PQNoise** handshakes. BEAM mode keeps TLS. PQNoise is the post-quantum version of the Noise protocol framework, published with security proofs by Angel, Dowling, Hülsing, Schwabe and Weber (*Post Quantum Noise*, ACM CCS 2022). SEMP uses its patterns as published.

| Job | Algorithm |
| --- | --- |
| Agreeing on a secret | ML-KEM-1024 |
| Proving who signed something | ML-DSA-87 |
| Encrypting messages | AES-256-GCM |
| Hashing and fingerprints | SHA-512 |

These come from the [PQC_encrypt](https://github.com/Silica-Language-and-Compiler/PQC_encrypt) extension, implemented in Silica. BEES has no cryptographic code of its own in Silica. BEES does not pin PQC_encrypt: it moves to the latest release.

- **pqKK, for TRUST.** Both sides know each other's public key in advance, from the whitelist and the pins. The handshake is `Noise_pqKK_MLKEM1024_AESGCM_SHA512`: ML-KEM-1024 only, with no classical key exchange and nothing to negotiate. A single-use key in each handshake gives forward secrecy. The receiver trusts the caller only once the caller's first encrypted message opens. **Built, macOS only**, beside the TLS link: a TRUST node is built with one link or the other. Every existing node, bridge and example still uses the TLS link.
- **pqIK, for TEMPUS.** The receiver does not know the caller in advance. The caller sends its public key hidden inside the first message, and the receiver checks a producer token signed with ML-DSA-87. **Designed, not built.**

A node over PQNoise keeps its identity in PQC_encrypt's key store: on macOS under a key held in the login Keychain, on Linux under a key held in a TPM 2.0. The private key stays inside PQC_encrypt; BEES refers to it only by a handle.

## The TLS profiles in use today

| Use | Algorithms |
| --- | --- |
| TRUST over TLS | TLS 1.3 only. Key exchange `X25519MLKEM768`; plain `X25519` only for peers marked classical. AES-256-GCM or ChaCha20-Poly1305. Ed25519 or ECDSA P-256 certificates. Client certificate required. Tickets, resumption, 0-RTT, renegotiation and compression off |
| TEMPUS | TLS 1.3 only. `X25519MLKEM768` only. Ed25519 only |
| BEAM mode | The cookie handshake's MD5, as Erlang defines it. With `transport tls`: TLS 1.3, `X25519MLKEM768` preferred and `X25519` accepted. With `transport tcp`: no encryption |

## The full record

- [Cryptography in BEES](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/cryptography.md): every algorithm, protocol, key, token and certificate BEES uses, with parameters, source locations, exposure and data lifetime.
- [The cryptographic bill of materials](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/cbom.cdx.json) (CBOM, CycloneDX 1.6): the same facts in machine-readable form. `make kit` checks it against the source.
- [PQNoise, pqKK and pqIK](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/documents/pqnoise.md), for readers who are not cryptographers.
- [PQC-Gap-Analysis](https://github.com/Silica-Language-and-Compiler/PQC-Gap-Analysis), where post-quantum readiness is tracked.
