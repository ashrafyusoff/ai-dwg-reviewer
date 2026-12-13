"""Initial seed data (starter rules, metadata options) and fictional test PDF generator.

All sample drawings and standards generated here are 100% FICTIONAL synthetic
documents for local testing and validation — never confidential supplier data.
"""
from __future__ import annotations

import io
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A3, A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from .. import config, models
from . import knowledge, pdf_processing
from .ai import registry

STARTER_OPTIONS = {
    "product": ["Wafer Prober WP-300", "Etch System ET-200", "Litho Handler LH-450", "Inspection Tool IM-100"],
    "platform": ["300mm Vacuum Platform", "Atmospheric EFEM", "Lithography Stage", "Metrology Frame"],
    "part_category": [
        "Mounting Plate",
        "Vacuum Flange",
        "Wafer Chuck Adapter",
        "Linear Stage Bracket",
        "Manifold Block",
        "Sensor Bracket",
        "Protective Cover",
    ],
    "supplier": ["Acme Precision Machining (Sample)", "NovaTech CNC Works (Sample)"],
}

STARTER_RULES = [
    {
        "rule_code": "INFO-001",
        "title": "Drawing Number Present",
        "category": "Drawing Information",
        "check_type": "required_info",
        "feature_type": "drawing_number",
        "description": "Every supplier drawing must include a unique drawing number in the title block.",
        "mandatory": True,
        "source_standard": "SEMI-ENG-STD-001",
        "source_revision": "Rev C",
        "source_clause": "Section 3.1",
        "severity": "Major",
    },
    {
        "rule_code": "INFO-002",
        "title": "Drawing Revision Present",
        "category": "Drawing Information",
        "check_type": "required_info",
        "feature_type": "revision",
        "description": "Every supplier drawing must specify its revision level.",
        "mandatory": True,
        "source_standard": "SEMI-ENG-STD-001",
        "source_revision": "Rev C",
        "source_clause": "Section 3.2",
        "severity": "Major",
    },
    {
        "rule_code": "INFO-003",
        "title": "Measurement Units Specified",
        "category": "Drawing Information",
        "check_type": "required_info",
        "feature_type": "units",
        "description": "Drawing must explicitly specify dimensional units (mm or inch).",
        "mandatory": True,
        "source_standard": "SEMI-ENG-STD-001",
        "source_revision": "Rev C",
        "source_clause": "Section 3.3",
        "severity": "Critical",
    },
    {
        "rule_code": "INFO-004",
        "title": "General Tolerance Specified",
        "category": "Drawing Information",
        "check_type": "required_info",
        "feature_type": "general_tolerance",
        "description": "Drawing must state a general tolerance standard such as ISO 2768-mK.",
        "mandatory": False,
        "source_standard": "SEMI-ENG-STD-001",
        "source_revision": "Rev C",
        "source_clause": "Section 4.1",
        "severity": "Major",
    },
    {
        "rule_code": "DIM-001",
        "title": "Standard Mounting Hole Diameter (6.0 ±0.1 mm)",
        "category": "Dimensions",
        "check_type": "numeric_range",
        "applicable_part_categories": ["Mounting Plate"],
        "feature_type": "diameter",
        "nominal": 6.0,
        "tol_plus": 0.1,
        "tol_minus": 0.1,
        "unit": "mm",
        "required_value": "6.0 ± 0.1 mm",
        "acceptance_criteria": "5.90 – 6.10 mm",
        "description": "M5 clearance mounting holes on mounting plates must be Ø6.0 ±0.1 mm.",
        "mandatory": True,
        "source_standard": "SEMI-MECH-MP-010",
        "source_revision": "Rev B",
        "source_clause": "Clause 5.2",
        "severity": "Critical",
    },
    {
        "rule_code": "MAT-001",
        "title": "Cleanroom Approved Metallic Materials",
        "category": "Materials & Surface",
        "check_type": "material",
        "applicable_part_categories": ["Mounting Plate", "Linear Stage Bracket", "Wafer Chuck Adapter"],
        "allowed_values": ["SUS304", "SUS316", "SUS316L", "A6061-T6", "A6061-T651", "A5052", "A7075-T6"],
        "required_value": "SUS304 / SUS316(L) / A6061-T6 / A5052 / A7075-T6",
        "description": "Cleanroom structural components must use approved low-outgassing corrosion-resistant alloys.",
        "mandatory": True,
        "source_standard": "SEMI-MAT-STD-004",
        "source_revision": "Rev D",
        "source_clause": "Table 2.1",
        "severity": "Critical",
    },
    {
        "rule_code": "SURF-001",
        "title": "Machined Mating Surface Roughness (Ra ≤ 3.2 µm)",
        "category": "Materials & Surface",
        "check_type": "surface_finish",
        "feature_type": "roughness",
        "max_value": 3.2,
        "unit": "um",
        "required_value": "Ra ≤ 3.2 µm",
        "acceptance_criteria": "All specified Ra values ≤ 3.2 µm",
        "description": "Machined mating faces require Ra ≤ 3.2 µm for cleanability and seating.",
        "mandatory": False,
        "source_standard": "SEMI-SURF-STD-002",
        "source_revision": "Rev B",
        "source_clause": "Section 6.1",
        "severity": "Major",
    },
    {
        "rule_code": "THR-001",
        "title": "Metric Thread Callouts & Depth/THRU Specified",
        "category": "Mechanical Features",
        "check_type": "thread_hole",
        "feature_type": "thread",
        "allowed_values": ["M3", "M4", "M5", "M6", "M8", "M10", "M12"],
        "required_value": "ISO Metric M3–M12 with depth or THRU",
        "description": "Use standard metric threads and clearly state thread depth or THRU.",
        "mandatory": True,
        "source_standard": "SEMI-MECH-STD-007",
        "source_revision": "Rev A",
        "source_clause": "Clause 4.4",
        "severity": "Major",
    },
    {
        "rule_code": "MFG-001",
        "title": "Machining Feasibility & Assembly Clearance Check",
        "category": "Manufacturing & Assembly",
        "check_type": "ai_qualitative",
        "description": "Check for deep blind pockets, internal sharp corners, fastener tool access, and potential assembly interferences.",
        "source_standard": "SEMI-DFM-GUIDE-003",
        "source_revision": "Rev A",
        "source_clause": "Section 2",
        "severity": "Major",
    },
]


def seed_defaults(db: Session) -> None:
    """Idempotently populate default agents, metadata options, starter rules, and checklist."""
    registry.ensure_agent_rows(db)

    if db.query(models.MetadataOption).count() == 0:
        for field, values in STARTER_OPTIONS.items():
            for v in values:
                db.add(models.MetadataOption(field=field, value=v))
        db.commit()

    if db.query(models.Rule).count() == 0:
        created_ids = []
        for item in STARTER_RULES:
            rule = models.Rule(rule_code=item["rule_code"], enabled=True, deleted=False)
            db.add(rule)
            db.flush()
            rv = models.RuleVersion(
                rule_id=rule.id,
                version=1,
                title=item["title"],
                category=item.get("category", "General"),
                check_type=item["check_type"],
                description=item.get("description", ""),
                applicable_products=item.get("applicable_products", []),
                applicable_platforms=item.get("applicable_platforms", []),
                applicable_part_categories=item.get("applicable_part_categories", []),
                feature_type=item.get("feature_type", ""),
                feature_keyword=item.get("feature_keyword", ""),
                required_value=item.get("required_value", ""),
                nominal=item.get("nominal"),
                tol_plus=item.get("tol_plus"),
                tol_minus=item.get("tol_minus"),
                min_value=item.get("min_value"),
                max_value=item.get("max_value"),
                allowed_values=item.get("allowed_values", []),
                unit=item.get("unit", ""),
                acceptance_criteria=item.get("acceptance_criteria", ""),
                mandatory=item.get("mandatory", False),
                source_standard=item.get("source_standard", ""),
                source_revision=item.get("source_revision", ""),
                source_clause=item.get("source_clause", ""),
                severity=item.get("severity", "Major"),
                status="Active",
                change_note="Initial starter rule",
            )
            db.add(rv)
            db.flush()
            rule.current_version_id = rv.id
            created_ids.append(rule.id)
        db.add(
            models.Checklist(
                name="Standard Mounting Plate Review Checklist",
                description="Baseline checks for semiconductor equipment mounting plates.",
                part_category="Mounting Plate",
                platform="300mm Vacuum Platform",
                rule_ids=created_ids,
            )
        )
        db.commit()


# ---------------------------------------------------------------------------
# Fictional synthetic PDF generators for testing & user onboarding
# ---------------------------------------------------------------------------
def build_fictional_drawing_pdf(
    *,
    drawing_number: str = "FICT-MP-1001",
    revision: str = "B",
    title: str = "WAFER STAGE MOUNTING PLATE (FICTIONAL SAMPLE)",
    material: str = "A6061-T6",
    finish: str = "HARD ANODIZE CLEAR",
    hole_dia: str = "4x Ø6.2 ±0.1 THRU",
    roughness: str = "Ra 1.6 µm",
    thread: str = "4x M5x0.8 - 6H DEEP 12",
    general_tol: str = "ISO 2768-mK",
    units_text: str = "UNITS: MM",
    extra_pages: int = 0,
    pagesize=landscape(A4),
    rotate_deg: int = 0,
) -> bytes:
    """Create a realistic fictional mechanical engineering drawing PDF in memory."""
    buf = io.BytesIO()
    w, h = pagesize
    c = canvas.Canvas(buf, pagesize=pagesize)
    if rotate_deg:
        c.setPageRotation(rotate_deg)

    # Outer drawing border
    c.setStrokeColor(colors.HexColor("#1E293B"))
    c.setLineWidth(1.4)
    c.rect(12 * mm, 12 * mm, w - 24 * mm, h - 24 * mm)
    c.setLineWidth(0.5)
    c.rect(15 * mm, 15 * mm, w - 30 * mm, h - 30 * mm)

    # Top view of mounting plate
    px, py, pw, ph = 35 * mm, h * 0.42, 110 * mm, 75 * mm
    c.setLineWidth(1.2)
    c.rect(px, py, pw, ph)
    # Four corner mounting holes
    holes = [(px + 14 * mm, py + 14 * mm), (px + pw - 14 * mm, py + 14 * mm), (px + 14 * mm, py + ph - 14 * mm), (px + pw - 14 * mm, py + ph - 14 * mm)]
    for hx, hy in holes:
        c.circle(hx, hy, 4.5 * mm)
    # Central bore
    c.circle(px + pw / 2, py + ph / 2, 16 * mm)

    # Side view
    sx, sy, sw, sh = 175 * mm, h * 0.42, 18 * mm, 75 * mm
    c.rect(sx, sy, sw, sh)

    # Dimensions & engineering callouts
    c.setFont("Helvetica", 9)
    c.drawString(px + 38 * mm, py + ph + 7 * mm, "180.0 ±0.2")
    c.drawString(px - 20 * mm, py + ph / 2, "120.0 ±0.2")
    c.drawString(px + pw + 5 * mm, py + ph - 8 * mm, hole_dia)
    c.drawString(px + pw / 2 - 14 * mm, py + ph / 2 - 23 * mm, "Ø32.0 +0.025/0 H7")
    c.drawString(px + 10 * mm, py - 10 * mm, thread)
    c.drawString(sx - 2 * mm, sy + sh + 7 * mm, "t=15.0 ±0.1")
    c.drawString(sx + sw + 4 * mm, sy + 50 * mm, roughness)
    c.drawString(sx + sw + 4 * mm, sy + 38 * mm, "FLATNESS 0.05")
    c.drawString(sx + sw + 4 * mm, sy + 26 * mm, "PERPENDICULARITY 0.03 A")
    c.drawString(sx + sw + 4 * mm, sy + 14 * mm, "C1.0 ALL EDGES")

    # General notes (bottom-left)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(20 * mm, 52 * mm, "GENERAL NOTES:")
    c.setFont("Helvetica", 8)
    notes = [
        f"1. {units_text}. THIRD ANGLE PROJECTION.",
        f"2. UNLESS OTHERWISE SPECIFIED: {general_tol}.",
        "3. BREAK ALL SHARP EDGES 0.3 MAX. DEBURR CLEAN.",
        f"4. SURFACE FINISH: {finish}.",
        "5. CLEANROOM PACKING REQUIRED PER SEMI-ENG-STD-001.",
        "6. FICTIONAL SAMPLE DRAWING FOR TESTING ONLY.",
    ]
    for i, line in enumerate(notes):
        c.drawString(20 * mm, (46 - i * 4.5) * mm, line)

    # Title block (bottom-right)
    tb_w, tb_h = 115 * mm, 40 * mm
    tb_x, tb_y = w - 15 * mm - tb_w, 15 * mm
    c.setLineWidth(1.0)
    c.rect(tb_x, tb_y, tb_w, tb_h)
    c.setLineWidth(0.5)
    c.line(tb_x, tb_y + 10 * mm, tb_x + tb_w, tb_y + 10 * mm)
    c.line(tb_x, tb_y + 20 * mm, tb_x + tb_w, tb_y + 20 * mm)
    c.line(tb_x, tb_y + 30 * mm, tb_x + tb_w, tb_y + 30 * mm)
    c.line(tb_x + 65 * mm, tb_y, tb_x + 65 * mm, tb_y + 30 * mm)

    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(tb_x + 3 * mm, tb_y + 33 * mm, f"TITLE: {title[:48]}")
    c.setFont("Helvetica", 8)
    c.drawString(tb_x + 3 * mm, tb_y + 23 * mm, f"DRAWING NO: {drawing_number}")
    c.drawString(tb_x + 68 * mm, tb_y + 23 * mm, f"REV: {revision}")
    c.drawString(tb_x + 3 * mm, tb_y + 13 * mm, f"MATERIAL: {material}")
    c.drawString(tb_x + 68 * mm, tb_y + 13 * mm, "SCALE: 1:2")
    c.drawString(tb_x + 3 * mm, tb_y + 3 * mm, f"FINISH: {finish}")
    c.drawString(tb_x + 68 * mm, tb_y + 3 * mm, f"SHEET: 1 OF {1 + extra_pages}")

    c.showPage()
    for p in range(extra_pages):
        c.setFont("Helvetica-Bold", 11)
        c.drawString(25 * mm, h - 25 * mm, f"SHEET {p + 2} — DETAIL VIEWS ({drawing_number} REV {revision})")
        c.setFont("Helvetica", 9)
        c.drawString(25 * mm, h - 40 * mm, "DETAIL A (SCALE 2:1): COUNTERBORE Ø10.5 DEEP 6.0")
        c.drawString(25 * mm, h - 52 * mm, "DETAIL B: R2.5 FILLET AT BASE POCKET")
        c.showPage()

    c.save()
    return buf.getvalue()


def build_fictional_standard_pdf() -> bytes:
    """Create a fictional semiconductor mechanical design standard PDF."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    lines = [
        ("SEMI-MECH-MP-010 (Rev B) — FICTIONAL ENGINEERING STANDARD", 13, True),
        ("Mounting Plate Design Requirements for 300mm Vacuum Platform", 10, True),
        ("", 9, False),
        ("1. SCOPE", 10, True),
        ("This fictional standard defines dimensional, material, and surface requirements for mounting plates.", 9, False),
        ("", 9, False),
        ("5.2 Mounting Hole Diameter", 10, True),
        ("All M5 clearance mounting holes on mounting plates shall have diameter 6.0 ±0.1 mm (5.90 to 6.10 mm).", 9, False),
        ("Counterbores for socket head cap screws shall be Ø10.5 +0.2/0 mm with minimum depth 6.0 mm.", 9, False),
        ("", 9, False),
        ("6.1 Material & Surface Finish", 10, True),
        ("Approved cleanroom alloys: SUS304, SUS316L, A6061-T6, A5052, and A7075-T6.", 9, False),
        ("Aluminum plates shall be hard anodized (clear or black) with mating surface roughness Ra ≤ 3.2 µm.", 9, False),
        ("Flatness of mounting datum A shall not exceed 0.05 mm across the full span.", 9, False),
        ("", 9, False),
        ("7.1 Fasteners & Threads", 10, True),
        ("Use standard ISO metric threads (M3–M12). Blind tapped holes must explicitly state thread depth.", 9, False),
    ]
    y = h - 25 * mm
    for text, size, bold in lines:
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        c.drawString(20 * mm, y, text)
        y -= 7 * mm
    c.showPage()
    c.save()
    return buf.getvalue()


def install_fictional_sample_dataset(db: Session) -> dict:
    """Add a fictional standard, a fictional approved reference drawing, a lesson learned,
    and return their IDs so the user can immediately test the entire workflow."""
    created = {"standard_id": None, "reference_id": None, "lesson_id": None}

    # Fictional standard
    existing_std = db.query(models.Document).filter(models.Document.doc_number == "SEMI-MECH-MP-010").first()
    if not existing_std:
        std_bytes = build_fictional_standard_pdf()
        path = knowledge.store_upload(std_bytes, "standards", "SEMI-MECH-MP-010_RevB_Fictional.pdf")
        doc = models.Document(
            library="standard",
            doc_type="design_standard",
            title="Mounting Plate Mechanical Design Standard (Fictional Sample)",
            doc_number="SEMI-MECH-MP-010",
            revision="Rev B",
            category="Dimensional & Tolerance",
            product="Wafer Prober WP-300",
            platform="300mm Vacuum Platform",
            part_category="Mounting Plate",
            effective_date="2026-01-15",
            notes="Fictional synthetic standard generated for local testing.",
            file_name="SEMI-MECH-MP-010_RevB_Fictional.pdf",
            file_path=config.to_relative(path),
            file_size=len(std_bytes),
            sha256=pdf_processing.sha256_file(path),
            page_count=1,
        )
        db.add(doc)
        db.commit()
        knowledge.index_document(db, doc)
        created["standard_id"] = doc.id
    else:
        created["standard_id"] = existing_std.id

    # Fictional previous approved reference drawing (note: compliant Ø6.0 ±0.1 hole vs supplier Ø6.2!)
    existing_ref = db.query(models.Document).filter(models.Document.drawing_number == "FICT-MP-0900").first()
    if not existing_ref:
        ref_bytes = build_fictional_drawing_pdf(
            drawing_number="FICT-MP-0900",
            revision="A",
            title="PREVIOUS APPROVED MOUNTING PLATE (FICTIONAL)",
            material="A6061-T6",
            finish="HARD ANODIZE CLEAR",
            hole_dia="4x Ø6.0 ±0.1 THRU",
            roughness="Ra 1.6 µm",
            thread="4x M5x0.8 - 6H DEEP 12",
        )
        path = knowledge.store_upload(ref_bytes, "reference_drawings", "FICT-MP-0900_RevA_Approved_Fictional.pdf")
        doc = models.Document(
            library="reference",
            doc_type="supplier_drawing",
            title="Previous Approved Wafer Stage Mounting Plate (Fictional)",
            doc_number="FICT-MP-0900",
            drawing_number="FICT-MP-0900",
            revision="A",
            project="WP-300 Gen1",
            product="Wafer Prober WP-300",
            platform="300mm Vacuum Platform",
            part_category="Mounting Plate",
            supplier="Acme Precision Machining (Sample)",
            approval_status="Approved",
            approval_date="2025-11-10",
            notes="Fictional reference drawing with compliant Ø6.0 ±0.1 mm mounting holes.",
            file_name="FICT-MP-0900_RevA_Approved_Fictional.pdf",
            file_path=config.to_relative(path),
            file_size=len(ref_bytes),
            sha256=pdf_processing.sha256_file(path),
            page_count=1,
        )
        db.add(doc)
        db.commit()
        knowledge.index_document(db, doc)
        created["reference_id"] = doc.id
    else:
        created["reference_id"] = existing_ref.id

    # Fictional lesson learned
    existing_ls = db.query(models.Lesson).filter(models.Lesson.drawing_number == "FICT-MP-0880").first()
    if not existing_ls:
        ls = models.Lesson(
            title="Oversized M5 clearance holes caused stage misalignment",
            product="Wafer Prober WP-300",
            platform="300mm Vacuum Platform",
            part_category="Mounting Plate",
            supplier="Acme Precision Machining (Sample)",
            drawing_number="FICT-MP-0880",
            original_issue="Supplier increased M5 clearance hole diameter from Ø6.0 ±0.1 mm to Ø6.2 ±0.1 mm without ECN.",
            problem_description="Excessive play during wafer stage alignment increased calibration time by 45 minutes.",
            root_cause="Supplier used standard drill chart instead of SEMI-MECH-MP-010 Clause 5.2.",
            supplier_correction="Re-machined plate with Ø6.0 ±0.1 mm reamed holes.",
            final_decision="Revision required — approved at Rev B.",
            lessons_learned="Always verify mounting hole diameters against DIM-001 and compare with approved reference drawing.",
        )
        db.add(ls)
        db.commit()
        created["lesson_id"] = ls.id
    else:
        created["lesson_id"] = existing_ls.id

    # Also save a ready-to-upload fictional supplier drawing on disk for easy testing
    sample_path = config.data_path("drawings", "SAMPLE_FICT-MP-1001_RevB_WithIssues.pdf")
    if not sample_path.exists():
        sample_path.write_bytes(build_fictional_drawing_pdf(extra_pages=1))
    created["sample_supplier_pdf"] = str(sample_path)
    return created
