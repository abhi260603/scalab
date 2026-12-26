#!/usr/bin/env python3
"""Compare old and new Maven dependency:list outputs and emit JSON diffs."""

import argparse
import json
import re
import sys
from pathlib import Path

COORD_RE = re.compile(
    r"([A-Za-z0-9._-]+):([A-Za-z0-9._-]+):([A-Za-z0-9._-]+):"
    r"(?:([A-Za-z0-9._-]+):)?([0-9A-Za-z._-]+):([a-zA-Z0-9_-]+)"
)


def parse_dep_list(path: Path) -> dict[tuple[str, str, str], dict[str, str]]:
    entries: dict[tuple[str, str, str], dict[str, str]] = {}
    for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("[INFO]"):
            # Allow raw lines or strip Maven log prefix
            line = re.sub(r"^\[INFO\]\s*", "", line).strip()
        match = COORD_RE.search(line)
        if not match:
            continue
        group_id, artifact_id, pkg_type, classifier, version, scope = match.groups()
        key = (group_id, artifact_id, classifier or "")
        entries[key] = {
            "group_id": group_id,
            "artifact_id": artifact_id,
            "type": pkg_type,
            "classifier": classifier or None,
            "version": version,
            "scope": scope,
        }
    return entries


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Diff old and new Maven dependency:list files as JSON."
    )
    parser.add_argument("old_list", type=Path, help="Path to old-list.txt")
    parser.add_argument("new_list", type=Path, help="Path to new-list.txt")
    parser.add_argument(
        "--output", "-o", type=Path, default=None, help="Optional JSON output file path"
    )
    args = parser.parse_args()

    for p in (args.old_list, args.new_list):
        if not p.is_file():
            print(f"ERROR: File not found: {p}", file=sys.stderr)
            return 2

    old_deps = parse_dep_list(args.old_list)
    new_deps = parse_dep_list(args.new_list)

    old_keys = set(old_deps.keys())
    new_keys = set(new_deps.keys())

    added = [
        new_deps[k] for k in sorted(new_keys - old_keys)
    ]
    removed = [
        old_deps[k] for k in sorted(old_keys - new_keys)
    ]

    version_shifted = []
    for k in sorted(old_keys & new_keys):
        old_item = old_deps[k]
        new_item = new_deps[k]
        if old_item["version"] != new_item["version"] or old_item["scope"] != new_item["scope"]:
            version_shifted.append(
                {
                    "group_id": old_item["group_id"],
                    "artifact_id": old_item["artifact_id"],
                    "classifier": old_item["classifier"],
                    "old_version": old_item["version"],
                    "new_version": new_item["version"],
                    "old_scope": old_item["scope"],
                    "new_scope": new_item["scope"],
                }
            )

    report = {
        "old_list": str(args.old_list),
        "new_list": str(args.new_list),
        "summary": {
            "old_count": len(old_deps),
            "new_count": len(new_deps),
            "added_count": len(added),
            "removed_count": len(removed),
            "version_shifted_count": len(version_shifted),
        },
        "added": added,
        "removed": removed,
        "version_shifted": version_shifted,
    }

    rendered = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    sys.exit(main())