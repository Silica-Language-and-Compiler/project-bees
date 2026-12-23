# PQNoise, pqKK and pqIK

This page explains, without assuming any knowledge of cryptography, how SEMP's two parts, TRUST and TEMPUS, protect their connections against attackers who have quantum computers. It covers three names you will see in BEES's documents: **PQNoise**, **pqKK** and **pqIK**.

Status: built (decision D58, and decision D60 of 2026-12-22, which took TLS out of SEMP). TRUST runs over pqKK and TEMPUS over pqIK, and neither uses TLS. BEAM mode, which talks to standard Erlang nodes, keeps TCP or TLS 1.3 and uses none of this.

## Why now: the NSA's post-quantum advisory

In December 2026 the United States National Security Agency published a Cybersecurity Advisory, *Immediate Actions to Push Toward Post-Quantum* (PP-26-4956). It tells organizations to move to **post-quantum cryptography** now, in line with Executive Order 14412, rather than wait for a finished long-term plan. Post-quantum cryptography uses mathematics that quantum computers are not known to break, unlike much of the cryptography in use today. (A quantum computer large enough to break today's methods does not exist yet, but traffic recorded now could be decrypted once one does: the risk known as *harvest now, decrypt later*.)

The advisory lists six actions, ordered for the quickest and broadest gains:

1. **Inventory** where cryptography is used, and which algorithms each system uses.
2. **Move TLS to TLS 1.3** with approved settings, turning on post-quantum options wherever they exist.
3. **Stand up post-quantum certificate authorities** and roots of trust.
4. **Replace or reissue certificates and code signatures** that use old algorithms.
5. **Update software and firmware** to enable post-quantum cryptography, and then use it exclusively: "Do not leave non-PQC defaults in place."
6. **Isolate what cannot be upgraded yet**, and watch live traffic for weak cryptography that is still in use.

The algorithms it points to are **CNSA 2.0**, the post-quantum suite approved for US national security systems. SEMP adopts it in full:

| Job | Algorithm | In plain words |
|---|---|---|
| Agreeing on a secret | ML-KEM-1024 | A locked box: anyone can lock a secret inside using your public key, and only you can open it |
| Proving who signed something | ML-DSA-87 | A signature that only the holder of a private key can make, and anyone can check |
| Scrambling the messages | AES-256-GCM | Fast encryption that also detects tampering |
| Fingerprints | SHA-512 | A short, unique summary of any data |

All of these are implemented in Silica, in the PQC_encrypt extension, so they run the same way on every platform that runs SEMP: macOS on Apple Silicon, Linux x86-64 and Linux AArch64. Boards too small for PQC_encrypt (the ESP32-S3 and the NUCLEO-L476RG) run no TRUST or TEMPUS node. They reach the network through a bridge node on a larger board or a host.

**A forward-looking choice, on purpose.** Taking PQC_encrypt's implementation of CNSA 2.0 (ML-KEM-1024, ML-DSA-87, AES-256-GCM, SHA-512) as the only cryptography of SEMP is a choice that looks forward and, on purpose, does not look backward. SEMP offers no classical algorithm, no hybrid of old and new, no negotiation and no fallback for a peer or a machine that cannot run these algorithms. BEES will not add one. A system that cannot run them is not given a weaker link: it reaches the network through a bridge node on a machine that can.

SEMP goes further than the advisory's interim steps. Rather than tuning TLS, TRUST and TEMPUS use a handshake built only from CNSA 2.0 algorithms, with no older fallback to leave in place. The rest of this page explains how.

## Encapsulation and decapsulation: the locked box

ML-KEM is a **key encapsulation mechanism**, or KEM. The rest of this page talks about "locking a secret in a box" and "opening the box". Those are the two KEM operations, **encapsulation** and **decapsulation**. Here is what they mean.

**The key pair.** Each party that will receive secrets first makes a pair of keys:

- a **public key**, which it can hand to anyone. It works like an open padlock: anyone can snap it shut, but nobody can open it again with it;
- a **private key**, which never leaves the party. It is the only thing that opens a padlock made from the matching public key.

**Encapsulation (locking).** Someone who wants to share a secret with the key's owner takes the public key and runs encapsulation. Encapsulation does two things at once:

1. It makes a brand-new random secret, called the **shared secret**. The sender chooses nothing; the secret is fresh every time.
2. It locks that secret into a sealed package called the **ciphertext**.

The sender keeps the shared secret and sends only the ciphertext. Anyone who sees the ciphertext on the way learns nothing about the secret inside.

**Decapsulation (unlocking).** The key's owner runs decapsulation on the ciphertext with its private key and gets back exactly the same shared secret. Now both sides hold the same secret, and nobody else does.

```
  Receiver                                 Sender
  makes public key + private key
  public key  ───────────────────────────►
                                           encapsulate(public key)
                                             → shared secret (kept)
                                             → ciphertext
            ◄───────────────────────────── ciphertext
  decapsulate(private key, ciphertext)
    → the same shared secret
```

A few things are worth knowing:

- **It is not encryption of your data.** A KEM only creates and delivers a fresh random secret. The secrets from a handshake are fed into a key-derivation step, and the keys that come out of it encrypt the actual messages, with AES-256-GCM.
- **Only the private key opens it.** That is why a KEM also proves identity: if a party can produce something that depends on the shared secret, it must hold the private key. PQNoise uses this in place of signatures during the handshake.
- **Long-term and single-use keys.** A node's identity is a long-term key pair that it keeps for its lifetime. In each handshake the caller also makes a single-use key pair and throws its private key away afterwards. Secrets locked to the single-use key can never be recovered later, even if every long-term key is stolen. That is forward secrecy.
- **A tampered package fails safely.** If an attacker changes a ciphertext, decapsulation still gives a result, but a useless one that does not match the sender's secret. The two sides then derive different keys, and the very next encrypted message fails to check. Nothing about the private key leaks.
- **Sizes.** An ML-KEM-1024 public key is 1,568 bytes, a ciphertext is 1,568 bytes, and the shared secret is 32 bytes. That is why post-quantum handshake messages are a few kilobytes rather than a few dozen bytes.
- **Speed.** On a current Mac, BEES measured about 0.8 ms to make a key pair, 1.0 ms to encapsulate and 1.2 ms to decapsulate.

In the pattern notation of the next sections, **`skem`** means "encapsulate to the other side's long-term (static) key" and **`ekem`** means "encapsulate to the other side's single-use (ephemeral) key". **`s`** and **`e`** mean "send my long-term or single-use public key".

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

TEMPUS connects short-lived devices, such as phones, laptops and edge nodes, that come and go. A caller learns the receiver's public key from the network's gossip, so the receiver is known. But the receiver cannot list every device that might call it in advance. What it trusts instead is a short-lived **token** signed by the network's producer with ML-DSA-87. For this case TEMPUS uses **pqIK**.

pqIK is like pqKK with one difference. In the first message the caller also sends its own long-term public key, **hidden inside** the encrypted part, where eavesdroppers cannot see it. The receiver unlocks it, then checks the caller's token: the producer's signature must be valid, the token must not have expired, and it must name exactly that public key. That check is only a first filter. Anyone can copy a token from the network, and anyone who records a first message can send it again, so the first message alone proves nothing about who sent it. The receiver admits the caller only when the caller's next message arrives, because only the holder of the matching private key can produce it.

What this adds:

- **Callers stay private.** Someone watching the network cannot tell which device is calling. With pqKK the caller has to name itself in the clear, because the receiver needs to know which key to use. (The privacy has one limit: if a receiver's long-term key is stolen later, an attacker who recorded earlier connections could learn which devices called that receiver. The conversations themselves stay secret.)
- **No separate proof step.** The first version of TEMPUS (`tempus/1`, now gone) asked each side to sign a random challenge to prove it held its key. In pqIK the handshake itself proves it, because only the holder of the private key can open the boxes locked for it.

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
- It does not decide who is allowed to do what. TRUST's whitelist and TEMPUS's tokens do that.

## Further reading

- NSA, *Immediate Actions to Push Toward Post-Quantum*, Cybersecurity Advisory PP-26-4956, December 2026.
- [semp.md](semp.md), [trust.md](trust.md) and [tempus.md](tempus.md): what TRUST and TEMPUS are.
- [contract/bees-specification.md](../contract/bees-specification.md), sections 5.5, 6.2, 8.3 and 8.4: what is built.
- [development-plan/semp-pqnoise.md](../development-plan/semp-pqnoise.md): the technical design and its record.
- *Post Quantum Noise*, Angel, Dowling, Hülsing, Schwabe and Weber, ACM CCS 2022 (IACR ePrint 2022/539).
- The Noise Protocol Framework: noiseprotocol.org.
