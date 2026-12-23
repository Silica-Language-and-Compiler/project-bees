# The Kotlin extension for TEMPUS: a client and a node. A usable example, to be used carefully: see README.md.
#
#   make build   compiles two files into build/:
#                  bees-tempus.jar         the extension alone (lib/*.kt): what an application puts on its class path,
#                                          beside the Kotlin standard library. No main function, no test code
#                  bees-tempus-client.jar  the extension, the driver application (driver/Main.kt) and the Kotlin
#                                          runtime: java -jar runs it
#   make gossip  build, then four instances of the driver as one TEMPUS network on this machine
#                (../gossip/gossip_run.py run kotlin)
#   make test    compiles the extension, the driver and test/*.kt into build/bees-tempus-client-test.jar and runs the
#                tests of the client (test/TestMain.kt; make test-client alone) and of the node (test/NodeTestMain.kt,
#                which reads the cases that test/model_cases.py writes from the two Python models; make test-node
#                alone). make test-build compiles and runs nothing
#   make clean   removes build/
#
#                it also needs python3 with the `cryptography` package 50.0.2 or later: test/fixture_cases.py makes,
#                with the Python extension's test support, the keys and tokens the Kotlin tests are compared with
#
# Needs kotlinc and a JDK of release 27 (the release this was run with; its ML-KEM-1024 is the session's), and at run
# time the installed OpenSSL's libcrypto, 3.5 or later (4.1.0 is the release this was run with): the JDK's ML-DSA takes
# no context string, so a token's signature is verified by OpenSSL, through java.lang.foreign (lib/OpenSsl.kt). Nothing
# is fetched. KOTLINC and JAVA may be given on the command line; OPENSSL_LIB names libcrypto when it is not where
# lib/OpenSsl.kt looks. The node tests also need python3.
HERE := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
BEES_ROOT := $(abspath $(HERE)/../..)
KOTLINC ?= kotlinc
JAVA ?= java
LIB_JAR := $(HERE)/build/bees-tempus.jar
JAR := $(HERE)/build/bees-tempus-client.jar
TEST_JAR := $(HERE)/build/bees-tempus-client-test.jar
CASES := $(HERE)/build/model_cases.txt
FIXTURES := $(HERE)/build/fixture_cases.txt
MANIFEST := $(HERE)/build/native-access.mf
# java -cp ...: native access is granted on the command line; java -jar: by the jar's manifest (Enable-Native-Access)
JFLAGS := --enable-native-access=ALL-UNNAMED $(if $(OPENSSL_LIB),-Dbees.tempus.libcrypto=$(OPENSSL_LIB))
LIB_SRC := $(wildcard $(HERE)/lib/*.kt)
SRC := $(LIB_SRC) $(wildcard $(HERE)/driver/*.kt)
TEST_SRC := $(wildcard $(HERE)/test/*.kt)
# kotlinc prints warnings about the JDK's own restricted methods on a new JDK; they are not about this code
KFLAGS := -nowarn

.PHONY: build test-build test test-client test-node clean tools gossip FORCE
build: $(LIB_JAR) $(JAR)
test-build: $(TEST_JAR)
tools:
	@command -v "$(KOTLINC)" > /dev/null || { echo "FAIL: the Kotlin compiler (kotlinc) is not installed or not on PATH; see example_tempus_clients/kotlin/README.md"; exit 1; }
	@command -v "$(JAVA)" > /dev/null && "$(JAVA)" -version > /dev/null 2>&1 || { echo "FAIL: no Java runtime (java) is installed or on PATH; see example_tempus_clients/kotlin/README.md"; exit 1; }
	@v=$$("$(JAVA)" -XshowSettings:properties -version 2>&1 | sed -n 's/^ *java.specification.version = //p'); case "$$v" in ''|*[!0-9]*) v=0;; esac; \
	[ "$$v" -ge 27 ] || { echo "FAIL: the Java runtime ($(JAVA)) is release $$v; release 27 or later is needed (ML-KEM-1024 and java.lang.foreign as this extension uses them); see example_tempus_clients/kotlin/README.md"; exit 1; }
$(MANIFEST):
	@mkdir -p "$(HERE)/build" && printf 'Enable-Native-Access: ALL-UNNAMED\n' > "$@"
$(LIB_JAR): $(LIB_SRC) | tools
	@mkdir -p "$(HERE)/build"
	"$(KOTLINC)" $(KFLAGS) -d "$@" $(LIB_SRC)
$(JAR): $(SRC) $(MANIFEST) | tools
	@mkdir -p "$(HERE)/build"
	"$(KOTLINC)" $(KFLAGS) -include-runtime -d "$@" $(SRC)
	@"$(dir $(shell command -v "$(JAVA)"))jar" --update --file "$@" --manifest "$(MANIFEST)" 2> /dev/null || jar --update --file "$@" --manifest "$(MANIFEST)"
$(TEST_JAR): $(SRC) $(TEST_SRC) | tools
	@mkdir -p "$(HERE)/build"
	"$(KOTLINC)" $(KFLAGS) -include-runtime -d "$@" $(SRC) $(TEST_SRC)
# made anew for every test run: a token is not the same bytes twice (ML-DSA signs with fresh randomness)
$(FIXTURES): FORCE
	@mkdir -p "$(HERE)/build"
	@python3 "$(HERE)/test/fixture_cases.py" "$@" || { echo "FAIL: test/fixture_cases.py made no fixtures (python3 with the cryptography package 50.0.2 or later is needed)"; exit 1; }
FORCE:
$(CASES): $(HERE)/test/model_cases.py $(wildcard $(BEES_ROOT)/tools/bees_tempus_*model.py $(BEES_ROOT)/tools/test_bees_tempus_view.py $(BEES_ROOT)/tools/test_bees_tempus_store.py)
	@mkdir -p "$(HERE)/build"
	@python3 "$(HERE)/test/model_cases.py" "$@"
test: test-client test-node
# the two halves of the tests, each with fixtures made anew (the trials run one each: c6 the client's, c9 the node's)
test-client: $(TEST_JAR) $(FIXTURES)
	@cd "$(BEES_ROOT)" && "$(JAVA)" $(JFLAGS) -cp "$(TEST_JAR)" bees.tempus.test.TestMainKt "$(BEES_ROOT)" "$(FIXTURES)"
	@python3 "$(HERE)/test/fixture_cases.py" verify "$(HERE)/build/kotlin_made.txt"
test-node: $(TEST_JAR) $(CASES) $(FIXTURES)
	@cd "$(BEES_ROOT)" && "$(JAVA)" $(JFLAGS) -cp "$(TEST_JAR)" bees.tempus.test.NodeTestMainKt "$(BEES_ROOT)" "$(CASES)" "$(FIXTURES)"
gossip: build
	@JAVA="$(JAVA)" python3 "$(HERE)/../gossip/gossip_run.py" run kotlin
clean:
	@rm -rf "$(HERE)/build"
