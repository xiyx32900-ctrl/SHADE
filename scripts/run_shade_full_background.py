#!/usr/bin/env python3
"""Run the patched SHADE full benchmark over a grid and write reusable CSVs."""

from __future__ import annotations

import argparse
import csv
import subprocess
import time
from pathlib import Path


SHADE_BIN = Path("/tmp/shade_repro_ghc/SHADE/build_sv/main")
SHADE_DIR = Path("/tmp/shade_repro_ghc/SHADE")


def parse_exps(value: str) -> list[int]:
    return [int(x) for x in value.split(",") if x.strip()]


def run_one(s_exp: int, l_exp: int, trials: int, threads: int, bandwidth: float) -> list[dict[str, str]]:
    cmd = [
        str(SHADE_BIN),
        "-shade_full",
        "-sn",
        str(s_exp),
        "-ln",
        str(l_exp),
        "-t",
        str(trials),
        "-nt",
        str(threads),
        "-bw",
        str(bandwidth),
    ]
    proc = subprocess.run(cmd, cwd=SHADE_DIR, text=True, capture_output=True, check=True)
    rows: list[dict[str, str]] = []
    header: list[str] | None = None
    for line in proc.stdout.splitlines():
        if line.startswith("trial,"):
            header = next(csv.reader([line]))
        elif header and line and line[0].isdigit():
            row = dict(zip(header, next(csv.reader([line]))))
            row["s_exp"] = str(s_exp)
            row["l_exp"] = str(l_exp)
            row["raw_stdout"] = ""
            rows.append(row)
    if not rows:
        raise RuntimeError(f"no result rows for S=2^{s_exp}, L=2^{l_exp}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--s-exps", default="10,13,15")
    parser.add_argument("--l-exps", default="11,12,13,14,15,16,17,18,19,20")
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--bandwidth", type=float, default=10000000000.0)
    parser.add_argument("--out-dir", default="/tmp/shade_repro_ghc/experiments/results/shade_full_latest")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "shade_full_results.csv"
    log_path = out_dir / "shade_full_progress.log"
    fieldnames: list[str] | None = None

    with csv_path.open("w", newline="", encoding="utf-8") as cf, log_path.open("a", encoding="utf-8") as lf:
        writer: csv.DictWriter[str] | None = None
        for s_exp in parse_exps(args.s_exps):
            for l_exp in parse_exps(args.l_exps):
                started = time.strftime("%Y-%m-%d %H:%M:%S")
                print(f"{started} start S=2^{s_exp} L=2^{l_exp}", file=lf, flush=True)
                rows = run_one(s_exp, l_exp, args.trials, args.threads, args.bandwidth)
                if writer is None:
                    fieldnames = list(rows[0].keys())
                    writer = csv.DictWriter(cf, fieldnames=fieldnames)
                    writer.writeheader()
                for row in rows:
                    writer.writerow(row)
                cf.flush()
                finished = time.strftime("%Y-%m-%d %H:%M:%S")
                print(f"{finished} done S=2^{s_exp} L=2^{l_exp}", file=lf, flush=True)

    print(csv_path)


if __name__ == "__main__":
    main()
