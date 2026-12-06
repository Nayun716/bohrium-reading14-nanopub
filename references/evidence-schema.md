# Evidence and output schema

The actual `output_contract` in `case.json` always takes precedence. The fields below are the runtime envelope, not a replacement for that contract.

## Result envelope

```json
{
  "case_id": "copied from case.json",
  "status": "success | partial | cannot_determine | refused",
  "status_reason": "actual completion state and remaining limits",
  "input": {"pdf_paths": [], "pages": 0, "has_text_layer": true, "encrypted": false, "scanned": false},
  "document": {},
  "sources": [],
  "uncertainty": [],
  "conflicts": [],
  "field_notes": {},
  "change_records": [],
  "metrics": {}
}
```

All original contract fields appear alongside these keys. Use `partial` when deterministic extraction exists but requested fields or flagged evidence remain unresolved. Use `cannot_determine` when available material cannot support the requested result; use `refused` for a concrete barrier such as missing encryption credentials. A legitimate empty category needs a specific `field_notes` entry; an unexplained empty field cannot be marked successful. Explicitly named parsing fields may be auto-filled for review, but answers, translations, and scientific conclusions are never auto-filled.

## Block evidence

Each text, table, or image block has this basic identity:

```json
{
  "page": 3,
  "block_id": "p3_b007",
  "kind": "text",
  "bbox": [50.0, 120.0, 270.0, 180.0],
  "text": "original extracted text with retained line breaks",
  "source_tool": "pymupdf",
  "reading_order": 6,
  "column_path": "1"
}
```

Coordinates are PDF points with a top-left origin. `column_path` records recursive layout branches, not a semantic section. `split_from` identifies the original mixed-column block. `orientation` preserves horizontal/vertical line direction; vertical margin identifiers are excluded from body order but retained in `margin_notes`. Source locators accept `source_path`, `path`, or `path_pattern` in addition to page/block/artifact fields. `original_block_index` identifies content-stream order where available. OCR blocks additionally retain `bbox_pixels` and optional `confidence`. If an OCR block has no bbox, it is appended in source order with an explicit `order_warning` and an uncertainty entry; no coordinate is invented.

A claim-level source should be narrower than a whole page whenever possible:

```json
{
  "claim": "the exact result field or answer proposition",
  "page": 3,
  "block_id": "p3_b007",
  "bbox": [50.0, 120.0, 270.0, 180.0],
  "source_tool": "pymupdf",
  "quote": "exact supporting text"
}
```

For a table cell, add `table_id`, `row`, and `col`; for a figure or formula, add the corresponding element identifier. If extraction methods disagree, add both readings to `conflicts` with their locations and do not choose without evidence.

## Tables

Each table contains `table_id`, `page`, `bbox`, `n_rows`, `n_cols`, `header_rows`, `matrix`, `cells`, `spans`, `markdown`, `html`, and `source_tool`. Matrix row and column indices are zero-based in `cells`. A cell with `covered: true` belongs to a detected merged region. Span records inferred from a cell bbox covering global grid intervals carry a verification note. `header_rows: null` means the semantic header depth was not established. Markdown's mandatory first-row header is presentational only.

## Formulas

Formula candidates contain `formula_id`, optional `number` and `number_block_id`, `page`, `block_id`, `bbox`, raw `text`, `spans`, `source_tool`, and `latex`. A `formula_number` block remains separately indexed with `attached_to` but does not act as a separate column during ordering. Span `script` records an available superscript flag; ordinary baseline spans are marked `baseline`. Multi-block displays may additionally use `display_group_id`, `display_group_block_ids`, and `fragment_index` after visual review. `latex: null` is intentional unless a reliable conversion has been independently verified.

## External OCR handoff

Save `page_NNNN.json` under `<ocr-dir>/<document-stem>/`, using the exact stem shown in `run_manifest.json`/the generated artifact name (including a collision hash when present). For a single document, `<ocr-dir>/page_NNNN.json` is also accepted; flat files are ignored for multi-document inputs.

```json
{
  "blocks": [
    {"text": "OCR text exactly as recognized", "bbox": [110, 200, 900, 260], "confidence": 91.5}
  ]
}
```

`bbox` in this handoff is `[left, top, right, bottom]` in pixels of the corresponding rendered PNG. The extractor converts it to PDF points and retains both. Omit bbox when unavailable rather than inventing one. Confidence is the OCR engine's mean word confidence on its native 0–100 scale when available.

## Change and uncertainty records

A change record has `step`, `detail`, and an actual UTC `time`. An uncertainty has `what` and `why`, plus `page`, `block_id`, `image`, or another locator when applicable. Record only actions that occurred and uncertainties with a concrete basis.
