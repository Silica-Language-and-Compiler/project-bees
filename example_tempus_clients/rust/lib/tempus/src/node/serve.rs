//! A tempus node that serves call and cast (T9; development-plan/tempus-design.md sections 7, 17.5 and 17.8; the
//! owner's rulings OQ-26 and NQ-24 to NQ-29 of 2026-11-30). What the application passes, and the per-peer table with
//! the checks, the score rule and the audit events of the one table actor of src/tempus/bees_tempus_bridge.silica
//! (tbr), which the Silica node runs on a tempus node too (src/tempus/bees_tempus_serve.part). The events keep their
//! `bridge_` names on a tempus node (ruling NQ-29): they are the events of that table, whichever node runs it.
//!
//! The order of the checks of an admitted call or cast, each refusal closing with no reply and one audit line (and,
//! where marked, the peer's score raised by one): the peer's score above the score limit (`bridge_refused`); the
//! node's requests in flight at their bound (`bridge_busy`); the peer's in flight at their bound (`bridge_inflight`,
//! +1); the peer's rate in its interval (`bridge_rate`, +1); TRUST's request check (`protocol_error`, +1); the
//! forbidden guard (`forbidden_mfa`, +1); the spec of the peer's type (`permission_denied`, +1); the function in the
//! table (`permission_denied ... is not in the program`, +1); its arguments (`protocol_error M:F/A: args refused WHY`,
//! +1). Then `bridge_admitted`, and the application answers. The outcome: `bridge_done` (score -1, floor 0),
//! `user_code_error` or `timeout` (+1). The node's connection refusals of an admitted peer raise its score too (ruling
//! NQ-19). Everything here runs on the node's thread.
use crate::crypto::hex;
use crate::etf::Term;
use std::sync::Arc;

/// The bounds the application of a node that serves calls passes, as a bridge's application passes them (ruling NQ-29):
/// no defaults, each at or below its literal ceiling (design 17.5). A value outside refuses the start.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ServeLimits {
    /// A peer whose score is above it is refused.
    pub score_limit: i64,
    /// The entries of the per-peer table, 1 to 4096.
    pub table_size: i64,
    /// Requests per peer in one interval, 1 to 1000000, and the interval in ms, 1 to 3600000.
    pub rate: i64,
    pub rate_interval_ms: i64,
    /// Requests in flight per peer and in total, each 1 to 64.
    pub inflight_per_peer: i64,
    pub inflight_total: i64,
    /// The call timeout in ms, 1 to 3600000: the application's answer, or the function's, must come within it.
    pub call_timeout_ms: i64,
}

impl ServeLimits {
    /// None when the bounds may be used; else why not, with the texts of bees_tempus_bridge@lim_why.
    pub fn refusal(&self) -> Option<String> {
        let why = if self.score_limit < 0 {
            "score_limit is below 0"
        } else if self.table_size < 1 || self.table_size > 4096 {
            "table_size is not 1 to 4096"
        } else if self.rate < 1 || self.rate > 1000000 {
            "rate is not 1 to 1000000"
        } else if self.rate_interval_ms < 1 || self.rate_interval_ms > 3600000 {
            "rate_interval_ms is not 1 to 3600000"
        } else if self.inflight_per_peer < 1 || self.inflight_per_peer > 64 {
            "inflight_per_peer is not 1 to 64"
        } else if self.inflight_total < 1 || self.inflight_total > 64 {
            "inflight_total is not 1 to 64"
        } else if self.call_timeout_ms < 1 || self.call_timeout_ms > 3600000 {
            "call_timeout_ms is not 1 to 3600000"
        } else {
            return None;
        };
        Some(why.to_string())
    }
}

/// The check of one function's arguments (the generated MFA table's check_args): Ok, or the word for what is wrong
/// (the Silica table gives the language's rejection atom, for example `bad_tag`). It must not block.
pub type ArgsCheck = Arc<dyn Fn(&[Term]) -> Result<(), String> + Send + Sync>;
/// The function itself, run by the node in a worker thread of its own when the application answers a request with
/// run(): its return value, or Err with why the user code failed (no error body crosses: the caller sees closed).
pub type Function = Arc<dyn Fn(&[Term]) -> Result<Term, String> + Send + Sync>;

/// One function of the node's table (a line of a `.trust` manifest): the names a peer sends, the arity, the check of
/// the arguments and the function. A function that is not in the table does not exist for any peer.
#[derive(Clone)]
pub struct Export {
    pub module: String,
    pub function: String,
    pub arity: usize,
    pub check: ArgsCheck,
    pub run: Function,
}

impl std::fmt::Debug for Export {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "Export({}:{}/{})", self.module, self.function, self.arity)
    }
}

/// What a node needs to serve call and cast: the bounds and the table. The spec of each peer type is the
/// configuration's (TempusConfig::edge_spec; on a tempus node the other two are none), the nesting limit its
/// term_depth_max.
#[derive(Clone, Debug)]
pub struct Serving {
    pub limits: ServeLimits,
    pub exports: Vec<Export>,
}

/// What an application may give a node beyond its configuration and identity (TempusNode::build).
#[derive(Clone, Debug, Default)]
pub struct NodeOptions {
    /// The atoms the program holds beyond the 68 of a production node (admit::WIRE_ATOMS), as a Silica program lists
    /// them in its atoms file: the names of the functions it serves or calls, and the atoms their arguments and results
    /// carry. A frame that names an atom the node does not hold is refused as unknown_atom before its kind is looked
    /// at. The names of `serving`'s exports are held whether listed here or not.
    pub atoms: Vec<String>,
    /// Some: the node serves call and cast from tempus nodes (a node of role edge only). None: it serves none, and
    /// refuses every call and cast with permission_denied (ruling NQ-25).
    pub serving: Option<Serving>,
}

// ---------------------------------------------------------------- the forbidden guard
// src/trust/bees_trust_guard.silica, list for list: SEMP's default deny map plus BEES's own namespaces. The arity is
// not consulted.
const PREFIXES: [&str; 5] = ["trust_", "semp_", "tempus_", "bees_", "trpc"];
const MODULES: [&str; 57] = [
    "unicode", "erl_parse", "erl_scan", "erl_eval", "epp", "compile", "code", "rpc", "erpc", "trpc", "erl_ddll", "os", "file", "filelib",
    "filename", "disk_log", "dets", "mnesia", "gen_tcp", "gen_udp", "ssl", "inet", "inet_tcp", "inet_udp", "ssh", "inets", "httpd", "httpc",
    "socket", "http_uri", "init", "persistent_term", "global", "net_adm", "net_kernel", "pg", "sys", "dbg", "logger", "gen_server",
    "gen_statem", "gen_fsm", "gen_event", "supervisor", "supervisor_bridge", "application", "ets", "prim_file", "prim_inet",
    "erl_prim_loader", "zip", "erl_tar", "zlib", "re", "io", "io_lib", "timer"];
const ERLANG: [&str; 41] = [
    "list_to_atom", "list_to_existing_atom", "binary_to_atom", "binary_to_existing_atom", "binary_to_term", "load_nif", "open_port",
    "port_command", "ports", "port_info", "port_control", "halt", "system_flag", "garbage_collect", "apply", "spawn", "spawn_link",
    "spawn_monitor", "spawn_opt", "send", "exit", "trace", "trace_pattern", "system_monitor", "system_profile", "loaded", "preloaded",
    "process_flag", "group_leader", "process_info", "processes", "register", "unregister", "registered", "whereis", "set_cookie",
    "system_info", "statistics", "send_after", "start_timer", "cancel_timer"];

/// True when no peer may call m:f, whatever the spec says (bees_trust_guard@forbidden).
pub fn forbidden(m: &str, f: &str) -> bool {
    PREFIXES.iter().any(|p| m.starts_with(p)) || MODULES.contains(&m) || (m == "erlang" && ERLANG.contains(&f))
}

// ---------------------------------------------------------------- the per-peer table
/// One peer of the table: its id, its token's exp, its score, the start of its rate window (ms) and the requests in it,
/// its requests in flight.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct PeerEntry {
    pub(crate) id: Vec<u8>,
    pub(crate) exp: i64,
    pub(crate) sc: i64,
    pub(crate) w0: i64,
    pub(crate) wn: i64,
    pub(crate) inf: i64,
}

impl PeerEntry {
    fn blank() -> PeerEntry {
        PeerEntry { id: Vec::new(), exp: 0, sc: 0, w0: 0, wn: 0, inf: 0 }
    }
}

pub(crate) fn audit(say: &dyn Fn(&str), id: &[u8], event: &str, what: &str, cid: usize) {
    say(&format!("[tempus audit] {} peer={} {} a{}", event, hex(&id[..id.len().min(8)]), what, cid));
}

/// The table and the count of requests in flight. The order of the entries is the Silica table's (a new entry at the
/// end), which decides the order of the `bridge_forgot` lines and which of equal expiries is dropped first.
pub(crate) struct Table {
    pub(crate) limits: ServeLimits,
    pub(crate) entries: Vec<PeerEntry>,
    pub(crate) tot: i64,
}

impl Table {
    pub(crate) fn new(limits: ServeLimits) -> Table {
        Table { limits, entries: Vec::new(), tot: 0 }
    }

    fn get(&self, id: &[u8]) -> PeerEntry {
        self.entries.iter().find(|e| e.id == id).cloned().unwrap_or_else(PeerEntry::blank)
    }

    /// The entry of p.id replaced by p, or p added at the end when there is none.
    fn put(&mut self, p: PeerEntry) {
        match self.entries.iter_mut().find(|e| e.id == p.id) {
            Some(e) => *e = p,
            None => self.entries.push(p),
        }
    }

    /// The entries whose token has expired (now >= exp) and that have nothing in flight leave, one line each. The
    /// Silica table writes these lines from the last entry to the first (pe_prune binds the rest before the line).
    fn prune(&mut self, now: i64, cid: usize, say: &dyn Fn(&str)) {
        for e in self.entries.iter().rev() {
            if now >= e.exp && e.inf == 0 {
                audit(say, &e.id, "bridge_forgot", "its token has expired", cid);
            }
        }
        self.entries.retain(|e| !(now >= e.exp && e.inf == 0));
    }

    /// The request's entry: found (its exp the later of the two), or new; when the table is full the entry whose token
    /// expires first (the first of equals) is dropped, audited.
    fn entry_of(&mut self, id: &[u8], exp: i64, ms: i64, cid: usize, say: &dyn Fn(&str)) {
        if let Some(e) = self.entries.iter_mut().find(|e| e.id == id) {
            e.exp = e.exp.max(exp);
            return;
        }
        if self.entries.len() as i64 >= self.limits.table_size {
            let mut soonest: Option<usize> = None;
            for (k, e) in self.entries.iter().enumerate() {
                if soonest.map(|s| e.exp < self.entries[s].exp).unwrap_or(true) {
                    soonest = Some(k);
                }
            }
            if let Some(k) = soonest {
                let o = self.entries.remove(k);
                audit(say, &o.id, "bridge_table_full", "dropped: its token expires first", cid);
            }
        }
        self.entries.push(PeerEntry { id: id.to_vec(), exp, sc: 0, w0: ms, wn: 0, inf: 0 });
    }

    /// A refusal: one audit line, the score raised by `up` (0 or 1) with its line. The caller then closes with no reply.
    pub(crate) fn refuse(&mut self, mut p: PeerEntry, event: &str, what: &str, up: i64, cid: usize, say: &dyn Fn(&str)) {
        p.sc += up;
        audit(say, &p.id, event, what, cid);
        if up > 0 {
            audit(say, &p.id, "bridge_score", &format!("raised to {} by {}", p.sc, event), cid);
        }
        self.put(p);
    }

    /// The checks of a request up to the rate (bees_tempus_bridge's request and rated): Some(the peer's entry with the
    /// request counted in its window), not yet stored, when they pass: the caller then refuses it (refuse) or admits it
    /// (admitted), which store it. None when it was refused here (the line is written; the caller closes).
    /// `now` is the node's clock in seconds, `ms` a monotonic clock in ms.
    pub(crate) fn request(&mut self, id: &[u8], exp: i64, now: i64, ms: i64, cid: usize, say: &dyn Fn(&str)) -> Option<PeerEntry> {
        self.prune(now, cid, say);
        self.entry_of(id, exp, ms, cid, say);
        let p = self.get(id);
        let l = self.limits;
        if p.sc > l.score_limit {
            self.refuse(p.clone(), "bridge_refused", &format!("score {} is above the limit {}", p.sc, l.score_limit), 0, cid, say);
            return None;
        }
        if self.tot >= l.inflight_total {
            self.refuse(p, "bridge_busy", "the bridge's requests in flight are at their bound", 0, cid, say);
            return None;
        }
        if p.inf >= l.inflight_per_peer {
            self.refuse(p, "bridge_inflight", "the peer's requests in flight are at their bound", 1, cid, say);
            return None;
        }
        let mut p = p;
        if ms - p.w0 >= l.rate_interval_ms {
            p.w0 = ms;
            p.wn = 0;
        }
        if p.wn >= l.rate {
            self.refuse(p, "bridge_rate", &format!("more than {} requests in {} ms", l.rate, l.rate_interval_ms), 1, cid, say);
            return None;
        }
        p.wn += 1;
        Some(p)
    }

    /// An admitted request: its line, the peer's in flight and the total raised.
    pub(crate) fn admitted(&mut self, mut p: PeerEntry, what: &str, cid: usize, say: &dyn Fn(&str)) {
        audit(say, &p.id, "bridge_admitted", what, cid);
        p.inf += 1;
        self.put(p);
        self.tot += 1;
    }

    /// A request's outcome: how 0 success (`answered`: a call's result goes back; else a cast ran), 1 the function
    /// failed, 2 the call timeout. The caller then answers the connection.
    pub(crate) fn outcome(&mut self, id: &[u8], answered: bool, how: u8, cid: usize, say: &dyn Fn(&str)) {
        let p = self.get(id);
        let sc = if how == 0 { (p.sc - 1).max(0) } else { p.sc + 1 };
        let (event, what) = match how {
            0 => ("bridge_done", if answered { "answered" } else { "the cast ran" }),
            1 => ("user_code_error", "the function failed"),
            _ => ("timeout", "the call took longer than call_timeout_ms"),
        };
        audit(say, id, event, what, cid);
        if sc != p.sc {
            audit(say, id, "bridge_score", &format!("{}{}", if how == 0 { "lowered to " } else { "raised to " }, sc), cid);
        }
        if !p.id.is_empty() {
            let inf = (p.inf - 1).max(0);
            self.put(PeerEntry { sc, inf, ..p });
        }
        self.tot = (self.tot - 1).max(0);
    }

    /// The node's connection refused this peer (ruling NQ-19; bees_tempus_bridge's conn_refused): `exp` is Some(the
    /// token's exp) when the peer's token verified, and only then may a peer the table does not hold get an entry.
    pub(crate) fn conn_refused(&mut self, event: &str, id: &[u8], exp: Option<i64>, now: i64, ms: i64, cid: usize, say: &dyn Fn(&str)) {
        self.prune(now, cid, say);
        let had = self.entries.iter().any(|e| e.id == id);
        if id.is_empty() || (!had && exp.is_none()) {
            return;
        }
        if let Some(exp) = exp {
            self.entry_of(id, exp, ms, cid, say);
        }
        let mut p = self.get(id);
        p.sc += 1;
        audit(say, id, "bridge_score", &format!("raised to {} by {}", p.sc, event), cid);
        self.put(p);
    }
}
