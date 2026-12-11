#!/usr/bin/env python3
"""Bind authored draft assertions to an evidence index and finalize nanopublications."""
import argparse
import copy
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote as urlquote

ID_VERSION = "source-spo-qualifiers-evidence-anchors/v2"
EVIDENCE_TYPES = {"direct", "indirect", "multi_source", "conflicting", "unsupported"}
BIND_FLAGS = {"unresolvable_anchor", "quote_mismatch", "unverified_cell", "cell_quote_mismatch"}
DEHYPHEN = re.compile(r"-[\t ]*\r?\n[\t ]*(?=\w)")
NUMBER = re.compile(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?")


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value, length=12):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()[:length]


def normalized_layout(text, dehyphenate=False):
    """Collapse layout whitespace while retaining a raw offset for every character."""
    text = "" if text is None else str(text)
    chars, starts, ends = [], [], []
    i = 0
    while i < len(text):
        if (dehyphenate and text[i] == "-" and i > 0 and re.match(r"\w", text[i - 1])):
            match = DEHYPHEN.match(text, i)
            if match:
                i = match.end()
                continue
        if text[i].isspace():
            j = i + 1
            while j < len(text) and text[j].isspace():
                j += 1
            if chars and chars[-1] != " ":
                chars.append(" ")
                starts.append(i)
                ends.append(j)
            i = j
            continue
        chars.append(text[i])
        starts.append(i)
        ends.append(i + 1)
        i += 1
    if chars and chars[-1] == " ":
        chars.pop()
        starts.pop()
        ends.pop()
    return "".join(chars), starts, ends


def norm(value):
    if isinstance(value, str):
        return normalized_layout(value)[0]
    if isinstance(value, list):
        return [norm(item) for item in value]
    if isinstance(value, dict):
        return {str(key): norm(value[key]) for key in sorted(value)}
    return value


def locate_quote(raw_text, draft_quote):
    for dehyphenate in (False, True):
        haystack, starts, ends = normalized_layout(raw_text, dehyphenate)
        needle = normalized_layout(draft_quote, dehyphenate)[0]
        if not needle:
            continue
        position = haystack.find(needle)
        if position >= 0:
            last = position + len(needle) - 1
            return {
                "normalized_quote": needle,
                "raw_offsets": {"start": starts[position], "end": ends[last]},
                "raw_quote": raw_text[starts[position]:ends[last]],
                "normalization": "layout_whitespace+line_break_dehyphenation" if dehyphenate else "layout_whitespace",
            }
    return {"normalized_quote": normalized_layout(draft_quote)[0], "raw_offsets": None}


def relation_resolver(vocab):
    standard = vocab.get("standard_uris", {})
    namespace = vocab.get("namespace", "urn:nanopub:relation:")
    relations = vocab.get("relations", {})
    entries = relations.items() if isinstance(relations, dict) else enumerate(relations) if isinstance(relations, list) else []
    table = {}

    def expand(uri):
        if not uri:
            return namespace + "relation"
        prefix, separator, tail = str(uri).partition(":")
        if separator and prefix in standard:
            return str(standard[prefix]) + tail
        return str(uri)

    for key, value in entries:
        if isinstance(value, str) and not isinstance(key, str):
            name, uri = value, ""
        elif isinstance(value, dict):
            name = value.get("relation", value.get("name", value.get("id", key)))
            uri = value.get("uri", value.get("standard_uri", value.get("predicate", "")))
        else:
            name, uri = key, value
        name = str(name)
        uri = expand(uri) if uri else str(standard.get(name) or (namespace + urlquote(name, safe="")))
        table[name] = uri
        table.setdefault(uri, uri)
    return lambda predicate: table.get(predicate)


def blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def bind_fragment(fragment, documents, default_paper):
    fragment = fragment if isinstance(fragment, dict) else {}
    paper_id = fragment.get("paper_id") or default_paper
    block_id = fragment.get("block_id")
    quote = fragment.get("quote", "")
    candidate = "cand_" + digest({"paper_id": paper_id, "block_id": block_id}, 16)
    cell = fragment.get("cell")
    evidence_id = "ev_" + digest({"paper_id": paper_id, "block_id": block_id,
                                  "quote": normalized_layout(quote)[0], "cell": cell}, 16)
    bound = {"evidence_id": evidence_id, "candidate_id": candidate, "paper_id": paper_id,
             "block_id": block_id, "quote": quote, "normalized_quote": normalized_layout(quote)[0],
             "flags": []}
    if cell is not None:
        bound["cell"] = copy.deepcopy(cell)
    document = documents.get(paper_id)
    blocks = document.get("_blocks", {}) if document else {}
    block = blocks.get(block_id)
    if not document or not block:
        bound["flags"].append("unresolvable_anchor")
        if blank(quote):
            bound["flags"].append("quote_mismatch")
        return bound, None, None
    for field in ("page", "bbox", "artifact", "source_tool", "table_id"):
        bound[field] = copy.deepcopy(block.get(field))
    match = locate_quote(block.get("text", ""), quote if isinstance(quote, str) else str(quote))
    bound.update(match)
    if match["raw_offsets"] is None:
        bound["flags"].append("quote_mismatch")
    if cell is not None:
        matrix = block.get("matrix")
        valid = (isinstance(cell, dict) and type(cell.get("row")) is int and type(cell.get("col")) is int
                 and cell["row"] >= 0 and cell["col"] >= 0 and isinstance(matrix, list)
                 and cell["row"] < len(matrix) and isinstance(matrix[cell["row"]], list)
                 and cell["col"] < len(matrix[cell["row"]]))
        if not valid:
            bound["flags"].append("unverified_cell")
        else:
            value = matrix[cell["row"]][cell["col"]]
            if value is None or isinstance(value, (dict, list)):
                bound["flags"].append("unverified_cell")
            else:
                bound["cell_text"] = str(value)
                if str(value) not in str(quote):
                    bound["flags"].append("cell_quote_mismatch")
    return bound, document, block


def source_record(evidence, document, block):
    record = {key: copy.deepcopy(value) for key, value in evidence.items() if key != "flags"}
    record["document"] = {key: copy.deepcopy(document.get(key)) for key in
                          ("paper_id", "title", "authors", "year", "version", "identifiers", "data_sources", "provenance", "uncertainty")}
    record["block_artifact"] = block.get("artifact")
    return record


def assertion_identity(assertion, evidence_rows):
    sources, anchors = [], []
    for evidence, document, block in evidence_rows:
        if document:
            sources.append({"paper_id": document.get("paper_id"),
                            "pdf_sha256": (document.get("provenance") or {}).get("sha256"),
                            "version": norm(document.get("version") or {})})
        if document and block:
            anchor = {"paper_id": document.get("paper_id"), "block_id": block.get("block_id"),
                      "raw_offsets": evidence.get("raw_offsets")}
            if evidence.get("cell") is not None:
                anchor["cell"] = evidence["cell"]
            anchors.append(anchor)
    sources = sorted({canonical(item): item for item in sources}.values(), key=canonical)
    anchors = sorted({canonical(item): item for item in anchors}.values(), key=canonical)
    statement = assertion.get("statement", "")
    return {"identity_version": ID_VERSION,
            "spo": {"subject": norm(assertion.get("subject") or {}),
                    "predicate": norm(assertion.get("predicate") or ""),
                    "object": norm(assertion.get("object") or {})},
            "qualifiers": norm(assertion.get("qualifiers") or {}),
            "statement_numeric_cues": NUMBER.findall(statement if isinstance(statement, str) else str(statement)),
            "sources": sources, "normalized_quotes": sorted(e.get("normalized_quote", "") for e, _, _ in evidence_rows),
            "actual_anchors": anchors}


def apply_quality(assertion):
    flags = set(assertion["flags"])
    kind = assertion.get("evidence_type")
    count = len(assertion.get("evidence", []))
    if kind == "unsupported":
        confidence = "unsupported"
    elif kind == "conflicting" or flags:
        confidence = "low"
    elif kind == "indirect":
        confidence = "medium"
    else:
        confidence = "high"
    assertion["confidence"] = confidence
    assertion["confidence_basis"] = [{
        "criterion": "hard_evidence_alignment",
        "passed": not flags and kind not in {"unsupported", "conflicting"},
        "detail": ("unsupported evidence type." if kind == "unsupported" else
                   "flags require review: " + ", ".join(sorted(flags)) if flags else
                   "indirect evidence with an explicit inference chain." if kind == "indirect" else
                   "controlled fields and resolved evidence anchors; no semantic accuracy claim."),
    }]
    assertion["quality"] = {
        "atomic": not blank(assertion.get("statement")) and "not_atomic" not in flags,
        "evidence_sufficient": not flags and ((kind in {"direct", "indirect"} and count >= 1) or (kind == "multi_source" and count >= 2)),
        "evidence_minimal": count > 0 and "not_minimal" not in flags and all(not blank(e.get("normalized_quote")) for e in assertion["evidence"]),
        "anchor_resolvable": count > 0 and not (flags & BIND_FLAGS),
        "fields_complete": "missing_required_field" not in flags,
        "controlled_relation": "relation_not_controlled" not in flags and not blank(assertion.get("predicate")),
        "requires_manual_review": bool(flags),
    }


def eligible_for_trig(assertion):
    return not assertion.get("flags") and assertion.get("quality", {}).get("evidence_sufficient") is True


def process_assertions(draft, documents, resolve_relation):
    default_paper = next(iter(documents)) if len(documents) == 1 else None
    assertions, records = [], []
    for draft_assertion in draft.get("assertions", []):
        source = draft_assertion if isinstance(draft_assertion, dict) else {}
        assertion = {key: copy.deepcopy(source.get(key)) for key in
                     ("statement", "subject", "predicate", "object", "qualifiers", "evidence_type", "inference_chain")}
        flags = set()
        required_missing = any(blank(source.get(key)) for key in ("statement", "predicate", "evidence_type"))
        required_missing |= any(not isinstance(source.get(key), dict) for key in ("subject", "object", "qualifiers"))
        required_missing |= any(not isinstance(source.get(key), dict)
                                or not isinstance(source[key].get("text"), str) or blank(source[key].get("text"))
                                for key in ("subject", "object"))
        required_missing |= not isinstance(source.get("evidence"), list)
        if source.get("evidence_type") not in EVIDENCE_TYPES:
            required_missing = True
        if required_missing:
            flags.add("missing_required_field")
        statement = source.get("statement", "")
        if not isinstance(statement, str):
            statement = "" if statement is None else str(statement)
            assertion["statement"] = statement
        if not statement or len(statement) > 300 or len(re.findall(r"\r\n|\r|\n", statement)) > 1:
            flags.add("not_atomic")
        predicate_uri = resolve_relation(source.get("predicate"))
        if predicate_uri is None:
            flags.add("relation_not_controlled")
        else:
            assertion["relation_uri"] = predicate_uri
        kind = source.get("evidence_type")
        if kind in {"unsupported", "conflicting"}:
            flags.add(kind)
        if kind == "indirect" and not source.get("inference_chain"):
            flags.add("indirect_without_chain")
        fragments = source.get("evidence") if isinstance(source.get("evidence"), list) else []
        if kind in {"direct", "indirect"} and not fragments:
            flags.add("missing_evidence")
        if kind == "conflicting" and len(fragments) < 2:
            flags.add("conflict_missing_side")
        if kind == "multi_source" and len(fragments) < 2:
            flags.add("evidence_type_mismatch")
        bound_evidence, rows = [], []
        for fragment in fragments:
            evidence, document, block = bind_fragment(fragment, documents, default_paper)
            flags.update(evidence["flags"])
            if len(evidence.get("normalized_quote", "")) > 300:
                flags.add("not_minimal")
            bound_evidence.append(evidence)
            rows.append((evidence, document, block))
            if document and block:
                records.append(source_record(evidence, document, block))
        assertion["evidence"] = bound_evidence
        source_documents = []
        for _, document, _ in rows:
            if document and all(document.get("paper_id") != item.get("paper_id") for item in source_documents):
                source_documents.append(document)
        if not source_documents and default_paper:
            source_documents.append(documents[default_paper])
        public_sources = [{key: copy.deepcopy(value) for key, value in document.items()
                           if key in {"paper_id", "title", "authors", "year", "version", "identifiers",
                                      "data_sources", "provenance", "uncertainty"}}
                          for document in source_documents]
        if len(public_sources) == 1:
            assertion["source"] = copy.deepcopy(public_sources[0])
        assertion["sources"] = public_sources
        assertion["assertion_id"] = "np_" + digest(assertion_identity(source, rows))
        assertion["assertion_id_version"] = ID_VERSION
        assertion["flags"] = sorted(flags)
        assertions.append(assertion)
    by_id = {}
    for assertion in assertions:
        by_id.setdefault(assertion["assertion_id"], []).append(assertion)
    for group in by_id.values():
        if len(group) > 1:
            for assertion in group:
                assertion["flags"] = sorted(set(assertion["flags"]) | {"duplicate_assertion_id"})
    for assertion in assertions:
        apply_quality(assertion)
    return assertions, records


def literal(value):
    return json.dumps(str(value), ensure_ascii=False)


def uri(value):
    return "<" + str(value).replace(">", "%3E").replace("<", "%3C") + ">"


def node(value):
    value = value if isinstance(value, dict) else {}
    identifier = value.get("identifier")
    if identifier:
        identifier = str(identifier)
        if identifier.startswith(("http://", "https://", "urn:")):
            return uri(identifier)
        if identifier.lower().startswith("doi:"):
            return uri("https://doi.org/" + identifier[4:])
    return literal(value.get("text", ""))


def make_trig(assertions, documents, generated_at):
    lines = ["@prefix np: <http://www.nanopub.org/ns#> .",
             "@prefix prov: <http://www.w3.org/ns/prov#> .",
             "@prefix dct: <http://purl.org/dc/terms/> .",
             "@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .",
             "@prefix ev: <urn:nanopub:evidence:> .", ""]
    eligible = sorted((a for a in assertions if eligible_for_trig(a)), key=lambda a: a["assertion_id"])
    for assertion in eligible:
        aid = assertion["assertion_id"]
        base = "urn:nanopub:" + aid
        assertion_uri, head_uri = base + "#Assertion", base + "#Head"
        lines += [uri(base + "#Head") + " {", "  " + uri(base) + " a np:Nanopublication ;",
                  "    np:hasAssertion " + uri(assertion_uri) + " ;",
                  "    np:hasProvenance " + uri(base + "#Provenance") + " ;",
                  "    np:hasPublicationInfo " + uri(base + "#PublicationInfo") + " .", "}", "",
                  uri(assertion_uri) + " {", "  " + node(assertion.get("subject")) + " " + uri(assertion["relation_uri"]) + " " + node(assertion.get("object")) + " .", "}", "",
                  uri(base + "#Provenance") + " {"]
        for evidence in assertion["evidence"]:
            evidence_uri = "urn:nanopub:evidence:" + evidence["evidence_id"]
            document = documents.get(evidence.get("paper_id"), {})
            doi = (document.get("identifiers") or {}).get("doi")
            source_uri = "https://doi.org/" + str(doi) if doi else "urn:nanopub:source:" + urlquote(str(evidence.get("paper_id")), safe="")
            locator = {key: evidence.get(key) for key in ("paper_id", "block_id", "page", "bbox", "raw_offsets", "cell", "table_id") if evidence.get(key) is not None}
            lines += ["  " + uri(assertion_uri) + " prov:wasDerivedFrom " + uri(evidence_uri) + " .",
                      "  " + uri(evidence_uri) + " prov:wasDerivedFrom " + uri(source_uri) + " ;",
                      "    dct:description " + literal(evidence.get("quote", "")) + " ;",
                      "    ev:locator " + literal(canonical(locator)) + " ."]
        lines += ["}", "", uri(base + "#PublicationInfo") + " {",
                  "  " + uri(base) + " dct:created " + literal(generated_at) + "^^xsd:dateTime .", "}", ""]
    return "\n".join(lines)


def type_matches(value, expected):
    checks = {"object": lambda v: isinstance(v, dict), "array": lambda v: isinstance(v, list),
              "string": lambda v: isinstance(v, str), "integer": lambda v: type(v) is int,
              "number": lambda v: type(v) in (int, float), "boolean": lambda v: type(v) is bool,
              "null": lambda v: v is None}
    return expected in checks and checks[expected](value)


def validate_schema(value, spec, path, errors, root=False):
    if isinstance(spec, str):
        spec = {"type": spec}
    if not isinstance(spec, dict):
        errors.append(path + ": invalid contract specification")
        return
    expected = spec.get("type")
    if expected is not None:
        expected_types = expected if isinstance(expected, list) else [expected]
        if not any(type_matches(value, item) for item in expected_types):
            errors.append(path + ": expected " + "/".join(map(str, expected_types)))
            return
    if isinstance(value, dict):
        properties = spec.get("properties", {})
        required = set(spec.get("required", []))
        if root and isinstance(properties, dict):
            required |= set(properties)
        for name in sorted(required):
            if name not in value:
                errors.append(path + "/" + name + ": missing required field")
        if spec.get("additionalProperties") is False and isinstance(properties, dict):
            for name in sorted(set(value) - set(properties)):
                errors.append(path + "/" + name + ": additional property is forbidden")
        if isinstance(properties, dict):
            for name, child in properties.items():
                if name in value:
                    validate_schema(value[name], child, path + "/" + name, errors)
    if isinstance(value, list) and "items" in spec:
        for index, item in enumerate(value):
            validate_schema(item, spec["items"], path + "/" + str(index), errors)


def contract_schema(contract):
    if isinstance(contract, dict) and any(key in contract for key in ("properties", "required", "$schema", "$defs", "type", "additionalProperties")):
        return contract
    return {"type": "object", "properties": contract, "required": list(contract)}


def contract_field_names(contract):
    if not isinstance(contract, dict):
        return set()
    if isinstance(contract.get("properties"), dict):
        return set(contract["properties"])
    if isinstance(contract.get("required"), list):
        return {str(name) for name in contract["required"]}
    if any(key in contract for key in ("$schema", "$defs", "type", "additionalProperties")):
        return set()
    return set(contract)


def nonempty(value):
    return value is not None and value != "" and value != [] and value != {}


def field_note_excuses_empty(note):
    if not isinstance(note, dict):
        return False
    reason = note.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        return False
    if note.get("status") == "not_applicable":
        return True
    if note.get("status") != "not_reported":
        return False
    searched_scope = note.get("searched_scope")
    return (isinstance(searched_scope, dict) and bool(searched_scope)
            and any(isinstance(searched_scope.get(key), list) and bool(searched_scope.get(key))
                    for key in ("pages", "block_ids", "candidate_ids")))


RUNTIME_FIELDS = {"case_id", "status", "status_reason", "input", "document", "sources", "uncertainty",
                  "conflicts", "field_notes", "change_records", "metrics", "artifacts"}


def empty_required_fields(value, spec, path="$"):
    """Find unexplained empty direct fields; runtime arrays may legitimately be empty."""
    if isinstance(spec, str):
        spec = {"type": spec}
    if not isinstance(value, dict) or not isinstance(spec, dict):
        return []
    properties = spec.get("properties", {}) if isinstance(spec.get("properties"), dict) else {}
    required = set(spec.get("required", []))
    if path == "$" and properties:
        required |= set(properties)
    empty = []
    for name in sorted(required):
        if name not in value:
            continue
        child_path = path + "/" + name
        if path == "$" and name in RUNTIME_FIELDS:
            continue
        if not nonempty(value[name]):
            empty.append(child_path)
    for name, child in properties.items():
        if name in value and not (path == "$" and name in RUNTIME_FIELDS):
            empty.extend(empty_required_fields(value[name], child, path + "/" + name))
    return empty


def immutable_errors(original, final, path=""):
    errors = []
    if isinstance(original, dict) and isinstance(final, dict):
        for key, old in original.items():
            child_path = path + "/" + str(key)
            if ("answer" in str(key).lower() or "translation" in str(key).lower()) and nonempty(old):
                if key not in final or final[key] != old:
                    errors.append(child_path + ": original direct answer/translation changed")
            elif key in final:
                errors.extend(immutable_errors(old, final[key], child_path))
    return errors


def merge_sources(original, records):
    if original is None:
        result = []
    elif isinstance(original, list):
        result = copy.deepcopy(original)
    elif isinstance(original, dict):
        result = copy.deepcopy(original)
        original = result.setdefault("evidence", [])
        if not isinstance(original, list):
            raise ValueError("result.sources.evidence must be an array")
        container = result
        result = original
        merged = merge_sources(result, records)
        container["evidence"] = merged
        return container
    else:
        raise ValueError("result.sources must be an array or object")
    by_id = {item.get("evidence_id"): item for item in result if isinstance(item, dict) and item.get("evidence_id")}
    for record in records:
        if record["evidence_id"] in by_id:
            by_id[record["evidence_id"]].update(copy.deepcopy(record))
        else:
            new_record = copy.deepcopy(record)
            result.append(new_record)
            by_id[record["evidence_id"]] = new_record
    return result


def validate_direct_field_bindings(result, documents):
    original_sources = result.get("sources")
    if original_sources is None:
        sources = []
    elif isinstance(original_sources, list):
        sources = original_sources
    elif isinstance(original_sources, dict):
        sources = original_sources.get("evidence", [])
        if not isinstance(sources, list):
            raise ValueError("result.sources.evidence must be an array")
    else:
        raise ValueError("result.sources must be an array or object")
    default_paper = next(iter(documents)) if len(documents) == 1 else None
    bindings, errors = [], []
    for source in sources:
        if not isinstance(source, dict) or "field_path" not in source:
            continue
        field_path = copy.deepcopy(source.get("field_path"))
        flags = []
        valid_path = (isinstance(field_path, list) and bool(field_path)
                      and all(isinstance(part, str) or type(part) is int for part in field_path))
        if not valid_path:
            flags.append("invalid_direct_field_path")
        else:
            target = result
            resolved = True
            for part in field_path:
                if isinstance(part, str) and isinstance(target, dict) and part in target:
                    target = target[part]
                elif type(part) is int and isinstance(target, list) and -len(target) <= part < len(target):
                    target = target[part]
                else:
                    resolved = False
                    break
            if not resolved:
                flags.append("direct_field_path_missing")
            elif not nonempty(target):
                flags.append("direct_field_path_empty")
        evidence, _, _ = bind_fragment(source, documents, default_paper)
        flags.extend(evidence["flags"])
        record = {"field_path": field_path, "evidence_id": evidence["evidence_id"],
                  "flags": sorted(set(flags))}
        bindings.append(record)
        if record["flags"]:
            errors.append(copy.deepcopy(record))
    return bindings, errors


def append_artifacts(result, paths):
    artifacts = result.get("artifacts")
    if artifacts is None:
        artifacts = result["artifacts"] = []
    if isinstance(artifacts, list):
        for path in paths:
            if path not in artifacts:
                artifacts.append(path)
    elif isinstance(artifacts, dict):
        for path in paths:
            artifacts[Path(path).name] = path
    else:
        raise ValueError("result.artifacts must be an array or object")


def markdown(nanopubs):
    lines = ["# Nanopublication assertions", "", "Case: `" + str(nanopubs["case_id"]) + "`", ""]
    for assertion in nanopubs["assertions"]:
        status = "eligible" if eligible_for_trig(assertion) else "withheld"
        lines += ["## `" + assertion["assertion_id"] + "` (" + status + ")", "", assertion.get("statement") or "", "",
                  "- Confidence: **" + assertion["confidence"] + "** (hard evidence alignment only)",
                  "- Flags: " + (", ".join(assertion["flags"]) or "none"), "- Evidence:"]
        for evidence in assertion["evidence"]:
            lines.append("  - `" + str(evidence.get("paper_id")) + "` / `" + str(evidence.get("block_id")) + "` — " + str(evidence.get("quote", "")))
        lines.append("")
    return "\n".join(lines)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def run(args):
    case, draft, result = (json.loads(Path(path).read_text(encoding="utf-8")) for path in (args.case, args.draft, args.result))
    index = json.loads(Path(args.index).read_text(encoding="utf-8"))
    if index.get("schema_version") != "evidence-index/v1" or not isinstance(index.get("documents"), list):
        raise ValueError("index must use evidence-index/v1 and contain documents")
    if not isinstance(case, dict) or not isinstance(draft, dict) or not isinstance(result, dict):
        raise ValueError("case, draft, and result must be JSON objects")
    if not isinstance(draft.get("assertions"), list):
        raise ValueError("draft.assertions must be an array")
    case_ids = [case.get("case_id"), draft.get("case_id"), result.get("case_id")]
    if blank(case_ids[0]) or len(set(case_ids)) != 1:
        raise ValueError("case_id must be present and match case, draft, and result")
    if index.get("case_id") != case.get("case_id"):
        raise ValueError("evidence index case_id must match the current case")
    documents = {}
    for document in index["documents"]:
        paper_id = document.get("paper_id")
        if blank(paper_id) or paper_id in documents or not isinstance(document.get("blocks"), list):
            raise ValueError("documents require unique paper_id and blocks arrays")
        documents[paper_id] = document
        blocks = document["blocks"]
        document["_blocks"] = {block.get("block_id"): block for block in blocks if isinstance(block, dict)}
        if len(document["_blocks"]) != len(blocks) or any(blank(block.get("block_id")) for block in blocks):
            raise ValueError("document " + paper_id + " has missing or duplicate block_id")
    vocab_path = Path(__file__).resolve().parent.parent / "config" / "relation_vocab.json"
    vocab = json.loads(vocab_path.read_text(encoding="utf-8"))
    assertions, records = process_assertions(draft, documents, relation_resolver(vocab))
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    eligible = [a["assertion_id"] for a in assertions if eligible_for_trig(a)]
    withheld = [a["assertion_id"] for a in assertions if not eligible_for_trig(a)]
    nanopubs = {"schema_version": "nanopub-evidence/v1", "case_id": case["case_id"],
                "generated_at": generated_at, "assertion_id_version": ID_VERSION, "assertions": assertions,
                "trig_export": {"eligible": eligible, "withheld": withheld,
                                "policy": "Only unflagged, evidence-sufficient assertions with unique recomputed IDs are exported; all withheld assertions remain in JSON."}}
    paths = {name: output / name for name in ("nanopubs.json", "nanopubs.trig", "evidence_map.json", "sources.json",
             "assertions.md", "quality_report.json", "verification.json")}
    write_json(paths["nanopubs.json"], nanopubs)
    paths["nanopubs.trig"].write_text(make_trig(assertions, documents, generated_at), encoding="utf-8")
    evidence_map = {record["evidence_id"]: record for record in records}
    write_json(paths["evidence_map.json"], {"schema_version": "nanopub-evidence-map/v1", "case_id": case["case_id"], "evidence": evidence_map})
    clean_documents = [{key: copy.deepcopy(value) for key, value in document.items() if key != "_blocks"} for document in documents.values()]
    write_json(paths["sources.json"], {"schema_version": "nanopub-sources/v1", "case_id": case["case_id"], "documents": clean_documents, "evidence": records})
    paths["assertions.md"].write_text(markdown(nanopubs), encoding="utf-8")
    flag_counts = {}
    for assertion in assertions:
        for flag in assertion["flags"]:
            flag_counts[flag] = flag_counts.get(flag, 0) + 1
    quality = {"case_id": case["case_id"], "assertion_count": len(assertions), "eligible_count": len(eligible),
               "withheld_count": len(withheld), "flag_counts": dict(sorted(flag_counts.items())),
               "high_confidence_meaning": "hard evidence alignment only; not semantic accuracy",
               "assertions": [{"assertion_id": a["assertion_id"], "flags": a["flags"], "confidence": a["confidence"], "quality": a["quality"]} for a in assertions]}
    write_json(paths["quality_report.json"], quality)
    updated = copy.deepcopy(result)
    contract = case.get("output_contract", {})
    contract_fields = contract_field_names(contract)
    names = contract_fields if contract_fields else set(result)
    triples = [{"assertion_id": a["assertion_id"], "subject": a.get("subject"), "predicate": a.get("predicate"), "object": a.get("object")} for a in assertions]
    for name in ("assertions", "nanopublications", "nanopubs", "claims"):
        if name in names:
            updated[name] = copy.deepcopy(assertions)
    if "triples" in names:
        updated["triples"] = triples
    if "knowledgegraph" in names:
        updated["knowledgegraph"] = {"assertions": copy.deepcopy(assertions)}
    updated["sources"] = merge_sources(result.get("sources"), records)
    direct_field_bindings, direct_binding_errors = validate_direct_field_bindings(result, documents)
    artifact_paths = [str(path) for path in paths.values()]
    append_artifacts(updated, artifact_paths)
    changes = updated.get("change_records")
    if changes is None:
        changes = updated["change_records"] = []
    if not isinstance(changes, list):
        raise ValueError("result.change_records must be an array")
    changes.append({"timestamp": generated_at, "operation": "finalize_nanopubs", "assertion_id_version": ID_VERSION,
                    "eligible": eligible, "withheld": withheld, "artifacts": artifact_paths})
    contract_errors = []
    if contract:
        contract_view = {name: copy.deepcopy(updated[name]) for name in contract_fields if name in updated}
        schema = contract_schema(contract)
        validate_schema(contract_view, schema, "$", contract_errors, root=True)
        field_notes = updated.get("field_notes", {}) if isinstance(updated.get("field_notes"), dict) else {}
        for empty_path in empty_required_fields(contract_view, schema):
            root_field = empty_path.split("/", 2)[1] if "/" in empty_path else empty_path
            if not field_note_excuses_empty(field_notes.get(root_field)):
                contract_errors.append(empty_path + ": empty required field lacks a valid explanatory field_notes entry")
    if not assertions:
        contract_errors.append("$/assertions: no Nanopublication assertions were supplied")
    preservation_errors = immutable_errors(result, updated)
    terminal_status = result.get("status") in {"refused", "cannot_determine"}
    valid = (not contract_errors and not preservation_errors and not direct_binding_errors
             and not flag_counts and not terminal_status)
    if not terminal_status:
        updated["status"] = "success" if valid else "partial"
        updated["status_reason"] = ("Original contract fields are preserved and all assertions passed hard integrity checks."
                                    if valid else
                                    "Finalization requires review: " + json.dumps({
                                        "contract_errors": contract_errors,
                                        "direct_preservation_errors": preservation_errors,
                                        "direct_binding_errors": direct_binding_errors,
                                        "assertion_flag_counts": dict(sorted(flag_counts.items())),
                                    }, ensure_ascii=False))
    write_json(Path(args.result), updated)
    verification = {"schema_version": "nanopub-verification/v1", "case_id": case["case_id"], "generated_at": generated_at,
                    "valid": valid, "status": updated.get("status"), "contract_errors": contract_errors,
                    "direct_preservation_errors": preservation_errors,
                    "direct_field_bindings": direct_field_bindings, "direct_binding_errors": direct_binding_errors,
                    "assertion_flag_counts": dict(sorted(flag_counts.items())),
                    "assertion_errors": [{"index": i, "assertion_id": a["assertion_id"], "flags": a["flags"]} for i, a in enumerate(assertions) if a["flags"]],
                    "duplicate_assertion_ids": sorted(a["assertion_id"] for a in assertions if "duplicate_assertion_id" in a["flags"])}
    write_json(paths["verification.json"], verification)
    return 0 if valid else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--index", required=True)
    parser.add_argument("--draft", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        return run(args)
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as error:
        print("finalization input/IO error: " + str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
