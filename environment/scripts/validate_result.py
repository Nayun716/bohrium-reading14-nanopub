#!/usr/bin/env python3
"""Validate result.json against the actual case contract; no third-party packages."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from case_io import load_json, validate_result, write_json


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--report", type=Path, help="Optional path for the JSON validation report.")
    args = parser.parse_args()
    case = load_json(args.case)
    result = load_json(args.result)
    errors, warnings = validate_result(case, result)
    task_record = result.get("artifacts", {}).get("task_completion") if isinstance(result.get("artifacts"), dict) else None
    task_complete = task_record.get("complete") if isinstance(task_record, dict) and isinstance(task_record.get("complete"), bool) else None
    report = {"valid": not errors, "contract_valid": not errors,
              "scope": "Contract structure only; verification.json is authoritative for task evidence, assertion quality and TriG equality.",
              "result_status": result.get("status"), "task_complete": task_complete,
              "errors": errors, "warnings": warnings,
              "result": str(Path(args.result)), "case": str(Path(args.case))}
    if args.report:
        write_json(args.report, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
