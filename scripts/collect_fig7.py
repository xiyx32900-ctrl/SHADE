"""Extract numeric counters from verified runs. Never copy log text or payloads."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def counter(path, prefix, types):
    lines = [line.split()[len(prefix.split()):] for line in path.read_text().splitlines()
             if line.startswith(prefix + " ")]
    if len(lines) != 1 or len(lines[0]) != len(types):
        raise ValueError(f"Ambiguous or missing {prefix} in {path}")
    return [convert(s) for convert, s in zip(types, lines[0])]


def timestamp(path, message):
    values = re.findall(r"^INFO\s+(\d\d:\d\d:\d\d:\d+\.\d+): " + message,
                        path.read_text(), re.M)
    if len(values) != 1:
        raise ValueError(f"Missing or duplicate {message} in {path}")
    return datetime.strptime(values[0].replace(".", ""), "%H:%M:%S:%f")


def duration(t, origin):
    diff = (t - origin).total_seconds()
    return round((diff + 43200) % 86400 - 43200, 6)


def check(row, init, online, count):
    if (row["setup_s"], row["online_s"], row["bytes"]) != (init, online, count):
        raise ValueError("Saved metrics disagree with the trial log")


def collect(base):
    audit = base / "verification.json"
    counts = read(audit) if audit.exists() else None
    report = {}
    for label in [f"L{i}" for i in range(11, 19)] + ["L18_overlap"]:
        paired = base / "paired" / label
        pair = read(paired / "verified_metrics.json")
        manifest = pair["workload"]
        case = {"workload": manifest, "verified_outputs": {}, "shade": [], "apsu": []}
        if len(pair["trials"]) != 3:
            raise ValueError(f"Incomplete C++ measurements for {label}")
        for i, row in enumerate(pair["trials"], 1):
            folder = paired / f"trial_{i}"
            log = folder / "shade.log"
            if counter(log, "RAG_SHADE_WORKERS", [int]) != [4]:
                raise ValueError("Unexpected worker count")
            s = counter(log, "RAG_SHADE", [float, float, int, int])
            check(row["shade"], s[0], s[1], s[2] + s[3])
            case["shade"].append({"shade": s})
            rx, tx = folder / "apsu_receiver.log", folder / "apsu_sender.log"
            a = counter(rx, "RAG_APSU_RECEIVER", [float, float, int])
            b, = counter(tx, "RAG_APSU_SENDER", [int])
            check(row["apsu"], a[0], a[1], a[2] + b)
            origin = timestamp(rx, "ZMQReceiverDispatcher listening")
            case["apsu"].append({
                "receiver": a, "sender_bytes": b,
                "query_start_relative_to_listen_s": duration(timestamp(tx, "Creating encrypted query"), origin),
                "query_finish_relative_to_listen_s": duration(timestamp(tx, "Finished creating encrypted query"), origin)
            })
        for name in ("usenix22", "ccs24"):
            ext = base / "external" / label / name
            runs = read(ext / "verified_metrics.json")
            if runs["workload"] != manifest or not runs["native_backend"] or len(runs["trials"]) != 3:
                raise ValueError(f"Mismatched workload, native backend or trial count for {label}/{name}")
            case[name] = []
            for i, row in enumerate(runs["trials"], 1):
                parties = [counter(ext / f"trial_{i}/party_{p}.log", f"FIG7_MPC4J {p}",
                                   [float, float, int, int]) for p in (0, 1)]
                check(row, max(v[0] for v in parties), max(v[1] for v in parties),
                      sum(v[2] + v[3] for v in parties))
                case[name].append(dict(zip(("party_0", "party_1"), parties)))
        # Both runners write a trial only after full output verification.
        for name in ("shade", "apsu", "usenix22", "ccs24"):
            expected = [manifest["novel_size"]] * len(case[name])
            if counts is not None and counts[label][name] != expected:
                raise ValueError(f"Output count mismatch for {label}/{name}")
            case["verified_outputs"][name] = expected
        report[label] = case
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    print(json.dumps(collect(args.run_dir), indent=2))
