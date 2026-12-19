# N5's windowed multiplexing for TRUST (sessions, B2) over PQNoise session links (development-plan/semp-pqnoise.md 14.7):
# the session actors of trials/n5_trust_mux_tls, unchanged, with the session link (src/trust/bees_pq_link.silica) between
# them and the language's (:tcp) carrier where that trial has the TLS link. The peer identity is the SHA-512 of its
# ML-KEM-1024 public key. The roles are that trial's, with each program's record and keys built from its arguments
# (roles/keys.role), as in trials/n6_trust_pq.
#
# ONE LEAF, FIVE PROGRAMS, built with the session code (mfa --link pq --sessions 4):
#   dangerous_s_main         node a, the multiplexing server
#   dangerous_c_interleave   several requests at once on one connection, answers out of order; telemetry; metrics
#   dangerous_c_deny         goaway deny, suspicion per request, a failed request does not end the session, quarantine
#   dangerous_c_protocol     goaway protocol (malformed and oversize frames mid-session), an invalid token, a duplicate req_id
#   dangerous_c_cancel       cancel by close (trpc_close, and a raw peer that closes)
# tools/run_trust_pq.py makes the identities and runs the pairs.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
ROLES := $(LEAF_DIR)/roles
N5_ROLES := $(BEES_ROOT)/trials/n5_trust_mux_tls/roles
GEN := $(BEES_ROOT)/tools/bees_trust_gen.py
EDGE := python3 "$(GEN)" edge --link pq
CLIENT := $(ROLES)/keys.role $(ROLES)/client_common.role $(ROLES)/client_raw.role
GENERATED := dangerous_s_main dangerous_c_interleave dangerous_c_deny dangerous_c_protocol dangerous_c_cancel
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 "$(GEN)" mfa -o lib --link pq --sessions 4 demo.trust && \
	$(EDGE) dangerous_s_main dangerous_s_main.silica $(ROLES)/keys.role $(ROLES)/server.role $(N5_ROLES)/operator_none.role && \
	$(EDGE) dangerous_c_interleave dangerous_c_interleave.silica $(CLIENT) $(ROLES)/client_interleave.role && \
	$(EDGE) dangerous_c_deny dangerous_c_deny.silica $(CLIENT) $(ROLES)/client_deny.role && \
	$(EDGE) dangerous_c_protocol dangerous_c_protocol.silica $(CLIENT) $(ROLES)/client_protocol.role && \
	$(EDGE) dangerous_c_cancel dangerous_c_cancel.silica $(CLIENT) $(ROLES)/client_cancel.role)
# PQC_encrypt's hosted package is one unit of 567 KB, and its key store another large one: more than the 300 s a unit is
# given by default.
SILICA_COMPILE_TIMEOUT := 5400
PQC_STDLIB_MODULES := dangerous_tcp_carrier.silica dangerous_sockets.silica wireframe.silica wire_etf.silica
# TRUST's own foreign functions (random bytes for tokens, the constant-time comparison): native/trust
PQC_BEES_NATIVE := trust
PORT_S := $(shell python3 "$(BEES_ROOT)/tools/trial_ports.py" port n7_trust_mux_pq 0)
TRIAL_RUN = $(PQC_TPM_RUN) python3 "$(BEES_ROOT)/tools/run_trust_pq.py" $(PORT_S)
GOLDEN_NAMES := identity interleave.a interleave.b deny.a deny.b protocol.a protocol.b cancel.a cancel.b
include $(BEES_ROOT)/tools/trial.mk
include $(BEES_ROOT)/tools/pqc_trial.mk

clean: clean-generated
.PHONY: clean-generated
clean-generated:
	@cd "$(LEAF_DIR)" && $(RM) $(GENERATED:=.silica) $(GENERATED:=.atoms) lib/bees_trust_mfa.silica lib/bees_trust_slots.silica lib/dangerous_bees_trust_mux.silica
