# f1_fuzz_wire: the wire fuzzer's nodes and its smoke case

Spike document: [development-plan/spikes/F1-fuzzer.md](../../development-plan/spikes/F1-fuzzer.md). Driver: `tools/bees_fuzz.py`
(generators and oracle models: `tools/bees_fuzz_gen.py`, `tools/bees_fuzz_etf.py`; unit tests: `tools/test_bees_fuzz.py`).

`make integrate` here builds the two node programs (`bl`, `bd`), runs a fixed, small number of generated cases (seed 1) and compares
`smoke.sout` with `smoke.<platform>.scout`. The long run is `trials/f2_fuzz_long` and is never part of integrate.

## Nodes under test

| Directory | Program | What it is | Fuzzed as |
| --- | --- | --- | --- |
| `nodes/bl` | `dangerous_bl` | BEAM-mode node `bl@localhost`, listens, registers with EPMD, serves `inbox`, hands out one pid | `beam_accept`, `epmd_register` |
| `nodes/bd` | `dangerous_bd` | BEAM-mode node `bd@localhost`, asks EPMD for `stock` and dials it, redial on, serves `outbox` | `beam_dial` |
| `resolve/` | `fz_resolve` (generated) | a batch of resolver answers through `bees_addr` | `resolve` |

The driver plays the node `stock@localhost`, its EPMD, and the TRUST peers `p.pem` (permitted), `n.pem`
(whitelisted, permitted nothing) and an identity no whitelist lists (`u.pem`). Each node prints what it delivers or executes with the value
in decimal on one line (`inbox got op=.. n=..`, `outbox got ..`, `[demo] note got ..`): that line is the oracle's canary.
Every actor failure report except a normal end is printed whole behind the line `[fuzz actor failure report]`.

`nodes/cookie` is written by the node Makefiles: the fixed value `f1-fuzz-cookie`, mode 600. It authenticates nothing outside
this trial.

## TRUST is not fuzzed here for now

TRUST's only link is PQNoise through PQC_encrypt (roadmap D60, 2026-12-21). The driver is a Python program and has no
PQNoise client, so it cannot reach a TRUST node. The nodes `tt` (a TRUST server) and `tc` (a TRUST client), and the
surfaces `trust_tls` and `trust_client`, are gone; `trust_plain` went earlier with the plaintext link. The driver
refuses each of the three by name and says why.

The generator of hostile TRUST frames is kept (`tools/bees_fuzz_gen.py`). It is to be played again through a PQNoise
client when the Python client has one (`development-plan/semp-pqnoise.md`, section 14.12). Finding F1-3 of the spike
document was found on the `trust_client` surface.

## Ports (block `f1_fuzz_wire`, 23500..23599 in `tools/trial_ports.py`)

| Offset | Port | Who listens |
| --- | --- | --- |
| +0 | 23500 | node `bl` (BEAM-mode listener) |
| +1 | 23501 | the driver, as the node `stock@localhost` that `bd` dials |
| +2 | 23502 | the driver's EPMD (`bl` registers with it, `bd` asks it) |
| +10 | 23510 | free (it was the retired node `ts`) |

`trials/f2_fuzz_long` uses the same offsets in its own block (23600..23699); `tools/bees_fuzz.py prepare` rewrites them.

## Reading smoke.sout

```
case beam_accept 000003 auth/truncated_reply id=476fc4059322 ok
FINDING beam_dial case 0 epmd/half_port (no_redial): after this EPMD answer the dialing node ...
cases 140 findings 3
```

`id` is the SHA-256 (12 hex digits) of the generated case, so a change of the generator shows as a golden difference. A
`FINDING` line in the golden is a defect that is known and reported in the spike document; when it is fixed the line turns into
an `ok` line and the golden is recorded again. Replay one case: `python3 tools/bees_fuzz.py replay --seed 1 --surface beam_dial --case 0`.
