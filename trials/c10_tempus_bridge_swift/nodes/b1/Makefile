# C10 bridge b1: a TRUST node and a TEMPUS node in one program (design 17.2), both over PQNoise. Generated while the
# makefiles are read: the MFA table of the functions edges may name (tools/bees_trust_gen.py mfa, edge.trust), the
# per-type permission specs (tools/bees_tempus_gen.py spec, edge.spec), the node unit, the TRUST root unit
# (tools/bees_trust_gen.py edge, into trust_root.part) and from it the bridge's root unit (tools/bees_tempus_gen.py
# bridge: the TEMPUS link part, the node part, the bridge part and the roles follow the TRUST text).
# The node's directory is also where it runs: PQC_encrypt keeps the bridge's TWO identities in one key store here.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../../../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
ROLES := $(LEAF_DIR)/../../roles
T := $(BEES_ROOT)/tools
SRC_T := $(BEES_ROOT)/src/tempus
ARGS_ROLE := $(BEES_ROOT)/src/tempus_test/tempus_args.role
KEYS_ROLE := $(BEES_ROOT)/trials/n6_trust_pq/roles/keys.role
USES := --use bees_tempus_store --use bees_tempus_store_actor --use bees_tempus_node --use dangerous_bees_tempus_draws --use bees_tempus_bridge --use bees_tempus_test
GENERATED := dangerous_b1
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 "$(T)/bees_trust_gen.py" mfa -o lib edge.trust && \
	python3 "$(T)/bees_tempus_gen.py" spec edge.spec lib/bees_tempus_spec.silica && \
	python3 "$(T)/bees_tempus_gen.py" unit "$(SRC_T)/bees_tempus_node.silica.in" lib/bees_tempus_node.silica && \
	python3 "$(T)/bees_trust_gen.py" edge dangerous_b1 trust_root.part /dev/null && \
	python3 "$(T)/bees_tempus_gen.py" bridge dangerous_b1 dangerous_b1.silica trust_root.part $(USES) --part bees_tempus_node.part --part bees_tempus_bridge.part "$(ARGS_ROLE)" "$(KEYS_ROLE)" "$(ROLES)/b1.role" "$(ROLES)/bridge.role")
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
	@cd "$(LEAF_DIR)" && $(RM) $(GENERATED:=.silica) $(GENERATED:=.atoms) trust_root.part trust_root.atoms lib/bees_trust_mfa.silica lib/bees_tempus_spec.silica lib/bees_tempus_node.silica pqc_keys.sildat
