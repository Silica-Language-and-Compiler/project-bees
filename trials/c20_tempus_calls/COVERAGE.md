# C20: calls between tempus nodes

Trial `trials/c20_tempus_calls`, milestone T9 of `development-plan/tempus-design.md` (sections 7, 9, 17.8; the owner's
rulings OQ-26 and NQ-24 to NQ-29 of 2026-11-30). A tempus node (peer type `tempus_edge`) serves `call` and `cast` from
tempus nodes with the table actor a bridge uses, and a tempus node's application calls a tempus node it takes from a
sample of its own tempus store.

STATUS: written 2026-11-30, NOT compiled and NOT run. No golden exists. Every golden of this trial (`walk`, `s`, `b`,
`a`, `n`) must be recorded after a run, and read against the table below before it is kept: none can be derived by
hand, because the nodes' admission lines, view lines and connection numbers are not derivable. The lines the table
names are what the design requires to be there.

## The programs

| Node | Port | What | Started with | `term_depth_max` |
| --- | --- | --- | --- | --- |
| S | +0 | a sentinel, no call table | `tempus_node_start` | 6 |
| B | +1 | a tempus node that serves calls: `demo:scale/1`, `demo:note/1` permitted for `tempus_edge`; `demo:secret/1` in the MFA table only; `demo:gone/1` in the spec only | `tempus_node_serve` | 12 |
| A | +2 | a tempus node that serves `demo:relay/1` and `demo:pass/1`; its application answers them with a call or a cast of its own to a tempus node of its tempus store | `tempus_node_serve`, `tempus_node_call` | 12 |
| N | +3 | a tempus node, no call table | `tempus_node_start` | 6 |

All four are test programs (externally driven, the test unit, clock 1500, no sentinel configured). B's and A's bounds
are their applications' (`roles/served.role`, `roles/caller.role`; ruling NQ-29). The driver (`walk.py`) is the Python
extension's test support: P ("other", an edge token: a tempus node on the wire), X ("x4", a bridge token) and Z ("x3",
a sentinel token); B's `tempus` whitelist holds the peer ids of X and Z.

Node A's application asks its own node for a sample over `tempus/2` (design 16.1) with the Silica example client's
single-connection part under the node's own identity; the lines of that connection's dialing end (they end in `d900`)
are removed from A's output by the Makefile, because both ends are in one process and their lines race.

## Steps

"Driver" means the driver sees the result on the wire and `walk.py` asserts it. A node's name means the line is read
from that node's output and is in its golden.

| Step | What | Row of 16.2 | Where the result is seen, and the lines expected |
| --- | --- | --- | --- |
| G1 | P shuffles B's entry into A's tempus store; a sample of it | 43 | Driver: the sample holds B's address alone |
| K1 | `call demo:relay([(pt,1.5,3)])` at A: A's application samples its tempus store, picks, and its node calls `demo:scale/1` at B | 38, 43 | Driver: the result `(scaled,4.5)`. A: `bridge_admitted ... call demo:relay/1`, `application: demo:relay/1: the node's tempus store is asked for a sample`, `application: the sample gave a tempus node; ...`, `call: to ID8 at 127.0.0.1:26301 dN`, `admitted peer=... tempus_edge, token and proof of possession dN`, `call: ID8 answered dN`, `application: the callee answered: ...`, `bridge_done ... answered`. B: `bridge_admitted peer=(A) call demo:scale/1`, `application: demo:scale/1: BEES runs the function in a worker`, `[calls] scale got pt, n 3`, `bridge_done ... answered` |
| K2 | `cast demo:pass([7])` at A: its node casts `demo:note/1` at B | 38 | Driver: closed, no reply. B: `bridge_admitted ... cast demo:note/1`, `[calls] note got 7`, `bridge_done ... the cast ran`. A: `call: ID8 closed, closed_by_peer dN` (no removal), `application: the cast ended: closed, no reply`, `bridge_done ... the cast ran` |
| K3 | `call demo:scale([(pt,0.5,-4)])` at B, directly | 38 | Driver: `(scaled,-2.0)`. B: admitted, `[calls] scale got pt, n -4`, done |
| K4 | `cast demo:note([9])` at B | 38 | Driver: closed. B: admitted, `[calls] note got 9`, `the cast ran` |
| P1 | `call erlang:apply()` at B | 39 | Driver: closed. B: `forbidden_mfa ... erlang:apply/0`, `bridge_score ... raised to N by forbidden_mfa` |
| P2 | `call demo:secret([1])` at B | 39 | Driver: closed. B: `permission_denied ... demo:secret/1`, score |
| P3 | `call demo:gone([1])` at B | 39 | Driver: closed. B: `permission_denied ... demo:gone/1 is not in the program`, score |
| P4 | `call demo:scale([3])` at B | 39 | Driver: closed. B: `protocol_error ... demo:scale/1: args refused bad_tag`, score |
| N1 | `call erlang:ok([1])` at N | 41 | Driver: closed. N: `[tempus audit] permission_denied peer=1fae2ad7f75a0ded erlang:ok/1 aN`; no score line (N has no table) |
| N2 | `cast erlang:ok([1])` at N | 41 | the same |
| N3 | `call erlang:ok([1])` at S | 41 | Driver: closed. S: `permission_denied ... erlang:ok/1` |
| X1 | `call demo:scale(...)` at B by X, admitted as a bridge | 42 | Driver: closed. B: `admitted ... tempus_bridge, tempus whitelist entry 1`, `permission_denied ... demo:scale/1`, `bridge_score ... raised to 1 by permission_denied` |
| X2 | the same by Z, admitted as a sentinel | 42 | Driver: closed. B: `admitted ... tempus_sentinel, tempus whitelist entry 0`, `permission_denied ... demo:scale/1`, score 1 |
| D1 | a call at B, the integer at depth 7 of the frame | 44 | Driver: closed. B: `protocol_error ... demo:scale/1: args refused ...` (the frame passed the walk: the refusal is the table's type check), score |
| D2 | the integer at depth 12 (B's `term_depth_max`) | 44 | the same |
| D3 | the integer at depth 13 | 44 | Driver: closed. B: `protocol_error ... not a request: too_deep`, score |
| D4 | a `sample` whose `n` is at depth 7, at B | 44 | Driver: closed. B: `protocol_error ... not a request: too_deep`, score (a frame of `tempus/2` keeps 6) |
| D5 | a call at N, the integer at depth 7 | 44 | Driver: closed. N: `protocol_error ... not a request: too_deep` (N's limit is 6); no score line |
| L1 | B is stopped; `call demo:relay(...)` at A | 43 | Driver: closed. A: `call: to ID8 at 127.0.0.1:26301 dN`, `call: ID8 closed, connect_failed dN`, `call: ID8 is removed from the tempus_edge store`, the view line of the tempus store without B, `application: closed: the callee gave no result; the node removed it from its tempus store`, `user_code_error ... the function failed`, score |
| L2 | a sample of A's tempus store | 43 | Driver: B is not in it |
| L3 | `call demo:relay(...)` at A again | 43 | Driver: closed. A: `application: the tempus store holds no tempus node: closed` (nothing is dialed: nothing is repeated), `user_code_error` |
| W1 | P shuffles into A's tempus store node B's descriptor with node N's address (a stale descriptor: B's id, key and token, an address another tempus node serves); a sample of it | none: a call reaches the callee or nobody (tempus/2: a call is dialed to the callee's key) | Driver: the sample holds node N's address alone |
| W2 | `call demo:relay(...)` at A: its node dials the address with node B's key; node N does not hold that key | the same | Driver: closed. A: `call: to <b> at 127.0.0.1:26303 dN`, `call: <b> closed, connect_failed dN`, `call: <b> is removed from the tempus_edge store`, the view line of the tempus store without the callee, `application: closed: the callee gave no result; the node removed it from its tempus store`, `user_code_error ... the function failed`, score. N: `pq_refused` (the handshake); no `admitted` line and no `permission_denied` line, which N writes for every call it is handed (N1): there was no session, so no advert and no request reached it. The driver checks that too |
| W3 | a sample of A's tempus store | the same | Driver: the callee is not in it |

W1 to W3 were written on 2026-12-04 for tempus/1, where node N was admitted and the caller then closed. Under tempus/2
(2026-12-21) the dial fails in the handshake: the callee's address with the callee's key reaches the callee or nobody.

Depth is counted as the node's walk counts it (`bees_trust_frame@check`): the frame's map is 0, `args` 1, an argument
2, and each tuple adds one for its element; so an integer inside five one-element tuples is at depth 7.

## Not driven here

- Row 39's call timeout and row 40's rate and in-flight bounds on a tempus node. The table actor is the one
  `trials/c3_tempus_bridge` drives for both; this trial shows its score lines on a tempus node (P1 to P4, X1, X2, D1
  to D4, L1, L3).
- A callee that fails the handshake or admission, or times out (NQ-24's other three cases): the rule is one function
  (`tn_call_lost` in `src/tempus/bees_tempus_node.part`); "cannot be dialed" is driven (L1), and a callee whose
  address another node serves fails the handshake (W2).
- A call from a tempus node to a bridge through `tempus_node_call` (store 2): the same function; not driven.
- The rows from the Silica client as a caller, and from the other extensions' clients.
- A typed positive call nested deeper than 6 (a function whose declared argument type is itself that deep): D1 and D2
  show the walk letting the frame through by the kind of refusal that follows.
