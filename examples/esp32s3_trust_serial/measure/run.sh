#!/usr/bin/env bash
# EXPERIMENT: measure/run.sh KIND COUNT [KIND COUNT ...]  (kinds: see op() in template.silica; 0 is the baseline)
#
# For each pair, builds template.silica with KIND and COUNT put in, runs it from the ESP32-S3's RAM (nothing is written to
# flash) and prints one line: the program's total, the worker's largest stacks, the heap in use at exit and the blocks held.
#
# Environment: SILICA_ROOT (default ../silica next to this repository), BOARD_SILICA_COMPILER (default
# SILICA_ROOT/binaries/silica-compiler-ESP32-S3_raw), BOARD_PORT (default the first /dev/cu.usbserial-* port: with more than
# one board connected, set it to the console of the board to use).
HERE="$(cd "$(dirname "$0")" && pwd)"
EX="$(cd "$HERE/.." && pwd)"
BEES="$(cd "$EX/../.." && pwd)"
SILICA="${SILICA_ROOT:-$(cd "$BEES/../silica" && pwd)}"
export SILICA_COMPILER="${BOARD_SILICA_COMPILER:-$SILICA/binaries/silica-compiler-ESP32-S3_raw}"
RUN_APP="$SILICA/compiler/src/emitter/ESP32-S3_raw/board/tools/run_app.sh"
PORT="${BOARD_PORT:-$(ls /dev/cu.usbserial-* | head -1)}"
WORK="$EX/build/measure"
APP="$WORK/bees_measure"

# the atoms table from the experiment's own manifest and the stdlib's Carrier unit under BEES's name for it (as ../run.sh)
rm -rf "$WORK"; mkdir -p "$APP" "$WORK/atoms"
"$BEES/tools/bees_config.py" generate -o "$WORK/atoms" "$EX/bees_serial.atoms" > /dev/null || { echo "measure: cannot generate bees_atoms" >&2; exit 1; }
cp "$SILICA/compiler/stdlib/Carrier.silica" "$WORK/carrier.silica"
rel() { python3 -c 'import os,sys; print(os.path.relpath(sys.argv[1], sys.argv[2]))' "$1" "$SILICA/compiler"; }
{
    printf '%s\n' stdlib/Supervisor.silica stdlib/wire_etf.silica stdlib/wireframe.silica
    rel "$WORK/carrier.silica"
    rel "$WORK/atoms/bees_atoms.silica"
    rel "$BEES/src/shim/bees_reporter.silica"
    rel "$BEES/src/trust/bees_trust_frame.silica"
} > "$APP/extra_sources.txt"

while [ $# -ge 2 ]; do
    sed "s/KIND/$1/; s/COUNT/$2/" "$HERE/template.silica" > "$APP/bees_measure.silica"
    printf "kind %2s x %4s: " "$1" "$2"
    "$RUN_APP" --port "$PORT" --timeout 40 "$APP" > "$WORK/out.txt" 2>&1
    grep -a "^total" "$WORK/out.txt" | tr '\n' ' '
    grep -a "silica\] stacks" "$WORK/out.txt" | sed 's/.*actor-max \(machine [0-9]* aux [0-9]*\).*heap: in use \([0-9]*\).*used: /\1 | in use \2 | /' | cut -c1-200
    grep -a -A6 "Compilation error\|Actor Failure\|abort\|run_app: no exit\|unavailable" "$WORK/out.txt" | head -9
    shift 2
done
