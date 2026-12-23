# native/nucleo (placeholder: NUCLEO-L476RG, STM32L476RG, not written)

Platform id `nucleo`, `BEES_PLATFORM=nucleo`. No build exists, and none is planned for now.

The NUCLEO-L476RG is too small for PQC_encrypt, so BEES gives it no TRUST, TEMPUS or bridge node: use a bridge node on a
larger board or a host (roadmap D59, 2026-12-19). Support for the board is a future enhancement; see PQC_encrypt for the RAM
size limits. The earlier plan of a TLS engine over Mbed TLS here (roadmap D40) is withdrawn.

If the board is taken up again, this directory would hold what `native/macos/` holds:

- `bees_platform_random.c`: the STM32L476RG hardware true random number generator (RNG peripheral, its clock enabled, the
  data-ready and seed/clock error flags checked on every word; a failed check is an error return, never a repeated word).
- `bees_platform_md5.c`: MD5, for BEAM mode's cookie handshake.
- `platform.mk`: the cross compiler (arm-none-eabi, Cortex-M4F) and flags, the same variables as `native/macos/platform.mk`.
