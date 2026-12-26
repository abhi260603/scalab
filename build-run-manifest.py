#!/usr/bin/env python3
"""Consolidate SCA stage outputs into a single deterministic orchestrator manifest."""

import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path


def load_json_or_missing(path: Path | None) -> tuple[dict | None, str, str | None]:
    if path is None:
        return None, "NOT_PROVIDED", None
    if not path.is_file():
        return None, "MISSING", None
    raw_bytes = path.read_bytes()
    digest = hashlib.sha256(raw_bytes).hexdigest()
    return json.loads(raw_bytes.decode("utf-8")), "PRESENT", digest


def compute_verdict(
    build_status: str | None,
    binary_breaks: int,
    source_breaks: int,
    bytecode_hits: int,
    source_hits: int,
    shifted_count: int,
    removed_count: int,
    missing_stage_count: int,
) -> tuple[str, list[str]]:
    reasons: list[str] = []

    if build_status and build_status != "PASS":
        reasons.append(f"Isolated Maven build status is {build_status}.")
    if bytecode_hits > 0:
        reasons.append(f"Detected {bytecode_hits} compiled bytecode usage hit(s) against breaking APIs.")
    if missing_stage_count > 0:
        reasons.append(f"{missing_stage_count} expected stage artifact(s) are missing.")

    if reasons and (build_status != "PASS" or bytecode_hits > 0):
        return "BLOCK", reasons

    if source_hits > 0 or binary_breaks > 0 or source_breaks > 0 or shifted_count > 0 or removed_count > 0:
        if source_hits > 0:
            reasons.append(f"Detected {source_hits} source-level usage hit(s) requiring review.")
        if binary_breaks > 0:
            reasons.append(f"japicmp reported {binary_breaks} binary-incompatible symbol(s).")
        if source_breaks > 0:
            reasons.append(f"japicmp reported {source_breaks} source-incompatible symbol(s).")
        if shifted_count > 0 or removed_count > 0:
            reasons.append(
                f"Transitive drift detected: {shifted_count} version-shifted, {removed_count} removed."
            )
        return ("BLOCK" if missing_stage_count > 0 else "WARN_REVIEW"), reasons

    return "PASS", ["No build failures, breaking APIs, or module usage hits detected."]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build a consolidated JSON run manifest for SCA remediation."
    )
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--target-coordinate", required=True, help="e.g. org.apache.poi:poi-ooxml")
    parser.add_argument("--from-version", required=True)
    parser.add_argument("--to-version", required=True)
    parser.add_argument("--build-report", type=Path, default=None)
    parser.add_argument("--deps-diff", type=Path, default=None)
    parser.add_argument("--japicmp-summary", type=Path, default=None)
    parser.add_argument("--usage-intersection", type=Path, default=None)
    parser.add_argument("--output", "-o", type=Path, default=Path("run_manifest.json"))
    args = parser.parse_args()

    stage_specs = {
        "build": args.build_report,
        "deps_diff": args.deps_diff,
        "japicmp_summary": args.japicmp_summary,
        "usage_intersection": args.usage_intersection,
    }

    loaded: dict[str, dict | None] = {}
    artifacts: dict[str, dict] = {}
    missing_stages = 0

    for name, path in stage_specs.items():
        data, state, digest = load_json_or_missing(path)
        loaded[name] = data
        if state == "MISSING":
            missing_stages += 1
        artifacts[name] = {
            "path": str(path) if path else None,
            "state": state,
            "sha256": digest,
        }

    build_data = loaded["build"] or {}
    deps_data = loaded["deps_diff"] or {}
    japi_data = loaded["japicmp_summary"] or {}
    usage_data = loaded["usage_intersection"] or {}

    build_status = build_data.get("status")

    deps_summary = deps_data.get("summary", {})
    added_count = int(deps_summary.get("added_count", len(deps_data.get("added", []))))
    removed_count = int(deps_summary.get("removed_count", len(deps_data.get("removed", []))))
    shifted_count = int(
        deps_summary.get("version_shifted_count", len(deps_data.get("version_shifted", [])))
    )

    japi_counts = japi_data.get("counts", {})
    binary_breaks = int(japi_counts.get("binary_incompatible", 0))
    source_breaks = int(japi_counts.get("source_incompatible", 0))

    modules = usage_data.get("modules", [])
    bytecode_hits = sum(len(m.get("bytecode_class_hits", [])) for m in modules)
    source_hits = sum(
        len(m.get("source_class_hits", [])) + len(m.get("source_member_hits", []))
        for m in modules
    )
    impacted_modules = sorted(
        m.get("module", "")
        for m in modules
        if (
            m.get("bytecode_class_hits")
            or m.get("source_class_hits")
            or m.get("source_member_hits")
        )
    )

    verdict, reasons = compute_verdict(
        build_status=build_status,
        binary_breaks=binary_breaks,
        source_breaks=source_breaks,
        bytecode_hits=bytecode_hits,
        source_hits=source_hits,
        shifted_count=shifted_count,
        removed_count=removed_count,
        missing_stage_count=missing_stages,
    )

    manifest = {
        "schema_version": "1.0.0",
        "run_id": args.run_id,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "upgrade": {
            "coordinate": args.target_coordinate,
            "from_version": args.from_version,
            "to_version": args.to_version,
        },
        "artifacts": artifacts,
        "metrics": {
            "build_status": build_status,
            "maven_returncode": build_data.get("returncode"),
            "jdk_home": build_data.get("jdk_home"),
            "deps_added": added_count,
            "deps_removed": removed_count,
            "deps_version_shifted": shifted_count,
            "japicmp_binary_incompatible": binary_breaks,
            "japicmp_source_incompatible": source_breaks,
            "modules_scanned": int(usage_data.get("modules_scanned", len(modules))),
            "modules_with_hits": len(impacted_modules),
            "bytecode_class_hits": bytecode_hits,
            "source_hits": source_hits,
        },
        "impacted_modules": impacted_modules,
        "decision": {
            "verdict": verdict,
            "reasons": reasons,
            "next_agent": (
                "human_escalation"
                if verdict == "BLOCK" and build_status != "PASS"
                else "remediation_strategist"
                if verdict != "PASS"
                else "pr_packager"
            ),
        },
    }

    rendered = json.dumps(manifest, indent=2) + "\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(rendered, encoding="utf-8")
    print(f"OK: {args.output} | verdict={verdict} | impacted_modules={len(impacted_modules)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())