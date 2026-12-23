# BEES sources

- `shim/` — the on-node shim (Track A): `bees_*.silica` units. Every module basename starts with
  `bees_` (roadmap §4.8). `bees_tcp_edge.part` is the carrier edge pasted into a node program's `dangerous_` root unit
  (`carrier_new()`: the Silica stdlib's `dangerous_tcp_carrier`); `bees_node_edge.part` is the node's startup pasted into the
  root unit of every node program (`net_launch`, `net_start`, `net_raw_writer`, `net_send_raw`), because the functions of a
  `dangerous_` unit such as `dangerous_bees_net` may be called only from an FFI worker (E4042).
  `bees_place` (A6, 2026-11-22) is the balancer: the BEAM's balance check (migration limit = the average run-queue length,
  migration paths from the fullest core to the emptiest) done with `migrate_actor`, the same code OS-hosted (between carrier
  threads) and on a raw board (between cores). One call-only run-queue actor per core counts the balanced processes that
  report to it; a cast-only coordinator reads them and hands out the paths; a balanced process keeps its rq and one int64 in
  its state and calls `turn/2` once per dispatch, and is moved when it next reports. A process that never calls `turn/2` is
  never moved. Not built: work stealing, compaction of load, a limit per priority. Trials `a06_place` (the pure check; eight
  processes put on core 0 end two per core and stay so); `examples/esp32s3_balance` runs it on the board against a control.
- `inter_nodal/` — the auth-none node of M3 and BEAM-mode distribution (Track B; TRUST is in `trust/`, below). `dangerous_bees_net` (the receive, send and listen actors over the
  language's `(:tcp)` carrier; `dangerous_` because it holds the carrier as a `dangerous_actor_ref`, E4026), `bees_dist` (the handshake and `REG_SEND` layouts over strings), `bees_ingress` (audit).
  `bees_wire` is the M1b typed codec, kept for the `m1_wire_*` trials and the oracle; node programs encode with the
  language's `encode`/`decode` through the generated `bees_msgs`.
- There is no `src/contracts/`: the Silica side of the target contract, the reference lowerings that compile and run, is
  the trial `trials/s09_reference_lowerings`, and the contract's conformance programs are in `contract/conformance/`.

Units are compiled only through trial leaves: a leaf's `lib/` holds symlinks to the units it
exercises, and `make integrate` at the root builds and runs everything (see `tools/trial.mk`).
- `trust/` — TRUST mode (N3; SEMP's wire, frames named `trust/1`). Its own implementation (D36): `bees_trust_frame` (the map
  frame: structural check, the language's `decode`/`encode` per value), `bees_trust_guard` (the forbidden guard),
  `bees_trust_work` (the per-request worker), `dangerous_bees_trust` (listen, receive and send actors, the per-fingerprint and
  per-server actors, the client), `dangerous_bees_trust_edge` and `dangerous_bees_trust_native` (random bytes and the
  constant-time compare, over `native/trust/silica_bees_trust.c`). The node's startup is `shim/bees_trust_node.part`;
  `tools/bees_config_trust.py` (the TRUST half of the `bees.config` reader) and `tools/bees_trust_gen.py` (the MFA table, the
  root units) generate the rest. See development-plan/spikes/N3-trust.md.
  **The transport is a PQNoise pqKK session, always (roadmap D60, built 2026-12-22)**: `bees_pq_link` (the session link
  `plink`, with its helper and the node's slot keeper: it owns the language's `(:tcp)` carrier, runs
  Noise_pqKK_MLKEM1024_AESGCM_SHA512 with the prologue `trust/2` through PQC_encrypt's session actor, calls no C, and speaks
  the carrier contract upward, so the N3 actors use it as a carrier; a server's connection gets the peer's fingerprint, the
  SHA-512 of its ML-KEM-1024 public key, as the first 64 bytes) and `dangerous_bees_pq_net` (the listeners and the dialer,
  which start carriers: `pql`, `pqd`, and `pqn`, the listener of a TRUST node and, as a pqIK responder, of a TEMPUS node).
  Both are written by `tools/bees_pq_gen.py` from their `.silica.in` files, as is `shim/bees_trust_link_pq.part` (from its
  `.part.in`), the link part `tools/bees_trust_gen.py` pastes into the root unit of every TRUST node. There is no
  certificate and no OpenSSL in a TRUST node. See development-plan/semp-pqnoise.md, sections 14.5 to 14.12, and
  contract/cryptography.md.
  **Sessions (N5, windowed multiplexing):** `bees_trust_mux_frame` (the frames sessions add), `dangerous_bees_trust_mux.silica.in`
  (the session actors, expanded into a program's `lib/` by `tools/bees_trust_mux_gen.py`) and `shim/bees_trust_mux.part`. See
  development-plan/spikes/N5-multiplexing.md.
  **History, removed by D60 (2026-12-22).** N3 ran over a plaintext loopback link with a test-only stand-in for the
  certificate fingerprint. N4.1 (2026-11-12) put TRUST over mutual TLS 1.3 (ALPN `trust/1`, X25519MLKEM768, certificates,
  the pin as the SHA-512 of the peer certificate's DER, D11; D43 and D44 ruled on the chain and on classical-only peers):
  the link unit `dangerous_bees_tls` and the parts `bees_trust_link_tls.part` and `bees_trust_link_plain.part`. All three are
  gone, with the setting `plaintext_test_only` (`tools/bees_conf.py` refuses it) and the TRUST profile of the TLS engine.
  What is left of N4.1 is `trust/dangerous_bees_tls_native`, the bindings of `native/tls/silica_bees_tls.c` (a thin C shim
  over the programmer-installed OpenSSL, 4.1.0 or later with no exception: a compile-time `#error`, a `native/Makefile`
  refusal naming the version found, and a run-time refusal in the link; memory buffers only). It keeps its place in
  `trust/` but serves BEAM mode alone: the engine has one profile, 16 (BEAM distribution), and its only caller is
  `inter_nodal/dangerous_beam_tls`. See development-plan/spikes/N4-silica-mtls-example.md for the TLS link as it was.
  **Since Silica commit 71009f96f8** the language's carriers end with their link and a write to a gone peer is a failed write,
  not SIGPIPE (SD-42 resolved): TRUST no longer removes closed carriers with `remove_actor`, and after a carrier's `:link_down`
  nothing casts to it (a cast to an ended carrier ends the sender, SD-43).
- `tempus/` — TEMPUS mode (T0 to T9; development-plan/tempus-design.md, and development-plan/semp-pqnoise.md 14.12 where
  the two differ: the design was written for `tempus/1` over TLS). `tempus/2` runs over a PQNoise pqIK session, the same
  session link as TRUST's (`trust/bees_pq_link`, prologue `tempus/2`); identities are ML-KEM-1024 keys, tokens are signed
  with ML-DSA-87, and the hash and the signature check are asked of PQC_encrypt (its hasher and signer actors) through
  `bees_tempus_pq`. TEMPUS has no native code of its own: the edge over OpenSSL's Ed25519 and SHA-512 (`native/tempus`) and
  TEMPUS over TLS were removed by D60 (2026-12-22). Units: `bees_tempus_view` (the Cyclon view, pure), `bees_tempus_store`
  and `bees_tempus_store_actor` (one store), `bees_tempus_frame` (the frames), `bees_tempus_admit` (admission without a key
  operation), `dangerous_bees_tempus_conn` (one connection), `dangerous_bees_tempus_draws` (draws and the clock),
  `bees_tempus_bridge` (the table actor of a bridge and of a node that serves calls), `bees_tempus_node.silica.in` (what
  stands between the node actor and its stores; `tools/bees_tempus_gen.py unit` writes the unit a program compiles). Parts
  pasted by `tools/bees_tempus_gen.py`: `bees_tempus_link.part` (written by `tools/bees_pq_gen.py` from its `.part.in`),
  `bees_tempus_node.part`, `bees_tempus_serve.part`, `bees_tempus_bridge.part`.
- `tempus_test/` — the TEMPUS test unit (`bees_tempus_test`, the clock and timers of an externally driven node). Only test
  programs list it; it is no part of the library (ruling OQ-20).

BEAM mode (N2, a separate implementation, D36): `inter_nodal/dangerous_beam_net` (the node with Erlang's cookie handshake,
EPMD and the control messages of a stock node; M3's `dangerous_bees_net` stays the auth-none node), `inter_nodal/beam_dist`
(the layouts), `inter_nodal/dangerous_beam_auth` and `dangerous_beam_auth_ffi` (the cookie worker over
`native/src/silica_bees_beam.c`; its random bytes and MD5 come from the platform interface `native/bees_platform.h`, implemented in `native/macos/` with CommonCrypto), and `shim/beam_node_edge.part` (the startup, passed to
`tools/bees_edge_gen.py` as the first role file). The beam half of the `bees.config` reader is `tools/bees_config_beam.py`.
bees_gen (B3, 2026-11-24; development-plan/inter-nodal-modes.md 4.7, roadmap D49): OTP's gen call and cast protocol on the wire, in
both directions. `inter_nodal/beam_dist` reads and writes `{'$gen_call', {From, Tag}, Request}`, `{'$gen_cast', Msg}`, the answer
`{Tag, Reply}` and the reference BEES tags its own calls with; `dangerous_beam_net` hands a `$gen_call` for a local gen_server to a
per-request worker, unwraps a `$gen_cast`, and passes an answer to one of this node's calls to that name's pending table. The
per-name actors are generated into `beam_peers` by `tools/bees_config_beam.py` from the manifest's gen lines. Outbound calls are cast
and cast back. Trial `n2_gen` runs it against a stock node.

`bees.config` (N0.2): the ONE reader is `tools/bees_conf.py` (a BUILD-TIME STAND-IN for the boot-time reader the design asks for:
Silica cannot read a file at boot; development-plan/bees-config-file.md section 11). `tools/bees_config_beam.py`,
`tools/bees_config_trust.py` and `tools/bees_config.py generate --config` only generate units from its verdict.

N1, addresses: `shim/dangerous_bees_resolve_native.silica` and `shim/dangerous_bees_resolve.silica` (the resolver worker over
`native/src/silica_bees_resolve.c`, getaddrinfo, because the language's `(:tcp)` carrier dials IPv4 literals only),
`shim/bees_resolve_edge.part` (pasted by `tools/bees_edge_gen.py --resolve`: a dialer whose host is a name resolves it first) and
`shim/bees_resolve_none.part` (the stub every other node program gets), `shim/bees_addr.silica` (the pure ONE filter of a resolver answer: dotted-quad parsing, the drop rules, repeats before the loopback rule, the loopback rule, IPv6 detection, the answer text) and `shim/dangerous_bees_resolve_stub*.silica` (the resolver's build-time TEST STUB, `bees_edge_gen.py --resolve-stub`: fixed answers for a few names, used by trials/n1_addr). This is BEES's ONE host-name resolver (the S14 one was folded into it, 2026-11-17: development-plan/spikes/S14-name-resolution.md). **Stated goal (D42): it is to be replaced by a Silica implementation, with no C of BEES's own, once the language offers IPv6 literal dialing (SR-2) and a resolver-capable transport.** See development-plan/spikes/N1-addresses-and-limits.md.

`config/` holds BEES's checks of the typed records an application passes to `beam_start` and `trust_start`
(`bees_check_beam`, `bees_check_trust`, `bees_beam_conf`, `bees_trust_values`). The readers that fill a record from the
`(:store)` carrier are not BEES's. They are an application's example in `examples/config_reader` (config-passed-in step 6).
