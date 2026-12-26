#!/usr/bin/env python3
"""Run API diffs across all version_shifted JARs in deps-diff.json."""

import argparse
import json
import subprocess
import sys
from pathlib import Path


def resolve_jar_path(m2_repo: Path, item: dict, version_key: str) -> Path:
    group_path = Path(*item["group_id"].split("."))
    artifact_id = item["artifact_id"]
    version = item[version_key]
    pkg_type = item.get("type", "jar")
    classifier = item.get("classifier")
    filename = f"{artifact_id}-{version}-{classifier}.{pkg_type}" if classifier else f"{artifact_id}-{version}.{pkg_type}"
    return m2_repo / group_path / artifact_id / version / filename


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch API diff for version_shifted dependencies.")
    parser.add_argument("deps_diff_json", type=Path)
    parser.add_argument("--m2-repo", type=Path, default=Path.home() / ".m2/repository")
    parser.add_argument("--diff-script", type=Path, default=Path("diff-jar-api.py"))
    parser.add_argument("--japicmp-jar", type=Path, default=None, help="Optional japicmp CLI fat JAR")
    parser.add_argument("--out-dir", type=Path, default=Path("shifted-api-diffs"))
    parser.add_argument("--output", "-o", type=Path, default=None)
    args = parser.parse_args()

    data = json.loads(args.deps_diff_json.read_text(encoding="utf-8"))
    shifted = data.get("version_shifted", [])
    args.out_dir.mkdir(parents=True, exist_ok=True)

    results = []
    for item in shifted:
        old_jar = resolve_jar_path(args.m2_repo, item, "old_version")
        new_jar = resolve_jar_path(args.m2_repo, item, "new_version")
        coord = f"{item['group_id']}:{item['artifact_id']}"
        pair_dir = args.out_dir / f"{item['artifact_id']}_{item['old_version']}_to_{item['new_version']}"

        if not old_jar.is_file() or not new_jar.is_file():
            results.append({
                "coordinate": coord,
                "old_version": item["old_version"],
                "new_version": item["new_version"],
                "status": "MISSING_JAR",
                "old_jar": str(old_jar),
                "new_jar": str(new_jar),
            })
            continue

        cmd = [sys.executable, str(args.diff_script), str(old_jar), str(new_jar), "--out-dir", str(pair_dir), "--json"]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)

        entry = {
            "coordinate": coord,
            "old_version": item["old_version"],
            "new_version": item["new_version"],
            "status": "OK" if proc.returncode == 0 else "DIFF_ERROR",
            "report_dir": str(pair_dir),
        }
        if proc.returncode == 0:
            try:
                entry["api_diff"] = json.loads(proc.stdout)
            except json.JSONDecodeError:
                entry["raw_stdout"] = proc.stdout.strip()
        else:
            entry["stderr"] = proc.stderr.strip()

        if args.japicmp_jar and args.japicmp_jar.is_file():
            xml_out = pair_dir / "japicmp.xml"
            j_proc = subprocess.run(
                ["java", "-jar", str(args.japicmp_jar), "-o", str(old_jar), "-n", str(new_jar), "--only-modified", "-x", str(xml_out)],
                capture_output=True,
                text=True,
                check=False,
            )
            entry["japicmp_xml"] = str(xml_out) if j_proc.returncode == 0 else None
            entry["japicmp_rc"] = j_proc.returncode

        results.append(entry)

    summary = {
        "total_shifted": len(shifted),
        "checked": sum(1 for r in results if r["status"] == "OK"),
        "missing_jars": sum(1 for r in results if r["status"] == "MISSING_JAR"),
        "with_removals": sum(1 for r in results if r.get("api_diff", {}).get("removed_symbol_count", 0) > 0),
        "results": results,
    }

    rendered = json.dumps(summary, indent=2)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    sys.exit(main())