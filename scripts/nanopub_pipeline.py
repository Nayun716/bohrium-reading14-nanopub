#!/usr/bin/env python3
"""Evidence-bound scientific assertion preparation, auditing, and Nanopublication export.

The agent performs semantic assertion splitting only on plan-generated batches.
All segmentation, anchors, identifiers, quality checks and exports are deterministic.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import quote as urlquote

from case_io import (
    add_change, add_uncertainty, case_identifier, contract_document,
    contract_specs, initial_result, load_json, utc_now, validate_result,
    value_spec_errors, write_json,
)
import pdf_evidence as pe

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent
RULES = load_json(SKILL_DIR / "config" / "rules.json")
VOCAB = load_json(SKILL_DIR / "config" / "relation_vocab.json")
RELATIONS = VOCAB["relations"]
NUMBER_RE = re.compile(RULES["number_pattern"])
UNIT_RE = re.compile(RULES["number_pattern"] + r"\s*" + RULES["unit_pattern"] + r"(?![A-Za-z0-9])", re.I)
CITATION_RE = re.compile(RULES["citation_pattern"])
SECTION_PRIORITY = {
    "abstract": 0, "conclusion": 0, "conclusions": 0,
    "result": 1, "results": 1, "results and discussion": 1,
    "experiment": 1, "experiments": 1, "evaluation": 1, "analysis": 1,
    "discussion": 2, "method": 3, "methods": 3, "methodology": 3,
    "materials and methods": 3, "introduction": 4, "related work": 4, "background": 4, "references": 5,
}
FATAL_FLAGS = {
    "not_atomic", "unresolved_reference", "unresolvable_anchor", "quote_mismatch",
    "unsupported", "conflicting", "missing_required_field", "relation_not_controlled",
    "assertion_id_mismatch", "source_missing",
}
QUALITY_FLAGS = FATAL_FLAGS | {
    "too_broad", "missing_qualifier", "insufficient_evidence", "not_minimal",
    "direction_suspect", "duplicate_merged", "metadata_incomplete", "indirect_without_chain",
}
STOPWORDS = {
    "about", "above", "after", "again", "against", "also", "because", "before", "being",
    "between", "both", "could", "each", "from", "have", "into", "more", "most", "other",
    "over", "same", "should", "some", "such", "than", "that", "their", "then", "there",
    "these", "they", "this", "those", "through", "under", "very", "were", "what", "when",
    "where", "which", "while", "with", "would", "using", "based", "show", "shows",
}
UNRESOLVED_RE = re.compile(
    r"(?:^|\s)(?:this|these|those|it|its|they|their|the former|the latter|上述|该方法|该结果|其)(?=\s|[，。；：]|$)", re.I
)
QUALIFIER_PATTERNS = {
    "not": r"\bnot\b|不|未|无", "no": r"\bno\b|没有|无", "never": r"\bnever\b|从不|从未",
    "only": r"\bonly\b|仅|只", "solely": r"\bsolely\b|仅|只",
    "at_least": r"\bat least\b|至少", "at_most": r"\bat most\b|至多|最多|不超过",
    "approximately": r"\b(?:approximately|about|around|nearly)\b|约|大约|近",
    "significant": r"\bsignificant(?:ly)?\b|显著", "may": r"\bmay\b|可能",
    "could": r"\bcould\b|可能|能够", "suggest": r"\bsuggest(?:s|ed)?\b|提示|表明",
    "in vitro": r"\bin vitro\b|体外", "in vivo": r"\bin vivo\b|体内",
    "under_condition": r"\b(?:under|when|if|provided that)\b|在.+?(?:条件|情况)下|当|若",
}


def norm(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def canon(text: Any) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", norm(text)) if not c.isspace()).casefold()


def text_hash(text: Any) -> str:
    return hashlib.sha256(canon(text).encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized_with_map(text: str) -> tuple[str, list[int]]:
    """Collapse layout whitespace and dehyphenate while retaining raw-offset provenance."""
    chars: list[str] = []
    mapping: list[int] = []
    index = 0
    pending_space: int | None = None
    while index < len(text):
        char = text[index]
        if char.isspace():
            if chars and pending_space is None:
                pending_space = index
            index += 1
            continue
        if (char in "-\u00ad" and index + 1 < len(text) and text[index + 1].isspace()
                and chars and chars[-1].isalpha()):
            lookahead = index + 1
            while lookahead < len(text) and text[lookahead].isspace():
                lookahead += 1
            if lookahead < len(text) and text[lookahead].isalpha():
                index = lookahead
                pending_space = None
                continue
        if pending_space is not None and chars and chars[-1] != " ":
            chars.append(" ")
            mapping.append(pending_space)
        pending_space = None
        chars.append(char)
        mapping.append(index)
        index += 1
    return "".join(chars).strip(), mapping[:len("".join(chars).strip())]


def aligned_quote(raw: str, supplied_quote: str) -> tuple[str | None, str | None]:
    """Return a raw-text substring or a concrete failure; no approximate evidence acceptance."""
    source, mapping = normalized_with_map(raw)
    needle, _ = normalized_with_map(supplied_quote)
    position = source.find(needle)
    if position < 0 or not needle or not mapping:
        return None, "quote_mismatch"
    start = mapping[position]
    end_index = min(position + len(needle) - 1, len(mapping) - 1)
    end = mapping[end_index] + 1
    return raw[start:end].strip(), None


def load_documents(directory: Path) -> list[tuple[Path, dict[str, Any]]]:
    paths = [p for p in sorted(directory.glob("document_*.json")) if not p.name.endswith(".partial.json")]
    if not paths:
        raise FileNotFoundError(f"No final document_*.json found in {directory}; run pdf_evidence.py first.")
    return [(path, load_json(path)) for path in paths]


def section_lookup(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {block_id: section for section in document.get("sections", [])
            for block_id in section.get("block_ids", [])}


def locator_ids(items: Iterable[Any]) -> set[str]:
    return {str(item.get("block_id") or item.get("id")) for item in items
            if isinstance(item, dict) and (item.get("block_id") or item.get("id"))}


def priority(section_title: str, raw: str, element_type: str) -> int:
    title = section_title.strip().casefold().rstrip(":")
    if title in SECTION_PRIORITY:
        return SECTION_PRIORITY[title]
    for key, value in SECTION_PRIORITY.items():
        if title.startswith(key):
            return value
    if re.match(r"^abstract\b", raw, re.I):
        return 0
    if "reference" in element_type.casefold():
        return 5
    return 1


def table_text(table: dict[str, Any]) -> str:
    matrix = table.get("matrix", [])
    return "\n".join("\t".join(str(cell or "") for cell in row) for row in matrix)


def extract_year(text: str) -> int | None:
    matches = re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", text)
    return int(matches[0]) if matches else None


def extract_source_metadata(source_path: Path, document: dict[str, Any]) -> dict[str, Any]:
    pages = document.get("pages", [])
    early_text = "\n".join(block.get("text", "") for page in pages[:2] for block in page.get("blocks", [])
                           if block.get("kind") == "text")
    full_text = early_text + "\n" + "\n".join(item.get("text", "") for item in document.get("references", [])[:3])
    doi_match = re.search(r"\b10\.\d{4,9}/[-._;()/:A-Z0-9]+", full_text, re.I)
    arxiv_match = re.search(r"arXiv:\s*(\d{4}\.\d{4,5})(v\d+)?", early_text, re.I)
    pdf_metadata: dict[str, Any] = {}
    source_pdf = Path(str(document.get("source_pdf", "")))
    if source_pdf.is_file() and pe.fitz is not None:
        try:
            with pe.fitz.open(source_pdf) as pdf:
                pdf_metadata = dict(pdf.metadata or {})
        except Exception:
            pdf_metadata = {}
    author_candidates = [item.get("text") for item in document.get("authors", []) if item.get("text")]
    version_label = arxiv_match.group(2) if arxiv_match and arxiv_match.group(2) else None
    version_type = "preprint" if arxiv_match else None
    identifiers = {
        "doi": doi_match.group(0).rstrip(".,;)") if doi_match else None,
        "arxiv": arxiv_match.group(1) + (arxiv_match.group(2) or "") if arxiv_match else None,
        "pmid": None, "orcid": [],
    }
    title = document.get("title") or pdf_metadata.get("title") or None
    year = extract_year(str(pdf_metadata.get("creationDate", "")) + " " + early_text)
    uncertainties = []
    for field, value in (("title", title), ("authors", author_candidates), ("year", year), ("version.label", version_label)):
        if not value:
            uncertainties.append({"what": f"source.{field}", "why": "Not established by the available PDF text or metadata; retain null/empty and review source evidence."})
    return {
        "paper_id": "src_" + text_hash(str(source_path) + "|" + str(title))[:12],
        "title": title, "authors": [{"name": None, "raw_text": text, "orcid": None, "affiliation": None} for text in author_candidates],
        "journal": None, "volume": None, "pages": None, "year": year,
        "version": {"label": version_label, "type": version_type, "date": None},
        "identifiers": identifiers, "data_sources": [],
        "provenance": {"artifact": source_path.name, "source_pdf": document.get("source_pdf"),
                       "sha256": sha256_file(source_pdf) if source_pdf.is_file() else None,
                       "metadata_method": "PDF text, geometry-derived author candidates, and PDF metadata only; external identities not inferred."},
        "uncertainty": uncertainties,
    }


def make_candidates(documents: list[tuple[Path, dict[str, Any]]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    candidates: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    for source_path, document in documents:
        source_metadata = extract_source_metadata(source_path, document)
        sources.append(source_metadata)
        sections = section_lookup(document)
        running = locator_ids(document.get("headers_footers", []))
        references = locator_ids(document.get("references", []))
        non_claim_blocks = locator_ids(document.get("authors", [])) | locator_ids(document.get("affiliations", []))
        if document.get("title_evidence"):
            non_claim_blocks.add(str(document["title_evidence"]))
        for page in document.get("pages", []):
            blocks = {block.get("block_id"): block for block in page.get("blocks", [])}
            for block_id in page.get("ordered_block_ids", list(blocks)):
                block = blocks.get(block_id)
                if not block or block_id in running or block_id in references or block_id in non_claim_blocks:
                    continue
                kind = block.get("kind", "text")
                raw = block.get("text", "")
                if kind == "table":
                    table = next((item for item in document.get("tables", []) if item.get("table_id") == block_id), None)
                    raw = table_text(table) if table else ""
                raw = str(raw).strip()
                section = sections.get(block_id, {})
                section_title = str(section.get("title", ""))
                element_type = str(block.get("element_type") or kind)
                rank = priority(section_title, raw, element_type)
                normalized_raw = norm(raw)
                is_heading = bool(section_title and canon(raw) == canon(section_title)) or bool(pe.ABSTRACT_RE.fullmatch(normalized_raw))
                is_metadata_line = bool(re.match(r"^(?:Received|Accepted|Published|https?://|doi\s*:)", normalized_raw, re.I))
                informative = (len(normalized_raw) >= 45 and len(normalized_raw.split()) >= 8
                               and (kind == "table" or bool(re.search(r"[.!?。！？]\s|[.!?。！？]$", normalized_raw))))
                if (not raw or not informative or is_heading or is_metadata_line or rank >= 5
                        or kind in {"image", "formula_number", "footnote", "margin_note"}):
                    continue
                parts = pe_split(raw, 3200)
                for part_index, part in enumerate(parts, 1):
                    source_text, _ = normalized_with_map(part)
                    seg_base = re.sub(r"[^A-Za-z0-9_-]+", "_", block_id)
                    seg_id = f"{source_metadata['paper_id']}_{seg_base}" + (f"_x{part_index:02d}" if len(parts) > 1 else "")
                    candidates.append({
                        "seg_id": seg_id, "paper_id": source_metadata["paper_id"],
                        "page": page.get("page"), "block_id": block_id, "bbox": block.get("bbox"),
                        "section_id": section.get("section_id"), "section_title": section_title or None,
                        "priority": rank, "element_type": element_type, "raw_source_text": part,
                        "source_text": source_text, "source_tool": block.get("source_tool") or page.get("source_tool"),
                        "source_artifact": source_path.name, "table_id": block_id if kind == "table" else None,
                    })
        # Cross-block evidence is limited to real candidate anchors and table rows.
    ids = [item["seg_id"] for item in candidates]
    duplicates = [key for key, value in Counter(ids).items() if value > 1]
    if duplicates:
        raise ValueError(f"Duplicate candidate IDs: {duplicates[:5]}")
    return candidates, sources


def pe_split(text: str, limit: int) -> list[str]:
    if len(text) <= limit:
        return [text]
    sentences = re.split(r"(?<=[.!?。！？])\s+(?=[A-Z0-9(\[一-鿿])", text)
    output: list[str] = []
    current = ""
    for sentence in sentences:
        if current and len(current) + len(sentence) + 1 > limit:
            output.append(current)
            current = sentence
        else:
            current = (current + " " + sentence).strip()
        while len(current) > limit:
            cut = current.rfind(" ", 0, limit)
            cut = cut if cut > limit // 2 else limit
            output.append(current[:cut].strip())
            current = current[cut:].strip()
    if current:
        output.append(current)
    return output


def build_evidence_pool(segment: dict[str, Any], all_candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    same_paper = [item for item in all_candidates if item["paper_id"] == segment["paper_id"]]
    index = same_paper.index(segment)
    selected = [segment]
    for distance in (1, 2):
        for neighbor_index in (index - distance, index + distance):
            if 0 <= neighbor_index < len(same_paper):
                neighbor = same_paper[neighbor_index]
                if neighbor["page"] == segment["page"] or distance == 1:
                    selected.append(neighbor)
    result = []
    for item in selected[:5]:
        result.append({
            "candidate_id": item["seg_id"], "page": item["page"], "block_id": item["block_id"],
            "bbox": item["bbox"], "table_id": item.get("table_id"),
            "source_tool": item["source_tool"], "source_artifact": item["source_artifact"],
            "text": item["source_text"][:3200],
        })
    return result


def model_request_count(work: Path) -> int | None:
    path = work / "model_usage.json"
    if not path.is_file():
        return None
    try:
        value = load_json(path).get("model_requests")
        return int(value) if value is not None else None
    except (ValueError, TypeError, json.JSONDecodeError):
        return None


def initial_budget(candidates: list[dict[str, Any]], elapsed_s: float, seconds_per_segment: float = 15.0) -> dict[str, Any]:
    projection = elapsed_s + len(candidates) * seconds_per_segment
    return {
        "schema_version": "nanopub-budget/v1", "candidate_segments": len(candidates),
        "elapsed_before_model_s": round(elapsed_s, 3), "heuristic_seconds_per_segment": seconds_per_segment,
        "projection_is_heuristic": True, "projected_total_s": round(projection, 3),
        "budget_seconds": 840.0, "projected_over_budget": projection > 840.0,
        "request_ceiling": {"assertion_batches": 40, "evidence_batches": 10, "source_completion": 4, "retry_and_finalize_reserve": 10},
    }


def pack_batches(segments: list[dict[str, Any]], batch_size: int, max_chars: int,
                 max_output_tokens: int = 12000) -> list[list[dict[str, Any]]]:
    batches: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    source_chars = 0
    template_tokens = 0
    for segment in segments:
        chars = len(segment["source_text"])
        estimated = int(chars * 2.5) + 1000
        if current and (len(current) >= batch_size or source_chars + chars > max_chars
                        or template_tokens + estimated > max_output_tokens):
            batches.append(current)
            current, source_chars, template_tokens = [], 0, 0
        current.append(segment)
        source_chars += chars
        template_tokens += estimated
    if current:
        batches.append(current)
    return batches


def batch_record(batch_segments: list[dict[str, Any]], all_candidates: list[dict[str, Any]], index: int) -> dict[str, Any]:
    return {
        "batch_id": f"batch_{index:03d}",
        "instructions": (
            "For each input segment, split supported scientific results into independently falsifiable atomic assertions. "
            "Separate parallel outcomes and causal claims. Resolve references from the same segment only. Preserve negation, modality, "
            "population, experimental conditions, numerical direction and uncertainty. Return JSON only: "
            "{batch_id,results:[{seg_id,assertions:[{statement,subject:{text,type,identifier},predicate,object:{text,type,identifier},"
            "qualifiers:{conditions,scope,modality,polarity,temporality},evidence_type,evidence:[{candidate_id,quote,inference_chain}]}]}]}. "
            "predicate must come from the supplied controlled vocabulary. evidence_type is direct, indirect, multi_source, conflicting or unsupported. "
            "Select candidate_id from the supplied evidence pool; quote must be the minimum sufficient exact substring of that candidate, not a paraphrase. "
            "Direct evidence needs no inference_chain; indirect evidence requires a concise chain. Use unsupported with an empty evidence array when no candidate supports the statement. "
            "If the whole segment is a compound claim, return multiple assertions rather than copying it into one statement. Do not invent identifiers or metadata."
        ),
        "controlled_vocabulary": RELATIONS,
        "segments": [{"seg_id": item["seg_id"], "page": item["page"], "section_title": item["section_title"],
                      "source_text": item["source_text"], "evidence_pool": build_evidence_pool(item, all_candidates)}
                     for item in batch_segments],
        "estimated_output_tokens": sum(int(len(item["source_text"]) * 2.5) + 1000 for item in batch_segments),
    }


def write_partial(output: Path, case: dict[str, Any], candidates: list[dict[str, Any]], sources: list[dict[str, Any]],
                  reason: str, excluded: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    result = initial_result(case)
    result.update({
        "status": "partial", "status_reason": reason, "assertions": [],
        "input": {"candidate_segments": len(candidates), "excluded_segments": len(excluded or [])},
        "document": {"sources": sources}, "sources": [], "uncertainty": [],
        "nanopublications": [], "artifacts": {},
    })
    for excluded_segment in excluded or []:
        add_uncertainty(result, excluded_segment["seg_id"], "Excluded by explicit budget triage; no assertion was generated.",
                        page=excluded_segment["page"], block_id=excluded_segment["block_id"])
    add_change(result, "prepare_nanopublication", reason)
    write_json(output / "result.json", result)
    return result


def command_prepare(args: argparse.Namespace) -> int:
    started = time.monotonic()
    case = load_json(args.case)
    output, work = Path(args.output), Path(args.work)
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "result.json", initial_result(case))
    documents = load_documents(Path(args.extracted_dir))
    candidates, sources = make_candidates(documents)
    nano_work = work / "nanopub"
    budget = initial_budget(candidates, 0.0)
    write_json(nano_work / "candidates.json", {"candidates": candidates, "sources": sources})
    extraction_manifest_path = Path(args.extracted_dir) / "run_manifest.json"
    if extraction_manifest_path.is_file():
        write_json(nano_work / "extraction_manifest.json", load_json(extraction_manifest_path))
    write_json(nano_work / "budget_initial.json", budget)
    result = write_partial(output, case, candidates, sources,
                           f"Prepared {len(candidates)} located candidates; model assertion splitting and evidence adjudication are pending.")
    result["metrics"] = {"prepare_elapsed_s": round(time.monotonic() - started, 3), "model_requests": model_request_count(work)}
    if not candidates:
        result["status"] = "cannot_determine"
        result["status_reason"] = "No eligible scientific-claim candidate passed the source-text filters; inspect OCR, page scope and extraction artifacts."
        add_uncertainty(result, "Assertion candidates", "No eligible source candidate was found; no scientific assertion was generated.")
    write_json(output / "result.json", result)
    write_json(output / "sources.json", {"sources": sources})
    print(json.dumps({"status": "prepared", "candidates": len(candidates), "budget": budget,
                      "next": "Run plan, review batch JSON files, and place only new semantic outputs in the responses directory."}, ensure_ascii=False))
    return 0


def command_plan(args: argparse.Namespace) -> int:
    if not 1 <= args.batch_size <= 8 or not 100 <= args.max_batch_chars <= 6000 or not 1 <= args.max_batches <= 40:
        raise ValueError("Require batch-size 1..8, max-batch-chars 100..6000, and max-batches 1..40.")
    case, work, output = load_json(args.case), Path(args.work), Path(args.output)
    payload = load_json(work / "nanopub" / "candidates.json")
    candidates, sources = payload["candidates"], payload["sources"]
    if not candidates:
        empty_plan = {"schema_version": "nanopub-budget/v1", "requested_segments": 0, "selected_segments": 0,
                      "excluded_segments": 0, "batches": 0, "status": "cannot_determine",
                      "reason": "No eligible source candidates; consult prepare uncertainty and extraction artifacts."}
        write_json(work / "nanopub" / "plan.json", {"plan": empty_plan, "selected": [], "excluded": [], "sources": sources})
        (work / "nanopub" / "batches").mkdir(parents=True, exist_ok=True)
        (work / "nanopub" / "responses").mkdir(parents=True, exist_ok=True)
        result = write_partial(output, case, [], sources, empty_plan["reason"])
        result["status"] = "cannot_determine"
        add_uncertainty(result, "Assertion candidates", empty_plan["reason"])
        write_json(output / "result.json", result)
        write_json(output / "budget_plan.json", empty_plan)
        print(json.dumps({"status": "cannot_determine", "batches": 0, "reason": empty_plan["reason"]}, ensure_ascii=False))
        return 0
    selected = sorted(candidates, key=lambda item: (item["priority"], item["page"], item["seg_id"]))
    excluded: list[dict[str, Any]] = []
    batches: list[list[dict[str, Any]]] = []
    projected = 0.0
    while selected:
        batches = pack_batches(selected, args.batch_size, args.max_batch_chars)
        projected = args.elapsed_seconds + len(selected) * args.seconds_per_segment
        if projected <= args.budget_seconds and len(batches) <= args.max_batches:
            break
        highest = max(item["priority"] for item in selected)
        index = max(index for index, item in enumerate(selected) if item["priority"] == highest)
        excluded.append(selected.pop(index))
    selected_ids = {item["seg_id"] for item in selected}
    # Return candidates to document order, while exclusions remain explicit.
    selected = [item for item in candidates if item["seg_id"] in selected_ids]
    batches = pack_batches(selected, args.batch_size, args.max_batch_chars)
    plan = {
        "schema_version": "nanopub-budget/v1", "projection_is_heuristic": True,
        "heuristic_seconds_per_segment": args.seconds_per_segment, "budget_seconds": args.budget_seconds,
        "projected_total_s": round(projected, 3), "requested_segments": len(candidates),
        "selected_segments": len(selected), "excluded_segments": len(excluded), "batches": len(batches),
        "max_batches": args.max_batches, "batch_size": args.batch_size, "max_batch_chars": args.max_batch_chars,
        "estimated_request_ceiling": len(batches) + 24,
        "source_priority": "abstract/conclusion > results > discussion > methods > introduction > references",
        "excluded": [{"seg_id": item["seg_id"], "page": item["page"], "block_id": item["block_id"], "section_title": item["section_title"]} for item in excluded],
    }
    if plan["estimated_request_ceiling"] > 64:
        raise ValueError("Planned request ceiling exceeds 64; lower --max-batches.")
    response_dir = work / "nanopub" / "responses"
    batch_dir = work / "nanopub" / "batches"
    response_dir.mkdir(parents=True, exist_ok=True)
    for index, batch in enumerate(batches, 1):
        write_json(batch_dir / f"batch_{index:03d}.json", batch_record(batch, candidates, index))
    write_json(work / "nanopub" / "plan.json", {"plan": plan, "selected": selected, "excluded": excluded, "sources": sources})
    result = write_partial(output, case, selected, sources,
                           f"Planned {len(batches)} assertion batches for {len(selected)}/{len(candidates)} candidates; "
                           f"excluded={len(excluded)}. No scientific assertion has yet been accepted.", excluded)
    result["metrics"] = {"budget_projection": plan, "model_requests": model_request_count(work)}
    write_json(output / "result.json", result)
    write_json(output / "budget_plan.json", plan)
    console_plan = {key: value for key, value in plan.items() if key != "excluded"}
    print(json.dumps({"status": "planned", "batches": len(batches), "selected": len(selected), "excluded": len(excluded),
                      "batch_dir": str(batch_dir), "responses_dir": str(response_dir), "budget": console_plan}, ensure_ascii=False))
    return 0


def collect_responses(directory: Path) -> dict[str, dict[str, Any]]:
    if not directory.is_dir():
        raise FileNotFoundError(f"Semantic response directory is absent: {directory}")
    responses: dict[str, dict[str, Any]] = {}
    seen_batches: set[str] = set()
    for path in sorted(directory.glob("*.json")):
        payload = load_json(path)
        if isinstance(payload, list):
            payload = {"results": payload}
        batch_id = payload.get("batch_id") or path.stem
        if batch_id in seen_batches:
            raise ValueError(f"Duplicate batch response: {batch_id}")
        seen_batches.add(batch_id)
        items = payload.get("results", payload.get("segments"))
        if not isinstance(items, list):
            raise ValueError(f"Response {path.name} lacks a results array.")
        for item in items:
            seg_id = item.get("seg_id")
            if not seg_id or seg_id in responses:
                raise ValueError(f"Missing or duplicate seg_id in response {path.name}: {seg_id}")
            responses[seg_id] = {**item, "batch_id": batch_id, "response_file": path.name}
    return responses


def evidence_lookup_from_pool(batch_dir: Path) -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    for path in sorted(batch_dir.glob("batch_*.json")):
        batch = load_json(path)
        for segment in batch.get("segments", []):
            for candidate in segment.get("evidence_pool", []):
                candidate_id = candidate["candidate_id"]
                if candidate_id in lookup and candidate != lookup[candidate_id]:
                    raise ValueError(f"Conflicting evidence candidate definitions: {candidate_id}")
                lookup[candidate_id] = candidate
    return lookup


def source_map(sources: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {item["paper_id"]: item for item in sources}


def make_assertion_id(triple: dict[str, Any], quotes: list[str]) -> str:
    canonical = {"subject": triple.get("subject", {}).get("text"),
                 "predicate": triple.get("predicate"), "object": triple.get("object", {}).get("text"),
                 "evidence_quotes": sorted(canon(item) for item in quotes)}
    return "np_" + hashlib.sha256(json.dumps(canonical, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]


def normalize_entity(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return {"text": norm(value.get("text") or value.get("label") or value.get("name")),
                "type": value.get("type") or None, "identifier": value.get("identifier") or None}
    return {"text": norm(value), "type": None, "identifier": None}


def normalize_qualifiers(value: Any) -> dict[str, Any]:
    value = value if isinstance(value, dict) else {}
    return {"conditions": value.get("conditions") if isinstance(value.get("conditions"), list) else [],
            "scope": value.get("scope"), "modality": value.get("modality"),
            "polarity": value.get("polarity") or "positive", "temporality": value.get("temporality")}


def bind_assertion(raw: dict[str, Any], segment: dict[str, Any], lookup: dict[str, dict[str, Any]],
                   sources: dict[str, dict[str, Any]], errors: list[dict[str, Any]]) -> dict[str, Any]:
    statement = norm(raw.get("statement") or raw.get("assertion"))
    subject = normalize_entity(raw.get("subject"))
    obj = normalize_entity(raw.get("object"))
    predicate = norm(raw.get("predicate") or raw.get("relation"))
    evidence_type = raw.get("evidence_type") or "direct"
    bound: list[dict[str, Any]] = []
    raw_evidence = raw.get("evidence") if isinstance(raw.get("evidence"), list) else []
    inference_chains = []
    for fragment in raw_evidence:
        if not isinstance(fragment, dict):
            continue
        candidate_id = fragment.get("candidate_id")
        candidate = lookup.get(str(candidate_id))
        if candidate is None:
            errors.append({"seg_id": segment["seg_id"], "code": "unresolvable_anchor", "candidate_id": candidate_id})
            bound.append({"evidence_id": "ev_unresolved_" + text_hash(str(candidate_id))[:10],
                          "quote": fragment.get("quote"), "page": None, "block_id": None,
                          "candidate_id": candidate_id, "anchor_error": "unresolvable_anchor"})
            continue
        raw_quote, quote_error = aligned_quote(str(candidate.get("text", "")), str(fragment.get("quote", "")))
        if quote_error:
            errors.append({"seg_id": segment["seg_id"], "code": quote_error, "candidate_id": candidate_id,
                           "quote": fragment.get("quote")})
        evidence_id = "ev_" + text_hash(candidate_id + "|" + (raw_quote or str(fragment.get("quote", ""))))[:12]
        bound.append({
            "evidence_id": evidence_id, "candidate_id": candidate_id, "quote": raw_quote or fragment.get("quote"),
            "page": candidate.get("page"), "block_id": candidate.get("block_id"), "bbox": candidate.get("bbox"),
            "source_tool": candidate.get("source_tool"), "artifact": candidate.get("source_artifact"),
            "table_id": candidate.get("table_id"), "cell": fragment.get("cell"),
            "quote_verification": "raw_substring_after_layout_normalization" if not quote_error else quote_error,
        })
        if fragment.get("inference_chain"):
            inference_chains.append(fragment["inference_chain"])
    if raw.get("inference_chain"):
        inference_chains.append(raw["inference_chain"])
    source = deepcopy(sources[segment["paper_id"]])
    triple = {"subject": subject, "predicate": predicate, "object": obj}
    assertion_id = make_assertion_id(triple, [str(item.get("quote", "")) for item in bound])
    qualifiers = normalize_qualifiers(raw.get("qualifiers"))
    assertion = {
        "assertion_id": assertion_id, "statement": statement,
        "subject": subject, "predicate": predicate,
        "relation_uri": VOCAB["standard_uris"].get(predicate, VOCAB["namespace"] + urlquote(predicate)) if predicate in RELATIONS else None,
        "object": obj, "qualifiers": qualifiers, "evidence_type": evidence_type,
        "evidence": bound, "source": source,
        "confidence": "unsupported" if evidence_type == "unsupported" or not bound else "low",
        "confidence_basis": [], "inference_chain": inference_chains,
        "provenance": {"seg_id": segment["seg_id"], "section_title": segment.get("section_title"),
                       "source_artifact": segment["source_artifact"]},
        "review_flags": [], "quality": {},
    }
    if evidence_type == "unsupported":
        assertion["confidence_basis"].append({"criterion": "support", "passed": False, "detail": "No evidence fragment was accepted."})
    return assertion


def proper_and_numeric_tokens(statement: str) -> list[str]:
    tokens = set(NUMBER_RE.findall(statement))
    # Retain acronyms, alphanumeric model names and capitalized multiword scientific entities.
    # Acronyms, alphanumeric model names, CamelCase names and multiword proper names;
    # an ordinary sentence-initial capitalized word is not automatically an entity.
    entity_pattern = r"\b(?:[A-Z][A-Z0-9]{1,}(?:[-+][A-Za-z0-9]+)*|[a-z]+[A-Z][A-Za-z0-9]*|[A-Z][a-z]+[A-Z][A-Za-z0-9]*|[A-Za-z]+\d+[A-Za-z0-9-]*|[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b"
    for match in re.finditer(entity_pattern, statement):
        value = match.group(0)
        if value not in {"The", "This", "These", "We", "Our", "Figure", "Table", "In", "On", "At", "A", "An"}:
            tokens.add(value)
    return sorted(tokens, key=canon)


def relation_evidence_match(predicate: str, quotes: str) -> bool:
    if predicate not in RELATIONS:
        return False
    low = quotes.casefold()
    return any(str(cue).casefold().strip() in low for cue in RELATIONS[predicate].get("cues", []))


def check_atomicity(assertion: dict[str, Any]) -> list[str]:
    statement = assertion["statement"]
    flags: list[str] = []
    if not statement or len(statement) > 300 or statement.count("\n") > 1:
        flags.append("not_atomic")
    if UNRESOLVED_RE.search(statement):
        flags.append("unresolved_reference")
    if re.search(r"[;；]|\b(?:therefore|thus|because|whereby|so that)\b|(?:因此|所以|由于|从而|导致)", statement, re.I):
        # Causal mechanisms and coordinated outcomes require separate review; the word alone is not a proof of invalidity.
        if len(re.findall(r"\b(?:is|are|was|were|has|have|show|shows|reduce[sd]?|increase[sd]?|improve[sd]?|outperform[sd]?|cause[sd]?)\b|导致|提高|降低|改善", statement, re.I)) >= 1:
            flags.append("too_broad")
    coordinated_verbs = re.findall(r"\b(?:and|or)\s+(?:also\s+)?(?:[a-z]+(?:s|ed|ing)|[a-z]+)\b", statement, re.I)
    if len(coordinated_verbs) >= 3:
        flags.append("too_broad")
    return sorted(set(flags))


def audit_assertions(assertions: list[dict[str, Any]], lookup: dict[str, dict[str, Any]],
                     contract_case: dict[str, Any] | None = None) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    review: list[dict[str, Any]] = []
    source_uncertainty: list[dict[str, Any]] = []
    per_assertion = []
    seen_ids: dict[str, str] = {}
    canonical_groups: dict[str, list[str]] = defaultdict(list)
    for assertion in assertions:
        assertion_id = assertion.get("assertion_id", "unknown")
        flags: set[str] = set()
        statement = norm(assertion.get("statement"))
        if not statement:
            flags.add("missing_required_field")
        if not assertion.get("subject", {}).get("text") or not assertion.get("object", {}).get("text"):
            flags.add("missing_required_field")
        predicate = assertion.get("predicate")
        if predicate not in RELATIONS:
            flags.add("relation_not_controlled")
        flags.update(check_atomicity(assertion))
        evidence = assertion.get("evidence") if isinstance(assertion.get("evidence"), list) else []
        evidence_type = assertion.get("evidence_type")
        if evidence_type not in {"direct", "indirect", "multi_source", "conflicting", "unsupported"}:
            flags.add("missing_required_field")
        if evidence_type == "unsupported" or not evidence:
            flags.add("unsupported")
        if evidence_type == "conflicting":
            flags.add("conflicting")
        if evidence_type == "indirect" and not assertion.get("inference_chain"):
            flags.add("indirect_without_chain")
        all_quotes = []
        for fragment in evidence:
            candidate = lookup.get(str(fragment.get("candidate_id")))
            quote = str(fragment.get("quote") or "")
            all_quotes.append(quote)
            if candidate is None or not fragment.get("page") or not fragment.get("block_id"):
                flags.add("unresolvable_anchor")
            elif aligned_quote(str(candidate.get("text", "")), quote)[0] is None:
                flags.add("quote_mismatch")
            if len(norm(quote)) > 300:
                flags.add("not_minimal")
            sentences = [item for item in re.split(r"(?<=[.!?。！？])\s+", norm(quote)) if item]
            if len(sentences) > 1:
                statement_terms = set(re.findall(r"[a-zA-Z]{4,}", statement.casefold())) - STOPWORDS
                for sentence in sentences:
                    overlap = statement_terms & set(re.findall(r"[a-zA-Z]{4,}", sentence.casefold()))
                    if not overlap:
                        flags.add("not_minimal")
        joined_quotes = " ".join(all_quotes)
        for qualifier, pattern in QUALIFIER_PATTERNS.items():
            if re.search(pattern, joined_quotes, re.I) and not re.search(pattern, statement, re.I):
                qualifier_value = assertion.get("qualifiers", {})
                qualifier_repr = json.dumps(qualifier_value, ensure_ascii=False)
                if not re.search(pattern, qualifier_repr, re.I):
                    flags.add("missing_qualifier")
        missing_tokens = [token for token in proper_and_numeric_tokens(statement) if canon(token) not in canon(joined_quotes)]
        if missing_tokens:
            flags.add("insufficient_evidence")
        if evidence_type in {"direct", "multi_source"} and not relation_evidence_match(str(predicate), joined_quotes):
            review.append({"assertion_id": assertion_id, "code": "relation_cue_not_matched",
                           "detail": "Controlled relation wording has no exact cue in the evidence; paraphrase requires semantic review, not automatic rejection."})
        if predicate in {"reduces", "decreases"} and re.search(r"\b(?:increase[sd]?|higher|raise[sd]?)\b", joined_quotes, re.I):
            flags.add("direction_suspect")
        if predicate == "increases" and re.search(r"\b(?:reduce[sd]?|decrease[sd]?|lower)\b", joined_quotes, re.I):
            flags.add("direction_suspect")
        source = assertion.get("source", {})
        for key in ("paper_id", "title", "authors", "year", "version", "identifiers", "provenance"):
            if key not in source:
                flags.add("source_missing")
        if (not isinstance(source.get("authors"), list) or not isinstance(source.get("version"), dict)
                or not isinstance(source.get("identifiers"), dict) or not isinstance(source.get("provenance"), dict)
                or not isinstance(assertion.get("confidence_basis"), list)):
            flags.add("missing_required_field")
        for key in ("title", "authors", "year"): 
            if source.get(key) in (None, "", []):
                flags.add("metadata_incomplete")
        triple = {"subject": assertion.get("subject", {}), "predicate": predicate, "object": assertion.get("object", {})}
        expected_id = make_assertion_id(triple, all_quotes)
        if assertion_id != expected_id:
            flags.add("assertion_id_mismatch")
        if assertion_id in seen_ids:
            errors.append({"assertion_id": assertion_id, "code": "duplicate_assertion_id", "other": seen_ids[assertion_id]})
        seen_ids[assertion_id] = statement
        canonical_groups[canon(statement)].append(assertion_id)
        flags = set(flag for flag in flags if flag in QUALITY_FLAGS or flag == "too_broad")
        if evidence_type == "unsupported" or flags & {"unsupported"}:
            confidence = "unsupported"
        elif flags & FATAL_FLAGS or flags & {"conflicting", "direction_suspect"}:
            confidence = "low"
        elif evidence_type == "indirect":
            confidence = "medium" if assertion.get("inference_chain") else "low"
        elif not flags and not missing_tokens and evidence_type in {"direct", "multi_source"}:
            confidence = "high"
        else:
            confidence = "medium"
        assertion["confidence"] = confidence
        assertion["confidence_basis"] = [
            {"criterion": "evidence_type", "passed": evidence_type not in {"unsupported", "conflicting"}, "detail": evidence_type},
            {"criterion": "entity_and_number_coverage", "passed": not missing_tokens, "detail": {"missing_tokens": missing_tokens}},
            {"criterion": "qualifier_preservation", "passed": "missing_qualifier" not in flags, "detail": "Deterministic qualifier scan against bound quote."},
            {"criterion": "anchor_and_quote_resolution", "passed": not flags & {"unresolvable_anchor", "quote_mismatch"}, "detail": "Exact candidate IDs and normalized raw-substring verification."},
            {"criterion": "atomicity", "passed": not flags & {"not_atomic", "too_broad", "unresolved_reference"}, "detail": "Length, reference and compound-clause heuristics; passing does not prove semantic atomicity."},
        ]
        assertion["review_flags"] = sorted(flags)
        assertion["quality"] = {
            "atomic": not flags & {"not_atomic", "too_broad", "unresolved_reference"},
            "evidence_sufficient": not flags & {"insufficient_evidence", "unsupported", "quote_mismatch"},
            "evidence_minimal": not flags & {"not_minimal"},
            "anchor_resolvable": not flags & {"unresolvable_anchor", "quote_mismatch"},
            "fields_complete": not flags & {"missing_required_field", "source_missing"},
            "controlled_relation": predicate in RELATIONS,
            "requires_manual_review": bool(flags) or confidence != "high",
        }
        if flags:
            review.append({"assertion_id": assertion_id, "codes": sorted(flags), "statement": statement,
                           "source": assertion.get("provenance", {})})
        for item in source.get("uncertainty", []):
            source_uncertainty.append({"assertion_id": assertion_id, **item})
        per_assertion.append({"assertion_id": assertion_id, "flags": sorted(flags), "confidence": confidence})
    duplicate_statements = {key: ids for key, ids in canonical_groups.items() if len(set(ids)) > 1}
    return {
        "schema_version": "nanopub-quality/v1", "n_assertions": len(assertions),
        "n_high": sum(item.get("confidence") == "high" for item in assertions),
        "n_medium": sum(item.get("confidence") == "medium" for item in assertions),
        "n_low": sum(item.get("confidence") == "low" for item in assertions),
        "n_unsupported": sum(item.get("confidence") == "unsupported" for item in assertions),
        "atomic_rate": sum(item["quality"]["atomic"] for item in assertions) / max(1, len(assertions)),
        "evidence_sufficient_rate": sum(item["quality"]["evidence_sufficient"] for item in assertions) / max(1, len(assertions)),
        "evidence_minimal_rate": sum(item["quality"]["evidence_minimal"] for item in assertions) / max(1, len(assertions)),
        "anchor_resolvable_rate": sum(item["quality"]["anchor_resolvable"] for item in assertions) / max(1, len(assertions)),
        "fields_complete_rate": sum(item["quality"]["fields_complete"] for item in assertions) / max(1, len(assertions)),
        "controlled_relation_rate": sum(item["quality"]["controlled_relation"] for item in assertions) / max(1, len(assertions)),
        "duplicates": duplicate_statements, "errors": errors, "review": review,
        "source_uncertainty": source_uncertainty, "assertions": per_assertion,
        "interpretation": "Mechanical diagnostics, not semantic accuracy scores. High confidence is evidence-alignment confidence, not scientific truth probability.",
    }


def deduplicate(assertions: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for assertion in assertions:
        quotes = sorted(canon(item.get("quote")) for item in assertion.get("evidence", []))
        key = text_hash({"s": assertion["subject"], "p": assertion["predicate"], "o": assertion["object"], "q": quotes})
        groups[key].append(assertion)
    unique = []
    merged_records = []
    for values in groups.values():
        primary = deepcopy(values[0])
        if len(values) > 1:
            alternatives = []
            for other in values[1:]:
                if other["statement"] not in alternatives and other["statement"] != primary["statement"]:
                    alternatives.append(other["statement"])
                primary["evidence_type"] = "multi_source" if other["evidence_type"] != primary["evidence_type"] else primary["evidence_type"]
                primary["inference_chain"].extend(item for item in other["inference_chain"] if item not in primary["inference_chain"])
            primary["alternate_statements"] = alternatives
            primary["review_flags"] = sorted(set(primary["review_flags"]) | {"duplicate_merged"})
            merged_records.append({"assertion_id": primary["assertion_id"], "merged": len(values), "alternate_statements": alternatives})
        unique.append(primary)
    return unique, merged_records


def trig_literal(value: Any) -> str:
    return json.dumps("" if value is None else str(value), ensure_ascii=False)


def uri_urn(prefix: str, value: Any) -> str:
    return f"<urn:nanopub-evidence:{prefix}:{text_hash(value)[:24]}>"


def eligible_for_trig(assertion: dict[str, Any]) -> bool:
    quality = assertion.get("quality", {})
    return bool(
        assertion.get("evidence") and assertion.get("evidence_type") not in {"unsupported", "conflicting"}
        and quality.get("atomic") and quality.get("evidence_sufficient")
        and quality.get("anchor_resolvable") and quality.get("fields_complete")
        and quality.get("controlled_relation")
        and not set(assertion.get("review_flags", [])) & {"direction_suspect", "missing_qualifier"}
    )


def trig_document(nanopubs: dict[str, Any], created_at: str) -> str:
    lines = [
        "@prefix np: <http://www.nanopub.org/ns#> .",
        "@prefix prov: <http://www.w3.org/ns/prov#> .",
        "@prefix dcterms: <http://purl.org/dc/terms/> .",
        "@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .",
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .",
        "@prefix npe: <https://w3id.org/nanopub-evidence-kit/> .",
        "",
    ]
    for assertion in nanopubs.get("assertions", []):
        if not eligible_for_trig(assertion):
            continue
        aid = re.sub(r"[^A-Za-z0-9_-]", "_", assertion["assertion_id"])
        nanopub = f"<urn:nanopub:{aid}>"
        head, assertion_graph = f"<urn:nanopub:{aid}:head>", f"<urn:nanopub:{aid}:assertion>"
        provenance_graph, pubinfo_graph = f"<urn:nanopub:{aid}:provenance>", f"<urn:nanopub:{aid}:pubinfo>"
        subject = uri_urn("subject", assertion["subject"].get("text"))
        predicate = f"<{assertion['relation_uri']}>" if assertion.get("relation_uri") else "npe:unmappedRelation"
        resource_object_relations = {"is_a", "broader_than", "narrower_than", "supports", "refutes", "cites"}
        object_is_resource = assertion.get("predicate") in resource_object_relations
        obj = uri_urn("object", assertion["object"].get("text")) if object_is_resource else trig_literal(assertion["object"].get("text"))
        lines.extend([f"{head} {{", f"  {nanopub} a np:Nanopublication ;", f"    np:hasAssertion {assertion_graph} ;",
                      f"    np:hasProvenance {provenance_graph} ;", f"    np:hasPublicationInfo {pubinfo_graph} .", "}", ""])
        lines.extend([f"{assertion_graph} {{", f"  {subject} {predicate} {obj} .", "}", ""])
        lines.append(f"{provenance_graph} {{")
        lines.append(f"  {subject} rdfs:label {trig_literal(assertion['subject'].get('text'))} .")
        if object_is_resource:
            lines.append(f"  {obj} rdfs:label {trig_literal(assertion['object'].get('text'))} .")
        lines.append(f"  {assertion_graph} prov:value {trig_literal(assertion['statement'])} ;")
        source = assertion.get("source", {})
        identifiers = source.get("identifiers", {})
        paper_uri = f"<https://doi.org/{urlquote(str(identifiers['doi']), safe='')}>" if identifiers.get("doi") else uri_urn("paper", source.get("paper_id"))
        lines.append(f"    prov:wasDerivedFrom {paper_uri} .")
        for fragment in assertion.get("evidence", []):
            evidence_uri = uri_urn("evidence", fragment.get("evidence_id"))
            locator = trig_literal(json.dumps({key: fragment.get(key) for key in ("page", "block_id", "bbox", "table_id", "cell")}, ensure_ascii=False))
            lines.extend([f"  {assertion_graph} npe:hasEvidence {evidence_uri} .",
                          f"  {evidence_uri} prov:value {trig_literal(fragment.get('quote'))} ;",
                          f"    npe:locator {locator} ;", f"    prov:wasDerivedFrom {paper_uri} ."])
        lines.extend(["}", ""])
        lines.extend([f"{pubinfo_graph} {{", f"  {nanopub} dcterms:created {trig_literal(created_at)}^^xsd:dateTime ;",
                      "    prov:wasAttributedTo <urn:nanopub-evidence:agent:assertion-pipeline> .", "}", ""])
    return "\n".join(lines)


def assertions_markdown(nanopubs: dict[str, Any]) -> str:
    lines = ["# 科研断言与证据清单", "", f"Case ID: `{nanopubs.get('case_id')}`", "",
             "每条记录均可由断言 ID 回到 `nanopubs.json`，由证据块定位回原文。质量标记是机械核验结果，不等于科学真实性证明。", ""]
    for assertion in nanopubs.get("assertions", []):
        lines.extend([f"## {assertion['assertion_id']}", "", assertion["statement"], "",
                      f"- 三元组：`{assertion['subject'].get('text')}` — `{assertion['predicate']}` → `{assertion['object'].get('text')}`",
                      f"- 条件/范围：{json.dumps(assertion.get('qualifiers'), ensure_ascii=False)}",
                      f"- 证据类型 / 置信度：`{assertion['evidence_type']}` / `{assertion['confidence']}`",
                      f"- 质量标记：{', '.join(assertion.get('review_flags', [])) or '无机械标记'}", ""])
        for fragment in assertion.get("evidence", []):
            lines.extend([f"> p.{fragment.get('page')} · `{fragment.get('block_id')}` · `{fragment.get('artifact')}`", ">",
                          "> " + str(fragment.get("quote", "")).replace("\n", "\n> "), ""])
    return "\n".join(lines) + "\n"


def manual_review_markdown(quality: dict[str, Any]) -> str:
    lines = ["# 人工复核清单", "", "规则未触发不等于断言已经得到语义验证。间接证据、关系释义、来源缺失和跨图表证据需要逐项回到原文。", ""]
    review = quality.get("review", [])
    if not review:
        lines.append("无机械复核项；仍需独立语义抽检。")
    for item in review:
        lines.extend([f"## {item.get('assertion_id', 'unresolved')}", "",
                      f"- 类型：`{','.join(item.get('codes', [])) or item.get('code', 'review')}`",
                      f"- 断言：{item.get('statement', '')}",
                      f"- 说明：{item.get('detail', item.get('source', '见 quality_report.json'))}", ""])
    return "\n".join(lines) + "\n"


def auto_populate_contract(case: dict[str, Any], result: dict[str, Any], assertions: list[dict[str, Any]]) -> None:
    values = {
        "assertions": assertions, "nanopubs": assertions, "nanopublications": assertions,
        "claims": assertions, "triples": [{"subject": item["subject"], "predicate": item["predicate"], "object": item["object"]} for item in assertions],
        "knowledgegraph": {"assertions": assertions}, "sources": result.get("sources", []),
        "uncertainty": result.get("uncertainty", []), "conflicts": result.get("conflicts", []),
    }
    for name, spec in contract_specs(case).items():
        key = re.sub(r"[^a-z0-9]", "", name.casefold())
        if key not in values:
            continue
        value = values[key]
        errors = value_spec_errors(name, value, spec, contract_document(case))
        if errors:
            result.setdefault("field_notes", {})[name] = "Automatic nanopublication value did not satisfy schema: " + "; ".join(errors[:3])
            continue
        result[name] = value


def merge_assertions(case: dict[str, Any], work: Path, output: Path,
                     source_review_path: Path | None = None) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    plan_payload = load_json(work / "nanopub" / "plan.json")
    selected, excluded, sources = plan_payload["selected"], plan_payload["excluded"], plan_payload["sources"]
    if source_review_path and source_review_path.is_file():
        reviewed = load_json(source_review_path)
        reviewed_items = reviewed.get("sources", reviewed) if isinstance(reviewed, dict) else reviewed
        by_id = {item.get("paper_id"): item for item in reviewed_items if isinstance(item, dict) and item.get("paper_id")}
        sources = [by_id.get(item["paper_id"], item) for item in sources]
    responses = collect_responses(work / "nanopub" / "responses")
    expected = {item["seg_id"] for item in selected}
    unexpected = set(responses) - expected
    if unexpected:
        raise ValueError(f"Responses contain out-of-scope segments: {sorted(unexpected)[:5]}")
    lookup = evidence_lookup_from_pool(work / "nanopub" / "batches")
    source_by_id = source_map(sources)
    bind_errors: list[dict[str, Any]] = []
    assertions: list[dict[str, Any]] = []
    for segment in selected:
        response = responses.get(segment["seg_id"])
        if not response:
            continue
        raw_assertions = response.get("assertions")
        if not isinstance(raw_assertions, list):
            bind_errors.append({"seg_id": segment["seg_id"], "code": "missing_assertions_array"})
            continue
        for raw in raw_assertions:
            if not isinstance(raw, dict):
                bind_errors.append({"seg_id": segment["seg_id"], "code": "assertion_not_object"})
                continue
            assertions.append(bind_assertion(raw, segment, lookup, source_by_id, bind_errors))
    assertions, merged_records = deduplicate(assertions)
    quality = audit_assertions(assertions, lookup, case)
    quality["binding_errors"] = bind_errors
    quality["duplicate_groups_merged"] = merged_records
    quality["missing_response_segments"] = sorted(expected - set(responses))
    quality["budget_excluded_segments"] = [item["seg_id"] for item in excluded]
    created = utc_now()
    eligible_ids = [item["assertion_id"] for item in assertions if eligible_for_trig(item)]
    nanopubs = {"schema_version": "nanopub-evidence/v1", "case_id": case_identifier(case),
                "generated_at": created, "assertions": assertions,
                "trig_export": {"eligible_assertion_ids": eligible_ids,
                                "withheld_assertion_ids": [item["assertion_id"] for item in assertions if not eligible_for_trig(item)],
                                "policy": "Withhold unsupported, conflicting, non-atomic, insufficient, misaligned, direction-suspect or qualifier-deficient candidates; retain them in JSON for review."}}
    sources_best = [fragment for assertion in assertions for fragment in assertion.get("evidence", [])]
    # Deduplicate sources while retaining all claim-to-source links in evidence_map.
    unique_sources = list({item.get("evidence_id"): item for item in sources_best}.values())
    result = initial_result(case)
    result.update({
        "case_id": case_identifier(case), "assertions": assertions, "nanopublications": assertions,
        "document": {"sources": sources, "candidate_count": len(selected)},
        "sources": unique_sources, "conflicts": [],
        "uncertainty": [*quality["source_uncertainty"]],
        "artifacts": {"nanopubs": "nanopubs.json", "trig": "nanopubs.trig", "assertions_markdown": "assertions.md",
                      "evidence_map": "evidence_map.json", "sources": "sources.json", "quality_report": "quality_report.json",
                      "verification": "verification.json", "manual_review": "manual_review.md", "run_manifest": "run_manifest.json"},
        "metrics": {"assertions": len(assertions), "model_requests": model_request_count(work)},
    })
    for assertion in assertions:
        if assertion["evidence_type"] == "conflicting":
            result["conflicts"].append({"assertion_id": assertion["assertion_id"], "evidence": assertion["evidence"],
                                        "resolution": "Not resolved automatically; both evidence anchors retained."})
        if assertion["evidence_type"] == "unsupported":
            add_uncertainty(result, assertion["assertion_id"], "No supporting fragment accepted; assertion retained as unsupported.",
                            **assertion.get("provenance", {}))
    for item in bind_errors:
        add_uncertainty(result, item.get("seg_id", "response binding"), json.dumps(item, ensure_ascii=False))
    for seg_id in quality["missing_response_segments"]:
        segment = next(item for item in selected if item["seg_id"] == seg_id)
        add_uncertainty(result, seg_id, "No semantic response was received; no assertions fabricated.",
                        page=segment["page"], block_id=segment["block_id"])
    for segment in excluded:
        add_uncertainty(result, segment["seg_id"], "Excluded by explicit budget triage; no assertions generated.",
                        page=segment["page"], block_id=segment["block_id"])
    if not selected:
        add_uncertainty(result, "Assertion candidates", "No eligible source candidate was supplied; no assertion can be determined.")
    partial_reasons = []
    if quality["missing_response_segments"] or quality["budget_excluded_segments"]:
        partial_reasons.append("requested candidate coverage is incomplete")
    if bind_errors:
        partial_reasons.append("one or more evidence bindings failed")
    if any(item["quality"]["requires_manual_review"] for item in assertions):
        partial_reasons.append("mechanical quality checks require review")
    if not assertions:
        partial_reasons.append("no accepted assertions")
    result["status"] = "cannot_determine" if not selected else "partial" if partial_reasons or not assertions else "success"
    result["status_reason"] = ("Cannot determine: no eligible assertion candidate was supplied." if not selected else
                               "Partial: " + "; ".join(partial_reasons) if partial_reasons else
                               f"All {len(assertions)} assertions have controlled relations, resolvable evidence, required fields, and no mechanical quality flags.")
    add_change(result, "merge_nanopublication", f"Accepted {len(assertions)} deduplicated assertions from {len(responses)}/{len(selected)} candidate responses; missing coverage and all flags retained.")
    auto_populate_contract(case, result, assertions)
    errors, warnings = validate_result(case, result)
    quality["contract_errors"] = errors
    quality["contract_warnings"] = warnings
    if errors:
        result["status"] = "partial"
        result["status_reason"] += " Contract validation failed: " + " | ".join(errors)
    verification = {"valid": not errors and not partial_reasons, "contract_errors": errors, "contract_warnings": warnings,
                    "summary": {key: quality[key] for key in ("n_assertions", "atomic_rate", "evidence_sufficient_rate", "evidence_minimal_rate", "anchor_resolvable_rate", "fields_complete_rate", "controlled_relation_rate")},
                    "partial_reasons": partial_reasons, "binding_errors": bind_errors,
                    "missing_response_segments": quality["missing_response_segments"],
                    "budget_excluded_segments": quality["budget_excluded_segments"]}
    evidence_map = {"schema_version": "assertion-evidence-map/v1", "case_id": case_identifier(case),
                    "links": [{"assertion_id": assertion["assertion_id"], "evidence_type": assertion["evidence_type"],
                               "evidence": assertion["evidence"], "source_id": assertion["source"].get("paper_id")} for assertion in assertions]}
    for path, payload in ((output / "result.json", result), (output / "nanopubs.json", nanopubs),
                          (output / "sources.json", {"sources": sources}), (output / "quality_report.json", quality),
                          (output / "verification.json", verification), (output / "evidence_map.json", evidence_map)):
        write_json(path, payload)
    (output / "nanopubs.trig").write_text(trig_document(nanopubs, created), encoding="utf-8", newline="\n")
    (output / "assertions.md").write_text(assertions_markdown(nanopubs), encoding="utf-8", newline="\n")
    (output / "manual_review.md").write_text(manual_review_markdown(quality), encoding="utf-8", newline="\n")
    extraction_manifest_path = work / "nanopub" / "extraction_manifest.json"
    manifest = load_json(extraction_manifest_path) if extraction_manifest_path.is_file() else {
        "schema_version": "nanopub-run/v1", "source_manifest_status": "not_available_at_merge",
    }
    manifest["nanopublication"] = {
        "pipeline": "nanopub_pipeline.py", "generated_at": created, "status": result["status"],
        "assertions": len(assertions), "candidate_segments": len(selected),
        "received_response_segments": len(responses), "excluded_segments": len(excluded),
        "contract_errors": len(errors), "binding_errors": len(bind_errors),
        "outputs": ["result.json", "nanopubs.json", "nanopubs.trig", "assertions.md", "evidence_map.json", "sources.json", "quality_report.json", "verification.json", "manual_review.md"],
    }
    write_json(output / "run_manifest.json", manifest)
    return result, nanopubs, quality


def command_merge(args: argparse.Namespace) -> int:
    started = time.monotonic()
    result, _, quality = merge_assertions(load_json(args.case), Path(args.work), Path(args.output), args.source_review)
    result["metrics"]["merge_elapsed_s"] = round(time.monotonic() - started, 3)
    write_json(Path(args.output) / "result.json", result)
    print(json.dumps({"status": result["status"], "assertions": result["metrics"]["assertions"],
                      "contract_errors": quality["contract_errors"], "binding_errors": quality["binding_errors"],
                      "manual_review_items": len(quality["review"])}, ensure_ascii=False))
    return 0


def command_verify(args: argparse.Namespace) -> int:
    case, output, work = load_json(args.case), Path(args.output), Path(args.work)
    result = load_json(output / "result.json")
    nanopubs = load_json(output / "nanopubs.json")
    lookup = evidence_lookup_from_pool(work / "nanopub" / "batches")
    quality = audit_assertions(nanopubs["assertions"], lookup, case)
    assertions = nanopubs["assertions"]
    expected_trig = trig_document(nanopubs, nanopubs["generated_at"])
    current_trig = (output / "nanopubs.trig").read_text(encoding="utf-8") if (output / "nanopubs.trig").is_file() else ""
    result["assertions"] = assertions
    result["nanopublications"] = assertions
    auto_populate_contract(case, result, assertions)
    errors, warnings = validate_result(case, result)
    quality["contract_errors"] = errors
    quality["contract_warnings"] = warnings
    deterministic = {
        "trig_matches_json": current_trig == expected_trig,
        "trig_graph_types_present": all(token in current_trig for token in (":head>", ":assertion>", ":provenance>", ":pubinfo>")) if any(eligible_for_trig(item) for item in assertions) else True,
        "assertion_ids_unique": len({item["assertion_id"] for item in assertions}) == len(assertions),
        "binding_errors_not_recomputed": "Run merge after new responses to include binding diagnostics; verify audits persisted assertions only.",
    }
    critical = [item for item in assertions if set(item["review_flags"]) & FATAL_FLAGS]
    previous_status = result.get("status")
    result["status"] = "partial" if errors or critical or previous_status == "partial" else previous_status if previous_status in {"cannot_determine", "refused"} else "success"
    if errors or critical:
        result["status_reason"] = "Verification requires correction: " + " | ".join(errors + [f"{len(critical)} assertions have fatal quality flags."])
    result["metrics"]["assertions"] = len(assertions)
    add_change(result, "verify_nanopublication", f"Recomputed quality and TriG equality; contract errors={len(errors)}, fatal assertions={len(critical)}.")
    verification = {"valid": not errors and not critical and all(value is True for key, value in deterministic.items() if key in {"trig_matches_json", "trig_graph_types_present", "assertion_ids_unique"}),
                    "contract_errors": errors, "contract_warnings": warnings, "deterministic_exports": deterministic,
                    "summary": {key: quality[key] for key in ("n_assertions", "atomic_rate", "evidence_sufficient_rate", "evidence_minimal_rate", "anchor_resolvable_rate", "fields_complete_rate", "controlled_relation_rate")}}
    for path, payload in ((output / "result.json", result), (output / "nanopubs.json", nanopubs),
                          (output / "quality_report.json", quality), (output / "verification.json", verification)):
        write_json(path, payload)
    (output / "assertions.md").write_text(assertions_markdown(nanopubs), encoding="utf-8", newline="\n")
    (output / "manual_review.md").write_text(manual_review_markdown(quality), encoding="utf-8", newline="\n")
    print(json.dumps(verification, ensure_ascii=False))
    return 0 if verification["valid"] else 1


def command_export(args: argparse.Namespace) -> int:
    output = Path(args.output)
    nanopubs = load_json(output / "nanopubs.json")
    (output / "nanopubs.trig").write_text(trig_document(nanopubs, nanopubs["generated_at"]), encoding="utf-8", newline="\n")
    (output / "assertions.md").write_text(assertions_markdown(nanopubs), encoding="utf-8", newline="\n")
    print(json.dumps({"status": "exported", "assertions": len(nanopubs["assertions"]), "output": str(output)}))
    return 0


def common_paths(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--output", default="/app/output")
    parser.add_argument("--work", default="/app/work")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser("prepare", help="Materialize located source candidates and source metadata.")
    common_paths(prepare)
    prepare.add_argument("--extracted-dir", required=True)
    prepare.set_defaults(func=command_prepare)
    plan = sub.add_parser("plan", help="Triage scope and create model-only semantic batches.")
    common_paths(plan)
    plan.add_argument("--batch-size", type=int, default=8)
    plan.add_argument("--max-batch-chars", type=int, default=6000)
    plan.add_argument("--max-batches", type=int, default=40)
    plan.add_argument("--seconds-per-segment", type=float, default=15.0)
    plan.add_argument("--elapsed-seconds", type=float, default=0.0)
    plan.add_argument("--budget-seconds", type=float, default=840.0)
    plan.set_defaults(func=command_plan)
    merge = sub.add_parser("merge", help="Bind model assertions to exact evidence and export all artifacts.")
    common_paths(merge)
    merge.add_argument("--source-review", type=Path)
    merge.set_defaults(func=command_merge)
    verify = sub.add_parser("verify", help="Recompute quality and deterministic export checks.")
    common_paths(verify)
    verify.set_defaults(func=command_verify)
    export = sub.add_parser("export", help="Regenerate TriG and Markdown from nanopubs.json.")
    export.add_argument("--output", default="/app/output")
    export.set_defaults(func=command_export)
    args = parser.parse_args()
    try:
        return int(args.func(args))
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
