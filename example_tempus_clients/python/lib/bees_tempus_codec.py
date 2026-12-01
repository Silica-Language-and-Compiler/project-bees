"""The Python TEMPUS extension: the tempus/1 codec (development-plan/tempus-design.md sections 4, 5 and 8).

This module writes and reads every tempus/1 frame body with its own ETF writer and reader (the subset the frames use:
maps with atom keys, atoms, binaries, integers, lists), checks every bound of design section 8, and reads tokens. It
was written from the design document, not from the Silica units, so that the two agreeing byte for byte
(test_bees_tempus_client.py against the golden of trials/t2_tempus_frames) is evidence about the wire.

It holds nothing that is for tests only. The two test-only frames, tick and clock, are not here: to this module they
are frames of no kind, as they are to a production node (owner's ruling of 2026-11-20). Token making is not here
either: a token is made by the producer, never by a peer. Both are in bees_tempus_testing.py, which only tests and
trials import.

Nothing here opens a connection, holds a key or reads a clock.

The ETF writer and reader have three profiles:

  TEMPUS  the subset tempus/1 uses: maps with atom keys, atoms, binaries, integers of up to 64 bits of magnitude,
          lists. Every tempus/1 frame and the token are read and written in this profile. It is the default, and its
          bytes and refusals are the reference the other extensions were checked against: they are unchanged.
  TERM    every term BEES's Silica codec carries (src/inter_nodal/bees_term_wire.silica): integers of any size,
          floats, atoms, binaries, bit strings, tuples, proper and improper lists, byte lists, maps with keys of any
          type, and pids, references, ports and funs carried as their own bytes, never interpreted. It is the codec for
          terms of BEAM mode's shape; no frame of this module uses it.
  TRUST   the part of TERM that TRUST carries (src/trust/bees_trust_frame.silica, check and skip_tag; design
          inter-nodal-modes.md 1.2 item 4 and 3.6): integers of up to 255 bytes of magnitude, floats, atoms, binaries,
          byte lists, proper lists, tuples and maps (keys of any type below the top level). No integer beyond 255
          bytes (111), bit string (77), improper list, pid, reference, port or fun. TRUST's call, cast and result
          frames are read and written in this profile: a Silica bridge refuses the rest of TERM.

The TERM profile reads what bees_term_wire reads and writes what it writes, byte for byte as term_to_binary/1 of
OTP 26+ writes it:

  integer   97, 98, 110 (and 111 beyond 255 bytes); read: 97, 98, 110, 111     float  70 (NEW_FLOAT_EXT); 99 refused
  atom      119, or 118 above 255 bytes; read: 119, 118, 115, 100             binary 109
  bit str   77; 8 bits used in the last byte is a binary, unused bits cleared  tuple  104, or 105 above 255 elements
  list      108 ... tail; 107 when every element is an integer 0..255, the tail is nil and there are at most 65535
            elements; 106 for nil; read: 107 of length 0 is nil
  map       116, atom-keyed maps in name order, other maps in the order given
  pid 88 103, reference 90 114 101, port 120 89 102, fun 112 113: carried; only the extent is checked
  compressed (80), the old float (99), the distribution header (68) and the other tags are refused: unsupported

Limits of the TERM profile (those of bees_term_wire): nesting 64 (too_deep), 65536 elements in one term (too_long),
1024 pairs in one map (too_long), atom names of 255 characters (too_long, bad_utf8). A map key given twice is refused
both ways (duplicate_field when read, ValueError when written); keys are compared by their canonical bytes, with the
pairs of every map inside a key in the order of their own canonical bytes.

The TRUST profile reads as TERM does, with the reasons of bees_trust_frame's check for what it refuses: every tag
but 97, 98, 110, 70, 119, 115, 118, 100, 109, 107, 106, 108, 104, 105 and 116 is unsupported (111, 77, the pid,
reference, port and fun tags, 99, 80 and the rest), and a 108 whose tail is not 106 is bad_tag. It writes as TERM does
and raises ValueError for an integer of more than 255 bytes of magnitude, a BitString of 1 to 7 bits, an
ImproperList and an Opaque. Its limits are TERM's but for the nesting: 128 (too_deep) both ways, the ceiling of
TRUST's term_depth_max (ruling NQ-28 of 2026-11-30), where TERM keeps bees_term_wire's 64. Depth is counted from the
term written or read (its own depth 1), so a TRUST frame's map is 1 here where the node's walk counts it 0.

One Python form per term in the TERM profile:
  integer   int (any size; never bool)              float        float (finite)
  atom      Atom (a str subclass)                   binary       bytes (bytearray is accepted when writing)
  bit str   BitString(data, bits), bits 1..7        tuple        tuple
  list      list (nil is [])                        improper     ImproperList(items, tail)
  map       dict when every key is an Atom; Pairs([(key, value), ...]) otherwise, in the order given (wire order when read)
  pid, reference, port, fun                         Opaque(its bytes, tag included)

The TERM profile was written from the design document and the header of bees_term_wire.silica, not from the Silica
units, and checked against bytes as term_to_binary/1 writes them (the same cases as the Swift extension's), not
against a bridge.
"""
import hashlib
import math
import struct

KINDS = ("advert", "pop_challenge", "pop_response", "key_rotated", "shuffle", "shuffle_reply", "sample", "sample_reply",
         "done")
TYPES = ("tempus_edge", "tempus_bridge", "tempus_sentinel")
AGE_MAX = 65535
ENTRIES_MAX = 64          # the literal ceiling of entries in one frame
FRAME_MAX = 131072
TEMPUS = "tempus"            # the profile tempus/1 uses: the default
TERM = "term"                # every term the Silica codec carries
TRUST = "trust"              # the part of TERM that TRUST carries: TRUST's call, cast and result frames
TERM_NESTING_MAX = 64         # the TERM profile's nesting limit: bees_term_wire's (BEAM mode)
TRUST_NESTING_MAX = 128       # the TRUST profile's: TRUST's ceiling of term_depth_max (ruling NQ-28 of 2026-11-30),
                              # counted as the node's walk counts (the frame's map is level 0); this codec counts the
                              # outermost term as level 1, so it allows TRUST_NESTING_MAX + 1 levels, as the other
                              # extensions do
DEPTH_TEMPUS = 6              # the node's walk of every tempus/1 frame, a literal
DEPTH_CEILING = 128           # the literal ceiling of the walk of a call, cast or result frame (bees_tempus_frame@depth_max)
TERM_TOKENS_MAX = 65536
TERM_PAIRS_MAX = 1024
ATOM_CHARS_MAX = 255


class Refused(Exception):
    """A body, a token or a peer this side does not accept; the text says why. `event` is the audit event a node
    writes for it (design section 5 and the Silica node's audit lines), "" where the caller decides."""

    def __init__(self, why, event=""):
        Exception.__init__(self, why)
        self.event = event


class Atom(str):
    """An Erlang atom (a str subclass, so a frame can tell atoms from binaries)."""
    __slots__ = ()

    def __repr__(self):
        return "Atom(%s)" % str.__repr__(self)


class BitString:
    """A bit string whose last byte is not whole: `bits` (1..7) of its last byte are used. A bit string with all 8 bits
    of its last byte used is a binary (bytes). Read ones have their unused low bits cleared; the writer clears them."""
    __slots__ = ("data", "bits")

    def __init__(self, data, bits):
        self.data, self.bits = bytes(data), bits

    def __eq__(self, other):
        return isinstance(other, BitString) and (self.data, self.bits) == (other.data, other.bits)

    def __hash__(self):
        return hash((BitString, self.data, self.bits))

    def __repr__(self):
        return "BitString(%r, %d)" % (self.data, self.bits)


class ImproperList:
    """A list of one or more elements whose tail is not a list: [1, 2 | x] is ImproperList([1, 2], x)."""
    __slots__ = ("items", "tail")
    __hash__ = None

    def __init__(self, items, tail):
        self.items, self.tail = list(items), tail

    def __eq__(self, other):
        return isinstance(other, ImproperList) and (self.items, self.tail) == (other.items, other.tail)

    def __repr__(self):
        return "ImproperList(%r, %r)" % (self.items, self.tail)


class Pairs:
    """A map with a key that is not an atom, as its (key, value) pairs in order (the wire order, when read). Keys may be
    of any type, unhashable ones included. A map whose keys are all atoms is read as a dict."""
    __slots__ = ("pairs",)
    __hash__ = None

    def __init__(self, pairs=()):
        self.pairs = [(k, v) for (k, v) in pairs]

    def __eq__(self, other):
        return isinstance(other, Pairs) and self.pairs == other.pairs

    def __len__(self):
        return len(self.pairs)

    def __iter__(self):
        return iter(self.pairs)

    def __repr__(self):
        return "Pairs(%r)" % (self.pairs,)


class Opaque:
    """A pid, a reference, a port or a fun: the term's own bytes, its tag included, carried and never interpreted."""
    __slots__ = ("data",)

    def __init__(self, data):
        self.data = bytes(data)

    def __eq__(self, other):
        return isinstance(other, Opaque) and self.data == other.data

    def __hash__(self):
        return hash((Opaque, self.data))

    def __repr__(self):
        return "Opaque(%r)" % (self.data,)


def _profile(profile):
    if profile not in (TEMPUS, TERM, TRUST):
        raise ValueError("the profile is %r, %r or %r" % (TEMPUS, TERM, TRUST))
    return profile


# ---------------------------------------------------------------- ETF, the subset tempus/1 uses (the TEMPUS profile)
def _enc(term, out):
    if isinstance(term, Atom):
        name = term.encode("utf-8")
        if len(name) > 255:
            raise ValueError("atom too long for tempus/1")
        out += b"\x77" + bytes([len(name)]) + name
    elif isinstance(term, bool):
        raise ValueError("tempus/1 carries no booleans")
    elif isinstance(term, int):
        if 0 <= term <= 255:
            out += b"\x61" + bytes([term])
        elif -2 ** 31 <= term < 2 ** 31:
            out += b"\x62" + struct.pack(">i", term)
        else:
            mag = abs(term)
            digits = mag.to_bytes((mag.bit_length() + 7) // 8, "little")
            if len(digits) > 8:
                raise ValueError("integer beyond 64 bits")
            out += b"\x6e" + bytes([len(digits), 1 if term < 0 else 0]) + digits
    elif isinstance(term, (bytes, bytearray)):
        out += b"\x6d" + struct.pack(">I", len(term)) + bytes(term)
    elif isinstance(term, list):
        if term:
            out += b"\x6c" + struct.pack(">I", len(term))
            for x in term:
                _enc(x, out)
        out += b"\x6a"
    elif isinstance(term, dict):
        out += b"\x74" + struct.pack(">I", len(term))
        for key in sorted(term, key=lambda k: k.encode("utf-8")):   # keys in name order: one byte form
            if not isinstance(key, Atom):
                raise ValueError("a map key must be an atom")
            _enc(key, out)
            _enc(term[key], out)
    else:
        raise ValueError("no tempus/1 form for %r" % type(term))


# ---------------------------------------------------------------- the TERM profile: writing
def _is_byte(x):
    return isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 255


def _masked(data, bits):
    """The bytes with the unused low bits of the last byte cleared (`bits` of it are used, 1..7)."""
    return data[:-1] + bytes([data[-1] & (0xFF << (8 - bits)) & 0xFF])


def _atom_term(term, out):
    if len(term) > ATOM_CHARS_MAX:
        raise ValueError("an atom of more than 255 characters")
    name = term.encode("utf-8")
    if len(name) <= 255:
        out += b"\x77" + bytes([len(name)]) + name
    else:
        out += b"\x76" + struct.pack(">H", len(name)) + name


def _int_term(n, out):
    if 0 <= n <= 255:
        out += b"\x61" + bytes([n])
    elif -2 ** 31 <= n < 2 ** 31:
        out += b"\x62" + struct.pack(">i", n)
    else:
        mag = abs(n)
        digits = mag.to_bytes((mag.bit_length() + 7) // 8, "little")
        if len(digits) <= 255:
            out += b"\x6e" + bytes([len(digits), 1 if n < 0 else 0]) + digits
        else:
            out += b"\x6f" + struct.pack(">I", len(digits)) + bytes([1 if n < 0 else 0]) + digits


def _enc_term(term, out, depth, dmax=TERM_NESTING_MAX):
    if depth > dmax:
        raise ValueError("nested deeper than %d" % dmax)
    if isinstance(term, Atom):
        _atom_term(term, out)
    elif isinstance(term, bool):
        raise ValueError("a bool has no term form: write Atom('true') or Atom('false')")
    elif isinstance(term, int):
        _int_term(term, out)
    elif isinstance(term, float):
        if not math.isfinite(term):
            raise ValueError("a float that is not finite")
        out += b"\x46" + struct.pack(">d", term)
    elif isinstance(term, (bytes, bytearray)):
        out += b"\x6d" + struct.pack(">I", len(term)) + bytes(term)
    elif isinstance(term, BitString):
        if not term.data or not 1 <= term.bits <= 8:
            raise ValueError("a bit string uses 1 to 8 bits of 1 or more bytes")
        if term.bits == 8:
            out += b"\x6d" + struct.pack(">I", len(term.data)) + term.data
        else:
            out += b"\x4d" + struct.pack(">I", len(term.data)) + bytes([term.bits]) + _masked(term.data, term.bits)
    elif isinstance(term, tuple):
        if len(term) <= 255:
            out += b"\x68" + bytes([len(term)])
        else:
            out += b"\x69" + struct.pack(">I", len(term))
        for x in term:
            _enc_term(x, out, depth + 1, dmax)
    elif isinstance(term, list):
        if not term:
            out += b"\x6a"
        elif len(term) <= 65535 and all(_is_byte(x) for x in term):
            out += b"\x6b" + struct.pack(">H", len(term)) + bytes(term)
        else:
            out += b"\x6c" + struct.pack(">I", len(term))
            for x in term:
                _enc_term(x, out, depth + 1, dmax)
            out += b"\x6a"
    elif isinstance(term, ImproperList):
        if not term.items:
            raise ValueError("an improper list has one or more elements")
        if isinstance(term.tail, (list, ImproperList)):
            raise ValueError("the tail of an improper list is a list: write the one list")
        out += b"\x6c" + struct.pack(">I", len(term.items))
        for x in term.items:
            _enc_term(x, out, depth + 1, dmax)
        _enc_term(term.tail, out, depth + 1, dmax)
    elif isinstance(term, dict):
        if len(term) > TERM_PAIRS_MAX:
            raise ValueError("a map of more than 1024 pairs")
        if not all(isinstance(k, Atom) for k in term):
            raise ValueError("a dict's keys are atoms: a map with other keys is Pairs")
        out += b"\x74" + struct.pack(">I", len(term))
        for key in sorted(term, key=lambda k: k.encode("utf-8")):
            _atom_term(key, out)
            _enc_term(term[key], out, depth + 1, dmax)
    elif isinstance(term, Pairs):
        if len(term.pairs) > TERM_PAIRS_MAX:
            raise ValueError("a map of more than 1024 pairs")
        seen = set()
        for k, _ in term.pairs:
            c = _canonical(k)
            if c in seen:
                raise ValueError("a map with a key twice")
            seen.add(c)
        out += b"\x74" + struct.pack(">I", len(term.pairs))
        for k, v in term.pairs:
            _enc_term(k, out, depth + 1, dmax)
            _enc_term(v, out, depth + 1, dmax)
    elif isinstance(term, Opaque):
        # the bytes must be exactly one carried term
        r = _TermReader(term.data, TERM_NESTING_MAX)
        try:
            ok = r.term(1) == term and r.pos == len(term.data)
        except Refused:
            ok = False
        if not ok:
            raise ValueError("the bytes are not one pid, reference, port or fun")
        out += term.data
    else:
        raise ValueError("no term form for %r" % type(term))


def _canonical(term):
    """The bytes a map key is compared by: what the TERM writer writes for it, with the pairs of every map inside it in
    the order of their own canonical bytes (so two keys that are maps with the same pairs in another order are equal)."""
    if isinstance(term, Pairs):
        parts = sorted(_canonical(k) + _canonical(v) for k, v in term.pairs)
        return b"\x74" + struct.pack(">I", len(parts)) + b"".join(parts)
    if isinstance(term, dict):
        if not all(isinstance(k, Atom) for k in term):
            raise ValueError("a dict's keys are atoms: a map with other keys is Pairs")
        out = bytearray(b"\x74" + struct.pack(">I", len(term)))
        for key in sorted(term, key=lambda k: k.encode("utf-8")):
            _atom_term(key, out)
            out += _canonical(term[key])
        return bytes(out)
    if isinstance(term, tuple):
        head = b"\x68" + bytes([len(term)]) if len(term) <= 255 else b"\x69" + struct.pack(">I", len(term))
        return head + b"".join(_canonical(x) for x in term)
    if isinstance(term, list) and term and not (len(term) <= 65535 and all(_is_byte(x) for x in term)):
        return b"\x6c" + struct.pack(">I", len(term)) + b"".join(_canonical(x) for x in term) + b"\x6a"
    if isinstance(term, ImproperList):
        return (b"\x6c" + struct.pack(">I", len(term.items)) + b"".join(_canonical(x) for x in term.items)
                + _canonical(term.tail))
    out = bytearray()
    _enc_term(term, out, 1)
    return bytes(out)


def _trust_refuse(term, depth):
    """ValueError for anything in `term` that TRUST does not carry (the TRUST profile's writer checks the term with
    this before the TERM writer writes it): an integer of more than 255 bytes of magnitude, a bit string that is not
    a binary, an improper list, a pid, reference, port or fun."""
    if depth > TRUST_NESTING_MAX + 1:
        raise ValueError("nested deeper than %d" % TRUST_NESTING_MAX)
    if isinstance(term, int) and not isinstance(term, bool):
        if (abs(term).bit_length() + 7) // 8 > 255:
            raise ValueError("TRUST carries no integer of more than 255 bytes")
    elif isinstance(term, BitString):
        if term.bits != 8:
            raise ValueError("TRUST carries no bit string")
    elif isinstance(term, ImproperList):
        raise ValueError("TRUST carries no improper list")
    elif isinstance(term, Opaque):
        raise ValueError("TRUST carries no pid, reference, port or fun")
    elif isinstance(term, (tuple, list)):
        for x in term:
            _trust_refuse(x, depth + 1)
    elif isinstance(term, dict):
        for x in term.values():
            _trust_refuse(x, depth + 1)
    elif isinstance(term, Pairs):
        for k, v in term.pairs:
            _trust_refuse(k, depth + 1)
            _trust_refuse(v, depth + 1)


def etf_encode(term, profile=TEMPUS):
    """The bytes of a term, beginning with the version byte 131. TEMPUS (the default) writes tempus/1's subset and
    raises ValueError for anything else; TERM writes every term the Silica codec carries; TRUST writes the part of
    TERM that TRUST carries and raises ValueError for the rest."""
    out = bytearray(b"\x83")
    if _profile(profile) == TEMPUS:
        _enc(term, out)
    else:
        if profile == TRUST:
            _trust_refuse(term, 1)
        _enc_term(term, out, 1, TRUST_NESTING_MAX + 1 if profile == TRUST else TERM_NESTING_MAX)
    return bytes(out)


# ---------------------------------------------------------------- reading
class _Reader:
    """The TEMPUS profile's reader."""

    def __init__(self, data, depth_max):
        self.data, self.pos, self.depth_max = data, 0, depth_max

    def take(self, n):
        if n < 0 or self.pos + n > len(self.data):
            raise Refused("truncated")
        chunk = self.data[self.pos:self.pos + n]
        self.pos += n
        return chunk

    def atom(self, name):
        """An atom's name must be UTF-8 (tags 119 and 118 say so); bytes that are not are refused, never raised."""
        try:
            return Atom(name.decode("utf-8"))
        except UnicodeDecodeError:
            raise Refused("bad_atom")

    def term(self, depth):
        if depth > self.depth_max:
            raise Refused("too_deep")
        tag = self.take(1)[0]
        if tag == 0x77:
            return self.atom(self.take(self.take(1)[0]))
        if tag == 0x76:
            return self.atom(self.take(struct.unpack(">H", self.take(2))[0]))
        if tag == 0x61:
            return self.take(1)[0]
        if tag == 0x62:
            return struct.unpack(">i", self.take(4))[0]
        if tag == 0x6e:
            n, sign = self.take(1)[0], self.take(1)[0]
            if n > 8:
                raise Refused("unsupported")
            v = int.from_bytes(self.take(n), "little")
            return -v if sign else v
        if tag == 0x6d:
            return self.take(struct.unpack(">I", self.take(4))[0])
        if tag == 0x6a:
            return []
        if tag == 0x6c:
            n = struct.unpack(">I", self.take(4))[0]
            if n > len(self.data):
                raise Refused("truncated")
            items = [self.term(depth + 1) for _ in range(n)]
            if self.take(1) != b"\x6a":
                raise Refused("bad_tag")
            return items
        if tag == 0x74:
            n = struct.unpack(">I", self.take(4))[0]
            if n > len(self.data):
                raise Refused("truncated")
            m = {}
            for _ in range(n):
                key = self.term(depth + 1)
                if not isinstance(key, Atom):
                    raise Refused("bad_tag")
                if key in m:
                    raise Refused("duplicate_field")
                m[key] = self.term(depth + 1)
            return m
        raise Refused("bad_tag" if tag in (0x68, 0x69, 0x6b, 0x46) else "unsupported")


_CARRIED = (0x58, 0x67, 0x5a, 0x72, 0x65, 0x78, 0x59, 0x66, 0x70, 0x71)
_UNSUPPORTED = (0x50, 0x63, 0x44, 0x45, 0x52, 0x75, 0x79)


class _TermReader(_Reader):
    """The TERM profile's reader. Its atom() takes a length (and whether the name is Latin-1), not the name's bytes as
    the TEMPUS reader's does; its refusal of a name that is not UTF-8 is bad_utf8, bees_term_wire's word."""

    def __init__(self, data, depth_max):
        _Reader.__init__(self, data, depth_max)
        self.tokens = 0          # elements read so far: the bound on one term

    def u16(self):
        return struct.unpack(">H", self.take(2))[0]

    def u32(self):
        return struct.unpack(">I", self.take(4))[0]

    def count(self, n, each=1):
        """A count of things each at least `each` bytes long, checked against the bytes that remain and the elements."""
        if n > (len(self.data) - self.pos) // each:
            raise Refused("truncated")
        self.tokens += n
        if self.tokens > TERM_TOKENS_MAX:
            raise Refused("too_long")
        return n

    def atom(self, n, latin1=False):
        """An atom's name: UTF-8 (118, 119), or Latin-1 (100, 115)."""
        raw = bytes(self.take(n))
        if latin1:
            name = raw.decode("latin-1")
        else:
            try:
                name = raw.decode("utf-8")
            except UnicodeDecodeError:
                raise Refused("bad_utf8")
        if len(name) > ATOM_CHARS_MAX:
            raise Refused("too_long")
        return Atom(name)

    def any_atom(self):
        """An atom in any of its four forms: the node of a pid, a reference or a port, or a fun's module and function."""
        tag = self.take(1)[0]
        if tag == 0x77:
            self.atom(self.take(1)[0])
        elif tag == 0x76:
            self.atom(self.u16())
        elif tag == 0x73:
            self.atom(self.take(1)[0], latin1=True)
        elif tag == 0x64:
            self.atom(self.u16(), latin1=True)
        else:
            raise Refused("bad_tag")

    def term(self, depth):
        if depth > self.depth_max:
            raise Refused("too_deep")
        start = self.pos
        tag = self.take(1)[0]
        if tag == 0x77:
            return self.atom(self.take(1)[0])
        if tag == 0x76:
            return self.atom(self.u16())
        if tag == 0x73:
            return self.atom(self.take(1)[0], latin1=True)
        if tag == 0x64:
            return self.atom(self.u16(), latin1=True)
        if tag == 0x61:
            return self.take(1)[0]
        if tag == 0x62:
            return struct.unpack(">i", self.take(4))[0]
        if tag in (0x6e, 0x6f):
            n = self.take(1)[0] if tag == 0x6e else self.u32()
            sign = self.take(1)[0]
            v = int.from_bytes(self.take(n), "little")
            if sign > 1:
                raise Refused("bad_tag")
            return -v if sign else v
        if tag == 0x46:
            f = struct.unpack(">d", self.take(8))[0]
            if not math.isfinite(f):
                raise Refused("bad_tag")
            return f
        if tag == 0x6d:
            return bytes(self.take(self.u32()))
        if tag == 0x4d:
            n = self.u32()
            bits = self.take(1)[0]
            data = bytes(self.take(n))
            if not 1 <= bits <= 8 or n < 1:
                raise Refused("out_of_range")
            return data if bits == 8 else BitString(_masked(data, bits), bits)
        if tag in (0x68, 0x69):
            n = self.count(self.take(1)[0] if tag == 0x68 else self.u32())
            return tuple(self.term(depth + 1) for _ in range(n))
        if tag == 0x6a:
            return []
        if tag == 0x6b:
            n = self.count(self.u16())
            return list(self.take(n))
        if tag == 0x6c:
            n = self.count(self.u32())
            items = [self.term(depth + 1) for _ in range(n)]
            # a tail that is a list makes one list: what is written after the elements is its own term
            tail = self.term(depth + 1)
            if isinstance(tail, list):
                return items + tail
            if isinstance(tail, ImproperList):
                return ImproperList(items + tail.items, tail.tail)
            return ImproperList(items, tail) if items else tail
        if tag == 0x74:
            n = self.count(self.u32(), each=2)
            if n > TERM_PAIRS_MAX:
                raise Refused("too_long")
            pairs = []
            for _ in range(n):
                key = self.term(depth + 1)
                pairs.append((key, self.term(depth + 1)))
            if all(isinstance(k, Atom) for k, _ in pairs):
                m = {}
                for k, v in pairs:
                    if k in m:
                        raise Refused("duplicate_field")
                    m[k] = v
                return m
            seen = set()
            for k, _ in pairs:
                c = _canonical(k)
                if c in seen:
                    raise Refused("duplicate_field")
                seen.add(c)
            return Pairs(pairs)
        if tag in _CARRIED:
            self.carried(tag)
            return Opaque(self.data[start:self.pos])
        raise Refused("unsupported" if tag in _UNSUPPORTED else "bad_tag")

    def carried(self, tag):
        """The extent of a pid, a reference, a port or a fun after its tag (bees_etf_scan's spans)."""
        if tag in (0x58, 0x78):                 # NEW_PID_EXT, V4_PORT_EXT
            self.any_atom()
            self.take(12)
        elif tag == 0x67:                       # PID_EXT
            self.any_atom()
            self.take(9)
        elif tag in (0x5a, 0x72):               # NEWER_REFERENCE_EXT, NEW_REFERENCE_EXT
            n = self.u16()
            self.any_atom()
            self.take((4 if tag == 0x5a else 1) + 4 * n)
        elif tag in (0x65, 0x66):               # REFERENCE_EXT, PORT_EXT
            self.any_atom()
            self.take(5)
        elif tag == 0x59:                       # NEW_PORT_EXT
            self.any_atom()
            self.take(8)
        elif tag == 0x70:                       # NEW_FUN_EXT: the size counts itself
            size = self.u32()
            if size < 4:
                raise Refused("truncated")
            self.take(size - 4)
        elif tag == 0x71:                       # EXPORT_EXT: module, function, arity
            self.any_atom()
            self.any_atom()
            if self.take(1)[0] != 0x61:
                raise Refused("bad_tag")
            self.take(1)
        else:
            raise Refused("bad_tag")


class _TrustReader(_TermReader):
    """The TRUST profile's reader: the TERM reader with bees_trust_frame's refusals. A tag TRUST does not carry is
    unsupported before anything after it is read; a list's tail must be nil (bad_tag), and is never another list."""

    def term(self, depth):
        if depth > self.depth_max:
            raise Refused("too_deep")
        if self.pos >= len(self.data):
            raise Refused("truncated")
        tag = self.data[self.pos]
        if tag not in _TRUST_TAGS:
            raise Refused("unsupported")
        if tag != 0x6c:
            return _TermReader.term(self, depth)     # its elements come back here: self.term is this method
        self.pos += 1
        n = self.count(self.u32())
        items = [self.term(depth + 1) for _ in range(n)]
        if self.take(1)[0] != 0x6a:
            raise Refused("bad_tag")
        return items


_TRUST_TAGS = frozenset((0x61, 0x62, 0x6e, 0x46, 0x77, 0x73, 0x76, 0x64, 0x6d, 0x6b, 0x6a, 0x6c, 0x68, 0x69, 0x74))


def etf_decode(data, depth_max=None, size_max=FRAME_MAX, profile=TEMPUS):
    """One term from bytes that begin with the version byte 131 and hold nothing after the term. TEMPUS (the default)
    reads tempus/1's subset; TERM reads every term the Silica codec carries; TRUST reads the part of TERM that TRUST
    carries. depth_max defaults to 6 for TEMPUS, 64 for TERM and 128 for TRUST."""
    _profile(profile)
    if len(data) > size_max:
        raise Refused("too_large")
    if len(data) < 1:
        raise Refused("truncated")
    if data[0] != 0x83:
        raise Refused("bad_version")
    if profile == TEMPUS:
        r = _Reader(data, 6 if depth_max is None else depth_max)
    else:
        dflt = TRUST_NESTING_MAX + 1 if profile == TRUST else TERM_NESTING_MAX
        r = (_TrustReader if profile == TRUST else _TermReader)(data, dflt if depth_max is None else depth_max)
    r.pos = 1
    term = r.term(1)
    if r.pos != len(data):
        raise Refused("trailing_bytes")
    return term


# ---------------------------------------------------------------- identities, descriptors, tokens
def peer_id(pub):
    """The identity of a public key: its SHA-512 (design section 4)."""
    return hashlib.sha512(pub).digest()


def descriptor(pid, pub, addr, token):
    return {Atom("id"): bytes(pid), Atom("pub"): bytes(pub), Atom("addr"): addr.encode() if isinstance(addr, str) else bytes(addr),
            Atom("token"): bytes(token)}


def _check_keys(m, keys, what):
    if not isinstance(m, dict):
        raise Refused("%s is not a map" % what)
    have = set(m)
    want = {Atom(k) for k in keys}
    if have - want:
        raise Refused("unknown_field")
    if want - have:
        raise Refused("missing_field")


def _bin(m, key, lo, hi, text):
    v = m[Atom(key)]
    if not isinstance(v, bytes) or not lo <= len(v) <= hi:
        raise Refused(text)
    return v


def check_descriptor(d):
    _check_keys(d, ("id", "pub", "addr", "token"), "descriptor")
    _bin(d, "id", 64, 64, "id is not 64 bytes")
    _bin(d, "pub", 32, 32, "pub is not 32 bytes")
    _bin(d, "addr", 3, 261, "addr is not 3 to 261 bytes")
    _bin(d, "token", 65, 1024, "token is not 65 to 1024 bytes")
    return d

def read_token(token):
    """The structure and bounds of a token: (fields, payload, signature). The signature is NOT verified here."""
    if not 65 <= len(token) <= 1024:
        raise Refused("token is not 65 to 1024 bytes")
    sig, payload = token[:64], token[64:]
    m = etf_decode(payload, depth_max=2)
    if not isinstance(m, dict) or len(m) != 5:
        raise Refused("the token is not a map of five keys")
    _check_keys(m, ("kid", "sub", "typ", "nbf", "exp"), "token")
    kid = _bin(m, "kid", 1, 64, "kid is not 1 to 64 bytes")
    sub = _bin(m, "sub", 32, 32, "sub is not 32 bytes")
    typ, nbf, exp = m[Atom("typ")], m[Atom("nbf")], m[Atom("exp")]
    if not isinstance(typ, Atom) or typ not in TYPES:
        raise Refused("typ is not a peer type")
    if not isinstance(nbf, int) or not isinstance(exp, int) or isinstance(nbf, Atom) or nbf < 0 or exp < 0:
        raise Refused("nbf or exp is not a time")
    if exp <= nbf:
        raise Refused("exp is not after nbf")
    return {"kid": kid, "sub": sub, "typ": str(typ), "nbf": nbf, "exp": exp}, payload, sig



# ---------------------------------------------------------------- frame bodies
def _typ(store):
    if store not in TYPES:
        raise ValueError("store is one of %s" % (TYPES,))
    return Atom(store)


def advert(d):
    return etf_encode({Atom("t"): Atom("advert"), Atom("ver"): 1, Atom("d"): d})


def challenge(nonce):
    return etf_encode({Atom("t"): Atom("pop_challenge"), Atom("nonce"): bytes(nonce)})


def response(sig):
    return etf_encode({Atom("t"): Atom("pop_response"), Atom("sig"): bytes(sig)})


def key_rotated(kid):
    return etf_encode({Atom("t"): Atom("key_rotated"), Atom("kid"): kid.encode() if isinstance(kid, str) else kid})


def _entries(kind, store, entries):
    return etf_encode({Atom("t"): Atom(kind), Atom("store"): _typ(store),
                       Atom("entries"): [{Atom("age"): age, Atom("d"): d} for (age, d) in entries]})


def shuffle(store, entries):
    """entries: a list of (age, descriptor)."""
    return _entries("shuffle", store, entries)


def shuffle_reply(store, entries):
    return _entries("shuffle_reply", store, entries)


def sample_reply(store, entries):
    return _entries("sample_reply", store, entries)


def sample(store, n):
    return etf_encode({Atom("t"): Atom("sample"), Atom("store"): _typ(store), Atom("n"): n})

def done():
    return etf_encode({Atom("t"): Atom("done")})



def read_body(body, shuffle_length):
    """A body as (kind, fields), every bound of design section 8 checked; Refused(reason) otherwise."""
    m = etf_decode(body)
    if not isinstance(m, dict):
        raise Refused("bad_tag")
    t = m.get(Atom("t"))
    if not isinstance(t, Atom) or t not in KINDS:
        raise Refused("unknown kind")
    kind = str(t)
    if kind == "advert":
        _check_keys(m, ("t", "ver", "d"), kind)
        if m[Atom("ver")] != 1:
            raise Refused("ver is not 1")
        return kind, {"d": check_descriptor(m[Atom("d")])}
    if kind == "pop_challenge":
        _check_keys(m, ("t", "nonce"), kind)
        return kind, {"nonce": _bin(m, "nonce", 32, 32, "nonce is not 32 bytes")}
    if kind == "pop_response":
        _check_keys(m, ("t", "sig"), kind)
        return kind, {"sig": _bin(m, "sig", 64, 64, "sig is not 64 bytes")}
    if kind == "key_rotated":
        _check_keys(m, ("t", "kid"), kind)
        return kind, {"kid": _bin(m, "kid", 1, 64, "kid is not 1 to 64 bytes")}
    if kind in ("shuffle", "shuffle_reply", "sample_reply"):
        _check_keys(m, ("t", "store", "entries"), kind)
        store, entries = m[Atom("store")], m[Atom("entries")]
        if not isinstance(store, Atom) or store not in TYPES:
            raise Refused("store is not a peer type")
        if not isinstance(entries, list):
            raise Refused("entries is not a list")
        if len(entries) > ENTRIES_MAX or len(entries) > shuffle_length:
            raise Refused("more entries than the shuffle length")
        out = []
        for e in entries:
            _check_keys(e, ("age", "d"), "entry")
            age = e[Atom("age")]
            if not isinstance(age, int) or isinstance(age, Atom) or not 0 <= age <= AGE_MAX:
                raise Refused("age is not 0 to 65535")
            out.append((age, check_descriptor(e[Atom("d")])))
        return kind, {"store": str(store), "entries": out}
    if kind == "sample":
        _check_keys(m, ("t", "store", "n"), kind)
        store, n = m[Atom("store")], m[Atom("n")]
        if not isinstance(store, Atom) or store not in TYPES:
            raise Refused("store is not a peer type")
        if not isinstance(n, int) or not 1 <= n <= shuffle_length:
            raise Refused("n is not 1 to the shuffle length")
        return kind, {"store": str(store), "n": n}
    _check_keys(m, ("t",), kind)
    return kind, {}


def frame(body):
    """The body with its 4-byte big-endian length, as it travels."""
    if len(body) > FRAME_MAX:
        raise ValueError("body above the frame ceiling")
    return struct.pack(">I", len(body)) + body



def call_frame(req_id, m, f, args, kind="call", arity=None):
    """C3: TRUST's request frame as a bridge reads it (design 17.4; the form of src/trust/bees_trust_frame.silica
    enc_request, written here independently): #{t => call | cast, ver => 1, req_id => <<bytes>>, m => M, f => F,
    a => length(args), args => [integers], opts => #{}}. args is a list of integers (what the trial's functions take),
    written in the TEMPUS profile: always LIST_EXT."""
    rid = req_id.encode() if isinstance(req_id, str) else bytes(req_id)
    return etf_encode({Atom("t"): Atom(kind), Atom("ver"): 1, Atom("req_id"): rid, Atom("m"): Atom(m), Atom("f"): Atom(f),
                       Atom("a"): len(args) if arity is None else arity, Atom("args"): list(args), Atom("opts"): {}})


def _req_id(req_id):
    rid = req_id.encode() if isinstance(req_id, str) else bytes(req_id)
    if not 1 <= len(rid) <= 16:
        raise ValueError("req_id is 1 to 16 bytes")
    return rid


def call_frame_terms(req_id, m, f, terms, kind="call"):
    """TRUST's request frame with arguments of any shape in TRUST's subset: tuples, floats, maps with any keys, integers
    of up to 255 bytes, and so on (the bridge's MFA table checks them against the types its manifest declares); an
    argument that is a bit string, an improper list, a pid, reference, port or fun, or a larger integer raises
    ValueError. Written in the TRUST profile, as term_to_binary writes it: a list of integers 0..255 is STRING_EXT, so
    call_frame_terms with integer arguments is not the same bytes as call_frame."""
    if kind not in ("call", "cast"):
        raise ValueError("a request to a bridge is a call or a cast")
    terms = list(terms)
    return etf_encode({Atom("t"): Atom(kind), Atom("ver"): 1, Atom("req_id"): _req_id(req_id), Atom("m"): Atom(m),
                       Atom("f"): Atom(f), Atom("a"): len(terms), Atom("args"): terms, Atom("opts"): {}}, profile=TRUST)


def result_frame(req_id, value):
    """TRUST's result frame: the answer to a call, `value` a term of any shape in TRUST's subset (TRUST profile)."""
    return etf_encode({Atom("t"): Atom("result"), Atom("ver"): 1, Atom("req_id"): _req_id(req_id), Atom("value"): value},
                      profile=TRUST)



def read_any(body, shuffle_length=ENTRIES_MAX):
    """(kind, fields) of any body: a tempus/1 frame by read_body; a map whose `t` is no tempus/1 kind (TRUST's result,
    call, cast) with its fields as decoded, unchecked; else ("undecoded", {"why": reason}). A TRUST frame is read in
    the TRUST profile, so its args or value may be any term of TRUST's subset (tuples, floats, and so on) and a frame
    holding anything else (a pid, a bit string, an improper list, an integer beyond 255 bytes) is undecoded; a
    tempus/1 frame is still read only in tempus/1's subset."""
    try:
        return read_body(body, shuffle_length)
    except Refused as why:
        first = str(why)
    try:
        m = etf_decode(body, profile=TRUST)
    except Refused:
        return "undecoded", {"why": first}
    t = m.get(Atom("t")) if isinstance(m, dict) else None
    if isinstance(t, Atom) and t not in KINDS:
        return str(t), {str(k): v for k, v in m.items() if k != "t"}
    return "undecoded", {"why": first}



# ---------------------------------------------------------------- the structure check of a node
# The atoms a production BEES TEMPUS node holds (the atom table of a node built from src/tempus and src/trust without
# the test unit: trials/t6_tempus_clock, node P). A node refuses a frame that names any other atom, with the reason
# unknown_atom, before it looks at the frame's kind. `tick`, `clock`, `ms`, `wait` and `later` are not among them.
NODE_ATOMS = frozenset((
    "a", "addr", "advert", "age", "args", "bad_tag", "bad_variant", "bad_version", "call", "cast", "closed",
    "connect_failed", "d", "deadline_ms", "dns_error", "done", "duplicate_field", "entries", "erlang", "error", "exp",
    "f", "goaway", "hello", "id", "key_rotated", "kid", "m", "missing_field", "n", "nbf", "nonce", "ok", "opts",
    "out_of_range", "pop_challenge", "pop_response", "protocol_error", "pub", "req_id", "result", "sample",
    "sample_reply", "server_not_pinned", "shuffle", "shuffle_reply", "sig", "store", "sub", "t", "tempus_bridge",
    "tempus_edge", "tempus_sentinel", "timeout", "token", "token_issue", "token_present", "too_deep", "too_large",
    "too_long", "trailing_bytes", "truncated", "typ", "unknown_atom", "unknown_field", "unsupported", "value", "ver"))
_ONCE = ("t", "ver", "req_id", "m", "f", "a", "args", "opts", "value", "token")   # keys the walk refuses twice


class _Walk(Exception):
    pass


def _skip(s, pos, depth, dmax, atoms):
    n = len(s)
    if depth > dmax:
        raise _Walk("too_deep")
    if pos >= n:
        raise _Walk("truncated")
    tag = s[pos]

    def need(end):
        if end > n:
            raise _Walk("truncated")
        return end

    def count(start, k, d):
        if k > n - start:
            raise _Walk("truncated")
        for _ in range(k):
            start = _skip(s, start, d, dmax, atoms)
        return start
    if tag == 97:
        return need(pos + 2)
    if tag == 98:
        return need(pos + 5)
    if tag == 70:
        return need(pos + 9)
    if tag == 106:
        return pos + 1
    if tag == 110:
        need(pos + 2)
        return need(pos + 3 + s[pos + 1])
    if tag in (119, 115, 118, 100):
        hdr = 2 if tag in (119, 115) else 3
        need(pos + hdr)
        size = s[pos + 1] if hdr == 2 else struct.unpack(">H", s[pos + 1:pos + 3])[0]
        end = need(pos + hdr + size)
        try:
            known = s[pos + hdr:end].decode("utf-8") in atoms
        except UnicodeDecodeError:
            known = False
        if not known:
            raise _Walk("unknown_atom")
        return end
    if tag == 109:
        need(pos + 5)
        return need(pos + 5 + struct.unpack(">I", s[pos + 1:pos + 5])[0])
    if tag == 107:
        need(pos + 3)
        return need(pos + 3 + struct.unpack(">H", s[pos + 1:pos + 3])[0])
    if tag == 108:
        need(pos + 5)
        end = count(pos + 5, struct.unpack(">I", s[pos + 1:pos + 5])[0], depth + 1)
        if end >= n:
            raise _Walk("truncated")
        if s[end] != 106:
            raise _Walk("bad_tag")
        return end + 1
    if tag == 104:
        need(pos + 2)
        return count(pos + 2, s[pos + 1], depth + 1)
    if tag == 105:
        need(pos + 5)
        return count(pos + 5, struct.unpack(">I", s[pos + 1:pos + 5])[0], depth + 1)
    if tag == 116:
        need(pos + 5)
        return count(pos + 5, 2 * struct.unpack(">I", s[pos + 1:pos + 5])[0], depth + 1)
    raise _Walk("unsupported")


def structure_reason(body, atoms=NODE_ATOMS, depth_max=6):
    """The structure check a node makes on a frame before it looks at its kind, in the node's order and with the
    node's reasons: "" when the body is one map with atom keys, of terms of the ETF subset, nested at most depth_max
    deep, naming only atoms of `atoms`, with no trailing bytes; else the reason. Written after the walk of
    src/trust/bees_trust_frame.silica (check), which the Silica node uses for the same purpose."""
    s = bytes(body)
    n = len(s)
    if n < 6:
        return "bad_version" if n >= 1 and s[0] != 131 else "truncated"
    if s[0] != 131:
        return "bad_version"
    if s[1] != 116:
        return "bad_tag"
    pairs = struct.unpack(">I", s[2:6])[0]
    if pairs > 16:
        return "too_long"
    pos, seen = 6, set()
    try:
        for _ in range(pairs):
            if pos >= n:
                return "truncated"
            if s[pos] not in (119, 115, 118, 100):
                return "bad_tag"
            end = _skip(s, pos, 1, depth_max, atoms)
            hdr = 2 if s[pos] in (119, 115) else 3
            key = s[pos + hdr:end]
            pos = _skip(s, end, 1, depth_max, atoms)
            name = key.decode("utf-8")
            if name in _ONCE:
                if name in seen:
                    return "duplicate_field"
                seen.add(name)
    except _Walk as why:
        return str(why)
    return "" if pos == n else "trailing_bytes"


RPC_KINDS = ("call", "cast", "result")     # TRUST's frames: their nesting limit is the node's term_depth_max


def _atom_at(s, pos):
    """the name of the atom at pos (any of the four atom tags), or None when no atom is there"""
    if pos >= len(s) or s[pos] not in (119, 115, 118, 100):
        return None
    hdr = 2 if s[pos] in (119, 115) else 3
    if pos + hdr > len(s):
        return None
    size = s[pos + 1] if hdr == 2 else struct.unpack(">H", s[pos + 1:pos + 3])[0]
    raw = s[pos + hdr:pos + hdr + size]
    try:
        return raw.decode("latin-1" if s[pos] in (115, 100) else "utf-8")
    except UnicodeDecodeError:
        return None


def span(body, key, atoms=NODE_ATOMS):
    """The bytes of the value of `key` in a body that passed the walk (bees_trust_frame@span: the first pair with that
    key, found with a walk of depth 1000), or None when it has no such key."""
    s = bytes(body)
    if len(s) < 6:
        return None
    pos = 6
    try:
        for _ in range(struct.unpack(">I", s[2:6])[0]):
            if pos >= len(s):
                return None
            ke = _skip(s, pos, 1, 1000, atoms)
            ve = _skip(s, ke, 1, 1000, atoms)
            if _atom_at(s, pos) == key:
                return s[ke:ve]
            pos = ve
    except _Walk:
        return None
    return None


def _t_atom(body, atoms):
    """the name of the atom of a body's `t`, for a body that passed a walk; "" when it has no `t` or `t` is no atom"""
    sp = span(body, "t", atoms)
    name = _atom_at(sp, 0) if sp else None
    return name or ""


def kind_at(body, depth_max, atoms=NODE_ATOMS):
    """What a node takes a body to be before decoding it, under the nesting limit depth_max for TRUST's frames (call,
    cast, result) and the literal 6 for every frame of tempus/1 (bees_tempus_frame@kind_at; ruling NQ-28 of
    2026-11-30). The walk runs before `t` is known, so: walk with 6; when that passes, the atom of `t`, unless `t` is
    call, cast or result and depth_max is below 6 and the walk with depth_max refuses it; when it fails with too_deep
    and depth_max is above 6, walk again with depth_max (at most the ceiling 128) and take the frame only when that
    passes and `t` is call, cast or result. Otherwise "". The answer is the atom of `t` whatever it names (a well-formed
    frame of no kind answers that atom, which no caller takes as a request; the Silica unit answers 0 for it)."""
    first = structure_reason(body, atoms, DEPTH_TEMPUS)
    if first == "":
        k = _t_atom(body, atoms)
        if k in RPC_KINDS and depth_max < DEPTH_TEMPUS and structure_reason(body, atoms, depth_max):
            return ""
        return k
    if first == "too_deep" and depth_max > DEPTH_TEMPUS and not structure_reason(body, atoms, min(depth_max, DEPTH_CEILING)):
        k = _t_atom(body, atoms)
        return k if k in RPC_KINDS else ""
    return ""


def kind_of(body, atoms=NODE_ATOMS):
    """What a node's connection takes a body to be before decoding it (bees_tempus_frame@kind): kind_at with the
    ceiling 128, so a call, cast or result nested 7 to 128 deep is one; the node then holds a call or cast to its own
    term_depth_max (kind_at) before anything is decoded. "" when the structure is refused (the Silica kind() answers 0)."""
    return kind_at(body, DEPTH_CEILING, atoms)


def why_refused_at(body, depth_max, atoms=NODE_ATOMS):
    """Why kind_at(body, depth_max) answered "", or why a well-formed body is no frame of the kind wanted
    (bees_tempus_frame@why_refused_at): the walk's reason, or "unknown kind". A frame of tempus/1 nested deeper than 6,
    and a call, cast or result nested deeper than depth_max, are too_deep; a frame refused by both walks has the reason
    of the deeper one."""
    first = structure_reason(body, atoms, DEPTH_TEMPUS)
    if first == "":
        if depth_max < DEPTH_TEMPUS and _t_atom(body, atoms) in RPC_KINDS:
            again = structure_reason(body, atoms, depth_max)
            if again:
                return again
        return "unknown kind"
    if first == "too_deep" and depth_max > DEPTH_TEMPUS:
        return structure_reason(body, atoms, min(depth_max, DEPTH_CEILING)) or "too_deep"
    return first


def why_refused(body, atoms=NODE_ATOMS):
    """why_refused_at with the ceiling 128 (bees_tempus_frame@why_refused): what a node's connection says of a frame
    that is not a request ("not a request: WHY")."""
    return why_refused_at(body, DEPTH_CEILING, atoms)


# ---------------------------------------------------------------- TRUST's request, as a node reads it
class Request:
    """A call or a cast as bees_trust_frame@parse_req reads it: kind "call" or "cast", req_id (bytes), m and f (the
    atoms' spellings), a (the arity) and args, the ETF bytes of the argument list (no 131 before them)."""
    __slots__ = ("kind", "req_id", "m", "f", "a", "args")

    def __init__(self, kind, req_id, m, f, a, args):
        self.kind, self.req_id, self.m, self.f, self.a, self.args = kind, req_id, m, f, a, args

    @property
    def mfa(self):
        """m:f/arity, as the audit lines write it"""
        return mfa_text(self.m, self.f, self.a)

    def __repr__(self):
        return "Request(%s %s)" % (self.kind, self.mfa)


def mfa_text(m, f, a):
    """the text of the audit lines: the atoms' spellings and the arity in decimal, "erlang:ok/1" """
    return "%s:%s/%d" % (m, f, a)


def _span_value(sp):
    """one value span decoded in TRUST's subset (bees_trust_frame's dec_atom, dec_int, dec_str); None when it does not"""
    if sp is None:
        return None
    try:
        return etf_decode(b"\x83" + bytes(sp), depth_max=2, profile=TRUST)
    except Refused:
        return None


def _span_int64(sp):
    v = _span_value(sp)
    if isinstance(v, int) and not isinstance(v, bool) and -2 ** 63 <= v < 2 ** 63:
        return v
    return None


def _list_len(sp):
    """the element count of a list span (nil, a list, a byte list), -1 when it is no list (bees_trust_frame@list_len)"""
    if not sp:
        return -1
    if sp[0] == 106:
        return 0
    if sp[0] == 108 and len(sp) >= 5:
        return struct.unpack(">I", sp[1:5])[0]
    if sp[0] == 107 and len(sp) >= 3:
        return struct.unpack(">H", sp[1:3])[0]
    return -1


def parse_request(body, depth_max, atoms=NODE_ATOMS):
    """TRUST's request check with TRUST's words, in bees_trust_frame@parse_req's order: the walk with depth_max (its
    reason), then `t is not call or cast, or ver is not 1`, `req_id missing or not 1 to 16 bytes`, `m or f is not an
    atom`, `a is not an arity`, `args is not a list of a elements`, `opts is not a map`. Returns a Request, or raises
    Refused with those words."""
    why = structure_reason(body, atoms, depth_max)
    if why:
        raise Refused(why)
    body = bytes(body)
    t = _span_value(span(body, "t", atoms))
    if not isinstance(t, Atom) or t not in ("call", "cast") or _span_int64(span(body, "ver", atoms)) != 1:
        raise Refused("t is not call or cast, or ver is not 1")
    rid = _span_value(span(body, "req_id", atoms))
    if not isinstance(rid, bytes) or not 1 <= len(rid) <= 16:
        raise Refused("req_id missing or not 1 to 16 bytes")
    m, f = _span_value(span(body, "m", atoms)), _span_value(span(body, "f", atoms))
    if not isinstance(m, Atom) or not isinstance(f, Atom):
        raise Refused("m or f is not an atom")
    a = _span_int64(span(body, "a", atoms))
    if a is None or not 0 <= a <= 255:
        raise Refused("a is not an arity")
    args = span(body, "args", atoms)
    if _list_len(args) != a:
        raise Refused("args is not a list of a elements")
    opts = span(body, "opts", atoms)
    if opts and opts[0] != 116:
        raise Refused("opts is not a map")
    return Request(str(t), rid, str(m), str(f), a, bytes(args))


def request_args(req, depth_max=DEPTH_CEILING + 1):
    """The argument list of a Request as decoded in TRUST's subset, or Refused with the decoder's word. The node walked
    the frame with its term_depth_max first, so the default here never binds before the walk does."""
    try:
        args = etf_decode(b"\x83" + req.args, depth_max=depth_max, profile=TRUST)
    except Refused:
        raise
    if not isinstance(args, list):
        raise Refused("bad_tag")
    return args
