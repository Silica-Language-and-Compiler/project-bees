# C19: a TEMPUS edge calls a TEMPUS bridge with tuples and floats (development-plan/tempus-design.md sections 7 and 17:
# an edge's call or cast is TRUST's frame, its args and its result terms of TRUST's subset), and the bridge refuses the
# terms TRUST does not carry. COVERAGE.md beside this file says which step shows what and where its result is seen.
# Each program is built in its own directory under nodes/ (each has its own bees.config):
#   nodes/t   node T, a plain TRUST node over mutual TLS 1.3 (port +0), whitelisting the bridge's TRUST certificate for
#             demo:far/1
#   nodes/b   bridge B: the TRUST node as built (a TRUST client of T, pinned to a.pem) and a TEMPUS node of role bridge
#             (tempus/1 on +1) in one program (src/tempus/bees_tempus_bridge.part); a test program (externally driven,
#             with the test unit of src/tempus_test). Its functions are roles/terms_fns.silica, its application
#             roles/bridge.role
#   walk      the transcript of walk.py: the edge is the Python extension's test support (example_tempus_clients/python);
#             one line per step, what the edge got and what the bridge wrote about it, each step checked
# walk.py starts T and B, walks the steps and stops both. Each node's output is copied here as t.sout and b.sout and
# compared with its golden, as walk.sout is.
# Needs Python 3 with the `cryptography` package and an ssl module over OpenSSL 3.5 or later (the key exchange group
# X25519MLKEM768), as every trial the Python client drives. Nothing is fetched.
# Post-processing of the nodes' outputs: tools/bees_tempus_reports.py (the runtime's reports of actors that ended
# normally land anywhere), and addresses printed by the runtime become 0xADDR.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
HERE := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
include $(BEES_ROOT)/tools/silica.mk
NODES := t b
OUTS := walk t b
N := c19_tempus_bridge_terms
.DEFAULT_GOAL := build
.PHONY: build run integrate record-golden clean tools natives
tools:
	@python3 -c "import cryptography, ssl, sys; sys.exit(0 if ssl.OPENSSL_VERSION_INFO >= (3, 5) and hasattr(ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT), '_msg_callback') else 1)" 2> /dev/null || { echo "FAIL: [$(N)] needs Python 3 with the cryptography package and an ssl module over OpenSSL 3.5 or later (example_tempus_clients/python/README.md says what to install)"; exit 1; }
natives:
	@out=$$($(MAKE) --no-print-directory -C "$(BEES_ROOT)/native" tempus tls 2>&1); rc=$$?; \
	[ -z "$$out" ] || printf '%s\n' "$$out" | grep -v '^ar \|^cc \|^mkdir ' ; \
	if [ "$$rc" != 0 ]; then echo "FAIL: [$(N)] needs the TEMPUS native edge and the TLS engine (make -C native tempus tls; OpenSSL 4.1.0 or later)"; exit 1; fi
build: tools natives
	@python3 "$(BEES_ROOT)/tools/bees_tempus_certs.py" check > /dev/null || { echo "FAIL: [$(N)] the TEMPUS certificates are not what tools/bees_tempus_certs.py writes"; exit 1; }
	@for n in $(NODES); do $(MAKE) --no-print-directory -C "$(HERE)/nodes/$$n" build SILICA_COMPILER="$(SILICA_COMPILER)" || exit 1; done
run: build
	@cd "$(HERE)" && for o in $(OUTS); do : > "$$o.sout"; done; \
	python3 walk.py . ; rc=$$?; \
	for n in $(NODES); do [ ! -f nodes/$$n/dangerous_$$n.sout ] || cp nodes/$$n/dangerous_$$n.sout $$n.sout; done; \
	python3 "$(BEES_ROOT)/tools/bees_tempus_reports.py" t.sout b.sout; \
	$(SED_I) -E -e 's/0x[0-9a-f]{6,}/0xADDR/g' t.sout b.sout; exit $$rc
integrate: run
	@cd "$(HERE)" && ok=0; ko=0; for o in $(OUTS); do g="$$o$(GOLD_SUFFIX).scout"; \
		if [ ! -f "$$g" ]; then echo "MISSING golden for $(BEES_PLATFORM_ID) (record one on this platform with make record-golden): [$(N)] $$g"; ko=$$((ko+1)); \
		elif diff -q "$$o.sout" "$$g" > /dev/null; then ok=$$((ok+1)); \
		else echo "DIFF: [$(N)] $$o"; diff "$$g" "$$o.sout" || true; ko=$$((ko+1)); fi; done; \
	printf '%d %d\n' "$$ok" "$$ko" > .integrate_counts; echo "[$(N)] $$ok passed, $$ko failed"; [ "$$ko" -eq 0 ]
record-golden: run
	@cd "$(HERE)" && for o in $(OUTS); do cp "$$o.sout" "$$o$(GOLD_SUFFIX).scout"; done; echo "[$(N)] goldens recorded"
clean:
	@for n in $(NODES); do $(MAKE) --no-print-directory -C "$(HERE)/nodes/$$n" clean; done; cd "$(HERE)" && rm -f walk.sout t.sout b.sout .integrate_counts
