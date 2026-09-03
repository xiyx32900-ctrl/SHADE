#!/usr/bin/env python3
"""Validate prepared SHADE dataset files."""

from __future__ import annotations

import json
from pathlib import Path


def count_lines(path: str) -> int:
    with Path(path).open("r", encoding="utf-8") as f:
        return sum(1 for _ in f)


def main() -> None:
    manifest_path = Path("/tmp/shade_repro_ghc/experiments/data/manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    print(f"manifest={manifest_path}")
    for dataset, meta in sorted(manifest["datasets"].items()):
        print(f"\n[{dataset}] source={meta['ir_dataset_id']} collected={meta['records_collected']}")
        print(f"corpus_all lines={count_lines(meta['corpus_all_path'])} path={meta['corpus_all_path']}")
        for exp, size_meta in sorted(meta["sizes"].items(), key=lambda kv: int(kv[0])):
            if size_meta.get("status") != "ok":
                print(f"2^{exp}: skipped {size_meta.get('reason')}")
                continue
            corpus_lines = count_lines(size_meta["path"])
            print(f"2^{exp}: corpus lines={corpus_lines}")
            for ratio, split in sorted(size_meta["splits"].items()):
                if split.get("status") != "ok":
                    print(f"  overlap={ratio}: skipped {split.get('reason')}")
                else:
                    print(f"  overlap={ratio}: split lines={count_lines(split['path'])}")


if __name__ == "__main__":
    main()
