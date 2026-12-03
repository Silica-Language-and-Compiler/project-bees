# Configuration passed in by the application (branch `config-passed-in`)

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

**Next, step 3b, the node code.** `bees_trust_node.part`, `bees_trust_mux.part`, `dangerous_bees_trust.silica`,
`dangerous_bees_tls.silica` and `dangerous_bees_trust_mux.silica.in` move from `bees_trust_conf@...` to T, in the same
way as step 2: scalars in long-lived actor states, texts and names from the holder.
- `trust_boot(cfg, names, mux)` and `trust_start(cfg, names, mux)` replace the argument-less pair.
- The plaintext link and `self_fp` go.
- `tools/bees_trust_gen.py` stops choosing parts from the configuration.
- The decode literals of `bees_trust_mfa` (args_len_max + 1, term_depth_max) cannot come from the configuration at build
  time any more. They become the ceilings (4294967295 and 128), with the configured limits checked at run time before
  `decode`: step 5's work, needed here.

## 6. Open points

- **Passing a record through `spawn`.** Each node's `cfg` must reach its actors' state. Large records in actor state
  have hit compiler limits before (SD-27..29), and Silica has no type alias, so every signature spells out the full
  record. The trials in step 1 should show early whether this is a problem.
