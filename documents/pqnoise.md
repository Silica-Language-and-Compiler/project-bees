# PQNoise, pqKK and pqIK

This page explains, without assuming any knowledge of cryptography, how SEMP's two parts, TRUST and TEMPUS, will protect their connections against attackers who have quantum computers. It covers three names you will see in BEES's documents: **PQNoise**, **pqKK** and **pqIK**.

Status: this is the planned design (decision D58, December 2026). TRUST and TEMPUS use TLS 1.3 today. BEAM mode, which talks to standard Erlang nodes, keeps TLS and is not affected.

## The problem

When two computers talk over a network they need to agree on a secret key that nobody else knows. With that key they can scramble their messages so that eavesdroppers see only noise, and so that any change made along the way is detected.

Today most systems agree on that key with mathematics that a large enough **quantum computer** could break. Such machines do not exist yet, but an attacker can record encrypted traffic now and decrypt it later, once they do. This is called *harvest now, decrypt later*. Anything that must stay secret for years is already at risk.

**Post-quantum** cryptography uses mathematics that quantum computers are not known to break. The United States government's list of approved post-quantum algorithms, CNSA 2.0, names the ones SEMP will use:

| Job | Algorithm | In plain words |
|---|---|---|
| Agreeing on a secret | ML-KEM-1024 | A locked box: anyone can lock a secret inside using your public key, and only you can open it |
| Proving who signed something | ML-DSA-87 | A signature that only the holder of a private key can make, and anyone can check |
| Scrambling the messages | AES-256-GCM | Fast encryption that also detects tampering |
| Fingerprints | SHA-512 | A short, unique summary of any data |

All of these are implemented in Silica, in the PQC_encrypt extension, so they run the same way on servers, laptops and small boards.

## What PQNoise is

Algorithms on their own are not enough. Two computers also need a **handshake**: an exact sequence of messages that ends with both sides holding the same secret keys, sure of who the other side is, and with nobody in between able to learn or change anything. Designing a handshake is where most security mistakes happen, so SEMP does not invent one.

**Noise** is a well-known framework for building handshakes. Applications such as WhatsApp and WireGuard use handshakes built with it. Noise describes each handshake as a short **pattern**, a few lines that say who sends what and in which order. The framework turns the pattern into a complete, precisely defined protocol.

**PQNoise** is the post-quantum version of Noise, published by a team of cryptographers in 2022 (Angel, Dowling, Hülsing, Schwabe and Weber, *Post Quantum Noise*, ACM CCS 2022). It replaces Noise's older key agreement with locked boxes (ML-KEM). The authors give a mathematical proof that each of its patterns is secure. SEMP uses their patterns exactly as published, with no changes.

The two letters after "pq" in a pattern's name say what each side knows about the other at the start:

- **K** (*known*): that side's public key is already known to the other side before they connect.
- **I** (*immediate*): that side sends its public key straight away, hidden inside the first message.

## pqKK: when both sides already know each other (TRUST)

TRUST connects long-lived servers that an operator has set up in advance. Each node's configuration already lists the public keys of the peers it may talk to: its whitelist. Both sides are known to each other, so TRUST uses **pqKK**.

How it works, in one round trip:

1. **The caller sends the first message.** It locks a fresh secret in a box that only the receiver's long-term key can open. It also includes a brand-new, single-use public key made just for this connection.
2. **The receiver answers.** It opens the box. Then it locks two more secrets: one in a box for the caller's single-use key, and one in a box for the caller's long-term key.
3. **Both sides combine the three secrets** into the keys for this connection. From here on, everything is encrypted.

Why that is safe:

- **Only the right receiver can answer.** The first box opens only with the receiver's private key. An impostor cannot produce a correct reply.
- **Only the right caller can continue.** The last box opens only with the caller's private key. The receiver trusts the caller only after the caller's first encrypted message arrives and checks out. That message is TRUST's request, so a request is never acted on before the caller is proven.
- **Old traffic stays secret.** The single-use key is thrown away after the handshake. Even if both long-term keys are stolen years later, recorded connections cannot be decrypted. This is called *forward secrecy*.
- **Nothing can be changed in transit.** Every message is folded into a running fingerprint of the whole conversation. If an attacker alters, removes or reorders anything, the two sides end up with different keys and the connection fails.

## pqIK: when the receiver does not know the caller yet (TEMPUS)

TEMPUS connects short-lived devices, such as phones, laptops and edge nodes, that come and go. A caller learns the receiver's public key from the network's gossip, so the receiver is known. But the receiver cannot list every device that might call it in advance. What it trusts instead is a short-lived **token** signed by the network's producer with ML-DSA-87. For this case the design proposes **pqIK**.

pqIK is like pqKK with one difference. In the first message the caller also sends its own long-term public key, **hidden inside** the encrypted part, where eavesdroppers cannot see it. The receiver unlocks it, then checks the caller's token: the producer's signature must be valid, the token must not have expired, and it must name exactly that public key.

What this adds:

- **Callers stay private.** Someone watching the network cannot tell which device is calling. With pqKK the caller has to name itself in the clear, because the receiver needs to know which key to use.
- **No separate proof step.** Today TEMPUS asks each side to sign a random challenge to prove it holds its key. In pqIK the handshake itself proves it, because only the holder of the private key can open the boxes locked for it.

The same guarantees as pqKK still hold: only the right receiver can answer, the caller is trusted only once proven, old traffic stays secret, and tampering is detected.

## How the pieces fit together

| Layer | What it does |
|---|---|
| Algorithms (ML-KEM-1024, ML-DSA-87, AES-256-GCM, SHA-512) | The post-quantum building blocks |
| PQNoise | The proven rulebook that turns the building blocks into a handshake |
| pqKK (TRUST) and pqIK (TEMPUS) | The specific handshake each part of SEMP uses, chosen by what each side knows in advance |
| TRUST and TEMPUS rules | What happens once the connection is secure: the whitelist, permissions, tokens, suspicion and quarantine, and silent refusal |

A few further details make the design harder to misuse:

- **TRUST and TEMPUS can never be confused.** Each starts its handshake by mixing in its own name (`trust/2` or `tempus/2`). A connection made for one cannot be used as the other.
- **Bad random numbers are guarded against.** Each node keeps one extra secret key that it mixes into every random value it uses in a handshake. A device whose random number generator is weak still does not give its keys away.
- **One fixed set of algorithms.** There is nothing to negotiate and no older fallback, so an attacker cannot push a connection down to something weaker.
- **Secrets stay inside the cryptography.** The private keys live inside PQC_encrypt's actors, and the rest of the program refers to them only by a number. Application code never holds them.

## What it does not do

- It does not hide that two machines are talking, how much they send or when. It hides what they say and, with pqIK, which TEMPUS device is calling.
- It does not protect a machine that has already been broken into. An attacker who controls a node can act as that node.
- It does not decide who is allowed to do what. TRUST's whitelist and TEMPUS's tokens still do that, as they do today.

## Further reading

- [semp.md](semp.md), [trust.md](trust.md) and [tempus.md](tempus.md): what TRUST and TEMPUS are.
- [development-plan/semp-pqnoise.md](../development-plan/semp-pqnoise.md): the technical design and plan.
- *Post Quantum Noise*, Angel, Dowling, Hülsing, Schwabe and Weber, ACM CCS 2022 (IACR ePrint 2022/539).
- The Noise Protocol Framework: noiseprotocol.org.
