# C7: the gossip examples of the example TEMPUS clients (example_tempus_clients/gossip), built and run as a trial.
# Nine networks over tempus/2 (PQNoise pqIK: through PQC_encrypt for the Silica driver; each other driver has its own
# session, over the `cryptography` package for Python, OpenSSL's libcrypto for Swift and for Rust, the JDK for Kotlin,
# and OpenSSL's libcrypto and .NET for C#), one after the other, each on this machine (127.0.0.1): four instances of
# the Python driver, of the Silica driver, of the Swift driver, of the Kotlin driver, of the C# driver and of the Rust
# driver (one sentinel and three edges each); `duo`, Silica and Python instances in one network; `mixed`, a Silica
# sentinel and one edge of each of the six drivers; and `trio`, a Swift sentinel and one edge of each driver other
# than Silica's. In every network each edge is given the sentinel's address and public key only; the check says
# whether every instance learned of every edge, whether every edge learned of the sentinel, whether every instance
# merged a shuffle it started, and whether none failed.
# The drivers, their libraries, the runner (gossip_run.py) and the goldens (NAME.check) live in example_tempus_clients;
# example_tempus_clients/gossip/README.md says what the check shows and what it does not.
# Recorded on the Mac: all nine.
# Ports: tools/trial_ports.py c7_tempus_gossip +0 to +6. The trial needs python3 with the cryptography package (50.0.2
# or later), the Silica compiler and PQC_encrypt (`make ext`), Apple's Command Line Tools (Swift), kotlinc and a JDK of
# release 27, the .NET SDK 11, cargo and rustc, and the installed OpenSSL's libcrypto. Without one of them the leaf
# FAILS and says which; it never skips. DOTNET=/path/to/dotnet may be given on the command line when dotnet is not on
# PATH (or DOTNET_ROOT set), as for example_tempus_clients/csharp/Makefile.
BEES_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
THIS_LEAF := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
GOSSIP := $(BEES_ROOT)/example_tempus_clients/gossip

.DEFAULT_GOAL := build
.PHONY: build run integrate record-golden clean

build run record-golden:
	@$(MAKE) --no-print-directory -C "$(GOSSIP)" $@

integrate:
	@rm -f "$(GOSSIP)/.integrate_counts"; $(MAKE) --no-print-directory -C "$(GOSSIP)" integrate; rc=$$?; \
	if [ -f "$(GOSSIP)/.integrate_counts" ]; then cp "$(GOSSIP)/.integrate_counts" "$(THIS_LEAF)/.integrate_counts"; fi; exit $$rc

clean:
	@$(MAKE) --no-print-directory -C "$(GOSSIP)" clean
