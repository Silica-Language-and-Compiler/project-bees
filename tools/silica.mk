# Shared Silica toolchain settings for every BEES Makefile.
#
# Include after setting BEES_ROOT (absolute path of the repository root, no trailing slash).
#
# The compiler is the latest release of Silica, as the silica command line installs it: ~/.silica/bin/silica-compiler,
# with the standard library sources of the same release in ~/.silica/stdlib (`make compilers` runs `silica update`).
# BEES pins no compiler: it floats to the latest release on every platform (the owner's decision, 2026-12-12).
# tools/silica.generation records, one line for each platform, the generation the trials were last run with; nothing
# is refused for differing from it (tools/bees_compiler.py). A machine without the command line falls back to a
# Silica checkout beside this repository (SILICA_ROOT). Override on the command line:
#   make SILICA_COMPILER=/path/to/silica-compiler

SILICA_HOME ?= $(HOME)/.silica
SILICA_ROOT ?= $(abspath $(BEES_ROOT)/../silica)
ifeq ($(filter command line,$(origin SILICA_COMPILER)),)
SILICA_COMPILER := $(or $(wildcard $(SILICA_HOME)/bin/silica-compiler),$(SILICA_ROOT)/binaries/silica-compiler)
endif

# The standard library sources must be the ones of the compiler in use: the command line keeps them beside its compilers
# (<compiler's folder>/../stdlib); a checkout has them in compiler/stdlib.
SILICA_STDLIB := $(if $(wildcard $(dir $(SILICA_COMPILER))../stdlib/Supervisor.silica),$(abspath $(dir $(SILICA_COMPILER))../stdlib),$(SILICA_ROOT)/compiler/stdlib)

# A trial's lib/ reaches the language's own units (the carriers, wireframe, wire_etf, Supervisor, the store) through links
# to build/silica_stdlib, which is itself a link, made here, to the standard library in use. So no link in git names a
# folder outside the repository, and every machine builds with the standard library of its own compiler.
# The link is left alone when the standard library named is not there (a test that runs make with made-up paths).
_BEES_STDLIB_LINK := $(shell l="$(BEES_ROOT)/build/silica_stdlib"; [ "$$(readlink "$$l" 2>/dev/null)" = "$(SILICA_STDLIB)" ] || [ ! -f "$(SILICA_STDLIB)/Supervisor.silica" ] || { mkdir -p "$(BEES_ROOT)/build" && ln -sfn "$(SILICA_STDLIB)" "$$l"; })

# The platform (tools/platform.mk): BEES_PLATFORM (native/ directory) and BEES_PLATFORM_ID (the golden-name infix). Everything
# the build needs that exists on one platform only (assembler/linker flags, the clang to prefer, BSD sed, where OpenSSL is)
# comes from native/$(BEES_PLATFORM)/platform.mk.
include $(BEES_ROOT)/tools/platform.mk

# Assembler and linker. The entry symbol is `main` (no C runtime, no leading underscore): the platform's flags say so.
CLANG ?= $(or $(PLATFORM_CLANG),clang)
ASFLAGS := $(PLATFORM_ASFLAGS)
LDFLAGS := $(PLATFORM_LDFLAGS)

# A golden is NAME.$(BEES_PLATFORM_ID).scout / .golden_fail: a run compares only against its own platform's golden (tools/platform_id.py).
# GOLD(name, ext) -> NAME.ID.EXT for shell or make text.
GOLD_SUFFIX := .$(BEES_PLATFORM_ID)
# in-place sed (BSD and GNU differ; native/$(BEES_PLATFORM)/platform.mk)
SED_I := $(PLATFORM_SED_INPLACE)

# Process-per-unit reclaim loop: exit 75 means "restart me for the next unit" (Silica's
# trials/silica_compiler.mk). Exit 142 is the per-unit alarm.
SILICA_COMPILE_TIMEOUT ?= 300
# Under tools/run_all_trials.sh the compiler runs inside a slot (tools/with_slot.py): at most BEES_COMPILE_SLOTS compiles at a time.
WITH_SLOT := python3 "$(BEES_ROOT)/tools/with_slot.py"
define RUN_SILICA_COMPILER
	while true; do \
		$(WITH_SLOT) perl -e 'alarm shift @ARGV; exec @ARGV' $(SILICA_COMPILE_TIMEOUT) "$(SILICA_COMPILER)"; \
		ec=$$?; \
		if [ $$ec -eq 0 ]; then break; fi; \
		if [ $$ec -eq 75 ]; then continue; fi; \
		if [ $$ec -eq 142 ]; then echo "FAIL: compiler timed out after $(SILICA_COMPILE_TIMEOUT)s"; fi; \
		exit $$ec; \
	done
endef

# Run one trial executable with a wall-clock limit, capture stdout+stderr and the exit code.
# Addresses printed by the runtime (actor_id: 0x...) vary between runs and are normalised. So is the end of a fault line: the
# runtime adds the actor and its stack (actor=, sbase=, ssize=) only when the fault is on an actor's stack, and for one
# program that differs from run to run on Linux AArch64 (trials/m2_ffi_shapes, dangerous_sd15_same_unit_adapter).
SILICA_RUN_TIMEOUT ?= 120
# A trial whose main ends in wait_for_exit() has a NAME.wait_for_exit file holding the marker line
# after which "exit" is fed to it (tools/run_trial.py); every other trial runs with stdin closed.
# A leaf whose program needs more main-thread stack than a platform's default sets NEEDS_MAIN_STACK := 1 before including
# trial.mk. Where the platform sizes that stack by the process limit (PLATFORM_MAIN_STACK_KB, Linux), the entry is run under
# `ulimit -s`; where the link sizes it (macOS, -stack_size in PLATFORM_LDFLAGS), every program has it already.
define RUN_TRIAL
	if [ -f "$(1).wait_for_exit" ]; then \
		"$(BEES_ROOT)/tools/run_trial.py" "$(1)" "$(2)" "$$(cat "$(1).wait_for_exit")"; \
	else \
		( $(if $(and $(NEEDS_MAIN_STACK),$(PLATFORM_MAIN_STACK_KB)),ulimit -s $(PLATFORM_MAIN_STACK_KB) && )exec perl -e 'alarm shift @ARGV; exec @ARGV' $(SILICA_RUN_TIMEOUT) "$(1)" ) < /dev/null > "$(2)" 2>&1; rc=$$?; \
		printf 'exit=%s\n' "$$rc" >> "$(2)"; \
	fi; \
	$(SED_I) -E -e 's/0x[0-9a-f]{6,}/0xADDR/g' -e '/\[silica\] fault at /s/  actor=0xADDR  sbase=0xADDR  ssize=0xADDR$$//' "$(2)"
endef

# TRUST over TLS (N4.1): a program whose silica.link names the TLS engine's archive (libsilica_bees_tls.a) is linked with the
# programmer-installed OpenSSL (D40; BEES ships none). OPENSSL_PREFIX as in native/Makefile.
OPENSSL_PREFIX ?= $(firstword $(foreach p,$(PLATFORM_OPENSSL_DIRS),$(if $(wildcard $(p)/include/openssl/ssl.h),$(p))))
OPENSSL_LIBDIR_FLAGS := $(if $(OPENSSL_PREFIX),-L$(OPENSSL_PREFIX)/lib $(if $(PLATFORM_RPATH_FLAG),$(PLATFORM_RPATH_FLAG)$(OPENSSL_PREFIX)/lib))
OPENSSL_LDFLAGS := $(OPENSSL_LIBDIR_FLAGS) -lssl -lcrypto
# A platform whose bees_platform.h functions call OpenSSL (Linux: MD5 for the Erlang cookie scheme) links libcrypto into every
# program that names the native archive (libsilica_bees_native.a); empty elsewhere.
NATIVE_CRYPTO_LDFLAGS := $(if $(PLATFORM_NATIVE_NEEDS_CRYPTO),$(OPENSSL_LIBDIR_FLAGS) -lcrypto)

# The runtime prints "[silica] root actor exited (no supervisor)" on stderr when an unsupervised actor ends. Since Silica
# commit 71009f96f8 the language's carriers end with their link, so a pair trial prints it once per carrier, and stderr can
# land in the middle of a stdout line ("client: answer seq [silica] root actor exited (no supervisor)\n1"). The pair trials
# remove it with its newline wherever it lands (a whole line, or inside one, which rejoins the stdout line).
STRIP_ROOT_EXIT = perl -0pi -e 's/\[silica\] root actor exited \(no supervisor\)\n//g'
# A program without its own failure reporter gets the runtime's report of every actor end on stderr, so since 71009f96f8 also
# the carrier's own `:normal` end; its place among the stdout lines varies. STRIP_CARRIER_END removes exactly that report (reason
# :normal, call stack in dangerous_tcp_carrier_carrier) and the root-actor line; any other report stays in the output.
STRIP_CARRIER_END = perl -0pi -e 's/\[silica\] root actor exited \(no supervisor\)\n//g; s/\n?=== Silica Actor Failure ===\n(?:(?!=== End).)*?reason:\s+:normal\n(?:(?!=== End).)*?dangerous_tcp_carrier_carrier\n(?:(?!=== End).)*?=== End Silica Actor Failure ===\n\n?//gs'

# A (:tcp) carrier whose connection the peer closes while bytes sent to it are unread ends with `(:explicit, :link_lost)` when the
# kernel answers the write with a reset, and the runtime reports that end as an actor failure (development-plan/silica-defects.md,
# the note "A connection the server closes while the client's bytes are unread"). Whether the reset arrives before the
# program ends depends on the kernel and the load: macOS did not show it, Linux x86-64 and AArch64 show it in some runs (a root
# carrier, call stack dangerous_tcp_carrier_carrier). The trials that close a connection on purpose (TRUST refusals) remove that
# one report; the owner's own `(:link_down, _)` line stays in the output, and any other report stays too.
STRIP_CARRIER_LINK_LOST = perl -0pi -e 's/\n?=== Silica Actor Failure ===\n(?:(?!=== End).)*?reason:\s+\(:explicit, :link_lost\)\n(?:(?!=== End).)*?dangerous_tcp_carrier_carrier\n(?:(?!=== End).)*?=== End Silica Actor Failure ===\n\n?//gs'

# TRUST negative suite (trials/n3_trust, trials/n4_trust_tls), the server's output: the call demo:slow times out, which (1) makes the
# connection actor report the late result when the abandoned worker's answer arrives and (2) makes the fingerprint's actor print
# `suspicion ... raised by timeout` and `quarantined ... above suspicion_limit`. On a machine with many cores (2) is printed at the
# timeout and (1) when the worker ends, a quarter of a second later. On a two-core machine the fingerprint's actor does not run
# until the busy worker ends (measured on the Linux box: 1.1 s after the timeout, in the same millisecond as the late result), so
# two actors print at once and the three lines come in any order (2 of 5 runs differed). The late-result line is moved after the
# quarantine line when it lands directly before it or before the suspicion line; all three lines stay in the output and are compared.
TRUST_LATE_RESULT_LAST = perl -0pi -e 's/^(\[trust audit\] late_result_dropped [^\n]*\n)((?:\[trust audit\] suspicion [^\n]*raised by timeout[^\n]*\n)?\[trust audit\] quarantined [^\n]*above suspicion_limit[^\n]*\n)/$$2$$1/mg'

.PHONY: check-compiler
check-compiler:
	@if [ ! -x "$(SILICA_COMPILER)" ]; then echo "FAIL: no silica-compiler at $(SILICA_COMPILER)"; exit 1; fi
	@SILICA_COMPILER="$(SILICA_COMPILER)" python3 "$(BEES_ROOT)/tools/bees_compiler.py" show
