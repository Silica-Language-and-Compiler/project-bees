# C3 the Silica client (dangerous_c): the client library of example_tempus_clients/silica under the thin application
# client.role with the compiled-in scenario c.role (ruling OQ-21). It is told its values when it starts
# (src/tempus_test/tempus_args.role). The directory is also where it runs: its identity is in a key store here.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../../../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
ROLES := $(LEAF_DIR)/../../roles
T := $(BEES_ROOT)/tools
ARGS_ROLE := $(BEES_ROOT)/src/tempus_test/tempus_args.role
GENERATED := dangerous_c
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 "$(T)/bees_tempus_gen.py" edge dangerous_c dangerous_c.silica --use bees_tempus_client --part example_tempus_clients/silica/lib/bees_tempus_client.part "$(ARGS_ROLE)" "$(ROLES)/c.role" "$(ROLES)/client.role")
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
	@cd "$(LEAF_DIR)" && $(RM) $(GENERATED:=.silica) $(GENERATED:=.atoms) pqc_keys.sildat
