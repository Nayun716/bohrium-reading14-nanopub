#!/usr/bin/env python3
"""Synthetic CLI regressions for finalize_nanopubs.py; no formal cases or model calls."""
import argparse
import copy
import json
import os
import platform
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

SCRIPT = Path(__file__).with_name("finalize_nanopubs.py")
QUOTE = "In the synthetic corpus, Method S reduced error from 8.0% to 5.0% under the frozen-baseline condition."


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def fixture(root):
    case = {
        "case_id": "synthetic-case",
        "output_contract": {
            "type": "object",
            "properties": {
                "assertions": {"type": "array"},
                "answer": {"type": "string"},
                "payload": {
                    "type": "object",
                    "properties": {"translation": {"type": "string"}},
                    "required": ["translation"],
                    "additionalProperties": False,
                },
            },
            "required": ["assertions", "answer", "payload"],
            "additionalProperties": False,
        },
    }
    index = {
        "schema_version": "evidence-index/v1",
        "case_id": "synthetic-case",
        "documents": [{
            "paper_id": "src_synthetic",
            "title": "Synthetic Nanopublication Study",
            "authors": [{"name": "A. Example", "raw_text": "A. Example", "orcid": None, "affiliation": None}],
            "year": None,
            "version": {"label": None, "type": None, "date": None},
            "identifiers": {"doi": None, "arxiv": None, "pmid": None, "orcid": []},
            "data_sources": [],
            "provenance": {"artifact": "document_synthetic.json", "source_pdf": "synthetic.pdf", "sha256": None, "metadata_method": "Synthetic fixture"},
            "uncertainty": [{"what": "source.year", "why": "Not reported in the synthetic fixture."}],
            "blocks": [{
                "block_id": "p1_b004", "page": 1, "text": QUOTE,
                "bbox": [50.0, 150.0, 545.0, 175.0], "artifact": "document_synthetic.json",
                "source_tool": "synthetic-example", "table_id": None,
                "matrix": [["Metric", "Before", "After"], ["Error", "8.0%", "5.0%"]],
            }],
        }],
    }
    draft = {
        "case_id": "synthetic-case",
        "assertions": [{
            "statement": "Method S reduced error from 8.0% to 5.0% under the frozen-baseline condition in the synthetic corpus.",
            "subject": {"text": "Method S", "type": None, "identifier": None},
            "predicate": "reduces",
            "object": {"text": "error from 8.0% to 5.0%", "type": None, "identifier": None},
            "qualifiers": {"conditions": ["frozen-baseline condition"], "scope": "synthetic corpus", "modality": None, "polarity": "positive", "temporality": None},
            "evidence_type": "direct",
            "evidence": [{"block_id": "p1_b004", "quote": QUOTE}],
            "inference_chain": [],
        }],
    }
    result = {
        "case_id": "synthetic-case", "assertions": [], "answer": "Synthetic direct answer",
        "payload": {"translation": "合成译文"}, "status": "partial", "status_reason": "Awaiting finalization",
        "input": {"pdf_paths": ["synthetic.pdf"]}, "document": {"title": "Synthetic Nanopublication Study"},
        "sources": [], "uncertainty": [], "conflicts": [], "field_notes": {},
        "change_records": [], "metrics": {}, "artifacts": {},
    }
    write(root / "case.json", case)
    write(root / "index.json", index)
    write(root / "draft.json", draft)
    write(root / "result.json", result)
    return case, index, draft, result


def invoke(root, draft, result):
    write(root / "draft.json", draft)
    write(root / "result.json", result)
    command = [sys.executable, str(SCRIPT), "--case", str(root / "case.json"), "--index", str(root / "index.json"),
               "--draft", str(root / "draft.json"), "--result", str(root / "result.json"), "--output", str(root)]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    return subprocess.run(command, capture_output=True, text=True, env=env, timeout=30)


def load(root, name):
    return json.loads((root / name).read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    tests = []

    def register(name):
        return lambda function: tests.append((name, function)) or function

    @register("positive_contract_preservation_and_trig")
    def positive(root):
        _, _, draft, result = fixture(root)
        completed = invoke(root, draft, result)
        assert completed.returncode == 0, (completed.stdout, completed.stderr)
        final = load(root, "result.json")
        assert final["answer"] == result["answer"] and final["payload"] == result["payload"]
        assert final["status"] == "success" and len(final["assertions"]) == 1
        assertion = final["assertions"][0]
        assert assertion["subject"]["type"] is None and assertion["source"]["title"] == "Synthetic Nanopublication Study"
        assert assertion["evidence"][0]["page"] == 1 and assertion["evidence"][0]["bbox"] == [50.0, 150.0, 545.0, 175.0]
        assert assertion["relation_uri"].endswith("/reduces") and isinstance(assertion["confidence_basis"], list)
        trig = (root / "nanopubs.trig").read_text(encoding="utf-8")
        assert trig.count("a np:Nanopublication") == 1
        assert all(token in trig for token in ("http://www.nanopub.org/ns#", "#Head", "#Assertion", "#Provenance", "#PublicationInfo"))
        verification = load(root, "verification.json")
        assert verification["valid"] and not verification["contract_errors"]

    @register("quote_mismatch_withheld_and_direct_fields_preserved")
    def quote_mismatch(root):
        _, _, draft, result = fixture(root)
        draft["assertions"][0]["evidence"][0]["quote"] = "Method S reduced error to 90.0%."
        completed = invoke(root, draft, result)
        assert completed.returncode == 1
        verification = load(root, "verification.json")
        assert verification["assertion_flag_counts"]["quote_mismatch"] == 1
        assert load(root, "result.json")["answer"] == result["answer"]
        assert load(root, "result.json")["status"] == "partial"
        assert "a np:Nanopublication" not in (root / "nanopubs.trig").read_text(encoding="utf-8")

    @register("indirect_without_chain_withheld")
    def indirect(root):
        _, _, draft, result = fixture(root)
        draft["assertions"][0]["evidence_type"] = "indirect"
        completed = invoke(root, draft, result)
        assert completed.returncode == 1
        assert load(root, "verification.json")["assertion_flag_counts"]["indirect_without_chain"] == 1

    @register("invalid_table_cell_withheld")
    def invalid_cell(root):
        _, _, draft, result = fixture(root)
        draft["assertions"][0]["evidence"][0]["cell"] = {"row": 9, "col": 1}
        completed = invoke(root, draft, result)
        assert completed.returncode == 1
        assert load(root, "verification.json")["assertion_flag_counts"]["unverified_cell"] == 1

    @register("missing_original_answer_is_contract_error")
    def missing_answer(root):
        _, _, draft, result = fixture(root)
        del result["answer"]
        completed = invoke(root, draft, result)
        assert completed.returncode == 1
        verification = load(root, "verification.json")
        assert any("/answer" in error for error in verification["contract_errors"])
        assert load(root, "result.json")["status"] == "partial"

    @register("empty_original_answer_requires_explanation")
    def empty_answer(root):
        _, _, draft, result = fixture(root)
        result["answer"] = ""
        completed = invoke(root, draft, result)
        assert completed.returncode == 1
        assert any("empty required field" in error for error in load(root, "verification.json")["contract_errors"])
        assert load(root, "result.json")["status"] == "partial"

    @register("zero_assertions_is_not_success")
    def zero_assertions(root):
        _, _, draft, result = fixture(root)
        draft["assertions"] = []
        completed = invoke(root, draft, result)
        assert completed.returncode == 1
        assert any("no Nanopublication assertions" in error for error in load(root, "verification.json")["contract_errors"])
        assert load(root, "result.json")["status"] == "partial"

    passed, failed = [], []
    for name, function in tests:
        try:
            with tempfile.TemporaryDirectory(prefix="focused-nanopub-test-") as directory:
                function(Path(directory))
            passed.append(name)
        except Exception as error:
            failed.append({"test": name, "error": f"{type(error).__name__}: {error}", "traceback": traceback.format_exc()})
    report = {
        "valid": not failed,
        "python": platform.python_version(),
        "passed": passed,
        "failed": failed,
        "data": "Synthetic fixtures only; no formal cases, model calls, or platform score claims.",
        "interpretation": "Hard integrity and serialization regressions, not semantic accuracy or fixed-case effectiveness.",
    }
    if args.output:
        write(args.output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
