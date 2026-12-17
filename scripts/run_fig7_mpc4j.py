#!/usr/bin/env python3
"""Measure and verify the two MPC4J RAG baselines using the shared FiQA/MS MARCO files."""

import argparse
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
from time import monotonic, sleep

from rag_dedup_workload import read_objects, read_protocol_output


def reserve_port_pair():
    for _ in range(100):
        port = 17000 + secrets.randbelow(14000)
        with socket.socket() as first, socket.socket() as second:
            try:
                first.bind(("127.0.0.1", port))
                second.bind(("127.0.0.1", port + 1))
            except OSError:
                continue
            return port
    raise RuntimeError("Could not reserve two consecutive loopback ports")


def measure(args, variant, workload, trial, manifest):
    output = trial / "novel.tsv"
    files = [
        (workload / "contributor.csv", manifest["repository_size"]),
        (workload / "repository.csv", manifest["contributor_size"]),
    ]
    port = reserve_port_pair()
    common = [
        "java", "-ea", "--enable-preview", "--add-modules=jdk.incubator.vector",
        "-XX:ActiveProcessorCount=4", "-Djava.util.concurrent.ForkJoinPool.common.parallelism=3",
        "-Xms256m", f"-Xmx{args.heap}", f"-Djava.library.path={args.library_path}",
        f"-Dfig7.native={'true' if args.native else 'false'}", "-cp", args.class_path,
        "Fig7Mpc4jRag", variant,
    ]
    payload_file = workload / "contributor_payloads.tsv"
    env = dict(os.environ, OMP_NUM_THREADS="4", LD_LIBRARY_PATH=args.library_path + ":" + os.environ.get("LD_LIBRARY_PATH", ""))
    logs = [trial / f"party_{party}.log" for party in range(2)]
    processes = []
    try:
        for party, (tokens, peer_size) in enumerate(files):
            with logs[party].open("wb") as log:
                processes.append(subprocess.Popen(
                    [*common, str(party), str(port), str(tokens), str(peer_size),
                     str(payload_file) if party == 0 else "-", str(output)],
                    stdout=log, stderr=subprocess.STDOUT, cwd=trial, env=env,
                ))
        deadline = monotonic() + args.timeout
        while not all(proc.poll() == 0 for proc in processes):
            statuses = [proc.poll() for proc in processes]
            if any(status not in (None, 0) for status in statuses):
                raise RuntimeError(f"{variant} parties exited with {statuses}. See logs in {trial}")
            if monotonic() >= deadline:
                raise TimeoutError(f"{variant} exceeded {args.timeout} seconds. See logs in {trial}")
            sleep(0.1)
    finally:
        for proc in processes:
            if proc.poll() is None:
                proc.kill()
            proc.wait()

    expected = {record["canonical_id"]: record["text"]
                for record in read_objects(workload / "expected_novel.jsonl")}
    actual = list(read_protocol_output(output))
    if len(actual) != len(expected) or {r["canonical_id"]: r["text"] for r in actual} != expected:
        raise RuntimeError(f"{variant} returned an incorrect novel-record set in {trial}")

    parties = []
    for party, path in enumerate(logs):
        pattern = rf"(?m)^FIG7_MPC4J {party} ([\d.]+) ([\d.]+) (\d+) (\d+)$"
        setup, online, setup_bytes, online_bytes = re.search(pattern, path.read_text()).groups()
        parties.append((float(setup), float(online), int(setup_bytes), int(online_bytes)))
    print(f"{variant}: verified {len(actual)} novel tokens and full records in {trial}", flush=True)
    return {
        "setup_s": max(p[0] for p in parties), "online_s": max(p[1] for p in parties),
        "setup_bytes": sum(p[2] for p in parties), "online_bytes": sum(p[3] for p in parties),
        "bytes": sum(p[2] + p[3] for p in parties),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--class-path", required=True)
    parser.add_argument("--library-path", required=True)
    parser.add_argument("--case", nargs="+", required=True)
    parser.add_argument("--variant", nargs="+", choices=("usenix22", "ccs24"), required=True)
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=1800)
    parser.add_argument("--heap", default="6g")
    args = parser.parse_args()
    if len(os.sched_getaffinity(0)) != 4:
        parser.error("pin the benchmark to four logical processors using taskset")
    for scenario in args.case:
        workload = args.cases.resolve() / scenario
        manifest = json.loads((workload / "manifest.json").read_text())
        for variant in args.variant:
            case_out = args.out_dir.resolve() / scenario / variant
            case_out.mkdir(parents=True, exist_ok=True)
            metrics = case_out / "verified_metrics.json"
            if metrics.exists():
                report = json.loads(metrics.read_text())
                if report["workload"] != manifest or report["native_backend"] != args.native:
                    raise RuntimeError(f"Report configuration changed in {metrics}")
            else:
                report = {"workload": manifest, "native_backend": args.native, "trials": []}
            for index in range(len(report["trials"]), args.trials):
                trial = case_out / f"trial_{index + 1}"
                trial.mkdir(exist_ok=True)
                report["trials"].append(measure(args, variant, workload, trial, manifest))
                metrics.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
