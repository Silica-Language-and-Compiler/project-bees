# C4 (T7's checks that need no configuration reader; design 16.2 row 28): a TEMPUS node refuses to start on values its
# application passes that break a rule. ONE program, dangerous_boot (boot.role), run once for each rule with the name
# of the value that is to be wrong (tools/bees_tempus_trial.py c4): each run prints the boot's one refusal line and
# ends with 1; the run `none` shows that the values are good when nothing is made wrong. Outputs: boot.CASE.
# Nothing listens (port 24300 is a value only) and no key store is used: the boot judges values, so the identity is a
# TEST-ONLY key from a fixed seed, made by the runner.
# The bridge's own refusals of its limits (bees_tempus_bridge@lim_why) are not here: they need a bridge program.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
GEN := $(BEES_ROOT)/tools/bees_tempus_gen.py
SRC_T := $(BEES_ROOT)/src/tempus
ARGS_ROLE := $(BEES_ROOT)/src/tempus_test/tempus_args.role
GENERATED := dangerous_boot
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 "$(GEN)" unit "$(SRC_T)/bees_tempus_node.silica.in" lib/bees_tempus_node.silica && \
	python3 "$(GEN)" edge dangerous_boot dangerous_boot.silica --use bees_tempus_store --use bees_tempus_store_actor --use bees_tempus_node --use dangerous_bees_tempus_draws --part bees_tempus_node.part "$(ARGS_ROLE)" boot.role)
SILICA_COMPILE_TIMEOUT := 5400
PQC_ACTORS := session hasher signer
PQC_STDLIB_MODULES := dangerous_tcp_carrier.silica dangerous_sockets.silica wireframe.silica wire_etf.silica
PQC_BEES_NATIVE := trust
BOOT_CASES := none any shuffle capacity token producer clockback pub handle sentinel_key
TRIAL_RUN = python3 "$(BEES_ROOT)/tools/bees_tempus_trial.py" c4 . $(BOOT_CASES)
GOLDEN_NAMES := $(addprefix boot.,$(BOOT_CASES))
include $(BEES_ROOT)/tools/trial.mk
include $(BEES_ROOT)/tools/pqc_trial.mk

clean: clean-generated
.PHONY: clean-generated
clean-generated:
	@cd "$(LEAF_DIR)" && $(RM) $(GENERATED:=.silica) $(GENERATED:=.atoms) lib/bees_tempus_node.silica
