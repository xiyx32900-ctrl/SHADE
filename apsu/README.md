# APSU DDH benchmark

The revised Fig. 7 and Table II use the [authors' C++ release](https://github.com/real-world-cryptography/APSU/tree/b2f090fa48ce6121ad174a0291e538a3f0c493db), project version 0.7.0. The benchmark adapts the DDH variant for shared inputs, full-record retrieval and measurement. The upstream homomorphic evaluation and DDH equality test are retained.

Use the [build instructions](../docs/SETUP.md#shade-and-apsu), [patches](patches/README.md) and [paired runner](../scripts/run_rag_comparison.py). The server used [256K-1024.json](256K-1024.json) unchanged at all sizes, with 1,638 bins, three hashes, 46 items per bin, polynomial modulus degree 4,096, plaintext modulus 65,537 and coefficient modulus bit lengths 48, 32 and 24.

The receiver starts timing after its initial socket connection, before input loading. Initialization includes ReceiverDB construction, cache generation and dispatcher construction. The online timer runs until dispatcher return, including retrieval. The sender can prepare its query concurrently. [Timing and byte definitions](../docs/REMARKS.md#timing-boundaries) explain the accounting.

The standalone APSU Python runners in this directory belong to the [earlier identifier-only experiments](https://github.com/xiyx32900-ctrl/SHADE/tree/5148fb84d891f83d9d0071200132381ee310c881/apsu). The current comparison uses the measured receiver phases and both parties' counters.
