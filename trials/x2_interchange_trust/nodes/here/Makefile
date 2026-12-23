# x2_interchange_trust node here: the TRUST node of THIS machine (the machine the driver runs on). Built and run by tools/bees_interchange.py on the
# machine that runs the node; never by `make integrate` (the trial has no leaf Makefile). Its link is the PQNoise session
# link (pqKK, prologue trust/2) through PQC_encrypt, as every TRUST node's is (roadmap D60).
#
# TWO PROGRAMS, those of trials/n6_trust_pq with this trial's addresses (../../x2_roles.py writes the roles into roles/):
#   dangerous_here_serve   the server of n6 (node a): it listens on X_LISTEN:X_PORT
#   dangerous_here_call    the client of n6 with its scenario set: it calls the server at X_SERVER, node there's
# A node is a working directory, which holds its key store; what a program is told at run time are its arguments (n6's
# roles/keys.role). The driver makes each identity on the machine that holds it and carries the public keys across.
# X_SERVER, X_HERE_LISTEN and X_HERE_HOST come from the driver, so no tracked file names a machine.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../../../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
GEN := $(BEES_ROOT)/tools/bees_trust_gen.py
EDGE := python3 "$(GEN)" edge
X_PORT := $(shell python3 "$(BEES_ROOT)/tools/trial_ports.py" port x2_interchange_trust 1)
X_CLIENT_PORT := $(shell python3 "$(BEES_ROOT)/tools/trial_ports.py" port x2_interchange_trust 2)
# what node here binds: 127.0.0.1 (the remote reaches it through an ssh -R forward, the default), or 0.0.0.0 (the
# driver's --here-address: the remote dials this machine directly)
X_HERE_LISTEN ?= 127.0.0.1
X_LISTEN := $(X_HERE_LISTEN)
# the server this machine's client calls (192.0.2.1 is a documentation address: a build without the driver names nobody)
X_SERVER ?= 192.0.2.1:22900
GENERATED := dangerous_here_serve dangerous_here_call
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 ../../x2_roles.py roles "$(X_LISTEN)" "$(X_PORT)" "$(X_SERVER)" "$(X_CLIENT_PORT)" && \
	python3 "$(GEN)" mfa -o lib demo.trust && \
	$(EDGE) dangerous_here_serve dangerous_here_serve.silica roles/keys.role roles/server.role roles/operator_none.role && \
	$(EDGE) dangerous_here_call dangerous_here_call.silica roles/keys.role roles/client_common.role roles/client_scenario.role)
# PQC_encrypt's hosted package is one unit of 567 KB, and its key store another large one: more than the 300 s a unit is
# given by default.
SILICA_COMPILE_TIMEOUT := 5400
PQC_STDLIB_MODULES := dangerous_tcp_carrier.silica dangerous_sockets.silica wireframe.silica wire_etf.silica
# TRUST's own foreign functions (random bytes for tokens, the constant-time comparison): native/trust
PQC_BEES_NATIVE := trust
include $(BEES_ROOT)/tools/trial.mk
include $(BEES_ROOT)/tools/pqc_trial.mk

clean: clean-generated
.PHONY: clean-generated
clean-generated:
	@cd "$(LEAF_DIR)" && $(RM) -r $(GENERATED:=.silica) $(GENERATED:=.atoms) lib/bees_trust_mfa.silica roles ids .interchange_stamp
