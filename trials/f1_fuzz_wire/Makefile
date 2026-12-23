# F1: the wire fuzzer's smoke case (development-plan/spikes/F1-fuzzer.md). The driver, tools/bees_fuzz.py, plays a small fixed
# number of generated hostile cases (seed 1) against this leaf's own node programs and writes one line per case to smoke.sout:
# the surface, the case index, the generator's kind, the case's id (the SHA-256 of the generated case, so the golden pins the
# generator's output) and `ok`, or a FINDING line. No wall-clock value is printed. Surfaces and nodes (ports: tools/trial_ports.py,
# README.md here):
#   beam_accept    nodes/bl, a listening BEAM-mode node: the driver dials it as a hostile peer (handshake, frames)
#   beam_dial      nodes/bd, a dialing BEAM-mode node: the driver is its EPMD and the listener it dials
#   epmd_register  nodes/bl registering with the driver's EPMD at boot
#   resolve        resolve/, generated resolver answers through the one filter (bees_addr), compiled into one program
# TRUST is not fuzzed here since 2026-12-21: its only link is PQNoise through PQC_encrypt (roadmap D60), and the driver has
# no PQNoise client yet. The surfaces trust_tls and trust_client and their nodes (tt, tc) are gone; the generator of TRUST's
# frames is kept in tools/bees_fuzz_gen.py for that client (development-plan/semp-pqnoise.md 14.12).
# The long run is trials/f2_fuzz_long (make -f fuzz.mk), never part of integrate.
# A FINDING line in the golden is a known, reported defect (the spike document lists each); the golden changes when it is fixed.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
HERE := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
include $(BEES_ROOT)/tools/silica.mk
NODES := bl bd
SMOKE_CASES := beam_accept=24,beam_dial=12,epmd_register=4,resolve=60
FUZZ = SILICA_COMPILER="$(SILICA_COMPILER)" python3 "$(BEES_ROOT)/tools/bees_fuzz.py"
.PHONY: build run integrate record-golden clean
# a node leaf is built twice the first time: its root unit is generated at parse time, after make has listed the entries
build:
	@for n in $(NODES); do ($(MAKE) -C "$(HERE)/nodes/$$n" build || $(MAKE) -C "$(HERE)/nodes/$$n" build) || exit 1; $(MAKE) -C "$(HERE)/nodes/$$n" build > /dev/null || exit 1; done

run: build
	@cd "$(HERE)" && rm -rf smoke_out && { $(FUZZ) run --seed 1 --cases $(SMOKE_CASES) --trial "$(HERE)" --out smoke_out --smoke smoke.sout || true; }

integrate: run
	@cd "$(HERE)" && ok=0; ko=0; \
	if [ ! -f "smoke$(GOLD_SUFFIX).scout" ]; then echo "MISSING golden for $(BEES_PLATFORM_ID) (record one on this platform with make record-golden): [f1_fuzz_wire] smoke$(GOLD_SUFFIX).scout"; ko=1; \
	elif diff -Bw -q smoke.sout "smoke$(GOLD_SUFFIX).scout" > /dev/null; then ok=1; \
	else echo "DIFF: [f1_fuzz_wire] smoke"; diff -Bw "smoke$(GOLD_SUFFIX).scout" smoke.sout || true; ko=1; fi; \
	printf '%d %d\n' "$$ok" "$$ko" > .integrate_counts; echo "[f1_fuzz_wire] $$ok passed, $$ko failed"; [ "$$ko" -eq 0 ]

record-golden: run
	@cd "$(HERE)" && cp smoke.sout "smoke$(GOLD_SUFFIX).scout" && echo "[f1_fuzz_wire] golden recorded"

clean:
	@for n in $(NODES); do $(MAKE) -C "$(HERE)/nodes/$$n" clean; done; $(MAKE) -C "$(HERE)/resolve" clean
	@cd "$(HERE)" && rm -rf smoke.sout smoke_out .integrate_counts nodes/cookie resolve/fz_resolve.silica
