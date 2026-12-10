#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check known binary inputs without changing the AOSP checkout."""

import argparse
import hashlib
from pathlib import Path


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("aosp", type=Path)
    args = parser.parse_args()
    root = args.aosp / "device/carmedia/lixiang"
    manifest = Path(__file__).resolve().parents[1] / "android/r113/external-binaries.tsv"
    checked = failed = 0
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        size, expected, name = line.split("\t")
        path = root / name
        checked += 1
        if not path.is_file():
            print(f"Missing: {name}")
        elif path.stat().st_size != int(size) or sha256(path) != expected:
            print(f"Mismatch: {name}")
        else:
            continue
        failed += 1
    print(f"Known binary inputs: {checked - failed}/{checked} match (not a full tree check).")
    return int(failed != 0)


if __name__ == "__main__":
    raise SystemExit(main())
