# The driver application of the Silica example TEMPUS client. EXAMPLE ONLY, not for production (../../README.md).
# ONE program, dangerous_gossip, for every instance: an instance is a directory (its key store is there: PQC_encrypt
# keeps the instance's identity in it) and the values the program is told when it starts (peer.role says which).
# It is the thin application peer.role over the client library of ../lib: bees_tempus_peer.part (the member of the
# network: stores, timers, join) and bees_tempus_client.part (single connections: the application asks its own peer
# for samples). No unit of the test unit is listed: the program holds no tick and no clock frame.
#   make build    the program
#   make gossip   build, then run four instances together as one network on this machine
#                 (../../gossip/gossip_run.py run silica: it makes the identities and the tokens)
#   make clean
# The instances are started and stopped by the runner; none runs alone. Their output depends on timing and on random
# draws, so this leaf has no goldens of its own: the runner's check is compared (trials/c7_tempus_gossip).
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
T := $(BEES_ROOT)/tools
GEN := $(T)/bees_tempus_gen.py
SRC_T := $(BEES_ROOT)/src/tempus
ARGS_ROLE := $(BEES_ROOT)/src/tempus_test/tempus_args.role
RUNNER := $(BEES_ROOT)/example_tempus_clients/gossip/gossip_run.py
USES := --use bees_tempus_store --use bees_tempus_store_actor --use bees_tempus_node --use dangerous_bees_tempus_draws --use bees_tempus_client
PARTS := --part bees_tempus_node.part --part example_tempus_clients/silica/lib/bees_tempus_peer.part --part example_tempus_clients/silica/lib/bees_tempus_client.part
GENERATED := dangerous_gossip
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 "$(GEN)" unit "$(SRC_T)/bees_tempus_node.silica.in" lib/bees_tempus_node.silica && \
	python3 "$(GEN)" edge dangerous_gossip dangerous_gossip.silica $(USES) $(PARTS) "$(ARGS_ROLE)" peer.role)
SILICA_COMPILE_TIMEOUT := 5400
PQC_ACTORS := session hasher signer
PQC_STDLIB_MODULES := dangerous_tcp_carrier.silica dangerous_sockets.silica wireframe.silica wire_etf.silica
PQC_BEES_NATIVE := trust
include $(BEES_ROOT)/tools/trial.mk
include $(BEES_ROOT)/tools/pqc_trial.mk
PAIRED := $(ENTRIES)

.PHONY: gossip clean-generated
gossip: build
	@$(PQC_TPM_RUN) python3 "$(RUNNER)" run silica
clean: clean-generated
clean-generated:
	@cd "$(LEAF_DIR)" && $(RM) $(GENERATED:=.silica) $(GENERATED:=.atoms) lib/bees_tempus_node.silica && rm -rf nodes
