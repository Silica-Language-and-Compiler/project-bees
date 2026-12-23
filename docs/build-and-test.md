---
title: Build and test
layout: default
permalink: /build-and-test/
---

# Build and test

How BEES is built and checked. BEES is a Silica library: there is nothing to build at the top of the repository except the trial tree, and the trial tree is how BEES is verified. The sources are the top-level [Makefile](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/Makefile), [tools/README.md](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/tools/README.md) and section 2.7 of [the BEES Specification](https://github.com/Silica-Language-and-Compiler/project-bees/blob/main/contract/bees-specification.md).

Install what [Required software]({{ '/required-software/' | relative_url }}) lists first.

## Get the source

```sh
git clone https://github.com/Silica-Language-and-Compiler/project-bees.git
cd project-bees
make help
```

## The top-level targets

| Command | What it does |
| --- | --- |
| `make integrate` | Build, run and compare every trial leaf with its recorded results, then run `make kit` |
| `make integrate-parallel` | The same, in parallel on this machine (`tools/run_all_trials.sh`) |
| `make interchange` | The two-machine trials: this machine and a remote machine named in `.bees_build_hosts`. Both run: BEAM mode, and TRUST over PQNoise pqKK (each machine makes its own identities; on Linux in a software TPM for the run) |
| `make kit` | Check the conformance kit's recorded results, the lowering-choices checker, the CBOM and the bill of materials. No Silica is compiled |
| `make compilers` | Move to the latest release of the Silica compiler (`silica update`) and record its generation |
| `make ext` | Move PQC_encrypt to its latest release, into `ext/` |
| `make check-pqc` | Check that what is installed in `ext/` is what `silica.bom` records |
| `make pqc-selftest` | Run PQC_encrypt's own handshake and signature tests. Slow; not part of `integrate` |
| `make record-golden` | Re-record every trial's expected output. Only after a deliberate change |
| `make build`, `make clean` | Build every trial without running it; remove what was built |

A typical first run:

```sh
make compilers     # the latest Silica compiler
make ext           # PQC_encrypt, for the TRUST and TEMPUS trials
make integrate     # every trial, then the kit
```

## Trials and recorded results

A trial is a directory under `trials/`, called a leaf, whose `Makefile` includes `tools/trial.mk`. A leaf holds entry programs, each with `fn main()`, library units under `lib/` (usually links into `src/`), and the recorded results.

A recorded result, a golden, is the expected standard output, standard error and exit code of one entry on one platform. The platform is in its name, for example `scenario.a.macos_applesilicon.scout`. A run is compared only with the golden of its own platform, and a leaf with no golden for the platform fails loudly. A trial never skips by itself.

In a leaf:

| Command | What it does |
| --- | --- |
| `make build` | Compile, assemble and link every entry |
| `make run` | Run every entry |
| `make integrate` | Build, run, and compare with the platform's recorded results |
| `make record-golden` | Build, run, and record the outputs as the platform's results |
| `make clean` | Remove everything generated |

A trial that needs something only some platforms have lists those platforms in a file named `platforms` in its directory. On any other platform the runner records it as `N/A`, neither a pass nor a failure.

## Platforms

The platform is taken from `uname -s` and `uname -m`. The trial tree runs on macOS on Apple Silicon, Linux x86_64 and Linux AArch64, with recorded results for each. The trials of TRUST and TEMPUS over PQNoise, the post-quantum sessions that replaced TLS in SEMP mode, have the same recorded results on the three. The whole suite has not been run again on all three platforms since that change. The ESP32-S3 and the NUCLEO-L476RG are not built: the parallel runner lists a machine of either kind and reports it as skipped.

## The parallel runner and remote machines

```sh
tools/run_all_trials.sh [-j N] [--only a,b] [--local-only | --remote | --no-remote] [--list] [--dry-run]
```

The runner builds BEES's native code once, then runs the leaves at most `N` at a time, slowest first, and ends with `make kit`. It prints one table of platform, trial, status and time, and exits with status 0 only when every trial that ran passed. Logs go to `trial_runs/`.

With a `.bees_build_hosts` file (copy `.bees_build_hosts.example`), the runner also copies the tree to the remote machines listed there over key-based ssh, runs the trials there, and brings back the results. The file holds no keys, passwords or tokens. Each remote machine uses the latest Silica compiler as the silica command line installs it there. `tools/README.md` has the full description.

## The conformance kit and consistency checks

`make kit` runs without compiling any Silica. It checks:

- the conformance kit's eight reference programs and the lowering-choices checker;
- the cryptographic bill of materials against the lists of the TLS engine (BEAM mode's), its source-line references, in this repository or in the installed PQC_encrypt release, and `contract/cryptography.md` (`tools/check_cbom.py`);
- the bill of materials (`tools/bees_bom.py check`);
- that the generated PQNoise link files are up to date (`tools/bees_pq_gen.py --check`);
- the unit tests of the tools.

To run the tools' unit tests on their own:

```sh
python3 -m unittest discover -s tools -p 'test_*.py'
```
