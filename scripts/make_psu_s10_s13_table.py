from pathlib import Path

import pandas as pd


ROOT = Path("/Users/xiyuxin/Documents/TKDE")
OUT = ROOT / "psu_results" / "s10_s13_l18"
S10 = ROOT / "psu_results" / "s10_l18" / "psu_s10_l18_results.csv"
S13 = ROOT / "psu_results" / "s13_l18" / "psu_results.csv"


def load_s10() -> pd.DataFrame:
    df = pd.read_csv(S10)
    return pd.DataFrame({
        "S_exp": df["S_exp"],
        "L_exp": df["L_exp"],
        "PSU Init (s)": df["PSU Init (s)"],
        "PSU Online (s)": df["PSU Online (s)"],
        "PSU Total (s)": df["PSU Total (s)"],
        "PSU Total Comm. (MB)": df["PSU Total Comm. (MB)"],
    })


def load_s13() -> pd.DataFrame:
    df = pd.read_csv(S13)
    return pd.DataFrame({
        "S_exp": df["small_exp"],
        "L_exp": df["large_exp"],
        "PSU Init (s)": df["init_time_s"],
        "PSU Online (s)": df["online_time_s"],
        "PSU Total (s)": df["total_time_s"],
        "PSU Total Comm. (MB)": df["total_send_mb"],
    })


def fmt(x: float) -> str:
    return f"{x:.4f}"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    df = pd.concat([load_s10(), load_s13()], ignore_index=True)
    df = df.sort_values(["S_exp", "L_exp"]).reset_index(drop=True)
    df.to_csv(OUT / "psu_s10_s13_l18_results.csv", index=False)

    lines = [
        r"\begin{table*}[t]",
        r"\centering",
        r"\caption{Runtime and communication of PSU for $|\mathcal{S}|=2^{10}$ and $2^{13}$.}",
        r"\label{tab:psu-s10-s13-results}",
        r"\resizebox{\textwidth}{!}{%",
        r"\begin{tabular}{c|c|cccc}",
        r"\hline",
        r"$|\mathcal{S}|$ & $|\mathcal{L}|$ & Init (s) & Online (s) & Total (s) & Total Comm. (MB) \\",
        r"\hline",
    ]
    for _, r in df.iterrows():
        lines.append(
            rf"$2^{{{int(r['S_exp'])}}}$ & $2^{{{int(r['L_exp'])}}}$ & "
            rf"{fmt(r['PSU Init (s)'])} & {fmt(r['PSU Online (s)'])} & "
            rf"{fmt(r['PSU Total (s)'])} & {fmt(r['PSU Total Comm. (MB)'])} \\"
        )
    lines += [
        r"\hline",
        r"\end{tabular}%",
        r"}",
        r"\end{table*}",
    ]
    (OUT / "psu_s10_s13_l18_results_table.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(OUT / "psu_s10_s13_l18_results.csv")
    print(OUT / "psu_s10_s13_l18_results_table.tex")


if __name__ == "__main__":
    main()
