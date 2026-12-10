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
from uuid import uuid4

from case_io import (
    add_change, add_uncertainty, case_identifier, continuing_result, contract_document,
    contract_specs, initial_result, is_empty, load_json, source_fingerprint, utc_now,
    validate_result, value_spec_errors, write_json,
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
ASSERTION_ID_VERSION = "source-spo-qualifiers-evidence-anchors/v2"
FATAL_FLAGS = {
    "not_atomic", "unresolved_reference", "unresolvable_anchor", "quote_mismatch",
    "unsupported", "conflicting", "missing_required_field", "relation_not_controlled",
    "assertion_id_mismatch", "source_missing", "cell_mismatch", "unverified_cell",
    "cell_quote_mismatch",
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
    item["id"]: item["pattern"] + (
        "|" + "|".join(re.escape(str(clue)) for clue in item.get("target_clues", []))
        if item.get("target_clues") else ""
    )
    for group in ("negation_qualifiers", "scope_qualifiers")
    for item in RULES.get(group, [])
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


def probable_prose(text: Any) -> bool:
    normalized = norm(text)
    return (len(normalized) >= 100 and len(normalized.split()) >= 12
            and len(re.findall(r"[.!?。！？](?:\s|$)", normalized)) >= 2)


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
        non_claim_blocks = {
            str(item["block_id"]) for item in [*document.get("authors", []), *document.get("affiliations", [])]
            if isinstance(item, dict) and item.get("block_id") and not probable_prose(item.get("text"))
        }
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
                        "table_matrix": deepcopy(table.get("matrix", [])) if kind == "table" and table else None,
                    })
        # Cross-block evidence is limited to real candidate anchors and table rows.
    ids = [item["seg_id"] for item in candidates]
    duplicates = [key for key, value in Counter(ids).items() if value > 1]
    if duplicates:
        raise ValueError(f"Duplicate candidate IDs: {duplicates[:5]}")
    return candidates, sources


def make_task_evidence(documents: list[tuple[Path, dict[str, Any]]], sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Retain actual text blocks needed by QA/translation, without making them NP claims."""
    indexed: list[dict[str, Any]] = []
    for (source_path, document), source in zip(documents, sources):
        for page in document.get("pages", []):
            blocks = {block.get("block_id"): block for block in page.get("blocks", [])}
            ordered = list(page.get("ordered_block_ids", []))
            ordered.extend(block_id for block_id in blocks if block_id not in ordered)
            for block_id in ordered:
                block = blocks.get(block_id, {})
                kind = block.get("kind", "text")
                table = next((item for item in document.get("tables", []) if item.get("table_id") == block_id), None)
                text = table_text(table) if kind == "table" and table else block.get("text", "")
                if not str(text).strip():
                    continue
                safe_block = re.sub(r"[^A-Za-z0-9_-]+", "_", str(block_id))
                indexed.append({
                    "candidate_id": f"source_{source['paper_id']}_{safe_block}",
                    "paper_id": source["paper_id"], "page": page.get("page"), "block_id": block_id,
                    "bbox": block.get("bbox"), "source_tool": block.get("source_tool") or page.get("source_tool"),
                    "source_artifact": source_path.name, "kind": kind, "text": str(text).strip(),
                    "table_id": block_id if kind == "table" else None,
                    "table_matrix": deepcopy(table.get("matrix", [])) if table else None,
                })
    return indexed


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
            "candidate_id": item["seg_id"], "paper_id": item["paper_id"], "page": item["page"], "block_id": item["block_id"],
            "bbox": item["bbox"], "table_id": item.get("table_id"), "cell": item.get("cell"),
            "table_matrix": deepcopy(item.get("table_matrix")),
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


NP_FIELD_KEYS = {"assertions", "nanopubs", "nanopublications", "claims", "triples", "knowledgegraph"}
DIRECT_TASK_KEYS = {
    "answer", "answers", "translation", "translations", "summary", "question", "questions",
    "result", "results", "output", "payload", "data", "extraction", "records", "items",
    "title", "abstract", "authors", "tables", "markdown", "document",
}


def task_text_from_inputs(case: dict[str, Any], output: Path, explicit_task: str | None = None) -> str:
    """Read actual task instructions, not a domain label or prepared answer."""
    candidates: list[Any] = [explicit_task, case.get("task_path"), case.get("task_file"), case.get("task")]
    prior_path = output / "result.json"
    if prior_path.is_file():
        prior = load_json(prior_path)
        if isinstance(prior, dict) and isinstance(prior.get("input"), dict):
            candidates.append(prior["input"].get("task_path"))
    candidates.extend(case.get(key) for key in ("task_text", "instructions", "prompt", "question", "questions"))
    texts: list[str] = []
    for value in candidates:
        if isinstance(value, dict):
            value = json.dumps(value, ensure_ascii=False)
        if isinstance(value, list):
            value = "\n".join(str(item) for item in value)
        if not isinstance(value, str) or not value.strip():
            continue
        path_text = value.strip()
        if len(path_text) <= 4096 and "\n" not in path_text:
            try:
                path = Path(path_text)
                if path.is_file():
                    value = path.read_text(encoding="utf-8-sig")
                elif path.suffix.lower() in {".md", ".txt"} or path.is_absolute():
                    continue
            except OSError:
                pass
        if value not in texts:
            texts.append(value)
    return "\n".join(texts)


def schema_field_names(specs: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for name, spec in specs.items():
        names.add(re.sub(r"[^a-z0-9]", "", name.casefold()))
        if isinstance(spec, dict):
            if isinstance(spec.get("properties"), dict):
                names.update(schema_field_names(spec["properties"]))
            if isinstance(spec.get("items"), dict) and isinstance(spec["items"].get("properties"), dict):
                names.update(schema_field_names(spec["items"]["properties"]))
    return names


def current_task_scope(work: Path, run_id: str, case: dict[str, Any] | None = None,
                       output: Path | None = None, explicit_task: str | None = None) -> dict[str, Any]:
    path = work / "task_scope.json"
    if not path.is_file():
        return {}
    scope = load_json(path)
    if not isinstance(scope, dict) or scope.get("run_id") != run_id:
        raise ValueError("task_scope.json must belong to the current run_id; do not reuse a prior repetition's scope.")
    quote = scope.get("task_quote")
    if not isinstance(quote, str) or not quote.strip():
        raise ValueError("task_scope.task_quote must be an exact quote from the actual task instructions.")
    if case is not None and output is not None:
        task_text = task_text_from_inputs(case, output, explicit_task)
        if not task_text or aligned_quote(task_text, quote)[0] is None:
            raise ValueError("task_scope.task_quote does not resolve to the actual task instructions.")
    return scope


def nanopublication_required(case: dict[str, Any], output: Path, work: Path | None,
                             run_id: str, explicit_task: str | None = None) -> bool:
    if work is not None:
        scope = current_task_scope(work, run_id, case, output, explicit_task)
        if "nanopublication_required" in scope:
            if not isinstance(scope["nanopublication_required"], bool):
                raise ValueError("task_scope.nanopublication_required must be Boolean.")
            return scope["nanopublication_required"]
    specs = contract_specs(case)
    names = schema_field_names(specs)
    if names & NP_FIELD_KEYS:
        return True
    task_text = task_text_from_inputs(case, output, explicit_task)
    if re.search(r"\bnanopub(?:lication)?s?\b|纳米出版|纳米知识发布|科研断言|断言拆|三元组|知识图谱|知识结构化|"
                 r"\bclaim\s+extraction\b|\batomic\s+claims?\b|\bassertions?\b|\btriples?\b|\btrig\b", task_text, re.I):
        return True
    if names & {"answer", "answers", "translation", "translations"}:
        return False
    if task_text and names & DIRECT_TASK_KEYS:
        return False
    return True


def initial_budget(candidates: list[dict[str, Any]], elapsed_s: float, seconds_per_segment: float = 15.0) -> dict[str, Any]:
    projection = elapsed_s + len(candidates) * seconds_per_segment
    return {
        "schema_version": "nanopub-budget/v1", "candidate_segments": len(candidates),
        "elapsed_before_model_s": round(elapsed_s, 3), "heuristic_seconds_per_segment": seconds_per_segment,
        "projection_is_heuristic": True, "projected_total_s": round(projection, 3),
        "budget_seconds": 360.0, "budget_scope": "General Nanopublication stage after PDF extraction and direct task completion; projection is not observed latency.",
        "projected_over_budget": projection > 360.0,
        "request_ceiling": {"task_scope_and_direct_fields": 12, "assertion_batches": 32,
                            "evidence_batches": 6, "source_completion": 4, "retry_and_finalize_reserve": 10},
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


def batch_record(batch_segments: list[dict[str, Any]], all_candidates: list[dict[str, Any]], index: int,
                 run_id: str) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "batch_id": f"batch_{index:03d}",
        "instructions": (
            "Copy the supplied run_id into the response. Never reuse a response from another run or repetition. "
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
                  reason: str, excluded: list[dict[str, Any]] | None = None,
                  *, fingerprint: str, run_id: str) -> dict[str, Any]:
    result = continuing_result(case, output, fingerprint, run_id=run_id)
    # Only pipeline-owned fields are reset. Case answers, translations, input
    # metadata, parsing fields, provenance and prior change records survive.
    result.update({"status": "partial", "status_reason": reason, "assertions": [], "nanopublications": []})
    input_data = result.get("input", {}) if isinstance(result.get("input"), dict) else {}
    input_data.update({"candidate_segments": len(candidates), "excluded_segments": len(excluded or [])})
    result["input"] = input_data
    document = result.get("document", {}) if isinstance(result.get("document"), dict) else {}
    document["sources"] = sources
    result["document"] = document
    artifacts = result.get("artifacts", {}) if isinstance(result.get("artifacts"), dict) else {}
    artifacts.update({"run_id": run_id, "source_fingerprint": fingerprint})
    result["artifacts"] = artifacts
    for excluded_segment in excluded or []:
        add_uncertainty(result, excluded_segment["seg_id"],
                        "Excluded by explicit budget triage; no assertion was generated."
                        + (" This segment belongs to the required task scope." if excluded_segment.get("required") else ""),
                        page=excluded_segment["page"], block_id=excluded_segment["block_id"])
    add_change(result, "prepare_nanopublication", reason)
    write_json(output / "result.json", result)
    return result


def command_prepare(args: argparse.Namespace) -> int:
    started = time.monotonic()
    case = load_json(args.case)
    output, work = Path(args.output), Path(args.work)
    extracted_dir = Path(args.extracted_dir)
    output.mkdir(parents=True, exist_ok=True)
    documents = load_documents(extracted_dir)
    fingerprint = source_fingerprint([document for _, document in documents])
    extracted_prior = None
    expected_run_id = None
    if (extracted_dir / "result.json").is_file():
        extracted_prior = continuing_result(case, extracted_dir, fingerprint)
        expected_run_id = extracted_prior["artifacts"]["run_id"]
    if (output / "result.json").is_file():
        prior = continuing_result(case, output, fingerprint, run_id=expected_run_id)
    else:
        prior = extracted_prior or initial_result(case)
    artifacts = prior.setdefault("artifacts", {})
    run_id = artifacts.get("run_id") or "run_" + uuid4().hex
    artifacts.update({"run_id": run_id, "source_fingerprint": fingerprint})
    write_json(output / "result.json", prior)
    candidates, sources = make_candidates(documents)
    task_evidence = make_task_evidence(documents, sources)
    nano_work = work / "nanopub"
    budget = initial_budget(candidates, 0.0)
    write_json(nano_work / "candidates.json", {
        "run_id": run_id, "source_fingerprint": fingerprint,
        "candidates": candidates, "sources": sources,
    })
    write_json(nano_work / "task_evidence.json", {
        "run_id": run_id, "source_fingerprint": fingerprint, "candidates": task_evidence,
        "order": "Reading-order blocks, followed by source blocks not present in ordered_block_ids; these are evidence candidates, not accepted assertions.",
    })
    requires_np = nanopublication_required(case, output, None, run_id, getattr(args, "task", None))
    write_json(work / "task_contract.json", {
        "run_id": run_id, "case_id": case_identifier(case), "task_path": getattr(args, "task", None),
        "output_contract": contract_document(case), "contract_fields": list(contract_specs(case)),
        "nanopublication_required_inferred": requires_np,
        "direct_evidence_file": str(nano_work / "task_evidence.json"),
        "next": "Read the actual task and write task_scope.json with this run_id, exact task_quote, required pages/candidates and nanopublication_required. Then preserve direct answers through task-complete; do not write prepared answers.",
    })
    extraction_manifest_path = extracted_dir / "run_manifest.json"
    if extraction_manifest_path.is_file():
        write_json(nano_work / "extraction_manifest.json", load_json(extraction_manifest_path))
    write_json(nano_work / "budget_initial.json", budget)
    result = write_partial(output, case, candidates, sources,
                           f"Prepared {len(candidates)} assertion candidates and {len(task_evidence)} direct-task evidence blocks; semantic responses are pending.",
                           fingerprint=fingerprint, run_id=run_id)
    result.setdefault("metrics", {}).update({
        "prepare_elapsed_s": round(time.monotonic() - started, 3), "model_requests": model_request_count(work),
    })
    if not candidates:
        if task_evidence and not requires_np:
            result["status"] = "partial"
            result["status_reason"] = "No generic assertion candidate passed the filters, but actual text blocks remain available for the requested QA/translation fields."
        else:
            result["status"] = "cannot_determine"
            result["status_reason"] = "No eligible scientific-claim candidate passed the source-text filters; inspect OCR, page scope and extraction artifacts."
        add_uncertainty(result, "Assertion candidates", "No eligible generic assertion candidate was found; no scientific assertion was generated.")
    write_json(output / "result.json", result)
    write_json(output / "sources.json", {"sources": sources})
    print(json.dumps({"status": "prepared", "candidates": len(candidates), "direct_task_evidence": len(task_evidence),
                      "run_id": run_id, "budget": budget,
                      "next": "Create current-run task_scope.json, run plan, save evidence-bound direct fields with task-complete, then process only current-run semantic batches."}, ensure_ascii=False))
    return 0


def command_plan(args: argparse.Namespace) -> int:
    if not 1 <= args.batch_size <= 8 or not 100 <= args.max_batch_chars <= 6000 or not 1 <= args.max_batches <= 32:
        raise ValueError("Require batch-size 1..8, max-batch-chars 100..6000, and max-batches 1..32.")
    case, work, output = load_json(args.case), Path(args.work), Path(args.output)
    payload = load_json(work / "nanopub" / "candidates.json")
    candidates, sources = payload["candidates"], payload["sources"]
    run_id, fingerprint = payload.get("run_id"), payload.get("source_fingerprint")
    if not run_id or not fingerprint:
        raise ValueError("Candidate payload lacks current-run provenance; rerun prepare in an isolated work directory.")
    scope = current_task_scope(work, run_id, case, output, getattr(args, "task", None))
    requires_np = nanopublication_required(case, output, work, run_id, getattr(args, "task", None))
    task_payload = load_json(work / "nanopub" / "task_evidence.json")
    if task_payload.get("run_id") != run_id or task_payload.get("source_fingerprint") != fingerprint:
        raise ValueError("Direct-task evidence belongs to another extraction run; use a fresh work directory.")
    task_evidence = task_payload.get("candidates", [])
    raw_required_ids = scope.get("required_candidate_ids", [])
    if isinstance(raw_required_ids, str):
        raw_required_ids = [raw_required_ids]
    if not isinstance(raw_required_ids, list):
        raise ValueError("task_scope.required_candidate_ids must be a list of actual candidate IDs.")
    required_ids = {str(item) for item in raw_required_ids}
    raw_required_pages = scope.get("required_pages")
    required_pages = set(pe.parse_page_list(raw_required_pages) or []) if raw_required_pages not in (None, [], "") else set()
    known_ids = {item["seg_id"] for item in candidates} | {item["candidate_id"] for item in task_evidence}
    unknown_ids = sorted(required_ids - known_ids)
    if unknown_ids:
        raise ValueError(f"Required task anchors are absent from the actual source index: {unknown_ids[:5]}")
    required_blocks = {item["block_id"] for item in task_evidence if item["candidate_id"] in required_ids}
    required_blocks.update(item["block_id"] for item in candidates if item["seg_id"] in required_ids)
    for candidate in candidates:
        candidate["required"] = (candidate["seg_id"] in required_ids or candidate["block_id"] in required_blocks
                                 or candidate.get("page") in required_pages)
    available_pages = {item.get("page") for item in candidates} | {item.get("page") for item in task_evidence}
    unavailable_pages = sorted(required_pages - available_pages)
    if not candidates:
        empty_plan = {"schema_version": "nanopub-budget/v1", "run_id": run_id,
                      "requested_segments": 0, "selected_segments": 0, "excluded_segments": 0, "batches": 0,
                      "nanopublication_required": requires_np, "required_scope_uncovered": bool(unavailable_pages),
                      "unavailable_required_pages": unavailable_pages,
                      "status": "cannot_determine" if requires_np or not task_evidence else "partial",
                      "reason": "No eligible generic assertion candidates; direct-task evidence blocks remain available."
                                if task_evidence and not requires_np else
                                "No eligible source candidates; consult prepare uncertainty and extraction artifacts."}
        write_json(work / "nanopub" / "plan.json", {"run_id": run_id, "source_fingerprint": fingerprint,
                   "nanopublication_required": requires_np, "plan": empty_plan, "selected": [], "excluded": [], "sources": sources})
        (work / "nanopub" / "batches").mkdir(parents=True, exist_ok=True)
        (work / "nanopub" / "responses").mkdir(parents=True, exist_ok=True)
        result = write_partial(output, case, [], sources, empty_plan["reason"], fingerprint=fingerprint, run_id=run_id)
        result["status"] = empty_plan["status"]
        if requires_np or not task_evidence:
            add_uncertainty(result, "Assertion candidates", empty_plan["reason"])
        for page in unavailable_pages:
            add_uncertainty(result, f"Required page {page}", "The requested page has no indexed text block in the selected input scope.", page=page)
        write_json(output / "result.json", result)
        write_json(output / "budget_plan.json", empty_plan)
        print(json.dumps({"status": empty_plan["status"], "batches": 0, "reason": empty_plan["reason"],
                          "direct_task_evidence": len(task_evidence)}, ensure_ascii=False))
        return 0
    selected = sorted(candidates, key=lambda item: (item["priority"], item["page"], item["seg_id"]))
    excluded: list[dict[str, Any]] = []
    batches: list[list[dict[str, Any]]] = []
    projected = 0.0
    while selected:
        batches = pack_batches(selected, args.batch_size, args.max_batch_chars)
        projected = len(selected) * args.seconds_per_segment
        if projected <= args.budget_seconds and len(batches) <= args.max_batches:
            break
        optional = [item for item in selected if not item.get("required")]
        pool = optional or selected
        highest = max(item["priority"] for item in pool)
        index = max(index for index, item in enumerate(selected)
                    if item["priority"] == highest and (not optional or not item.get("required")))
        excluded.append(selected.pop(index))
    selected_ids = {item["seg_id"] for item in selected}
    selected = [item for item in candidates if item["seg_id"] in selected_ids]
    batches = pack_batches(selected, args.batch_size, args.max_batch_chars)
    required_excluded = [item["seg_id"] for item in excluded if item.get("required")]
    plan = {
        "schema_version": "nanopub-budget/v1", "run_id": run_id,
        "elapsed_before_plan_s": args.elapsed_seconds,
        "projection_is_heuristic": True, "heuristic_seconds_per_segment": args.seconds_per_segment, "budget_seconds": args.budget_seconds,
        "budget_scope": "General Nanopublication stage only; direct task fields are completed first.",
        "projected_total_s": round(projected, 3), "requested_segments": len(candidates),
        "selected_segments": len(selected), "excluded_segments": len(excluded), "batches": len(batches),
        "max_batches": args.max_batches, "batch_size": args.batch_size, "max_batch_chars": args.max_batch_chars,
        "estimated_request_ceiling": len(batches) + 32,
        "nanopublication_required": requires_np, "required_scope_uncovered": bool(required_excluded or unavailable_pages),
        "required_excluded_segments": required_excluded, "unavailable_required_pages": unavailable_pages,
        "source_priority": "actual task scope > abstract/conclusion > results > discussion > methods > introduction > references",
        "excluded": [{"seg_id": item["seg_id"], "page": item["page"], "block_id": item["block_id"],
                      "required": bool(item.get("required")), "section_title": item["section_title"]} for item in excluded],
    }
    if plan["estimated_request_ceiling"] > 64:
        raise ValueError("Planned request ceiling exceeds 64; lower --max-batches.")
    response_dir = work / "nanopub" / "responses"
    batch_dir = work / "nanopub" / "batches"
    previous_plan_path = work / "nanopub" / "plan.json"
    if previous_plan_path.is_file():
        previous = load_json(previous_plan_path)
        has_saved_work = any(list(directory.glob("*.json")) for directory in (batch_dir, response_dir))
        if previous.get("run_id") != run_id and has_saved_work:
            raise ValueError("A different run has saved batches/responses. Use a fresh work directory; do not overwrite or reuse them.")
    response_dir.mkdir(parents=True, exist_ok=True)
    for index, batch in enumerate(batches, 1):
        write_json(batch_dir / f"batch_{index:03d}.json", batch_record(batch, candidates, index, run_id))
    write_json(work / "nanopub" / "plan.json", {"run_id": run_id, "source_fingerprint": fingerprint,
               "nanopublication_required": requires_np, "plan": plan, "selected": selected, "excluded": excluded, "sources": sources})
    result = write_partial(output, case, selected, sources,
                           f"Planned {len(batches)} assertion batches for {len(selected)}/{len(candidates)} candidates; "
                           f"excluded={len(excluded)}; required_scope_uncovered={plan['required_scope_uncovered']}.", excluded,
                           fingerprint=fingerprint, run_id=run_id)
    result.setdefault("metrics", {}).update({"budget_projection": plan, "model_requests": model_request_count(work)})
    for page in unavailable_pages:
        add_uncertainty(result, f"Required page {page}", "The requested page has no indexed text block in the selected input scope.", page=page)
    write_json(output / "result.json", result)
    write_json(output / "budget_plan.json", plan)
    console_plan = {key: value for key, value in plan.items() if key != "excluded"}
    print(json.dumps({"status": "planned", "batches": len(batches), "selected": len(selected), "excluded": len(excluded),
                      "required_scope_uncovered": plan["required_scope_uncovered"], "run_id": run_id,
                      "batch_dir": str(batch_dir), "responses_dir": str(response_dir), "budget": console_plan}, ensure_ascii=False))
    return 0


def collect_responses(directory: Path, run_id: str) -> dict[str, dict[str, Any]]:
    if not directory.is_dir():
        raise FileNotFoundError(f"Semantic response directory is absent: {directory}")
    responses: dict[str, dict[str, Any]] = {}
    seen_batches: set[str] = set()
    for path in sorted(directory.glob("*.json")):
        payload = load_json(path)
        if not isinstance(payload, dict) or payload.get("run_id") != run_id:
            raise ValueError(f"Response {path.name} must contain the current run_id={run_id}; prior-run responses are not accepted.")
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


def identity_value(value: Any) -> Any:
    """Normalize text without conflating meaningful spaces in qualifiers."""
    if isinstance(value, dict):
        return {str(key): identity_value(value[key]) for key in sorted(value, key=str)}
    if isinstance(value, list):
        return [identity_value(item) for item in value]
    if isinstance(value, str):
        return unicodedata.normalize("NFKC", norm(value)).casefold()
    return value


def qualifier_identity(value: Any) -> dict[str, Any]:
    normalized = identity_value(normalize_qualifiers(value))
    normalized["conditions"] = sorted(
        normalized["conditions"],
        key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True),
    )
    return normalized


def anchor_identity(fragment: dict[str, Any]) -> dict[str, Any]:
    return identity_value({key: fragment.get(key) for key in (
        "candidate_id", "paper_id", "page", "block_id", "bbox", "artifact",
        "table_id", "cell", "source_tool",
    )})


def assertion_identity(triple: dict[str, Any], quotes: list[str], qualifiers: Any,
                       source_id: Any, evidence: list[dict[str, Any]], statement: str = "") -> dict[str, Any]:
    qualifier_text = json.dumps(qualifiers, ensure_ascii=False) + " " + statement
    return {
        "version": ASSERTION_ID_VERSION,
        "qualifier_cues": sorted(label for label, pattern in QUALIFIER_PATTERNS.items()
                                 if re.search(pattern, qualifier_text, re.I)),
        "statement_numeric_cues": sorted(NUMBER_RE.findall(norm(statement))),
        "subject": identity_value(triple.get("subject")),
        "predicate": identity_value(triple.get("predicate")),
        "object": identity_value(triple.get("object")),
        "qualifiers": qualifier_identity(qualifiers),
        "source_id": identity_value(source_id),
        "evidence_quotes": sorted(canon(item) for item in quotes),
        "evidence_anchors": sorted(
            (anchor_identity(item) for item in evidence),
            key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True),
        ),
    }


def assertion_source_identity(source: dict[str, Any]) -> dict[str, Any]:
    provenance = source.get("provenance", {}) if isinstance(source.get("provenance"), dict) else {}
    version = source.get("version", {}) if isinstance(source.get("version"), dict) else {}
    return {"paper_id": source.get("paper_id"), "sha256": provenance.get("sha256"),
            "version": version.get("label")}


def make_assertion_id(triple: dict[str, Any], quotes: list[str], qualifiers: Any = None,
                      source_id: Any = None, evidence: list[dict[str, Any]] | None = None,
                      statement: str = "") -> str:
    canonical = assertion_identity(triple, quotes, qualifiers, source_id, evidence or [], statement)
    encoded = json.dumps(canonical, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")
    return "np_" + hashlib.sha256(encoded).hexdigest()[:12]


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


def bind_evidence_fragment(fragment: Any, lookup: dict[str, dict[str, Any]], context: dict[str, Any],
                           errors: list[dict[str, Any]]) -> dict[str, Any]:
    """Resolve quote and position from the source index, never from model coordinates."""
    if not isinstance(fragment, dict):
        errors.append({**context, "code": "invalid_evidence_fragment"})
        fragment = {}
    candidate_id = fragment.get("candidate_id")
    candidate = lookup.get(str(candidate_id))
    if candidate is None:
        errors.append({**context, "code": "unresolvable_anchor", "candidate_id": candidate_id})
        return {"evidence_id": "ev_unresolved_" + text_hash(str(candidate_id))[:10],
                "quote": fragment.get("quote"), "page": None, "block_id": None,
                "candidate_id": candidate_id, "cell": None, "anchor_error": "unresolvable_anchor"}
    raw_quote, quote_error = aligned_quote(str(candidate.get("text", "")), str(fragment.get("quote", "")))
    if quote_error:
        errors.append({**context, "code": quote_error, "candidate_id": candidate_id,
                       "quote": fragment.get("quote")})
    cell = candidate.get("cell")
    supplied_cell = fragment.get("cell")
    cell_error_start = len(errors)
    if supplied_cell is not None:
        if cell is not None and identity_value(cell) != identity_value(supplied_cell):
            errors.append({**context, "code": "cell_mismatch", "candidate_id": candidate_id})
        elif cell is None:
            matrix = candidate.get("table_matrix")
            valid = (isinstance(supplied_cell, dict) and isinstance(matrix, list)
                     and all(isinstance(supplied_cell.get(key), int) and not isinstance(supplied_cell.get(key), bool)
                             for key in ("row", "col")))
            row, col = (supplied_cell.get("row"), supplied_cell.get("col")) if isinstance(supplied_cell, dict) else (None, None)
            if not valid or row < 0 or col < 0 or row >= len(matrix) or not isinstance(matrix[row], list) or col >= len(matrix[row]):
                errors.append({**context, "code": "unverified_cell", "candidate_id": candidate_id})
                cell = None
            else:
                cell = {"row": row, "col": col}
                cell_text = str(matrix[row][col] or "")
                if cell_text and canon(cell_text) not in canon(raw_quote or fragment.get("quote")):
                    errors.append({**context, "code": "cell_quote_mismatch", "candidate_id": candidate_id})
    cell_errors = errors[cell_error_start:]
    evidence_id = "ev_" + text_hash(str(candidate_id) + "|" + (raw_quote or str(fragment.get("quote", ""))))[:12]
    return {
        "evidence_id": evidence_id, "candidate_id": candidate_id, "paper_id": candidate.get("paper_id"),
        "anchor_error": cell_errors[-1]["code"] if cell_errors else None,
        "quote": raw_quote or fragment.get("quote"),
        "page": candidate.get("page"), "block_id": candidate.get("block_id"), "bbox": candidate.get("bbox"),
        "source_tool": candidate.get("source_tool"), "artifact": candidate.get("source_artifact"),
        "table_id": candidate.get("table_id"), "cell": cell,
        "quote_verification": "raw_substring_after_layout_normalization" if not quote_error else quote_error,
    }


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
        item = bind_evidence_fragment(fragment, lookup, {"seg_id": segment["seg_id"]}, errors)
        if item.get("paper_id") and item["paper_id"] != segment["paper_id"]:
            errors.append({"seg_id": segment["seg_id"], "code": "unresolvable_anchor",
                           "candidate_id": item.get("candidate_id"), "detail": "Evidence belongs to another paper."})
            item["anchor_error"] = "unresolvable_anchor"
        bound.append(item)
        if isinstance(fragment, dict) and fragment.get("inference_chain"):
            inference_chains.append(fragment["inference_chain"])
    if raw.get("inference_chain"):
        inference_chains.append(raw["inference_chain"])
    source = deepcopy(sources[segment["paper_id"]])
    triple = {"subject": subject, "predicate": predicate, "object": obj}
    qualifiers = normalize_qualifiers(raw.get("qualifiers"))
    assertion_id = make_assertion_id(triple, [str(item.get("quote", "")) for item in bound],
                                     qualifiers, assertion_source_identity(source), bound, statement)
    assertion = {
        "assertion_id": assertion_id, "identity_version": ASSERTION_ID_VERSION, "statement": statement,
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
    entity_pattern = r"\b(?:[A-Z][A-Z0-9_]{1,}(?:[-+][A-Za-z0-9]+)*|[a-z]+[A-Z][A-Za-z0-9]*|[A-Z][a-z]+[A-Z][A-Za-z0-9]*|[A-Za-z]+\d+[A-Za-z0-9-]*|[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b"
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
            if fragment.get("anchor_error") in FATAL_FLAGS:
                flags.add(fragment["anchor_error"])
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
        expected_id = make_assertion_id(triple, all_quotes, assertion.get("qualifiers"),
                                        assertion_source_identity(source), evidence, statement)
        if assertion.get("identity_version") != ASSERTION_ID_VERSION:
            flags.add("assertion_id_mismatch")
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
            {"criterion": "anchor_and_quote_resolution", "passed": not flags & {"unresolvable_anchor", "quote_mismatch", "cell_mismatch", "unverified_cell", "cell_quote_mismatch"}, "detail": "Exact candidate IDs, normalized raw-substring verification and table-cell bounds/content checks."},
            {"criterion": "atomicity", "passed": not flags & {"not_atomic", "too_broad", "unresolved_reference"}, "detail": "Length, reference and compound-clause heuristics; passing does not prove semantic atomicity."},
        ]
        assertion["review_flags"] = sorted(flags)
        assertion["quality"] = {
            "atomic": not flags & {"not_atomic", "too_broad", "unresolved_reference"},
            "evidence_sufficient": not flags & {"insufficient_evidence", "unsupported", "quote_mismatch"},
            "evidence_minimal": not flags & {"not_minimal"},
            "anchor_resolvable": not flags & {"unresolvable_anchor", "quote_mismatch", "cell_mismatch", "unverified_cell", "cell_quote_mismatch"},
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
        evidence = assertion.get("evidence", [])
        quotes = [str(item.get("quote", "")) for item in evidence]
        triple = {"subject": assertion["subject"], "predicate": assertion["predicate"], "object": assertion["object"]}
        key_material = assertion_identity(triple, quotes, assertion.get("qualifiers"),
                                          assertion_source_identity(assertion.get("source", {})), evidence,
                                          assertion.get("statement", ""))
        # Different support modes and inferential status are retained rather
        # than silently relabelled as multi-source evidence during deduplication.
        key_material["evidence_type"] = assertion.get("evidence_type")
        key = hashlib.sha256(json.dumps(key_material, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")).hexdigest()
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
        and not set(assertion.get("review_flags", [])) & {
            "direction_suspect", "missing_qualifier", "assertion_id_mismatch", "indirect_without_chain",
        }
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


def field_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).casefold())


def value_at_path(value: Any, path: Iterable[Any]) -> Any:
    for part in path:
        if isinstance(value, dict) and isinstance(part, str) and part in value:
            value = value[part]
        elif isinstance(value, list) and isinstance(part, int) and not isinstance(part, bool) and 0 <= part < len(value):
            value = value[part]
        else:
            raise KeyError(f"Unresolvable result field path: {list(path)}")
    return value


AUTO_PARSE_FIELDS = {
    "title", "documenttitle", "papertitle", "abstract", "keywords", "authors", "authorlist",
    "affiliations", "affiliationlist", "sections", "sectiontree", "sectionhierarchy", "tables",
    "tablelist", "tabledata", "formulas", "formulalist", "equations", "equationlist", "references",
    "referencelist", "bibliography", "figures", "figurelist", "headersfooters", "runningmatter",
    "footnotes", "marginnotes", "continuations", "blocks", "contentblocks", "orderedblocks",
    "readingorder", "blockorder", "markdown", "pages", "document",
}
RUNTIME_FIELDS = {
    "caseid", "status", "statusreason", "input", "sources", "uncertainty", "conflicts",
    "fieldnotes", "changerecords", "metrics", "artifacts",
}
EVIDENCE_METADATA_FIELDS = {
    "evidence", "evidences", "sources", "citations", "quote", "page", "blockid", "bbox",
    "position", "location", "locator", "anchors", "tableid", "cell", "sourceid", "artifact",
    "uncertainty", "fieldnotes",
}


def task_field_paths(case: dict[str, Any], result: dict[str, Any]) -> list[list[Any]]:
    """Enumerate actual task values, excluding deterministic parsing and runtime fields."""
    paths: list[list[Any]] = []
    contract = contract_document(case)
    required_roots = set(contract.get("required", [])) if isinstance(contract, dict) and isinstance(contract.get("required"), list) else None
    nanopubs = result.get("nanopublications", [])

    def walk(value: Any, path: list[Any], required: bool) -> None:
        key = field_key(path[-1])
        if key in NP_FIELD_KEYS and value == nanopubs:
            return
        if key in EVIDENCE_METADATA_FIELDS and len(path) > 1:
            return
        if is_empty(value):
            if required:
                paths.append(path)
            return
        if isinstance(value, dict):
            for child, item in value.items():
                walk(item, [*path, child], True)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, [*path, index], True)
        else:
            paths.append(path)

    for name, spec in contract_specs(case).items():
        key = field_key(name)
        if key in RUNTIME_FIELDS or key in AUTO_PARSE_FIELDS:
            continue
        value = result.get(name)
        required = required_roots is None or name in required_roots
        if isinstance(spec, dict) and spec.get("required") is False:
            required = False
        if not required and is_empty(value):
            continue
        walk(value, [name], required)
    return paths


def audit_task_fields(case: dict[str, Any], result: dict[str, Any], record: Any) -> dict[str, Any]:
    """Recompute task coverage from the persisted record, not a claimed status string."""
    record = record if isinstance(record, dict) else {}
    bindings = record.get("bindings", []) if isinstance(record.get("bindings"), list) else []
    bound_paths = [tuple(path) for binding in bindings if isinstance(binding, dict)
                   for path in binding.get("field_paths", []) if isinstance(path, list)]
    negatives = record.get("negative_results", []) if isinstance(record.get("negative_results"), list) else []
    negative_by_path: dict[tuple[Any, ...], dict[str, Any]] = {}
    negative_errors: list[str] = []
    for item in negatives:
        path = item.get("field_path") if isinstance(item, dict) else None
        if not isinstance(path, list) or not path or not isinstance(item.get("reason"), str) or not item["reason"].strip():
            negative_errors.append("A negative result needs a field_path and an explicit reason.")
            continue
        status = item.get("status")
        if status not in {"not_reported", "not_applicable", "cannot_determine"}:
            negative_errors.append(f"Invalid negative-result status at {path}: {status}")
            continue
        if status == "not_reported" and not item.get("searched_scope"):
            negative_errors.append(f"not_reported requires searched_scope at {path}.")
            continue
        try:
            value = value_at_path(result, path)
        except KeyError:
            negative_errors.append(f"Negative-result path is absent: {path}")
            continue
        if not is_empty(value):
            negative_errors.append(f"Negative-result path has a non-empty value: {path}")
            continue
        negative_by_path[tuple(path)] = item
    unresolved = record.get("unresolved", []) if isinstance(record.get("unresolved"), list) else []
    unresolved_paths = [item.get("field_path") for item in unresolved
                        if isinstance(item, dict) and isinstance(item.get("field_path"), list)]
    unresolved_paths.extend(item.get("field_path") for item in negatives
                            if isinstance(item, dict) and item.get("status") == "cannot_determine"
                            and isinstance(item.get("field_path"), list))
    missing: list[list[Any]] = []
    unbound: list[list[Any]] = []
    for path in task_field_paths(case, result):
        key = tuple(path)
        value = value_at_path(result, path)
        if is_empty(value):
            if key not in negative_by_path:
                missing.append(path)
        elif not any(bound == key or key[:len(bound)] == bound for bound in bound_paths):
            unbound.append(path)
    translation_errors: list[str] = []
    units = record.get("translation_units", []) if isinstance(record.get("translation_units"), list) else []
    valid_units: list[dict[str, Any]] = []
    binding_ids = {item.get("binding_id") for item in bindings if isinstance(item, dict) and not item.get("anchor_error")}
    for unit in units:
        if not isinstance(unit, dict) or unit.get("binding_id") not in binding_ids or not isinstance(unit.get("field_path"), list):
            translation_errors.append("Each translation unit needs a valid binding_id and field_path.")
            continue
        text = unit.get("translated_text")
        if not isinstance(text, str) or not text.strip():
            translation_errors.append(f"Translation unit lacks translated_text: {unit.get('field_path')}")
            continue
        valid_units.append(unit)
        if unit.get("status") == "untranslated" or "[UNTRANSLATED]" in text:
            if not unit.get("reason"):
                translation_errors.append("An untranslated unit requires a reason.")
            else:
                translation_errors.append(f"Untranslated source remains at {unit.get('field_path')}: {unit['reason']}")
            continue
        try:
            target = value_at_path(result, unit["field_path"])
        except KeyError:
            translation_errors.append(f"Translation-unit target is absent: {unit.get('field_path')}")
            continue
        if isinstance(target, str) and norm(text) not in norm(target):
            translation_errors.append(f"Translation unit is not present in its contract field: {unit.get('field_path')}")
    for path in task_field_paths(case, result):
        if not any(token in str(path[-1]).casefold() for token in ("translat", "翻译", "译文")):
            continue
        value = value_at_path(result, path)
        if is_empty(value) or tuple(path) in negative_by_path:
            continue
        if not any(unit.get("field_path") == path and unit.get("status") != "untranslated"
                   and "[UNTRANSLATED]" not in str(unit.get("translated_text", "")) for unit in valid_units):
            translation_errors.append(f"No completed translation unit covers {path}.")
        if isinstance(value, str) and "[UNTRANSLATED]" in value and not any(
                unit.get("field_path") == path and "[UNTRANSLATED]" in str(unit.get("translated_text", "")) for unit in valid_units):
            translation_errors.append(f"Untranslated marker in {path} lacks a corresponding unit and reason.")
    complete = not any((missing, unbound, unresolved_paths, translation_errors, negative_errors,
                        record.get("binding_errors", []), record.get("reference_errors", [])))
    return {"complete": complete, "required_field_paths": task_field_paths(case, result),
            "missing_fields": missing, "unbound_fields": unbound, "unresolved_fields": unresolved_paths,
            "translation_errors": translation_errors, "negative_errors": negative_errors,
            "binding_errors": record.get("binding_errors", []), "reference_errors": record.get("reference_errors", [])}


def task_evidence_lookup(work: Path, run_id: str, fingerprint: str) -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    for filename in ("candidates.json", "task_evidence.json"):
        payload = load_json(work / "nanopub" / filename)
        if payload.get("run_id") != run_id or payload.get("source_fingerprint") != fingerprint:
            raise ValueError(f"{filename} belongs to another extraction run; use a fresh work directory.")
        for item in payload.get("candidates", []):
            candidate_id = item.get("seg_id") or item.get("candidate_id")
            normalized = {**item, "candidate_id": candidate_id, "text": item.get("text", item.get("source_text", ""))}
            if candidate_id in lookup and lookup[candidate_id] != normalized:
                raise ValueError(f"Conflicting task evidence candidate: {candidate_id}")
            lookup[str(candidate_id)] = normalized
    return lookup


def expand_task_references(value: Any, bindings: dict[str, dict[str, Any]], result: dict[str, Any],
                           checks: list[dict[str, Any]], path: list[Any] | None = None) -> Any:
    path = path or []
    if isinstance(value, list):
        return [expand_task_references(item, bindings, result, checks, [*path, index]) for index, item in enumerate(value)]
    if not isinstance(value, dict):
        return value
    if "$evidence_ref" in value:
        binding_id = value["$evidence_ref"]
        if binding_id not in bindings:
            raise ValueError(f"Unknown task evidence reference: {binding_id}")
        expanded = deepcopy(bindings[binding_id])
        if "fields" in value:
            fields = value["fields"]
            if not isinstance(fields, list) or not fields or any(not isinstance(key, str) for key in fields):
                raise ValueError("An evidence projection needs a non-empty fields array.")
            missing = [key for key in fields if key not in expanded]
            if missing:
                raise ValueError(f"Evidence projection requests unavailable fields: {missing}")
            expanded = {key: expanded[key] for key in fields}
        checks.append({"path": path, "binding_id": binding_id, "expected": deepcopy(expanded)})
        return expanded
    if value.get("$nanopubs_ref") is True:
        return deepcopy(result.get("nanopublications", []))
    if "$assertion_ref" in value:
        assertion_id = value["$assertion_ref"]
        match = next((item for item in result.get("nanopublications", []) if item.get("assertion_id") == assertion_id), None)
        if match is None:
            raise ValueError(f"Unknown current-run assertion reference: {assertion_id}")
        return deepcopy(match)
    return {key: expand_task_references(item, bindings, result, checks, [*path, key]) for key, item in value.items()}


def apply_task_completion(case: dict[str, Any], output: Path, work: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    plan_payload = load_json(work / "nanopub" / "plan.json")
    run_id, fingerprint = plan_payload.get("run_id"), plan_payload.get("source_fingerprint")
    result = continuing_result(case, output, fingerprint, run_id=run_id)
    lookup = task_evidence_lookup(work, run_id, fingerprint)
    completion_path = work / "task_completion.json"
    completion = load_json(completion_path) if completion_path.is_file() else {}
    if not isinstance(completion, dict):
        raise ValueError("task_completion.json must contain an object.")
    if completion and (completion.get("run_id") != run_id or completion.get("source_fingerprint") != fingerprint):
        raise ValueError("task_completion.json must match the current run_id and source_fingerprint.")
    patch = completion.get("result_patch", {})
    if not isinstance(patch, dict):
        raise ValueError("task_completion.result_patch must be an object.")
    allowed = set(contract_specs(case))
    protected = {"case_id", "status", "status_reason", "input", "document", "sources", "uncertainty",
                 "conflicts", "field_notes", "change_records", "metrics", "artifacts"} | NP_FIELD_KEYS
    unknown = sorted(set(patch) - allowed)
    disallowed = sorted(set(patch) & protected)
    if unknown or disallowed:
        raise ValueError(f"Task patch fields violate the original contract or pipeline ownership: unknown={unknown}, protected={disallowed}")
    bindings: list[dict[str, Any]] = []
    binding_map: dict[str, dict[str, Any]] = {}
    binding_errors: list[dict[str, Any]] = []
    raw_bindings = completion.get("evidence", [])
    if not isinstance(raw_bindings, list):
        raise ValueError("task_completion.evidence must be an array.")
    for raw in raw_bindings:
        if not isinstance(raw, dict) or not isinstance(raw.get("binding_id"), str) or not raw["binding_id"]:
            raise ValueError("Each task evidence item needs a non-empty binding_id.")
        binding_id = raw["binding_id"]
        if binding_id in binding_map:
            raise ValueError(f"Duplicate task binding_id: {binding_id}")
        raw_paths = raw.get("field_paths")
        if raw_paths is None and isinstance(raw.get("field_path"), list):
            raw_paths = [raw["field_path"]]
        if not isinstance(raw_paths, list) or not raw_paths or any(not isinstance(path, list) or not path for path in raw_paths):
            raise ValueError(f"Task binding {binding_id} needs field_path or non-empty field_paths.")
        if any(path[0] not in allowed or path[0] in protected for path in raw_paths):
            raise ValueError(f"Task binding {binding_id} points outside the allowed contract fields.")
        bound = bind_evidence_fragment(raw, lookup, {"field_paths": raw_paths}, binding_errors)
        binding = {"binding_id": binding_id, "field_paths": raw_paths, **bound}
        bindings.append(binding)
        binding_map[binding_id] = bound
    reference_checks: list[dict[str, Any]] = []
    expanded = expand_task_references(patch, binding_map, result, reference_checks)
    for name, value in expanded.items():
        if isinstance(value, dict) and isinstance(result.get(name), dict):
            merged = deepcopy(result[name])
            def merge_dict(target: dict[str, Any], updates: dict[str, Any]) -> None:
                for key, item in updates.items():
                    if isinstance(item, dict) and isinstance(target.get(key), dict):
                        merge_dict(target[key], item)
                    else:
                        target[key] = deepcopy(item)
            merge_dict(merged, value)
            result[name] = merged
        else:
            result[name] = deepcopy(value)
    for binding in bindings:
        for path in binding["field_paths"]:
            try:
                value = value_at_path(result, path)
            except KeyError:
                binding_errors.append({"code": "unresolvable_task_field", "binding_id": binding["binding_id"], "field_path": path})
                continue
            if is_empty(value):
                binding_errors.append({"code": "empty_bound_task_field", "binding_id": binding["binding_id"], "field_path": path})
    reference_errors: list[str] = []
    for check in reference_checks:
        try:
            actual = value_at_path(result, check["path"])
        except KeyError:
            reference_errors.append(f"Expanded evidence path is absent: {check['path']}")
            continue
        if actual != check["expected"]:
            reference_errors.append(f"Expanded evidence was altered at {check['path']}.")
    result["uncertainty"] = [item for item in result.get("uncertainty", [])
                             if not isinstance(item, dict) or not item.get("task_field")]
    record = {"run_id": run_id, "source_fingerprint": fingerprint, "bindings": bindings,
              "negative_results": completion.get("negative_results", []),
              "unresolved": completion.get("unresolved", []),
              "translation_units": completion.get("translation_units", []),
              "reference_checks": reference_checks, "reference_errors": reference_errors,
              "binding_errors": binding_errors,
              "nanopublication_required": bool(plan_payload.get("nanopublication_required", True))}
    # Negative searches and unresolved fields require actual, reviewable scope.
    actual_pages = {item.get("page") for item in lookup.values()}
    if not isinstance(record["negative_results"], list):
        record["binding_errors"].append({"code": "negative_results_must_be_array"})
    if not isinstance(record["unresolved"], list):
        record["binding_errors"].append({"code": "unresolved_must_be_array"})
    for item in record["negative_results"] if isinstance(record["negative_results"], list) else []:
        path = item.get("field_path") if isinstance(item, dict) else None
        if not isinstance(path, list) or not path or path[0] not in allowed or path[0] in protected:
            record["binding_errors"].append({"code": "negative_result_outside_contract", "field_path": path})
            continue
        searched = item.get("searched_scope", {}) if isinstance(item, dict) else {}
        if item.get("status") == "not_reported":
            if not isinstance(searched, dict):
                record["binding_errors"].append({"code": "negative_search_scope_must_be_object", "field_path": path})
                continue
            candidate_ids = searched.get("candidate_ids", [])
            pages = searched.get("pages", [])
            if not candidate_ids and not pages:
                record["binding_errors"].append({"code": "negative_search_scope_empty", "field_path": path})
            if not isinstance(candidate_ids, list) or any(str(candidate_id) not in lookup for candidate_id in candidate_ids):
                record["binding_errors"].append({"code": "unresolvable_negative_search_scope", "field_path": path})
            if not isinstance(pages, list) or any(not isinstance(page, int) or isinstance(page, bool) or page not in actual_pages for page in pages):
                record["binding_errors"].append({"code": "unresolvable_negative_search_pages", "field_path": path})
    for item in record["unresolved"] if isinstance(record["unresolved"], list) else []:
        path = item.get("field_path") if isinstance(item, dict) else None
        if not isinstance(path, list) or not path or path[0] not in allowed or path[0] in protected:
            record["binding_errors"].append({"code": "unresolved_outside_contract", "field_path": path})
            continue
        if not isinstance(item.get("reason"), str) or not item["reason"].strip():
            record["binding_errors"].append({"code": "unresolved_requires_reason", "field_path": path})
        try:
            value_at_path(result, path)
        except KeyError:
            record["binding_errors"].append({"code": "unresolved_field_absent", "field_path": path})
    report = audit_task_fields(case, result, record)
    record.update(report)
    field_notes = result.setdefault("field_notes", {})
    for item in record["negative_results"] if isinstance(record["negative_results"], list) else []:
        path = item.get("field_path")
        if isinstance(path, list) and path:
            reason = f"{item.get('status')}: {item.get('reason')}"
            field_notes[str(path[0])] = reason
            add_uncertainty(result, f"Task field {path}", reason, task_field=True, field_path=path)
    for path in record["missing_fields"] + record["unbound_fields"] + record["unresolved_fields"]:
        if not isinstance(path, list) or not path:
            continue
        field_notes[str(path[0])] = f"Task completion remains unresolved at {path}; no value was inferred without evidence."
        add_uncertainty(result, f"Task field {path}", "Missing, unbound or explicitly unresolved task value.", task_field=True, field_path=path)
    valid_task_sources = [item for item in bindings if not item.get("anchor_error")
                          and item.get("quote_verification") == "raw_substring_after_layout_normalization"
                          and isinstance(item.get("quote"), str)]
    source_values = result.get("sources", []) if isinstance(result.get("sources"), list) else []
    unique_sources: dict[str, Any] = {}
    for item in [*source_values, *valid_task_sources]:
        key = item.get("evidence_id") if isinstance(item, dict) and item.get("evidence_id") else json.dumps(item, ensure_ascii=False, sort_keys=True)
        unique_sources[str(key)] = item
    result["sources"] = list(unique_sources.values())
    nanopub_path = output / "nanopubs.json"
    nanopubs = load_json(nanopub_path) if nanopub_path.is_file() else {}
    np_done = isinstance(nanopubs, dict) and nanopubs.get("run_id") == run_id and nanopubs.get("source_fingerprint") == fingerprint
    np_pending = record["nanopublication_required"] and (not np_done or result.get("status") in {"partial", "cannot_determine", "refused"})
    if isinstance(result.get("input"), dict) and result["input"].get("encrypted"):
        result["status"] = "refused"
    elif not result.get("document") and not valid_task_sources:
        result["status"] = "cannot_determine"
    elif not record["complete"] or np_pending:
        result["status"] = "partial"
    else:
        result["status"] = "success"
    errors, warnings = validate_result(case, result)
    record["contract_errors"], record["contract_warnings"] = errors, warnings
    if errors:
        result["status"] = "partial"
    result["status_reason"] = (("Case-specific fields are complete with resolved evidence; required Nanopublication quality gates are satisfied."
                                if record["nanopublication_required"] else
                                "Case-specific fields are complete with resolved evidence; the actual task scope does not require Nanopublication output.")
                               if result["status"] == "success" else
                               "Case-specific completion is incomplete or a material/Nanopublication quality gate remains: "
                               + json.dumps({"missing": record["missing_fields"], "unbound": record["unbound_fields"],
                                             "unresolved": record["unresolved_fields"], "translation": record["translation_errors"],
                                             "binding_errors": record["binding_errors"], "contract_errors": errors,
                                             "nanopublication_pending": np_pending}, ensure_ascii=False))
    artifacts = result.setdefault("artifacts", {})
    artifacts["task_completion"] = record
    artifacts["task_completion_report"] = "task_completion.json"
    add_change(result, "task_contract_completion", f"Task fields complete={record['complete']}; bindings={len(bindings)}; contract_errors={len(errors)}.")
    write_json(output / "task_completion.json", {"case_id": case_identifier(case), **record})
    write_json(output / "result.json", result)
    return result, record


def command_task_complete(args: argparse.Namespace) -> int:
    result, record = apply_task_completion(load_json(args.case), Path(args.output), Path(args.work))
    print(json.dumps({"status": result["status"], "task_complete": record["complete"],
                      "missing_fields": record["missing_fields"], "unbound_fields": record["unbound_fields"],
                      "translation_errors": record["translation_errors"], "binding_errors": record["binding_errors"],
                      "contract_errors": record["contract_errors"]}, ensure_ascii=False))
    return 0


def auto_populate_contract(case: dict[str, Any], result: dict[str, Any], assertions: list[dict[str, Any]]) -> None:
    values = {
        "assertions": assertions, "nanopubs": assertions, "nanopublications": assertions,
        "claims": assertions, "triples": [{"subject": item["subject"], "predicate": item["predicate"], "object": item["object"]} for item in assertions],
        "knowledgegraph": {"assertions": assertions}, "sources": result.get("sources", []),
        "uncertainty": result.get("uncertainty", []), "conflicts": result.get("conflicts", []),
    }
    source_records = result.get("document", {}).get("sources", [])
    if isinstance(source_records, list) and len(source_records) == 1 and isinstance(source_records[0], dict):
        source = source_records[0]
        identifiers = source.get("identifiers", {}) if isinstance(source.get("identifiers"), dict) else {}
        version = source.get("version", {}) if isinstance(source.get("version"), dict) else {}
        authors = [(item.get("name") or item.get("raw_text")) if isinstance(item, dict) else str(item)
                   for item in source.get("authors", [])]
        values.update({"title": source.get("title"), "documenttitle": source.get("title"), "papertitle": source.get("title"),
                       "authors": authors, "authorlist": authors, "year": source.get("year"),
                       "publicationyear": source.get("year"), "doi": identifiers.get("doi"),
                       "version": version, "versionlabel": version.get("label"), "sourceversion": version.get("label"),
                       "journal": source.get("journal")})
    for name, spec in contract_specs(case).items():
        key = re.sub(r"[^a-z0-9]", "", name.casefold())
        if key not in values:
            continue
        value = values[key]
        if key in {"title", "documenttitle", "papertitle", "authors", "authorlist", "year", "publicationyear",
                   "doi", "version", "versionlabel", "sourceversion", "journal"} and is_empty(value):
            continue  # Never erase a known parsing value with an unverified empty replacement.
        errors = value_spec_errors(name, value, spec, contract_document(case))
        if errors and key == "version" and isinstance(value, dict):
            value = value.get("label")
            errors = value_spec_errors(name, value, spec, contract_document(case)) if value is not None else errors
        if errors:
            result.setdefault("field_notes", {})[name] = "Automatic nanopublication value did not satisfy schema: " + "; ".join(errors[:3])
            continue
        result[name] = value


def merge_assertions(case: dict[str, Any], work: Path, output: Path,
                     source_review_path: Path | None = None) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    plan_payload = load_json(work / "nanopub" / "plan.json")
    selected, excluded, sources = plan_payload["selected"], plan_payload["excluded"], plan_payload["sources"]
    run_id, fingerprint = plan_payload.get("run_id"), plan_payload.get("source_fingerprint")
    if not run_id or not fingerprint:
        raise ValueError("Plan lacks current-run provenance; rerun prepare/plan in an isolated work directory.")
    requires_np = bool(plan_payload.get("nanopublication_required", True))
    if source_review_path and source_review_path.is_file():
        reviewed = load_json(source_review_path)
        reviewed_items = reviewed.get("sources", reviewed) if isinstance(reviewed, dict) else reviewed
        if not isinstance(reviewed_items, list):
            raise ValueError("source_review must contain a sources array.")
        by_id = {item.get("paper_id"): item for item in reviewed_items if isinstance(item, dict) and item.get("paper_id")}
        protected_sources = []
        for item in sources:
            reviewed = deepcopy(by_id.get(item["paper_id"], item))
            # Paper identity and source-file hashes are extractor-owned facts.
            reviewed["paper_id"] = item["paper_id"]
            reviewed["provenance"] = deepcopy(item.get("provenance", {}))
            protected_sources.append(reviewed)
        sources = protected_sources
    responses = collect_responses(work / "nanopub" / "responses", run_id)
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
    quality["required_scope_uncovered"] = bool(plan_payload.get("plan", {}).get("required_scope_uncovered"))
    created = utc_now()
    eligible_ids = [item["assertion_id"] for item in assertions if eligible_for_trig(item)]
    nanopubs = {"schema_version": "nanopub-evidence/v1", "assertion_id_version": ASSERTION_ID_VERSION,
                "run_id": run_id, "source_fingerprint": fingerprint, "case_id": case_identifier(case),
                "generated_at": created, "assertions": assertions,
                "trig_export": {"eligible_assertion_ids": eligible_ids,
                                "withheld_assertion_ids": [item["assertion_id"] for item in assertions if not eligible_for_trig(item)],
                                "policy": "Withhold unsupported, conflicting, non-atomic, insufficient, misaligned, direction-suspect, qualifier-deficient, identity-invalid or inference-chain-deficient candidates; retain them in JSON for review."}}
    result = continuing_result(case, output, fingerprint, run_id=run_id)
    prior_uncertainty = result.get("uncertainty", []) if isinstance(result.get("uncertainty"), list) else []
    prior_conflicts = result.get("conflicts", []) if isinstance(result.get("conflicts"), list) else []
    prior_sources = result.get("sources", []) if isinstance(result.get("sources"), list) else []
    sources_best = [fragment for assertion in assertions for fragment in assertion.get("evidence", [])]
    unique_source_map: dict[str, Any] = {}
    for index, item in enumerate([*prior_sources, *sources_best]):
        if isinstance(item, dict):
            key = str(item.get("evidence_id") or "json:" + json.dumps(item, ensure_ascii=False, sort_keys=True))
        else:
            key = f"invalid-source-{index}"
        unique_source_map[key] = item
    document = result.get("document", {}) if isinstance(result.get("document"), dict) else {}
    document.update({"sources": sources, "candidate_count": len(selected)})
    artifacts = result.get("artifacts", {}) if isinstance(result.get("artifacts"), dict) else {}
    artifacts.update({"result": "result.json", "nanopubs": "nanopubs.json", "trig": "nanopubs.trig",
                      "assertions_markdown": "assertions.md", "evidence_map": "evidence_map.json", "sources": "sources.json",
                      "quality_report": "quality_report.json", "verification": "verification.json",
                      "manual_review": "manual_review.md", "run_manifest": "run_manifest.json"})
    metrics = result.get("metrics", {}) if isinstance(result.get("metrics"), dict) else {}
    metrics.update({"assertions": len(assertions), "model_requests": model_request_count(work)})
    result.update({
        "case_id": case_identifier(case), "assertions": assertions, "nanopublications": assertions,
        "document": document, "sources": list(unique_source_map.values()), "conflicts": prior_conflicts,
        "uncertainty": [*prior_uncertainty, *quality["source_uncertainty"]],
        "artifacts": artifacts, "metrics": metrics,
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
    if requires_np and (quality["missing_response_segments"] or quality["budget_excluded_segments"]):
        partial_reasons.append("requested candidate coverage is incomplete")
    if requires_np and bind_errors:
        partial_reasons.append("one or more evidence bindings failed")
    if requires_np and any(item["quality"]["requires_manual_review"] for item in assertions):
        partial_reasons.append("mechanical quality checks require review")
    if requires_np and not assertions:
        partial_reasons.append("no accepted assertions")
    if quality["required_scope_uncovered"]:
        partial_reasons.append("one or more explicitly required task scopes are not covered")
    auto_populate_contract(case, result, assertions)
    task_report = audit_task_fields(case, result, result.get("artifacts", {}).get("task_completion"))
    quality["task_completion"] = task_report
    if not task_report["complete"]:
        partial_reasons.append("one or more case-specific contract fields are missing, unbound or unresolved")
    if not result.get("document") and not result.get("sources"):
        result["status"] = "cannot_determine"
    elif not requires_np:
        result["status"] = "partial" if partial_reasons else "success"
    else:
        result["status"] = "cannot_determine" if not selected else "partial" if partial_reasons or not assertions else "success"
    result["status_reason"] = (
        "Cannot determine: no eligible source or assertion candidate was supplied."
        if result["status"] == "cannot_determine" else
        "Partial: " + "; ".join(partial_reasons) if partial_reasons else
        "The requested case-specific fields are complete; optional Nanopublication diagnostics remain separately available."
        if not requires_np else
        f"All {len(assertions)} assertions have controlled relations, resolvable evidence, required fields, and no mechanical quality flags."
    )
    add_change(result, "merge_nanopublication", f"Accepted {len(assertions)} deduplicated assertions from {len(responses)}/{len(selected)} candidate responses; preserved current-run task fields, input metadata and change records.")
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
    plan_payload = load_json(work / "nanopub" / "plan.json")
    run_id, fingerprint = plan_payload.get("run_id"), plan_payload.get("source_fingerprint")
    requires_np = bool(plan_payload.get("nanopublication_required", True))
    result = continuing_result(case, output, fingerprint, run_id=run_id)
    nanopubs = load_json(output / "nanopubs.json")
    if nanopubs.get("run_id") != run_id or nanopubs.get("source_fingerprint") != fingerprint:
        raise ValueError("nanopubs.json belongs to another extraction run; rerun merge for the current result.")
    if not isinstance(nanopubs.get("assertions"), list):
        raise ValueError("nanopubs.json assertions must be an array.")
    lookup = evidence_lookup_from_pool(work / "nanopub" / "batches")
    quality = audit_assertions(nanopubs["assertions"], lookup, case)
    assertions = nanopubs["assertions"]
    expected_trig = trig_document(nanopubs, nanopubs["generated_at"])
    current_trig = (output / "nanopubs.trig").read_text(encoding="utf-8") if (output / "nanopubs.trig").is_file() else ""
    result["assertions"] = assertions
    result["nanopublications"] = assertions
    auto_populate_contract(case, result, assertions)
    task_record = deepcopy(result.get("artifacts", {}).get("task_completion", {}))
    if not isinstance(task_record, dict):
        task_record = {}
    task_lookup = task_evidence_lookup(work, run_id, fingerprint)
    task_errors: list[str] = []
    for binding in task_record.get("bindings", []) if isinstance(task_record.get("bindings"), list) else []:
        binding_errors: list[dict[str, Any]] = []
        rebound = bind_evidence_fragment(binding, task_lookup, {"binding_id": binding.get("binding_id")}, binding_errors)
        if binding_errors:
            task_errors.extend(json.dumps(item, ensure_ascii=False) for item in binding_errors)
        for key in ("candidate_id", "paper_id", "quote", "page", "block_id", "bbox", "source_tool",
                    "artifact", "table_id", "cell", "quote_verification"):
            if binding.get(key) != rebound.get(key):
                task_errors.append(f"Task binding {binding.get('binding_id')} changed field {key}.")
    reference_errors: list[str] = []
    for check in task_record.get("reference_checks", []) if isinstance(task_record.get("reference_checks"), list) else []:
        try:
            actual = value_at_path(result, check["path"])
        except (KeyError, TypeError):
            reference_errors.append(f"Expanded task evidence path is absent: {check.get('path')}")
            continue
        if actual != check.get("expected"):
            reference_errors.append(f"Expanded task evidence was altered at {check.get('path')}.")
    task_record["reference_errors"] = reference_errors
    task_errors.extend(reference_errors)
    task_report = audit_task_fields(case, result, task_record)
    if task_errors:
        task_report["complete"] = False
    task_report["verification_errors"] = task_errors
    task_record["verification_errors"] = task_errors
    result.setdefault("artifacts", {})["task_completion"] = task_record
    quality["task_completion"] = task_report
    errors, warnings = validate_result(case, result)
    quality["contract_errors"] = errors
    quality["contract_warnings"] = warnings
    scope_covered = not bool(plan_payload.get("plan", {}).get("required_scope_uncovered"))
    deterministic = {
        "trig_matches_json": current_trig == expected_trig,
        "trig_graph_types_present": all(token in current_trig for token in (":head>", ":assertion>", ":provenance>", ":pubinfo>")) if any(eligible_for_trig(item) for item in assertions) else True,
        "assertion_ids_unique": len({item["assertion_id"] for item in assertions}) == len(assertions),
        "task_contract_complete": task_report["complete"], "task_evidence_valid": not task_errors,
        "required_task_scope_covered": scope_covered,
    }
    critical = [item for item in assertions if set(item["review_flags"]) & FATAL_FLAGS] if requires_np else []
    export_failed = not all(deterministic[key] for key in ("trig_matches_json", "trig_graph_types_present", "assertion_ids_unique"))
    previous_status = result.get("status")
    needs_correction = bool(errors or task_errors or not task_report["complete"] or not scope_covered or critical or export_failed)
    if previous_status == "refused":
        result["status"] = "refused"
    elif needs_correction:
        result["status"] = "partial"
    elif requires_np and previous_status in {"partial", "cannot_determine"}:
        result["status"] = previous_status
    elif previous_status == "cannot_determine":
        result["status"] = "cannot_determine"
    else:
        result["status"] = "success"
    if needs_correction:
        detail = [*errors, *task_errors]
        if critical:
            detail.append(f"{len(critical)} assertions have fatal quality flags.")
        if not task_report["complete"]:
            detail.append("Case-specific fields are missing, unbound, unresolved or incompletely translated.")
        if not scope_covered:
            detail.append("Explicitly required task scope is not covered.")
        if export_failed:
            detail.append("TriG/JSON equality, graph structure or assertion-ID uniqueness failed.")
        result["status_reason"] = "Verification requires correction: " + " | ".join(detail)
    if not isinstance(result.get("metrics"), dict):
        result["metrics"] = {}
    result["metrics"]["assertions"] = len(assertions)
    add_change(result, "verify_nanopublication",
               f"Recomputed assertion quality, TriG equality and task evidence; contract_errors={len(errors)}, task_errors={len(task_errors)}, fatal_assertions={len(critical)}.")
    np_gate_open = requires_np and (bool(critical) or previous_status in {"partial", "cannot_determine"})
    valid = (not errors and not task_errors and task_report["complete"] and scope_covered and not np_gate_open
             and result["status"] == "success"
             and all(value is True for value in deterministic.values()))
    verification = {"valid": valid, "contract_errors": errors, "contract_warnings": warnings,
                    "deterministic_exports": deterministic, "task_completion": task_report,
                    "summary": {key: quality[key] for key in ("n_assertions", "atomic_rate", "evidence_sufficient_rate", "evidence_minimal_rate", "anchor_resolvable_rate", "fields_complete_rate", "controlled_relation_rate")}}
    for path, payload in ((output / "result.json", result), (output / "nanopubs.json", nanopubs),
                          (output / "quality_report.json", quality), (output / "verification.json", verification),
                          (output / "task_completion.json", {"case_id": case_identifier(case), **task_record})):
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
    parser.add_argument("--task", default="/input/task.md", help="Actual task statement for page scope and Nanopublication requirement inference.")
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
    plan.add_argument("--max-batches", type=int, default=32)
    plan.add_argument("--seconds-per-segment", type=float, default=15.0)
    plan.add_argument("--elapsed-seconds", type=float, default=0.0)
    plan.add_argument("--budget-seconds", type=float, default=360.0)
    plan.set_defaults(func=command_plan)
    merge = sub.add_parser("merge", help="Bind model assertions to exact evidence and export all artifacts.")
    common_paths(merge)
    merge.add_argument("--source-review", type=Path)
    merge.set_defaults(func=command_merge)
    task_complete = sub.add_parser("task-complete", help="Fill actual contract answers/translations with current-run evidence bindings.")
    common_paths(task_complete)
    task_complete.set_defaults(func=command_task_complete)
    verify = sub.add_parser("verify", help="Recompute quality, direct task completion and deterministic export checks.")
    common_paths(verify)
    verify.set_defaults(func=command_verify)
    export = sub.add_parser("export", help="Regenerate TriG and Markdown from nanopubs.json.")
    export.add_argument("--output", default="/app/output")
    export.set_defaults(func=command_export)
    args = parser.parse_args()
    try:
        return int(args.func(args))
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
