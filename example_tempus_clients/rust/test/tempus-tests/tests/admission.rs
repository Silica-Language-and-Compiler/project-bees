// The cryptography the extension takes from OpenSSL (ML-KEM-1024, ML-DSA-87 verification with a context string,
// SHA-512, HMAC, AES-256-GCM) against the keys and values the Python extension makes from the same seeds, the client's
// verifier, and admission as the node judges it against every case of trials/t4_tempus_admission. Keys and tokens are
// TEST ONLY, from fixed seeds.
use std::collections::BTreeMap;
use std::sync::Arc;
use tempus::admission::{Verifier, TOKEN_CONTEXT};
use tempus::crypto::*;
use tempus::frames::{read_token, token_payload, Descriptor};
use tempus::node::admit;
use tempus::node::config::PeerType;
use tempus_testing::{fixture_identity, fixture_kem, fixture_key, kem_pem_of_seed, make_test_token, seed_of, Producer};
use tempus_tests::goldens;

const ADDR: &str = "127.0.0.1:22801";

#[test]
fn sha512_hmac_and_aes_gcm_against_published_vectors() {
    // FIPS 180-4, SHA-512 of "abc"
    assert_eq!(hex(&sha512(b"abc")), "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f");
    // RFC 4231, test case 2: HMAC-SHA-512 with the key "Jefe"
    assert_eq!(hex(&hmac_sha512(b"Jefe", b"what do ya want for nothing?")),
               "164b7a7bfcf819e2e395fbe73b56e0a387bd64222e831fd610270cd7ea2505549758bf75c05a994a6d034f65f8f0e6fdcaeab1a34d4a6b4b636e070a38bce737");
    // the AES-256-GCM test of NIST's GCM specification (test case 14: a zero key, a zero nonce, 16 zero bytes)
    let sealed = aes256gcm_seal(&[0u8; 32], &[0u8; 12], &[], &[0u8; 16]).unwrap();
    assert_eq!(hex(&sealed), "cea7403d4d606b6e074ec5d3baf39d18d0d1c8a799996bf0265b98b5d48ab919");
    assert_eq!(aes256gcm_open(&[0u8; 32], &[0u8; 12], &[], &sealed).unwrap(), vec![0u8; 16]);
    // test case 13: nothing sealed gives the tag alone
    assert_eq!(hex(&aes256gcm_seal(&[0u8; 32], &[0u8; 12], &[], &[]).unwrap()), "530f8afbc74536b9a963b4f1c4cb738b");
    // one bit of the sealed bytes, of the associated data, of the nonce or of the key: it does not open
    let sealed = aes256gcm_seal(&[7u8; 32], &[1u8; 12], b"ad", b"plain text").unwrap();
    assert_eq!(aes256gcm_open(&[7u8; 32], &[1u8; 12], b"ad", &sealed).unwrap(), b"plain text");
    let mut changed = sealed.clone();
    changed[3] ^= 1;
    assert!(aes256gcm_open(&[7u8; 32], &[1u8; 12], b"ad", &changed).is_none());
    assert!(aes256gcm_open(&[7u8; 32], &[1u8; 12], b"ae", &sealed).is_none());
    assert!(aes256gcm_open(&[7u8; 32], &[2u8; 12], b"ad", &sealed).is_none());
    assert!(aes256gcm_open(&[8u8; 32], &[1u8; 12], b"ad", &sealed).is_none());
    assert!(aes256gcm_open(&[7u8; 32], &[1u8; 12], b"ad", &sealed[..15]).is_none(), "shorter than a tag");
    assert!(aes256gcm_seal(&[7u8; 31], &[1u8; 12], b"", b"").is_none(), "a key that is not 32 bytes");
    assert_eq!(random_bytes(32).unwrap().len(), 32);
    assert_ne!(random_bytes(32).unwrap(), random_bytes(32).unwrap());
}

#[test]
fn ml_kem_1024_keys_encapsulation_and_the_key_file() {
    let key = fixture_kem(64);
    assert_eq!(key.public().len(), 1568);
    assert_eq!(fixture_kem(64).public(), key.public(), "a key from a seed is the same key on every run");
    assert_ne!(fixture_kem(65).public(), key.public());
    assert_eq!(peer_id(key.public()), sha512(key.public()));
    assert_eq!(peer_id(key.public()).len(), 64);
    // encapsulation to the public key, decapsulation with the private key: the same 32 bytes
    let (ct, secret) = kem_encapsulate(key.public()).unwrap();
    assert_eq!((ct.len(), secret.len()), (1568, 32));
    assert_eq!(key.decapsulate(&ct).unwrap(), secret);
    let (ct2, secret2) = kem_encapsulate(key.public()).unwrap();
    assert_ne!(ct2, ct, "an encapsulation is new every time");
    assert_ne!(secret2, secret);
    // another key gives another secret for the same ciphertext (ML-KEM refuses nothing: the session finds out)
    assert_ne!(fixture_kem(65).decapsulate(&ct).unwrap(), secret);
    assert!(key.decapsulate(&ct[..1567]).is_none(), "a ciphertext that is not 1568 bytes");
    assert!(kem_encapsulate(&key.public()[..1567]).is_none(), "a key that is not 1568 bytes");
    // a new key, written as a PKCS#8 PEM text and read back, is the same key
    let made = KemKey::generate().unwrap();
    assert_ne!(made.public(), KemKey::generate().unwrap().public());
    let pem = made.to_pkcs8_pem().unwrap();
    assert!(pem.starts_with("-----BEGIN PRIVATE KEY-----\n"));
    let back = KemKey::from_pkcs8_pem(&pem).unwrap();
    assert_eq!(back.public(), made.public());
    let (ct, secret) = kem_encapsulate(made.public()).unwrap();
    assert_eq!(back.decapsulate(&ct).unwrap(), secret);
    // the key file of a fixture, written again, reads as the same key
    assert_eq!(KemKey::from_pkcs8_pem(&key.to_pkcs8_pem().unwrap()).unwrap().public(), key.public());
    // what is not such a key file
    assert!(KemKey::from_pkcs8_pem("no key here").is_err());
    assert!(KemKey::from_pkcs8_pem(&pem.replace("PRIVATE KEY", "CERTIFICATE")).is_err());
    let mut seed = seed_of(64);
    seed.pop();
    assert!(std::panic::catch_unwind(|| kem_pem_of_seed(&seed)).is_err());
}

fn verifier(now: i64, skew: i64, kid: &str, producer: &Producer) -> Verifier {
    Verifier::new(producer.public().to_vec(), kid.as_bytes().to_vec(), Arc::new(move || now), skew, None)
}

#[test]
fn a_real_token_and_the_verifier() {
    let (producer, node) = (fixture_key(0), fixture_kem(32));
    assert_eq!(producer.public().len(), 2592);
    assert_eq!(fixture_key(0).public(), producer.public(), "a key from a seed is the same key on every run");
    let payload = token_payload(b"k1", node.public(), "tempus_edge", 1000, 2000).unwrap();
    let t = make_test_token(&producer, "k1", node.public(), "tempus_edge", 1000, 2000).unwrap();
    assert_eq!(t.len(), 4627 + payload.len());
    assert_eq!(&t[4627..], &payload[..]);
    assert_ne!(make_test_token(&producer, "k1", node.public(), "tempus_edge", 1000, 2000).unwrap(), t, "ML-DSA signs with fresh randomness");
    let read = read_token(&t).unwrap();
    assert_eq!((read.fields.sub.as_slice(), read.fields.typ.as_str(), read.fields.nbf, read.fields.exp), (node.public(), "tempus_edge", 1000, 2000));
    // the signature is made with the context "tempus/2 token": it verifies with that context only
    assert!(mldsa87_verify(producer.public(), &payload, &read.sig, TOKEN_CONTEXT));
    assert!(!mldsa87_verify(producer.public(), &payload, &read.sig, b""));
    assert!(!mldsa87_verify(producer.public(), &payload, &read.sig, b"tempus/1 token"));
    assert!(!mldsa87_verify(producer.public(), &payload, &producer.sign(&payload, b"").unwrap(), TOKEN_CONTEXT));
    assert!(!mldsa87_verify(fixture_key(1).public(), &payload, &read.sig, TOKEN_CONTEXT), "another producer key");
    assert!(!mldsa87_verify(&producer.public()[..2591], &payload, &read.sig, TOKEN_CONTEXT), "a key that is not 2592 bytes");
    assert!(!mldsa87_verify(producer.public(), &payload, &read.sig[..4626], TOKEN_CONTEXT), "a signature that is not 4627 bytes");

    let me = fixture_identity(32, "tempus_edge", 1000, 2000, Some(ADDR), "k1", None).unwrap();
    let v = |now, skew| verifier(now, skew, "k1", &producer);
    let why = |v: &Verifier, d: &Descriptor, key: Option<&[u8]>| v.check_descriptor(d, key).err().map(|e| e.0);
    let d = me.descriptor(None).unwrap();
    assert_eq!(why(&v(1500, 0), &d, None), None);
    for (now, skew, ok) in [(999, 0, false), (999, 1, true), (2000, 0, false), (2000, 1, true), (2001, 1, false)] {
        assert_eq!(why(&v(now, skew), &d, None).is_none(), ok, "the window at {} with skew {}", now, skew);
    }
    assert_eq!(why(&v(989, 10), &d, None).unwrap(), "the token is not valid yet");
    assert_eq!(why(&v(2010, 10), &d, None).unwrap(), "the token has expired");
    assert_eq!(why(&verifier(1500, 0, "k2", &producer), &d, None).unwrap(), "key_rotated");
    let other = fixture_key(96);
    assert_eq!(why(&verifier(5000, 0, "k2", &other), &d, None).unwrap(), "key_rotated", "another kid comes before every other fault");
    assert_eq!(why(&verifier(1500, 0, "k1", &other), &d, None).unwrap(), "the signature does not verify");
    for at in [70usize, 4700] {
        // a bit of the signature, a bit of the payload
        let mut flipped = d.clone();
        flipped.token[at] ^= 1;
        assert!(why(&v(1500, 0), &flipped, None).is_some(), "a token changed at byte {}", at);
    }
    let mut other_id = d.clone();
    other_id.id = peer_id(producer.public());
    assert_eq!(why(&v(1500, 0), &other_id, None).unwrap(), "id is not the SHA-512 of pub");
    let third = fixture_identity(128, "tempus_edge", 1000, 2000, Some(ADDR), "k1", None).unwrap();
    let mut other_sub = d.clone();
    other_sub.token = third.token.clone();
    assert_eq!(why(&v(1500, 0), &other_sub, None).unwrap(), "sub is not the peer's key");
    let mut only_bridges = v(1500, 0);
    only_bridges.types = vec!["tempus_bridge".into(), "tempus_sentinel".into()];
    assert_eq!(why(&only_bridges, &d, None).unwrap(), "typ is not allowed");
    let mut cut = d.clone();
    cut.token.pop();
    assert_eq!(why(&v(1500, 0), &cut, None).unwrap(), "truncated");
    // the channel binding: every field of the descriptor verifies, and the key of the handshake is another key
    assert_eq!(why(&v(1500, 0), &d, Some(me.public_key())), None);
    assert_eq!(why(&v(1500, 0), &d, Some(third.public_key())).unwrap(), "the advert's pub is not the key of the handshake");
    // the binding is judged first: another key's handshake, and a token that has expired too
    assert_eq!(why(&v(5000, 0), &d, Some(third.public_key())).unwrap(), "the advert's pub is not the key of the handshake");
    // the whitelist rule for a peer whose token says bridge or sentinel: the whitelist holds peer ids
    let sentinel = fixture_identity(64, "tempus_sentinel", 1000, 2000, Some(ADDR), "k1", None).unwrap();
    let sd = sentinel.descriptor(None).unwrap();
    let mut listed = v(1500, 0);
    listed.whitelist = Some(vec![third.peer_id()]);
    assert_eq!(why(&listed, &sd, Some(sentinel.public_key())).unwrap(),
               "a tempus_bridge or tempus_sentinel token with a peer id that is not in the tempus whitelist");
    listed.whitelist = Some(vec![vec![b'x'; 64], sentinel.peer_id()]);
    assert_eq!(why(&listed, &sd, Some(sentinel.public_key())), None);
    let as_edge = fixture_identity(64, "tempus_edge", 1000, 2000, Some(ADDR), "k1", None).unwrap();
    assert_eq!(why(&listed, &as_edge.descriptor(None).unwrap(), Some(as_edge.public_key())).unwrap(),
               "a peer id of the tempus whitelist with a token whose typ is not tempus_bridge or tempus_sentinel", "the rule holds the other way too");
    listed.whitelist = Some(vec![]);
    assert_eq!(why(&listed, &d, Some(me.public_key())), None, "an edge needs no entry in the whitelist");
    assert!(why(&listed, &sd, Some(sentinel.public_key())).is_some(), "an empty whitelist accepts no bridge and no sentinel");
    // a whitelist entry names a key: one key, one peer id
    assert_eq!(sentinel.peer_id(), sha512(fixture_kem(64).public()));
    // entries
    assert!(v(1500, 0).check_entry(&me.entry(3).unwrap(), "tempus_edge").is_ok());
    assert_eq!(v(1500, 0).check_entry(&me.entry(3).unwrap(), "tempus_bridge").unwrap_err().0, "the entry's typ is not the store's");
}

#[test]
fn every_case_of_the_admission_trial_with_the_silica_reason() {
    let (producer, other, node, other_node) = (fixture_key(0), fixture_key(96), fixture_kem(32), fixture_kem(96));
    let desc = |token: Vec<u8>, id: Option<Vec<u8>>| Descriptor { id: id.unwrap_or_else(|| sha512(node.public())), public_key: node.public().to_vec(),
                                                                 addr: b"127.0.0.1:1".to_vec(), token };
    let tok = |typ: &str, nbf: i64, exp: i64, kid: &str, by: &Producer, sub: &[u8]| make_test_token(by, kid, sub, typ, nbf, exp).unwrap();
    let edge = |nbf, exp| tok("tempus_edge", nbf, exp, "k1", &producer, node.public());
    // the node's verdict in the words of the trial: "admitted" or "refused: WHY"
    let verdict = |d: &Descriptor, want: PeerType| {
        let why = admit::entry(d, b"k1", producer.public(), 1500, 10, Some(want));
        if why.is_empty() { "admitted".to_string() } else { format!("refused: {}", why) }
    };
    let e = PeerType::Edge;
    let mut got: Vec<(&str, String)> = vec![
        ("a good edge token", verdict(&desc(edge(1000, 2000), None), e)),
        ("expired", verdict(&desc(edge(1000, 1400), None), e)),
        ("not valid yet", verdict(&desc(edge(1800, 2000), None), e)),
        ("expired, inside the skew", verdict(&desc(edge(1000, 1495), None), e)),
        ("not valid yet, inside the skew", verdict(&desc(edge(1505, 2000), None), e)),
        ("expired at exactly exp plus skew", verdict(&desc(edge(1000, 1490), None), e)),
        ("under another kid", verdict(&desc(tok("tempus_edge", 1000, 2000, "k0", &other, node.public()), None), e)),
        ("under another kid and expired too", verdict(&desc(tok("tempus_edge", 1000, 1400, "k0", &other, node.public()), None), e)),
        ("signed by a key that is not the producer's", verdict(&desc(tok("tempus_edge", 1000, 2000, "k1", &other, node.public()), None), e)),
        ("sub is another key", verdict(&desc(tok("tempus_edge", 1000, 2000, "k1", &producer, other_node.public()), None), e)),
        ("a bridge token where an edge is wanted", verdict(&desc(tok("tempus_bridge", 1000, 2000, "k1", &producer, node.public()), None), e)),
        ("a bridge token where a bridge is wanted", verdict(&desc(tok("tempus_bridge", 1000, 2000, "k1", &producer, node.public()), None), PeerType::Bridge)),
        ("id is not the hash of pub", verdict(&desc(edge(1000, 2000), Some(sha512(other_node.public()))), e)),
    ];
    // nbf 1000 becomes 1001 after the signature was made: the atom nbf, the tag 98 and four bytes
    let mut changed = edge(1000, 2000);
    let at = 4627 + changed[4627..].windows(3).position(|w| w == b"nbf").unwrap();
    changed[at + 7] ^= 1;
    got.push(("payload changed after signing", verdict(&desc(changed, None), e)));
    let mut changed = edge(1000, 2000);
    changed[100] ^= 1;
    got.push(("signature changed after signing", verdict(&desc(changed, None), e)));
    let payload = token_payload(b"k1", node.public(), "tempus_edge", 1000, 2000).unwrap();
    let with_context = |context: &[u8]| {
        let mut t = producer.sign(&payload, context).unwrap();
        t.extend_from_slice(&payload);
        t
    };
    got.push(("signed by the producer without the context", verdict(&desc(with_context(b""), None), e)));
    got.push(("signed by the producer with another context", verdict(&desc(with_context(b"tempus/2 other"), None), e)));
    let mut cut = edge(1000, 2000);
    cut.truncate(cut.len() - 3);
    got.push(("token cut short", verdict(&desc(cut, None), e)));
    for (name, text) in goldens("t4_tempus_admission", "dangerous_admit") {
        let want: BTreeMap<&str, &str> = text.lines().filter_map(|l| l.split_once(": ")).collect();
        assert_eq!(want.len(), 18, "{}: the admission trial's recorded output has 18 cases", name);
        assert_eq!(got.len(), 18);
        for (label, verdict) in &got {
            assert_eq!(Some(&verdict.as_str()), want.get(label), "{}: admission, {}", name, label);
        }
    }
}

#[test]
fn the_order_of_an_adverts_checks_and_the_whitelist_rule() {
    let (producer, other, node, other_node) = (fixture_key(0), fixture_key(96), fixture_kem(32), fixture_kem(96));
    // a token under another kid that is also expired, for another key, with a wrong id: key_rotated comes first
    let t = make_test_token(&other, "k0", other_node.public(), "tempus_edge", 1000, 1400).unwrap();
    let d = Descriptor { id: vec![0; 64], public_key: node.public().to_vec(), addr: b"127.0.0.1:1".to_vec(), token: t };
    assert_eq!(admit::pre(&d, b"k1", 1500, 10, None).why, "key_rotated");
    // expired and for another key: the time comes before sub
    let t = make_test_token(&producer, "k1", other_node.public(), "tempus_edge", 1000, 1400).unwrap();
    let d = Descriptor { id: vec![0; 64], public_key: node.public().to_vec(), addr: b"127.0.0.1:1".to_vec(), token: t };
    assert_eq!(admit::pre(&d, b"k1", 1500, 10, None).why, "the token has expired");
    // for another key and a wrong id: sub comes before the id
    let t = make_test_token(&producer, "k1", other_node.public(), "tempus_edge", 1000, 2000).unwrap();
    let d = Descriptor { id: vec![0; 64], public_key: node.public().to_vec(), addr: b"127.0.0.1:1".to_vec(), token: t };
    assert_eq!(admit::pre(&d, b"k1", 1500, 10, None).why, "sub is not the peer's key");
    // a wrong id and a signature that does not verify: the id comes first
    let t = make_test_token(&other, "k1", node.public(), "tempus_edge", 1000, 2000).unwrap();
    let d = Descriptor { id: vec![0; 64], public_key: node.public().to_vec(), addr: b"127.0.0.1:1".to_vec(), token: t };
    let p = admit::pre(&d, b"k1", 1500, 10, None);
    assert_eq!(p.why, "");
    assert_eq!(admit::keys(&d, &p.payload, &p.sig, producer.public()), "id is not the SHA-512 of pub");
    let right_id = Descriptor { id: sha512(node.public()), ..d.clone() };
    assert_eq!(admit::keys(&right_id, &p.payload, &p.sig, producer.public()), "the signature does not verify");
    assert_eq!(admit::keys(&right_id, &p.payload, &p.sig, other.public()), "");
    let short = Descriptor { id: vec![0; 63], ..d.clone() };
    assert_eq!(admit::pre(&short, b"k1", 1500, 10, None).why, "a field of the descriptor has a wrong length");
    // the whitelist rule, both sides (rulings OQ-3, NQ-4), with the connection actor's texts
    assert_eq!(admit::whitelist("tempus_edge", false), "");
    assert_eq!(admit::whitelist("tempus_sentinel", true), "");
    assert_eq!(admit::whitelist("tempus_bridge", false), "a tempus_bridge or tempus_sentinel token with a peer id that is not in the tempus whitelist");
    assert_eq!(admit::whitelist("tempus_edge", true), "a peer id of the tempus whitelist with a token whose typ is not tempus_bridge or tempus_sentinel");
}
