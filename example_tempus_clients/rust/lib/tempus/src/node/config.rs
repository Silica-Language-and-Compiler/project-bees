//! The configuration of a node: the keys of the `tempus` section of bees.config (design section 11) as one value the
//! application builds, with the bounds and the refusal texts of tools/bees_tempus_conf.py and the boot refusals of
//! bees_tempus_node@boot_why. Nothing has a default and nothing is clamped: a value outside its bounds refuses the
//! start. Every field must be given: the struct has no Default, so leaving one out does not compile.
use super::clock::{ClockBack, ClockFail};
use crate::crypto::KemKey;
use crate::frames::read_token;
use std::sync::Arc;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum PeerType {
    Edge,
    Bridge,
    Sentinel,
}

impl PeerType {
    pub const ALL: [PeerType; 3] = [PeerType::Edge, PeerType::Bridge, PeerType::Sentinel];

    /// The atom of the type on the wire: tempus_edge, tempus_bridge, tempus_sentinel.
    pub fn name(self) -> &'static str {
        match self {
            PeerType::Edge => "tempus_edge",
            PeerType::Bridge => "tempus_bridge",
            PeerType::Sentinel => "tempus_sentinel",
        }
    }

    /// The name of the role in the configuration: edge, bridge, sentinel.
    pub fn role(self) -> &'static str {
        &self.name()[7..]
    }

    pub fn from_name(s: &str) -> Option<PeerType> {
        PeerType::ALL.into_iter().find(|t| t.name() == s)
    }

    pub fn index(self) -> usize {
        match self {
            PeerType::Edge => 0,
            PeerType::Bridge => 1,
            PeerType::Sentinel => 2,
        }
    }
}

/// capacity, shuffle_length and tick_ms of one store.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct StoreConfig {
    pub capacity: i64,
    pub shuffle_length: i64,
    pub tick_ms: i64,
}

/// A sentinel the node joins through: an IPv4 literal, a port and the sentinel's ML-KEM-1024 public key (1568 bytes).
/// A sentinel is an address AND a key: a tempus/2 connection is dialed to a key. The key must also be in the
/// whitelist, or the sentinel is refused at admission (whitelist_reject).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Sentinel {
    pub host: String,
    pub port: i64,
    pub key: Vec<u8>,
}

/// What one module of a permission spec permits: every function of it, or the functions listed with their arities.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ModuleSpec {
    Any,
    Functions(Vec<(String, i64)>),
}

/// A permission spec (the forms of tools/bees_conf.py's parse_spec; design 17.4): what a peer of one type may call on
/// a node that serves calls. `None` permits nothing; `Any` everything the node's table holds; `Modules` the modules
/// listed, each wholly or by function and arity.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Spec {
    None,
    Any,
    Modules(Vec<(String, ModuleSpec)>),
}

impl Spec {
    /// True when the spec permits m:f/a (bees_tempus_spec@permitted, as tools/bees_tempus_gen.py writes it).
    pub fn permits(&self, m: &str, f: &str, a: usize) -> bool {
        match self {
            Spec::None => false,
            Spec::Any => true,
            Spec::Modules(list) => list.iter().any(|(module, what)| module == m && match what {
                ModuleSpec::Any => true,
                ModuleSpec::Functions(fs) => fs.iter().any(|(function, arity)| function == f && *arity == a as i64),
            }),
        }
    }

    pub fn is_none(&self) -> bool {
        *self == Spec::None
    }

    /// What parse_spec refuses in a spec's form: a module named twice, an arity outside 0 to 255.
    fn refusal(&self, key: &str) -> Option<String> {
        if let Spec::Modules(list) = self {
            for (k, (module, what)) in list.iter().enumerate() {
                if list[..k].iter().any(|(m, _)| m == module) {
                    return Some(format!("tempus.{}: module {} named twice", key, module));
                }
                if let ModuleSpec::Functions(fs) = what {
                    if fs.iter().any(|(_, a)| !(0..=255).contains(a)) {
                        return Some(format!("tempus.{}: a function entry is {{Fun, Arity}} with 0 =< Arity =< 255", key));
                    }
                }
            }
        }
        None
    }
}

/// The nesting limit of a call, cast or result frame of a node whose configuration has no term_depth_max: the literal
/// of every tempus/2 frame, so that such a node takes a call frame exactly as it takes every other frame (ruling NQ-28).
/// It is no default of the key: a node that serves calls must state the key.
pub const TERM_DEPTH_TEMPUS: i64 = 6;

/// A configuration, or an identity, that the node refuses to start with. The text is what an operator reads.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ConfigRefused(pub String);

impl std::fmt::Display for ConfigRefused {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for ConfigRefused {}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TempusConfig {
    /// The node's own type, and the `typ` its token must carry. `Bridge` is refused: see refusal().
    pub role: PeerType,
    /// An IPv4 literal, or "localhost". "0.0.0.0" listens on every IPv4 interface.
    pub listen_address: String,
    pub port: i64,
    /// Required unless the node is the first sentinel (role sentinel): 1 to 16.
    pub sentinels: Vec<Sentinel>,
    pub edge: StoreConfig,
    pub bridge: StoreConfig,
    pub sentinel: StoreConfig,
    /// The one current producer key: its kid (1 to 64 bytes) and the ML-DSA-87 public key, 2592 bytes.
    pub producer_kid: Vec<u8>,
    pub producer_key: Vec<u8>,
    /// The `tempus` whitelist: the ML-KEM-1024 public keys (1568 bytes each) of the bridges and sentinels this node
    /// accepts, in the order the audit lines number them. An entry's peer id is the SHA-512 of its key.
    pub whitelist: Vec<Vec<u8>>,
    pub shuffle_timeout_ms: i64,
    pub inflight_max: i64,
    pub clock_skew_ms: i64,
    pub clock_back: ClockBack,
    /// Required when clock_back is Stop; refused under Follow and Hold.
    pub clock_back_limit_s: Option<i64>,
    pub clock_fail: ClockFail,
    pub clock_read_ms: i64,
    pub join_retry_initial_ms: i64,
    pub join_retry_max_ms: i64,
    /// What a peer of each type may call (rulings OQ-26, NQ-26, NQ-27 of 2026-11-30): on a tempus node (role edge) only
    /// edge_spec may be other than Spec::None; on a sentinel all three must be Spec::None. bees.config's keys of these
    /// names are none when absent; here every field is given. A spec is judged only by a node started to serve calls
    /// (TempusNode::build with NodeOptions::serving); a node that serves none refuses every call and cast.
    pub edge_spec: Spec,
    pub bridge_spec: Spec,
    pub sentinel_spec: Spec,
    /// tempus.term_depth_max (ruling NQ-28): the nesting limit of a whole call, cast or result frame, 1 to 128. Required
    /// when a spec is not Spec::None; None otherwise means TERM_DEPTH_TEMPUS (6).
    pub term_depth_max: Option<i64>,
}

fn bound(key: &str, v: i64, lo: i64, hi: i64) -> Option<String> {
    if v < lo {
        return Some(format!("tempus.{}: {} is below {} (bounds {} to {}; never clamped)", key, v, lo, lo, hi));
    }
    if v > hi {
        return Some(format!("tempus.{}: {} is above {} (bounds {} to {}; never clamped)", key, v, hi, lo, hi));
    }
    None
}

impl TempusConfig {
    pub fn store(&self, t: PeerType) -> StoreConfig {
        match t {
            PeerType::Edge => self.edge,
            PeerType::Bridge => self.bridge,
            PeerType::Sentinel => self.sentinel,
        }
    }

    pub fn spec(&self, t: PeerType) -> &Spec {
        match t {
            PeerType::Edge => &self.edge_spec,
            PeerType::Bridge => &self.bridge_spec,
            PeerType::Sentinel => &self.sentinel_spec,
        }
    }

    /// The nesting limit of call, cast and result frames: term_depth_max, or 6 when it is not stated.
    pub fn depth(&self) -> usize {
        self.term_depth_max.unwrap_or(TERM_DEPTH_TEMPUS).max(1) as usize
    }

    /// True when the listen address is a loopback address.
    pub fn listens_on_loopback(&self) -> bool {
        self.listen_address == "localhost" || (is_ipv4(&self.listen_address) && self.listen_address.starts_with("127."))
    }

    /// None when a node may start with this configuration; else why not, as `tempus.KEY: text`, in the order and with
    /// the texts of tools/bees_tempus_conf.py.
    pub fn refusal(&self) -> Option<String> {
        if self.role == PeerType::Bridge {
            return Some("tempus.role: bridge needs mode tempus-trust (a bridge runs TRUST and TEMPUS); this extension has no TRUST side and cannot be a bridge".into());
        }
        if self.listen_address != "localhost" && !is_ipv4(&self.listen_address) {
            return Some(format!("tempus.listen_address: \"{}\" is not an IPv4 literal or localhost (this extension listens on IPv4 only)", self.listen_address));
        }
        for (key, v, lo, hi) in [("port", self.port, 1, 65535), ("shuffle_timeout_ms", self.shuffle_timeout_ms, 100, 60000),
                                 ("inflight_max", self.inflight_max, 1, 64), ("clock_skew_ms", self.clock_skew_ms, 0, 300000),
                                 ("join_retry_initial_ms", self.join_retry_initial_ms, 100, 3600000),
                                 ("join_retry_max_ms", self.join_retry_max_ms, 100, 3600000), ("clock_read_ms", self.clock_read_ms, 100, 60000)] {
            if let Some(why) = bound(key, v, lo, hi) {
                return Some(why);
            }
        }
        if self.join_retry_max_ms < self.join_retry_initial_ms {
            return Some("tempus.join_retry_max_ms: below join_retry_initial_ms".into());
        }
        match (self.clock_back, self.clock_back_limit_s) {
            (ClockBack::Stop, None) => return Some("tempus.clock_back_limit_s: required when clock_back is stop (no default)".into()),
            (ClockBack::Stop, Some(limit)) => {
                if let Some(why) = bound("clock_back_limit_s", limit, 0, 86400) {
                    return Some(why);
                }
            }
            (back, Some(_)) => {
                return Some(format!("tempus.clock_back_limit_s: clock_back is {}, so no step back stops the node: remove clock_back_limit_s (it is for clock_back stop only)", back.name()));
            }
            _ => {}
        }
        for t in PeerType::ALL {
            let (s, path) = (self.store(t), t.role());
            let why = bound(&format!("{}.capacity", path), s.capacity, 1, 256)
                .or_else(|| bound(&format!("{}.shuffle_length", path), s.shuffle_length, 1, 64))
                .or_else(|| bound(&format!("{}.tick_ms", path), s.tick_ms, 100, 3600000));
            if why.is_some() {
                return why;
            }
            if s.shuffle_length > s.capacity {
                return Some(format!("tempus.{}.shuffle_length: {} is above the capacity {}", path, s.shuffle_length, s.capacity));
            }
        }
        if self.producer_kid.is_empty() || self.producer_kid.len() > 64 {
            return Some("tempus.producer_key: the kid is not 1 to 64 bytes".into());
        }
        if self.producer_key.len() != 2592 {
            return Some("tempus.producer_key: the public key is not 2592 bytes".into());
        }
        if self.whitelist.iter().any(|key| key.len() != 1568) {
            return Some("tempus.whitelist: an entry is not an ML-KEM-1024 public key (1568 bytes)".into());
        }
        if self.sentinels.is_empty() {
            if self.role != PeerType::Sentinel {
                return Some("tempus.sentinels: required unless the node is the first sentinel (role sentinel)".into());
            }
        } else if self.sentinels.len() > 16 {
            return Some("tempus.sentinels: expected a list of 1 to 16 {Host, Port, KeyName}".into());
        }
        for s in &self.sentinels {
            if !is_ipv4(&s.host) {
                return Some(format!("tempus.sentinels: \"{}\" is not an IPv4 literal (this extension resolves no host name)", s.host));
            }
            if let Some(why) = bound("sentinels", s.port, 1, 65535) {
                return Some(why);
            }
            if s.key.len() != 1568 {
                return Some(format!("tempus.sentinels: the key of \"{}:{}\" is not an ML-KEM-1024 public key (1568 bytes)", s.host, s.port));
            }
        }
        const SPECS: [(&str, PeerType); 3] = [("edge_spec", PeerType::Edge), ("bridge_spec", PeerType::Bridge), ("sentinel_spec", PeerType::Sentinel)];
        for (key, t) in SPECS {
            if let Some(why) = self.spec(t).refusal(key) {
                return Some(why);
            }
        }
        // rulings NQ-26 and NQ-27 of 2026-11-30: who may be given a spec other than none
        for (key, t) in SPECS {
            if self.spec(t).is_none() {
                continue;
            }
            if self.role == PeerType::Sentinel {
                return Some(format!("tempus.{}: on a sentinel only none: a sentinel serves no call (ruling NQ-27)", key));
            }
            if self.role == PeerType::Edge && t != PeerType::Edge {
                return Some(format!("tempus.{}: on a tempus node (role edge) only none: a bridge or a sentinel calls nothing on a tempus node (ruling NQ-26)", key));
            }
        }
        // ruling NQ-28: the nesting limit of call, cast and result frames; required of a node that serves calls
        match self.term_depth_max {
            Some(depth) => bound("term_depth_max", depth, 1, 128),
            None if SPECS.iter().any(|(_, t)| !self.spec(*t).is_none()) =>
                Some("tempus.term_depth_max: required when the node serves calls (edge_spec, bridge_spec or sentinel_spec is not none; no default)".into()),
            None => None,
        }
    }
}

/// The node's TEMPUS identity, passed by the application: its ML-KEM-1024 key (made once with KemKey::generate, kept
/// as a PKCS#8 PEM file with KemKey::to_pkcs8_pem and read back with KemKey::from_pkcs8_pem), the producer's token
/// for that key, and the address other nodes dial ("a.b.c.d:port"). The key is shared with the node, never copied out.
#[derive(Clone)]
pub struct NodeIdentity {
    pub key: Arc<KemKey>,
    pub token: Vec<u8>,
    pub address: String,
}

pub(crate) fn is_ipv4(s: &str) -> bool {
    let parts: Vec<&str> = s.split('.').collect();
    parts.len() == 4 && parts.iter().all(|p| !p.is_empty() && p.len() <= 3 && p.bytes().all(|c| c.is_ascii_digit()) && p.parse::<u32>().map(|n| n <= 255).unwrap_or(false))
}

/// An address this node dials: a dotted quad, a colon, a port of 1 to 65535 in decimal. A name is not resolved.
pub(crate) fn dialable(addr: &[u8]) -> bool {
    let text = match std::str::from_utf8(addr) {
        Ok(t) => t,
        Err(_) => return false,
    };
    let (host, port) = match text.split_once(':') {
        Some(x) => x,
        None => return false,
    };
    let quads: Vec<&str> = host.split('.').collect();
    if quads.len() != 4 || !quads.iter().all(|q| !q.is_empty() && q.len() <= 3 && q.bytes().all(|c| c.is_ascii_digit())) {
        return false;
    }
    if port.is_empty() || port.len() > 5 || !port.bytes().all(|c| c.is_ascii_digit()) {
        return false;
    }
    port.parse::<u32>().map(|p| (1..=65535).contains(&p)).unwrap_or(false)
}

/// What refuses a node's start from its identity (bees_tempus_node@boot_why, with its texts): None when it may start.
pub fn identity_refusal(role: PeerType, public_key: &[u8], token: &[u8]) -> Option<String> {
    let fields = match read_token(token) {
        Ok(t) => t.fields,
        Err(why) => return Some(format!("the node's token does not read: {}", why)),
    };
    if fields.typ != role.name() {
        return Some("the node's token is for another peer type than the node's".into());
    }
    if fields.sub != public_key {
        return Some("the node's token names another key".into());
    }
    None
}
