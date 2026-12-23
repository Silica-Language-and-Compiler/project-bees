# C8: the Swift TEMPUS extension as a node (example_tempus_clients/swift, target TempusNode) in a mixed network on
# 127.0.0.1 with Silica nodes. walk.py beside this file starts every process, walks the steps and checks each one; its
# head says what the steps show. Each Silica program is built in its own directory under nodes/, so that each has its
# own list of units (lib/), as in trials/t6_tempus_clock:
#   nodes/s  node S, a Silica sentinel, a test program (externally driven, with the test unit of src/tempus_test; its
#            clock is the trial's 1500). The Silica node E and the Swift node A join through it
#   nodes/e  node E, a Silica edge, a test program. It shuffles with A in both directions, and every refusal of A is
#            compared with E's refusal of the same peer
#   nodes/p  node P, a Silica edge shaped like a production program: its lib/ lists neither the test unit nor its
#            atoms. It reads the machine's clock. It joins through R
# The Swift nodes are programs of the Swift package:
#   a        node A, an edge whose clock, timers and draws the trial sets (clock_back hold, clock_fail continue)
#   t        node T, an edge with clock_back stop, limit 60, and clock_fail pause, and no sentinel that answers
#   u        node U, a sentinel whose clock cannot be read at its start
#   r        node R, a sentinel that is not a test node at all: the program tempus-node-example, which links nothing
#            of the tests, reads the machine's clock and runs its own timers
# Outputs, each compared with its golden: s, e and p (the Silica nodes), a, t, u and r (the Swift nodes), walk (the
# steps, what each one saw on the wire, and the comparison of each refusal), and client: the lines of the Swift CLIENT
# (the command line tempus-client), which after node A has stopped is run against S and E for the rows of the behaviour
# list that trials/c5_tempus_swift does not show (trials/c10_tempus_bridge_swift/COVERAGE.md).
# What a peer cannot see (a node's view, the reason of a refusal) is in the nodes' own outputs (ruling NQ-1).
# tempus/2 (development-plan/semp-pqnoise.md 14.12): a Silica node's identity is made by a provisioning run in its own
# directory (nodes/NAME: its key store is there) and its values are arguments (src/tempus_test/tempus_args.role); its
# peer id is written <s>, <e> or <p> in every output. Files this trial writes while it runs: keys/ and r.token.
# Swift exists on the Mac only. This trial never skips: without a Swift toolchain or OpenSSL it fails and says so. The
# runner does not run it on a platform it is not declared for (the file `platforms` of this directory: N/A there), and
# its goldens are Mac goldens with no Linux twin.
# Post-processing: tools/bees_tempus_reports.py (the runtime's reports of actors that ended normally land anywhere;
# the stage at which a peer's close is noticed is written `(any)`).
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
HERE := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
include $(BEES_ROOT)/tools/silica.mk
include $(BEES_ROOT)/tools/pqc_run.mk
SWIFT_DIR := $(BEES_ROOT)/example_tempus_clients/swift
NODES := s e p
OUTS := s e p a t u r walk client
.DEFAULT_GOAL := build
.PHONY: build run integrate record-golden clean tools swift-node
# this trial never skips: a machine without Swift or without OpenSSL fails here and says what is missing
tools:
	@command -v swift > /dev/null 2>&1 || { echo "FAIL: [c8_tempus_node_swift] no Swift toolchain (swift) is installed or on PATH; this trial needs one (example_tempus_clients/swift/README.md says what to install)"; exit 1; }
	@[ -n "$(firstword $(foreach p,$(PLATFORM_OPENSSL_DIRS),$(wildcard $(p)/include/openssl/evp.h)))$(OPENSSL_PREFIX)" ] || { echo "FAIL: [c8_tempus_node_swift] no OpenSSL found; this trial needs OpenSSL with ML-KEM-1024 and ML-DSA-87 (3.5 or later; example_tempus_clients/swift/README.md says what to install)"; exit 1; }
	@python3 -c "from cryptography.hazmat.primitives.asymmetric import mlkem, mldsa" 2> /dev/null || { echo "FAIL: [c8_tempus_node_swift] the trial's own peers need Python 3 with the cryptography package, 50.0.2 or later (ML-KEM-1024 and ML-DSA-87)"; exit 1; }
# the Swift extension, its unit tests (the frames against trials/t2_tempus_frames; the clock, the configuration and
# admission against the recorded outputs of the BEES trials) and the comparison of its stores with the Python models
swift-node: tools
	@$(MAKE) --no-print-directory -C "$(SWIFT_DIR)" test
build: tools swift-node
	@for n in $(NODES); do $(MAKE) --no-print-directory -C "$(HERE)/nodes/$$n" build SILICA_COMPILER="$(SILICA_COMPILER)" || exit 1; done
run: build
	@cd "$(HERE)" && $(PQC_TPM_RUN) python3 walk.py . "$(SWIFT_DIR)/.build/debug" || exit 1; \
	for n in $(NODES); do cp "nodes/$$n/dangerous_$$n.sout" "$$n.sout"; done; \
	python3 "$(BEES_ROOT)/tools/bees_tempus_reports.py" s.sout e.sout p.sout a.sout t.sout u.sout r.sout
integrate: run
	@cd "$(HERE)" && ok=0; ko=0; for o in $(OUTS); do g="$$o$(GOLD_SUFFIX).scout"; \
		if [ ! -f "$$g" ]; then echo "MISSING golden for $(BEES_PLATFORM_ID) (record one on this platform with make record-golden): [c8_tempus_node_swift] $$g"; ko=$$((ko+1)); \
		elif diff -q "$$o.sout" "$$g" > /dev/null; then ok=$$((ok+1)); \
		else echo "DIFF: [c8_tempus_node_swift] $$o"; diff "$$g" "$$o.sout" || true; ko=$$((ko+1)); fi; done; \
	printf '%d %d\n' "$$ok" "$$ko" > .integrate_counts; echo "[c8_tempus_node_swift] $$ok passed, $$ko failed"; [ "$$ko" -eq 0 ]
record-golden: run
	@cd "$(HERE)" && for o in $(OUTS); do cp "$$o.sout" "$$o$(GOLD_SUFFIX).scout"; done; echo "[c8_tempus_node_swift] goldens recorded"
clean:
	@for n in $(NODES); do $(MAKE) --no-print-directory -C "$(HERE)/nodes/$$n" clean; done; cd "$(HERE)" && rm -rf keys && rm -f s.sout e.sout p.sout a.sout t.sout u.sout r.sout walk.sout client.sout r.seed r.token .integrate_counts
