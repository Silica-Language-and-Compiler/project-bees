# BEES Roadmap — Proof of Concept to Complete Library

This document is the master plan for Project BEES, from proof of concept to a complete library. It also records, for
each gap between what Silica provides and what compiled BEAM-language code needs, who closes that gap.

It builds on [parallel-tracks.md](parallel-tracks.md), which remains authoritative on **how the work is organized**.
Companion documents:

- [gap-ledger.md](gap-ledger.md) — how each BEAM construct maps onto Silica, what Silica provides today, and who owns
  each gap.
- [inter-nodal-modes.md](inter-nodal-modes.md) — the two distribution modes, **two separate implementations** (D36):
  **SEMP/TRUST** (the default) and **BEAM mode** (standard BEAM distribution with Erlang's cookie authentication: an
  explicit downgrade, and the mode for OTP interop).
- [bees-config-file.md](bees-config-file.md) — `bees.config`, the BEES configuration file (designed in D37; built, and read at build time, see its status): the choice of
  mode and every BEAM-mode and TRUST option.
- [dependency-graph.md](dependency-graph.md) — this plan as a graph of start and close dependencies, with the
  waves of work that may run concurrently. Generated from `gen-dependency-graph.py`; the roadmap stays
  authoritative.

All statements about Silica below were checked against the Silica repository at Apple Silicon **fixed point 1**
(commit `8aff9cdc5`, 2026-09-13; 33,824 trials green). Where the Silica specification and the implementation
disagree, this plan follows the implementation and the trials, and names the spec section it is waiting on.

**Re-verified 2026-11-04** on Apple Silicon `silica-999939` (Silica chunk 4 and chunk 15 phase 2) for everything the spike
re-run touched: memory, actor limits, supervision, exit reports, failure results and the defects in
[silica-defects.md](silica-defects.md). Results are in [spikes/rerun-2026-11-04.md](spikes/rerun-2026-11-04.md). Other
statements still reflect fixed point 1, and only macOS has been re-verified.


**Updated 2026-11-06:** the newest compiler binary is `silica-999935` (pinned in `tools/silica.generation`). It has the language's `encode`/`decode((:etf), ...)`, `wireframe` and the hosted `(:tcp)` carrier, so SD-32 is resolved. **BEES's own trial tree has not been re-run on it** (N0.0 does that); every statement below about the receive stub, or about trials, describes 999936 and BEES's M0 to M5 code.

**Re-checked 2026-11-05** on `silica-999936` (chunk 15 phases 0 to 8): all 65 trials green after the required `state_policy` argument and the buffer-with-region rule (E2323); three new Silica defects, SD-27 to SD-29, in [silica-defects.md](silica-defects.md); details in [spikes/rerun-2026-11-05.md](spikes/rerun-2026-11-05.md). Two earlier measurements need that note beside them: the 100,000-dispatch region-replacement figure below (S6) now takes quadratic time (SD-27), and a large generated module table no longer compiles in one process (SD-29). Silica's transport design (branch `binary-transport-support`) is the subject of D35.

**M1b done 2026-11-05:** the typed codec writes ETF, byte-checked against `erl` (OTP 28); 81 trials green. See [spikes/M1b-etf-codec.md](spikes/M1b-etf-codec.md); open items are listed in its sections 7 to 9 and in mvp.md section 5.

**MVP milestones M0 to M5 done 2026-11-06** ([mvp.md](mvp.md) section 5): two plain Silica programs in two operating-system processes exchange typed messages over the Erlang distribution protocol (handshake version 6 without the digest, 4-byte framing, net ticks, `REG_SEND`) on `127.0.0.1`, with a demo, hostile-frame trials and measured rate and memory (`make integrate` 106 passed at the end of M4; `make kit` green). The wire is written down as a profile in [../contract/wire-v1.md](../contract/wire-v1.md) (what is oracle-checked, tested, read from code, or only argued is labelled), and the compiler guide has the node layer in its section B1a. What the MVP **is not**: it has no authentication and no encryption (test-only, banner printed), the receive step is a stub (SD-32: `decode`/`recreate` were not in `silica-999936`, on which M3 to M5 were built; **resolved on `silica-999935`, 2026-11-06**, where the language has `encode`/`decode((:etf), ...)`, `wireframe` and a hosted `(:tcp)` carrier, and BEES's code is ported in N0.0), no stock Erlang node was ever connected, there is one live link per node and no reconnect. Where each remaining piece goes:

| Remaining after the MVP | Why it waits, and where it goes |
| --- | --- |
| **TRUST** (B1, B2): logic over plaintext loopback **N3**, then over TLS 1.3 **N4**, then multiplexing **N5** | TRUST is **its own implementation**, not a wrapper around the MVP's distribution stream (D36; the earlier "the MVP stream is the one TRUST will wrap" is withdrawn). The logic (whitelist, guard, tokens, suspicion, state machine, ETF map frames, `trpc`) needs no TLS and is N3; TLS needs a TLS engine (spike S12; not built or downloaded, **needs the user's explicit approval**, N4.0) and secure random bytes through the foreign-function boundary, both tainted until the conversion rule below is shown to work. **Status 2026-11-23:** the TLS engine (OpenSSL, D40) is built and approved, and N3, N4 and N5 are built; see the N0 to N5 paragraph below. |
| **The receive step as the language's** (S-5) | **No longer blocked (2026-11-06):** `silica-999935` (now pinned) has `decode((:etf), frame) -> (:ok, T) | (:rejected, atom)` and `encode`, which replaced `recreate` (SD-32 resolved). BEES's code still runs the stub `bees_ingress@recreate`; **N0.0 ports it** to the language's `decode` and `wireframe` inside the receive actor's `sequence ... produces pure`, and re-runs the M3 and M4 trials. **Still unproven, untested by BEES:** that `decode` on bytes from a carrier passes the taint checker end to end (**N0.1**, recorded in [silica-defects.md](silica-defects.md)). **Checked 2026-11-10:** it does, in BEES's receive path, with SD-25's caveat. **Code ported 2026-11-09, built and run 2026-11-10 on silica-999926 (see [silica-transport-alignment.md](silica-transport-alignment.md) and the 2026-11-09 and 2026-11-10 sections of [silica-defects.md](silica-defects.md)):** `bees_ingress@recreate` is gone; the deliverer decodes with the language's `decode` (generated `bees_msgs`) inside `produces pure`, the connection actor validates with it first, and `wireframe` does the 4-byte framing. N0.1 (the taint result with carrier bytes) is still to run. |
| **BEES's own carrier and typed codec** (D35) | now **replaceable by the language's** hosted `(:tcp)` carrier and `encode`/`decode`; replaced in N0.0 (codec, framing) and N1 (carrier). BEES keeps the handshake and distribution layer, the cookie digest, EPMD, node bookkeeping, TRUST logic, the configuration file, the foreign pid form and the 2-byte handshake framing (`wireframe` has no 2-byte form). The 232-vector oracle stays as the test of the language's encoder. **Code ported 2026-11-09, built and run 2026-11-10 on silica-999926 (see [silica-transport-alignment.md](silica-transport-alignment.md) and the 2026-11-09 and 2026-11-10 sections of [silica-defects.md](silica-defects.md)):** both replaced in the code: `carrier_new()` spawns the stdlib's `dangerous_tcp_carrier`, `dangerous_bees_net` speaks the 6.2 contract (tagged tuples, string segments, the 2026-11-09 listener form `(:accepted, conn, info)`), the M2 C edge and `dangerous_bees_tcp` are deleted, `bees_wire` is kept only for the `m1_wire_*` trials and the oracle. |
| **Reconnect and backoff** | a lost link ends the proxies for good. A later step on the connection actor, with a supervised restart of the proxies (compiler guide N2.4). |
| **More than one link per node** | **Built in BEAM mode 2026-11-16 (N2b) and in the M3 auth-none node 2026-11-17 (N2c)**, [spikes/N2b-multi-link.md](spikes/N2b-multi-link.md), trials n2_multilink and m3_multilink (hub) and n2_mesh and m3_mesh (non-hub triangle, mixed listen/dial roles, with a redial scenario). One link per `peer` line: per-link writer, connection actor, carrier and proxy reaper; one listener for all listen peers. **Reconnect (user ruling 2026-11-17, N2c):** a peer that connects again replaces its old link (the old link's proxies end first, then the new link's start: no registered-name clash); a dial-role peer whose link goes down is dialed again (`beam.redial`, `redial_initial_ms`, `redial_max_ms`: **no defaults, stated explicitly, user ruling 2026-11-17**; one audit line per attempt); trials n2_reconnect and m3_reconnect. **Teardown (2026-11-17):** the actors of an ended link (writer, connection actor, assembler, reaper, EPMD lookup) now end in a fixed order that never fails a sender; a node connected to 1,000 times grows by about 1 MiB instead of 68 MiB (trials/n2_soak; the rest is Silica's carrier, SD-46, trials/n2_carrier_leak). |
| **Stock Erlang interoperation: BEAM mode** (B3, D36) | a stock node needs the cookie digest, which the MVP does not speak. **Decided (D36): BEAM mode uses Erlang's own cookie authentication; milestone N2** adds the digest (MD5 and a random challenge through the native edge, system libraries only), EPMD registration and lookup, SEND to a pid, ticks against OTP's tick time, links/unlink/monitor requests as far as feasible, and a **live test against `erl -sname`** (OTP 28 is installed). Nothing was attempted beyond the M3 fake-EPMD try that did not get a connection out of `erl -name`. **Status 2026-11-23:** built (N2, N2T): a live test against stock OTP 27 and 28 passes, over TCP and over TLS compatible with `inet_tls_dist`, and Mac to Linux. |
| **Pids, links, monitors, remote spawn, the distribution header, the atom cache** (B3, B4) | later control messages and terms on the same protocol; `REG_SEND` by registered name is the only control message built. N2 takes the first part of them (SEND to a pid; LINK, UNLINK_ID, EXIT, EXIT2 decoded and answered; monitor requests dropped, D21). |
| **The configuration file** (D37) | `bees.config`, designed in [bees-config-file.md](bees-config-file.md); **N0** builds the reader. Replaces the `sys.config` of D26. **Status 2026-11-23:** the reader is built and run at build time (`tools/bees_config.py`); the result is compiled in. Reading the file at boot is NOT built (D46 chose the `(:store)` carrier; the packer, reader and example `examples/store_node` exist, the boot read does not). |
| **Non-loopback transport, configured addresses and DNS, larger frames** | **N1**: adopts the language's `(:tcp)` carrier (if it takes configured addresses and names; checked first) and passes the frame limits to `wireframe` and `decode`; BEES's carrier is loopback-only and frames are capped at 4 KiB, **below BEAM's** (up to 4294967295 bytes): **ruled 2026-11-06 (D39): the caps are the same as BEAM's**, so N1 lifts the typed codec's limits (4 KiB, depth 16, 256 list elements, 1024-byte binaries) toward BEAM's and the defaults and ceilings are BEAM's, not TRUST's 8 MiB and 4 MiB. **Code ported 2026-11-09, built and run 2026-11-10 on silica-999926 (see [silica-transport-alignment.md](silica-transport-alignment.md) and the 2026-11-09 and 2026-11-10 sections of [silica-defects.md](silica-defects.md)):** the carrier part of N1 is in the code (the language's `(:tcp)` carrier, addresses `host:port` / `listen:port`); the manifest reader still refuses hosts other than 127.0.0.1 and the limits are generator constants (4096 / 16 / 1024) until `bees.config` exists, so the non-loopback, DNS and limit-lift criteria of N1 are still open. |
| **Conversion inside `sequence ... produces pure`** (user ruling 2026-11-06) | the required design for every encode and decode in both modes, and for the send and receive actors of a connection (mvp.md sections 3.3 and 4); it is how the language's own `transport_beam_demo` uses `encode` and `decode`, and a BEES probe round-trips inside such a block. **Checked 2026-11-10 on silica-999926:** the checker accepts `decode` of carrier bytes in BEES's receive path and `encode` toward the carrier (m3_dist, m4_demo), with SD-25's caveat. |
| **A supervised node layer** (A2, compiler guide N2.4) | `dangerous_bees_net` and the generated `bees_peers` spawn their actors plainly; the compiler must supervise them, and no supervised variant takes a supervisor and ids from a pool. |
| **Frames above 4 KiB, a faster carrier** | the carrier moves parts of 1 to 8 bytes (about 50 ms per 600-byte round trip, 19 per second measured once); `buf(uint8)` across the foreign-function boundary is the fix. **Code ported 2026-11-09, built and run 2026-11-10 on silica-999926 (see the 2026-11-10 section of [silica-defects.md](silica-defects.md)):** the part-at-a-time carrier is gone (segments are strings of up to 64 KiB per receive); re-measured: **311 round trips per second, 6.3 MiB peak per node** (one run). Frames above 4 KiB are still open. |
| **SD-35** (an actor whose state holds a heap value grows about 1 MiB per dispatch) | worked around with a per-frame assembler actor; a Silica fix would remove the extra hop. **Code ported 2026-11-09, built and run 2026-11-10:** the per-frame assembler stays, holds `wireframe`'s reassembly record for one frame and is the only unproven behaviour left; it now asks for each receive credit. **SD-39** (new): a `dangerous_actor_ref` replaced in state defeats the release proof the same way, so `tx` and `conn` keep one carrier for life (a listen actor starts them on the accepted connection). |
| **SD-36** (compile cost of wide records) | a message type should be grouped into records of two to four fields until the compiler changes; **SD-37 (2026-11-10) makes four the hard limit** for the language's `decode` on Apple Silicon. |
| **The typed codec** (D35) | see the row above; it goes in N0.0 and the oracle remains. **Code ported 2026-11-09, built and run 2026-11-10:** replaced on the node path by the generated `bees_msgs` over the language's calls. **SD-37:** the language's decoder takes at most four fields per record on Apple Silicon. |
| **A non-failing send to a remote name** | a service that answers a client whose node is gone dies on its `reply_to` cast (argued, not run); a Silica feature request or a compiler lowering. |

**The next stage, ruled 2026-11-06 (D36 to D38; written as a plan when ruled; status 2026-11-23 at the end of this paragraph):** the milestones **N0 to N5** of [mvp.md](mvp.md) section 5, in the order the user decided. **N0** two first tasks, **N0.0 port the M3 receive path to the language's `decode`/`wireframe` on the 999935 binary and re-run the M3 and M4 trials** and **N0.1 the narrowed taint trial with carrier bytes**, then `bees.config` and its reader (N0.2); **N1** adopt the language's carrier, a transport that is not loopback-only (configured addresses, DNS) and larger frame limits; **N2** BEAM mode with a live test against `erl -sname`; **N3** TRUST logic over plaintext loopback; **N4** the TLS engine decision (a user decision, in parallel with N2 and N3, needs explicit approval because of the no-downloads rule) and then TRUST over mutual TLS 1.3; **N5** windowed multiplexing. N0 and N1 are shared groundwork; N2 and N3 may run in parallel; the receive step is N0.0's port (SD-32 is resolved on 999935). Track B rows below carry the same pieces (B1 = N3 and N4, B2 = N5, B3 = N2 and later, B4 unchanged). **Status 2026-11-23:** built on the hosted targets (macOS Apple Silicon, and Linux where goldens exist; the Linux goldens of `c1_codec_term`, `c4_tempus_boot`, `n5_trust_mux` and `n5_trust_mux_tls` are missing, and the timeout-step goldens of `n3_trust`, `n4_trust_tls` and `n5_trust_mux` were edited by hand, so those are not Linux-verified). **N0** done, with `bees.config` read when the program is built and compiled in; reading it at boot is NOT built (Silica cannot yet read a file at boot; [bees-config-file.md](bees-config-file.md), 2026-11-10 update, D46). **N1** done as far as the language's carrier allows. **N2** done, with the live trials against stock OTP (`n2_live`, `n2t_live`: TLS compatible with `inet_tls_dist`, OTP 27 and 28) and Mac to Linux interchange (`x1_interchange_beam`). **N3**, **N4.1** (OpenSSL, mutual TLS 1.3, `n4_trust_tls`) and **N5** (`n5_trust_mux`, `n5_trust_mux_tls`, `n5_trust_mesh`) done. Not built: the Mbed TLS engine and the ESP32-S3 and NUCLEO native TLS and transport (`native/esp32s3` is a placeholder).
---

## 1. Purpose

**BEES is the shim that lets BEAM languages be compiled to Silica and its constructs.** It is not an attempt to
reproduce the BEAM's code API for Silica programmers.

**Possible, not easy** (D19). BEES does not duplicate every BEAM type or behaviour. Its purpose is to make it
*possible* to compile a BEAM language to Silica, not to make it easy.
- Where Silica can already express a behaviour, however awkwardly, reproducing it is the language compiler's job.
- BEES and Silica change only where something would otherwise be impossible.
- How faithful a compiled program is to its behaviour on the BEAM is each compiler's business, not a BEES guarantee.

The BEAM has two parts, and each is replaced differently:

- **The emulator** (the bytecode interpreter) is replaced by **compilation**. Each BEAM language gets its own
  language-to-Silica compiler (Erlang, Elixir, Gleam, LFE). **Those compilers are outside the scope of BEES.** They
  are separate projects, and all of them target one BEES **target contract**.
- **The runtime system (ERTS)** is replaced by **Silica constructs wherever they exist** and by the **BEES shim
  wherever they do not.**
  - Silica supplies:
    - processes (actors) and **per-core scheduling**: carrier threads, run queues, fairness and priority, switching
      only at yield points (Silica never preempts a dispatch);
    - **atoms and the atom table**;
    - supervision, gen_server-style behaviours and state machines;
    - links and registries;
    - crash containment.
  - The BEES shim supplies the BEAM-specific parts of ERTS:
    - **balancing and placement across cores** (D3);
    - the term model;
    - BIFs and ETS (timers are Silica's own: `send_after`, `cancel_timer` and the clocks; the compiler does the rest, D33);
    - ports;
    - distribution, including SEMP/TRUST.

```mermaid
graph LR
  subgraph "Outside BEES — one compiler per language"
    ERL[Erlang → Silica] 
    EX[Elixir → Silica]
    GL[Gleam → Silica]
    LFE[LFE → Silica]
  end
  CONTRACT[[BEES target contract]] -.specifies.-> ERL & EX & GL & LFE
  ERL & EX & GL & LFE --> GEN[generated Silica<br/>plain Silica actors<br/>+ calls into BEES]
  GEN --> SC[Silica compiler]
  SHIM[BEES shim<br/>Silica library] --> SC
  CFG[bees_config<br/>program-wide module table<br/>and atom lookup] --> SC
  EDGE[(BEES native edge<br/>C archive)] --> EXE[native executable]
  SC --> EXE
```

The **target contract** is the specification that lets independent compilers interoperate in one program. For
example, Elixir code calls Erlang's `lists` module, and both are compiled by different compilers. The contract fixes:

1. **Term representation.** The `bees_term` layout as Silica types. An atom is a Silica atom: compilers emit every
   atom as a Silica atom literal, so it is interned in Silica's atom table, and list it in the module's manifest for
   the atom lookup (§4.6). A binary is a `buf(uint8)` plus a bit length, never a Silica `string`. How a compiler reads
   and builds those bytes is its own choice (§4.5); the contract fixes only the representation.
   - A local pid is an `actor_ref`. Its identity, used for equality, ordering and printing, is the actor's
     **64-bit identity** (D22): the position of the spawner that numbered it, which in BEES is always its
     supervisor, and the child number that spawner gave it, printed as `<position.child_number>`.
   - A remote pid adds the node.
2. **Process model.** A BEAM process is a **plain Silica actor** whose messages are `bees_term` values. Code that does
   not fit Silica's once-per-message behaviour (a `receive` in the middle of a function, for example) is **reshaped by
   the compiler** (D1). The compiler keeps the paused computation in the actor's state and uses BEES's runtime
   helpers: the save queue for selective receive. `after` timeouts use Silica's own timers.
   - **Every actor has a supervisor** (D18), and the compiler guarantees it: it starts a **root supervisor** at
     program start and adds to it every spawned actor that is not placed under another supervisor. Each live child
     needs a distinct child id, and ids are atoms from a fixed table, so a compiler gives each supervisor a pool of
     generated ids, reuses an id when its `:temporary` child stops, and uses a tree of supervisors for more live
     processes. `bees_config` generates the pools (`bees_ids`) from the compilers' manifests. The **position map**, a
     table from supervisor position to supervisor, is a **run-time** table, not a generated one (revised 2026-11-04):
     Silica numbers positions at run time, in the order spawners first spawn (spec §15.1.4 status; trial
     `a03_position_map`), so there is nothing to generate at build time. A supervisor's position is read from any child
     it has (`actor_id(child) shr 32`); a pid carries its supervisor's position (D22), so the table never needs
     updating when an actor dies. The compiler keeps the table in its own generated code, because it writes the root
     supervisor and so knows which supervisor each actor was added to. BEES provides no table: a program has one
     compiler.
   - `exit(Pid, Reason)` becomes a request to Pid's supervisor, which shuts Pid down and reports it.
   - Every exit reaches BEES's **exit hub** (D23), one supervised actor per node, from two inputs: the BEES listener,
     registered as Silica's FailureReporter, and the supervisors' report sinks, which the compiler's startup sets.
   - Failure messages are Silica's own. For example, an exit carries Silica's atom `failure_reason`, not an Erlang
     term.
   - BEES provides neither `trap_exit` nor monitors (D20). How `link` is lowered is each compiler's choice.
3. **Calling convention.** How arguments are passed (including how more than 8 of them are packed), how results are
   returned, and how BIFs are named and called. Runtime failures are not returned at all: they fail the actor (D2), so
   there is no exception representation.
4. **Dynamic calls.** Each compiled module provides dispatch entries for `apply/3` and for its funs, together with a
   manifest. `bees_config` combines the manifests into a program-wide module table. BEES itself relies on that table
   (for TRUST, remote spawn, and `spawn/3`).
5. **OTP behaviours.** How `supervisor`, `gen_server` and `gen_statem` callback modules are expressed with Silica's
   `Supervisor` trait, gen_server-style behaviours and state-machine trait. Each compiler converts the behaviours its
   language uses; BEES holds no OTP source.
   - A Silica behaviour is either call-only or cast-only (spec §16.2.6.1). So a `gen_server` module that handles both
     calls and casts becomes **two Silica gen_server-style actors**, one call-only and one cast-only (D5).
   - The contract fixes only what code from another language, or from another node, can observe: which of the two
     actors a `gen_server` pid denotes (that actor must accept casts, S-31), and how a call and a cast reach the
     right half given that pid. BEES's own `bees_gen` uses the same rule when an OTP node calls a BEES `gen_server`. The rule, fixed 2026-11-24 (D49): the cast half is registered under the name and is what the name and its pid denote; the call half is registered as `<name>_call`
     over the wire ([inter-nodal-modes §4.7](inter-nodal-modes.md#47-calls-and-casts-to-and-from-otp-behaviours)).
   - Where the state lives, where `handle_info` messages go, and how a client's cast followed by a call stays in
     order are each compiler's choice.
6. **Memory and yielding.** Silica releases memory itself (§4.2), so compilers place no evacuation points. They place
   **yield points** and call the BEES API at each (§4.3). Yield points sit at receive boundaries and tail calls, where the
   reshaped code holds every live value explicitly.
   - Silica never interrupts a message dispatch (spec §15.1.2).
   - So at a yield point, a process whose dispatch budget is spent **ends its dispatch**, exactly as it would at a
     `receive`, and continues through `cast(self())`. The budget is a BEES helper that counts the work done in the
     current dispatch.
   - This works only for an actor that accepts casts. A call-only actor (the call half of a split `gen_server`, D5)
     cannot yield: its dispatch must fit its budget, and a compiler puts long work elsewhere. Spike S13 measures
     what a yield costs against mailbox depth.
   - Silica's per-core scheduler then runs the other actors on that core.
   - Dispatch boundaries are also where a `migrate_actor()` request takes effect (§4.10).
7. **Naming.** A reserved module-name prefix for each language, plus BEES's own `bees_` prefix. Each module
   ships an atom manifest (D30).
8. **Versioning.** The contract has its own version, and BEES reports which contract versions it supports.

No `.beam` file is loaded at run time and no bytecode is interpreted. Running Erlang/OTP systems are reached on the
wire, through standard BEAM distribution mode.

## 2. The ownership rule

BEES contains **only the portions of the BEAM that Silica lacks.** Every gap belongs to exactly one class:

| Class | Meaning | Owner | Examples |
| --- | --- | --- | --- |
| **U — Upstream** | Missing in Silica, but Silica is where it belongs. Either Silica's spec promises it and the runtime or compiler does not deliver it yet, or it belongs alongside what Silica already provides. A library cannot supply it. | The Silica repository. BEES tracks it as a prerequisite (Track S) and may contribute the work there. | **gen_server and state machines** (beside the `Supervisor` trait); links (a stub today); the **per-core scheduler** the spec describes (carrier threads running many actors, with fairness and priority, switching at yield points; today every actor is its own pthread); one program-wide atom table; Silica's own TCP/IP; byte buffers across the FFI boundary; bignums; region release. |
| **B — BEES shim** | BEAM-specific runtime semantics with no place in Silica. | BEES, permanently. | **Balancing and placement across cores** (D3); the `bees_term` model and Erlang term order; BIFs; ETS; the receive helpers; the process dictionary helpers; ETF; TRUST; BEAM distribution, including the OTP `gen` call protocol on the wire; `erpc`, `rpc`, `global`, `pg` and `net_kernel`; `gen_tcp`, `gen_udp`, `inet` and `file`; logging; `bees_config`. |
| **C — Compiler** | Supplied by how a language compiler translates code. | **Each language's compiler, outside BEES.** BEES specifies the obligation in the target contract. | Pattern matching; reshaping code around `receive`; rejecting `catch` at compile time and rewriting `try` around the result-returning BIF variants (D2); defunctionalized funs; per-module dispatch entries; bit syntax and integer bitwise operators, through lookups each compiler generates; converting the OTP behaviours and libraries its language uses to Silica constructs. |
| **E — Native edge** | Needs OS, board or cryptographic facilities Silica has no primitive for. Everything it returns reaches BEES only through re-creation (S-5). One audited C archive behind `dangerous_bees_*` wrappers, reached through Silica's Fifi and built for each target: against the OS on hosted targets, and against the board's own C libraries on the ESP32-S3 (S-24, D29). Every function has a named retirement trigger. | BEES, temporarily. | kqueue/epoll (until the S-22 wrappers carry the event loop), TLS 1.3 engine, SHA-512, MD5, CSPRNG, monotonic clock. |

Consequences:

- **A BEAM process is a plain Silica actor** (D1, decided). BEES does not wrap actors, ship a second actor runtime, or
  keep a process-object layer. A local pid *is* an `actor_ref`.
- **Silica schedules each core; BEES balances and places across cores** (D3, decided).
  - Silica's runtime owns per-core scheduling: carrier threads, run queues, fairness and priority (spec §15.1.2,
    Actor Pinning Policy, and §23.1.1). It switches actors only at yield points and never preempts a dispatch.
  - The runtime never moves an actor between cores. BEES does that, BEAM-style, entirely through `migrate_actor()` and
    the core id given at spawn. Its jobs are:
    - initial placement, through the placement hook;
    - load balancing across cores;
    - keeping blocking and `dangerous` actors on cores reserved for them, because a worker blocked in C holds its
      carrier.
  - What a pin guarantees depends on who owns the cores (§4.10). **OS-hosted**, an actor's binding to its core's
    carrier thread is hard, but the OS may still move that thread. **Running raw**, a pin is exclusive.
- **OTP behaviours are Silica traits** (D5, decided). `gen_server`, `gen_statem` and `supervisor` callback modules are
  compiled to Silica's gen_server, state-machine and `Supervisor` traits, not to OTP's Erlang implementations of
  those behaviours.
- **BEES holds no OTP source and never depends on the OTP code base.** Pure libraries such as `lists`, `maps` and
  `string`, and behaviour-based modules such as `gen_event`, `application`, `proc_lib` and `sys`, are converted to
  Silica by each language's compiler, for the languages that use them. BEES depends on none of that work.
- **Where BEES itself needs a facility that OTP supplies as an Erlang library, BEES implements it in Silica.** That
  covers `gen_tcp`, `gen_udp`, `inet` and `file` (A5); logging and telemetry (A3, A5); and, in BEAM mode, the OTP `gen`
  call protocol on the wire (B3) and `erpc`, `rpc`, `global`, `pg` and `net_kernel` (B4). Compiled code reaches them
  under their usual module names.
- **BEES is written in Silica, and the native edge is kept small.** "Don't roll your own crypto," and Silica's own TLS
  design note says to wrap a vetted engine (`tls_quantum_safe_future.md` §2–3).

## 3. Work streams and external dependencies

[parallel-tracks.md](parallel-tracks.md) defines Tracks A and B. This plan adds two more streams and names one
external dependency.

- **Track A — On-node shim** (BEES repo). Terms and memory; the runtime helpers for processes and signals on plain
  Silica actors; BIFs and ERTS-level modules; the mapping of OTP behaviours onto Silica traits; host I/O;
  observability; **balancing and placement** across cores.
- **Track B — Inter-nodal** (BEES repo). Node identity, the two distribution modes, and the wire codecs.
- **Track T — Target contract** (BEES repo). The contract specification and a **conformance kit**. The kit contains
  reference lowerings: hand-written Silica showing exactly what a compiler should emit for each construct. It also
  contains a test suite a compiler can run to check itself against BEES. Track T is also how BEES tests itself before
  any compiler exists.
- **Track S — Silica prerequisites** (Silica repo). The class-U items in the
  [gap ledger](gap-ledger.md#3-track-s--silica-prerequisites). BEES files each one as the smallest reasonable proposal,
  with a reproducing trial, and may implement it. **S-5 is the critical path** and is filed first (R0.4; since 2026-11-05 the marker trait `Recreatable` is gone and the item is the derived `decode((:etf), ...)` call with limits as arguments, **callable on `silica-999935` since 2026-11-06** (it was not in 999936): BEES's code runs a stub behind `bees_ingress@recreate` until N0.0 ports it); behind it
  come S-26 and S-28 (A2), S-15 (A1) and S-6 (X2). S-1 is filed as a spec defect but no longer blocks BEES (D30). That work follows Silica's own rules: fixed points, trial goldens,
  and `AI_POLICY.md` (human-vetted, no AI co-authors, smallest reasonable PRs).
- **External dependency: the language compilers.** They are not BEES work. BEES publishes the contract early (Stage
  0), keeps it stable, and uses the first available compiler (expected to be Erlang's) as its integration partner
  (I3). That is the only external dependency: no BEES milestone waits on converted OTP code, because BEES implements
  in Silica every facility it needs itself (§2).

Schedule risk lives in Track S and in the external compilers. Every milestone below lists what it blocks on.

## 4. Engineering constraints

These come from the FP1 toolchain as it actually is, not from the spec. Each one is a design rule for BEES, and for
the contract, until the named item removes it.

1. **Compiled BEAM code is dynamically typed, so every value is a `bees_term`.** BEES is largely monomorphic over one
   type, which makes Silica's lack of generics mostly irrelevant here. The contract specifies how compilers pack more
   than 8 arguments, because 8 is Silica's parameter limit.
2. **Memory is reclaimed by Silica, with no garbage collector and no BEES release step.** Since chunk 15, Silica copies
   the new state of an actor into its state area when a dispatch ends and releases what the old state held. It frees
   a message's region when the receiving dispatch returns, and a region is an area in the frame that can be returned,
   kept in the state or sent in a message.
   - *Measured on `silica-999939` (S6 re-run, `silica_defects`):* 100,000 dispatches that each replace the state
     region peak at 4.9 MB (551 MB before). 100,000 region-carrying messages peak at 31 MB. A region held in the state of
     a supervised child survives a restart as a fresh copy.
   - *Rule:* a process's terms live in a region held in its actor state, and **compilers place no evacuation points and
     make no release calls.** The contract's remaining memory rules are the shapes that keep Silica's analysis happy
     (one reference per return, the heap as a record, a message built in a function that returns it; see the
     compiler guide, A6).
   - *Open:* Silica's later chunk 15 phases (on an unmerged Silica branch, and not yet verified here) change details, among
     them a required `state_policy` spawn argument and a rule that a `buf` is a message only with its region. The contract
     follows them when they merge. The ESP32-S3 phase of chunk 15 is not done.
3. **Actors are scheduled by Silica's per-core carriers, and their stacks are reserved per spawn.** On the hosted paths
   one carrier thread runs per logical core and runs many actors (Silica chunk 2, delivered). Each actor reserves
   address space for its stack at spawn (`stack_policy(reserve, release)`, mandatory on every spawn), commits it as the
   actor grows, and gives it back at message boundaries.
   - *Measured on `silica-999939` (S3 re-run):* with the default reserve (the machine's memory plus swap) spawn aborts after
     about 3,750 to 4,000 live actors, because address space runs out. With a lowered reserve, 100,000 actors take 0.6 s
     and one million take 4.1 s at about 5 KB resident each (5.2 GB). A spawn costs about 4 us and a call round trip about
     5.6 us. The old ceiling of 4,093 (one pthread per actor) is gone.
   - *Rule:* compiled actors pass a lowered stack reserve; **open:** the recommended value, and a reserve per process kind
     for `spawn_opt`.
   - Because of D1, a process holds no stack between messages. A scheduling step is therefore one message dispatch, or one
     dispatch-budget slice ended at a yield point, and an actor's stack is needed only while that step runs.
   - Deep body recursion within one dispatch is bounded by the reserve; exceeding it ends the actor
     (`(:explicit, :stack_exhausted)`). Tail calls no longer grow the stack (SD-12 closed).
4. **Erlang integers are arbitrary precision.** *Rule:* the PoC is limited to `int64`, and overflow raises
   `system_limit`. Conformance needs Silica bignums (S-11).
5. **Binaries and bit syntax are lowered without type conversion.** Silica has no type conversion (types must match
   exactly, with no widening: spec §8.2.3), and BEES adds none. Silica's bitwise operators take only `uint64`
   (§7.3.1), and `substring` counts UTF-8 characters.
   - *Rule:* a binary is a `buf(uint8)` plus a bit length, never a Silica `string`.
   - Bit syntax is the **language compiler's** responsibility (class C). Literal binaries, strings and floats become
     bytes at compile time, in whatever language the compiler is written in. For run-time values, the compiler
     generates its own **lookups**, for example a 256-entry `case` from a byte to the `int64`, `uint64` or `float64`
     literal of the same value, and combines them with same-type arithmetic. Each language decides how best to do this.
   - The same holds for Erlang's integer bitwise operators: Erlang integers are `int64`, and Silica's bitwise operators
     take `uint64`, so compilers cross between the two byte by byte through their lookups.
   - BEES's own byte handling (ETF, TRUST framing, EPMD and the handshake, UTF-8 validation in `bees_ingress`) is
     hand-written Silica using the same technique. The ETF decoder is therefore Silica from the start, not native code.
   - Bytes enter and leave as `buf(uint8)`. Network bytes come from the **transport wrappers BEES creates through Fifi** (S-22; Silica writes no TCP/IP stack).
     Anything that still passes through the native edge, such as TLS records (which stay there under D55) and file data, needs
     `buf(uint8)` across the FFI boundary (S-21); until then the edge packs bytes into records of `uint64` words.
6. **Atoms belong to Silica, and Silica's atom table is fixed at compile time.** The spec interns every atom into one
   global atom table (§4.1.7). There is no dynamic atom table: nothing adds an atom at run time. The
   implementation numbers atoms **per compilation unit** (spike S2, SD-3), and only the number crosses a unit
   boundary, so **every BEAM atom literal lives in one generated unit, `bees_atoms`** (D30).
   - *Rule:* a BEAM atom **is** a Silica atom. **BEES has no atom table of its own.** Compilers emit every atom as a
     Silica atom literal, so a program's atoms are exactly the atoms in its compiled code.
   - **Silica has no type conversion, and BEES adds none.** `atom_to_list/1`, `list_to_existing_atom/1`, printing and
     ETF are therefore **lookups**, not conversions. Each compiler lists the atoms its code uses in the module's
     manifest, and `bees_config` generates the unit **`bees_atoms`** from the manifests: one accessor per atom
     (`bees_atoms@a_mango() -> atom { :mango }`), `spelling(a) -> string` (a `case` over the literals, correct
     because it is inside that unit), `from_spelling(s)`, and `index(a) -> int64`, the canonical index compilers
     switch on. It neither interns nor creates atoms: they remain Silica's.
   - *Rule (D30):* **outside `bees_atoms`, no unit writes a BEAM atom literal.** Compiled code and the shim obtain
     atom values from the accessors and compare them with `==`, or switch on `index(a)`. A `case` with an atom
     pattern is written only for the runtime's 23 fixed atoms (`:ok`, `:normal`, `:permanent`, …), which every
     unit numbers identically. `bees_config` checks the rule.
   - No atom is created at run time. `list_to_atom/1` and `binary_to_atom/2` can only return an atom the lookup already
     holds (D16), and atoms arriving on the wire are accepted only if the lookup holds them
     ([inter-nodal-modes §1.2](inter-nodal-modes.md#12-re-creation-and-the-ingress-gate)).
   - Spike S2 showed that atoms do **not** survive unit boundaries (SD-3); D30 is the answer. S-1 stays filed with
     Silica as a spec defect, but BEES no longer waits on it. Stdlib units that exchange atoms with callbacks
     (`wbt_map`'s `:less | :equal | :greater`) keep the per-unit problem; BEES either writes its own
     term-ordered map or relies knowingly on matching first-appearance order.
7. **FFI taint and the `dangerous_` cascade.** BEES keeps Silica's FFI spec as written.
   - Data returned from a `dangerous_*` module stays tainted however it is copied or transformed (FFI spec §7.4).
   - It may not appear in `network_io` or `device_io` sequences (§7.3).
   - A receiver must consume or discard it inside the handler for the FFI result cast (§7.6).

   The resulting rules:
   - *Rule:* FFI-derived data reaches BEES only through **re-creation** (S-5). Re-creation is a compiler-implemented
     trait: it validates a tainted value against its declared type and limits, builds a new, pure value in a fresh
     region, and rejects anything that does not fit.
     - Until S-5 lands, nothing the native edge returns can leave the handler that receives it. That handler may still
       *use* such a value to decide what to do, for example accepting or rejecting a token comparison.
   - Re-creation checks structure. **`bees_ingress`** then does the protocol validation, on everything that arrives from
     the network: TLS plaintext that has been re-created, and bytes from Silica's own transports, which are untainted but
     still untrusted.
     - It checks frame bounds, depth and count limits, UTF-8, atoms against the atom lookup, and schemas.
     - On any failure it drops the input silently toward the peer and writes an audit entry.
     - It is a security boundary, fuzzed as one, with no other path in.
   - **The conversion rule (user ruling 2026-11-06).** Every encode and decode between typed values and transport bytes, in both modes, is written in the `sequence` of a `sequence ... produces pure ... end` block whose result is pure, in a connection's separate **send actor** and **receive actor**, so no tainted value is sent or received across an actor boundary or by a cast (mvp.md sections 3.3 and 4). It is the required design; the language's `encode`/`decode` exist on 999935 and a probe round-trips inside such a block, but it is **not shown to work for carrier bytes in BEES's code**: see N0.1.
   - **TLS and secure random bytes come through the native edge at first** (D17), and may become Silica built-ins
     later. Until they do, every app that uses TRUST, BEAM mode (whose handshake needs random challenges) or
     `crypto:strong_rand_bytes` has a root module named `dangerous_*`.
8. **There is no package mechanism.** *Rule:* every BEES module basename starts with `bees_` (or `dangerous_bees_`).
   `bees_config` assembles the consumer's `silica.config` from BEES and the compilers' output, and generates the
   program-wide module table and the `bees_atoms` unit (D30), which is generated last and compiled first. It
   retires with S-7.
9. **There is no CI.** Silica's "CI" is a human-run `make integrate` of about an hour on Apple Silicon. *Rule:* BEES
   keeps its own trial tree in Silica's format, pins the compiler generation it was verified with, and re-runs the
   tree on every compiler bump.
10. **Placement depends on who owns the cores.** Silica's Actor Pinning Policy (spec §15.1.2) pins every actor from
    spawn until it terminates.
    - The runtime never moves an actor on its own.
    - A `migrate_actor()` request takes effect at the actor's next dispatch boundary or yield point, and message order
      is preserved.

    What a pin guarantees differs by environment:
    - **Raw chip cores** (the OS-free target: **ESP32-S3**, D29). No OS shares the core, so a pin is
      **exclusive and hard**.
    - **OS-hosted.** The actor is bound to the runtime's carrier thread for its core, and the runtime never moves it to
      another carrier on its own. The OS still owns the cores: it may run other threads on the same core or move the
      carrier thread, and on some hosts (Apple Silicon macOS) affinity is only a hint. Exclusive placement is never
      guaranteed.
    - *Rule:* BEES does balancing and placement in both environments, BEAM-style, entirely through `migrate_actor()`
      and the core id given at spawn.
      - **Running raw**, it balances directly onto the cores (S-23).
      - **OS-hosted**, it balances between the runtime's carrier threads, the way the BEAM migrates processes between
        its scheduler threads.
      - It never moves a process the program placed explicitly.
      - Because of D1, a process holds no stack at a dispatch boundary, so a migration carries only its actor state
        and mailbox.
    - BEES documents what a pin means in each environment, and never promises exclusivity on an OS-hosted target.

---

## 5. Milestones

Stages 0 and 1 are shared. After that, Tracks A, B and T run **in parallel**, with Track S alongside all of them.
They meet at three integration points (I1–I3), then converge in two cross-cutting milestones (X1, X2). Every
milestone closes with **trials**, not with code that merely compiles.

```mermaid
graph LR
  M0[Stage 0<br/>Ground truth] --> M1[Stage 1<br/>PoC]
  M1 --> A1[A1 Terms & memory] --> A2[A2 Processes & signals] --> A3[A3 ERTS modules & BIFs] --> A4[A4 OTP behaviours<br/>on Silica constructs] --> A5[A5 Host I/O &<br/>observability]
  A2 --> A6[A6 Balancing &<br/>placement]
  M1 --> T1[T1 Contract 1.0] --> T2[T2 Conformance kit]
  A2 --> T1
  A4 --> T1
  M1 --> B1[B1 TRUST 1.0] --> B2[B2 TRUST multiplexing]
  M1 --> B3[B3 BEAM mode L1–L2] --> B4[B4 BEAM mode L3–L4]
  A2 --> I1{{I1 Remote lifecycle}}
  B3 --> I1
  A5 --> I2{{I2 Network I/O}}
  B1 --> I2
  T2 --> I3{{I3 First external<br/>compiler}}
  EXT([external: Erlang → Silica<br/>compiler]) -.-> I3
  I1 --> X1[X1 Cluster semantics]
  I2 --> X1
  I3 --> X1
  A6 --> X2[X2 Scale]
  A4 --> X2
  X1 --> R1[Release 1.0]
  X2 --> R1
  B2 --> R1
  B3 --> R1
  B4 -.after 1.0.-> P
  R1 --> P[Post-1.0]
```

### Stage 0 — Ground truth

**Goal:** turn the unknowns in §4 into measured facts, set up the repository, and publish contract v0 so that
compiler projects can start.

- **R0.1 Repository and build.**
  - Source layout: `src/shim/`, `src/inter_nodal/`, `src/contracts/`, `contract/` (the specification and the
    conformance kit), `native/`, `trials/`, `tools/`.
  - A trial harness mirroring Silica's `trials/silica_compiler.mk` (the exit-75 reclaim loop, `.scout` and
    `.golden_fail` goldens; since 2026-11-17 `NAME.<platform id>.scout`, one set per platform, see `tools/README.md`).
  - `bees_config`, first as the generator of `bees_atoms` (D30).
- **R0.2 Feasibility spikes.** Each produces a short findings note under `development-plan/spikes/` and at least one
  trial.

  | Spike | Question | Kills or reshapes |
  | --- | --- | --- |
  | **S1 Trait mapping** | Can generated code implement Silica's `Supervisor` trait with `bees_term` state and messages, specialized at compile time, across the >32-unit reclaim path? Does a `gen_server` module split into a call-only and a cast-only Silica actor keep OTP semantics (shared state, `handle_info`, cast-then-call order)? What must Silica's state-machine trait look like to host `gen_statem` modules? | Contract item 5; the shape of S-17. |
  | **S2 Cross-unit atoms** | **Run 2026-09-17: failed** (atoms are numbered per unit, SD-3), then **passed under D30**: every BEAM atom literal lives in the generated `bees_atoms` unit, and the trial shows values from it agreeing across three units. | Everything. Led to D30. |
  | **S3 Actor ceiling** | Maximum live actors, and RSS/VA per actor, on 16 GB and 64 GB Macs; the cost of a spawn and of one message. | PoC scale; the urgency of S-6. |
  | **S4 Native edge** | A `dangerous_bees_native` wrapper (`clock_gettime`, `poll`) called from a `spawn_dangerous` worker. What do the naming cascade and the W4001 warning look like in a consumer app? | Every E-class component. |
  | **S5 Bytes without conversion** | Hand-lower bit-syntax matching and construction, a 64-bit float decode and encode, and `bxor` on `int64`, using only lookups and same-type arithmetic. How are `uint8` literals written and matched in a `case`? Does a 256-way `case` compile to a jump table or to a chain of comparisons? What does each lowering cost? **Yet to be determined:** how `bees_cmp` compares an `int64` with a `float64` exactly, with no conversion between them, as Erlang term order requires (`1 == 1.0`). | BEES's own codecs (ETF, framing); the guidance BEES gives compiler projects. |
  | **S6 Terms and heap** | `bees_term` as a recursive tagged tuple (`recursive_tuple_specification.md`) in a region held in actor state. Can a region be released today? What does an evacuation cost? **Re-run 2026-11-04: yes, Silica releases it itself; see §4.2.** | Contract items 1 and 6; the urgency of S-15. |
  | **S7 Exit reports** | Prototype D23 in a Silica branch: a supervisor that casts an `exit_report` record (`{ child, child_id, failure_reason, restarted, new_child }`) to the report sink set with `:set_report_sink` after handling each child exit, with child supervisors inheriting the sink. Measure the cost per exit, and check that reports arrive in ingress order. | S-28; the exit hub in A2. |
  | **S8 Re-creation** | Hand-write what a compiler-derived re-creation would generate for BEES's FFI flows: random bytes, digests, TLS peer information, TLS plaintext and ciphertext. Check the declared limits first, build in a fresh region, rebuild enumerations from literals, and return `:rejected` on any failure. Pin with a `.golden_fail` trial that today's checker rejects the direct path. | The shape of S-5; every path from the native edge. |
  | **S9 Reference lowerings** | Hand-lower four small Erlang programs into Silica exactly as the draft contract says a compiler should: a selective receive with `after` in mid-function (reshaped per D1), a `try` around `list_to_existing_atom` rewritten to the result-returning variant (D2), funs with `apply/3`, and binary matching. | Contract items 2–4; the first programs in the conformance kit. |
  | **S10 Failure paths** | Check that a BIF failure inside a compiled process ends the actor with an explicit reason atom, for example `(:explicit, :badarg)`. Check that the supervisor's report (D23) carries that reason, and see what Silica's crash report shows. | D2; the shape of S-9's explicit abnormal stop. |
  | **S11 Balancing through `migrate_actor()`** | On today's runtime, what does `migrate_actor()` cost? Does it take effect at the next dispatch boundary, and does message order hold across a move? Can BEES balance well using only the work counts it keeps itself, with no load data from the runtime? | A6; whether BEES needs scheduler statistics from Silica. |
  | **S12 TLS engine (D6)** | Specified in [spikes/S12-tls-engine.md](spikes/S12-tls-engine.md); not yet run. **Status 2026-11-23:** run on the hosted targets with OpenSSL (spike note, 2026-11-10: R1 to R11 and R15 pass, `native/tls/selftest`); not run on Linux, on the boards or for the BEAM-mode profile (R16), and Mbed TLS is not built. Wrap OpenSSL (hosted) and Mbed TLS (boards), D40, behind a small C interface that owns no transports. Then check, on each target: it builds; TLS 1.3 with both sides presenting certificates works; X25519MLKEM768 is negotiated and classical-only peers are refused; the ALPN is `trust/1`; the peer's certificate DER and its SHA-512 are available; code size and RAM on the ESP32-S3. The same interface must also offer the BEAM-mode compatibility profile (inter-nodal-modes §4.5), checked against stock OTP `inet_tls_dist`. On the ESP32-S3, the board's own C TLS library sits behind the same interface (D6, revised), and the first check there is whether it offers X25519MLKEM768. | D6; the native edge's TLS entries; B1, B3. |
  | **S13 Lifecycle cost** | On today's runtime, with every actor supervised (D18): the cost of a spawn through a per-core spawn supervisor; of sending N messages of size S between two actors, whose terms live in regions; of a yield through `cast(self())` with a mailbox of depth M, including the save-queue copies; and of an exit through the supervisor and the exit hub (S7's report). Run each with 1, 4 and 16 actors per core. | A2, A6 and X2's targets. Whether to file Track S items for an asynchronous `:add_child` and for resuming a yielded actor at the head of its mailbox, which are filed only if these numbers demand them. |

- **R0.3 Contract v0.** Published as `contract/target-contract.md`, covering the eight items in §1, with the S9
  lowerings as worked examples. It starts from the construct mapping in [gap-ledger §1](gap-ledger.md). The
  maintainers of the language compiler projects are invited to review it.
- **R0.4 Track S filed.** Each S-item becomes a short Silica issue, with a failing trial where one can be written.
  **S-5 (re-creation) is filed first, as soon as spike S8 has produced its shapes**, and before any other Track S
  item: everything the native edge returns (clock values, hashes, random bytes, file contents, DNS results, TLS
  data, and the interim transports) waits on it, so it gates A3, A5 and all of Track B. Stage 0 offers to implement it.

**Exit criteria:** all thirteen spike notes are merged; S-5 is filed with S8's shapes and a failing trial; contract v0 is published and has been reviewed by at least one compiler project.

### Stage 1 — Proof of concept: "lowered Erlang on two nodes"

**Goal:** a thin vertical slice through the shim, the contract and both distribution modes. Scale and completeness
are out of scope. The PoC runs the **reference lowerings**: Silica written by hand exactly as contract v0 says a
compiler would emit. If an external Erlang-to-Silica compiler exists by then, the PoC runs its output too.

- **Track A slice: shim v0.**
  - `bees_term` for `int64`, atoms (Silica atoms), tuples, lists, pids (local `actor_ref`s), and binaries as opaque
    values;
  - memory is released by Silica at dispatch end (§4.2), so no evacuation step;
  - the receive helper (save queue); `after` uses Silica's `send_after` directly, so there is no timer module;
  - the BIFs the PoC programs use: `self/0`, `spawn/3` through the module table, `element/2`, `length/1`, send, and
    an `io:format/2` subset;
  - a `supervisor` callback module as a Silica `Supervisor` trait implementation.
- **Track T slice:** contract v0 exercised end to end by the reference lowerings, and `bees_config` generating the
  program-wide module table and atom lookup.
- **Track B slice.** Real network traffic needs re-creation (S-5): TLS and secure random bytes come through the
  native edge (D17), and nothing the edge returns can leave its handler until S-5 lands. The slice is built in two
  steps.
  - **Protocol layers over an in-process loopback transport.** Two BEES nodes in one OS process exchange frames
    through actors. A clearly marked, deterministic, test-only source stands in for random bytes and TLS.
    - **TRUST:** lowered Erlang on node A calls `trpc:call(Host, Port, {M,F,A}, Args)`, the BEAM_SEMP API. Node B runs
      the allowlisted function through the module table, in a per-request worker. The call exercises the whitelist,
      the token path, suspicion, and framing.
    - **BEAM mode:** the EPMD exchange, the handshake, and message delivery run between two BEES nodes.
  - **On real transports, once S-5 lands.** TRUST over TLS 1.3 mTLS between two BEES nodes. A lowered Erlang process
    exchanges messages with a process on a real `erl -sname` node, in cleartext and loudly logged as a downgrade.

**Exit criteria:**

- Three Erlang programs produce the same output on BEES, as reference lowerings, as they do on the BEAM: a ping-pong
  with selective receive, a process ring, and a supervised worker restarted after a crash.
- Latency and per-process memory are measured.
- The TRUST and BEAM-mode protocol layers pass their trials over the loopback transport. If S-5 has not landed, the
  real-transport step moves into B1 and B3.
- No FFI-derived value reaches a process except through re-creation.
- The gap ledger is updated.

### Track A — On-node shim

| ID | Milestone | Contents | Blocks on | Exit criteria |
| --- | --- | --- | --- | --- |
| **A1** | Terms and memory | All `bees_term` types, with atoms as Silica atoms; Erlang term order and both equalities; the atom BIFs (`atom_to_list`, `list_to_existing_atom`, and `list_to_atom` per D16) as lookups in the atom lookup; maps in term order over `wbt_map`; binaries as `buf(uint8)` terms, and the binary BIFs; bignums; `term_to_binary`/`binary_to_term` (with `safe`) in Silica. | S-11 (S-1 and S-15 are delivered on macOS) | Worked programs, as reference lowerings, that exercise every term type, term comparison and bit syntax. A long-running process's memory stays flat under load. |
| **A2** | Processes and signals | Runtime helpers for plain Silica actors:<br>• the save queue for reshaped `receive` (`after` uses Silica's timers directly);<br>• the process dictionary helpers;<br>• (`exit/2` is the compiler's: a request to the target's supervisor, found through the compiler's own position table, D18);<br>• **the exit hub** (D23), one supervised actor per node, which receives every supervisor's exit reports and does BEES's fixed bookkeeping: removing a dead pid's names, deleting tables it owned, ending its BEES-level link partners, and telling node connections about remote links (Silica's registry removes names once S-29 lands);<br>• **a supervisor for every actor**, which the compiler guarantees (D18, revised 2026-11-04): a root supervisor per compiler, child-id pools and a supervisor tree generated by `bees_config` for more live children than one pool holds;<br>• the `spawn`, `spawn_link` and `spawn_opt` BIFs over Silica spawn;<br>• registered-name BIFs over Silica's atom-keyed registry (S-29);<br>• no timer module: timers are Silica's own (`send_after`, `cancel_timer`, the clocks) and the compiler provides `start_timer` and `read_timer` itself (D33);<br>• `process_info`, `processes/0`, `is_process_alive/1`. | S-2, S-26, S-28; S-9 and S-29 (soft) | Worked programs, as reference lowerings: a selective receive with `after`, a supervised process shut down by `exit/2`, a linked pair, and a registered name that disappears when its process exits. |
| **A3** | ERTS modules and BIFs | The `erlang` module's BIFs, in coverage tiers. **Result-returning versions of commonly caught BIFs** (D2), for example existing-atom conversions, number parsing, and `binary_to_term`, plus a call variant that returns `timeout` as a value. `ets` (actor-owned tables over `wbt_map`, with documented concurrency differences). `persistent_term`, `atomics`, `counters`, `os`, `init` and the boot sequence, `code` over the program-wide module table. `bees_log`: BEES's own logging, which its audit log uses and which a compiler's `logger` may sit on. `crypto` (hash, HMAC, `strong_rand_bytes`) over the native edge. | A1, A2; S-5 (clock values, hashes and random bytes come from the edge); S-8 | Each BIF tier passes its trial subset. |
| **A4** | OTP behaviours on Silica constructs | The contract's mapping of `supervisor` onto Silica's `Supervisor` trait, `gen_server` onto a call-only and a cast-only Silica gen_server-style actor (D5), and `gen_statem` onto Silica's state-machine trait, with reference lowerings. `proc_lib` and `sys` runtime support. Each documented difference from OTP (`hibernate`, `code_change`, `sys` debug) goes in the README. | S-17, S-2 | Worked programs, as reference lowerings: a supervision tree, a split `gen_server`, and a `gen_statem`. Every difference from OTP is listed in the README. |
| **A5** | Host I/O and observability | `bees_io`: one event loop per core, over the transport wrappers BEES creates through Fifi (S-22). `bees_inet`: BEES's own `gen_tcp`, `gen_udp` and `inet`, in Silica, with `{active, once}` backpressure. `bees_file`: BEES's own `file`. Group leaders and the I/O protocol server. Telemetry. | S-5 (file contents, DNS results and the interim transports come from the edge); S-8; S-22 soft (native-edge transports stand in) | A lowered TCP echo server holds 1,000 concurrent connections; a slow reader pauses its transport. |
| **A6** | Balancing and placement | BEES balancing and placement across cores, in both environments (§4.10), entirely through `migrate_actor()` and the core id given at spawn:<br>• initial placement (the placement hook);<br>• BEAM-style load balancing, moving processes from busy cores to idle ones as the BEAM's work stealing does;<br>• cores reserved for blocking and `spawn_dangerous` actors, including every native-edge worker;<br>• the per-core spawn supervisors that plain `spawn` goes through (D18), each replaced by one at a fresh position before it runs out of child numbers (D22);<br>• the dispatch-budget helper that compiled code checks at its yield points (contract item 6);<br>• overload protection, and a watchdog that detects and reports runaway dispatches (Silica does not interrupt a dispatch);<br>• load statistics BEES keeps itself, for `erlang:statistics/1` and `erlang:system_info/1`. | A2; S-6 (Silica's per-core scheduler, for scale); S-23 and S-24 (ESP32-S3) | Using only `migrate_actor()`, a skewed spawn is evened out, OS-hosted and on the ESP32-S3. Every migration takes effect at a dispatch boundary with message order intact. No explicitly placed process is ever moved. A CPU-bound compiled loop ends its dispatch at yield points, so its neighbours on the same core keep running. **Status 2026-11-23 (commit ebb3bbf):** `src/shim/bees_place.silica` gives each core a run queue actor and a coordinator that pairs the fullest core with the emptiest and moves processes with `migrate_actor` when they next report; trial `a06_place` has Mac and both Linux goldens. Processes report their own work (Silica reports neither idle cores nor load). Not built: work stealing, compaction of load, a limit per priority; the dispatch watchdog and overload protection of this row are not in that unit. Hosted trials balance carrier threads; on the ESP32-S3 the program `examples/esp32s3_balance` is written but no record shows it was run on a board. SD-60 is recorded. |

### Track T — Target contract

| ID | Milestone | Contents | Blocks on | Exit criteria |
| --- | --- | --- | --- | --- |
| **T1** | Contract 1.0 | All eight contract items specified completely. That includes cross-language rules: every language's atoms are Silica atoms, and there is one module table, one atom lookup and one failure convention (D2) for every language, so that Elixir-compiled code can call Erlang-compiled code. It also includes a versioning and deprecation policy. | A1, A2, A4 | Every construct in gap-ledger §1 whose class is C has a contract section and a reference lowering. |
| **T2** | Conformance kit | The reference lowerings, plus a self-check suite that a compiler runs against BEES. The suite consists of source programs, expected output and contract assertions. It is packaged so that compiler projects can run it in their own CI. | T1 | The kit runs green on BEES's own reference lowerings. |

### Track B — Inter-nodal

Details are in [inter-nodal-modes.md](inter-nodal-modes.md).

| ID | Milestone | Contents | Blocks on | Exit criteria |
| --- | --- | --- | --- | --- |
| **B1** | TRUST 1.0 (single request). **Planned as N3 (logic over plaintext loopback) and N4 (TLS), D36, D38.** | The `trust/1` wire spec: SEMP's wire, a 4-byte length and one ETF map per frame (D36; D8's "own term encoding" stays withdrawn), a **separate implementation** from BEAM mode and not layered around the distribution protocol. `trpc:call/cast`, the BEAM_SEMP API. Server-side execution of allowlisted MFAs through the module table in a per-request worker. Whitelist, forbidden guard, suspicion and quarantine (D10), tokens, timeouts and limits, fail-fast config, audit log. Client side: A/AAAA resolution, stagger, per-server token cache, mutual pinning. | A2; S-17 soft (until Silica's state-machine trait lands, the connection FSM is a plain behaviour with a phase field); native TLS edge; S-5 (re-creation) | A negative-path suite: every failure mode in the SEMP README closes the connection with no error body, writes a log entry, and changes suspicion. The frame fuzzer runs 24 hours with no crash. **Status 2026-11-23:** built as N3 and N4.1 (mutual TLS 1.3, pins); the 24-hour fuzz exit criterion is not recorded here (a fuzzer harness, `f1_fuzz_wire`, exists). |
| **B2** | TRUST windowed multiplexing. **Planned as N5.** | Everything in the multiplexing design doc: session windows, GOAWAY, `max_inflight` with read-pause backpressure, a worker per request under a per-connection supervisor, cancel-by-close, metrics. Limits set to 1 must reproduce B1 exactly. | B1, A5 | That doc's acceptance criteria 1–10 as trials; p95 latency improves on B1. **Status 2026-11-23:** built as N5 (trials `n5_trust_mux`, `n5_trust_mux_tls`, `n5_trust_mesh`). |
| **B3** | BEAM mode L1–L2. **Starts as N2 (cookie digest, EPMD, SEND to a pid, ticks, links as far as feasible, live test against `erl -sname`); the rest stays here.** | EPMD (client, and an optional server). The version 6 handshake **with Erlang's cookie authentication (D36)**, which refuses any peer whose node name is not in the program's atom lookup (D16). ETF on the wire. Remote pids; sending to pids and registered names; links and exit signals across nodes (node connections learn of local deaths from the exit hub, D23); losing a node; net ticks. The distribution BIFs (`node/0`, `nodes/0`). **The OTP `gen` call and cast protocol on the wire** (`bees_gen`, inter-nodal-modes §4.7), so that compiled code calls `gen_server`s and `gen_statem`s on OTP nodes and OTP nodes call BEES ones. **The `tls` transport**, compatible with `inet_tls_dist`, which is the default when BEAM mode is enabled (§4.5). Monitor requests from OTP peers are dropped (D21). | A2, S-2; S-5 (random challenges); S-22 (transports); the native TLS edge (S12) | L1 and L2 work, in both directions and over both transports, against the OTP release named in D14. **Status 2026-11-23:** N2 and N2T are built (cookie digest, EPMD, ticks, links as far as feasible, TLS compatible with `inet_tls_dist`, stock OTP 27 and 28, Mac to Linux). The OTP `gen` call and cast protocol (`bees_gen`) is not in `src` or the trials, so it is not built; the exit criteria of this row are not claimed. |
| **B4** | BEAM mode L3–L4 (after 1.0; unchanged by D36) | SPAWN_REQUEST through the module table, subject to the scoped `spawn` option. BEES's own `erpc`, `rpc`, `net_kernel`, `global` and `pg`, in Silica, over the distribution BIFs. | B3 | Remote spawn works in both directions against Erlang nodes. BEES's `erpc`, `global` and `pg` interoperate with their OTP counterparts on the release named in D14. **Status 2026-11-23:** not built. |

### Integration points and cross-cutting milestones

| ID | What meets | Exit criteria |
| --- | --- | --- |
| **I1** Remote lifecycle | A2 exits × B3 control messages | When a remote process exits, or its node is lost, the exit reaches the local processes linked to it, through their supervisors (D18). |
| **I2** Network I/O | A5 `bees_io` × B1 transport | TRUST and BEAM-mode transports are ports on the A5 event loop. |
| **I3** First external compiler | T2 kit × the first language-to-Silica compiler (expected: Erlang) | The compiler passes the conformance kit, and it compiles and runs demonstration programs of its own choosing on BEES. How faithful that compiler is to the BEAM is its own business; BEES publishes no fidelity rate. Anything the compiler finds impossible becomes a ledger row. |
| **X1** Cluster semantics | Membership, partitions, cluster observability | A three-node cluster mixing BEES and OTP nodes survives a partition and heals, with documented link behaviour. |
| **X2** Scale | BEES balancing (A6) on Silica's per-core scheduler and growable stacks (S-6) | Published benchmarks against the BEAM on the same hardware: spawn rate, message latency, fairness under load, 1 million idle processes. |

### Release 1.0 — definition of done

BEES 1.0 is done when compiling a BEAM language to Silica is **possible** (D19): every BEAM construct has a route to
Silica, and that route is demonstrated. It does not mean BEAM programs behave identically.

1. **Contract.** Contract 1.0 is published, versioned and documented, and the conformance kit is available to
   compiler projects.
2. **A route for every construct.** Every row of the gap ledger is one of these:
   - closed with trials;
   - assigned to the compilers (class C), with a **reference lowering** in the conformance kit that compiles and runs
     on BEES;
   - listed in the ledger's "Not provided" section.

   The reference lowerings are the proof that compilation is possible.
3. **Compiler integration.** At least one external compiler has passed I3.
4. **Silica constructs.**
   - BEAM processes are plain Silica actors, and every actor has a supervisor.
   - Silica schedules actors on each core, and BEES balances them across cores.
   - Supervision, gen_server-style behaviours and state machines are Silica's.
   - BEES duplicates none of them.
5. **Distribution.** TRUST (B1, B2) passes its conformance, negative-path and fuzz suites. BEAM mode reaches L1 and L2
   (B3) against the OTP release named in D14. L3 and L4 (B4) follow after 1.0.
6. **Security review.** An external review has covered TRUST, `bees_ingress`, every re-creation point and the native
   edge, and its findings are closed.
7. **Native edge.** It is minimal and audited, and every entry has a retirement trigger.
8. **Platforms** (D29). The BEES trial tree passes on the three hosted targets, Apple Silicon, Linux AArch64 and Linux
   x86_64, and on the OS-free target, the ESP32-S3.
   - Linux x86_64 needs a Silica x86_64 emitter, which does not exist yet (S-32).
   - The ESP32-S3 reaches the native edge's facilities through Fifi, like the hosted targets, with the edge built
     against the board's own C libraries instead of an OS (S-24). Its TCP/IP comes from lwIP under ESP-IDF, and its
     TLS from a C TLS library on the board (D6).
   - Every edge entry keeps its retirement trigger, except transports: Silica writes no TCP/IP stack, so on every target
     transports stay behind the S-22 wrappers (`dangerous_` actors), and on the ESP32-S3 they sit on the board's lwIP.
9. **Documentation.** It states what BEES provides, what it deliberately does not provide (the ledger's
   "Not provided" section), and what each compiler must do (the contract).

### Post-1.0

- **BEAM mode L3 and L4** (B4): remote spawn, and BEES's own `erpc`, `rpc`, `net_kernel`, `global` and `pg`.
- **Hot code upgrade**, on Silica dynamic linking and `hot_swap` (S-12). The contract gains a module-versioning
  section.
- **TEMPUS**, built as a layer on top of TRUST (D12): Cyclon membership, Ed25519 identity, producer-signed tokens, proof of possession. **Status 2026-11-23:** most of it is built, with example clients in Python, Kotlin, Swift and Silica (C# and Rust are being written); what is left is in [tempus-progress.md](tempus-progress.md).
- **`trust/2`**: remote links over TRUST, reconsidered after X1 (D9).
- **Ports** to more Silica emitters.
- **Native-edge retirement:** constant-time comparison moves to `CtMask` (S-14). TLS stays in BEES's native edge: BEES owns all of its cryptography (D55; S-13 withdrawn 2026-12-07).

---

## 6. Decisions

Every decision has a status: **Decided** (with the date), **Withdrawn**, **Open — under discussion**, or **Open**. For an open
decision, the third column holds a *proposal* to start the discussion from; it is not a recommendation that anything
depends on yet.

| ID | Decision | Status and outcome, or proposal | Notes |
| --- | --- | --- | --- |
| **D1** | Process execution model. | **Decided 2026-09-14:** processes are plain Silica actors, and the compiler reshapes whatever does not fit Silica's once-per-message behaviour. BEES provides runtime helpers (save queue, `after` timers) and does not wrap actors. | Needs no language change, because Silica forbids user `recv()` (§15.1.2). Every root is explicit at yield points (§4.3). A process holds no stack between messages, so a scheduling step is one dispatch. |
| **D2** | Runtime failures and exceptions. | **Decided 2026-09-15: nothing is caught inside the actor.**<br>• A failing BIF, a `badmatch`, `badarith`, `function_clause` or `case_clause`, and **`throw`** all **fail the actor**, and its supervisor reports the exit (D23).<br>• BIFs never return failures as values to compiled code. The actor stops with an explicit reason atom, for example `(:explicit, :badarg)` (S-9).<br>• **Compilers reject `catch` clauses, `after` clauses and Erlang's `catch Expr` at compile time**, with a diagnostic. An `after` block could never run when the body fails, because the failure ends the actor.<br>• **BEES offers result-returning versions of commonly caught BIFs**, for example `{ok, Atom} \| error` for `list_to_existing_atom`. A compiler may rewrite a `try` that catches exactly that BIF's failure into a call to the variant; otherwise the program calls the variant directly.<br>• **A call variant that returns `timeout` as a value**, rather than failing the caller when the callee doesn't reply in time. It covers the common OTP pattern of catching `exit:{timeout, _}` around `gen_server:call`.<br>• Stack traces come from Silica's crash report, through `FailureReporter`. | Silica aims to catch failures at compile time, so catching failures at run time goes against the language. The supervisor is the one place where failures are handled. The contract's calling convention therefore needs no exception representation. |
| **D3** | Who schedules, balances and places processes. | **Decided 2026-09-15, revising 2026-09-14:** Silica's runtime owns per-core scheduling (carrier threads, run queues, fairness, priority, switching only at yield points), as its Actor Pinning Policy (§15.1.2) and §23.1.1 specify. **BEES owns balancing and placement across cores**, BEAM-style, through `migrate_actor()` (A6, §4.10). No scheduler interface is needed. | The 2026-09-14 outcome was "the scheduler lives in BEES", which the current Silica spec contradicts: it gives each core's scheduling to the runtime, and offers no hook for a library. |
| **D4** | Language compilers. | **Decided 2026-09-14: out of scope.** Each language has its own language-to-Silica compiler, and BEES owns the target contract they share. | — |
| **D5** | OTP behaviours. | **Decided 2026-09-14:** gen_server and state machines are Silica constructs beside the `Supervisor` trait (S-17). **Decided 2026-09-15:** an Erlang `gen_server` that handles both calls and casts becomes **two Silica gen_server-style actors**, one call-only and one cast-only, because a Silica behaviour must be one or the other (spec §16.2.6.1). S-19 is withdrawn. | Contract item 5 fixes only what other languages and other nodes can observe: which of the two actors a `gen_server` pid denotes, and how a call and a cast reach the right half. Which actor holds the state, where `handle_info` messages go, and how a client's cast followed by a call stays in order are each compiler's choice (narrowed 2026-09-17). |
| **D6** | TLS engine for the native edge. | **Superseded 2026-11-10 by D40 (OpenSSL hosted, Mbed TLS on the boards).** Earlier: **Decided 2026-09-15, revised 2026-09-17:** **rustls on the hosted targets** (Apple Silicon, Linux AArch64, Linux x86_64) and **a C TLS library on the ESP32-S3** (the board's Mbed TLS if it offers X25519MLKEM768, otherwise one that does, D29), behind one C interface in the native edge. The interface owns no transports: ciphertext in, ciphertext and plaintext out, no callbacks into Silica. Confirmed by spike S12. | rustls is memory-safe and TLS 1.3 only, supports hybrid X25519MLKEM768 and mTLS with a custom verifier, and exposes the peer certificate DER. The Rust toolchain is needed only to build the native edge. The revision drops rustls without `std` and the pure-Rust crypto provider, which were the spike's main risk. TRUST's profile (§3.2) requires X25519MLKEM768 on every target. If the Mbed TLS that ESP-IDF ships lacks it, a different C TLS library that has it is built into the edge for the ESP32-S3 (wolfSSL is the first candidate to check); the profile is not relaxed. S12 settles which library. |
| **D7** | How the two modes coexist on one node. | **Decided 2026-09-15:** TRUST is on by default. BEAM mode is off by default and runs as a separate listener, enabled explicitly, with a downgrade banner. Both may run at once. **Amended 2026-11-06 (D36, D37): one mode per node for now, chosen by `mode` in `bees.config`; the default is `trust`; running both is reserved and not designed. The downgrade banner stays.** | Based on parallel-tracks.md, "Opting down to BEAM-equivalent security." |
| **D8** | TRUST payload encoding. | **Withdrawn 2026-11-04** (superseded by D34). It had decided a TRUST-specific compact encoding in place of ETF. **Stays withdrawn, in the sense D36 gives: TRUST's frames are ETF maps (SEMP's wire), not a BEES encoding.** | See D34, D36. |
| **D9** | Should TRUST gain remote links (`trust/2`)? | **Decided 2026-09-15: not for 1.0.** Remote links over TRUST (`trust/2`) are reconsidered after X1. | TRUST's model is short, permissioned sessions. |
| **D10** | Quarantine recovery. | **Decided 2026-09-15: an operator reset only.** A peer's suspicion score decays on successful calls while it stays below the limit. Once quarantined, a peer stays out until an operator resets it through a local-only administration function. | The SEMP README contradicts itself on this point. |
| **D11** | Whitelist key. | **Decided 2026-09-15: SHA-512 of the certificate's full DER**, with a documented rotation procedure. | The SEMP README describes the key two different ways. |
| **D12** | TEMPUS in 1.0? | **Decided 2026-09-15: after 1.0, as a layer on top of TRUST.** TRUST is built first (B1, B2). TEMPUS then reuses TRUST's transport, framing, encoding and ingress path, and adds membership and admission for ephemeral nodes. | — **Status 2026-11-23:** most of TEMPUS is built (networked nodes, TLS link, bridge node, boot checks, gossip discovery, admission); what is left is in [tempus-progress.md](tempus-progress.md). It is not part of a first release definition above. |
| **D13** | NIFs. | **Decided 2026-09-15: the compilers' job, not BEES's.** A language-to-Silica compiler reworks each NIF into a **Silica actor wrapping the external call**, as standard Silica does: a `dangerous_*` module with a `wrapper_meta` sidecar, called from a `spawn_dangerous` worker. BEES provides no `erlang:load_nif`. | What follows for compilers:<br>• A NIF call is synchronous in Erlang, but a Silica FFI worker answers with a cast, so the compiler reshapes the call site into a request plus a wait for the result (D1).<br>• A result used beyond the handler that receives it (stored in state, or sent on) needs re-creation (S-5).<br>• Every app using a NIF has a root module named `dangerous_*`.<br>• If the foreign call faults, the worker dies. The compiler must make the calling process fail too (D2), for example by linking the two with a Silica link.<br>• On the raw targets this needs Fifi there (S-24). |
| **D14** | Which OTP release's semantics the shim's BIFs follow. | **Decided 2026-09-15, named 2026-09-17: OTP 29** (released 2026-05-13; 29.1 is current). BEAM-mode interop for 1.0 is tested against that one release. | BIF semantics drift between OTP releases. BEAM-mode interop for 1.0 is tested against this one release. |
| **D15** | How the BEES scheduler drives plain Silica actors. | **Withdrawn 2026-09-15.** Under the revised D3, BEES does not drive actors; it moves them with `migrate_actor()`. | — |
| **D16** | What happens to a spelling that is not in Silica's atom table. | **Decided 2026-09-15: existing atoms only, everywhere.** `list_to_atom/1` and `binary_to_atom/2` behave as `list_to_existing_atom/1` and `binary_to_existing_atom/2`: a lookup that raises `badarg` when it finds no atom. `bees_ingress` rejects any frame carrying an atom the program does not hold, in both modes. In BEAM mode, **every node allowed to connect must be named in the code**. A peer whose node name is not in the atom lookup is refused at the handshake with the protocol's `not_allowed` status. | Chosen for security: the set of BEAM-mode peers is fixed when the program is built, and no peer can make the program hold a new atom. Consequences: adding a BEAM-mode peer means rebuilding the program, and cluster membership that changes at run time (for example nodes with generated names) is not supported in BEAM mode. The BEES node's own name must also be in the code. Rejected: *foreign atoms*, which would carry an unknown spelling as a term value. |
| **D17** | TLS and secure random bytes. | **Decided 2026-09-15:** they come through the native edge (Fifi) at first, and may become Silica built-ins later. | Consequences: TRUST, BEAM mode's handshake challenges and `crypto:strong_rand_bytes` all depend on re-creation (S-5). Every app that uses them has a root module named `dangerous_*` until the built-ins arrive. |
| **D18** | Exits and supervision. | **Decided 2026-09-15:**<br>• Every actor has a supervisor, and **the language-to-Silica compiler guarantees it** (revised 2026-11-04): each compiler starts a **root supervisor** at program start, and every actor a program spawns that is not placed under another supervisor is added to the root supervisor by the compiler. BEES runs no spawn supervisors for compiled processes. BEES's own actors (the exit hub, timers) are started inside the program's tree.<br>• `exit(Pid, Reason)` is lowered by the language compiler into a request to Pid's supervisor, which shuts Pid down and reports it.<br>• The request finds that supervisor through the **position map**, a Silica `wbt_map` from supervisor position to supervisor. It is a run-time table, because Silica numbers positions at run time (revised 2026-11-04; the 2026-09-17 plan that `bees_config` generates it and BEES keeps it current rested on build-time numbering that Silica does not yet do). The compiler keeps the table in its generated code, because it writes the root supervisor and knows which supervisor each actor was added to. BEES provides none: a program has one compiler.<br>• Failure messages do not have to match the BEAM's.<br>• `trap_exit` is not provided; how `link` is lowered is each compiler's choice. | This resolves the conflict between Erlang's `exit/2` and `trap_exit` on one side and Silica's supervisor-only exit trapping on the other, without changing that trapping or Silica's atom-only `failure_reason`. What still needs Silica: S-26 (the 64-bit actor identity, D22) and S-9 (stopping and shutdown). Because a restarted child gets a new identity, an exit request aimed at an old pid never reaches its replacement. Where a supervisor's report goes is D23. **Constraint found 2026-11-04 (probe `trials/a02_spawn_supervisor`):** `:add_child` rejects a child id already in use (`duplicate_child_id`), an id is free again once a `:temporary` child has stopped, and the atom table is fixed at compile time. So one supervisor holds only as many live children as it has distinct id atoms. A compiler that adds every spawned actor to a root supervisor must therefore give each live child an id: a pool of generated id atoms per supervisor, reused as children stop, with a tree of supervisors for more live processes. The contract states this limit. An anonymous or generated child id from Silica would remove it. |
| **D19** | What BEES is for. | **Decided 2026-09-15: possible, not easy.** BEES does not duplicate every BEAM type or behaviour. It makes compiling a BEAM language to Silica possible. Reproducing BEAM behaviour that Silica can express is the compiler's job, and fidelity to the BEAM is not a BEES guarantee (§1). | This reshaped the definition of done: 1.0 is reached when every construct has a demonstrated route, not a published fidelity rate. |
| **D20** | Monitors. | **Decided 2026-09-15: monitors are not part of BEES.** BEES neither provides `erlang:monitor/2`, `spawn_monitor` or `monitor_node` to compiled code nor uses Silica monitors itself. | The main BEAM uses of monitors are covered another way or left to compilers. A pending Silica `call` already wakes with the callee's death result, and supervisors handle fate-sharing. Cleaning up after a client that dies, and waiting for work to finish, are for compilers to build from what Silica and BEES provide. S-25 is withdrawn and S-2 narrows to links. |
| **D21** | What BEAM mode does with monitor requests from OTP peers. | **Decided 2026-09-15: reject them, by dropping them silently.** This applies to standard BEAM distribution mode only; TRUST has no remote pids, links or monitors, so it never receives them. BEES ignores `MONITOR_P` and `DEMONITOR_P` from Erlang nodes and never sends `MONITOR_P_EXIT`. | The distribution protocol has no "refused" reply; its only answer is `MONITOR_P_EXIT`, which means the target is dead. `gen_server:call` monitors its target first, so answering that way would make every call from an OTP node to a BEES process fail with `noproc`. With the requests dropped, calls still get their replies. A caller whose BEES target dies mid-call waits out its timeout. If the BEES node disconnects, OTP's own connection handling still fires the caller's monitor with `noconnection`. |
| **D22** | Actor identity. | **Decided 2026-09-15, and aligned with Silica spec §15.1.4 the same day.** An actor's identity is a **fixed 64-bit value**: a 32-bit **position**, naming the spawner that numbered the actor, and a 32-bit **child number**, the number that spawner gave it. A pid therefore maps directly onto the BEAM wire's 32-bit id and 32-bit serial.<br>• **Positions belong to spawners.** A spawner is a supervisor, any other actor that spawns, or `main` (not an actor), which is position 0. The root supervisors that `main` starts take the next positions, and a root supervisor is reached by its registered name as well as by its identity. Silica's compiler numbers every spawner's position at build time, in tree order.<br>• **In BEES the spawner is always the supervisor.** Every actor has a supervisor (D18) and every spawn goes through one, so a BEES process's position is its supervisor's position. That is what the position map (D18) is keyed by.<br>• **No shared counter.** Each spawner numbers only its own children, from 0 upward, and never reuses a number, so a restarted child has a new identity. A spawner's position is stable across its restarts, and its numbering continues: its supervisor keeps the high-water mark in the child-table row and hands it back on restart.<br>• **Positions for spawners started at run time.** A spawner that starts spawners at run time owns a block of positions, sized by the compiler; a spawner started at run time gets a slice of its parent's block. BEES's per-core spawn supervisors move to a fresh position before they run out of child numbers (S-26).<br>• **Exhaustion.** A spawner that runs out of child numbers or positions fails with `(:explicit, :identity_exhausted)`, which a supervisor treats as a breach of its restart intensity.<br>• **Equality and order** compare the pair (position, child number). Silica's `actor_id` returns the value, printed as `<position.child_number>`. A remote pid is the node plus the identity.<br>• **A stale ref never equals a live actor.** That is enough; detecting stale refs is not required.<br>• **Named actors compare by pid, as in Erlang.** A name is a lookup, not an identity. A restarted named actor is reachable by the same name, but its new pid does not compare equal to the old one. | This belongs in Silica (S-26), because Silica's runtime assigns the numbers. Rejected: a program-wide counter (shared state that every spawn touches), generational slots, and random 128-bit identities. Today an `actor_ref` is a pointer to a control block that is freed when the actor dies, so the address can be reused. **The alignment with Silica's text changed three things:** positions were generalised from supervisors to every spawner (`main` is position 0); Silica's compiler numbers positions, not `bees_config`; and order compares (position, child number), not the path through the tree. |
| **D23** | Where a supervisor's exit reports go. | **Decided 2026-09-15, and aligned with Silica spec §15.4.10.5 the same day. Revised 2026-11-04: the exit hub has two inputs.** The **BEES listener** (`src/shim/bees_exit.silica`) is registered as Silica's FailureReporter, which sees every exit, supervised or not, with Silica's full report (identity, agent type, reason, reason tag, supervisor, first frame; D32), and parses it for the hub. Supervisor **report sinks** (below) add what the text lacks, `restarted` and `new_child`. The compiler's startup sets the root supervisor's sink to the hub and registers the listener (contract item 2). Measured: one listener handles about 20,000 reports per second, more slowly beyond that, and its mailbox grows under a burst. A supervisor is given a **report sink** with the `call_supervisor` op `{ op: :set_report_sink, sink }`, and its child supervisors inherit the sink. After a supervisor handles a child's exit, whether or not it restarts the child, the runtime casts a report to the sink: `exit_report ::= { child, child_id, failure_reason, restarted: boolean, new_child }`.<br>• Reports are sent in supervision-ingress order.<br>• The supervisor never waits on the sink.<br>• A report is dropped when there is no sink or the sink has ended.<br>BEES points every supervisor at **BEES's exit hub**: **one actor per node** (revised 2026-09-17 from one per core), a permanent child of the root supervisor, so it is restarted if it fails and it holds all link and table-ownership bookkeeping in one place. BEES sets the sink when it starts a supervisor, and inheritance covers any supervisor it does not set. The hub does fixed bookkeeping only: deleting tables the dead process owned, ending its BEES-level link partners, and telling node connections about remote links. It also removes the process's names until Silica's registry does that itself (S-29). | With every actor supervised (D18) and no monitors (D20), supervisor reports are the only reliable news of a death. The sink is a purpose-built actor whose message type is the report type, so the typing problem behind the withdrawn S-25 does not return. The hub offers no subscription API, so it gives compiled code nothing that works like a monitor. Needs Silica: S-28. Rejected: querying supervisors only when needed (links and remote links would have to poll), and actors reporting their own deaths (which misses abrupt deaths). **The alignment with Silica's text changed two things:** the sink is set with an op and inherited, not named in the supervisor's flags; and the report is a record, not a tuple. **One hub per node, not per core,** because links and table ownership cross cores, and a per-core hub could not find the other cores' entries; reports sent while the hub restarts are dropped, so its restart must be fast, and spike S13 measures whether one hub keeps up with the exit rate. |
| **D24** | What BEES holds of OTP. | **Decided 2026-09-17: nothing.** BEES holds no OTP source and has no dependency on the OTP code base. Each language's compiler converts the OTP behaviours and libraries its language uses. Where BEES itself needs a facility that OTP supplies as an Erlang library, BEES implements it in Silica: `gen_tcp`, `gen_udp`, `inet`, `file`, logging, the OTP `gen` call protocol on the wire, and `erpc`, `rpc`, `net_kernel`, `global` and `pg` (§2). | The rule behind it: **anything that could come out differently for Erlang, Elixir, Gleam or LFE belongs in that language's compiler, not in BEES.** BEES keeps only what every language shares: the runtime, the BIFs, the wire, and the cross-language rules in the contract. |
| **D25** | TLS distribution in 1.0. | **Decided 2026-09-17: in 1.0 (B3).** The `tls` transport compatible with `inet_tls_dist` is the default when BEAM mode is enabled (inter-nodal-modes §4.5), so it ships with L1 and L2 and is in the 1.0 interoperability matrix. Spike S12 checks the compatibility profile alongside the TRUST profile. | Before this, the transport was both the default and a post-1.0 item. |
| **D26** | Configuration format. | **Decided 2026-09-17:** BEES's own settings (TRUST, BEAM mode, and later TEMPUS) are read at boot from a ~~`sys.config`~~ configuration file (now `bees.config`, see the amendment below) in Erlang term text, by BEES's own reader, whatever language the program is written in. **Amended 2026-11-06 (D37): the file is `bees.config`, not `sys.config`; BEES reads no `sys.config`.** **On the ESP32-S3, which has no filesystem, the configuration and everything it names (certificates, keys, the whitelist, the server pins, the cookie) are compiled into the application by the language compiler**, since how that is expressed varies by language. The compiler emits them as a generated Silica module, and BEES reads that module through the same interface it uses for the files. | Elixir releases already emit a `sys.config`; a Gleam or LFE program writes one by hand. The reader is BEES's, so no compiled code is needed before configuration is available. The contract fixes the generated module's shape (item 8 gains it). |
| **D27** | TLS 1.3 session resumption in TRUST. | **Open — decided on B1's latency numbers.** If allowed: single-use, short-lived tickets bound to the peer fingerprint, and still no 0-RTT (inter-nodal-modes §3.5). | The one decision the inter-nodal document cites that is not yet made. |
| **D28** | How compiled code learns that a node is down, in BEAM mode. | **Decided 2026-09-17: by sending to it.** A send to a pid or registered name on a node that cannot be reached, after the reconnection attempt OTP would also make, fails the sender with `noconnection`, or returns it from the result-returning variant (D2). BEES pushes no `nodedown` notification, and `monitor_node` and `net_kernel:monitor_nodes` are not provided (§5 of the ledger). Links crossing a lost connection still get `noconnection` (L2). | Compilers build anything monitor-like on top of this, for the languages that want it. The OTP side of a lost connection still sees its own `nodedown`. |
| **D29** | Platforms for 1.0. | **Amended 2026-11-10 (D40, D41): the NUCLEO-L476RG (bare metal) is also a TLS target, with Mbed TLS.**  **Decided 2026-09-17:** three hosted targets, **Apple Silicon, Linux AArch64 and Linux x86_64**, and one OS-free target, the **ESP32-S3**. Bare-metal AArch64 is dropped (S-27 withdrawn). The OS-free port reaches TCP/IP and TLS through the board's existing C libraries (lwIP under ESP-IDF, and a C TLS library, D6), wrapped as `dangerous_*` modules behind the native edge. BEES provides no HTTP. | Linux x86_64 needs a Silica emitter (S-32). |
| **D30** | Where BEAM atom literals live. | **Decided 2026-09-17: in one generated unit, `bees_atoms`, and nowhere else.** Silica's fixed point numbers atoms per compilation unit and only the number crosses a unit boundary (spike S2, SD-3), so a value is an atom everyone agrees on only if every literal is written in the same unit. `bees_config` collects the atoms from every module's manifest into a temporary list, generates `bees_atoms.silica` from it (accessors, `spelling`, `from_spelling`, `index`), deletes the list, and compiles that unit first so the others can `use` it. Every other unit, shim and compiled code alike, obtains atom values from the accessors and compares them with `==` or switches on `index(a)`; the runtime's 23 fixed atoms may still be written as literals anywhere. | Atoms stay Silica atoms in Silica's table, and BEES still has no atom table: `bees_atoms` is the atom lookup that §4.6 already planned, now also the only home of the literals. Separate `.o` files are kept. Costs: an accessor call per atom reference (nanoseconds; not an actor, which would cost a message), no atom patterns in `case` outside the unit, and stdlib callback atoms (`wbt_map`'s comparator results) remain per-unit. Rejected: one compilation unit for the whole program (no per-unit reclaim, no `module@fn`); a BEES atom table of integers. **2026-11-04:** Silica's parser rejects a `case` of 512 or more literal arms (E1069), so above 256 atoms `bees_config` splits `spelling`, `index` and `from_spelling` into helper functions that are tried in turn (trial `r02_many_atoms`, 700 atoms). The same tiering applies to the module table and `apply_fun` dispatch when they are generated. **2026-11-16 (to-silica request, evaluated):** `bees_config check` lets a unit OUTSIDE `src/` write the atoms its own manifest lists (`X.atoms` beside the real path of `X.silica`; guide A1.2). `FIXED_ATOMS` is never extended. The listed atoms are unit-private to X: X must not pass atom values to or from another unit (SD-3, D30). **User ruling 2026-11-16:** all nodes have every atom they will need at compile time (any use of an atom in code, a check for example, accomplishes this); nothing is created or learned at run time. **User ruling 2026-11-17: YES, the src/ restriction is lifted:** the manifest-listed allowance applies to ALL units, BEES units under `src/` included; `bees_atoms.silica` and stdlib units are still skipped, `FIXED_ATOMS` is still never extended, and the listed atoms stay unit-private (SD-3). |
| **D31** | Who lowers a send to a dead pid. | **Decided 2026-11-04: the language-to-Silica compiler, not BEES (class C, D4).** On the BEAM `Pid ! Msg` to a dead pid is a no-op. Silica's `cast` to an ended actor ends the sender (gap ledger S-34). How a compiler lowers `!` so the sender carries on is its own choice. BEES provides no send primitive for it and does not forbid `cast`. | BEES's part is to state the difference in the contract (item 3) so compilers know it, and to give the conformance kit a reference lowering if one is found. Silica's planned value-returning send (participate.md Q17 a) would be the simplest route when it exists. |
| **D32** | Whether BEES narrows Silica to the BEAM's limits. | **Decided 2026-11-04: no.** Where Silica is more flexible than the BEAM, or can report more about a crash (call stack, reason tag, agent type, supervisor, a `failure_reason` that is not an Erlang term), BEES exposes it and does not cut it down to what the BEAM offers. BEES adds BEAM behaviour only where Silica lacks it (§2), and compilers may use the extra. | Consequences: the exit hub and the BEES listener keep Silica's full report, not just an Erlang-style reason; the contract describes BEAM-compatible behaviour as the floor, not a ceiling. Compatibility modes (BEAM mode, D21) may still present the narrower BEAM view on the wire. |
| **D33** | Timers. | **Decided 2026-11-04: BEES provides no timer module (`bees_timer` is removed from the plan).** Silica provides `monotonic_time` (ns), `current_time` (ms), `send_after(delay_ms, target, msg) -> timer_ref` and `cancel_timer(timer_ref) -> :cancelled \| :not_found` (spec §22.14; delivered on all four targets, Silica trials `timers_addition`). Everything else Erlang timers need, a compiler can do with Silica's own constructs: a timeout message that carries a reference (`start_timer`'s `{timeout, TRef, Msg}`), and a remaining-time query as a deadline the compiler records from `monotonic_time` in its own state (`read_timer` likewise). | The ownership rule (§2): BEES includes only what a translation compiler cannot do itself. Rejected: a BEES deadline heap over a native clock (what `bees_timer` was for before Silica delivered timers). |
| **D34** | The underlying communication protocol. | **Decided 2026-11-04: it matches the BEAM and Erlang, for every mode, TRUST included, using only the latest version; encryption and authentication are TRUST's, not Erlang's.** **[AMENDED 2026-11-06 by D36: "for every mode, TRUST included" and "encryption and authentication are TRUST's, not Erlang's" are corrected. Both modes wrap ETF; BEAM mode uses the Erlang distribution protocol with Erlang's cookie authentication; TRUST is a separate implementation with SEMP's own wire and is not layered around the distribution protocol.]** BEES speaks the Erlang distribution protocol at its newest version (handshake version 6, with the flags OTP 28 makes mandatory, 4-byte-length framing, pass-through control messages such as `REG_SEND`, net ticks) and the External Term Format (ETF) for terms. Nothing older is spoken. BEES's own `trust/1` term encoding (D8) is withdrawn. **[Amended by D36: this applies to TRUST mode only, which is not built on the distribution protocol.] Security in TRUST mode is TRUST's**: mutual TLS 1.3 (ALPN `trust/1`), peers identified by the SHA-512 fingerprint of their certificate (D11), with the allowlists and `bees_ingress` on top. [Amended by D36: Erlang's cookie, challenge and MD5 digest **are** used in BEAM mode (N2); `inet_tls_dist` compatibility remains D25.] The MVP is BEES to BEES and carries no authentication until N2 (BEAM mode's cookie) and N4 (TRUST's TLS) land. | The layouts were read from the installed OTP 28 source (`dist_util.erl`, `dist.hrl`). Erlang/OTP 28 is installed here, so `erl` can generate ETF test vectors. [Amended by D36: interoperating with stock nodes is provided by BEAM mode, N2.] Discovery through EPMD is not in the MVP (D16). |
| **D35** | How the wire encoding and the carriers relate to Silica's transport design. | **Decided 2026-11-05: BEES leverages it.** Silica's branch `binary-transport-support` designs wire transport as part of the language: `Transportable` types with compiler-derived `encode`/`decode`, ETF as the first built-in `WireFormat`, 4-byte framing, and a credit-based carrier actor contract with a hosted `(:tcp)` carrier. The design is not implemented. When it lands, the typed message codec (the `.wire` manifest, `bees_wire_gen.py`, `bees_wire`) is the language's and BEES drops it; the carrier is the language's `(:tcp)`. BEES keeps the distribution layer above it (handshake, ticks, control messages, proxies, node table), foreign pids, the 2-byte handshake framing, and TRUST's TLS. Until then BEES's own code is an interim written to the same shapes (two functions per message, ETF bytes, the language's rejection atoms, the carrier actor contract). | See [silica-transport-alignment.md](silica-transport-alignment.md). Foreign actor references, the 2-byte handshake framing and TLS are BEES's own implementation, ruled 2026-11-05 not to be language features. **An any-type term is not supported by Silica; handling it is the language transpiler's job, not BEES's and not Silica's (ruled 2026-11-05). The `bees_term` to ETF codec M1b built (`bees_etf`, `bees_etf_term`) was therefore deleted.** Supersedes the scope ruling that wire encoding belongs to BEES, for typed messages only. |  **Update 2026-11-06 (verified read-only on `silica-999935`):** the design is now implemented: `encode((:etf), v)`, `decode((:etf), f)`, `wireframe`, the hosted `(:tcp)` carrier and `carrier@mtu` exist, so BEES's M1b codec, framing and M2 carrier become replaceable (N0.0, N1); the distribution layer, cookie digest, EPMD, node bookkeeping, foreign pid form, 2-byte handshake framing and TRUST stay BEES's. **Code ported 2026-11-09 (by reading only), built and run 2026-11-10 on silica-999926:** BEES's code now calls the language's transport as the design (re-read in full at `bf2e18a4a2`, 2026-11-09) specifies; what BEES keeps and what changed is tabulated at the top of silica-transport-alignment.md. The compiler pin (999935) predates the listener behaviour of 2026-11-09 and must move before the trials can run.
| **D36** | What the two modes are. | **Decided 2026-11-06 (user): BEAM mode and TRUST/SEMP mode are two separate implementations, both presented.** TRUST **cannot talk to a regular BEAM node** and is **not layered around the Erlang distribution protocol**. Both wrap ETF, though TRUST may not use all of it: SEMP's wire is a 4-byte length and one ETF map per frame, one CALL or CAST of an MFA per connection, mutual TLS 1.3, ALPN `trust/1`, peers identified by the SHA-512 of the certificate DER. **BEAM mode uses Erlang's own cookie authentication** (the version-6 challenge steps with MD5 and random bytes, which stock nodes require); **TRUST mode uses mutual TLS and the whitelist.** Amends D34 (marked there), D7 (one mode per node) and the earlier wording in mvp.md, inter-nodal-modes.md and silica-transport-alignment.md that TRUST wraps or "rides" the distribution stream. D8 stays withdrawn only in the sense that TRUST's frames are ETF maps. **Two further user rulings, same date, are part of the required design (not yet shown to work for carrier bytes):** every encode and decode between typed values and transport bytes happens in the `sequence` of a `sequence ... produces pure ... end` block (so no tainted value is sent or received across an actor boundary or by a cast), and a connection has exactly one **send actor** and one separate **receive actor** (mvp.md 3.3 and 4; tasks N0.0 and N0.1). | The earlier D34 wording was the parent's reading, corrected by the user. What exists: M3 to M5, BEAM mode's wire without the digest. What does not exist: the digest, EPMD, any TRUST code, the configuration reader. The conversion rule: the language's `encode`/`decode((:etf), ...)` exist on `silica-999935` (SD-32 resolved) and its own demo calls them inside `sequence ... produces pure`; M0 (S8) rejected only a hand-written rebuild (E2100); whether `decode` passes the taint checker on bytes from a carrier in BEES's receive-actor shape is **unproven and untested**; N0.1 is the trial, N0.0 the port. |
| **D37** | The BEES configuration file. | **Decided 2026-11-06 (user): the options SEMP lists live in a configuration file that is part of BEES itself, with the choice between the two modes in it. Designed here: `bees.config`** ([bees-config-file.md](bees-config-file.md)): Erlang term text read by BEES's own small reader (D26), embedded at build time on targets without a file system; top-level `mode` (`beam` or `trust`, one per node for now, **default `trust`, ruled by the user 2026-11-06, D39**), `node`, `beam` and `trust` sections carrying every SEMP option with name, default and bounds; fail-fast validation, no clamping; the manifest lines (`node`, `creation`, `timing`, `peer`, `remote`, `local`) stay the build-time schema; **replaces `sys.config`** (D26 amended). **A design: nothing is implemented; N0 builds it.** | SEMP has no command-line options, only `sys.config` keys; BEES has none either. Where SEMP's sources disagree about an option the file settles it and lists the disagreement (bees-config-file.md section 8). **Status 2026-11-23:** no longer only a design: `bees.config` is built and read at build time and compiled in (N0.2, N1); reading it at boot is NOT built. |
| **D38** | The order of the next stage, and the TLS engine. | **Decided 2026-11-06 (user, on the parent's suggestion):** (1) groundwork both modes need: the conversion-form trial, then `bees.config` and its reader (**N0**), a transport that is not loopback-only and larger frame limits (**N1**), and the real receive step, which stays blocked on decode/recreate in a compiler binary (SD-32); (2) BEAM mode: cookie digest, EPMD, SEND to a pid, ticks, links as far as feasible, a live test against `erl -sname` (**N2**); (3) TRUST logic over plaintext loopback (**N3**); (4) in parallel with 2 and 3, a user decision on a TLS library and engine (S12) (**N4.0**); (5) TRUST over TLS (**N4.1**), then windowed multiplexing (**N5**). **The no-downloads rule blocks any TLS engine: nothing in N4 beyond the decision itself starts without the user's explicit approval, which is to be recorded as a decision row.** | Dependency rows in [dependency-graph.md](dependency-graph.md). N2 and N3 need only N0 and N1. |

## 7. Top risks

| Risk | Effect | Mitigation |
| --- | --- | --- |
| No external compiler is ready when the shim is. | I3 and 1.0 slip, and the shim is validated only by hand-written lowerings. | Publish contract v0 at Stage 0; the conformance kit makes a compiler's first steps cheap; the reference lowerings keep BEES testable on its own. |
| The contract underspecifies something two compilers then do differently. | Code compiled by different compilers cannot interoperate. | Cross-language rules in T1; the conformance kit includes cross-language programs; the contract is versioned. |
| Silica's memory model keeps changing (chunk 15 phases beyond phase 2 are on an unmerged branch). | Value shapes and message rules in compiled code and in `bees_term` need rework. | Keep every value shape in generated code (`tools/gen_bees_term.py`); re-run the trial tree on every compiler bump. |
| Track S items slip or are declined (S-5 above all; then S-26 and S-28 for A2, S-2, S-15, S-6 and S-11, S-24 for the ESP32-S3, and S-32 for Linux x86_64). | Stage 1, A1, A2, A6 and conformance stall. | File them early with failing trials, in the order §3 gives, and offer to implement them. For S-6, spike S3's numbers say how many actors per carrier thread Silica's scheduler must reach, and spike S11's balancer is the first consumer of it. |
| Byte handling through lookups is too slow (a 256-way `case` per byte; float encode and decode). | Binary-heavy code and ETF run slowly. | Spike S5 measures before A1; each compiler chooses its own lowering; BEES tunes its own codecs. |
| Balancing only through `migrate_actor()` is too coarse: the runtime gives no load data, and a move takes effect only at a dispatch boundary. | A6 cannot even out load well enough. | Spike S11 measures before A6 starts. BEES keeps its own per-process work counts, and asks Silica for scheduler statistics if they prove necessary. |
| A defect in `bees_ingress`. | Remote input reaches processes unvalidated. | One gate, no bypass, kept small, fuzzed per validator, inside the external review. |
| **Re-creation (S-5) is late, or narrower than BEES's FFI flows need.** This is the critical path: every value the native edge returns waits on it. | No real network traffic, so Track B stays on the loopback transport; A3 has no clock, hashes or random bytes; A5 has no file contents, DNS or transports. | S-5 is the first Track S item filed, in Stage 0, with spike S8's shapes, and Stage 0 offers to implement it. Until it lands: the protocol layers move over the loopback transport, and edge results are used only inside their handlers. |  **Update 2026-11-06: `decode((:etf), ...)` is callable on `silica-999935`; what remains is the taint check on carrier bytes (N0.1) and BEES's port (N0.0).**
| Silent miscompilation in the Silica compiler, amplified by the volume of generated code. | Wrong answers even with green trials. | Differential testing against a reference BEAM; minimize any reproducer to a Silica trial immediately; pin compiler generations. |
| OTP semantics drift. | BIFs diverge from newer OTP releases. | D14 pins one release; the interop matrix is re-run for each new OTP release. |
| **D39** | Six user rulings on `bees.config`, limits, whitelist, trials and the listen address. | **Decided 2026-11-06 (user).** **R1** "The frame and argument caps are to be the same as BEAM": in both modes the configurable caps default to, and are bounded by, what BEAM/Erlang distribution allows (4-byte packet length, up to 4294967295 bytes; established against the installed `erl`, each figure marked checked or argued: bees-config-file.md section 5.4); BEES's M1b/M3 limits (4 KiB frame, depth 16, 256 elements, 1024-byte binaries) are current implementation limits, below BEAM's, a known gap closed in N1. **R2** a missing or unreadable configured whitelist file in TRUST mode is always a loud boot error, never a silent standalone run (SEMP's reference runs silently; BEES does not); tested in N3. **R3** the default mode is `trust` (ruled, not merely chosen). **R4** `beam.auth none` stays as a loopback-only test setting so the M3 to M5 trials keep their goldens; when cookies exist (N2) the trials move to cookies; TRUST gets trials similar to M3/M4 (scenario set, unlisted peer, request before the token, hostile frame, node stopped, rate and memory), first over plaintext loopback with the stand-in fingerprint (N3), later over TLS (N4). **R5** the test-only stand-in for the peer's certificate fingerprint (a 64-byte value supplied at connect) is acceptable until TLS exists and must be marked test-only in code comments, documents and a banner. **R6** trials use `127.0.0.1` as the listen address; BEES's code and the reader have **no built-in default** for `listen_address`, which must be given in `bees.config` (a missing one fails validation in both modes). The option the user called "drain" is `session.drain_ms`. **Open, not decided: under discussion with the user: how TRUST's `args` and result (any-type terms in SEMP) are handled.** | Amends D37 (default `trust` is now ruled; the `listen_address` default of 127.0.0.1 is withdrawn) and the N1 to N4 rows of mvp.md. Any-type terms are not BEES's job (ruled 2026-11-05). |
| **D40** | The TLS engine per platform. | **Decided 2026-11-10 (user): OpenSSL on macOS and the other Apple platforms (random source: the platform's system CSPRNG) and on Linux (the Linux kernel CSPRNG); Mbed TLS on the NUCLEO-L476RG, bare metal (the STM32L476RG hardware RNG) and on the ESP32-S3, bare metal (the hardware RNG with its physical entropy source enabled).** This **replaces D6's rustls** on the hosted targets and settles D6's open ESP32-S3 question in favour of Mbed TLS; it also adds the NUCLEO-L476RG as a TLS target. **Still open:** (1) the user's approval of what may be fetched, vendored or built to get OpenSSL and Mbed TLS (the no-downloads rule stands until then; macOS's bundled TLS library is not OpenSSL); (2) TRUST's profile needs X25519MLKEM768 (spike S12 R3), checked 2026-11-10: **OpenSSL has it from 3.5.0, minimum stated as the latest, 4.1.0; no Mbed TLS release (to 4.2.0) was found to have it**, so the two boards cannot meet the profile today, a user decision (see [contract/what-is-required-to-use.md](../contract/what-is-required-to-use.md)); (3) the platform-list text of D29 does not yet name the NUCLEO-L476RG. N4.1 starts only after (1). **Status 2026-11-23:** OpenSSL is built in and used on the hosted targets; Mbed TLS on the boards is not built. |
| **D41** | X25519MLKEM768 relaxed on the two boards. | **Decided 2026-11-10 (user): the X25519MLKEM768 requirement is relaxed for the NUCLEO-L476RG and the ESP32-S3.** Mbed TLS (D40) has no release with it, so the boards use classical **X25519** key exchange in TLS 1.3, all other profile rules unchanged. Hosted platforms keep X25519MLKEM768. **Open:** a hosted node's TRUST profile refuses classical-only peers, so a board cannot connect to it unless the hosted side accepts X25519 for configured board peers; the user has not ruled on that. The relaxation should be revisited when Mbed TLS adds the group. |
| **D42** | Host-name resolution for the transport. | **Decided 2026-11-12 (user); 2026-11-17 (user, Option 1): ONE resolver, the N1 one, with everything of the S14 resolver folded in ([spikes/S14-name-resolution.md](spikes/S14-name-resolution.md)).** A host name in `bees.config` or a TRUST call is resolved by BEES before the language's `(:tcp)` carrier is opened, because the carrier takes only an IPv4 literal. **STATED GOAL (kept): resolution moves fully to Silica; the system resolver is an interim to be replaced by a Silica implementation with no C of BEES's own. Silica must offer first: IPv6 literal dialing (SR-2) and a resolver-capable transport (a `(:udp)` carrier a DNS stub can use, or a resolver in the language's standard library).** (1) **The system resolver first** (`getaddrinfo` in the worker `dangerous_bees_resolve@rslv`; contract: reasons nxdomain, no_address, temporary, bad_name, failed; a tag echoed so a late answer is dropped; the owner holds the budget, the node's dial budget `open_ms`; the answer screened by the one filter `bees_addr`); several addresses are tried one per dial attempt on a fresh carrier (redial takes the next, SD-39 holds); the staggered dial actor `dlr` is not built (S14 "What is left"). (2) **IPv6 is "not built yet"**: an IPv6 literal is a boot error in the config reader until the language's carrier supports IPv6. (3) **TRUST's certificate pin is keyed by the name when a name is used, and by the IP when it is not** (not built; no TRUST node dials a name yet). Loopback-only rules apply to the resolved address, never to the name. | The carrier cannot take a name; resolving in BEES keeps Silica unchanged and the existing transport behaviours unchanged. Two resolvers were one too many: the wired one stays. |
| **D43** | Peer trust in TRUST's TLS: pins only (N4-1). | **Decided 2026-11-16 (user): trust is the SHA-512 pin of the peer certificate's DER (D11) plus the whitelist; `cacertfile` becomes optional and a chain is no longer required.** Matches Silica's mTLS example and the identity design; no CA is needed on boards. **Built 2026-11-16:** `cacertfile` is optional in `tls_opts` (`certfile` and `keyfile` stay required; bees-config-file.md 5.3). With none, no chain is verified (the engine accepts any issuer, a self-signed certificate, and dates are not checked) and the pin and whitelist decide; with one, the chain is verified against it as before. The boot summary says `pins only, no cacertfile` or `chain also verified against cacertfile`. Trials: node q (self-signed w.pem, no CA on either side) calls node a, the refusals trial's `another CA` and `expired` cases are now whitelist refusals, the engine selftest has the no-CA cases. |
| **D44** | Hosted nodes and classical X25519 (D41's open consequence). | **Decided 2026-11-16 (user): per-peer opt-in.** A hosted node stays X25519MLKEM768-only except for a peer whose whitelist entry is marked classical-allowed; boards can then connect, and nothing else is weakened. **Built 2026-11-16:** the marker is the `bees.config` option `classical_allowed_certs` (a list of whitelist certificate names; SEMP's whitelist file is unchanged). When it is empty the engine offers X25519MLKEM768 only, as before. When not, the engine offers `X25519MLKEM768:X25519` (a server prefers the hybrid) and `dangerous_bees_tls@ttls` reads the negotiated group and the peer's SHA-512 right after the handshake and refuses a classical connection whose peer is not a marked entry (audit `tls_group_refused`), before any TRUST byte is read. Trials: refusals cases 3, 11, 12, 13 and the engine selftest. Both roles use the whitelist (a client accepting a classical server needs that server's certificate in its whitelist, marked). Not trialed: a classical peer through a full TRUST call (only the handshake and the first-frame timeout). |
| **D45** | Carrier credit while SD-43 is open. | **Decided 2026-11-16 (user): keep one-at-a-time credit.** The TLS rate stays about 40 calls per second; revisit when Silica fixes SD-43 (silica-defects.md). |
| **D46** | Where an application's configuration is read from at run time. | **Decided 2026-11-18 (user): the local persistent storage of transport, the `(:store)` carrier, and no C file read.** Silica rejected the request to make the store a reader of foreign files (request B2) and proposed a native file read instead; the user ruled against the native read. The application declares the store (`carried_on <name>: (:store) (:backing, "<path>.sildat", <capacity>, <retention>)`, path and capacity are build-time literals of the application), replays it and passes each record through `decode((:etf), ...)`. The contract for the configuration record is the ETF wire contract of the `(:etf)` format as storage carries it: the packer writes the configuration as the ETF term the store would hold, in the store's record form. Details: bees-config-file.md section 12. **Status 2026-12-04 (config-passed-in step 6):** the reader is application-side, in `examples/config_reader`; BEES takes typed records through `beam_start` and `trust_start` and checks them itself. |
| **D47** | Decode limits when the frame and argument caps are run-time configuration (Silica rejected run-time `decode` limits, request B1). | **Decided 2026-11-18 (user): option A, one literal ceiling, as a maximum.** Every generated `decode` carries a fixed literal limit, BEAM's packet maximum 4294967295; that literal is the most BEES will ever decode and the most a configuration may ask for. The configured cap (`frame_size_max`, `trust.args_len_max`), which may only be at or below the ceiling, is enforced at run time by `wireframe@unframe` before `decode` sees the bytes; a term cannot be larger than its frame. No tiers. Details: bees-config-file.md section 12. Not built; today the generators still write the configured value into the literal. **Status 2026-12-04:** decode limits are one literal ceiling each. The frame cap is checked at run time from the record. TRUST's `args_len_max` and `term_depth_max` come from the program's `.trust` manifest at build time (config-passed-in 5f). |
| **D48** | Where a node's audit and telemetry lines go (fuzzer finding F1-7: a node whose standard output is not drained stops serving, because `println` blocks). | **Decided 2026-11-19 (user): logs go through the local storage transport, not standard output.** BEES sends its lines by cast to one logging actor that the application supplies; the standard sink is a `(:store)` carrier the application declares, and the application chooses the medium, the capacity and the retention type (`:ring` circular, `:stop`, `:trim`, or another the carrier offers). A sender never blocks. The logging actor keeps a bounded backlog; a line that is refused (store full under `:stop` or `:trim`, no credit) or that exceeds the backlog bound is dropped, counted, and the count is reported. An application may still supply a standard-output sink (trials do). Needed with it: a reader tool for the store's record format, a sync setting, and the logging actor kept off the request workers' carriers (SD-47). Not built; planned with the store-carrier configuration work (D46). |
| D49 | bees_gen: how compiled code calls an OTP gen_server, and how one gen_server name reaches its two halves (D5). | Decided 2026-11-24 (user). (1) Outbound calls are cast and cast back: Silica has no deferred reply, so no actor can hold a Silica call open while it waits for a frame. The caller casts (:call, Tag, TimeoutMs, Request) to <name>_call; the answer is cast to a reply name the manifest declares, as (:reply, Tag, Reply) or (:failed, Tag, timeout | noconnection | max_inflight | too_large). A compiler lowers gen_server:call as a send and a receive. (2) One name, two halves: the cast half is registered as <name> and is what the name and its pid denote; the call half is registered as <name>_call; a $gen_call goes to the call half, a $gen_cast and a plain message to the cast half. This fixes contract item 5 for compilers. See inter-nodal-modes 4.7. |
| **D50** | PQC target policy (PQC plan P-1). | **Decided 2026-12-07 (user): post-quantum by default, with CNSA 2.0 available as a selectable profile** (option (b) of P-1). BEES does not target National Security Systems, so no LMS/XMSS from an HSM is required, ChaCha20 may stay in the default, and the 1.0 default may stay `semp_default` (the default switch of Phase 4 may come after 1.0). The CNSA profiles (`cnsa2`, `cnsa2_hybrid`, `cnsa1`) are built as choices (D51). Settles the severity of gap-analysis G-1 and G-2 for the default profile. |
| **D51** | TLS profile model (PQC plan P-2; gap A2-1). | **Narrowed 2026-12-10 by D58: applies to BEAM mode only (`beam_default`, `cnsa1`); SEMP has no TLS.** **Proposed 2026-12-07, awaiting the user's approval** ([crypto-agility.md](crypto-agility.md) Part A). Each mode's configuration record gains a checked `tls_profile` string; the engine reads its groups, suites, signature algorithms and security level from one table row instead of literals in `make_ctx`. Closed set: `semp_default` (TRUST, TEMPUS; today), `cnsa2` (`MLKEM1024`, AES-256-GCM, `mldsa87`), `cnsa2_hybrid` (`SecP384r1MLKEM1024`, AES-256-GCM, `mldsa87`), `cnsa1` (TRUST and BEAM; `secp384r1`, ECDSA P-384, RSA ≥ 3072), `beam_default` (BEAM; today's profile 16). D44's marker keeps its meaning in every TRUST profile; under the CNSA profiles a marked peer adds `secp384r1` and `ecdsa_secp384r1_sha384`, not `X25519`. BEAM mode gets PQ rows only when Erlang/OTP supports them. |
| **D52** | TEMPUS algorithm agility (PQC plan P-3; gaps A4-3, A3-2). | **Superseded 2026-12-10 by D58** (TEMPUS identities become ML-KEM-1024 keys, the producer key ML-DSA-87; [semp-pqnoise.md](semp-pqnoise.md) §4). Was: **Proposed 2026-12-07, awaiting the user's approval** ([crypto-agility.md](crypto-agility.md) Part B). No `alg` field anywhere on the wire: `pub` becomes the identity key's SPKI DER (44 bytes Ed25519, 2614 bytes ML-DSA-87), `peer_id` the SHA-512 of the SPKI; the producer key's algorithm comes from configuration (`{kid, alg, pub}`); the token gains a 2-byte signature length; `pop_response.sig` is the signer's algorithm's length; `advert.ver` 2. Bounds: token up to 8192 bytes, frame ceiling 1048576, native `MSG_MAX` 16384. Built in step 1.1 with Ed25519 only; ML-DSA-87 added in step 2.3. |
| **D53** | Release signing (PQC plan P-4; gap A4-4). | **Decided 2026-12-07 (user): ML-DSA-87, with the key on a dedicated offline release machine held by the owner.** CI builds the archive and publishes SHA-512 digests; the owner signs on the offline machine and uploads the signature. The key never lives on GitHub Actions runners. The first signed release uses this algorithm and custody, so users pin a key that does not change. The verification key and procedure are published with that release (step 1.7). LMS from an HSM is not needed under D50. |
| **D54** | Board cryptography roadmap (PQC plan P-5; gap A5-2). | **Narrowed 2026-12-10 by D58: SEMP on boards uses PQC_encrypt, so Mbed TLS matters only for BEAM mode on a board, which is not planned.** **Decided 2026-12-07 (user): the boards stay on Mbed TLS (wolfSSL is ruled out for licensing, owner's ruling 2026-12-04), and the boards do not verify signatures on the device for now** (no LMS verifier; revisit if a firmware-update path is added). A formal inquiry ([draft](mbedtls-pqc-inquiry.md), sent by the owner) goes to the Mbed TLS / TF-PSA-Crypto maintainers for ML-KEM, ML-DSA and Ed25519 roadmap dates, the answer is recorded here, and it is reviewed on a set date. Until Mbed TLS ships ML-KEM, D41 and D44 stay. |
| **D55** | Who owns BEES's cryptography (PQC plan P-6; gap A5-5). | **Decided 2026-12-03 (user), recorded 2026-12-07: BEES owns all of its cryptography, post-quantum included.** BEES defines, implements and maintains its TLS profiles and every algorithm it uses, through its native edge over the TLS library the programmer installs; no step waits on Silica. inter-nodal-modes.md §3.2 no longer adopts Silica's `tls_quantum_safe_future.md` profile, and gap-ledger S-13 (Silica TLS intrinsics replacing the native edge) is withdrawn. S-14 (constant-time comparison and zeroization inside Silica) is unaffected: it is a language property, not cryptography Silica provides. |
| **D56** | BEAM-mode defaults (PQC plan P-7; gaps A6-2, A6-3, A5-3). | **Decided 2026-12-07 (user): add per-peer classical opt-in for BEAM mode as a stricter setting; keep plaintext `transport tcp` allowed off loopback.** Under `transport tls`, a new BEAM setting chooses between today's rule (classical `X25519` accepted from any verified peer, the default, because stock OTP 27 and 28 cannot negotiate the hybrid) and a list of peer certificate fingerprints (SHA-512 of the DER) that alone may use a classical group, refused after the handshake for any other peer as D44 does for TRUST. Plaintext `tcp` off loopback stays allowed and is tracked in the mitigation plan (POA&M) with the `link_plaintext` audit line (step 1.3); gap A6-3 stays open by this decision. |
| **D57** | The cryptographic inventory (PQC plan P-8; gaps A1-1, A1-2, A1-3). | **Decided 2026-12-07: `contract/cbom.cdx.json` and `contract/cryptography.md` are the inventory**, committed in PR #7, updated in the same commit as any change to a cryptographic item. Exposure and data-lifetime flags are added (cryptography.md §8). **Open:** the owner of each surface (cryptography.md §7), and the `tools/` check that compares the CBOM with the native TLS and TEMPUS code. |
| **D58** | How SEMP (TRUST and TEMPUS) uses post-quantum cryptography. | **Decided 2026-12-10 (user): TRUST and TEMPUS stop using TLS and run over PQNoise sessions built from PQC_encrypt** (pure Silica: ML-KEM-1024, ML-DSA-87, AES-256-GCM, SHA-384/512); **BEAM mode keeps OpenSSL TLS** for Erlang/OTP interoperability. Identities become ML-KEM-1024 keys (FP and `peer_id` = SHA-512 of the public key), TEMPUS producer tokens ML-DSA-87, TEMPUS proof of possession is replaced by the handshake. Design, plan and open questions: [semp-pqnoise.md](semp-pqnoise.md); plain-language explanation: [documents/pqnoise.md](../documents/pqnoise.md). Narrows D40, D41, D44, D51, D54 to BEAM mode and supersedes D52 (semp-pqnoise.md §9). |
