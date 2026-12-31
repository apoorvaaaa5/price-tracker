#!/usr/bin/env bash
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

if [ -f ".env" ]; then
  set -a
  # shellcheck disable=SC1091
  source ".env"
  set +a
fi

INTERVAL_SECONDS="${INTERVAL_SECONDS:-1800}"
STORES="${STORES:-amazon}"
STATE_FILE="${STATE_FILE:-data/termux_state.json}"

echo "Starting price tracker (stores=$STORES, state=$STATE_FILE, interval=${INTERVAL_SECONDS}s)..."
while true; do
  NOW_TS="$(date '+%Y-%m-%d %H:%M:%S %Z')"
  echo "[$NOW_TS] Running check..."
  OUTPUT=$(.venv/bin/python main.py --stores "$STORES" --state "$STATE_FILE" 2>&1)
  EXIT_CODE=$?
  echo "$OUTPUT"
  if [ "$EXIT_CODE" -eq 0 ]; then
    if [ -n "${HEALTHCHECK_URL:-}" ]; then
      SUMMARY=$(printf '%s\n' "$OUTPUT" | tail -n 1)
      curl -fsS -m 10 --data-raw "Checked: $NOW_TS | $SUMMARY" "$HEALTHCHECK_URL" >/dev/null 2>&1 || true
    fi
  else
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Check exited with error; retrying next cycle."
  fi
  sleep "$INTERVAL_SECONDS"
done
