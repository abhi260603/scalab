#!/usr/bin/env python3
"""Convert japicmp XML into a JSON summary and a removed_symbols.txt list."""

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def is_incompatible(elem: ET.Element) -> tuple[bool, bool, str]:
    bin_ok = elem.attrib.get("binaryCompatible", "true").lower() == "true"
    src_ok = elem.attrib.get("sourceCompatible", "true").lower() == "true"
    change_status = elem.attrib.get("changeStatus", "").upper()

    changes: list[str] = []
    for cc in elem.findall("./compatibilityChanges/compatibilityChange"):
        name = cc.attrib.get("source") or (cc.text or "").strip()
        if name:
            changes.append(name)
        if cc.attrib.get("binaryCompatible", "true").lower() == "false":
            bin_ok = False
        if cc.attrib.get("sourceCompatible", "true").lower() == "false":
            src_ok = False

    return (not bin_ok), (not src_ok), change_status or ",".join(changes)


def extract_findings(root: ET.Element) -> list[dict]:
    findings: list[dict] = []

    for cls_el in root.iter("class"):
        fqcn = cls_el.attrib.get("fullyQualifiedName") or cls_el.attrib.get("name", "")
        cls_bin_break, cls_src_break, cls_status = is_incompatible(cls_el)
        if cls_bin_break or cls_src_break or cls_status == "REMOVED":
            findings.append(
                {
                    "kind": "class",
                    "class": fqcn,
                    "symbol": fqcn,
                    "status": cls_status or "MODIFIED",
                    "binary_incompatible": cls_bin_break,
                    "source_incompatible": cls_src_break,
                }
            )

        for section, kind in (("methods", "method"), ("constructors", "constructor"), ("fields", "field")):
            container = cls_el.find(section)
            if container is None:
                continue
            for member in container:
                m_bin_break, m_src_break, m_status = is_incompatible(member)
                if not (m_bin_break or m_src_break or m_status == "REMOVED"):
                    continue
                name = member.attrib.get("name", "")
                desc = member.attrib.get("descriptor") or member.attrib.get("type", "")
                params = [
                    p.attrib.get("type", "")
                    for p in member.findall("./parameters/parameter")
                ]
                sig = f"{name}({', '.join(params)})" if kind != "field" else name
                findings.append(
                    {
                        "kind": kind,
                        "class": fqcn,
                        "name": name,
                        "signature": sig,
                        "descriptor": desc,
                        "symbol": f"{fqcn}.{sig}".strip("."),
                        "status": m_status or "MODIFIED",
                        "binary_incompatible": m_bin_break,
                        "source_incompatible": m_src_break,
                    }
                )

    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse japicmp XML into JSON and symbol list.")
    parser.add_argument("xml_path", type=Path)
    parser.add_argument("--json-out", type=Path, default=Path("api-diff/japicmp-summary.json"))
    parser.add_argument("--symbols-out", type=Path, default=Path("api-diff/removed_symbols.txt"))
    parser.add_argument("--binary-only", action="store_true")
    args = parser.parse_args()

    if not args.xml_path.is_file():
        print(f"ERROR: XML not found: {args.xml_path}", file=sys.stderr)
        return 2

    tree = ET.parse(args.xml_path)
    root = tree.getroot()
    findings = extract_findings(root)

    if args.binary_only:
        findings = [f for f in findings if f["binary_incompatible"]]

    binary_breaks = [f for f in findings if f["binary_incompatible"]]
    source_breaks = [f for f in findings if f["source_incompatible"]]

    summary = {
        "source_xml": str(args.xml_path),
        "counts": {
            "total_breaking": len(findings),
            "binary_incompatible": len(binary_breaks),
            "source_incompatible": len(source_breaks),
            "classes": sum(1 for f in findings if f["kind"] == "class"),
            "methods_and_ctors": sum(1 for f in findings if f["kind"] in {"method", "constructor"}),
            "fields": sum(1 for f in findings if f["kind"] == "field"),
        },
        "top_classes": sorted({f["class"] for f in binary_breaks})[:50],
        "findings": findings,
    }

    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    # Export unique class + method names for intersect-usage.py
    symbol_lines: list[str] = []
    seen: set[str] = set()
    for f in findings:
        if f["kind"] == "class":
            entry = f"public class {f['class']}"
        elif f["kind"] == "field":
            entry = f"{f['class']}.{f['name']}"
        else:
            entry = f"{f['name']}("
        if entry not in seen:
            seen.add(entry)
            symbol_lines.append(entry)

    args.symbols_out.parent.mkdir(parents=True, exist_ok=True)
    args.symbols_out.write_text("\n".join(symbol_lines) + ("\n" if symbol_lines else ""), encoding="utf-8")

    print(
        f"OK | total={summary['counts']['total_breaking']} "
        f"binary={summary['counts']['binary_incompatible']} "
        f"source={summary['counts']['source_incompatible']} "
        f"-> {args.json_out}, {args.symbols_out}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())