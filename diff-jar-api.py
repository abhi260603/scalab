#!/usr/bin/env python3
"""Extract and diff public/protected API surfaces between two JARs using javap."""

import argparse
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


def list_api_classes(jar_path: Path) -> list[str]:
    classes: list[str] = []
    with zipfile.ZipFile(jar_path) as zf:
        for name in zf.namelist():
            if not name.endswith(".class") or name.startswith("META-INF/"):
                continue
            # Skip anonymous/lambda synthetic classes for API-surface diffing
            stem = name[:-6]
            if re.search(r"\$\d+$", stem):
                continue
            classes.append(stem.replace("/", "."))
    return sorted(set(classes))


def dump_api(jar_path: Path, out_file: Path, chunk_size: int = 200) -> int:
    classes = list_api_classes(jar_path)
    lines: list[str] = []

    for i in range(0, len(classes), chunk_size):
        chunk = classes[i : i + chunk_size]
        proc = subprocess.run(
            ["javap", "-cp", str(jar_path), "-protected", *chunk],
            capture_output=True,
            text=True,
            check=False,
        )
        for line in proc.stdout.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("Compiled from "):
                continue
            lines.append(stripped)

    normalized = sorted(set(lines))
    out_file.write_text("\n".join(normalized) + ("\n" if normalized else ""), encoding="utf-8")
    return len(classes)


def main() -> int:
    parser = argparse.ArgumentParser(description="Diff public/protected API between two JARs.")
    parser.add_argument("old_jar", type=Path)
    parser.add_argument("new_jar", type=Path)
    parser.add_argument("--out-dir", type=Path, default=Path("api-diff"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    for p in (args.old_jar, args.new_jar):
        if not p.is_file():
            print(f"ERROR: JAR not found: {p}", file=sys.stderr)
            return 2

    args.out_dir.mkdir(parents=True, exist_ok=True)
    old_api = args.out_dir / "old_api.txt"
    new_api = args.out_dir / "new_api.txt"
    removed_file = args.out_dir / "removed_symbols.txt"
    added_file = args.out_dir / "added_symbols.txt"

    with tempfile.TemporaryDirectory():
        old_classes = dump_api(args.old_jar, old_api)
        new_classes = dump_api(args.new_jar, new_api)

    old_set = set(old_api.read_text(encoding="utf-8").splitlines())
    new_set = set(new_api.read_text(encoding="utf-8").splitlines())

    removed = sorted(old_set - new_set)
    added = sorted(new_set - old_set)

    removed_file.write_text("\n".join(removed) + ("\n" if removed else ""), encoding="utf-8")
    added_file.write_text("\n".join(added) + ("\n" if added else ""), encoding="utf-8")

    summary = {
        "old_jar": str(args.old_jar),
        "new_jar": str(args.new_jar),
        "old_class_count": old_classes,
        "new_class_count": new_classes,
        "removed_symbol_count": len(removed),
        "added_symbol_count": len(added),
        "removed_file": str(removed_file),
        "added_file": str(added_file),
    }

    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f"API diff complete | classes: {old_classes} -> {new_classes} | "
            f"removed: {len(removed)} | added: {len(added)} | dir: {args.out_dir}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())