// T9 (rulings OQ-26 and NQ-24 to NQ-29 of 2026-11-30; design sections 7, 8 and 17.8): the nesting limit of call,
// cast and result frames, TRUST's request check with TRUST's words, the forbidden guard, the specs, the bounds a node
// that serves calls is given, the configuration's refusals, and nodes in this process: one that serves no call, one
// that serves calls (its table's lines and scores), and one tempus node calling another (answered, and a callee lost).
// The words are those of the Silica node (src/tempus/bees_tempus_node.part, bees_tempus_bridge.silica,
// bees_tempus_frame.silica, src/trust/bees_trust_frame.silica, tools/bees_tempus_conf.py).
use std::sync::mpsc::{channel, Receiver};
use std::sync::{Arc, Mutex};
use std::time::Duration;
use tempus::admission::Verifier;
use tempus::client::{dial, dial_with_advert, DialOptions};
use tempus::crypto::sha512;
use tempus::etf::{etf_encode_as, Profile, Term};
use tempus::frames::{self, call_frame, call_frame_terms, result_frame, Descriptor};
use tempus::node::admit::{body_kind, body_kind_at, parse_request, why_refused_with};
use tempus::node::clock::{ClockBack, ClockFail};
use tempus::node::config::*;
use tempus::node::serve::{forbidden, ArgsCheck, Export, Function, NodeOptions, ServeLimits, Serving};
use tempus::node::sources::{Sources, TimerPurpose};
use tempus::node::{pick_peer, NodeEvent, ServedRequest, TempusNode};
use tempus_testing::sources::{ListRandom, ManualClock, ManualTimers};
use tempus_testing::{fixture_identity, fixture_kem, fixture_key, make_test_token};

// ---------------------------------------------------------------- frames nested to a given depth
/// An integer inside `k` one-element tuples: as an argument it sits at depth 2 + k of the frame (the frame's map is 0,
/// args 1, an argument 2, each tuple one more for its element).
fn nested(k: usize, n: i64) -> Term {
    let mut t = Term::Int(n);
    for _ in 0..k {
        t = Term::Tuple(vec![t]);
    }
    t
}

/// A call whose first argument holds an integer at `depth`.
fn deep_call(depth: usize, module: &str, function: &str) -> Vec<u8> {
    call_frame_terms("call", b"d1", module, function, &[nested(depth - 2, 1), Term::Int(1)]).unwrap()
}

/// `#{t => call, args => [X]}` written by hand, X an integer at `depth`: for depths no writer of this library makes
/// (the TRUST writer stops at the ceiling 128), as a hostile peer could send them.
fn raw_deep_call(depth: usize) -> Vec<u8> {
    let mut f = vec![0x83, 0x74, 0, 0, 0, 2, 0x77, 1, b't', 0x77, 4, b'c', b'a', b'l', b'l'];
    f.extend_from_slice(&[0x77, 4, b'a', b'r', b'g', b's', 0x6c, 0, 0, 0, 1]);
    for _ in 0..depth - 2 {
        f.extend_from_slice(&[0x68, 1]);
    }
    f.extend_from_slice(&[0x61, 1, 0x6a]);
    f
}

fn trust(fields: Vec<(&str, Term)>) -> Vec<u8> {
    etf_encode_as(&Term::map(fields), Profile::Trust).unwrap()
}

#[test]
fn the_nesting_limit_of_call_cast_and_result_frames() {
    let seven = deep_call(7, "m", "f");
    assert_eq!(body_kind(&seven), Ok("call".to_string()), "the connection takes a call up to the ceiling 128");
    assert_eq!(body_kind_at(&seven, 6), Err("too_deep".to_string()), "a node whose term_depth_max is 6");
    assert_eq!(body_kind_at(&seven, 7), Ok("call".to_string()));
    assert_eq!(body_kind_at(&deep_call(12, "m", "f"), 12), Ok("call".to_string()));
    assert_eq!(body_kind_at(&deep_call(13, "m", "f"), 12), Err("too_deep".to_string()));
    // a limit below 6 bounds TRUST's frames below 6 too: the argument is at depth 2
    assert_eq!(body_kind_at(&call_frame("call", b"1", "m", "f", &[1]).unwrap(), 1), Err("too_deep".to_string()));
    assert_eq!(body_kind_at(&call_frame("call", b"1", "m", "f", &[1]).unwrap(), 2), Ok("call".to_string()));
    // a frame of tempus/2 keeps the literal 6 whatever the limit
    let sample = trust(vec![("t", Term::atom("sample")), ("store", Term::atom("tempus_edge")), ("n", nested(6, 1))]);
    assert_eq!(body_kind(&sample), Err("too_deep".to_string()));
    assert_eq!(body_kind_at(&sample, 128), Err("too_deep".to_string()));
    // a result nested 9 deep is read by the connection as a result; where a request is due it is refused too_deep,
    // a shallow one as unknown kind (bees_tempus_frame@why_refused)
    let result = result_frame(b"1", &nested(8, 1)).unwrap();
    assert_eq!(body_kind(&result), Ok("result".to_string()));
    assert_eq!(why_refused_with(&result, 128, &[]), "too_deep");
    assert_eq!(why_refused_with(&result_frame(b"1", &Term::Int(1)).unwrap(), 128, &[]), "unknown kind");
    // deeper than the ceiling: refused with the ceiling's verdict
    assert_eq!(body_kind(&raw_deep_call(128)), Ok("call".to_string()), "at the ceiling");
    assert_eq!(body_kind(&raw_deep_call(129)), Err("too_deep".to_string()));
    // the program's own atoms are held when given
    let demo = call_frame("call", b"1", "demo", "add", &[1]).unwrap();
    assert_eq!(body_kind(&demo), Err("unknown_atom".to_string()));
    assert_eq!(tempus::node::admit::body_kind_with(&demo, 6, &["demo".to_string(), "add".to_string()]), Ok("call".to_string()));
}

#[test]
fn trusts_request_check_with_trusts_words() {
    let ok = parse_request(&call_frame("call", b"r1", "erlang", "ok", &[1]).unwrap(), 6, &[]).unwrap();
    assert_eq!((ok.mfa(), ok.cast, ok.req_id.clone()), ("erlang:ok/1".to_string(), false, b"r1".to_vec()));
    assert!(parse_request(&call_frame("cast", b"r1", "m", "f", &[]).unwrap(), 6, &[]).unwrap().cast);
    let base = |skip: &str, with: Vec<(&'static str, Term)>| -> Vec<u8> {
        let mut fields: Vec<(&str, Term)> = vec![("t", Term::atom("call")), ("ver", Term::Int(1)), ("req_id", Term::binary(b"r1")),
                                                 ("m", Term::atom("erlang")), ("f", Term::atom("ok")), ("a", Term::Int(1)),
                                                 ("args", Term::List(vec![Term::Int(1)]))];
        fields.retain(|(k, _)| *k != skip && !with.iter().any(|(w, _)| w == k));
        fields.extend(with);
        trust(fields)
    };
    let why = |body: Vec<u8>| parse_request(&body, 6, &[]).err().unwrap_or_else(|| "(accepted)".into());
    assert_eq!(why(base("ver", vec![])), "t is not call or cast, or ver is not 1");
    assert_eq!(why(base("", vec![("t", Term::atom("result"))])), "t is not call or cast, or ver is not 1");
    assert_eq!(why(base("", vec![("ver", Term::Int(2))])), "t is not call or cast, or ver is not 1");
    assert_eq!(why(base("req_id", vec![])), "req_id missing or not 1 to 16 bytes");
    assert_eq!(why(base("", vec![("req_id", Term::binary(&[7u8; 17]))])), "req_id missing or not 1 to 16 bytes");
    assert_eq!(why(base("", vec![("m", Term::binary(b"erlang"))])), "m or f is not an atom");
    assert_eq!(why(base("", vec![("a", Term::Int(256))])), "a is not an arity");
    assert_eq!(why(base("a", vec![])), "a is not an arity");
    assert_eq!(why(base("", vec![("a", Term::Int(2))])), "args is not a list of a elements");
    assert_eq!(why(base("", vec![("opts", Term::Int(1))])), "opts is not a map");
    assert_eq!(why(base("", vec![("opts", Term::Map(Default::default()))])), "(accepted)");
    assert_eq!(why(base("", vec![("f", Term::atom("nosuch"))])), "unknown_atom");
    assert_eq!(why(deep_call(7, "m", "f")), "too_deep");
}

#[test]
fn the_forbidden_guard_the_specs_and_the_bounds() {
    assert!(forbidden("erlang", "apply"));
    assert!(forbidden("os", "anything"));
    assert!(forbidden("bees_trust", "x"));
    assert!(forbidden("tempus_x", "x"));
    assert!(forbidden("trpcx", "x"));
    assert!(!forbidden("erlang", "ok"));
    assert!(!forbidden("demo", "apply"));
    let spec = Spec::Modules(vec![("demo".into(), ModuleSpec::Functions(vec![("add".into(), 2)])), ("calc".into(), ModuleSpec::Any)]);
    assert!(spec.permits("demo", "add", 2));
    assert!(!spec.permits("demo", "add", 1));
    assert!(!spec.permits("demo", "sub", 2));
    assert!(spec.permits("calc", "anything", 9));
    assert!(!Spec::None.permits("demo", "add", 2));
    assert!(Spec::Any.permits("demo", "add", 2));
    let good = limits();
    assert_eq!(good.refusal(), None);
    let bad = |change: fn(&mut ServeLimits)| {
        let mut l = limits();
        change(&mut l);
        l.refusal().unwrap_or_default()
    };
    assert_eq!(bad(|l| l.score_limit = -1), "score_limit is below 0");
    assert_eq!(bad(|l| l.table_size = 4097), "table_size is not 1 to 4096");
    assert_eq!(bad(|l| l.rate = 0), "rate is not 1 to 1000000");
    assert_eq!(bad(|l| l.rate_interval_ms = 3600001), "rate_interval_ms is not 1 to 3600000");
    assert_eq!(bad(|l| l.inflight_per_peer = 65), "inflight_per_peer is not 1 to 64");
    assert_eq!(bad(|l| l.inflight_total = 0), "inflight_total is not 1 to 64");
    assert_eq!(bad(|l| l.call_timeout_ms = 0), "call_timeout_ms is not 1 to 3600000");
    let peers = vec![desc_of(64, "127.0.0.1:1"), desc_of(96, "127.0.0.1:2")];
    assert_eq!(pick_peer(&peers, -3).map(|d| d.addr.clone()), Some(b"127.0.0.1:2".to_vec()));
    assert_eq!(pick_peer(&[], 1), None);
}

// ---------------------------------------------------------------- configuration
fn config(role: PeerType, port: i64, sentinel_port: i64) -> TempusConfig {
    let s = StoreConfig { capacity: 4, shuffle_length: 3, tick_ms: 1000 };
    TempusConfig { role, listen_address: "127.0.0.1".into(), port, sentinels: vec![Sentinel { host: "127.0.0.1".into(), port: sentinel_port, key: fixture_kem(64).public().to_vec() }],
                   edge: s, bridge: s, sentinel: s, producer_kid: b"k1".to_vec(), producer_key: fixture_key(0).public().to_vec(), whitelist: vec![],
                   shuffle_timeout_ms: 3000, inflight_max: 4, clock_skew_ms: 10000, clock_back: ClockBack::Follow, clock_back_limit_s: None,
                   clock_fail: ClockFail::Pause, clock_read_ms: 1000, join_retry_initial_ms: 200, join_retry_max_ms: 800,
                   edge_spec: Spec::None, bridge_spec: Spec::None, sentinel_spec: Spec::None, term_depth_max: None }
}

#[test]
fn the_configuration_refusals_of_t9() {
    let demo = || Spec::Modules(vec![("demo".into(), ModuleSpec::Any)]);
    let why = |change: &dyn Fn(&mut TempusConfig)| {
        let mut c = config(PeerType::Edge, 25000, 25001);
        change(&mut c);
        c.refusal().unwrap_or_default()
    };
    assert_eq!(why(&|_| {}), "");
    assert_eq!(config(PeerType::Edge, 1, 2).depth(), 6, "no term_depth_max: 6");
    assert_eq!(why(&|c| c.edge_spec = demo()),
               "tempus.term_depth_max: required when the node serves calls (edge_spec, bridge_spec or sentinel_spec is not none; no default)");
    assert_eq!(why(&|c| {
        c.edge_spec = demo();
        c.term_depth_max = Some(12);
    }), "");
    assert_eq!(why(&|c| c.term_depth_max = Some(0)), "tempus.term_depth_max: 0 is below 1 (bounds 1 to 128; never clamped)");
    assert_eq!(why(&|c| c.term_depth_max = Some(129)), "tempus.term_depth_max: 129 is above 128 (bounds 1 to 128; never clamped)");
    assert_eq!(why(&|c| c.bridge_spec = demo()),
               "tempus.bridge_spec: on a tempus node (role edge) only none: a bridge or a sentinel calls nothing on a tempus node (ruling NQ-26)");
    assert_eq!(why(&|c| c.sentinel_spec = Spec::Any),
               "tempus.sentinel_spec: on a tempus node (role edge) only none: a bridge or a sentinel calls nothing on a tempus node (ruling NQ-26)");
    assert_eq!(why(&|c| {
        c.role = PeerType::Sentinel;
        c.edge_spec = demo();
    }), "tempus.edge_spec: on a sentinel only none: a sentinel serves no call (ruling NQ-27)");
    assert_eq!(why(&|c| c.edge_spec = Spec::Modules(vec![("demo".into(), ModuleSpec::Any), ("demo".into(), ModuleSpec::Any)])),
               "tempus.edge_spec: module demo named twice");
    assert_eq!(why(&|c| c.edge_spec = Spec::Modules(vec![("demo".into(), ModuleSpec::Functions(vec![("f".into(), 256)]))])),
               "tempus.edge_spec: a function entry is {Fun, Arity} with 0 =< Arity =< 255");
}

// ---------------------------------------------------------------- nodes in this process
fn free_port() -> i64 {
    std::net::TcpListener::bind("127.0.0.1:0").and_then(|l| l.local_addr()).expect("the system assigns a port").port() as i64
}

fn limits() -> ServeLimits {
    ServeLimits { score_limit: 10, table_size: 8, rate: 1000, rate_interval_ms: 60000, inflight_per_peer: 4, inflight_total: 4, call_timeout_ms: 2000 }
}

fn ints(xs: &[Term]) -> Result<(), String> {
    if xs.iter().all(|x| matches!(x, Term::Int(_))) { Ok(()) } else { Err("bad_tag".to_string()) }
}

fn sum(xs: &[Term]) -> Result<Term, String> {
    Ok(Term::Int(xs.iter().map(|x| if let Term::Int(n) = x { *n } else { 0 }).sum()))
}

fn export(module: &str, function: &str, arity: usize) -> Export {
    let check: ArgsCheck = Arc::new(ints);
    let run: Function = Arc::new(sum);
    Export { module: module.into(), function: function.into(), arity, check, run }
}

fn desc_of(first: u8, addr: &str) -> Descriptor {
    fixture_identity(first, "tempus_edge", 1000, 2000, Some(addr), "k1", None).unwrap().descriptor(None).unwrap()
}

struct Node {
    node: TempusNode,
    lines: Arc<Mutex<Vec<String>>>,
    events: Receiver<NodeEvent>,
    timers: Arc<ManualTimers>,
    at: String,
    token: Vec<u8>,
}

/// A node of seed `first` on a free port, its clock 1500, its timers the test's. A served request is answered by the
/// application: demo:fail fails, demo:slow is not answered, anything else is run.
fn node(first: u8, role: PeerType, change: impl Fn(&mut TempusConfig), options: NodeOptions) -> Result<Node, ConfigRefused> {
    node_advertising(first, role, None, change, options)
}

/// `node`, advertising `advertise` (None: the address it listens on).
fn node_advertising(first: u8, role: PeerType, advertise: Option<String>, change: impl Fn(&mut TempusConfig), options: NodeOptions)
                    -> Result<Node, ConfigRefused> {
    let port = free_port();
    let mut c = config(role, port, free_port());
    change(&mut c);
    let key = fixture_kem(first);
    let token = make_test_token(&fixture_key(0), "k1", key.public(), role.name(), 1000, 2000).unwrap();
    let identity = NodeIdentity { key: Arc::new(key), token: token.clone(), address: advertise.unwrap_or_else(|| format!("127.0.0.1:{}", port)) };
    let lines = Arc::new(Mutex::new(Vec::new()));
    let sink = lines.clone();
    let say: tempus::node::Lines = Arc::new(move |l: &str| sink.lock().unwrap().push(l.to_string()));
    let (tx, events) = channel();
    let tell: tempus::node::Events = Box::new(move |e: NodeEvent| {
        if let NodeEvent::Served(r) = &e {
            match r.mfa.as_str() {
                "demo:fail/1" => r.fail("it fails"),
                "demo:slow/1" => {}
                _ => r.run(),
            }
        }
        let _ = tx.send(e);
    });
    let timers = Arc::new(ManualTimers::new());
    let sources = Sources { clock: Arc::new(ManualClock::new(Some(1500))), timers: timers.clone(), random: Arc::new(ListRandom::new(vec![0, 1, 2, 3])) };
    let made = TempusNode::build(c, identity, Some(sources), options, say, tell)?;
    made.start();
    Ok(Node { node: made, lines, events, timers, at: format!("127.0.0.1:{}", port), token })
}

fn wait_for(n: &Node, what: &str) {
    for _ in 0..500 {
        if n.lines.lock().unwrap().iter().any(|l| l.contains(what)) {
            return;
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    panic!("the node did not write `{}`; its lines:\n{}", what, n.lines.lock().unwrap().join("\n"));
}

fn event(n: &Node, want: impl Fn(&NodeEvent) -> bool) -> NodeEvent {
    loop {
        match n.events.recv_timeout(Duration::from_secs(5)) {
            Ok(e) if want(&e) => return e,
            Ok(_) => {}
            Err(_) => panic!("the event did not come; the node's lines:\n{}", n.lines.lock().unwrap().join("\n")),
        }
    }
}

fn options() -> DialOptions {
    DialOptions { timeout: Duration::from_secs(5), shuffle_length: 3, verify_entries: true }
}

fn verifier() -> Verifier {
    Verifier::new(fixture_key(0).public().to_vec(), b"k1".to_vec(), Arc::new(|| 1500), 10, Some(vec![]))
}

fn caller(first: u8) -> tempus::admission::Identity {
    fixture_identity(first, "tempus_edge", 1000, 2000, Some("127.0.0.1:25799"), "k1", None).unwrap()
}

/// "peer=" and the first 8 bytes of the peer id of the caller of seed `first`, as an audit line writes it.
fn peer_of(first: u8) -> String {
    format!("peer={}", tempus::crypto::hex(&caller(first).peer_id()[..8]))
}

fn serving_options() -> NodeOptions {
    NodeOptions { atoms: vec!["sub".into(), "gone".into(), "apply".into()],
                  serving: Some(Serving { limits: limits(), exports: vec![export("demo", "add", 2), export("demo", "fail", 1), export("demo", "slow", 1)] }) }
}

fn b_config(c: &mut TempusConfig) {
    c.edge_spec = Spec::Modules(vec![("demo".into(), ModuleSpec::Functions(vec![("add".into(), 2), ("fail".into(), 1), ("slow".into(), 1), ("gone".into(), 1)]))]);
    c.term_depth_max = Some(12);
}

#[test]
fn a_node_that_serves_no_call_refuses_with_permission_denied_and_scores_nothing() {
    let n = node(32, PeerType::Edge, |_| {}, NodeOptions::default()).expect("the node is made");
    wait_for(&n, "listening on");
    let p = peer_of(64);
    let send = |body: Vec<u8>| {
        let out = dial(&n.at, n.node.public_key(), &caller(64), &verifier(), &body, options());
        assert_eq!((out.what.as_str(), out.stage.as_str()), ("closed", "reply"));
    };
    send(call_frame("call", b"r1", "erlang", "ok", &[1]).unwrap());
    wait_for(&n, &format!("[tempus audit] permission_denied {} erlang:ok/1 a", p));
    send(call_frame("cast", b"r2", "erlang", "ok", &[]).unwrap());
    wait_for(&n, &format!("[tempus audit] permission_denied {} erlang:ok/0 a", p));
    send(trust(vec![("t", Term::atom("call")), ("ver", Term::Int(1)), ("req_id", Term::binary(b"r4")), ("m", Term::atom("erlang")),
                    ("f", Term::atom("ok")), ("a", Term::Int(300)), ("args", Term::List(vec![]))]));
    wait_for(&n, &format!("[tempus audit] protocol_error {} a is not an arity a", p));
    send(deep_call(7, "m", "f"));
    wait_for(&n, &format!("[tempus audit] protocol_error {} not a request: too_deep a", p));
    let lines = n.lines.lock().unwrap().join("\n");
    assert!(!lines.contains("bridge_"), "no table on such a node:\n{}", lines);
    assert!(!lines.contains("request_refused"));
    n.node.stop();
}

#[test]
fn a_tempus_node_that_serves_calls() {
    let b = node(32, PeerType::Edge, b_config, serving_options()).expect("the node is made");
    wait_for(&b, "listening on");
    let p = peer_of(64);
    let send = |body: Vec<u8>| dial(&b.at, b.node.public_key(), &caller(64), &verifier(), &body, options());
    // a call, run by the node in a worker: the result goes back
    let out = send(call_frame("call", b"r1", "demo", "add", &[1, 2]).unwrap());
    assert_eq!(out.what, "reply", "{}", out.line());
    assert_eq!(frames::result_value(out.frame.as_ref().unwrap(), b"r1").unwrap(), &Term::Int(3));
    wait_for(&b, &format!("[tempus audit] bridge_admitted {} call demo:add/2 a", p));
    wait_for(&b, &format!("[tempus audit] bridge_done {} answered a", p));
    // a cast: closed when it has run
    let out = send(call_frame("cast", b"r2", "demo", "add", &[1, 2]).unwrap());
    assert_eq!((out.what.as_str(), out.stage.as_str()), ("closed", "reply"));
    wait_for(&b, &format!("[tempus audit] bridge_done {} the cast ran a", p));
    // the refusals of the table, in its order, each raising the score
    let closed = |body: Vec<u8>, line: &str| {
        let out = send(body);
        assert_eq!((out.what.as_str(), out.stage.as_str()), ("closed", "reply"), "{}", line);
        wait_for(&b, line);
    };
    closed(call_frame("call", b"r3", "demo", "sub", &[1, 2]).unwrap(), &format!("[tempus audit] permission_denied {} demo:sub/2 a", p));
    wait_for(&b, &format!("[tempus audit] bridge_score {} raised to 1 by permission_denied a", p));
    closed(call_frame("call", b"r4", "erlang", "apply", &[]).unwrap(), &format!("[tempus audit] forbidden_mfa {} erlang:apply/0 a", p));
    wait_for(&b, &format!("[tempus audit] bridge_score {} raised to 2 by forbidden_mfa a", p));
    closed(call_frame("call", b"r5", "demo", "gone", &[1]).unwrap(), &format!("[tempus audit] permission_denied {} demo:gone/1 is not in the program a", p));
    wait_for(&b, &format!("raised to 3 by permission_denied"));
    closed(call_frame_terms("call", b"r6", "demo", "add", &[Term::Float(1.5), Term::Int(1)]).unwrap(),
           &format!("[tempus audit] protocol_error {} demo:add/2: args refused bad_tag a", p));
    wait_for(&b, &format!("raised to 4 by protocol_error"));
    // the nesting limit: 12 passes the walk (then the type check refuses the tuple), 13 does not
    closed(deep_call(12, "demo", "add"), &format!("raised to 5 by protocol_error"));
    closed(deep_call(13, "demo", "add"), &format!("[tempus audit] protocol_error {} not a request: too_deep a", p));
    wait_for(&b, &format!("[tempus audit] bridge_score {} raised to 6 by protocol_error a", p));
    // the application's failure, then a success lowering the score
    closed(call_frame("call", b"r7", "demo", "fail", &[1]).unwrap(), &format!("[tempus audit] user_code_error {} the function failed a", p));
    wait_for(&b, &format!("[tempus audit] bridge_score {} raised to 7 a", p));
    let out = send(call_frame("call", b"r8", "demo", "add", &[2, 2]).unwrap());
    assert_eq!(out.what, "reply");
    wait_for(&b, &format!("[tempus audit] bridge_score {} lowered to 6 a", p));
    // the call timeout: the application does not answer demo:slow (the fifth admitted request)
    let (at, key) = (b.at.clone(), b.node.public_key().to_vec());
    let slow = std::thread::spawn(move || dial(&at, &key, &caller(64), &verifier(), &call_frame("call", b"r9", "demo", "slow", &[1]).unwrap(), options()));
    wait_for(&b, &format!("[tempus audit] bridge_admitted {} call demo:slow/1 a", p));
    // the timer is armed just after the line is written
    let mut fired = false;
    for _ in 0..500 {
        if b.timers.fire(TimerPurpose::CallTimeout(5)) {
            fired = true;
            break;
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    assert!(fired, "the call timeout of the fifth admitted request is armed");
    let out = slow.join().unwrap();
    assert_eq!((out.what.as_str(), out.stage.as_str()), ("closed", "reply"));
    wait_for(&b, &format!("[tempus audit] timeout {} the call took longer than call_timeout_ms a", p));
    // the timeout's score line is written before the close: the second "raised to 7" (the first was the failure's)
    let sevens = b.lines.lock().unwrap().iter().filter(|l| l.contains(&format!("[tempus audit] bridge_score {} raised to 7 a", p))).count();
    assert_eq!(sevens, 2);
    b.node.stop();
}

/// The next request the node handed its application.
fn served(n: &Node) -> ServedRequest {
    match event(n, |e| matches!(e, NodeEvent::Served(_))) {
        NodeEvent::Served(r) => r,
        _ => unreachable!(),
    }
}

#[test]
fn a_served_request_carries_the_admitted_callers_peer_id_and_type() {
    let b = node(32, PeerType::Edge, b_config, serving_options()).expect("the node is made");
    wait_for(&b, "listening on");
    let send = |who: u8, kind: &str, req_id: &[u8]| dial(&b.at, b.node.public_key(), &caller(who), &verifier(), &call_frame(kind, req_id, "demo", "add", &[1, 2]).unwrap(), options());
    assert_eq!(send(64, "call", b"r1").what, "reply");
    let first = served(&b);
    assert_eq!(first.peer_id, sha512(fixture_kem(64).public()), "the peer id is the SHA-512 of the caller's public key");
    assert_eq!(first.peer_id.len(), 64);
    assert_eq!(first.peer_type, "tempus_edge", "the type is the caller's token type");
    assert_eq!(send(64, "call", b"r2").what, "reply");
    assert_eq!(served(&b).peer_id, first.peer_id, "the same peer, the same id");
    assert_eq!(send(96, "call", b"r3").what, "reply");
    let other = served(&b);
    assert_eq!(other.peer_id, caller(96).peer_id());
    assert_ne!(other.peer_id, first.peer_id, "another peer, another id");
    assert_eq!(other.peer_type, "tempus_edge");
    let out = send(64, "cast", b"r4");
    assert_eq!((out.what.as_str(), out.stage.as_str()), ("closed", "reply"));
    let cast = served(&b);
    assert!(cast.cast);
    assert_eq!((cast.peer_id.clone(), cast.peer_type.as_str()), (first.peer_id.clone(), "tempus_edge"), "a cast carries them too");
    // the peer of seed 96 claims the id of the peer of seed 64 in its advert: refused at admission, never handed on
    let forger = caller(96);
    let mut claimed = forger.descriptor(None).unwrap();
    claimed.id = caller(64).peer_id();
    let out = dial_with_advert(&b.at, b.node.public_key(), &forger, &claimed, &verifier(), &call_frame("call", b"r5", "demo", "add", &[1, 2]).unwrap(), options());
    assert_ne!(out.what, "reply", "{}", out.line());
    // the audit line names the PROVEN caller (the SHA-512 of the key of its handshake), never the id it claimed
    wait_for(&b, &format!("[tempus audit] admission_refused peer={} id is not the SHA-512 of pub", tempus::crypto::hex(&forger.peer_id()[..8])));
    assert!(!b.lines.lock().unwrap().iter().any(|l| l.contains(&format!("admission_refused peer={}", tempus::crypto::hex(&caller(64).peer_id()[..8])))),
            "a line names the claimed id:\n{}", b.lines.lock().unwrap().join("\n"));
    match event(&b, |e| matches!(e, NodeEvent::PeerRefused { .. } | NodeEvent::Served(_))) {
        NodeEvent::PeerRefused { event, peer_id, .. } => {
            assert_eq!(event, "admission_refused");
            assert_eq!(peer_id, forger.peer_id(), "the refused peer is named by the key of its handshake, not the id it claimed");
        }
        other => panic!("the forger reached the application: {:?}", other),
    }
    std::thread::sleep(Duration::from_millis(300));
    while let Ok(e) = b.events.try_recv() {
        assert!(!matches!(e, NodeEvent::Served(_)), "the forger reached the application: {:?}", e);
    }
    // the same forger with the whole descriptor of the peer of seed 64: the binding is refused, and that line too names
    // the forger's proven id
    let out = dial_with_advert(&b.at, b.node.public_key(), &forger, &caller(64).descriptor(None).unwrap(), &verifier(),
                               &call_frame("call", b"r6", "demo", "add", &[1, 2]).unwrap(), options());
    assert_ne!(out.what, "reply", "{}", out.line());
    wait_for(&b, &format!("[tempus audit] binding_refused peer={} the advert's pub is not the key of the handshake", tempus::crypto::hex(&forger.peer_id()[..8])));
    assert!(!b.lines.lock().unwrap().iter().any(|l| l.contains(&format!("_refused peer={}", tempus::crypto::hex(&caller(64).peer_id()[..8])))),
            "a line names the claimed id:\n{}", b.lines.lock().unwrap().join("\n"));
    b.node.stop();
}

#[test]
fn the_start_of_a_node_that_serves_is_refused_as_the_silica_nodes() {
    let mut o = serving_options();
    if let Some(s) = o.serving.as_mut() {
        s.limits.table_size = 0;
    }
    match node(32, PeerType::Edge, b_config, o) {
        Err(e) => assert_eq!(e.0, "table_size is not 1 to 4096"),
        Ok(_) => panic!("a table of 0 entries was taken"),
    }
    match node(33, PeerType::Sentinel, |c| c.sentinels.clear(), serving_options()) {
        Err(e) => assert_eq!(e.0, "the TEMPUS identity's type is not edge"),
        Ok(_) => panic!("a sentinel serves no call"),
    }
}

#[test]
fn a_tempus_node_calls_another() {
    let b = node(32, PeerType::Edge, b_config, serving_options()).expect("B is made");
    wait_for(&b, "listening on");
    let a = node(160, PeerType::Edge, |_| {}, NodeOptions::default()).expect("A is made");
    wait_for(&a, "listening on");
    let bd = Descriptor { id: b.node.peer_id().to_vec(), public_key: b.node.public_key().to_vec(), addr: b.at.as_bytes().to_vec(), token: b.token.clone() };
    let b8 = tempus::crypto::hex(&b.node.peer_id()[..4]);
    a.node.call(PeerType::Edge, &bd, call_frame("call", b"c1", "demo", "add", &[2, 3]).unwrap(), 7);
    match event(&a, |e| matches!(e, NodeEvent::CallAnswered { .. } | NodeEvent::CallClosed { .. })) {
        NodeEvent::CallAnswered { tag, body } => {
            assert_eq!(tag, 7);
            let f = frames::read_any(&body, 3).unwrap();
            assert_eq!(frames::result_value(&f, b"c1").unwrap(), &Term::Int(5));
        }
        other => panic!("the call was not answered: {:?}", other),
    }
    wait_for(&a, &format!("call: to {} at {} d", b8, b.at));
    wait_for(&a, &format!("call: {} answered d", b8));
    // a cast: no reply, the callee stays
    a.node.call(PeerType::Edge, &bd, call_frame("cast", b"c2", "demo", "add", &[1, 1]).unwrap(), 8);
    match event(&a, |e| matches!(e, NodeEvent::CallAnswered { .. } | NodeEvent::CallClosed { .. })) {
        NodeEvent::CallClosed { tag, removed, .. } => assert_eq!((tag, removed), (8, false)),
        other => panic!("a cast has no result: {:?}", other),
    }
    // a callee that cannot be dialed is removed, nothing is repeated
    let dead = desc_of(200, &format!("127.0.0.1:{}", free_port()));
    let d8 = tempus::crypto::hex(&dead.id[..4]);
    a.node.call(PeerType::Edge, &dead, call_frame("call", b"c3", "demo", "add", &[1, 1]).unwrap(), 9);
    match event(&a, |e| matches!(e, NodeEvent::CallAnswered { .. } | NodeEvent::CallClosed { .. })) {
        NodeEvent::CallClosed { tag, why, removed } => assert_eq!((tag, why.as_str(), removed), (9, "connect_failed", true)),
        other => panic!("the call to a dead callee: {:?}", other),
    }
    wait_for(&a, &format!("call: {} closed, connect_failed d", d8));
    wait_for(&a, &format!("call: {} is removed from the tempus_edge store", d8));
    // what is not dialed at all
    a.node.call(PeerType::Sentinel, &bd, vec![], 10);
    wait_for(&a, "call: not made: a call goes to a tempus node or a bridge");
    let s = node(64, PeerType::Sentinel, |c| c.sentinels.clear(), NodeOptions::default()).expect("the sentinel is made");
    wait_for(&s, "listening on");
    s.node.call(PeerType::Edge, &bd, vec![], 11);
    wait_for(&s, "call: not made: only a tempus node calls");
    s.node.stop();
    a.node.stop();
    b.node.stop();
}

// ---------------------------------------------------------------- a dial reaches the holder of a key or nobody
/// `dial` is given the key of the peer it means to reach: the request goes to the holder of that key or to no one
/// (tempus/2: the handshake succeeds only with that holder).
#[test]
fn dial_reaches_the_holder_of_the_key_or_nobody() {
    use std::sync::atomic::{AtomicUsize, Ordering};
    use tempus::listener::{Answer, ListenOptions, Listener};
    let me = fixture_identity(64, "tempus_edge", 1000, 2000, Some("127.0.0.1:25798"), "k1", None).unwrap();
    let requests = Arc::new(AtomicUsize::new(0));
    let counted = requests.clone();
    let reply = result_frame(b"e1", &Term::Int(3)).unwrap();
    let lo = ListenOptions { host: "127.0.0.1".into(), port: 0, timeout: Duration::from_secs(5), shuffle_length: 3, verify_entries: true, on_outcome: None };
    let mut l = Listener::new(me.clone(), verifier(), lo, Box::new(move |_| {
        counted.fetch_add(1, Ordering::SeqCst);
        Answer::Reply(reply.clone())
    })).expect("the listener is made");
    l.start();
    let at = l.address().to_string();
    let request = call_frame("call", b"e1", "demo", "add", &[1, 2]).unwrap();
    let right = dial(&at, me.public_key(), &caller(96), &verifier(), &request, options());
    assert_eq!(right.what, "reply", "the holder of the key answers: {}", right.line());
    assert_eq!(right.advert.as_ref().map(|d| d.id.clone()), Some(me.peer_id()));
    // the same address, another peer's key: no session, so no advert of this side and no request reach anyone
    let wrong = dial(&at, caller(160).public_key(), &caller(96), &verifier(), &request, options());
    assert_eq!((wrong.what.as_str(), wrong.stage.as_str()), ("handshake_failed", "handshake"), "{}", wrong.line());
    assert!(wrong.advert.is_none());
    let short = dial(&at, &me.public_key()[..1567], &caller(96), &verifier(), &request, options());
    assert_eq!((short.what.as_str(), short.stage.as_str(), short.reason.as_str()), ("unreachable", "handshake", "the peer's key is not 1568 bytes"));
    assert!(short.advert.is_none(), "nothing was dialed");
    let heard = l.outcomes(3, Duration::from_millis(500));
    l.stop();
    assert_eq!(heard.len(), 2, "the listener accepted the right dial and the wrong one, not the one with a short key");
    assert_eq!(heard[0].what, "served");
    assert_eq!((heard[1].what.as_str(), heard[1].stage.as_str()), ("handshake_failed", "handshake"), "{}", heard[1].line());
    assert_eq!(requests.load(Ordering::SeqCst), 1, "the listener read one request: the right dial's");
}

/// A call is dialed to the callee's KEY. A sentinel S, a node D that serves calls, a node B that advertises D's
/// address, and a node A. B and A join through S, so A holds B's descriptor with D's address. A calls B: D answers
/// the TCP connection but does not hold B's key, so the handshake fails. No session, no advert, no request: D learns
/// nothing of the call. The callee is lost and removed. A's call to D itself is answered as before.
#[test]
fn a_call_dialed_to_another_nodes_address_reaches_nobody() {
    let s = node(64, PeerType::Sentinel, |c| c.sentinels.clear(), NodeOptions::default()).expect("S is made");
    wait_for(&s, "listening on");
    let s_port: i64 = s.at.rsplit(':').next().unwrap().parse().unwrap();
    let s_key = s.node.public_key().to_vec();
    let joins = |c: &mut TempusConfig| {
        c.sentinels = vec![Sentinel { host: "127.0.0.1".into(), port: s_port, key: s_key.clone() }];
        c.whitelist = vec![s_key.clone()];
    };
    let d = node(32, PeerType::Edge, |c| {
        b_config(c);
        joins(c);
    }, serving_options()).expect("D is made");
    wait_for(&d, "join: done");
    let b = node_advertising(96, PeerType::Edge, Some(d.at.clone()), joins, NodeOptions::default()).expect("B is made");
    wait_for(&b, "join: done");
    let b_id = b.node.peer_id().to_vec();
    let a = node(160, PeerType::Edge, joins, NodeOptions::default()).expect("A is made");
    wait_for(&a, "join: done");
    let bd = a.node.peers(PeerType::Edge, 8).into_iter().find(|p| p.id == b_id).expect("A holds B");
    assert_eq!(bd.addr, d.at.as_bytes().to_vec(), "B's descriptor names D's address");
    let (a8, b8) = (tempus::crypto::hex(&a.node.peer_id()[..8]), tempus::crypto::hex(&b_id[..4]));
    a.node.call(PeerType::Edge, &bd, call_frame("call", b"x1", "demo", "add", &[1, 2]).unwrap(), 1);
    match event(&a, |e| matches!(e, NodeEvent::CallAnswered { .. } | NodeEvent::CallClosed { .. })) {
        NodeEvent::CallClosed { tag, why, removed } => assert_eq!((tag, why.as_str(), removed), (1, "connect_failed", true)),
        other => panic!("the call dialed to another node's address: {:?}", other),
    }
    wait_for(&a, &format!("call: {} closed, connect_failed d", b8));
    wait_for(&a, &format!("call: {} is removed from the tempus_edge store", b8));
    assert!(!a.node.peers(PeerType::Edge, 8).iter().any(|p| p.id == b_id), "B is gone from A's store");
    wait_for(&d, "[tempus audit] pq_refused peer=- ");
    std::thread::sleep(Duration::from_millis(300));
    while let Ok(e) = d.events.try_recv() {
        assert!(!matches!(e, NodeEvent::Served(_)), "the node that answered was handed the request: {:?}", e);
    }
    let d_lines = d.lines.lock().unwrap().join("\n");
    assert!(!d_lines.contains("bridge_"), "the node at the address admitted no call and kept no score:\n{}", d_lines);
    assert!(!d_lines.contains(&format!("admitted peer={}", a8)), "the node at the address did not admit the caller:\n{}", d_lines);
    // the call to the node that is at its own address is unchanged
    let dd = Descriptor { id: d.node.peer_id().to_vec(), public_key: d.node.public_key().to_vec(), addr: d.at.as_bytes().to_vec(), token: d.token.clone() };
    a.node.call(PeerType::Edge, &dd, call_frame("call", b"x2", "demo", "add", &[2, 3]).unwrap(), 2);
    match event(&a, |e| matches!(e, NodeEvent::CallAnswered { .. } | NodeEvent::CallClosed { .. })) {
        NodeEvent::CallAnswered { tag, body } => {
            assert_eq!(tag, 2);
            assert_eq!(frames::result_value(&frames::read_any(&body, 3).unwrap(), b"x2").unwrap(), &Term::Int(5));
        }
        other => panic!("the call to the right node was not answered: {:?}", other),
    }
    assert_eq!(served(&d).mfa, "demo:add/2", "the right node's application is handed the call");
    // a descriptor whose id is not the SHA-512 of its key: the holder of the key answers, and the call is closed
    // before the request, "not the expected peer"
    let mut odd = dd.clone();
    odd.id = b_id.clone();
    a.node.call(PeerType::Edge, &odd, call_frame("call", b"x3", "demo", "add", &[2, 3]).unwrap(), 3);
    match event(&a, |e| matches!(e, NodeEvent::CallAnswered { .. } | NodeEvent::CallClosed { .. })) {
        NodeEvent::CallClosed { tag, why, removed } => assert_eq!((tag, why.as_str(), removed), (3, "not the expected peer", true)),
        other => panic!("the call to a descriptor whose id is another peer's: {:?}", other),
    }
    for n in [&a, &b, &d, &s] {
        n.node.stop();
    }
}
