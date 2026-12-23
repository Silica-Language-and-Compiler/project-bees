# The three Silica node programs of the C9 trial, built the way trials/c2_tempus_clients builds its nodes. The trial's own
# Makefile runs this file with `make -f nodes.mk build`; nothing here runs a program.
#   dangerous_s  node S, a sentinel, a test program (externally driven, with the test unit of src/tempus_test)
#   dangerous_a  node A, an edge, a test program
#   dangerous_q  node Q, an edge, not a test program (its root unit does not use the test unit)
# tempus/2 (development-plan/semp-pqnoise.md 14.12): the programs are built with PQC_encrypt (tools/pqc_trial.mk); every
# program's identity is made by a provisioning run in its own directory (nodes/NAME: its key store is there) and its
# values are arguments (src/tempus_test/tempus_args.role).
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
GEN := $(BEES_ROOT)/tools/bees_tempus_gen.py
SRC_T := $(BEES_ROOT)/src/tempus
ARGS_ROLE := $(BEES_ROOT)/src/tempus_test/tempus_args.role
NODE_USES := --use bees_tempus_store --use bees_tempus_store_actor --use bees_tempus_node --use dangerous_bees_tempus_draws
GENERATED := dangerous_s dangerous_a dangerous_q
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 "$(GEN)" unit "$(SRC_T)/bees_tempus_node.silica.in" lib/bees_tempus_node.silica && \
	python3 "$(GEN)" edge dangerous_s dangerous_s.silica $(NODE_USES) --use bees_tempus_test --part bees_tempus_node.part "$(ARGS_ROLE)" s.role node.role && \
	python3 "$(GEN)" edge dangerous_a dangerous_a.silica $(NODE_USES) --use bees_tempus_test --part bees_tempus_node.part "$(ARGS_ROLE)" a.role node.role && \
	python3 "$(GEN)" edge dangerous_q dangerous_q.silica $(NODE_USES) --part bees_tempus_node.part "$(ARGS_ROLE)" q.role node.role)
SILICA_COMPILE_TIMEOUT := 5400
PQC_ACTORS := session hasher signer
PQC_STDLIB_MODULES := dangerous_tcp_carrier.silica dangerous_sockets.silica wireframe.silica wire_etf.silica
PQC_BEES_NATIVE := trust
include $(BEES_ROOT)/tools/trial.mk
include $(BEES_ROOT)/tools/pqc_trial.mk

clean: clean-generated
.PHONY: clean-generated
clean-generated:
	@cd "$(LEAF_DIR)" && $(RM) $(GENERATED:=.silica) $(GENERATED:=.atoms) lib/bees_tempus_node.silica && rm -rf nodes
