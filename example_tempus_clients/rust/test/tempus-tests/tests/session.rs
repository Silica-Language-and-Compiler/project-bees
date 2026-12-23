// The session and the client half over real connections on 127.0.0.1, ports the system assigns: the PQNoise session
// on its own (both positions, a stream longer than one sealed message, every refusal of the handshake), and the
// extension's dial against its Listener: admission both ways and every request kind, each refusal cause, key_rotated
// in both directions, the channel binding, the whitelist rule, a peer that stays silent, an address nobody listens on.
// No Silica program and no other language runs here (the trials do that); keys and tokens are TEST ONLY, from fixed
// seeds.
use std::io::Write;
use std::net::{TcpListener, TcpStream};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};
use tempus::admission::{Identity, Outcome, Verifier};
use tempus::client::{dial, dial_with_advert, DialOptions};
use tempus::crypto::hex;
use tempus::etf::Term;
use tempus::frames::{self, Entry, Frame};
use tempus::listener::{standard_answer, Answer, ListenOptions, Listener, Request};
use tempus::pqnoise::{initiate, respond, Failed, Session, PROLOGUE};
use tempus_testing::{fixture_identity, fixture_kem, fixture_key};

fn soon() -> Instant {
    Instant::now() + Duration::from_secs(5)
}

/// A connected pair on 127.0.0.1: (the dialing end, the accepted end).
fn pair() -> (TcpStream, TcpStream) {
    let l = TcpListener::bind("127.0.0.1:0").expect("the system assigns a port");
    let a = TcpStream::connect(l.local_addr().unwrap()).expect("connected");
    let (b, _) = l.accept().expect("accepted");
    (a, b)
}

/// The responder's side of a handshake on a thread: what `respond` and then `confirm` gave.
fn responding(stream: TcpStream, first: u8, prologue: &'static [u8]) -> thread::JoinHandle<Result<Session, Failed>> {
    thread::spawn(move || {
        let mut s = respond(stream, &fixture_kem(first), &[], soon(), prologue)?;
        assert!(!s.confirmed(), "a responder does not know its peer when it has read message 1");
        s.confirm()?;
        Ok(s)
    })
}

#[test]
fn the_session_in_both_positions() {
    let (a, b) = pair();
    let listener = responding(b, 32, PROLOGUE);
    let me = fixture_kem(64);
    let mut s = initiate(a, &me, fixture_kem(32).public(), b"the token", soon(), PROLOGUE).expect("the handshake");
    assert!(s.confirmed(), "an initiator knows its peer when it has read message 2");
    assert_eq!(s.peer(), fixture_kem(32).public());
    assert_eq!(s.payload(), b"", "message 2 carries nothing");
    // the initiator speaks first: its first sealed message makes its key the peer's
    s.write(b"hello").unwrap();
    let mut r = listener.join().unwrap().expect("the responder's handshake");
    assert!(r.confirmed());
    assert_eq!(r.peer(), me.public(), "the key message 1 carried");
    assert_eq!(r.payload(), b"the token", "the payload of message 1");
    assert_eq!(r.read(5).unwrap(), b"hello");
    // the plaintexts of one direction are one stream: 200000 bytes go as four sealed messages and are read in pieces
    let big: Vec<u8> = (0..200000u32).map(|i| (i % 251) as u8).collect();
    let sent = big.clone();
    let writer = thread::spawn(move || {
        r.write(&sent).unwrap();
        r.write(b"").unwrap();
        r.write(b"end").unwrap();
        r
    });
    assert_eq!(s.read(1).unwrap(), &big[..1]);
    assert_eq!(s.read(70000).unwrap(), &big[1..70001]);
    assert_eq!(s.read(129999).unwrap(), &big[70001..]);
    assert_eq!(s.read_some().unwrap(), b"", "an empty sealed message is an empty piece");
    assert_eq!(s.read_some().unwrap(), b"end");
    let r = writer.join().unwrap();
    // the peer closes: a stream cut short is seen as one
    drop(r);
    assert!(matches!(s.read(1), Err(Failed::Closed(_))));
}

#[test]
fn the_handshake_refusals() {
    let me = fixture_kem(64);
    let responder_key = fixture_kem(32);
    // the listener's address dialed with another peer's key: the listener cannot open message 1, and the dialer sees
    // the close where message 2 was due
    let (a, b) = pair();
    let listener = responding(b, 32, PROLOGUE);
    let out = initiate(a, &me, fixture_kem(128).public(), b"t", soon(), PROLOGUE);
    assert!(matches!(out, Err(Failed::Closed(_))), "dialed with another key: {:?}", out.err());
    assert_eq!(listener.join().unwrap().err(), Some(Failed::Refused("a sealed message did not open".into())));
    // another prologue: both ends must hold the same one
    let (a, b) = pair();
    let listener = responding(b, 32, PROLOGUE);
    assert!(matches!(initiate(a, &me, responder_key.public(), b"t", soon(), b"tempus/1"), Err(Failed::Closed(_))));
    assert_eq!(listener.join().unwrap().err(), Some(Failed::Refused("a sealed message did not open".into())));
    let (a, b) = pair();
    let listener = responding(b, 32, b"tempus/3");
    assert!(initiate(a, &me, responder_key.public(), b"t", soon(), PROLOGUE).is_err());
    assert!(listener.join().unwrap().is_err());
    // bytes that are no handshake message: a link frame too short to be message 1
    let (mut a, b) = pair();
    let listener = responding(b, 32, PROLOGUE);
    a.write_all(&[0, 5, b'h', b'e', b'l', b'l', b'o']).unwrap();
    assert_eq!(listener.join().unwrap().err(), Some(Failed::Refused("a handshake message is too short".into())));
    // a first sealed message that does not open: the handshake completed, and the key of message 1 stays a claim
    let (a, b) = pair();
    let listener = responding(b, 32, PROLOGUE);
    let s = initiate(a, &me, responder_key.public(), b"t", soon(), PROLOGUE).expect("the handshake");
    let mut raw = s.stream();
    raw.write_all(&[0, 20]).unwrap();
    raw.write_all(&[7u8; 20]).unwrap();
    assert_eq!(listener.join().unwrap().err(), Some(Failed::Refused("a sealed message did not open".into())));
    // a dialer that completes the handshake and then says nothing: the listener's bound passes
    let (a, b) = pair();
    let listener = thread::spawn(move || {
        let mut s = respond(b, &fixture_kem(32), &[], Instant::now() + Duration::from_millis(400), PROLOGUE)?;
        s.confirm()
    });
    let _silent = initiate(a, &me, responder_key.public(), b"t", soon(), PROLOGUE).expect("the handshake");
    assert_eq!(listener.join().unwrap().err(), Some(Failed::Timeout));
    // a peer that sends nothing at all: the dialer's bound passes
    let (a, _b) = pair();
    assert_eq!(initiate(a, &me, responder_key.public(), b"t", Instant::now() + Duration::from_millis(300), PROLOGUE).err(), Some(Failed::Timeout));
    // a key that is not 1568 bytes is refused before a byte is written
    let (a, _b) = pair();
    assert_eq!(initiate(a, &me, &responder_key.public()[..1567], b"t", soon(), PROLOGUE).err(),
               Some(Failed::Refused("not an ML-KEM-1024 encapsulation key".into())));
    // a message 2 cut short
    let (a, mut b) = pair();
    let cut = thread::spawn(move || {
        let mut head = [0u8; 2];
        std::io::Read::read_exact(&mut b, &mut head).unwrap();
        let mut msg = vec![0u8; u16::from_be_bytes(head) as usize];
        std::io::Read::read_exact(&mut b, &mut msg).unwrap();
        b.write_all(&[0, 3, 1, 2, 3]).unwrap();
        b
    });
    assert_eq!(initiate(a, &me, responder_key.public(), b"t", soon(), PROLOGUE).err(), Some(Failed::Refused("a handshake message is too short".into())));
    drop(cut.join().unwrap());
}

// ---------------------------------------------------------------- dial against the Listener
const DEAD: &str = "127.0.0.1:1";

fn who(first: u8, typ: &str, exp: i64) -> Identity {
    fixture_identity(first, typ, 1000, exp, Some(DEAD), "k1", None).unwrap()
}

fn verifier(now: i64, kid: &str, whitelist: Option<Vec<Vec<u8>>>) -> Verifier {
    Verifier::new(fixture_key(0).public().to_vec(), kid.as_bytes().to_vec(), Arc::new(move || now), 10, whitelist)
}

fn options(length: usize) -> DialOptions {
    DialOptions { timeout: Duration::from_secs(5), shuffle_length: length, verify_entries: true }
}

struct Listening {
    listener: Listener,
    at: String,
    key: Vec<u8>,
}

/// A Listener under `identity` whose handler is `handler`; shuffle length `length`, a bound of `seconds` per connection.
fn listen(identity: Identity, v: Verifier, length: usize, seconds: f64, handler: Box<dyn Fn(&Request) -> Answer + Send + Sync>) -> Listening {
    let key = identity.public_key().to_vec();
    let lo = ListenOptions { host: "127.0.0.1".into(), port: 0, timeout: Duration::from_secs_f64(seconds), shuffle_length: length, verify_entries: true,
                             on_outcome: None };
    let mut listener = Listener::new(identity, v, lo, handler).expect("the listener is made");
    listener.start();
    let at = listener.address().to_string();
    Listening { listener, at, key }
}

impl Listening {
    fn outcome(&self, index: usize) -> Outcome {
        self.listener.outcomes(index + 1, Duration::from_secs(8)).into_iter().nth(index).expect("the connection ended")
    }
}

fn id8(i: &Identity) -> String {
    hex(&i.peer_id()[..8])
}

#[test]
fn admission_both_ways_and_every_request() {
    let (me, peer, third) = (who(64, "tempus_edge", 2000), who(160, "tempus_edge", 2000), who(128, "tempus_edge", 2000));
    let held = vec![third.entry(3).unwrap(), who(192, "tempus_edge", 2000).entry(5).unwrap()];
    let answers = held.clone();
    let seen: Arc<Mutex<Vec<Vec<u8>>>> = Arc::new(Mutex::new(Vec::new()));
    let bodies = seen.clone();
    let l = listen(peer.clone(), verifier(1500, "k1", Some(vec![])), 3, 5.0, Box::new(move |rq| {
        bodies.lock().unwrap().push(rq.body.clone());
        match &rq.frame {
            Frame::Other { kind, .. } if kind == "call" => Answer::Reply(frames::result_frame(b"1", &Term::Int(42)).unwrap()),
            _ => standard_answer(rq, &|store| if store == "tempus_edge" { answers.clone() } else { Vec::new() }),
        }
    }));
    let v = verifier(1500, "k1", Some(vec![]));
    let (p8, m8) = (id8(&peer), id8(&me));
    let ids = |entries: &[Entry]| entries.iter().map(|e| format!("{}:{}", e.age, hex(&e.d.id[..8]))).collect::<Vec<_>>().join(",");
    // a sample
    let ask = frames::sample("tempus_edge", 2).unwrap();
    let out = dial(&l.at, &l.key, &me, &v, &ask, options(3));
    assert_eq!(out.line(), format!("reply sample_reply entries=[{}] store=tempus_edge peer={} typ=tempus_edge", ids(&held), p8));
    assert_eq!(out.body, frames::sample_reply("tempus_edge", &held).unwrap(), "the reply's bytes");
    assert_eq!(l.outcome(0).line(), format!("served sample n=2 store=tempus_edge sent=reply peer={} typ=tempus_edge", m8));
    assert_eq!(seen.lock().unwrap()[0], ask, "the request arrives as the bytes that were sent");
    // a sample of 1: at most the n asked for
    let out = dial(&l.at, &l.key, &me, &v, &frames::sample("tempus_edge", 1).unwrap(), options(3));
    assert_eq!(out.line(), format!("reply sample_reply entries=[{}] store=tempus_edge peer={} typ=tempus_edge", ids(&held[..1]), p8));
    // a shuffle: this peer's own entry at age 0
    let out = dial(&l.at, &l.key, &me, &v, &frames::shuffle("tempus_edge", &[me.entry(0).unwrap()]).unwrap(), options(3));
    assert_eq!(out.line(), format!("reply shuffle_reply entries=[{}] store=tempus_edge peer={} typ=tempus_edge", ids(&held), p8));
    assert_eq!(l.outcome(2).line(), format!("served shuffle entries=[0:{}] store=tempus_edge sent=reply peer={} typ=tempus_edge", m8, m8));
    // a sample of a store the listener holds nothing for
    let out = dial(&l.at, &l.key, &me, &v, &frames::sample("tempus_bridge", 2).unwrap(), options(3));
    assert_eq!(out.line(), format!("reply sample_reply entries=[] store=tempus_bridge peer={} typ=tempus_edge", p8));
    // a call, answered with a result for its req_id
    let out = dial(&l.at, &l.key, &me, &v, &frames::call_frame("call", b"1", "m", "f", &[2, 40]).unwrap(), options(3));
    assert_eq!(out.line(), format!("reply result req_id=31 value=42 ver=1 peer={} typ=tempus_edge", p8));
    // a cast has no reply: the outcome is the close
    let out = dial(&l.at, &l.key, &me, &v, &frames::call_frame("cast", b"1", "m", "f", &[]).unwrap(), options(3));
    assert_eq!(out.line(), format!("closed at=reply peer={} typ=tempus_edge", p8));
    assert_eq!(l.outcome(5).line(), format!("served cast a=0 args=[] f=f m=m opts={{}} req_id=31 ver=1 sent=close peer={} typ=tempus_edge", m8));
    // the lines hold nothing of the wall clock: the same request again gives the same line
    let again = dial(&l.at, &l.key, &me, &v, &ask, options(3));
    assert_eq!(again.line(), format!("reply sample_reply entries=[{}] store=tempus_edge peer={} typ=tempus_edge", ids(&held), p8));
    // the connections were served in accept order
    let all = l.listener.outcomes(7, Duration::from_secs(8));
    assert_eq!(all.iter().map(|o| o.what.as_str()).collect::<Vec<_>>(), vec!["served"; 7]);
    l.listener.stop();
}

#[test]
fn a_frame_larger_than_one_sealed_message() {
    // an entry carries an ML-KEM-1024 key and an ML-DSA-87 signature, about 6.3 KB: twelve are above the 65519 bytes
    // of one sealed message, in the request and in the reply
    let (me, peer) = (who(64, "tempus_edge", 2000), who(160, "tempus_edge", 2000));
    let many: Vec<Entry> = (0..12u8).map(|i| who(176 + i, "tempus_edge", 2000).entry(i as i64).unwrap()).collect();
    let request = frames::shuffle("tempus_edge", &many).unwrap();
    assert!(request.len() > 65519, "the request is {} bytes", request.len());
    let back = many.clone();
    let l = listen(peer, verifier(1500, "k1", None), 16, 5.0, Box::new(move |rq| standard_answer(rq, &|_| back.clone())));
    let out = dial(&l.at, &l.key, &me, &verifier(1500, "k1", None), &request, options(16));
    match (&out.frame, out.what.as_str()) {
        (Some(Frame::ShuffleReply { entries, .. }), "reply") => assert_eq!(entries, &many),
        _ => panic!("the reply: {}", out.line()),
    }
    match l.outcome(0).frame {
        Some(Frame::Shuffle { entries, .. }) => assert_eq!(entries, many, "the listener read every entry"),
        other => panic!("the listener read: {:?}", other),
    }
    l.listener.stop();
}

#[test]
fn each_refusal_cause_and_key_rotated() {
    let (peer, third) = (who(160, "tempus_edge", 2000), who(128, "tempus_edge", 2000));
    let l = listen(peer.clone(), verifier(1500, "k1", Some(vec![])), 3, 5.0, Box::new(|rq| standard_answer(rq, &|_| Vec::new())));
    let v = verifier(1500, "k1", Some(vec![]));
    let ask = frames::sample("tempus_edge", 2).unwrap();
    let p = format!(" peer={} typ=tempus_edge", id8(&peer));
    let other = fixture_key(96);
    // what the listening verifier refuses of a dialer: the dialer sees a close where the reply was due, and the reason
    // is the listener's own
    let cases: Vec<(&str, Identity, &str)> = vec![
        ("an expired token", who(64, "tempus_edge", 1400), "the token has expired"),
        ("a token that is not valid yet", fixture_identity(64, "tempus_edge", 1800, 2000, Some(DEAD), "k1", None).unwrap(), "the token is not valid yet"),
        ("a token another key signed", fixture_identity(64, "tempus_edge", 1000, 2000, Some(DEAD), "k1", Some(&other)).unwrap(), "the signature does not verify"),
        ("a sentinel token with a peer id that is not in the whitelist", who(64, "tempus_sentinel", 2000),
         "a tempus_bridge or tempus_sentinel token with a peer id that is not in the tempus whitelist"),
    ];
    let mut n = 0;
    for (label, dialer, why) in cases {
        let out = dial(&l.at, &l.key, &dialer, &v, &ask, options(3));
        assert_eq!(out.line(), format!("closed at=reply{}", p), "{}", label);
        assert_eq!(l.outcome(n).line(), format!("refused at=advert peer={} reason=\"{}\"", id8(&dialer), why), "{}", label);
        n += 1;
    }
    // a token for another key: the dialer presents its own key with a token whose sub is the third peer's
    let mut wrong_sub = who(64, "tempus_edge", 2000);
    wrong_sub.token = third.token.clone();
    dial(&l.at, &l.key, &wrong_sub, &v, &ask, options(3));
    assert_eq!(l.outcome(n).line(), format!("refused at=advert peer={} reason=\"sub is not the peer's key\"", id8(&wrong_sub)));
    n += 1;
    // the channel binding: a dialer that holds one key presents the descriptor and the token of another
    let me = who(64, "tempus_edge", 2000);
    let out = dial_with_advert(&l.at, &l.key, &me, &third.descriptor(None).unwrap(), &v, &ask, options(3));
    assert_eq!(out.line(), format!("closed at=reply{}", p));
    assert_eq!(l.outcome(n).line(), format!("refused at=advert peer={} reason=\"the advert's pub is not the key of the handshake\"", id8(&third)));
    n += 1;
    // an id that is not the SHA-512 of pub
    let mut claimed = me.descriptor(None).unwrap();
    claimed.id = third.peer_id();
    dial_with_advert(&l.at, &l.key, &me, &claimed, &v, &ask, options(3));
    assert_eq!(l.outcome(n).line(), format!("refused at=advert peer={} reason=\"id is not the SHA-512 of pub\"", id8(&third)));
    n += 1;
    // a request the listener refuses: an entry another key signed, beside a good one; an entry of another type
    let forged = fixture_identity(128, "tempus_edge", 1000, 2000, Some(DEAD), "k1", Some(&other)).unwrap();
    let out = dial(&l.at, &l.key, &me, &v, &frames::shuffle("tempus_edge", &[me.entry(0).unwrap(), forged.entry(2).unwrap()]).unwrap(), options(3));
    assert_eq!(out.line(), format!("closed at=reply{}", p));
    assert_eq!(l.outcome(n).line(), format!("refused at=request peer={} typ=tempus_edge reason=\"an entry does not verify: the signature does not verify\"", id8(&me)));
    n += 1;
    dial(&l.at, &l.key, &me, &v, &frames::shuffle("tempus_bridge", &[me.entry(0).unwrap()]).unwrap(), options(3));
    assert_eq!(l.outcome(n).line(), format!("refused at=request peer={} typ=tempus_edge reason=\"an entry does not verify: the entry's typ is not the store's\"", id8(&me)));
    n += 1;
    // key_rotated, dialing: this side's token is under a kid the listener does not take; the listener says so with
    // the one frame, which arrives where the reply was due
    let old = fixture_identity(64, "tempus_edge", 1000, 2000, Some(DEAD), "k0", Some(&other)).unwrap();
    let out = dial(&l.at, &l.key, &old, &v, &ask, options(3));
    assert_eq!(out.line(), format!("key_rotated at=reply kid=6b31{}", p));
    assert_eq!(l.outcome(n).line(), format!("refused at=advert peer={} reason=\"key_rotated\"", id8(&old)));
    // the dialing verifier refuses a listener: its clock is past the listener's token; it holds another kid
    let out = dial(&l.at, &l.key, &me, &verifier(2600, "k1", Some(vec![])), &ask, options(3));
    assert_eq!(out.line(), format!("refused at=advert peer={} reason=\"the token has expired\"", id8(&peer)));
    n += 2;
    let out = dial(&l.at, &l.key, &me, &verifier(1500, "k9", Some(vec![])), &ask, options(3));
    assert_eq!(out.line(), format!("refused at=advert peer={} reason=\"key_rotated\"", id8(&peer)));
    // key_rotated, listening: the frame arrives where the request was due
    assert_eq!(l.outcome(n).line(), format!("key_rotated at=request kid=6b39 peer={} typ=tempus_edge", id8(&me)));
    l.listener.stop();
}

#[test]
fn the_whitelist_rule_on_a_connection_and_a_reply_that_is_refused() {
    let me = who(64, "tempus_edge", 2000);
    let sentinel = who(128, "tempus_sentinel", 3000);
    let third = who(192, "tempus_edge", 2000);
    let forged = fixture_identity(192, "tempus_edge", 1000, 2000, Some(DEAD), "k1", Some(&fixture_key(96))).unwrap();
    let replies: Vec<Vec<u8>> = vec![
        frames::sample_reply("tempus_edge", &[third.entry(1).unwrap()]).unwrap(),
        frames::sample_reply("tempus_edge", &[third.entry(1).unwrap()]).unwrap(),
        frames::sample_reply("tempus_edge", &[third.entry(1).unwrap(), forged.entry(2).unwrap()]).unwrap(),
        frames::sample_reply("tempus_bridge", &[]).unwrap(),
        frames::shuffle_reply("tempus_edge", &[]).unwrap(),
        frames::done().unwrap(),
        frames::sample_reply("tempus_edge", &[third.entry(1).unwrap(), third.entry(2).unwrap(), third.entry(3).unwrap()]).unwrap(),
        b"hello".to_vec(),
        frames::result_frame(b"2", &Term::Int(1)).unwrap(),
    ];
    let l = listen(sentinel.clone(), verifier(1500, "k1", None), 3, 5.0, Box::new(move |rq| Answer::Reply(replies[rq.index].clone())));
    let ask = frames::sample("tempus_edge", 2).unwrap();
    let s8 = id8(&sentinel);
    let p = format!(" peer={} typ=tempus_sentinel", s8);
    // a sentinel is admitted only when its peer id is in this side's whitelist
    let listed = verifier(1500, "k1", Some(vec![sentinel.peer_id()]));
    let out = dial(&l.at, &l.key, &me, &listed, &ask, options(3));
    assert_eq!(out.line(), format!("reply sample_reply entries=[1:{}] store=tempus_edge{}", id8(&third), p));
    let out = dial(&l.at, &l.key, &me, &verifier(1500, "k1", Some(vec![])), &ask, options(3));
    assert_eq!(out.line(), format!("refused at=advert peer={} reason=\"a tempus_bridge or tempus_sentinel token with a peer id that is not in the tempus whitelist\"", s8));
    // a reply must be the reply of its request, and every entry of it must verify
    let refused = |request: &[u8], why: &str| {
        let out = dial(&l.at, &l.key, &me, &listed, request, options(3));
        assert_eq!(out.line(), format!("refused at=reply{} reason=\"{}\"", p, why));
    };
    refused(&ask, "an entry does not verify: the signature does not verify");
    refused(&ask, "the reply is for another store than the request");
    refused(&ask, "shuffle_reply where sample_reply was due");
    refused(&ask, "done where sample_reply was due");
    refused(&ask, "more entries than the sample asked for");
    refused(&ask, "bad_version");
    refused(&frames::call_frame("call", b"1", "m", "f", &[]).unwrap(), "the result is not for this call's req_id");
    l.listener.stop();
}

#[test]
fn silence_and_an_address_nobody_listens_on() {
    let me = who(64, "tempus_edge", 2000);
    let v = verifier(1500, "k1", None);
    let ask = frames::sample("tempus_edge", 2).unwrap();
    let short = || DialOptions { timeout: Duration::from_millis(600), shuffle_length: 3, verify_entries: true };
    // a listener that accepts the connection and says nothing: the dialer's one bound passes in the handshake
    let quiet = TcpListener::bind("127.0.0.1:0").unwrap();
    let at = quiet.local_addr().unwrap().to_string();
    let out = dial(&at, fixture_kem(160).public(), &me, &v, &ask, short());
    assert_eq!(out.line(), "timeout at=handshake");
    // a listener that is admitted and never answers: the bound passes where the reply was due
    let peer = who(160, "tempus_edge", 2000);
    let l = listen(peer.clone(), verifier(1500, "k1", None), 3, 5.0, Box::new(|_| {
        thread::sleep(Duration::from_millis(1500));
        Answer::Close
    }));
    let out = dial(&l.at, &l.key, &me, &v, &ask, short());
    assert_eq!(out.line(), format!("timeout at=reply peer={} typ=tempus_edge", id8(&peer)));
    l.listener.stop();
    // a dialer that connects and says nothing: the listener's bound passes in the handshake
    let l = listen(peer.clone(), verifier(1500, "k1", None), 3, 0.4, Box::new(|_| Answer::Close));
    let idle = TcpStream::connect(&l.at).unwrap();
    assert_eq!(l.outcome(0).line(), "timeout at=handshake");
    drop(idle);
    // a dialer that sends bytes that are no handshake
    let mut noise = TcpStream::connect(&l.at).unwrap();
    noise.write_all(b"GET / HTTP/1.1\r\n\r\n").unwrap();
    let got = l.outcome(1);
    assert!(got.what == "handshake_failed" || got.what == "timeout", "{}", got.line());
    assert_eq!(got.stage, "handshake");
    l.listener.stop();
    // an address nobody listens on, and what cannot be dialed at all
    let free = TcpListener::bind("127.0.0.1:0").unwrap().local_addr().unwrap().to_string();
    assert_eq!(dial(&free, fixture_kem(160).public(), &me, &v, &ask, short()).line(), "unreachable at=handshake");
    assert_eq!(dial("nowhere", fixture_kem(160).public(), &me, &v, &ask, short()).line(),
               "unreachable at=handshake reason=\"the address, the identity or the request cannot be used\"");
    assert_eq!(dial(&free, &[1, 2, 3], &me, &v, &ask, short()).line(), "unreachable at=handshake reason=\"the peer's key is not 1568 bytes\"");
}
