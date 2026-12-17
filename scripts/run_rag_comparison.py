#!/usr/bin/env python3
"""Run both protocols on one workload and report only validated measurements."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
from time import monotonic, sleep


def reserve_ports() -> tuple[int, int, int]:
    sockets = [socket.socket() for _ in range(3)]
    try:
        for connection in sockets:
            connection.bind(("127.0.0.1", 0))
        return tuple(connection.getsockname()[1] for connection in sockets)
    finally:
        for connection in sockets:
            connection.close()


def wait_until_listening(process: subprocess.Popen, port: int) -> None:
    # Check the listener without consuming APSU's one accepted connection.
    deadline = monotonic() + 10
    while monotonic() < deadline and process.poll() is None:
        for protocol in ("tcp", "tcp6"):
            sockets = Path(f"/proc/net/{protocol}").read_text().splitlines()[1:]
            if any(row.split()[3] == "0A" and int(row.split()[1].split(":")[-1], 16) == port
                   for row in sockets):
                return
        sleep(0.025)
    raise RuntimeError(f"APSU receiver did not listen on port {port}")


def log_fields(path: Path, label: str, count: int) -> list[str]:
    pattern = rf"(?m)^{label}((?: [0-9.eE+-]+){{{count}}})\s*$"
    matches = re.findall(pattern, path.read_text(errors="replace"))
    if len(matches) != 1:
        raise ValueError(f"expected one {label} measurement in {path}")
    return matches[0].split()


def run_apsu(args: argparse.Namespace, trial: Path) -> dict:
    kkrt_port, query_port, peqt_port = reserve_ports()
    env = dict(os.environ, RAG_KKRT_PORT=str(kkrt_port), RAG_PEQT_PORT=str(peqt_port))
    common = ["-p", str(args.params), "--port", str(query_port), "-t", str(args.threads), "-l", "info"]
    receiver = [str(args.apsu_bin / "receiver_cli_ddh"), "-d", str(args.workload / "repository.csv"), *common]
    sender = [str(args.apsu_bin / "sender_cli_ddh"), "-q", str(args.workload / "contributor.csv"),
              "-a", "127.0.0.1", *common]
    receiver_log, sender_log = trial / "apsu_receiver.log", trial / "apsu_sender.log"
    start = monotonic()
    with receiver_log.open("wb") as recv:
        process = subprocess.Popen(receiver, stdout=recv, stderr=subprocess.STDOUT, cwd=trial,
                                   env=dict(env, RAG_OUTPUT_TSV=str(trial / "apsu_novel.tsv")))
        try:
            wait_until_listening(process, kkrt_port)
            with sender_log.open("wb") as send:
                subprocess.run(sender, stdout=send, stderr=subprocess.STDOUT, cwd=trial,
                               env=dict(env, RAG_PAYLOADS=str(args.workload / "contributor_payloads.tsv")),
                               check=True, timeout=args.timeout)
            remaining = max(1, args.timeout - (monotonic() - start))
            if process.wait(timeout=remaining) != 0:
                raise RuntimeError(f"APSU receiver failed; see {receiver_log}")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    init, online, recv_bytes = log_fields(receiver_log, "RAG_APSU_RECEIVER", 3)
    send_bytes, = log_fields(sender_log, "RAG_APSU_SENDER", 1)
    return {"setup_s": float(init), "online_s": float(online), "bytes": int(recv_bytes) + int(send_bytes)}


def run_shade(args: argparse.Namespace, trial: Path) -> dict:
    log = trial / "shade.log"
    with log.open("wb") as stream:
        subprocess.run([str(args.shade), "-shade_rag", "-repository", str(args.workload / "repository.csv"),
                        "-contributor", str(args.workload / "contributor.csv"),
                        "-payloads", str(args.workload / "contributor_payloads.tsv"),
                        "-output", str(trial / "shade_novel.tsv"), "-nt", str(args.threads)],
                       check=True, cwd=trial, stdout=stream, stderr=subprocess.STDOUT, timeout=args.timeout)
    init, online, setup_bytes, online_bytes = log_fields(log, "RAG_SHADE", 4)
    return {"setup_s": float(init), "online_s": float(online),
            "bytes": int(setup_bytes) + int(online_bytes),
            "setup_bytes": int(setup_bytes), "online_bytes": int(online_bytes)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("workload", "apsu-bin", "params", "shade", "out-dir"):
        parser.add_argument(f"--{option}", required=True, type=lambda path: Path(path).resolve())
    parser.add_argument("--threads", type=int, default=4, help="worker count for both benchmarks (default: 4)")
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()
    if args.threads < 1:
        parser.error("--threads must be positive")
    manifest = json.loads((args.workload / "manifest.json").read_text())
    args.out_dir.mkdir(parents=True, exist_ok=False)
    results = []
    for i in range(args.trials):
        trial = args.out_dir / f"trial_{i + 1}"
        trial.mkdir()
        protocols = [("apsu", run_apsu), ("shade", run_shade)]
        if i % 2: protocols.reverse()
        measurement = {name: run(args, trial) for name, run in protocols}
        subprocess.run([sys.executable, str(Path(__file__).with_name("rag_dedup_workload.py")), "verify",
                        "--workload", str(args.workload), "--apsu-output", str(trial / "apsu_novel.tsv"),
                        "--shade-output", str(trial / "shade_novel.tsv")], check=True)
        results.append(measurement)
        (args.out_dir / "verified_metrics.json").write_text(
            json.dumps({"workload": manifest, "trials": results}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
