"""Tests for PDF processing: digital, scanned/OCR, multi-page, large sheets, rotation, small annotations."""
from __future__ import annotations

import io
from pathlib import Path

import pymupdf as fitz
import pytest
from reportlab.lib.pagesizes import A1, A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from app.services import extraction, pdf_processing, seed


def _make_scanned_pdf(tmp_path: Path) -> Path:
    """Render a vector drawing to a raster PNG and embed it as an image-only PDF."""
    raw = seed.build_fictional_drawing_pdf(
        drawing_number="SCAN-001",
        material="SUS304",
        hole_dia="4x Ø6.2 ±0.1",
        roughness="Ra 1.6 um",
    )
    vec_path = tmp_path / "vec.pdf"
    vec_path.write_bytes(raw)
    png = pdf_processing.render_page_png(vec_path, 1, dpi=200)
    out = tmp_path / "scanned.pdf"
    doc = fitz.open()
    page = doc.new_page(width=842, height=595)
    page.insert_image(page.rect, stream=png)
    doc.save(out)
    doc.close()
    return out


def test_digital_pdf_extraction(tmp_path: Path):
    pdf_path = tmp_path / "digital.pdf"
    pdf_path.write_bytes(seed.build_fictional_drawing_pdf(extra_pages=1))

    pages = pdf_processing.extract_text(pdf_path, ocr_mode="auto")
    assert len(pages) == 2
    assert pages[0].ocr_used is False
    data = extraction.extract_from_pages(pages)
    assert data["units"]["value"] == "mm"
    assert "A6061-T6" in data["materials"]
    assert "Hard anodize" in data["surface_treatments"]
    assert data["general_tolerance"]["standard"] == "ISO 2768"
    assert data["projection"] == "third angle"
    assert data["title_block"]["drawing_number"]["value"] == "FICT-MP-1001"
    assert data["title_block"]["revision"]["value"] == "B"
    dias = [f for f in data["features"] if f["type"] == "diameter"]
    assert any(abs((d["value"] or 0) - 6.2) < 1e-6 for d in dias)
    threads = [f for f in data["features"] if f["type"] == "thread"]
    assert any(t["label"] == "M5x0.8" for t in threads)
    # Multi-page feature on sheet 2
    assert any(f["page"] == 2 and f["type"] == "radius" for f in data["features"])


def test_scanned_pdf_triggers_ocr_fallback(tmp_path: Path):
    scanned = _make_scanned_pdf(tmp_path)
    pages = pdf_processing.extract_text(scanned, ocr_mode="auto", ocr_dpi=220)
    assert len(pages) == 1
    assert pages[0].text_chars == 0
    assert pages[0].ocr_used is True
    assert len(pages[0].runs) > 0
    data = extraction.extract_from_pages(pages)
    assert 1 in data["ocr_pages"]
    assert any("OCR used" in w for w in data["warnings"])


def test_large_sheet_tiling_and_small_dimensions(tmp_path: Path):
    # A1 landscape sheet with small 5pt dimension text
    buf = io.BytesIO()
    w, h = landscape(A1)
    c = canvas.Canvas(buf, pagesize=(w, h))
    c.setFont("Helvetica", 5)
    c.drawString(50 * mm, 50 * mm, "Ø6.05 ±0.05")
    c.drawString(400 * mm, 300 * mm, "Ra 0.8 µm")
    c.drawString(400 * mm, 280 * mm, "UNITS: MM")
    c.showPage()
    c.save()

    p = tmp_path / "large_a1.pdf"
    p.write_bytes(buf.getvalue())
    tiles = pdf_processing.render_for_ai(p, max_pages=1, dpi=180, tile_threshold_px=2000, tile_max_px=1600)
    # 1 overview + multiple tiles
    assert len(tiles) > 1
    assert tiles[0].label == "Page 1 overview"
    assert any("tile" in t.label for t in tiles[1:])

    pages = pdf_processing.extract_text(p, ocr_mode="never")
    data = extraction.extract_from_pages(pages)
    assert any(f["type"] == "diameter" and abs((f["value"] or 0) - 6.05) < 1e-6 for f in data["features"])
    assert any(f["type"] == "roughness" and abs((f["value"] or 0) - 0.8) < 1e-6 for f in data["features"])


def test_rotated_page_normalized_coordinates(tmp_path: Path):
    p = tmp_path / "rotated.pdf"
    p.write_bytes(seed.build_fictional_drawing_pdf(rotate_deg=90))
    sizes = pdf_processing.page_sizes(p)
    assert sizes[0]["rotation"] == 90
    pages = pdf_processing.extract_text(p, ocr_mode="never")
    for r in pages[0].runs:
        x0, y0, x1, y1 = r.bbox
        assert 0.0 <= x0 <= x1 <= 1.0
        assert 0.0 <= y0 <= y1 <= 1.0


def test_invalid_pdf_rejected():
    with pytest.raises(pdf_processing.PdfError):
        pdf_processing.validate_pdf_bytes(b"Not a real PDF file")
