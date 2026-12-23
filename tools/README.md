# tools/

Build and verification tools of BEES. This file documents the platform, golden-name, port and parallel-runner machinery
(2026-11-17); each script's header documents the rest.

## Platform and goldens

`tools/platform.mk` (make) and `tools/platform_id.py` (Python) say which platform a build is for:

| | macOS Apple Silicon | Linux x86_64 | Linux aarch64 (Raspberry Pi 5) |
|---|---|---|---|
| `BEES_PLATFORM` (the `native/` directory) | `macos` | `linux` | `linux` (the same directory) |
| `BEES_PLATFORM_ID` (golden name, same spelling as Silica) | `macos_applesilicon` | `linux_x86_64` | `linux_aarch64` |

Both default from `uname -s` / `uname -m` and can be set on the command line or in the environment.

A golden is the recorded expected output of a trial entry: `NAME.scout` (stdout, stderr and the exit code) and `NAME.golden_fail` (a
compile-fail trial's diagnostics). The platform identifier goes right before the extension, as in Silica's own trials
(`test.macos_applesilicon.sout`):

```
scenario.a.scout      -> scenario.a.macos_applesilicon.scout
hub.scout             -> hub.macos_applesilicon.scout
redial.check.scout    -> redial.check.macos_applesilicon.scout
x.golden_fail         -> x.macos_applesilicon.golden_fail
```

Not goldens, and unchanged: the run outputs `NAME.sout` and `NAME.cur_fail`, `NAME.wait_for_exit`, `.pair`, manifests, `*.txt`
measurements, the Erlang oracle vectors (`tools/etf_oracle/`, platform-free).

`make integrate` compares a run only with `NAME.$(BEES_PLATFORM_ID).scout`. With none the leaf fails loudly: `MISSING golden for
linux_x86_64 (record one on this platform with make record-golden): [leaf] file`. `make record-golden` writes the current platform's
goldens, leaving the others alone, so the Linux goldens (`NAME.linux_x86_64.scout`, recorded 2026-11-18) sit beside the Mac ones.
Makefiles use `$(GOLD_SUFFIX)` (`.macos_applesilicon`, `.linux_x86_64`, `.linux_aarch64`), Python uses `platform_id.golden_name("main.scout")`. Where
the outputs of the two platforms differ, and why, is listed in `native/linux/README.md` ("Goldens").

What a Makefile or a tool needs that differs between the platforms comes from `native/$(BEES_PLATFORM)/platform.mk` (`native/README.md`
lists the variables): in-place `sed` (`$(SED_I)`), the link flags, the OpenSSL rpath, this machine's non-loopback address
(`PLATFORM_LOCAL_IPV4`, `trials/n1_addr`).

## Ports

`tools/trial_ports.py` is the one table: trial name to a base port; each trial owns 100 ports from its base (`21000 + 100*k`, below the
Linux and macOS ephemeral ranges). Offsets within a trial are listed in the table. Files keep the numbers as literals (a manifest, a
`bees.config`, a role file and a golden must say what they say); `trial_ports.py check` (and `test_platform_and_ports.py`, run by
`python3 -m unittest discover -s tools -p 'test_*.py'`) fails when a trial's files name a port of another trial's block, when blocks
overlap, or when a trial that listens is missing from the table. Makefile recipes and tools that need a port ask it (`trial_ports.py port
n2_soak 0`; `n2_live.py` takes its private EPMD port from it; `trials/m4_demo/roles/gen_types.py` its manifests'). To add a trial that
listens: take `NEXT_BASE`, add the entry, put its ports in that block, bump `NEXT_BASE`. Never renumber an existing entry: a changed port
changes the goldens that print it. The spike documents keep the ports of their day.

## run_all_trials.sh

```
tools/run_all_trials.sh [-j N] [--compile-jobs N] [--only a,b] [--log-dir DIR] [--local-only | --remote | --no-remote]
                        [--hosts-file FILE] [--skip-native] [--no-kit] [--leaf-timeout SEC] [--list] [--dry-run]
```

- Local: `make -C native` once, `make check-compiler`, then `make -C trials/LEAF integrate` for each leaf, at most `-j` at a time (default
  cores minus one; env `BEES_JOBS`), the slowest first (seconds of the last run are kept in `trial_runs/timings.json`), then `make kit`.
- Compile cap: the Silica compiler runs inside `tools/with_slot.py`, so at most `--compile-jobs` (default 2, env `BEES_COMPILE_JOBS`) compile at
  once across all trials; runs are not limited by it.
- Logs: `trial_runs/STAMP/PLATFORM_ID/LEAF.log` (and `_setup.log`, `kit.log`, `results.json`); `trial_runs/` is ignored by git.
- Summary: one table (platform, trial, status, passed, failed, seconds, log), one total per platform, wall time. Exit status 0 only when every
  trial that ran passed; SKIPPED platforms do not fail the run; a trial that could not run, or a remote that cannot be reached, does.
- `make integrate` is the serial path and is unchanged. `make integrate-parallel` calls the runner for this machine only.
- Safety under parallel runs: each leaf builds in its own directory (node leaves in `nodes/*`), cookies and certificates are per leaf, ports are
  per trial, `native/` (archives in `native/dangerous_exposure_source/lib`, objects in `native/build`) is built once before any leaf and is only
  read after (the BEAM-mode TLS trials `n2t_pair` and `n2t_live` call `make -C native tls`, a no-op when current). There is no shared lock file.

### Remote machines: `.bees_build_hosts`

Untracked (in `.gitignore`); copy `.bees_build_hosts.example`. One line per machine, whitespace separated, `#` comments:

```
PLATFORM_ID  USER@HOST  REMOTE_PATH  OPENSSL_PREFIX  JOBS  [NOTES]
linux_x86_64 manager@aalang.org /opt/bees /opt/openssl 2 BEES_COMPILE_JOBS=2
```

`-` for no OpenSSL prefix or for this machine's `-j`. NOTES is free text; the tokens `SILICA_COMPILER`, `SILICA_ROOT`, `BEES_COMPILE_JOBS`,
`SILICA_COMPILE_TIMEOUT` are passed to the remote run; `BEES_PATH_PREFIX=DIR[:DIR]` puts directories before the remote's `PATH` (a programmer's Erlang/OTP in the home directory: `BEES_PATH_PREFIX=/home/u/opt/erlang/bin`). **BEES pins no compiler**: every machine uses the latest release, as the silica command line installs it there (`~/.silica/bin/silica-compiler` with `~/.silica/stdlib`; `make compilers`, or `silica update` on the machine, moves to it), so a line needs no `SILICA_COMPILER`. To try another compiler, give one: `tools/silica.mk` takes `SILICA_COMPILER` from the make command line only, so the
runner hands the one in its environment (here, or on the remote from the notes) to every make it starts as an argument
(`make ... SILICA_COMPILER=...`); it must be a compiler of that machine's platform. The file holds no keys, passwords or tokens (the reader refuses a line that mentions one);
A trial's `lib/` links to the language's own units (the carriers, `wireframe`, `wire_etf`, `Supervisor`, the store) name `build/silica_stdlib`, a link `tools/silica.mk` makes on each machine to the standard library of the compiler in use; it is not in git and is not copied to a remote.
ssh is key-based in batch mode only: check a machine with `ssh -o BatchMode=yes user@host true`. The remote needs the silica command line (<https://github.com/Silica-Language-and-Compiler/silica-cli>; without it, a Silica checkout at the tree's
`../silica` or `SILICA_ROOT`, and a compiler for its platform), python3, rsync, make and clang; for the trials that use PQC_encrypt, `swtpm` and `libtss2-dev` too.

The runner reads the file when it exists (`--remote` insists on it, `--no-remote`/`--local-only` ignores it). For each line whose platform builds:
(1) `ssh true` check; (2) `rsync -a --delete` of the tree with an exclude list modelled on silica's `sync_excludes.sh` (objects, archives,
`.sams`, `.iface`, `.sout`, built trial executables, `silica.*` products, `native/build`, `native/dangerous_exposure_source/lib`, `.git`,
`trial_runs`, the hosts file itself), build products excluded so nothing built on one machine crosses to another; (3) over ssh, the same script with
`--local-only`; (4) the remote logs and `results.json` and that platform's goldens (`*.PLATFORM_ID.scout|golden_fail`, `rsync --update`) come
back; (5) its rows join the table. `--list` and `--dry-run` print these commands and run none.

**Platform switch.** `tools/platform_id.py` holds one build switch per platform (the last field of its `PLATFORMS` rows).
`linux_x86_64` is True since 2026-11-18 (`native/linux/` and the Linux goldens exist), `linux_aarch64` since 2026-11-21 (the same `native/linux/`), so a
line of the hosts file for either is run and a Linux machine running the script runs its own platform. `esp32s3` and `nucleo` are False: their lines are listed and reported `SKIPPED` with the
reason. `test_platform_and_ports.py` pins the switches (`test_build_switches`), checks that a platform that builds has its `platform.mk` and
sources and that every Mac golden has its Linux x86-64 and Linux aarch64 counterparts (the aarch64 twin rule: see "Goldens of a third platform" in `native/linux/README.md`); `test_run_all_trials.py` checks the compiler hand-over.

### Trials for specific platforms: `trials/LEAF/platforms`

A trial that needs something only some platforms have (Swift, Kotlin and a JDK 27 exist on the Mac only) says so in a file
`trials/LEAF/platforms`: platform identifiers, whitespace separated, `#` starts a comment (put the reason there). The runner does not run
that trial on any other platform: it prints and records the row as `N/A` with `declared only for ... (trials/LEAF/platforms)`, counts it
neither as a pass nor as a failure (totals read `N of M trials passed; K N/A`), and the exit status ignores it. A trial without the file
is for every platform that builds, and one that is missing a toolchain there still FAILS loudly (the project's rule: a trial never
skips by itself). `test_platform_and_ports.py` asks no golden of a platform a trial is not declared for (and fails when one exists), and
checks the file's ids. Declared today: `c5_tempus_swift`, `c6_tempus_kotlin`, `c7_tempus_gossip` (macOS Apple Silicon only). A make run
of such a leaf by hand does what its Makefile says (all three fail loudly when their toolchain is missing).

## Two machines: `bees_interchange.py`

```
make interchange [SILICA_COMPILER=...]            # or: tools/bees_interchange.py [--only TRIAL] [--scenario NAME] [--record] [--rebuild] [--list]
```

Runs the interchange trials, `trials/x1_interchange_beam` (BEAM mode: BEES with BEES, and BEES against a stock erl) and
`trials/x2_interchange_trust` (TRUST: calls, a wrong pin, a peer no whitelist lists), with one node on
this machine ("here") and the other on the first machine of another platform in `.bees_build_hosts` ("there"), each scenario in
both directions. They need both machines, so they are **not** trial leaves (their directories hold `interchange.mk`, no
`Makefile`): `make integrate` and `run_all_trials.sh` never run them, and without the hosts file the driver prints
`interchange: skipped: no remote (...)` and exits 0. Here the compiler is `SILICA_COMPILER` of the environment (or of the make
command line); there, the hosts line's `SILICA_COMPILER`, `SILICA_ROOT` and OpenSSL prefix.

**`x2_interchange_trust` runs over PQNoise (2026-12-22).** TRUST's only link is a PQNoise pqKK session through the Silica extension
PQC_encrypt (roadmap D60). The trial's two programs are those of `trials/n6_trust_pq` with this trial's addresses
(`trials/x2_interchange_trust/x2_roles.py`). After the builds the driver makes four identities on each machine, with the programs
that will use them (`new`): on macOS they are kept in the login Keychain, on Linux in a software TPM that the driver starts for the
run (`ext/PQC_encrypt/tools/swtpm.sh`, so the remote needs `swtpm`, `swtpm-tools` and `libtss2-dev`). It checks each fingerprint
against the SHA-512 of its key, gives each program the other machine's public keys as arguments, and takes the key stores away on
both machines at the end. No secret leaves its machine and there are no certificates. A fingerprint is new in every run and is
written `<fp of NAME>` in the outputs. The hosts file may name an alias of the user's ssh configuration: the driver asks `ssh -G`
for the host behind it.

- One ssh master session carries every remote command, the rsync (the runner's exclude list) and the port forwards. The driver
  probes the directly dialed ports first and prints what it finds; a node here dials the remote directly, and a node there
  reaches this machine through an `ssh -R` forward (this machine is behind address translation). Each scenario's line in the
  output says which path its bytes took; `--list` prints them all. A stock erl and its private EPMD always stay on 127.0.0.1 and
  are reached through forwards only.
- `--here-address IPV4` (or `BEES_INTERCHANGE_HERE_ADDRESS`): on a network where the remote can dial this machine, runs the four
  BEES-with-BEES scenarios of that direction directly, with no forward, as `NAME_direct` (own goldens, to be recorded on such a
  network; the spike document's Limits section).
- The BEAM-mode cookie is random per run, mode 600 on both machines, removed at the end. `x2` has no certificates: its
  identities are made for each run and taken away after it.
- Goldens carry the side and the platform of the machine the node ran on: `NAME.here.macos_applesilicon.scout`,
  `NAME.there.linux_x86_64.scout`; the remote machine's name and address are written `THERE_HOST` and `THERE_IPV4`.
  `test_platform_and_ports.py` checks that every scenario has one golden per side, of different platforms (instead of the
  Mac-golden-has-a-Linux-twin rule). `--record` writes them; read `NAME.SIDE.sout` first.
- A node is built on the machine that runs it and rebuilt only when its inputs changed (`.interchange_stamp`). Logs:
  `trial_runs/interchange-STAMP/`. At the end the driver checks that no process of the trials is left on the remote.
- Ports: the two blocks of `trial_ports.py`. What was measured and the limits: `development-plan/spikes/X1-mac-linux-interchange.md`.

## Other tools

`trial.mk` / `silica.mk` (the leaf Makefiles' machinery), `run_trial.py` / `run_pair.py` / `run_trio.py` (run executables on a pty), `bees_conf.py`,
`bees_config*.py` (the `bees.config` and manifest readers and generators), `conformance.py`, `check_cbom.py` (checks `contract/cbom.cdx.json` against the TLS engine's lists, its source-line references (in this repository or in the installed PQC_encrypt release) and `contract/cryptography.md`; run by `make kit`; D57), `bees_bom.py` (writes and checks the bill of materials `contract/bom.cdx.json` from the files that decide each entry; `check` is run by `make kit`), `bees_pqc.py` (PQC_encrypt as `silica.bom` lists it: installs that release into `ext/` with the silica command line, checks that what is installed is what is listed, and runs PQC_encrypt's own handshake and signature tests of it; `make ext`, `check-pqc`, `pqc-selftest`; `prepare LEAF` gives a trial leaf the links to the package's modules, the sidecars and the archives it needs to compile and link the package, and `forget STORE...` takes away the key stores a run left, with their keys in the macOS Keychain), `pqc_trial.mk` (included by a leaf that compiles PQC_encrypt: runs `prepare` before the compile), `run_pq_nodes.py` (plays the two nodes of `trials/p2_pq_tcp`: one program, a working directory and a key store for each node, told what to do over a loopback connection), `bees_pq_gen.py` (writes the Silica sources of the PQNoise session link of TRUST and TEMPUS from their `.silica.in` files, in which the long message and state types are shorthands: `src/trust/bees_pq_link.silica`, the same link with a plain actor as its carrier for `trials/p1_pq_link`, the listener and dialer `src/trust/dangerous_bees_pq_net.silica`, the link parts `src/shim/bees_trust_link_pq.part` and `src/tempus/bees_tempus_link.part`, and the two trials' programs; `--check`, run by `make kit`, fails when a committed source is not what its `.silica.in` gives), the `test_*.py` unit tests, `n2_live.py`, `soak.py`, `bees_interchange.py` / `bees_interchange_node.py` (above).

## Configuration through the store carrier: `bees_pack*.py`

`bees_pack.py pack --config bees.config --capacity BYTES -o node.sildat [MANIFEST.wire ...]` validates a configuration with
`bees_conf.py` and writes it as ETF records in the on-medium layout of Silica's hosted `(:store)` carrier (D46); `show FILE`
prints a packed store without its secrets. `bees_pack_store.py` is the layout (Silica's; guarded by `trials/d1_store_layout`),
`bees_pack_gen.py write` regenerates the reader units of `examples/config_reader/` from the packer's record table (`check` and
`test_bees_pack.py` fail when they are stale), and `bees_pack_trial.mk` / `bees_pack_trial.py` run the leaves whose programs open
a backing (`cases.py` in the leaf: one program on several prepared backings). The example application is `examples/store_node`.
Design, probe results and the migration plan: `development-plan/spikes/N0d-store-config.md`.

## TRUST sessions (N5, windowed multiplexing)

Design and results: `development-plan/spikes/N5-multiplexing.md`.

- `bees_trust_mux_gen.py OUT_DIR ROWS` writes the session units into a program's `lib/`: `bees_trust_slots.silica` (the
  per-connection supervisor's table, the client's pending table and the metrics actor, each with ROWS rows),
  `dangerous_bees_trust_mux.silica` (the expansion of `src/trust/dangerous_bees_trust_mux.silica.in`, whose record macros are
  described in the tool's header), and links to `bees_trust_mux_frame.silica` and `bees_trust_mux.atoms`.
  - The session code is a build option of the program, not a configuration value (`config-passed-in.md`, step 3b). ROWS is the
    largest `session.max_inflight` the program can run. `trust_boot` refuses a larger one.
  - `bees_trust_gen.py mfa --sessions ROWS` calls it. A trial leaf does not: `bees_config_trust.py conf`, the trials'
    application-side tool, writes the units when the leaf's `bees.config` writes `trust.session`, and removes them when it
    does not.
  - `bees_trust_gen.py edge` pastes `src/shim/bees_trust_mux.part` into the root unit when the session units are in `lib/`
    (`trust_start`, `trpc_call`, `trpc_cast` keep their names; `trpc_close`, `trust_shutdown`, `trust_metrics_dump` are
    added). Whether the node multiplexes is `trust_start`'s `mux` argument at run time.
- `bees_config_trust.py` writes the trials' application-side unit `bees_trust_conf`: `cfg()`, `names()` and `mux()`, which a
  role passes to `trust_boot` and `trust_start`. BEES reads none of it. `mux()` is true when the `bees.config` writes
  `trust.session`. `SESSION_DEFAULT_ON` in `bees_conf.py` is
  the one switch for a node that does not write it: `False` today (one request per connection, as before N5); `True` is the
  ruled target (the defaults 8 and 100), to be flipped together with the re-recording of the existing TRUST goldens (the list
  is in section 12 of the spike note). `{session, #{max_inflight => 1, max_calls => 1}}` keeps a node at one request per
  connection either way.
- `run_trust_pair.py` has two more options, both off unless given: `--settle` (the server is told to exit only QUIET seconds
  after the client has ended, so what it prints about the client's close is always in its output) and
  `--rss TEXT:SECONDS:FILE` (the server's resident set, from `ps`, when TEXT first appears in its output and SECONDS later;
  the read-pause scenario of the removed trial `n5_trust_mux` used it, and no trial in the tree does now).
- `test_bees_trust_mux.py`: the macros, the generated tables, the switch, the root unit of a node with and without sessions.

## The compiler and PQC_encrypt: no pinned versions

- `bees_compiler.py show | record | update` (`make check-compiler`, `make compilers`): the compiler in use is the silica
  command line's, the latest release. `update` runs `silica update` and writes the compiler's generation on its platform's
  line of `tools/silica.generation`, which records what the trials were last run with and refuses nothing.
- `bees_pqc.py install` (`make ext`) moves to PQC_encrypt's latest release; the command line writes the release into
  `silica.bom`. When `ext/PQC_encrypt` is a symbolic link to a checkout, the checkout is used as it stands and nothing
  is installed (`ln -s ../../PQC_encrypt ext/PQC_encrypt`; take the link away to return to the latest release).
- `bees_pqc.py package` and `prepare` make a package with only the actors BEES uses, with the release's own
  `tools/package.py`, into `build/pqc_encrypt/package/<platform>/<actors>`: `session` and `hasher` unless a leaf sets
  `PQC_ACTORS` (TEMPUS: `session hasher signer`). Any other actor is refused. No BEAM-mode source or trial may name
  PQC_encrypt (`test_bees_pqc.py`).
- `pqc_trial.mk` gives a trial that uses PQC_encrypt a software TPM of its own on Linux (`PQC_TPM_RUN`, `PQC_TPM_BEFORE`,
  `PQC_TPM_AFTER`), unless `PQC_TPM_TCTI` names one, and builds the key store's C to read that variable
  (`--tpm-from-env`); a program for use is built without.

## TRUST over PQNoise session links (`development-plan/semp-pqnoise.md`, 14.7 and 14.8)

- The PQNoise session link is TRUST's only link since roadmap D60 (2026-12-21): the TLS link part and the option `--link`
  of `bees_trust_gen.py` are gone, and nothing about the link is chosen when a program is built.
- `bees_trust_gen.py edge NAME OUT ROLE...` writes the root unit of a TRUST node: it pastes
  `src/shim/bees_trust_link_pq.part`, names the language's carrier module `Carrier` as PQC_encrypt does, and writes the
  root unit's own atoms to `NAME.atoms` beside it for the build's atom check. `mfa --sessions ROWS` writes the session
  units of a program with sessions (`bees_trust_mux_gen.py`'s `generate(out_dir, rows)`). A link's reference is an
  `actor_ref` in every unit.
- `bees_pq_gen.py` also writes that link part from `src/shim/bees_trust_link_pq.part.in`, and TEMPUS's link part
  `src/tempus/bees_tempus_link.part` from its `.part.in`. `--check`, run by `make kit`, covers them.
- `bees_config.py check` leaves alone the standard library the silica command line installs (`~/.silica/stdlib`) and an
  extension installed from `silica.bom` (`ext/`): their atoms are their own. A BEES unit that writes atoms of its own lists
  them in a manifest beside it (`src/trust/bees_pq_link.atoms`, `src/trust/dangerous_bees_pq_net.atoms`).
- `pqc_trial.mk` takes `PQC_BEES_NATIVE := trust`: the leaf gets BEES's own foreign functions of that name (the sidecar
  folder and `libsilica_bees_trust.a`, built by `native/Makefile`) beside the ones `bees_pqc.py prepare` gives it.
- `run_trust_pair.py` takes `--server-arg` and `--client-arg` (a program's arguments, one each) and `--server-cwd` and
  `--client-cwd` (the directory a program is started in).
- `run_trust_pq.py PORT` runs `trials/n6_trust_pq` and `trials/n7_trust_mux_pq` (sessions), whichever leaf it is started in
  (its `TRIALS` table holds each trial's nodes and pairs): it has every node make its identity (a run with the argument `new`),
  checks each printed fingerprint against the SHA-512 of the printed key with `hashlib`, runs the pairs with the peers'
  keys as arguments, and plays three peers that are not nodes over plain sockets. Its header lists the nodes and outputs.
- `run_tempus_link.py PORT` runs `trials/t5_tempus_link`, the TEMPUS link between two processes over PQNoise pqIK
  sessions (`tempus/2`): it has each node make its identity, and signs every token as the TEST-ONLY producer
  (`bees_tempus_pq.py`: ML-DSA-87 from OpenSSL's command line, a key made anew for every run). `pqc_run.mk` is for a
  trial whose nodes are built each in its own directory.
