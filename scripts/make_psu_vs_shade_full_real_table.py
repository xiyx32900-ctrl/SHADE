from pathlib import Path

import pandas as pd


ROOT = Path("/Users/xiyuxin/Documents/TKDE")
PSU = ROOT / "psu_results" / "s10_s13_l18" / "psu_s10_s13_l18_results.csv"
SHADE = ROOT / "shade_full_real_results" / "l20" / "shade_full_results_l20.csv"
OUT = ROOT / "psu_results" / "psu_vs_shade_full_real_s10_s13_l18"


def fmt(x: float) -> str:
    return f"{x:.4f}"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    psu = pd.read_csv(PSU).rename(columns={"S_exp": "small_exp", "L_exp": "large_exp"})
    shade = pd.read_csv(SHADE)
    shade = shade[shade["small_exp"].isin([10, 13]) & shade["large_exp"].between(11, 18)].copy()
    shade["shade_online_s"] = (
        shade["cuckoo_perm_s"]
        + shade["decode_s"]
        + shade["rerand_s"]
        + shade["decrypt_match_s"]
    )
    shade = shade.rename(columns={
        "offline_cpu_s": "SHADE Offline (s)",
        "ot_s": "SHADE OT (s)",
        "total_cpu_s": "SHADE Total (s)",
        "total_comm_mb": "SHADE Total Comm. (MB)",
    })
    shade = shade[[
        "small_exp", "large_exp", "SHADE Offline (s)", "shade_online_s",
        "SHADE OT (s)", "SHADE Total (s)", "SHADE Total Comm. (MB)",
    ]].rename(columns={"shade_online_s": "SHADE Online (s)"})

    merged = psu.merge(shade, on=["small_exp", "large_exp"], how="inner")
    merged["Time Speedup"] = merged["PSU Total (s)"] / merged["SHADE Total (s)"]
    merged["Comm Reduction"] = merged["PSU Total Comm. (MB)"] / merged["SHADE Total Comm. (MB)"]
    merged = merged.sort_values(["small_exp", "large_exp"]).reset_index(drop=True)
    merged.to_csv(OUT / "psu_vs_shade_full_real_s10_s13_l18.csv", index=False)

    lines = [
        r"\begin{table*}[t]",
        r"\centering",
        r"\caption{Runtime and communication comparison between PSU and full \textsc{SHADE}.}",
        r"\label{tab:psu-shade-full-real-comparison}",
        r"\resizebox{\textwidth}{!}{%",
        r"\begin{tabular}{c|c|ccc|ccccc|cc}",
        r"\hline",
        r"$|\mathcal{S}|$ & $|\mathcal{L}|$ & \multicolumn{3}{c|}{PSU Runtime (s)} & \multicolumn{5}{c|}{\textsc{SHADE} Runtime (s)} & \multicolumn{2}{c}{Communication (MB)} \\",
        r"\cline{3-12}",
        r"& & Init & Online & Total & Offline & Online & OT & Total & Speedup & PSU & \textsc{SHADE} \\",
        r"\hline",
    ]
    for _, r in merged.iterrows():
        lines.append(
            rf"$2^{{{int(r['small_exp'])}}}$ & $2^{{{int(r['large_exp'])}}}$ & "
            rf"{fmt(r['PSU Init (s)'])} & {fmt(r['PSU Online (s)'])} & {fmt(r['PSU Total (s)'])} & "
            rf"{fmt(r['SHADE Offline (s)'])} & {fmt(r['SHADE Online (s)'])} & {fmt(r['SHADE OT (s)'])} & "
            rf"{fmt(r['SHADE Total (s)'])} & {fmt(r['Time Speedup'])}$\times$ & "
            rf"{fmt(r['PSU Total Comm. (MB)'])} & {fmt(r['SHADE Total Comm. (MB)'])} \\"
        )
    lines += [
        r"\hline",
        r"\end{tabular}%",
        r"}",
        r"\end{table*}",
    ]
    (OUT / "psu_vs_shade_full_real_s10_s13_l18_table.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")

    compact = merged[[
        "small_exp", "large_exp", "PSU Total (s)", "SHADE Total (s)",
        "Time Speedup", "PSU Total Comm. (MB)", "SHADE Total Comm. (MB)",
        "Comm Reduction",
    ]]
    compact.to_csv(OUT / "psu_vs_shade_full_real_s10_s13_l18_summary.csv", index=False)
    print(OUT / "psu_vs_shade_full_real_s10_s13_l18.csv")
    print(OUT / "psu_vs_shade_full_real_s10_s13_l18_table.tex")
    print(OUT / "psu_vs_shade_full_real_s10_s13_l18_summary.csv")


if __name__ == "__main__":
    main()
