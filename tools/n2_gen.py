#!/usr/bin/env python3
"""n2_gen: the driver of trials/n2_gen (B3, bees_gen: OTP's gen call and cast protocol on the wire), BEES against a stock Erlang
node on this machine.

    n2_gen.py LEAF_DIR SCENARIO...

As tools/n2_live.py (whose process and normalising helpers it uses): everything stays on 127.0.0.1, a private EPMD is started on
127.0.0.1:26290 (tools/trial_ports.py: n2_gen +90) and killed at the end, the stock side is LEAF_DIR/gen_driver.erl compiled with
the installed erlc into LEAF_DIR/build, net_ticktime 8. Nothing is downloaded.

Scenario gen_both: the BEES node beesg listens and registers with EPMD; the stock node pings it, calls and casts its gen_servers
(gen_driver:gen_both), then starts BEES's script of calls and casts to its own gen_servers kv and slow, and halts while BEES's last
call waits. Writes gen_both.bees.sout and gen_both.stock.sout (the goldens' text) and gen_both.*.raw (as printed).
"""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import n2_live as L  # noqa: E402
import trial_ports  # noqa: E402

L.EPMD_PORT = str(trial_ports.port("n2_gen", 90))
COOKIE = "n2-gen-cookie"


def stock(leaf, name, fn, bees):
    argv = ["erl", "-sname", f"{name}@localhost", "-setcookie", COOKIE, "-kernel", "net_ticktime", L.TICK,
            "-kernel", "inet_dist_use_interface", "{127,0,0,1}", "-pa", os.path.join(leaf, "build"), "-noshell",
            "-eval", f"gen_driver:{fn}('{bees}'), halt()."]
    return L.Proc(argv, env=L.env(), cwd=leaf)


TAIL_MARK = "[bees audit] net ticks seen"


def after_link_down(lines):
    """After the link-down summary the lines come from independent actors (each pending table answering noconnection, its answer's
    deliverer, the failure reporter's "proxy ended (killed)"), so their order varies from run to run: they are sorted (the exit line
    stays last). Their content is what the golden checks."""
    for i, l in enumerate(lines):
        if l.startswith(TAIL_MARK):
            tail, last = lines[i + 1:-1], lines[-1:]
            return lines[:i + 1] + sorted(tail) + last
    return lines


def scenario(leaf, name):
    if name != "gen_both":
        print(f"n2_gen: unknown scenario {name}")
        return 1
    b = L.bees(leaf, "g", "dangerous_beesg")
    ok = b.wait_for("epmd: registered", 15)
    s = stock(leaf, "stock", "gen_both", "beesg@localhost")
    src = s.wait(120)
    if ok:
        b.wait_for("client: done", 20)
    time.sleep(1.0)
    brc = b.quit()
    bl, sl = b.text(), s.text()
    L.write(leaf, name, "bees", bl, after_link_down(L.norm_bees(bl, brc)))
    L.write(leaf, name, "stock", sl, L.norm_stock(sl, src))
    print(f"[n2_gen] {name}: bees exit {brc}, stock exit {src}")
    return 0


def main(argv):
    leaf, names = os.path.abspath(argv[1]), argv[2:]
    os.makedirs(os.path.join(leaf, "build"), exist_ok=True)
    r = subprocess.run(["erlc", "-o", os.path.join(leaf, "build"), os.path.join(leaf, "gen_driver.erl")], capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout + r.stderr)
        return 1
    subprocess.run(["epmd", "-port", L.EPMD_PORT, "-kill"], capture_output=True, env=L.env())
    subprocess.run(["epmd", "-port", L.EPMD_PORT, "-address", "127.0.0.1", "-daemon"], env=L.env(), check=True)
    time.sleep(0.5)
    rc = 0
    try:
        for n in names:
            rc |= scenario(leaf, n)
    finally:
        subprocess.run(["epmd", "-port", L.EPMD_PORT, "-kill"], capture_output=True, env=L.env())
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
