#!/usr/bin/env bash
# Run the overlap check before starting the timed workloads. See docs/SETUP.md.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${CORES:?Set a CPU mask covering four distinct physical cores}"
: "${FIQA:?Set FIQA to corpus.jsonl}" "${MSMARCO:?Set MSMARCO to the passage shard}"
: "${APSU_BIN:?Set APSU_BIN to the DDH executable directory}"
: "${SHADE_BIN:?Set SHADE_BIN to the SHADE executable}"
: "${JAVA_CP:?Set JAVA_CP to the adapter classes and both MPC4J jars}"
: "${NATIVE_LIBS:?Set NATIVE_LIBS to colon-separated library directories}"
run=${1:?Pass a new output directory}
for item in "$FIQA" "$MSMARCO" "$APSU_BIN/sender_cli_ddh" "$APSU_BIN/receiver_cli_ddh" "$SHADE_BIN"; do
    [[ -f "$item" ]] || { echo "Missing input or executable: $item" >&2; exit 1; }
done
taskset -c "$CORES" python3 - <<'PY'
import os
from pathlib import Path
def core(cpu):
    d = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology")
    return tuple((d / name).read_text().strip() for name in ("physical_package_id", "core_id"))
mask = os.sched_getaffinity(0)
if len(mask) != 4 or len({core(i) for i in mask}) != 4:
    raise SystemExit("Choose four logical CPUs from four distinct physical cores")
PY
umask 077
mkdir -p "$(dirname "$run")"
mkdir "$run"
for label in L18_overlap L11 L12 L13 L14 L15 L16 L17 L18; do
    exp=${label:1:2}
    overlap=0
    if [[ "$label" == L18_overlap ]]; then overlap=256; fi
    python3 scripts/rag_dedup_workload.py prepare --fiqa "$FIQA" --msmarco "$MSMARCO" \
        --repository-size "$((1 << exp))" --contributor-size 1024 --known-overlap "$overlap" \
        --out-dir "$run/cases/$label"
    python3 - "$run/cases/$label/manifest.json" "$label" <<'PY'
import sys, json
from pathlib import Path
current = json.loads(Path(sys.argv[1]).read_text())
archived = json.loads(Path("results/fig7/trials.json").read_text())[sys.argv[2]]["workload"]
for field in ("repository_sha256", "contributor_sha256", "overlap_size", "novel_size"):
    if current[field] != archived[field]:
        raise SystemExit(f"Workload differs from archived {sys.argv[2]}: {field}")
PY
    taskset -c "$CORES" python3 scripts/run_rag_comparison.py --apsu-bin "$APSU_BIN" \
        --params apsu/256K-1024.json --shade "$SHADE_BIN" --workload "$run/cases/$label" \
        --out-dir "$run/paired/$label" --threads 4 --trials 3
    taskset -c "$CORES" python3 scripts/run_fig7_mpc4j.py --class-path "$JAVA_CP" \
        --library-path "$NATIVE_LIBS" --native --cases "$run/cases" --case "$label" \
        --variant usenix22 ccs24 --trials 3 --out-dir "$run/external"
done
python3 scripts/collect_fig7.py "$run" > "$run/trials.json"
python3 scripts/reproduce.py --trials "$run/trials.json" --out "$run/derived"
