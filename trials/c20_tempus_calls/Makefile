# C20: tempus nodes serve call and cast from tempus nodes (development-plan/tempus-design.md sections 7, 9 and 17.8;
# milestone T9; owner's rulings OQ-26 and NQ-24 to NQ-29 of 2026-11-30). COVERAGE.md beside this file says which step
# shows what and where its result is seen. Each program is built in its own directory under nodes/:
#   nodes/s   node S, a sentinel (tempus/1 on +0); it serves no call
#   nodes/b   node B, a tempus node that serves calls (+1): src/tempus/bees_tempus_serve.part, the bridge's table actor,
#             an MFA table (edge.trust, --depth 12) and a spec unit (edge.spec); no TRUST side
#   nodes/a   node A, a tempus node that serves calls and calls node B from its application (+2): the same, and the
#             single-connection part of the Silica example client, with which its application asks its own node for
#             a sample of its tempus store
#   nodes/n   node N, a tempus node started without a call table (+3)
#   walk      the transcript of walk.py: the driver is the Python extension's test support
#             (example_tempus_clients/python), admitted as a tempus node, as a bridge and as a sentinel; one line per
#             step, what the driver got and what the nodes wrote about it, each step checked
# Every node is a test program (externally driven, with the test unit of src/tempus_test). walk.py starts S, B, A and N,
# walks the steps (it stops B before the last three) and stops the rest. Each node's output is copied here as s.sout,
# b.sout, a.sout and n.sout and compared with its golden, as walk.sout is.
# Needs Python 3 with the `cryptography` package and an ssl module over OpenSSL 3.5 or later (the key exchange group
# X25519MLKEM768), as every trial the Python client drives. Nothing is fetched.
# Post-processing of the nodes' outputs: tools/bees_tempus_reports.py (the runtime's reports of actors that ended
# normally land anywhere), addresses printed by the runtime become 0xADDR, and from node A's output the lines of the
# connection with which its application asks its own node for a sample are removed (they end in d900: the connection's
# two ends are in one process, so the dialing end's lines race the accepting end's; the accepting end's lines stay).
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
HERE := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
include $(BEES_ROOT)/tools/silica.mk
NODES := s b a n
OUTS := walk s b a n
N := c20_tempus_calls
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
# Node A's view lines come from its store actor and its audit lines from other actors, so where a view line lands among
# them varies; the view lines are moved, in their order, to just before the exit line.
run: build
	@cd "$(HERE)" && for o in $(OUTS); do : > "$$o.sout"; done; \
	python3 walk.py . ; rc=$$?; \
	for n in $(NODES); do [ ! -f nodes/$$n/dangerous_$$n.sout ] || cp nodes/$$n/dangerous_$$n.sout $$n.sout; done; \
	python3 "$(BEES_ROOT)/tools/bees_tempus_reports.py" s.sout b.sout a.sout n.sout; \
	$(SED_I) -E -e 's/0x[0-9a-f]{6,}/0xADDR/g' s.sout b.sout a.sout n.sout; \
	$(SED_I) -E -e '/ d900$$/d' a.sout; \
	awk '/^view /{v[n++]=$$0;next} /^exit=/{for(i=0;i<n;i++)print v[i];n=0} {print} END{for(i=0;i<n;i++)print v[i]}' a.sout > a.sout.tmp && mv a.sout.tmp a.sout; exit $$rc
integrate: run
	@cd "$(HERE)" && ok=0; ko=0; for o in $(OUTS); do g="$$o$(GOLD_SUFFIX).scout"; \
		if [ ! -f "$$g" ]; then echo "MISSING golden for $(BEES_PLATFORM_ID) (record one on this platform with make record-golden): [$(N)] $$g"; ko=$$((ko+1)); \
		elif diff -q "$$o.sout" "$$g" > /dev/null; then ok=$$((ok+1)); \
		else echo "DIFF: [$(N)] $$o"; diff "$$g" "$$o.sout" || true; ko=$$((ko+1)); fi; done; \
	printf '%d %d\n' "$$ok" "$$ko" > .integrate_counts; echo "[$(N)] $$ok passed, $$ko failed"; [ "$$ko" -eq 0 ]
record-golden: run
	@cd "$(HERE)" && for o in $(OUTS); do cp "$$o.sout" "$$o$(GOLD_SUFFIX).scout"; done; echo "[$(N)] goldens recorded"
clean:
	@for n in $(NODES); do $(MAKE) --no-print-directory -C "$(HERE)/nodes/$$n" clean; done; cd "$(HERE)" && rm -f walk.sout s.sout b.sout a.sout n.sout .integrate_counts
