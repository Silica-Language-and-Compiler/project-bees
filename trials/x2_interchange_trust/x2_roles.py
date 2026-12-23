#!/usr/bin/env python3
"""Writes the roles of an x2_interchange_trust node from those of trials/n6_trust_pq, with this trial's addresses.

    x2_roles.py OUT_DIR LISTEN PORT SERVER CLIENT_PORT

n6's roles name 127.0.0.1 and n6's two ports, because all of its nodes are on one machine. A node of this trial listens
on LISTEN:PORT when it serves, and calls the server at SERVER (HOST:PORT, an IPv4 literal: the other machine's node, or
this machine's end of an ssh forward to it). Everything else is n6's, byte for byte: the same service, whitelist,
scenario and audit lines. Each replacement must be found exactly once; a role that has changed shape stops the build.
A file is written only when its text changes, so a build that changes nothing compiles nothing again.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
N6 = os.path.join(HERE, "..", "n6_trust_pq", "roles")
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
import trial_ports  # noqa: E402  (n6's two ports, from the one table of ports)


def swap(text, old, new, name):
    if text.count(old) != 1:
        sys.exit("x2_roles: %s: expected exactly one %r, found %d" % (name, old, text.count(old)))
    return text.replace(old, new)


def main(argv):
    if len(argv) != 6:
        sys.exit(__doc__)
    out, listen, port, server, cport = argv[1:]
    for v in (port, cport):
        if not v.isdigit():
            sys.exit("x2_roles: a port is a number: %r" % v)
    os.makedirs(out, exist_ok=True)
    n6_server, n6_client = trial_ports.port("n6_trust_pq", 0), trial_ports.port("n6_trust_pq", 1)
    edits = {
        "keys.role": [('listen_address: "127.0.0.1"', 'listen_address: "%s"' % listen)],
        "server.role": [('n6_cfg(args, "a@127.0.0.1", %d,' % n6_server, 'n6_cfg(args, "a@127.0.0.1", %s,' % port)],
        "client_common.role": [('fn server() -> string { "127.0.0.1:%d" }' % n6_server, 'fn server() -> string { "%s" }' % server),
                               ('n6_cfg(args, "b@127.0.0.1", %d,' % n6_client, 'n6_cfg(args, "b@127.0.0.1", %s,' % cport)],
        "client_scenario.role": [],
        "operator_none.role": [],
    }
    for name, pairs in edits.items():
        with open(os.path.join(N6, name), encoding="utf-8") as f:
            text = f.read()
        for old, new in pairs:
            text = swap(text, old, new, name)
        path = os.path.join(out, name)
        try:
            with open(path, encoding="utf-8") as f:
                same = f.read() == text
        except OSError:
            same = False
        if not same:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
