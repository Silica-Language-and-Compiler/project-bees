// The Term profile of the codec (the Silica codec's terms), the same checks and the same bytes as block B of the
// Swift example's tests (example_tempus_clients/swift/test/tempus-client-tests/main.swift). Each byte string is what
// term_to_binary/1 writes for the term. The Tempus profile must still neither write nor read anything outside
// tempus/1, and the Trust profile, which TRUST's frames use, nothing outside TRUST's subset
// (src/trust/bees_trust_frame.silica, skip_tag).
use std::collections::BTreeMap;
use tempus::crypto::{hex, unhex};
use tempus::etf::{etf_decode, etf_decode_as, etf_encode, etf_encode_as, Profile, Term};
use tempus::frames::{call_frame_terms, read_any, read_body, result_frame, Frame};

fn h(s: &str) -> Vec<u8> {
    unhex(s).unwrap()
}

fn int(n: i64) -> Term {
    Term::Int(n)
}

fn refusal(bytes: &[u8], profile: Profile) -> String {
    etf_decode_as(bytes, profile).unwrap_err().0
}

fn big_one_bsl_64(negative: bool) -> Term {
    Term::BigInt { negative, magnitude: vec![0, 0, 0, 0, 0, 0, 0, 0, 1] }
}

#[test]
fn terms_both_ways() {
    let terms: Vec<(&str, Term, String)> = vec![
        ("{1,true}", Term::Tuple(vec![int(1), Term::atom("true")]), "8368026101770474727565".into()),
        ("{}", Term::Tuple(vec![]), "836800".into()),
        ("1.5", Term::Float(1.5), "83463ff8000000000000".into()),
        ("-0.25", Term::Float(-0.25), "8346bfd0000000000000".into()),
        ("[1,2,3]", Term::List(vec![int(1), int(2), int(3)]), "836b0003010203".into()),
        ("[1,256]", Term::List(vec![int(1), int(256)]), "836c00000002610162000001006a".into()),
        ("[1|2]", Term::ImproperList { items: vec![int(1)], tail: Box::new(int(2)) }, "836c0000000161016102".into()),
        ("#{1 => a}", Term::Pairs(vec![(int(1), Term::atom("a"))]), "8374000000016101770161".into()),
        ("#{a => 1}", Term::map(vec![("a", int(1))]), "8374000000017701616101".into()),
        ("1 bsl 64", big_one_bsl_64(false), "836e0900000000000000000001".into()),
        ("-(1 bsl 64)", big_one_bsl_64(true), "836e0901000000000000000001".into()),
        ("<<1:3>>", Term::BitString { bytes: vec![0x20], bits: 3 }, "834d000000010320".into()),
        ("<<\"hi\">>", Term::binary(b"hi"), "836d000000026869".into()),
        ("{ok,[{x,2.0}]}",
         Term::Tuple(vec![Term::atom("ok"), Term::List(vec![Term::Tuple(vec![Term::atom("x"), Term::Float(2.0)])])]),
         format!("{}{}", "83680277026f6b6c000000016802770178464000000000000000", "6a")),
    ];
    for (what, t, want) in &terms {
        assert_eq!(&hex(&etf_encode_as(t, Profile::Term).unwrap()), want, "the term {}", what);
        assert_eq!(&etf_decode_as(&h(want), Profile::Term).unwrap(), t, "the term {} read back", what);
    }
}

#[test]
fn other_encodings_of_the_same_value() {
    let mut latin1 = vec![0x83, 0x64, 0, 2];
    latin1.extend_from_slice(b"ab");
    assert_eq!(etf_decode_as(&latin1, Profile::Term).unwrap(), Term::atom("ab"), "a Latin-1 atom");
    assert_eq!(etf_decode_as(&[0x83, 0x73, 1, 0xE9], Profile::Term).unwrap(), Term::atom("\u{E9}"), "a small Latin-1 atom");
    assert_eq!(etf_decode_as(&h("836c00000002610161026a"), Profile::Term).unwrap(), Term::List(vec![int(1), int(2)]),
               "a list of bytes as LIST_EXT");
    assert_eq!(etf_decode_as(&[0x83, 0x6b, 0, 0], Profile::Term).unwrap(), Term::List(vec![]), "STRING_EXT of length 0 is nil");
    assert_eq!(etf_decode_as(&h("836e02000001"), Profile::Term).unwrap(), int(256), "a big integer that fits is an integer");
    assert_eq!(etf_decode_as(&h("836f0000000900000000000000000001"), Profile::Term).unwrap(), big_one_bsl_64(false),
               "LARGE_BIG_EXT");
    assert_eq!(etf_decode_as(&h("834d0000000108ff"), Profile::Term).unwrap(), Term::Binary(vec![0xFF]),
               "a bit string of 8 bits is a binary");
    assert_eq!(etf_decode_as(&h("834d00000001033f"), Profile::Term).unwrap(), Term::BitString { bytes: vec![0x20], bits: 3 },
               "the unused bits of a bit string are cleared");
    assert_eq!(etf_decode_as(&h("83690000000261016102"), Profile::Term).unwrap(), Term::Tuple(vec![int(1), int(2)]),
               "LARGE_TUPLE_EXT");
    let big = Term::Tuple((0..256).map(|_| int(0)).collect());
    assert_eq!(etf_encode_as(&big, Profile::Term).unwrap()[..6].to_vec(), vec![0x83u8, 0x69, 0, 0, 1, 0],
               "a tuple of 256 is LARGE_TUPLE_EXT");
}

#[test]
fn carried_terms() {
    let pid = h(&format!("8358{}{}{}{}", "7703614062", "00000001", "00000000", "00000000"));
    assert_eq!(etf_decode_as(&pid, Profile::Term).unwrap(), Term::Opaque(pid[1..].to_vec()), "a pid is carried");
    assert_eq!(etf_encode_as(&Term::Opaque(pid[1..].to_vec()), Profile::Term).unwrap(), pid, "a carried pid is written unchanged");
    let reference = h("835a000177036140620000000100000002");
    assert_eq!(etf_decode_as(&reference, Profile::Term).unwrap(), Term::Opaque(reference[1..].to_vec()), "a reference is carried");
    let export = h("837177016d7701666102");
    assert_eq!(etf_decode_as(&export, Profile::Term).unwrap(), Term::Opaque(export[1..].to_vec()), "an export fun is carried");
    assert!(etf_encode_as(&Term::Opaque(vec![0x58, 0x77]), Profile::Term).is_err(), "bytes that are not one carried term are not written");
}

#[test]
fn term_profile_refusals() {
    let bad = [
        ("8374000000026101610161016102".to_string(), "duplicate_field"),
        (format!("{}{}", "83740000000268016101610168016101", "6102"), "duplicate_field"),
        ("83467ff0000000000000".to_string(), "bad_tag"),
        ("8363".to_string(), "unsupported"),
        ("8350".to_string(), "unsupported"),
        ("834d000000010920".to_string(), "out_of_range"),
        ("836e010201".to_string(), "bad_tag"),
        ("836802".to_string(), "truncated"),
    ];
    for (bytes, why) in &bad {
        assert_eq!(refusal(&h(bytes), Profile::Term), *why, "the Term reader refuses {}", bytes);
    }
    let mut deep = vec![0x83];
    for _ in 0..65 {
        deep.extend_from_slice(&[0x68, 1]);
    }
    deep.push(0x6a);
    assert_eq!(refusal(&deep, Profile::Term), "too_deep", "nested deeper than 64");
    assert!(etf_encode_as(&Term::Pairs(vec![(int(1), int(1)), (int(1), int(2))]), Profile::Term).is_err(), "a key twice is not written");
    assert!(etf_encode_as(&Term::Float(f64::INFINITY), Profile::Term).is_err(), "a float that is not finite is not written");
    let list_tail = Term::ImproperList { items: vec![int(1)], tail: Box::new(Term::List(vec![int(2)])) };
    assert!(etf_encode_as(&list_tail, Profile::Term).is_err(), "an improper list with a list tail is not written");
}

#[test]
fn tempus_profile_unchanged() {
    assert!(etf_encode(&Term::Tuple(vec![int(1), int(2)])).is_err(), "a tuple has no tempus/1 form");
    assert!(etf_encode(&Term::Float(1.5)).is_err(), "a float has no tempus/1 form");
    assert_eq!(etf_decode(&h("83463ff8000000000000")).unwrap_err().0, "bad_tag", "the tempus/1 reader refuses a float");
    assert_eq!(etf_decode(&h("836b0003010203")).unwrap_err().0, "bad_tag", "the tempus/1 reader refuses STRING_EXT");
    let pid = h(&format!("8358{}{}{}{}", "7703614062", "00000001", "00000000", "00000000"));
    assert_eq!(etf_decode(&pid).unwrap_err().0, "unsupported", "the tempus/1 reader refuses a pid");
    // and the default reader is the Tempus profile
    assert_eq!(refusal(&pid, Profile::Tempus), "unsupported");
    assert_eq!(etf_encode(&Term::List(vec![int(1), int(2), int(3)])).unwrap(), h("836c000000036101610261036a"),
               "a list of bytes in the Tempus profile is still LIST_EXT");
}

#[test]
fn trust_frames_with_terms_of_any_shape() {
    assert_eq!(hex(&call_frame_terms("call", b"1", "bees_c3", "add", &[int(2), int(40)]).unwrap()),
               "83740000000877016161027704617267736b00020228770166770361646477016d7707626565735f633377046f707473740000000077067265715f69646d0000000131770174770463616c6c77037665726101",
               "a call with byte arguments in the Trust profile");
    let point = Term::Tuple(vec![Term::atom("pt"), Term::Float(1.5), int(-3)]);
    let call = call_frame_terms("call", b"2", "m", "f", &[point.clone()]).unwrap();
    match read_any(&call, 3).unwrap() {
        Frame::Other { kind, fields } => {
            assert_eq!(kind, "call", "a call with a tuple argument: its kind");
            assert_eq!(fields.get("args"), Some(&Term::List(vec![point])), "a call with a tuple argument: its args");
        }
        other => panic!("a call with a tuple argument is read, not {:?}", other),
    }
    let value = Term::Tuple(vec![Term::atom("ok"), Term::Float(0.5)]);
    let res = result_frame(b"2", &value).unwrap();
    let mut fields = BTreeMap::new();
    fields.insert("req_id".to_string(), Term::binary(b"2"));
    fields.insert("value".to_string(), value);
    fields.insert("ver".to_string(), int(1));
    assert_eq!(read_any(&res, 3).unwrap(), Frame::Other { kind: "result".to_string(), fields }, "a result with a tuple value");
    assert_eq!(read_body(&res, 3).unwrap_err().0, "bad_tag", "a result with a tuple value is still no tempus/1 frame");
}

#[test]
fn trust_profile_refuses_what_a_bridge_refuses() {
    let pid = h(&format!("8358{}{}{}{}", "7703614062", "00000001", "00000000", "00000000"));
    // the reader, with bees_trust_frame's reasons: a tag outside the subset is unsupported, an improper list bad_tag
    let bad = [
        (hex(&pid), "unsupported"),
        ("834d000000010320".to_string(), "unsupported"),
        ("834d0000000108ff".to_string(), "unsupported"),
        ("836f0000000900000000000000000001".to_string(), "unsupported"),
        ("8363".to_string(), "unsupported"),
        ("8350".to_string(), "unsupported"),
        ("836c0000000161016102".to_string(), "bad_tag"),
        ("8368016c0000000161016102".to_string(), "bad_tag"),
        (format!("{}{}{}", "836c000000016101", "6c00000001610261", "03"), "bad_tag"),
        ("836c000000016101".to_string(), "truncated"),
        ("8374000000026101610161016102".to_string(), "duplicate_field"),
        ("83467ff0000000000000".to_string(), "bad_tag"),
    ];
    for (bytes, why) in &bad {
        assert_eq!(refusal(&h(bytes), Profile::Trust), *why, "the Trust reader refuses {}", bytes);
    }
    // the writer
    let mut big = vec![0u8; 255];
    big.push(1);
    let refused = [
        ("a pid", Term::Opaque(pid[1..].to_vec())),
        ("a bit string", Term::BitString { bytes: vec![0x20], bits: 3 }),
        ("an improper list", Term::ImproperList { items: vec![int(1)], tail: Box::new(int(2)) }),
        ("an integer of 256 bytes", Term::BigInt { negative: false, magnitude: big }),
        ("a pid inside a map key", Term::Pairs(vec![(Term::Tuple(vec![Term::Opaque(pid[1..].to_vec())]), int(1))])),
    ];
    for (what, t) in &refused {
        assert!(etf_encode_as(t, Profile::Trust).is_err(), "the Trust writer refuses {}", what);
        assert!(call_frame_terms("call", b"1", "m", "f", &[t.clone()]).is_err(), "a call frame refuses {}", what);
        assert!(result_frame(b"1", t).is_err(), "a result frame refuses {}", what);
    }
    // what the subset holds is written as the Term profile writes it
    let mut top = vec![0u8; 254];
    top.push(1);
    let largest = Term::BigInt { negative: true, magnitude: top };
    let bytes = etf_encode_as(&largest, Profile::Trust).unwrap();
    assert_eq!(bytes[..3].to_vec(), vec![0x83u8, 0x6e, 255], "an integer of 255 bytes is SMALL_BIG_EXT");
    assert_eq!(etf_decode_as(&bytes, Profile::Trust).unwrap(), largest, "an integer of 255 bytes read back");
    assert_eq!(etf_encode_as(&Term::BitString { bytes: b"hi".to_vec(), bits: 8 }, Profile::Trust).unwrap(), h("836d000000026869"),
               "a bit string of 8 bits is a binary");
    for (t, want) in [(Term::Tuple(vec![int(1), Term::atom("true")]), "8368026101770474727565"),
                      (Term::Float(1.5), "83463ff8000000000000"),
                      (Term::Pairs(vec![(int(1), Term::atom("a"))]), "8374000000016101770161"),
                      (Term::List(vec![int(1), int(256)]), "836c00000002610162000001006a")] {
        assert_eq!(hex(&etf_encode_as(&t, Profile::Trust).unwrap()), want, "{:?} written", t);
        assert_eq!(etf_decode_as(&h(want), Profile::Trust).unwrap(), t, "{:?} read back", t);
    }
    // the frames: a tuple and a float still go both ways; a result carrying a pid is not read
    let value = Term::Tuple(vec![Term::atom("ok"), Term::Float(0.5)]);
    assert_eq!(hex(&result_frame(b"2", &value).unwrap()),
               "83740000000477067265715f69646d00000001327701747706726573756c74770576616c7565680277026f6b463fe000000000000077037665726101",
               "a result with a tuple value: the same bytes in the Trust profile");
    let with_pid = etf_encode_as(&Term::map(vec![("t", Term::atom("result")), ("ver", int(1)), ("req_id", Term::binary(b"2")),
                                                 ("value", Term::Opaque(pid[1..].to_vec()))]), Profile::Term).unwrap();
    assert!(read_any(&with_pid, 3).is_err(), "a result carrying a pid is not read");
    let call = call_frame_terms("cast", b"3", "m", "f", &[Term::Float(-0.25), Term::Tuple(vec![])]).unwrap();
    match read_any(&call, 3).unwrap() {
        Frame::Other { kind, fields } => {
            assert_eq!(kind, "cast", "a cast with a float and a tuple: its kind");
            assert_eq!(fields.get("args"), Some(&Term::List(vec![Term::Float(-0.25), Term::Tuple(vec![])])),
                       "a cast with a float and a tuple: its args");
        }
        other => panic!("a cast with a float and a tuple is read, not {:?}", other),
    }
}

/// A term `levels` lists deep around the integer 7: [x, [x, ... [x, 7]]].
fn nested(levels: usize) -> Term {
    let mut t = int(7);
    for _ in 0..levels {
        t = Term::List(vec![Term::atom("x"), t]);
    }
    t
}

/// #{v => [[...[7]...]]} as bytes: its map at level 0 (as term_depth_max counts), the 7 at `lists + 1`.
fn frame_nested(lists: usize) -> Vec<u8> {
    h(&format!("837400000001770176{}6107{}", "6c00000001".repeat(lists), "6a".repeat(lists)))
}

#[test]
fn trust_frames_nest_to_128() {
    // ruling NQ-28: a node accepts a call, cast or result frame nested up to 128 (as term_depth_max counts: the
    // frame's map at 0, its values at 1), so the Trust profile writes and reads one; the Term profile keeps 64
    let value = nested(99); // the value's 99 lists at 1 to 99: the 7 at 100
    let result = result_frame(b"9", &value).expect("a result nested 100 deep is written");
    match read_any(&result, 3).unwrap() {
        Frame::Other { kind, fields } => {
            assert_eq!(kind, "result");
            assert_eq!(fields.get("value"), Some(&value), "a result nested 100 deep is read back");
        }
        other => panic!("a result nested 100 deep is read, not {:?}", other),
    }
    let arg = nested(98); // args at 1, the argument's 98 lists at 2 to 99: the 7 at 100
    let call = call_frame_terms("call", b"9", "m", "f", &[arg.clone()]).expect("a call nested 100 deep is written");
    match read_any(&call, 3).unwrap() {
        Frame::Other { kind, fields } => {
            assert_eq!(kind, "call");
            assert_eq!(fields.get("args"), Some(&Term::List(vec![arg])), "a call nested 100 deep is read back");
        }
        other => panic!("a call nested 100 deep is read, not {:?}", other),
    }
    // the ceiling: a result nested 128 deep goes both ways; one nested 129 deep neither
    let ceiling = nested(127);
    match read_any(&result_frame(b"9", &ceiling).unwrap(), 3).unwrap() {
        Frame::Other { fields, .. } => assert_eq!(fields.get("value"), Some(&ceiling), "a result nested 128 deep"),
        other => panic!("a result nested 128 deep is read, not {:?}", other),
    }
    assert!(result_frame(b"9", &nested(128)).is_err(), "a result nested 129 deep is not written");
    assert!(etf_decode_as(&frame_nested(127), Profile::Trust).is_ok(), "the Trust reader takes a frame nested 128 deep");
    assert_eq!(refusal(&frame_nested(128), Profile::Trust), "too_deep", "the Trust reader refuses a frame nested 129 deep");
    // the Term profile still refuses 65, both ways
    assert!(etf_encode_as(&nested(64), Profile::Term).is_err(), "65 levels are not written in the Term profile");
    assert!(etf_encode_as(&nested(63), Profile::Term).is_ok(), "64 levels are written in the Term profile");
    assert_eq!(refusal(&etf_encode_as(&nested(64), Profile::Trust).unwrap(), Profile::Term), "too_deep",
               "the Term reader refuses 65 levels");
}
