# examples/trust_mesh: five TRUST-mode nodes on this machine, each a TRUST server and a TRUST client of the other four,
# over PQNoise session links through PQC_encrypt (README.md). ONE PROGRAM, dangerous_mesh_node, run five times: a node is
# a working directory (nodes/n1 ... nodes/n5, made by the runner), which holds its key store, and what the program is
# told when it starts (roles/mesh.role). The ports are the block of n5_trust_mesh in tools/trial_ports.py (+1 to +5).
#
#   make build     the program (PQC_encrypt must be installed: `make ext` at the top of the repository)
#   make start     build, run the mesh once and print the check (mesh.check.sout) and node 1's output
#   make integrate / record-golden / clean    as in a trial leaf; trials/n5_trust_mesh runs them from `make integrate`
#
# Written when this file is read, before anything is compiled:
#   lib/bees_trust_mfa.silica      the functions TRUST peers may name, from mesh.trust, and the session units
#                                  (tools/bees_trust_gen.py mfa --sessions 8: the session tables have 8 rows)
#   dangerous_mesh_node.silica     the program: BEES's carrier, link, TRUST node and session parts, then roles/mesh.role
#                                  (tools/bees_trust_gen.py edge)
# The compiler is the one of tools/silica.mk; to name another, write SILICA_COMPILER=... on the make command line.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
LEAF_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
GEN := $(BEES_ROOT)/tools/bees_trust_gen.py
GENERATED := dangerous_mesh_node
TRIAL_GENERATED_UNITS := $(GENERATED:=.silica)
_ := $(shell cd "$(LEAF_DIR)" && python3 "$(GEN)" mfa -o lib --sessions 8 mesh.trust && \
	python3 "$(GEN)" edge dangerous_mesh_node dangerous_mesh_node.silica roles/mesh.role)
# PQC_encrypt's hosted package is one unit of 567 KB, and its key store another large one: more than the 300 s a unit is
# given by default.
SILICA_COMPILE_TIMEOUT := 5400
PQC_STDLIB_MODULES := dangerous_tcp_carrier.silica dangerous_sockets.silica wireframe.silica wire_etf.silica
# TRUST's own foreign functions (random bytes for tokens, the constant-time comparison): native/trust
PQC_BEES_NATIVE := trust
TRIAL_RUN = $(PQC_TPM_RUN) python3 "$(LEAF_DIR)/mesh_run.py" run
GOLDEN_NAMES := mesh.n1 mesh.n2 mesh.n3 mesh.n4 mesh.n5 mesh.check
include $(BEES_ROOT)/tools/trial.mk
include $(BEES_ROOT)/tools/pqc_trial.mk

.PHONY: start clean-generated
start: run
	@cat "$(LEAF_DIR)/mesh.check.sout"; echo "-- node 1 --"; cat "$(LEAF_DIR)/mesh.n1.sout"

clean: clean-generated
clean-generated:
	@cd "$(LEAF_DIR)" && $(RM) $(GENERATED:=.silica) $(GENERATED:=.atoms) lib/bees_trust_mfa.silica lib/bees_trust_slots.silica lib/dangerous_bees_trust_mux.silica mesh.*.raw && rm -rf nodes
