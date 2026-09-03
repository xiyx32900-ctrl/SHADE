#!/usr/bin/env python3
import csv
import importlib.util
from pathlib import Path


ROOT = Path("/tmp/apsu_repro_codex")
OUT = ROOT / "apsu_results" / "real_datasets_s10"
RUNNER = ROOT / "run_apsu_real_datasets_s10.py"


def main():
    spec = importlib.util.spec_from_file_location("runner", str(RUNNER))
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)

    source = OUT / "apsu_real_datasets_s10_results.csv"
    rows = []
    for row in csv.DictReader(source.open("r", encoding="utf-8")):
        dataset = row["dataset"]
        l_exp = int(row["L_exp"])
        case_out = OUT / dataset
        send_text = (case_out / f"sender_L2_{l_exp}.stdout").read_text(encoding="utf-8", errors="replace")
        recv_text = (case_out / f"receiver_L2_{l_exp}.stdout").read_text(encoding="utf-8", errors="replace")
        send_log = case_out / f"sender_L2_{l_exp}.log"
        recv_log = case_out / f"receiver_L2_{l_exp}.log"
        if send_log.exists():
            send_text += "\n" + send_log.read_text(encoding="utf-8", errors="replace")
        if recv_log.exists():
            recv_text += "\n" + recv_log.read_text(encoding="utf-8", errors="replace")

        comm = runner.parse_comm(send_text)
        sender_timing = runner.parse_timing(send_text)
        receiver_timing = runner.parse_timing(recv_text)
        peqt_ot_mb = runner.parse_peqt_comm(send_text) + runner.parse_peqt_comm(recv_text)
        zmq_total_mb = None if comm["total"] is None else comm["total"] / 1_000_000
        total_mb = None if zmq_total_mb is None else zmq_total_mb + peqt_ot_mb

        row.update({
            "zmq_total_MB": zmq_total_mb,
            "peqt_ot_printed_MB": peqt_ot_mb,
            "total_printed_MB": total_mb,
            "sender_create_query_s": sender_timing.get("Sender::create_query"),
            "sender_encrypt_data_s": sender_timing.get("Sender::create_query::encrypt_data"),
            "sender_prepare_data_s": sender_timing.get("Sender::create_query::prepare_data"),
            "sender_process_result_worker_avg_s": max(
                [v for k, v in sender_timing.items() if k.startswith("Sender::process_result_worker")] or [0]
            ),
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
        })
        rows.append(row)

    parsed = OUT / "apsu_real_datasets_s10_results_parsed.csv"
    with parsed.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print(parsed)
    for row in rows:
        print(
            row["dataset"],
            f"L=2^{row['L_exp']}",
            "wall_s=" + str(row["wall_s"]),
            "total_MB=" + str(row["total_printed_MB"]),
            "receiver_preprocess_s=" + str(row["receiver_preprocess_s"]),
            "receiver_run_query_s=" + str(row["receiver_run_query_s"]),
            "sender_create_query_s=" + str(row["sender_create_query_s"]),
        )


if __name__ == "__main__":
    main()
