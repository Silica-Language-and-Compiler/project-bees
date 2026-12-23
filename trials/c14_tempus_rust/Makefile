# C14: the client half of the Rust TEMPUS extension (example_tempus_clients/rust, command line tempus-client) against real nodes on this machine, and against the
# Python test support. example_tempus_clients/rust/README.md says what the steps show; the steps themselves are in
# client_walk.py and, with each result, in the golden of `rust`.
#   dangerous_n  node N, a test program (externally driven, with the test unit of src/tempus_test; its clock is the
#                trial's 1500): it joins through the Rust client's sentinel listener and is then dialed by the Rust client
#   dangerous_p  node P, not a test program: it reads the system clock; it joins through a second Rust listener
#   rust         the Rust client's own lines: every step the trial tool ran and the outcome line the client printed
# client_walk.py starts the processes, runs the Rust command line for each step, checks each step's
# line, and stops everything. The Rust client sends no test-only frame: the ticks that make node N shuffle are sent by
# the trial tool through the Python test support. What a client cannot see (a node's view, the reason of a refusal) is
# in the nodes' goldens (ruling NQ-1).
# tempus/2 (development-plan/semp-pqnoise.md 14.12): each node's identity is made by a provisioning run in its own
# directory (nodes/NAME: its key store is there) and its values are arguments (src/tempus_test/tempus_args.role); a
# node's peer id is written <n> or <p> in every output. The Silica nodes are built with PQC_encrypt.
# Rust is installed on the Mac only. Without a Rust toolchain the leaf fails and says so; the runner does not run it on a platform it is not
# declared for (the file `platforms` of this directory: N/A there), and its goldens are Mac goldens with no Linux twin.
# Needs Python 3 with the `cryptography` package, 50.0.2 or later (the Python test support is the other side of part X
# and sends the test-only ticks). Nothing is fetched.
# Files this trial writes while it runs: keys/ (public keys and tokens as hex, for the Rust command line) and nodes/.
# Post-processing: tools/bees_tempus_reports.py (the runtime's reports of actors that ended normally land anywhere).
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
GEN := $(BEES_ROOT)/tools/bees_tempus_gen.py
SRC_T := $(BEES_ROOT)/src/tempus
ARGS_ROLE := $(BEES_ROOT)/src/tempus_test/tempus_args.role
RUST_DIR := $(BEES_ROOT)/example_tempus_clients/rust
CARGO ?= $(or $(shell command -v cargo 2>/dev/null),$(wildcard $(HOME)/.cargo/bin/cargo))
NODE_USES := --use bees_tempus_store --use bees_tempus_store_actor --use bees_tempus_node --use dangerous_bees_tempus_draws
GENERATED := dangerous_n dangerous_p
HAVE_RUST := $(if $(CARGO),yes)
ifeq ($(HAVE_RUST),yes)
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 "$(GEN)" unit "$(SRC_T)/bees_tempus_node.silica.in" lib/bees_tempus_node.silica && \
	python3 "$(GEN)" edge dangerous_n dangerous_n.silica $(NODE_USES) --use bees_tempus_test --part bees_tempus_node.part "$(ARGS_ROLE)" n.role node.role && \
	python3 "$(GEN)" edge dangerous_p dangerous_p.silica $(NODE_USES) --part bees_tempus_node.part "$(ARGS_ROLE)" p.role node.role)
SILICA_COMPILE_TIMEOUT := 5400
PQC_ACTORS := session hasher signer
PQC_STDLIB_MODULES := dangerous_tcp_carrier.silica dangerous_sockets.silica wireframe.silica wire_etf.silica
PQC_BEES_NATIVE := trust
TRIAL_RUN = $(PQC_TPM_RUN) python3 client_walk.py . "$(RUST_DIR)/target/debug/tempus-client" && python3 "$(BEES_ROOT)/tools/bees_tempus_reports.py" dangerous_n.sout dangerous_p.sout
GOLDEN_NAMES := dangerous_n dangerous_p rust
include $(BEES_ROOT)/tools/trial.mk
include $(BEES_ROOT)/tools/pqc_trial.mk

# the Rust client and its unit tests (they compare its bytes with the goldens of trials/t2_tempus_frames), and the
# Python test support, before anything of Silica is compiled
bees_atoms: rust-client
.PHONY: rust-client clean-generated
rust-client:
	@python3 -c "from cryptography.hazmat.primitives.asymmetric import mlkem, mldsa" 2> /dev/null || { echo "FAIL: [c14_tempus_rust] needs Python 3 with the cryptography package, 50.0.2 or later (ML-KEM-1024 and ML-DSA-87)"; exit 1; }
	@$(MAKE) --no-print-directory -C "$(RUST_DIR)" test
clean: clean-generated
clean-generated:
	@cd "$(LEAF_DIR)" && $(RM) $(GENERATED:=.silica) $(GENERATED:=.atoms) lib/bees_tempus_node.silica && rm -rf nodes keys
else
# no Rust toolchain on this machine: the leaf FAILS and says so (a trial never skips by itself). tools/run_all_trials.py does not run it
# on a platform it is not declared for (trials/c14_tempus_rust/platforms), where it is reported N/A.
.PHONY: build run integrate record-golden clean
build run integrate record-golden:
	@echo "FAIL: [c14_tempus_rust] no Rust toolchain (cargo) is installed, on PATH or under ~/.cargo/bin; this trial needs it (example_tempus_clients/rust/README.md)"; exit 1
clean:
	@cd "$(LEAF_DIR)" && rm -rf nodes keys
endif
