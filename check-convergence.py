#!/usr/bin/env python3
"""Detect non-converged dependency versions from mvn dependency:tree output."""

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

NODE_RE = re.compile(
    r"([A-Za-z0-9._-]+):([A-Za-z0-9._-]+):([A-Za-z0-9._-]+):"
    r"(?:([A-Za-z0-9._-]+):)?([0-9A-Za-z._-]+):([a-zA-Z0-9_-]+)"
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Check dependency convergence in tree logs.")
    parser.add_argument("tree_files", nargs="+", type=Path)
    parser.add_argument("--output", "-o", type=Path, default=None)
    args = parser.parse_args()

    versions_by_coord: dict[str, set[str]] = defaultdict(set)
    for path in args.tree_files:
        if not path.is_file():
            print(f"ERROR: Missing file: {path}", file=sys.stderr)
            return 2
        for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = re.sub(r"^\[INFO\]\s*", "", raw)
            match = NODE_RE.search(line)
            if not match:
                continue
            group_id, artifact_id, _, classifier, version, _ = match.groups()
            coord = f"{group_id}:{artifact_id}" + (f":{classifier}" if classifier else "")
            versions_by_coord[coord].add(version)

    conflicts = [
        {"coordinate": coord, "versions": sorted(vers)}
        for coord, vers in sorted(versions_by_coord.items())
        if len(vers) > 1
    ]

    report = {
        "coordinates_seen": len(versions_by_coord),
        "conflict_count": len(conflicts),
        "conflicts": conflicts,
    }
    rendered = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 1 if conflicts else 0


if __name__ == "__main__":
    sys.exit(main())