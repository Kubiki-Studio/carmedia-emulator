#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the public OEM patch subset against clean pinned AOSP projects. No writes."""

import argparse
from collections import defaultdict
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET


REFERENCE = Path(__file__).resolve().parents[1] / "android/r113"


def git(project, *args):
    return subprocess.run(["git", "-C", str(project), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("aosp", type=Path)
    args = parser.parse_args()
    revisions = {p.get("path", p.get("name")): p.attrib["revision"]
                 for p in ET.parse(REFERENCE / "aosp-manifest-r112.xml").findall("project")}
    series = defaultdict(list)
    for row in (REFERENCE / "patches/series.tsv").read_text(encoding="utf-8").splitlines():
        if row and not row.startswith("#"):
            project, patch = row.split("\t")
            series[project].append(REFERENCE / "patches" / patch)
    for project, patches in series.items():
        path = args.aosp / project
        try:
            if git(path, "rev-parse", "--show-prefix") or git(path, "rev-parse", "HEAD") != revisions[project]:
                raise ValueError(f"Expected pinned project at {project}: {revisions[project]}")
            if git(path, "status", "--porcelain", "--untracked-files=no"):
                raise ValueError(f"Tracked files differ in {project}; use a clean project")
            git(path, "apply", "--check", *(str(p) for p in patches))
        except subprocess.CalledProcessError as error:
            print(f"{project}: {error.stderr.strip()}", file=sys.stderr)
            return 1
        except (ValueError, OSError) as error:
            print(error, file=sys.stderr)
            return 1
        print(f"{project}: {len(patches)} patch(es) match")
    print("Public patch contexts match; this does not verify OEM dependencies or compilation.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
