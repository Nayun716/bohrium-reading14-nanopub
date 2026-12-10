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
            page.insert_text((350, 120), "Synthetic publication year 2026.", fontsize=10)
            page.insert_text((50, 145), "Abstract", fontsize=12)
            page.insert_textbox(fitz.Rect(50, 160, 545, 205), "Synthetic evidence only; not a competition case.", fontsize=10)
            page.insert_text((50, 225), "1. Introduction", fontsize=12)
            page.insert_textbox(fitz.Rect(325, 235, 545, 760), "RIGHT_OMEGA follows the left column. " * 8, fontsize=10)
            page.insert_textbox(fitz.Rect(50, 255, 270, 760), "LEFT_ALPHA precedes the right column. In synthetic tests, LEFT_ALPHA improves RIGHT_OMEGA by 20%. " * 4, fontsize=10)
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


def run_parser(root: Path, name: str, case: dict, extra: list[str] | None = None,
               task_text: str = "Synthetic regression only.") -> dict:
    input_dir = root / (name + "_input"); output = root / (name + "_output")
    input_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json"; task_path = input_dir / "task.md"
    write_json(case_path, case); task_path.write_text(task_text, encoding="utf-8")
    command = [sys.executable, str(PARSER), "--case", str(case_path), "--task", str(task_path),
               "--input-root", str(input_dir), "--output", str(output), "--work", str(root / (name + "_work"))]
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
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
        required_only = {"case_id": "required-only", "output_contract": {"type": "object", "required": ["answer"]}}
        required_result = initial_result(required_only)
        assert "answer" in required_result and required_result["answer"] == ""
        required_result["answer"] = "Filled from the synthetic task"
        errors, _ = validate_result(required_only, required_result)
        assert not errors, errors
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
        invalid = initial_result(typed); invalid.update(status="partial", authors=[{"name": "not a string"}], sources=[{"page": 1}])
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
        left = next(i for i, text in enumerate(texts) if "LEFT_ALPHA precedes" in text)
        right = next(i for i, text in enumerate(texts) if "RIGHT_OMEGA follows" in text)
        assert left < right and len(doc["headers_footers"]) == 4
        assert doc["tables"][0]["matrix"] == [["Sample", "Value"], ["A", "1.0"], ["B", "2.0"]]
        assert not doc["formulas"]  # LEFT_ALPHA and other identifiers are not formulas.
        assert not any("LEFT_ALPHA" in item["text"] or "RIGHT_OMEGA" in item["text"] for item in doc["authors"])
        candidates, _ = np.make_candidates(np.load_documents(root / "layout_output"))
        assert len(candidates) >= 2 and any("improves RIGHT_OMEGA by 20%" in item["source_text"] for item in candidates)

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
        assert "LEFT_ALPHA precedes" in text and "RIGHT_OMEGA follows" in text and text.index("LEFT_ALPHA precedes") < text.index("RIGHT_OMEGA follows")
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
        errors, _ = validate_result(case, result)
        assert any("unreviewed parser absence" in error for error in errors), errors
        result["field_notes"]["tables"] = "not_applicable: page 2 was explicitly excluded; the requested page 1 has no table."
        errors, warnings = validate_result(case, result)
        assert not errors and any("tables" in warning for warning in warnings)

    @register("running_matter_dedup_and_task_page_scope")
    def test_running_matter_and_task_scope(root: Path) -> None:
        header = {"kind": "header", "block_id": "p1_h", "text": "SYNTHETIC HEADER", "bbox": [0, 0, 100, 10],
                  "font_size": 8, "orientation": "horizontal", "source_tool": "synthetic"}
        margin = {"kind": "margin_note", "block_id": "p1_m", "text": "Synthetic margin", "bbox": [550, 100, 590, 120],
                  "font_size": 8, "orientation": "horizontal", "source_tool": "synthetic"}
        page = {"page": 1, "width": 600, "height": 800, "blocks": [header, deepcopy(header), margin, deepcopy(margin)],
                "ordered_block_ids": ["p1_h", "p1_m"], "tables": []}
        classified = pe.classify_document([page])
        assert len(classified["headers_footers"]) == 1 and len(classified["margin_notes"]) == 1
        pages, quotes = pe.task_page_selection("Read PDF pages 1-2 and page 4. Also inspect 第3、5页.")
        assert pages == [1, 2, 3, 4, 5] and quotes
        make_basic(root / "task_scope_input" / "synthetic.pdf")
        result = run_parser(root, "task_scope", {"case_id": "task-scope", "pdf_path": "synthetic.pdf", "output_contract": {"answer": {"type": "string"}}},
                            task_text="Answer only from PDF page 2.")
        assert result["document"]["selected_pages"] == [2]
        assert result["input"]["page_scope_source"] == "task_explicit_numeric_pages" and result["input"]["task_page_evidence"]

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
        tokens = np.proper_and_numeric_tokens("Under this setting, AlphaFold achieved 80.5% on GLUE for LEFT_ALPHA.")
        assert "Under" not in tokens and "80.5" in tokens and "GLUE" in tokens and "AlphaFold" in tokens and "LEFT_ALPHA" in tokens
        missing, error = np.aligned_quote(raw, "AlphaFold achieved 90.0%")
        assert missing is None and error == "quote_mismatch"

    def nano_fixture(quote="BERT achieved 80.5% on GLUE."):
        candidate = {"candidate_id": "c1", "paper_id": "paper1", "page": 1, "block_id": "p1_b001", "bbox": [1, 2, 3, 4],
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

    @register("source_condition_identity_and_table_cells")
    def test_identity_and_cells(root: Path) -> None:
        raw, segment, lookup, sources = nano_fixture()
        vitro = deepcopy(raw); vitro["statement"] = "BERT achieved 80.5% on GLUE in vitro."
        vivo = deepcopy(raw); vivo["statement"] = "BERT achieved 80.5% on GLUE in vivo."
        first = np.bind_assertion(vitro, segment, lookup, sources, [])
        second = np.bind_assertion(vivo, segment, lookup, sources, [])
        assert first["assertion_id"] != second["assertion_id"]
        unique, _ = np.deduplicate([first, second])
        assert len(unique) == 2
        segment2 = deepcopy(segment); segment2["paper_id"] = "paper2"
        lookup2 = {"c1": deepcopy(lookup["c1"])}; lookup2["c1"]["paper_id"] = "paper2"
        sources2 = {"paper2": deepcopy(sources["paper1"])}; sources2["paper2"]["paper_id"] = "paper2"
        other_paper = np.bind_assertion(deepcopy(raw), segment2, lookup2, sources2, [])
        same_paper = np.bind_assertion(deepcopy(raw), segment, lookup, sources, [])
        assert other_paper["assertion_id"] != same_paper["assertion_id"]
        foreign_errors = []
        foreign = np.bind_assertion(deepcopy(raw), segment, lookup2, sources, foreign_errors)
        np.audit_assertions([foreign], lookup2)
        assert any(item.get("code") == "unresolvable_anchor" for item in foreign_errors)
        assert "unresolvable_anchor" in foreign["review_flags"] and not np.eligible_for_trig(foreign)
        cell_raw, cell_segment, cell_lookup, cell_sources = nano_fixture()
        cell_lookup["c1"]["table_matrix"] = [["Metric", "Value"], ["GLUE", "80.5%"]]
        cell_raw["evidence"][0]["cell"] = {"row": 1, "col": 1}
        valid_cell = np.bind_assertion(cell_raw, cell_segment, cell_lookup, cell_sources, [])
        np.audit_assertions([valid_cell], cell_lookup)
        assert valid_cell["quality"]["anchor_resolvable"] and np.eligible_for_trig(valid_cell)
        bad_raw = deepcopy(cell_raw); bad_raw["evidence"][0]["cell"] = {"row": 9, "col": 1}
        invalid_cell = np.bind_assertion(bad_raw, cell_segment, cell_lookup, cell_sources, [])
        np.audit_assertions([invalid_cell], cell_lookup)
        assert "unverified_cell" in invalid_cell["review_flags"]
        assert not invalid_cell["quality"]["anchor_resolvable"] and not np.eligible_for_trig(invalid_cell)

    @register("dedup_and_trig_withholding")
    def test_trig_and_dedup(root: Path) -> None:
        raw, segment, lookup, sources = nano_fixture()
        supported = np.bind_assertion(raw, segment, lookup, sources, [])
        unsupported_raw = deepcopy(raw)
        unsupported_raw.update(statement="BERT achieved 99.9% on GLUE.", object={"text": "99.9% on GLUE"}, evidence_type="unsupported", evidence=[])
        unsupported = np.bind_assertion(unsupported_raw, segment, lookup, sources, [])
        indirect_raw = deepcopy(raw); indirect_raw["evidence_type"] = "indirect"
        indirect = np.bind_assertion(indirect_raw, segment, lookup, sources, [])
        np.audit_assertions([supported, unsupported, indirect], lookup)
        assert "indirect_without_chain" in indirect["review_flags"] and not np.eligible_for_trig(indirect)
        assert np.trig_document({"assertions": [indirect]}, "2026-01-01T00:00:00+00:00").count("a np:Nanopublication") == 0
        tampered_id = deepcopy(supported); tampered_id["assertion_id"] = "np_tampered"
        np.audit_assertions([tampered_id], lookup)
        assert "assertion_id_mismatch" in tampered_id["review_flags"] and not np.eligible_for_trig(tampered_id)
        trig = np.trig_document({"assertions": [supported, unsupported, indirect, tampered_id]}, "2026-01-01T00:00:00+00:00")
        assert trig.count("a np:Nanopublication") == 1 and unsupported["assertion_id"] not in trig
        assert "np_tampered" not in trig
        assert all(token in trig for token in (":head>", ":assertion>", ":provenance>", ":pubinfo>"))
        duplicate = np.bind_assertion(deepcopy(raw), segment, lookup, sources, [])
        unique, merged = np.deduplicate([supported, duplicate])
        assert len(unique) == 1 and merged[0]["merged"] == 2
        other = np.bind_assertion(deepcopy(raw), segment, lookup, sources, [])
        other["evidence"][0]["quote"] = "BERT achieved 80.5%"
        unique, _ = np.deduplicate([supported, other])
        assert len(unique) == 2

    def task_fixture(root: Path, label: str, contract: dict, patch: dict, evidence: list[dict],
                     units: list[dict] | None = None, negative: list[dict] | None = None,
                     with_pdf_source: bool = False) -> tuple[Path, dict, dict]:
        case = {"case_id": label, "task": "Answer the question and translate the evidence.", "output_contract": contract}
        output = root / (label + "_output"); work = root / (label + "_work")
        result = initial_result(case)
        result["document"] = {"source_pdf": "synthetic.pdf", "pages": [{"page": 1}]}
        result["input"] = {"encrypted": False}
        result["artifacts"] = {"run_id": "run_" + label.replace("-", "_"), "source_fingerprint": "sha256:synthetic"}
        if with_pdf_source:
            result["sources"] = [{"page": 1, "block_id": "p1_b001", "artifact": "document_synthetic.json", "source_tool": "synthetic"}]
        write_json(output / "result.json", result)
        candidate = {"candidate_id": "c1", "paper_id": "paper1", "page": 1, "block_id": "p1_b001",
                     "bbox": [1, 2, 3, 4], "source_tool": "synthetic", "source_artifact": "document_synthetic.json",
                     "table_id": None, "table_matrix": None, "text": "Synthetic evidence supports the conclusion."}
        write_json(work / "nanopub" / "candidates.json", {"run_id": result["artifacts"]["run_id"], "source_fingerprint": "sha256:synthetic",
                                                            "candidates": [], "sources": []})
        write_json(work / "nanopub" / "task_evidence.json", {"run_id": result["artifacts"]["run_id"], "source_fingerprint": "sha256:synthetic",
                                                              "candidates": [candidate]})
        write_json(work / "nanopub" / "plan.json", {"run_id": result["artifacts"]["run_id"], "source_fingerprint": "sha256:synthetic",
                                                       "nanopublication_required": False, "plan": {"required_scope_uncovered": False}})
        write_json(work / "task_completion.json", {"run_id": result["artifacts"]["run_id"], "source_fingerprint": "sha256:synthetic",
                                                    "result_patch": patch, "evidence": evidence,
                                                    "translation_units": units or [], "negative_results": negative or [], "unresolved": []})
        case_path = root / (label + "_case.json"); write_json(case_path, case)
        assert np.command_task_complete(argparse.Namespace(case=str(case_path), output=str(output), work=str(work),
                                                            task=str(root / "unused_task.md"))) == 0
        return output, load_json(output / "result.json"), load_json(output / "task_completion.json")

    @register("direct_contract_answers_translation_and_negative_results")
    def test_task_completion(root: Path) -> None:
        contract = {"type": "object", "properties": {
            "answer": {"type": "string"}, "translation": {"type": "string"}, "required_only": {"type": "string"},
            "nested": {"type": "object", "properties": {"answer": {"type": "string"}, "evidence": {"type": "array"}},
                       "required": ["answer", "evidence"], "additionalProperties": False}},
            "required": ["answer", "translation", "required_only", "nested"]}
        patch = {"answer": "Synthetic conclusion", "translation": "合成证据支持结论。", "required_only": "Retained required-only field",
                 "nested": {"answer": "Nested synthetic conclusion", "evidence": [{"$evidence_ref": "b4", "fields": ["quote", "page", "block_id"]}]}}
        evidence = [{"binding_id": f"b{index}", "candidate_id": "c1", "quote": "Synthetic evidence supports the conclusion.",
                     "field_paths": [path]} for index, path in enumerate((["answer"], ["translation"], ["required_only"], ["nested", "answer"]), 1)]
        evidence[-1]["field_paths"].append(["nested", "evidence"])
        units = [{"binding_id": "b2", "field_path": ["translation"], "translated_text": "合成证据支持结论。", "status": "translated"}]
        output, result, record = task_fixture(root, "task-valid", contract, patch, evidence, units)
        assert result["status"] == "success" and record["complete"], record
        assert result["nested"]["evidence"][0]["page"] == 1 and result["nested"]["evidence"][0]["block_id"] == "p1_b001"
        untranslated_patch = deepcopy(patch); untranslated_patch["translation"] = "[UNTRANSLATED] Synthetic evidence supports the conclusion."
        untranslated_units = [{"binding_id": "b2", "field_path": ["translation"], "translated_text": "[UNTRANSLATED]",
                               "status": "untranslated", "reason": "Synthetic forced unfinished translation."}]
        _, partial, partial_record = task_fixture(root, "task-untranslated", contract, untranslated_patch, evidence, untranslated_units)
        assert partial["status"] == "partial" and not partial_record["complete"] and partial_record["translation_errors"]
        negative_contract = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}
        valid_negative = [{"field_path": ["answer"], "status": "not_reported", "reason": "Synthetic source has no requested value.",
                           "searched_scope": {"candidate_ids": ["c1"], "pages": [1]}}]
        _, negative_result, negative_record = task_fixture(root, "task-negative-valid", negative_contract, {"answer": ""}, [],
                                                            negative=valid_negative, with_pdf_source=True)
        assert negative_result["status"] == "success" and negative_record["complete"]
        undetermined_negative = [{"field_path": ["answer"], "status": "cannot_determine",
                                  "reason": "Synthetic evidence is insufficient to decide.", "searched_scope": {"candidate_ids": ["c1"], "pages": [1]}}]
        _, undetermined_result, undetermined_record = task_fixture(root, "task-negative-undetermined", negative_contract,
                                                                    {"answer": ""}, [], negative=undetermined_negative, with_pdf_source=True)
        assert undetermined_result["status"] == "partial" and not undetermined_record["complete"]
        assert ["answer"] in undetermined_record["unresolved_fields"]
        invalid_negative = [{"field_path": ["answer"], "status": "not_reported", "reason": "Synthetic unsupported absence.", "searched_scope": {}}]
        _, bad_negative, bad_record = task_fixture(root, "task-negative-bad", negative_contract, {"answer": ""}, [],
                                                    negative=invalid_negative, with_pdf_source=True)
        assert bad_negative["status"] == "partial" and not bad_record["complete"]
        assert any(item.get("code") == "negative_search_scope_empty" for item in bad_record["binding_errors"])

    @register("batch_limits_and_partial_lifecycle")
    def test_nano_lifecycle(root: Path) -> None:
        for invalid in ((0, 6000, 32), (9, 6000, 32), (16, 6000, 32), (8, 6001, 32), (8, 6000, 33), (8, 99, 32)):
            args = argparse.Namespace(batch_size=invalid[0], max_batch_chars=invalid[1], max_batches=invalid[2])
            try:
                np.command_plan(args)
                raise AssertionError("Invalid batch settings must fail")
            except ValueError:
                pass
        input_dir = root / "nano_lifecycle_input"
        make_basic(input_dir / "synthetic.pdf")
        case = {"case_id": "nano-lifecycle", "pdf_path": "synthetic.pdf", "output_contract": {"assertions": {"type": "array"}, "answer": {"type": "string"}}}
        run_parser(root, "nano_lifecycle", case)
        case_path = input_dir / "case.json"
        extracted = root / "nano_lifecycle_output"
        output = root / "nano_output"
        work = root / "nano_work"
        assert np.command_prepare(argparse.Namespace(case=str(case_path), task=str(input_dir / "task.md"), extracted_dir=str(extracted), output=str(output), work=str(work))) == 0
        prepared = load_json(output / "result.json")
        sentinel = "Synthetic preservation sentinel; not a research answer."
        prepared["answer"] = sentinel
        prepared["field_notes"]["answer"] = "Synthetic preservation test; evidence binding is deliberately absent."
        write_json(output / "result.json", prepared)
        original_run_id = prepared["artifacts"]["run_id"]
        plan_args = argparse.Namespace(case=str(case_path), task=str(input_dir / "task.md"), output=str(output), work=str(work), batch_size=8, max_batch_chars=6000,
                                       max_batches=32, seconds_per_segment=15.0, elapsed_seconds=0.0, budget_seconds=360.0)
        assert np.command_plan(plan_args) == 0
        assert load_json(output / "result.json")["answer"] == sentinel
        assert np.command_merge(argparse.Namespace(case=str(case_path), output=str(output), work=str(work), source_review=None)) == 0
        result = load_json(output / "result.json")
        assert result["answer"] == sentinel and result["artifacts"]["run_id"] == original_run_id
        assert result["input"]["pdf_paths"] and result["document"]["source_pdf"].endswith("synthetic.pdf")
        assert result["status"] in {"partial", "cannot_determine"} and not result["assertions"] and result["uncertainty"]
        assert (output / "run_manifest.json").is_file() and (output / "nanopubs.trig").is_file()
        verification = load_json(output / "verification.json")
        assert verification["partial_reasons"] and not verification["valid"]

    @register("positive_answer_nanopub_trig_and_verification_lifecycle")
    def test_positive_lifecycle(root: Path) -> None:
        input_dir = root / "positive_input"; make_basic(input_dir / "synthetic.pdf")
        case = {"case_id": "positive-lifecycle", "pdf_path": "synthetic.pdf",
                "output_contract": {"assertions": {"type": "array"}, "answer": {"type": "string"}}}
        run_parser(root, "positive", case)
        case_path = input_dir / "case.json"; task_path = input_dir / "task.md"
        extracted = root / "positive_output"; output = root / "positive_final"; work = root / "positive_work"
        common = {"case": str(case_path), "task": str(task_path), "output": str(output), "work": str(work)}
        assert np.command_prepare(argparse.Namespace(**common, extracted_dir=str(extracted))) == 0
        prepared = load_json(output / "result.json")
        run_id = prepared["artifacts"]["run_id"]; fingerprint = prepared["artifacts"]["source_fingerprint"]
        write_json(work / "task_scope.json", {"run_id": run_id, "source_fingerprint": fingerprint,
                                               "task_quote": "Synthetic regression only.", "required_candidate_ids": [],
                                               "required_pages": [], "nanopublication_required": True})
        assert np.command_plan(argparse.Namespace(**common, batch_size=8, max_batch_chars=6000, max_batches=32,
                                                   seconds_per_segment=15.0, elapsed_seconds=120.0, budget_seconds=360.0)) == 0
        budget = load_json(output / "budget_plan.json")
        assert budget["elapsed_before_plan_s"] == 120.0 and budget["projected_total_s"] == 30.0
        task_candidates = load_json(work / "nanopub" / "task_evidence.json")["candidates"]
        quote = "In synthetic tests, LEFT_ALPHA improves RIGHT_OMEGA by 20%."
        direct = next(item for item in task_candidates if np.aligned_quote(item["text"], quote)[0] is not None)
        write_json(work / "task_completion.json", {
            "run_id": run_id, "source_fingerprint": fingerprint, "result_patch": {"answer": quote},
            "evidence": [{"binding_id": "answer1", "candidate_id": direct["candidate_id"], "quote": quote,
                          "field_paths": [["answer"]]}], "translation_units": [], "negative_results": [], "unresolved": []})
        assert np.command_task_complete(argparse.Namespace(**common)) == 0
        before_merge = load_json(output / "result.json")
        assert before_merge["answer"] == quote and before_merge["artifacts"]["task_completion"]["complete"]
        reviewed = load_json(output / "sources.json")
        author = next(item for item in reviewed["sources"][0]["authors"] if item.get("raw_text") == "Alice Example")
        author["name"] = "Alice Example"
        write_json(work / "source_review.json", {"run_id": run_id, "source_fingerprint": fingerprint, **reviewed})
        assertion_template = {
            "statement": quote, "subject": {"text": "LEFT_ALPHA", "type": None, "identifier": None},
            "predicate": "improves", "object": {"text": "RIGHT_OMEGA by 20%", "type": None, "identifier": None},
            "qualifiers": {"conditions": ["synthetic tests"], "scope": None, "modality": None,
                            "polarity": "positive", "temporality": None}, "evidence_type": "direct", "inference_chain": []}
        for batch_path in sorted((work / "nanopub" / "batches").glob("batch_*.json")):
            batch = load_json(batch_path); results = []
            for segment in batch["segments"]:
                candidate = next((item for item in segment["evidence_pool"] if np.aligned_quote(item["text"], quote)[0] is not None), None)
                raw_assertions = []
                if candidate is not None:
                    raw_assertions = [{**deepcopy(assertion_template),
                                       "evidence": [{"candidate_id": candidate["candidate_id"], "quote": quote}]}]
                results.append({"seg_id": segment["seg_id"], "assertions": raw_assertions})
            write_json(work / "nanopub" / "responses" / batch_path.name,
                       {"run_id": run_id, "batch_id": batch.get("batch_id") or batch_path.stem, "results": results})
        assert np.command_merge(argparse.Namespace(**common, source_review=work / "source_review.json")) == 0
        merged = load_json(output / "result.json")
        assert merged["answer"] == quote and len(merged["assertions"]) == 1, merged
        assert merged["status"] == "success", merged["status_reason"]
        assert merged["input"]["pdf_paths"] and merged["document"]["source_pdf"].endswith("synthetic.pdf")
        assert np.command_task_complete(argparse.Namespace(**common)) == 0
        assert np.command_verify(argparse.Namespace(**common)) == 0
        verification = load_json(output / "verification.json")
        assert verification["valid"] and verification["task_completion"]["complete"]
        assert all(verification["deterministic_exports"].values())
        assert (output / "nanopubs.trig").read_text(encoding="utf-8").count("a np:Nanopublication") == 1
        bad_output = root / "positive_tampered_binding"; shutil.copytree(output, bad_output)
        tampered = load_json(bad_output / "result.json")
        tampered["artifacts"]["task_completion"]["bindings"][0]["page"] = 99
        write_json(bad_output / "result.json", tampered)
        assert np.command_verify(argparse.Namespace(**{**common, "output": str(bad_output)})) == 1
        bad_verification = load_json(bad_output / "verification.json")
        assert not bad_verification["valid"] and not bad_verification["deterministic_exports"]["task_evidence_valid"]
        cannot_output = root / "positive_cannot_output"; cannot_work = root / "positive_cannot_work"
        shutil.copytree(output, cannot_output); shutil.copytree(work, cannot_work)
        cannot_result = load_json(cannot_output / "result.json")
        cannot_result["status"] = "cannot_determine"; cannot_result["status_reason"] = "Synthetic terminal-status guard."
        write_json(cannot_output / "result.json", cannot_result)
        cannot_plan = load_json(cannot_work / "nanopub" / "plan.json")
        cannot_plan["nanopublication_required"] = False
        write_json(cannot_work / "nanopub" / "plan.json", cannot_plan)
        cannot_common = {**common, "output": str(cannot_output), "work": str(cannot_work)}
        assert np.command_verify(argparse.Namespace(**cannot_common)) == 1
        assert load_json(cannot_output / "result.json")["status"] == "cannot_determine"
        assert not load_json(cannot_output / "verification.json")["valid"]
        write_json(work / "nanopub" / "responses" / "stale_run.json",
                   {"run_id": "run_other", "batch_id": "stale", "results": []})
        try:
            np.command_merge(argparse.Namespace(**common, source_review=work / "source_review.json"))
            raise AssertionError("A response from another run must not be accepted.")
        except ValueError as exc:
            assert "current run_id" in str(exc)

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
