#!/usr/bin/env python3
"""Build --old-classpath and --new-classpath from dependency:list files and run japicmp."""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

COORD_RE = re.compile(
    r"([A-Za-z0-9._-]+):([A-Za-z0-9._-]+):([A-Za-z0-9._-]+):"
    r"(?:([A-Za-z0-9._-]+):)?([0-9A-Za-z._-]+):([a-zA-Z0-9_-]+)"
)


def list_to_classpath(dep_list_path: Path, m2_repo: Path) -> tuple[str, list[str]]:
    jars: list[str] = []
    missing: list[str] = []
    for raw in dep_list_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = re.sub(r"^\[INFO\]\s*", "", raw).strip()
        m = COORD_RE.search(line)
        if not m:
            continue
        group_id, artifact_id, pkg_type, classifier, version, _ = m.groups()
        if pkg_type != "jar":
            continue
        fname = f"{artifact_id}-{version}-{classifier}.jar" if classifier else f"{artifact_id}-{version}.jar"
        jar_path = m2_repo / Path(*group_id.split(".")) / artifact_id / version / fname
        if jar_path.is_file():
            jars.append(str(jar_path))
        else:
            missing.append(str(jar_path))
    # japicmp CLI uses ';' or ':' depending on version/OS; os.pathsep matches standard Java classpaths
    return os.pathsep.join(dict.fromkeys(jars)), missing


def main() -> int:
    parser = argparse.ArgumentParser(description="Run japicmp using resolved ~/.m2 classpaths.")
    parser.add_argument("--japicmp-jar", type=Path, required=True)
    parser.add_argument("--old-jar", type=Path, required=True)
    parser.add_argument("--new-jar", type=Path, required=True)
    parser.add_argument("--old-list", type=Path, required=True)
    parser.add_argument("--new-list", type=Path, required=True)
    parser.add_argument("--m2-repo", type=Path, default=Path.home() / ".m2/repository")
    parser.add_argument("--xml-out", type=Path, default=Path("api-diff/japicmp.xml"))
    args = parser.parse_args()

    old_cp, old_missing = list_to_classpath(args.old_list, args.m2_repo)
    new_cp, new_missing = list_to_classpath(args.new_list, args.m2_repo)

    if old_missing or new_missing:
        print(f"WARN: Missing {len(old_missing)} old JARs and {len(new_missing)} new JARs in {args.m2_repo}", file=sys.stderr)

    args.xml_out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "java", "-jar", str(args.japicmp_jar),
        "-o", str(args.old_jar),
        "-n", str(args.new_jar),
        "--old-classpath", old_cp,
        "--new-classpath", new_cp,
        "--ignore-missing-classes",
        "--only-modified",
        "-x", str(args.xml_out),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        print(proc.stderr or proc.stdout, file=sys.stderr)
        return proc.returncode
    print(f"OK: {args.xml_out} generated (old_cp_jars={len(old_cp.split(os.pathsep))}, new_cp_jars={len(new_cp.split(os.pathsep))})")
    return 0


if __name__ == "__main__":
    sys.exit(main())