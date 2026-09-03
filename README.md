# SHADE / PSU Reproduction Artifact

This repository contains the code and experiment harness used to reproduce the
SHADE full-real measurements and the MPC4J/APSU PSU baselines used in our
comparison tables.

The artifact intentionally does not include raw datasets, paper PDFs, compiled
binaries, full third-party dependency checkouts, or plotting-only scripts.

## Contents

- `shade/`: SHADE C++ implementation used for the full-real measurements.
- `scripts/`: dataset preparation, SHADE runner, and MPC4J UPSU runner.
- `apsu/`: APSU DDH runner and patch notes needed for the CCS 2023 APSU
  reproduction.
- `results/`: selected CSV/LaTeX outputs used in the paper tables.
- `docs/`: setup notes and experiment remarks.

## Reproduced Results

The main reproduced outputs are:

- `results/shade/shade_full_results_l20.csv`
- `results/mpc4j_psu/psu_s10_l18_results.csv`
- `results/mpc4j_psu/psu_s10_s13_l18_results.csv`
- `results/apsu/apsu_fiqa_s_msmarco_l_s10_l18_results.csv`
- `results/comparison/psu_vs_shade_full_real_s10_s13_l18.csv`
- `results/comparison/shade_apsu_usenix31_comm_corrected_s10_l18_comparison.csv`

## Important Remark

Only measured/reproduced results are marked as such. The USENIX Security 2022
shuffle-based PSU runtime baseline in our comparison is an estimated trend
baseline, while its communication values are taken from the reported table in
the APSU paper. The CSV filename containing `corrected` reflects this corrected
communication source.

## Quick Start

The scripts assume the server layout used in our reproduction:

```text
/tmp/shade_repro_ghc
/tmp/psu_repro_ghc
/tmp/apsu_repro_codex
```

See `docs/SETUP.md` for dependency installation and build details.

