#!/usr/bin/env python3
import csv
import json
import os
import re
import signal
import subprocess
import time
from pathlib import Path


ROOT = Path("/tmp/apsu_repro_codex")
APSU = ROOT / "APSU"
SHADE_DATA = Path("/tmp/shade_repro_ghc/experiments/data")
OUT = ROOT / "apsu_results" / "real_datasets_s10"
DATA = ROOT / "apsu_bench_data" / "real_datasets_s10"
S_EXP = 10
S_SIZE = 1 << S_EXP
THREADS = os.environ.get("APSU_THREADS", "4")
L_EXPS = [11, 12, 13, 14, 15, 16]
DATASETS = ["msmarco", "fiqa"]
PARAMS = "parameters/256K-1024.json"
LD_LIBRARY_PATH = ":".join([
    "/tmp/apsu_repro_codex/libote210_install/lib",
    "/tmp/shade_repro_ghc/local/lib",
    "/tmp/apsu_repro_codex/local/lib",
    os.environ.get("LD_LIBRARY_PATH", ""),
])


def read_ids(path: Path, limit: int):
    ids = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if len(ids) >= limit:
                break
            obj = json.loads(line)
            ids.append(str(obj.get("canonical_id") or obj.get("id") or obj.get("source_doc_id")))
    return ids


def write_lines(path: Path, items):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for item in items:
            f.write(f"{item}\n")


def ms_to_s(value: str) -> float:
    return float(value) / 1000.0


def parse_comm(text: str):
    values = {}
    for key in ["R->S", "S->R", "total"]:
        m = re.search(rf"Communication {re.escape(key)}:\s*([0-9]+)\s*(B|KB)", text)
        values[key] = None if not m else int(m.group(1)) * (1024 if m.group(2) == "KB" else 1)
    return values


def parse_timing(text: str):
    timings = {}
    for line in text.splitlines():
        m = re.search(r"INFO\s+\S+\s+(.+?)\s*:\s+\d+\s+instances\.\s+Duration:\s+([0-9.]+)ms", line)
        if m:
            timings[m.group(1).strip()] = ms_to_s(m.group(2))
            continue
        m = re.search(r"INFO\s+\S+\s+(.+?)\s*:\s+\d+\s+instances\.\s+Average:\s+([0-9.]+)ms", line)
        if m:
            timings[m.group(1).strip() + " avg"] = ms_to_s(m.group(2))
    for label, pattern in {
        "kkrt_base_ot_sender_s": r"baseOT time\s*([0-9.]+)",
        "ddh_peqt_sender_s": r"DDH-based PEQT: Sender side takes time =\s*([0-9.]+)\s*ms",
        "naor_pinkas_receiver_s": r"Naor-Pinkas OT: Receiver side takes time\s*([0-9.]+)\s*ms",
        "alsz_sender_s": r"ALSZ OTE: Sender side takes time\s*([0-9.]+)\s*ms",
        "kkrt_base_ot_receiver_s": r"baseOT time\s*([0-9.]+)",
        "oprf_receiver_s": r"oprf time\s*([0-9.]+)",
        "ddh_peqt_receiver_s": r"DDH-based PEQT: Receiver side takes time =\s*([0-9.]+)\s*ms",
        "naor_pinkas_sender_s": r"Naor-Pinkas OT: Sender side takes time\s*([0-9.]+)\s*ms",
        "alsz_receiver_s": r"ALSZ OTE: Receiver side takes time\s*([0-9.]+)\s*ms",
    }.items():
        m = re.search(pattern, text)
        if m:
            timings[label] = ms_to_s(m.group(1))
    m = re.search(r"receiver all time\s*([0-9.]+)", text)
    if m:
        timings["receiver_all_time"] = ms_to_s(m.group(1))
    return timings


def parse_peqt_comm(text: str):
    total = 0.0
    for m in re.finditer(r"\[([0-9.]+)\s*MB\]", text):
        total += float(m.group(1))
    return total


def cleanup_ports():
    subprocess.run("fuser -k 1212/tcp >/dev/null 2>&1 || true", shell=True)
    for port in range(13211, 13270):
        subprocess.run(f"fuser -k {port}/tcp >/dev/null 2>&1 || true", shell=True)


def prepare_case(dataset: str, l_exp: int):
    corpus = SHADE_DATA / dataset / "corpus_all.jsonl"
    all_ids = read_ids(corpus, 1 << l_exp)
    if len(all_ids) < (1 << l_exp):
        raise RuntimeError(f"{dataset} has only {len(all_ids)} rows, cannot run L=2^{l_exp}")
    db_ids = all_ids[: 1 << l_exp]
    query_ids = db_ids[: S_SIZE]
    case_dir = DATA / dataset / f"L2_{l_exp}"
    db_file = case_dir / "receiver_db.csv"
    query_file = case_dir / "sender_query.csv"
    write_lines(db_file, db_ids)
    write_lines(query_file, query_ids)
    return db_file, query_file


def run_case(dataset: str, l_exp: int):
    l_size = 1 << l_exp
    db_file, query_file = prepare_case(dataset, l_exp)
    case_out = OUT / dataset
    case_out.mkdir(parents=True, exist_ok=True)
    port = 13200 + l_exp
    params = APSU / PARAMS
    recv_log = case_out / f"receiver_L2_{l_exp}.log"
    send_log = case_out / f"sender_L2_{l_exp}.log"
    recv_stdout = case_out / f"receiver_L2_{l_exp}.stdout"
    send_stdout = case_out / f"sender_L2_{l_exp}.stdout"
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = LD_LIBRARY_PATH
    cleanup_ports()

    receiver_cmd = [
        str(APSU / "build/bin/receiver_cli_ddh"),
        "-d", str(db_file), "-p", str(params), "--port", str(port),
        "-t", THREADS, "-f", str(recv_log), "-l", "info",
    ]
    sender_cmd = [
        str(APSU / "build/bin/sender_cli_ddh"),
        "-q", str(query_file), "-p", str(params), "-a", "127.0.0.1", "--port", str(port),
        "-t", THREADS, "-f", str(send_log), "-l", "info",
    ]

    t0 = time.perf_counter()
    with recv_stdout.open("wb") as ro:
        recv_proc = subprocess.Popen(receiver_cmd, cwd=str(APSU), env=env, stdout=ro, stderr=subprocess.STDOUT)
    time.sleep(1.0)
    sender_start = time.perf_counter()
    with send_stdout.open("wb") as so:
        send_proc = subprocess.run(sender_cmd, cwd=str(APSU), env=env, stdout=so, stderr=subprocess.STDOUT, timeout=7200)
    sender_wall = time.perf_counter() - sender_start
    try:
        recv_proc.wait(timeout=45)
    except subprocess.TimeoutExpired:
        recv_proc.send_signal(signal.SIGINT)
        try:
            recv_proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            recv_proc.kill()
            recv_proc.wait(timeout=10)
    wall = time.perf_counter() - t0

    send_text = send_stdout.read_text(encoding="utf-8", errors="replace")
    recv_text = recv_stdout.read_text(encoding="utf-8", errors="replace")
    if send_log.exists():
        send_text += "\n" + send_log.read_text(encoding="utf-8", errors="replace")
    if recv_log.exists():
        recv_text += "\n" + recv_log.read_text(encoding="utf-8", errors="replace")

    comm = parse_comm(send_text)
    sender_timing = parse_timing(send_text)
    receiver_timing = parse_timing(recv_text)
    peqt_ot_mb = parse_peqt_comm(send_text) + parse_peqt_comm(recv_text)
    zmq_total_mb = None if comm["total"] is None else comm["total"] / 1_000_000
    total_mb = None if zmq_total_mb is None else zmq_total_mb + peqt_ot_mb
    return {
        "dataset": dataset,
        "S_exp": S_EXP,
        "S_size": S_SIZE,
        "L_exp": l_exp,
        "L_size": l_size,
        "params": PARAMS,
        "threads": THREADS,
        "sender_returncode": send_proc.returncode,
        "receiver_returncode": recv_proc.returncode,
        "wall_s": wall,
        "sender_wall_s": sender_wall,
        "zmq_total_MB": zmq_total_mb,
        "peqt_ot_printed_MB": peqt_ot_mb,
        "total_printed_MB": total_mb,
        "sender_create_query_s": sender_timing.get("Sender::create_query"),
        "sender_encrypt_data_s": sender_timing.get("Sender::create_query::encrypt_data"),
        "sender_prepare_data_s": sender_timing.get("Sender::create_query::prepare_data"),
        "sender_process_result_worker_avg_s": max([v for k, v in sender_timing.items() if k.startswith("Sender::process_result_worker")] or [0]),
        "receiver_preprocess_s": receiver_timing.get("preprocess_unlabeled_data"),
        "receiver_insert_s": receiver_timing.get("ReceiverDB::insert_or_assign (unlabeled)"),
        "receiver_generate_caches_s": receiver_timing.get("ReceiverDB::generate_caches"),
        "receiver_run_query_s": receiver_timing.get("Receiver::RunQuery"),
        "receiver_dispatch_query_s": receiver_timing.get("ZMQReceiverDispatcher::dispatch_query"),
        "receiver_all_time_s": receiver_timing.get("receiver_all_time"),
        "kkrt_base_ot_sender_s": sender_timing.get("kkrt_base_ot_sender_s"),
        "ddh_peqt_sender_s": sender_timing.get("ddh_peqt_sender_s"),
        "naor_pinkas_receiver_s": sender_timing.get("naor_pinkas_receiver_s"),
        "alsz_sender_s": sender_timing.get("alsz_sender_s"),
        "oprf_receiver_s": receiver_timing.get("oprf_receiver_s"),
        "ddh_peqt_receiver_s": receiver_timing.get("ddh_peqt_receiver_s"),
        "naor_pinkas_sender_s": receiver_timing.get("naor_pinkas_sender_s"),
        "alsz_receiver_s": receiver_timing.get("alsz_receiver_s"),
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    csv_path = OUT / "apsu_real_datasets_s10_results.csv"
    for dataset in DATASETS:
        for l_exp in L_EXPS:
            print(f"[APSU] running {dataset}, S=2^{S_EXP}, L=2^{l_exp}", flush=True)
            row = run_case(dataset, l_exp)
            rows.append(row)
            with csv_path.open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
            print(row, flush=True)
    print(f"wrote {csv_path}")


if __name__ == "__main__":
    main()
