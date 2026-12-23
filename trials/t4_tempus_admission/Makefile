# T4: TEMPUS admission in one process (development-plan/tempus-design.md section 4; tempus/2: semp-pqnoise.md 14.12): the
# token rules and the two key operations (the SHA-512 identity, the producer's ML-DSA-87 signature with the context
# "tempus/2 token"), each a question to PQC_encrypt (:pqc_hasher, :pqc_signer) through src/tempus/bees_tempus_pq.silica.
# No carrier, no session, no clock: NOW is a fixed TEST-ONLY value.
# The cases are made when the trial runs (tools/bees_tempus_fixtures.py, with the Python extension and the `cryptography`
# package) and given to the program as arguments: an ML-DSA signature is not the same bytes on every run, so no fixture
# is kept in the tree. The golden is one verdict for each case; tools/test_bees_tempus_admission.py requires of every
# golden the verdict the Python extension's own checks give. PQC_encrypt verifies here what another implementation
# (OpenSSL, through `cryptography`) signed.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
GEN := $(BEES_ROOT)/tools/bees_tempus_gen.py
ARGS_ROLE := $(BEES_ROOT)/src/tempus_test/tempus_args.role
GENERATED := dangerous_admit
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 "$(GEN)" edge dangerous_admit dangerous_admit.silica "$(ARGS_ROLE)" admit.role)
SILICA_COMPILE_TIMEOUT := 5400
PQC_ACTORS := session hasher signer
PQC_STDLIB_MODULES := dangerous_tcp_carrier.silica dangerous_sockets.silica wireframe.silica wire_etf.silica
PQC_BEES_NATIVE := trust
TRIAL_RUN = $(PQC_TPM_RUN) python3 "$(BEES_ROOT)/tools/bees_tempus_fixtures.py" run dangerous_admit
GOLDEN_NAMES := dangerous_admit
include $(BEES_ROOT)/tools/trial.mk
include $(BEES_ROOT)/tools/pqc_trial.mk

clean: clean-generated
.PHONY: clean-generated
clean-generated:
	@cd "$(LEAF_DIR)" && $(RM) $(GENERATED:=.silica) $(GENERATED:=.atoms) && rm -rf nodes
