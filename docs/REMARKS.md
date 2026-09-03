# Experiment Remarks

## Dataset Binding

The released SHADE executable does not ingest raw text records directly. The
dataset preparation script materializes stable canonical identifiers from FiQA
and MS MARCO so that benchmark cardinalities are tied to real corpora while the
protocol binaries operate on fixed-size identifiers.

For the APSU paired experiment:

- contributor set `|S|=2^10` is sampled from FiQA;
- aggregator set `|L|=2^11..2^18` is sampled from MS MARCO;
- duplicate MS MARCO canonical IDs are skipped until the requested unique
  cardinality is reached.

## Timing Definitions

SHADE full-real total time includes:

- offline hashing / token generation / OKVS setup;
- online cuckoo/permutation, OKVS decode, re-randomization, decrypt/match;
- OT-based retrieval.

MPC4J PSU total time is computed from MPC4J output files as:

```text
Init Time + Pto Time
```

APSU raw protocol time is measured from the receiver-side wall-clock report.
The conservative APSU adjusted table adds the SHADE repository-dependent
offline/setup time to APSU receiver-side protocol time.

## Communication Definitions

SHADE communication includes setup material, the online ciphertext vector, and
OT messages.

MPC4J PSU communication is the sum of both parties' init and protocol send
bytes reported by MPC4J.

APSU communication combines APSU's ZMQ communication report with PEQT/OT message
sizes printed by the DDH CLI logs.

USENIX Security 2022 shuffle-based PSU communication values in the corrected
comparison table are taken from the APSU paper table for PSU [31].

## Limitations

The comparison combines reproduced measurements and clearly marked estimated or
reported baselines. Do not describe estimated rows as reproduced measurements.

