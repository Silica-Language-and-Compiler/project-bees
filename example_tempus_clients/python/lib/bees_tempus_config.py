"""The Python TEMPUS extension: a node's configuration (development-plan/tempus-design.md section 11).

The application builds a mapping (a dict) with the keys of the `tempus` section of `bees.config` and passes it to
node_config(), which answers a NodeConfig or raises ConfigRefused. The keys, their meanings and their bounds are those
of the Silica node's configuration (tools/bees_tempus_conf.py), and a refusal says the same thing in the same words:
"tempus.KEY: what is wrong". Nothing is clamped and nothing has a default. A required key that is missing is a
refusal, never a guess. This module reads no file but the public key files of the tempus whitelist and the producer's.

    role                    "edge" or "sentinel". "bridge" is refused: a bridge is also a member of a TRUST network,
                            and this extension has no TRUST.
    listen_address, port    the address the node listens on: an IPv4 literal ("0.0.0.0" for every interface) or
                            "localhost"; port 1 to 65535
    sentinels               a list of (host, port, key_name), 1 to 16, required unless the role is "sentinel";
                            host is an IPv4 literal; key_name names a public key file of whitelist_key_dir. A
                            sentinel is an address AND a key: a tempus/2 connection is dialed to a key
    edge, bridge, sentinel  each a mapping {capacity 1 to 256, shuffle_length 1 to 64 and at most the capacity,
                            tick_ms 100 to 3600000}: one per store
    producer_key            (kid, key): kid 1 to 64 bytes (text or bytes); key the producer's ML-DSA-87 public key,
                            2592 bytes: bytes, or the path of a file that holds it as 5184 hex digits
    identity_keyfile        the path of the node's ML-KEM-1024 identity key (PEM, PKCS8, not encrypted)
    whitelist_key_dir       optional: a directory of public key files, the tempus whitelist (the keys of the bridges
                            and sentinels this node accepts). Every file whose name ends in ".pub" is one entry,
                            named by its file name; it holds an ML-KEM-1024 public key (1568 bytes) as 3136 hex
                            digits, the form a node's provisioning run prints. The entries are numbered in the order
                            of their names; an entry's peer id is the SHA-512 of its key.
    shuffle_timeout_ms      100 to 60000: ONE bound for a whole connection, from the dial or the accept to the close
    inflight_max            1 to 64: accepted connections served at once
    clock_skew_ms           0 to 300000
    clock_back              "follow", "hold" or "stop": what a reading of the clock earlier than the node's time does
    clock_back_limit_s      0 to 86400: required when clock_back is "stop", refused otherwise
    clock_fail              "continue" or "pause": what a reading that fails after a good one does
    clock_read_ms           100 to 60000: how often the clock is read
    join_retry_initial_ms, join_retry_max_ms
                            100 to 3600000; the maximum not below the initial
    edge_spec, bridge_spec, sentinel_spec
                            optional, "none" when absent (design 17.4): what an admitted peer of that type may call
                            here when the node serves calls (bees_tempus_node.Serving). "none", "any", or the
                            per-module form of tools/bees_conf.py's parse_spec: a dict {module: "any" | "all" |
                            [(function, arity), ...]} or a list [(module, "any" | "all" | [(function, arity), ...])].
                            On a tempus node (role edge) only edge_spec may be other than none (ruling NQ-26); on a
                            sentinel all three must be none (ruling NQ-27).
    term_depth_max          1 to 128: the nesting limit of a whole call, cast or result frame (ruling NQ-28 of
                            2026-11-30); required when one of the three specs is not none. Without the key the node is
                            given 6, the literal of every tempus/2 frame (no default of the key: such a node takes a
                            call frame exactly as it takes every other frame). The frames of tempus/2 keep 6.

Refused by name: control_test_only (no configuration turns the test frames on; they are in no part of the extension),
and whitelist_file (TRUST's file of permission specs: it says what a TRUST peer may call on a bridge, and this
extension runs no bridge and does not read it; what tempus nodes may call here is edge_spec).
"""
import os
import re

import hashlib

ROLES = ("edge", "bridge", "sentinel")
TYPE_OF_ROLE = {"edge": "tempus_edge", "bridge": "tempus_bridge", "sentinel": "tempus_sentinel"}
STORES = ("edge", "bridge", "sentinel")
STORE = (("capacity", 1, 256), ("shuffle_length", 1, 64), ("tick_ms", 100, 3600000))
INTS = (("port", 1, 65535), ("shuffle_timeout_ms", 100, 60000), ("inflight_max", 1, 64), ("clock_skew_ms", 0, 300000),
        ("join_retry_initial_ms", 100, 3600000), ("join_retry_max_ms", 100, 3600000), ("clock_read_ms", 100, 60000))
CLOCK_BACK = ("follow", "hold", "stop")
CLOCK_FAIL = ("continue", "pause")
CLOCK_BACK_LIMIT_S = (0, 86400)
REQUIRED = ("role", "listen_address", "port", "edge", "bridge", "sentinel", "producer_key", "identity_keyfile",
            "shuffle_timeout_ms", "inflight_max", "clock_skew_ms", "join_retry_initial_ms",
            "join_retry_max_ms", "clock_back", "clock_fail", "clock_read_ms")
SPECS = ("edge_spec", "bridge_spec", "sentinel_spec")
SPEC_TYPE = {"edge_spec": "tempus_edge", "bridge_spec": "tempus_bridge", "sentinel_spec": "tempus_sentinel"}
TERM_DEPTH = (1, 128)          # the literal ceiling is TRUST's (src/tempus/bees_tempus_frame.silica: depth_max)
TERM_DEPTH_TEMPUS = 6        # the literal of a tempus/2 frame's walk: what a node without the key is given
KEYS = REQUIRED + ("clock_back_limit_s", "sentinels", "whitelist_key_dir", "term_depth_max") + SPECS
REMOVED = {
    "control_test_only": "no such key any more: the test-only tick and clock frames are not in the library; a test "
                         "program lists the test unit (src/tempus_test/bees_tempus_test.silica) in its build, and no "
                         "configuration turns them on (ruling of 2026-11-20 on OQ-20)",
    "whitelist_file": "not read by the Python extension: it gives what each whitelisted TRUST peer may call on a "
                      "bridge, and this extension runs no bridge; give the public keys in whitelist_key_dir (what "
                      "tempus nodes may call here is edge_spec)",
}
_IPV4 = re.compile(r"(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})")


class ConfigRefused(Exception):
    """A configuration this extension does not start a node with. The text is "tempus.KEY: what is wrong"."""

    def __init__(self, key, why):
        Exception.__init__(self, "tempus%s: %s" % ("." + key if key else "", why))
        self.key, self.why = key, why


def _int(v, key, lo, hi):
    if isinstance(v, bool) or not isinstance(v, int):
        raise ConfigRefused(key, "expected an integer")
    if v < lo:
        raise ConfigRefused(key, "%d is below %d (bounds %d to %d; never clamped)" % (v, lo, lo, hi))
    if v > hi:
        raise ConfigRefused(key, "%d is above %d (bounds %d to %d; never clamped)" % (v, hi, lo, hi))
    return v


def _str(v, key):
    if not isinstance(v, str):
        raise ConfigRefused(key, "expected a string")
    return v


def _choice(v, key, choices):
    if not isinstance(v, str) or v not in choices:
        raise ConfigRefused(key, "expected one of %s" % ", ".join(choices))
    return v


def is_ipv4(text):
    m = _IPV4.fullmatch(text)
    return bool(m) and all(int(g) <= 255 for g in m.groups())


def _store(v, key):
    if not isinstance(v, dict):
        raise ConfigRefused(key, "expected a mapping of capacity, shuffle_length and tick_ms")
    for k in v:
        if k not in [name for name, _lo, _hi in STORE]:
            raise ConfigRefused("%s.%s" % (key, k), "unknown key")
    out = {}
    for name, lo, hi in STORE:
        if name not in v:
            raise ConfigRefused("%s.%s" % (key, name), "required (no default)")
        out[name] = _int(v[name], "%s.%s" % (key, name), lo, hi)
    if out["shuffle_length"] > out["capacity"]:
        raise ConfigRefused(key + ".shuffle_length", "%d is above the capacity %d" % (out["shuffle_length"], out["capacity"]))
    return out


def _producer(v):
    key = "producer_key"
    if not isinstance(v, (tuple, list)) or len(v) != 2:
        raise ConfigRefused(key, "expected (kid, public key)")
    kid, pub = v
    kid = kid.encode() if isinstance(kid, str) else kid
    if not isinstance(kid, (bytes, bytearray)) or not 1 <= len(kid) <= 64:
        raise ConfigRefused(key, "the kid is not 1 to 64 bytes")
    if isinstance(pub, str):
        pub = _hex_file(pub, 2592)
        if pub is None:
            raise ConfigRefused(key, "the public key file does not hold an ML-DSA-87 public key (2592 bytes) as 5184 "
                                "hex digits")
    if not isinstance(pub, (bytes, bytearray)) or len(pub) != 2592:
        raise ConfigRefused(key, "the public key is not 2592 bytes")
    return bytes(kid), bytes(pub)


def _hex_file(path, size):
    """the `size` bytes a file holds as hex digits (white space is ignored), or None"""
    try:
        with open(path, "rb") as f:
            text = b"".join(f.read().split())
    except OSError:
        return None
    if len(text) != 2 * size or not re.fullmatch(rb"[0-9a-f]+", text):
        return None
    return bytes.fromhex(text.decode("ascii"))


def _whitelist(directory):
    """[(name, public key)] in the order of the names"""
    key = "whitelist_key_dir"
    if not os.path.isdir(directory):
        raise ConfigRefused(key, '"%s" is not a directory' % directory)
    out = []
    for name in sorted(os.listdir(directory)):
        if not name.endswith(".pub"):
            continue
        pub = _hex_file(os.path.join(directory, name), 1568)
        if pub is None:
            raise ConfigRefused(key, '"%s": a public key file holds an ML-KEM-1024 public key (1568 bytes) as 3136 hex '
                                'digits, the form a node\'s provisioning run prints' % name)
        out.append((name, pub))
    return out


def _sentinels(v, names, keys):
    key = "sentinels"
    if not isinstance(v, (list, tuple)) or not 1 <= len(v) <= 16:
        raise ConfigRefused(key, "expected a list of 1 to 16 {Host, Port, KeyName}")
    out = []
    for it in v:
        if not isinstance(it, (list, tuple)) or len(it) != 3 or not isinstance(it[0], str) or not isinstance(it[2], str):
            raise ConfigRefused(key, "a sentinel is {Host, Port, KeyName}")
        host, port, cert = it
        if not is_ipv4(host):
            raise ConfigRefused(key, '"%s" is not an IPv4 literal (the Python extension dials IPv4 literals only, as '
                                'the Silica node does)' % host)
        if cert not in names:
            raise ConfigRefused(key, '"%s" names no public key file of the tempus whitelist (whitelist_key_dir)' % cert)
        out.append(("%s:%d" % (host, _int(port, key, 1, 65535)), cert, keys[names.index(cert)]))
    return out


class PermissionSpec:
    """A permission spec (tools/bees_conf.py parse_spec; design 17.4): "none" permits nothing, "any" every function the
    node exports (the forbidden guard still applies), a module map permits, per module, every function ("any") or the
    listed (function, arity) pairs. An empty map permits nothing but is not none, as in tools/bees_tempus_conf.py."""

    def __init__(self, kind, modules=None):
        self.kind, self.modules = kind, dict(modules or {})

    @property
    def is_none(self):
        return self.kind == "none"

    def permits(self, m, f, a):
        """whether m:f/a is permitted (bees_tempus_spec@permitted)"""
        if self.kind != "list":
            return self.kind == "any"
        if m not in self.modules:
            return False
        fas = self.modules[m]
        return fas == "any" or (f, a) in fas

    def __repr__(self):
        return "PermissionSpec(%s)" % (self.kind if self.kind != "list" else repr(self.modules))


NONE_SPEC = PermissionSpec("none")


def parse_spec(v, key):
    """A spec value as tools/bees_conf.py parse_spec reads it, with its words"""
    if isinstance(v, str) and v in ("none", "any"):
        return PermissionSpec(v)
    if isinstance(v, (list, tuple)):
        entries = []
        for it in v:
            if not isinstance(it, (list, tuple)) or len(it) != 2 or not isinstance(it[0], str) or not it[0]:
                raise ConfigRefused(key, "a spec entry is {Module, any} or {Module, [{Fun, Arity}]}")
            entries.append((it[0], it[1]))
    elif isinstance(v, dict):
        entries = list(v.items())
        for k, _ in entries:
            if not isinstance(k, str) or not k:
                raise ConfigRefused(key, "a spec map's keys are module atoms")
    else:
        raise ConfigRefused(key, "a spec is none, any, a list [{Module, any | [{Fun, Arity}]}] or a map "
                                 "#{Module => all | [{Fun, Arity}]}")
    out = {}
    for mod, val in entries:
        if mod in out:
            raise ConfigRefused(key, "module %s named twice" % mod)
        if isinstance(val, str) and val in ("any", "all"):
            out[mod] = "any"
        elif isinstance(val, (list, tuple)):
            fas = []
            for fa in val:
                if (not isinstance(fa, (list, tuple)) or len(fa) != 2 or not isinstance(fa[0], str) or not fa[0]
                        or isinstance(fa[1], bool) or not isinstance(fa[1], int) or not 0 <= fa[1] <= 255):
                    raise ConfigRefused(key, "a function entry is {Fun, Arity} with 0 =< Arity =< 255")
                fas.append((fa[0], fa[1]))
            out[mod] = fas
        else:
            raise ConfigRefused(key, "a module's value is any, all or a list of {Fun, Arity}")
    return PermissionSpec("list", out)


class NodeConfig:
    """A checked configuration. Read its values; build one with node_config()."""

    def __init__(self, values):
        self.__dict__.update(values)

    @property
    def typ(self):
        return TYPE_OF_ROLE[self.role]

    def spec(self, typ):
        """the spec judged for an admitted peer of this type (a peer type, "tempus_edge" and so on)"""
        return {"tempus_edge": self.edge_spec, "tempus_bridge": self.bridge_spec}.get(typ, self.sentinel_spec)

    @property
    def depth(self):
        """the nesting limit of a call, cast or result frame: term_depth_max, or 6 when the configuration has none"""
        return self.term_depth_max if self.term_depth_max is not None else TERM_DEPTH_TEMPUS


def node_config(values):
    """The checked configuration of a node, from a mapping with the keys this module's text lists."""
    if not isinstance(values, dict):
        raise ConfigRefused("", "expected a mapping of the tempus keys")
    for k in values:
        if k in REMOVED:
            raise ConfigRefused(k, REMOVED[k])
        if k not in KEYS:
            raise ConfigRefused(str(k), "unknown key")
    for k in REQUIRED:
        if k not in values:
            raise ConfigRefused(k, "required (no default)")
    v = {"role": _choice(values["role"], "role", ROLES)}
    if v["role"] == "bridge":
        raise ConfigRefused("role", "bridge needs mode tempus-trust (a bridge runs TRUST and TEMPUS), and the Python "
                            "extension has no TRUST: it runs an edge or a sentinel")
    v["listen_address"] = _str(values["listen_address"], "listen_address")
    host = "127.0.0.1" if v["listen_address"] == "localhost" else v["listen_address"]
    if not is_ipv4(host):
        raise ConfigRefused("listen_address", '"%s" is not an IPv4 literal or localhost (the Python extension listens '
                            'on IPv4 only)' % v["listen_address"])
    v["listen_host"] = host
    for name, lo, hi in INTS:
        v[name] = _int(values[name], name, lo, hi)
    if v["join_retry_max_ms"] < v["join_retry_initial_ms"]:
        raise ConfigRefused("join_retry_max_ms", "below join_retry_initial_ms")
    v["clock_back"] = _choice(values["clock_back"], "clock_back", CLOCK_BACK)
    v["clock_fail"] = _choice(values["clock_fail"], "clock_fail", CLOCK_FAIL)
    if v["clock_back"] == "stop":
        if "clock_back_limit_s" not in values:
            raise ConfigRefused("clock_back_limit_s", "required when clock_back is stop (no default)")
        v["clock_back_limit_s"] = _int(values["clock_back_limit_s"], "clock_back_limit_s", *CLOCK_BACK_LIMIT_S)
    elif "clock_back_limit_s" in values:
        raise ConfigRefused("clock_back_limit_s", "clock_back is %s, so no step back stops the node: remove "
                            "clock_back_limit_s (it is for clock_back stop only)" % v["clock_back"])
    else:
        v["clock_back_limit_s"] = None
    v["stores"] = dict(("tempus_" + s, _store(values[s], s)) for s in STORES)
    v["producer_kid"], v["producer_pub"] = _producer(values["producer_key"])
    v["identity_keyfile"] = _str(values["identity_keyfile"], "identity_keyfile")
    entries = _whitelist(_str(values["whitelist_key_dir"], "whitelist_key_dir")) if "whitelist_key_dir" in values else []
    v["whitelist_names"] = [name for name, _pub in entries]
    v["whitelist_keys"] = [pub for _name, pub in entries]
    v["whitelist"] = [hashlib.sha512(pub).digest() for _name, pub in entries]
    if "sentinels" in values:
        v["sentinels"] = _sentinels(values["sentinels"], v["whitelist_names"], v["whitelist_keys"])
    elif v["role"] != "sentinel":
        raise ConfigRefused("sentinels", "required unless the node is the first sentinel (role sentinel)")
    else:
        v["sentinels"] = []
    for k in SPECS:
        v[k] = parse_spec(values[k], k) if k in values else NONE_SPEC
    # rulings NQ-26 and NQ-27 of 2026-11-30: who may be given a spec other than none
    for k in SPECS:
        if v[k].is_none:
            continue
        if v["role"] == "sentinel":
            raise ConfigRefused(k, "on a sentinel only none: a sentinel serves no call (ruling NQ-27)")
        if v["role"] == "edge" and k != "edge_spec":
            raise ConfigRefused(k, "on a tempus node (role edge) only none: a bridge or a sentinel calls nothing on a "
                                "tempus node (ruling NQ-26)")
    # ruling NQ-28: the nesting limit of call, cast and result frames; required of a node that serves calls
    if "term_depth_max" in values:
        v["term_depth_max"] = _int(values["term_depth_max"], "term_depth_max", *TERM_DEPTH)
    elif any(not v[k].is_none for k in SPECS):
        raise ConfigRefused("term_depth_max", "required when the node serves calls (edge_spec, bridge_spec or "
                            "sentinel_spec is not none; no default)")
    else:
        v["term_depth_max"] = None
    # The node's clock is in whole seconds. How the Silica node's configuration turns clock_skew_ms into the seconds
    # its node takes is not built there yet (it waits on the store reader, NQ-21); here it is the whole seconds in it.
    v["clock_skew_s"] = v["clock_skew_ms"] // 1000
    return NodeConfig(v)
