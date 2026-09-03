#!/usr/bin/env python3
"""Re-run SHADE paper-style totals on the server without touching source code.

The script expects the already-built server checkout produced by the existing
reproduction work. It only creates a new result directory and writes CSV/TeX
summaries for |S|=2^10 and |L|=2^10..2^18.
"""

from __future__ import annotations

import argparse
import csv
import re
import subprocess
import time
from pathlib import Path


DEFAULT_SHADE_DIR = Path("/tmp/shade_repro_ghc/SHADE")
DEFAULT_BINARY = DEFAULT_SHADE_DIR / "build_sv/main"
DEFAULT_OUT_DIR = Path("/tmp/shade_repro_ghc/experiments/results/shade_paper_s10_l10_l18_rerun")


def mib(value: float) -> float:
    return value / (1024 * 1024)


def tex_num(value: str | float, digits: int = 4) -> str:
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return "--"


def parse_result(stdout: str) -> dict[str, str] | None:
    header: list[str] | None = None
    for line in stdout.splitlines():
        if line.startswith("trial,"):
            header = next(csv.reader([line]))
        elif header and line and line[0].isdigit():
            return dict(zip(header, next(csv.reader([line]))))
    return None


def parse_peak_rss(stderr: str) -> int | None:
    # GNU time -v: "Maximum resident set size (kbytes): N"
    m = re.search(r"Maximum resident set size.*?:\s*([0-9]+)", stderr)
    if m:
        return int(m.group(1)) * 1024
    # BSD/macOS time -l: "N  maximum resident set size"
    m = re.search(r"([0-9]+)\s+maximum resident set size", stderr)
    if m:
        return int(m.group(1))
    return None


def run_one(binary: Path, shade_dir: Path, s_exp: int, l_exp: int, trials: int, threads: int, bandwidth: float) -> dict[str, object]:
    cmd = [
        "/usr/bin/time",
        "-v",
        str(binary),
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
    started = time.time()
    proc = subprocess.run(cmd, cwd=shade_dir, text=True, capture_output=True)
    measured_wall_s = time.time() - started
    parsed = parse_result(proc.stdout)
    peak_rss_bytes = parse_peak_rss(proc.stderr)

    base: dict[str, object] = {
        "small_exp": s_exp,
        "large_exp": l_exp,
        "small_size": 1 << s_exp,
        "large_size": 1 << l_exp,
        "returncode": proc.returncode,
        "measured_wall_s": measured_wall_s,
        "peak_rss_bytes": peak_rss_bytes if peak_rss_bytes is not None else "",
        "peak_rss_mb": mib(peak_rss_bytes) if peak_rss_bytes is not None else "",
        "error": "",
    }
    if parsed is None:
        base["error"] = (proc.stderr or proc.stdout).strip().replace("\n", " ")[:500]
        return base

    setup_bytes = int(parsed["setup_bytes"])
    ot_bytes = int(parsed["ot_bytes"])
    total_comm_bytes = int(parsed["total_comm_bytes"])
    online_cipher_bytes = total_comm_bytes - setup_bytes - ot_bytes
    online_cpu_s = (
        float(parsed["cuckoo_perm_s"])
        + float(parsed["decode_s"])
        + float(parsed["rerand_s"])
        + float(parsed["decrypt_match_s"])
    )
    base.update(parsed)
    base.update(
        {
            "online_cpu_s": online_cpu_s,
            "online_cipher_bytes": online_cipher_bytes,
            "setup_mb": mib(setup_bytes),
            "online_msg_mb": mib(online_cipher_bytes),
            "ot_mb": mib(ot_bytes),
            "total_comm_mb": mib(total_comm_bytes),
        }
    )
    return base


def write_tex(rows: list[dict[str, object]], path: Path) -> None:
    lines = [
        r"\begin{table*}[t]",
        r"\centering",
        r"\caption{Reproduced \textsc{SHADE} total runtime and communication for $|\mathcal{S}|=2^{10}$.}",
        r"\label{tab:shade-paper-s10-l10-l18-rerun}",
        r"\resizebox{\textwidth}{!}{%",
        r"\begin{tabular}{c|c|ccc|c}",
        r"\hline",
        r"$|\mathcal{S}|$ & $|\mathcal{L}|$ & Total CPU & Total Wall & Measured Wall & Total Comm. \\",
        r"& & (s) & (s, 10Gbps) & (s) & (MiB) \\",
        r"\hline",
    ]
    for row in rows:
        if row.get("error"):
            total_cpu = total_wall = measured = comm = "--"
        else:
            total_cpu = tex_num(row.get("total_cpu_s"))
            total_wall = tex_num(row.get("total_wall_with_tx_s"))
            measured = tex_num(row.get("measured_wall_s"))
            comm = tex_num(row.get("total_comm_mb"))
        lines.append(
            rf"$2^{{{int(row['small_exp'])}}}$ & $2^{{{int(row['large_exp'])}}}$ & "
            rf"{total_cpu} & {total_wall} & {measured} & {comm} \\"
        )
    lines += [r"\hline", r"\end{tabular}%", r"}", r"\end{table*}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--shade-dir", type=Path, default=DEFAULT_SHADE_DIR)
    parser.add_argument("--binary", type=Path, default=DEFAULT_BINARY)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--s-exp", type=int, default=10)
    parser.add_argument("--l-min", type=int, default=10)
    parser.add_argument("--l-max", type=int, default=18)
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--bandwidth", type=float, default=10_000_000_000.0)
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.out_dir / "shade_paper_s10_l10_l18_totals.csv"
    tex_path = args.out_dir / "shade_paper_s10_l10_l18_totals.tex"
    log_path = args.out_dir / "run.log"

    if not args.binary.exists():
        raise FileNotFoundError(f"SHADE binary not found: {args.binary}")

    rows: list[dict[str, object]] = []
    with log_path.open("w", encoding="utf-8") as log:
        for l_exp in range(args.l_min, args.l_max + 1):
            stamp = time.strftime("%Y-%m-%d %H:%M:%S")
            print(f"{stamp} start S=2^{args.s_exp} L=2^{l_exp}", flush=True)
            log.write(f"{stamp} start S=2^{args.s_exp} L=2^{l_exp}\n")
            row = run_one(args.binary, args.shade_dir, args.s_exp, l_exp, args.trials, args.threads, args.bandwidth)
            rows.append(row)
            done = time.strftime("%Y-%m-%d %H:%M:%S")
            log.write(f"{done} done rc={row['returncode']} error={row.get('error', '')}\n")
            print(f"{done} done S=2^{args.s_exp} L=2^{l_exp} rc={row['returncode']}", flush=True)

    fieldnames: list[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    write_tex(rows, tex_path)

    print(csv_path)
    print(tex_path)
    print(log_path)


if __name__ == "__main__":
    main()
