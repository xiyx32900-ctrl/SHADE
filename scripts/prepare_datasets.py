#!/usr/bin/env python3
"""Prepare bounded SHADE input manifests from MS MARCO and FiQA.

The upstream SHADE binary does not accept document text as input. This script
therefore materializes canonical record identifiers and deterministic samples so
that benchmark sizes are tied to real corpora while the C++ binary measures the
protocol primitive at the same cardinalities.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Iterable, Iterator

import requests


DATASET_IDS = {
    "msmarco": ["msmarco-passage"],
    "fiqa": ["beir/fiqa"],
}

MSMARCO_PARQUET_MIRROR = (
    "https://hf-mirror.com/datasets/sentence-transformers/msmarco-corpus/"
    "resolve/main/passage/train-00000-of-00007.parquet"
)


def normalize_text(text: str) -> str:
    return " ".join(text.split()).lower()


def canonical_record_id(text: str) -> str:
    return hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()


def iter_ir_dataset(dataset_id: str, limit: int) -> Iterator[dict]:
    import ir_datasets  # type: ignore

    dataset = ir_datasets.load(dataset_id)
    for i, doc in enumerate(dataset.docs_iter()):
        if i >= limit:
            break
        text_parts = []
        for attr in ("title", "text", "body"):
            value = getattr(doc, attr, None)
            if value:
                text_parts.append(str(value))
        text = "\n".join(text_parts).strip()
        if not text:
            continue
        doc_id = str(getattr(doc, "doc_id", i))
        yield {
            "dataset": dataset_id,
            "source_doc_id": doc_id,
            "canonical_id": canonical_record_id(text),
            "text": text,
            "text_len": len(text),
        }


def download_file(url: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    resume_at = tmp_path.stat().st_size if tmp_path.exists() else 0
    headers = {"Range": f"bytes={resume_at}-"} if resume_at else {}
    with requests.get(url, stream=True, timeout=60, headers=headers) as response:
        response.raise_for_status()
        mode = "ab" if resume_at and response.status_code == 206 else "wb"
        with tmp_path.open(mode) as f:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)
    tmp_path.replace(path)


def iter_msmarco_parquet(limit: int, cache_dir: Path) -> Iterator[dict]:
    import pyarrow.parquet as pq  # type: ignore

    parquet_path = cache_dir / "msmarco_hf_mirror" / "train-00000-of-00007.parquet"
    if not parquet_path.exists():
        download_file(MSMARCO_PARQUET_MIRROR, parquet_path)

    parquet_file = pq.ParquetFile(parquet_path)
    seen = 0
    for batch in parquet_file.iter_batches(batch_size=8192):
        table = batch.to_pydict()
        ids = table.get("pid") or table.get("passage_id") or table.get("doc_id")
        texts = table.get("text") or table.get("passage")
        if ids is None or texts is None:
            raise RuntimeError(f"Unexpected MS MARCO parquet columns: {sorted(table)}")
        for doc_id, text in zip(ids, texts):
            if seen >= limit:
                return
            text = str(text).strip()
            if not text:
                continue
            yield {
                "dataset": "sentence-transformers/msmarco-corpus:passage",
                "source_doc_id": str(doc_id),
                "canonical_id": canonical_record_id(text),
                "text": text,
                "text_len": len(text),
            }
            seen += 1


def collect_records(dataset_name: str, max_records: int) -> tuple[str, list[dict]]:
    if dataset_name == "msmarco":
        cache_dir = Path("/tmp/shade_repro_ghc/ir_datasets_cache")
        try:
            records = list(iter_msmarco_parquet(max_records, cache_dir))
            if records:
                return "sentence-transformers/msmarco-corpus:passage@hf-mirror", records
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] MS MARCO parquet mirror failed: {type(exc).__name__}: {exc}")

    errors = []
    for dataset_id in DATASET_IDS[dataset_name]:
        try:
            records = list(iter_ir_dataset(dataset_id, max_records))
            if records:
                return dataset_id, records
            errors.append(f"{dataset_id}: no records yielded")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{dataset_id}: {type(exc).__name__}: {exc}")
    raise RuntimeError("; ".join(errors))


def write_jsonl(path: Path, rows: Iterable[dict]) -> int:
    count = 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="/tmp/shade_repro_ghc/experiments/data")
    parser.add_argument("--datasets", nargs="+", default=["msmarco", "fiqa"], choices=sorted(DATASET_IDS))
    parser.add_argument("--max-exp", type=int, default=15)
    parser.add_argument("--min-exp", type=int, default=10)
    parser.add_argument("--overlap-ratios", nargs="+", type=float, default=[0.0, 0.25, 0.5])
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    max_records = 1 << args.max_exp
    manifest_path = out_dir / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["max_exp"] = max(manifest.get("max_exp", args.max_exp), args.max_exp)
        manifest["min_exp"] = min(manifest.get("min_exp", args.min_exp), args.min_exp)
        manifest["max_records"] = max(manifest.get("max_records", max_records), max_records)
        manifest.setdefault("datasets", {})
        manifest["note"] = (
            "SHADE's released C++ binary does not ingest text records; these "
            "files bind benchmark cardinalities to real dataset samples."
        )
    else:
        manifest = {
        "max_exp": args.max_exp,
        "min_exp": args.min_exp,
        "max_records": max_records,
        "datasets": {},
        "note": (
            "SHADE's released C++ binary does not ingest text records; these "
            "files bind benchmark cardinalities to real dataset samples."
        ),
        }

    for dataset_name in args.datasets:
        dataset_id, records = collect_records(dataset_name, max_records * 2)
        dataset_dir = out_dir / dataset_name
        all_path = dataset_dir / "corpus_all.jsonl"
        write_jsonl(all_path, records)

        sizes = {}
        for exp in range(args.min_exp, args.max_exp + 1):
            n = 1 << exp
            if len(records) < n:
                sizes[str(exp)] = {"status": "skipped", "reason": f"only {len(records)} records available"}
                continue
            sample = records[:n]
            sample_path = dataset_dir / f"corpus_2e{exp}.jsonl"
            write_jsonl(sample_path, sample)

            split_info = {}
            for ratio in args.overlap_ratios:
                overlap = int(n * ratio)
                required_records = n + (n - overlap)
                split_path = dataset_dir / f"split_2e{exp}_overlap_{ratio:.2f}.jsonl"
                if len(records) < required_records:
                    if split_path.exists():
                        split_path.unlink()
                    split_info[f"{ratio:.2f}"] = {
                        "status": "skipped",
                        "reason": f"needs {required_records} records, only {len(records)} available",
                        "large_size": n,
                        "small_size": n,
                        "overlap": overlap,
                    }
                    continue
                large_ids = [r["canonical_id"] for r in records[:n]]
                small_ids = [r["canonical_id"] for r in records[n - overlap : n]]
                needed_new = n - len(small_ids)
                small_ids.extend(r["canonical_id"] for r in records[n : n + needed_new])
                rows = (
                    {"side": "large", "canonical_id": rid}
                    for rid in large_ids
                )
                write_jsonl(split_path, rows)
                with split_path.open("a", encoding="utf-8") as f:
                    for rid in small_ids:
                        f.write(json.dumps({"side": "small", "canonical_id": rid}, sort_keys=True) + "\n")
                split_info[f"{ratio:.2f}"] = {
                    "status": "ok",
                    "path": str(split_path),
                    "large_size": len(large_ids),
                    "small_size": len(small_ids),
                    "overlap": overlap,
                }

            sizes[str(exp)] = {"status": "ok", "records": n, "path": str(sample_path), "splits": split_info}

        manifest["datasets"][dataset_name] = {
            "ir_dataset_id": dataset_id,
            "records_collected": len(records),
            "corpus_all_path": str(all_path),
            "sizes": sizes,
        }

    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"manifest": str(manifest_path), "datasets": manifest["datasets"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
