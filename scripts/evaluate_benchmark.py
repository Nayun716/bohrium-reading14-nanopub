#!/usr/bin/env python3
"""Compare evidence-bound assertion conditions; never estimates platform scores."""
from __future__ import annotations

import argparse
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from case_io import load_json, validate_result, write_json
from nanopub_pipeline import (
    RELATIONS, audit_assertions, evidence_lookup_from_pool, normalize_entity,
)

RATE_KEYS = (
    "atomic_rate", "evidence_sufficient_rate", "evidence_minimal_rate",
    "anchor_resolvable_rate", "fields_complete_rate", "controlled_relation_rate",
)


def assertions_of(result: dict[str, Any]) -> list[dict[str, Any]]:
    value = result.get("assertions", result.get("nanopublications", result.get("nanopubs", [])))
    if isinstance(value, dict):
        value = value.get("assertions", [])
    return value if isinstance(value, list) else []


def normalize_for_audit(record: dict[str, Any]) -> dict[str, Any]:
    """Canonicalize equivalent subject/object notation without supplying missing evidence."""
    item = deepcopy(record)
    item["subject"] = normalize_entity(item.get("subject"))
    item["object"] = normalize_entity(item.get("object"))
    item.setdefault("statement", item.get("assertion", ""))
    item.setdefault("predicate", item.get("relation"))
    item.setdefault("evidence", [])
    item.setdefault("evidence_type", "direct" if item["evidence"] else "unsupported")
    item.setdefault("source", {})
    item.setdefault("qualifiers", {})
    item.setdefault("inference_chain", [])
    item.setdefault("assertion_id", "missing_assertion_id")
    return item


def audit_condition(result: dict[str, Any], lookup: dict[str, dict[str, Any]], case: dict[str, Any]) -> dict[str, Any]:
    original = assertions_of(result)
    normalized = [normalize_for_audit(item) for item in original if isinstance(item, dict)]
    quality = audit_assertions(normalized, lookup, case)
    errors, warnings = validate_result(case, result)
    confidence_values = [item.get("confidence") for item in original]
    numeric_confidences = [value for value in confidence_values if isinstance(value, (int, float)) and not isinstance(value, bool)]
    qualifier_checks = 0
    qualifier_preserved = 0
    for item in normalized:
        basis = item.get("confidence_basis")
        if isinstance(basis, list):
            for check in basis:
                if isinstance(check, dict) and check.get("criterion") == "qualifier_preservation":
                    qualifier_checks += 1
                    qualifier_preserved += bool(check.get("passed"))
    evidence_fragments = [fragment for assertion in normalized for fragment in assertion.get("evidence", [])]
    exact_quoted = sum(fragment.get("quote_verification") == "raw_substring_after_layout_normalization" for fragment in evidence_fragments)
    source_complete = sum(
        all(key in assertion.get("source", {}) for key in ("title", "authors", "year", "version", "identifiers"))
        for assertion in normalized
    )
    stable_ids = sum("assertion_id_mismatch" not in flags for flags in (set(item.get("review_flags", [])) for item in normalized))
    return {
        "n_assertions": len(normalized),
        **{key: quality[key] for key in RATE_KEYS},
        "flag_counts": {
            flag: sum(flag in assertion.get("review_flags", []) for assertion in normalized)
            for flag in sorted({flag for assertion in normalized for flag in assertion.get("review_flags", [])})
        },
        "qualifier_preservation": {
            "checked": qualifier_checks, "preserved": qualifier_preserved,
            "rate": qualifier_preserved / qualifier_checks if qualifier_checks else None,
            "note": "Available only where a structured machine-check basis exists; no such basis is inferred for free-text confidence."
        },
        "quote_verification": {"fragments": len(evidence_fragments), "exact_normalized_substring": exact_quoted},
        "source_metadata_key_coverage": source_complete / max(1, len(normalized)),
        "deterministic_content_id_rate": stable_ids / max(1, len(normalized)),
        "duplicate_statement_groups": len(quality.get("duplicates", {})),
        "contract": {"valid": not errors, "errors": errors, "warnings": warnings},
        "model_requests": result.get("metrics", {}).get("model_requests"),
        "elapsed_s": result.get("metrics", {}).get("elapsed_s"),
        "confidence_scale": "numeric observed; not converted to categorical evidence-alignment confidence" if numeric_confidences else "categorical or missing; inspect source output",
        "semantic_accuracy": "not measured by mechanical audit",
    }


def semantic_annotations(path: Path | None) -> dict[str, Any]:
    if not path:
        return {"measured": False, "reason": "No independent manual annotation file was supplied."}
    payload = load_json(path)
    entries = payload.get("annotations", payload) if isinstance(payload, dict) else payload
    output: dict[str, Any] = {"measured": bool(entries), "by_condition": {}}
    for condition in ("baseline", "skill"):
        subset = [item for item in entries if item.get("condition") == condition]
        criteria = ("faithful_to_source", "evidence_supports", "direction_correct")
        evaluable = [item for item in subset if all(isinstance(item.get(key), bool) for key in criteria)]
        passed = sum(all(item[key] for key in criteria) for item in evaluable)
        output["by_condition"][condition] = {
            "annotated": len(subset), "evaluable": len(evaluable), "passed_all_three": passed,
            "rate": passed / len(evaluable) if evaluable else None,
            "selection": payload.get("selection") if isinstance(payload, dict) else None,
        }
    return output


def delta(skill: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    output = {}
    for key in RATE_KEYS + ("source_metadata_key_coverage", "deterministic_content_id_rate"):
        output[key] = skill[key] - baseline[key]
    output["n_assertions"] = skill["n_assertions"] - baseline["n_assertions"]
    output["interpretation"] = "Positive differences are observed mechanical differences, not platform score estimates or independent semantic accuracy."
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--batches", required=True, help="Shared batch directory used for candidate/anchor verification.")
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--skill", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--annotations", type=Path)
    args = parser.parse_args()
    case = load_json(args.case)
    baseline_result = load_json(args.baseline)
    skill_result = load_json(args.skill)
    lookup = evidence_lookup_from_pool(Path(args.batches))
    baseline = audit_condition(baseline_result, lookup, case)
    skill = audit_condition(skill_result, lookup, case)
    report = {
        "experiment": "Development-only public-paper comparison; not a platform benchmark, fixed-case answer, or formal score.",
        "case_id": case.get("case_id"),
        "fairness": {
            "same_candidate_batches": str(Path(args.batches)),
            "same_evidence_pool": True,
            "same_parent_model_and_file_tools": True,
            "baseline_isolated_from_skill": True,
            "skill_isolated_from_baseline": True,
            "limitation": "Each condition was run once; no variance or independent model-provider instrumentation is claimed."
        },
        "baseline": baseline, "skill": skill, "delta_skill_minus_baseline": delta(skill, baseline),
        "semantic_annotations": semantic_annotations(args.annotations),
        "adverse_and_unmeasured": [
            "Both conditions processed the same nine development candidates, not the complete paper; excluded segments remain outside this comparison.",
            "Mechanical atomicity and entity/qualifier checks can produce false positives and false negatives; they are not scientific truth scores.",
            "The baseline used free-form relation labels and numeric confidence; the Skill uses a controlled vocabulary and categorical evidence-alignment confidence. Numeric confidence was not converted.",
            "Model-request counts and end-to-end time are reported only where the condition actually measured them; null values preclude an efficiency claim.",
            "One run per condition does not estimate variance. No platform fixed case or hidden whiteboard was accessed."
        ]
    }
    write_json(args.output, report)
    print(json.dumps({"output": args.output, "baseline_assertions": baseline["n_assertions"], "skill_assertions": skill["n_assertions"],
                      "delta": report["delta_skill_minus_baseline"],
                      "baseline_model_requests": baseline["model_requests"], "skill_model_requests": skill["model_requests"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
