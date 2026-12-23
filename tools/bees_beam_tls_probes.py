#!/usr/bin/env python3
"""N2T (TEST ONLY): points the programmer-installed OpenSSL's own client, `openssl s_client`, at a BEES BEAM-mode node that
listens inside TLS, once per case; each case shows one rule of the BEAM TLS profile (development-plan/spikes/N2T-beam-tls.md):
what the listener accepts at the TLS layer and what it refuses. Nothing is downloaded; 127.0.0.1 only. The node runs under
a pty (tools/run_trust_pair.py's Proc); after each case the driver waits until the node has been quiet for QUIET seconds and
writes `case N: LABEL` followed by the lines the node printed during the case, so the golden holds the node's audit lines case
by case. The client's own output is not compared (OpenSSL's wording is not BEES's); a case only has to end within its time
limit. A probe that is accepted at the TLS layer sends no distribution handshake and closes, so the node logs the link going
down.

    bees_beam_tls_probes.py NODE_EXE OUT READY CERTDIR HOST:PORT [--openssl PATH] [--quiet S]
"""
import argparse
import os
import select
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_trust_pair import Proc  # noqa: E402

OK = ["-tls1_3", "-cert", "a.pem", "-key", "a-key.pem"]
# label, the s_client arguments after -connect (certificate names are files in CERTDIR)
CASES = [
    ("accepted: an Ed25519 certificate of the trial CA, TLS 1.3, the hybrid group", OK + ["-groups", "X25519MLKEM768"]),
    ("accepted: classical X25519 only (what a stock OTP 28 node offers)", OK + ["-groups", "X25519"]),
    ("accepted: an ALPN protocol is offered and none is selected (the distribution uses none)", OK + ["-alpn", "trust/1"]),
    ("accepted: an RSA 2048 certificate signed by the trial CA (N2T Q4)", ["-tls1_3", "-cert", "rsa.pem", "-key", "rsa-key.pem"]),
    ("accepted: an RSA 2048 certificate signed with RSA-PSS by an RSA authority the node trusts", ["-tls1_3", "-cert", "rsapss.pem", "-key", "rsapss-key.pem"]),
    ("refused: an RSA 1024 certificate (below 2048 bits)", ["-tls1_3", "-cipher", "DEFAULT@SECLEVEL=0", "-cert", "rsa1024.pem", "-key", "rsa1024-key.pem"]),
    ("refused: no client certificate", ["-tls1_3"]),
    ("refused: a certificate of another CA", ["-tls1_3", "-cert", "rogue.pem", "-key", "rogue-key.pem"]),
    ("refused: an expired certificate", ["-tls1_3", "-cert", "expired.pem", "-key", "expired-key.pem"]),
    ("refused: TLS 1.2 only (the default of a stock OTP 28 node without {versions, ['tlsv1.3']})", ["-tls1_2", "-cert", "a.pem", "-key", "a-key.pem"]),
    ("refused: a key exchange group outside the profile (secp256r1 only)", OK + ["-groups", "secp256r1"]),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("server")
    ap.add_argument("out")
    ap.add_argument("ready")
    ap.add_argument("certdir")
    ap.add_argument("addr")
    ap.add_argument("--openssl", default="openssl")
    ap.add_argument("--quiet", type=float, default=0.8)
    ap.add_argument("--cap", type=float, default=120.0)
    o = ap.parse_args()
    t0 = time.monotonic()
    s = Proc(o.server, o.out, False)

    def pump_until(cond, limit):
        end = time.monotonic() + limit
        while time.monotonic() < end and not s.closed:
            r, _, _ = select.select([s.master], [], [], 0.05)
            if s.master in r:
                s.pump()
            if cond():
                return True
        return cond()

    if not pump_until(lambda: o.ready in s.text(), 30):
        s.kill()
        s.finish()
        print("bees_beam_tls_probes: the node did not print its ready line", file=sys.stderr)
        return 1
    pump_until(lambda: time.monotonic() - s.last >= o.quiet, 5)
    report = [s.text().replace("\r\n", "\n").rstrip("\n")]
    mark = len(s.buf)
    ca = os.path.join(o.certdir, "ca.pem")
    for i, (label, args) in enumerate(CASES, 1):
        argv = [o.openssl, "s_client", "-connect", o.addr, "-CAfile", ca, "-quiet", "-verify_return_error"]
        argv += [os.path.join(o.certdir, a) if a.endswith(".pem") else a for a in args]
        try:
            subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
        except subprocess.TimeoutExpired:
            pass
        pump_until(lambda: False, 0.2)
        pump_until(lambda: time.monotonic() - s.last >= o.quiet, 6)
        lines = s.buf[mark:].decode("utf-8", "replace").replace("\r\n", "\n").rstrip("\n")
        mark = len(s.buf)
        report.append(f"case {i}: {label}")
        if lines:
            report.append(lines)
        if time.monotonic() - t0 > o.cap:
            break
    s.tell_exit()
    pump_until(lambda: s.p.poll() is not None, 10)
    if s.p.poll() is None:
        s.kill()
    rc = s.p.wait()
    with open(o.out, "w") as f:
        f.write("\n".join(report) + "\n")
        f.write(f"exit={rc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
