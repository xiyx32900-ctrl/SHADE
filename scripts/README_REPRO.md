# SHADE Reproduction Harness

This harness runs the experiments that can be supported by the released SHADE
repository.

The dataset preparation step creates reusable corpus files with full text and
stable canonical identifiers, plus ID-only large/small split manifests up to
`2^15`.

Each corpus row has:

```json
{"dataset": "...", "source_doc_id": "...", "canonical_id": "...", "text": "...", "text_len": 123}
```

Each split row has:

```json
{"side": "large", "canonical_id": "..."}
```

The upstream SHADE executable does not ingest text records, so later benchmark
steps use these files for cardinalities and splits while the released binary
measures protocol primitives over random blocks.

## Paths

- SHADE source: `/tmp/shade_repro_ghc/SHADE`
- Dataset samples: `/tmp/shade_repro_ghc/experiments/data`
- Results: `/tmp/shade_repro_ghc/experiments/results`

## Commands

```bash
python3 -m pip install --user ir_datasets
python3 /tmp/shade_repro_ghc/experiments/scripts/prepare_datasets.py --max-exp 15
python3 /tmp/shade_repro_ghc/experiments/scripts/run_microbench.py --max-exp 15 --trials 1
```

The final table is written to:

```text
/tmp/shade_repro_ghc/experiments/results/microbench_results.csv
```

## Limitations

This is not a faithful reproduction of all paper figures because the public
repository does not include the end-to-end RAG union experiment driver, dataset
ingestion path, network shaping scripts, baselines, or plotting scripts.
