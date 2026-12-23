// An application that is a TEMPUS node, using the Rust TEMPUS extension: the smallest complete one. It depends on the
// crate `tempus` and on nothing of the tests. It reads the machine's clock, runs its own timers and draws from the
// system's secure random source; nothing here can set its time.
//
//   tempus-node-example KEY=VALUE ...      every key is required unless marked optional; nothing has a default
//     role=edge|sentinel  listen_address=A.B.C.D  port=N  address=A.B.C.D:PORT (what other nodes dial)
//     key_file=PATH (the node's ML-KEM-1024 identity key: PEM, PKCS#8, not encrypted)  token_file=PATH (the token's bytes)
//     producer_kid=TEXT  producer_key_file=PATH (the producer's ML-DSA-87 public key, 2592 bytes, as 5184 hex digits)
//     sentinels=A.B.C.D:PORT/KEYFILE,... (optional for a first sentinel; KEYFILE holds the sentinel's ML-KEM-1024 public
//       key, 1568 bytes, as 3136 hex digits: a tempus/2 connection is dialed to a key)
//     whitelist=KEYFILE,... (optional: the public keys of the bridges and sentinels this node accepts, files as above)
//     edge=CAPACITY/SHUFFLE_LENGTH/TICK_MS  bridge=...  sentinel=...
//     shuffle_timeout_ms=N  inflight_max=N  clock_skew_ms=N  clock_back=follow|hold|stop  clock_back_limit_s=N (with stop)
//     clock_fail=continue|pause  clock_read_ms=N  join_retry_initial_ms=N  join_retry_max_ms=N
//     term_depth_max=N (optional: the nesting limit of a call or cast frame, 1 to 128; 6 without it)
// This node serves no call (every spec none) and makes none; README.md shows a node that does both.
// It prints the node's lines and what the application is told, and ends when its standard input says `exit` or ends.
use std::collections::HashMap;
use std::io::{BufRead, Write};
use std::sync::Arc;
use tempus::crypto::{unhex, KemKey};
use tempus::node::clock::{ClockBack, ClockFail};
use tempus::node::config::{NodeIdentity, PeerType, Sentinel, Spec, StoreConfig, TempusConfig};
use tempus::node::{NodeEvent, TempusNode};

fn fail(text: &str) -> ! {
    eprintln!("tempus-node-example: {}", text);
    std::process::exit(2)
}

fn say(line: &str) {
    let out = std::io::stdout();
    let mut out = out.lock();
    let _ = writeln!(out, "{}", line);
    let _ = out.flush();
}

fn file(path: &str) -> Vec<u8> {
    std::fs::read(path).unwrap_or_else(|_| fail(&format!("cannot read {}", path)))
}

/// The `size` bytes a file holds as hex digits (white space is ignored).
fn hex_file(path: &str, size: usize, what: &str) -> Vec<u8> {
    let text: String = String::from_utf8_lossy(&file(path)).split_whitespace().collect();
    match unhex(&text) {
        Some(b) if b.len() == size => b,
        _ => fail(&format!("{} does not hold {} ({} bytes as {} hex digits)", path, what, size, 2 * size)),
    }
}

fn public_key(path: &str) -> Vec<u8> {
    hex_file(path, 1568, "an ML-KEM-1024 public key")
}

fn main() {
    let mut given: HashMap<String, String> = HashMap::new();
    for a in std::env::args().skip(1) {
        match a.split_once('=') {
            Some((k, v)) => given.insert(k.to_string(), v.to_string()),
            None => fail(&format!("not KEY=VALUE: {}", a)),
        };
    }
    let need = |key: &str| -> String { given.get(key).cloned().unwrap_or_else(|| fail(&format!("{} is required (no default)", key))) };
    let number = |key: &str| -> i64 { need(key).parse().unwrap_or_else(|_| fail(&format!("{} is not a number", key))) };
    let store = |key: &str| -> StoreConfig {
        let p: Vec<i64> = need(key).split('/').filter_map(|n| n.parse().ok()).collect();
        if p.len() != 3 {
            fail(&format!("{} is not CAPACITY/SHUFFLE_LENGTH/TICK_MS", key));
        }
        StoreConfig { capacity: p[0], shuffle_length: p[1], tick_ms: p[2] }
    };
    let list = |key: &str| -> Vec<String> { given.get(key).map(|v| v.split(',').filter(|s| !s.is_empty()).map(|s| s.to_string()).collect()).unwrap_or_default() };
    let role = PeerType::from_name(&format!("tempus_{}", need("role"))).unwrap_or_else(|| fail("role is not edge, bridge or sentinel"));
    let back = ClockBack::from_name(&need("clock_back")).unwrap_or_else(|| fail("clock_back is not follow, hold or stop"));
    let clock_fail = ClockFail::from_name(&need("clock_fail")).unwrap_or_else(|| fail("clock_fail is not continue or pause"));
    let sentinels = list("sentinels").iter().map(|text| {
        let (at, keyfile) = text.split_once('/').unwrap_or_else(|| fail("a sentinel is A.B.C.D:PORT/KEYFILE: an address and its public key"));
        match at.rsplit_once(':').and_then(|(h, p)| p.parse().ok().map(|p| (h, p))) {
            Some((host, port)) => Sentinel { host: host.to_string(), port, key: public_key(keyfile) },
            None => fail("a sentinel is A.B.C.D:PORT/KEYFILE: an address and its public key"),
        }
    }).collect();
    let config = TempusConfig {
        role, listen_address: need("listen_address"), port: number("port"), sentinels,
        edge: store("edge"), bridge: store("bridge"), sentinel: store("sentinel"),
        producer_kid: need("producer_kid").into_bytes(), producer_key: hex_file(&need("producer_key_file"), 2592, "an ML-DSA-87 public key"),
        whitelist: list("whitelist").iter().map(|p| public_key(p)).collect(),
        shuffle_timeout_ms: number("shuffle_timeout_ms"), inflight_max: number("inflight_max"), clock_skew_ms: number("clock_skew_ms"),
        clock_back: back, clock_back_limit_s: given.get("clock_back_limit_s").map(|_| number("clock_back_limit_s")),
        clock_fail, clock_read_ms: number("clock_read_ms"),
        join_retry_initial_ms: number("join_retry_initial_ms"), join_retry_max_ms: number("join_retry_max_ms"),
        edge_spec: Spec::None, bridge_spec: Spec::None, sentinel_spec: Spec::None,
        term_depth_max: given.get("term_depth_max").map(|_| number("term_depth_max")),
    };
    let key = KemKey::from_pkcs8_pem(&String::from_utf8_lossy(&file(&need("key_file"))))
        .unwrap_or_else(|_| fail("key_file does not hold an unencrypted PKCS#8 ML-KEM-1024 key in PEM"));
    let identity = NodeIdentity { key: Arc::new(key), token: file(&need("token_file")), address: need("address") };
    // what the application is told; an application acts on these (a new token, a new node), this one prints them
    let events = Box::new(|event: NodeEvent| match event {
        NodeEvent::OwnTokenNotValid { reason } => say(&format!("application: told that the node's own token is not valid any more: {}", reason)),
        NodeEvent::KeyRotated { kid, .. } => say(&format!("application: told that a peer answered key_rotated, its current kid is {}", String::from_utf8_lossy(&kid))),
        NodeEvent::ClockNotRead(text) | NodeEvent::Stopped(text) => say(&format!("application: told that {}", text)),
        NodeEvent::ListenFailed(text) => say(&format!("application: told that the node does not listen: {}", text)),
        NodeEvent::Listening { .. } | NodeEvent::View { .. } | NodeEvent::Joined | NodeEvent::PeerRefused { .. } | NodeEvent::Served(_)
        | NodeEvent::CallAnswered { .. } | NodeEvent::CallClosed { .. } => {}
    });
    let node = match TempusNode::new(config, identity, Arc::new(|line: &str| say(line)), events) {
        Ok(n) => n,
        Err(_) => std::process::exit(1), // the node has written the line that says why
    };
    node.start();
    let stdin = std::io::stdin();
    for line in stdin.lock().lines() {
        match line {
            Ok(l) if l != "exit" => {}
            _ => break,
        }
    }
    node.stop();
}
