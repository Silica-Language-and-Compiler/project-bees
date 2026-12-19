#!/usr/bin/env bash
# EXPERIMENT: build the BEES board app and its Mac peer, run both, compare with expected/.
#
#   run.sh --build-only     compile the peer, compile and link the board image; touches no board
#   run.sh                  load the board app into the ESP32-S3's RAM (nothing is written to flash), start the Mac
#                           peer on the board's native USB serial port, print both outputs and compare them
#
# The board needs BOTH jacks connected: the USB-UART jack (the console and the RAM load, BOARD_PORT) and the native
# USB-C jack (the link the two programs talk over; found by its USB id 303A:1001).
#
# Environment:
#   SILICA_ROOT            the Silica checkout (default: ../silica next to this repository)
#   BOARD_SILICA_COMPILER  the ESP32-S3_raw compiler (default: SILICA_ROOT/binaries/silica-compiler-ESP32-S3_raw)
#   HOST_SILICA_COMPILER   the Mac compiler for the peer (default: the Mac line of tools/silica.generation)
#   BOARD_PORT             the console port (default: the one /dev/cu.usbserial-* port)
#   BOARD_PYTHON           Python with esptool and pyserial (default: the ESP-IDF 6.2 environment)
#   PEER_DELAY             seconds between the board's start and the peer's (default 8: the load resets the chip)
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
BEES="$(cd "$HERE/../.." && pwd)"
SILICA="${SILICA_ROOT:-$(cd "$BEES/../silica" && pwd)}"
BOARD_CC="${BOARD_SILICA_COMPILER:-$SILICA/binaries/silica-compiler-ESP32-S3_raw}"
HOST_CC="${HOST_SILICA_COMPILER:-$SILICA/binaries/$(grep macos "$BEES/tools/silica.generation" | head -1)}"
export BOARD_PYTHON="${BOARD_PYTHON:-$HOME/.espressif/python_env/idf6.2_py3.14_env/bin/python}"
PEER_DELAY="${PEER_DELAY:-8}"
RUN_APP="$SILICA/compiler/src/emitter/ESP32-S3_raw/board/tools/run_app.sh"
FIND_PORT="$SILICA/examples/transport_pairs/lib/find_usb_serial_jtag_port.py"
WORK="$HERE/build"
APP=device_bees_board_serial
PEER=dangerous_bees_serial_peer
MODE=board
[ "${1:-}" = "--build-only" ] && MODE=build

die() { echo "run: $1" >&2; exit 1; }
[ -x "$BOARD_CC" ] || die "no ESP32-S3_raw compiler at $BOARD_CC"
[ -x "$HOST_CC" ] || die "no Mac compiler at $HOST_CC"

rm -rf "$WORK"; mkdir -p "$WORK/board/$APP" "$WORK/peer/dangerous_exposure_source/lib" "$WORK/atoms"

# bees_atoms is generated from this experiment's own manifest (bees_serial.atoms).
ATOMS="$WORK/atoms/bees_atoms.silica"
"$BEES/tools/bees_config.py" generate -o "$WORK/atoms" "$HERE/bees_serial.atoms" > /dev/null || die "cannot generate bees_atoms"

# ---- the board app: run_app.sh takes a directory with the program and an extra_sources.txt whose paths are relative
# to the Silica checkout's compiler/ directory, in dependency order. The stdlib's Carrier unit is taken under the name
# BEES uses for it (carrier).
cp "$HERE/board/$APP.silica" "$WORK/board/$APP/"
cp "$SILICA/compiler/stdlib/Carrier.silica" "$WORK/carrier.silica"
rel() { python3 -c 'import os,sys; print(os.path.relpath(sys.argv[1], sys.argv[2]))' "$1" "$SILICA/compiler"; }
{
    for f in stdlib/Supervisor.silica stdlib/DeviceDescription.silica stdlib/Register32.silica stdlib/wire_etf.silica \
             stdlib/wireframe.silica; do echo "$f"; done
    rel "$WORK/carrier.silica"
    for f in src/emitter/ESP32-S3_raw/board_pack.silica \
             src/emitter/ESP32-S3_raw/board/pack/board_pack_usb_serial_jtag_values.silica \
             src/emitter/ESP32-S3_raw/board/pack/device_esp32s3_usb_serial_jtag_registers.silica \
             src/emitter/ESP32-S3_raw/board/apps/device_lib/device_esp32s3_usb_serial_jtag.silica; do echo "$f"; done
    rel "$ATOMS"
    rel "$BEES/src/shim/bees_reporter.silica"
    rel "$BEES/src/trust/bees_trust_frame.silica"
} > "$WORK/board/$APP/extra_sources.txt"
[ -f "$HERE/expected/board.scout" ] && cp "$HERE/expected/board.scout" "$WORK/board/$APP/expected.scout"

# ---- the Mac peer: compiled without its port (the placeholder), linked per run with the port patched in.
build_peer() {
    ( cd "$WORK/peer" || exit 1
      ln -sfn "$SILICA/compiler/stdlib/net" dangerous_exposure_source/sockets
      clang -std=c11 -O2 -arch arm64 -mmacosx-version-min=26.0 -c "$SILICA/compiler/stdlib/net/silica_sockets.c" -o silica_sockets.o || exit 1
      ar rcs dangerous_exposure_source/lib/libsilica_sockets.a silica_sockets.o
      for m in Supervisor wire_etf wireframe dangerous_sockets dangerous_serial_carrier; do ln -sf "$SILICA/compiler/stdlib/$m.silica" "$m.silica"; done
      cp "$SILICA/compiler/stdlib/Carrier.silica" carrier.silica
      ln -sf "$SILICA/trials/lib_trial_support/trial_wait_int64.silica" trial_wait_int64.silica
      ln -sf "$ATOMS" bees_atoms.silica
      ln -sf "$BEES/src/trust/bees_trust_frame.silica" bees_trust_frame.silica
      cp "$HERE/mac_peer/$PEER.silica" "$PEER.silica"
      printf '%s\n' Supervisor.silica wire_etf.silica wireframe.silica carrier.silica dangerous_sockets.silica \
          dangerous_serial_carrier.silica trial_wait_int64.silica bees_atoms.silica bees_trust_frame.silica "$PEER.silica" > silica.config
      ec=0
      for i in $(seq 1 12); do "$HOST_CC" > compile.log 2>&1; ec=$?; [ $ec -eq 0 ] && break; [ $ec -ne 75 ] && [ $ec -ne 76 ] && break; done
      [ -f "$PEER.sams" ] && [ $ec -eq 0 ] || { echo "run: peer compile failed (exit $ec):"; grep -A12 "Compilation error" compile.log | head -20; exit 1; }
      for s in *.sams; do
          [ "$s" = "$PEER.sams" ] && continue
          clang -mmacosx-version-min=26.0 -c -x assembler "$s" -o "${s%.sams}.o" || exit 1
      done
    ) || return 1
    echo "run: built the Mac peer"
}

link_peer() {   # PORT: the port is the string literal of the carried_on declaration (.ascii, its .quad length two lines above)
    python3 - "$1" "$WORK/peer/$PEER.sams" "$WORK/peer/$PEER.port.sams" <<'PY' || return 1
import sys
port, src, dst = sys.argv[1], sys.argv[2], sys.argv[3]
old = "/dev/cu.usbmodem-PLACEHOLDER"
lines = open(src).read().split("\n")
for i, line in enumerate(lines):
    if line.strip() == '.ascii "%s"' % old:
        lines[i] = '    .ascii "%s"' % port
        assert lines[i - 2].strip() == ".quad %d" % len(old), lines[i - 2]
        lines[i - 2] = "    .quad %d" % len(port)
        break
else:
    sys.exit("run: placeholder port not found in " + src)
open(dst, "w").write("\n".join(lines))
PY
    ( cd "$WORK/peer" || exit 1
      objs=""
      clang -mmacosx-version-min=26.0 -c -x assembler "$PEER.port.sams" -o "$PEER.port.o" || exit 1
      for s in *.sams; do [ "$s" = "$PEER.sams" ] || objs="$objs ${s%.sams}.o"; done
      clang $objs dangerous_exposure_source/lib/libsilica_sockets.a -o "$PEER" -Wl,-e,main -Wl,-macos_version_min,26.0 ) || return 1
}

build_peer || exit 1

if [ "$MODE" = build ]; then
    link_peer /dev/cu.usbmodem-none || exit 1
    SILICA_COMPILER="$BOARD_CC" "$RUN_APP" --build-only "$WORK/board/$APP"; exit $?
fi

if [ -z "${BOARD_PORT:-}" ]; then
    set -- /dev/cu.usbserial-*
    [ $# -eq 1 ] && [ -e "$1" ] || die "set BOARD_PORT: expected exactly one /dev/cu.usbserial-* console port"
    BOARD_PORT=$1
fi
export BOARD_PORT

# ---- the board first (its hello waits in the controller's FIFO until the Mac opens the port), then the peer.
LOG="$WORK/board.log"
SILICA_COMPILER="$BOARD_CC" "$RUN_APP" --port "$BOARD_PORT" --timeout 90 "$WORK/board/$APP" > "$LOG" 2>&1 &
BOARD_PID=$!
waited=0
until grep -q "running .* on the board" "$LOG" 2>/dev/null; do
    kill -0 $BOARD_PID 2>/dev/null || break
    sleep 1; waited=$((waited + 1)); [ $waited -lt 600 ] || break
done
grep -q "running .* on the board" "$LOG" || { wait $BOARD_PID; echo "run: the board program never started:"; cat "$LOG"; exit 1; }
sleep "$PEER_DELAY"

prc=2
if port=$("$BOARD_PYTHON" "$FIND_PORT" --wait 5); then
    if link_peer "$port"; then
        "$WORK/peer/$PEER" > "$WORK/peer.out" 2>&1 &
        prog=$!
        ( sleep 60; kill $prog 2>/dev/null ) & watch=$!
        wait $prog 2>/dev/null; prc=$?
        kill $watch 2>/dev/null
    fi
else
    echo "run: no USB-Serial-JTAG port (303A:1001): is the board's native USB-C jack connected?" | tee "$WORK/peer.out"
fi
wait $BOARD_PID 2>/dev/null; brc=$?

echo "--- board console (run_app exit $brc):"; grep -a -v '^run_app: \(compiling\|building\)\|^    \|^/' "$LOG"
echo "--- Mac peer (exit $prc):"; cat "$WORK/peer.out"
ok=1
[ $brc -eq 0 ] || ok=0
[ $prc -eq 0 ] || ok=0
if [ -f "$HERE/expected/peer.out" ]; then
    # the hosted carrier's own exit report after the close is the runtime's, not the program's, and can land before, inside or
    # after the program's last line: its two parts (the "root actor exited" line and the failure block) are taken out
    # separately, wherever each is, so a program line printed between them stays
    perl -0pe 's/\[silica\] root actor exited \(no supervisor\)\n?//; s/^=== Silica Actor Failure ===\n.*?^=== End Silica Actor Failure ===\n?//ms; s/\n\n+/\n/g; s/\n*\z/\n/' "$WORK/peer.out" > "$WORK/peer.cmp"
    diff "$WORK/peer.cmp" "$HERE/expected/peer.out" > "$WORK/peer.diff" && echo "run: MATCH: peer output" || { echo "run: MISMATCH: peer output"; cat "$WORK/peer.diff"; ok=0; }
fi
[ $ok = 1 ] && { echo "=== PASS"; exit 0; }
echo "=== FAIL (board $brc, peer $prc)"; exit 1
