# T5: the TEMPUS link between two processes over real PQNoise sessions on 127.0.0.1 (tempus/2: development-plan/
# semp-pqnoise.md 14.12; tempus-design.md sections 4, 5, 17.6): the session link's pqIK form (src/trust/bees_pq_link.silica,
# through PQC_encrypt), the connection actor's admission (dangerous_bees_tempus_conn.silica), the channel binding (the
# advert's pub must be the key of the handshake) and the tempus whitelist with the token also checked (rulings OQ-3, NQ-4).
# ONE LEAF, TWO PROGRAMS: dangerous_l, a listener, and dangerous_d, a dialer; each is told its values when it starts
# (common.role). Two pairs (tools/run_tempus_link.py makes the identities and the tokens and runs them):
#   pair1  the dialer is an edge. Eight dials: admitted and a request answered; another peer's advert on this
#          connection (binding refused); a tempus_bridge token for a peer id the whitelist does not hold; a token under
#          the old kid (the one key_rotated frame); an expired token; the listener's address dialed with another node's
#          key (the handshake fails: the listener is not the holder of that key); and two where the DIALER refuses the
#          listener (its whitelist empty; its current kid another one)
#   pair2  the dialer is a bridge whose peer id the listener's whitelist holds: admitted with its tempus_bridge token;
#          refused with a tempus_edge token
# Outputs: pair1.l, pair1.d, pair2.l, pair2.d, and identity (the provisioning runs).
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
GEN := $(BEES_ROOT)/tools/bees_tempus_gen.py
ARGS_ROLE := $(BEES_ROOT)/src/tempus_test/tempus_args.role
GENERATED := dangerous_l dangerous_d
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 "$(GEN)" edge dangerous_l dangerous_l.silica "$(ARGS_ROLE)" common.role listen.role && \
	python3 "$(GEN)" edge dangerous_d dangerous_d.silica "$(ARGS_ROLE)" common.role dial.role)
# PQC_encrypt's hosted package is one unit of 567 KB, and its key store another large one: more than the 300 s a unit is
# given by default. TEMPUS checks tokens, so the package has the signer too.
SILICA_COMPILE_TIMEOUT := 5400
PQC_ACTORS := session hasher signer
PQC_STDLIB_MODULES := dangerous_tcp_carrier.silica dangerous_sockets.silica wireframe.silica wire_etf.silica
# TRUST's own foreign functions (the random source of a node's draws): native/trust
PQC_BEES_NATIVE := trust
PORT := $(shell python3 "$(BEES_ROOT)/tools/trial_ports.py" port t5_tempus_link 0)
TRIAL_RUN = $(PQC_TPM_RUN) python3 "$(BEES_ROOT)/tools/run_tempus_link.py" $(PORT)
GOLDEN_NAMES := identity pair1.l pair1.d pair2.l pair2.d
include $(BEES_ROOT)/tools/trial.mk
include $(BEES_ROOT)/tools/pqc_trial.mk

clean: clean-generated
.PHONY: clean-generated
clean-generated:
	@cd "$(LEAF_DIR)" && $(RM) $(GENERATED:=.silica) $(GENERATED:=.atoms) && rm -rf nodes
