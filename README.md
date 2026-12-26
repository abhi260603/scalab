# Deterministic Multi-Agent SCA Remediation Pipeline

This README documents the theoretical architecture and operational contract for a Maven multi-module Software Composition Analysis (SCA) remediation system. The Python utilities discussed during design (`run_maven_build.py`, `diff-deps-list.py`, `japicmp.py`, `parse-japicmp-xml.py`, `intersect-usage.py`, `build-run-manifest.py`, `validate-stage-outputs.py`, and `verify-module-alignment.py`) serve as **reference helpers** to be incorporated into your project's runner, CI pipeline, and agent orchestration layer.

## Core Design Principles

1. **Static linkage over opaque orchestration:** Use `japicmp` (bytecode and API compatibility via Javassist) and per-module symbol intersection as authoritative signals; reserve LLMs/agents for routing, patch synthesis, and escalation.
2. **Per-state classpath isolation:** Resolve old and new dependency graphs independently from `~/.m2/repository` (or a per-run local repo) so old and new transitive JARs do not mix in one classpath.
3. **Clean-repo execution:** Apply candidate version bumps, run Maven builds, and scan `target/classes` inside an ephemeral detached `git worktree`, storing audit artifacts in a separate per-run directory.
4. **Fail-closed gating:** Reject malformed stage JSONs, unaligned reactor module sets, or missing required artifacts before emitting a `PASS` verdict.

## Theoretical End-to-End Flow

```text
[0. Workspace & Snapshot]
  Create detached git worktree (main checkout stays clean)
         |
         v
  Resolve baseline dependency:list -> old-list.txt
         |
         v
[1. Candidate Bump & Build Gate]
  Apply candidate version bump in worktree POM(s)
         |
         v
  Isolated Maven build (--mvn, --jdk-home, target/classes)
         |
         +---- Build Fail ----> [BLOCK -> Human Escalation]
         |
         v
  Resolve post-bump dependency:list -> new-list.txt
         |
         v
[2. Drift, API & Linkage Analysis]
  Diff old-list.txt vs new-list.txt (added, removed, version_shifted)
         |
         v
  Run japicmp with per-state ~/.m2 classpaths -> japicmp.xml
         |
         v
  Normalize XML -> japicmp-summary.json & removed_symbols.txt
         |
         v
  Intersect breaking symbols vs module target/classes & sources -> usage-intersection.json
         |
         v
[3. Deterministic Consolidation]
  Validate schemas & digests + reactor/usage module alignment
         |
         v
  Emit run_manifest.json (PASS / WARN_REVIEW / BLOCK)
         |
         +---- PASS --------> [PR Packager]
         +---- WARN_REVIEW -> [Remediation Strategist: BOM pins, exclusions, code edits]
         +---- BLOCK -------> [Human Escalation]
```

## Validation Hierarchy & Gates

| Gate | Signal | Purpose | Failure / Escalation Behavior |
| :--- | :--- | :--- | :--- |
| **Build Gate** | Isolated Maven build status + exit code | Confirms reactor compiles and populates `target/classes` | `BLOCK` -> `human_escalation` |
| **Gate 1: Bytecode Floor** | Class file major/minor version check | Catches `UnsupportedClassVersionError` before deep diffs | `BLOCK` before auto-merge |
| **Gate 2: API / Binary Diff** | `japicmp` XML (`binaryCompatible`, `sourceCompatible`) | Detects removed/changed members, inheritance shifts, constants | Feeds `WARN_REVIEW` / `BLOCK` scoring |
| **Gate 3: Usage Intersection** | Breaking descriptors vs. module `target/classes` / sources | Separates theoretical API churn from actual linkage risk | Scopes `impacted_modules` for remediation |
| **Gate 4: Convergence & Drift** | `dependency:list` delta + enforcer/convergence checks | Surfaces transitive version shifts and BOM conflicts | Flags `remediation_strategist` |
| **Integrity Gate** | Schema validation, SHA-256 digests, module alignment | Prevents silent partial scans or malformed stage JSONs | Rejects manifest generation (`BLOCK`) |

## Reference Helper Mapping

| Reference Helper | Responsibility in Your Project | Primary Input -> Output |
| :--- | :--- | :--- |
| `run_maven_build.py` | Runs Maven with explicit toolchain paths and captures logs | Worktree path + goals -> `build_report.json` |
| `diff-deps-list.py` | Computes transitive additions, removals, and version shifts | `old-list.txt`, `new-list.txt` -> `deps-diff.json` |
| `japicmp.py` | Maps resolved coordinates to `~/.m2` classpaths and invokes `japicmp` | Old/new JARs + lists -> `japicmp.xml` |
| `parse-japicmp-xml.py` | Filters breaking entries into machine-readable summaries | `japicmp.xml` -> `japicmp-summary.json`, `removed_symbols.txt` |
| `intersect-usage.py` | Matches breaking symbols against module bytecode/source | Symbols + worktree -> `usage-intersection.json` |
| `validate-stage-outputs.py` | Enforces strict stage JSON types (including boolean-vs-int checks) | Stage payloads -> validation errors |
| `verify-module-alignment.py` | Verifies scanned modules match Maven reactor modules | `usage-intersection.json` + reactor -> alignment report |
| `build-run-manifest.py` | Computes digests, metrics, verdict, and next-agent route | Stage JSONs -> `run_manifest.json` |

## Orchestrator Contract (`run_manifest.json`)

- **`upgrade`**: Target coordinate, `from_version`, `to_version`.
- **`artifacts`**: Path, presence state (`PRESENT`, `MISSING`, `PARTIAL`, `NOT_PROVIDED`), and SHA-256 digest per stage.
- **`metrics`**: Build status/returncode, dependency delta counts, `japicmp` break counts, scanned/impacted module counts, bytecode/source hit counts.
- **`impacted_modules`**: Normalized Maven module identifiers requiring targeted inspection or `-pl` edits.
- **`decision`**: Deterministic `verdict` (`PASS`, `WARN_REVIEW`, `BLOCK`), human-readable `reasons`, and `next_agent` (`pr_packager`, `remediation_strategist`, `human_escalation`).

## Incorporating Into Your Repo

1. **Vendor and adapt helpers:** Move the reference scripts into your runner package (for example, `tools/sca/`) and align CLI flags and paths with your repository conventions.
2. **Add non-bytecode checks where needed:** Supplement `japicmp` with `META-INF/services` and framework descriptor diffs for runtime wiring.
3. **Enforce worktree cleanup:** Run `git worktree remove --force` and `git worktree prune` in a `trap` or `finally` hook, and archive `run_manifest.json` as a CI artifact.
4. **Define strategist policies:** Specify when `remediation_strategist` may auto-align `<dependencyManagement>` or BOM pins versus when linkage deadlocks require `human_escalation`.