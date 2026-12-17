"""Check the archived tables or rebuild them in a new directory. Standard library only."""
import argparse
import csv
from decimal import Decimal as D, ROUND_HALF_UP
import io
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
SCHEMES = ("usenix22", "apsu", "ccs24", "shade")
ARCHIVE = RESULTS / "fig7/trials.json"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def counters(name, row):
    if name == "apsu":
        init, online, rx = row["receiver"]
        return init, online, rx + row["sender_bytes"]
    if name == "shade":
        init, online, tx_init, tx_on = row["shade"]
        return init, online, tx_init + tx_on
    a, b = row["party_0"], row["party_1"]
    return max(a[0], b[0]), max(a[1], b[1]), a[2] + a[3] + b[2] + b[3]


def summary(case, name):
    runs = case[name]
    require(len(runs) == 3, f"Expected three runs for {name}")
    values = []
    for row in runs:
        init, online, traffic = counters(name, row)
        require(min(init, online, traffic) > 0, f"Invalid counters for {name}")
        values.append((init, online, init + online, traffic))
    return tuple(map(median, zip(*values)))


def full_records(source):
    data = json.loads(source.read_text(), parse_float=D)
    reference = json.loads(ARCHIVE.read_text())
    labels = [f"L{e}" for e in range(11, 19)] + ["L18_overlap"]
    require(set(data) == set(labels), "Need eight scales and the overlap check")
    rows = [["large_exp","protocol","setup_median_s","online_median_s",
             "end_to_end_median_s","communication_median_bytes","communication_MB"]]
    table = [["large_exp"] + [f"{name}_{unit}" for unit in ("total_s","MB") for name in SCHEMES]]
    for label in labels:
        case = data[label]
        w = case["workload"]
        exp = int(label[1:3])
        overlap = 256 if label.endswith("_overlap") else 0
        require((w["repository_size"], w["contributor_size"], w["overlap_size"],
                 w["controlled_overlap"], w["novel_size"]) ==
                (2**exp, 1024, overlap, overlap, 1024-overlap), f"Incorrect sizes for {label}")
        for k in ("repository_sha256", "contributor_sha256"):
            require(w[k] == reference[label]["workload"][k], f"Input mismatch for {label} {k}")
        times, sizes = [], []
        for name in SCHEMES:
            require(case["verified_outputs"][name] == [1024-overlap]*3, f"Bad output size for {name}")
            init, online, total, traffic = summary(case, name)
            if overlap:
                continue
            mb = D(traffic) / 1_000_000
            rows.append([exp, name, init, online, total, traffic, f"{mb:.6f}"])
            times.append(f"{total:.2f}")
            sizes.append(f"{mb:.2f}")
        if not overlap:
            table.append([exp] + times + sizes)
    return {"fig7/summary.csv":rows, "fig7/table_II.csv":table}


def fixed_blocks():
    with (RESULTS / "shade/shade_full_results_l20.csv").open(encoding="utf-8-sig",newline="") as f:
        raw = list(csv.DictReader(f))
    source = {(int(x["small_exp"]),int(x["large_exp"])):x for x in raw}
    require(len(raw) == len(source) == 30, "30 distinct fixed-block points required")
    table = [["small_exp","large_exp","setup_s","matching_s","OT_s","total_s",
              "OKVS_MB","ciphertexts_MB","OT_MB","total_MB"]]
    estimates = [["figure","small_exp","large_exp","bits_per_second","estimated_setup_s",
                  "estimated_matching_s","estimated_end_to_end_s"]]
    for s in (10,13,15):
        for n in range(11,21):
            x = source[s,n]
            setup, ot, total = (D(x[k]) for k in ("offline_cpu_s","ot_s","total_cpu_s"))
            matching = sum(D(x[k]) for k in ("cuckoo_perm_s","decode_s","rerand_s","decrypt_match_s"))
            require(abs(matching-D(x["online_cpu_s"])) < D("1e-10"), "Matching time mismatch")
            # The executable prints phase timers and their sum independently at limited precision.
            require(abs(setup+matching+ot-total) < D("0.0001"), "Local total mismatch")
            counts = [int(x[k]) for k in ("setup_bytes","online_cipher_bytes","ot_bytes","total_comm_bytes")]
            require(sum(counts[:3]) == counts[3] and counts[1] == 32*int(x["rho"]), "Byte count mismatch")
            values = [setup,matching,ot,total] + [D(y)/1_000_000 for y in counts]
            table.append([s,n]+[str(y.quantize(D("0.0001"),rounding=ROUND_HALF_UP)) for y in values])
            networks = [(6,10**10)]
            if s == 10:
                networks += [(5,rate) for rate in (10**7,10**8,10**10)]
            for fig, rate in networks:
                a,b,c = [time + D(8*count)/rate for time,count in zip((setup,matching,ot),counts)]
                estimates.append([fig,s,n,rate,a,b,a+b+c])
    return {"shade/table_I.csv":table,"shade/fig5_6_estimates.csv":estimates}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=Path, default=ARCHIVE, help="Fig. 7 counters from collect_fig7.py")
    parser.add_argument("--out",type=Path,help="New directory for generated CSVs. Otherwise verify checked-in files.")
    args = parser.parse_args()
    if args.trials != ARCHIVE and not args.out:
        parser.error("Use --out for fresh trial counters")
    tables = full_records(args.trials)
    if args.trials == ARCHIVE:
        tables.update(fixed_blocks())
    if args.out:
        args.out.mkdir(parents=True,exist_ok=False)
    for name, rows in tables.items():
        buf = io.StringIO()
        csv.writer(buf,lineterminator="\n").writerows(rows)
        if args.out:
            path = args.out / name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(buf.getvalue(),encoding="utf-8")
        else:
            require(buf.getvalue() == (RESULTS/name).read_text(encoding="utf-8"), f"Mismatch in {name}")
        print("Wrote" if args.out else "Verified", name, f"({len(rows)-1} rows)")
    print("96 timed runs and 12 overlap checks. The overlap case is excluded from medians.")
    print("At 2^18, medians in seconds and decimal MB")
    for row in tables["fig7/summary.csv"][-4:]:
        print(f"{row[1]:<10} init {row[2]:7.2f}  online {row[3]:5.2f}  total {row[4]:7.2f}  {D(row[6]):5.2f} MB")


if __name__ == "__main__":
    main()
