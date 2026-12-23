/* BEES BEAM mode: the TLS engine over the programmer-installed OpenSSL (D40), hosted targets. See
   dangerous_exposure_source/tls/silica_bees_tls_wrapper.h for the interface.

   ONE PROFILE: BEAM distribution (profile 16; N2T, development-plan/spikes/N2T-beam-tls.md). This engine was written for
   TRUST (N4.1) and then served TEMPUS too (profiles 0 and 1). SEMP's two modes use no TLS any more (roadmap D60): TRUST
   and TEMPUS run over PQNoise sessions through PQC_encrypt (development-plan/semp-pqnoise.md). Their profiles, their
   ALPN names, TRUST's mode without a CA (D43: pins only), its classical opt-in (D44) and the call that gave TEMPUS the
   peer certificate's Ed25519 key are gone, and bees_tls_open refuses every profile number but 16.

   Shape (spike S12): the engine owns no transport. A connection is an SSL object between two memory BIOs: ciphertext the
   language's (:tcp) carrier delivered is written into the read BIO (bees_tls_feed), ciphertext for the peer is drained
   from the write BIO (bees_tls_pull) and handed to the carrier by the Silica worker. BEES keeps the language's carrier
   as the only transport and puts TLS between the carrier and the distribution protocol.

   A THIN SHIM: only what needs C or OpenSSL is here. BEES's Silica (src/inter_nodal/dangerous_beam_tls.silica) holds and
   decides everything else: which connections exist (a handle is the connection's address, held only by the link and its
   writer; there is no table here), the OpenSSL minimum-version rule (bees_tls_version reports, the link decides), what a
   finished handshake must show (bees_tls_facts reports that no ALPN was selected, the certificate, the verify result, the
   suite and the group; the link judges and names them), and the paths (certfile, keyfile and cacertfile, each ended by
   a NUL).

   Kept here: the SSL_CTX with the fixed BEAM profile (below), the memory BIOs, the handshake with OpenSSL's reasons
   mapped to small codes, SSL_read and SSL_write, the per-connection lock (two workers use a connection), and freeing.
   The thread's answer span and the { tag, value, error_code } results are the FFI's own conventions (a
   pointer-plus-length pair only as a binding's sole parameters; bytes only through a struct result), so they stay too. */
#include "silica_bees_tls_wrapper.h"
#include <pthread.h>
#include <sys/stat.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

#include <openssl/crypto.h>
#include <openssl/err.h>
#include <openssl/evp.h>
#include <openssl/opensslv.h>
#include <openssl/ssl.h>
#include <openssl/x509.h>

#if OPENSSL_VERSION_NUMBER < 0x40100000L
#error "BEES BEAM-mode TLS needs OpenSSL 4.1.0 or later (contract/what-is-required-to-use.md); install it and point OPENSSL_PREFIX at it"
#endif

#define BEES_TLS_MAX_FEED (64u * 1024u * 1024u)
#define BEES_TLS_READ_CAP 16384u   /* one TLS record of plaintext */

/* BEAM distribution (N2T, development-plan/spikes/N2T-beam-tls.md): the profile for BEAM-mode links to stock Erlang
   nodes started with -proto_dist inet_tls and between BEES nodes. bees_tls_set_args(role, 16): the number is kept from
   the time the engine had profiles 0 (TRUST) and 1 (TEMPUS), so that no caller's number changes its meaning; every other
   number is refused by bees_tls_open. What the profile is: TLS 1.3 only; TLS_AES_256_GCM_SHA384 or
   TLS_CHACHA20_POLY1305_SHA256; no ALPN (inet_tls_dist uses none; the "protocol" of the profile is the empty one, so
   bees_tls_facts bit 0 says that none was selected); X25519MLKEM768 preferred and classical X25519 accepted from any
   verified peer (stock OTP 28 has no hybrid group; ruled 2026-11-18); both certificates, verified against cacertfile
   only (a cacertfile is REQUIRED: no system store, no mode without a CA); RSA certificates accepted beside Ed25519 and
   ECDSA P-256 (BEES_TLS_BEAM_RSA_SIGALGS, the one place); a client checks the server's certificate against a name (the
   host part of the peer's node name, an optional fifth spec field), which it also sends as SNI, as a stock Erlang node
   does; no tickets, resumption, 0-RTT, renegotiation or compression. */
#define BEES_TLS_PROFILE_BEAM 16
/* THE ONE PLACE where BEAM-mode TLS accepts RSA (ruled 2026-11-18, N2T Q4, for interoperation with existing Erlang clusters):
   RSA-PSS signatures only, in the handshake and on certificates (rsa_pss_rsae_*: an ordinary RSA key; rsa_pss_pss_*: an
   RSA-PSS key). PKCS#1 v1.5 (rsa_pkcs1_*) is not in the list, and keys below 2048 bits are refused by security level 2, set
   explicitly for this profile. Remove this list from BEES_TLS_BEAM_SIGALGS to refuse RSA again. */
#define BEES_TLS_BEAM_RSA_SIGALGS ":rsa_pss_rsae_sha256:rsa_pss_rsae_sha384:rsa_pss_rsae_sha512:rsa_pss_pss_sha256:rsa_pss_pss_sha384:rsa_pss_pss_sha512"
#define BEES_TLS_BEAM_SIGALGS "ed25519:ecdsa_secp256r1_sha256" BEES_TLS_BEAM_RSA_SIGALGS
#define BEES_TLS_PROFILES 1   /* slots of the context table: BEAM */
/* the context slot of a profile number, or -1 for a number that names no profile (refused by bees_tls_open): 16 alone */
static int profile_slot(int64_t profile) { return profile == BEES_TLS_PROFILE_BEAM ? 0 : -1; }

/* ---- the thread's answer span (taken by bees_tls_take in the same dispatch) ------------------------------------------ */
static _Thread_local int64_t arg_a = 0;
static _Thread_local int64_t arg_b = 0;   /* bees_tls_open: the profile (16, BEAM); unused by the other calls */
static _Thread_local uint8_t *span = 0;
static _Thread_local uint64_t span_len = 0;

static bees_tls_tagged ok(int64_t v) { bees_tls_tagged r = {0, v, 0}; return r; }
static bees_tls_tagged fail(int64_t code) { bees_tls_tagged r = {1, 0, code}; return r; }
static bees_tls_tagged nothing(void) { bees_tls_tagged r = {2, 0, 0}; return r; }
static bees_tls_tagged closed(void) { bees_tls_tagged r = {3, 0, 0}; return r; }

static void span_drop(void) { free(span); span = 0; span_len = 0; }

/* ---- contexts: one per profile and role, built once from the paths the first open of that profile and role names ----- */
static pthread_mutex_t ctx_lock = PTHREAD_MUTEX_INITIALIZER;
static SSL_CTX *ctxs[BEES_TLS_PROFILES][3] = {{0, 0, 0}};

static SSL_CTX *make_ctx(int role, const char *cert, const char *key, const char *ca) {
    (void)role;                                    /* no ALPN: a client offers none, and a server selects none whatever the client offers */
    if (ca[0] == 0) return 0;                      /* BEAM mode verifies against a CA; there is no pins-only mode */
    SSL_CTX *c = SSL_CTX_new(TLS_method());
    if (c == 0) return 0;
    SSL_CTX_set_security_level(c, 2);              /* RSA and DH keys of at least 2048 bits, no SHA-1 or MD5 signatures */
    int good = SSL_CTX_set_min_proto_version(c, TLS1_3_VERSION) == 1
        && SSL_CTX_set_max_proto_version(c, TLS1_3_VERSION) == 1
        && SSL_CTX_set_ciphersuites(c, "TLS_AES_256_GCM_SHA384:TLS_CHACHA20_POLY1305_SHA256") == 1
        /* X25519 beside the hybrid, from any verified peer (ruled 2026-11-18, Q2) */
        && SSL_CTX_set1_groups_list(c, "X25519MLKEM768:X25519") == 1
        && SSL_CTX_set1_sigalgs_list(c, BEES_TLS_BEAM_SIGALGS) == 1
        && SSL_CTX_use_certificate_chain_file(c, cert) == 1
        && SSL_CTX_use_PrivateKey_file(c, key, SSL_FILETYPE_PEM) == 1
        && SSL_CTX_check_private_key(c) == 1
        && SSL_CTX_load_verify_file(c, ca) == 1;   /* the configured CA only: no default paths, no system store */
    if (!good) { ERR_clear_error(); SSL_CTX_free(c); return 0; }
    SSL_CTX_set_options(c, SSL_OP_NO_COMPRESSION | SSL_OP_NO_RENEGOTIATION | SSL_OP_NO_TICKET);
    SSL_CTX_set_num_tickets(c, 0);
    SSL_CTX_set_max_early_data(c, 0);
    SSL_CTX_set_session_cache_mode(c, SSL_SESS_CACHE_OFF);
    SSL_CTX_set_options(c, SSL_OP_CIPHER_SERVER_PREFERENCE);   /* a server picks the hybrid group whenever the peer offers it */
    SSL_CTX_set_verify(c, SSL_VERIFY_PEER | SSL_VERIFY_FAIL_IF_NO_PEER_CERT, 0);
    SSL_CTX_set_verify_depth(c, 4);
    return c;
}

static SSL_CTX *ctx_for(int role, const char *cert, const char *key, const char *ca, int profile) {
    SSL_CTX *c;
    pthread_mutex_lock(&ctx_lock);
    int slot = profile_slot(profile);   /* bees_tls_open has refused a number that names no profile */
    if (ctxs[slot][role] == 0) ctxs[slot][role] = make_ctx(role, cert, key, ca);   /* a failure is retried at the next open */
    c = ctxs[slot][role];
    pthread_mutex_unlock(&ctx_lock);
    return c;
}

/* ---- connections --------------------------------------------------------------------------------------------------- */
typedef struct conn {
    uint64_t magic;
    pthread_mutex_t lock;   /* two workers use a connection (the link worker feeds and reads, the writer writes and pulls) */
    SSL *ssl;
    BIO *rbio, *wbio;
    int done;            /* the handshake finished (what it shows is judged by BEES's Silica: bees_tls_facts) */
} conn;

/* No table: a handle is the connection's address, held only by the two BEES workers that use the connection (the link and its
   writer, src/inter_nodal/dangerous_beam_tls.silica), which hand it to no one and stop using it before the writer frees it. A magic
   word refuses a handle that is not a live connection. A connection is used with its lock held (conn_get ... conn_put_back). */
#define BEES_TLS_MAGIC 0x42454553544c5331ULL   /* "BEESTLS1" */

static conn *conn_get(int64_t h) {
    conn *c = (conn *)(intptr_t)h;
    if (c == 0 || c->magic != BEES_TLS_MAGIC) return 0;
    pthread_mutex_lock(&c->lock);
    return c;
}

static void conn_put_back(conn *c) { if (c != 0) pthread_mutex_unlock(&c->lock); }

static int64_t conn_add(conn *c) {
    c->magic = BEES_TLS_MAGIC;
    return (int64_t)(intptr_t)c;
}

/* answers the connection locked and no longer live, or 0 */
static conn *conn_remove(int64_t h) {
    conn *c = conn_get(h);
    if (c != 0) c->magic = 0;
    return c;
}

static void conn_destroy(conn *c) {
    SSL_free(c->ssl);
    pthread_mutex_unlock(&c->lock);
    pthread_mutex_destroy(&c->lock);
    OPENSSL_cleanse(c, sizeof *c);
    free(c);
}

/* the installed OpenSSL's version number (0xMNNFFPPS); BEES decides whether it may run */
bees_tls_tagged bees_tls_version(int64_t unused) { (void)unused; return ok((int64_t)OpenSSL_version_num()); }

bees_tls_tagged bees_tls_set_args(int64_t a, int64_t b) { arg_a = a; arg_b = b; return ok(0); }

/* Opens a connection in role a (1 client, 2 server) of profile b (16, BEAM: any other number is refused). spec: certfile,
   keyfile and cacertfile, an optional fourth field (read and not used: it was TRUST's classical flag, and a BEAM spec
   still writes it), and for a client an optional fifth, the name the server's certificate is checked against; each
   ended by a NUL byte. A client's ClientHello is ready to pull at once. value: the handle. */
bees_tls_tagged bees_tls_open(const uint8_t *spec_ptr, uint64_t spec_len) {
    const char *f[3];
    uint64_t at = 0;
    int role = (int)arg_a;
    int profile = (int)arg_b;   /* 16, BEAM distribution (N2T) */
    if ((role != 1 && role != 2) || spec_ptr == 0) return fail(BEES_TLS_E_STATE);
    if (profile_slot(arg_b) < 0) return fail(BEES_TLS_E_STATE);   /* 16 (BEAM) exists; every other number is refused */
    for (int i = 0; i < 3; i++) {
        const uint8_t *z = at < spec_len ? memchr(spec_ptr + at, 0, (size_t)(spec_len - at)) : 0;
        if (z == 0) return fail(BEES_TLS_E_IDENTITY);
        f[i] = (const char *)spec_ptr + at;
        at = (uint64_t)(z - spec_ptr) + 1;
    }
    /* an optional fourth field: read and not used (the head of this function) */
    if (at < spec_len) {
        const uint8_t *z = memchr(spec_ptr + at, 0, (size_t)(spec_len - at));
        if (z == 0) return fail(BEES_TLS_E_IDENTITY);
        at = (uint64_t)(z - spec_ptr) + 1;
    }
    /* an optional fifth field (N2T): the name a client checks the server's certificate against */
    const char *host = 0;
    if (role == 1 && at < spec_len) {
        const uint8_t *z = memchr(spec_ptr + at, 0, (size_t)(spec_len - at));
        if (z == 0) return fail(BEES_TLS_E_IDENTITY);
        if (z > spec_ptr + at) host = (const char *)spec_ptr + at;
    }
    /* rule 8 (bees-config-file.md): a keyfile is a regular file that only its owner may read or write. A missing file is
       left to OpenSSL (BEES_TLS_E_IDENTITY) */
    {
        struct stat st;
        if (stat(f[1], &st) == 0 && (!S_ISREG(st.st_mode) || (st.st_mode & 077) != 0)) return fail(BEES_TLS_E_KEY_MODE);
    }
    SSL_CTX *ctx = ctx_for(role, f[0], f[1], f[2], profile);
    if (ctx == 0) return fail(BEES_TLS_E_IDENTITY);
    conn *c = (conn *)calloc(1, sizeof *c);
    if (c == 0) return fail(BEES_TLS_E_TABLE);
    pthread_mutex_init(&c->lock, 0);
    c->ssl = SSL_new(ctx);
    c->rbio = BIO_new(BIO_s_mem());
    c->wbio = BIO_new(BIO_s_mem());
    if (c->ssl == 0 || c->rbio == 0 || c->wbio == 0) {
        if (c->ssl) SSL_free(c->ssl);
        BIO_free(c->rbio); BIO_free(c->wbio);
        pthread_mutex_destroy(&c->lock);
        free(c);
        return fail(BEES_TLS_E_TABLE);
    }
    if (host != 0) {
        /* the name is checked against the certificate (a DNS name or an IP address literal); SNI carries DNS names only */
        int is_ip = strchr(host, ':') != 0 || strspn(host, "0123456789.") == strlen(host);
        if ((is_ip ? SSL_set1_ipaddr(c->ssl, host) : SSL_set1_dnsname(c->ssl, host)) != 1
            || (!is_ip && SSL_set_tlsext_host_name(c->ssl, host) != 1)) {
            ERR_clear_error();
            SSL_free(c->ssl); BIO_free(c->rbio); BIO_free(c->wbio);
            pthread_mutex_destroy(&c->lock);
            free(c);
            return fail(BEES_TLS_E_IDENTITY);
        }
    }
    BIO_set_mem_eof_return(c->rbio, -1);   /* an empty read BIO means "more ciphertext needed", not EOF */
    SSL_set_bio(c->ssl, c->rbio, c->wbio);
    if (role == 1) SSL_set_connect_state(c->ssl); else SSL_set_accept_state(c->ssl);
    if (role == 1) { (void)SSL_do_handshake(c->ssl); ERR_clear_error(); }   /* the ClientHello, ready to pull */
    int64_t h = conn_add(c);
    if (h < 0) { SSL_free(c->ssl); pthread_mutex_destroy(&c->lock); free(c); return fail(BEES_TLS_E_TABLE); }
    return ok(h);
}

/* Ciphertext from the peer (handle: set_args a); while the handshake runs it is driven. value: 1 the handshake finished in
   this call, 2 it had finished before, 0 it goes on; plus 4 when there is ciphertext to pull. Errors (OpenSSL's reason as a
   small code): 1 the handshake failed, 2 the peer's certificate did not verify, 3 the peer sent none.
   What a finished handshake shows is judged by BEES's Silica (bees_tls_facts). */
static bees_tls_tagged feed_locked(conn *c, const uint8_t *data_ptr, uint64_t data_len);
bees_tls_tagged bees_tls_feed(const uint8_t *data_ptr, uint64_t data_len) {
    conn *c = conn_get(arg_a);
    if (c == 0) return fail(BEES_TLS_E_STATE);
    bees_tls_tagged r = feed_locked(c, data_ptr, data_len);
    conn_put_back(c);
    return r;
}
static int64_t pending(conn *c) { return BIO_ctrl_pending(c->wbio) > 0 ? 4 : 0; }
static bees_tls_tagged feed_locked(conn *c, const uint8_t *data_ptr, uint64_t data_len) {
    if (data_len > BEES_TLS_MAX_FEED) return fail(BEES_TLS_E_HANDSHAKE);
    if (data_len > 0 && BIO_write(c->rbio, data_ptr, (int)data_len) != (int)data_len) return fail(BEES_TLS_E_STATE);
    if (c->done) return ok(2 + pending(c));
    int r = SSL_do_handshake(c->ssl);
    if (r == 1) { ERR_clear_error(); c->done = 1; return ok(1 + pending(c)); }
    int e = SSL_get_error(c->ssl, r);
    if (e == SSL_ERROR_WANT_READ || e == SSL_ERROR_WANT_WRITE) { ERR_clear_error(); return ok(pending(c)); }
    long v = SSL_get_verify_result(c->ssl);
    unsigned long reason = ERR_peek_last_error();
    ERR_clear_error();
    if (v != X509_V_OK) return fail(BEES_TLS_E_CERT);
    if (ERR_GET_REASON(reason) == SSL_R_PEER_DID_NOT_RETURN_A_CERTIFICATE) return fail(BEES_TLS_E_NO_CERT);
    return fail(BEES_TLS_E_HANDSHAKE);
}

/* What a finished handshake shows, for BEES to judge: value = no_alpn_was_selected + 2 * peer_presented_a_certificate
   + 4 * (the chain's X509 verify result, 0 for OK, below 256) + 1024 * (the suite's IANA id, 16 bits)
   + 2^26 * (SSL_get_negotiated_group: an OpenSSL NID, or 0x1000000 + the IANA id for a group without a NID). */
bees_tls_tagged bees_tls_facts(int64_t handle) {
    conn *c = conn_get(handle);
    if (c == 0) return fail(BEES_TLS_E_STATE);
    const unsigned char *alpn = 0;
    unsigned int alpn_len = 0;
    SSL_get0_alpn_selected(c->ssl, &alpn, &alpn_len);
    /* bit 0: the profile's protocol is the empty one, so the bit says that no ALPN was selected */
    int64_t trust = alpn_len == 0;
    int64_t has_cert = SSL_get0_peer_certificate(c->ssl) != 0;
    int64_t verify = SSL_get_verify_result(c->ssl) & 0xff;
    const SSL_CIPHER *suite = SSL_get_current_cipher(c->ssl);
    int64_t suite_id = suite ? SSL_CIPHER_get_protocol_id(suite) & 0xffff : 0;
    int64_t group = (int64_t)SSL_get_negotiated_group(c->ssl) & 0x1ffffff;
    int done = c->done;
    conn_put_back(c);
    return done ? ok(trust + 2 * has_cert + 4 * verify + 1024 * suite_id + (group << 26)) : fail(BEES_TLS_E_STATE);
}

/* Drops the ciphertext not yet pulled: a client that refuses the server does not send its Finished. */
bees_tls_tagged bees_tls_discard(int64_t handle) {
    conn *c = conn_get(handle);
    if (c == 0) return fail(BEES_TLS_E_STATE);
    (void)BIO_reset(c->wbio);
    conn_put_back(c);
    return ok(0);
}

/* Plaintext for the peer, once the handshake is done; the ciphertext is then ready to pull. */
bees_tls_tagged bees_tls_write(const uint8_t *data_ptr, uint64_t data_len) {
    conn *c = conn_get(arg_a);
    if (c == 0) return fail(BEES_TLS_E_STATE);
    if (!c->done) { conn_put_back(c); return fail(BEES_TLS_E_STATE); }
    uint64_t at = 0;
    while (at < data_len) {
        size_t piece = (size_t)(data_len - at);
        if (piece > 16384) piece = 16384;
        int w = SSL_write(c->ssl, data_ptr + at, (int)piece);
        if (w <= 0) { ERR_clear_error(); conn_put_back(c); return fail(BEES_TLS_E_STATE); }
        at += (uint64_t)w;
    }
    conn_put_back(c);
    return ok((int64_t)at);
}

/* Moves every pending byte of ciphertext into the thread's span; value is the count (0: nothing to send). */
bees_tls_tagged bees_tls_pull(int64_t handle) {
    span_drop();
    conn *c = conn_get(handle);
    if (c == 0) return fail(BEES_TLS_E_STATE);
    size_t n = BIO_ctrl_pending(c->wbio);
    int got = 0;
    if (n > 0 && (span = (uint8_t *)malloc(n)) != 0) {
        got = BIO_read(c->wbio, span, (int)n);
        if (got <= 0) { span_drop(); got = 0; } else span_len = (uint64_t)got;
    }
    conn_put_back(c);
    return ok(got);
}

/* Plaintext from the peer into the thread's span, at most max bytes; value is the count. A server first answers the
   peer's 64-byte certificate fingerprint, once. Tag 2: nothing decrypted yet (feed more ciphertext); tag 3: the peer
   sent close_notify. */
bees_tls_tagged bees_tls_read(int64_t handle, int64_t max) {
    span_drop();
    conn *c = conn_get(handle);
    if (c == 0) return fail(BEES_TLS_E_STATE);
    bees_tls_tagged r;
    if (!c->done) r = fail(BEES_TLS_E_STATE);
    else {
        /* at most one TLS record's plaintext per call, straight into a malloc'd span (no per-thread buffer: a large
           _Thread_local buffer was kept for every actor thread that read, about 1 MiB per connection on a server) */
        size_t cap = (max > 0 && (uint64_t)max < BEES_TLS_READ_CAP) ? (size_t)max : BEES_TLS_READ_CAP;
        uint8_t *buf = (uint8_t *)malloc(cap);
        int got = buf ? SSL_read(c->ssl, buf, (int)cap) : -1;
        if (buf == 0) r = fail(BEES_TLS_E_TABLE);
        else if (got > 0) { span = buf; span_len = (uint64_t)got; r = ok(got); }
        else {
            int e = SSL_get_error(c->ssl, got);
            free(buf);
            ERR_clear_error();
            if (e == SSL_ERROR_WANT_READ || e == SSL_ERROR_WANT_WRITE) r = nothing();
            else if (e == SSL_ERROR_ZERO_RETURN) r = closed();
            else r = fail(BEES_TLS_E_HANDSHAKE);   /* a fatal alert (in TLS 1.3 a refused client certificate arrives here) */
        }
    }
    conn_put_back(c);
    return r;
}

/* Sends close_notify (ready to pull) and frees the connection; value is the count of ciphertext bytes in the span. */
bees_tls_tagged bees_tls_close(int64_t handle) {
    span_drop();
    conn *c = conn_remove(handle);
    if (c == 0) return ok(0);
    if (c->done) { (void)SSL_shutdown(c->ssl); ERR_clear_error(); }
    size_t n = BIO_ctrl_pending(c->wbio);
    int64_t got = 0;
    if (n > 0 && (span = (uint8_t *)malloc(n)) != 0) {
        int r = BIO_read(c->wbio, span, (int)n);
        if (r > 0) { span_len = (uint64_t)r; got = r; } else span_drop();
    }
    conn_destroy(c);
    return ok(got);
}

/* Frees a connection without a close_notify (the carrier has already gone, or the handshake was given up). */
bees_tls_tagged bees_tls_free(int64_t handle) {
    conn *c = conn_remove(handle);
    if (c != 0) conn_destroy(c);
    return ok(0);
}

bees_tls_bytes bees_tls_take(int64_t handle) {
    bees_tls_bytes r;
    (void)handle;
    r.tag = 0; r.text_ptr = 0; r.text_len = 0; r.error_code = 0;
    if (span_len > 0) {
        r.text_ptr = span;   /* ownership passes to the compiler's string-out helper, which frees it */
        r.text_len = span_len;
        span = 0;
        span_len = 0;
    }
    return r;
}
