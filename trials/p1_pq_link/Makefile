# The TRUST session link alone (src/trust/bees_pq_link.silica): both ends in one program, over PQC_encrypt's hosted package.
# lib/bees_pq_link.silica is the link written for a relay (tools/bees_pq_gen.py); the rest of lib/ and
# dangerous_exposure_source/ are made by tools/pqc_trial.mk from ext/PQC_encrypt, which `make ext` installs from silica.bom.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
# PQC_encrypt's hosted package is one unit of 567 KB: it took about six minutes to compile on a busy Mac (2026-12-10),
# more than the 300 s a unit is given by default.
SILICA_COMPILE_TIMEOUT := 5400
# The program makes three identities, which PQC_encrypt keeps in its key store (pqc_keys.sildat here, and on macOS a key in
# the Keychain): every run begins from no store and leaves none.
TRIAL_BEFORE_RUN = $(PQC_FORGET) pqc_keys.sildat > /dev/null; $(PQC_TPM_BEFORE)
TRIAL_AFTER_RUN = $(PQC_FORGET) pqc_keys.sildat > /dev/null; $(PQC_TPM_AFTER)
include $(BEES_ROOT)/tools/trial.mk
include $(BEES_ROOT)/tools/pqc_trial.mk
