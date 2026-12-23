# C20, node b (dangerous_b): a tempus node that serves calls, the callee (design 17.8; T9). A test program: lib/ lists the test unit.
# Generated while the makefiles are read: the MFA table of the functions tempus nodes may name (tools/bees_trust_gen.py
# mfa, edge.trust; --depth 12 is this node's term_depth_max, the net.depth its application passes: ruling NQ-28), the
# per-type permission specs (tools/bees_tempus_gen.py spec --tempus-node, edge.spec: only tempus_edge may be permitted
# anything, ruling NQ-26), the node unit, and the root unit (tools/bees_tempus_gen.py edge: the TEMPUS link part, the
# node part, the serve part and the roles). No TRUST side and no bees.config.
# The node's directory is also where it runs: PQC_encrypt keeps the node's identity in a key store here.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../../../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
ROLES := $(LEAF_DIR)/../../roles
T := $(BEES_ROOT)/tools
SRC_T := $(BEES_ROOT)/src/tempus
ARGS_ROLE := $(BEES_ROOT)/src/tempus_test/tempus_args.role
USES := --use bees_tempus_store --use bees_tempus_store_actor --use bees_tempus_node --use dangerous_bees_tempus_draws --use bees_tempus_test --use bees_tempus_bridge
PARTS := --part bees_tempus_node.part --part bees_tempus_serve.part
GENERATED := dangerous_b
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 "$(T)/bees_tempus_gen.py" unit "$(SRC_T)/bees_tempus_node.silica.in" lib/bees_tempus_node.silica && \
	python3 "$(T)/bees_trust_gen.py" mfa -o lib --depth 12 edge.trust && \
	python3 "$(T)/bees_tempus_gen.py" spec --tempus-node edge.spec lib/bees_tempus_spec.silica && \
	python3 "$(T)/bees_tempus_gen.py" edge dangerous_b dangerous_b.silica $(USES) $(PARTS) "$(ARGS_ROLE)" "$(ROLES)/b.role" "$(ROLES)/served.role")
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
	@cd "$(LEAF_DIR)" && $(RM) $(GENERATED:=.silica) $(GENERATED:=.atoms) lib/bees_tempus_node.silica lib/bees_trust_mfa.silica lib/bees_tempus_spec.silica pqc_keys.sildat
