#!/usr/bin/env python3
"""Self-contained synthetic regression tests for the PDF evidence Skill."""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import traceback
from copy import deepcopy
from pathlib import Path

import pymupdf as fitz

from case_io import initial_result, load_json, utc_now, validate_result, write_json
import pdf_evidence as pe
import evaluate_benchmark as eb
import nanopub_pipeline as np

SCRIPT_DIR = Path(__file__).resolve().parent
PARSER = SCRIPT_DIR / "pdf_evidence.py"


def make_basic(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    for number in (1, 2):
        page = doc.new_page(width=595, height=842)
        page.insert_text((50, 30), f"SYNTHETIC JOURNAL {number}", fontsize=8)
        page.insert_text((520, 820), str(number), fontsize=8)
        if number == 1:
            page.insert_textbox(fitz.Rect(50, 55, 545, 105), "A Synthetic Two Column Study", fontsize=16, align=1)
            page.insert_text((50, 120), "Alice Example", fontsize=10)
            page.insert_text((50, 145), "Abstract", fontsize=12)
            page.insert_textbox(fitz.Rect(50, 160, 545, 205), "Synthetic evidence only; not a competition case.", fontsize=10)
            page.insert_text((50, 225), "1. Introduction", fontsize=12)
            page.insert_textbox(fitz.Rect(325, 235, 545, 760), "RIGHT_OMEGA follows the left column. " * 8, fontsize=10)
            page.insert_textbox(fitz.Rect(50, 255, 270, 760), "LEFT_ALPHA precedes the right column. " * 8, fontsize=10)
        else:
            page.insert_text((50, 60), "2. Results", fontsize=12)
            page.insert_text((50, 85), "Table 1. Synthetic measurements", fontsize=10)
            xs = [50, 180, 310]; ys = [100, 135, 170, 205]
            for x in xs:
                page.draw_line((x, ys[0]), (x, ys[-1]))
            for y in ys:
                page.draw_line((xs[0], y), (xs[-1], y))
            for r, row in enumerate((("Sample", "Value"), ("A", "1.0"), ("B", "2.0"))):
                for c, value in enumerate(row):
                    page.insert_text((xs[c] + 8, ys[r] + 22), value, fontsize=10)
            page.insert_text((50, 250), "References", fontsize=12)
            page.insert_text((50, 275), "[1] Synthetic reference", fontsize=9)
    doc.save(path)
    doc.close()


def make_complex(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(); page = doc.new_page(width=600, height=800)
    page.insert_text((50, 45), "Complex synthetic structure", fontsize=15)
    page.insert_text((50, 110), "1. Introduction", fontsize=12)
    page.insert_text((50, 185), "Table 1. Merged synthetic cells", fontsize=10)
    xs = [50, 180, 310, 440]; ys = [200, 235, 270, 305]
    for y in ys:
        page.draw_line((50, y), (440, y))
    for x in (50, 310, 440):
        page.draw_line((x, 200), (x, 305))
    page.draw_line((180, 235), (180, 305))
    for point, text in [((60, 222), "Merged header"), ((320, 222), "Value"),
                        ((60, 257), "A"), ((190, 257), "B"), ((320, 257), "1"),
                        ((60, 292), "C"), ((190, 292), "D"), ((320, 292), "2")]:
        page.insert_text(point, text, fontsize=10)
    page.insert_text((50, 360), "E = mc^2", fontsize=14)
    page.insert_text((250, 360), "(3)", fontsize=12)
    page.insert_text((50, 410), "References", fontsize=12)
    page.insert_text((50, 435), "[1] Synthetic reference", fontsize=9)
    doc.save(path); doc.close()


def make_scan(path: Path, mixed: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    plain = fitz.open(); page = plain.new_page(width=400, height=300)
    page.insert_text((45, 80), "SCANNED_SYNTHETIC evidence page", fontsize=18)
    page.insert_text((45, 120), "OCR must not invent missing text.", fontsize=12)
    pixmap = page.get_pixmap(dpi=150, alpha=False); plain.close()
    doc = fitz.open(); image_page = doc.new_page(width=400, height=300)
    image_page.insert_image(image_page.rect, stream=pixmap.tobytes("png"))
    if mixed:
        image_page.insert_text((10, 15), "RUNNING HEADER 12345", fontsize=8)
    doc.save(path); doc.close()


def run_parser(root: Path, name: str, case: dict, extra: list[str] | None = None) -> dict:
    input_dir = root / (name + "_input"); output = root / (name + "_output")
    input_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json"; task_path = input_dir / "task.md"
    write_json(case_path, case); task_path.write_text("Synthetic regression only.", encoding="utf-8")
    command = [sys.executable, str(PARSER), "--case", str(case_path), "--task", str(task_path),
               "--input-root", str(input_dir), "--output", str(output), "--work", str(root / (name + "_work"))]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    proc = subprocess.run(command + (extra or []), capture_output=True, text=True, env=env, timeout=90)
    assert proc.returncode == 0, (proc.returncode, proc.stdout, proc.stderr)
    return load_json(output / "result.json")


def document(result: dict) -> dict:
    return result["document"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Optional path for the actual JSON test report.")
    parser.add_argument("--temp-root", type=Path, help="Writable directory for synthetic fixtures; defaults to the system temporary directory.")
    args = parser.parse_args()
    tests = []
    def register(name):
        return lambda function: tests.append((name, function)) or function

    @register("contract_preservation_and_validation")
    def test_contract(root: Path) -> None:
        case = {"case_id": "c", "output_contract": {"properties": {"title": {"type": "string"}}, "type": "object"}}
        assert "title" in initial_result(case)
        direct = {"case_id": "c", "output_contract": {"properties": {"type": "string"}, "answer": {"type": "string"}, "uncertainty": {"type": "array"}}}
        result = initial_result(direct); assert set(("properties", "answer")) <= set(result)
        result.update(status="success", properties="kept", answer="ok", sources=[{"page": 1}])
        errors, _ = validate_result(direct, result); assert not errors, errors
        result["sources"] = None; errors, _ = validate_result(direct, result); assert errors
        result["sources"] = [{"page": None}]; errors, _ = validate_result(direct, result); assert errors
        result["sources"] = [{"page": 1}]; result["properties"] = ""; errors, _ = validate_result(direct, result); assert errors
        result["field_notes"] = {"properties": "Not present in the synthetic source."}
        errors, warnings = validate_result(direct, result); assert not errors and warnings
        extended = {"output_contract": {"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": "https://example.invalid/result.schema.json", "type": "object", "properties": {"title": {"$ref": "#/$defs/name"}}, "$defs": {"name": {"type": "string"}}}}
        assert initial_result(extended)["title"] == "" and "properties" not in initial_result(extended) and "$id" not in initial_result(extended)
        referenced = initial_result(extended); referenced.update(status="success", title=123, sources=[{"page": 1}])
        errors, _ = validate_result(extended, referenced); assert any("title" in error for error in errors), errors
        referenced["title"] = "valid title"; errors, _ = validate_result(extended, referenced); assert not errors, errors
        external = {"output_contract": {"type": "object", "properties": {"title": {"$ref": "https://example.invalid/name.json"}}}}
        bad_external = initial_result(external); bad_external.update(status="success", title="unverified", sources=[{"page": 1}])
        errors, _ = validate_result(external, bad_external); assert any("unsupported non-local" in error for error in errors), errors
        properties_only = {"output_contract": {"properties": {"type": "string"}}}
        assert initial_result(properties_only)["properties"] == ""
        typed = {"case_id": "typed", "output_contract": {"authors": {"type": "array", "items": {"type": "string"}}}}
        invalid = initial_result(typed); invalid.update(status="success", authors=[{"name": "not a string"}], sources=[{"page": 1}])
        errors, _ = validate_result(typed, invalid); assert any("authors[0]" in error for error in errors), errors
        nested = {"case_id": "nested", "output_contract": {"payload": {"type": "object", "properties": {"count": {"type": "integer"}}, "required": ["count"]}}}
        bad_nested = initial_result(nested); bad_nested.update(status="success", payload={"count": "one"}, sources=[{"page": 1}])
        errors, _ = validate_result(nested, bad_nested); assert any("payload.count" in error for error in errors), errors

    @register("two_column_running_matter_and_table")
    def test_layout(root: Path) -> None:
        make_basic(root / "layout_input" / "synthetic.pdf")
        result = run_parser(root, "layout", {"case_id": "layout", "pdf_path": "synthetic.pdf", "output_contract": {"answer": {"type": "string"}}})
        doc = document(result); first = doc["pages"][0]
        by_id = {block["block_id"]: block for block in first["blocks"]}
        texts = [by_id[block_id]["text"] for block_id in first["ordered_block_ids"]]
        left = next(i for i, text in enumerate(texts) if "LEFT_ALPHA" in text)
        right = next(i for i, text in enumerate(texts) if "RIGHT_OMEGA" in text)
        assert left < right and len(doc["headers_footers"]) == 4
        assert doc["tables"][0]["matrix"] == [["Sample", "Value"], ["A", "1.0"], ["B", "2.0"]]
        assert not doc["formulas"]  # LEFT_ALPHA and other identifiers are not formulas.

    @register("merged_cells_and_formula_number")
    def test_complex(root: Path) -> None:
        make_complex(root / "complex_input" / "complex.pdf")
        result = run_parser(root, "complex", {"case_id": "complex", "pdf_path": "complex.pdf", "output_contract": {"answer": {"type": "string"}}})
        doc = document(result)
        assert any(span["colspan"] == 2 for span in doc["tables"][0]["spans"])
        formula = next(item for item in doc["formulas"] if "E = mc" in item["text"])
        assert formula["number"] == "(3)" and formula["number_block_id"]
        ids = doc["pages"][0]["ordered_block_ids"]
        assert ids.index(formula["block_id"]) < ids.index(doc["references"][0]["block_id"])

    @register("external_ocr_coordinate_conversion")
    def test_ocr(root: Path) -> None:
        make_scan(root / "ocr_first_input" / "scan.pdf")
        case = {"case_id": "ocr", "pdf_path": "scan.pdf", "output_contract": {"answer": {"type": "string"}}}
        first = run_parser(root, "ocr_first", case)
        assert first["document"]["scanned_pages"] == [1]
        image = root / "ocr_first_output" / "rendered" / "scan" / "page_0001.png"
        width, height = pe.png_dimensions(image)
        ocr_dir = root / "ocr_handoff" / "scan"; ocr_dir.mkdir(parents=True)
        write_json(ocr_dir / "page_0001.json", {"blocks": [{"text": "SCANNED_SYNTHETIC evidence page", "bbox": [10, 20, 200, 60], "confidence": 90}]})
        # The second invocation uses the same PDF and the external OCR handoff.
        target = root / "ocr_second_input"; target.mkdir(exist_ok=True)
        shutil.copy2(root / "ocr_first_input" / "scan.pdf", target / "scan.pdf")
        second = run_parser(root, "ocr_second", case, ["--ocr-dir", str(root / "ocr_handoff")])
        block = next(b for b in second["document"]["pages"][0]["blocks"] if b.get("source_tool") == "external-ocr")
        assert block["bbox_pixels"] == [10.0, 20.0, 200.0, 60.0]
        assert abs(block["bbox"][0] - 10 * 400 / width) < 0.01
        assert abs(block["bbox"][3] - 60 * 300 / height) < 0.01

    @register("mixed_scan_still_uses_ocr")
    def test_mixed(root: Path) -> None:
        make_scan(root / "mixed_input" / "mixed.pdf", mixed=True)
        case = {"case_id": "mixed", "pdf_path": "mixed.pdf", "output_contract": {"answer": {"type": "string"}}}
        ocr_dir = root / "mixed_handoff" / "mixed"; ocr_dir.mkdir(parents=True)
        write_json(ocr_dir / "page_0001.json", {"blocks": [{"text": "Recovered scan body"}]})
        result = run_parser(root, "mixed", case, ["--ocr-dir", str(root / "mixed_handoff")])
        block = next(b for b in result["document"]["pages"][0]["blocks"] if b.get("source_tool") == "external-ocr")
        assert block["bbox"] is None and block["order_warning"]
        assert any("mixed text and image" in item["what"] for item in result["uncertainty"])

    @register("same_named_multi_pdf_isolation")
    def test_multi(root: Path) -> None:
        for folder in ("one", "two"):
            target = root / "multi_input" / folder; target.mkdir(parents=True, exist_ok=True)
            make_basic(target / "paper.pdf")
        result = run_parser(root, "multi", {"case_id": "multi", "pdf_paths": ["one/paper.pdf", "two/paper.pdf"], "output_contract": {"answer": {"type": "string"}}})
        artifacts = [item["artifact"] for item in result["sources"]]
        assert len(set(artifacts)) == 2 and len(result["document"]["documents"]) == 2

    @register("encrypted_pdf_refusal")
    def test_encrypted(root: Path) -> None:
        target = root / "encrypted_input"; target.mkdir(exist_ok=True)
        doc = fitz.open(); doc.new_page().insert_text((72, 72), "Encrypted synthetic")
        doc.save(target / "encrypted.pdf", encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner"); doc.close()
        result = run_parser(root, "encrypted", {"case_id": "encrypted", "pdf_path": "encrypted.pdf", "output_contract": {"answer": {"type": "string"}}})
        assert result["status"] == "refused" and result["input"]["encrypted"]

    @register("poppler_bbox_fallback")
    def test_poppler(root: Path) -> None:
        assert shutil.which("pdftotext"), "Poppler fallback test requires the declared pdftotext dependency."
        source = root / "layout_input" / "synthetic.pdf"
        pages = pe.extract_pdftotext(source)
        assert len(pages) == 2 and pages[0]["blocks"][0]["bbox"]
        pe.order_pages(pages)
        text = "\n".join(block["text"] for block in pages[0]["blocks"] if block.get("reading_order"))
        assert "LEFT_ALPHA" in text and "RIGHT_OMEGA" in text and text.index("LEFT_ALPHA") < text.index("RIGHT_OMEGA")
        selected = pe.extract_pdftotext(source, selected_pages=[2])
        assert [page["page"] for page in selected] == [2], "Fallback must pass the page range to Poppler and retain source numbering."
        assert pe.poppler_page_count(source) == 2

    @register("page_selection_and_parse_contract")
    def test_pages(root: Path) -> None:
        assert pe.parse_page_list("1-3,5") == [1, 2, 3, 5]
        assert pe.requested_pages({"pages": [1, 3]}) == [1, 3]
        assert pe.requested_pages({"page_range": [1, 3]}) == [1, 2, 3]
        for invalid in ([1.9], [True], [1.0]):
            try:
                pe.parse_page_list(invalid)
                raise AssertionError("Fractional/Boolean page selections must be rejected.")
            except ValueError:
                pass
        make_basic(root / "pages_input" / "synthetic.pdf")
        contract = {"type": "object", "$defs": {"titleText": {"type": "string"}}, "properties": {"title": {"$ref": "#/$defs/titleText"}, "abstract": {"type": "string"}, "tables": {"type": "array"}, "authors": {"type": "array", "items": {"type": "string"}}}}
        result = run_parser(root, "pages", {"case_id": "pages", "pdf_path": "synthetic.pdf", "output_contract": contract}, ["--pages", "1"])
        assert result["document"]["source_page_count"] == 2 and result["document"]["selected_pages"] == [1]
        assert result["title"] == "A Synthetic Two Column Study" and result["abstract"]
        assert result["authors"] and all(isinstance(author, str) for author in result["authors"])
        assert result["tables"] == [] and result["field_notes"]["tables"]
        result["status"] = "success"
        case = {"case_id": "pages", "output_contract": contract}
        errors, warnings = validate_result(case, result)
        assert not errors and any("tables" in warning for warning in warnings)

    @register("dotted_filename_artifacts")
    def test_dotted_filename(root: Path) -> None:
        make_basic(root / "dotted_input" / "1706.03762.pdf")
        result = run_parser(root, "dotted", {"case_id": "dotted", "pdf_path": "1706.03762.pdf", "output_contract": {"title": {"type": "string"}, "markdown": {"type": "string"}}})
        assert (root / "dotted_output" / "document_1706.03762.json").is_file()
        assert (root / "dotted_output" / "document_1706.03762.md").is_file()
        assert result["title"] == "A Synthetic Two Column Study" and result["markdown"]
        assert all(item["artifact"] == "document_1706.03762.json" for item in result["sources"])

    @register("cross_column_and_formula_guards")
    def test_geometry_guards(root: Path) -> None:
        path = root / "geometry.pdf"
        writer = fitz.open()
        for left_boundary in (False, True):
            page = writer.new_page(width=600, height=800)
            page.insert_text((50, 100), "Table 1 Demo", fontsize=10)
            page.insert_text((50, 150), "A  1", fontsize=10)
            page.insert_text((350, 180), "2 Other Column", fontsize=12)
            if left_boundary:
                page.insert_text((50, 250), "2 Left Boundary", fontsize=12)
        writer.save(path); writer.close()
        reader = fitz.open(path)
        try:
            unbounded = pe.table_caption_clips(reader[0])[0][0]
            bounded = pe.table_caption_clips(reader[1])[0][0]
        finally:
            reader.close()
        assert unbounded[2] <= 305 and unbounded[3] > 300, unbounded
        assert bounded[2] <= 305 and bounded[3] < 260, bounded
        number_block = {"text": "(1)", "block_id": "p1_n", "page": 1, "bbox": [300, 100, 320, 110], "fonts": ["CMMI"], "spans": [], "source_tool": "synthetic"}
        assert pe.formula_record(number_block) is None
        expression = {"text": "x = 1", "page": 1, "bbox": [50, 100, 100, 110], "number": None, "block_id": "left", "note": ""}
        opposite_number = {"text": "(9)", "page": 1, "bbox": [500, 100, 520, 110], "number": "(9)", "block_id": "right", "note": ""}
        assert pe.consolidate_formula_numbers([expression, opposite_number]) == [expression, opposite_number]

    @register("benchmark_normalization_guards")
    def test_metric_guards(root: Path) -> None:
        normalized = eb.normalize_for_audit({"statement": "A measured B", "subject": "A", "object": "B", "predicate": "measured_as"})
        assert normalized["subject"]["text"] == "A" and normalized["object"]["text"] == "B"
        assert normalized["evidence_type"] == "unsupported" and not normalized["evidence"]
        unknown = eb.normalize_for_audit({"statement": "A measured B", "subject": "A", "object": "B", "predicate": "measured_as", "evidence": [{"quote": "A measured B"}]})
        assert unknown["evidence_type"] == "direct"

    @register("deadline_checkpoint")
    def test_deadline(root: Path) -> None:
        make_basic(root / "deadline_input" / "synthetic.pdf")
        result = run_parser(root, "deadline", {"case_id": "deadline", "pdf_path": "synthetic.pdf", "output_contract": {"answer": {"type": "string"}}}, ["--budget-seconds", "0.001"])
        assert result["status"] == "partial" and result["metrics"]["processed_pages"] == 0

    @register("no_document_is_honest")
    def test_missing(root: Path) -> None:
        result = run_parser(root, "missing", {"case_id": "missing", "pdf_path": "absent.pdf", "output_contract": {"answer": {"type": "string"}}})
        assert result["status"] == "cannot_determine" and result["metrics"]["pages"] == 0

    @register("quote_mapping_and_entity_guards")
    def test_quote_mapping(root: Path) -> None:
        raw = "Under this setting, Alpha-\nFold achieved 80.5% on GLUE."
        recovered, error = np.aligned_quote(raw, "AlphaFold achieved 80.5%")
        assert error is None and recovered == "Alpha-\nFold achieved 80.5%"
        tokens = np.proper_and_numeric_tokens("Under this setting, AlphaFold achieved 80.5% on GLUE.")
        assert "Under" not in tokens and "80.5" in tokens and "GLUE" in tokens and "AlphaFold" in tokens
        missing, error = np.aligned_quote(raw, "AlphaFold achieved 90.0%")
        assert missing is None and error == "quote_mismatch"

    def nano_fixture(quote="BERT achieved 80.5% on GLUE."):
        candidate = {"candidate_id": "c1", "page": 1, "block_id": "p1_b001", "bbox": [1, 2, 3, 4],
                     "source_artifact": "document_test.json", "source_tool": "synthetic", "table_id": None, "text": quote}
        segment = {"seg_id": "c1", "paper_id": "paper1", "section_title": "Abstract", "source_artifact": "document_test.json"}
        source = {"paper_id": "paper1", "title": "Synthetic test", "authors": [{"name": "A"}], "year": 2024,
                  "version": {"label": None, "type": None, "date": None}, "identifiers": {"doi": None},
                  "provenance": {"artifact": "document_test.json"}, "uncertainty": []}
        raw = {"statement": "BERT achieved 80.5% on GLUE.", "subject": {"text": "BERT"}, "predicate": "achieves",
               "object": {"text": "80.5% on GLUE"}, "evidence_type": "direct", "evidence": [{"candidate_id": "c1", "quote": quote}]}
        return raw, segment, {"c1": candidate}, {"paper1": source}

    @register("assertion_quality_and_deterministic_ids")
    def test_nano_quality(root: Path) -> None:
        raw, segment, lookup, sources = nano_fixture()
        errors = []
        first = np.bind_assertion(raw, segment, lookup, sources, errors)
        second = np.bind_assertion(deepcopy(raw), segment, lookup, sources, errors)
        assert first["assertion_id"] == second["assertion_id"] and not errors
        quality = np.audit_assertions([first, second], lookup)
        assert quality["anchor_resolvable_rate"] == 1 and quality["controlled_relation_rate"] == 1
        raw["predicate"] = "unregistered_relation"
        third = np.bind_assertion(raw, segment, lookup, sources, errors)
        quality = np.audit_assertions([third], lookup)
        assert "relation_not_controlled" in third["review_flags"]
        raw, segment, lookup, sources = nano_fixture("It obtains new state-of-the-art results.")
        raw.update(statement="BERT obtains new state-of-the-art results.", object={"text": "new state-of-the-art results"})
        insufficient = np.bind_assertion(raw, segment, lookup, sources, [])
        np.audit_assertions([insufficient], lookup)
        assert "insufficient_evidence" in insufficient["review_flags"]
        broad = deepcopy(insufficient)
        broad["statement"] = "This model obtains results; improves GLUE."
        np.audit_assertions([broad], lookup)
        assert "too_broad" in broad["review_flags"] and "unresolved_reference" in broad["review_flags"]

    @register("dedup_and_trig_withholding")
    def test_trig_and_dedup(root: Path) -> None:
        raw, segment, lookup, sources = nano_fixture()
        supported = np.bind_assertion(raw, segment, lookup, sources, [])
        unsupported_raw = deepcopy(raw)
        unsupported_raw.update(statement="BERT achieved 99.9% on GLUE.", object={"text": "99.9% on GLUE"}, evidence_type="unsupported", evidence=[])
        unsupported = np.bind_assertion(unsupported_raw, segment, lookup, sources, [])
        np.audit_assertions([supported, unsupported], lookup)
        trig = np.trig_document({"assertions": [supported, unsupported]}, "2026-01-01T00:00:00+00:00")
        assert trig.count("a np:Nanopublication") == 1 and unsupported["assertion_id"] not in trig
        assert all(token in trig for token in (":head>", ":assertion>", ":provenance>", ":pubinfo>"))
        duplicate = np.bind_assertion(deepcopy(raw), segment, lookup, sources, [])
        unique, merged = np.deduplicate([supported, duplicate])
        assert len(unique) == 1 and merged[0]["merged"] == 2
        other = np.bind_assertion(deepcopy(raw), segment, lookup, sources, [])
        other["evidence"][0]["quote"] = "BERT achieved 80.5%"
        unique, _ = np.deduplicate([supported, other])
        assert len(unique) == 2

    @register("batch_limits_and_partial_lifecycle")
    def test_nano_lifecycle(root: Path) -> None:
        for invalid in ((0, 6000, 40), (9, 6000, 40), (16, 6000, 40), (8, 6001, 40), (8, 6000, 41), (8, 99, 40)):
            args = argparse.Namespace(batch_size=invalid[0], max_batch_chars=invalid[1], max_batches=invalid[2])
            try:
                np.command_plan(args)
                raise AssertionError("Invalid batch settings must fail")
            except ValueError:
                pass
        input_dir = root / "nano_lifecycle_input"
        make_basic(input_dir / "synthetic.pdf")
        case = {"case_id": "nano-lifecycle", "pdf_path": "synthetic.pdf", "output_contract": {"assertions": {"type": "array"}}}
        run_parser(root, "nano_lifecycle", case)
        case_path = input_dir / "case.json"
        extracted = root / "nano_lifecycle_output"
        output = root / "nano_output"
        work = root / "nano_work"
        assert np.command_prepare(argparse.Namespace(case=str(case_path), extracted_dir=str(extracted), output=str(output), work=str(work))) == 0
        plan_args = argparse.Namespace(case=str(case_path), output=str(output), work=str(work), batch_size=8, max_batch_chars=6000,
                                       max_batches=40, seconds_per_segment=15.0, elapsed_seconds=0.0, budget_seconds=840.0)
        assert np.command_plan(plan_args) == 0
        assert np.command_merge(argparse.Namespace(case=str(case_path), output=str(output), work=str(work), source_review=None)) == 0
        result = load_json(output / "result.json")
        assert result["status"] in {"partial", "cannot_determine"} and not result["assertions"] and result["uncertainty"]
        assert (output / "run_manifest.json").is_file() and (output / "nanopubs.trig").is_file()
        verification = load_json(output / "verification.json")
        assert verification["partial_reasons"] and not verification["valid"]

    passed = []; failed = []
    # Keep synthetic fixtures if this sandbox denies recursive cleanup; never escalate permissions.
    if args.temp_root:
        args.temp_root.mkdir(parents=True, exist_ok=True)
        temporary = str(args.temp_root.resolve())
    else:
        temporary = tempfile.mkdtemp(prefix="nanopub-self-test-")
    root = Path(temporary)
    for name, function in tests:
        try:
            function(root)
            passed.append(name)
        except Exception as exc:
            failed.append({"test": name, "error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()})
    report = {"valid": not failed, "recorded_at": utc_now(), "python": platform.python_version(),
              "temporary_workspace": temporary, "cleanup": "not_attempted; retain synthetic fixtures when recursive deletion is sandbox-denied",
              "pymupdf": getattr(fitz, "__version__", None), "passed": passed, "failed": failed,
              "data": "Synthetic fixtures generated in a temporary directory; no formal cases or model calls."}
    if args.output:
        write_json(args.output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
