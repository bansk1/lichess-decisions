#!/usr/bin/env bash
# Build the tables from one month of Lichess games, then compare blunder rules.
# Usage: ./run_all.sh 2026-11
set -euo pipefail
MONTH="${1:-2026-11}"
cd "$(dirname "$0")"
python tests/test_pipeline.py
python src/build_tables.py --month "$MONTH" --max-games 1000000 --out data
python src/compare_blunder_rules.py --events data/decision_events.parquet --out results
