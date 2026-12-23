# native/esp32s3 (placeholder: ESP32-S3, not written)

Platform id `esp32s3`, `BEES_PLATFORM=esp32s3`. No build exists, and none is planned for now.

The ESP32-S3 is too small for PQC_encrypt, so BEES gives it no TRUST, TEMPUS or bridge node: use a bridge node on a larger
board or a host (roadmap D59, 2026-12-19). Support for the board is a future enhancement; see PQC_encrypt for the RAM size
limits. The earlier plan of a TLS engine over Mbed TLS here (roadmap D40) is withdrawn. A balancing program for the board is
in `examples/esp32s3_balance`; it uses nothing of this directory.

If the board is taken up again, this directory would hold what `native/macos/` holds:

- `bees_platform_random.c`: the ESP32-S3 hardware RNG (`esp_fill_random` / `esp_random`) with its PHYSICAL ENTROPY SOURCE ENABLED
  (the RNG yields true random numbers only while the Wi-Fi or Bluetooth radio is on or `bootloader_random_enable()` has been
  called; this file enables that source and refuses to return bytes when it cannot).
- `bees_platform_md5.c`: MD5, for BEAM mode's cookie handshake.
- `platform.mk`: the cross compiler and flags, the same variables as `native/macos/platform.mk`.
