# For a trial leaf that compiles a package of PQC_encrypt (ext/PQC_encrypt, the release silica.bom records; `make ext`
# installs it). Include after tools/trial.mk. Before anything is compiled, tools/bees_pqc.py prepare has the release's
# own tool make a package with the leaf's actors and nothing else (build/pqc_encrypt/package/), and gives the leaf links
# to the package's modules and to the modules of Silica's standard library it needs (lib/), and the sidecars and archives
# of the foreign functions behind the key store and the (:tcp) carrier (dangerous_exposure_source/). None of that is in git.
#
#   PQC_ACTORS           (optional, set before the include) the actors of the package, by PQC_encrypt's short names.
#                        The default is what a TRUST node uses: session hasher. TEMPUS adds signer. BEES uses no other
#                        (tools/bees_pqc.py refuses one), and no BEAM-mode leaf includes this file.
#   PQC_STDLIB_MODULES   (optional, set before the include) more modules of Silica's standard library for lib/,
#                        e.g. dangerous_tcp_carrier.silica dangerous_sockets.silica
#   PQC_BEES_NATIVE      (optional, set before the include) BEES's own foreign functions the leaf's programs use, by the
#                        name of their folder under native/dangerous_exposure_source (e.g. trust): the leaf gets a link
#                        to the folder (the sidecar) and to its archive, libsilica_bees_NAME.a, which native/Makefile builds
#   PQC_FORGET           takes away key stores a run left: `$(PQC_FORGET) nodes/a/pqc_keys.sildat` (the file, and on macOS
#                        its keys in the Keychain). A program built afresh cannot open a store an earlier build made
#                        (a Keychain item belongs to the program that made it), so every run begins from none.
#
# Silica's standard library sources must be the ones of the compiler in use: the silica command line's
# (<compiler's folder>/../stdlib) when the compiler is its own, else SILICA_STDLIB of tools/silica.mk.
PQC := python3 "$(BEES_ROOT)/tools/bees_pqc.py"
PQC_FORGET := $(PQC) forget
# On Linux the key store keeps its key-encryption keys in a TPM 2.0. A trial's programs are given a software TPM of their
# own (swtpm, started on a fresh folder and taken away afterwards: PQC_encrypt's tools/swtpm.sh), so a trial never touches
# the machine's TPM and leaves nothing in one; set PQC_TPM_TCTI to run against another. Elsewhere these are empty.
# A program reads PQC_TPM_TCTI only when the key store's foreign functions were built to (PQC_encrypt v0.2.0 and later:
# -DPQC_TPM_TCTI_FROM_ENV), so a trial's are (PQC_PREPARE_FLAGS); a program for use is built without, and then uses the
# machine's TPM whatever its environment says.
#   PQC_TPM_RUN          put before the command of a leaf's TRIAL_RUN
#   PQC_TPM_BEFORE, PQC_TPM_AFTER   put in TRIAL_BEFORE_RUN and TRIAL_AFTER_RUN of a leaf that runs its entries the ordinary way
PQC_ACTORS ?= session hasher
PQC_PREPARE_FLAGS := --actors "$(strip $(PQC_ACTORS))"
ifeq ($(BEES_PLATFORM),linux)
PQC_PREPARE_FLAGS += --tpm-from-env
ifeq ($(PQC_TPM_TCTI),)
PQC_SWTPM := bash "$(BEES_ROOT)/ext/PQC_encrypt/tools/swtpm.sh"
PQC_TPM_RUN := $(PQC_SWTPM) run
PQC_TPM_BEFORE = PQC_TPM_TCTI="$$($(PQC_SWTPM) start "$(LEAF)/.pqc_swtpm")" && export PQC_TPM_TCTI;
PQC_TPM_AFTER = $(PQC_SWTPM) stop "$(LEAF)/.pqc_swtpm"; $(RM) -r "$(LEAF)/.pqc_swtpm";
endif
endif
PQC_STDLIB ?= $(if $(wildcard $(dir $(SILICA_COMPILER))../stdlib/Supervisor.silica),$(abspath $(dir $(SILICA_COMPILER))../stdlib),$(SILICA_STDLIB))

bees_atoms: pqc-prepared
.PHONY: pqc-prepared
pqc-prepared:
	@out=$$(SILICA_STDLIB="$(PQC_STDLIB)" CC="$(CLANG)" CFLAGS="$(PLATFORM_CFLAGS)" $(PQC) prepare "$(LEAF)" $(PQC_PREPARE_FLAGS) $(foreach m,$(PQC_STDLIB_MODULES),--stdlib-module $(m)) 2>&1) || { \
		printf '%s\n' "$$out"; echo "FAIL: [$(LEAF_NAME)] could not be made ready for PQC_encrypt: run 'make ext' at the top of the repository"; exit 1; }
	@for n in $(PQC_BEES_NATIVE); do \
		$(MAKE) --no-print-directory -s -C "$(BEES_ROOT)/native" "$(BEES_ROOT)/native/dangerous_exposure_source/lib/libsilica_bees_$$n.a" > /dev/null || { \
			echo "FAIL: [$(LEAF_NAME)] native/dangerous_exposure_source/lib/libsilica_bees_$$n.a could not be built"; exit 1; }; \
		ln -sfn "$(BEES_ROOT)/native/dangerous_exposure_source/$$n" "$(LEAF)/dangerous_exposure_source/$$n" && \
		ln -sfn "$(BEES_ROOT)/native/dangerous_exposure_source/lib/libsilica_bees_$$n.a" "$(LEAF)/dangerous_exposure_source/lib/libsilica_bees_$$n.a" || exit 1; \
	done
