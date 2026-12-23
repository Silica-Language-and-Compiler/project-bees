# x2_interchange_trust node there: the TRUST node of the REMOTE machine. Built and run by tools/bees_interchange.py on the
# machine that runs the node; never by `make integrate` (the trial has no leaf Makefile). Its link is the PQNoise session
# link (pqKK, prologue trust/2) through PQC_encrypt, as every TRUST node's is (roadmap D60).
#
# TWO PROGRAMS, those of trials/n6_trust_pq with this trial's addresses (../../x2_roles.py writes the roles into roles/):
#   dangerous_there_serve   the server of n6 (node a): it listens on X_LISTEN:X_PORT
#   dangerous_there_call    the client of n6 with its scenario set: it calls the server at X_SERVER, node here's
# A node is a working directory, which holds its key store; what a program is told at run time are its arguments (n6's
# roles/keys.role). The driver makes each identity on the machine that holds it and carries the public keys across.
# X_SERVER, X_HERE_LISTEN and X_HERE_HOST come from the driver, so no tracked file names a machine.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../../../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
GEN := $(BEES_ROOT)/tools/bees_trust_gen.py
EDGE := python3 "$(GEN)" edge
X_PORT := $(shell python3 "$(BEES_ROOT)/tools/trial_ports.py" port x2_interchange_trust 0)
X_CLIENT_PORT := $(shell python3 "$(BEES_ROOT)/tools/trial_ports.py" port x2_interchange_trust 3)
# node there listens on every IPv4 interface: node here dials it directly over the network
X_LISTEN := 0.0.0.0
# the server this machine's client calls (192.0.2.1 is a documentation address: a build without the driver names nobody)
X_SERVER ?= 192.0.2.1:22900
GENERATED := dangerous_there_serve dangerous_there_call
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 ../../x2_roles.py roles "$(X_LISTEN)" "$(X_PORT)" "$(X_SERVER)" "$(X_CLIENT_PORT)" && \
	python3 "$(GEN)" mfa -o lib demo.trust && \
	$(EDGE) dangerous_there_serve dangerous_there_serve.silica roles/keys.role roles/server.role roles/operator_none.role && \
	$(EDGE) dangerous_there_call dangerous_there_call.silica roles/keys.role roles/client_common.role roles/client_scenario.role)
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
