"""The Python TEMPUS extension: a TEMPUS node (development-plan/tempus-design.md sections 3 to 6 and 8 to 11).

An application that imports this module can be a member of a TEMPUS network: an edge, or a sentinel. It cannot be a
bridge: a bridge is also a member of a TRUST network, and this extension has no TRUST.

    import bees_tempus_config, bees_tempus_node
    config = bees_tempus_config.node_config({...})          # the keys of the tempus section; no defaults
    node = bees_tempus_node.Node(config, token=token_bytes, address="192.0.2.7:7400", on_event=told)
    node.start()
    ...
    node.set_token(new_token_bytes)                         # at half of the token's lifetime
    node.stop()

Calls between tempus nodes (owner's rulings of 2026-11-30, OQ-26 and NQ-24 to NQ-29). A tempus node made with
serving=Serving(exports, ServeLimits(...)) serves call and cast from tempus nodes, with the Silica table actor's
per-peer table, checks and audit lines (their `bridge_` names kept, NQ-29); each admitted request is told to the
application as Event("served"). Any other node, and every sentinel, refuses call and cast with permission_denied.
A tempus node calls with node.call(store, pick_peer(node.sample(store, n), draw), request, tag).

What the node does is what the BEES TEMPUS node does (src/tempus/bees_tempus_node.part, the Silica library), and this
file is written after it, decision for decision: it reads its clock, listens when the first reading has come, joins
through its sentinels with one sample request per store, ticks each store on its own timer and shuffles with the
oldest entry, answers the shuffles and samples of admitted peers from its stores, and tells its application what the
Silica node tells its application. Its lines (the node's own and the audit lines) have the Silica node's wording, so
that an operator can compare the two. An audit line about a connection names the PROVEN peer (proven16, below): the
SHA-512 of the key the pqIK handshake proved, never the id an advert or a frame states.

Threads. One thread, the node's, owns all of the node's state and runs every decision; nothing else touches the
stores. Each connection has a thread of its own for its blocking reads and writes, and tells the node thread what
happened. The application's on_event function and the `log` function are called on the node's thread or on a
connection's thread and must not block.

A test can step a node by hand, because the three things a node takes from the machine are given at construction:
`clock` (read() answers the whole seconds since 1970 UTC, or None when the clock cannot be read), `timers`
(call_later(ms, function, name) runs the function once, later) and `random` (bytes(n) and draws(store, purpose, n)).
An application passes none of the three: the node then reads the machine's clock itself, runs its own timers and
takes its random bytes from the operating system. There is no frame and no message by which a peer could set a node's
time or cause a tick: a tick or clock frame is to this node a frame of no kind, refused like any other.
"""
import os
import queue
import socket
import sys
import threading
import time

from bees_tempus_admission import Verifier, token_rules
from bees_tempus_codec import (ATOM_CHARS_MAX, DEPTH_CEILING, Atom, ENTRIES_MAX, NODE_ATOMS, Refused, TYPES,
                               check_descriptor, frame, kind_at, kind_of, parse_request, peer_id, read_body, read_token, request_args,
                               result_frame, sample, sample_reply, shuffle, shuffle_reply, why_refused, why_refused_at)
from bees_tempus_peer import (ROTATED_TEXT, Ended, Identity, LinkRefused, Wire, admit, pq_available, pq_open, read_frame,
                              rotated_or)
from bees_tempus_store import Store

# the node's clock states (bees_tempus_node@clock_turn)
NO_READING, GOOD, PAUSED, NO_READING_TOLD, STOPPED, HOLDING, GOING_ON = 0, 1, 2, 3, 4, 5, 6
_BACK = {"follow": 1, "hold": 2, "stop": 3}


# ---------------------------------------------------------------- the clock's decisions (pure; design section 10)
def clock_back(last, n, back, limit):
    """One good reading n (seconds since 1970) after the node's time `last`: (the node's time after it, what
    happened): 0 the reading is not earlier; 1 earlier, followed; 2 earlier, held; 3 earlier by more than the limit:
    the node's time stays and the node stops. back is "follow", "hold" or "stop"; limit is read under "stop" only."""
    if n >= last:
        return n, 0
    if back == "hold":
        return last, 2
    if back == "stop" and last - n > limit:
        return last, 3
    return n, 1


def clock_turn(state, last, n, back, limit, fail):
    """One reading of the clock, n the seconds or None when there was none. Returns (now, state, say, again): the
    node's time and state after it; `again`, whether the clock is read again after a pause (one line, before what
    `say` names); and say, what the node does:
      0 nothing                          1 the first reading: one line, the node listens
      2 no time at start: one line, the application told; the node has not started
      3 no time after a good reading, pause: one line, the application told
      4 no time after a good reading, continue: one line, the application told
      6 a step back, followed: one line  7 a step back, held from now on: one line
      8 the clock has reached the held time: one line
      9 a step back above the limit: one line, the application told, the node stops for good"""
    if state == STOPPED:
        return last, STOPPED, 0, False
    if n is None or n < 0:
        if state == NO_READING:
            return last, NO_READING_TOLD, 2, False
        if state in (GOOD, HOLDING):
            return (last, GOING_ON, 4, False) if fail == "continue" else (last, PAUSED, 3, False)
        return last, state, 0, False
    if state in (NO_READING, NO_READING_TOLD):
        return n, GOOD, 1, False
    now, act = clock_back(last, n, back, limit)
    again = state == PAUSED
    if act == 0:
        return now, GOOD, 8 if state == HOLDING else 0, again
    if act == 1:
        return now, GOOD, 6, again
    if act == 2:
        return now, HOLDING, 0 if state == HOLDING else 7, again
    return now, STOPPED, 9, again


def clock_ticks(state):
    """a node ticks with a good last reading, while it holds its time, and while it goes on with its last reading"""
    return state in (GOOD, HOLDING, GOING_ON)


def clock_closes(state):
    """the audit event with which an accepted connection is closed at once in this state, or "" """
    return {PAUSED: "clock_refused", STOPPED: "clock_stopped"}.get(state, "")


# ---------------------------------------------------------------- what the node takes from the machine
class SystemClock:
    """The machine's clock: whole seconds since 1970 UTC, or None when the operating system gives no time or a time
    before 1970. Never a made-up time."""

    def read(self):
        try:
            now = time.time()
        except (OSError, OverflowError, ValueError):
            return None
        return int(now) if now >= 0 else None


class ThreadTimers:
    """Timers of the machine: call_later(ms, function, name) runs the function once, ms milliseconds later, on a
    thread of its own; the answer has cancel(). The name says what the timer is for and is not used here."""

    def call_later(self, ms, function, name):
        t = threading.Timer(ms / 1000.0, function)
        t.daemon = True
        t.start()
        return t


class SecureRandom:
    """The operating system's secure random source. bytes(n) answers n random bytes, or None when the source
    refuses. draws(store, purpose, n) answers n draws for a store's choices (purpose "tick" or "reply"), each a
    non-negative integer made of seven random bytes, so that the bias of a draw modulo at most 256 candidates is below
    2^-47 (design 3.5); None when the source refuses."""

    def bytes(self, n):
        try:
            return os.urandom(n)
        except (OSError, NotImplementedError):
            return None

    def draws(self, store, purpose, n):
        raw = self.bytes(7 * n)
        if raw is None or len(raw) != 7 * n:
            return None
        return [int.from_bytes(raw[7 * k:7 * k + 7], "big") for k in range(n)]


# ---------------------------------------------------------------- what the application is told
class Event:
    """One thing the node tells its application: a name and its values.

      token_invalid     why: the node's own token is not valid any more by the node's own admission rules (so no peer
                        would admit the node), and ticking has stopped until set_token() gives a new one
      key_rotated       kid, dialed: a peer answered the node's advert with key_rotated and named this kid; dialed
                        says whether the node had dialed that peer. The application fetches a new token.
      clock_unreadable  text: the clock could not be read; the text says what that means for the node. Told once per
                        failure, not once per reading.
      stopped           text: the clock went back by more than clock_back_limit_s under clock_back "stop". The node
                        does not tick, closes every accepted connection at once, and stays so whatever is read later.
                        Only a new node, started by the application, ends it.
      listen_failed     text: the node could not open its listen address
      view              store, entries: a store's view after a change, as a list of (peer id, descriptor, age)
      served            request: a ServedCall, an admitted call or cast of a node made with `serving`; the application
                        answers it exactly once (result, fail or run) within the call timeout
      call_answered     tag, body: a call() was answered: the result frame's body (bees_tempus_codec.read_any reads it)
      call_closed       tag, why, removed: a call() or cast ended with no result (every cast ends so): why is this
                        node's own word; removed, the callee was lost and dropped from its store (ruling NQ-24)
    """

    def __init__(self, name, **values):
        self.name = name
        self.__dict__.update(values)

    def __repr__(self):
        return "Event(%s)" % ", ".join([self.name] + ["%s=%r" % kv for kv in sorted(self.__dict__.items()) if kv[0] != "name"])


class BootRefused(Exception):
    """The node was not started; the text is the Silica node's boot refusal for the same fault."""


def peer8(pid):
    """the first 8 hex digits of a peer id, as the node's own lines show it"""
    return bytes(pid)[:4].hex()


def peer16(d):
    """the first 16 hex digits of a descriptor's id; "-" when there is none"""
    return "-" if d is None else d[Atom("id")][:8].hex()


def proven16(pid):
    """a peer as an audit line names it: the first 16 hex digits of its PROVEN id, the SHA-512 of the ML-KEM-1024 key
    the pqIK handshake proved it holds (peer_id(link.peer_key)); "-" while no handshake has completed. Never the id of
    an advert, a descriptor or a frame: a caller could otherwise write another peer's id into this node's log (the
    owner's decision of 2026-12-22; the rule is the Silica node's, src/tempus/dangerous_bees_tempus_conn.silica)"""
    return "-" if pid is None else bytes(pid)[:8].hex()


def view_line(store, entries):
    """a view as the Silica test node prints it: "view tempus_edge: 1fae2ad7@0 9e1113ab@2", or "(empty)" """
    return "view %s:%s" % (store, "".join(" %s@%d" % (peer8(i), a) for (i, _d, a) in entries) if entries else " (empty)")


def dialable(addr):
    """An address this extension dials: a dotted quad, a colon, a port of 1 to 65535 in decimal. A name is not
    resolved (the Silica node's rule, bees_tempus_node@addr_ok)."""
    try:
        text = addr.decode("ascii") if isinstance(addr, (bytes, bytearray)) else addr
    except UnicodeDecodeError:
        return False
    host, colon, port = text.partition(":")
    parts = host.split(".")
    if not colon or len(host) < 7 or len(parts) != 4 or not all(p.isdigit() and 1 <= len(p) <= 3 for p in parts):
        return False
    return port.isdigit() and len(port) <= 6 and 1 <= int(port) <= 65535


def _own_token_why(token, typ, pub):
    """why a token cannot be this node's own, in the words of the Silica node's boot check; "" when it can"""
    try:
        fields, _payload, _sig = read_token(token)
    except Refused as why:
        return "the node's token does not read: %s" % why
    if fields["typ"] != typ:
        return "the node's token is for another peer type than the node's"
    if fields["sub"] != pub:
        return "the node's token names another key"
    return ""


class _Snapshot:
    """What one connection needs of the node, taken when the connection begins (the Silica node's cfg record)."""
    __slots__ = ("identity", "verifier", "count", "deadline", "atoms")


# ---------------------------------------------------------------- calls between tempus nodes (T9)
# Owner's rulings of 2026-11-30 (OQ-26, NQ-24 to NQ-29; development-plan/tempus-design.md sections 7, 9 and 17.8).
# Serving: a node made with `serving` (a tempus node only) takes call and cast from tempus nodes with the per-peer
# table, the order of checks and the audit lines of the Silica table actor (src/tempus/bees_tempus_bridge.silica, tbr),
# which a Silica bridge and a Silica tempus node that serves (src/tempus/bees_tempus_serve.part) both run. The events
# keep their `bridge_` names on a tempus node (ruling NQ-29): they are the events of that one table. A node made
# without `serving` serves none: an admitted peer's call or cast is closed with no reply and one audit line,
# permission_denied with the m:f/arity text, or protocol_error with TRUST's words for a frame that is no well-formed
# request (ruling NQ-25); it keeps no score and applies no forbidden guard. On every node a call or cast is first
# walked with term_depth_max (ruling NQ-28). Calling: Node.call, the Silica node's tempus_node_call (ruling NQ-24).
class ServeLimits:
    """The bounds of a node that serves calls, as a bridge's application passes them (ruling NQ-29): no defaults, each
    refused outside its literal bounds (design 17.5). All are integers:
      score_limit        a peer whose score is above it is refused (0 or more)
      table_size         the entries of the per-peer table, 1 to 4096
      rate, rate_interval_ms   requests per peer in one interval (1 to 1000000) and the interval (1 to 3600000 ms)
      inflight_per_peer, inflight_total   requests in flight per peer and in all, each 1 to 64
      call_timeout_ms    1 to 3600000: the application's answer, or the function's, must come within it"""
    FIELDS = ("score_limit", "table_size", "rate", "rate_interval_ms", "inflight_per_peer", "inflight_total",
              "call_timeout_ms")

    def __init__(self, *, score_limit, table_size, rate, rate_interval_ms, inflight_per_peer, inflight_total,
                 call_timeout_ms):
        self.score_limit, self.table_size, self.rate, self.rate_interval_ms = score_limit, table_size, rate, rate_interval_ms
        self.inflight_per_peer, self.inflight_total, self.call_timeout_ms = inflight_per_peer, inflight_total, call_timeout_ms
        for name in self.FIELDS:
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, int):
                raise ValueError("%s is an integer" % name)

    def refusal(self):
        """why the start is refused, or "": bees_tempus_bridge@lim_why, the same checks in the same order and words"""
        if self.score_limit < 0:
            return "score_limit is below 0"
        if not 1 <= self.table_size <= 4096:
            return "table_size is not 1 to 4096"
        if not 1 <= self.rate <= 1000000:
            return "rate is not 1 to 1000000"
        if not 1 <= self.rate_interval_ms <= 3600000:
            return "rate_interval_ms is not 1 to 3600000"
        if not 1 <= self.inflight_per_peer <= 64:
            return "inflight_per_peer is not 1 to 64"
        if not 1 <= self.inflight_total <= 64:
            return "inflight_total is not 1 to 64"
        if not 1 <= self.call_timeout_ms <= 3600000:
            return "call_timeout_ms is not 1 to 3600000"
        return ""


class Export:
    """One function a tempus node exports: what the MFA table (tools/bees_trust_gen.py mfa) is in a Silica program.
      module, function, arity   the name callers give (m:f/arity)
      check   check(args) -> None when the arguments (a list, decoded in TRUST's subset) have the declared types, else
              the reason, an atom's spelling such as "bad_variant" (bees_trust_mfa@check_args); it must return soon
      run     run(args) -> the value; run by the node in a thread of its own when the application answers run(). It
              fails by raising, which fails only that request: the caller sees the connection close (no error body)
      atoms   atoms the arguments and the value may hold, beside the module's and the function's names: a node refuses
              a frame that names an atom it does not hold (unknown_atom), as a Silica program refuses one outside its
              atoms files"""

    def __init__(self, module, function, arity, check, run, atoms=()):
        if not module or not function or not isinstance(module, str) or not isinstance(function, str):
            raise ValueError("a module and a function are atoms")
        if isinstance(arity, bool) or not isinstance(arity, int) or not 0 <= arity <= 255:
            raise ValueError("an arity is 0 to 255")
        self.module, self.function, self.arity, self.check, self.run = module, function, arity, check, run
        self.atoms = frozenset(atoms)

    @property
    def mfa(self):
        return "%s:%s/%d" % (self.module, self.function, self.arity)

    def __repr__(self):
        return "Export(%s)" % self.mfa


class Serving:
    """What a node needs to serve call and cast from tempus nodes: its exports and its bounds. The spec judged is the
    configuration's of the peer's type (edge_spec; on a tempus node the other two are none), the nesting limit its
    term_depth_max."""

    def __init__(self, exports, limits):
        self.exports, self.limits = list(exports), limits


class ServeRefused(BootRefused):
    """A node that serves calls was not started: the text is what follows "serve: boot refused: " in its line."""


class ServedCall:
    """One admitted call or cast of a node that serves calls, told to the application as Event("served", request=...)
    (the Silica table actor's message 90). The application answers it exactly once, from any thread; a second answer
    is ignored, and the call timeout bounds whichever it chooses:
      result(value)  a call's result (a cast's end): a value the application computed, or one a call of its own
                     brought back. For a call it is written as TRUST's result frame (TRUST profile) before the answer
                     counts: a value that profile cannot carry raises ValueError, and the application may answer again
      fail(why)      the request failed: the connection closes with no reply (no error body crosses)
      run()          the node runs the exported function in a thread of its own
    There is no fourth answer: a tempus node has no TRUST side. kind is "call" or "cast"; export, args and mfa say what
    was called. peer_id and peer_type say who called: peer_id is the admitted caller's peer id, the SHA-512 of the
    ML-KEM-1024 key it proved in the handshake (64 bytes), the id admission established and never one a frame or an
    advert claims; peer_type is the caller's type as its token states it ("tempus_edge", "tempus_bridge" or
    "tempus_sentinel")."""

    def __init__(self, node, n, kind, export, args, req_id, peer_id, peer_type):
        self._node, self._n, self._req_id = node, n, req_id
        self.kind, self.export, self.args = kind, export, args
        self.peer_id, self.peer_type = bytes(peer_id), peer_type
        self._answered = False
        self._lock = threading.Lock()

    @property
    def mfa(self):
        return self.export.mfa

    def _first(self):
        with self._lock:
            if self._answered:
                return False
            self._answered = True
            return True

    def _body(self, value):
        return result_frame(self._req_id, value) if self.kind == "call" else b""

    def result(self, value):
        body = self._body(value)
        if self._first():
            self._node._post(lambda: self._node._served_outcome(self._n, 0, body))

    def fail(self, why=""):
        if self._first():
            self._node._post(lambda: self._node._served_outcome(self._n, 1, b""))

    def run(self):
        if not self._first():
            return

        def work():
            try:
                how, body = 0, self._body(self.export.run(list(self.args)))
            except Exception:                    # the function failed: only this request fails (D2)
                how, body = 1, b""
            self._node._post(lambda: self._node._served_outcome(self._n, how, body))
        threading.Thread(target=work, daemon=True).start()

    def __repr__(self):
        return "ServedCall(%s %s)" % (self.kind, self.mfa)


def pick_peer(descriptors, draw):
    """The descriptor at |draw| modulo their number, None when there is none: how an application picks a callee from
    Node.sample with no policy of its own (as the Silica client library's pick_peer does). The draw is the application's."""
    if not descriptors:
        return None
    return descriptors[abs(draw) % len(descriptors)]


# the forbidden guard (src/trust/bees_trust_guard.silica, list for list): SEMP's default deny map and BEES's own
# namespaces, every arity
_BANNED_PREFIXES = ("trust_", "semp_", "tempus_", "bees_", "trpc")
_BANNED_MODULES = frozenset((
    "unicode", "erl_parse", "erl_scan", "erl_eval", "epp", "compile", "code", "rpc", "erpc", "trpc", "erl_ddll", "os",
    "file", "filelib", "filename", "disk_log", "dets", "mnesia", "gen_tcp", "gen_udp", "ssl", "inet", "inet_tcp",
    "inet_udp", "ssh", "inets", "httpd", "httpc", "socket", "http_uri", "init", "persistent_term", "global", "net_adm",
    "net_kernel", "pg", "sys", "dbg", "logger", "gen_server", "gen_statem", "gen_fsm", "gen_event", "supervisor",
    "supervisor_bridge", "application", "ets", "prim_file", "prim_inet", "erl_prim_loader", "zip", "erl_tar", "zlib",
    "re", "io", "io_lib", "timer"))
_BANNED_ERLANG = frozenset((
    "list_to_atom", "list_to_existing_atom", "binary_to_atom", "binary_to_existing_atom", "binary_to_term", "load_nif",
    "open_port", "port_command", "ports", "port_info", "port_control", "halt", "system_flag", "garbage_collect", "apply",
    "spawn", "spawn_link", "spawn_monitor", "spawn_opt", "send", "exit", "trace", "trace_pattern", "system_monitor",
    "system_profile", "loaded", "preloaded", "process_flag", "group_leader", "process_info", "processes", "register",
    "unregister", "registered", "whereis", "set_cookie", "system_info", "statistics", "send_after", "start_timer",
    "cancel_timer"))


def forbidden_mfa(m, f):
    """True when no peer may call m:f whatever a spec says (bees_trust_guard@forbidden)"""
    return m.startswith(_BANNED_PREFIXES) or m in _BANNED_MODULES or (m == "erlang" and f in _BANNED_ERLANG)


class _PeerEntry:
    """one peer of the table: its id, its token's exp, its score, its rate window (start in ms, requests in it), its
    requests in flight"""
    __slots__ = ("id", "exp", "sc", "w0", "wn", "inf")

    def __init__(self, pid, exp, ms):
        self.id, self.exp, self.sc, self.w0, self.wn, self.inf = pid, exp, 0, ms, 0, 0


class _Table:
    """The per-peer table of a node that serves calls (design 17.5; tbr), on the node's thread. The order of the
    entries is the Silica table's (a new one at the end), which decides the order of the bridge_forgot lines and which
    of equal expiries is dropped first. The score follows TRUST's rule: +1 on a refusal, a failure or a timeout, -1 on
    success, floor 0."""

    def __init__(self, limits, say):
        self.limits, self.say = limits, say
        self.entries, self.tot = [], 0

    def audit(self, pid, event, what, cid):
        self.say("[tempus audit] %s peer=%s %s %s" % (event, bytes(pid)[:8].hex(), what, cid))   # cid: "aN"

    def find(self, pid):
        return next((e for e in self.entries if e.id == pid), None)

    def prune(self, now, cid):
        """the entries whose token has expired and that have nothing in flight leave, one line each, from the last"""
        for e in reversed(self.entries):
            if now >= e.exp and e.inf == 0:
                self.audit(e.id, "bridge_forgot", "its token has expired", cid)
        self.entries = [e for e in self.entries if not (now >= e.exp and e.inf == 0)]

    def entry_of(self, pid, exp, ms, cid):
        p = self.find(pid)
        if p is not None:
            p.exp = max(p.exp, exp)
            return p
        if len(self.entries) >= self.limits.table_size:
            o = None
            for h in self.entries:
                if o is None or h.exp < o.exp:
                    o = h
            self.audit(o.id, "bridge_table_full", "dropped: its token expires first", cid)
            self.entries.remove(o)
        p = _PeerEntry(pid, exp, ms)
        self.entries.append(p)
        return p

    def refuse(self, p, event, what, up, cid):
        p.sc += up
        self.audit(p.id, event, what, cid)
        if up > 0:
            self.audit(p.id, "bridge_score", "raised to %d by %s" % (p.sc, event), cid)

    def request(self, pid, exp, now, ms, cid):
        """the checks up to the rate (request, rated): the peer's entry with the request counted in its window, or
        None when it was refused here (the line is written; the caller closes)"""
        lim = self.limits
        self.prune(now, cid)
        p = self.entry_of(pid, exp, ms, cid)
        if p.sc > lim.score_limit:
            self.refuse(p, "bridge_refused", "score %d is above the limit %d" % (p.sc, lim.score_limit), 0, cid)
            return None
        if self.tot >= lim.inflight_total:
            self.refuse(p, "bridge_busy", "the bridge's requests in flight are at their bound", 0, cid)
            return None
        if p.inf >= lim.inflight_per_peer:
            self.refuse(p, "bridge_inflight", "the peer's requests in flight are at their bound", 1, cid)
            return None
        if ms - p.w0 >= lim.rate_interval_ms:
            p.w0, p.wn = ms, 0
        if p.wn >= lim.rate:
            self.refuse(p, "bridge_rate", "more than %d requests in %d ms" % (lim.rate, lim.rate_interval_ms), 1, cid)
            return None
        p.wn += 1
        return p

    def admitted(self, p, what, cid):
        self.audit(p.id, "bridge_admitted", what, cid)
        p.inf += 1
        self.tot += 1

    def outcome(self, pid, answered, how, cid):
        """a request's outcome: how 0 success, 1 the function failed, 2 the call timeout"""
        p = self.find(pid)
        old = p.sc if p is not None else 0
        sc = max(old - 1, 0) if how == 0 else old + 1
        event, what = {0: ("bridge_done", "answered" if answered else "the cast ran"),
                       1: ("user_code_error", "the function failed"),
                       2: ("timeout", "the call took longer than call_timeout_ms")}[how]
        self.audit(pid, event, what, cid)
        if sc != old:
            self.audit(pid, "bridge_score", ("lowered to %d" if how == 0 else "raised to %d") % sc, cid)
        if p is not None:
            p.sc, p.inf = sc, max(p.inf - 1, 0)
        self.tot = max(self.tot - 1, 0)

    def conn_refused(self, event, pid, exp, now, ms, cid):
        """the node's connection refused this peer (ruling NQ-19; conn_refused): exp is the token's exp when the
        peer's token verified, else None; only then may a peer the table does not hold get an entry"""
        self.prune(now, cid)
        if not pid or (self.find(pid) is None and exp is None):
            return
        p = self.entry_of(pid, exp, ms, cid) if exp is not None else self.find(pid)
        p.sc += 1
        self.audit(pid, "bridge_score", "raised to %d by %s" % (p.sc, event), cid)


class _Served:
    """a request whose answer is awaited (the Silica trq)"""
    __slots__ = ("id", "cid", "reply")

    def __init__(self, pid, cid, reply):
        self.id, self.cid, self.reply = pid, cid, reply


def _token_exp(d):
    try:
        return read_token(d[Atom("token")])[0]["exp"]
    except (Refused, KeyError, TypeError):
        return 0


_NOT_SCORED = ("key_rotated", "key_rotated_received", "closed_by_peer", "internal_error")


class Node:
    """A TEMPUS node. See the module's text.

      config     a bees_tempus_config.NodeConfig
      token      the producer's token for the node's identity key, of the node's own type
      address    the address other nodes dial to reach this node, "a.b.c.d:port": what its advert carries
      on_event   a function of one Event: what the application is told
      log        a function of one line of text, for the node's own lines and its audit lines; when it is not given
                 the lines go to standard output, as the Silica node's do
      clock, timers, random    for tests only: see the module's text. An application passes none of them.
      atoms      the atoms the application's program holds beyond the 66 of a production node (NODE_ATOMS), as a
                 Silica program lists them in its atoms file: the names of the functions it calls and the atoms their
                 arguments and results carry. A frame naming an atom the node does not hold is refused as unknown_atom
                 before its kind is looked at. The names of `serving`'s exports, and their atoms, are held anyway.
      serving    a Serving: the node serves call and cast from tempus nodes (role edge only; ruling OQ-26), each
                 admitted one told to the application as Event("served", request=ServedCall). None: it serves none
                 and refuses every call and cast with permission_denied (ruling NQ-25). A node that serves is refused,
                 with the line "serve: boot refused: WHY" and ServeRefused, before anything else is judged.
    """

    def __init__(self, config, *, token, address, on_event, log=None, clock=None, timers=None, random=None, atoms=(),
                 serving=None):
        self.c = config
        self._on_event = on_event
        self._log = log if log is not None else self._stdout
        self._log_lock = threading.Lock()
        if serving is not None:
            why = serving.limits.refusal() or ("" if config.role == "edge" else "the TEMPUS identity's type is not edge")
            if why:
                self._say("serve: boot refused: " + why)
                raise ServeRefused(why)
        held = set(NODE_ATOMS)
        for a in atoms:
            if not isinstance(a, str) or not 1 <= len(a) <= ATOM_CHARS_MAX:
                raise ValueError("an atom is a name of 1 to 255 characters")
            held.add(a)
        for e in (serving.exports if serving is not None else ()):
            held.update((e.module, e.function))
            held.update(e.atoms)
        self.atoms = frozenset(held)
        self._exports = {(e.module, e.function, e.arity): e for e in serving.exports} if serving is not None else {}
        self._table = _Table(serving.limits, self._say) if serving is not None else None
        self._served, self._served_n = {}, 0
        self.clock = clock if clock is not None else SystemClock()
        self.timers = timers if timers is not None else ThreadTimers()
        self.random = random if random is not None else SecureRandom()
        why = pq_available()
        if why:
            raise self._boot_refused(why)
        try:
            self.identity = Identity(config.identity_keyfile, token, address)
        except (OSError, ValueError) as exc:
            raise self._boot_refused("this node's TEMPUS identity key could not be loaded: %s" % exc)
        why = _own_token_why(token, config.typ, self.identity.pub)
        if not why and not (isinstance(address, str) and 3 <= len(address.encode()) <= 261):
            why = "the node's address is not 3 to 261 bytes"
        if why:
            raise self._boot_refused(why)
        self.kid, self.producer_pub = config.producer_kid, config.producer_pub
        self.now, self.state = 0, NO_READING
        self.token_bad = False               # the application was told that the node's own token is not valid
        self.live = self.accepted = self.dialed = 0
        self.join_stage, self.join_delay = 0, config.join_retry_initial_ms   # 0 not begun, 1..3 the store asked, 4 done, 10+ waiting for the clock
        self.join_pending = set()            # the stores a join sample is on its way for
        self.stores = {}
        for typ in TYPES:
            z = config.stores[typ]
            self.stores[typ] = Store(self.identity.peer_id, self.identity.descriptor(), typ == config.typ,
                                     z["capacity"], z["shuffle_length"])
        self._box = queue.Queue()
        self._thread = None
        self._listener = None
        self._accept_thread = None
        self._conns = []
        self._stopping = False
        self._timers = []
        self._up = False

    # ---- lines, events
    @staticmethod
    def _stdout(line):
        sys.stdout.write(line + "\n")
        sys.stdout.flush()

    def _say(self, line):
        with self._log_lock:
            self._log(line)

    def _boot_refused(self, why):
        self._say("tempus: boot refused: " + why)
        return BootRefused(why)

    def _audit(self, event, pid, what, cid):
        """one audit line about a connection. pid is the peer's PROVEN id (proven16), None before the handshake"""
        self._say("[tempus audit] %s peer=%s %s %s" % (event, proven16(pid), what, cid))

    def _tell(self, name, **values):
        try:
            self._on_event(Event(name, **values))
        except Exception as exc:                 # the application's fault must not end the node
            self._say("application: on_event raised %s: %s" % (type(exc).__name__, exc))

    # ---- the application's side
    def start(self):
        """Starts the node's thread. The node reads its clock at once and listens when the first reading has come."""
        if self._thread is not None:
            raise RuntimeError("the node was started before; a node is started once")
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._post(self._boot)
        return self

    def stop(self):
        """Stops the node: it stops listening and ticking, and its connections end within shuffle_timeout_ms."""
        if self._thread is None or self._stopping:
            return
        self._stopping = True
        for t in self._timers:
            try:
                t.cancel()
            except Exception:
                pass
        if self._listener is not None:
            # On Linux a close does not wake a thread that is in accept(); a shutdown does. macOS refuses the
            # shutdown of a listening socket (ENOTCONN), and there the close is what wakes it.
            try:
                self._listener.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self._listener.close()
            except OSError:
                pass
        self._box.put(None)
        self._thread.join()
        if self._accept_thread is not None:
            self._accept_thread.join()
        for t in list(self._conns):
            t.join()

    def set_token(self, token):
        """A new token for the node's own key (the application refreshes it at half of its lifetime). The node's own
        entry carries it from the next shuffle on, and a node that had stopped ticking for its token ticks again.
        ValueError when the token cannot be this node's (it does not read, is of another type or names another key)."""
        token = bytes(token)
        why = _own_token_why(token, self.c.typ, self.identity.pub)
        if why:
            raise ValueError(why)
        self._post(lambda: self._token(token))

    def set_producer_key(self, kid, public_key):
        """The producer's new current key (ruling NQ-5): kid 1 to 64 bytes, key 2592 bytes (ML-DSA-87)."""
        kid = kid.encode() if isinstance(kid, str) else bytes(kid)
        if not 1 <= len(kid) <= 64 or len(public_key) != 2592:
            raise ValueError("the producer key is not a kid of 1 to 64 bytes and a 2592-byte key")
        self._post(lambda: self._key(kid, bytes(public_key)))

    def peers(self, store):
        """A copy of one store's view, [(peer id, descriptor, age)]: for an application that picks a peer itself (a
        bridge to call, for example). Entries are hearsay with an age; a peer in a store may be gone."""
        if store not in TYPES:
            raise ValueError("store is a peer type")
        if self._thread is None or self._stopping:
            raise RuntimeError("the node is not running")
        answer = queue.Queue()
        self._post(lambda: answer.put(list(self.stores[store].view)))
        while True:
            try:
                return answer.get(timeout=0.2)
            except queue.Empty:
                if self._stopping:
                    raise RuntimeError("the node is not running")

    def _ask(self, function):
        """function's answer, computed on the node's thread"""
        if self._thread is None or self._stopping:
            raise RuntimeError("the node is not running")
        answer = queue.Queue()
        self._post(lambda: answer.put(function()))
        while True:
            try:
                return answer.get(timeout=0.2)
            except queue.Empty:
                if self._stopping:
                    raise RuntimeError("the node is not running")

    def sample(self, store, n):
        """Up to n descriptors of one store (at most its shuffle length), drawn as the node draws a tempus/2 sample it
        is asked for: how an application finds a callee, with pick_peer (ruling NQ-24; the Silica application asks its
        own node over tempus/2). Empty when the store is empty or no draws can be had. It waits for the node's thread:
        do not call it from the on_event function."""
        if store not in TYPES:
            raise ValueError("store is a peer type")

        def take():
            out = self.stores[store].sample(n)
            self._refill(store, "reply")
            return [d for (_i, d, _a) in out] if out else []
        return self._ask(take)

    def call(self, store, callee, request, tag):
        """One call or cast to a peer of this node's tempus store ("tempus_edge") or bridge store ("tempus_bridge"),
        the Silica node's tempus_node_call (ruling NQ-24): callee is the descriptor (from sample and pick_peer),
        request TRUST's call or cast frame (bees_tempus_codec.call_frame_terms), tag the application's number for it.
        The node dials the callee under its own identity, sends the one frame, repeats nothing, and tells the
        application once: Event("call_answered", tag, body) with the result frame's body (within term_depth_max, from
        a peer whose token has the store's type), or Event("call_closed", tag, why, removed): no error body crosses,
        so why is this node's own word; removed says the callee could not be dialed, failed the handshake or
        admission, or timed out, and its entry was dropped from the store as a dead partner's is. Only a tempus node
        calls (ruling NQ-26), never a sentinel (NQ-27). The whole call is bounded by shuffle_timeout_ms: set it above
        the callee's call timeout. A result naming atoms the node does not hold is refused: list them in `atoms`."""
        request = bytes(request)
        self._post(lambda: self._call(store, callee, request, tag))

    # ---- the node's thread
    def _post(self, function):
        self._box.put(function)

    def _run(self):
        while True:
            function = self._box.get()
            if function is None:
                return
            try:
                function()
            except Exception as exc:             # a fault of this module: say so; the node goes on
                self._say("tempus: internal error: %s: %s" % (type(exc).__name__, exc))

    def _later(self, ms, function, name):
        if self._stopping:
            return
        self._timers = [t for t in self._timers if getattr(t, "is_alive", lambda: True)()]
        self._timers.append(self.timers.call_later(ms, lambda: self._post(function), name))

    def _boot(self):
        for typ in TYPES:
            self._refill(typ, "tick")
            self._refill(typ, "reply")
            self._arm_tick(typ)
        self._read_clock()

    def _arm_tick(self, typ):
        self._later(self.c.stores[typ]["tick_ms"], lambda: self._timer(typ), "tick " + typ)

    def _refill(self, typ, purpose):
        s = self.stores[typ]
        if getattr(s, purpose + "_draws") is None:
            setattr(s, purpose + "_draws", self.random.draws(typ, purpose, s.count + 1))

    def _changed(self, typ, before):
        view = self.stores[typ].view
        if view != before:
            self._tell("view", store=typ, entries=list(view))

    def _verifier(self):
        return Verifier(self.producer_pub, self.kid, self.now, self.c.clock_skew_s, self.c.whitelist)

    def _snapshot(self, count, deadline):
        s = _Snapshot()
        s.identity = Identity.__new__(Identity)
        s.identity.__dict__.update(self.identity.__dict__)
        s.verifier, s.count, s.deadline, s.atoms = self._verifier(), count, deadline, self.atoms
        return s

    def _max_count(self):
        return max(z["shuffle_length"] for z in self.c.stores.values())

    # ---- the clock
    def _read_clock(self):
        self._later(self.c.clock_read_ms, self._read_clock, "clock")
        self._reading(self.clock.read())

    def _reading(self, n):
        c = self.c
        was = self.now
        now, state, say, again = clock_turn(self.state, self.now, n, c.clock_back, c.clock_back_limit_s, c.clock_fail)
        if again:
            self._say("clock: the system clock is read again")
        back = "the system clock went back by %d s" % (was - n) if n is not None else ""
        self.now, self.state = now, state
        if say == 1:
            self._say("clock: the system clock is read")
            self._listen()
        elif say in (2, 3, 4):
            text = "the system clock could not be read: " + {
                2: "the node has not started",
                3: "the node admits no connection and does not tick until it is read again",
                4: "the node goes on with its last reading"}[say]
            self._say("clock: " + text)
            self._tell("clock_unreadable", text=text)
        elif say == 6:
            self._say("clock: %s; the node follows it" % back)
        elif say == 7:
            self._say("clock: %s; the node holds its time until the system clock has reached it" % back)
        elif say == 8:
            self._say("clock: the system clock has reached the held time; the node follows it again")
        elif say == 9:
            text = ("%s, more than clock_back_limit_s %d: the node has stopped; it admits no connection and does not "
                    "tick until its application starts it again" % (back, c.clock_back_limit_s))
            self._say("clock: " + text)
            self._tell("stopped", text=text)
        if again and self.join_stage > 10:       # the join request that waited for the clock is made at once
            store = self.join_stage - 10
            self.join_stage = store
            self._join(store, 1)

    # ---- listening
    def _listen(self):
        c = self.c
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((c.listen_host, c.port))
            sock.listen(64)
        except OSError as exc:
            sock.close()
            self._say("the listening link has gone down")
            self._tell("listen_failed", text=str(exc))
            return
        self._listener = sock
        self._accept_thread = threading.Thread(target=self._accept, args=(sock,), daemon=True)
        self._accept_thread.start()
        self._up = True
        self._say("%s node %s listening on %s" % (c.typ, peer8(self.identity.peer_id), self.identity.addr))
        for typ in TYPES:
            self._say("store %s: capacity %d, shuffle length %d" % (typ, c.stores[typ]["capacity"], c.stores[typ]["shuffle_length"]))
        if not c.sentinels:
            self._say("join: no sentinel is configured")
            self.join_stage = 4
        else:
            self.join_stage, self.join_delay = 1, c.join_retry_initial_ms
            self._join(1, 1)

    def _accept(self, sock):
        while not self._stopping:
            try:
                conn, _ = sock.accept()
            except OSError:
                break
            began = time.monotonic()
            self._post(lambda conn=conn, began=began: self._accepted(conn, began))

    def _accepted(self, sock, began):
        closes = clock_closes(self.state)
        full = self.live >= self.c.inflight_max
        self.accepted += 1
        cid = "a%d" % self.accepted
        role = closes or ("inflight_refused" if full else "")
        if not role:
            self.live += 1
        snap = self._snapshot(self._max_count(), began + self.c.shuffle_timeout_ms / 1000.0)
        self._spawn(lambda: self._serve(sock, snap, cid, role))

    def _spawn(self, function):
        self._conns = [t for t in self._conns if t.is_alive()]
        t = threading.Thread(target=function, daemon=True)
        self._conns.append(t)
        t.start()

    # ---- an accepted connection (its own thread)
    def _open(self, sock, snap, cid, server, key=None):
        """the PQNoise handshake with its audit line; None when it failed"""
        try:
            link = pq_open(sock, snap.identity, server, snap.deadline, key)
        except LinkRefused as why:
            # a connection that ends before its first sealed message leaves no line, as on the Silica node: until then
            # nothing says who the peer is, and anyone can open and close a connection
            if why.event != "closed_by_peer":
                self._audit(why.event, None, why.what, cid)
            return None
        self._audit("pq_established", None, link.established(), cid)
        return link

    def _serve(self, sock, snap, cid, role):
        try:
            self._serve_in(sock, snap, cid, role)
        except Exception as exc:                 # a fault of this module, never the peer's doing
            self._say("tempus: internal error on %s: %s: %s" % (cid, type(exc).__name__, exc))
            try:
                sock.close()
            except OSError:
                pass
        if not role:
            self._post(self._closed)

    def _serve_in(self, sock, snap, cid, role):
        link = self._open(sock, snap, cid, True)
        if link is None:
            return
        wire = Wire(link.session, snap.deadline)
        # the proven peer: every audit line of this connection names it from here on, whatever its advert claims
        pid = peer_id(link.peer_key)
        if role:
            # peer=-, as on the Silica node, which closes such a connection before it has the key of the handshake
            self._audit(role, None, {
                "inflight_refused": "more accepted connections than inflight_max: closed at once",
                "clock_refused": "the system clock cannot be read: closed at once",
                "clock_stopped": "the node stopped after its system clock went back: closed at once"}[role], cid)
            wire.close()
            return
        try:
            peer = admit(wire, link, snap.identity, snap.verifier,
                         lambda d: self._audit("key_rotated", pid, ROTATED_TEXT, cid), snap.atoms)
            self._audit("admitted", pid, self._how(peer), cid)
            body = rotated_or(read_frame(wire, "request", peer.d, True), "request", peer.d, snap.atoms)
            kind = kind_of(body, snap.atoms)
            fields = None
            if kind == "shuffle":
                try:
                    _k, fields = read_body(body, snap.count)
                except Refused as why:
                    raise Ended("protocol_error", str(why), "request", peer.d, proved=True)
                try:
                    snap.verifier.check_entries(fields["store"], fields["entries"])
                except Refused as why:
                    raise Ended("entry_refused", str(why), "request", peer.d, proved=True)
            elif kind not in ("sample", "call", "cast"):
                raise Ended("protocol_error", "not a request: %s" % why_refused(body, snap.atoms),
                            "request", peer.d, proved=True)
        except Ended as why:
            if why.event == "key_rotated":
                pass                             # its line was written when the frame went out
            elif why.event != "key_rotated_received":
                self._audit(why.event, pid, why.what, cid)
            else:
                self._audit("key_rotated", pid, why.what, cid)
                self._post(lambda: self._tell("key_rotated", kid=why.kid, dialed=False))
            if self._table is not None and why.event not in _NOT_SCORED and len(link.peer_key) == 1568:
                # ruling NQ-19: a node that serves calls raises the score of a peer its connection refused. The id is
                # the SHA-512 of the key of the handshake, never the advert's word; the descriptor goes
                # with it only once the peer's token verified
                event, d = why.event, (why.peer if why.proved else None)
                self._post(lambda: self._peer_refused(event, pid, d, cid))   # bound here: `why` ends with this block
            wire.close()
            return
        answer = queue.Queue()
        self._post(lambda: self._request(kind, body, fields, peer, cid, answer.put))
        while True:                              # the node always answers (a served call by its call timeout at the
                                                 # latest); a node that is being stopped does not
            try:
                reply = answer.get(timeout=0.2)
                break
            except queue.Empty:
                if self._stopping:
                    wire.close()
                    return
        if reply is not None:
            wire.send(frame(reply))
        wire.close()

    @staticmethod
    def _how(peer):
        return "%s, %s" % (peer.typ, "tempus whitelist entry %d" % peer.index if peer.index >= 0
                           else "token and handshake")

    def _closed(self):
        self.live -= 1

    # ---- an admitted peer's request (the node's thread): reply(the reply body, or None to close with no reply), once
    def _request(self, kind, body, fields, peer, cid, reply):
        try:
            if kind == "shuffle":
                reply(self._rq_shuffle(fields, peer, cid))
            elif kind == "sample":
                reply(self._rq_sample(body, peer, cid))
            else:
                self._rq_call(body, peer, cid, reply)
        except Exception:
            reply(None)                          # the connection is not left waiting for a fault of this module
            raise

    def _ms(self):
        return int(time.monotonic() * 1000)

    def _rq_call(self, body, peer, cid, reply):
        """A call or a cast (tn_rq_call). First the frame is walked with the node's term_depth_max (ruling NQ-28): the
        connection let it through under the ceiling only. A frame nested deeper is refused with the connection's own
        words, and a node that serves calls scores it as it scores the connection's refusals (tn_rq_deep). Then a
        node that serves calls judges it with its table; a node that serves none refuses it (tn_rq_unserved; ruling
        NQ-25): permission_denied with the m:f/arity text, or protocol_error with TRUST's words for a frame that is no
        well-formed request; nothing is scored and no forbidden guard is applied."""
        depth = self.c.depth
        if not kind_at(body, depth, self.atoms):
            self._audit("protocol_error", peer.d[Atom("id")], "not a request: " + why_refused_at(body, depth, self.atoms), cid)
            reply(None)
            if self._table is not None:
                self._table.conn_refused("protocol_error", peer.d[Atom("id")], _token_exp(peer.d), self.now, self._ms(), cid)
            return
        if self._table is None:
            try:
                r = parse_request(body, depth, self.atoms)
            except Refused as why:
                self._audit("protocol_error", peer.d[Atom("id")], str(why), cid)
            else:
                self._audit("permission_denied", peer.d[Atom("id")], r.mfa, cid)
            reply(None)
            return
        self._rq_served(body, peer, cid, reply)

    def _rq_served(self, body, peer, cid, reply):
        """the table's checks (bees_tempus_bridge's request, rated, checked, slotted, admit), in that order"""
        t = self._table
        pid = peer.d[Atom("id")]
        p = t.request(pid, _token_exp(peer.d), self.now, self._ms(), cid)
        if p is None:
            reply(None)
            return
        try:
            # the walk here has the ceiling: the node's own term_depth_max was applied before (_rq_call)
            r = parse_request(body, DEPTH_CEILING, self.atoms)
        except Refused as why:
            t.refuse(p, "protocol_error", str(why), 1, cid)
            reply(None)
            return
        fn, args, refusal = self._exports.get((r.m, r.f, r.a)), None, None
        if forbidden_mfa(r.m, r.f):
            refusal = ("forbidden_mfa", r.mfa)
        elif not self.c.spec(peer.typ).permits(r.m, r.f, r.a):
            refusal = ("permission_denied", r.mfa)
        elif fn is None:
            refusal = ("permission_denied", r.mfa + " is not in the program")
        else:
            try:
                args = request_args(r)
                try:
                    bad = fn.check(args)
                except Exception:
                    bad = "the type check failed"
            except Refused as why:
                bad = str(why)
            if bad:
                refusal = ("protocol_error", "%s: args refused %s" % (r.mfa, bad))
        if refusal is not None:
            t.refuse(p, refusal[0], refusal[1], 1, cid)
            reply(None)
            return
        t.admitted(p, "%s %s" % (r.kind, r.mfa), cid)
        self._served_n += 1
        n = self._served_n
        self._served[n] = _Served(pid, cid, reply)
        self._later(t.limits.call_timeout_ms, lambda: self._served_outcome(n, 2, b""), "call timeout")
        self._tell("served", request=ServedCall(self, n, r.kind, fn, args, r.req_id, pid, peer.typ))

    def _served_outcome(self, n, how, body):
        """a served request's first outcome (trq, outcome): how 0 success (body: a call's result frame, empty for a
        cast), 1 failed, 2 the call timeout; the counts, the score, the answer to the connection"""
        rq = self._served.pop(n, None)
        if rq is None:
            return
        self._table.outcome(rq.id, bool(body), how, rq.cid)
        rq.reply(body if how == 0 and body else None)

    def _peer_refused(self, event, pid, d, cid):
        """ruling NQ-19 (the Silica table's 83): the connection refused an accepted peer; its score rises by one"""
        if self._table is None:
            return
        if d is not None:
            self._table.conn_refused(event, d[Atom("id")], _token_exp(d), self.now, self._ms(), cid)
        else:
            self._table.conn_refused(event, pid, None, self.now, self._ms(), cid)

    # ---- a call or cast the application asked for (ruling NQ-24; tn_call)
    def _call_why(self, store, callee):
        if self.c.typ != "tempus_edge":
            return "only a tempus node calls"
        if store not in ("tempus_edge", "tempus_bridge"):
            return "a call goes to a tempus node or a bridge"
        if not clock_ticks(self.state):
            return "the node has no clock reading"
        try:
            check_descriptor(callee)
        except (Refused, KeyError, TypeError, AttributeError):
            return "the callee's descriptor does not read"
        if not dialable(callee[Atom("addr")]):
            return "the callee's address is not one this build dials"
        return ""

    def _call(self, store, callee, request, tag):
        why = self._call_why(store, callee)
        if why:
            self._say("call: not made: " + why)
            self._tell("call_closed", tag=tag, why=why, removed=False)
            return
        self.dialed += 1
        cid = "d%d" % self.dialed
        addr, pid, key = callee[Atom("addr")].decode("ascii"), callee[Atom("id")], callee[Atom("pub")]
        self._say("call: to %s at %s %s" % (peer8(pid), addr, cid))
        self._dial(addr, key, request, cid, self.c.stores[store]["shuffle_length"],
                   lambda what, value, peer, sent: self._called(store, tag, pid, addr, cid, what, value, peer, sent), expect=pid)

    def _called(self, store, tag, pid, addr, cid, what, value, peer, sent):
        if value == "unexpected_peer":
            # another admitted peer answered at the callee's address: nothing was sent to it and nothing of it
            # changes; the callee is removed, its descriptor no longer leads to its key
            self._say("call: to %s at %s %s: not the expected peer (answered by %s)" % (peer8(pid), addr, cid, peer8(peer.d[Atom("id")])))
            self._call_removed(store, tag, pid, "not the expected peer")
            return
        if what == "reply":
            if peer.typ != store:
                self._call_closed(store, tag, pid, cid, "the peer that answered is not a " + store, False)
            elif kind_at(value, self.c.depth, self.atoms) != "result":
                self._call_closed(store, tag, pid, cid, "the reply is not a result within term_depth_max", False)
            else:
                self._say("call: %s answered %s" % (peer8(pid), cid))
                self._tell("call_answered", tag=tag, body=value)
            return
        # the callee is lost (tn_call_lost): it could not be dialed, failed the handshake or admission before the
        # request was sent (not this node's own signer or random source), or timed out at any stage. A key_rotated
        # answer, and a close after the request was sent (a refusal, a failed function, every cast), leave it.
        lost = value != "key_rotated" and (value == "timeout" or (not sent and value != "internal_error"))
        self._call_closed(store, tag, pid, cid, value, lost)

    def _call_closed(self, store, tag, pid, cid, why, lost):
        self._say("call: %s closed, %s %s" % (peer8(pid), why, cid))
        if lost:
            self._call_removed(store, tag, pid, why)
        else:
            self._tell("call_closed", tag=tag, why=why, removed=False)

    def _call_removed(self, store, tag, pid, why):
        """the callee is dropped from the store it was taken from, and the application told the call closed"""
        self._say("call: %s is removed from the %s store" % (peer8(pid), store))
        s = self.stores[store]
        before = list(s.view)
        s.drop(pid)
        self._changed(store, before)
        self._tell("call_closed", tag=tag, why=why, removed=True)

    def _rq_shuffle(self, fields, peer, cid):
        typ = fields["store"]
        s = self.stores[typ]
        before = list(s.view)
        received = [(d[Atom("id")], d, age) for age, d in fields["entries"]]
        out = s.request(peer.d[Atom("id")], received) if len(received) <= s.count else None
        self._refill(typ, "reply")
        if out is None:
            self._audit("shuffle_refused", peer.d[Atom("id")], "the store refused the frame", cid)
            return None
        self._changed(typ, before)
        return shuffle_reply(typ, [(age, d) for (_i, d, age) in out])

    def _rq_sample(self, body, peer, cid):
        try:
            _k, fields = read_body(body, ENTRIES_MAX)
            _k, fields = read_body(body, self.c.stores[fields["store"]]["shuffle_length"])
        except Refused as why:
            self._audit("protocol_error", peer.d[Atom("id")], str(why), cid)
            return None
        typ = fields["store"]
        out = self.stores[typ].sample(fields["n"])
        self._refill(typ, "reply")
        if self.c.typ == "tempus_sentinel":
            # a sentinel inserts the peer that asks it into its store of the peer's type, after the sample was taken
            # (the join, design section 6; ruling NQ-13), so a joiner is never answered with itself
            mine = self.stores[peer.typ]
            before = list(mine.view)
            mine.insert((peer.d[Atom("id")], peer.d, 0))
            self._changed(peer.typ, before)
        if out is None:
            return None
        return sample_reply(typ, [(age, d) for (_i, d, age) in out])

    # ---- ticks
    def _own_why(self):
        try:
            token_rules(self.identity.descriptor(), self.kid, self.now, self.c.clock_skew_s)
        except Refused as why:
            return str(why)
        return ""

    def _timer(self, typ):
        self._arm_tick(typ)
        if clock_ticks(self.state):
            self._tick(typ)

    def _tick(self, typ):
        why = self._own_why()
        if why:
            if not self.token_bad:
                self._say("own token: %s; ticking has stopped" % why)
                self._tell("token_invalid", why=why)
            self.token_bad = True
            return
        s = self.stores[typ]
        before = list(s.view)
        skew = self.c.clock_skew_s
        gone = [e[0] for e in s.view if self.now >= read_token(e[1][Atom("token")])[0]["exp"] + skew]
        for pid in gone:                          # an entry dies with its token (ruling OQ-4)
            s.drop(pid)
        if gone:
            self._say("expired in %s:%s" % (typ, "".join(" " + peer8(p) for p in gone)))
        act = s.tick()
        self._changed(typ, before)
        if act[0] == "skipped":
            self._refill(typ, "tick")
            self._tick_ended(typ, "skipped (no draws)")
        elif act[0] == "aged":
            self._tick_ended(typ, "aged only (a shuffle is in flight)")
        elif act[0] == "empty":
            self._tick_ended(typ, "the view is empty")
            if self.join_stage == 4 and typ not in self.join_pending and self.c.sentinels:
                self._join(TYPES.index(typ) + 1, 0)      # an empty view: the node asks a sentinel again
        else:
            self._refill(typ, "tick")
            self._shuffle_out(typ, act[1], act[2])

    def _tick_ended(self, typ, how):
        self._say("tick %s: %s" % (typ, how))

    def _shuffle_out(self, typ, partner, buffer):
        d = partner[1]
        addr = d[Atom("addr")]
        head = "tick %s: shuffle with %s" % (typ, peer8(partner[0]))
        if not dialable(addr):
            self._say(head + ": its address is not one this build dials")
            self._shuffle_failed(typ)
            return
        self.dialed += 1
        cid = "d%d" % self.dialed
        addr = addr.decode("ascii")
        self._say("%s at %s %s" % (head, addr, cid))
        body = shuffle(typ, [(age, dd) for (_i, dd, age) in buffer])
        self._dial(addr, d[Atom("pub")], body, cid, self.stores[typ].count,
                   lambda what, value, peer, sent: self._shuffle_done(typ, cid, what, value))

    def _shuffle_failed(self, typ):
        s = self.stores[typ]
        before = list(s.view)
        s.failed()
        self._changed(typ, before)
        self._tick_ended(typ, "shuffle failed")

    def _shuffle_done(self, typ, cid, what, value):
        s = self.stores[typ]
        if what != "reply":
            self._say("tick %s: the partner did not answer, %s %s" % (typ, value, cid))
            self._shuffle_failed(typ)
            return
        try:
            kind, fields = read_body(value, s.count)
            ok = kind == "shuffle_reply" and fields["store"] == typ
        except Refused:
            ok = False
        if not ok:
            self._shuffle_failed(typ)
            return
        before = list(s.view)
        merged = s.reply([(d[Atom("id")], d, age) for age, d in fields["entries"]])
        self._changed(typ, before)
        self._tick_ended(typ, "shuffle merged" if merged else "shuffle failed")

    # ---- the join (design section 6): one sample per store to a sentinel
    def _join(self, store, x):
        """store 1..3; x // 2 is the sentinel asked; x odd: part of the join at start, which goes on to the next store
        and retries; x even: asked again after a tick found the view empty"""
        typ = TYPES[store - 1]
        if self.state == PAUSED:
            # while the node waits for its clock it dials nobody: the request is remembered and made at once when the
            # clock is read again (owner's ruling of 2026-11-20, option d of the join question)
            self._say("join: the request for %s waits until the system clock is read again" % typ)
            self.join_stage = 10 + store
            return
        if self.state == STOPPED:
            return
        self.dialed += 1
        cid = "d%d" % self.dialed
        addr, key = self.c.sentinels[x // 2][0], self.c.sentinels[x // 2][2]
        count = self.stores[typ].count
        self._say("join: asking the sentinel at %s for %s %s" % (addr, typ, cid))
        self.join_pending.add(typ)
        self._dial(addr, key, sample(typ, count), cid, count,
                   lambda what, value, peer, sent: self._join_done(store, x, cid, what, value, peer))

    def _join_done(self, store, x, cid, what, value, peer):
        typ = TYPES[store - 1]
        self.join_pending.discard(typ)
        s = self.stores[typ]
        fields = None
        if what == "reply":
            try:
                kind, fields = read_body(value, ENTRIES_MAX)
                if kind != "sample_reply":
                    fields, value = None, "the reply is not a sample reply"
            except Refused as why:
                fields, value = None, str(why)
        if fields is None:
            self._say("join: the sentinel did not answer for %s, %s %s" % (typ, value, cid))
            self._join_failed(store, x)
            return
        self._say("join: the sentinel answered for %s %s" % (typ, cid))
        if fields["store"] == typ and len(fields["entries"]) <= s.count:
            before = list(s.view)
            for age, d in fields["entries"]:
                s.insert((d[Atom("id")], d, age))
            self._changed(typ, before)
        if peer.typ == "tempus_sentinel":
            # the joiner keeps the sentinel it joined through (ruling NQ-12): into the sentinel store at age 0, after
            # the sample's entries; an entry of it already there only becomes younger
            mine = self.stores["tempus_sentinel"]
            before = list(mine.view)
            mine.insert((peer.d[Atom("id")], peer.d, 0))
            self._changed("tempus_sentinel", before)
        if x % 2 == 1:
            if store < 3:
                self.join_stage, self.join_delay = store + 1, self.c.join_retry_initial_ms
                self._join(store + 1, 1)
            else:
                self._say("join: done")
                self.join_stage, self.join_delay = 4, self.c.join_retry_initial_ms

    def _join_failed(self, store, x):
        typ = TYPES[store - 1]
        if x // 2 + 1 < len(self.c.sentinels):
            self._join(store, x + 2)
        elif x % 2 == 0:
            self._say("join: no sentinel answered for %s" % typ)
        else:
            self._say("join: no sentinel answered for %s; waiting to try again" % typ)
            self._later(self.join_delay, lambda: self._join_retry(store), "join retry")
            self.join_stage = store
            self.join_delay = min(self.join_delay * 2, self.c.join_retry_max_ms)

    def _join_retry(self, store):
        if self.state != STOPPED:
            self._join(store, 1)

    # ---- a dialed connection: `done(what, value, peer, sent)` runs on the node's thread with ("reply", body, Admitted)
    # or ("failed", the event, None); sent says whether the request had been sent (a callee that fails after it is not
    # lost: ruling NQ-24)
    def _dial(self, addr, key, request, cid, count, done, expect=None):
        """key: the public key of the peer dialed (a tempus/2 connection is dialed to a key: a sentinel's is in the
        configuration, any other peer's in its descriptor). expect: the callee's id for a call (the request goes to that peer or to no one); None for gossip's own
        dials (a shuffle or a join takes any admitted peer)"""
        snap = self._snapshot(count, time.monotonic() + self.c.shuffle_timeout_ms / 1000.0)
        self._spawn(lambda: self._dialing(addr, key, request, cid, snap, done, expect))

    def _dialing(self, addr, key, request, cid, snap, done, expect):
        state = {"sent": False}
        try:
            what, value, peer = self._dialing_in(addr, key, request, cid, snap, state, expect)
        except Exception as exc:                 # a fault of this module, never the peer's doing
            self._say("tempus: internal error on %s: %s: %s" % (cid, type(exc).__name__, exc))
            what, value, peer = "failed", "internal_error", None
        sent = state["sent"]
        self._post(lambda: done(what, value, peer, sent))

    def _dialing_in(self, addr, key, request, cid, snap, state, expect):
        host, _, port = addr.rpartition(":")
        try:
            sock = socket.create_connection((host, int(port)), timeout=max(0.001, snap.deadline - time.monotonic()))
        except OSError:
            return "failed", "connect_failed", None
        link = self._open(sock, snap, cid, False, key)
        if link is None:
            return "failed", "connect_failed", None
        wire = Wire(link.session, snap.deadline)
        pid = peer_id(link.peer_key)             # the proven peer: the SHA-512 of the key that was dialed
        try:
            peer = admit(wire, link, snap.identity, snap.verifier,
                         lambda d: self._audit("key_rotated", pid, ROTATED_TEXT, cid), snap.atoms)
            self._audit("admitted", pid, self._how(peer), cid)
            # the id admission established (SHA-512 of the handshake's key, checked against the advert), never one a frame claims
            if expect is not None and peer.d[Atom("id")] != bytes(expect):
                wire.close()
                return "failed", "unexpected_peer", peer
            wire.send(frame(request))
            state["sent"] = True
            body = rotated_or(read_frame(wire, "reply", peer.d, True), "reply", peer.d, snap.atoms)
            kind = kind_of(body, snap.atoms)
            if kind in ("shuffle_reply", "sample_reply"):
                try:
                    _k, fields = read_body(body, snap.count)
                except Refused as why:
                    raise Ended("protocol_error", str(why), "reply", peer.d, proved=True)
                try:
                    snap.verifier.check_entries(fields["store"], fields["entries"])
                except Refused as why:
                    raise Ended("entry_refused", str(why), "reply", peer.d, proved=True)
            elif kind not in ("done", "result"):
                raise Ended("protocol_error", "the reply is not a reply frame", "reply", peer.d, proved=True)
        except Ended as why:
            wire.close()
            if why.event == "key_rotated_received":
                self._audit("key_rotated", pid, why.what, cid)
                self._post(lambda: self._tell("key_rotated", kid=why.kid, dialed=True))
                return "failed", "key_rotated", None
            if why.event == "key_rotated":
                return "failed", "key_rotated_sent", None
            self._audit(why.event, pid, why.what, cid)
            return "failed", why.event, None
        wire.close()
        return "reply", body, peer

    # ---- the application's values
    def _token(self, token):
        self.identity.token = token
        self.token_bad = False
        self._say("own token replaced")
        for s in self.stores.values():
            s.with_me(self.identity.descriptor())

    def _key(self, kid, public_key):
        self.kid, self.producer_pub = kid, public_key
        self._say("producer key replaced, kid %s" % kid.decode("utf-8", "replace"))
