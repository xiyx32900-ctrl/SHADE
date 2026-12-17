# Experiment scripts

Run commands from the repository root. Follow [Setup](../docs/SETUP.md) for pinned sources, build options and corpus digests. See [measurement definitions](../docs/REMARKS.md) before comparing the two benchmarks.

* `python3 -B scripts/reproduce.py` verifies the archived Table I, Figs. 5–6 estimates, Fig. 7 and Table II. `python3 scripts/plot_figures.py build/figures` renders all nine panels with ReportLab.
* `bash scripts/run_fig7.sh runs/new-run` launches the four-protocol comparison on Linux. It calls `rag_dedup_workload.py`, `run_rag_comparison.py` and `run_fig7_mpc4j.py` on identical data, then `collect_fig7.py` and `reproduce.py` for the results. The Java launcher requires `Fig7Mpc4jRag.java` and the JSZ22 bin capacity patch.
* `prepare_datasets.py` supplies shared text normalization and SHA-256 identifiers. Its standalone CLI and other older scripts remain available for [historical experiments](https://github.com/xiyx32900-ctrl/SHADE/tree/5148fb84d891f83d9d0071200132381ee310c881/scripts).

Only the full-record launchers are used to measure the revised Fig. 7 and Table II.
