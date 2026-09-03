#!/usr/bin/env python3
import csv
import hashlib
import json
import os
import re
import signal
import subprocess
import time
from pathlib import Path


ROOT = Path("/tmp/apsu_repro_codex")
APSU = ROOT / "APSU"
OUT = ROOT / "apsu_results" / "fiqa_s_msmarco_l_s10_l18"
DATA = ROOT / "apsu_bench_data" / "fiqa_s_msmarco_l_s10_l18"
MSMARCO_PARQUET = Path("/home/ghc/1/prisma/artifacts/datasets/msmarco/hf/corpus.parquet")
FIQA_JSONL = Path("/tmp/shade_repro_ghc/experiments/data/fiqa/corpus_all.jsonl")
S_EXP = 10
S_SIZE = 1 << S_EXP
L_EXPS = list(range(11, 19))
PARAMS = "parameters/256K-1024.json"
THREADS = os.environ.get("APSU_THREADS", "4")
LD_LIBRARY_PATH = ":".join([
    "/tmp/apsu_repro_codex/libote210_install/lib",
    "/tmp/shade_repro_ghc/local/lib",
    "/tmp/apsu_repro_codex/local/lib",
    os.environ.get("LD_LIBRARY_PATH", ""),
])


def canonical_record_id(text: str) -> str:
    return hashlib.sha256(" ".join(str(text).split()).lower().encode("utf-8")).hexdigest()


def load_fiqa_ids(count: int) -> list[str]:
    ids = []
    with FIQA_JSONL.open("r", encoding="utf-8") as f:
        for line in f:
            obj = json.loads(line)
            ids.append(str(obj["canonical_id"]))
            if len(ids) >= count:
                break
    if len(ids) < count:
        raise RuntimeError(f"FiQA has only {len(ids)} records, need {count}")
    return ids


def load_msmarco_ids(count: int) -> list[str]:
    import pyarrow.parquet as pq

    ids = []
    seen = set()
    parquet_file = pq.ParquetFile(MSMARCO_PARQUET)
    for batch in parquet_file.iter_batches(batch_size=8192, columns=["text"]):
        texts = batch.to_pydict()["text"]
        for text in texts:
            rid = canonical_record_id(text)
            if rid in seen:
                continue
            seen.add(rid)
            ids.append(rid)
            if len(ids) >= count:
                return ids
    if len(ids) < count:
        raise RuntimeError(f"MS MARCO has only {len(ids)} records, need {count}")
    return ids


def write_lines(path: Path, rows: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def parse_comm(text: str):
    values = {}
    for key in ["R->S", "S->R", "total"]:
        m = re.search(rf"Communication {re.escape(key)}:\s*([0-9]+)\s*(B|KB)", text)
        values[key] = None if not m else int(m.group(1)) * (1024 if m.group(2) == "KB" else 1)
    return values


def parse_printed_mb(text: str) -> float:
    return sum(float(m.group(1)) for m in re.finditer(r"\[([0-9.]+)\s*MB\]", text))


def cleanup_ports(port: int) -> None:
    subprocess.run("fuser -k 1212/tcp >/dev/null 2>&1 || true", shell=True)
    subprocess.run(f"fuser -k {port}/tcp >/dev/null 2>&1 || true", shell=True)


def prepare_inputs() -> None:
    max_l = 1 << max(L_EXPS)
    query = DATA / "sender_fiqa_s2_10.csv"
    if not query.exists():
        write_lines(query, load_fiqa_ids(S_SIZE))
    largest = DATA / "receiver_msmarco_l2_18.csv"
    if not largest.exists():
        write_lines(largest, load_msmarco_ids(max_l))
    for l_exp in L_EXPS:
        path = DATA / f"receiver_msmarco_l2_{l_exp}.csv"
        if path.exists():
            continue
        with largest.open("r", encoding="utf-8") as src:
            rows = [next(src).rstrip("\n") for _ in range(1 << l_exp)]
        write_lines(path, rows)


def run_case(l_exp: int) -> dict[str, object]:
    query_file = DATA / "sender_fiqa_s2_10.csv"
    db_file = DATA / f"receiver_msmarco_l2_{l_exp}.csv"
    case_out = OUT / f"L2_{l_exp}"
    case_out.mkdir(parents=True, exist_ok=True)
    port = 13300 + l_exp
    params = APSU / PARAMS
    recv_log = case_out / "receiver.log"
    send_log = case_out / "sender.log"
    recv_stdout = case_out / "receiver.stdout"
    send_stdout = case_out / "sender.stdout"
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = LD_LIBRARY_PATH
    cleanup_ports(port)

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

    with recv_stdout.open("wb") as ro:
        recv_proc = subprocess.Popen(receiver_cmd, cwd=str(APSU), env=env, stdout=ro, stderr=subprocess.STDOUT)
    time.sleep(1.0)
    sender_start = time.perf_counter()
    with send_stdout.open("wb") as so:
        send_proc = subprocess.run(sender_cmd, cwd=str(APSU), env=env, stdout=so, stderr=subprocess.STDOUT, timeout=14400)
    sender_wall = time.perf_counter() - sender_start
    try:
        recv_proc.wait(timeout=60)
    except subprocess.TimeoutExpired:
        recv_proc.send_signal(signal.SIGINT)
        try:
            recv_proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            recv_proc.kill()
            recv_proc.wait(timeout=10)

    send_text = send_stdout.read_text(encoding="utf-8", errors="replace")
    recv_text = recv_stdout.read_text(encoding="utf-8", errors="replace")
    if send_log.exists():
        send_text += "\n" + send_log.read_text(encoding="utf-8", errors="replace")
    if recv_log.exists():
        recv_text += "\n" + recv_log.read_text(encoding="utf-8", errors="replace")
    comm = parse_comm(send_text)
    zmq_mb = None if comm["total"] is None else comm["total"] / 1_000_000
    printed_mb = parse_printed_mb(send_text) + parse_printed_mb(recv_text)
    total_mb = None if zmq_mb is None else zmq_mb + printed_mb
    return {
        "small_dataset": "FiQA",
        "large_dataset": "MS MARCO",
        "S_exp": S_EXP,
        "S_size": S_SIZE,
        "L_exp": l_exp,
        "L_size": 1 << l_exp,
        "params": PARAMS,
        "threads": THREADS,
        "sender_returncode": send_proc.returncode,
        "receiver_returncode": recv_proc.returncode,
        "total_time_s": sender_wall,
        "zmq_total_MB": zmq_mb,
        "peqt_ot_printed_MB": printed_mb,
        "total_comm_MB": total_mb,
    }


def write_tex(rows: list[dict[str, object]]) -> None:
    lines = [
        r"\begin{table}[t]",
        r"\centering",
        r"\caption{APSU total runtime and communication with $|\mathcal{S}|=2^{10}$ from FiQA and $|\mathcal{L}|$ from MS MARCO.}",
        r"\label{tab:apsu-fiqa-msmarco-s10-l18}",
        r"\begin{tabular}{c|c|c}",
        r"\hline",
        r"$|\mathcal{L}|$ & Total Time (s) & Total Comm. (MB) \\",
        r"\hline",
    ]
    for row in rows:
        lines.append(
            rf"$2^{{{row['L_exp']}}}$ & {float(row['total_time_s']):.3f} & {float(row['total_comm_MB']):.3f} \\"
        )
    lines += [r"\hline", r"\end{tabular}", r"\end{table}"]
    (OUT / "apsu_fiqa_s_msmarco_l_s10_l18_table.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    prepare_inputs()
    rows = []
    csv_path = OUT / "apsu_fiqa_s_msmarco_l_s10_l18_results.csv"
    for l_exp in L_EXPS:
        print(f"[APSU] S=FiQA 2^{S_EXP}, L=MS MARCO 2^{l_exp}", flush=True)
        row = run_case(l_exp)
        rows.append(row)
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        write_tex(rows)
        print(row, flush=True)
    print(csv_path)
    print(OUT / "apsu_fiqa_s_msmarco_l_s10_l18_table.tex")


if __name__ == "__main__":
    main()
