# TRUST between BEES nodes over PQNoise session links (development-plan/semp-pqnoise.md 14.5, step 3, and 14.7): N3's
# TRUST logic and N4.1's scenarios, with the session link (src/trust/bees_pq_link.silica) between TRUST and the language's
# (:tcp) carrier where N4.1 has the TLS link, and PQC_encrypt (ext/PQC_encrypt, listed in silica.bom) where N4.1 has OpenSSL.
# A peer's identity is the SHA-512 of its ML-KEM-1024 public key; its secret is in PQC_encrypt's key store and nowhere else.
#
# ONE LEAF, FOUR PROGRAMS. A node is a working directory (it holds the node's key store), and what a program is told at
# run time are its arguments (roles/keys.role), so one build serves every node:
#   dangerous_s_main       node a, the server (roles/server.role; no operator)
#   dangerous_s_negative   node a with the operator that resets whitelist entry 0 after 9 s (N3's negative suite)
#   dangerous_c_scenario   a client: N3's scenario set (hello and token_issue, the token fast path, a cast, a binary)
#   dangerous_c_negative   a client: N3's negative suite, steps 2 to 16, its raw peers on session links
# tools/run_trust_pq.py makes the identities, runs the pairs and says what each output is.
#
# lib/ holds links to BEES's units (dangerous_bees_trust in the form written for a session link, src/trust/pq/) and to the
# demo service of N3; the rest of lib/ and dangerous_exposure_source/ are made by tools/pqc_trial.mk and are not in git.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
ROLES := $(LEAF_DIR)/roles
N4_ROLES := $(BEES_ROOT)/trials/n4_trust_tls/roles
GEN := $(BEES_ROOT)/tools/bees_trust_gen.py
EDGE := python3 "$(GEN)" edge --link pq
GENERATED := dangerous_s_main dangerous_s_negative dangerous_c_scenario dangerous_c_negative
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 "$(GEN)" mfa -o lib demo.trust && \
	$(EDGE) dangerous_s_main dangerous_s_main.silica $(ROLES)/keys.role $(ROLES)/server.role $(N4_ROLES)/operator_none.role && \
	$(EDGE) dangerous_s_negative dangerous_s_negative.silica $(ROLES)/keys.role $(ROLES)/server.role $(ROLES)/operator_reset.role && \
	$(EDGE) dangerous_c_scenario dangerous_c_scenario.silica $(ROLES)/keys.role $(ROLES)/client_common.role $(ROLES)/client_scenario.role && \
	$(EDGE) dangerous_c_negative dangerous_c_negative.silica $(ROLES)/keys.role $(ROLES)/client_common.role $(ROLES)/client_negative.role)
# PQC_encrypt's hosted package is one unit of 567 KB, and its key store another large one: more than the 300 s a unit is
# given by default.
SILICA_COMPILE_TIMEOUT := 5400
PQC_STDLIB_MODULES := dangerous_tcp_carrier.silica dangerous_sockets.silica wireframe.silica wire_etf.silica
# TRUST's own foreign functions (random bytes for tokens, the constant-time comparison): native/trust
PQC_BEES_NATIVE := trust
PORT_S := $(shell python3 "$(BEES_ROOT)/tools/trial_ports.py" port n6_trust_pq 0)
# the runner makes nodes/ afresh at its start and takes the key stores away at its end
TRIAL_RUN = $(PQC_TPM_RUN) python3 "$(BEES_ROOT)/tools/run_trust_pq.py" $(PORT_S)
GOLDEN_NAMES := identity scenario.a scenario.b negative.a negative.b unlisted.a unlisted.b wrongkey.a wrongkey.b \
	badkey.a nospec.a nospec.b wrongpin.a wrongpin.b silent.a
include $(BEES_ROOT)/tools/trial.mk
include $(BEES_ROOT)/tools/pqc_trial.mk

clean: clean-generated
.PHONY: clean-generated
clean-generated:
	@cd "$(LEAF_DIR)" && $(RM) $(GENERATED:=.silica) $(GENERATED:=.atoms) lib/bees_trust_mfa.silica
