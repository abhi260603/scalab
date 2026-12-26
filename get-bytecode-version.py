#!/usr/bin/env python3
"""Check whether a JAR's bytecode can load on a target runtime Java version."""

import argparse
import json
import struct
import sys
import zipfile
from collections import Counter
from pathlib import Path

JAVA_TO_MAJOR = {
    8: 52, 9: 53, 10: 54, 11: 55, 12: 56, 13: 57, 14: 58, 15: 59,
    16: 60, 17: 61, 18: 62, 19: 63, 20: 64, 21: 65, 22: 66, 23: 67,
    24: 68, 25: 69, 26: 70,
}
MAJOR_TO_JAVA = {major: java for java, major in JAVA_TO_MAJOR.items()}


def inspect_jar(jar_path: Path, target_java: int) -> dict:
    target_major = JAVA_TO_MAJOR.get(target_java, target_java + 44)
    base_majors: Counter[int] = Counter()
    mrjar_releases: set[int] = set()
    preview_count = 0
    corrupt_count = 0

    with zipfile.ZipFile(jar_path) as zf:
        for name in zf.namelist():
            if not name.endswith(".class"):
                continue
            data = zf.read(name)
            if len(data) < 8:
                corrupt_count += 1
                continue
            magic, minor, major = struct.unpack(">IHH", data[:8])
            if magic != 0xCAFEBABE:
                corrupt_count += 1
                continue
            if minor == 0xFFFF:
                preview_count += 1
            if name.startswith("META-INF/versions/"):
                parts = name.split("/")
                if len(parts) > 2 and parts[2].isdigit():
                    mrjar_releases.add(int(parts[2]))
            else:
                base_majors[major] += 1

    max_major = max(base_majors.keys(), default=0)
    max_java = MAJOR_TO_JAVA.get(max_major, max_major - 44 if max_major else 0)
    reasons = []
    if max_major > target_major:
        reasons.append(f"requires Java {max_java}+, runtime is Java {target_java}")
    if corrupt_count:
        reasons.append(f"{corrupt_count} corrupt .class headers")

    return {
        "gate": "BLOCK" if reasons else "PASS",
        "artifact": str(jar_path),
        "target_java": target_java,
        "max_base_java": max_java,
        "max_base_major": max_major,
        "mrjar_releases": sorted(mrjar_releases),
        "preview_classes": preview_count,
        "reasons": reasons,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Runtime bytecode compatibility gate.")
    parser.add_argument("jar", type=Path)
    parser.add_argument("--target-java", type=int, required=True)
    parser.add_argument("--json", action="store_true", help="Emit compact JSON for agents")
    parser.add_argument("--strict-exit", action="store_true")
    args = parser.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    report = inspect_jar(args.jar, args.target_java)
    if args.json:
        print(json.dumps(report))
    else:
        status = "PASS" if report["gate"] == "PASS" else "BLOCK"
        line = (
            f"[{status}] {report['artifact']} | "
            f"needs Java {report['max_base_java']} (major {report['max_base_major']}) "
            f"vs target Java {report['target_java']}"
        )
        if report["mrjar_releases"]:
            line += f" | Multi-Release overrides: {report['mrjar_releases']}"
        if report["preview_classes"]:
            line += f" | preview classes: {report['preview_classes']}"
        if report["reasons"]:
            line += f" | reasons: {'; '.join(report['reasons'])}"
        print(line)

    return 1 if (args.strict_exit and report["gate"] == "BLOCK") else 0


if __name__ == "__main__":
    sys.exit(main())