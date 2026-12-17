# Measurement definitions

## Changes from the earlier comparison

The earlier [experiment notes](https://github.com/xiyx32900-ctrl/SHADE/blob/5148fb84d891f83d9d0071200132381ee310c881/docs/REMARKS.md) describe a different benchmark. Three changes matter when comparing the two releases.

* **Shuffle PSU.** The earlier runtime trend was estimated and communication came from a published table. The revised evaluation runs MPC4J v1.1.5 `JSZ22_SFS` on both parties at every size. Its [capacity patch](../scripts/mpc4j-v1.1.5-jsz22-sfs-bin-capacity.patch) counts all three public hash insertions per repository record when sizing padded bins on both sides. This is an adapted implementation of Jia et al.'s protocol. The [Java adapter](../scripts/Fig7Mpc4jRag.java) includes the cost of recovering full records.
* **APSU.** The earlier adjusted series added a SHADE preprocessing term to the APSU receiver time. The revised evaluation times the [APSU DDH implementation](../apsu/README.md) directly. Each run constructs its own ReceiverDB. Neither another protocol's setup time nor a literature-derived estimate enters the APSU result.
* **Metrics.** The revised panels show online latency, initialization latency and communication. Table II retains the end-to-end metric. All three latency measures come from the same loopback runs. Neither bandwidth extrapolation nor the previous comparison CSVs enter these results. Changes in implementation, retrieval work and measurement scope preclude interpreting a difference between releases as an isolated algorithmic speedup.

## Shared task and resources

Each implementation receives the same ordered lists of canonical tokens for a case. The [workload script](../scripts/rag_dedup_workload.py) skips empty texts and duplicate tokens, collapses whitespace, lowercases the string and hashes its UTF-8 bytes with SHA-256. The original text is retained for retrieval. The full record frame holds 64 ASCII hexadecimal token bytes, a four-byte length and UTF-8 bytes padded to the batch's longest text. This width is observable. The timed loopback experiments expose the input sizes and use public capacity `M = |S|`.

For each of eight cases, `|S| = 1,024` and `|L| = 2^11, ..., 2^18`. The natural sets are disjoint, keeping the output count fixed at 1,024. In a separate 2^18 case the workload inserts 256 matching records and expects 768 novel records. The launchers compare both identifiers and original text against the plaintext difference, checking cardinality, missing or duplicate outputs and record contents before saving a trial. The 12 controlled-overlap executions are excluded from the 96 performance runs.

The reference machine ran Ubuntu 24.04 on Intel Xeon Gold 5318Y CPUs. Each run used one affinity mask of four logical CPUs on distinct physical cores shared by both roles. SHADE parallelizes encryption, re-randomization, matching and frame masking. APSU configures four workers in each process within the shared mask. Each Java process sees four processors with common pool parallelism three. Both SHADE roles run in one process. APSU and MPC4J use separate party processes. All use TCP loopback. Failed Java connections before measurement were retried on the same CPU allocation.

## Timing boundaries

The common workload generation step and initial connection establishment are outside the phase timers. Loading prepared inputs is included. For each protocol the online interval begins at its own initialization boundary.

| Protocol | Initialization finishes when | Online work through completion |
|---|---|---|
| [SHADE](../shade/RagBenchmark.h) | The contributor loads the delivered PaXoS dictionary and setup material | Cuckoo placement, permutation, decode, sentinel padding, re-randomization, matching, seed OT, masked records and output close |
| [APSU](../apsu/patches/rag-benchmark.patch) | Receiver input loading, ReceiverDB insertion, cache generation and dispatcher construction finish, just before `dispatcher.run` | Remaining query work and protocol execution through retrieval, output and dispatcher return |
| [Shuffle PSU and unbalanced PSU](../scripts/Fig7Mpc4jRag.java) | Both roles finish input loading, native protocol and retrieval initialization and reach the setup barrier | Union, local set subtraction, padded retrieval, record authentication and output through the final barrier |

APSU uses the receiver timeline from immediately after the initial KKRT connection until dispatcher return. The sender can prepare its encrypted query during receiver initialization. Its concurrent work is counted once. APSU's online value measures the remaining interval after receiver readiness. A separately timed warm query could have a different cost. For each synchronized Java phase the reported duration is the larger party duration.

For each trial, `total = initialization + online`. Take the median of each metric over three verified trials, including the median of the three totals. A per-update estimate `initialization / q + online` assumes the same database snapshot, reusable state, peer and public configuration across q updates. The benchmark measures one execution per initialization. It does not test state reuse or multi-session security.

## Communication and limitations

Communication sums application-level bytes in both directions over initialization and online execution. SHADE uses socket bytes sent. APSU combines the two NetIO and coproto send counters with the sender's ZMQ bytes sent and received, counting ZMQ once. MPC4J sums both parties' RPC payload lengths. The counters exclude TCP/IP overhead and differ in framing. Divide bytes by 1,000,000 for MB.

The two Java methods use 16-byte keys. They subtract the repository from the union and retrieve records through a padded RA17 OPRF and AES-128-GCM adapter. APSU adds padded record retrieval via one-sided ALSZ OT. SHADE uses seed OT and masked frames. These adapters are part of the reported costs. Implementations have different concrete security parameters. In particular, the SHADE prototype uses a modulus of 2^127 − 1. The measurements do not establish equal cryptographic strength or production security.

## Fixed-block measurements and payload validation

Table I uses synthetic identifiers and fixed 128-bit OT blocks. Its local matching time excludes OT. Total local time includes setup, matching and fixed-block OT. The older fixed-block path exercises all padded positions and does not verify full-record retrieval. Its bytes cover two OKVS columns, the ciphertext vector and fixed-block OT. No document text or embedding is sent. The [raw counters](../results/shade/shade_full_results_l20.csv) were collected with the earlier fixed-block code. Use the integer byte columns because the historical `*_mb` fields use binary divisors.

Figs. 5 and 6 add `8 × phase_bytes / bits_per_second` to each measured local phase. The end-to-end estimate sums the three modeled phases. These are serialization estimates without network shaping, RTT or congestion. Fig. 5 uses 10 Mbps, 100 Mbps and 10 Gbps with 1,024 contributors. Fig. 6 uses 10 Gbps with 1,024, 8,192 and 32,768 contributor records.

The separate [1,024-byte validation](../results/validation_1KiB/README.txt) uses complete padded text bodies and 68-byte headers. The 41,616 record slots require 45,444,672 bytes before framing and other protocol messages. Total application traffic is 48,239,429 bytes. The two cases recover 30,720 and 32,768 records respectively. This validation has its own counters and is excluded from Tables I and II.
