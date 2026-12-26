#!/usr/bin/env python3
"""Validate SCA stage JSON artifacts before building run_manifest.json."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

try:
    import jsonschema  # type: ignore[import-not-found]
except ImportError:
    jsonschema = None


@dataclass(frozen=True)
class ValidationErrorDetail:
    stage: str
    path: str
    message: str


STAGE_SCHEMAS: dict[str, dict[str, Any]] = {
    "build": {
        "type": "object",
        "required": ["status", "returncode"],
        "properties": {
            "status": {"type": "string", "enum": ["PASS", "FAIL"]},
            "returncode": {"type": "integer"},
            "jdk_home": {"type": ["string", "null"]},
        },
    },
    "deps_diff": {
        "type": "object",
        "required": ["summary", "added", "removed", "version_shifted"],
        "properties": {
            "summary": {"type": "object"},
            "added": {"type": "array"},
            "removed": {"type": "array"},
            "version_shifted": {"type": "array"},
        },
    },
    "japicmp_summary": {
        "type": "object",
        "required": ["counts", "findings"],
        "properties": {
            "counts": {"type": "object"},
            "findings": {"type": "array"},
        },
    },
    "usage_intersection": {
        "type": "object",
        "required": ["modules"],
        "properties": {
            "modules": {"type": "array"},
        },
    },
}


def _is_int_strict(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def validate_stage_stdlib(stage: str, payload: Any) -> list[ValidationErrorDetail]:
    errors: list[ValidationErrorDetail] = []
    schema = STAGE_SCHEMAS.get(stage)
    if schema is None:
        return [ValidationErrorDetail(stage, "$", f"Unknown stage '{stage}'.")]

    if not isinstance(payload, dict):
        return [ValidationErrorDetail(stage, "$", f"Expected JSON object, got {type(payload).__name__}.")]

    for req in schema["required"]:
        if req not in payload:
            errors.append(ValidationErrorDetail(stage, f"$.{req}", "Missing required key."))

    if stage == "build":
        status = payload.get("status")
        if status is not None and status not in {"PASS", "FAIL"}:
            errors.append(ValidationErrorDetail(stage, "$.status", f"Invalid status '{status}'."))
        rc = payload.get("returncode")
        if rc is not None and not _is_int_strict(rc):
            errors.append(ValidationErrorDetail(stage, "$.returncode", "Must be an integer."))

    elif stage == "deps_diff":
        for arr_key in ("added", "removed", "version_shifted"):
            if arr_key in payload and not isinstance(payload[arr_key], list):
                errors.append(ValidationErrorDetail(stage, f"$.{arr_key}", "Must be a list."))
        summary = payload.get("summary")
        if summary is not None and not isinstance(summary, dict):
            errors.append(ValidationErrorDetail(stage, "$.summary", "Must be an object."))
        elif isinstance(summary, dict):
            for cnt_key in ("added_count", "removed_count", "version_shifted_count"):
                if cnt_key in summary and (not _is_int_strict(summary[cnt_key]) or summary[cnt_key] < 0):
                    errors.append(
                        ValidationErrorDetail(stage, f"$.summary.{cnt_key}", "Must be a non-negative integer.")
                    )

    elif stage == "japicmp_summary":
        if "findings" in payload and not isinstance(payload["findings"], list):
            errors.append(ValidationErrorDetail(stage, "$.findings", "Must be a list."))
        counts = payload.get("counts")
        if counts is not None and not isinstance(counts, dict):
            errors.append(ValidationErrorDetail(stage, "$.counts", "Must be an object."))
        elif isinstance(counts, dict):
            for cnt_key in ("total_breaking", "binary_incompatible", "source_incompatible"):
                if cnt_key in counts and (not _is_int_strict(counts[cnt_key]) or counts[cnt_key] < 0):
                    errors.append(
                        ValidationErrorDetail(stage, f"$.counts.{cnt_key}", "Must be a non-negative integer.")
                    )

    elif stage == "usage_intersection":
        modules = payload.get("modules")
        if modules is not None and not isinstance(modules, list):
            errors.append(ValidationErrorDetail(stage, "$.modules", "Must be a list."))
        elif isinstance(modules, list):
            for idx, mod in enumerate(modules):
                if not isinstance(mod, dict):
                    errors.append(ValidationErrorDetail(stage, f"$.modules[{idx}]", "Must be an object."))
                    continue
                for list_key in ("bytecode_class_hits", "source_class_hits", "source_member_hits"):
                    if list_key in mod and not isinstance(mod[list_key], list):
                        errors.append(
                            ValidationErrorDetail(
                                stage, f"$.modules[{idx}].{list_key}", "Must be a list."
                            )
                        )

    return errors


def validate_stage(stage: str, payload: Any, use_jsonschema: bool = False) -> list[ValidationErrorDetail]:
    stdlib_errors = validate_stage_stdlib(stage, payload)
    if stdlib_errors or not use_jsonschema or jsonschema is None:
        return stdlib_errors

    schema = STAGE_SCHEMAS[stage]
    validator = jsonschema.Draft202012Validator(schema)
    return [
        ValidationErrorDetail(
            stage=stage,
            path="$." + ".".join(str(p) for p in err.path) if err.path else "$",
            message=err.message,
        )
        for err in validator.iter_errors(payload)
    ]