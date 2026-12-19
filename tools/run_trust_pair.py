#!/usr/bin/env python3
"""Run a TRUST server program and a TRUST client program as two operating-system processes (N3 trials), the way
tools/run_demo.py does (each under a pty, output to its own file with the exit code appended), with the ordering a TRUST
scenario needs: the client is started only once the server has printed READY (its listener is bound), the client is told
"exit" once it has printed DONE and been quiet for QUIET seconds, and the server is told "exit" only after the client has
ended and the server has been quiet for QUIET seconds. With --kill TEXT the server is killed (SIGKILL) as soon as TEXT appears
in the client's output (a node stopped while a connection is open). With --time each program runs under /usr/bin/time -l
(peak resident set in OUT.rusage). A server that refuses to boot (it exits by itself) is simply recorded; the client is then
not started.

With --rss TEXT:SECONDS:FILE (N5) the server's resident set (ps, KiB) is written to FILE twice: when TEXT first appears in the
server's output, and SECONDS later (`at_text KiB` and `later KiB`): the read-pause trial shows with it that a paused session
holds no growing queue.

    run_trust_pair.py SERVER_EXE SERVER_OUT READY CLIENT_EXE CLIENT_OUT DONE [--kill TEXT] [--cap S] [--quiet S] [--time]
                      [--rss TEXT:SECONDS:FILE] [--settle]
                      [--server-arg A]... [--client-arg A]... [--server-cwd DIR] [--client-cwd DIR]

--server-arg and --client-arg give a program its arguments, one each, in order (a value that begins with a dash is
written --server-arg=VALUE). --server-cwd and --client-cwd start a program in another directory (a node of
trials/n6_trust_pq is a directory: its key store is there).

With --settle (N5) the server is told "exit" only QUIET seconds after the later of its last output and the client's end
(without it: after its last output, which may be before the client ended).
"""
import argparse
import os
import pty
import select
import signal
import subprocess
import sys
import time


class Proc:
    def __init__(self, exe, out, timed, args=(), cwd=None):
        self.out = out
        self.master, slave = pty.openpty()
        cmd = (["/usr/bin/time", "-l", "-o", out + ".rusage", exe] if timed else [exe]) + list(args)
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=slave, stderr=slave, close_fds=True, cwd=cwd)
        os.close(slave)
        self.buf = b""
        self.last = time.monotonic()
        self.closed = False
        self.sent = False

    def text(self):
        return self.buf.decode("utf-8", "replace")

    def pump(self):
        try:
            d = os.read(self.master, 65536)
        except OSError:
            d = b""
        if not d:
            self.closed = True
            return
        self.buf += d
        self.last = time.monotonic()

    def tell_exit(self):
        if not self.sent and self.p.poll() is None:
            try:
                self.p.stdin.write(b"exit\n")
                self.p.stdin.flush()
            except Exception:
                pass
        self.sent = True

    def kill(self):
        for kid in subprocess.run(["pgrep", "-P", str(self.p.pid)], capture_output=True, text=True).stdout.split():
            os.kill(int(kid), signal.SIGKILL)   # only children of a process this driver started (under /usr/bin/time)
        if self.p.poll() is None:
            self.p.kill()

    def finish(self):
        rc = self.p.wait()
        with open(self.out, "wb") as f:
            f.write(self.buf.replace(b"\r\n", b"\n"))
            f.write(f"exit={rc}\n".encode())
        return rc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("server")
    ap.add_argument("server_out")
    ap.add_argument("ready")
    ap.add_argument("client")
    ap.add_argument("client_out")
    ap.add_argument("done")
    ap.add_argument("--kill", default=None)
    ap.add_argument("--cap", type=float, default=60.0)
    ap.add_argument("--quiet", type=float, default=0.7)
    ap.add_argument("--time", action="store_true")
    ap.add_argument("--rss", default=None)
    ap.add_argument("--settle", action="store_true")
    ap.add_argument("--server-arg", action="append", default=[])
    ap.add_argument("--client-arg", action="append", default=[])
    ap.add_argument("--server-cwd", default=None)
    ap.add_argument("--client-cwd", default=None)
    o = ap.parse_args()
    if o.server_cwd or o.client_cwd:    # a program started in another directory: every path is made whole first
        o.server, o.server_out, o.client, o.client_out = (os.path.abspath(x) for x in (o.server, o.server_out, o.client, o.client_out))
    t0 = time.monotonic()
    s = Proc(o.server, o.server_out, o.time, o.server_arg, o.server_cwd)
    c = None
    killed = False
    capped = False
    rss_text, rss_wait, rss_file = (o.rss.split(":", 2) if o.rss else (None, "0", None))
    rss_at, rss_lines = None, []
    c_closed_at = None

    def rss_now():
        return subprocess.run(["ps", "-o", "rss=", "-p", str(s.p.pid)], capture_output=True, text=True).stdout.strip() or "0"
    while True:
        live = [p for p in (s, c) if p is not None and not p.closed]
        if not live:
            break
        r, _, _ = select.select([p.master for p in live], [], [], 0.05)
        for p in live:
            if p.master in r:
                p.pump()
            elif p.p.poll() is not None:
                p.closed = True
        now = time.monotonic()
        if rss_text and rss_at is None and rss_text in s.text():
            rss_at = now
            rss_lines.append(f"at_text {rss_now()}")
        if rss_at is not None and len(rss_lines) == 1 and now - rss_at >= float(rss_wait):
            rss_lines.append(f"later {rss_now()}")
        if c is None and o.ready in s.text():
            c = Proc(o.client, o.client_out, o.time, o.client_arg, o.client_cwd)
        if c is None and s.closed:
            break                                  # the server ended by itself (a refused boot): no client
        if c is not None and o.kill and not killed and o.kill in c.text():
            s.kill()
            killed = True
        if c is not None and o.done in c.text() and now - c.last >= o.quiet:
            c.tell_exit()
        if c is not None and c.closed and c_closed_at is None:
            c_closed_at = now
        # --settle: the server's quiet time is counted from the client's end at the earliest, so what the server prints
        # about the client's close (a session's end) is always in its output
        if c is not None and c.closed and now - (max(s.last, c_closed_at) if o.settle else s.last) >= o.quiet:
            s.tell_exit()
        if now - t0 > o.cap:
            capped = True
            for p in (s, c):
                if p is not None:
                    p.kill()
            break
    rs = s.finish()
    if rss_file:
        with open(rss_file, "w") as f:
            f.write("".join(line + "\n" for line in rss_lines))
    if c is not None:
        c.finish()
    else:
        with open(o.client_out, "w") as f:
            f.write("(not started: the server did not print its ready line)\n")
    if capped:
        print("run_trust_pair: killed after cap", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
