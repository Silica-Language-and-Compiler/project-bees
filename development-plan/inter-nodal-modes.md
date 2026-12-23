# BEES Inter-Nodal Modes: SEMP/TRUST and Standard BEAM Distribution

> **Revised 2026-12-22 (roadmap D58, D59, D60). Read this first.** TRUST and TEMPUS use no TLS. All of SEMP's cryptography is the
> Silica extension PQC_encrypt's: TRUST runs over a PQNoise session `Noise_pqKK_MLKEM1024_AESGCM_SHA512` (prologue `trust/2`) and
> TEMPUS over `Noise_pqIK_MLKEM1024_AESGCM_SHA512` (prologue `tempus/2`). A node's identity is an ML-KEM-1024 key pair kept in
> PQC_encrypt's key store, and its fingerprint (TRUST) or peer id (TEMPUS) is the SHA-512 of the public key. There are no
> certificates, no ALPN, no Ed25519 and no proof-of-possession frames in SEMP. TRUST's frames inside the session are the
> `trust/1` frames of section 3.6, unchanged. BEAM mode keeps TCP or TLS 1.3 and uses nothing of PQC_encrypt. SEMP runs on macOS
> on Apple Silicon, Linux x86-64 and Linux AArch64; a board too small for PQC_encrypt (the ESP32-S3, the NUCLEO-L476RG) runs no
> TRUST, TEMPUS or bridge node and uses a bridge node on a larger board or a host. TEMPUS is built in most parts, not post-1.0.
> The table below, the two diagrams (sections 1 and 3.6), guarantee 1 of section 3.1 and the client flow of section 3.9 are
> corrected to this. Sections 3.2, 3.3, 3.5 and 5 are kept as the record of the TLS design and each carries a note. The current
> source is [contract/bees-specification.md](../contract/bees-specification.md) sections 5, 6 and 8, and
> [semp-pqnoise.md](semp-pqnoise.md) section 14.12. The revision notes that follow are older and are kept as written.
>
> **Revised 2026-11-06 (roadmap D36, D37, D38).** The two modes are **two separate implementations, both presented.** **BEAM
> mode** speaks the Erlang distribution protocol (handshake version 6, ETF) with Erlang's own cookie authentication, so stock
> nodes can connect. **TRUST mode** is SEMP's: its wire is a 4-byte length and one ETF map per frame, one CALL or CAST of an
> MFA per connection (a bounded session under B2), over mutual TLS 1.3 with ALPN `trust/1` and the certificate whitelist. TRUST is
> **not layered around the Erlang distribution protocol, does not "ride" it, and cannot talk to a regular BEAM node.** Both wrap
> ETF, though TRUST may not use all of it. The earlier (2026-11-04, D34) wording in this file that TRUST uses the distribution
> protocol with its security layered on top is **withdrawn**; D8 (a TRUST-specific term encoding) stays withdrawn only in the
> sense that TRUST's frames are ETF maps. Configuration is the BEES file **`bees.config`**
> ([bees-config-file.md](bees-config-file.md), D37), which replaces the `sys.config` this file used to describe; **a node runs one
> mode, chosen there, and the default is TRUST.** Where this document still says `trust/1` term encoding it means SEMP's ETF map frames.
>
> **Update 2026-11-10 (N3, built and run on silica-999926):** TRUST logic over plaintext loopback exists (`src/trust/`): SEMP's map frames, CALL, CAST and result one request per connection, the whitelist, the forbidden guard and the permission gate, tokens from the native edge with a constant-time compare, suspicion and quarantine with a local operator reset, the timeouts and the `trpc` client; the peer identity is a test-only stand-in for the certificate fingerprint (R5) until TLS (N4). See [spikes/N3-trust.md](spikes/N3-trust.md).
>
> **Status, exactly (2026-11-06).** Built (milestones M0 to M5, BEES to BEES on `127.0.0.1`): BEAM mode's wire **without** the
> cookie digest, framing, ticks and `REG_SEND`. **Not built:** the cookie digest, EPMD, links and pids on the wire, any TRUST
> code, TLS, the configuration reader. The plan is the milestones N0 to N5 of [mvp.md](mvp.md) section 5.
>
> **Two design rules, required and not yet shown to work (user rulings 2026-11-06).** (1) In both modes every encode (value to
> ETF bytes) and decode (bytes to value) is written in the `sequence` of a `sequence ... produces pure ... end` block whose
> result is pure, so that no tainted value is sent or received across an actor boundary or by a cast. (2) A connection has
> exactly one **send actor** (owns the outgoing buffer, encodes in its block, hands bytes to the carrier) and one separate
> **receive actor** (owns the incoming buffer, takes bytes from the carrier, decodes in its block, delivers typed values
> onward); BEAM mode's link and TRUST's one-request connection or session each use the same two. See mvp.md 3.3 and 4. **Update 2026-11-06 (checked
> read-only on `silica-999935`):** the language now has `encode((:etf), value)` and `decode((:etf), frame)`, which replaced `recreate`
> (SD-32 resolved), plus `wireframe` and a hosted `(:tcp)` carrier, and its own demo calls them in this form. M0 had rejected only a
> *hand-written* rebuild (E2100). **Unproven, untested by BEES:** that `decode` on bytes that came from a carrier passes the taint checker end to end
> in BEES's receive-actor shape (N0.1); N0.0 ports BEES's M3 code to the language's calls. BEES's own code is still the stub until then.
> **Checked 2026-11-10 on `silica-999926`:** the port is built and run, the stub is gone, and the checker raises nothing on `decode` of
> carrier bytes or on `encode` output handed to the carrier (`trials/m3_dist`, `trials/m4_demo`); SD-25 (the FFI result handler is not
> checked) is why this is not yet a proof of de-tainting.

BEAM-language programs compiled to Silica through BEES reach other nodes in one of two modes:

| | **SEMP/TRUST** (default) | **Standard BEAM distribution** (explicit downgrade) |
| --- | --- | --- |
| Purpose | Secure-by-default service-to-service RPC between nodes | Interoperability with existing Erlang/OTP clusters, and BEAM-equivalent behaviour on trusted networks |
| Programming interface for compiled code | `trpc:call/4,5`, `trpc:cast/4,5`: the BEAM_SEMP API | The standard one: `!` to remote pids and `{Name, Node}`, links, `spawn/4`, `erpc`, `rpc`, `global`, `pg` |
| Wire | SEMP's: 4-byte length, one ETF map per frame; **not** the distribution protocol | The Erlang distribution protocol (handshake version 6, 4-byte framing, control messages) and ETF |
| Transport | A PQNoise pqKK session through PQC_encrypt, both sides authenticated; no TLS (D60) | TCP, optionally TLS 1.3 compatible with `inet_tls_dist` |
| Peer identity and authentication | SHA-512 fingerprint of the peer's ML-KEM-1024 public key; whitelist and pins | `name@host` plus creation, and Erlang's cookie challenge and MD5 digest (N2) |
| Talks to a regular BEAM node | **No** | **Yes** (built, N2) |
| Discovery | Explicit `host:port`, with the server's public key pinned; no EPMD | EPMD (port 4369) |
| Connection model | Short-lived: one request (B1), or a bounded session window (B2) | Long-lived, full mesh, with net ticks |
| What a peer may do | Call or cast MFAs that the whitelist allows for its fingerprint and that the forbidden guard does not block. Nothing else. | What an OTP peer may do (send, link, exit), with remote spawn off unless enabled (§4.5) |
| Failure reporting to the peer | None; failures are logged locally and scored as suspicion | As in OTP: exit reasons, `noconnection` |
| Remote pids and links | No; not for 1.0 (roadmap decision D9) | Yes |

Both modes are part of Track B ([parallel-tracks.md](parallel-tracks.md)). They are milestones B1 and B2 (TRUST) and
B3 and B4 (BEAM mode) in the [roadmap](roadmap.md); the next stage builds them as N0 to N5 (mvp.md section 5: N2 is BEAM mode's first part, N3 to N5 are TRUST). Both modes are built (2026-12-22). The Erlang code in
`BEAM_SEMP` was the **design starting point**, and BEES is the implementation. Where that code disagrees with its own
documentation, this document follows the documentation. §3.12 lists every such discrepancy.

> **Decisions.** Every decision this document cites has been made ([roadmap §6](roadmap.md#6-decisions)), except
> D27, TLS session resumption in TRUST (§3.5), which waits on B1's latency numbers.

Both modes are implemented in Silica as parts of the BEES shim, and so is everything above them that OTP supplies as
Erlang libraries: `net_kernel`, `erpc`, `rpc`, `global` and `pg` are BEES's own (roadmap D24). Compiled BEAM code
reaches them through the usual module names (`trpc`, `erlang`'s distribution BIFs, and those modules), so an
application written for BEAM_SEMP or for distributed Erlang keeps its source code.

---

## 1. Shared architecture

```mermaid
graph TD
  subgraph "Compiled BEAM-language code"
    APP[processes] -->|trpc:call/cast| TRPC[trpc API]
    APP -->|"! / link / erpc"| DBIF[distribution BIFs]
  end
  subgraph "SEMP mode: TRUST"
    TR[bees_trust] <--> TCODEC[TRUST frame codec: ETF maps<br/>trust/1 frames]
    TCODEC <--> PQL[PQNoise session link<br/>bees_pq_link, pqKK, prologue trust/2]
    PQL <-->|by message| PQC[(PQC_encrypt, in Silica:<br/>session, hasher, key store)]
  end
  subgraph "BEAM mode"
    DI[bees_dist] <--> CODEC[ETF codec:<br/>the language's encode and decode]
    CODEC <-->|transport tls only| EDGE[(native edge:<br/>TLS 1.3 engine over OpenSSL)]
  end
  TRPC --> TR
  DBIF --> DI
  PQL <--> IOT["the language's (:tcp) carrier"]
  CODEC <-->|transport tcp| IOB["the language's (:tcp) carrier"]
  EDGE <--> IOB
  TR -->|allowlisted MFA via module table| W[per-request worker]
  DI -->|terms to pids and names| APP
```

*Diagram corrected 2026-12-22 (D60).* TRUST has no TLS and no cryptography in the native edge: its sessions, hashes and its
node's identity are PQC_encrypt's, reached by message. The native edge still gives TRUST the random bytes of its tokens and a
constant-time compare. BEAM mode uses the TLS engine only with `transport tls`, and nothing of PQC_encrypt. A node runs one mode,
so a program holds one of the two halves. The earlier diagram showed one shared path through `bees_io`, a native-edge TLS engine
for both modes and re-creation (S-5); the receive step is the language's `decode` since 2026-11-10. TEMPUS uses the same session
link in its pqIK form (prologue `tempus/2`), with PQC_encrypt's `signer` for the producer's ML-DSA-87 signature.

### 1.1 The remote invocation surface

Compiled BEAM code has `apply/3`. It works through the program-wide module table, which `bees_config` builds from
the dispatch entries each language compiler emits (roadmap §1, contract item 4). What a remote peer can invoke
therefore depends on the mode:

- **TRUST** follows the reference design exactly. A request names `{M, F, A}` and `Args`.
  1. The server first applies the **forbidden guard**. This is the reference implementation's default map, which
     covers code loading, ports, `apply`, `spawn*`, atom creation, `binary_to_term`, tracing, the registry, timers,
     OS and file access, transports, and OTP behaviour entry points. BEES extends it with its own internal modules: every
     `bees_*` module, the generated module-table, atom-lookup and dispatch-entry modules, and the `trpc`, `trust_`, `semp_` and `tempus_` prefixes.
  2. It then checks the fingerprint's **permission spec**.
  3. Only then does it call the function through the module table, in a per-request worker process.

  A function that was not compiled into the executable does not exist, so the reachable set is always finite and
  known when the application is built.
- **BEAM mode** follows OTP. Messages are delivered to any pid or registered name, as they are between Erlang nodes.
  Remote spawn (SPAWN_REQUEST, which is what `erpc` and `rpc` use) is governed by the scoped `spawn` option in §4.5,
  and is off by default. Calls and casts to `gen_server`s and `gen_statem`s use OTP's `gen` protocol (§4.7).

### 1.2 Re-creation and the ingress gate

BEES keeps Silica's FFI spec as written.
- FFI-derived data stays tainted however it is copied (FFI spec §7.4).
- It cannot be sent on a transport (§7.3).
- It must be consumed or discarded in the handler that receives it (§7.6).

*Note, 2026-12-22: this section is the design of 2026-11-06. TLS is in the native edge for BEAM mode alone now; TRUST's and TEMPUS's sessions are PQC_encrypt's, in Silica (D60).*

TLS and secure random bytes come through the native edge (D17), so remote input takes one of two paths:

- **FFI-derived data** (TLS plaintext, random bytes, digests, peer-certificate data) is first **re-created** (S-5).
  - The language's derived `decode((:etf), ...)` (which replaced `recreate`) checks the declared limits, rebuilds the value, and rejects
    anything that does not fit its type, **in the `sequence` of a `sequence ... produces pure` block** (see the conversion rule below).
  - Only the re-created value leaves the handler. TLS ciphertext bound for a transport is re-created the same way.
- **Cleartext bytes from Silica's own transports** are untainted but untrusted.

**The conversion rule (user ruling 2026-11-06; required, not shown to work).** Re-creation and every other conversion between
typed values and ETF bytes, in BEAM mode and in TRUST mode, happens in the `sequence` portion of a `sequence ... produces pure ...
end` block: the **decode** in the connection's **receive actor**, the **encode** in its **send actor**, each block's result being
`produces pure`, so that no tainted value is sent or received across an actor boundary or by a cast, in either direction. What is
known: M0 (spikes/S8) found that a hand-written rebuild inside a worker's `produces pure` is rejected with E2100 (every value derived
from a tainted one is tainted, a `case` over literals included), SD-25 says the handler of an FFI-result cast is unchecked, and SD-32
said `decode`, `encode` and `recreate` were not callable in `silica-999936`; **on `silica-999935` they are callable** (`encode`, `decode`, replacing `recreate`; SD-32 resolved), and the
language's own demo uses them in this form. What is **unproven and untested by BEES**: that the form passes the taint checker for `decode` applied to bytes
that came from a carrier or foreign call, and for `encode` output handed to a carrier, in BEES's actor shapes. Milestone N0.1 (mvp.md section 5)
tests both and records the result in silica-defects.md with what must change if it fails; N0.0 first ports BEES's M3 receive path to the language's calls.
**Result (2026-11-10, silica-999926):** both pass the checker in BEES's actor shapes (the connection actor and per-frame assembler on the
receive side, the deliverer's decode, the proxies' encode and the writer's handoff to the carrier), with SD-25's caveat; recorded in
silica-defects.md, 2026-11-10 section.

Both then pass **`bees_ingress`**, the single path for remote input into processes. It does the protocol-level
validation that the compiler cannot do:

1. **Frame bounds come first.** Reject any length prefix above `frame_size_max`, and any argument payload above
   `args_len_max`, before decoding anything.
2. **Structural limits during decoding.** Maximum nesting depth, maximum element count per list, tuple and map,
   maximum total terms per frame, and maximum binary size.
3. **Atom policy.** BEAM atoms are Silica atoms. Silica's atom table is fixed at compile time, and BEES has no atom
   table of its own, so the gate never creates an atom. In both modes it looks each spelling up in the program's
   atom lookup (roadmap §4.6), accepts only atoms found there, and rejects a frame carrying any other atom under
   item 6 (D16).
   - In TRUST, atoms in the ETF map frames are accepted only if the atom lookup holds the spelling (SEMP's `binary_to_term` with `safe` does the same; D8 stays withdrawn).
   - In BEAM mode it is a difference from OTP, which creates new atoms. An OTP peer that sends an atom the program's
     compiled code never mentions has its frame rejected.
   - Because every pid carries its node's name as an atom, **every node allowed to connect in BEAM mode must be
     named in the code** (D16). The handshake enforces this (§4.3).
4. **Type policy.**
   - TRUST accepts no pids, references, ports or funs.
   - BEAM mode accepts all of them. Local funs remain opaque, because their code is BEAM bytecode (gap ledger §5).
5. **Fresh construction.** The output `bees_term` is built from new Silica values in the gate's own short-lived
   worker.
6. **Silent failure toward the peer.** Any violation drops the frame and closes the connection according to the
   mode's rules, and writes an audit entry. In TRUST it also applies a suspicion increment.

The gate is small, has no bypass, and is fuzzed per validator. The external security review covers it.

### 1.3 Configuration

> **Replaced 2026-11-06 (D37).** This section used to describe a standard `sys.config`. BEES reads **no `sys.config`**. Its
> configuration is the BEES file **`bees.config`**, specified in [bees-config-file.md](bees-config-file.md) (a design: nothing
> is implemented, milestone N0 builds it).

The essentials, for this document:

- `bees.config` is Erlang term text, read at boot by BEES's own small reader (D26), whatever language the program is written in,
  so configuration is available before any compiled code runs and BEES depends on no converted OTP code to read it. On the
  ESP32-S3, which has no filesystem, the language compiler compiles `bees.config` and every file it names (certificates, keys,
  whitelist, server pins, cookie) into the application as a generated Silica module that the reader reads through the same
  interface (D26).
- A top-level `mode` chooses `beam` or `trust` (one per node, default `trust`, ruled by the user 2026-11-06); `node`, `beam` and `trust` sections carry every
  option. The `trust` section carries **every** SEMP option with SEMP's name, default and bounds (port, `tls_opts`, whitelist
  settings, `call_timeout_ms`, `suspicion_limit`, token settings, the DNS, connect, handshake and first-frame timeouts, frame
  and argument size caps, the `session` map, `acceptors`, `session_slots_max`) plus BEES's `server_pins_file`. The `beam` section carries
  what the earlier `bees_dist` entry carried (`transport`, `cookie_file`, `spawn`, `spawn_allowlist`; `enabled` became `mode`, `sname`
  became `node.name`) plus the cookie source, EPMD port, tick time, transport addresses and peers.
- Validation is fail-fast: an invalid value aborts boot with `bees.config:LINE: PATH: MESSAGE`; values are never clamped, as the
  multiplexing design requires.
- The build-time manifest lines (`node`, `creation`, `timing`, `peer`, `remote`, `local`) stay the schema; `bees.config` overrides
  values that change no generated code (bees-config-file.md section 2).
- The `trust` options of section 3.8 below are the same options with the defaults BEES chose where SEMP's sources disagree.
- **Rulings of 2026-11-06 (D39).** `listen_address` has no built-in default and must be written in the selected mode's section (trials
  write `127.0.0.1`); in `trust` mode a configured whitelist file that is missing or unreadable is a boot error with a clear message,
  never SEMP's silent standalone run (an unset one is an explicit, bannered standalone node); the frame and argument caps are BEAM's
  (section 3.8); `beam.auth none` is a loopback-only test setting until cookies exist (N2), and TRUST gets trials similar to M3 and M4,
  first over plaintext loopback with a test-only stand-in for the peer's certificate fingerprint (marked test-only everywhere), later
  over TLS. **Open: under discussion with the user:** how TRUST's `args` and result, any-type terms in SEMP, are handled.

---

## 2. Mode selection

*Rewritten 2026-11-06 (D36, D37). The earlier text said both modes may run on one node at once; that is amended.*

- **The mode is chosen in `bees.config`** (`{mode, beam}` or `{mode, trust}`; [bees-config-file.md](bees-config-file.md) section 3.1).
  **One mode per node, for now.** The two are separate implementations; running both on one node (two listeners, separate
  guards, one module table) is reserved, not designed, and is revisited after N5.
- **The default is TRUST** (roadmap D7, D37; ruled by the user 2026-11-06, D39): it is the secure-by-default mode, and BEAM mode is a downgrade that must be written
  down. With no `bees.config`, a node is a TRUST **standalone** node: no whitelist, so it accepts no inbound TRUST connections, but it
  can still act as a client (the reference calls this "standalone"). A node whose manifest has `remote` or `local` lines (they are
  BEAM-mode `REG_SEND` names) needs a file that says `{mode, beam}`.
- **BEAM mode** (explicit): starts its own listener; prints a downgrade banner at boot and then periodically; tags every log line
  and telemetry event with `mode=beam`. While the node is in TRUST mode, the distribution BIFs behave as on a non-distributed
  Erlang node: `node()` is `nonode@nohost`, and remote sends fail as they do there. Nothing is killed at run time, unlike
  `semp_kill_it_all` in the reference, because the BEAM listener was never started.
- **Downgrades are scoped.** BEAM mode's options (§4.5) each relax one property. TRUST has no downgrade options: it is
  either the mode or it is not (its only test setting, `plaintext_test_only`, binds loopback and prints a banner).
- **Status:** the mode choice and the file are a design; today's node layer is BEAM-mode wire without the digest and has no mode setting.

---

## 3. SEMP/TRUST

TRUST is the part of SEMP for stable, long-lived nodes. TEMPUS, the part for ephemeral peers, was planned for after 1.0 and is built in most parts (§5).

### 3.1 Guarantees

1. Every connection is a PQNoise pqKK session through PQC_encrypt, which authenticates **both** sides by their ML-KEM-1024 keys: the server looks the client's fingerprint up in its whitelist before any key work, and the client completes the handshake only with the holder of the key pinned for the address (§3.3). There is no TLS (D60).
2. A peer can invoke only the MFAs its whitelist entry allows, minus the forbidden guard.
3. No failure detail ever leaves the node. A successful call gets a `result` frame; a successful cast gets nothing;
   everything else closes the connection with no error body.
4. Misbehaviour is scored per fingerprint. Crossing the limit quarantines the peer until an operator resets it.
5. Every connection's resources are bounded: frame sizes, requests in flight, session age and idle time.

### 3.2 TLS profile

> **Superseded 2026-12-22 (D58, D60).** TRUST has no TLS profile. This section is the record of the profile TRUST had from N4.1
> (2026-11-12) until D60, and no code implements it for TRUST now. D41 and D44 are withdrawn (D59). What TRUST runs over is
> `Noise_pqKK_MLKEM1024_AESGCM_SHA512` with the prologue `trust/2`: [contract/bees-specification.md](../contract/bees-specification.md)
> sections 5.5 and 8.3. The TLS engine has one profile left, BEAM mode's (specification section 4.3).

BEES defines, implements and maintains this profile and every algorithm in it, through its own native edge over the TLS
library the programmer installs (D55, 2026-12-07: BEES owns all of its cryptography; no step waits on Silica). The profile
began as the one in Silica's `tls_quantum_safe_future.md` §4, but it is BEES's and changes only by BEES's decisions. From
D51 (proposed) the lists below are the `semp_default` row of a profile table chosen by `tls_profile`
([crypto-agility.md](crypto-agility.md)).

- TLS 1.3 only.
- ALPN must be `trust/1`; anything else closes the connection.
- Key exchange: hybrid X25519MLKEM768. Classical-only groups are refused. **Relaxed 2026-11-10 (D41) for the NUCLEO-L476RG and ESP32-S3 only**: Mbed TLS has no X25519MLKEM768, so those boards use classical X25519 (TLS 1.3). **D44 (2026-11-16, built): a hosted node stays X25519MLKEM768-only except for a peer whose whitelist entry is marked classical-allowed** (`classical_allowed_certs` in `bees.config`). The group list is fixed before the peer's certificate is known, so when any entry is marked the engine offers `X25519MLKEM768:X25519` (the server prefers the hybrid), and the TLS link, right after the handshake and before reading any TRUST byte, reads the negotiated group and the SHA-512 of the peer's certificate and refuses (audit `tls_group_refused`, connection closed) a classical connection unless that fingerprint is a marked whitelist entry. With no marked entry the engine offers the hybrid only and a classical-only peer fails inside the handshake. A downgrade by an attacker cannot succeed: the group is bound into the handshake transcript that both Finished messages and the certificate signatures cover, and the peer is authenticated by its certificate before TRUST reads anything.
- Ciphers: AES-256-GCM or ChaCha20-Poly1305.
- Certificates: Ed25519 or ECDSA P-256. Client certificates are required.
- No 0-RTT, no renegotiation, no compression.
- Peer trust is the SHA-512 pin of the peer certificate's DER (D11) plus the whitelist (**D43, 2026-11-16, built**). `cacertfile` is optional: with none, no chain is verified against any CA (a self-signed or any-issuer certificate is accepted by the handshake, its dates are not checked, and the pin or whitelist decides); with one, the chain is also verified against it, and there is still no implicit system trust store.

**Status 2026-11-12 (N4.1):** this profile is built for hosted nodes in `native/tls/silica_bees_tls.c` (OpenSSL, D40) and run on
macOS between BEES nodes on 127.0.0.1 (`trials/n4_trust_tls`; mvp.md N4). TLS sits between the language's `(:tcp)` carrier and
TRUST's framing and owns no transport (spike S12). **Decided and built 2026-11-16 (D43, D44): pins only by default, `cacertfile` optional; classical X25519 per marked whitelist entry.** Was open: whether the CA (`cacertfile`) stays beside the SHA-512
whitelist and pins (Silica's `ethernet_direct_mtls` example trusts by pin alone), and D41's board peers.


### 3.3 Identity and whitelists

> **Corrected 2026-12-22 (D60).** A fingerprint is the SHA-512 of the node's ML-KEM-1024 public key (1568 bytes), computed by
> PQC_encrypt's `hasher`, not of a certificate. A whitelist entry and a pin each hold the peer's fingerprint and public key, read
> from public key files (`whitelist_key_dir`). A node's own key pair is made by a provisioning run (`trust_new_identity`) and kept
> in PQC_encrypt's key store. "One certificate per node" reads "one key per node". The permission specs below are unchanged.
> The text below is the record of the certificate design.

- **Fingerprint**: FP = SHA-512 of the peer certificate's full DER (D11), computed in the native edge and re-created (S-5).
- **Server-side whitelist** (`whitelist_file`): certificate file → permission spec, exactly as the reference
  implementation reads it. Each certificate is loaded and fingerprinted at boot. A missing file is logged and
  skipped. The permission specs are:
  - `none`: the handshake succeeds but nothing is permitted. This is the default.
  - `any`: any MFA the forbidden guard allows. Discouraged.
  - a per-module list: `[{Module, any} | {Module, [{Function, Arity}]}]`.
- **Client-side pins** (`server_pins_file`, new relative to the reference): a TRUST client accepts a server only if
  its fingerprint is pinned for the address being dialled. The reference client relied only on the CA chain.
- **One certificate per node.** A shared certificate collapses identity and makes suspicion scoring meaningless. Boot
  warns when two whitelist entries share a fingerprint.

### 3.4 Executing MFAs

| Step | Reference implementation | BEES |
| --- | --- | --- |
| Argument count | `length(Args) =:= A` | Same, checked in `bees_ingress` before any other step |
| Forbidden guard | `semp_policy` default map plus internal prefixes | The same map, extended with BEES's internal modules (§1.1) |
| Permission gate | Whitelist spec for the fingerprint | Same |
| Execution | `apply(M, F, Args)` in the connection process | The module-table call, in a **per-request worker process**. That satisfies roadmap §4.2 (the garbage dies with the worker) and matches the multiplexing design's worker-per-request shape. |
| User code raises an exception | An error frame is sent (a defect) | The worker fails (D2), and its supervisor reports the exit (D23). The connection FSM logs `user_code_error` and counts it as suspicion. **No** frame is sent (§3.12 item 1). |

### 3.5 Tokens

> **Note, 2026-12-22.** Tokens are as described. The last paragraph's question of TLS session resumption (D27) no longer
> applies: TRUST has no TLS. B2 multiplexing is built.

- 48 random bytes by default (configurable from 32 to 64), from the native edge's secure random source and re-created (S-5), stored **per peer fingerprint** with
  an expiry. There is one token per fingerprint; a new one overwrites the old.
- Held in memory only, so a server restart invalidates every token. This is intended.
- Compared in constant time in the native edge until S-14. The result only decides accept or reject inside the handler, so it needs no re-creation.
- Revoked on quarantine.
- The client caches tokens per **server** fingerprint and presents one only to that server.
- The default TTL is unified to **300 s** (§3.12 item 5).

**What a token buys.** In the reference implementation, the whitelist and suspicion checks run on every connection
whether or not a token is presented. The token saves only the `token_issue` frame. For B1, BEES keeps that meaning: a
token proves a recent full-path admission, and both checks run every time because they are cheap lookups. B2
multiplexing is the real answer to handshake cost. TLS 1.3 session resumption is open (roadmap D27), to be
decided on B1's latency numbers. If allowed, it would use single-use, short-lived tickets bound to the peer
fingerprint, and still no 0-RTT.

### 3.6 The `trust/1` wire protocol

*Corrected 2026-11-06 (D36).* TRUST's wire is **SEMP's**, and it is **not the Erlang distribution protocol**: no handshake, no control messages, no EPMD. Each frame is a 4-byte big-endian length followed by one **ETF map** (what the reference writes with `term_to_binary` and reads with `binary_to_term` in safe mode: atoms only if they exist, D16). TRUST may not use all of ETF: it carries integers, floats, binaries, atoms (existing atoms only), lists, tuples and maps, and nothing else: no pids, references, ports or funs. BEES's own `trust/1` term encoding (D8) stays withdrawn. B1 (N3) defines which ETF subset is accepted. Every payload is a map with a `t` key. **In BEES the frame is converted in the `sequence` of a `sequence ... produces pure` block, in the connection's receive actor (decode) and send actor (encode), as in BEAM mode; a one-request connection and a B2 session each use that same pair, with the per-request workers behind the receive actor.** The top-level keys `t` and `ver` (currently `1`)
are required. Unknown top-level keys are ignored. An unknown `t` is a protocol error.

| `t` | Direction | Fields | Notes |
| --- | --- | --- | --- |
| `hello` | client → server | `ver` | **New.** A client with no token sends `hello` immediately. The reference server waited 2 s for silence instead (§3.12 item 3). |
| `token_present` | client → server | `ver`, `token` | The fast path. |
| `token_issue` | server → client | `ver`, `token` | The reply to `hello`. |
| `call` | client → server | `ver`, `req_id`, `m`, `f`, `a`, `args`, `opts` | `req_id`: at most 16 bytes, unique among this client's requests in flight on the connection. `opts` may carry `deadline_ms`. An `m` or `f` that is not an existing atom cannot name a compiled function, so it is denied. |
| `cast` | client → server | same as `call` | Never answered. |
| `result` | server → client | `ver`, `req_id`, `value` | Successful calls only. Under B2, results may arrive out of order. |
| `goaway` | server → client | `ver`, `reason`, `drain_ms` | B2 only. `reason` is one of `limit_reached`, `shutdown`, `deny`, `protocol`. |

This is the per-connection server state machine. It is implemented on Silica's state-machine trait (S-17); until that
trait lands, it is a plain behaviour with an explicit phase field.

```mermaid
stateDiagram-v2
  [*] --> link: accept (PQNoise session link, responder)
  link --> handshake: frame 1, fingerprint in the whitelist
  link --> drop: fingerprint not in the whitelist, before any key work (pq_unknown_peer)
  handshake --> gate: pqKK done and the client's first sealed message opened, client proven, FP handed up
  handshake --> drop: handshake refused / handshake timeout / more than 16 connections
  gate --> first_frame: FP whitelisted and not quarantined
  gate --> drop: whitelist miss / quarantined (log)
  first_frame --> active: hello → token_issue
  first_frame --> active: token_present valid
  first_frame --> drop: invalid token / other frame / first-frame timeout (suspicion++)
  active --> active: call/cast admitted → worker (≤ max_inflight)
  active --> draining: goaway (age / count / idle / shutdown)
  active --> drop: forbidden / denied / protocol (suspicion++)
  draining --> closing: inflight == 0 or drain timeout
  closing --> [*]
  drop --> [*]
```

*Diagram corrected 2026-12-22 (D60).* The first state was `tls` (TLS 1.3, ALPN `trust/1`, client certificate). It is now the
PQNoise session link in two steps. The client's fingerprint arrives in the clear with pqKK message 1 and is looked up before any
key work. The server's connection actor is told of the connection only when the client's first sealed message has opened, because
only then is the client proven (specification sections 8.2.3, 8.3.1 and 8.3.4). A session is offered in `hello` or `token_present`
and accepted with `ok` (specification section 8.2.4).

With the B2 limits all set to 1, `active` admits exactly one request and then closes. That is B1 behaviour, as
requirement R-6 of the multiplexing design specifies.

### 3.7 Suspicion and quarantine

- Every fingerprint has a counter, seeded at 0 from the whitelist at boot. An unknown fingerprint is never trusted.
- **Increments:** protocol violations, forbidden or denied MFAs, invalid tokens, user code errors, timeouts (a soft
  increment), and B2 GOAWAYs sent with reason `deny` or `protocol`.
- **Decrements:** each successful permitted request (floor 0).
- **Quarantine:** when the counter exceeds `suspicion_limit`, the fingerprint is quarantined, its token is revoked, and
  all its connections are refused.
- Recovery is **only** by an operator reset (D10), through a local-only administration function that the forbidden
  guard always blocks for remote peers.
- Every change emits an audit event (§3.11).

### 3.8 Limits and timeouts

**Amended 2026-11-06 (user ruling R1, D39): "The frame and argument caps are to be the same as BEAM."** The two size rows below (`frame_size_max`, `args_len_max`) no longer follow SEMP's README or the multiplexing design: their default and ceiling are BEAM's own limit, 4294967295 bytes (bees-config-file.md section 5.4 has the verified figures), and the 1 MiB, 64 KiB, 8 MiB and 4 MiB values are not BEES's. BEES's current limits (4 KiB frame and the typed codec's) are below BEAM's, a known gap closed in N1. For the other rows, where the SEMP README and the multiplexing design disagree, BEES uses the multiplexing design's values, which are
newer and more conservative. All values are validated at boot. **The full list of options, with names, types, defaults, bounds and SEMP sources, is [bees-config-file.md](bees-config-file.md) section 5; this table is its summary.**

| Setting | Default | Bounds |
| --- | --- | --- |
| DNS resolve | 2 s per name server, 5 s total | — |
| TCP connect | 3 s per address, 250 ms stagger | — |
| TLS handshake | 5 s | 1–30 s |
| First frame after TLS | 2 s | 0.1–10 s |
| `call_timeout_ms` | 5000 | 1–600,000 |
| `frame_size_max` | 4294967295 B (BEAM's packet limit; R1) | 512 B–4294967295 B |
| `args_len_max` | equal to `frame_size_max` (R1) | 0–`frame_size_max` |
| Term nesting depth | 32 | 1–128 (new: a `bees_ingress` limit) |
| Token size, TTL | 48 B, 300 s | 32–64 B, 10–3600 s |
| Session: `max_inflight`, `max_age_ms`, `idle_ms`, `max_calls`, `drain_ms` | 8, 60,000, 5,000, 100, 1,000 | As in the multiplexing design doc; `idle_ms ≤ max_age_ms`; effective drain = `min(drain_ms, idle_ms)` |

### 3.9 Client flow and API

`trpc:call(HostOrIP, Port, {M,F,A}, Args[, Opts])` and `trpc:cast(...)` keep the BEAM_SEMP signatures and return
values:

- `{ok, Value}`, or `{ok, cast}` for a cast;
- `{error, dns_error | connect_failed | closed | timeout | protocol_error | server_not_pinned}`.

Because the server never explains a refusal, `closed` covers every refusal. `server_not_pinned` is new.

1. Resolve the host to A/AAAA records. (As built: the host must be an IPv4 literal; name resolution for TRUST calls is not built, `dns_error`.)
2. Connect to each address in turn, with the stagger.
3. Check that the address is pinned (`server_not_pinned` if not), then the PQNoise pqKK handshake to the pinned public key: the client sends its fingerprint and message 1, and reads message 2. Only the holder of the pinned key can complete it. (Corrected 2026-12-22, D60; until then a TLS 1.3 handshake.)
4. Send `token_present` with a cached token for that fingerprint, or `hello`; cache the `token_issue` reply.
5. Send `call` or `cast`. For a call, wait for `result` until the timeout.
6. Under B2, reuse the session until a `goaway` arrives.
   - `limit_reached` or `shutdown`: open a new session.
   - `deny` or `protocol`: stop, and do not retry until the cause is fixed.
   - Reconnect with exponential backoff and jitter (base 100–500 ms, cap 5 s).

### 3.10 Windowed multiplexing (B2)

The multiplexing design document maps onto BEES components as follows:

| Design element | BEES realization |
| --- | --- |
| `trust_listener_sup` acceptor pool | Accept on the listener port in `bees_io`; acceptor count from configuration |
| `trust_conn_sup` (DynamicSupervisor) | Silica `Supervisor`, `:one_for_one`, with dynamic children through `call_supervisor` `:add_child` |
| `trust_conn_fsm` (gen_statem) | Silica's state-machine trait (S-17), §3.6 |
| `trust_conn_worker_sup`, temporary `trust_rpc_worker` | A per-connection Silica `Supervisor` with `restart: :temporary` children, one per request |
| Worker `'DOWN'` → `inflight--` | No monitors (D20). A worker casts its completion to the connection FSM, and a worker that crashed shows up in the per-connection supervisor's `count_children`. |
| Pause reads when `inflight == max_inflight` | Leave the `bees_io` port un-armed (`{active, once}` not re-armed): Option A, no user-space queue |
| `state_timeout` for idle; `send_after` for maximum age | State-machine timeouts; Silica `send_after` |
| Cancel by close (`kill_workers`) | Client close → terminate the per-connection supervisor with reason `client_cancel`; no suspicion increment |
| `logger` and `telemetry` events | `bees_log` and `bees_telemetry`, BEES's own (D24); event names unchanged |

The design doc's acceptance criteria 1–10 become the B2 trial suite.

### 3.11 Observability and audit

- Every state change named in the SEMP README and the multiplexing design is logged:
  - `whitelist_reject`, `quarantined`, `token_reject`, `protocol_error`, `permission_denied`, `forbidden_mfa`,
    `user_code_error`;
  - timeouts, tagged by stage;
  - `alpn_mismatch`, `tls_verify_failed`, `goaway`, `session.start`, `session.end`.
- Log lines carry the peer fingerprint (hex, truncated in normal logs and full in audit logs), the connection ID, and
  `m`/`f`/`a`.
- Logs **never** contain arguments or tokens.
- The telemetry events and metrics are the ones the multiplexing design doc lists.

### 3.12 Reference implementation behaviour that BEES does not reproduce

The Erlang code in `BEAM_SEMP` is a starting point. The following parts of it contradict its own documentation or
are defects. BEES implements what the documentation intends.

1. **An error frame is sent on a failed call.** `trust_conn:handle_mfa` calls `send_error_frame` on a user-code
   exception, which contradicts "no error details returned." BEES sends nothing.
2. **The client's token fast path never works.** `trpc:cache_token` inserts `{FP, Token}` but `trpc:token_for`
   matches `[{Token}]`. BEES caches tokens per server fingerprint, with an expiry.
3. **Token issue depends on a timeout.** The server waits `first_frame_timeout_ms` (2 s) of silence before issuing a
   token, so every first connection is 2 s slow. BEES adds an explicit `hello` frame.
4. **The client does not verify the server's identity beyond the CA.** BEES adds client-side pins (§3.3).
5. **Configuration defaults are inconsistent.**
   - Token TTL: 1200 s in `semp.hrl`, 120 s in `trust_token`, and 300 s in the README example.
   - Frame limit: 8 MiB in the README, 1 MiB in the multiplexing doc. **Ruled 2026-11-06 (R1): BEES uses BEAM's, 4294967295 bytes.**
   - `suspicion_limit` is read from the `semp` application; everything else is read from `trust`.

   BEES uses the values in §3.8 and reads everything from the `trust` application.
6. **Recovery from quarantine is contradictory.** The README says both "self-healing" and "out-of-system reset."
   D10 settles it: an operator reset only.
7. **The whitelist key is described two ways** (TBSCertificate versus full DER). D11 settles it: the full DER.
8. **Standard distribution is disabled by tracing.** `semp_kill_it_all` stops standard distribution by tracing `rpc`
   and `erpc` and killing the callers. BEES never starts BEAM mode unless it is configured (§2).
9. **More disagreements about options and frames (2026-11-06; the option ones are settled in [bees-config-file.md](bees-config-file.md) section 8).** `port` (README 6464, `semp.hrl` 6469, required by the listener code); the token-TTL key (`token_ttl_ms` in the README, `token_ttl_sec` in the code); `whitelist_autoload` (code default false, read from `semp`; `app.src` true) and the fact that it scans the whitelist *file* path as a directory; the permission-spec form (README: a map; code: a list); a missing whitelist file (code: silently standalone); connect stagger (README: 250 ms; code: none); `req_id` (12 random bytes in README and code, at most 16 bytes above, a small integer in the multiplexing doc); `result` (no `req_id` in the README and code, correlated by `req_id` in the multiplexing doc); `opts` (`timeout` in the client code, `deadline_ms` in the multiplexing doc); the application name for options (`trust`, `semp`, `beam_semp`, `beam_trust`); `ver` is absent from `token_present` and `token_issue`. BEES follows the documentation where it intends something and says so in each row.

### 3.13 Clients

*Corrected 2026-11-06 (D36).* TRUST's frames are SEMP's (a 4-byte length and one ETF map), so BEES's TRUST is wire-shaped like the Erlang reference, but BEES adds frames and fields (§3.12: `hello`, `ver` in token frames, `req_id` in `result`, `goaway`), so **interoperating with the Erlang reference is not promised**, and TRUST cannot talk to a regular BEAM node at all. A language-neutral `trust/1` specification, covering the frames, the ETF subset and the link (the TLS profile in §3.2 when this was written; the PQNoise link since D60), is a B1 deliverable (N3 and N4). Any client, in any language, can then be built from it.

---

## 4. Standard BEAM distribution

### 4.1 Purpose and stance

This mode lets compiled BEAM-language programs on BEES join Erlang/OTP clusters, and reproduces the BEAM's security
posture when an operator deliberately wants it. It is a **downgrade**, as parallel-tracks.md describes under
"Opting down to BEAM-equivalent security": off by default, explicit, scoped, and loudly logged.

### 4.2 Compatibility levels

| Level | Capability | Milestone |
| --- | --- | --- |
| **L1 Messaging** | EPMD registration and lookup; the handshake with the cookie digest; ticks; sending to remote pids and to `{Name, Node}`, in both directions; `gen_server` and `gen_statem` calls and casts in both directions over the OTP `gen` protocol (§4.7); both transports, `tcp` and `tls` (§4.5, D25) | **N2 builds the first part** (digest, EPMD, `REG_SEND` and SEND to a pid, ticks, live test against `erl -sname`); the rest B3 |
| **L2 Lifecycle** | LINK, UNLINK_ID and its acknowledgement, EXIT and EXIT2. `noconnection` is delivered to every link that crosses a lost connection. **A lost node is discovered by sending to it** (D28): there is no `nodedown` notification and no `monitor_node`; a send to a pid or name on a node that cannot be reached, after the reconnection attempt OTP would also make, fails the sender with `noconnection`, or returns it from the result-returning variant (D2). Monitor requests from OTP peers (`MONITOR_P`, `DEMONITOR_P`) are dropped silently, and `MONITOR_P_EXIT` is never sent (D21). A `gen_server:call` from an Erlang node still gets its reply, but if the BEES process dies mid-call, the caller waits for its timeout. Compiled code has no monitors (D20). | B3, I1 |
| **L3 Remote execution** | SPAWN_REQUEST and SPAWN_REPLY, so BEES's own `erpc` and `rpc` work in both directions, subject to the `spawn` option | B4 (after 1.0) |
| **L4 Cluster services** | BEES's own `net_kernel`, `global` and `pg`, in Silica (D24), interoperating with their OTP counterparts | B4 (after 1.0) |

Exit signals crossing a node boundary follow D18.
- An `EXIT2` arriving from an Erlang node becomes an exit request to the target's supervisor, exactly as a local
  `exit/2` does. A remote link that fires is handled the same way on the receiving node.
- Compiled code on BEES sees Silica's own failure shapes and atom reasons. BEES translates reasons to and from Erlang
  terms on the wire, so OTP peers still receive well-formed `EXIT` and `DOWN` control messages.

### 4.3 Protocol components

- **EPMD client:** ALIVE2 registration and PORT_PLEASE2 lookup. An optional BEES EPMD server is provided for hosts
  with no Erlang installed.
- **Handshake:** the OTP 23+ (version 6) handshake.
  - **Peer names are an allowlist fixed at build time** (D16). The peer's node name arrives as text in its first
    handshake message. If the program's atom lookup does not hold that name as an atom, BEES answers with the
    `not_allowed` status and closes the connection. Adding a peer means rebuilding the program. The BEES node's own
    name must also be in the code.
  - **BEAM mode uses Erlang's own cookie authentication (D36), because stock nodes require it; TRUST's mutual TLS is not used here.** The challenge is random bytes from the native edge (system libraries only). The digest is MD5 over the cookie followed by the decimal challenge. Milestone N2 builds it; today's node layer (M3 to M5) has none. The random bytes and digests are foreign-call results and follow the conversion rule (§1.2): produced and checked inside the `sequence` of a `sequence ... produces pure` block where the checker allows it, otherwise held in the edge, which returns only accept or reject (N0.1 decides).
  - The cookie is read from `cookie_file`. It is never read implicitly from `~/.erlang.cookie`, and it is never
    logged.
  - Capability flags: advertise exactly what BEES implements, plus the flags the targeted OTP releases make mandatory
    (for example: extended pids and references, UTF-8 atoms, maps, big creation, handshake-23, and from OTP 26
    `DFLAG_V4_NC` and `DFLAG_UNLINK_ID`). The exact set is verified per release in the interop matrix.
- **Framing:** 4-byte length packets; a zero-length packet is a tick. Control messages use pass-through encoding (no
  atom-cache distribution header), unless a release in the matrix requires the atom cache.
- **ETF:** decoded through `bees_ingress` into ordinary `bees_term` values, so received messages are indistinguishable
  from local ones:

  | ETF value | `bees_term` |
  | --- | --- |
  | Integers | Small integers; big integers once Silica has them (S-11), and until then any value outside `int64` closes the connection with an audit entry |
  | `NEW_FLOAT_EXT` | `float64`, decoded in Silica through lookups and exact float arithmetic, with no bit-cast (roadmap §4.5) |
  | Atoms | The Silica atom that the atom lookup holds for that spelling; a spelling the lookup does not hold is rejected (§1.2) |
  | Binaries, bitstrings | Binaries and bitstrings |
  | Tuples, lists, maps | The corresponding terms |
  | Pids | The node plus the pid's 64-bit identity (D22). Pids from Erlang nodes keep their own id, serial and creation. A BEES identity is a fixed 64-bit value (D22), so it goes on the wire directly: the high 32 bits as `NEW_PID_EXT`'s id and the low 32 bits as its serial. |
  | References, ports | Remote references and ports, carrying their node |
  | Export funs (`fun M:F/A`) | Fun terms that run through the module table |
  | Local funs | Opaque terms; calling one raises `badfun` (gap ledger §5) |

- **Node connections:** one connection process per peer node. It learns of local deaths from the exit hub (D23). It owns the transport through `bees_io`, the tick timer,
  and the set of links that cross that connection, so that losing the connection fires all of them.

### 4.4 Delivery

Compiled BEAM code is dynamically typed, so a remote message is delivered exactly as a local one: to the destination
pid, or to the process registered under the destination name. Sends to unknown or dead destinations are dropped
silently, as on the BEAM. Native Silica actors that are not compiled BEAM code do not accept `bees_term` messages,
so they cannot be reached from BEAM mode unless an application wraps them in a compiled process.

### 4.5 Scoped downgrade options

| Option | Values | Default when BEAM mode is enabled |
| --- | --- | --- |
| `transport` | `tcp` (cleartext, full BEAM parity) or `tls` (compatible with `inet_tls_dist`) | `tls` |
| `spawn` | `none`, `allowlist` (only MFAs in `spawn_allowlist`), or `any` (BEAM parity) | `none` |
| `auth` | `cookie` (Erlang's, N2); `none` exists only as a test setting for the M3 to M5 wire, loopback only, banner printed ([bees-config-file.md](bees-config-file.md) 5.2) | `cookie` |

BEAM-mode TLS uses a **compatibility profile** (TLS 1.3, X25519, ECDSA or RSA certificates) so that stock OTP
`inet_tls_dist` can connect. It is weaker than the TRUST profile in §3.2, and is documented as part of the downgrade.
Because it is the default transport, it ships in 1.0 with B3 (D25); the native edge's TLS interface offers both
profiles, and spike S12 checks this one against stock `inet_tls_dist`.

### 4.6 Interoperability test matrix

The BEES trial tree covers every combination of:

- the OTP release named in D14 (more releases may be added, but 1.0 promises only that one);
- levels L1 and L2 (L3 and L4 join after 1.0);
- `tcp` and `tls`;
- both connection directions: BEES dials Erlang, and Erlang dials BEES.

It also includes partition trials: kill the peer node, then check that every link crossing the lost connection gets
`noconnection` on each side, that the OTP side sees `nodedown`, and that the next send from BEES to the lost node
reports `noconnection` (D28).
The README's compatibility statement is generated from this matrix, which gives the README the tested guarantee it
requires.

### 4.7 Calls and casts to and from OTP behaviours

BEES speaks OTP's `gen` protocol on the wire, so a `gen_server` or `gen_statem` on either side is called the
standard way. This is **`bees_gen`**, part of `bees_dist`, and it is BEES's own Silica (roadmap D24): no compiler
and no converted OTP code takes part. Which of a language's constructs use it is each compiler's choice; the
protocol itself is BEES's.

The protocol, as the OTP release in D14 defines it:

- a call is the message `{'$gen_call', {From, Tag}, Request}`, answered by the message `{Tag, Reply}` to `From`,
  where `Tag` is a reference or, from OTP 24, `[alias | Ref]`;
- a cast is the message `{'$gen_cast', Msg}`;
- `gen_statem` uses the same two shapes.

Built 2026-11-24 (B3, branch `bees_gen`; trial `n2_gen` against a stock node). Two rulings of that day (roadmap D49) shape it:
outbound calls are cast and cast back, and a `gen_server` with both halves is one name.

Declared in the manifest. As every name BEES serves or reaches, a gen_server is declared with its types in the `.wire` manifest:

| Line | Meaning |
| --- | --- |
| `local <name> call <request> -> <reply> [cast <type>]` | A gen_server on this node. Its call half is registered as `<name>_call` (call-only); its cast half, when there is one, as `<name>` (cast-only). |
| `local <name> cast <type>` | A plain process (unchanged). It also takes a `$gen_cast` of its type. |
| `remote <name> @ <peer> gen call <request> -> <reply> reply <local> inflight <n> [cast <type>]` | A gen_server on the peer. Calls go to `<name>_call` here; answers come to `<local>`. |
| `remote <name> @ <peer> gen cast <type>` | A gen_server on the peer that is only cast to. |
| `remote <name> @ <peer> cast <type>` | A plain process on the peer (unchanged: `!`, no `$gen_cast` wrapper). |

The derived names (`<name>_call`, and `<name>_reply` for the reply's codec) and the reply name are atoms of the manifest, so every
atom is still fixed at compile time.

Outbound: compiled code calls a behaviour on an OTP node. Cast and cast back (ruled 2026-11-24). The first design had the caller
make a Silica `call` to a per-call worker that waits for `{Tag, Reply}`. Silica cannot do that: a callee answers only by returning
`(:reply, ...)` from the dispatch of the call, and nothing lets it answer from a later dispatch, so no actor can hold a Silica call
open while it waits for a frame. So:

- The caller casts `(:call, Tag, TimeoutMs, Request)` to `<name>_call`. Tag is the caller's own int64.
- `<name>_call` is a forwarder. It passes every message to the name's pending table, an actor of the link that is not
  registered. The table holds up to `inflight` waiting calls as scalars (call number and Tag per slot; an actor that lives as long
  as a link holds no heap value, SD-35).
- The table writes `{'$gen_call', {Pid, Ref}, Request}` as a `REG_SEND` to `<name>` on the peer. Pid is this node's pid number of
  that remote name; Ref is a reference of this node whose ids hold the call's number and the name's number. It arms a timer of
  TimeoutMs.
- The OTP gen_server answers `Pid ! {Ref, Reply}`. That `SEND` reaches the table, which matches Ref to its slot and casts
  `(:reply, Tag, Reply)` to the reply name.
- A call fails with `(:failed, Tag, Reason)` to the reply name: `timeout` when its timer fires first; `max_inflight` when every
  slot is in use; `too_large` when the request does not fit a frame; `noconnection` for every waiting call when the link is lost
  (the reaper ends the forwarder and tells the table, which answers and ends). A reply that comes after its call stopped waiting
  is dropped and audited.
- `gen_server:call` is lowered by a compiler as a send followed by a receive, as it lowers every receive: the dispatch ends, and
  the answer is a new message. Failing the caller on `timeout` or `noconnection` (D2) is that lowering's job.
- `<name>` itself, with `cast <type>`, is a proxy that writes `{'$gen_cast', Msg}`.

Inbound: an OTP node calls a behaviour on BEES. One name, two halves (ruled 2026-11-24; this fixes contract item 5).

- A `gen_server` with calls and casts is two Silica actors (D5). The name, and a pid handed out for it, denotes the cast half,
  registered as `<name>`; the call half is registered as `<name>_call`. A call-only gen_server has only `<name>_call`.
- Delivery recognises the two shapes before the declared type is checked.
- A `$gen_cast` for a name with a cast half is delivered as its Msg, checked against the cast type, exactly as a plain message is.
- A `$gen_call` for a name with a call half is performed by a per-request worker. The worker decodes Request with the request
  type, makes a Silica `call` of it to `<name>_call`, and sends `{Tag, Reply}` to From with `SEND` over the same link. Tag's bytes
  are sent back unchanged, so a plain reference and OTP's `[alias | Ref]` both work. If the call half has ended, the worker's
  `call` ends it and nothing is answered; the OTP caller then waits out its own timeout, because monitor requests are dropped
  (D21).
- A `$gen_call` is dropped and audited when the name has no call half (a plain process: OTP's caller times out, as it would
  against a process that never answers), when its request does not decode, and when its From is not a pid of the peer.
- A plain message or a `$gen_cast` for a call-only name is dropped by the type check (it has no cast type).

What is not built yet: `gen_statem`'s calls use the same two shapes and need nothing new on the wire, but no trial has driven
one; a BEES-side `rpc:call` (a call to OTP's `rex`, whose request holds a group leader pid that the manifest's types cannot
express); and the `alias` form for BEES's own outbound calls (a plain reference is used, which every OTP gen_server answers).

`sys` system messages and `gen_event` notifications are not part of this layer; they are delivered as ordinary
messages.

---

## 5. TEMPUS (post-1.0)

> **Superseded 2026-12-22.** TEMPUS is built in most parts, as `tempus/2`, and is not post-1.0. It does not reuse a TLS transport:
> it runs over the PQNoise session link in its pqIK form. A node's identity is an ML-KEM-1024 key pair in PQC_encrypt's key store,
> not Ed25519. A producer token is signed with ML-DSA-87. There is no proof of possession beside the handshake, and a bridge has no
> certificate: it has one TRUST identity and one TEMPUS identity in one key store. The text below is the plan of the time. Current
> source: [contract/bees-specification.md](../contract/bees-specification.md) sections 6 and 8.4, [tempus-design.md](tempus-design.md)
> (its head note) and [semp-pqnoise.md](semp-pqnoise.md) section 14.12.

TEMPUS is SEMP's layer for ephemeral peers. Its design is in the `BEAM_SEMP` README. **TRUST is built first, and
TEMPUS is added afterwards as a layer on top of it** (D12). TEMPUS reuses TRUST's TLS transport, framing, term
encoding and `bees_ingress` path, and adds membership and admission for peers that come and go.

One design point to settle when TEMPUS work starts: ephemeral peers can't be listed in TRUST's certificate whitelist
in advance. So for TEMPUS traffic, admission through producer tokens and proof of possession has to stand in for
the whitelist lookup, while TRUST's other rules stay in force.

When work begins, BEES maps TEMPUS as follows:

- **Three isolated Cyclon stores** (`tempus_edge`, `tempus_bridge`, `tempus_sentinel`). Each is a process on Silica's
  gen_server trait, holding its view in a term map keyed by peer ID, with a shuffle tick from Silica `send_after`. Stores
  never exchange entries.
- **Ed25519 per-install identity, verification of producer-signed tokens, proof of possession.** Ed25519 runs in the
  native edge, and tokens are parsed through `bees_ingress`. Key rotation is strict and non-overlapping, pinned by
  `kid`.
- **Platform attestation** (App Attest, Play Integrity) belongs to the issuer backend. BEES nodes only verify the
  resulting tokens.
- **Bridges to TRUST.** A `tempus_bridge` peer is also a TRUST node with a whitelisted certificate. Bridging is
  application logic, as the SEMP design says.
- **Calls between tempus nodes** (owner's ruling of 2026-11-30). A node of peer type `tempus_edge`, called a tempus
  node in the documents, may `call` and `cast` an MFA another tempus node's application exported, with TRUST's frames
  and under the rules a tempus node calling a bridge already has: the receiver's permission spec per peer type (`none`
  by default), the forbidden guard, a score and rate and in-flight bounds per peer, a call timeout, no error body. A
  bridge stays the only way into TRUST; bridges and TRUST nodes still do not call into tempus nodes. The design, with
  what is built and what is open, is [tempus-design.md](tempus-design.md) (section 7, 17.8, OQ-26, NQ-24 to NQ-29).
