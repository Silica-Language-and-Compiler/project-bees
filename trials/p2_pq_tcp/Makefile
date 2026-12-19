# The TRUST session link over the (:tcp) carrier (src/trust/bees_pq_link.silica, src/trust/dangerous_bees_pq_net.silica;
# development-plan/semp-pqnoise.md, 14.5, step 2): one program run as two nodes, over PQC_encrypt's hosted package and its
# key store. tools/run_pq_nodes.py plays the nodes and says what each output is; dangerous_main.silica.in says what a node
# does. lib/ holds links to the two BEES modules; the rest of lib/ and dangerous_exposure_source/ are made by
# tools/pqc_trial.mk from ext/PQC_encrypt, which `make ext` installs from silica.bom.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
# PQC_encrypt's hosted package is one unit of 567 KB, and its key store another large one: more than the 300 s a unit is
# given by default.
SILICA_COMPILE_TIMEOUT := 5400
PQC_STDLIB_MODULES := dangerous_tcp_carrier.silica dangerous_sockets.silica
# the listening node's port, from the one table of the trials' ports (tools/trial_ports.py)
PORT_A := $(shell python3 "$(BEES_ROOT)/tools/trial_ports.py" port p2_pq_tcp 0)
TRIAL_RUN = $(PQC_TPM_RUN) python3 "$(BEES_ROOT)/tools/run_pq_nodes.py" ./dangerous_main $(PORT_A)
GOLDEN_NAMES := identity.a identity.b call.a call.b big.a big.b timeout.a
include $(BEES_ROOT)/tools/trial.mk
include $(BEES_ROOT)/tools/pqc_trial.mk
