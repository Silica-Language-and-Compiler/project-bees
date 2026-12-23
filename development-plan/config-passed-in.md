# Configuration passed in by the application (branch `config-passed-in`)

> **Note, 2026-12-22.** This is the record of the branch, kept as written. Since roadmap D60 the TRUST record has no `tls`, `cert`
> or `classical` field and names the node's identity in PQC_encrypt's key store and each peer's public key instead, and the trials
> `n3_trust`, `n4_trust_tls`, `n5_trust_mux` and `n5_trust_mux_tls` named below are gone. The records as they are now:
> [contract/bees-specification.md](../contract/bees-specification.md) section 7. What D60 changed: [semp-pqnoise.md](semp-pqnoise.md) section 14.12.

Started 2026-12-02. BEES stops reading configuration and other input files. The application reads them, however it
likes, and calls BEES functions with the values. BEES treats every value it is given as unchecked, so it checks each
one, at least as strictly as today.

## 1. Decisions (the user, 2026-12-02)

1. **Typed records.** For BEAM and TRUST nodes the application passes Silica records, as TEMPUS already does. The
   shapes start from today's `src/config/bees_cfg_beam.shapes` and `bees_cfg_trust.shapes`. BEES does not parse
   `bees.config` text.
2. **File paths stay.** The cookie file (read in C at each handshake, `native/src/silica_bees_beam.c:36-67`) and the
   TLS certificate, key and CA files (opened by OpenSSL, `native/tls/silica_bees_tls.c:147-150`) are still given as
   paths. The application passes the paths, not the bytes. The trust record's `ca_pem`, `cert_pem` and `key_pem`
   become paths.
3. **TRUST and TEMPUS are always TLS** (BEAM is not covered: its `tcp` transport, Erlang's own `inet_tcp_dist`, stays). TRUST's plaintext link (`plaintext_test_only`, `src/shim/bees_trust_link_plain.part`) is
   removed. Multiplexing is not chosen by configuration any more. The application chooses it through the BEES API.
4. **The old readers move out of `src`.** The `(:store)` readers (`src/config/dangerous_bees_cfg_*_store.silica`),
   `tools/bees_conf.py` and the `bees_pack` packer become application-side code under `examples/` and `tools/`. They
   read the files and call the new functions. Trials keep a working way to load their configuration.

## 2. What changes, area by area

Today BEAM and TRUST take nothing at run time. `tools/bees_conf.py` reads `bees.config` when the program is built.
The generators then bake the values into generated units (`beam_conf`, `bees_peers`, `bees_trust_conf`,
`bees_trust_mfa`, the decode limits of `bees_msgs`), and the node code calls those units' constants.

### BEAM

- `beam_start(c, io_ms, tick_ms, cookie_path)` (`src/shim/beam_node_edge.part:207`) becomes
  `beam_start(app, cfg)`. `cfg` is the record `{ node, net, time, auth, links, tls }`; the new `tls` group holds the
  CA, certificate and key paths. It replaces every `beam_conf@...` and `bees_peers@...` constant read in
  `beam_node_edge.part`, `dangerous_beam_net.silica`, `dangerous_beam_tls.silica` and `bees_dist.silica`.
- `beam_check(cfg) -> (:ok, cfg) | (:error, why)` runs every check (section 3). `beam_start` calls it first and starts
  nothing on an error.
- `tools/bees_config_beam.py` stops writing `beam_conf.silica`. The `.beam` manifest's gen lines are program source,
  not configuration, so `beam_peers` generation stays.

### TRUST

- `trust_boot()` and `trust_start()` (`bees_trust_node.part:40,88`) and the mux start (`bees_trust_mux.part:106`)
  become `trust_start(app, cfg, mux)`. `mux` is the application's multiplexing choice.
- `trust_check(cfg)` takes over the work of the Python-computed `boot_error`.
- The whitelist stops being generated code (`bees_trust_conf@permitted/4`). It becomes a table in `cfg.peers`, looked
  up at run time.
- `tools/bees_config_trust.py` stops writing `bees_trust_conf`.
- `tools/bees_trust_gen.py` stops choosing the link and mux parts from the config. Both the TLS link and the mux
  code are always built.

### TEMPUS

- TEMPUS links are already TLS only. There is no plaintext link, and `control_test_only` was removed on 2026-11-20 (tempus-design.md OQ-20). What is new: `boot_why` refuses a `net.spec` with no certificate or no key, so a node cannot start without TLS credentials.
### TEMPUS

- The application already passes records (`idn`, `net`, `sz`, `drv`, `lim`; `src/tempus/bees_tempus_node.part:6-33`).
  What remains: the checks that live only in `tools/bees_tempus_conf.py` move into `boot_why` and `lim_why`.
  **Done in step 1 (see 5a).**
- The bridge's TRUST side (`tempus_bridge_start`) still reads `bees_trust_conf`. It takes the trust `cfg` record
  instead.

### Decode limits (D47)

- `frame_size_max`, `args_len_max` and `term_depth_max` are baked into `decode` literals today
  (`bees_dist_gen.py:220,291`, `bees_wire_gen.py:1622`, `bees_trust_gen.py:27,95`). They become one literal ceiling
  for each limit, as D47 rules.
- Each configured value is then checked at run time, below its ceiling:
  - the frame size by `unframe`'s cap;
  - the argument length and term depth by a check on the bytes before `decode`. `bees_etf_scan` is the starting
    point.

## 3. Checks that live only in Python today and must move into BEES

The packer and the generators check these values, but no Silica code does. A value passed straight in would skip
them, so each one moves into `beam_check`, `trust_check` or `boot_why`:

- **Fixed choices:** `mode`, `auth`, `transport`, the EPMD mode, `tls_verify`, and the TEMPUS spellings. Silica only
  bounds their length today.
- **Addresses:** `listen_form`, `dial_check`, the IPv4 and host-name forms, `is_loopback`.
- **Rules across fields:**
  - a cookie is required when `auth` is cookie;
  - TLS options are required, and BEAM needs a CA file;
  - `classical_allowed_certs` must name whitelist entries;
  - no TLS options under `tcp`.
- **Whitelist and pins:** spec syntax (`parse_spec`) and duplicate fingerprints.
- **Fingerprints:** BEES never checks a passed `fp` against its certificate. Under decision 2 the certificate is a
  path, so BEES computes the SHA-512 of the certificate's DER through OpenSSL from that path and compares the result.
- **Limits:** caps at or below the decode ceiling. The exact TEMPUS ranges (port 1..65535, `shuffle_timeout`
  100..60000, and the rest of `bees_tempus_conf.py:49-60`).
- **Files:** that each path names a readable file, and that a key file's mode & 077 is 0. The cookie file is checked
  again in C at each read.

## 4. What moves or goes

- **Moves:**
  - `src/config/*` moves to an application-side reader under `examples/`.
  - `tools/bees_conf.py` and `tools/bees_pack*.py` stay in `tools/`, as the trials' way of loading
    `bees.config`. A trial's `main` builds the record and calls `beam_start` or `trust_start`.
- **Removed:**
  - `bees_trust_link_plain.part`, and plaintext TRUST.
  - The generated `beam_conf` and `bees_trust_conf` units.
  - `boot_error`.
- **Trials touched:**
  - every BEAM trial (`n1_*`, `n2_*`, `m3_*`, `x1_interchange_beam`);
  - every TRUST trial (`n3_*`, `n4_trust_tls`, `n5_*`, `x2_interchange_trust`);
  - `c3_tempus_bridge` and the other bridge trials;
  - `d2_store_config` and `d3_store_node`.
- **Plaintext TRUST trials** (`n3_trust` and any trial that runs plaintext) move to TLS or are retired.

## 5. Order of work

1. **Records and checks.** Write `beam_check`, `trust_check` and the TEMPUS check additions. Write trials that feed
   each check good and bad records. No node changes yet.
2. **BEAM.** Pass `cfg` through `beam_start`, remove `beam_conf`, and port the BEAM trials.
3. **TRUST.** Pass `cfg` and `mux`, make the whitelist a table, remove plaintext and `bees_trust_conf`, and port the
   TRUST trials.
4. **Bridge.** The bridge's TRUST side takes `cfg`.
5. **Decode limits.** Move to ceilings plus run-time checks.
6. **Move the readers** out of `src`, and update `bees-config-file.md`, `src/README.md` and the roadmap's D46 and
   D47 lines.

## 5a. Step 1 status (2026-12-03, written by Opus while Fable was rate-limited)

Written and run on the Mac on 2026-12-03 (k1_config_checks: every case gives the line expected; c4_tempus_boot, t0_tempus_clock and t3_tempus_nodes pass with the edited boot check). The Linux goldens of k1 are not recorded yet:
- `src/config/bees_check.silica`: the shared checks (address kinds, host names, loopback, listen and dial forms, node names,
  paths, integer and length bounds).
- `src/config/bees_check_beam.silica` (`check/1`) and `src/config/bees_check_trust.silica` (`check/1`): each answers
  `(:ok, cfg) | (:error, { field, text })`. The record shapes are in each file's head.
- TEMPUS `boot_why` (`src/tempus/bees_tempus_node.silica.in`):
  - the exact ranges of `tools/bees_tempus_conf.py`: `shuffle_timeout_ms` 100..60000, the join delays 100..3600000,
    `clock_skew` 0..300 s, `clock_back_limit_s` 0..86400, `clock_read_ms` 100..60000, store `tick_ms` 100..3600000;
  - `mst` must be `ms` as text;
  - new and checked after every earlier refusal, so earlier refusals keep their lines: the listen text, the TLS
    credentials (`tempus_spec` names a certificate and a key), and the sentinel list's form.
- `trials/k1_config_checks`: one line per case; the Mac golden is `checks.macos_applesilicon.scout`.

Decisions made while writing (the user approved the first and the last on 2026-12-03: derived values leave the records, and sentinels are not required):
- **Derived values leave the records.** The application passes what the configuration says. BEES derives the carrier
  texts (`listener`, a link's `address`, `resolve`) in step 2. So the BEAM record has no `listener`, and a link is
  `{ name, dials, by_epmd, host, port }`.
- **BEAM timing is checked as values.** `io_ms` must be 1..3600000 and `tick_ms` 0..io_ms (0: no net tick). This is wider
  than `net_ticktime_s` (4..3600 s) allows, because the trials' M3-style variants pass io_ms 1500 or 3000 and tick_ms 0,
  values that used to bypass the configuration (beam_start took them as arguments).
- **Trust pins carry the server certificate's path**, `{ addr, cert, fp }`, so step 1b can compare the fingerprint.
- **The trust whitelist's default spec is `none` or `any` only**, as the store's 16-byte field allows today.
- **Sentinels are not required.** `tools/bees_tempus_conf.py` requires sentinels of every role but sentinel. That rule
  is NOT made in `boot_why`, because bridges and some tempus nodes are started with `sents: ""` today (c3, c11, c16,
  c19, c20). If the rule should hold, those trials change.

Step 1b (2026-12-03): files are checked where they are opened, not in the check modules. The check modules are plain units,
and a plain unit cannot call a foreign function. Their `files_why` stays empty, and each file is checked where it is opened:
- **TRUST and BEAM keyfiles:** `bees_tls_open` (`native/tls/silica_bees_tls.c`) refuses a keyfile that is not a regular
  file, or whose mode & 077 is not 0, with the new code 11 (`BEES_TLS_E_KEY_MODE`, "tls_key_mode"). TEMPUS keys were never
  under this rule and are not checked.
- **The cookie file:** already checked in C at each read (`native/src/silica_bees_beam.c`: a regular file, mode & 077 == 0,
  1 to 255 bytes of ASCII 32..126).
- **Missing or unreadable certificate, key or CA files:** OpenSSL fails to load them, and the open is refused with
  `tls_identity_error`, as before.
- **Fingerprints are not compared with certificate files.** That would make BEES read the whitelist's and the pins'
  certificate files, which is what this branch removes. The application computes `fp` from the certificates it reads,
  and BEES checks the fingerprint's form. A peer is still matched by the fingerprint of the certificate it presents in
  the handshake.

## 5b. Step 2 design (BEAM), 2026-12-03

**2a, written:** `src/config/bees_beam_conf.silica`. `derive(cfg) -> K` works out at run time every value the generated
`beam_conf` unit held as a constant: the carrier texts, each link's address and EPMD lookup address, `resolve`, the TLS
credential texts, `register_epmd`, the boot summary and the banner. `link_of(k, i)` is peer i's link values. The
k1 trial prints K for three records.

**2b, the node code.** Every `beam_conf@X()` read in `src/shim/beam_node_edge.part`,
`src/inter_nodal/dangerous_beam_net.silica`, `dangerous_beam_tls.silica`, `dangerous_beam_auth.silica` and
`bees_dist.silica` becomes a read of K:
- **Start:** `beam_start(c, cfg)` replaces `beam_start(c, io_ms, tick_ms, cookie)`. It calls `bees_check_beam@check`. On an
  error it prints `[bees] configuration refused: FIELD: TEXT` and starts nothing, as `trust_boot` does (exit 1 is the
  application's). Otherwise it calls `derive` and passes K down. The M3-style variants that passed other timing or
  cookie values now pass a record with those values.
- **D16:** at start, `cfg.links` must name the manifest's peers in the manifest's order (`bees_peers@peer_count`,
  `bees_peers@peer_name(i)`), and `cfg.node.name` must be the manifest's node. A mismatch is refused like a check error.
  Peer names are atoms of the program (D16), so the manifest stays the source of the names and the configuration
  gives each one's role, host and port.
- **Actor state:** each actor that read `beam_conf` gets K, or the few values it needs, in its state:
  - `conn` (tls, frame_max, creation, auth_cookie, the links);
  - `asm` (tls, frame_max);
  - `lsn` (register_epmd, epmd_address, the node name);
  - `epm` (open_ms, open_text, node_short, the link's values);
  - `nrd` (redial values);
  - the TLS link actors (the credential texts, open_ms).

  The state types are spelled out in every signature, so this is mechanical but wide.
- **SD-35 constrains this (found 2026-12-03).** A long-lived actor must keep no heap value (no string, no list) in its
  state. Otherwise every dispatch takes the whole-state copy, and its memory grows about 1 MiB per dispatch
  (silica-defects.md). `conn`, `tx`, `lsn`, `slot` and `nrd` are long-lived, so they get only scalars:
  - `tls`, `auth_cookie`, `frame_max`, `creation`, `register_epmd`, `open_ms`, the redial values;
  - each peer's role as bits of one int64 (`link_dials_of(i)` becomes a bit of a mask).

  The texts are needed only at a few moments: a dial and a redial (the link's address, host and EPMD lookup), the EPMD
  registration (`epmd_address`), the TLS open (the credential texts), and the EPMD actor's audit lines (`node_short`,
  `peer_short`). They are kept once, by a HOLDER actor (`bees_beam_conf@hold`: its state is K, and it answers every call
  with K and its state unchanged), and asked for at those moments. `epm` is short-lived and may take the texts it needs
  in its state. Step 2a's probe in k1 builds a holder, asks it twice and gets K back. The compiler gives no W2300 for it (Mac, 2026-12-03).
- **`bees_dist.silica:245` (`beam_conf@frame_max`):** the caller passes the value.
- **TLS or TCP at run time:** BEAM keeps both transports. `transport` is a configuration value, so both
  `beam_tls_edge.part` and the TCP path are built into every BEAM program, and the choice is a `case` on `k.tls`.
  `tools/bees_edge_gen.py` stops choosing between `beam_tls_edge.part` and `beam_tls_none.part`. Every BEAM program
  then links the TLS archive.

**2c, the generators and the trials.** `tools/bees_config_beam.py` stops writing `beam_conf.silica`. In its place it
writes an APPLICATION-side unit for the trials, `beam_app.silica`, with `fn cfg()`: the record literal from
`bees.config` through `tools/bees_conf.py` (the trials' reader, moved out of BEES's own code in step 6). The trial roles
call `beam_start(c, beam_app@cfg())`. The roles that read `beam_conf@...` themselves (nine files, n2_*) read the record
or K instead. The boot summary and banner keep their text, so the goldens should not change except where a line came
from the old start signature.

## 5c. Step 2 status (2026-12-03, written by Opus while Fable was rate-limited)

**Built and run on the Mac.** The BEAM node takes its configuration at run time:
- **`beam_boot(cfg)`** runs the checks and the D16 match with the manifest, and refuses a tls configuration in a program
  built without the TLS link. **`beam_start(c, cfg)`** boots, derives K and starts the holder and the node.
- **Long-lived actors keep scalars** (kc, fm, the holder's reference). The texts come from the holder.
- **`tools/bees_config_beam.py`** still writes `beam_conf.silica`, now as the trials' APPLICATION-side unit. It adds
  `cfg()` and `cfg_with(io_ms, tick_ms, cookie)`, and BEES reads none of it.
- **Every BEAM leaf** (49 Makefiles) uses `bees_check_beam` and `bees_beam_conf`, and its lib links `bees_check`,
  `bees_check_beam`, `bees_beam_conf` and `bees_addr`.

Results on the Mac:
- **Pass unchanged:** n2_gen, f1_fuzz_wire, c1_codec_live, n2_live and n2t_live (stock OTP), n1_frames, k1_config_checks
  (one line changed by the widened timing check).
- **n2_dist, n2t_pair, n1_addr, n2_reconnect, n2_mesh, n2_multilink:** every difference is the first boot line. The
  summary now prints the timing the node runs with, which is a test variant's io_ms and tick_ms where one is passed. It
  used to print bees.config's values even when the variant overrode them.
  - The goldens were updated for that line only: 63 Mac goldens, and the same line in 126 Linux goldens, changed only where
    the Linux line matched the Mac's old line.
  - The Linux goldens were not recorded by running.
- **Not run:** n2_soak, x1_interchange_beam (needs the Linux hosts).
- **Not caused by this change:** n1_addr's build prints `(manifest):1: redial: required ...` from its `bees_atoms` step for
  five leaves without failing them. The tools that print it are unchanged on this branch. It was not investigated.
- **`tools/test_bees_beam_tls.py`:** its three text checks of the parts were updated to the new hook signatures; 15 of
  15 pass.

W2300 in the BEAM build: asm (`rx`, known, SD-35's one worked-around actor), epm (short-lived), the trial's raw owner, and
the language's `dangerous_tcp_carrier`. None for conn, lsn, tx, slot, nrd or the TLS link actors.

## 5d. Step 3 decisions (the user, 2026-12-03)

- **Registered names come from the application.** TRUST registers one actor name (an atom) per whitelisted peer, per
  pinned server, and per pinned server's session manager on a multiplexing node. They used to be generated from the
  whitelist at build time (`a_bees_trust_peer_i` and the rest).
  - Now the application passes them to BEES through the API as lists, one per kind, and they are atoms of the
    application's own program.
  - BEES checks them as unchecked input: each list matches its entries (the peers, the pins) one to one, and no atom is
    given twice.
- **Plaintext trials.** n3_trust and n5_trust_mux are retired; n4_trust_tls and n5_trust_mux_tls cover the same behaviour
  over TLS. f1_fuzz_wire's two plaintext TRUST leaves are converted to TLS, or retired if the fuzzer cannot speak TLS.

## 5e. Step 3a status (2026-12-03)

**Built and run on the Mac.** `src/config/bees_trust_values.silica` works out at run time every value the generated
`bees_trust_conf` held:
- `names_why(cfg, names, mux)`: one name per whitelist entry and per pinned server, one session manager per pinned server
  when the node multiplexes and none otherwise, and no atom twice;
- `derive(cfg, names, mux) -> T`: the listen text, the timeouts as uint64, the TLS credential texts with the D44 flag, the
  session values, and the summary in tools/bees_config_trust.py's words;
- `peer_index`, `peer_of`, `server_index`, `server_of`, and `permitted`: the whitelist gate as a table lookup, given the
  atoms' spellings;
- `hold`: T's holder, bees_beam_conf@hold's twin.

The TRUST record gains `session.more.slots_max` (session_slots_max; 0 for no limit). k1_config_checks prints the names
cases and T for one record, one per connection and with sessions.

**Step 3b, the node code (done as written below, except the decode limits: see 5f).** `bees_trust_node.part`, `bees_trust_mux.part`, `dangerous_bees_trust.silica`,
`dangerous_bees_tls.silica` and `dangerous_bees_trust_mux.silica.in` move from `bees_trust_conf@...` to T, in the same
way as step 2: scalars in long-lived actor states, texts and names from the holder.
- `trust_boot(cfg, names, mux)` and `trust_start(cfg, names, mux)` replace the argument-less pair.
- The plaintext link and `self_fp` go.
- `tools/bees_trust_gen.py` stops choosing parts from the configuration.
- The decode literals of `bees_trust_mfa` (args_len_max + 1, term_depth_max) cannot come from the configuration at build
  time any more. They become the ceilings (4294967295 and 128), with the configured limits checked at run time before
  `decode`: step 5's work, needed here.

## 5f. Step 3b status (2026-12-03)

**Written, not compiled and not run.** The TRUST node takes its configuration at run time. Nothing in BEES reads
`bees_trust_conf` any more.

### The API

- **`trust_boot(cfg, names, mux) -> int64`** checks, in this order: `bees_check_trust@check`, `bees_trust_values@names_why`,
  then the rules of the program (below). On a refusal it prints `[trust] boot refused: FIELD: TEXT` and
  `[trust] no actor was started` and answers 1. Otherwise it prints the TLS banner and the summary and answers 0.
- **`trust_start(cfg, names, mux) -> atom`** makes the same checks without the banner. It answers `:error` on a refusal
  (the two lines are printed) and `:ok` when the node is started.
- **`trpc_call`, `trpc_cast`, `trpc_close`, `trust_reset`, `trust_shutdown` and `trust_metrics_dump`** keep their
  arguments. They work only after `trust_start` answered `:ok`.
- **`trust_link(c, addr)`** (the trials' hostile clients) takes the pinned address it dials. It was `trust_link(c)`.

### The rules of the program, checked by `trust_boot` after the record and the names

- `trust.args_len_max: N (the program's .trust manifest) is above frame_size_max M`.
- `mux: this program was built without the session code ...`, when `mux` is true and the session units are not built.
- `trust.session.max_inflight: N is above the rows of the program's session tables, R`, when `mux` is true.
- `names: a name is one of BEES's own registered names`: `bees_trust_holder`, and in a program built with the session
  code `bees_trust_listener` and `bees_trust_metrics`.

### The holder, and what each actor keeps (SD-35)

`trust_start` derives T, starts the holder (`bees_trust_values@hold`, asked with the int64 0) and a second small actor,
registered as `bees_trust_holder` (a new atom of `src/trust/bees_trust.atoms`), whose state is the holder's reference.

- **Why the second actor.** `trpc_call` and the other functions of the root unit have no state and no handle, so they find
  the holder by a registered name (`call_registered`). The actors of the `dangerous_` units get the holder's reference in
  their state and ask it with `call`, as step 2's actors do.
- **The scalars are packed words** (`bees_trust_values@word_a`, `word_b`, `word_t`, `word_s`, `word_v`, `word_l`, with one
  reading function per value). The bounds of `bees_check_trust` keep every part inside its width.

| Actor | New state fields | The holder is asked |
| --- | --- | --- |
| `tpeer` (one per whitelist entry) | `kb`, `h` | for the fingerprint, only when it writes an audit line |
| `tcache` (one per pinned server) | `kb` | never |
| `tlsn` (listener) | `h`, `ka`, `kt` | once, for the listen text of its "listening on" line |
| `tconn` (server connection) | `h`, `ka`, `kt` | for the fingerprint's index, the peer's registered name (each message to its `tpeer`), the fingerprint of an audit line, and the permission gate |
| `tcli` (client call) | `cname`, `ka`, `kt` | never (the root unit gives it its cache's name) |
| `ttls` (TLS link) | `kh`, `tm` | twice: the credential text when the carrier is up, the pin and the D44 marker when the handshake has finished |
| `ttlsl` (TLS listener) | `kh`, `tm` | never (it hands both to each accepted link) |
| `mlsn` (session listener) | `h`, `ka`, `kt`, `ks`, `kv` | once, as `tlsn` |
| `msess` (session connection) | `h`, `ka`, `kt`, `ks`, `kv` | as `tconn`, for each request it admits |
| `mcli` (session client) | `cname`, `ka`, `kt` | never |
| `msup` (session supervisor) | `kt` | never |
| `mpend` (pending table) | `mgr`, `kt`, `mc` | never |
| `trust_mgr` (session manager, root unit) | none | when it opens a connection (through `call_registered`) |

The root unit asks the holder once for each `trpc_call`, `trpc_cast`, `trpc_close`, `trust_reset`, `trust_shutdown` and
`trust_metrics_dump`, and once more when a session manager opens a connection.

**Cost to watch.** Each question copies T, with the whole whitelist. A server connection asks about eight times for one
request, and a session about twice for each request. If that shows in the rate trials, the holder can answer narrower
questions (one entry, one lookup).

### TLS only

`src/shim/bees_trust_link_plain.part` is deleted, with every plaintext path: the `tls()` branches, `self_fp`, the stand-in
fingerprint a client sent first, and the plaintext banner. `tools/bees_trust_gen.py edge` always pastes the TLS link.

### The session code is a build option of the program

The mux code cannot be built into every TRUST program: its tables are records of scalars (SD-35), so their number of rows
is fixed when the program is built.

- `tools/bees_trust_gen.py mfa --sessions ROWS` writes the session units with ROWS rows (1 to 64).
- `tools/bees_trust_gen.py edge` pastes `bees_trust_mux.part` when the session units are in `lib/` beside the root unit.
  It reads no configuration. `edge --use UNIT` adds the application's own units to the root unit's `use` lines.
- Whether the node multiplexes is `mux` at run time. In a program built with the session code, `mux` false runs N3's
  listener and client. `mux` true needs `session.max_inflight` at or below ROWS.
- With ROWS above `session.max_inflight`, a client's pending table can hold up to ROWS calls on one session. The server's
  own `max_inflight` still pauses it. The trials build with ROWS equal to `max_inflight`, as before.

### The decode limits are the program's (the user, 2026-12-03)

`args_len_max` and `term_depth_max` are not configuration any more. They come from the program's `.trust` manifest when
the program is built.

- **The manifest** takes two optional lines, `args_len_max N` (0 to 4294967295) and `term_depth_max N` (1 to 128), each at
  most once over the manifests given. `tools/bees_trust_gen.py` writes the decode literals of `bees_trust_mfa` from them.
  - Without `args_len_max` the literal is the ceiling 4294967295. The frame cap (`unframe`'s run-time `frame_size_max`)
    bounds the arguments, which are inside one frame.
  - Without `term_depth_max` it is 32. `--depth N` (a node that serves TEMPUS calls) still overrides it.
- **`bees_trust_mfa` gives the values as functions:** `args_len_max()` (-1 when the manifest gives none) and
  `term_depth_max()`. BEES code reads them there: the frame walk of `bees_trust_frame` (`parse_first`, `parse_req`,
  `parse_reply`, `parse_session`) in `dangerous_bees_trust` and `dangerous_bees_trust_mux`, and `trust_boot`.
- **The record lost them.** `limits` is `{ frame_size_max, suspicion_limit }` in `bees_check_trust` (the type, the two
  bounds and the args-above-frame rule are gone) and in `bees_trust_values`. T lost `args_len_max` and `term_depth_max`.
- **The summary line is unchanged.** T holds it in two parts, `summary` and `summary_end`.
  `bees_trust_values@summary_of(t, args_len_max, term_depth_max)` puts the manifest's values between them. Without an
  `args_len_max` line it prints the frame cap, which is what the old default printed.
- **The boot rule** is the first of the program's rules above.
- **Trials:** every `args_len_max` and `term_depth_max` of a TRUST leaf's `bees.config` (and `bees.config.in`) moved into
  that leaf's `.trust` manifest (23 manifests; `examples/trust_mesh/roles/mesh.trust` serves its five nodes).
  `tools/bees_conf.py` still accepts the keys. `tools/bees_config_trust.py` does not pass them.
- **A leaf that never set `args_len_max`** used to get its frame cap as the decode literal. It now gets the ceiling. The
  frame walk still refuses a longer args value at run time.

### The generators and the trials

- **`tools/bees_config_trust.py`** writes `bees_trust_conf.silica` as the trials' APPLICATION-side unit: `cfg()`, `names()`
  (the atoms it declares in `bees_trust_conf.atoms`), `mux()`, and the values the roles read themselves (`port`,
  `server_addr`, `server_count`, `self_fp`).
  - The reader's own verdict and notes stay on the application's side: `refused()` prints the old two lines for a
    `bees.config` the reader refused, and `noted(b)` prints the reader's notes after a boot that went on.
  - It writes the session units when the file writes `trust.session`, and removes them when it does not. This is the
    trials' build choosing the build option.
  - A `bees.config` without `node.name` gives the record the stand-in name `trust_node`.
- **`tools/bees_conf.py`** keeps the certificate path of each whitelist entry and each pin (`peer_paths`,
  `server_paths`), because the record names them.
- **Roles:** the 36 roles that called `trust_boot()` and `trust_start()` bind `cfg()`, `names()` and `mux()` and pass
  them. The boot line is `refused()` first, then `noted(trust_boot(...))`. Four roles pass `server()` to `trust_link`.
- **Makefiles:** 48 `mfa` lines lost `--config bees.config`, and 82 `edge` lines gained `--use bees_trust_conf`.
- **Leaves:** 52 `lib/` directories link `bees_check`, `bees_check_trust`, `bees_trust_values` and `bees_addr`.
- **Tests:** `tools/test_bees_trust_mux.py`, `test_bees_config_trust.py` and `test_bees_conf.py` test the new text. Every
  tool test passes except the known missing Linux goldens of k1.

### First compile (2026-12-03)

- k1 builds and passes.
- E3010 in `trust_link` (`bees_trust_link_tls.part`): its sequence declared `concurrency` and called nothing that needs it. Fixed there and in `trpc_open` (`bees_trust_node.part`), which had the same mistake. The other new sequences were read again: each declared effect has a direct use.
- W2300 on `ttls` is not new: the unit's head and silica-defects.md (SD-35, TLS) record it for `ttls` before this step ("the result shape is not analysed"). The state return was left as it is.

### After the first trial run (2026-12-03)

Passing on the Mac: n4_trust_tls 11/11, n5_trust_mux_tls 12/12, n3_trust_frames, c3, c19, c11, c16, d2_store_config 18/18.

- **`bees_trust_holder` is not a wire atom.** It was added to `src/trust/bees_trust.atoms`, which with
  `src/tempus/bees_tempus.atoms` is the wire's atom set: the extension clients check their own lists against the two files
  (c10 and c17 failed). It moved to a new manifest, `src/trust/bees_trust_local.atoms`, for atoms that are local to a TRUST
  program and never on the wire. Every TRUST leaf's `lib/` links it, so `tools/trial.mk` collects it with the other
  manifests. No client's atom list changed.
- **f1_fuzz_wire, plaintext leaves (the user's ruling: convert, or retire where converting cannot work).**
  - `nodes/ts` and the surface `trust_plain` are retired. `ts` duplicated `tt`, the same server over TLS. They are out of
    the trial's `NODES` and `SMOKE_CASES`, f2's `NODES`, the driver's surfaces and runners, and the README.
  - `nodes/tc` is a TLS client now: identity `b.pem` and its key from `trials/n4_trust_tls/certs`, the driver's address
    pinned to `a.pem`. It builds with the TLS link.
  - **The surface `trust_client` waits.** `tools/bees_fuzz.py` cannot act as a TLS TRUST server: its `TrustClient` runner
    listens on plain TCP and reads the 64-byte stand-in identity a plaintext client sent first. No TLS server was written
    into the fuzzer. The driver refuses `trust_client` (and `trust_plain`) by name with the reason, and neither is in the
    default surfaces. Finding F1-3 was found on `trust_client`, so that surface has no coverage until the server exists.
  - The smoke golden loses its 24 `trust_plain` cases (116 cases, not 140). The goldens were not edited.
- **c20_tempus_calls:** one line of node a's output moved by two lines in one run. It is being rerun to see whether it is a
  race; nothing was changed for it.

### Left for the main session

- **Compile and run.** Nothing was built.
- **`trials/k1_config_checks/checks.silica`** was not edited (its generator is outside the repository). It needs:
  - the TRUST record's `limits` as `{ frame_size_max: int64, suspicion_limit: int64 }` in every signature and helper
    (`k_lim` takes two values);
  - the cases `trust_args_above_frame` and `trust_depth_above` removed, or moved to a boot trial;
  - T without `args_len_max` and `term_depth_max`, with `summary_end: string` after `summary`, in every signature;
  - the summary printed with `bees_trust_values@summary_of(t, args, depth)`, and its golden lines recorded again.
- **Retire n3_trust and n5_trust_mux.** Their roles were updated like the others, but they are plaintext: their
  `bees.config` names no key file, so `trust_boot` now refuses them (`trust.tls_opts.keyfile`).
- **f1_fuzz_wire:** done, see "After the first trial run" above. Left: a TLS TRUST server in the fuzz driver for the
  `trust_client` surface, and the smoke goldens.
- **Goldens.** Expected changes: no plaintext banner anywhere; a boot refused by BEES now names the record's field
  (`FIELD: TEXT`) and not a `bees.config` line. A file the reader refuses still prints the old line, from `refused()`.
- **Step 4** (the bridge) is not started, but the bridge roles already pass the three values, and
  `src/tempus/bees_tempus_bridge.part` reads nothing of `bees_trust_conf`. **Done by 3b** (checked with `git grep` in step 6:
  nothing under `src/tempus` mentions `bees_trust_conf`).
- **A client role that goes on after a refused boot** (the client roles call `trust_start` whatever `trust_boot`
  answered) gets the refusal lines a second time from `trust_start`, and its first `trpc_call` then fails, because no
  holder is registered.

## 5g. Step 5 status (BEAM decode ceiling)

**Written, not compiled and not run.** The tool tests were run (`test_bees_dist`, `test_bees_gen`, `test_bees_conf`,
`test_bees_wire_gen`, `test_beam_dist`, `test_bees_beam_tls`: all pass). Two leftovers baked `bees.config` values into
code BEES generates. Both are gone.

### The decode literals of `bees_msgs` are the ceiling (D47)

- **`tools/bees_dist_gen.py`:** `limits_arg(ty)` always writes `max_bytes: 4294967295` and `max_length: 4294967295`
  (`BEAM_FRAME_MAX`). `max_depth` is still the type's nesting plus one. `generate_msgs(out_dir, msgs, extra_atoms)`,
  `recursive_msg(name, ty)` and `limits_arg` lost their `frame_max` argument. `generate` no longer passes
  `link["frame_max"]` to them.
- **`tools/bees_wire_gen.py`:** `Split(limits_arg, result_type)` and `split_msgs(msgs, limits_arg, result_type)` lost
  `frame_max`. `Split.CEILING` (4294967295) is the literal of the buf node's `max_bytes` and of
  `bees_codec_kinds@frame_check(frame, ...)` in a split message's `dec_<name>`. A buf's `max_length` is still its declared size.
- **The run-time check** is the one that already exists: the unframe cap (`fm`, the record's `time.frame_max`, in BEAM
  mode; `bees_peers@frame_max()` in the language-transport mode) bounds every frame, and a term and every list in it are
  inside one frame. This is 5f's reasoning for TRUST's `args_len_max`.
- **`bees_peers@frame_max()`** is still generated from `bees.config`. The language-transport mode (`bees_node_edge.part`,
  `dangerous_bees_net.silica`) is not in this plan and was not touched.

### `beam_peers` reads nothing of `beam_conf`

`beam_peers` is a BEES-side unit, and `beam_conf` is the application's. `tools/bees_config_beam.py` now writes:

- **`start_proxies(idx, tx, mgr, cr, fm)`** (was `/3`) and `start_proxies_p<i>(tx, mgr, cr, fm)`. `cr` is the node's
  creation and `fm` its frame cap.
- **Each proxy's state** is `{ tx, id, cr, fm }` (was `{ tx, id }`), and **each pending table's state** has `cr` and `fm`
  after `id` (`g<k>_init(tx, cr, fm)`). Both are int64, so SD-35 holds: no heap value in a long-lived state.
- **The reads:** `st.cr` where `beam_conf@creation()` was (the pid and the ref of a gen call, `gen_answer`, REG_SEND's
  From pid, a handed-out pid), and `st.fm` where `beam_conf@frame_max()` was (`reg_send_body_max`).
- **No `use beam_conf;`.** The forwarders, the reapers, the answer actors and the call workers needed neither value.

The callers:
- `src/shim/beam_node_edge.part`, `beam_dial`: `beam_peers@start_proxies(i, t, rd, k.creation, nd.fm)`.
- `src/inter_nodal/dangerous_beam_net.silica`: `start_peer(tx, peer, mgr, cr, fm)`, called by `on_go` with
  `k_cre(st.kc)` and `st.fm`.

`git grep 'beam_conf@'` (without `bees_beam_conf@`) now finds only the trials' roles, which are application code, and
old spike documents. Two comments in `bees_dist.silica` and `dangerous_beam_auth.silica` were reworded.

### Tests

- `tools/test_bees_wire_gen.py`: the expected `bees_msgs` of n1_limits has the ceiling where it had 65536.
- `tools/test_bees_conf.py`: the n2_multilink hub's `beam_peers` has the new `start_proxies_p0` signature and no
  `beam_conf`.
- `tools/test_bees_dist.py` and `tools/test_bees_gen.py` needed no change: their literals were already the default, 4294967295.

### Generated code that changes

- **`beam_peers.silica` changes in every BEAM leaf:** c1_codec_live, f1_fuzz_wire (bl, bd), n1_addr, n2_dist, n2_gen,
  n2_live, n2_mesh, n2_multilink, n2_reconnect, n2_soak, n2t_live, n2t_pair, x1_interchange_beam.
- **`bees_msgs.silica` changes in every leaf whose `bees.config` sets `beam.frame_size_max`** and has a message with a
  string, a list or another variable-sized type: 4096 in n2_dist, n2_live, n2t_live, n1_addr, f1_fuzz_wire (bl, bd),
  x1_interchange_beam, m3_dist and m4_demo; 65536 in c1_codec_live, c1_codec_nodes, n1_limits, c1_codec_set,
  c1_codec_map, c1_codec_termmsg and c1_codec_wide; 1024 in c1_codec_sum, c1_codec_optref and c1_codec_buf; 9437184 in
  n1_frames node a. A leaf that sets no cap already had the ceiling.

### Goldens

- **Nodes over a link (BEAM or language transport): no line should change.** A frame above the cap is still refused from
  its length by `unframe`, before any decode. A frame inside the cap could never reach the old `max_bytes`. One kind of
  payload gets another reason (a length field that claims more than the old cap: the last point below), in no golden today.
- **The in-memory codec trials go through `unframe` (the user, 2026-12-04).** They called `bees_msgs@dec_<name>` and
  `bees_msgs@validate_named` on a frame directly, and printed the decode's own `too_large` for a frame above the file's
  cap. With the ceiling that frame would decode. So each of them now makes the node's run-time check first:
  - **Trials edited (`main.silica`):** n1_limits, c1_codec_sum, c1_codec_optref, c1_codec_set, c1_codec_map and
    c1_codec_buf. c1_codec_termmsg, c1_codec_wide and c1_codec_term have no case above the cap and were not edited.
  - **`cap_why(frame)`** gives the frame to `wireframe@unframe` (a fresh `:stream` state, cap `bees_peers@frame_max()`) as a
    carrier would: the 4-byte length first, then the body. It answers `:ok` when `unframe` hands the frame on, and the
    rejection atom otherwise. A frame above the cap is refused from its length, before any byte of the body is given.
  - **`in_<name>(frame[, r])`** and **`cap_named(frame, name)`** are `bees_msgs@dec_<name>` and `validate_named` behind
    `cap_why`. Every decode call of these six trials was changed to them, not only the cases above the cap.
  - The units gained `use wireframe;`, `use carrier;` (as n1_limits had) and, in c1_codec_sum and c1_codec_set,
    `use bees_peers;`. Every atom written is one of the language's fixed atoms (`:stream`, `:ok`, `:truncated`), so no
    `.atoms` manifest changed.
  - **`unframe` refuses with `too_large`,** the atom the decode gave. So the lines that printed `rejected too_large` or
    counted `too_large` for a frame above the cap are expected to stay as they are: n1_limits (1 line; its
    `refused of 200000 frames` line was always `unframe`'s), c1_codec_sum (3), c1_codec_optref (1), c1_codec_set (2),
    c1_codec_map (2), c1_codec_buf (2).
- **Two lines of c1_codec_sum are expected to change, and `unframe` cannot keep them.** A small frame whose length field
  claims 4294967295 was refused `too_long`, because `max_length` was the cap (1024). `max_length` is now 4294967295, so
  the claim is no longer above it. The decoder should now find that the bytes are not there:
  - `a binary whose length says 4294967295: {s,<<...>>}: rejected too_long` becomes, probably,
    `... rejected truncated`;
  - `item, a list whose count says 4294967295: rejected too_long` becomes, probably, `... rejected truncated`.

  The new reason is the language's and was not run. The refusal itself must stay. The same counts in c1_codec_set,
  c1_codec_map and c1_codec_buf are refused by BEES's own limits (1024 entries, the buf's declared size), which did not
  change.
- **The same change reaches a node over a link** for one kind of payload: a frame inside the cap whose string, binary or
  list length field claims more than the old cap. It was `payload refused too_long` and is now whatever the decoder says
  of the missing bytes. No golden of a link trial has such a line today (`too_long` appears only in c1_codec_live, for a
  kind's own limit). A fuzz run of f1_fuzz_wire may count it under another reason.

### Left

- **Compile and run.** Nothing was built. The new trial code to watch at the first compile: `in_<name>(frame, r)` of
  c1_codec_optref and c1_codec_buf takes a region and returns a value in it from a function that is not a `sequence`
  (the generated `dec_<name>` of a split message has the same shape).
- `development-plan/bees-config-file.md` 5.4 and section 11 carry a dated note of this change (2026-12-04).

## 5h. Step 6 status (readers moved)

**Written, not compiled and not run.** The `(:store)` readers are no longer BEES's. They are an application's example.

- **Moved with `git mv`** from `src/config` to `examples/config_reader`: `bees_cfg_beam.silica`, `bees_cfg_trust.silica`,
  `bees_cfg_beam.shapes`, `bees_cfg_trust.shapes`, `dangerous_bees_cfg_beam_store.silica` and
  `dangerous_bees_cfg_trust_store.silica`. `bees_check*.silica`, `bees_beam_conf.silica` and `bees_trust_values.silica`
  stay in `src/config`, because they are BEES's.
- **Symlinks** in `examples/store_node/lib` and `trials/d2_store_config/lib` now point at `../../../examples/config_reader/`.
- **`tools/bees_pack_gen.py`** writes and checks in `examples/config_reader` by default. `tools/test_bees_pack.py` reads
  the generated units from there.
- **Comments and docs** that named `src/config` for these units are fixed (`trials/d2_store_config`, `tools/README.md`,
  `bees-config-file.md`, `src/README.md`, roadmap D46 and D47).
- **To check by building:** `d2_store_config`, `d3_store_node` (the example `store_node`), and `tools/test_bees_pack.py`.

## 5i. Linux run (2026-12-04, aalang.org, linux_x86_64)

The branch at d4dbf2c was synced to `aalang.org` and built there with that machine's Silica (`~/silica`, branch
call-with-timeout at 666abc0a04, compiler silica-999929-linux-x86_64). Each trial ran with `make integrate`, one at a time,
against the `linux_x86_64` goldens.

- **Passed (30):** k1_config_checks, d2_store_config, d3_store_node, n1_limits, c1_codec_sum, c1_codec_optref,
  c1_codec_set, c1_codec_map, c1_codec_buf, c1_codec_nodes, c1_codec_termmsg, c1_codec_wide, m3_dist, m4_demo,
  m3_multilink, n2_dist, n2t_pair, n2_mesh, n2_multilink, n2_reconnect, n1_addr, n1_frames, c1_codec_live, f1_fuzz_wire,
  n2_live, n2t_live, n3_trust_frames, n4_trust_tls, n5_trust_mux_tls, c3_tempus_bridge.
- **The hand-edited Linux goldens held.** k1's, c1_codec_sum's two lines, f1's smoke goldens and the n2 boot lines
  all matched what Linux printed.
- **Skipped:** n2_gen. Its `platforms` file excludes Linux.
- **Not finished:** c4_tempus_boot. The compiler hit its 300 s limit while type-checking on this 2-core machine, so the
  trial never ran. A retry with `SILICA_COMPILE_TIMEOUT=1200` was stopped by the user before it finished.
- **Not run:** n2_soak and x1_interchange_beam.

## 6. Open points

- **Passing a record through `spawn`.** Each node's `cfg` must reach its actors' state. Large records in actor state
  have hit compiler limits before (SD-27..29), and Silica has no type alias, so every signature spells out the full
  record. The trials in step 1 should show early whether this is a problem.
