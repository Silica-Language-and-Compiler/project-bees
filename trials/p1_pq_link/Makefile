# The TRUST session link alone (src/trust/bees_pq_link.silica): both ends in one program, over PQC_encrypt's hosted package.
# lib/ links to the package and its Supervisor in ext/PQC_encrypt, which `make ext` installs from silica.bom.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
# PQC_encrypt's hosted package is one unit of 567 KB: it took about six minutes to compile on a busy Mac (2026-12-10),
# more than the 300 s a unit is given by default.
SILICA_COMPILE_TIMEOUT := 1800
include $(BEES_ROOT)/tools/trial.mk

bees_atoms: pqc-installed
.PHONY: pqc-installed
pqc-installed:
	@python3 "$(BEES_ROOT)/tools/bees_pqc.py" check > /dev/null || { echo "FAIL: [p1_pq_link] ext/PQC_encrypt is not the release silica.bom lists: run 'make ext' at the top of the repository"; exit 1; }
