#!/usr/bin/env bash
# WebSocket fan-out ladder: runs k6 at rising client counts and saves one JSON result
# per step in loadtest/results/ (git-ignored), plus the machine details.
#
# Before you run it (each in its own terminal, from the repo root):
#   1. make up && make migrate
#   2. Steady synthetic trades, so every run gets the same load:
#        cd backend && MARKET_SOURCE=synthetic SYNTHETIC_RATE=25 RECORD_TICKS=false \
#          uv run python -m tre.marketdata
#   3. ONE API process, throttle off (every trade goes to every client = worst case):
#        cd backend && WS_MAX_UPDATES_PER_SEC=0 LOG_LEVEL=WARNING \
#          uv run uvicorn tre.api.main:app --port 8000
#   4. make loadtest      (or: bash loadtest/run_ladder.sh)
#
# Options (environment variables):
#   STEPS="100 250 500 1000"   client counts to try
#   HOLD=60                    seconds at full load per step
#   RAMP_S=20                  seconds to connect all clients
#   WS_URL=ws://localhost:8000/ws
#
# k6 install: https://grafana.com/docs/k6/latest/set-up/install-k6/
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RESULTS="$HERE/results"
STEPS="${STEPS:-100 250 500 1000}"
HOLD="${HOLD:-60}"
RAMP_S="${RAMP_S:-20}"
WS_URL="${WS_URL:-ws://localhost:8000/ws}"
SYMBOLS="${SYMBOLS:-BTCUSDT,ETHUSDT}"

if ! command -v k6 >/dev/null 2>&1; then
  echo "k6 is not installed. See https://grafana.com/docs/k6/latest/set-up/install-k6/" >&2
  exit 1
fi

HTTP_URL="${WS_URL/ws:/http:}"
HTTP_URL="${HTTP_URL/wss:/https:}"
HEALTH_URL="${HTTP_URL%/ws}/api/health"
if ! curl -fsS "$HEALTH_URL" >/dev/null; then
  echo "The API is not answering at $HEALTH_URL. Start it first (see the top of this file)." >&2
  exit 1
fi

# Each client is one open file. The default limit (often 1024) stops the test early.
ulimit -n 65536 2>/dev/null || ulimit -n "$(ulimit -Hn)" || true

mkdir -p "$RESULTS"
{
  echo "date:    $(date -u +%FT%TZ)"
  echo "commit:  $(git -C "$HERE/.." rev-parse --short HEAD 2>/dev/null || echo 'not a git repo')"
  echo "cpu:     $(grep -m1 'model name' /proc/cpuinfo 2>/dev/null | cut -d: -f2 | xargs || uname -m)"
  echo "cores:   $(nproc 2>/dev/null || echo '?')"
  echo "memory:  $(free -h 2>/dev/null | awk '/Mem:/ {print $2}' || echo '?')"
  echo "k6:      $(k6 version | head -1)"
  echo "steps:   $STEPS   hold: ${HOLD}s   ramp: ${RAMP_S}s   symbols: $SYMBOLS"
} | tee "$RESULTS/machine.txt"

for vus in $STEPS; do
  echo
  echo "=== $vus clients ==="
  k6 run --quiet \
    -e VUS="$vus" -e HOLD="$HOLD" -e RAMP_S="$RAMP_S" \
    -e WS_URL="$WS_URL" -e SYMBOLS="$SYMBOLS" \
    -e OUT="$RESULTS/vus-$vus.json" \
    "$HERE/k6/ws_clients.js" || echo "(thresholds failed at $vus clients: that is a result too)"
  sleep 5 # let the server settle between steps
done

echo
python3 - "$RESULTS" $STEPS <<'PY'
import json
import pathlib
import sys

results, steps = pathlib.Path(sys.argv[1]), sys.argv[2:]
print(f"{'clients':>8} {'connected':>10} {'msgs/s':>9} {'p50 ms':>8} {'p95 ms':>8} {'p99 ms':>8} {'server closes':>14}")
for step in steps:
    path = results / f"vus-{step}.json"
    if not path.exists():
        print(f"{step:>8}  (no result)")
        continue
    r = json.loads(path.read_text())
    lat = r["latency_ms"]
    print(
        f"{r['clients']:>8} {r['connect_ok_rate'] * 100:>9.1f}% {r['ticks_per_second']:>9} "
        f"{lat['p50'] or '-':>8} {lat['p95'] or '-':>8} {lat['p99'] or '-':>8} {r['server_closes']:>14}"
    )
print(f"\nSaved in {results}. Copy the table into docs/results.md.")
PY
