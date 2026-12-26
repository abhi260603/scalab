#!/usr/bin/env python3
"""Intersect removed_symbols.txt with an already-built multi-module Maven repo."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

CLASS_DECL_RE = re.compile(
    r"^(?:public|protected)\s+(?:abstract\s+|final\s+|static\s+)*"
    r"(?:class|interface|enum|record|@interface)\s+([A-Za-z0-9_.$]+)"
)
MEMBER_NAME_RE = re.compile(r"([A-Za-z0-9_.$]+)\s*\(")
SKIP_DIRS = {".git", "node_modules", ".idea", ".vscode"}


def resolve_javap(jdk_home: Path | None) -> str:
    if jdk_home is not None:
        for candidate in (jdk_home / "bin/javap.exe", jdk_home / "bin/javap"):
            if candidate.is_file():
                return str(candidate)
    return "javap"


def discover_modules(repo_root: Path) -> list[Path]:
    modules: list[Path] = []
    for pom in repo_root.rglob("pom.xml"):
        if any(part in SKIP_DIRS for part in pom.parts):
            continue
        mod_dir = pom.parent
        if (mod_dir / "src").exists() or (mod_dir / "target").exists():
            modules.append(mod_dir)
    return sorted(set(modules))


def parse_removed_targets(removed_path: Path) -> tuple[set[str], set[str]]:
    classes: set[str] = set()
    members: set[str] = set()
    for line in removed_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        m_cls = CLASS_DECL_RE.match(s)
        if m_cls:
            classes.add(m_cls.group(1))
            classes.add(m_cls.group(1).split(".")[-1])
            continue
        m_mem = MEMBER_NAME_RE.search(s)
        if m_mem:
            members.add(m_mem.group(1).split(".")[-1])
    return classes, members


def scan_compiled_classes(javap_bin: str, classes_dirs: list[Path]) -> set[str]:
    class_files = [str(p) for d in classes_dirs if d.exists() for p in d.rglob("*.class")]
    if not class_files:
        return set()
    tokens: set[str] = set()
    chunk_size = 200
    for i in range(0, len(class_files), chunk_size):
        proc = subprocess.run(
            [javap_bin, "-v", *class_files[i : i + chunk_size]],
            capture_output=True,
            text=True,
            check=False,
        )
        for line in proc.stdout.splitlines():
            if "Utf8" in line or "Class " in line or "NameAndType" in line:
                for m in re.findall(r"[A-Za-z0-9_$/]+", line):
                    tokens.add(m.replace("/", "."))
    return tokens


def scan_sources(src_dirs: list[Path]) -> str:
    parts: list[str] = []
    for d in src_dirs:
        if not d.exists():
            continue
        for p in d.rglob("*.java"):
            parts.append(p.read_text(encoding="utf-8", errors="ignore"))
    return "\n".join(parts)


def main() -> int:
    parser = argparse.ArgumentParser(description="Multi-module usage intersection.")
    parser.add_argument("removed_symbols", type=Path)
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--jdk-home", type=Path, default=None, help="JDK dir to locate javap")
    parser.add_argument("--include-tests", action="store_true")
    parser.add_argument("--source-only", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    repo_root = args.repo_root.resolve()
    javap_bin = resolve_javap(args.jdk_home)
    removed_classes, removed_members = parse_removed_targets(args.removed_symbols)
    modules = discover_modules(repo_root)
    module_reports = []

    for mod in modules:
        rel_mod = str(mod.relative_to(repo_root)) or "."
        src_dirs = [mod / "src/main/java"]
        classes_dirs = [mod / "target/classes"]
        if args.include_tests:
            src_dirs.append(mod / "src/test/java")
            classes_dirs.append(mod / "target/test-classes")

        source_blob = scan_sources(src_dirs)
        bytecode_tokens = (
            set() if args.source_only else scan_compiled_classes(javap_bin, classes_dirs)
        )

        bytecode_hits = sorted(c for c in removed_classes if c in bytecode_tokens)
        source_class_hits = sorted(
            c for c in removed_classes if re.search(rf"\b{re.escape(c.split('.')[-1])}\b", source_blob)
        )
        source_member_hits = sorted(
            m for m in removed_members if re.search(rf"\b{re.escape(m)}\b", source_blob)
        )

        has_classes = (mod / "target/classes").exists()
        if any((bytecode_hits, source_class_hits, source_member_hits)) or has_classes:
            module_reports.append(
                {
                    "module": rel_mod,
                    "bytecode_class_hits": bytecode_hits,
                    "source_class_hits": source_class_hits,
                    "source_member_hits": source_member_hits,
                    "verified_bytecode": not args.source_only and has_classes,
                }
            )

    summary = {
        "repo_root": str(repo_root),
        "javap": javap_bin,
        "modules_scanned": len(module_reports),
        "modules_with_hits": sum(
            1
            for r in module_reports
            if (r["bytecode_class_hits"] or r["source_class_hits"] or r["source_member_hits"])
        ),
        "modules": module_reports,
    }

    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f"Modules scanned: {summary['modules_scanned']} | "
            f"With hits: {summary['modules_with_hits']} | javap: {javap_bin}"
        )
        for r in module_reports:
            b = len(r["bytecode_class_hits"])
            sc = len(r["source_class_hits"])
            sm = len(r["source_member_hits"])
            if b or sc or sm:
                tag = "BYTECODE+SRC" if r["verified_bytecode"] else "SRC-ONLY"
                print(f"  [{tag}] {r['module']}: bytecode={b}, src-class={sc}, src-member={sm}")
    return 0


if __name__ == "__main__":
    sys.exit(main())