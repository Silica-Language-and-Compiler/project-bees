# C2: both TEMPUS clients drive the behaviour list of development-plan/tempus-design.md section 16.2 (COVERAGE.md beside
# this file says which row is driven by which client, where its result is seen, and by which step).
#   dangerous_n  node N, a test program (externally driven, with the test unit of src/tempus_test): driven by the
#                pure-Python client (example_tempus_clients/python/bees_tempus_client.py)
#   dangerous_m  node M, the same node on another port: driven by the Silica client
#   dangerous_o  node O, not a test program (its root unit does not use the test unit): both clients send it a tick (row 37)
#   dangerous_cs the Silica client as a sentinel (M joins through it); dangerous_ce the Silica client as an edge
# The Silica client is the library of example_tempus_clients/silica (bees_tempus_client.silica, bees_tempus_client.part) under the thin
# application client.role; each role's scenario is compiled in (cs.role, ce.role; ruling OQ-21).
# tools/bees_tempus_trial.py c2 starts the processes, walks the Python client's steps against N and O, waits for the
# Silica clients' `done`, and stops everything. What a client cannot see (a node's view, the reason of a refusal) is in
# the nodes' goldens (ruling NQ-1).
# Post-processing: tools/bees_tempus_reports.py (the runtime's reports of actors that ended normally land anywhere).
# tempus/2 (development-plan/semp-pqnoise.md 14.12): every program's identity is made by a provisioning run in its own
# directory (nodes/NAME: its key store is there) and its values are arguments (src/tempus_test/tempus_args.role); a
# program's peer id is written <n>, <m>, <o>, <cs> or <ce> in every output.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
GEN := $(BEES_ROOT)/tools/bees_tempus_gen.py
SRC_T := $(BEES_ROOT)/src/tempus
ARGS_ROLE := $(BEES_ROOT)/src/tempus_test/tempus_args.role
NODE_USES := --use bees_tempus_store --use bees_tempus_store_actor --use bees_tempus_node --use dangerous_bees_tempus_draws
GENERATED := dangerous_n dangerous_m dangerous_o dangerous_cs dangerous_ce
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 "$(GEN)" unit "$(SRC_T)/bees_tempus_node.silica.in" lib/bees_tempus_node.silica && \
	for n in n m; do python3 "$(GEN)" edge dangerous_$$n dangerous_$$n.silica $(NODE_USES) --use bees_tempus_test --part bees_tempus_node.part "$(ARGS_ROLE)" $$n.role node.role || exit 1; done && \
	python3 "$(GEN)" edge dangerous_o dangerous_o.silica $(NODE_USES) --part bees_tempus_node.part "$(ARGS_ROLE)" o.role node.role && \
	for n in cs ce; do python3 "$(GEN)" edge dangerous_$$n dangerous_$$n.silica --use bees_tempus_client --use bees_tempus_test --part example_tempus_clients/silica/lib/bees_tempus_client.part "$(ARGS_ROLE)" $$n.role client.role || exit 1; done)
SILICA_COMPILE_TIMEOUT := 5400
PQC_ACTORS := session hasher signer
PQC_STDLIB_MODULES := dangerous_tcp_carrier.silica dangerous_sockets.silica wireframe.silica wire_etf.silica
PQC_BEES_NATIVE := trust
TRIAL_RUN = $(PQC_TPM_RUN) python3 "$(BEES_ROOT)/tools/bees_tempus_trial.py" c2 . && python3 "$(BEES_ROOT)/tools/bees_tempus_reports.py" dangerous_n.sout dangerous_m.sout dangerous_o.sout dangerous_cs.sout dangerous_ce.sout
GOLDEN_NAMES := dangerous_n dangerous_m dangerous_o dangerous_cs dangerous_ce
include $(BEES_ROOT)/tools/trial.mk
include $(BEES_ROOT)/tools/pqc_trial.mk

clean: clean-generated
.PHONY: clean-generated
clean-generated:
	@cd "$(LEAF_DIR)" && $(RM) $(GENERATED:=.silica) $(GENERATED:=.atoms) lib/bees_tempus_node.silica && rm -rf nodes
