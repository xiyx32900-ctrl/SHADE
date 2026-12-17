# SHADE benchmark

[Build the C++20 RAG executable](../docs/SETUP.md#shade-and-apsu) with `-DSHADE_RAG_ONLY=ON`. The entry point in [main.cpp](main.cpp) dispatches `-shade_rag` to [RagBenchmark.h](RagBenchmark.h). The shared [record header](../apsu/rag_records.h) is required.

The contributor and aggregator run in one process over TCP loopback. Each repository identifier has its own randomized encryption of the sentinel in a weight-three PaXoS dictionary over GF(2^128) with statistical parameter 40. The benchmark uses 16-byte keys, `ceil(1.27 × |S|)` positions, fresh sentinel encryptions for empty slots, seed OT and padded masked record frames. The encryption prototype uses the modulus 2^127 − 1. See [measurement scope](../docs/REMARKS.md) for interpretation.

Use [run_rag_comparison.py](../scripts/run_rag_comparison.py) to run SHADE and APSU on a common input and verify complete outputs. The [fixed-block archive](../results/shade/table_I.csv) was produced by an [earlier source snapshot](https://github.com/xiyx32900-ctrl/SHADE/tree/5148fb84d891f83d9d0071200132381ee310c881/shade). Its matching phase excludes OT.
