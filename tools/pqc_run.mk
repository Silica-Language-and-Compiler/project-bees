# For a Makefile that RUNS the programs of several leaves that use PQC_encrypt (a trial whose nodes are built each in
# its own directory under nodes/, each of which includes tools/pqc_trial.mk) and is not such a leaf itself. Include
# after tools/silica.mk. It gives PQC_TPM_RUN and PQC_FORGET as tools/pqc_trial.mk does: on Linux the key store keeps
# its key-encryption keys in a TPM 2.0, and a trial's programs are given a software TPM of their own for the run.
PQC_FORGET := python3 "$(BEES_ROOT)/tools/bees_pqc.py" forget
ifeq ($(BEES_PLATFORM),linux)
ifeq ($(PQC_TPM_TCTI),)
PQC_TPM_RUN := bash "$(BEES_ROOT)/ext/PQC_encrypt/tools/swtpm.sh" run
endif
endif
