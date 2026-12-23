# T3: TEMPUS nodes over PQNoise sessions on 127.0.0.1 (development-plan/tempus-design.md sections 3 to 6, 8 to 10, 16.3;
# tempus/2: development-plan/semp-pqnoise.md 14.12): three node test programs (externally driven nodes with the test unit
# of src/tempus_test), the sentinel S (dangerous_s), the edges A and B (dangerous_a, dangerous_b), and the Python client
# (example_tempus_clients/python/bees_tempus_client.py) as the peer that sends the tick and clock frames, shuffles,
# listens and misbehaves. tools/bees_tempus_trial.py t3 makes each node's identity (a provisioning run of the node's own
# program, in its directory nodes/NAME, where its key store is), signs the tokens as the TEST-ONLY producer, starts the
# nodes one after another with their values as arguments (src/tempus_test/tempus_args.role), walks the steps (each waits
# for its reply and for the node lines that end it, so the nodes' outputs are in one order), checks what the client can
# see, and stops the nodes. What the client cannot see (a node's view after a step) is in the nodes' goldens. A node's
# identity is new in every run: the tool writes its peer id as <s>, <a> or <b> in every output.
# Each node's root unit is generated (tools/bees_tempus_gen.py) from the TEMPUS link part, the node part and its role
# files; lib/bees_tempus_node.silica is generated from src/tempus/bees_tempus_node.silica.in.
# Post-processing: tools/bees_tempus_reports.py (the runtime's reports of actors that ended normally, which land anywhere
# and can be written into each other; any other reason is kept). Nothing is reordered: every step ends before the next
# begins, and the step that holds three connections open at once opens and closes them half a second apart.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
GEN := $(BEES_ROOT)/tools/bees_tempus_gen.py
SRC_T := $(BEES_ROOT)/src/tempus
ARGS_ROLE := $(BEES_ROOT)/src/tempus_test/tempus_args.role
GENERATED := dangerous_s dangerous_a dangerous_b
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 "$(GEN)" unit "$(SRC_T)/bees_tempus_node.silica.in" lib/bees_tempus_node.silica && \
	for n in s a b; do python3 "$(GEN)" edge dangerous_$$n dangerous_$$n.silica --use bees_tempus_store --use bees_tempus_store_actor --use bees_tempus_node --use dangerous_bees_tempus_draws --use bees_tempus_test --part bees_tempus_node.part "$(ARGS_ROLE)" $$n.role node.role || exit 1; done)
# PQC_encrypt's hosted package is one unit of 567 KB, and its key store another large one: more than the 300 s a unit is
# given by default. TEMPUS checks tokens, so the package has the signer too.
SILICA_COMPILE_TIMEOUT := 5400
PQC_ACTORS := session hasher signer
PQC_STDLIB_MODULES := dangerous_tcp_carrier.silica dangerous_sockets.silica wireframe.silica wire_etf.silica
# TRUST's own foreign functions (the random source of a node's draws): native/trust
PQC_BEES_NATIVE := trust
TRIAL_RUN = $(PQC_TPM_RUN) python3 "$(BEES_ROOT)/tools/bees_tempus_trial.py" t3 . && python3 "$(BEES_ROOT)/tools/bees_tempus_reports.py" dangerous_s.sout dangerous_a.sout dangerous_b.sout
GOLDEN_NAMES := dangerous_s dangerous_a dangerous_b refused
include $(BEES_ROOT)/tools/trial.mk
include $(BEES_ROOT)/tools/pqc_trial.mk

clean: clean-generated
.PHONY: clean-generated
clean-generated:
	@cd "$(LEAF_DIR)" && $(RM) $(GENERATED:=.silica) $(GENERATED:=.atoms) lib/bees_tempus_node.silica && rm -rf nodes
