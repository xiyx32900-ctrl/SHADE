#!/usr/bin/env python3
"""Prepare a shared exact-deduplication workload and check returned records."""

from __future__ import annotations

import argparse
import hashlib
from itertools import islice
import json
from pathlib import Path
from time import perf_counter
from typing import Iterator

from prepare_datasets import canonical_record_id


def read_objects(path: Path) -> Iterator[dict]:
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            row = json.loads(line)
            if not isinstance(row, dict) or not isinstance(row.get("text"), str):
                raise ValueError(f"{path}:{line_number} must contain a text string")
            yield row


def read_texts(path: Path) -> Iterator[str]:
    if path.suffix == ".parquet":
        import pyarrow.parquet as parquet

        for batch in parquet.ParquetFile(path).iter_batches(columns=["text"]):
            yield from (text for text in batch.column(0).to_pylist() if text is not None)
        return

    for row in read_objects(path):
        yield row["text"]


def unique_records(path: Path) -> Iterator[tuple[str, str]]:
    seen = set()
    for text in read_texts(path):
        if not text.strip():
            continue
        token = canonical_record_id(text)
        if token in seen:
            continue
        seen.add(token)
        yield token, text


def write_tokens(path: Path, tokens: Iterator[str]) -> str:
    checksum = hashlib.sha256()
    with path.open("wb") as stream:
        for token in tokens:
            line = f"{token}\n".encode("ascii")
            stream.write(line)
            checksum.update(line)
    return checksum.hexdigest()


def prepare(args: argparse.Namespace) -> None:
    started = perf_counter()
    if args.known_overlap < 0 or args.known_overlap >= args.contributor_size:
        raise ValueError("known overlap must leave at least one contributor record from FiQA")
    if args.known_overlap > args.repository_size:
        raise ValueError("known overlap exceeds repository size")

    repository = set()
    repository_order = []
    contributor = {}
    for token, text in islice(unique_records(args.msmarco), args.repository_size):
        repository.add(token)
        repository_order.append(token)
        if len(contributor) < args.known_overlap:
            contributor[token] = text

    fiqa = unique_records(args.fiqa)
    if args.known_overlap:
        fiqa = ((token, text) for token, text in fiqa if token not in repository)
    contributor.update(islice(fiqa, args.contributor_size - len(contributor)))
    if len(repository) != args.repository_size or len(contributor) != args.contributor_size:
        raise ValueError(
            f"requested {args.repository_size} repository and {args.contributor_size} contributor "
            f"records, found {len(repository)} and {len(contributor)} unique records"
        )

    args.out_dir.mkdir(parents=True, exist_ok=False)
    repository_hash = write_tokens(args.out_dir / "repository.csv", iter(repository_order))
    contributor_hash = write_tokens(args.out_dir / "contributor.csv", iter(contributor))
    with (args.out_dir / "contributor_payloads.tsv").open("w", encoding="ascii") as stream:
        for token, text in contributor.items():
            stream.write(f"{token}\t{text.encode('utf-8').hex()}\n")
    preparation_time = perf_counter() - started

    novel = {token: text for token, text in contributor.items() if token not in repository}
    with (args.out_dir / "expected_novel.jsonl").open("w", encoding="utf-8") as stream:
        for token, text in novel.items():
            row = {"canonical_id": token, "text": text}
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")

    manifest = {
        "repository_size": len(repository),
        "contributor_size": len(contributor),
        "overlap_size": len(contributor) - len(novel),
        "controlled_overlap": args.known_overlap,
        "novel_size": len(novel),
        "input_preparation_s": preparation_time,
        "repository_sha256": repository_hash,
        "contributor_sha256": contributor_hash,
    }
    output = json.dumps(manifest, indent=2)
    (args.out_dir / "manifest.json").write_text(output + "\n", encoding="utf-8")
    print(output)


def read_protocol_output(path: Path) -> Iterator[dict]:
    if path.suffix != ".tsv":
        yield from read_objects(path)
        return
    with path.open(encoding="ascii") as stream:
        for line in stream:
            token, text_hex = line.rstrip("\n").split("\t")
            yield {"canonical_id": token, "text": bytes.fromhex(text_hex).decode("utf-8")}


def verify(args: argparse.Namespace) -> None:
    expected = {
        row["canonical_id"]: row["text"]
        for row in read_objects(args.workload / "expected_novel.jsonl")
    }
    for label, path in (("APSU", args.apsu_output), ("SHADE", args.shade_output)):
        seen = set()
        for row in read_protocol_output(path):
            token = row.get("canonical_id")
            if not isinstance(token, str) or token not in expected:
                raise ValueError(f"{label} returned a token outside the expected novel set: {token!r}")
            if token in seen:
                raise ValueError(f"{label} returned a duplicate token: {token}")
            if row["text"] != expected[token]:
                raise ValueError(f"{label} returned the wrong record text for token {token}")
            seen.add(token)
        if len(seen) != len(expected):
            raise ValueError(f"{label} returned {len(seen)} of {len(expected)} expected novel records")
        print(f"{label}: verified {len(seen)} novel tokens and record payloads")


def positive_int(value: str) -> int:
    size = int(value)
    if size < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return size


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("prepare", help="write common token inputs and reference output")
    create.add_argument("--msmarco", type=Path, required=True, help="MS MARCO JSONL or Parquet")
    create.add_argument("--fiqa", type=Path, required=True, help="FiQA JSONL")
    create.add_argument("--repository-size", type=positive_int, required=True)
    create.add_argument("--contributor-size", type=positive_int, required=True)
    create.add_argument(
        "--known-overlap", type=int, default=0,
        help="insert this many exact MS MARCO duplicates into the FiQA update for a controlled check",
    )
    create.add_argument("--out-dir", type=Path, required=True, help="directory for a new workload")
    create.set_defaults(run=prepare)

    check = commands.add_parser("verify", help="compare actual protocol output with the reference")
    check.add_argument("--workload", type=Path, required=True)
    check.add_argument("--apsu-output", type=Path, required=True, help="APSU novel records JSONL")
    check.add_argument("--shade-output", type=Path, required=True, help="SHADE novel records JSONL")
    check.set_defaults(run=verify)

    args = parser.parse_args()
    try:
        args.run(args)
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
