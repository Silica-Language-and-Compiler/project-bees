# C8 (the Swift extension as a node), Silica node p (dangerous_p): shaped like a production program: no --use of the test unit, and lib/ lists neither src/tempus_test/bees_tempus_test.silica nor its atoms.
# The node's directory is also where it runs: PQC_encrypt keeps the node's identity in a key store here.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../../../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
ROLES := $(LEAF_DIR)/../../roles
T := $(BEES_ROOT)/tools
SRC_T := $(BEES_ROOT)/src/tempus
ARGS_ROLE := $(BEES_ROOT)/src/tempus_test/tempus_args.role
USES := --use bees_tempus_store --use bees_tempus_store_actor --use bees_tempus_node --use dangerous_bees_tempus_draws
GENERATED := dangerous_p
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 "$(T)/bees_tempus_gen.py" unit "$(SRC_T)/bees_tempus_node.silica.in" lib/bees_tempus_node.silica && \
	python3 "$(T)/bees_tempus_gen.py" edge dangerous_p dangerous_p.silica $(USES) --part bees_tempus_node.part "$(ARGS_ROLE)" "$(ROLES)/p.role" "$(ROLES)/node.role")
SILICA_COMPILE_TIMEOUT := 5400
PQC_ACTORS := session hasher signer
PQC_STDLIB_MODULES := dangerous_tcp_carrier.silica dangerous_sockets.silica wireframe.silica wire_etf.silica
PQC_BEES_NATIVE := trust
include $(BEES_ROOT)/tools/trial.mk
include $(BEES_ROOT)/tools/pqc_trial.mk
PAIRED := $(ENTRIES)
clean: clean-generated
.PHONY: clean-generated
clean-generated:
	@cd "$(LEAF_DIR)" && $(RM) $(GENERATED:=.silica) $(GENERATED:=.atoms) lib/bees_tempus_node.silica pqc_keys.sildat
