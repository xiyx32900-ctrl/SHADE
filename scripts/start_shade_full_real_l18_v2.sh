#!/usr/bin/env bash
set -euo pipefail

OUT_DIR=/tmp/shade_repro_ghc/experiments/results/shade_full_real_l18_v2
mkdir -p "$OUT_DIR"
cd /tmp/shade_repro_ghc/experiments

nohup /usr/bin/python3 run_shade_full_background.py \
  --s-exps 10,13,15 \
  --l-exps 11,12,13,14,15,16,17,18 \
  --trials 1 \
  --threads 4 \
  --bandwidth 10000000000 \
  --out-dir "$OUT_DIR" \
  > "$OUT_DIR/nohup.log" 2>&1 < /dev/null &

echo "$!" > "$OUT_DIR/pid.txt"
echo "$OUT_DIR"
cat "$OUT_DIR/pid.txt"
