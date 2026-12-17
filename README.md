# SHADE experiments

This repository contains the implementations, measurement scripts and trial counters for the revised SHADE evaluation. Start with [the measurement definitions](docs/REMARKS.md) or [build and run the benchmarks](docs/SETUP.md).

## Check the published results

From the repository root, run the following commands with Python 3.10 or newer. These checks use only the standard library and require no corpora, native libraries or network access.

```sh
python3 -B scripts/reproduce.py
python3 -B results/validation_1KiB/verify_evidence.py
```

| Experiment | Inputs and scope | Files |
|---|---|---|
| Fig. 7 and Table II | Four implementations on the same FiQA and MS MARCO inputs, including retrieval of complete novel records over TCP loopback | [Trial counters](results/fig7/trials.json) · [Fig. 7 medians](results/fig7/summary.csv) · [Table II](results/fig7/table_II.csv) |
| Table I | Local SHADE processing on synthetic identifiers with 128-bit OT blocks | [Time and byte breakdown](results/shade/table_I.csv) |
| Figs. 5 and 6 | Fixed-block timings plus a bandwidth model | [Estimated latencies](results/shade/fig5_6_estimates.csv) |
| Payload validation | Separate SHADE check with 1,024-byte bodies, at maximal overlap and with disjoint inputs | [Instructions and checks](results/validation_1KiB/README.txt) · [Counters](results/validation_1KiB/primary/results.json) |

To verify source and data integrity on Linux, run `sha256sum -c SHA256SUMS` from the repository root.

To regenerate the nine vector panels with ReportLab installed, run `python3 scripts/plot_figures.py build/figures`. The portable renderer uses standard PDF fonts. [Results and units](results/README.md) describes the files and the scope of each verification.

## Fig. 7 and Table II

Each protocol has three verified runs at each of eight repository sizes, plus three separate runs with 256 duplicates. Both parties share four physical cores per run. All four implementations use their own measured initialization. The Shuffle PSU results come from the MPC4J JSZ22_SFS implementation. The APSU receiver timer includes its own database construction. No SHADE setup time is added to APSU.

At 262,144 repository records and 1,024 contributor records, the medians are

| Implementation | Initialization (s) | Online (s) | End-to-end (s) | Total communication (MB) |
|---|---:|---:|---:|---:|
| Shuffle PSU (USENIX Security 2022) | 0.60 | 3.23 | 3.83 | 28.95 |
| APSU (CCS 2023) | 2.25 | 4.01 | 6.26 | 19.05 |
| Unbalanced PSU (CCS 2024) | 177.46 | 5.82 | 183.28 | 32.54 |
| SHADE | 6.59 | 1.16 | 7.74 | 21.01 |

End-to-end time is the median of the three within-run sums. Separately rounded phase medians need not add to it. One MB is 1,000,000 bytes. The comparison controls workload and CPU budget. The prototypes differ in concrete cryptographic security and transport framing.

## Earlier benchmark

The [previous snapshot](https://github.com/xiyx32900-ctrl/SHADE/tree/5148fb84d891f83d9d0071200132381ee310c881) documents the earlier Shuffle estimates and adjusted APSU figures. Those historical files remain available for provenance. The revised Fig. 7 and Table II use only the new [full-record trials](results/fig7/). See [what changed](docs/REMARKS.md#changes-from-the-earlier-comparison).

The repository excludes raw corpora, per-record outputs, third-party builds and binaries. Consult the [license notice](LICENSE) and upstream dataset and software terms before reuse.
