#!/usr/bin/env python3
"""bees_tempus_pq: what a TEMPUS trial's runner needs of tempus/2 (roadmap D60; development-plan/semp-pqnoise.md 14.12).
TEST ONLY: the producer made here signs tokens for trials; its key is made anew for every run and kept nowhere.

A TEMPUS node's identity is made by a run of the node's own program (`new`), which PQC_encrypt keeps; a trial's runner
reads the handle, the public key and the peer id that run prints (provision). A token is the producer's ML-DSA-87
signature (4627 bytes) and then its payload, the ETF map #{exp, kid, nbf, sub, typ}; the signature is made with the
context string "tempus/2 token". The producer here is OpenSSL's command line (4.1.0 or later has ML-DSA-87), so a
node's check of a token through PQC_encrypt is a check against another implementation.

    Producer(directory)             makes an ML-DSA-87 key in `directory`; .pub is its public key (2592 bytes)
    .token(kid, sub, typ, nbf, exp) a token for the 1568-byte public key `sub`
    payload(kid, sub, typ, nbf, exp)  the payload's bytes
    provision(program, cwd)         ({handle, key, id} or None, the run's output)
    openssl()                       the command line used
"""
import os
import re
import shutil
import struct
import subprocess

CONTEXT = "tempus/2 token"
PUB_BYTES, SIG_BYTES, KEY_BYTES = 2592, 4627, 1568
HANDLE = re.compile(r"^\[tempus\] an identity was made and is kept in PQC_encrypt's key store; handle: ([0-9]+)$", re.M)
KEY = re.compile(r"^\[tempus\] public key: ([0-9a-f]+)$", re.M)
PEER_ID = re.compile(r"^\[tempus\] peer id: ([0-9a-f]+)$", re.M)


def openssl():
    """An OpenSSL command line that has ML-DSA-87: the one of OPENSSL_PREFIX, then the places BEES's build looks in."""
    home = os.path.expanduser("~")
    for c in ([os.path.join(os.environ["OPENSSL_PREFIX"], "bin", "openssl")] if os.environ.get("OPENSSL_PREFIX") else []) + \
            ["/opt/homebrew/opt/openssl@4/bin/openssl", os.path.join(home, "opt", "openssl", "bin", "openssl"),
             "/opt/homebrew/opt/openssl/bin/openssl", shutil.which("openssl") or ""]:
        if c and os.access(c, os.X_OK):
            r = subprocess.run([c, "list", "-signature-algorithms"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            if b"ML-DSA-87" in r.stdout:
                return c
    raise RuntimeError("no OpenSSL command line with ML-DSA-87 was found (OpenSSL 3.5 or later; set OPENSSL_PREFIX)")


def _atom(name):
    b = name.encode("utf-8")
    return b"\x77" + bytes([len(b)]) + b


def _int(n):
    if 0 <= n <= 255:
        return b"\x61" + bytes([n])
    if -2147483648 <= n <= 2147483647:
        return b"\x62" + struct.pack(">i", n)
    mag = abs(n)
    digits = mag.to_bytes((mag.bit_length() + 7) // 8, "little")
    return b"\x6e" + bytes([len(digits), 1 if n < 0 else 0]) + digits


def _bin(b):
    return b"\x6d" + struct.pack(">I", len(b)) + b


def payload(kid, sub, typ, nbf, exp):
    """the external term #{exp, kid, nbf, sub, typ}, keys in name order, as the language's encoder writes a record"""
    kid = kid.encode("utf-8") if isinstance(kid, str) else kid
    return (b"\x83\x74" + struct.pack(">I", 5) + _atom("exp") + _int(exp) + _atom("kid") + _bin(kid) + _atom("nbf") + _int(nbf)
            + _atom("sub") + _bin(sub) + _atom("typ") + _atom(typ))


class Producer:
    def __init__(self, directory, name="producer"):
        self.ssl = openssl()
        self.key = os.path.join(directory, name + ".pem")
        os.makedirs(directory, exist_ok=True)
        subprocess.run([self.ssl, "genpkey", "-algorithm", "ML-DSA-87", "-out", self.key], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.chmod(self.key, 0o600)
        der = subprocess.run([self.ssl, "pkey", "-in", self.key, "-pubout", "-outform", "DER"], check=True,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
        self.pub = der[-PUB_BYTES:]                 # SubjectPublicKeyInfo: the key is the bit string at its end
        self.dir = directory

    def sign(self, message):
        msg, sig = os.path.join(self.dir, "msg.bin"), os.path.join(self.dir, "sig.bin")
        with open(msg, "wb") as f:
            f.write(message)
        subprocess.run([self.ssl, "pkeyutl", "-sign", "-inkey", self.key, "-rawin", "-in", msg, "-out", sig,
                        "-pkeyopt", "context-string:" + CONTEXT], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        with open(sig, "rb") as f:
            s = f.read()
        if len(s) != SIG_BYTES:
            raise RuntimeError("an ML-DSA-87 signature of %d bytes, not %d" % (len(s), SIG_BYTES))
        return s

    def token(self, kid, sub, typ, nbf, exp):
        p = payload(kid, sub, typ, nbf, exp)
        return self.sign(p) + p


def provision(program, cwd, timeout=120, args=("new",)):
    """A node's first run: PQC_encrypt makes its identity. ({handle, key, id} or None, what the run printed). A
    bridge has two identities, each made by a run of its own (args ("new", "trust") makes its TRUST identity, read
    with provision_trust)."""
    out = _first_run(program, cwd, timeout, args)
    h, k, i = HANDLE.search(out), KEY.search(out), PEER_ID.search(out)
    if not (h and k and i):
        return None, out
    return {"handle": h.group(1), "key": k.group(1), "id": i.group(1)}, out


T_HANDLE = re.compile(r"^\[trust\] an identity was made and is kept in PQC_encrypt's key store; handle: ([0-9]+)$", re.M)
T_KEY = re.compile(r"^\[trust\] public key: ([0-9a-f]+)$", re.M)
T_FP = re.compile(r"^\[trust\] fingerprint: ([0-9a-f]+)$", re.M)


def provision_trust(program, cwd, timeout=120, args=("new",)):
    """A TRUST node's first run (trust_new_identity): ({handle, key, fp} or None, what the run printed)."""
    out = _first_run(program, cwd, timeout, args)
    h, k, f = T_HANDLE.search(out), T_KEY.search(out), T_FP.search(out)
    if not (h and k and f):
        return None, out
    return {"handle": h.group(1), "key": k.group(1), "fp": f.group(1)}, out


def _first_run(program, cwd, timeout, args):
    try:
        r = subprocess.run([os.path.abspath(program)] + list(args), cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=timeout)
        return r.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired as e:
        return (e.stdout or b"").decode("utf-8", "replace") + "the program did not end within %d s\n" % timeout
