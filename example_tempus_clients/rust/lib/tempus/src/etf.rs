//! The Erlang external term format, in three profiles.
//!
//!   Tempus  the subset tempus/2 uses: maps with atom keys, atoms, binaries, integers that fit 64 signed bits, lists.
//!           Every tempus/2 frame and the token are read and written in this profile. Its bytes and its refusals are
//!           those of the other example clients (the Python example is the reference on the wire).
//!   Term    every term BEES's Silica codec carries (src/inter_nodal/bees_term_wire.silica, the dynamic term codec,
//!           and the typed codec of tools/bees_wire_gen.py, which writes a subset of the same forms): integers of any
//!           size, floats, atoms, binaries, bit strings, tuples, proper and improper lists, byte lists, maps with keys
//!           of any type, and pids, references, ports and funs carried as their own bytes, never interpreted.
//!   Trust   TRUST's subset of the Term profile (src/trust/bees_trust_frame.silica, `check` and `skip_tag`): integers of
//!           up to 255 bytes of magnitude (97, 98, 110), floats (70), atoms (119, 115, 118, 100), binaries (109), byte
//!           lists (107), nil (106), proper lists (108 whose tail is 106), tuples (104, 105) and maps with keys of any
//!           type (116). TRUST's call, cast and result frames are read and written in this profile. A bridge refuses
//!           everything else, and so does this profile: no integer of more than 255 bytes (111), no bit string (77), no
//!           improper list (bad_tag), no pid, reference, port or fun, no old float (99), no compressed term (80): every
//!           tag outside the subset is refused as unsupported, as bees_trust_frame refuses it; writing one is a
//!           Fault. Its other checks and limits are the Term profile's, except nesting: it goes as deep as a frame
//!           nested 128 deep (TRUST_NESTING_MAX, the ceiling of a call, cast or result frame, ruling NQ-28).
//!
//! The Term profile reads what bees_term_wire reads and writes what it writes, byte for byte as term_to_binary/1 of
//! OTP 26+ writes it:
//!
//!   integer   97, 98, 110 (and 111 beyond 255 bytes); read: 97, 98, 110, 111     float  70 (NEW_FLOAT_EXT); 99 refused
//!   atom      119, or 118 above 255 bytes; read: 119, 118, 115, 100             binary 109
//!   bit str   77; 8 bits used in the last byte is a binary, unused bits cleared  tuple  104, or 105 above 255 elements
//!   list      108 ... tail; 107 when every element is an integer 0..255, the tail is nil and there are at most 65535
//!             elements; 106 for nil; read: 107 of length 0 is nil
//!   map       116, atom-keyed maps in name order, other maps in the order given
//!   pid 88 103, reference 90 114 101, port 120 89 102, fun 112 113: carried; only the extent is checked
//!   compressed (80), the old float (99), the distribution header (68) and the other tags are refused: unsupported
//!
//! Its limits are those of bees_term_wire: nesting 64, 65536 elements in one term, 1024 pairs in one map, 255
//! characters in an atom. (The Trust profile keeps them all but the nesting.)
//!
//! Written from development-plan/tempus-design.md section 5, example_tempus_clients/writing-a-tempus-client.md and the
//! header of bees_term_wire.silica.
use crate::{Fault, Refused};
use std::collections::{BTreeMap, BTreeSet};

/// The greatest body of a frame, in bytes.
pub const FRAME_MAX: usize = 1048576;
/// The Term profile's limits, those of bees_term_wire: nesting, elements of one term, pairs of one map, atom length.
pub const TERM_NESTING_MAX: usize = 64;
/// The Trust profile's nesting limit, for reading and writing: 128, the ceiling of a call, cast or result frame
/// (term_depth_max's ceiling, ruling NQ-28), counted as term_depth_max counts it: the frame's map at level 0, its
/// values at level 1. This codec counts the outermost term as level 1, so the Trust profile goes to level
/// `TRUST_NESTING_MAX + 1`: every frame a node with term_depth_max 128 accepts. Its other limits are the Term profile's.
pub const TRUST_NESTING_MAX: usize = 128;
pub const TERM_TOKENS_MAX: usize = 65536;
pub const TERM_PAIRS_MAX: usize = 1024;
pub const ATOM_CHARS_MAX: usize = 255;

/// Which part of the term format a reader accepts and a writer may write.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Profile {
    /// tempus/2's subset.
    Tempus,
    /// Every term the Silica codec carries.
    Term,
    /// TRUST's subset of the Term profile, what a Silica bridge accepts in a TRUST frame.
    Trust,
}

/// One term. A term has one form, so two equal values are equal Terms:
/// - an integer that fits 64 signed bits is `Int`; only one beyond them is `BigInt` (make one with `Term::integer`);
/// - a list of integers 0..255 is a `List` of `Int`s, however it came on the wire;
/// - a map whose keys are all atoms is `Map`; any other map is `Pairs`;
/// - a bit string with all 8 bits of its last byte used is a `Binary`.
///
/// A `Map`'s keys are atoms, held by name; a BTreeMap keeps them in the byte order of their names, which is the order
/// they are written in, so every frame has exactly one byte form. A Term holds a float, so it is PartialEq only.
#[derive(Debug, Clone, PartialEq)]
pub enum Term {
    Atom(String),
    Int(i64),
    /// An integer beyond 64 signed bits: its magnitude in bytes, least significant first, no zero byte at the top.
    BigInt { negative: bool, magnitude: Vec<u8> },
    /// A finite float (Erlang has no NaN and no infinity).
    Float(f64),
    Binary(Vec<u8>),
    /// A bit string: `bits` (1..7) of the last byte are used; its unused low bits are zero.
    BitString { bytes: Vec<u8>, bits: u8 },
    Tuple(Vec<Term>),
    /// A proper list.
    List(Vec<Term>),
    /// A list with one or more elements whose tail is not a list.
    ImproperList { items: Vec<Term>, tail: Box<Term> },
    /// A map whose keys are all atoms, held by name.
    Map(BTreeMap<String, Term>),
    /// A map with a key that is not an atom, in the order given (the wire order, when read).
    Pairs(Vec<(Term, Term)>),
    /// A pid, a reference, a port or a fun: the term's own bytes, its tag included, not interpreted.
    Opaque(Vec<u8>),
}

impl Term {
    pub fn atom(name: &str) -> Term {
        Term::Atom(name.to_string())
    }

    pub fn binary(bytes: &[u8]) -> Term {
        Term::Binary(bytes.to_vec())
    }

    pub fn map(fields: Vec<(&str, Term)>) -> Term {
        Term::Map(fields.into_iter().map(|(k, v)| (k.to_string(), v)).collect())
    }

    /// The integer of this sign and magnitude (least significant byte first), in its one form: `Int` when it fits
    /// 64 signed bits, `BigInt` otherwise.
    pub fn integer(negative: bool, magnitude: &[u8]) -> Term {
        let mut len = magnitude.len();
        while len > 0 && magnitude[len - 1] == 0 {
            len -= 1;
        }
        let mag = &magnitude[..len];
        if mag.len() <= 8 {
            let mut m: u64 = 0;
            for (i, b) in mag.iter().enumerate() {
                m |= (*b as u64) << (8 * i);
            }
            if !negative && m <= i64::MAX as u64 {
                return Term::Int(m as i64);
            }
            if negative && m <= (i64::MAX as u64) + 1 {
                return Term::Int((m as i64).wrapping_neg());
            }
        }
        Term::BigInt { negative, magnitude: mag.to_vec() }
    }
}

pub(crate) fn be32(n: usize) -> [u8; 4] {
    (n as u32).to_be_bytes()
}

fn be16(n: usize) -> [u8; 2] {
    (n as u16).to_be_bytes()
}

fn is_byte(t: &Term) -> bool {
    matches!(t, Term::Int(n) if (0..=255).contains(n))
}

/// The bytes with the unused low bits of the last byte cleared (`bits` of it are used, 1..7).
fn masked(b: &[u8], bits: u8) -> Vec<u8> {
    let mut out = b.to_vec();
    if let Some(last) = out.last_mut() {
        *last &= ((0xFFu32 << (8 - bits as u32)) & 0xFF) as u8;
    }
    out
}

// ---------------------------------------------------------------- writing
struct Writer {
    profile: Profile,
    out: Vec<u8>,
}

impl Writer {
    /// In the Trust profile, a term outside TRUST's subset is a fault.
    fn need_full(&self, what: &str) -> Result<(), Fault> {
        if self.profile == Profile::Trust {
            return Err(Fault(format!("{} is outside TRUST's subset", what)));
        }
        Ok(())
    }

    fn need_term(&self, what: &str) -> Result<(), Fault> {
        if self.profile == Profile::Tempus {
            return Err(Fault(format!("{} has no tempus/2 form", what)));
        }
        Ok(())
    }

    fn atom(&mut self, name: &str) -> Result<(), Fault> {
        let raw = name.as_bytes();
        match self.profile {
            Profile::Tempus => {
                if raw.len() > 255 {
                    return Err(Fault::new("atom too long for tempus/2"));
                }
            }
            Profile::Term | Profile::Trust => {
                if name.chars().count() > ATOM_CHARS_MAX {
                    return Err(Fault::new("an atom of more than 255 characters"));
                }
            }
        }
        if raw.len() <= 255 {
            self.out.push(0x77);
            self.out.push(raw.len() as u8);
        } else {
            self.out.push(0x76);
            self.out.extend_from_slice(&be16(raw.len()));
        }
        self.out.extend_from_slice(raw);
        Ok(())
    }

    fn int(&mut self, n: i64) {
        if (0..=255).contains(&n) {
            self.out.extend_from_slice(&[0x61, n as u8]);
        } else if (-2147483648..=2147483647).contains(&n) {
            self.out.push(0x62);
            self.out.extend_from_slice(&(n as i32).to_be_bytes());
        } else {
            let mut mag = n.unsigned_abs();
            let mut digits = Vec::new();
            while mag > 0 {
                digits.push((mag & 0xFF) as u8);
                mag >>= 8;
            }
            self.out.extend_from_slice(&[0x6e, digits.len() as u8, if n < 0 { 1 } else { 0 }]);
            self.out.extend_from_slice(&digits);
        }
    }

    fn term(&mut self, t: &Term, depth: usize) -> Result<(), Fault> {
        match self.profile {
            Profile::Tempus => {}
            Profile::Term if depth > TERM_NESTING_MAX => return Err(Fault::new("nested deeper than 64")),
            Profile::Trust if depth > TRUST_NESTING_MAX + 1 => return Err(Fault::new("nested deeper than a frame's 128")),
            _ => {}
        }
        match t {
            Term::Atom(name) => self.atom(name)?,
            Term::Int(n) => self.int(*n),
            Term::BigInt { negative, magnitude } => {
                self.need_term("an integer beyond 64 bits")?;
                match magnitude.last() {
                    Some(top) if *top != 0 => {}
                    _ => return Err(Fault::new("a big integer with a zero top byte")),
                }
                if let Term::Int(n) = Term::integer(*negative, magnitude) {
                    self.int(n);
                } else if magnitude.len() <= 255 {
                    self.out.extend_from_slice(&[0x6e, magnitude.len() as u8, if *negative { 1 } else { 0 }]);
                    self.out.extend_from_slice(magnitude);
                } else {
                    self.need_full("an integer of more than 255 bytes")?;
                    self.out.push(0x6f);
                    self.out.extend_from_slice(&be32(magnitude.len()));
                    self.out.push(if *negative { 1 } else { 0 });
                    self.out.extend_from_slice(magnitude);
                }
            }
            Term::Float(f) => {
                self.need_term("a float")?;
                if !f.is_finite() {
                    return Err(Fault::new("a float that is not finite"));
                }
                self.out.push(0x46);
                self.out.extend_from_slice(&f.to_bits().to_be_bytes());
            }
            Term::Binary(b) => {
                self.out.push(0x6d);
                self.out.extend_from_slice(&be32(b.len()));
                self.out.extend_from_slice(b);
            }
            Term::BitString { bytes, bits } => {
                self.need_term("a bit string")?;
                if bytes.is_empty() || *bits < 1 || *bits > 8 {
                    return Err(Fault::new("a bit string uses 1 to 8 bits of 1 or more bytes"));
                }
                if *bits == 8 {
                    self.out.push(0x6d);
                    self.out.extend_from_slice(&be32(bytes.len()));
                    self.out.extend_from_slice(bytes);
                } else {
                    self.need_full("a bit string")?;
                    self.out.push(0x4d);
                    self.out.extend_from_slice(&be32(bytes.len()));
                    self.out.push(*bits);
                    self.out.extend_from_slice(&masked(bytes, *bits));
                }
            }
            Term::Tuple(items) => {
                self.need_term("a tuple")?;
                if items.len() <= 255 {
                    self.out.extend_from_slice(&[0x68, items.len() as u8]);
                } else {
                    self.out.push(0x69);
                    self.out.extend_from_slice(&be32(items.len()));
                }
                for x in items {
                    self.term(x, depth + 1)?;
                }
            }
            Term::List(items) => {
                if items.is_empty() {
                    self.out.push(0x6a);
                } else if self.profile != Profile::Tempus && items.len() <= 65535 && items.iter().all(is_byte) {
                    self.out.push(0x6b);
                    self.out.extend_from_slice(&be16(items.len()));
                    for x in items {
                        if let Term::Int(n) = x {
                            self.out.push(*n as u8);
                        }
                    }
                } else {
                    self.out.push(0x6c);
                    self.out.extend_from_slice(&be32(items.len()));
                    for x in items {
                        self.term(x, depth + 1)?;
                    }
                    self.out.push(0x6a);
                }
            }
            Term::ImproperList { items, tail } => {
                self.need_term("an improper list")?;
                self.need_full("an improper list")?;
                if items.is_empty() {
                    return Err(Fault::new("an improper list has one or more elements"));
                }
                if let Term::List(_) | Term::ImproperList { .. } = **tail {
                    return Err(Fault::new("the tail of an improper list is a list: write the one list"));
                }
                self.out.push(0x6c);
                self.out.extend_from_slice(&be32(items.len()));
                for x in items {
                    self.term(x, depth + 1)?;
                }
                self.term(tail, depth + 1)?;
            }
            Term::Map(m) => {
                if self.profile != Profile::Tempus && m.len() > TERM_PAIRS_MAX {
                    return Err(Fault::new("a map of more than 1024 pairs"));
                }
                self.out.push(0x74);
                self.out.extend_from_slice(&be32(m.len()));
                for (key, value) in m {
                    self.atom(key)?;
                    self.term(value, depth + 1)?;
                }
            }
            Term::Pairs(ps) => {
                self.need_term("a map with a key that is not an atom")?;
                if ps.len() > TERM_PAIRS_MAX {
                    return Err(Fault::new("a map of more than 1024 pairs"));
                }
                let mut seen = BTreeSet::new();
                for (key, _) in ps {
                    if !seen.insert(canonical(key)?) {
                        return Err(Fault::new("a map with a key twice"));
                    }
                }
                self.out.push(0x74);
                self.out.extend_from_slice(&be32(ps.len()));
                for (key, value) in ps {
                    self.term(key, depth + 1)?;
                    self.term(value, depth + 1)?;
                }
            }
            Term::Opaque(b) => {
                self.need_term("a pid, reference, port or fun")?;
                self.need_full("a pid, reference, port or fun")?;
                // the bytes must be exactly one carried term
                let mut r = Reader::new(b, 0, TERM_NESTING_MAX, Profile::Term);
                match r.term(1) {
                    Ok(Term::Opaque(_)) if r.pos == b.len() => {}
                    _ => return Err(Fault::new("the bytes are not one pid, reference, port or fun")),
                }
                self.out.extend_from_slice(b);
            }
        }
        Ok(())
    }
}

/// The bytes a map key is compared by: what the Term writer writes for it, with the pairs of every map inside it in
/// the order of their own canonical bytes (so two keys that are maps with the same pairs in another order are equal).
fn canonical(t: &Term) -> Result<Vec<u8>, Fault> {
    match t {
        Term::Pairs(ps) => {
            let mut parts: Vec<Vec<u8>> = Vec::with_capacity(ps.len());
            for (key, value) in ps {
                let mut part = canonical(key)?;
                part.extend(canonical(value)?);
                parts.push(part);
            }
            parts.sort();
            let mut out = vec![0x74];
            out.extend_from_slice(&be32(ps.len()));
            for part in parts {
                out.extend(part);
            }
            Ok(out)
        }
        Term::Map(m) => {
            let mut w = Writer { profile: Profile::Term, out: vec![0x74] };
            w.out.extend_from_slice(&be32(m.len()));
            for (key, value) in m {
                w.atom(key)?;
                let part = canonical(value)?;
                w.out.extend(part);
            }
            Ok(w.out)
        }
        Term::Tuple(items) => {
            let mut out = if items.len() <= 255 {
                vec![0x68, items.len() as u8]
            } else {
                let mut head = vec![0x69];
                head.extend_from_slice(&be32(items.len()));
                head
            };
            for x in items {
                out.extend(canonical(x)?);
            }
            Ok(out)
        }
        Term::List(items) if !(items.is_empty() || (items.len() <= 65535 && items.iter().all(is_byte))) => {
            let mut out = vec![0x6c];
            out.extend_from_slice(&be32(items.len()));
            for x in items {
                out.extend(canonical(x)?);
            }
            out.push(0x6a);
            Ok(out)
        }
        Term::ImproperList { items, tail } => {
            let mut out = vec![0x6c];
            out.extend_from_slice(&be32(items.len()));
            for x in items {
                out.extend(canonical(x)?);
            }
            out.extend(canonical(tail)?);
            Ok(out)
        }
        _ => {
            let mut w = Writer { profile: Profile::Term, out: Vec::new() };
            w.term(t, 1)?;
            Ok(w.out)
        }
    }
}

/// The bytes of a term in tempus/2's subset, beginning with the version byte 131. Anything outside the subset is a
/// Fault. The same as `etf_encode_as(term, Profile::Tempus)`.
pub fn etf_encode(term: &Term) -> Result<Vec<u8>, Fault> {
    etf_encode_as(term, Profile::Tempus)
}

/// The bytes of a term in the profile given, beginning with the version byte 131. `Profile::Tempus` writes tempus/2's
/// subset and refuses anything else; `Profile::Term` writes every term the Silica codec carries; `Profile::Trust`
/// writes TRUST's subset and refuses an integer of more than 255 bytes, a bit string, an improper list and a pid,
/// reference, port or fun.
pub fn etf_encode_as(term: &Term, profile: Profile) -> Result<Vec<u8>, Fault> {
    let mut w = Writer { profile, out: vec![0x83] };
    w.term(term, 1)?;
    Ok(w.out)
}

// ---------------------------------------------------------------- reading
struct Reader<'a> {
    data: &'a [u8],
    pos: usize,
    depth_max: usize,
    profile: Profile,
    /// Elements read so far (the Term and Trust profiles' bound on one term).
    tokens: usize,
}

fn refused<T>(text: &str) -> Result<T, Refused> {
    Err(Refused::new(text))
}

/// The tags of TRUST's subset (bees_trust_frame's skip_tag); the Trust profile refuses every other as unsupported.
const TRUST_TAGS: [u8; 15] = [97, 98, 110, 70, 119, 115, 118, 100, 109, 107, 106, 108, 104, 105, 116];

/// In the Tempus profile, the reason a tag outside it is refused with (that of the other example clients).
fn outside<T>(tag: u8) -> Result<T, Refused> {
    refused(if [0x68, 0x69, 0x6b, 0x46].contains(&tag) { "bad_tag" } else { "unsupported" })
}

impl<'a> Reader<'a> {
    fn new(data: &'a [u8], pos: usize, depth_max: usize, profile: Profile) -> Reader<'a> {
        Reader { data, pos, depth_max, profile, tokens: 0 }
    }

    fn take(&mut self, n: usize) -> Result<&'a [u8], Refused> {
        if n > self.data.len() - self.pos {
            return refused("truncated");
        }
        let s = &self.data[self.pos..self.pos + n];
        self.pos += n;
        Ok(s)
    }

    fn byte(&mut self) -> Result<u8, Refused> {
        Ok(self.take(1)?[0])
    }

    fn u16(&mut self) -> Result<usize, Refused> {
        let b = self.take(2)?;
        Ok(u16::from_be_bytes([b[0], b[1]]) as usize)
    }

    fn u32(&mut self) -> Result<usize, Refused> {
        let b = self.take(4)?;
        Ok(u32::from_be_bytes([b[0], b[1], b[2], b[3]]) as usize)
    }

    /// A count of things each at least `each` bytes long. In the Term profile it is checked against the bytes that
    /// remain and counted against the elements of one term; in the Tempus profile against the whole body, as before.
    fn count(&mut self, n: usize, each: usize) -> Result<usize, Refused> {
        match self.profile {
            Profile::Tempus => {
                if n > self.data.len() {
                    return refused("truncated");
                }
            }
            Profile::Term | Profile::Trust => {
                if n > (self.data.len() - self.pos) / each {
                    return refused("truncated");
                }
                self.tokens += n;
                if self.tokens > TERM_TOKENS_MAX {
                    return refused("too_long");
                }
            }
        }
        Ok(n)
    }

    /// An atom's name: UTF-8 (118, 119), or Latin-1 (100, 115, Term profile only).
    fn atom(&mut self, n: usize, latin1: bool) -> Result<Term, Refused> {
        let raw = self.take(n)?;
        let name = if latin1 {
            raw.iter().map(|&b| b as char).collect::<String>()
        } else {
            match std::str::from_utf8(raw) {
                Ok(name) => name.to_string(),
                Err(_) => return refused(if self.profile == Profile::Tempus { "bad_atom" } else { "bad_utf8" }),
            }
        };
        if self.profile != Profile::Tempus && name.chars().count() > ATOM_CHARS_MAX {
            return refused("too_long");
        }
        Ok(Term::Atom(name))
    }

    /// An atom in any of its four forms, as the node of a pid, a reference or a port, or a fun's module and function.
    fn any_atom(&mut self) -> Result<(), Refused> {
        match self.byte()? {
            0x77 => {
                let n = self.byte()? as usize;
                self.atom(n, false)?;
            }
            0x76 => {
                let n = self.u16()?;
                self.atom(n, false)?;
            }
            0x73 => {
                let n = self.byte()? as usize;
                self.atom(n, true)?;
            }
            0x64 => {
                let n = self.u16()?;
                self.atom(n, true)?;
            }
            _ => return refused("bad_tag"),
        }
        Ok(())
    }

    fn term(&mut self, depth: usize) -> Result<Term, Refused> {
        if depth > self.depth_max {
            return refused("too_deep");
        }
        let tempus = self.profile == Profile::Tempus;
        let trust = self.profile == Profile::Trust;
        let start = self.pos;
        let tag = self.byte()?;
        if trust && !TRUST_TAGS.contains(&tag) {
            return refused("unsupported");
        }
        match tag {
            0x77 => {
                let n = self.byte()? as usize;
                self.atom(n, false)
            }
            0x76 => {
                let n = self.u16()?;
                self.atom(n, false)
            }
            0x73 | 0x64 => {
                if tempus {
                    return outside(tag);
                }
                let n = if tag == 0x73 { self.byte()? as usize } else { self.u16()? };
                self.atom(n, true)
            }
            0x61 => Ok(Term::Int(self.byte()? as i64)),
            0x62 => {
                let b = self.take(4)?;
                Ok(Term::Int(i32::from_be_bytes([b[0], b[1], b[2], b[3]]) as i64))
            }
            0x6e if tempus => {
                let n = self.byte()? as usize;
                let sign = self.byte()?;
                if n > 8 {
                    return refused("unsupported");
                }
                let mut mag: u64 = 0;
                for (i, b) in self.take(n)?.iter().enumerate() {
                    mag |= (*b as u64) << (8 * i);
                }
                // tempus/2 keeps integers in 64 signed bits; every number of it is far inside them
                if sign != 0 {
                    if mag > (i64::MAX as u64) + 1 {
                        return refused("unsupported");
                    }
                    return Ok(Term::Int((mag as i64).wrapping_neg()));
                }
                if mag > i64::MAX as u64 {
                    return refused("unsupported");
                }
                Ok(Term::Int(mag as i64))
            }
            0x6e | 0x6f => {
                if tempus {
                    return outside(tag);
                }
                let n = if tag == 0x6e { self.byte()? as usize } else { self.u32()? };
                let sign = self.byte()?;
                let mag = self.take(n)?;
                if sign > 1 {
                    return refused("bad_tag");
                }
                Ok(Term::integer(sign == 1, mag))
            }
            0x46 => {
                if tempus {
                    return outside(tag);
                }
                let b = self.take(8)?;
                let f = f64::from_bits(u64::from_be_bytes([b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7]]));
                if !f.is_finite() {
                    return refused("bad_tag");
                }
                Ok(Term::Float(f))
            }
            0x6d => {
                let n = self.u32()?;
                Ok(Term::Binary(self.take(n)?.to_vec()))
            }
            0x4d => {
                if tempus {
                    return outside(tag);
                }
                let n = self.u32()?;
                let bits = self.byte()?;
                let b = self.take(n)?;
                if bits < 1 || bits > 8 || n < 1 {
                    return refused("out_of_range");
                }
                Ok(if bits == 8 { Term::Binary(b.to_vec()) } else { Term::BitString { bytes: masked(b, bits), bits } })
            }
            0x68 | 0x69 => {
                if tempus {
                    return outside(tag);
                }
                let raw = if tag == 0x68 { self.byte()? as usize } else { self.u32()? };
                let n = self.count(raw, 1)?;
                let mut items = Vec::with_capacity(n.min(64));
                for _ in 0..n {
                    items.push(self.term(depth + 1)?);
                }
                Ok(Term::Tuple(items))
            }
            0x6a => Ok(Term::List(Vec::new())),
            0x6b => {
                if tempus {
                    return outside(tag);
                }
                let n = self.u16()?;
                self.count(n, 1)?;
                Ok(Term::List(self.take(n)?.iter().map(|b| Term::Int(*b as i64)).collect()))
            }
            0x6c => {
                let raw = self.u32()?;
                let n = self.count(raw, 1)?;
                let mut items = Vec::with_capacity(n.min(64));
                for _ in 0..n {
                    items.push(self.term(depth + 1)?);
                }
                // tempus/2 and TRUST take a proper list only: its tail is nil
                if tempus || trust {
                    if self.byte()? != 0x6a {
                        return refused("bad_tag");
                    }
                    return Ok(Term::List(items));
                }
                // a tail that is a list makes one list: what is written after the elements is its own term
                Ok(match self.term(depth + 1)? {
                    Term::List(rest) => {
                        items.extend(rest);
                        Term::List(items)
                    }
                    Term::ImproperList { items: rest, tail } => {
                        items.extend(rest);
                        Term::ImproperList { items, tail }
                    }
                    tail => {
                        if items.is_empty() {
                            tail
                        } else {
                            Term::ImproperList { items, tail: Box::new(tail) }
                        }
                    }
                })
            }
            0x74 if tempus => {
                let raw = self.u32()?;
                let n = self.count(raw, 2)?;
                let mut m = BTreeMap::new();
                for _ in 0..n {
                    let key = match self.term(depth + 1)? {
                        Term::Atom(key) => key,
                        _ => return refused("bad_tag"),
                    };
                    if m.contains_key(&key) {
                        return refused("duplicate_field");
                    }
                    let value = self.term(depth + 1)?;
                    m.insert(key, value);
                }
                Ok(Term::Map(m))
            }
            0x74 => {
                let raw = self.u32()?;
                let n = self.count(raw, 2)?;
                if n > TERM_PAIRS_MAX {
                    return refused("too_long");
                }
                let mut ps: Vec<(Term, Term)> = Vec::with_capacity(n);
                for _ in 0..n {
                    let key = self.term(depth + 1)?;
                    let value = self.term(depth + 1)?;
                    ps.push((key, value));
                }
                if ps.iter().all(|(key, _)| matches!(key, Term::Atom(_))) {
                    let mut m = BTreeMap::new();
                    for (key, value) in ps {
                        if let Term::Atom(name) = key {
                            if m.contains_key(&name) {
                                return refused("duplicate_field");
                            }
                            m.insert(name, value);
                        }
                    }
                    return Ok(Term::Map(m));
                }
                let mut seen = BTreeSet::new();
                for (key, _) in &ps {
                    if !seen.insert(canonical(key).map_err(|f| Refused(f.0))?) {
                        return refused("duplicate_field");
                    }
                }
                Ok(Term::Pairs(ps))
            }
            0x58 | 0x67 | 0x5a | 0x72 | 0x65 | 0x78 | 0x59 | 0x66 | 0x70 | 0x71 => {
                if tempus {
                    return outside(tag);
                }
                self.carried(tag)?;
                Ok(Term::Opaque(self.data[start..self.pos].to_vec()))
            }
            _ => {
                if tempus {
                    return outside(tag);
                }
                refused(if [0x50, 0x63, 0x44, 0x45, 0x52, 0x75, 0x79].contains(&tag) { "unsupported" } else { "bad_tag" })
            }
        }
    }

    /// The extent of a pid, a reference, a port or a fun after its tag (bees_etf_scan's spans).
    fn carried(&mut self, tag: u8) -> Result<(), Refused> {
        match tag {
            // NEW_PID_EXT
            0x58 => {
                self.any_atom()?;
                self.take(12)?;
            }
            // PID_EXT
            0x67 => {
                self.any_atom()?;
                self.take(9)?;
            }
            // NEWER_REFERENCE_EXT, NEW_REFERENCE_EXT
            0x5a | 0x72 => {
                let n = self.u16()?;
                self.any_atom()?;
                self.take((if tag == 0x5a { 4 } else { 1 }) + 4 * n)?;
            }
            // REFERENCE_EXT
            0x65 => {
                self.any_atom()?;
                self.take(5)?;
            }
            // V4_PORT_EXT
            0x78 => {
                self.any_atom()?;
                self.take(12)?;
            }
            // NEW_PORT_EXT
            0x59 => {
                self.any_atom()?;
                self.take(8)?;
            }
            // PORT_EXT
            0x66 => {
                self.any_atom()?;
                self.take(5)?;
            }
            // NEW_FUN_EXT: the size counts itself
            0x70 => {
                let size = self.u32()?;
                if size < 4 {
                    return refused("truncated");
                }
                self.take(size - 4)?;
            }
            // EXPORT_EXT: module, function, arity
            0x71 => {
                self.any_atom()?;
                self.any_atom()?;
                if self.byte()? != 0x61 {
                    return refused("bad_tag");
                }
                self.byte()?;
            }
            _ => return refused("bad_tag"),
        }
        Ok(())
    }
}

/// One term from bytes that begin with the version byte 131 and hold nothing after the term, read in the profile
/// given. `depth_max` is the deepest nesting accepted, and `size_max` the most bytes.
pub fn etf_decode_within_as(data: &[u8], depth_max: usize, size_max: usize, profile: Profile) -> Result<Term, Refused> {
    if data.len() > size_max {
        return refused("too_large");
    }
    if data.is_empty() {
        return refused("truncated");
    }
    if data[0] != 0x83 {
        return refused("bad_version");
    }
    let mut r = Reader::new(data, 1, depth_max, profile);
    let term = r.term(1)?;
    if r.pos != data.len() {
        return refused("trailing_bytes");
    }
    Ok(term)
}

/// One term in tempus/2's subset. `depth_max` is the deepest nesting accepted, and `size_max` the most bytes.
pub fn etf_decode_within(data: &[u8], depth_max: usize, size_max: usize) -> Result<Term, Refused> {
    etf_decode_within_as(data, depth_max, size_max, Profile::Tempus)
}

/// One term of a frame body in tempus/2's subset: nested at most 6 deep (the node's structure check), at most the
/// frame ceiling long.
pub fn etf_decode(data: &[u8]) -> Result<Term, Refused> {
    etf_decode_within(data, 6, FRAME_MAX)
}

/// One term of a frame body in the profile given, at most the frame ceiling long: nested at most 6 deep in the
/// Tempus profile, at most 64 in the Term profile, and in the Trust profile as deep as a frame nested 128 deep
/// (`TRUST_NESTING_MAX + 1` levels).
pub fn etf_decode_as(data: &[u8], profile: Profile) -> Result<Term, Refused> {
    let depth_max = match profile {
        Profile::Tempus => 6,
        Profile::Term => TERM_NESTING_MAX,
        Profile::Trust => TRUST_NESTING_MAX + 1,
    };
    etf_decode_within_as(data, depth_max, FRAME_MAX, profile)
}
