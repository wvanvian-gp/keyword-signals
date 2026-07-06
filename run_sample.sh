#!/usr/bin/env bash
# Convenience runner for the sample config: loads secrets from .env, then runs
# the pipeline against config/config.sample.yaml.
#
#   ./run_sample.sh          # dry preview (plan) — no network, no cost
#   ./run_sample.sh run      # collect for real (free Trends/YouTube + a few cents Apify)
#
# Edit the keyword list in config/config.sample.yaml first.
set -euo pipefail
cd "$(dirname "$0")"

CONFIG="config/config.sample.yaml"
CMD="${1:-plan}"        # default to the safe dry-run
PY=".venv/bin/python"

if [[ ! -x "$PY" ]]; then
  echo "no venv found — create it first:" >&2
  echo "  python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

if [[ -f .env ]]; then
  set -a; source .env; set +a
else
  echo "warning: no .env found — APIFY_TOKEN won't be set (reviews source will fail)" >&2
fi

exec "$PY" -m signals.cli "$CMD" --config "$CONFIG"
