"""Professional engineering PDF review report generator (ReportLab).

Produces a structured 7-section engineering review report stored automatically
in ``application_data/review_reports/`` (and optionally copied to a user-defined
report output directory).
"""
from __future__ import annotations

import io
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

import cv2
import numpy as np
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Image as RLImage,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy.orm import Session

from .. import config, models
from . import pdf_processing, settings_service
from .rule_engine import DOUBLE_CHECK, FAIL, NOT_CHECKED, PASS

NAVY = colors.HexColor("#1E3A5F")
SLATE = colors.HexColor("#475569")
LIGHT_BG = colors.HexColor("#F8FAFC")
BORDER = colors.HexColor("#CBD5E1")
STATUS_COLORS = {
    PASS: (colors.HexColor("#DCFCE7"), colors.HexColor("#166534")),
    FAIL: (colors.HexColor("#FEE2E2"), colors.HexColor("#991B1B")),
    DOUBLE_CHECK: (colors.HexColor("#FEF3C7"), colors.HexColor("#92400E")),
    NOT_CHECKED: (colors.HexColor("#F1F5F9"), colors.HexColor("#475569")),
}
STATUS_LABELS = {
    PASS: "PASS",
    FAIL: "FAIL",
    DOUBLE_CHECK: "DOUBLE-CHECK",
    NOT_CHECKED: "NOT CHECKED",
}


def _p(text: str | None, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(text or "—")).replace("\n", "<br/>"), style)


def _safe_filename(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", s or "drawing")[:60]


# BGR colors for OpenCV annotation overlays on drawing snapshots
_CV_COLORS = {
    PASS: (52, 163, 22),          # green
    FAIL: (38, 38, 220),          # red
    DOUBLE_CHECK: (6, 119, 217),  # amber
    NOT_CHECKED: (139, 116, 100), # slate
}


def _render_annotated_page_image(
    drawing: models.Drawing,
    page_no: int,
    findings_on_page: list[models.Finding],
    dpi: int = 160,
) -> tuple[io.BytesIO, float, float] | None:
    """Render a drawing page PNG and overlay numbered finding bounding boxes."""
    path = config.from_relative(drawing.file_path)
    if not path.exists():
        return None
    try:
        png_bytes = pdf_processing.render_page_png(
            path, page_no, dpi=dpi, cache_key=f"dwg_{drawing.id}_{(drawing.sha256 or '')[:8]}"
        )
    except Exception:
        return None
    arr = np.frombuffer(png_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return None
    h, w = img.shape[:2]

    for f in findings_on_page:
        if not f.bbox or len(f.bbox) != 4:
            continue
        x0, y0, x1, y1 = f.bbox
        px0 = max(0, int(x0 * w) - 4)
        py0 = max(0, int(y0 * h) - 4)
        px1 = min(w - 1, int(x1 * w) + 4)
        py1 = min(h - 1, int(y1 * h) + 4)
        bgr = _CV_COLORS.get(f.status, _CV_COLORS[NOT_CHECKED])
        cv2.rectangle(img, (px0, py0), (px1, py1), bgr, 3)

        tag = f"#{f.seq}"
        (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
        ly0 = max(0, py0 - th - 8)
        cv2.rectangle(img, (px0, ly0), (px0 + tw + 8, ly0 + th + 8), bgr, -1)
        cv2.putText(img, tag, (px0 + 4, ly0 + th + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2, cv2.LINE_AA)

    ok, encoded = cv2.imencode(".png", img)
    if not ok:
        return None
    max_w = 178 * mm
    max_h = 112 * mm
    scale = min(max_w / w, max_h / h)
    return io.BytesIO(encoded.tobytes()), w * scale, h * scale


def generate_review_report(db: Session, review: models.Review) -> Path:
    """Generate and persist the PDF report for a review. Returns the saved Path."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    dwg = _safe_filename(review.drawing_number or (review.drawing.file_name if review.drawing else f"review_{review.id}"))
    out_path = config.data_path("review_reports", f"Review_{review.id}_{dwg}_{ts}.pdf")

    general_cfg = settings_service.get_setting(db, "general")
    company = general_cfg.get("company_name") or "Semiconductor Equipment Engineering"
    findings = sorted(review.findings or [], key=lambda f: f.seq)

    counts = {PASS: 0, FAIL: 0, DOUBLE_CHECK: 0, NOT_CHECKED: 0}
    for f in findings:
        counts[f.status] = counts.get(f.status, 0) + 1
    total = len(findings)
    resolved_count = sum(1 for f in findings if f.resolved or f.reviewer_decision in ("accepted", "rejected"))

    styles = getSampleStyleSheet()
    s_title = ParagraphStyle("RTitle", parent=styles["Heading1"], fontSize=16, leading=20, textColor=NAVY, spaceAfter=2)
    s_sub = ParagraphStyle("RSub", parent=styles["Normal"], fontSize=9, leading=12, textColor=SLATE, spaceAfter=8)
    s_h2 = ParagraphStyle("RH2", parent=styles["Heading2"], fontSize=11, leading=14, textColor=NAVY, spaceBefore=12, spaceAfter=5)
    s_body = ParagraphStyle("RBody", parent=styles["Normal"], fontSize=8.5, leading=11.5, textColor=colors.HexColor("#0F172A"))
    s_small = ParagraphStyle("RSmall", parent=styles["Normal"], fontSize=7.5, leading=10, textColor=SLATE)
    s_cell = ParagraphStyle("RCell", parent=styles["Normal"], fontSize=7.8, leading=10.2, textColor=colors.HexColor("#0F172A"))
    s_cell_bold = ParagraphStyle("RCellB", parent=s_cell, fontName="Helvetica-Bold")
    s_warn = ParagraphStyle("RWarn", parent=s_body, textColor=colors.HexColor("#92400E"), fontName="Helvetica-Bold")

    story = []

    # Header block
    story.append(Paragraph("MECHANICAL DRAWING REVIEW REPORT", s_title))
    story.append(
        Paragraph(
            f"{escape(company)}  |  Report ID: MDR-{review.id:04d}  |  Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
            s_sub,
        )
    )
    story.append(HRFlowable(width="100%", thickness=1.2, color=NAVY, spaceAfter=8))

    # Notice banners
    notice_text = (
        "ENGINEERING ASSISTANT NOTICE: This report was prepared with AI assistance. "
        "All engineering verification and final drawing approval decisions remain solely under human engineering authority."
    )
    if review.ai_mode == "test_mode":
        notice_text = (
            "TEST MODE WARNING: This review was executed in local TEST MODE without calling a live cloud AI API. "
            "Do NOT use this output as genuine AI drawing interpretation. " + notice_text
        )
    elif review.ai_mode == "rules_only":
        notice_text = (
            "OFFLINE DETERMINISTIC MODE: No cloud AI provider was called. Findings come from local PDF extraction, "
            "RAG retrieval, reference comparison, and deterministic engineering rules. " + notice_text
        )
    banner = Table([[Paragraph(escape(notice_text), s_warn if review.ai_mode != "ai" else s_small)]], colWidths=[180 * mm])
    banner.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FEF3C7") if review.ai_mode != "ai" else LIGHT_BG),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#D97706") if review.ai_mode != "ai" else BORDER),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(banner)
    story.append(Spacer(1, 6))

    # SECTION 1: Review Information
    story.append(Paragraph("1. Review Information", s_h2))
    info_rows = [
        [_p("Project Name", s_cell_bold), _p(review.project, s_cell), _p("Drawing Number", s_cell_bold), _p(review.drawing_number, s_cell)],
        [_p("Product", s_cell_bold), _p(review.product, s_cell), _p("Drawing Revision", s_cell_bold), _p(f"{review.drawing_revision or '—'} (Container Rev #{getattr(review, 'revision_seq', 1) or 1})", s_cell)],
        [_p("Machine Platform", s_cell_bold), _p(review.platform, s_cell), _p("Part Category", s_cell_bold), _p(review.part_category, s_cell)],
        [_p("Supplier", s_cell_bold), _p(review.supplier, s_cell), _p("Review Date", s_cell_bold), _p(review.review_date, s_cell)],
        [_p("Part Description", s_cell_bold), _p(review.part_description, s_cell), _p("Reviewer", s_cell_bold), _p(review.reviewer, s_cell)],
        [
            _p("Source PDF File", s_cell_bold),
            _p(review.drawing.file_name if review.drawing else "—", s_cell),
            _p("AI Provider & Model", s_cell_bold),
            _p(f"{review.provider or '—'} / {review.model or '—'} ({review.ai_mode})", s_cell),
        ],
    ]
    t_info = Table(info_rows, colWidths=[34 * mm, 56 * mm, 34 * mm, 56 * mm])
    t_info.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
                ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
                ("BACKGROUND", (2, 0), (2, -1), LIGHT_BG),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(t_info)

    # SECTION 2: Executive Summary
    story.append(Paragraph("2. Executive Summary", s_h2))
    sum_rows = [
        [_p("Total Checks", s_cell_bold), _p("Passed", s_cell_bold), _p("Failed", s_cell_bold), _p("Double-Check", s_cell_bold), _p("Not Checked", s_cell_bold), _p("Human Verified", s_cell_bold)],
        [
            _p(str(total), s_cell_bold),
            _p(str(counts[PASS]), s_cell_bold),
            _p(str(counts[FAIL]), s_cell_bold),
            _p(str(counts[DOUBLE_CHECK]), s_cell_bold),
            _p(str(counts[NOT_CHECKED]), s_cell_bold),
            _p(f"{resolved_count}/{total}", s_cell_bold),
        ],
    ]
    t_sum = Table(sum_rows, colWidths=[30 * mm] * 6)
    t_sum.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("BACKGROUND", (1, 1), (1, 1), STATUS_COLORS[PASS][0]),
                ("BACKGROUND", (2, 1), (2, 1), STATUS_COLORS[FAIL][0]),
                ("BACKGROUND", (3, 1), (3, 1), STATUS_COLORS[DOUBLE_CHECK][0]),
                ("BACKGROUND", (4, 1), (4, 1), STATUS_COLORS[NOT_CHECKED][0]),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    # Fix header text color inside paragraphs
    sum_rows[0] = [Paragraph(f"<font color='white'><b>{lbl}</b></font>", s_cell) for lbl in ("Total Checks", "Passed", "Failed", "Double-Check", "Not Checked", "Human Verified")]
    t_sum = Table(sum_rows, colWidths=[30 * mm] * 6)
    t_sum.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("BACKGROUND", (1, 1), (1, 1), STATUS_COLORS[PASS][0]),
                ("BACKGROUND", (2, 1), (2, 1), STATUS_COLORS[FAIL][0]),
                ("BACKGROUND", (3, 1), (3, 1), STATUS_COLORS[DOUBLE_CHECK][0]),
                ("BACKGROUND", (4, 1), (4, 1), STATUS_COLORS[NOT_CHECKED][0]),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(t_sum)
    if review.ai_summary:
        story.append(Spacer(1, 5))
        story.append(_p(f"Analysis Summary: {review.ai_summary}", s_body))

    # Visual Drawing Snapshots with Highlighted Findings (embedded so PDF is self-contained)
    if review.drawing and review.drawing.page_count > 0:
        story.append(Paragraph("Drawing Snapshots with Highlighted Findings", s_h2))
        story.append(
            _p(
                "Annotated drawing pages showing numbered finding locations (Red = FAIL, Amber = DOUBLE-CHECK, Green = PASS).",
                s_small,
            )
        )
        story.append(Spacer(1, 4))
        by_page: dict[int, list[models.Finding]] = {}
        for f in findings:
            if f.page and f.bbox and len(f.bbox) == 4:
                by_page.setdefault(f.page, []).append(f)
        pages_to_render = sorted(
            range(1, review.drawing.page_count + 1),
            key=lambda p: (0 if p in by_page else 1, p),
        )[:4]
        for pno in sorted(pages_to_render):
            rendered = _render_annotated_page_image(review.drawing, pno, by_page.get(pno, []))
            if not rendered:
                continue
            img_stream, draw_w, draw_h = rendered
            page_findings = by_page.get(pno, [])
            caption = (
                f"Page {pno} — {len(page_findings)} highlighted finding(s): "
                + ", ".join(f"#{f.seq} ({STATUS_LABELS.get(f.status, f.status)})" for f in page_findings[:12])
                if page_findings
                else f"Page {pno} — Drawing overview"
            )
            story.append(_p(caption, s_cell_bold))
            story.append(Spacer(1, 2))
            img_table = Table([[RLImage(img_stream, width=draw_w, height=draw_h)]], colWidths=[180 * mm])
            img_table.setStyle(
                TableStyle(
                    [
                        ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
                        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                        ("PADDING", (0, 0), (-1, -1), 3),
                    ]
                )
            )
            story.append(img_table)
            story.append(Spacer(1, 5))

    # SECTION 3: Detailed Engineering Review
    story.append(Paragraph("3. Detailed Engineering Review", s_h2))
    det_rows = [
        [
            Paragraph("<font color='white'><b>No.</b></font>", s_cell),
            Paragraph("<font color='white'><b>Inspection Item</b></font>", s_cell),
            Paragraph("<font color='white'><b>Requirement</b></font>", s_cell),
            Paragraph("<font color='white'><b>Drawing Result</b></font>", s_cell),
            Paragraph("<font color='white'><b>Status</b></font>", s_cell),
        ]
    ]
    det_style = [
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("PADDING", (0, 0), (-1, -1), 4),
    ]
    for idx, f in enumerate(findings, start=1):
        res_text = f.drawing_result or "—"
        if f.corrected_value:
            res_text += f"\n[Reviewer corrected: {f.corrected_value}]"
        if f.page:
            res_text += f"\n(Page {f.page})"
        item_block = f"<b>{escape(f.inspection_item)}</b><br/><font size='7' color='#475569'>{escape(f.category)} • {escape(f.source.upper())}</font>"
        if f.explanation:
            item_block += f"<br/><font size='7.3'>{escape(f.explanation)}</font>"
        if f.recommendation:
            item_block += f"<br/><font size='7.3' color='#1E3A5F'><i>Recommendation: {escape(f.recommendation)}</i></font>"
        if f.reviewer_comment:
            item_block += f"<br/><font size='7.3' color='#0F766E'><b>Reviewer: {escape(f.reviewer_comment)}</b></font>"
        req_block = escape(f.requirement or "—")
        if f.reference_text:
            req_block += f"<br/><font size='7' color='#475569'>Ref: {escape(f.reference_text)}</font>"
        bg, fg = STATUS_COLORS.get(f.status, STATUS_COLORS[NOT_CHECKED])
        st_lbl = STATUS_LABELS.get(f.status, f.status)
        if f.status_overridden:
            st_lbl += "\n(Edited)"
        if f.resolved:
            st_lbl += "\n[Resolved]"
        det_rows.append(
            [
                _p(str(idx), s_cell),
                Paragraph(item_block, s_cell),
                Paragraph(req_block, s_cell),
                _p(res_text, s_cell),
                Paragraph(f"<font color='{fg.hexval()}'><b>{escape(st_lbl).replace(chr(10), '<br/>')}</b></font>", s_cell),
            ]
        )
        det_style.append(("BACKGROUND", (4, idx), (4, idx), bg))

    if len(det_rows) == 1:
        det_rows.append([_p("—", s_cell), _p("No findings recorded.", s_cell), _p("—", s_cell), _p("—", s_cell), _p("—", s_cell)])
    t_det = Table(det_rows, colWidths=[10 * mm, 64 * mm, 44 * mm, 38 * mm, 24 * mm], repeatRows=1)
    t_det.setStyle(TableStyle(det_style))
    story.append(t_det)

    # SECTION 4: Engineering References
    story.append(Paragraph("4. Engineering References", s_h2))
    ref_rows = [
        [
            Paragraph("<font color='white'><b>Document / Number</b></font>", s_cell),
            Paragraph("<font color='white'><b>Type</b></font>", s_cell),
            Paragraph("<font color='white'><b>Revision</b></font>", s_cell),
            Paragraph("<font color='white'><b>Clause / Page</b></font>", s_cell),
            Paragraph("<font color='white'><b>Inclusion</b></font>", s_cell),
        ]
    ]
    seen_refs = set()
    for r in review.retrieved_references or []:
        key = (r.get("doc_number") or r.get("title"), r.get("revision"), r.get("page"), r.get("heading"))
        if key in seen_refs:
            continue
        seen_refs.add(key)
        ref_rows.append(
            [
                _p(f"{r.get('doc_number') or ''} {r.get('title') or ''}".strip(), s_cell),
                _p(r.get("library", "standard").title(), s_cell),
                _p(r.get("revision") or "—", s_cell),
                _p(f"{r.get('heading') or '—'} (p.{r.get('page')})" if r.get("page") else (r.get("heading") or "—"), s_cell),
                _p(r.get("inclusion") or "—", s_cell),
            ]
        )
    # Also include selected reference drawings directly
    if review.selected_reference_ids:
        rdocs = db.query(models.Document).filter(models.Document.id.in_(review.selected_reference_ids)).all()
        for d in rdocs:
            ref_rows.append(
                [
                    _p(f"{d.drawing_number or d.doc_number} {d.title}".strip(), s_cell),
                    _p(f"Reference Drawing ({d.approval_status or 'Ref'})", s_cell),
                    _p(d.revision or "—", s_cell),
                    _p(f"Project: {d.project or '—'}", s_cell),
                    _p("Selected reference (not an automatic standard)", s_cell),
                ]
            )
    if len(ref_rows) == 1:
        ref_rows.append([_p("No external engineering references were selected or retrieved.", s_cell), _p("—", s_cell), _p("—", s_cell), _p("—", s_cell), _p("—", s_cell)])
    t_ref = Table(ref_rows, colWidths=[56 * mm, 32 * mm, 18 * mm, 38 * mm, 36 * mm], repeatRows=1)
    t_ref.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, BORDER), ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("PADDING", (0, 0), (-1, -1), 4)]))
    story.append(t_ref)

    # SECTION 5: Critical Findings
    story.append(Paragraph("5. Critical Findings & Supplier Clarification Items", s_h2))
    criticals = [f for f in findings if f.status == FAIL or (f.status == DOUBLE_CHECK and f.severity in ("Critical", "Major"))]
    if criticals:
        for i, f in enumerate(criticals, start=1):
            story.append(
                Paragraph(
                    f"<b>{i}. [{STATUS_LABELS.get(f.status, f.status)}] {escape(f.inspection_item)}</b> "
                    f"(Severity: {escape(f.severity or 'Major')}" + (f", Page {f.page}" if f.page else "") + ")<br/>"
                    f"Result: {escape(f.drawing_result or '—')}<br/>"
                    f"Explanation: {escape(f.explanation or '—')}"
                    + (f"<br/>Action / Supplier Clarification: {escape(f.recommendation)}" if f.recommendation else ""),
                    s_body,
                )
            )
            story.append(Spacer(1, 3))
    else:
        story.append(_p("No failed requirements or critical/major double-check items.", s_body))

    # SECTION 6: Reviewer Comments
    story.append(Paragraph("6. Reviewer Comments & Final Assessment", s_h2))
    story.append(_p(f"Reviewer Comments: {review.reviewer_comments or 'None entered.'}", s_body))
    story.append(Spacer(1, 3))
    story.append(_p(f"Final Assessment: {review.final_assessment or 'None entered.'}", s_body))

    # SECTION 7: Final Decision
    story.append(Paragraph("7. Final Engineering Decision", s_h2))
    decision = review.final_decision or "Pending further verification"
    dec_table = Table(
        [
            [_p("Final Decision", s_cell_bold), _p(decision, s_cell_bold), _p("Reviewer Signature / Name", s_cell_bold), _p(review.reviewer or "—", s_cell)],
            [_p("Review Status", s_cell_bold), _p(review.status.upper(), s_cell), _p("Date", s_cell_bold), _p(review.review_date or datetime.now(timezone.utc).strftime("%Y-%m-%d"), s_cell)],
        ],
        colWidths=[34 * mm, 56 * mm, 44 * mm, 46 * mm],
    )
    dec_table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, NAVY),
                ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
                ("BACKGROUND", (2, 0), (2, -1), LIGHT_BG),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(dec_table)

    def _footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(SLATE)
        canvas.drawString(15 * mm, 10 * mm, f"MDR-{review.id:04d} | Dwg: {review.drawing_number or '—'} Rev {review.drawing_revision or '—'} | AI Mechanical Drawing Reviewer")
        canvas.drawRightString(A4[0] - 15 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=18 * mm,
        title=f"Drawing Review Report - {review.drawing_number or review.id}",
    )
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)

    # Optional copy to user-configured output folder
    extra_dir = config.report_output_dir()
    if extra_dir:
        try:
            extra_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(out_path, extra_dir / out_path.name)
        except OSError:
            pass

    review.report_path = config.to_relative(out_path)
    review.report_generated_at = datetime.now(timezone.utc)
    db.commit()
    return out_path
