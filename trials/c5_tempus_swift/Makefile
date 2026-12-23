# C5: the Swift example TEMPUS client (example_tempus_clients/swift) against real nodes on this machine, and against the
# Python test support. example_tempus_clients/swift/README.md says what the steps show; the steps themselves are in
# tools/bees_tempus_swift_trial.py and, with each result, in the golden of `swift`.
#   dangerous_n  node N, a test program (externally driven, with the test unit of src/tempus_test; its clock is the
#                trial's 1500): it joins through the Swift client's sentinel listener and is then dialed by the Swift client
#   dangerous_p  node P, not a test program: it reads the system clock; it joins through a second Swift listener
#   swift        the Swift client's own lines: every command the trial tool ran and the outcome line it printed
# tools/bees_tempus_swift_trial.py starts the processes, runs the Swift command line for each step, checks each step's
# line, and stops everything. The Swift client sends no test-only frame: the ticks that make node N shuffle are sent by
# the trial tool through the Python test support. What a client cannot see (a node's view, the reason of a refusal) is
# in the nodes' goldens (ruling NQ-1).
# tempus/2 (development-plan/semp-pqnoise.md 14.12): each node's identity is made by a provisioning run in its own
# directory (nodes/NAME: its key store is there) and its values are arguments (src/tempus_test/tempus_args.role); a
# node's peer id is written <n> or <p> in every output.
# Swift exists on the Mac only. Without a Swift toolchain the leaf fails and says so; the runner does not run it on a platform it is not
# declared for (the file `platforms` of this directory: N/A there), and its goldens are Mac goldens with no Linux twin.
# Post-processing: tools/bees_tempus_reports.py (the runtime's reports of actors that ended normally land anywhere).
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
GEN := $(BEES_ROOT)/tools/bees_tempus_gen.py
SRC_T := $(BEES_ROOT)/src/tempus
ARGS_ROLE := $(BEES_ROOT)/src/tempus_test/tempus_args.role
SWIFT_DIR := $(BEES_ROOT)/example_tempus_clients/swift
NODE_USES := --use bees_tempus_store --use bees_tempus_store_actor --use bees_tempus_node --use dangerous_bees_tempus_draws
GENERATED := dangerous_n dangerous_p
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 "$(GEN)" unit "$(SRC_T)/bees_tempus_node.silica.in" lib/bees_tempus_node.silica && \
	python3 "$(GEN)" edge dangerous_n dangerous_n.silica $(NODE_USES) --use bees_tempus_test --part bees_tempus_node.part "$(ARGS_ROLE)" n.role node.role && \
	python3 "$(GEN)" edge dangerous_p dangerous_p.silica $(NODE_USES) --part bees_tempus_node.part "$(ARGS_ROLE)" p.role node.role)
SILICA_COMPILE_TIMEOUT := 5400
PQC_ACTORS := session hasher signer
PQC_STDLIB_MODULES := dangerous_tcp_carrier.silica dangerous_sockets.silica wireframe.silica wire_etf.silica
PQC_BEES_NATIVE := trust
TRIAL_RUN = $(PQC_TPM_RUN) python3 "$(BEES_ROOT)/tools/bees_tempus_swift_trial.py" . "$(SWIFT_DIR)/.build/debug/tempus-client" && python3 "$(BEES_ROOT)/tools/bees_tempus_reports.py" dangerous_n.sout dangerous_p.sout
GOLDEN_NAMES := dangerous_n dangerous_p swift
include $(BEES_ROOT)/tools/trial.mk
include $(BEES_ROOT)/tools/pqc_trial.mk

# the Swift client and its unit tests (they compare its bytes with the goldens of trials/t2_tempus_frames). This trial
# never skips: without a Swift toolchain it fails here and says so.
.PHONY: swift-client clean-generated
build: swift-client
swift-client:
	@command -v swift > /dev/null 2>&1 || { echo "FAIL: [c5_tempus_swift] no Swift toolchain (swift) on this machine; this trial needs it (example_tempus_clients/swift/README.md)"; exit 1; }
	@$(MAKE) --no-print-directory -C "$(SWIFT_DIR)" test
clean: clean-generated
clean-generated:
	@cd "$(LEAF_DIR)" && $(RM) $(GENERATED:=.silica) $(GENERATED:=.atoms) lib/bees_tempus_node.silica swift.sout && rm -rf nodes
