#!/usr/bin/env python3
"""Run the reproducible SHADE microbenchmark suite.

Rows are labelled by dataset because the released SHADE executable benchmarks
random protocol inputs rather than reading corpus text.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import time
from pathlib import Path


FLOAT_RE = r"([0-9]+(?:\.[0-9]+)?)"


def run_cmd(cmd: list[str], timeout: int) -> tuple[int, str, float]:
    start = time.perf_counter()
    proc = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    return proc.returncode, proc.stdout, time.perf_counter() - start


def parse_metrics(test: str, output: str) -> dict:
    metrics: dict[str, str | float] = {}
    if test == "oprf":
        patterns = {
            "total_time_ms": rf"Total time:\s*{FLOAT_RE}\s*ms",
            "pure_oprf_time_ms": rf"Pure OPRF time:\s*{FLOAT_RE}\s*ms",
            "oprf_time_per_element_ms": rf"OPRF time per element:\s*{FLOAT_RE}\s*ms/element",
            "sender_sent_bytes": r"Sender sent:\s*([0-9]+)\s*bytes",
            "receiver_sent_bytes": r"Receiver sent:\s*([0-9]+)\s*bytes",
            "total_communication_bytes": r"Total communication:\s*([0-9]+)\s*bytes",
            "bits_per_element": rf"Bits per element:\s*{FLOAT_RE}",
        }
    else:
        patterns = {
            "total_time_ms": rf"total\s*{FLOAT_RE}ms",
            "d_vector_size_mb": rf"D vector size:\s*{FLOAT_RE}\s*MB",
        }
    for key, pattern in patterns.items():
        match = re.search(pattern, output)
        if match:
            value = match.group(1)
            metrics[key] = float(value) if "." in value else int(value)
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", default="/tmp/shade_repro_ghc/SHADE/build_sv/main")
    parser.add_argument("--manifest", default="/tmp/shade_repro_ghc/experiments/data/manifest.json")
    parser.add_argument("--out-dir", default="/tmp/shade_repro_ghc/experiments/results")
    parser.add_argument("--min-exp", type=int, default=10)
    parser.add_argument("--max-exp", type=int, default=15)
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--threads", nargs="+", type=int, default=[1, 2, 4])
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()

    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    out_dir = Path(args.out_dir)
    log_dir = out_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    rows = []

    for dataset_name, dataset_meta in manifest["datasets"].items():
        for exp in range(args.min_exp, args.max_exp + 1):
            size_meta = dataset_meta["sizes"].get(str(exp), {})
            if size_meta.get("status") != "ok":
                continue

            commands = [("paxos", 1, [args.binary, "-paxos", "-b", "32", "-nn", str(exp), "-t", str(args.trials), "-v"])]
            for nt in args.threads:
                commands.append(("oprf", nt, [args.binary, "-oprf", "-nn", str(exp), "-t", str(args.trials), "-nt", str(nt), "-v"]))

            for test, nt, cmd in commands:
                label = f"{dataset_name}_{test}_2e{exp}_nt{nt}"
                rc, output, wall = run_cmd(cmd, args.timeout)
                log_path = log_dir / f"{label}.log"
                log_path.write_text(output, encoding="utf-8")
                metrics = parse_metrics(test, output)
                row = {
                    "dataset": dataset_name,
                    "ir_dataset_id": dataset_meta["ir_dataset_id"],
                    "test": test,
                    "exp": exp,
                    "n": 1 << exp,
                    "threads": nt,
                    "trials": args.trials,
                    "returncode": rc,
                    "wall_seconds": round(wall, 6),
                    "log_path": str(log_path),
                    **metrics,
                }
                rows.append(row)
                print(json.dumps(row, sort_keys=True))

    csv_path = out_dir / "microbench_results.csv"
    fieldnames = sorted({key for row in rows for key in row})
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {csv_path}")


if __name__ == "__main__":
    main()
