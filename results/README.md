# Reading the archived results

Run `python3 -B scripts/reproduce.py` from the project root to verify the four published CSVs. Use `--out build/new-tables` to write a new copy. All communication values labeled MB in the revised tables use 1,000,000 bytes. Times use seconds. Exponents denote base-two logarithms of input sizes.

| File | Contents |
|---|---|
| [fig7/trials.json](fig7/trials.json) | Per-trial counters and input digests extracted from archived logs via [collect_fig7.py](../scripts/collect_fig7.py). No raw inputs or output text. |
| [fig7/summary.csv](fig7/summary.csv) | 32 protocol and repository-size combinations with per-phase medians, total time and bytes. Fig. 7 plots online time, setup time and communication in that order. |
| [fig7/table_II.csv](fig7/table_II.csv) | Per-run sums followed by medians, and total communication, rounded for Table II. |
| [shade/table_I.csv](shade/table_I.csv) | Fixed-block local costs and decimal MB for 30 configurations. Recomputed directly from [per-configuration counters](shade/shade_full_results_l20.csv). |
| [shade/fig5_6_estimates.csv](shade/fig5_6_estimates.csv) | 60 bandwidth-modeled phase and end-to-end times for Figs. 5 and 6. |
| [validation_1KiB](validation_1KiB/README.txt) | Six SHADE retrieval trials and two instrumented checks using a 1,024-byte body and a 68-byte header. |

## Fig. 7 trial fields

* `workload` contains counts and ordered input hashes. `input_preparation_s` is excluded from protocol times. `verified_outputs` contains recovered record counts following identifier and full-text checks.
* `shade` contains [initialization seconds, online seconds, initialization bytes, online bytes].
* `apsu.receiver` contains [initialization seconds, online seconds, receiver counter in bytes]. Add `sender_bytes` once. It includes both directions of ZMQ. The signed query timestamps are relative to the receiver's listening log event. A negative offset records concurrent sender work before readiness.
* `usenix22` and `ccs24` contain [initialization seconds, online seconds, initialization bytes, online bytes] per party. Take the larger duration across parties for each phase and sum both parties' bytes.

Offline verification checks the saved counters and output counts. Rechecking record contents requires the original corpora and [a fresh run](../docs/SETUP.md). The controlled-overlap case is excluded from performance medians.

## Historical files

The `apsu/`, `comparison/` and `mpc4j_psu/` directories and the older `shade_full_real_l20_table.*` files are kept for traceability. They use earlier definitions and are excluded from the current comparison. The historical `*_mb` columns in `shade_full_results_l20.csv` use 2^20 bytes per unit. The revised script reads the integer byte counts. See [measurement definitions](../docs/REMARKS.md).
