"""End-to-end mechanical drawing review engine.

Coordinates:
1. Local PDF processing (vector text, OCR fallback, high-res page rendering & tiling).
2. Deterministic feature extraction (dimensions, tolerances, threads, GD&T, materials, roughness, notes, title block).
3. Local RAG retrieval (applicable standards, reference drawings, lessons learned).
4. Deterministic comparison against selected previous approved project drawings.
5. AI-assisted drawing interpretation via the selected provider adapter (Gemini, DeepSeek, or Azure AI).
   - Never silently substitutes another provider on error.
   - Supports ``rules_only`` (offline deterministic check) and explicitly labelled ``test_mode`` (for development without API keys).
6. Deterministic engineering rule engine evaluation using pinned RuleVersion snapshots.
7. Normalization into unified Findings with traceable locations, confidence scores, and strict status rules.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from .. import config, database, models
from . import pdf_processing, retrieval, settings_service
from .ai import registry
from .ai.base import ImagePart, Part, PdfPart, ProviderError, TextPart, parse_json_text
from .extraction import extract_from_pages, find_text_location
from .knowledge import summarize_features
from .rule_engine import DOUBLE_CHECK, FAIL, NOT_CHECKED, PASS, RuleEngine, rule_applies

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an experienced semiconductor-equipment mechanical design review assistant.
Your role is to assist a human mechanical engineer in reviewing supplier mechanical engineering drawings (PDF).
You are NOT an engineering approval authority. All final decisions belong to the human engineer.

STRICT ENGINEERING PRINCIPLES:
1. Never invent dimensions, tolerances, materials, surface finishes, GD&T callouts, or standards.
2. Distinguish clearly between:
   - "extracted": text/callouts directly observed on the drawing (quote the exact string in evidence_text).
   - "interpreted": engineering judgement, visual inspection, or inferred risk.
3. If a dimension or symbol is illegible, ambiguous, or uncertain, report low confidence and set suggested_status to "DOUBLE_CHECK" or "NOT_CHECKED".
4. Never mark an item "PASS" without supporting evidence from the drawing.
5. Never declare a numerical compliance "FAIL" by guesswork — deterministic math is checked by the rule engine; focus on extracting exact values, checking contextual/geometric/manufacturing concerns, and citing applicable standards or reference differences.
6. Previously approved project drawings are REFERENCES ONLY, never automatically valid engineering standards.
7. Every finding should cite page number, exact quoted evidence_text when visible, and region_description (e.g., "Top-right title block", "Section A-A mounting holes").
8. Only evaluate categories applicable to this part category and context.

Return ONLY valid JSON matching this exact schema:
{
  "summary": "Concise overall engineering review summary (2-4 sentences)",
  "drawing_info": {
    "title": "",
    "drawing_number": "",
    "revision": "",
    "units": "",
    "scale": "",
    "material": "",
    "surface_treatment": "",
    "general_tolerance": "",
    "missing_fields": []
  },
  "rule_evaluations": [
    {
      "rule_code": "DIM-001",
      "value_found": "6.2 mm",
      "numeric_value": 6.2,
      "unit": "mm",
      "upper_dev": 0.1,
      "lower_dev": -0.1,
      "evidence_text": "Ø6.2 ±0.1",
      "page": 1,
      "ai_assessment": "PASS | FAIL | DOUBLE_CHECK | NOT_CHECKED",
      "confidence": 0.85,
      "explanation": "Why this value matches the rule target",
      "recommendation": ""
    }
  ],
  "findings": [
    {
      "category": "Drawing Information | Dimensions | Geometrical Tolerances | Materials & Surface | Mechanical Features | Manufacturing & Assembly | Reference Comparison",
      "inspection_item": "Short title of checked item",
      "requirement": "Applicable engineering requirement or design guideline",
      "drawing_result": "What is observed on the supplier drawing",
      "extracted_value": "Short extracted value if any",
      "evidence_text": "Exact verbatim text/callout from drawing if applicable",
      "evidence_type": "extracted | interpreted | none",
      "suggested_status": "PASS | FAIL | DOUBLE_CHECK | NOT_CHECKED",
      "severity": "Critical | Major | Minor | Info",
      "extraction_confidence": 0.0,
      "compliance_confidence": 0.0,
      "page": 1,
      "region_description": "Where on the drawing sheet",
      "reference_text": "Standard doc/rev/clause or reference drawing number if applicable",
      "explanation": "Detailed engineering explanation",
      "recommendation": "Actionable recommendation or supplier clarification question"
    }
  ],
  "reference_comparisons": [
    {
      "reference_drawing": "Drawing number & rev",
      "feature": "Feature or specification compared",
      "current_drawing": "Value on current drawing",
      "reference_value": "Value on reference drawing",
      "difference_type": "consistent | changed | missing | conflict",
      "attention_needed": true,
      "explanation": "Why this difference may require engineering attention"
    }
  ]
}
"""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _rule_version_dict(rule: models.Rule, rv: models.RuleVersion) -> dict:
    return {
        "rule_id": rule.id,
        "rule_version_id": rv.id,
        "rule_code": rule.rule_code,
        "version": rv.version,
        "title": rv.title,
        "category": rv.category,
        "check_type": rv.check_type,
        "description": rv.description,
        "applicable_products": rv.applicable_products or [],
        "applicable_platforms": rv.applicable_platforms or [],
        "applicable_part_categories": rv.applicable_part_categories or [],
        "feature_type": rv.feature_type,
        "feature_keyword": rv.feature_keyword,
        "required_value": rv.required_value,
        "nominal": rv.nominal,
        "tol_plus": rv.tol_plus,
        "tol_minus": rv.tol_minus,
        "min_value": rv.min_value,
        "max_value": rv.max_value,
        "allowed_values": rv.allowed_values or [],
        "unit": rv.unit,
        "acceptance_criteria": rv.acceptance_criteria,
        "mandatory": rv.mandatory,
        "source_standard": rv.source_standard,
        "source_revision": rv.source_revision,
        "source_clause": rv.source_clause,
        "severity": rv.severity,
        "status": rv.status,
    }


def collect_applicable_rules(db: Session, review: models.Review) -> list[dict]:
    """Gather enabled rules from selected checklists and applicable active rules."""
    ctx = {
        "product": review.product,
        "platform": review.platform,
        "part_category": review.part_category,
    }
    selected_rule_ids: set[int] = set()
    if review.selected_checklist_ids:
        checklists = db.query(models.Checklist).filter(models.Checklist.id.in_(review.selected_checklist_ids)).all()
        for cl in checklists:
            selected_rule_ids.update(int(rid) for rid in (cl.rule_ids or []))

    rules = (
        db.query(models.Rule)
        .filter(models.Rule.deleted == False, models.Rule.enabled == True)  # noqa: E712
        .order_by(models.Rule.rule_code)
        .all()
    )
    out: list[dict] = []
    for r in rules:
        if not r.current_version_id:
            continue
        rv = db.get(models.RuleVersion, r.current_version_id)
        if not rv or rv.status != "Active":
            continue
        d = _rule_version_dict(r, rv)
        if r.id in selected_rule_ids:
            d["inclusion"] = "selected checklist"
            out.append(d)
        elif review.auto_include_applicable and not selected_rule_ids:
            if rule_applies(d, ctx):
                d["inclusion"] = "applicable rule"
                out.append(d)
        elif review.auto_include_applicable and rule_applies(d, ctx):
            # Include applicable rules even alongside checklists, avoiding duplicates
            d["inclusion"] = "applicable rule"
            out.append(d)
    return out


def compare_with_references(current_summary: dict, ref_docs: list[models.Document]) -> list[dict]:
    """Deterministic comparison between the current drawing and selected reference drawings."""
    comparisons: list[dict] = []
    for doc in ref_docs:
        rf = doc.extracted_features or {}
        ref_label = f"{doc.drawing_number or doc.doc_number or doc.title}" + (f" Rev {doc.revision}" if doc.revision else "")
        approval = doc.approval_status or "Unknown"

        def add(feature: str, cur_v: str, ref_v: str, diff_type: str, attention: bool, expl: str) -> None:
            comparisons.append(
                {
                    "document_id": doc.id,
                    "reference_drawing": ref_label,
                    "approval_status": approval,
                    "feature": feature,
                    "current_drawing": cur_v or "Not found",
                    "reference_value": ref_v or "Not found",
                    "difference_type": diff_type,
                    "attention_needed": attention,
                    "explanation": expl,
                }
            )

        # Units
        cu, ru = current_summary.get("units") or "", rf.get("units") or ""
        if cu or ru:
            if cu == ru:
                add("Units", cu, ru, "consistent", False, "Drawing units match the reference drawing.")
            else:
                add("Units", cu, ru, "conflict", True, "Unit specification differs from the reference drawing; verify dimensional consistency.")

        # Materials
        cm = sorted(set(current_summary.get("materials") or []))
        rm = sorted(set(rf.get("materials") or []))
        if cm or rm:
            if cm == rm:
                add("Material", ", ".join(cm), ", ".join(rm), "consistent", False, "Material grade matches reference drawing (verify against current standard).")
            else:
                add("Material", ", ".join(cm), ", ".join(rm), "changed", True, "Material differs from reference drawing; confirm material change is intentional and approved for cleanroom/process use.")

        # Surface treatments
        ct = sorted(set(current_summary.get("surface_treatments") or []))
        rt = sorted(set(rf.get("surface_treatments") or []))
        if ct or rt:
            if ct == rt:
                add("Surface Treatment", ", ".join(ct), ", ".join(rt), "consistent", False, "Surface treatment matches reference drawing.")
            else:
                add("Surface Treatment", ", ".join(ct), ", ".join(rt), "changed", True, "Surface treatment differs from reference drawing; check corrosion, ESD, and particle requirements.")

        # General tolerance
        cg = current_summary.get("general_tolerance") or ""
        rg = rf.get("general_tolerance") or ""
        if cg or rg:
            if cg.upper() == rg.upper():
                add("General Tolerance", cg, rg, "consistent", False, "General tolerance callout matches reference.")
            else:
                add("General Tolerance", cg, rg, "changed", True, "General tolerance specification differs from reference drawing.")

        # Threads
        cthr = sorted({t.get("label") or t.get("raw", "") for t in current_summary.get("threads", [])})
        rthr = sorted({t.get("label") or t.get("raw", "") for t in rf.get("threads", [])})
        if cthr or rthr:
            if cthr == rthr:
                add("Thread Specifications", ", ".join(cthr), ", ".join(rthr), "consistent", False, "Thread callouts match reference drawing.")
            else:
                only_cur = sorted(set(cthr) - set(rthr))
                only_ref = sorted(set(rthr) - set(cthr))
                detail = []
                if only_cur:
                    detail.append(f"New/changed on current: {', '.join(only_cur)}")
                if only_ref:
                    detail.append(f"Present on reference only: {', '.join(only_ref)}")
                add("Thread Specifications", ", ".join(cthr), ", ".join(rthr), "changed", True, "; ".join(detail) + ". Confirm fastener/interface compatibility.")

        # Key diameters
        cdia = sorted({round(float(d["value"]), 3) for d in current_summary.get("diameters", []) if d.get("value") is not None})
        rdia = sorted({round(float(d["value"]), 3) for d in rf.get("diameters", []) if d.get("value") is not None})
        if cdia or rdia:
            if cdia == rdia:
                add("Hole / Feature Diameters", ", ".join(f"Ø{v:g}" for v in cdia[:10]), ", ".join(f"Ø{v:g}" for v in rdia[:10]), "consistent", False, "Extracted diameter values match reference drawing.")
            else:
                add("Hole / Feature Diameters", ", ".join(f"Ø{v:g}" for v in cdia[:10]), ", ".join(f"Ø{v:g}" for v in rdia[:10]), "changed", True, "Diameter values differ from reference drawing; verify mounting interface and dowel/clearance fit.")

        # Surface roughness
        cra = sorted({r.get("raw", "") for r in current_summary.get("roughness", [])})
        rra = sorted({r.get("raw", "") for r in rf.get("roughness", [])})
        if cra or rra:
            if cra == rra:
                add("Surface Roughness", ", ".join(cra), ", ".join(rra), "consistent", False, "Surface roughness callouts match reference.")
            else:
                add("Surface Roughness", ", ".join(cra), ", ".join(rra), "changed", True, "Surface roughness differs from reference drawing; verify sealing/mating surface requirements.")

    return comparisons


def _build_query(review: models.Review, extraction: dict) -> str:
    parts = [
        review.part_category,
        review.part_description,
        review.platform,
        review.product,
        " ".join(extraction.get("materials", [])),
        " ".join(extraction.get("surface_treatments", [])),
        " ".join(f.get("label") or f.get("raw", "") for f in extraction.get("features", [])[:40]),
    ]
    return " ".join(p for p in parts if p).strip() or "mechanical drawing engineering standard"


def _build_ai_prompt(
    review: models.Review,
    extraction: dict,
    rules: list[dict],
    retrieved_chunks: list[dict],
    lessons: list[dict],
    ref_docs: list[models.Document],
    ref_comparisons: list[dict],
    max_features: int = 400,
) -> str:
    lines = [
        "=== DRAWING CONTEXT ===",
        f"Project: {review.project or 'Not specified'}",
        f"Product: {review.product or 'Not specified'}",
        f"Machine Platform: {review.platform or 'Not specified'}",
        f"Part Category: {review.part_category or 'Not specified'}",
        f"Part Description: {review.part_description or 'Not specified'}",
        f"Supplier: {review.supplier or 'Not specified'}",
        f"Drawing Number: {review.drawing_number or 'Not specified'} | Revision: {review.drawing_revision or 'Not specified'}",
        "",
        "=== DETERMINISTIC EXTRACTION FROM PDF ===",
        f"Pages: {len(extraction.get('pages', []))} | OCR used on pages: {extraction.get('ocr_pages', [])}",
        f"Detected Units: {extraction.get('units', {}).get('value') or 'Unknown'}",
        f"General Tolerance: {extraction.get('general_tolerance', {}).get('value') or 'None detected'}",
        f"Projection: {extraction.get('projection') or 'Not detected'}",
        f"Materials detected: {', '.join(extraction.get('materials', [])) or 'None'}",
        f"Surface treatments detected: {', '.join(extraction.get('surface_treatments', [])) or 'None'}",
        f"Title block fields: {json.dumps(extraction.get('title_block', {}), ensure_ascii=False)}",
        f"Warnings: {json.dumps(extraction.get('warnings', []), ensure_ascii=False)}",
        "",
        "--- Extracted Features (dimensions, tolerances, threads, roughness, GD&T) ---",
    ]
    for f in extraction.get("features", [])[:max_features]:
        lines.append(
            f"- [{f['id']}] p.{f['page']} ({f['source']}, conf={f['confidence']}) {f['type']}: {f['raw']}"
            + (f" | val={f['value']} {f.get('unit','')}" if f.get("value") is not None else "")
            + (f" | tol=+{f.get('upper_dev')}/{f.get('lower_dev')}" if f.get("upper_dev") is not None or f.get("lower_dev") is not None else "")
            + (f" | fit={f['fit']}" if f.get("fit") else "")
        )
    lines.append("")
    lines.append("--- Drawing Notes & Text Runs ---")
    for r in extraction.get("runs", [])[:250]:
        lines.append(f"[p.{r['page']}] {r['text']}")

    if retrieved_chunks:
        lines.append("")
        lines.append("=== APPLICABLE ENGINEERING STANDARDS & GUIDELINES (RAG RETRIEVED) ===")
        for c in retrieved_chunks:
            lines.append(
                f"[{c['doc_number'] or c['title']} | Rev {c['revision'] or '-'} | p.{c['page']} | {c['heading'] or 'General'} | {c['library']}]\n{c['text'][:800]}"
            )

    if ref_docs:
        lines.append("")
        lines.append("=== SELECTED PREVIOUS PROJECT REFERENCE DRAWINGS (REFERENCE ONLY, NOT STANDARDS) ===")
        for d in ref_docs:
            lines.append(
                f"- {d.drawing_number or d.title} Rev {d.revision} (Status: {d.approval_status or 'Unknown'}, Project: {d.project}, Notes: {d.notes})"
            )
            if d.extracted_features:
                lines.append("  Summary: " + json.dumps(d.extracted_features, ensure_ascii=False)[:1200])

    if ref_comparisons:
        lines.append("")
        lines.append("=== AUTOMATED REFERENCE COMPARISON DIFFS ===")
        lines.append(json.dumps(ref_comparisons[:30], ensure_ascii=False))

    if lessons:
        lines.append("")
        lines.append("=== PREVIOUS ENGINEERING LESSONS LEARNED ===")
        for ls in lessons:
            lines.append(f"- {ls['title']}: Issue={ls['original_issue']}; Root cause={ls['root_cause']}; Lesson={ls['lessons_learned']}")

    if rules:
        lines.append("")
        lines.append("=== ACTIVE ENGINEERING RULES TO ASSIST WITH ===")
        for r in rules:
            lines.append(
                f"- {r['rule_code']} ({r['check_type']}, {r['severity']}): {r['title']} | Req: {r.get('required_value') or r.get('description')} | Standard: {r.get('source_standard')} {r.get('source_revision')} {r.get('source_clause')}"
            )

    lines.append("")
    lines.append(
        "Perform a thorough, disciplined mechanical drawing review across applicable categories (A–G). "
        "Populate rule_evaluations for any active rule where you can locate evidence or assess qualitative compliance. "
        "Populate findings with clear engineering observations, quoting exact text in evidence_text whenever present."
    )
    return "\n".join(lines)


def _generate_test_mode_ai(review: models.Review, extraction: dict, rules: list[dict], ref_comparisons: list[dict]) -> dict:
    """Deterministic local test-mode output for development without cloud API keys.

    Clearly flagged as TEST MODE — never presented as genuine cloud AI output.
    """
    findings = []
    tb = extraction.get("title_block", {})
    missing = [k for k in ("drawing_number", "revision", "title", "scale", "material") if k not in tb]
    if not extraction.get("units", {}).get("value"):
        missing.append("units")
    findings.append(
        {
            "category": "Drawing Information",
            "inspection_item": "[TEST MODE] Title block & general notes completeness",
            "requirement": "Drawing should contain drawing number, revision, title, scale, units, material, and general tolerance.",
            "drawing_result": f"Extracted fields: {', '.join(sorted(tb.keys())) or 'none'}. Missing: {', '.join(missing) or 'none'}.",
            "extracted_value": tb.get("drawing_number", {}).get("value", ""),
            "evidence_text": tb.get("drawing_number", {}).get("value", ""),
            "evidence_type": "extracted" if tb else "none",
            "suggested_status": "DOUBLE_CHECK" if missing else "PASS",
            "severity": "Minor" if missing else "Info",
            "extraction_confidence": 0.9 if not extraction.get("ocr_pages") else 0.55,
            "compliance_confidence": 0.7,
            "page": 1,
            "region_description": "Title block",
            "reference_text": "Local Test Mode (No Cloud AI API called)",
            "explanation": "[TEST MODE — Simulated AI assistant, no external API invoked] Checked title block completeness using locally extracted PDF text.",
            "recommendation": "Configure a Gemini, DeepSeek, or Azure AI API key in AI Agent Settings for genuine AI interpretation.",
        }
    )

    gdt_feats = [f for f in extraction.get("features", []) if f["type"] == "gdt"]
    if gdt_feats:
        g0 = gdt_feats[0]
        findings.append(
            {
                "category": "Geometrical Tolerances",
                "inspection_item": "[TEST MODE] GD&T datum & callout verification",
                "requirement": "All GD&T callouts must reference valid datums and be manufacturable.",
                "drawing_result": ", ".join(g["raw"] for g in gdt_feats[:5]),
                "extracted_value": g0["raw"],
                "evidence_text": g0["raw"],
                "evidence_type": "extracted",
                "suggested_status": "DOUBLE_CHECK",
                "severity": "Major",
                "extraction_confidence": g0["confidence"],
                "compliance_confidence": 0.55,
                "page": g0["page"],
                "region_description": "GD&T feature control frame",
                "reference_text": "Local Test Mode",
                "explanation": f"[TEST MODE] Found {len(gdt_feats)} GD&T callout(s). Verify datum scheme and functional alignment manually.",
                "recommendation": "Verify GD&T callout tolerances and datum references against assembly stack-up.",
            }
        )

    for diff in ref_comparisons:
        if diff.get("attention_needed"):
            findings.append(
                {
                    "category": "Reference Comparison",
                    "inspection_item": f"[TEST MODE] Reference difference: {diff['feature']}",
                    "requirement": f"Compare against reference drawing {diff['reference_drawing']} (reference only, not a standard).",
                    "drawing_result": f"Current: {diff['current_drawing']} vs Reference: {diff['reference_value']}",
                    "extracted_value": diff["current_drawing"],
                    "evidence_text": diff["current_drawing"],
                    "evidence_type": "extracted",
                    "suggested_status": "DOUBLE_CHECK",
                    "severity": "Major",
                    "extraction_confidence": 0.85,
                    "compliance_confidence": 0.6,
                    "page": 1,
                    "region_description": "Drawing specification",
                    "reference_text": diff["reference_drawing"],
                    "explanation": f"[TEST MODE] {diff['explanation']}",
                    "recommendation": "Confirm with supplier whether this change from the previous project drawing is intentional.",
                }
            )

    rule_evals = []
    for r in rules:
        if r["check_type"] == "ai_qualitative":
            rule_evals.append(
                {
                    "rule_code": r["rule_code"],
                    "value_found": "Requires live AI or manual check",
                    "evidence_text": "",
                    "page": 1,
                    "ai_assessment": "DOUBLE_CHECK",
                    "confidence": 0.4,
                    "explanation": "[TEST MODE] Qualitative rule cannot be confirmed without a live AI provider or manual review.",
                    "recommendation": "Verify manually or run with Gemini / DeepSeek / Azure AI configured.",
                }
            )

    return {
        "summary": (
            f"[TEST MODE — NOT LIVE AI ANALYSIS] Local PDF extraction found {len(extraction.get('features', []))} engineering features "
            f"across {len(extraction.get('pages', []))} page(s). Deterministic rules were evaluated using local calculation logic. "
            f"Configure an API key for Gemini, DeepSeek, or Azure AI to enable genuine AI drawing interpretation."
        ),
        "drawing_info": {k: v.get("value", "") for k, v in tb.items()},
        "rule_evaluations": rule_evals,
        "findings": findings,
        "reference_comparisons": [],
    }


def _normalize_ai_status(raw_status: str, evidence_type: str, evidence_text: str, ext_conf: float | None, comp_conf: float | None) -> tuple[str, str]:
    """Enforce Section 9 status principles on AI-generated findings."""
    s = str(raw_status or "").upper().replace("-", "_").replace(" ", "_")
    if s not in (PASS, FAIL, DOUBLE_CHECK, NOT_CHECKED):
        s = DOUBLE_CHECK
    note = ""
    # Never mark FAIL based only on an AI guess (deterministic rule engine owns confirmed numerical failures)
    if s == FAIL:
        s = DOUBLE_CHECK
        note = " [Status set to DOUBLE-CHECK: AI-identified issues require human or deterministic rule confirmation before being marked FAIL.]"
    # Never mark PASS without supporting evidence or on low confidence
    if s == PASS:
        if not evidence_text or evidence_type == "none":
            s = DOUBLE_CHECK
            note = " [Status set to DOUBLE-CHECK: no verbatim drawing evidence cited.]"
        elif (ext_conf is not None and ext_conf < 0.65) or (comp_conf is not None and comp_conf < 0.65):
            s = DOUBLE_CHECK
            note = " [Status set to DOUBLE-CHECK: low extraction or compliance confidence.]"
    return s, note


def _set_progress(db: Session, review: models.Review, pct: int, msg: str) -> None:
    review.progress = pct
    review.progress_message = msg
    log_entries = list(review.run_log or [])
    log_entries.append({"ts": _utcnow().isoformat(), "progress": pct, "message": msg})
    review.run_log = log_entries
    db.commit()


def run_review(review_id: int) -> None:
    """Execute a full review job (runs in background thread with its own DB session)."""
    db = database.SessionLocal()
    try:
        execute_review(db, review_id)
    except Exception:  # pragma: no cover - defensive top-level guard
        log.exception("Unhandled error in review %s", review_id)
    finally:
        db.close()


def execute_review(db: Session, review_id: int) -> models.Review:
    """Synchronous review execution (callable directly in tests or via background worker)."""
    review = db.get(models.Review, review_id)
    if not review:
        raise ValueError(f"Review {review_id} not found.")
    if not review.drawing_id or not review.drawing:
        review.status = "failed"
        review.error = "No drawing PDF is attached to this review."
        db.commit()
        return review

    drawing_path = config.from_relative(review.drawing.file_path)
    if not drawing_path.exists():
        review.status = "failed"
        review.error = f"Drawing PDF file is missing on disk: {drawing_path}"
        db.commit()
        return review

    # Determine run number (preserve previous runs if re-running, or replace current run findings cleanly)
    existing_runs = [f.run for f in review.findings]
    next_run = (max(existing_runs) + 1) if existing_runs else 1

    review.status = "processing"
    review.error = ""
    review.started_at = _utcnow()
    review.completed_at = None
    review.run_log = []
    _set_progress(db, review, 5, "Starting mechanical drawing review pipeline...")

    try:
        pdf_cfg = settings_service.get_setting(db, "pdf")
        ai_cfg = settings_service.get_setting(db, "ai_processing")
        ret_cfg = settings_service.get_setting(db, "retrieval")

        # 1. Extract PDF text + OCR fallback
        _set_progress(db, review, 15, "Extracting vector text and running OCR fallback where needed...")
        page_texts = pdf_processing.extract_text(
            drawing_path,
            ocr_mode=pdf_cfg.get("ocr_mode", "auto"),
            ocr_dpi=int(pdf_cfg.get("ocr_dpi", 300)),
        )

        # 2. Deterministic feature extraction
        _set_progress(db, review, 28, "Identifying dimensions, tolerances, GD&T, materials, and drawing notes...")
        extraction = extract_from_pages(page_texts)
        extracted_file = config.data_path("extracted_data", f"review_{review.id}_run{next_run}.json")
        extracted_file.write_text(json.dumps(extraction, indent=2, ensure_ascii=False), encoding="utf-8")

        # Backfill drawing number / revision on review if blank and detected in title block
        tb = extraction.get("title_block", {})
        if not review.drawing_number and tb.get("drawing_number"):
            review.drawing_number = tb["drawing_number"]["value"][:100]
        if not review.drawing_revision and tb.get("revision"):
            review.drawing_revision = tb["revision"]["value"][:50]

        review.extraction_summary = {
            "pages": extraction["pages"],
            "feature_counts": extraction["feature_counts"],
            "title_block": extraction["title_block"],
            "units": extraction["units"],
            "general_tolerance": extraction["general_tolerance"],
            "projection": extraction["projection"],
            "materials": extraction["materials"],
            "surface_treatments": extraction["surface_treatments"],
            "ocr_pages": extraction["ocr_pages"],
            "warnings": extraction["warnings"],
            "feature_total": len(extraction["features"]),
            "extracted_file": config.to_relative(extracted_file),
        }

        # 3. RAG Retrieval
        _set_progress(db, review, 40, "Retrieving applicable engineering standards, guidelines, and lessons learned...")
        ctx = {
            "product": review.product,
            "platform": review.platform,
            "part_category": review.part_category,
            "supplier": review.supplier,
        }
        query = _build_query(review, extraction)
        selected_std_ids = [int(i) for i in (review.selected_standard_ids or [])]
        selected_ref_ids = [int(i) for i in (review.selected_reference_ids or [])]

        cand_stds = retrieval.candidate_documents(
            db, ctx, selected_std_ids, bool(review.auto_include_applicable), library="standard"
        )
        cand_refs = retrieval.candidate_documents(
            db, ctx, selected_ref_ids, False, library="reference"  # references only when explicitly selected
        )
        all_cands = {**cand_stds, **cand_refs}
        chunks = retrieval.hybrid_search(
            db,
            query,
            all_cands,
            top_k=int(ai_cfg.get("max_reference_chunks", 12)),
            min_score=float(ret_cfg.get("min_score", 0.08)),
            keyword_weight=float(ret_cfg.get("keyword_weight", 0.5)),
            semantic_weight=float(ret_cfg.get("semantic_weight", 0.5)),
            ctx=ctx,
        )
        retrieved_dicts = [c.to_dict() for c in chunks]
        lessons = retrieval.search_lessons(db, ctx, query)
        review.retrieved_references = [
            *retrieved_dicts,
            *[
                {
                    "library": "lesson",
                    "document_id": None,
                    "lesson_id": ls["lesson_id"],
                    "title": ls["title"],
                    "doc_number": f"LESSON-{ls['lesson_id']}",
                    "revision": "",
                    "page": None,
                    "heading": ls["part_category"] or ls["platform"] or "Lesson Learned",
                    "text": f"Issue: {ls['original_issue']} | Root cause: {ls['root_cause']} | Lesson: {ls['lessons_learned']}",
                    "score": ls["score"],
                    "inclusion": "lessons learned match",
                }
                for ls in lessons
            ],
        ]

        # 4. Reference drawing comparison
        _set_progress(db, review, 50, "Comparing drawing against selected previous project references...")
        ref_docs = (
            db.query(models.Document)
            .filter(models.Document.id.in_(selected_ref_ids), models.Document.library == "reference")
            .all()
            if selected_ref_ids
            else []
        )
        cur_summary = summarize_features(extraction)
        ref_comparisons = compare_with_references(cur_summary, ref_docs)

        # 5. Collect engineering rules
        rules = collect_applicable_rules(db, review)

        # 6. AI analysis (according to ai_mode: 'ai', 'rules_only', 'test_mode')
        ai_data: dict[str, Any] = {}
        ai_mode = review.ai_mode or "ai"
        ai_rule_evals: dict[str, dict] = {}
        provider_name = review.provider or settings_service.get_setting(db, "general").get("default_provider", "gemini")

        if ai_mode == "ai":
            _set_progress(db, review, 60, f"Preparing drawing images and sending analysis request to {provider_name}...")
            provider = registry.build_provider(db, provider_name)
            row = db.get(models.AgentConfig, provider_name)
            if row and not row.enabled:
                raise ProviderError(
                    "config",
                    f"{provider.display_name} is currently disabled in AI Agent Settings. Enable it or select an enabled agent.",
                )
            review.provider = provider_name
            review.model = provider.settings.model
            caps = provider.capabilities()

            prompt_text = _build_ai_prompt(
                review,
                extraction,
                rules,
                retrieved_dicts,
                lessons,
                ref_docs,
                ref_comparisons,
                max_features=int(ai_cfg.get("max_extracted_features", 400)),
            )
            parts: list[Part] = [TextPart(prompt_text)]
            if caps.vision:
                tiles = pdf_processing.render_for_ai(
                    drawing_path,
                    max_pages=int(ai_cfg.get("max_pages", 4)),
                    dpi=int(ai_cfg.get("render_dpi", 200)),
                    tile_threshold_px=2400 if ai_cfg.get("tile_large_sheets", True) else 999999,
                    tile_max_px=int(ai_cfg.get("tile_max_px", 1800)),
                )
                for tile in tiles[: caps.max_images]:
                    parts.append(ImagePart(tile.png, tile.label))
                if caps.native_pdf and ai_cfg.get("send_native_pdf"):
                    parts.append(PdfPart(pdf_processing.pdf_bytes(drawing_path), review.drawing.file_name))
            else:
                _set_progress(
                    db,
                    review,
                    65,
                    f"{provider.display_name} ({provider.settings.model}) is text-only — sending locally extracted PDF/OCR text & features...",
                )

            _set_progress(db, review, 70, f"Waiting for {provider.display_name} ({provider.settings.model}) response...")
            resp = provider.generate(SYSTEM_PROMPT, parts, json_output=caps.json_mode)
            review.model = resp.model or provider.settings.model
            review.ai_usage = {**(resp.usage or {}), "latency_s": resp.latency_s, "finish_reason": resp.finish_reason, "vision_used": caps.vision}
            ai_data = parse_json_text(resp.text)
            review.ai_raw = ai_data
            review.ai_summary = str(ai_data.get("summary") or "")
        elif ai_mode == "test_mode":
            _set_progress(db, review, 65, "Running clearly labelled local Test Mode (no external AI API called)...")
            review.provider = provider_name
            review.model = "LOCAL-TEST-MODE (No API)"
            ai_data = _generate_test_mode_ai(review, extraction, rules, ref_comparisons)
            review.ai_raw = ai_data
            review.ai_summary = ai_data.get("summary", "")
            review.ai_usage = {"mode": "test_mode", "note": "Simulated local test mode — no cloud API was invoked."}
        else:  # rules_only
            _set_progress(db, review, 65, "Running deterministic rule engine only (offline mode, no cloud AI)...")
            review.provider = "rules_only"
            review.model = "Deterministic Rule Engine"
            review.ai_summary = (
                "Offline deterministic analysis completed (no cloud AI provider was called). "
                "Local PDF extraction, RAG retrieval, reference drawing comparison, and deterministic engineering rules were executed."
            )
            review.ai_usage = {"mode": "rules_only"}

        for ev in ai_data.get("rule_evaluations") or []:
            if isinstance(ev, dict) and ev.get("rule_code"):
                ai_rule_evals[str(ev["rule_code"]).strip().upper()] = ev

        # Merge AI reference comparisons if provided
        ai_ref_comps = ai_data.get("reference_comparisons") or []
        if isinstance(ai_ref_comps, list):
            for c in ai_ref_comps:
                if isinstance(c, dict):
                    c.setdefault("source", "ai")
                    ref_comparisons.append(c)
        review.reference_comparison = ref_comparisons

        # 7. Run deterministic engineering rule engine
        _set_progress(db, review, 82, f"Evaluating {len(rules)} applicable engineering rule(s) deterministically...")
        engine = RuleEngine(extraction)

        # Clear previous findings for fresh re-analysis while keeping audit trail
        if next_run > 1:
            db.query(models.Finding).filter(models.Finding.review_id == review.id).delete()

        seq = 0
        # 7a. Deterministic rule findings
        for r in rules:
            seq += 1
            ai_ev = ai_rule_evals.get(r["rule_code"].upper())
            res = engine.evaluate(r, ai_ev)
            ref_str = " ".join(p for p in [r.get("source_standard"), r.get("source_revision"), r.get("source_clause")] if p)
            db.add(
                models.Finding(
                    review_id=review.id,
                    seq=seq,
                    run=next_run,
                    source="rule",
                    category=r.get("category") or "Engineering Rule",
                    inspection_item=f"[{r['rule_code']}] {res.inspection_item}",
                    requirement=res.requirement,
                    drawing_result=res.drawing_result,
                    extracted_value=res.extracted_value,
                    evidence_text=res.evidence_text,
                    evidence_type=res.evidence_type,
                    status=res.status,
                    system_status=res.status,
                    explanation=res.explanation,
                    recommendation=res.recommendation,
                    severity=r.get("severity") or "Major",
                    extraction_confidence=res.extraction_confidence,
                    compliance_confidence=res.compliance_confidence,
                    page=res.page,
                    bbox=res.bbox,
                    region_description=f"Page {res.page}" if res.page else "",
                    rule_id=r["rule_id"],
                    rule_version_id=r["rule_version_id"],
                    rule_code=r["rule_code"],
                    reference_text=ref_str,
                    provider=review.provider,
                )
            )

        # 7b. Reference comparison findings (surface material differences in rules_only / ai mode)
        if ai_mode == "rules_only":
            for diff in ref_comparisons:
                if diff.get("attention_needed"):
                    seq += 1
                    db.add(
                        models.Finding(
                            review_id=review.id,
                            seq=seq,
                            run=next_run,
                            source="reference",
                            category="Reference Comparison",
                            inspection_item=f"Reference difference: {diff['feature']}",
                            requirement=f"Reference drawing {diff['reference_drawing']} (reference only, not an automatic standard).",
                            drawing_result=f"Current: {diff['current_drawing']} | Reference: {diff['reference_value']}",
                            extracted_value=str(diff["current_drawing"])[:200],
                            evidence_text=str(diff["current_drawing"]),
                            evidence_type="extracted",
                            status=DOUBLE_CHECK,
                            system_status=DOUBLE_CHECK,
                            explanation=diff["explanation"],
                            recommendation="Confirm with supplier whether this change from the previous project drawing is intentional.",
                            severity="Major",
                            extraction_confidence=0.85,
                            compliance_confidence=0.6,
                            page=1,
                            reference_doc_ids=[diff["document_id"]] if diff.get("document_id") else [],
                            reference_text=diff["reference_drawing"],
                            provider=review.provider,
                        )
                    )

        # 7c. AI-generated findings
        _set_progress(db, review, 92, "Normalizing AI findings and mapping drawing coordinates...")
        for item in ai_data.get("findings") or []:
            if not isinstance(item, dict):
                continue
            seq += 1
            ev_text = str(item.get("evidence_text") or "").strip()
            ev_type = str(item.get("evidence_type") or "interpreted").lower()
            if ev_type not in ("extracted", "interpreted", "none"):
                ev_type = "interpreted"
            page = item.get("page")
            try:
                page = int(page) if page is not None else None
            except (TypeError, ValueError):
                page = None
            loc = find_text_location(extraction, ev_text, page) if ev_text else None
            bbox = loc["bbox"] if loc else None
            if loc:
                page = loc["page"]
                ev_type = "extracted"
            ext_conf = _opt_float(item.get("extraction_confidence"))
            comp_conf = _opt_float(item.get("compliance_confidence"))
            if loc and ext_conf is None:
                ext_conf = loc["confidence"]
            status, note = _normalize_ai_status(
                str(item.get("suggested_status") or DOUBLE_CHECK), ev_type, ev_text, ext_conf, comp_conf
            )
            expl = str(item.get("explanation") or "") + note
            db.add(
                models.Finding(
                    review_id=review.id,
                    seq=seq,
                    run=next_run,
                    source="ai",
                    category=str(item.get("category") or "General")[:100],
                    inspection_item=str(item.get("inspection_item") or "AI Observation")[:300],
                    requirement=str(item.get("requirement") or ""),
                    drawing_result=str(item.get("drawing_result") or ""),
                    extracted_value=str(item.get("extracted_value") or "")[:200],
                    evidence_text=ev_text,
                    evidence_type=ev_type,
                    status=status,
                    system_status=status,
                    explanation=expl,
                    recommendation=str(item.get("recommendation") or ""),
                    severity=str(item.get("severity") or "Info")[:20],
                    extraction_confidence=ext_conf,
                    compliance_confidence=comp_conf,
                    page=page,
                    bbox=bbox,
                    region_description=str(item.get("region_description") or "")[:300],
                    reference_text=str(item.get("reference_text") or ""),
                    provider=review.provider,
                )
            )

        # 7d. Extraction warnings (e.g. OCR fallback or unreadable pages)
        for warn in extraction.get("warnings", []):
            seq += 1
            db.add(
                models.Finding(
                    review_id=review.id,
                    seq=seq,
                    run=next_run,
                    source="extraction",
                    category="Drawing Information",
                    inspection_item="Extraction Quality Notice",
                    requirement="Drawing text and dimensions must be reliably legible.",
                    drawing_result=warn,
                    evidence_type="none",
                    status=DOUBLE_CHECK,
                    system_status=DOUBLE_CHECK,
                    explanation=warn,
                    recommendation="Manually inspect affected pages at high zoom before finalizing review.",
                    severity="Minor",
                    extraction_confidence=0.5,
                    compliance_confidence=0.5,
                    page=extraction["ocr_pages"][0] if extraction.get("ocr_pages") else 1,
                    provider=review.provider,
                )
            )

        review.status = "completed"
        review.completed_at = _utcnow()
        _set_progress(db, review, 100, f"Review completed with {seq} structured finding(s).")
        db.add(
            models.AuditLog(
                entity="review",
                entity_id=review.id,
                action="review_completed",
                detail={"provider": review.provider, "model": review.model, "ai_mode": ai_mode, "findings": seq, "run": next_run},
            )
        )
        db.commit()
        return review

    except ProviderError as exc:
        log.warning("Provider error during review %s: %s", review.id, exc.message)
        review.status = "failed"
        review.error = f"[{exc.kind.upper()}] {exc.message}"
        review.progress_message = "Review failed — AI provider error."
        db.add(
            models.AuditLog(
                entity="review",
                entity_id=review.id,
                action="review_failed",
                detail={"provider": review.provider, "error": exc.to_dict()},
            )
        )
        db.commit()
        return review
    except Exception as exc:
        log.exception("Review %s failed", review.id)
        review.status = "failed"
        review.error = str(exc)[:1500]
        review.progress_message = "Review failed during processing."
        db.commit()
        return review


def _opt_float(v: Any) -> float | None:
    if v is None or v == "":
        return None
    try:
        f = float(v)
        return round(max(0.0, min(1.0, f)), 3)
    except (TypeError, ValueError):
        return None


def evaluate_benchmark(review: models.Review) -> dict:
    """Compare review findings against known human-reviewed expected issues (Section 14)."""
    expected = review.expected_issues or []
    if not expected:
        return {"has_benchmark": False, "total_expected": 0, "matched": 0, "recall": None, "details": []}
    findings = list(review.findings or [])
    details = []
    matched = 0
    for idx, exp in enumerate(expected, start=1):
        kw_list = [k.strip().lower() for k in (exp.get("keywords") or []) if k.strip()]
        exp_status = str(exp.get("expected_status") or "").upper()
        hit = None
        for f in findings:
            hay = " ".join([f.inspection_item, f.requirement, f.drawing_result, f.explanation, f.rule_code]).lower()
            if kw_list and all(k in hay for k in kw_list):
                if not exp_status or f.status == exp_status or (exp_status == "FAIL" and f.status in (FAIL, DOUBLE_CHECK)):
                    hit = f
                    break
        ok = hit is not None
        if ok:
            matched += 1
        details.append(
            {
                "index": idx,
                "description": exp.get("description", ""),
                "keywords": kw_list,
                "expected_status": exp_status,
                "detected": ok,
                "matched_finding_id": hit.id if hit else None,
                "matched_finding_status": hit.status if hit else None,
                "matched_item": hit.inspection_item if hit else None,
            }
        )
    return {
        "has_benchmark": True,
        "total_expected": len(expected),
        "matched": matched,
        "recall": round(matched / len(expected), 3),
        "details": details,
    }
