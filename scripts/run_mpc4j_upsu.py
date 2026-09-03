#!/usr/bin/env python3
"""Run MPC4J UPSU for SHADE-comparable set sizes.

The script creates MPC4J byte-set inputs from reusable dataset identifiers when
available, fills larger sizes deterministically, runs both Netty parties on
localhost, and collects total time / total communication from MPC4J .output
files.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path


JAR = Path("/tmp/psu_repro_ghc/mpc4j/mpc4j-s2pc-upso/target/mpc4j-s2pc-upso-1.1.5-jar-with-dependencies.jar")
JAVA = Path("/usr/lib/jvm/java-17-openjdk-amd64/bin/java")
REPO = Path("/tmp/psu_repro_ghc/mpc4j")
DATA_DIR = Path("/tmp/shade_repro_ghc/experiments/data")
ELEMENT_BYTES = 16
NATIVE_FHE_DIR = Path("/tmp/psu_repro_ghc/mpc4j/mpc4j-native-fhe/cmake-build-release")
NATIVE_TOOL_DIR = Path("/tmp/psu_repro_ghc/mpc4j/mpc4j-native-tool/cmake-build-release")
SEAL_LIB_DIR = Path("/tmp/psu_repro_ghc/local/lib")


def hex_item(namespace: str, value: str) -> str:
    return hashlib.sha256(f"{namespace}:{value}".encode()).hexdigest()[: ELEMENT_BYTES * 2]


def load_dataset_ids(dataset: str) -> list[str]:
    path = DATA_DIR / dataset / "corpus_all.jsonl"
    ids: list[str] = []
    if path.exists():
        with path.open(encoding="utf-8") as f:
            for line in f:
                obj = json.loads(line)
                ids.append(str(obj.get("canonical_id") or obj.get("source_doc_id")))
    return ids


def write_input(path: Path, namespace: str, ids: list[str], size: int, offset: int = 0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    values = []
    for i in range(size):
        if offset + i < len(ids):
            raw = ids[offset + i]
        else:
            raw = f"fill-{namespace}-{i}"
        values.append(hex_item(namespace, f"{i}:{raw}"))
    assert len(values) == len(set(values)), f"collision in {path}"
    path.write_text("\n".join(values) + "\n", encoding="utf-8")


def prepare_inputs(dataset: str, s_exps: list[int], l_exps: list[int]) -> None:
    ids = load_dataset_ids(dataset)
    temp = REPO / "temp"
    temp.mkdir(exist_ok=True)
    for s_exp in sorted(set(s_exps)):
        size = 1 << s_exp
        write_input(temp / f"BYTES_SERVER_128_{size}.input", f"{dataset}:server:{s_exp}", ids, size, 0)
    for l_exp in sorted(set(l_exps)):
        size = 1 << l_exp
        write_input(temp / f"BYTES_CLIENT_128_{size}.input", f"{dataset}:client:{l_exp}", ids, size, 1 << 20)


def write_conf(path: Path, protocol: str, s_exps: list[int], l_exps: list[int], port_base: int, out_dir: Path) -> None:
    text = f"""server_name = server
server_ip = 127.0.0.1
server_port = {port_base}

client_name = client
client_ip = 127.0.0.1
client_port = {port_base + 1}

append_string = {protocol.lower()}
save_path = {out_dir}

pto_type = UPSU
element_byte_length = {ELEMENT_BYTES}
server_log_set_size = {','.join(map(str, s_exps))}
client_log_set_size = {','.join(map(str, l_exps))}
upsu_pto_name = {protocol}
"""
    path.write_text(text, encoding="utf-8")


def run_pair(conf: Path, out_dir: Path, timeout: int) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for old_output in (REPO / "temp").glob("UPSU_*.output"):
        old_output.unlink()
    env = os.environ.copy()
    env["JAVA_HOME"] = "/usr/lib/jvm/java-17-openjdk-amd64"
    env["PATH"] = f"{env['JAVA_HOME']}/bin:{env['PATH']}"
    native_path = f"{NATIVE_FHE_DIR}:{NATIVE_TOOL_DIR}:{SEAL_LIB_DIR}"
    env["LD_LIBRARY_PATH"] = f"{native_path}:{env.get('LD_LIBRARY_PATH', '')}"
    common = [
        str(JAVA),
        "--enable-preview",
        "--add-modules",
        "jdk.incubator.vector",
        f"-Djava.library.path={native_path}",
        "-jar",
        str(JAR),
        str(conf),
    ]
    server_log = out_dir / "server.log"
    client_log = out_dir / "client.log"
    with server_log.open("w", encoding="utf-8") as sf, client_log.open("w", encoding="utf-8") as cf:
        server = subprocess.Popen(common + ["server"], cwd=REPO, env=env, stdout=sf, stderr=subprocess.STDOUT, text=True)
        time.sleep(2)
        client = subprocess.Popen(common + ["client"], cwd=REPO, env=env, stdout=cf, stderr=subprocess.STDOUT, text=True)
        try:
            client.wait(timeout=timeout)
            server.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            client.kill()
            server.kill()
            raise
    if server.returncode != 0 or client.returncode != 0:
        raise RuntimeError(f"server rc={server.returncode}, client rc={client.returncode}; see {server_log} {client_log}")


def read_output(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def collect_outputs(out_dir: Path, protocol: str, dataset: str) -> list[dict[str, object]]:
    party_rows = []
    output_paths = sorted((REPO / "temp").glob(f"UPSU_*_{protocol.lower()}_128_*_*.output"))
    for path in output_paths:
        shutil.copy2(path, out_dir / path.name)
        party_rows.extend(read_output(path))
    grouped: dict[tuple[int, int], list[dict[str, str]]] = {}
    for row in party_rows:
        party_id = int(row["Party ID"])
        first_size = int(row["Server Set Size"])
        second_size = int(row["Client Set Size"])
        if party_id == 1:
            s = second_size
            l = first_size
        else:
            s = first_size
            l = second_size
        grouped.setdefault((s, l), []).append(row)
    rows = []
    for (s, l), group in sorted(grouped.items()):
        init_ms = max(int(r["Init Time(ms)"]) for r in group)
        pto_ms = max(int(r["Pto  Time(ms)"]) for r in group)
        send_b = sum(int(r["Init Send Bytes(B)"]) + int(r["Pto  Send Bytes(B)"]) for r in group)
        payload_b = sum(int(r["Init Payload Bytes(B)"]) + int(r["Pto  Payload Bytes(B)"]) for r in group)
        rows.append({
            "dataset": dataset,
            "protocol": protocol,
            "small_exp": s.bit_length() - 1,
            "large_exp": l.bit_length() - 1,
            "small_size": s,
            "large_size": l,
            "init_time_s": init_ms / 1000,
            "online_time_s": pto_ms / 1000,
            "total_time_s": (init_ms + pto_ms) / 1000,
            "total_send_mb": send_b / (1024 * 1024),
            "total_payload_mb": payload_b / (1024 * 1024),
            "party_rows": len(group),
        })
    return rows


def write_tables(rows: list[dict[str, object]], out_dir: Path) -> None:
    csv_path = out_dir / "psu_results.csv"
    if not rows:
        raise RuntimeError(f"no MPC4J .output rows found for {out_dir}")
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    tex_path = out_dir / "psu_results_table.tex"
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
                f"{float(row['init_time_s']):.4f} & {float(row['online_time_s']):.4f} & "
                f"{float(row['total_time_s']):.4f} & {float(row['total_send_mb']):.4f} \\\\\n"
            )
        f.write(r"""\hline
\end{tabular}%
}
\end{table*}
""")
    print(csv_path)
    print(tex_path)


def parse_exp_list(value: str) -> list[int]:
    return [int(x) for x in value.split(",") if x.strip()]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default="msmarco")
    parser.add_argument("--protocol", default="ZLP24_PKE_VECTORIZED_PIR")
    parser.add_argument("--s-exps", default="10")
    parser.add_argument("--l-exps", default="11,12")
    parser.add_argument("--out-dir", default="/tmp/psu_repro_ghc/results/sanity")
    parser.add_argument("--port-base", type=int, default=19002)
    parser.add_argument("--timeout", type=int, default=3600)
    args = parser.parse_args()

    s_exps = parse_exp_list(args.s_exps)
    l_exps = parse_exp_list(args.l_exps)
    if len(s_exps) == 1 and len(l_exps) > 1:
        s_exps = s_exps * len(l_exps)
    if len(s_exps) != len(l_exps):
        raise ValueError("s-exps and l-exps must have the same length, or s-exps may contain one value")

    out_dir = Path(args.out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    prepare_inputs(args.dataset, s_exps, l_exps)
    conf = out_dir / "upsu.conf"
    write_conf(conf, args.protocol, s_exps, l_exps, args.port_base, out_dir)
    run_pair(conf, out_dir, args.timeout)
    rows = collect_outputs(out_dir, args.protocol, args.dataset)
    write_tables(rows, out_dir)


if __name__ == "__main__":
    main()
