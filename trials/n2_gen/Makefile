# B3 bees_gen (development-plan/inter-nodal-modes.md 4.7): OTP's gen call and cast protocol on the wire, against a stock Erlang
# node (the installed erl). tools/n2_gen.py starts a private EPMD on 127.0.0.1:26290, compiles gen_driver.erl with the installed
# erlc into build/, and runs one scenario, gen_both: the BEES node (nodes/g: beesg@localhost, listening and registered with EPMD)
# against `erl -sname stock@localhost` with net_ticktime 8 and the dist listener on 127.0.0.1:
#   inbound   the stock node calls BEES's counter (a gen_server with a call half and a cast half) and echo (call-only), casts
#             to both, calls the plain process inbox (no call half: its caller times out), sends to and casts inbox, and makes a
#             call whose request BEES cannot decode (an unknown atom: its caller times out)
#   outbound  BEES calls the stock node's gen_servers kv and slow and casts to kv: answers, a timeout and its late reply
#             (dropped), the inflight limit (max_inflight), and the stock node halting while a call waits (noconnection)
# The scenario writes gen_both.bees.sout and gen_both.stock.sout (normalised as tools/n2_live.py does) and gen_both.*.raw.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
HERE := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
include $(BEES_ROOT)/tools/silica.mk
NODES := g
SCENARIOS := gen_both
.PHONY: build run integrate record-golden clean cookies
build: cookies
	@for n in $(NODES); do ($(MAKE) -C "$(HERE)/nodes/$$n" build || $(MAKE) -C "$(HERE)/nodes/$$n" build) || exit 1; $(MAKE) -C "$(HERE)/nodes/$$n" build > /dev/null || exit 1; done

run: build
	@cd "$(HERE)" && python3 "$(BEES_ROOT)/tools/n2_gen.py" "$(HERE)" $(SCENARIOS)

integrate: run
	@cd "$(HERE)" && ok=0; ko=0; for s in $(SCENARIOS); do for side in bees stock; do \
		if [ ! -f "$$s.$$side$(GOLD_SUFFIX).scout" ]; then echo "MISSING golden for $(BEES_PLATFORM_ID) (record one on this platform with make record-golden): [n2_gen] $$s.$$side$(GOLD_SUFFIX).scout"; ko=$$((ko+1)); \
		elif diff -Bw -q "$$s.$$side.sout" "$$s.$$side$(GOLD_SUFFIX).scout" > /dev/null; then ok=$$((ok+1)); \
		else echo "DIFF: [n2_gen] $$s.$$side"; diff -Bw "$$s.$$side$(GOLD_SUFFIX).scout" "$$s.$$side.sout" || true; ko=$$((ko+1)); fi; \
	done; done; printf '%d %d\n' "$$ok" "$$ko" > .integrate_counts; echo "[n2_gen] $$ok passed, $$ko failed"; [ "$$ko" -eq 0 ]

record-golden: run
	@cd "$(HERE)" && for s in $(SCENARIOS); do cp "$$s.bees.sout" "$$s.bees$(GOLD_SUFFIX).scout"; cp "$$s.stock.sout" "$$s.stock$(GOLD_SUFFIX).scout"; done; echo "[n2_gen] goldens recorded"

clean:
	@for n in $(NODES); do $(MAKE) -C "$(HERE)/nodes/$$n" clean; done
	@cd "$(HERE)" && rm -f build/gen_driver.beam *.sout *.raw .integrate_counts

cookies:
	@cd "$(HERE)" && printf 'n2-gen-cookie\n' > cookie && chmod 600 cookie
