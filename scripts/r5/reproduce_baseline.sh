#!/usr/bin/env bash
# RT-05 Phase 0: reproduce the organiser baseline score in an isolated temp copy.
# Usage: scripts/r5/reproduce_baseline.sh <organiser_pack_dir> <output_dir>
# The organiser pack is copied, never modified. Writes score_baseline.json and baseline_run.log to <output_dir>.
set -euo pipefail
PACK="$(cd "$1" && pwd)"; OUT="$(mkdir -p "$2" && cd "$2" && pwd)"
PY="${PYTHON:-python3}"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
cp -R "$PACK"/. "$TMP"/
cd "$TMP"
{
  echo "# pack: $PACK"; echo "# python: $($PY --version 2>&1)"; echo "# date: $(date -u +%FT%TZ)"
  shasum -a 256 evaluate.py baseline/baseline.py data/*.csv
  "$PY" baseline/baseline.py
  "$PY" evaluate.py --submission submission/R5_predictions.csv --truth data/feedback_labels_train.csv --out score.json
} 2>&1 | tee "$OUT/baseline_run.log"
cp score.json "$OUT/score_baseline.json"
"$PY" - "$OUT/score_baseline.json" <<'PYEOF'
import json, sys
s = json.load(open(sys.argv[1]))
assert abs(s["primary_score"] - 0.4808) < 0.0005, f"baseline primary {s['primary_score']} differs from expected 0.4808"
print("baseline reproduced:", s["primary_score"])
PYEOF
