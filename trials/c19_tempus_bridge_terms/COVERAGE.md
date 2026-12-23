# C19: tuples and floats across a bridge, and the terms a bridge refuses

Trial `trials/c19_tempus_bridge_terms`. An edge's `call` or `cast` to a bridge is TRUST's request frame (design section 7,
section 17.4): its `args` is a list of terms and a call's result is a term, each of the ETF subset TRUST carries
(integers, floats, atoms the program holds, binaries, byte lists, proper lists, tuples, maps:
`src/trust/bees_trust_frame.silica`, `check`). `trials/c3_tempus_bridge` and the bridge trials of the other extensions
send integers only. This trial sends tuples and floats, gets tuples and floats back, and sends what is outside the
subset or of another type than the bridge's function declares.

The nodes: T, a plain TRUST node; B, a bridge (the TRUST node as built and a TEMPUS node of role bridge in one
program, a test program as the bridges of C3 are). The edge is the Python extension's test support
(`example_tempus_clients/python/testing/bees_tempus_testing.py`, imported under its old name `bees_tempus_client`),
identity "other" with an edge token, driven by `walk.py`: one dialed connection with one request for each step.
The request frames are written by `call_frame_terms` (the TRUST profile of `lib/bees_tempus_codec.py`) and the results
are read by `read_any` in the same profile; Python forms: a tuple is a tuple, a float a float, an atom an `Atom`.

The bridge's functions (`roles/terms_fns.silica`; manifest `nodes/b/edge.trust`, one element type for a function's
whole argument list; all three permitted for `tempus_edge` in `nodes/b/edge.spec`):

| Function | args element type | result type | What it does |
| --- | --- | --- | --- |
| `demo:scale/1` | `(atom, float64, int64)` | `(atom, float64)` | `[(Tag, F, N)]` gives `(scaled, F * N)`; prints `[terms] scale got Tag, n N`. Run by BEES in a per-request worker (`rq_run`) |
| `demo:mid/2` | `float64` | `float64` | `[A, B]` gives `(A + B) / 2`. Run by BEES in a per-request worker |
| `demo:onward/1` | `(atom, float64, int64)` | `(atom, float64)` | The bridge application (`roles/bridge.role`) answers it with one TRUST call of `demo:far/1` on node T, passing the edge's arguments as they came (`tempus_bridge_onward`); T's result is the edge's result |

Node T offers `demo:far/1` (the same unit; manifest `nodes/t/demo.trust`, the same types): `[(Tag, F, N)]` gives
`(far, F * N)` and prints `[terms] far got Tag, n N`. T's whitelist permits it for the bridge's TRUST fingerprint (the SHA-512 of the bridge's TRUST public key).

"Edge" means the edge sees the result on the wire: `walk.py` asserts it and writes it to its transcript (golden
`walk`). "Bridge" and "T" mean the result is read from that node's output (goldens `b`, `t`), because no frame shows
it (a refusal has no error body: the connection closes); the walk waits for the bridge's audit line of each step and
writes it beside the step, so the transcript holds both.

| Step | Request | Result observed |
| --- | --- | --- |
| K1 | call `demo:scale([{pt, 1.5, -3}])` | Edge: `result`, value `{scaled, -4.5}`. Bridge: `bridge_admitted ... call demo:scale/1`, the application's line, `[terms] scale got pt, n -3`, `bridge_done ... answered` |
| K2 | call `demo:mid([0.5, 2.25])` | Edge: `1.375`. Bridge: admitted, done |
| K3 | call `demo:mid([-0.75, 0.25])` | Edge: `-0.25`. Bridge: admitted, done |
| K4 | cast `demo:scale([{mark, 0.25, 8}])` | Edge: closed with no reply (a cast). Bridge: `bridge_admitted ... cast demo:scale/1`, `[terms] scale got mark, n 8`, `bridge_done ... the cast ran` |
| K5 | call `demo:onward([{pt, 1.25, 4}])` | Edge: `{far, 5.0}`, computed by T. Bridge: admitted, the application's line, its TRUST connection `as client`, done. T: `admitted ... call demo:far/1` under the bridge's TRUST fingerprint (b.pem), `[terms] far got pt, n 4` |
| R1 | a pid in the tuple, in the atom's place | Edge: closed. Bridge: `protocol_error ... not a request: unsupported`, `bridge_score ... raised to 1 by protocol_error` |
| R2 | an improper list `[1 \| 2]` in the tuple | Edge: closed. Bridge: `not a request: bad_tag`, score 2 |
| R3 | a bit string of three bits in the tuple | Edge: closed. Bridge: `not a request: unsupported`, score 3 |
| R4 | `demo:scale([{{{{{7}}}}}])`: five tuples, the integer at depth 7 of the frame | Edge: closed. Bridge: `not a request: too_deep`, score 4 |
| R5 | `demo:scale([{nope, 1.5, -3}])`: an atom the bridge does not hold | Edge: closed. Bridge: `not a request: unknown_atom`, score 5 |
| R6 | `demo:scale([-3])`: an integer where the tuple is declared | Edge: closed. Bridge: `protocol_error ... demo:scale/1: args refused bad_tag`, score 6 |
| R7 | `demo:scale([{pt, 1.5}])`: a tuple of two elements where three are declared | Edge: closed. Bridge: `args refused bad_tag`, score 7 |
| R8 | `demo:scale([{pt, 2, -3}])`: an integer where the float is declared | Edge: closed. Bridge: `args refused bad_tag`, score 8 |
| R9 | `demo:scale([{{{{7}}}}])`: four tuples, the integer at depth 6: the frame passes the walk | Edge: closed. Bridge: `args refused bad_tag` (a tuple of one element where three are declared), score 9 |
| R10 | `demo:mid([0.5, 1000])`: an integer where a float is declared | Edge: closed. Bridge: `demo:mid/2: args refused bad_tag`, score 10 |
| R11 | `demo:onward([-3])` | Edge: closed. Bridge: `demo:onward/1: args refused bad_tag`, score 11. T: nothing (the walk checks that T admitted one request in all, K5's) |
| K6 | call `demo:scale([{pt, -0.5, 6}])` | Edge: `{scaled, -3.0}`: the edge is still served. Bridge: done, `bridge_score ... lowered to 10` |

Two places refuse, and the bridge's lines tell them apart:

- R1 to R5 are refused by the bridge's node when it walks the frame, before it looks at the frame's kind
  (`bees_tempus_frame@kind`: `bees_trust_frame@check(body, 6, 131072)`, nesting at most 6): the audit line is
  `protocol_error ... not a request: REASON`, and the bridge's table raises the edge's score for it (ruling NQ-19).
  Since T9 (2026-11-30, ruling NQ-28) the nesting limit of a call frame is the node's `term_depth_max`, which this
  bridge is passed as 6 (`roles/bridge.role`, `net.depth`): R1, R2, R3 and R5 are still refused by the connection
  actor, and R4, the frame nested to depth 7, by the node part (`tn_rq_call`), with the same line. Depth is counted as `check` counts it: a value of the frame's map is at depth 1, an element of
  `args` at 2, and each tuple adds one. For each of these five frames `walk.py` also asks the extension's own model
  of the walk (`bees_tempus_codec.structure_reason`, with the atoms of `nodes/b/node.atoms` added) and requires its
  reason to be the bridge's.
- R6 to R11 pass the walk and TRUST's request check (`parse_req`), are permitted and name a function of the program;
  the bridge's table refuses them at `bees_trust_mfa@check_args`, the language's decode of `args` with the declared
  element type: `protocol_error ... M:F/A: args refused REASON`. Nothing is run and, for `onward`, nothing goes to T.

The frames of R1 to R3 cannot be written by the extension's TRUST profile (it raises `ValueError`; the walk checks
that and writes the message into the transcript). They are written in the TERM profile, the same map with the same
keys, and the bytes of their `args` are compared with literal bytes in `walk.py` (`ARGS_HEX`, written out with
`struct.pack`): a pid as `NEW_PID_EXT` (88), an improper list as a `LIST_EXT` whose tail is the integer 2, a bit string
as `BIT_BINARY_EXT` (77). R4 and R5 are within what the TRUST profile writes (its nesting limit is 64, and it does not
know which atoms a node holds), so `call_frame_terms` writes them.

The bridge's limits in this trial (`roles/bridge.role`): score limit 20 and 100 requests per peer per hour, so that the
one edge's eleven refusals do not stop it being served at K6. The score limit, the rate and the in-flight bounds
themselves are C3's rows 34 and 35, not this trial's.

The onward path carries the tuple and the float with the code as it is: `tempus_bridge_onward`
(`src/tempus/bees_tempus_bridge.part`) takes the edge's `args` as the ETF span the request had and hands it to
`trpc_call`, which writes it into TRUST's request (`bees_trust_frame@enc_request`); T's result value comes back as a
span (`parse_reply`) and becomes the edge's result unread (`tonw`, `rq_result`). Nothing between the edge and T's own
MFA table decodes the terms, so nothing there depends on their shape. No shared source was changed for this trial.

Not shown here: maps, binaries and byte lists as arguments or results; an integer wider than 64 bits; a float that is
not finite (the extension's writer refuses it); a result T sends that the edge's reader would refuse; the same steps
from the other extensions (Swift, Kotlin, C#, Rust) or from the Silica client.

`roles/terms_fns.silica` computes `F * N` by adding `F` `|N|` times, because the language has no conversion from an
integer to a float; the trial's values are exact in binary (1.5 * -3, 0.25 * 8, 1.25 * 4, -0.5 * 6, and the two means).

## Goldens

`walk`, `b` and `t` for `macos_applesilicon`. As written on 2026-11-30 they were DERIVED, not recorded: the trial had
not been built or run when its files were written (the node lines from the audit formats of `src/tempus` and the
recorded outputs of `trials/c3_tempus_bridge`, the transcript by running `walk.py` against those texts with no node and
no connection). The first run decides: where it differs from these files, the run is to be read before anything is
recorded. What the derivation could not settle from a recorded output: the rejection atom of `check_args` (`bad_tag`
by the transport design, section 4.3; no recorded output of any trial holds an `args refused` line), and that an
integer is refused where a float is declared (R8, R10). This section is to be replaced by the record of that run.
