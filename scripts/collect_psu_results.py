#!/usr/bin/env python3
"""Collect MPC4J UPSU output files into comparable CSV and LaTeX tables."""

from __future__ import annotations

import argparse
import csv
import glob
from pathlib import Path


def read_output(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    for row in rows:
        row["_file"] = str(path)
    return rows


def to_int(row: dict[str, str], key: str) -> int:
    return int(row[key].strip())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--glob", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--label", default="ZLP24_PKE_VECTORIZED_PIR")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    party_rows = []
    for name in glob.glob(args.glob):
        party_rows.extend(read_output(Path(name)))

    grouped: dict[tuple[int, int], list[dict[str, str]]] = {}
    for row in party_rows:
        server_size = to_int(row, "Server Set Size")
        client_size = to_int(row, "Client Set Size")
        grouped.setdefault((server_size, client_size), []).append(row)

    rows = []
    for (server_size, client_size), group in sorted(grouped.items()):
        init_ms = max(to_int(r, "Init Time(ms)") for r in group)
        pto_ms = max(to_int(r, "Pto  Time(ms)") for r in group)
        total_send_bytes = sum(to_int(r, "Init Send Bytes(B)") + to_int(r, "Pto  Send Bytes(B)") for r in group)
        total_payload_bytes = sum(
            to_int(r, "Init Payload Bytes(B)") + to_int(r, "Pto  Payload Bytes(B)") for r in group
        )
        rows.append({
            "protocol": args.label,
            "small_size": server_size,
            "large_size": client_size,
            "small_exp": server_size.bit_length() - 1,
            "large_exp": client_size.bit_length() - 1,
            "init_time_s": init_ms / 1000,
            "pto_time_s": pto_ms / 1000,
            "total_time_s": (init_ms + pto_ms) / 1000,
            "total_send_mb": total_send_bytes / (1024 * 1024),
            "total_payload_mb": total_payload_bytes / (1024 * 1024),
            "party_rows": len(group),
        })

    csv_path = out_dir / "psu_results.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        fieldnames = list(rows[0]) if rows else []
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    tex_path = out_dir / "psu_vs_shade_table.tex"
    with tex_path.open("w", encoding="utf-8") as f:
        f.write(r"""\begin{table*}[t]
\centering
\caption{Runtime and communication of PSU under the same set-size range.}
\label{tab:psu-results}
\resizebox{\textwidth}{!}{%
\begin{tabular}{c|c|c|c|c|c|c}
\hline
Protocol & $|\mathcal{S}|$ & $|\mathcal{L}|$ & Init (s) & Online (s) & Total (s) & Total Comm. (MB) \\
\hline
""")
        for row in rows:
            f.write(
                f"{row['protocol']} & $2^{{{row['small_exp']}}}$ & $2^{{{row['large_exp']}}}$ & "
                f"{row['init_time_s']:.4f} & {row['pto_time_s']:.4f} & "
                f"{row['total_time_s']:.4f} & {row['total_send_mb']:.4f} \\\\\n"
            )
        f.write(r"""\hline
\end{tabular}%
}
\end{table*}
""")

    print(csv_path)
    print(tex_path)


if __name__ == "__main__":
    main()
