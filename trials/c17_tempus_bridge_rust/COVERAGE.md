# Coverage of the behaviour list (design 16.2) by the client half of the Rust extension

This document describes `tempus/2` since 2026-12-22 (roadmap D60; `development-plan/semp-pqnoise.md` section 14.12):
a connection is a PQNoise session dialed to a key, there is no TLS and no certificate, and the session is the proof of
possession. Row 26 of the list was written for TLS; what stands in its place is said in that row.

The client half of the Rust extension is the crate `example_tempus_clients/rust/lib/tempus` (its modules outside
`node`), driven through its command line `tempus-client`. Three trials run it against real nodes, and each has
recorded outputs for a Mac with Apple Silicon:

- `trials/c14_tempus_rust`: steps N0 to N19 (node N, a test node), P0 to P5 (node P, which reads the machine's clock),
  X0, X1 and X2 (against the Python test support, with no node).
- `trials/c15_tempus_node_rust`: steps K1 to K16, against the Silica sentinel S and the Silica edge E of that trial.
  Recorded as `client`.
- `trials/c17_tempus_bridge_rust` (this directory): steps A to H, against the bridges B1 and B2 and the TRUST node T.
  Recorded as `rust`.

"Client" in the last column means the Rust client sees the result on the wire and the trial checks its line. "Node"
means the result is read from the node's own recorded output, because no frame shows it (ruling NQ-1). The Rust
client has no function that misbehaves on purpose and builds no test-only frame. Where a row needs a tick or a clock
reading, the trial tool sends that frame with the Python test support, and the Rust client is the peer that the
node then dials or answers. Where a row needs a wrong frame, the Rust client can only send bytes another program
wrote (`raw HEX`).

| Row | Behaviour | Rust trial and step | Result observed |
| --- | --- | --- | --- |
| 1 | three isolated stores | c14 N0, N1, N2 | Node: the boot lines. Client: a sample of one store answers from that store |
| 2 | join through a sentinel | c14 N0, P0 (the client listens as the sentinel before the node starts); c17 A1 | Client: the three `sample` requests, one for each store. Node: the join lines |
| 3 | leaves; others forget it | c14 N5 (the node's first tick dials an address where nobody listens) | Node: the dial fails and the entry is gone. A client cannot stop a node: that is a trial's act |
| 4 | tick: every age rises | c14 N5; c15 K4, K6 | Node: the view lines. Client: the ages in the frames it receives |
| 5 | tick: the partner is the oldest | c14 N5; c15 K6 (four ticks before the client is the oldest) | Client: it is dialed when it is the oldest and not before. Node: the `shuffle with` lines |
| 6 | tick: the buffer, and it leaves the view | c14 N5; c17 B2 | Client: the frame holds the node's own entry at age 0. Node: the view while the shuffle runs |
| 7 | merge | c14 N5, N6 | Client: the sample N6 holds the entry the client answered with. Node: the view line. What the client cannot choose: it answers with the entries it was started with, so "a duplicate younger, a duplicate older, more than fit" are shown by the Python and Silica clients only (`trials/c2_tempus_clients`) |
| 8 | shuffle as responder | c14 N3, N4, P2, P3; c15 K13, K14 | Client: the `shuffle_reply`, then itself at age 0 in a sample |
| 9 | each store, no mixing | c14 N1, N2, N12; c15 K3 | Client: per-store answers; the mixed frame is closed with no reply. Node: `entry_refused` |
| 10 | a store of another type: no own entry; the partner put back at age 0 | c15 K4, K5 | Client: the sentinel's shuffle frame of its edge store holds no entry for the sentinel. Node: the view line after the merge holds the client at age 0 |
| 11 | admission accepted | every step that is answered | Client: the reply. Node: `admitted` |
| 12 | admission refused, each cause | c14 N7 (expired), N8 (not yet valid), N9 (signature); c15 K11 (`sub`); c17 D3, D4 (a type the node does not allow for that peer id) | Client: closed with no reply where the reply was due (the node sends its advert before it has judged the client's). Node: the audit line. Not reachable by this client: an `id` that is not the hash of the key, and an advert whose `pub` is not the key of its handshake (the binding), because it always computes the id and always sends its own advert. `trials/c15_tempus_node_rust` steps R8 and R9 show them for a Silica node and a node of the Rust extension, done by the Python test support |
| 13 | rotated key | c14 N10 | Client: the `key_rotated` frame naming k1. Node: the audit line |
| 14 | the node proves itself | every step; c14 N18, c15 K12 (the node's address dialed with another peer's key) | Client: the handshake completes only with the holder of the key dialed, and its verifier accepts the node's advert (the binding to that key, the producer's signature on its token) before the request is sent. With another key: `handshake_failed`. Node: `pq_refused` |
| 15 | the node's own token: refresh and expiry | expiry: c15 K16. Refresh: not shown for this client | Client: it refuses the node's advert. Node: `ticking has stopped`. The refresh is the act of the node's application; no node of a Rust client trial refreshes its token (`trials/c2_tempus_clients` steps 48 to 51 show it) |
| 16 | expired entries leave the view | c15 K13 to K15 | Node: `expired in tempus_edge`. Client: the entry is in no later sample |
| 17 | a gossiped entry that does not verify | c15 K6, K7 | Node: `entry_refused`, the partner dropped. Client: none of its answer in the next sample |
| 18 | partner unreachable, closes early, silent, violating | unreachable: c14 N5. Violating: c15 K6. Closes early and silent: not reachable by this client | Node: `the partner did not answer` with the reason. The client's listener always answers at once and has no switch to close early or stay silent |
| 19 | bounds | c14 N11 (a sample above the shuffle length); c15 K8 (an unknown key), K9 (an age above 65535), K10 (no term) | Client: closed with no reply. Node: `protocol_error` with the bound. An oversize frame is not reachable: the client refuses to send a body above the ceiling |
| 20 | more connections than `inflight_max` | c17 F2 | The client makes one connection for each run and closes it when it is answered; it can hold connections open only at a bridge whose application holds its calls |
| 21 | a tick during a shuffle in flight | not reachable by this client | its listener answers a shuffle at once, so no shuffle stays in flight |
| 22 | an empty view: ask a sentinel again | c17 A2 | Client: the listening sentinel receives a `sample` again. Node: `the view is empty` |
| 23 | `sample` as a peer request | c15 K1, K2 | Client: the same answer twice |
| 24 | application requests on a bridge | refused by a node that serves no call (`permission_denied M:F/A`): c14 N13, N14. On a bridge: c17 C1 to C7, E1 to E6 | Client: the `result`, or a close with no reply |
| 25 | the bridge's function calls onward into TRUST | c17 C2, C3 | Client: 42, computed by the TRUST node |
| 26 | the session: `Noise_pqIK_MLKEM1024_AESGCM_SHA512`, prologue `tempus/2`, dialed to a key (the row was "TLS 1.3 only, ALPN, the certificate" in `tempus/1`) | the accepted case: every step. A node's refusal: c14 N18 and c15 K12 (another peer's key). The other refusals of a node (another prologue, bytes that are no handshake message, a first sealed message that does not open): not reachable by this client | it holds one prologue and builds no wrong message. `trials/c15_tempus_node_rust` steps R17 to R21 show a Silica node and a node of the Rust extension refusing them in the same words, sent by the Python test support. The client's own refusals of a peer's session are c14 X1.31, X1.32 and X2.18 to X2.21 |
| 27 | draws from the platform's source | not a client's act | |
| 28 | boot refusals | not a client's act | |
| 29 | a node learns bridges | c17 B0 to B2 | Client: the listening client with a bridge token is dialed |
| 30 | an application gets a bridge | c17 B3, B4 | Client: the sample's entry, then the call through that bridge |
| 31 | a call crosses a bridge and the answer returns | c17 C2 | Client: the result. T: the request came under the bridge's TRUST identity |
| 32 | several bridges: any serves | c17 B4, C1, C2, C3 | Client: the same results from each |
| 33 | a bridge is lost | c17 H1 to H3 | Client: unreachable once, an empty sample, then an answer through the other bridge |
| 34 | the bridge refuses an edge that misbehaves, without touching TRUST | c17 E1 to E8 | Client: closed each time, then a good request closed too. Bridge: the score lines |
| 35 | the bridge's rate and in-flight bounds per peer | in flight: c17 F1, F3, F4. Rate: not walked | the rate bound needs more than 20 requests of one edge |
| 36 | the TRUST side of a bridge is plain TRUST | not a client's act | |
| 37 | test-only frames on a node that is not a test program's | not shown for this client | it builds neither frame. `trials/c15_tempus_node_rust` steps M4 to M6 show a Silica node and a node of the Rust extension refusing them in the same words, sent by the Python test support |

Also in `trials/c17_tempus_bridge_rust` and no row of the list: the whitelist rule for a bridge's peer id
at the client (D1, D2) and at the bridge (D3, D4); the TRUST node refusing the bridge's own request (G1, G2) and the
TRUST node stopped (G3, G4), which the client sees as a close with no reply while the bridge goes on answering what it
runs itself.

Also no row of the list, in `trials/c14_tempus_rust`: a reply must be the reply of its request
(`example_tempus_clients/writing-a-tempus-client.md`, section 8). Steps X1.19 to X1.26 show the client refusing a
sample reply for another store, a sample reply with more entries than the sample asked for, a shuffle reply or the
`done` frame where a sample reply was due, a sample reply where a shuffle reply was due, a shuffle reply for another
store, a result that carries another request identifier, and a sample reply where a result was due. Steps X1.13,
X1.27 and X1.28 show it refusing a whole reply for one entry that does not verify (another key's signature, a token
of another type than the store, an expired token). Steps X1.5, X1.6 and X2.5 carry a frame of twelve entries, longer
than one sealed message of the session, in each direction. Steps X1.30 and X2.17 show the `key_rotated` frame read
where the reply (dialing) and the request (listening) were due.

Rulings that are no row of 16.2:

| Ruling | Behaviour | Rust trial and step | Result observed |
| --- | --- | --- | --- |
| NQ-11 | a node that is not a test node reads the system clock | c14 P0 to P5 | Client: admitted with a token valid now; closed with a token that has expired or is not valid yet by the machine's clock |
| NQ-12 | a joiner keeps the sentinel it joined through | c14 N1 | Client: the sample of the node's sentinel store holds the client's sentinel identity |
| NQ-14 | one time bound from the accept to the close | not reachable by this client | it cannot stay silent |
| NQ-15 | the partner put back in a store of another type | c15 K5 | Node: the view line |
| NQ-17 | a node whose own token has expired still answers | c15 K16 | Client: the node's advert arrives and the client refuses it |
