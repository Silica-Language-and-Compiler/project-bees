# k1_config_checks

Step 1 of [config-passed-in.md](../../development-plan/config-passed-in.md): the checks BEES makes on a configuration the
application passes in, in memory. There is no file, no carrier and no actor except the failure reporter.

`checks.silica` builds one good beam-mode record and one good trust-mode record. Each case changes one value in a copy
and prints one line: the case name and `ok`, or `refused` followed by the field and the text the check answers.

- **The beam cases** (`bees_check_beam@check`, `src/config/bees_check_beam.silica`) cover:
  - fixed choices: transport, auth and the EPMD mode;
  - the node name and creation, the frame size and the timeouts;
  - the TLS rules under `tls` and `tcp`, and the cookie file;
  - the listen address forms (missing, malformed, another address, IPv6, `auth none` off loopback);
  - an ephemeral port without EPMD;
  - dial hosts (IPv6, the wildcard, a name) and ports, including EPMD lookups;
  - link roles, a repeated peer, no peers, and the redial rules.
- **The trust cases** (`bees_check_trust@check`, `src/config/bees_check_trust.silica`) cover:
  - the node, the listen address and port;
  - the limits against the decode ceiling and each other, the timeouts, the token and the session values;
  - the node's identity (its fingerprint and its handle in PQC_encrypt's key store), and the public key of each whitelist entry and of each pin (an ML-KEM-1024 key of 1568 bytes);
  - whitelist fingerprints (form and repeats), and spec rules (`none`/`any`/`list`, arity, a whole module named twice);
  - pins (`host:port` form, the port's range, the wildcard, a repeat, a host name).

A last part prints the values `bees_beam_conf@derive` works out for three beam records (step 2a): the boot summary and banner, the
listener and EPMD texts, each link's address and EPMD lookup, and the TLS credential texts (a NUL byte prints as `|`). Then
it spawns a holder (`bees_beam_conf@hold`) with one K and asks it twice.
The last part checks the registered names the application passes for a trust node (`bees_trust_values@names_why`), then
prints the values `bees_trust_values@derive` works out for one record, one per connection and with sessions (step 3a).

The ports in the records are values only: nothing listens or dials (`tools/trial_ports.py` lists the leaf in `DATA_ONLY`).
Checks that need the file system or OpenSSL are not made yet: whether a file is readable, whether a BEAM-mode key file is
private, and whether a BEAM-mode certificate reads. They are step 1b. A trust record has no file of TLS: whether a
fingerprint is the SHA-512 of its public key is asked of PQC_encrypt when a node starts, not here.
