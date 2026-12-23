# C16 node T: a plain TRUST node over PQNoise (the server of trials/n6_trust_pq with two whitelist entries: t_server.role,
# operator_none.role). It is told its identity and the bridges' TRUST keys when it starts (trials/n6_trust_pq/roles/keys.role).
# The node's directory is also where it runs: PQC_encrypt keeps the node's identity in a key store here.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../../../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
ROLES := $(LEAF_DIR)/../../roles
T := $(BEES_ROOT)/tools
KEYS_ROLE := $(BEES_ROOT)/trials/n6_trust_pq/roles/keys.role
GENERATED := dangerous_t
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 "$(T)/bees_trust_gen.py" mfa -o lib demo.trust && \
	python3 "$(T)/bees_trust_gen.py" edge dangerous_t dangerous_t.silica "$(KEYS_ROLE)" "$(ROLES)/t_server.role" "$(ROLES)/operator_none.role")
SILICA_COMPILE_TIMEOUT := 5400
PQC_STDLIB_MODULES := dangerous_tcp_carrier.silica dangerous_sockets.silica wireframe.silica wire_etf.silica
PQC_BEES_NATIVE := trust
include $(BEES_ROOT)/tools/trial.mk
include $(BEES_ROOT)/tools/pqc_trial.mk
PAIRED := $(ENTRIES)
clean: clean-generated
.PHONY: clean-generated
clean-generated:
	@cd "$(LEAF_DIR)" && $(RM) $(GENERATED:=.silica) $(GENERATED:=.atoms) lib/bees_trust_mfa.silica pqc_keys.sildat
