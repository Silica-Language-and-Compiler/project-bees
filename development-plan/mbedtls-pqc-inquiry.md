# Mbed TLS post-quantum inquiry (D54, PQC plan P-5)

> **Note, 2026-12-22.** Kept as written. D54, which this draft served, was withdrawn on 2026-12-19 (roadmap D59): no board has a
> TLS engine, and the ESP32-S3 and the NUCLEO-L476RG run no TRUST, TEMPUS or bridge node. SEMP uses no TLS on any platform (D60).
> Current source: [contract/bees-specification.md](../contract/bees-specification.md) section 1.4.

**Status: draft, 2026-12-07, not sent.** The owner sends it. Where: the Mbed TLS mailing list
(`mbed-tls@lists.trustedfirmware.org`) or a GitHub discussion on `Mbed-TLS/mbedtls` (TF-PSA-Crypto holds the crypto).
When the answer comes, record it in D54 (roadmap.md) and set the review date there.

---

**Subject:** Roadmap dates for ML-KEM, ML-DSA and Ed25519 in Mbed TLS / TF-PSA-Crypto

Hello,

We build an open-source distribution library that runs TLS 1.3 on two microcontroller boards (STM32L476RG and ESP32-S3)
with Mbed TLS 4.2.0, and on hosted platforms with OpenSSL. Our hosted nodes negotiate X25519MLKEM768 and can be
configured for the CNSA 2.0 suite (ML-KEM-1024, ML-DSA-87). Our boards currently fall back to classical key exchange,
which the hosted side must allow for each board peer.

Following the NSA advisory *Immediate Actions to Push Toward Post-Quantum* (PP-26-4956), which asks projects to ask their
vendors these questions, we would be grateful for whatever the project can share:

1. Is ML-KEM (FIPS 203) planned for TLS 1.3 key exchange, and in which form: `X25519MLKEM768`, `SecP384r1MLKEM1024`,
   `MLKEM1024`? Is there a target release or quarter?
2. Is ML-DSA (FIPS 204), in particular ML-DSA-87, planned for TLS 1.3 certificates and handshake signatures? Target?
3. Is Ed25519 planned for TLS 1.3 signatures (we use it on hosted nodes today)?
4. Will these fit the memory of a Cortex-M4 with 128 KiB of RAM, or are they expected only on larger parts?
5. Is there a branch or pull request we could test against our trials?

Thank you for your work on Mbed TLS.
