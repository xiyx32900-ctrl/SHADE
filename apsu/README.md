# APSU Reproduction Notes

This directory contains the APSU experiment runners used for the CCS 2023 APSU
baseline.

The APSU source itself is not vendored here. Clone the upstream repository at
commit `b2f090fa48ce6121ad174a0291e538a3f0c493db`, then apply the compatibility
changes described in `patches/README.md`.

Main runner:

```bash
python3 run_apsu_fiqa_s_msmarco_l_s10_l18.py
```

This runner measures `|S|=2^10` from FiQA and `|L|=2^11..2^18` from MS MARCO.

