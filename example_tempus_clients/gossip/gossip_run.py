#!/usr/bin/env python3
"""gossip_run.py: run several instances of the example TEMPUS clients' driver applications on this machine, as one
TEMPUS network, and check that they discover each other by gossip. EXAMPLE ONLY: the keys and tokens are TEST ONLY.

    gossip_run.py run NAME [--timeout SECONDS] [--out DIR]
        NAME    python | silica | swift | kotlin | csharp | rust
                                                    one sentinel and three edges, all instances of that language's driver
                duo                                 a Silica sentinel, a Silica edge and two Python edges
                mixed                               a Silica sentinel and six edges: Silica, Python, Kotlin, Swift, C#, Rust
                trio                                the drivers other than Silica's: a Swift sentinel and five edges
                                                    (Python, Kotlin, Swift, C#, Rust)
        Starts the sentinel, then the edges, on 127.0.0.1 (ports: tools/trial_ports.py c7_tempus_gossip). Every edge
        is given the sentinel's address and public key and nothing else (a tempus/2 connection is dialed to a key).
        Waits until every instance has learned of every edge in its edge store, every edge has learned of the sentinel
        in its sentinel store, and every instance has merged a shuffle of its edge store (at least MIN_SECONDS, at most
        the timeout), then stops them. Each instance's own output is written to DIR/NAME.LABEL.out (it depends on
        timing and on random draws, so it is not compared with anything); the check, which is the same on every run, is
        written to DIR/NAME.check and printed. Exit 0 when every line of the check that ends in a verdict says yes, 1
        otherwise.

        Identities. An instance of the Python, Swift, Kotlin, C# or Rust driver has an ML-KEM-1024 key from a fixed seed,
        written as a key file for the run (DIR/NAME-key.pem: PKCS#8, not encrypted, written by the Python test
        support; each of those drivers reads it); its peer id is the same on every run. An instance of the Silica driver has its
        identity made by a provisioning run in a directory of its own (silica/driver/nodes/LABEL: PQC_encrypt keeps it
        in a key store there, taken away when the run ends); its peer id is new in every run, so the check does not
        print it. Every token is signed by the test producer (an ML-DSA-87 key from a fixed seed).

        How an instance shows what it has learned. Every driver prints `learned STORE ID16 HOST:PORT` when it first
        sees a peer in a store (the Silica driver's application asks its own peer for samples to find out). A peer named
        in a line `tick STORE: shuffle with ID8 at HOST:PORT` is also one that instance holds in that store (it dials
        only what its store holds). Both forms are read for every instance.

The drivers must have been built: `make build` beside this file does that.
"""
import os
import re
import signal
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
CLIENTS = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(CLIENTS, "python", "lib"))
sys.path.insert(0, os.path.join(CLIENTS, "python", "testing"))
import bees_pqc  # noqa: E402
import bees_tempus_pq  # noqa: E402
import trial_ports  # noqa: E402
import bees_tempus_testing as testing  # noqa: E402  TEST ONLY: the test producer's key signs the example's tokens
from bees_tempus_codec import peer_id  # noqa: E402

KID = "k1"
VALID = (1000, 4000000000)
BASE = trial_ports.base("c7_tempus_gossip")
# the identity of each slot (its name, and for a Python instance the first byte of its key's seed) and its port offset:
# slot 0 is the sentinel
SLOTS = ["sentinel", "node", "other", "x1", "x2", "x3", "x4"]
SEEDS = {"sentinel": 128, "node": 32, "other": 64, "x1": 176, "x2": 192, "x3": 208, "x4": 224}
READY = ("python", "silica", "swift", "kotlin", "csharp", "rust")      # the drivers that speak tempus/2: all of them
STORES = ["--store-edge", "8:4:500", "--store-bridge", "8:4:5000", "--store-sentinel", "8:4:1000"]
NETWORKS = {
    "python": ["python", "python", "python", "python"],
    "kotlin": ["kotlin", "kotlin", "kotlin", "kotlin"],
    "swift": ["swift", "swift", "swift", "swift"],
    "silica": ["silica", "silica", "silica", "silica"],
    "csharp": ["csharp", "csharp", "csharp", "csharp"],
    "rust": ["rust", "rust", "rust", "rust"],
    "duo": ["silica", "silica", "python", "python"],
    "mixed": ["silica", "silica", "python", "kotlin", "swift", "csharp", "rust"],
    "trio": ["swift", "python", "kotlin", "swift", "csharp", "rust"],
}
SILICA_LEAF = os.path.join(CLIENTS, "silica", "driver")
MIN_SECONDS = 6.0          # the least time a network runs, so that every instance's stores tick several times


def producer():
    return testing.fixture_key(0)


class Instance:
    def __init__(self, slot, lang):
        self.slot, self.lang = slot, lang
        self.name = SLOTS[slot]
        self.typ = "tempus_sentinel" if slot == 0 else "tempus_edge"
        self.label = "s" if slot == 0 else "e%d" % slot
        self.port = BASE + slot
        self.addr = "127.0.0.1:%d" % self.port
        self.pub, self.id16, self.handle = b"", "", ""      # known when prepare() has run
        self.lines = []
        self.learned = {}                # store -> set of id16, or of id8 from a line that names a shuffle's partner
        self.merged = {}                 # store -> shuffles this instance started that were answered and merged
        self.failed = {}                 # store -> shuffles this instance started that failed
        self.listening = threading.Event()
        self.proc = None

    def node_dir(self):
        return os.path.join(SILICA_LEAF, "nodes", self.label)

    def prepare(self, out_dir):
        """The instance's identity and its public key file (DIR/NAME.pub). Silica: made by a provisioning run in the
        instance's own directory. Every other driver: a key from a fixed seed, written as DIR/NAME-key.pem."""
        if self.lang == "silica":
            os.makedirs(self.node_dir(), exist_ok=True)
            got, out = bees_tempus_pq.provision(os.path.join(SILICA_LEAF, "dangerous_gossip"), self.node_dir())
            if got is None:
                raise SystemExit("FAIL: the Silica instance %s made no identity:\n%s" % (self.label, out))
            self.pub, self.handle = bytes.fromhex(got["key"]), got["handle"]
        else:
            me = testing.Identity(testing.seed_of(SEEDS[self.name]), b"")
            os.replace(me.write_pem(out_dir), os.path.join(out_dir, self.name + "-key.pem"))
            self.pub = me.pub
        with open(os.path.join(out_dir, self.name + ".pub"), "w") as f:
            f.write(self.pub.hex() + "\n")
        self.id16 = peer_id(self.pub)[:8].hex()

    def token(self):
        return testing.make_token(producer(), KID, self.pub, self.typ, *VALID)

    def command(self, out_dir, everyone):
        """(argv, working directory)"""
        sentinel = everyone[0]
        if self.lang == "silica":
            edge = self.slot != 0
            return [os.path.join(SILICA_LEAF, "dangerous_gossip"), self.handle, self.pub.hex(), peer_id(self.pub).hex(),
                    self.token().hex(), testing.producer_pub().hex(), peer_id(sentinel.pub).hex(),
                    sentinel.addr if edge else "-", sentinel.pub.hex() if edge else "-", str(self.port),
                    "1" if edge else "3"], self.node_dir()
        tok = os.path.join(out_dir, self.name + ".token")
        with open(tok, "w") as f:
            f.write(self.token().hex() + "\n")
        ppub = os.path.join(out_dir, "producer.pub")
        with open(ppub, "w") as f:
            f.write(testing.producer_pub().hex() + "\n")
        opts = ["--key", os.path.join(out_dir, self.name + "-key.pem"), "--token", tok, "--addr", self.addr,
                "--producer-pub", ppub, "--kid", KID, "--skew", "10", "--timeout-ms", "3000"] + STORES + ["--join-retry-ms", "500:2000"]
        if self.slot != 0:
            opts += ["--sentinel", "%s=%s" % (sentinel.addr, os.path.join(out_dir, sentinel.name + ".pub"))]
        if self.lang == "python":
            return [sys.executable, os.path.join(CLIENTS, "python", "driver", "tempus_peer.py"), "gossip"] + opts, HERE
        # the four drivers below take the Python driver's options (each driver's usage says so)
        if self.lang == "swift":
            return [os.path.join(CLIENTS, "swift", ".build", "debug", "tempus-client"), "gossip"] + opts, HERE
        if self.lang == "kotlin":
            jar = os.path.join(CLIENTS, "kotlin", "build", "bees-tempus-client.jar")
            if not os.path.exists(jar):
                raise SystemExit("FAIL: %s is not built (make build)" % jar)
            return [os.environ.get("JAVA", "java"), "-jar", jar, "gossip"] + opts, HERE
        if self.lang == "csharp":
            dll = os.path.join(CLIENTS, "csharp", "build", "bin", "BeesTempusDriver", "bees-tempus.dll")
            if not os.path.exists(dll):
                raise SystemExit("FAIL: %s is not built (make build)" % dll)
            return [os.environ.get("DOTNET", "dotnet"), dll, "gossip"] + opts, HERE
        if self.lang == "rust":
            return [os.path.join(CLIENTS, "rust", "target", "debug", "tempus-client"), "gossip"] + opts, HERE
        raise SystemExit("no tempus/2 driver for %r" % self.lang)

    def start(self, out_dir, everyone):
        argv, cwd = self.command(out_dir, everyone)
        if not os.path.exists(argv[0]) and os.sep in argv[0]:
            raise SystemExit("FAIL: %s is not built (make build)" % argv[0])
        self.proc = subprocess.Popen(argv, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            line = line.rstrip("\n")
            self.lines.append(line)
            if "listening on" in line:
                self.listening.set()
            m = re.match(r"learned (tempus_\w+) ([0-9a-f]{16}) ", line) or re.match(r"tick (tempus_\w+): shuffle with ([0-9a-f]{8}) at ", line)
            if m:
                self.learned.setdefault(m.group(1), set()).add(m.group(2))
            m = re.match(r"tick (tempus_\w+): shuffle (merged|failed)$", line)
            if m:
                counts = self.merged if m.group(2) == "merged" else self.failed
                counts[m.group(1)] = counts.get(m.group(1), 0) + 1

    def knows(self, store, other):
        have = self.learned.get(store, ())
        return other.id16 in have or other.id16[:8] in have

    def stop(self):
        if self.proc is None or self.proc.poll() is not None:
            return
        self.proc.send_signal(signal.SIGTERM)
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()


def missing(everyone):
    """what is still to be learned: a list of (who, store, whom)"""
    out = []
    edges = [x for x in everyone if x.slot != 0]
    for who in everyone:
        for e in edges:
            if e is not who and not who.knows("tempus_edge", e):
                out.append((who, "tempus_edge", e))
        if who.slot != 0 and not who.knows("tempus_sentinel", everyone[0]):
            out.append((who, "tempus_sentinel", everyone[0]))
    return out


def idle(everyone):
    """the instances that have not yet merged a shuffle of their edge store"""
    return [x for x in everyone if not x.merged.get("tempus_edge")]


def forget(everyone):
    stores = [os.path.join(x.node_dir(), "pqc_keys.sildat") for x in everyone if x.lang == "silica"]
    problems, _ = bees_pqc.forget([p for p in stores if os.path.exists(p)])
    for p in problems:
        print("gossip_run: " + p)


def run(name, timeout, out_dir):
    late = sorted(set(NETWORKS[name]) - set(READY))
    if late:
        print("gossip example `%s`: not run: the %s driver%s not speak tempus/2 yet (TEMPUS over PQNoise)"
              % (name, ", ".join(late), " does" if len(late) == 1 else "s do"))
        return 1
    os.makedirs(out_dir, exist_ok=True)
    everyone = [Instance(slot, lang) for slot, lang in enumerate(NETWORKS[name])]
    forget(everyone)
    for x in everyone:
        x.prepare(out_dir)
    started = []
    began = time.monotonic()
    try:
        for x in everyone:
            x.start(out_dir, everyone)
            started.append(x)
            if x.slot == 0 and not x.listening.wait(20):
                break                                    # the check below says what is missing
            time.sleep(0.3)
        until = time.monotonic() + timeout
        while ((missing(everyone) or idle(everyone) or time.monotonic() < began + MIN_SECONDS) and time.monotonic() < until
               and all(x.proc.poll() is None for x in started)):
            time.sleep(0.2)
        # what the check says is what was seen up to here: a shuffle that fails because its partner was already
        # stopped is not the network's doing
        left, lazy = missing(everyone), idle(everyone)
        failures = [(x, sum(x.failed.values())) for x in everyone if x.failed]
        died = [x for x in started if x.proc.poll() is not None]
        known = {x.label: {store: [o.label for o in everyone if o is not x and x.knows(store, o)]
                           for store in ("tempus_edge", "tempus_sentinel")} for x in everyone}
    finally:
        for x in started:
            x.stop()
        forget(everyone)
    time.sleep(0.2)
    for x in everyone:
        with open(os.path.join(out_dir, "%s.%s.out" % (name, x.label)), "w") as f:
            f.write("\n".join(x.lines) + "\n")
    lines = ["TEMPUS gossip example `%s`: %d instances on 127.0.0.1, one network; every edge was given the sentinel's address "
             "and public key only" % (name, len(everyone))]
    for x in everyone:
        # a Silica instance's identity is made for the run, so its peer id is not the same twice and is not printed
        shown = "(made for this run)" if x.lang == "silica" else x.id16
        lines.append("  %-2s  %-15s  %-6s driver  identity %-8s  %-19s  %s" % (x.label, x.typ, x.lang, x.name, shown, x.addr))
    for x in everyone:
        def labels(store):
            return " ".join(sorted(known[x.label][store])) or "(nobody)"
        text = "%s learned of, in its edge store: %s" % (x.label, labels("tempus_edge"))
        if x.slot != 0:
            text += "; in its sentinel store: %s" % labels("tempus_sentinel")
        lines.append(text)
    edge_left = [m for m in left if m[1] == "tempus_edge"]
    sent_left = [m for m in left if m[1] == "tempus_sentinel"]

    def verdict(rest):
        return "yes" if not rest else "NO (" + ", ".join("%s has not learned of %s" % (a.label, b.label) for a, _, b in rest) + ")"
    lines.append("every instance learned of every edge: %s" % verdict(edge_left))
    lines.append("every edge learned of the sentinel: %s" % verdict(sent_left))
    lines.append("every instance merged a shuffle of its edge store that it started: %s"
                 % ("yes" if not lazy else "NO (" + ", ".join(x.label for x in lazy) + " did not)"))
    lines.append("no shuffle failed while all instances ran: %s"
                 % ("yes" if not failures else "NO (" + ", ".join("%s: %d" % (x.label, n) for x, n in failures) + ")"))
    lines.append("every instance ran until it was stopped: %s"
                 % ("yes" if not died else "NO (" + ", ".join(x.label for x in died) + " ended by itself)"))
    text = "\n".join(lines) + "\n"
    with open(os.path.join(out_dir, name + ".check"), "w") as f:
        f.write(text)
    sys.stdout.write(text)
    bad = bool(left or lazy or failures or died)
    if bad:
        for x in everyone:
            sys.stdout.write("---- the last lines of %s (%s)\n%s\n" % (x.label, x.lang, "\n".join(x.lines[-8:])))
    return 1 if bad else 0


def main(argv):
    if len(argv) >= 3 and argv[1] == "run" and argv[2] in NETWORKS:
        timeout, out_dir, rest = 90.0, os.path.join(HERE, ".run"), argv[3:]
        while rest:
            if rest[0] == "--timeout" and len(rest) > 1:
                timeout, rest = float(rest[1]), rest[2:]
            elif rest[0] == "--out" and len(rest) > 1:
                out_dir, rest = rest[1], rest[2:]
            else:
                print(__doc__)
                return 2
        return run(argv[2], timeout, out_dir)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
