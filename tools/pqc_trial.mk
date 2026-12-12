# For a trial leaf that compiles PQC_encrypt's hosted package (ext/PQC_encrypt, the release silica.bom lists; `make ext`
# installs it). Include after tools/trial.mk. Before anything is compiled, tools/bees_pqc.py prepare gives the leaf links
# to the package's modules and to the modules of Silica's standard library it needs (lib/), and the sidecars and archives
# of the foreign functions behind the key store and the (:tcp) carrier (dangerous_exposure_source/). None of that is in git.
#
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
PQC_STDLIB ?= $(if $(wildcard $(dir $(SILICA_COMPILER))../stdlib/Supervisor.silica),$(abspath $(dir $(SILICA_COMPILER))../stdlib),$(SILICA_STDLIB))

bees_atoms: pqc-prepared
.PHONY: pqc-prepared
pqc-prepared:
	@out=$$(SILICA_STDLIB="$(PQC_STDLIB)" CC="$(CLANG)" CFLAGS="$(PLATFORM_CFLAGS)" $(PQC) prepare "$(LEAF)" $(foreach m,$(PQC_STDLIB_MODULES),--stdlib-module $(m)) 2>&1) || { \
		printf '%s\n' "$$out"; echo "FAIL: [$(LEAF_NAME)] could not be made ready for PQC_encrypt: run 'make ext' at the top of the repository"; exit 1; }
	@for n in $(PQC_BEES_NATIVE); do \
		$(MAKE) --no-print-directory -s -C "$(BEES_ROOT)/native" "$(BEES_ROOT)/native/dangerous_exposure_source/lib/libsilica_bees_$$n.a" > /dev/null || { \
			echo "FAIL: [$(LEAF_NAME)] native/dangerous_exposure_source/lib/libsilica_bees_$$n.a could not be built"; exit 1; }; \
		ln -sfn "$(BEES_ROOT)/native/dangerous_exposure_source/$$n" "$(LEAF)/dangerous_exposure_source/$$n" && \
		ln -sfn "$(BEES_ROOT)/native/dangerous_exposure_source/lib/libsilica_bees_$$n.a" "$(LEAF)/dangerous_exposure_source/lib/libsilica_bees_$$n.a" || exit 1; \
	done
